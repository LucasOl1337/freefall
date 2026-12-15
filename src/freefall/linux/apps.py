"""`open "App"` on Linux: a small allowlist of names -> commands, then .desktop
entries, then folders. Never runs a shell; the name is matched, not executed."""
from __future__ import annotations

import configparser
import os
import shlex
import shutil
import subprocess
from pathlib import Path

from . import child_env, session_kind

BROWSER_ALIASES = {"browser", "navegador", "web browser", "chrome", "google chrome", "chromium", "internet",
                   "safari", "firefox", "brave"}
TERMINAL_ALIASES = {"terminal", "xterm", "console", "foot", "alacritty"}
FOLDERS = {
    "downloads": "Downloads", "documents": "Documents", "desktop": "Desktop", "pictures": "Pictures",
    "home": "", "music": "Music", "videos": "Videos", "projects": "Projects",
}


def _profile_dir() -> str:
    base = os.environ.get("FREEFALL_BROWSER_PROFILE") or os.path.join(
        os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "freefall-browser")
    Path(base).mkdir(parents=True, exist_ok=True, mode=0o700)
    return base


def browser_argv(url: str | None = None) -> list[str]:
    exe = shutil.which("chromium") or shutil.which("google-chrome-stable")
    if not exe:
        raise RuntimeError("no Chromium or Chrome installed")
    argv = [exe, f"--user-data-dir={_profile_dir()}", "--no-first-run", "--no-default-browser-check",
            "--password-store=basic", "--new-window"]
    if session_kind() == "x11":
        argv.append("--ozone-platform=x11")
    if url:
        argv.append(url)
    return argv


def _desktop_entry(name: str) -> list[str] | None:
    low = name.lower()
    dirs = [Path.home() / ".local/share/applications", Path("/usr/share/applications")]
    for d in dirs:
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.desktop")):
            cp = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                cp.read(f, encoding="utf-8")
                e = cp["Desktop Entry"]
            except Exception:
                continue
            if e.get("NoDisplay", "false").lower() == "true":
                continue
            if low in {e.get("Name", "").lower(), f.stem.lower()}:
                argv = [a for a in shlex.split(e.get("Exec", "")) if not a.startswith("%")]
                if argv and shutil.which(argv[0]):
                    return argv
    return None


def resolve(name: str) -> list[str] | None:
    low = name.strip().lower()
    if low in BROWSER_ALIASES:
        return browser_argv()
    if low in TERMINAL_ALIASES:
        return [shutil.which("xterm") or "xterm"] if session_kind() == "x11" else [shutil.which("foot") or "foot"]
    folder = low.removeprefix("the ").removesuffix(" folder").strip()
    if folder in FOLDERS:
        path = Path.home() / FOLDERS[folder]
        opener = shutil.which("xdg-open")
        return [opener, str(path)] if opener else None
    return _desktop_entry(name)


def open_app(name: str) -> str | None:
    """Start it on Freefall's display. None on success, else a plain error."""
    argv = resolve(name)
    if argv is None:
        return f'no app or folder named "{name}" on this Linux'
    try:
        subprocess.Popen(argv, env=child_env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as exc:
        return f"could not start {argv[0]}: {exc}"
    return None
