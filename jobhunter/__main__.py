"""Entry point for Job Hunter desktop application and local server."""

from __future__ import annotations

import argparse
import sys
import threading
import traceback
import webbrowser
from datetime import datetime, timezone

from jobhunter.config import DEFAULT_HOST, DEFAULT_PORT, get_logs_dir
from jobhunter.db import init_db
from jobhunter.scheduler import SCHEDULER
from jobhunter.server import create_server
from jobhunter.windows_integration import (
    check_existing_instance,
    clear_instance_lock,
    start_tray_icon,
    write_instance_lock,
)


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Job Hunter local workspace")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--no-tray", action="store_true")
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args(argv)

    try:
        # Reuse already-running instance when reopened
        existing_url = check_existing_instance()
        if existing_url:
            if not args.no_browser and not args.minimized:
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
        write_instance_lock(dashboard_url)
        try:
            from jobhunter.config import get_web_dir
            log_file = get_logs_dir() / "startup.log"
            stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            with log_file.open("a", encoding="utf-8") as fh:
                fh.write(f"[{stamp}] Started {dashboard_url} (web={get_web_dir()})\n")
        except Exception:
            pass

        SCHEDULER.start()

        shutdown_event = threading.Event()

        def _quit() -> None:
            shutdown_event.set()
            SCHEDULER.stop()
            threading.Thread(target=httpd.shutdown, daemon=True).start()

        if not args.no_tray:
            start_tray_icon(
                dashboard_url=dashboard_url,
                is_paused_fn=SCHEDULER.is_paused,
                toggle_pause_fn=lambda: (SCHEDULER.set_paused(not SCHEDULER.is_paused()) or SCHEDULER.is_paused()),
                quit_fn=_quit,
            )

        if not args.no_browser and not args.minimized:
            threading.Timer(0.4, lambda: webbrowser.open(dashboard_url)).start()

        try:
            httpd.serve_forever(poll_interval=0.5)
        except KeyboardInterrupt:
            pass
        finally:
            SCHEDULER.stop()
            httpd.server_close()
            clear_instance_lock()
        return 0
    except Exception as exc:
        log_path = _log_startup_error(exc)
        sys.stderr.write(f"Job Hunter failed to start: {exc}\nLog written to: {log_path}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
