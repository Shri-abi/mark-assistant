"""Live rich terminal dashboard for Mark."""
import threading
import time
from datetime import datetime

from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from tools import weather, siem, system, stocks, news

console = Console()

NEWS_CATEGORY_COLORS = {
    "general": "cyan",
    "political": "magenta",
    "war": "red",
    "security": "bright_red",
    "tech": "blue",
    "stocks": "green",
    "world": "white",
}

_chat_history = []
MAX_CHAT = 6
_running = threading.Event()


def add_chat(speaker, text):
    """Add an exchange line to the chat history shown at the bottom."""
    _chat_history.append((speaker, text))
    if len(_chat_history) > MAX_CHAT * 2:
        del _chat_history[: len(_chat_history) - MAX_CHAT * 2]


def _weather_panel():
    w = weather.get_weather()
    if w.get("error"):
        body = Text(f"Unavailable: {w['error']}", style="yellow")
    else:
        body = Text()
        body.append(f"{w['temp_f']}°F {w['conditions']}\n", style="bold green")
        body.append(f"Humidity {w['humidity']}%\n")
        body.append(f"Wind {w['wind_mph']}mph\n")
        body.append(f"{w['location']}", style="dim")
    return Panel(body, title="WEATHER", border_style="blue")


def _siem_panel():
    stats = siem.get_stats()
    if isinstance(stats, dict) and stats.get("error"):
        body = Text(f"Unavailable: {stats['error']}", style="yellow")
    else:
        total = stats.get("total_logs", "N/A")
        threats = stats.get("total_threats", "N/A")
        rate = stats.get("threat_rate", "N/A")
        top_threats = siem.get_top_threats(1)
        top_ip = top_threats[0]["source_ip"] if isinstance(top_threats, list) and top_threats else "N/A"
        color = "red" if (isinstance(threats, (int, float)) and threats > 0) else "green"
        body = Text()
        body.append(f"{total} logs\n")
        body.append(f"{threats} threats\n", style=color)
        body.append(f"{rate}% rate\n")
        body.append(f"Top: {top_ip}", style="dim")
    return Panel(body, title="SIEM LAB", border_style="red")


def _system_panel():
    cpu = system.get_cpu()
    ram = system.get_ram()
    disk = system.get_disk()
    uptime = system.get_uptime()

    def color_for(pct):
        if pct is None:
            return "white"
        if pct >= 85:
            return "red"
        if pct >= 60:
            return "yellow"
        return "green"

    body = Text()
    body.append(f"CPU  {cpu['usage_pct']}%\n", style=color_for(cpu["usage_pct"]))
    body.append(f"RAM  {ram['usage_pct']}%\n", style=color_for(ram["usage_pct"]))
    disk_pct = disk["partitions"][0]["usage_pct"] if disk["partitions"] else 0
    body.append(f"Disk {disk_pct}%\n", style=color_for(disk_pct))
    body.append(f"Up {uptime}", style="dim")
    return Panel(body, title="SYSTEM", border_style="cyan")


def _markets_panel():
    quotes = {}
    for sym in ["SPY", "NVDA"]:
        quotes[sym] = stocks.get_quote(sym)
    crypto = stocks.get_quote("BTC-USD")
    gold = stocks.get_quote("GC=F")

    def line(label, q):
        if q.get("error") or q.get("price") is None:
            return Text(f"{label}  N/A\n")
        color = "green" if q["change_pct"] >= 0 else "red"
        arrow = "▲" if q["change_pct"] >= 0 else "▼"
        t = Text()
        t.append(f"{label:<5}", style="bold")
        t.append(f" ${q['price']:<10}", style=color)
        t.append(f"{arrow}\n", style=color)
        return t

    body = Text()
    for label, q in [("SPY", quotes["SPY"]), ("NVDA", quotes["NVDA"]), ("BTC", crypto), ("Gold", gold)]:
        body.append(line(label, q))
    return Panel(body, title="MARKETS", border_style="green")


def _news_panel():
    table = Table(box=None, show_header=False, padding=(0, 1))
    table.add_column("Badge", width=12)
    table.add_column("Headline")
    table.add_column("Meta", justify="right")
    for category in ["security", "war", "political"]:
        items = news.get_headlines(category=category, limit=1)
        for item in items:
            color = NEWS_CATEGORY_COLORS.get(category, "white")
            badge = Text(f"[{category.upper()}]", style=f"bold {color}")
            table.add_row(badge, item["title"], f"{item['source']} · {item['time_ago']}", style="dim" if False else None)
    return Panel(table, title="BREAKING NEWS  ·  auto-refresh", border_style="yellow")


def _chat_panel():
    body = Text()
    for speaker, text in _chat_history[-MAX_CHAT:]:
        style = "bold green" if speaker == "MARK" else "bold cyan"
        body.append(f"{speaker}  >  ", style=style)
        body.append(f"{text}\n")
    body.append("─" * 60 + "\n", style="dim")
    body.append("You > _", style="bold cyan")
    return Panel(body, border_style="white")


def _header():
    now = datetime.now().strftime("%H:%M:%S")
    return Panel(
        Text(f"MARK  ·  {now}  ·  Kali", justify="center", style="bold white on blue"),
    )


def build_layout():
    layout = Layout()
    layout.split_column(
        Layout(name="header", size=3),
        Layout(name="panels", size=8),
        Layout(name="news", size=8),
        Layout(name="chat", size=10),
    )
    layout["panels"].split_row(
        Layout(name="weather"),
        Layout(name="siem"),
        Layout(name="system"),
        Layout(name="markets"),
    )
    layout["header"].update(_header())
    layout["weather"].update(_weather_panel())
    layout["siem"].update(_siem_panel())
    layout["system"].update(_system_panel())
    layout["markets"].update(_markets_panel())
    layout["news"].update(_news_panel())
    layout["chat"].update(_chat_panel())
    return layout


def run_dashboard(refresh_seconds=30):
    """Run the live-updating dashboard. Blocks until stop_dashboard() is called."""
    _running.set()
    with Live(build_layout(), console=console, screen=True, refresh_per_second=1) as live:
        last_refresh = time.time()
        while _running.is_set():
            if time.time() - last_refresh >= refresh_seconds:
                live.update(build_layout())
                last_refresh = time.time()
            else:
                layout = live.renderable
                layout["chat"].update(_chat_panel())
                layout["header"].update(_header())
                live.update(layout)
            time.sleep(1)


def stop_dashboard():
    _running.clear()
