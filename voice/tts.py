"""Text-to-speech for Mark using piper-tts, falling back to espeak-ng or print."""
import os
import shutil
import subprocess
import threading

HOME = os.path.expanduser("~")
VOICE_MODELS_DIR = os.path.join(HOME, "mark", "voice", "models")
DEFAULT_VOICE = "en_US-lessac-medium"

_current_voice = DEFAULT_VOICE
_async_threads = []


def _piper_paths(voice_name):
    onnx = os.path.join(VOICE_MODELS_DIR, f"{voice_name}.onnx")
    config = os.path.join(VOICE_MODELS_DIR, f"{voice_name}.onnx.json")
    return onnx, config


def is_available():
    """Check whether piper or espeak-ng is installed."""
    return shutil.which("piper") is not None or shutil.which("espeak-ng") is not None


def _speak_piper(text, voice_name):
    onnx, config = _piper_paths(voice_name)
    if not (os.path.exists(onnx) and os.path.exists(config)):
        return False
    try:
        piper_proc = subprocess.Popen(
            ["piper", "--model", onnx, "--config", config, "--output-raw"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        aplay_proc = subprocess.Popen(
            ["aplay", "-r", "22050", "-f", "S16_LE", "-t", "raw", "-"],
            stdin=piper_proc.stdout,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        piper_proc.stdin.write(text.encode("utf-8"))
        piper_proc.stdin.close()
        aplay_proc.wait()
        return True
    except (OSError, FileNotFoundError):
        return False


def _speak_espeak(text):
    try:
        subprocess.run(["espeak-ng", text], capture_output=True, timeout=30)
        return True
    except (OSError, FileNotFoundError, subprocess.TimeoutExpired):
        return False


def speak(text):
    """Convert text to speech and play immediately (blocking)."""
    if not text:
        return
    if shutil.which("piper") and _speak_piper(text, _current_voice):
        return
    if shutil.which("espeak-ng") and _speak_espeak(text):
        return
    print(f"[MARK]: {text}")


def speak_async(text):
    """Non-blocking speech."""
    thread = threading.Thread(target=speak, args=(text,), daemon=True)
    thread.start()
    _async_threads.append(thread)
    return thread


def set_voice(voice_name):
    """Change the piper voice model."""
    global _current_voice
    onnx, config = _piper_paths(voice_name)
    if not (os.path.exists(onnx) and os.path.exists(config)):
        return {"error": f"Voice model '{voice_name}' not found in {VOICE_MODELS_DIR}"}
    _current_voice = voice_name
    return {"voice": voice_name}
