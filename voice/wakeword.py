"""Wake word detection for Mark: openWakeWord primary, keyboard-Enter fallback."""
import json
import os
import threading
import time

HOME = os.path.expanduser("~")
CONFIG_PATH = os.path.join(HOME, "mark", "config.json")
CUSTOM_MODEL_PATH = os.path.join(HOME, "mark", "voice", "models", "hey_mark.onnx")

DETECTION_THRESHOLD = 0.4
DETECTION_COOLDOWN_SECONDS = 2.0

_stop_event = threading.Event()
_detection_thread = None
_wake_word = "hey mark"
_last_trigger_time = 0.0


def _load_config():
    try:
        with open(CONFIG_PATH, "r") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def set_wake_word(word):
    """Update the active wake word, syncing with config.json."""
    global _wake_word
    _wake_word = word.lower()
    config = _load_config()
    config["wake_word"] = _wake_word
    try:
        with open(CONFIG_PATH, "w") as f:
            json.dump(config, f, indent=2)
    except OSError:
        pass
    return _wake_word


def _has_microphone():
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        return any(d.get("max_input_channels", 0) > 0 for d in devices)
    except Exception:
        return False


def _device_input_samplerate():
    try:
        import sounddevice as sd
        return int(sd.query_devices(kind="input")["default_samplerate"])
    except Exception:
        return 16000


def _resample_to_16k(audio, orig_sr):
    """Simple resampler, good enough for wake word feature extraction,
    no extra dependencies (most onboard mics only support 44100/48000 natively)."""
    import numpy as np

    if orig_sr == 16000:
        return audio
    duration = len(audio) / orig_sr
    target_len = int(duration * 16000)
    x_old = np.linspace(0, duration, num=len(audio))
    x_new = np.linspace(0, duration, num=target_len)
    return np.interp(x_new, x_old, audio).astype(audio.dtype)


def _openwakeword_loop(callback):
    global _last_trigger_time
    try:
        import sounddevice as sd
        import openwakeword
        from openwakeword.model import Model
    except ImportError:
        return False

    try:
        model_path = CUSTOM_MODEL_PATH if os.path.exists(CUSTOM_MODEL_PATH) else os.path.join(
            os.path.dirname(openwakeword.__file__), "resources", "models", "hey_jarvis_v0.1.onnx"
        )
        oww_model = Model(wakeword_model_paths=[model_path])
    except Exception as e:
        print(f"[MARK] Failed to load wake word model: {e}")
        return False

    capture_rate = _device_input_samplerate()
    chunk_size = int(capture_rate * 0.08)  # ~80ms chunks, resampled to 16kHz blocks of ~1280

    def audio_callback(indata, frames, time_info, status):
        global _last_trigger_time
        if _stop_event.is_set():
            raise sd.CallbackStop
        audio_chunk = (indata[:, 0] * 32767).astype("int16")
        audio_chunk = _resample_to_16k(audio_chunk, capture_rate)
        prediction = oww_model.predict(audio_chunk)
        for _, score in prediction.items():
            if score > DETECTION_THRESHOLD:
                now = time.time()
                if now - _last_trigger_time > DETECTION_COOLDOWN_SECONDS:
                    _last_trigger_time = now
                    callback()

    try:
        with sd.InputStream(
            samplerate=capture_rate, channels=1, blocksize=chunk_size, callback=audio_callback
        ):
            while not _stop_event.is_set():
                sd.sleep(100)
        return True
    except Exception:
        return False


def _keyboard_fallback_loop(callback):
    print(f"[MARK] No wake word engine available. Press Enter to activate {_wake_word!r}.")
    while not _stop_event.is_set():
        try:
            input()
        except (EOFError, KeyboardInterrupt):
            break
        if _stop_event.is_set():
            break
        callback()


def start_detection(callback):
    """Start a background thread listening for the wake word. Calls callback() on detection."""
    global _detection_thread
    _stop_event.clear()

    config = _load_config()
    set_wake_word(config.get("wake_word", "hey mark"))

    def _run():
        if _has_microphone():
            success = _openwakeword_loop(callback)
            if success:
                return
        _keyboard_fallback_loop(callback)

    _detection_thread = threading.Thread(target=_run, daemon=True)
    _detection_thread.start()
    return _detection_thread


def stop_detection():
    """Stop the wake word detection thread."""
    _stop_event.set()
