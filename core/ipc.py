"""Unix socket IPC between the Mark daemon and lightweight CLI/voice clients.

Protocol: one JSON object per line, request then response, connection closed
after each exchange. Kept simple because Mark only ever does one
query at a time.
"""
import json
import os
import socket
import threading
import time

HOME = os.path.expanduser("~")
SOCKET_PATH = os.path.join(HOME, "mark", "mark.sock")
LAST_RESPONSE_PATH = os.path.join(HOME, "mark", "logs", "last_response.json")
LAST_ALERT_PATH = os.path.join(HOME, "mark", "logs", "last_alert.json")
VISIBILITY_PATH = os.path.join(HOME, "mark", "logs", "visibility.json")


def write_visibility(state):
    """Tell the dashboard to show or hide itself: 'show' on wake word/summon,
    'hide' on 'quit'/'dismiss'. The dashboard process keeps running and its
    data timers keep refreshing either way; only the window visibility changes."""
    os.makedirs(os.path.dirname(VISIBILITY_PATH), exist_ok=True)
    try:
        with open(VISIBILITY_PATH, "w") as f:
            json.dump({"state": state, "timestamp": time.time()}, f)
    except OSError:
        pass


def read_visibility():
    try:
        with open(VISIBILITY_PATH, "r") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def write_last_response(query_text, response_text):
    """Push a query's answer to the desktop dashboard. It polls this file
    and shows it inline, so nothing ever has to pop up a window for it."""
    os.makedirs(os.path.dirname(LAST_RESPONSE_PATH), exist_ok=True)
    try:
        with open(LAST_RESPONSE_PATH, "w") as f:
            json.dump({"query": query_text, "response": response_text, "timestamp": time.time()}, f)
    except OSError:
        pass


def read_last_response():
    try:
        with open(LAST_RESPONSE_PATH, "r") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def write_alert(category, text):
    """Push a proactive alert (breaking news, market move, SIEM critical) to
    the dashboard's alert banner."""
    os.makedirs(os.path.dirname(LAST_ALERT_PATH), exist_ok=True)
    try:
        with open(LAST_ALERT_PATH, "w") as f:
            json.dump({"category": category, "text": text, "timestamp": time.time()}, f)
    except OSError:
        pass


def read_alert():
    try:
        with open(LAST_ALERT_PATH, "r") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def is_daemon_running():
    """Check whether the Mark daemon is listening on the IPC socket."""
    if not os.path.exists(SOCKET_PATH):
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(2)
            sock.connect(SOCKET_PATH)
        return True
    except OSError:
        return False


def send_request(request, timeout=60):
    """Send a request dict to the daemon and return its response dict, or None on failure."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect(SOCKET_PATH)
            sock.sendall((json.dumps(request) + "\n").encode("utf-8"))
            sock.shutdown(socket.SHUT_WR)
            chunks = []
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
        raw = b"".join(chunks).decode("utf-8").strip()
        if not raw:
            return None
        return json.loads(raw)
    except (OSError, json.JSONDecodeError):
        return None


class IpcServer:
    """Background Unix socket server. handler(request_dict) -> response_dict."""

    def __init__(self, handler, socket_path=SOCKET_PATH):
        self.handler = handler
        self.socket_path = socket_path
        self._stop = threading.Event()
        self._thread = None
        self._server_sock = None

    def _serve_one(self, conn):
        try:
            with conn:
                conn.settimeout(60)
                data = b""
                while b"\n" not in data:
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    data += chunk
                if not data.strip():
                    return
                try:
                    request = json.loads(data.decode("utf-8").strip())
                except json.JSONDecodeError:
                    response = {"error": "invalid JSON request"}
                else:
                    try:
                        response = self.handler(request)
                    except Exception as e:
                        response = {"error": f"handler failed: {e}"}
                conn.sendall((json.dumps(response, default=str) + "\n").encode("utf-8"))
        except OSError:
            pass

    def _loop(self):
        while not self._stop.is_set():
            try:
                self._server_sock.settimeout(1)
                conn, _ = self._server_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._serve_one, args=(conn,), daemon=True).start()

    def start(self):
        if os.path.exists(self.socket_path):
            try:
                os.remove(self.socket_path)
            except OSError:
                pass
        os.makedirs(os.path.dirname(self.socket_path), exist_ok=True)
        self._server_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server_sock.bind(self.socket_path)
        self._server_sock.listen(5)
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return self._thread

    def stop(self):
        self._stop.set()
        if self._server_sock:
            try:
                self._server_sock.close()
            except OSError:
                pass
        if os.path.exists(self.socket_path):
            try:
                os.remove(self.socket_path)
            except OSError:
                pass
