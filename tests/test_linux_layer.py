"""Linux layer (linux-omarchy): pure parts only, no display or input touched."""
from __future__ import annotations

import asyncio
import sys

import pytest

from freefall.act.interrupt import ESC_KEYCODE, UserInputMonitor
from freefall.commands import parse_line
from freefall.linux import child_env, session_kind
from freefall.safety import KillSwitch, SafetyGate

linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux-only")


def test_session_kind(monkeypatch):
    monkeypatch.delenv("FREEFALL_LINUX_SESSION", raising=False)
    monkeypatch.setenv("DISPLAY", ":122")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    assert session_kind() == "x11"
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-1")
    assert session_kind() == "wayland"
    monkeypatch.setenv("FREEFALL_LINUX_SESSION", "x11")
    assert session_kind() == "x11"


def test_child_env_drops_wayland_hints_on_x11(monkeypatch):
    monkeypatch.setenv("FREEFALL_LINUX_SESSION", "x11")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-1")
    monkeypatch.setenv("OZONE_PLATFORM", "wayland")
    env = child_env()
    assert "WAYLAND_DISPLAY" not in env and "OZONE_PLATFORM" not in env and env["XDG_SESSION_TYPE"] == "x11"


def test_keysyms_cover_the_grammar():
    from freefall.act.keys import KEY_CODES
    from freefall.linux.x11 import keysym_name

    missing = [k for k in KEY_CODES if k != "fn" and keysym_name(k) is None]
    assert not missing


def test_esc_twice_from_the_user_kills_but_agent_input_does_not():
    ks = KillSwitch()
    m = UserInputMonitor(ks)
    m.handle("key_down", ESC_KEYCODE, tagged=True, now=1.0)
    m.handle("key_down", ESC_KEYCODE, tagged=True, now=1.2)
    assert not ks.stopped
    m.handle("key_down", ESC_KEYCODE, tagged=False, now=2.0)
    m.handle("key_down", 0x10000 + 53, tagged=False, now=2.1)  # X keycode 53 is 'x', never Esc
    assert not ks.stopped
    m.handle("key_down", ESC_KEYCODE, tagged=False, now=2.5)
    m.handle("key_down", ESC_KEYCODE, tagged=False, now=2.9)
    assert ks.stopped


@linux_only
def test_linux_uses_ctrl_rules_and_deletes_still_ask():
    from freefall.brain.prompt import SYSTEM_PROMPT

    assert "operates a Linux computer" in SYSTEM_PROMPT and "ctrl+l" in SYSTEM_PROMPT
    gate = SafetyGate(None)
    assert not gate.needs_risk_check(parse_line("press ctrl+l"))
    for line in ("press shift+delete", "press cmd+delete"):
        assert asyncio.run(gate.check(parse_line(line))).action == "confirm", line


@linux_only
def test_open_resolves_browser_and_folders(monkeypatch, tmp_path):
    from freefall.linux import apps

    monkeypatch.setenv("FREEFALL_LINUX_SESSION", "x11")
    monkeypatch.setenv("FREEFALL_BROWSER_PROFILE", str(tmp_path / "p"))
    monkeypatch.setattr(apps.shutil, "which", lambda name: f"/usr/bin/{name}")
    argv = apps.resolve("navegador")
    assert argv[0] == "/usr/bin/chromium" and "--ozone-platform=x11" in argv
    assert any(a.startswith("--user-data-dir=") for a in argv)
    assert apps.resolve("the Downloads folder")[-1].endswith("/Downloads")
    assert apps.resolve("rm -rf /") is None
