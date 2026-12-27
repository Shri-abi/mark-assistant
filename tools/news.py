"""News aggregation tool: concurrent RSS fetching, caching, alerts."""
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

try:
    import feedparser
except ImportError as e:
    raise ImportError(f"Missing dependency 'feedparser': {e}. Run: pip install feedparser")

try:
    from rich.table import Table
except ImportError as e:
    raise ImportError(f"Missing dependency 'rich': {e}. Run: pip install rich")

CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json")

FEEDS = {
    "general": ["http://feeds.bbci.co.uk/news/rss.xml"],
    "political": ["https://rss.politico.com/politics-news.rss"],
    "war": ["https://feeds.reuters.com/reuters/worldNews"],
    "security": [
        "https://www.bleepingcomputer.com/feed/",
        "https://feeds.feedburner.com/TheHackersNews",
    ],
    "tech": [
        "https://news.ycombinator.com/rss",
        "https://news.google.com/rss/search?q=technology&hl=en-US",
    ],
    "stocks": ["https://feeds.finance.yahoo.com/rss/2.0/headline"],
    "world": ["https://feeds.reuters.com/reuters/topNews"],
}

CATEGORY_SOURCE_NAMES = {
    "general": "BBC",
    "political": "Politico",
    "war": "Reuters",
    "security": "BleepingComputer/HackerNews",
    "tech": "HackerNews/Google",
    "stocks": "Yahoo Finance",
    "world": "Reuters",
}


def _load_config():
    try:
        with open(CONFIG_PATH, "r") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


_config = _load_config()
ALERT_KEYWORDS = _config.get("alert_keywords", [])

_cache_lock = threading.Lock()
_cache = {cat: [] for cat in FEEDS}
_alert_callback = None
_refresh_thread = None
_stop_refresh = threading.Event()


def time_ago(published_struct):
    """Format a feedparser time struct as a human-readable time-ago string."""
    if not published_struct:
        return "unknown"
    try:
        published_dt = datetime(*published_struct[:6], tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return "unknown"
    now = datetime.now(timezone.utc)
    delta = now - published_dt
    seconds = delta.total_seconds()
    if seconds < 60:
        return "just now"
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes}m ago"
    hours = int(minutes // 60)
    if hours < 24:
        return f"{hours}h ago"
    if hours < 48:
        return "yesterday"
    days = int(hours // 24)
    return f"{days}d ago"


def _fetch_one_feed(url):
    try:
        parsed = feedparser.parse(url)
        return parsed.entries
    except Exception:
        return []


def _fetch_category(category, urls):
    items = []
    with ThreadPoolExecutor(max_workers=len(urls)) as executor:
        futures = [executor.submit(_fetch_one_feed, u) for u in urls]
        for future in as_completed(futures):
            for entry in future.result():
                items.append({
                    "title": entry.get("title", "Untitled"),
                    "link": entry.get("link", ""),
                    "source": CATEGORY_SOURCE_NAMES.get(category, "Unknown"),
                    "category": category,
                    "published": entry.get("published", ""),
                    "time_ago": time_ago(entry.get("published_parsed")),
                    "_sort_key": entry.get("published_parsed") or (0,) * 9,
                })
    items.sort(key=lambda x: x["_sort_key"], reverse=True)
    return items


def refresh_all():
    """Fetch all categories concurrently and update the cache."""
    with ThreadPoolExecutor(max_workers=len(FEEDS)) as executor:
        future_map = {
            executor.submit(_fetch_category, cat, urls): cat
            for cat, urls in FEEDS.items()
        }
        for future in as_completed(future_map):
            cat = future_map[future]
            try:
                items = future.result()
            except Exception:
                items = []
            with _cache_lock:
                _cache[cat] = items
    _check_alerts()


def _check_alerts():
    if not _alert_callback or not ALERT_KEYWORDS:
        return
    breaking = get_breaking(ALERT_KEYWORDS)
    if breaking:
        _alert_callback(breaking)


def set_alert_callback(callback):
    """Register a callback(headlines) invoked when breaking alert-keyword news appears."""
    global _alert_callback
    _alert_callback = callback


def get_headlines(category=None, limit=5):
    """Get cached headlines, optionally filtered by category."""
    with _cache_lock:
        if category:
            return list(_cache.get(category, []))[:limit]
        all_items = []
        for items in _cache.values():
            all_items.extend(items)
        all_items.sort(key=lambda x: x["_sort_key"], reverse=True)
        return all_items[:limit]


def get_breaking(keywords=None):
    """Headlines matching alert keywords across all categories."""
    keywords = keywords or ALERT_KEYWORDS
    if not keywords:
        return []
    matches = []
    with _cache_lock:
        for items in _cache.values():
            for item in items:
                title_lower = item["title"].lower()
                if any(kw.lower() in title_lower for kw in keywords):
                    matches.append(item)
    return matches


def format_table(headlines):
    """Render headlines as a rich Table."""
    table = Table(title="Headlines", show_lines=False)
    table.add_column("Category", style="cyan", no_wrap=True)
    table.add_column("Headline", style="white")
    table.add_column("Source", style="dim")
    table.add_column("Time", style="dim", justify="right")
    for h in headlines:
        table.add_row(h["category"].upper(), h["title"], h["source"], h["time_ago"])
    return table


def search_news(query):
    """Search cached headlines for a query substring."""
    query_lower = query.lower()
    results = []
    with _cache_lock:
        for items in _cache.values():
            for item in items:
                if query_lower in item["title"].lower():
                    results.append(item)
    return results


def get_war_updates():
    return get_headlines(category="war", limit=10)


def get_political_updates():
    return get_headlines(category="political", limit=10)


def summarize_with_ai(headlines, brain):
    """Send headlines to Ollama via brain for a brief summary."""
    titles = [h["title"] for h in headlines]
    return brain.summarize(titles, "Summarize these news headlines in 3-4 concise sentences for the user.")


def start_auto_refresh(interval_seconds=300):
    """Start a background thread refreshing the cache periodically."""
    global _refresh_thread
    refresh_all()

    def _loop():
        while not _stop_refresh.is_set():
            _stop_refresh.wait(interval_seconds)
            if _stop_refresh.is_set():
                break
            refresh_all()

    _refresh_thread = threading.Thread(target=_loop, daemon=True)
    _refresh_thread.start()
    return _refresh_thread


def stop_auto_refresh():
    _stop_refresh.set()
