"""Shared liquid-glass styling for Mark's dashboard window."""
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk  # noqa: E402

JARVIS_CSS = b"""
window.jarvis-window {
    background-color: #03060b;
}
viewport, scrolledwindow, scrolledwindow viewport, list, row {
    background-color: transparent;
    background-image: none;
}
box.jarvis-header {
    background-color: rgba(0, 18, 28, 0.92);
    border-bottom: 1px solid rgba(0, 229, 255, 0.35);
}
box.jarvis-footer {
    background-color: rgba(0, 18, 28, 0.92);
    border-top: 1px solid rgba(0, 229, 255, 0.2);
}
label.jarvis-title {
    font-size: 22px;
    font-weight: 800;
    color: #00E5FF;
    letter-spacing: 4px;
}
label.jarvis-query {
    font-size: 13px;
    color: rgba(255, 255, 255, 0.55);
    font-style: italic;
}
label.jarvis-clock {
    font-size: 20px;
    font-weight: 700;
    color: #ffffff;
}
label.jarvis-date {
    font-size: 11px;
    color: rgba(255, 255, 255, 0.5);
}
label.jarvis-hint {
    font-size: 11px;
    color: rgba(255, 255, 255, 0.4);
}
button.jarvis-close {
    background: transparent;
    color: #00E5FF;
    border: 1px solid rgba(0, 229, 255, 0.4);
    border-radius: 999px;
    min-width: 30px;
    min-height: 30px;
}
label.jarvis-mega {
    font-size: 96px;
    font-weight: 800;
    color: #00E5FF;
}
label.jarvis-subtitle {
    font-size: 24px;
    font-weight: 600;
    color: #ffffff;
}
label.jarvis-stat {
    font-size: 14px;
    color: rgba(255, 255, 255, 0.7);
}
box.jarvis-card {
    background-color: rgba(0, 229, 255, 0.06);
    border: 1px solid rgba(0, 229, 255, 0.25);
    border-radius: 14px;
    padding: 14px;
}
label.jarvis-card-title {
    font-size: 13px;
    font-weight: 700;
    color: #00E5FF;
}
label.jarvis-card-body {
    font-size: 13px;
    color: rgba(255, 255, 255, 0.82);
}
box.jarvis-tile {
    background-color: rgba(0, 229, 255, 0.05);
    border: 1px solid rgba(0, 229, 255, 0.3);
    border-radius: 16px;
    padding: 18px;
}
label.jarvis-tile-symbol {
    font-size: 13px;
    font-weight: 700;
    color: rgba(255, 255, 255, 0.6);
    letter-spacing: 1px;
}
label.jarvis-tile-price {
    font-size: 24px;
    font-weight: 800;
    color: #ffffff;
}
label.jarvis-tile-change.up {
    color: #30D158;
}
label.jarvis-tile-change.down {
    color: #FF453A;
}
label.jarvis-badge {
    font-size: 10px;
    font-weight: 700;
    color: #00E5FF;
    letter-spacing: 1px;
}
label.jarvis-headline {
    font-size: 13px;
    color: #ffffff;
}
label.jarvis-meta {
    font-size: 10px;
    color: rgba(255, 255, 255, 0.4);
}
label.jarvis-alert-row {
    font-size: 13px;
    color: #FF8A80;
}
label.jarvis-general-text {
    font-size: 22px;
    color: #ffffff;
}
button.jarvis-channel-btn {
    background-color: rgba(0, 229, 255, 0.08);
    color: #00E5FF;
    border: 1px solid rgba(0, 229, 255, 0.4);
    border-radius: 12px;
    padding: 16px 26px;
    font-size: 15px;
    font-weight: 600;
}
button.jarvis-channel-btn-sm {
    background-color: rgba(0, 229, 255, 0.06);
    color: #00E5FF;
    border: 1px solid rgba(0, 229, 255, 0.3);
    border-radius: 8px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}
entry.mark-glass-entry {
    background-color: rgba(0, 229, 255, 0.05);
    border: 1px solid rgba(0, 229, 255, 0.25);
    border-radius: 8px;
    box-shadow: none;
    font-size: 14px;
    color: #ffffff;
    caret-color: #00E5FF;
    padding: 6px 10px;
}
"""

_jarvis_applied = False


def apply_jarvis_css():
    global _jarvis_applied
    if _jarvis_applied:
        return
    provider = Gtk.CssProvider()
    provider.load_from_data(JARVIS_CSS)
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )
    _jarvis_applied = True


DASHBOARD_WM_CLASS = "mark-dashboard"


def make_summon_window():
    """Create the dashboard's window: borderless, always-on-top, fullscreen,
    never in the taskbar/alt-tab. The process and its data-refresh timers run
    continuously in the background; only this window's show()/hide() toggles
    on wake word ("show") and "quit" ("hide"), not a permanent
    desktop fixture."""
    from gi.repository import GLib

    GLib.set_prgname(DASHBOARD_WM_CLASS)
    window = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
    window.set_decorated(False)
    window.set_keep_above(True)
    window.set_skip_taskbar_hint(True)
    window.set_skip_pager_hint(True)
    window.get_style_context().add_class("jarvis-window")
    apply_jarvis_css()
    window.fullscreen()
    return window
