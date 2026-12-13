"""Windows single-instance management, startup-at-sign-in registry helper, logs folder action, and system tray."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import urllib.request
import webbrowser
from pathlib import Path
from typing import Callable

from jobhunter.config import APP_NAME, get_base_resource_dir, get_lock_path, get_logs_dir, is_windows


def check_existing_instance() -> str | None:
    """If another JobHunter instance from the same installation is alive on loopback, return its base URL."""
    lock_path = get_lock_path()
    if not lock_path.exists():
        return None
    current_dir = str(get_base_resource_dir().resolve())
    try:
        data = json.loads(lock_path.read_text(encoding="utf-8"))
        url = str(data.get("url") or "")
        if not url.startswith("http://127.0.0.1:"):
            return None
        with urllib.request.urlopen(f"{url}/api/ping", timeout=1.5) as resp:
            if resp.status == 200:
                info = json.loads(resp.read().decode("utf-8"))
                running_dir = str(info.get("app_dir") or data.get("app_dir") or "")
                if running_dir and running_dir != current_dir:
                    return None
                return url
    except Exception:
        return None
    return None


def write_instance_lock(url: str) -> None:
    lock_path = get_lock_path()
    lock_path.write_text(
        json.dumps({"pid": os.getpid(), "url": url, "app_dir": str(get_base_resource_dir().resolve())}),
        encoding="utf-8",
    )


def clear_instance_lock() -> None:
    lock_path = get_lock_path()
    try:
        if lock_path.exists():
            data = json.loads(lock_path.read_text(encoding="utf-8"))
            if data.get("pid") == os.getpid():
                lock_path.unlink(missing_ok=True)
    except Exception:
        pass


def open_logs_folder() -> tuple[bool, str]:
    logs = get_logs_dir()
    try:
        if is_windows():
            os.startfile(str(logs))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(logs)])
        else:
            # Headless Linux fallback: just return the path cleanly
            return True, str(logs)
        return True, str(logs)
    except Exception as exc:
        return False, f"{logs} ({exc})"


def set_windows_startup(enabled: bool) -> tuple[bool, str]:
    """Toggle optional startup at Windows sign-in via HKCU Run key (no admin rights required)."""
    if not is_windows():
        return True, "Startup setting saved (Windows registry update applies when running on Windows)."
    try:
        import winreg  # type: ignore

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                if getattr(sys, "frozen", False):
                    cmd = f'"{sys.executable}" --minimized'
                else:
                    cmd = f'"{sys.executable}" -m jobhunter --minimized'
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
        return True, "Windows startup preference updated."
    except Exception as exc:
        return False, f"Could not update Windows startup key: {exc}"


def start_tray_icon(
    dashboard_url: str,
    is_paused_fn: Callable[[], bool],
    toggle_pause_fn: Callable[[], bool],
    quit_fn: Callable[[], None],
) -> None:
    """Start Windows system tray menu with Open dashboard, Pause/Resume refresh, Open logs folder, and Quit."""
    if not is_windows():
        return

    def _run_tray() -> None:
        try:
            import pystray  # type: ignore
            from PIL import Image, ImageDraw  # type: ignore

            img = Image.new("RGBA", (64, 64), (15, 23, 42, 255))
            draw = ImageDraw.Draw(img)
            draw.rounded_rectangle((6, 6, 58, 58), radius=12, fill=(37, 99, 235, 255))
            draw.text((18, 20), "JH", fill=(255, 255, 255, 255))

            def _pause_label(_item: object) -> str:
                return "Resume refresh" if is_paused_fn() else "Pause refresh"

            menu = pystray.Menu(
                pystray.MenuItem("Open dashboard", lambda: webbrowser.open(dashboard_url), default=True),
                pystray.MenuItem(_pause_label, lambda: toggle_pause_fn()),
                pystray.MenuItem("Open logs folder", lambda: open_logs_folder()),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit", lambda icon: (icon.stop(), quit_fn())),
            )
            icon = pystray.Icon(APP_NAME, img, "Job Hunter", menu)
            icon.run()
        except Exception:
            # Never crash the background server if tray library is unavailable
            pass

    t = threading.Thread(target=_run_tray, name="JobHunterTray", daemon=True)
    t.start()
