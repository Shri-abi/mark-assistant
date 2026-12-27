"""Intent router: keyword matching with Ollama fallback for ambiguous queries."""
import json
import os
import re

from rich.console import Console
from rich.table import Table

from tools import news, stocks, weather, siem, cyber, system

HOME = os.path.expanduser("~")
CONFIG_PATH = os.path.join(HOME, "mark", "config.json")
console = Console()

INTENT_KEYWORDS = {
    "NEWS": ["news", "headlines", "latest", "war news", "political",
             "what's happening", "breaking"],
    "STOCKS": ["stock", "market", "price", "gold", "silver", "bitcoin", "crypto",
               "nasdaq", "sp500", "nvda", "aapl", "how is", "trading"],
    "WEATHER": ["weather", "temperature", "rain", "forecast", "hot", "cold",
                "humidity", "wind"],
    "SIEM": ["siem", "threat", "alert", "attack", "malicious", "security briefing",
             "anomaly", "intrusion", "breach"],
    "CYBER": ["scan", "nmap", "port", "vulnerability", "exploit", "hash", "crack",
              "capture traffic", "analyze log", "cve", "pentest", "recon",
              "gobuster", "whatweb", "ssl", "report"],
    "SYSTEM": ["cpu", "memory", "ram", "disk", "uptime", "process", "system status",
               "network stats", "how much ram", "storage"],
    "HELP": ["help", "what can you do", "commands", "capabilities"],
}

NAME_CHANGE_PATTERN = re.compile(r"change (?:your )?name to (.+)", re.IGNORECASE)

HELP_TEXT = """
Mark: available Commands

NEWS        news | what's the latest news | war news | political news |
            security news | search news [query] | summarize today's news
STOCKS      stocks | gold price | silver price | bitcoin | crypto |
            how is NVDA doing | market summary | market overview
WEATHER     weather | weather forecast | will it rain today
SIEM        siem status | show threats | show critical alerts | security briefing |
            is [IP] in my SIEM | show anomalies | siem health
CYBER       scan [target] | what ports are open on [target] | find devices on my network |
            check if [IP] is malicious | crack this hash [hash] | analyze [logfile] |
            capture traffic for [N] seconds | search exploits for [software] |
            what CVEs affect [service] [version] | check security headers for [url] |
            generate a security report | check my auth log | what threats are in my SIEM
SYSTEM      system status | cpu usage | memory | disk space | network stats |
            what processes are running | uptime
OTHER       help | quit/exit | status | change name to [X] | voice on/off | safe mode on/off
"""


def _load_config():
    try:
        with open(CONFIG_PATH, "r") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def detect_intent(text):
    """Return the matched intent name, or None if no keyword matched."""
    text_lower = text.lower()
    if NAME_CHANGE_PATTERN.search(text):
        return "NAME_CHANGE"
    for intent, keywords in INTENT_KEYWORDS.items():
        if any(kw in text_lower for kw in keywords):
            return intent
    return None


def _extract_target(text, prefixes):
    text_lower = text.lower()
    for prefix in prefixes:
        if prefix in text_lower:
            idx = text_lower.index(prefix) + len(prefix)
            target = text[idx:].strip()
            if target:
                return target
    words = text.split()
    return words[-1] if words else ""


def _handle_name_change(text):
    match = NAME_CHANGE_PATTERN.search(text)
    new_name = match.group(1).strip().rstrip(".!?")
    config = _load_config()
    config["assistant_name"] = new_name.capitalize()
    config["wake_word"] = f"hey {new_name.lower()}"
    try:
        with open(CONFIG_PATH, "w") as f:
            json.dump(config, f, indent=2)
    except OSError as e:
        return f"Failed to update config: {e}"
    return f"Understood. I'll respond to '{new_name.capitalize()}' from now on."


def _handle_news(text, brain):
    text_lower = text.lower()
    if "war" in text_lower:
        headlines = news.get_war_updates()
    elif "political" in text_lower:
        headlines = news.get_political_updates()
    elif "security" in text_lower:
        headlines = news.get_headlines(category="security", limit=5)
    elif "search news" in text_lower:
        query = text_lower.split("search news", 1)[1].strip()
        headlines = news.search_news(query)
    elif "summarize" in text_lower:
        headlines = news.get_headlines(limit=15)
        summary = news.summarize_with_ai(headlines, brain)
        return summary
    else:
        headlines = []
        for cat in ["general", "political", "war", "security", "tech"]:
            headlines.extend(news.get_headlines(category=cat, limit=5))
    console.print(news.format_table(headlines))
    return headlines


def _handle_stocks(text, brain):
    text_lower = text.lower()
    if "gold" in text_lower or "silver" in text_lower:
        metals = stocks.get_metals()
        console.print(stocks.format_table(metals, title="Metals"))
        return list(metals.values())
    if "bitcoin" in text_lower or "crypto" in text_lower:
        crypto = stocks.get_crypto()
        console.print(stocks.format_table(crypto, title="Crypto"))
        return list(crypto.values())
    if "market summary" in text_lower or "market overview" in text_lower and "summary" in text_lower:
        return stocks.get_market_summary(brain)
    if "how is" in text_lower:
        words = text.split()
        symbol = words[-1].upper().rstrip("?.!")
        quote = stocks.get_quote(symbol)
        if quote.get("error"):
            return quote["error"]
        arrow = "up" if quote["change_pct"] >= 0 else "down"
        return f"{symbol} is at ${quote['price']}, {arrow} {quote['change_pct']:+.2f}% today."
    all_stocks = stocks.get_all_stocks()
    console.print(stocks.format_table(all_stocks, title="Markets"))
    return list(all_stocks.values())


def _handle_weather(text):
    text_lower = text.lower()
    if "forecast" in text_lower:
        result = weather.get_forecast()
        if result.get("error"):
            return result["error"]
        lines = [f"{d['date']}: {d['conditions']}, high {d['max_temp_f']}F / low {d['min_temp_f']}F" for d in result["forecast"]]
        return "Forecast:\n" + "\n".join(lines)
    if "rain" in text_lower:
        result = weather.get_weather()
        if result.get("error"):
            return result["error"]
        return f"Currently {result['conditions']} in {result['location']}. {'Rain looks likely.' if 'rain' in result['conditions'].lower() else 'No rain expected right now.'}"
    result = weather.get_weather()
    if result.get("error"):
        return result["error"]
    return (f"{result['temp_f']}°F and {result['conditions']} in {result['location']}. "
            f"Feels like {result['feels_like']}°F, humidity {result['humidity']}%, wind {result['wind_mph']}mph.")


def _handle_siem(text, brain):
    text_lower = text.lower()
    if "is" in text_lower and "in my siem" in text_lower:
        ip_match = re.search(r"(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})", text)
        if ip_match:
            result = siem.is_ip_in_siem(ip_match.group(1))
            if result.get("error"):
                return result["error"]
            return f"{ip_match.group(1)} {'has' if result['found'] else 'has no'} alerts in SIEM Lab."
    if "critical" in text_lower:
        return siem.get_alerts(severity="critical")
    if "anomal" in text_lower:
        return siem.get_anomalies()
    if "health" in text_lower:
        return siem.get_health()
    if "briefing" in text_lower:
        briefing = siem.get_full_briefing()
        return brain.summarize(briefing, "Give the user a concise security briefing: key stats, top threats, and any critical alerts.")
    if "threat" in text_lower:
        return siem.get_top_threats()
    return siem.get_stats()


def _handle_cyber(text):
    text_lower = text.lower()
    ip_match = re.search(r"(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}(?:/\d{1,2})?)", text)
    if "find devices" in text_lower or "devices on my network" in text_lower:
        return cyber.ping_sweep("192.168.1.0/24")
    if "ports are open" in text_lower or text_lower.startswith("port scan"):
        target = ip_match.group(1) if ip_match else _extract_target(text, ["on "])
        return cyber.port_scan(target)
    if "malicious" in text_lower and ip_match:
        return cyber.check_ip_reputation(ip_match.group(1))
    if "crack this hash" in text_lower or text_lower.startswith("crack hash"):
        hash_value = _extract_target(text, ["crack this hash", "crack hash"])
        identity = cyber.identify_hash(hash_value)
        crack_result = cyber.crack_hash(hash_value)
        return {"identity": identity, "crack_result": crack_result}
    if text_lower.startswith("analyze"):
        path = _extract_target(text, ["analyze"])
        return cyber.analyze_log(path)
    if "capture traffic" in text_lower:
        duration_match = re.search(r"(\d+)\s*seconds?", text_lower)
        duration = int(duration_match.group(1)) if duration_match else 30
        return cyber.capture_traffic(duration=duration)
    if "search exploits" in text_lower:
        term = _extract_target(text, ["search exploits for"])
        return cyber.searchsploit_query(term)
    if "cve" in text_lower and "affect" in text_lower:
        words = text.split()
        service, version = (words[-2], words[-1]) if len(words) >= 2 else ("", "")
        return cyber.search_cve(service, version)
    if "security headers" in text_lower:
        url = _extract_target(text, ["security headers for"])
        return cyber.check_security_headers(url)
    if "security report" in text_lower:
        timeline = cyber.show_session_timeline()
        return cyber.save_markdown_report({"session": timeline}, "security_report")
    if "auth log" in text_lower:
        return cyber.parse_auth_log()
    if "what threats" in text_lower and "siem" in text_lower and ip_match:
        return cyber.correlate_with_siem(ip_match.group(1))
    if text_lower.startswith("scan"):
        target = ip_match.group(1) if ip_match else _extract_target(text, ["scan"])
        return cyber.nmap_scan(target)
    return {"error": "I couldn't determine which cyber tool to use. Try 'scan [target]' or 'help'."}


def _handle_system(text):
    text_lower = text.lower()
    if "cpu" in text_lower:
        return system.get_cpu()
    if "memory" in text_lower or "ram" in text_lower:
        return system.get_ram()
    if "disk" in text_lower or "storage" in text_lower:
        return system.get_disk()
    if "network" in text_lower:
        return system.get_network()
    if "process" in text_lower:
        return system.get_processes()
    if "uptime" in text_lower:
        return {"uptime": system.get_uptime()}
    return system.get_full_status()


def show_help():
    console.print(HELP_TEXT)
    return "There you go."


def route(text, brain):
    """Detect intent and dispatch to the appropriate tool, returning a response string or dict."""
    intent = detect_intent(text)

    if intent == "NAME_CHANGE":
        return _handle_name_change(text)
    if intent == "HELP":
        return show_help()
    if intent == "NEWS":
        return _handle_news(text, brain)
    if intent == "STOCKS":
        return _handle_stocks(text, brain)
    if intent == "WEATHER":
        return _handle_weather(text)
    if intent == "SIEM":
        return _handle_siem(text, brain)
    if intent == "CYBER":
        return _handle_cyber(text)
    if intent == "SYSTEM":
        return _handle_system(text)

    return brain.ask(text)
