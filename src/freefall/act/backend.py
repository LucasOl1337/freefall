"""Choose the OS input backend: dry-run records events, live posts them."""
from __future__ import annotations

import sys

from .quartz import DryRunBackend


def live_backend():
    if sys.platform == "win32":
        from .windows import WindowsBackend

        return WindowsBackend()
    if sys.platform.startswith("linux"):
        from ..linux import session_kind

        if session_kind() == "wayland":
            from ..linux.wayland import YdotoolBackend

            return YdotoolBackend()
        from ..linux.x11 import XTestBackend

        return XTestBackend()
    from .quartz import QuartzBackend

    return QuartzBackend()


def make_input_backend(live: bool):
    return live_backend() if live else DryRunBackend()
