"""Entry point for Job Hunter desktop application and local server."""

from __future__ import annotations

import argparse
import sys
import threading
import traceback
import webbrowser
from datetime import datetime, timezone

from jobhunter.config import DEFAULT_HOST, DEFAULT_PORT, get_logs_dir, get_web_dir
from jobhunter.db import get_connection, init_db
from jobhunter.scheduler import SCHEDULER
from jobhunter.server import create_server, set_runtime_host_info
from jobhunter.windows_integration import (
    check_existing_instance,
    clear_instance_lock,
    destroy_desktop_window,
    detect_webview_support,
    launch_desktop_window,
    start_tray_icon,
    write_instance_lock,
)


def _log_startup_message(message: str) -> None:
    try:
        log_file = get_logs_dir() / "startup.log"
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with log_file.open("a", encoding="utf-8") as fh:
            fh.write(f"[{stamp}] {message}\n")
    except Exception:
        pass


def _log_startup_error(exc: BaseException) -> str:
    logs_dir = get_logs_dir()
    log_file = logs_dir / "startup.log"
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entry = f"[{stamp}] Job Hunter startup error:\n{''.join(traceback.format_exception(type(exc), exc, exc.__traceback__))}\n"
    try:
        with log_file.open("a", encoding="utf-8") as fh:
            fh.write(entry)
    except Exception:
        pass
    return str(log_file)


def _get_close_to_tray_pref() -> bool:
    try:
        import json

        conn = get_connection()
        try:
            row = conn.execute("SELECT value_json FROM app_settings WHERE key = 'close_to_tray'").fetchone()
            return bool(json.loads(row["value_json"])) if row else True
        finally:
            conn.close()
    except Exception:
        return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Job Hunter local workspace")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--no-tray", action="store_true")
    parser.add_argument("--no-window", action="store_true")
    parser.add_argument("--browser", action="store_true", help="Force opening in web browser instead of native WebView2 window")
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args(argv)

    try:
        # Reuse already-running instance when reopened (and focus its window if native)
        existing_url = check_existing_instance()
        if existing_url:
            if existing_url != "FOCUSED_EXISTING_WINDOW" and not args.no_browser and not args.minimized:
                webbrowser.open(existing_url)
            return 0

        init_db()
        try:
            httpd = create_server(DEFAULT_HOST, args.port)
        except OSError:
            # If requested port is busy by an unrelated app, fall back to an ephemeral loopback port
            httpd = create_server(DEFAULT_HOST, 0)

        actual_port = httpd.server_address[1]
        dashboard_url = f"http://{DEFAULT_HOST}:{actual_port}"

        use_native_window = False
        webview_ok, webview_detail = detect_webview_support()
        if webview_ok and not args.browser and not args.no_window and not args.no_browser:
            use_native_window = True

        host_mode = "webview2" if use_native_window else "browser"
        set_runtime_host_info(host_mode, webview_detail)
        write_instance_lock(dashboard_url, host_mode=host_mode)
        _log_startup_message(f"Started {dashboard_url} (host={host_mode}, webview='{webview_detail}', web={get_web_dir()})")

        SCHEDULER.start()

        def _quit() -> None:
            SCHEDULER.stop()
            destroy_desktop_window()
            threading.Thread(target=httpd.shutdown, daemon=True).start()

        tray_active = False
        if not args.no_tray:
            tray_active = start_tray_icon(
                dashboard_url=dashboard_url,
                is_paused_fn=SCHEDULER.is_paused,
                toggle_pause_fn=lambda: (SCHEDULER.set_paused(not SCHEDULER.is_paused()) or SCHEDULER.is_paused()),
                quit_fn=_quit,
                refresh_now_fn=lambda: SCHEDULER.trigger_refresh(trigger_type="tray"),
            )

        if use_native_window:
            # Run loopback HTTP server on a background daemon thread so WebView2 owns the Windows UI main thread
            srv_thread = threading.Thread(
                target=httpd.serve_forever,
                kwargs={"poll_interval": 0.4},
                name="JobHunterHTTP",
                daemon=True,
            )
            srv_thread.start()
            launched = launch_desktop_window(
                dashboard_url=dashboard_url,
                close_to_tray_fn=_get_close_to_tray_pref,
                tray_active=tray_active,
                minimized=args.minimized,
            )
            if not launched:
                set_runtime_host_info("browser", f"{webview_detail} (fallback to browser)")
                _log_startup_message("Edge WebView2 launch failed; falling back to default web browser.")
                if not args.minimized:
                    webbrowser.open(dashboard_url)
                srv_thread.join()
        else:
            if not args.no_browser and not args.minimized:
                threading.Timer(0.4, lambda: webbrowser.open(dashboard_url)).start()
            try:
                httpd.serve_forever(poll_interval=0.5)
            except KeyboardInterrupt:
                pass

        SCHEDULER.stop()
        try:
            httpd.shutdown()
        except Exception:
            pass
        httpd.server_close()
        clear_instance_lock()
        return 0
    except Exception as exc:
        log_path = _log_startup_error(exc)
        sys.stderr.write(f"Job Hunter failed to start: {exc}\nLog written to: {log_path}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
