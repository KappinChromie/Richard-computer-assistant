"""The offline speech model (wake word, "stop", offline speech-to-text): loaded once, shared by everyone."""
import sys
import threading

from . import paths

_lock = threading.Lock()
_model = None


def load(cfg):
    global _model
    with _lock:
        if _model is None:
            from vosk import Model, SetLogLevel
            SetLogLevel(-1)
            path = paths.model_dir(cfg["wake"]["model_path"])
            if not path.exists():
                sys.exit(f"Speech model not found at {path}. See the README (Building from source).")
            _model = Model(str(path))
        return _model


def knows(word: str, cfg) -> bool:
    """Is the word in the model's vocabulary (so it can be a wake word)?"""
    import vosk
    return vosk._c.vosk_model_find_word(load(cfg)._handle, word.encode()) >= 0
