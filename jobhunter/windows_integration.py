"""Windows native WebView2 desktop host, single-instance management, startup registry, logs folder, and system tray."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import urllib.request
import webbrowser
from typing import Any, Callable

from jobhunter.config import APP_NAME, get_base_resource_dir, get_lock_path, get_logs_dir, is_windows

_DESKTOP_WINDOW: Any = None
_DESKTOP_LOCK = threading.Lock()
_FORCE_QUIT = False


def detect_webview_support() -> tuple[bool, str]:
    """Check whether pywebview and Microsoft Edge WebView2 runtime are available on Windows."""
    if not is_windows():
        return False, "Non-Windows platform (running local web server)"
    try:
        import webview  # type: ignore  # noqa: F401
    except Exception as exc:
        return False, f"pywebview unavailable ({exc})"

    # Check Microsoft Edge WebView2 Evergreen Runtime registry keys on Windows
    try:
        import winreg  # type: ignore

        client_guid = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
        reg_paths = [
            (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{client_guid}"),
            (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{client_guid}"),
            (winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\EdgeUpdate\Clients\{client_guid}"),
        ]
        for hive, subkey in reg_paths:
            try:
                with winreg.OpenKey(hive, subkey) as key:
                    ver, _ = winreg.QueryValueEx(key, "pv")
                    if ver:
                        return True, f"Microsoft Edge WebView2 v{ver}"
            except FileNotFoundError:
                continue
        return True, "pywebview installed (Edge WebView2 runtime check inconclusive)"
    except Exception:
        return True, "pywebview installed"


def show_desktop_window() -> bool:
    """Restore and focus the native WebView2 window if currently active."""
    with _DESKTOP_LOCK:
        win = _DESKTOP_WINDOW
    if win is None:
        return False
    try:
        win.show()
        win.restore()
        return True
    except Exception:
        return False


def destroy_desktop_window() -> None:
    """Force-close the native WebView2 window on tray Quit."""
    global _FORCE_QUIT
    with _DESKTOP_LOCK:
        _FORCE_QUIT = True
        win = _DESKTOP_WINDOW
    if win is not None:
        try:
            win.destroy()
        except Exception:
            pass


def launch_desktop_window(
    dashboard_url: str,
    title: str = "Job Hunter — India & Remote Tech Jobs",
    close_to_tray_fn: Callable[[], bool] | None = None,
    tray_active: bool = False,
    minimized: bool = False,
) -> bool:
    """
    Launch Job Hunter inside a native Windows Edge WebView2 window on the calling (main) thread.
    Returns True if the desktop loop ran and exited normally; False if WebView2 failed to initialize.
    """
    global _DESKTOP_WINDOW, _FORCE_QUIT
    ok, _ = detect_webview_support()
    if not ok:
        return False
    try:
        import webview  # type: ignore

        _FORCE_QUIT = False
        win = webview.create_window(
            title=title,
            url=dashboard_url,
            width=1420,
            height=880,
            min_size=(1024, 680),
            resizable=True,
            hidden=minimized,
            text_select=True,
            background_color="#0B1120",
        )
        with _DESKTOP_LOCK:
            _DESKTOP_WINDOW = win

        def _on_closing() -> bool:
            if not _FORCE_QUIT and tray_active and close_to_tray_fn and close_to_tray_fn():
                try:
                    win.hide()
                except Exception:
                    pass
                return False
            return True

        win.events.closing += _on_closing
        webview.start(gui="edgechromium", debug=False)
        return True
    except Exception:
        return False
    finally:
        with _DESKTOP_LOCK:
            _DESKTOP_WINDOW = None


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
                csrf = str(info.get("csrf_token") or "")
                # Ask running native desktop instance to bring its window to front if hosted in WebView2
                if info.get("host_mode") == "webview2" and csrf:
                    try:
                        req = urllib.request.Request(
                            f"{url}/api/system/focus",
                            data=b"{}",
                            method="POST",
                            headers={"Content-Type": "application/json", "X-JobHunter-CSRF": csrf},
                        )
                        with urllib.request.urlopen(req, timeout=1.5) as fresp:
                            fdata = json.loads(fresp.read().decode("utf-8"))
                            if fdata.get("focused"):
                                return "FOCUSED_EXISTING_WINDOW"
                    except Exception:
                        pass
                return url
    except Exception:
        return None
    return None


def write_instance_lock(url: str, host_mode: str = "browser") -> None:
    lock_path = get_lock_path()
    lock_path.write_text(
        json.dumps({"pid": os.getpid(), "url": url, "host_mode": host_mode, "app_dir": str(get_base_resource_dir().resolve())}),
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
                    cmd = f'"{sys.executable}" -X utf8 -m jobhunter --minimized'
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
    refresh_now_fn: Callable[[], None] | None = None,
) -> bool:
    """Start Windows system tray menu with Open dashboard, Search now, Pause/Resume, Open logs, and Quit."""
    if not is_windows():
        return False

    try:
        import pystray  # type: ignore  # noqa: F401
        from PIL import Image, ImageDraw  # type: ignore  # noqa: F401
    except Exception:
        return False

    def _run_tray() -> None:
        try:
            import pystray  # type: ignore
            from PIL import Image, ImageDraw  # type: ignore

            img = Image.new("RGBA", (64, 64), (15, 23, 42, 255))
            draw = ImageDraw.Draw(img)
            draw.rounded_rectangle((6, 6, 58, 58), radius=12, fill=(37, 99, 235, 255))
            draw.text((18, 20), "JH", fill=(255, 255, 255, 255))

            def _open_ui() -> None:
                if not show_desktop_window():
                    webbrowser.open(dashboard_url)

            def _pause_label(_item: object) -> str:
                return "Resume search" if is_paused_fn() else "Pause search"

            items = [
                pystray.MenuItem("Open Job Hunter", lambda: _open_ui(), default=True),
            ]
            if refresh_now_fn is not None:
                items.append(pystray.MenuItem("Search now", lambda: refresh_now_fn()))
            items.extend([
                pystray.MenuItem(_pause_label, lambda: toggle_pause_fn()),
                pystray.MenuItem("Open logs folder", lambda: open_logs_folder()),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit", lambda icon: (icon.stop(), quit_fn())),
            ])
            menu = pystray.Menu(*items)
            icon = pystray.Icon(APP_NAME, img, "Job Hunter", menu)
            icon.run()
        except Exception:
            # Never crash the background server if tray library is unavailable
            pass

    t = threading.Thread(target=_run_tray, name="JobHunterTray", daemon=True)
    t.start()
    return True
