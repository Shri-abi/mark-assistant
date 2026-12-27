"""Mark's memory: session history, preferences, and remembered facts."""
import json
import os
import threading
from datetime import datetime

HOME = os.path.expanduser("~")
MARK_DIR = os.path.join(HOME, "mark")
MEMORY_DIR = os.path.join(MARK_DIR, "memory")
SESSIONS_DIR = os.path.join(MARK_DIR, "logs", "sessions")
PREFERENCES_FILE = os.path.join(MEMORY_DIR, "preferences.json")
FACTS_FILE = os.path.join(MEMORY_DIR, "facts.json")

os.makedirs(MEMORY_DIR, exist_ok=True)
os.makedirs(SESSIONS_DIR, exist_ok=True)

_lock = threading.Lock()
_history = []
MAX_HISTORY = 20


def _read_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return default


def _write_json(path, data):
    try:
        with open(path, "w") as f:
            json.dump(data, f, indent=2)
    except OSError as e:
        print(f"[MARK] Failed to write {path}: {e}")


def add_exchange(user_input, mark_response):
    """Save a user/Mark exchange to in-memory session history."""
    with _lock:
        _history.append({
            "timestamp": datetime.now().isoformat(),
            "user": user_input,
            "mark": mark_response,
        })
        if len(_history) > MAX_HISTORY:
            del _history[: len(_history) - MAX_HISTORY]


def get_history(last_n=10):
    """Return the last N exchanges."""
    with _lock:
        return list(_history[-last_n:])


def save_session():
    """Persist the current session history to logs/sessions/<date>.json."""
    date_str = datetime.now().strftime("%Y-%m-%d")
    path = os.path.join(SESSIONS_DIR, f"{date_str}.json")
    with _lock:
        existing = _read_json(path, [])
        existing.extend(_history)
        _write_json(path, existing)
    return path


def load_preferences():
    """Load the user's saved preferences dict."""
    return _read_json(PREFERENCES_FILE, {})


def save_preference(key, value):
    """Save a single preference key/value."""
    prefs = load_preferences()
    prefs[key] = value
    _write_json(PREFERENCES_FILE, prefs)


def remember(fact):
    """Save a fact the user told Mark, with timestamp."""
    facts = _read_json(FACTS_FILE, [])
    facts.append({
        "fact": fact,
        "timestamp": datetime.now().isoformat(),
    })
    _write_json(FACTS_FILE, facts)


def recall(query):
    """Search saved facts for a query substring (case-insensitive)."""
    facts = _read_json(FACTS_FILE, [])
    query_lower = query.lower()
    return [f for f in facts if query_lower in f["fact"].lower()]
