#!/usr/bin/env python3
"""Show or hide Mark. Calling it makes the dashboard appear, saying
"quit"/"exit"/"dismiss" makes it go away. Never opens a new window; the
permanent dashboard process (gui/desktop_dashboard.py) just shows/hides
and polls last_response.json for the answer.

Usage:
    python3 ask.py                  just shows the dashboard
    python3 ask.py "what's the weather"   shows it and asks the question
    python3 ask.py quit              hides the dashboard
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from core import ipc  # noqa: E402

QUIT_WORDS = {"quit", "exit", "dismiss", "close", "go away", "hide"}


def _compute_locally(text):
    config_path = os.path.join(ROOT, "config.json")
    try:
        with open(config_path) as f:
            config = json.load(f)
    except (OSError, json.JSONDecodeError):
        config = {}
    from core.brain import Brain
    from core import router, formatter

    brain = Brain(config)
    try:
        result = router.route(text, brain)
    except Exception as e:
        result = f"Something went wrong: {e}"
    result_text = result if isinstance(result, str) else formatter.to_lines(result)[0]
    ipc.write_last_response(text, result_text)


def ask(text):
    """Send a question to the running daemon, or compute locally if it's not up."""
    if ipc.is_daemon_running():
        response = ipc.send_request({"cmd": "query", "text": text}, timeout=60)
        if response is not None:
            return
    _compute_locally(text)


def main():
    if len(sys.argv) > 1:
        text = " ".join(sys.argv[1:]).strip()
        if text.lower() in QUIT_WORDS:
            ipc.write_visibility("hide")
            return
        ipc.write_visibility("show")
        ask(text)
    else:
        ipc.write_visibility("show")


if __name__ == "__main__":
    main()
