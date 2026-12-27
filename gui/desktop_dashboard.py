#!/usr/bin/env python3
"""Mark's permanent desktop dashboard.

This is not a popup and not a window you summon and dismiss: it sits at
the desktop level (keep_below + stick, like conky) the moment you log in,
and shows everything at once: live news video, headlines, weather, SIEM,
system status, and a live stocks ticker, all in one screen. Asking Mark a
question (voice or the embedded entry below) updates the same window in
place instead of opening anything new.

Run standalone: python3 desktop_dashboard.py
"""
import os
import subprocess
import sys
import threading
import time
from datetime import datetime

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, GLib  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from gui import style  # noqa: E402
from core import ipc, formatter  # noqa: E402
from tools import news, stocks, weather, siem, system as systool  # noqa: E402

CHANNELS = {
    "BBC News": "https://www.youtube.com/@BBCNews/live",
    "Sky News": "https://www.youtube.com/@SkyNews/live",
    "Al Jazeera English": "https://www.youtube.com/@aljazeeraenglish/live",
    "NBC News": "https://www.youtube.com/@NBCNews/live",
    "Bloomberg": "https://www.youtube.com/@Bloomberg/live",
    "France 24": "https://www.youtube.com/@FRANCE24/live",
    "DW News": "https://www.youtube.com/@dwnews/live",
}
DEFAULT_CHANNEL = "BBC News"
FALLBACK_CHANNEL = "Sky News"
VIDEO_HEALTH_CHECK_SECONDS = 5

ALERT_DISPLAY_SECONDS = 15


QUIT_WORDS = {"quit", "exit", "dismiss", "close", "go away", "hide"}


class Dashboard:
    def __init__(self):
        self.window = style.make_summon_window()
        self.window.set_title("MARK")
        self.mpv_proc = None
        self.video_channel = DEFAULT_CHANNEL
        self._fallback_used = False
        self._last_alert_ts = 0
        self._last_response_ts = 0
        self._last_visibility_ts = 0
        self._visible = False

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.window.add(root)

        root.pack_start(self._build_header(), False, False, 0)
        self.alert_label = self._build_alert_banner()
        root.pack_start(self.alert_banner, False, False, 0)

        main_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        main_row.set_vexpand(True)
        main_row.pack_start(self._build_video_panel(), True, True, 0)
        main_row.pack_start(self._build_headlines_panel(), False, False, 0)
        root.pack_start(main_row, True, True, 0)

        root.pack_start(self._build_strip(), False, False, 0)
        root.pack_start(self._build_footer(), False, False, 0)

        self.window.connect("delete-event", lambda *_: (self.hide(), True)[1])
        self.window.connect("key-press-event", self._on_key)

        self.window.show_all()
        self.alert_banner.hide()
        self.window.hide()

        self._start_video(self.video_channel)
        self._tick_clock()
        GLib.timeout_add_seconds(1, self._tick_clock)
        GLib.timeout_add_seconds(1, self._poll_external_events)

    def show(self):
        self._visible = True
        self.window.show_all()
        if time.time() - self._last_alert_ts > ALERT_DISPLAY_SECONDS:
            self.alert_banner.hide()
        self.window.present()
        self.ask_entry.grab_focus()

    def hide(self):
        self._visible = False
        self.window.hide()

    def _on_key(self, _widget, event):
        if event.keyval == Gdk.KEY_Escape:
            self.hide()


    def _build_header(self):
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bar.get_style_context().add_class("jarvis-header")
        bar.set_size_request(-1, 48)

        title = Gtk.Label(label="MARK")
        title.get_style_context().add_class("jarvis-title")
        bar.pack_start(title, False, False, 16)

        subtitle = Gtk.Label(label="Personal AI Assistant")
        subtitle.get_style_context().add_class("jarvis-query")
        bar.pack_start(subtitle, True, True, 0)

        self.clock_label = Gtk.Label(label="")
        self.clock_label.get_style_context().add_class("jarvis-clock")
        self.date_label = Gtk.Label(label="")
        self.date_label.get_style_context().add_class("jarvis-date")
        time_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        time_box.pack_start(self.clock_label, False, False, 0)
        time_box.pack_start(self.date_label, False, False, 0)
        bar.pack_start(time_box, False, False, 16)
        return bar

    def _build_alert_banner(self):
        self.alert_banner = Gtk.Box()
        self.alert_banner.get_style_context().add_class("jarvis-tile")
        self.alert_banner.set_size_request(-1, 36)
        label = Gtk.Label(label="")
        label.set_halign(Gtk.Align.START)
        label.get_style_context().add_class("jarvis-alert-row")
        self.alert_banner.pack_start(label, True, True, 12)
        return label

    def _build_footer(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.get_style_context().add_class("jarvis-footer")
        box.set_size_request(-1, 78)

        entry_row = Gtk.Box(spacing=8)
        prompt = Gtk.Label(label="ASK MARK")
        prompt.get_style_context().add_class("jarvis-badge")
        entry_row.pack_start(prompt, False, False, 12)
        self.ask_entry = Gtk.Entry()
        self.ask_entry.set_placeholder_text("Type a question and press Enter…")
        self.ask_entry.get_style_context().add_class("mark-glass-entry")
        self.ask_entry.connect("activate", self._on_ask_submit)
        entry_row.pack_start(self.ask_entry, True, True, 0)
        box.pack_start(entry_row, False, False, 6)

        self.response_label = Gtk.Label(label="Systems online. How can I help you today?")
        self.response_label.set_halign(Gtk.Align.START)
        self.response_label.set_line_wrap(True)
        self.response_label.get_style_context().add_class("jarvis-meta")
        self.response_label.set_margin_start(12)
        box.pack_start(self.response_label, False, False, 0)
        return box

    def _tick_clock(self):
        now = datetime.now()
        self.clock_label.set_text(now.strftime("%H:%M:%S"))
        self.date_label.set_text(now.strftime("%A, %B %d"))
        return True


    def _on_ask_submit(self, entry):
        text = entry.get_text().strip()
        if not text:
            return
        if text.lower() in QUIT_WORDS:
            entry.set_text("")
            self.hide()
            return
        entry.set_sensitive(False)
        self.response_label.set_text("Checking on that…")

        def worker():
            response_text = None
            if ipc.is_daemon_running():
                resp = ipc.send_request({"cmd": "query", "text": text}, timeout=60)
                if resp is not None:
                    response_text = resp.get("preview") or "Done."
            if response_text is None:
                response_text = self._compute_locally(text)
            GLib.idle_add(self._apply_ask_response, text, response_text)

        threading.Thread(target=worker, daemon=True).start()

    def _compute_locally(self, text):
        from core.brain import Brain
        from core import router

        config = self._load_config()
        brain = Brain(config)
        try:
            result = router.route(text, brain)
        except Exception as e:
            result = f"Something went wrong: {e}"
        return result if isinstance(result, str) else formatter.to_lines(result)[0]

    def _load_config(self):
        import json

        try:
            with open(os.path.join(ROOT, "config.json")) as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError):
            return {}

    def _apply_ask_response(self, query_text, response_text):
        self.ask_entry.set_sensitive(True)
        self.ask_entry.set_text("")
        self.response_label.set_text(f"\"{query_text}\": {response_text}")
        return False


    def _poll_external_events(self):
        visibility = ipc.read_visibility()
        if visibility and visibility["timestamp"] > self._last_visibility_ts:
            self._last_visibility_ts = visibility["timestamp"]
            if visibility["state"] == "show" and not self._visible:
                self.show()
            elif visibility["state"] == "hide" and self._visible:
                self.hide()

        last_response = ipc.read_last_response()
        if last_response and last_response["timestamp"] > self._last_response_ts:
            self._last_response_ts = last_response["timestamp"]
            self.response_label.set_text(f"\"{last_response['query']}\": {last_response['response']}")

        alert = ipc.read_alert()
        if alert and alert["timestamp"] > self._last_alert_ts:
            self._last_alert_ts = alert["timestamp"]
            self.alert_label.set_text(f"⚠ {alert['category'].upper()} · {alert['text']}")
            self.alert_banner.show()
        elif alert and time.time() - alert["timestamp"] > ALERT_DISPLAY_SECONDS:
            self.alert_banner.hide()

        return True


    def _build_video_panel(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        self.video_area = Gtk.DrawingArea()
        self.video_area.set_hexpand(True)
        self.video_area.set_vexpand(True)
        box.pack_start(self.video_area, True, True, 0)

        channel_row = Gtk.Box(spacing=6)
        channel_row.set_margin_top(6)
        channel_row.set_margin_bottom(6)
        channel_row.set_margin_start(8)
        channel_row.set_halign(Gtk.Align.START)
        for name in CHANNELS:
            button = Gtk.Button(label=name)
            button.get_style_context().add_class("jarvis-channel-btn-sm")
            button.connect("clicked", lambda _b, n=name: self._start_video(n))
            channel_row.pack_start(button, False, False, 0)
        box.pack_start(channel_row, False, False, 0)
        return box

    def _start_video(self, channel_name, is_fallback_attempt=False):
        self._kill_mpv()
        self.video_channel = channel_name
        if not is_fallback_attempt:
            self._fallback_used = False

        gdk_window = self.video_area.get_window()
        if gdk_window is None:
            GLib.idle_add(lambda: self._start_video(channel_name, is_fallback_attempt))
            return

        xid = gdk_window.get_xid()
        url = CHANNELS[channel_name]
        try:
            self.mpv_proc = subprocess.Popen(
                [
                    "mpv", f"--wid={xid}", "--no-terminal", "--really-quiet",
                    "--loop-playlist=inf", "--ytdl-format=best[height<=720]", url,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except FileNotFoundError:
            self.mpv_proc = None
            return

        if channel_name == DEFAULT_CHANNEL and not self._fallback_used:
            GLib.timeout_add_seconds(VIDEO_HEALTH_CHECK_SECONDS, self._check_video_health)

    def _check_video_health(self):
        if self.mpv_proc is not None and self.mpv_proc.poll() is not None and not self._fallback_used:
            self._fallback_used = True
            self._start_video(FALLBACK_CHANNEL, is_fallback_attempt=True)
        return False

    def _kill_mpv(self):
        if self.mpv_proc and self.mpv_proc.poll() is None:
            try:
                self.mpv_proc.terminate()
            except OSError:
                pass
        self.mpv_proc = None


    def _build_headlines_panel(self):
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        side.set_size_request(440, -1)
        side.set_margin_top(12)
        side.set_margin_start(12)
        side.set_margin_end(12)

        header = Gtk.Label(label="LIVE HEADLINES")
        header.set_halign(Gtk.Align.START)
        header.get_style_context().add_class("jarvis-subtitle")
        side.pack_start(header, False, False, 0)

        self.headlines_list = Gtk.ListBox()
        self.headlines_list.set_hexpand(True)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_hexpand(True)
        scroller.set_vexpand(True)
        scroller.add(self.headlines_list)
        side.pack_start(scroller, True, True, 0)

        news.start_auto_refresh(interval_seconds=300)
        self._refresh_headlines()
        GLib.timeout_add_seconds(300, self._refresh_headlines)
        return side

    def _refresh_headlines(self):
        def worker():
            headlines = news.get_headlines(limit=30)
            GLib.idle_add(self._apply_headlines, headlines)

        threading.Thread(target=worker, daemon=True).start()
        return True

    def _apply_headlines(self, headlines):
        for child in list(self.headlines_list.get_children()):
            self.headlines_list.remove(child)
        for item in headlines:
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            row.set_margin_top(6)
            row.set_margin_bottom(6)
            badge = Gtk.Label(label=item["category"].upper())
            badge.set_halign(Gtk.Align.START)
            badge.get_style_context().add_class("jarvis-badge")
            title = Gtk.Label(label=item["title"])
            title.set_line_wrap(True)
            title.set_halign(Gtk.Align.START)
            title.get_style_context().add_class("jarvis-headline")
            meta = Gtk.Label(label=f"{item['source']} · {item['time_ago']}")
            meta.set_halign(Gtk.Align.START)
            meta.get_style_context().add_class("jarvis-meta")
            for widget in (badge, title, meta):
                row.pack_start(widget, False, False, 0)
            self.headlines_list.add(row)
        self.headlines_list.show_all()
        return False


    def _build_strip(self):
        strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        strip.set_size_request(-1, 230)
        strip.set_margin_top(12)
        strip.set_margin_start(12)
        strip.set_margin_end(12)
        strip.set_margin_bottom(12)

        strip.pack_start(self._build_weather_block(), False, False, 0)
        strip.pack_start(self._build_siem_block(), False, False, 0)
        strip.pack_start(self._build_system_block(), False, False, 0)
        strip.pack_start(self._build_stocks_ticker(), True, True, 0)
        return strip

    def _build_weather_block(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.get_style_context().add_class("jarvis-tile")
        box.set_size_request(190, -1)
        title = Gtk.Label(label="WEATHER")
        title.get_style_context().add_class("jarvis-tile-symbol")
        self.weather_temp = Gtk.Label(label="…")
        self.weather_temp.get_style_context().add_class("jarvis-tile-price")
        self.weather_cond = Gtk.Label(label="")
        self.weather_cond.get_style_context().add_class("jarvis-meta")
        for widget in (title, self.weather_temp, self.weather_cond):
            box.pack_start(widget, False, False, 0)
        self._refresh_weather()
        GLib.timeout_add_seconds(300, self._refresh_weather)
        return box

    def _refresh_weather(self):
        def worker():
            data = weather.get_weather()
            GLib.idle_add(self._apply_weather, data)

        threading.Thread(target=worker, daemon=True).start()
        return True

    def _apply_weather(self, data):
        if data.get("error"):
            self.weather_temp.set_text("N/A")
        else:
            self.weather_temp.set_text(f"{data['temp_f']}°F")
            self.weather_cond.set_text(data["conditions"])
        return False

    def _build_siem_block(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.get_style_context().add_class("jarvis-tile")
        box.set_size_request(320, -1)
        title = Gtk.Label(label="SIEM LAB")
        title.get_style_context().add_class("jarvis-tile-symbol")
        stats_row = Gtk.Box(spacing=10)
        self.siem_threats = Gtk.Label(label="…")
        self.siem_threats.get_style_context().add_class("jarvis-tile-price")
        self.siem_rate = Gtk.Label(label="")
        self.siem_rate.get_style_context().add_class("jarvis-meta")
        stats_row.pack_start(self.siem_threats, False, False, 0)
        stats_row.pack_start(self.siem_rate, False, False, 0)
        box.pack_start(title, False, False, 0)
        box.pack_start(stats_row, False, False, 0)

        self.siem_alerts_list = Gtk.ListBox()
        self.siem_alerts_list.set_hexpand(True)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_hexpand(True)
        scroller.set_vexpand(True)
        scroller.add(self.siem_alerts_list)
        box.pack_start(scroller, True, True, 4)

        self._refresh_siem()
        GLib.timeout_add_seconds(15, self._refresh_siem)
        return box

    def _refresh_siem(self):
        def worker():
            stats = siem.get_stats()
            alerts = siem.get_alerts(limit=10, severity="critical")
            GLib.idle_add(self._apply_siem, stats, alerts)

        threading.Thread(target=worker, daemon=True).start()
        return True

    def _apply_siem(self, stats, alerts):
        if isinstance(stats, dict) and not stats.get("error"):
            self.siem_threats.set_text(f"{stats.get('total_threats', 'N/A')} threats")
            self.siem_rate.set_text(f"{stats.get('threat_rate', 'N/A')}% rate")
        else:
            self.siem_threats.set_text("N/A")

        for child in list(self.siem_alerts_list.get_children()):
            self.siem_alerts_list.remove(child)
        items = alerts if isinstance(alerts, list) else []
        for alert in items:
            row = Gtk.Label(label=f"{alert.get('description', '')} ({alert.get('source_ip', '')})")
            row.set_halign(Gtk.Align.START)
            row.set_line_wrap(True)
            row.get_style_context().add_class("jarvis-alert-row")
            self.siem_alerts_list.add(row)
        self.siem_alerts_list.show_all()
        return False

    def _build_system_block(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.get_style_context().add_class("jarvis-tile")
        box.set_size_request(190, -1)
        title = Gtk.Label(label="SYSTEM")
        title.get_style_context().add_class("jarvis-tile-symbol")
        self.sys_cpu = Gtk.Label(label="…")
        self.sys_cpu.get_style_context().add_class("jarvis-tile-price")
        self.sys_meta = Gtk.Label(label="")
        self.sys_meta.get_style_context().add_class("jarvis-meta")
        for widget in (title, self.sys_cpu, self.sys_meta):
            box.pack_start(widget, False, False, 0)
        self._refresh_system()
        GLib.timeout_add_seconds(5, self._refresh_system)
        return box

    def _refresh_system(self):
        def worker():
            cpu = systool.get_cpu()
            ram = systool.get_ram()
            GLib.idle_add(self._apply_system, cpu, ram)

        threading.Thread(target=worker, daemon=True).start()
        return True

    def _apply_system(self, cpu, ram):
        self.sys_cpu.set_text(f"{cpu['usage_pct']}% CPU")
        self.sys_meta.set_text(f"RAM {ram['usage_pct']}%")
        return False

    def _build_stocks_ticker(self):
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        scroller.set_hexpand(True)
        row = Gtk.Box(spacing=10)
        row.set_hexpand(True)
        scroller.add(row)

        symbols = stocks.STOCKS + stocks.CRYPTO + list(stocks.METALS.keys())
        self._stock_tiles = {}
        for symbol in symbols:
            tile = self._make_stock_tile(symbol)
            self._stock_tiles[symbol] = tile
            row.pack_start(tile["widget"], False, False, 0)

        self._refresh_stocks()
        GLib.timeout_add_seconds(15, self._refresh_stocks)
        return scroller

    def _make_stock_tile(self, symbol):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.get_style_context().add_class("jarvis-tile")
        box.set_size_request(140, -1)
        symbol_label = Gtk.Label(label=symbol)
        symbol_label.get_style_context().add_class("jarvis-tile-symbol")
        price_label = Gtk.Label(label="…")
        price_label.get_style_context().add_class("jarvis-meta")
        change_label = Gtk.Label(label="")
        change_label.get_style_context().add_class("jarvis-meta")
        for widget in (symbol_label, price_label, change_label):
            box.pack_start(widget, False, False, 0)
        return {"widget": box, "price": price_label, "change": change_label}

    def _refresh_stocks(self):
        symbols = list(self._stock_tiles.keys())

        def worker():
            results = {sym: stocks.get_quote(sym) for sym in symbols}
            GLib.idle_add(self._apply_stocks, results)

        threading.Thread(target=worker, daemon=True).start()
        return True

    def _apply_stocks(self, results):
        for symbol, quote in results.items():
            tile = self._stock_tiles.get(symbol)
            if not tile:
                continue
            if quote.get("error") or quote.get("price") is None:
                tile["price"].set_text("N/A")
                continue
            tile["price"].set_text(f"${quote['price']}")
            change_pct = quote.get("change_pct", 0) or 0
            arrow = "▲" if change_pct >= 0 else "▼"
            tile["change"].set_text(f"{change_pct:+.2f}% {arrow}")
            ctx = tile["change"].get_style_context()
            ctx.remove_class("up")
            ctx.remove_class("down")
            ctx.add_class("up" if change_pct >= 0 else "down")
        return False


def main():
    Dashboard()
    Gtk.main()


if __name__ == "__main__":
    main()
