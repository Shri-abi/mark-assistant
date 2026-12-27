"""Turns router results (strings, dicts, lists from any tool) into readable
lines for the desktop dashboard's response line and the terminal."""
import json
import textwrap

MAX_LINES = 6
WRAP_WIDTH = 44


def _wrap_text(text, max_lines=MAX_LINES):
    lines = textwrap.wrap(text, width=WRAP_WIDTH) or [text]
    if len(lines) > max_lines:
        lines = lines[: max_lines - 1] + ["…"]
    return lines


def _dict_to_lines(data):
    if data.get("error"):
        return [f"Error: {data['error']}"]
    if data.get("cancelled"):
        return [data.get("message", "Cancelled.")]

    if "temp_f" in data and "conditions" in data:
        lines = [f"{data['temp_f']}°F {data['conditions']}"]
        if "feels_like" in data:
            lines.append(f"Feels like {data['feels_like']}°F")
        if "humidity" in data or "wind_mph" in data:
            lines.append(f"Humidity {data.get('humidity', '?')}% · Wind {data.get('wind_mph', '?')}mph")
        return lines

    if "total_logs" in data:
        lines = [f"{data['total_logs']} logs · {data.get('total_threats', '?')} threats"]
        if "threat_rate" in data:
            lines.append(f"Threat rate {data['threat_rate']}%")
        if "critical_events" in data:
            lines.append(f"Critical events: {data['critical_events']}")
        return lines

    if "symbol" in data and "price" in data:
        change_pct = data.get("change_pct", 0) or 0
        arrow = "▲" if change_pct >= 0 else "▼"
        lines = [f"{data['symbol']}  ${data['price']}  {change_pct:+.2f}% {arrow}"]
        if data.get("volume"):
            lines.append(f"Volume {data['volume']}")
        return lines

    if "hosts" in data:
        hosts = data["hosts"]
        lines = [f"{len(hosts)} host(s) found"]
        for host in hosts[:3]:
            open_ports = [p for p in host.get("ports", []) if p.get("state") == "open"]
            lines.append(f"{host['address']}: {len(open_ports)} open ports")
        return lines or ["No hosts found."]

    for key in ("usage_pct", "total_gb"):
        if key in data:
            lines = []
            for k, v in list(data.items())[:MAX_LINES]:
                if isinstance(v, (str, int, float)):
                    lines.append(f"{k}: {v}")
            return lines or ["No data."]

    lines = []
    for k, v in data.items():
        if isinstance(v, (str, int, float, bool)):
            lines.append(f"{k}: {v}")
        if len(lines) >= MAX_LINES:
            break
    if not lines:
        lines = _wrap_text(json.dumps(data, default=str))
    return lines


def _list_to_lines(data):
    if not data:
        return ["Nothing to show."]
    lines = []
    for item in data[:5]:
        if isinstance(item, dict) and "title" in item:
            badge = item.get("category", "").upper()
            lines.append(f"[{badge}] {item['title']}" if badge else item["title"])
        elif isinstance(item, dict) and "symbol" in item and "price" in item:
            if item.get("error") or item.get("price") is None:
                lines.append(f"{item.get('symbol', '?')}: N/A")
                continue
            change_pct = item.get("change_pct", 0) or 0
            arrow = "▲" if change_pct >= 0 else "▼"
            lines.append(f"{item['symbol']}  ${item['price']}  {change_pct:+.2f}% {arrow}")
        elif isinstance(item, dict) and "description" in item:
            lines.append(f"{item['description']} ({item.get('source_ip', 'unknown')})")
        elif isinstance(item, dict) and "source_ip" in item and "count" in item:
            lines.append(f"{item['source_ip']}: {item['count']} hits")
        elif isinstance(item, dict):
            lines.append(", ".join(f"{k}: {v}" for k, v in list(item.items())[:3]))
        else:
            lines.append(str(item))
    return lines


def to_lines(result, max_lines=20):
    """Generic result -> list of readable lines (string/dict/list result from any tool)."""
    if isinstance(result, str):
        return _wrap_text(result, max_lines=max_lines)
    if isinstance(result, dict):
        return _dict_to_lines(result)
    if isinstance(result, list):
        return _list_to_lines(result)
    return [str(result)]
