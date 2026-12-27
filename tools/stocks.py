"""Stocks, crypto, and metals tool using yfinance."""
import threading
import time

try:
    import yfinance as yf
except ImportError as e:
    raise ImportError(f"Missing dependency 'yfinance': {e}. Run: pip install yfinance")

try:
    from rich.table import Table
except ImportError as e:
    raise ImportError(f"Missing dependency 'rich': {e}. Run: pip install rich")

STOCKS = ["SPY", "QQQ", "NVDA", "AAPL", "GOOGL", "MSFT", "AMZN", "TSLA"]
CRYPTO = ["BTC-USD", "ETH-USD", "SOL-USD"]
METALS = {"GC=F": "Gold", "SI=F": "Silver"}

ALERT_THRESHOLD = 3.0

_lock = threading.Lock()
_last_quotes = {}
_refresh_thread = None
_stop_refresh = threading.Event()
_alert_callback = None


def get_quote(symbol):
    """Fetch a single symbol's quote data."""
    try:
        ticker = yf.Ticker(symbol)
        info = ticker.fast_info
        price = info.last_price
        prev_close = info.previous_close
        change = price - prev_close if price and prev_close else 0
        change_pct = (change / prev_close * 100) if prev_close else 0
        return {
            "symbol": symbol,
            "price": round(price, 2) if price else None,
            "change": round(change, 2),
            "change_pct": round(change_pct, 2),
            "volume": info.last_volume,
            "day_high": info.day_high,
            "day_low": info.day_low,
            "year_high": info.year_high,
            "year_low": info.year_low,
            "error": None,
        }
    except Exception as e:
        return {"symbol": symbol, "error": f"Quote failed for {symbol}: {e}"}


def _fetch_many(symbols):
    results = {}
    for sym in symbols:
        results[sym] = get_quote(sym)
    return results


def get_all_stocks():
    """Full quote table for watched stocks."""
    return _fetch_many(STOCKS)


def get_metals():
    """Gold and silver quotes, nicely labeled."""
    raw = _fetch_many(list(METALS.keys()))
    return {METALS[sym]: data for sym, data in raw.items()}


def get_crypto():
    """Crypto quotes."""
    return _fetch_many(CRYPTO)


def get_52week(symbol):
    """52-week high/low comparison for a symbol."""
    q = get_quote(symbol)
    if q.get("error"):
        return q
    price = q["price"]
    high, low = q["year_high"], q["year_low"]
    if not (high and low) or price is None:
        return {"symbol": symbol, "position_pct": None}
    position_pct = round((price - low) / (high - low) * 100, 1) if high != low else 100.0
    return {"symbol": symbol, "year_high": high, "year_low": low, "position_pct": position_pct}


def alert_check():
    """Return symbols that moved >threshold% since last refresh."""
    moved = []
    with _lock:
        for sym, quote in _last_quotes.items():
            if quote.get("error"):
                continue
            if abs(quote.get("change_pct", 0)) >= ALERT_THRESHOLD:
                moved.append(quote)
    return moved


def get_market_summary(brain):
    """Three-sentence market briefing."""
    data = {
        "stocks": get_all_stocks(),
        "crypto": get_crypto(),
        "metals": get_metals(),
    }
    return brain.summarize(data, "Give the user a concise 3-sentence market briefing covering stocks, crypto, and metals.")


def _color_for_change(change_pct):
    if change_pct is None:
        return "white"
    if change_pct > 0.5:
        return "green"
    if change_pct < -0.5:
        return "red"
    return "yellow"


def format_table(quotes_dict, title="Market Data"):
    """Render a quotes dict as a rich Table."""
    table = Table(title=title)
    table.add_column("Symbol", style="bold")
    table.add_column("Price", justify="right")
    table.add_column("Change", justify="right")
    table.add_column("Change%", justify="right")
    table.add_column("Volume", justify="right")
    for sym, q in quotes_dict.items():
        if q.get("error"):
            table.add_row(sym, "N/A", "N/A", "N/A", "N/A")
            continue
        color = _color_for_change(q.get("change_pct"))
        arrow = "▲" if (q.get("change_pct") or 0) >= 0 else "▼"
        table.add_row(
            q["symbol"],
            f"${q['price']}" if q["price"] is not None else "N/A",
            f"[{color}]{q['change']:+.2f}[/{color}]",
            f"[{color}]{q['change_pct']:+.2f}% {arrow}[/{color}]",
            str(q.get("volume", "N/A")),
        )
    return table


def start_auto_refresh(interval_seconds=60, on_alert=None):
    """Start a background thread refreshing watched quotes periodically."""
    global _refresh_thread, _alert_callback
    _alert_callback = on_alert

    def _refresh_once():
        all_symbols = STOCKS + CRYPTO + list(METALS.keys())
        new_quotes = _fetch_many(all_symbols)
        with _lock:
            _last_quotes.clear()
            _last_quotes.update(new_quotes)
        moved = alert_check()
        if moved and _alert_callback:
            _alert_callback(moved)

    _refresh_once()

    def _loop():
        while not _stop_refresh.is_set():
            _stop_refresh.wait(interval_seconds)
            if _stop_refresh.is_set():
                break
            _refresh_once()

    _refresh_thread = threading.Thread(target=_loop, daemon=True)
    _refresh_thread.start()
    return _refresh_thread


def stop_auto_refresh():
    _stop_refresh.set()
