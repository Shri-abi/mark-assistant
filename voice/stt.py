"""Speech-to-text for Mark using faster-whisper."""
import os
import tempfile
import threading
import time

try:
    import numpy as np
except ImportError as e:
    raise ImportError(f"Missing dependency 'numpy': {e}. Run: pip install numpy")

_model = None
_model_lock = threading.Lock()
_stop_listening = threading.Event()


def load_model(size="base"):
    """Load the faster-whisper model (cached after first load)."""
    global _model
    with _model_lock:
        if _model is not None:
            return _model
        try:
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise ImportError(f"Missing dependency 'faster-whisper': {e}. Run: pip install faster-whisper")
        _model = WhisperModel(size, device="cpu", compute_type="int8")
        return _model


def transcribe(audio_file):
    """Transcribe an audio file to text."""
    model = load_model()
    try:
        segments, _ = model.transcribe(audio_file, language="en")
        return " ".join(segment.text.strip() for segment in segments)
    except Exception as e:
        return f"[STT error: {e}]"


def listen_once(duration=5):
    """Record audio for N seconds and transcribe it."""
    try:
        import sounddevice as sd
        import soundfile as sf
    except ImportError as e:
        return f"[STT error: missing audio dependency: {e}]"

    try:
        sample_rate = int(sd.query_devices(kind="input")["default_samplerate"])
    except Exception:
        sample_rate = 16000
    try:
        recording = sd.rec(int(duration * sample_rate), samplerate=sample_rate, channels=1, dtype="float32")
        sd.wait()
    except Exception as e:
        return f"[STT error: microphone capture failed: {e}]"

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        sf.write(tmp_path, recording, sample_rate)
        text = transcribe(tmp_path)
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
    return text


def listen_continuous(callback, chunk_duration=5):
    """Continuously listen and transcribe, invoking callback(text) for each chunk.

    Returns the background thread; call stop_continuous() to end it.
    """
    _stop_listening.clear()

    def _loop():
        while not _stop_listening.is_set():
            text = listen_once(duration=chunk_duration)
            if text and not text.startswith("[STT error"):
                callback(text)

    thread = threading.Thread(target=_loop, daemon=True)
    thread.start()
    return thread


def stop_continuous():
    _stop_listening.set()
