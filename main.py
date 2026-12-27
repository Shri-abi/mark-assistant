#!/usr/bin/env python3
"""Mark: main orchestrator.

Two modes:
  python3 main.py            foreground: startup banner + interactive terminal loop.
  python3 main.py --daemon   headless background service: pollers, wake word, and an
                              IPC socket for ask.py / the wake word pipeline. No TTY,
                              no terminal prompt; answers and alerts are pushed to the
                              permanent desktop dashboard (gui/desktop_dashboard.py),
                              which polls and displays them in place. Nothing pops up.
"""
import json
import os
import signal
import sys
import threading

from rich.console import Console

import startup
from core.brain import Brain
from core import memory, router, formatter, ipc
from tools import news, stocks, siem
from voice import tts, stt, wakeword

console = Console()
HOME = os.path.expanduser("~")
CONFIG_PATH = os.path.join(HOME, "mark", "config.json")

_voice_enabled = True
_last_siem_critical_ids = set()
QUIT_WORDS = {"quit", "exit", "dismiss", "close", "go away", "hide"}


def load_config():
    try:
        with open(CONFIG_PATH, "r") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        console.print(f"[red]Failed to load config.json: {e}. Using defaults.[/red]")
        return {"assistant_name": "Mark", "user_name": "there", "voice_enabled": True, "safe_mode": True}


def save_config(config):
    try:
        with open(CONFIG_PATH, "w") as f:
            json.dump(config, f, indent=2)
    except OSError as e:
        console.print(f"[red]Failed to save config.json: {e}[/red]")


def process_query(text, brain, voice_enabled=True, push_to_dashboard=True, print_console=False):
    """Route a query and push the answer into the permanent desktop dashboard.

    Shared by the interactive loop, the IPC handler, and the wake word callback.
    Nothing opens; the dashboard polls last_response.json and updates in place.
    """
    intent = router.detect_intent(text)
    try:
        result = router.route(text, brain)
    except Exception as e:
        result = f"Something went wrong handling that: {e}"

    result_text = result if isinstance(result, str) else formatter.to_lines(result)[0]

    if print_console:
        console.print(f"[bold green]MARK[/bold green] > {result}")

    if push_to_dashboard:
        ipc.write_last_response(text, result_text)

    memory.add_exchange(text, result_text)

    if voice_enabled:
        tts.speak_async(result_text)

    return result


def news_alert_callback(headlines):
    for h in headlines[:3]:
        console.print(f"[bold yellow]⚠ BREAKING:[/bold yellow] {h['title']} ({h['source']})")
        ipc.write_alert("news", f"{h['title']} ({h['source']})")


def stocks_alert_callback(moved):
    for q in moved:
        direction = "up" if q["change_pct"] >= 0 else "down"
        color = "green" if q["change_pct"] >= 0 else "red"
        console.print(f"[bold {color}]⚠ MARKET ALERT:[/bold {color}] {q['symbol']} is {direction} {q['change_pct']:+.2f}%")
        ipc.write_alert("stocks", f"{q['symbol']} {direction} {q['change_pct']:+.2f}%")


def siem_poll_loop(config, brain, stop_event):
    global _last_siem_critical_ids
    interval = 30
    while not stop_event.is_set():
        try:
            alerts = siem.get_alerts(limit=10, severity="critical")
            items = alerts if isinstance(alerts, list) else alerts.get("alerts", []) if isinstance(alerts, dict) else []
            for alert in items:
                alert_id = str(alert.get("id", alert))
                if alert_id not in _last_siem_critical_ids:
                    _last_siem_critical_ids.add(alert_id)
                    description = alert.get("description", "") if isinstance(alert, dict) else str(alert)
                    console.print(f"[bold red]⚠ CRITICAL SIEM ALERT:[/bold red] {alert}")
                    ipc.write_alert("siem", description)
                    if _voice_enabled:
                        tts.speak_async(f"Critical alert. {description}")
        except Exception:
            pass
        stop_event.wait(interval)


def handle_command(text, brain, config):
    """Handle always-available terminal commands; return True if handled."""
    global _voice_enabled
    text_lower = text.strip().lower()

    if text_lower in ("quit", "exit"):
        console.print("[bold cyan]Saving session and shutting down. Goodbye.[/bold cyan]")
        memory.save_session()
        sys.exit(0)

    if text_lower == "help":
        router.show_help()
        return True

    if text_lower == "status":
        from tools import system as sys_tool
        status = sys_tool.get_full_status()
        console.print(json.dumps(status, indent=2, default=str))
        return True

    if text_lower == "voice on":
        _voice_enabled = True
        console.print("[green]Voice output enabled.[/green]")
        return True

    if text_lower == "voice off":
        _voice_enabled = False
        console.print("[yellow]Voice output disabled.[/yellow]")
        return True

    if text_lower == "safe mode on":
        config["safe_mode"] = True
        save_config(config)
        console.print("[green]Safe mode enabled.[/green]")
        return True

    if text_lower == "safe mode off":
        config["safe_mode"] = False
        save_config(config)
        console.print("[yellow]Safe mode disabled. Active scans will not require confirmation.[/yellow]")
        return True

    return False


def main_loop(config, brain):
    console.print("\n[dim]Type your command, or use the desktop summon box (ask.py).[/dim]\n")
    while True:
        try:
            text = console.input("[bold cyan]You[/bold cyan] > ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[bold cyan]Saving session and shutting down. Goodbye.[/bold cyan]")
            memory.save_session()
            break

        if not text:
            continue
        if handle_command(text, brain, config):
            continue
        process_query(text, brain, voice_enabled=_voice_enabled, push_to_dashboard=True, print_console=True)


def start_background_services(config, brain, stop_event):
    """Start news/stocks/SIEM pollers and wake word detection. Shared by both modes."""
    news.start_auto_refresh(interval_seconds=300)
    news.set_alert_callback(news_alert_callback)

    stocks.start_auto_refresh(interval_seconds=60, on_alert=stocks_alert_callback)

    siem_thread = threading.Thread(target=siem_poll_loop, args=(config, brain, stop_event), daemon=True)
    siem_thread.start()

    def on_wake():
        ipc.write_visibility("show")
        if _voice_enabled:
            tts.speak_async("Yes?")
        spoken_text = stt.listen_once(duration=5)
        if not spoken_text or spoken_text.startswith("[STT error"):
            return
        if spoken_text.strip().lower() in QUIT_WORDS:
            ipc.write_visibility("hide")
            return
        process_query(spoken_text, brain, voice_enabled=_voice_enabled, push_to_dashboard=True)

    wakeword.start_detection(on_wake)


def stop_background_services():
    news.stop_auto_refresh()
    stocks.stop_auto_refresh()
    wakeword.stop_detection()


def run_daemon():
    """Headless background service: no banner, no terminal prompt, no TTY assumptions."""
    global _voice_enabled
    config = load_config()
    _voice_enabled = config.get("voice_enabled", True)
    brain = Brain(config)

    console.print("[dim]Mark daemon starting...[/dim]")
    if not brain.is_ollama_running():
        brain.start_ollama_if_needed()

    stop_event = threading.Event()
    start_background_services(config, brain, stop_event)

    def ipc_handler(request):
        if request.get("cmd") != "query":
            return {"error": "unknown command"}
        text = request.get("text", "").strip()
        if not text:
            return {"error": "empty query"}
        result = process_query(text, brain, voice_enabled=_voice_enabled, push_to_dashboard=True)
        preview = result if isinstance(result, str) else "card shown"
        return {"ok": True, "preview": preview[:200]}

    server = ipc.IpcServer(ipc_handler)
    server.start()
    console.print(f"[green]Mark daemon listening on {ipc.SOCKET_PATH}[/green]")

    def handle_signal(signum, frame):
        stop_event.set()
        server.stop()
        stop_background_services()
        sys.exit(0)

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    stop_event.wait()


def run_foreground():
    global _voice_enabled
    config = load_config()
    _voice_enabled = config.get("voice_enabled", True)

    brain = Brain(config)
    console.print("[dim]Checking Ollama...[/dim]")
    if not brain.is_ollama_running():
        console.print("[yellow]Ollama not running, attempting to start it...[/yellow]")
        if not brain.start_ollama_if_needed():
            console.print("[red]Could not start Ollama. General conversation will be unavailable until it's running.[/red]")

    if config.get("startup_greeting", True):
        startup.run_startup()

    stop_event = threading.Event()
    start_background_services(config, brain, stop_event)

    try:
        main_loop(config, brain)
    finally:
        stop_event.set()
        stop_background_services()


if __name__ == "__main__":
    if "--daemon" in sys.argv:
        run_daemon()
    else:
        run_foreground()
