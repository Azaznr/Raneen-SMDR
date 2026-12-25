"""Entry points: ui | collector | admin-reset | simulator.

Imports here are absolute (``raneen_smdr.*``), not relative, as
defense in depth: this module must never crash with "attempted
relative import with no known parent package" if it is ever run
as a top-level script. The frozen exes still enter through the
launcher scripts in ``scripts/`` (see scripts/ui_entry.py).
"""
from __future__ import annotations

import argparse
import sys


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="raneen-smdr")
    parser.add_argument("command", nargs="?", default="ui",
                        choices=["ui", "collector", "admin-reset",
                                 "simulator", "service", "ui-check"])
    parser.add_argument("--data-dir")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9000)
    parser.add_argument("--count", type=int, default=10)
    args = parser.parse_args(argv)

    if args.command == "ui-check":
        # Frozen-exe smoke target: prove PySide6/Qt and the UI module
        # are actually bundled. The simulator command never imports
        # Qt, so it passed CI while the installed UI crashed with
        # "No module named 'PySide6'" (0.9.1-rc.2 owner screenshot).
        # CI runs this with QT_QPA_PLATFORM=offscreen and requires
        # exit 0; no window is shown.
        from PySide6.QtWidgets import QApplication
        from raneen_smdr.ui.main_window import MainWindow  # noqa: F401
        app = QApplication(sys.argv)
        app.setApplicationName("Raneen SMDR")
        print("ui-check ok: PySide6 bundled")
        return 0

    from raneen_smdr.windows_service import default_data_dir
    data_dir = args.data_dir or default_data_dir()

    if args.command == "collector":
        from raneen_smdr.windows_service import run_console
        run_console(data_dir)
        return 0
    if args.command == "service":
        from raneen_smdr.windows_service import service_main
        service_main()
        return 0
    if args.command == "simulator":
        from raneen_smdr.simulator import sample_records, send_records
        send_records(args.host, args.port, sample_records(args.count))
        print(f"sent {args.count} synthetic SMDR records to "
              f"{args.host}:{args.port}")
        return 0
    if args.command == "admin-reset":
        # Local recovery; on Windows this tool is installed for OS admins
        # only (Program Files ACL + elevation). Never exposed via IPC.
        from raneen_smdr.service_core import ServiceCore
        core = ServiceCore(data_dir)
        username = input("Username: ").strip()
        import getpass
        password = getpass.getpass("New password (min 12 chars): ")
        error = core.auth.reset_account(username, password)
        print("reset ok" if not error else f"error: {error}")
        core.db.close()
        return 0 if not error else 1

    # UI: the installed Windows product talks to the collector service
    # over the named pipe and never opens ProgramData/SQLite itself
    # (the service owns the DB, spool, and collector port; a second
    # in-process core would collide with it and fail its ACLs).
    # In-process core is only for development: non-Windows, or an
    # explicit --data-dir trial directory.
    from PySide6.QtWidgets import QApplication
    from raneen_smdr.ui.main_window import (
        LocalBackend, MainWindow, PipeBackend, app_icon)
    app = QApplication(sys.argv)
    app.setApplicationName("Raneen SMDR")
    app.setWindowIcon(app_icon())
    if sys.platform == "win32" and not args.data_dir:
        backend = PipeBackend()
        health = {}
        import time
        for _ in range(30):  # service may still be starting after boot
            health = backend.call("health.get")
            if health.get("ok"):
                break
            time.sleep(0.5)
        window = MainWindow(backend,
                            lang=health.get("language", "ar"),
                            appearance=health.get("appearance", "system"))
        window.show()
        return app.exec()
    from raneen_smdr.service_core import ServiceCore
    core = ServiceCore(data_dir)
    core.start()
    config = core.config
    window = MainWindow(LocalBackend(core),
                        lang=config.get("language", "ar"),
                        appearance=config.get("appearance", "system"))
    window.show()
    code = app.exec()
    core.stop()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
