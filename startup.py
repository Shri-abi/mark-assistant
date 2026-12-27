"""Mark startup sequence: banner, greeting, dashboard, breaking news."""
import json
import os
from datetime import datetime

from rich.console import Console
from rich.columns import Columns
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from tools import weather, siem, system, stocks, news

console = Console()

BANNER = r"""
███╗   ███╗ █████╗ ██████╗ ██╗  ██╗
████╗ ████║██╔══██╗██╔══██╗██║ ██╔╝
██╔████╔██║███████║██████╔╝█████╔╝
██║╚██╔╝██║██╔══██║██╔══██╗██╔═██╗
██║ ╚═╝ ██║██║  ██║██║  ██║██║  ██╗
╚═╝     ╚═╝╚═╝  ╚═╝╚═╝  ╚═╝╚═╝  ╚═╝
Personal AI Assistant · Kali Linux
"""

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

NEWS_CATEGORY_COLORS = {
    "general": "cyan",
    "political": "magenta",
    "war": "red",
    "security": "bright_red",
    "tech": "blue",
}


def _load_config():
    try:
        with open(CONFIG_PATH, "r") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {"user_name": "there"}


def time_aware_greeting(user_name="there"):
    hour = datetime.now().hour
    if 5 <= hour < 12:
        return f"Good morning, {user_name}."
    if 12 <= hour < 17:
        return f"Good afternoon, {user_name}."
    if 17 <= hour < 21:
        return f"Good evening, {user_name}."
    return f"Working late again, {user_name}."


def _weather_panel():
    w = weather.get_weather()
    if w.get("error"):
        return Panel(Text(f"Unavailable: {w['error']}", style="yellow"), title="WEATHER", border_style="blue")
    body = Text()
    body.append(f"{w['temp_f']}°F {w['conditions']}\n", style="bold green")
    body.append(f"Humidity {w['humidity']}%\n")
    body.append(f"Wind {w['wind_mph']}mph\n")
    body.append(f"{w['location']}", style="dim")
    return Panel(body, title="WEATHER", border_style="blue")


def _siem_panel():
    stats = siem.get_stats()
    if isinstance(stats, dict) and stats.get("error"):
        return Panel(Text(f"Unavailable: {stats['error']}", style="yellow"), title="SIEM LAB STATUS", border_style="red")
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
    return Panel(body, title="SIEM LAB STATUS", border_style="red")


def _system_panel():
    cpu = system.get_cpu()
    ram = system.get_ram()
    disk = system.get_disk()
    uptime = system.get_uptime()
    disk_pct = disk["partitions"][0]["usage_pct"] if disk["partitions"] else 0
    body = Text()
    body.append(f"CPU  {cpu['usage_pct']}%\n")
    body.append(f"RAM  {ram['usage_pct']}%\n")
    body.append(f"Disk {disk_pct}%\n")
    body.append(f"Up {uptime}", style="dim")
    return Panel(body, title="SYSTEM", border_style="cyan")


def _markets_panel():
    spy = stocks.get_quote("SPY")
    nvda = stocks.get_quote("NVDA")
    btc = stocks.get_quote("BTC-USD")
    gold = stocks.get_quote("GC=F")

    def line(label, q):
        if q.get("error") or q.get("price") is None:
            return f"{label}  N/A\n"
        arrow = "▲" if q["change_pct"] >= 0 else "▼"
        return f"{label:<5} ${q['price']} {q['change_pct']:+.2f}% {arrow}\n"

    body = Text()
    for label, q in [("SPY", spy), ("NVDA", nvda), ("BTC", btc), ("Gold", gold)]:
        body.append(line(label, q))
    return Panel(body, title="MARKETS", border_style="green")


def _breaking_news():
    table = Table(title="BREAKING NEWS", show_header=False, box=None)
    table.add_column("Badge", width=12)
    table.add_column("Headline")
    table.add_column("Meta", justify="right")
    for category in ["general", "political", "war", "security", "tech"]:
        items = news.get_headlines(category=category, limit=2)
        for item in items:
            color = NEWS_CATEGORY_COLORS.get(category, "white")
            table.add_row(
                Text(f"[{category.upper()}]", style=f"bold {color}"),
                item["title"],
                f"{item['source']} · {item['time_ago']}",
            )
    return table


def run_startup():
    """Run the full login welcome sequence. Returns nothing, prints to console."""
    config = _load_config()
    user_name = config.get("user_name", "there")

    console.clear()
    console.print(BANNER, style="bold cyan")
    console.print(time_aware_greeting(user_name), style="bold white")
    console.print()

    console.print("Gathering live status...", style="dim")
    news.refresh_all()

    panels = Columns([_weather_panel(), _siem_panel(), _system_panel(), _markets_panel()], equal=True, expand=True)
    console.print(panels)
    console.print()
    console.print(_breaking_news())
    console.print()
    console.print(f"Systems online. How can I help you today, {user_name}?", style="bold green")
    console.print("Say 'news' · 'stocks' · 'threats' · 'scan' · 'help' or ask me anything.", style="dim")


if __name__ == "__main__":
    run_startup()
