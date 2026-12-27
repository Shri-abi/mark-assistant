import pytest

from tools import cyber


@pytest.mark.parametrize("target", ["example.com", "192.168.1.0/24", "https://example.com/a", "localhost:8000"])
def test_accepts_hosts_ranges_and_urls(target):
    assert cyber.valid_target(target)


@pytest.mark.parametrize("target", ["", "-oN/tmp/x", "a.com;id", "a.com$(id)", "a.com b.com", "--script=x"])
def test_rejects_flags_and_shell_characters(target):
    assert not cyber.valid_target(target)


@pytest.mark.parametrize("scan", [cyber.nmap_scan, cyber.ping_sweep, cyber.whatweb_scan, cyber.gobuster_scan, cyber.ssl_analyze])
def test_bad_target_never_reaches_a_command(scan, monkeypatch):
    monkeypatch.setattr(cyber.subprocess, "run", lambda *a, **k: pytest.fail("command ran"))
    assert "error" in scan("--version")


def test_scan_needs_confirmation(monkeypatch):
    monkeypatch.setattr(cyber, "_load_config", lambda: {"safe_mode": True})
    monkeypatch.setattr("builtins.input", lambda *_: "no")
    monkeypatch.setattr(cyber.subprocess, "run", lambda *a, **k: pytest.fail("scan ran"))
    assert cyber.nmap_scan("192.168.1.1")["cancelled"]
