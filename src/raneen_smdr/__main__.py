"""Entry points: ui | collector | admin-reset | simulator."""
from __future__ import annotations

import argparse
import os
import sys


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="raneen-smdr")
    parser.add_argument("command", nargs="?", default="ui",
                        choices=["ui", "collector", "admin-reset",
                                 "simulator", "service"])
    parser.add_argument("--data-dir")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9000)
    parser.add_argument("--count", type=int, default=10)
    args = parser.parse_args(argv)

    from .windows_service import default_data_dir
    data_dir = args.data_dir or default_data_dir()

    if args.command == "collector":
        from .windows_service import run_console
        run_console(data_dir)
        return 0
    if args.command == "service":
        from .windows_service import service_main
        service_main()
        return 0
    if args.command == "simulator":
        from .simulator import sample_records, send_records
        send_records(args.host, args.port, sample_records(args.count))
        print(f"sent {args.count} synthetic SMDR records to "
              f"{args.host}:{args.port}")
        return 0
    if args.command == "admin-reset":
        # Local recovery; on Windows this tool is installed for OS admins
        # only (Program Files ACL + elevation). Never exposed via IPC.
        from .service_core import ServiceCore
        core = ServiceCore(data_dir)
        username = input("Username: ").strip()
        import getpass
        password = getpass.getpass("New password (min 12 chars): ")
        error = core.auth.reset_account(username, password)
        print("reset ok" if not error else f"error: {error}")
        core.db.close()
        return 0 if not error else 1

    # UI: in-process core for single-process use; the installed product
    # connects to the Windows service over the named pipe.
    os.environ.setdefault("QT_QPA_PLATFORM", "")
    from PySide6.QtWidgets import QApplication
    from .service_core import ServiceCore
    from .ui.main_window import LocalBackend, MainWindow
    app = QApplication(sys.argv)
    app.setApplicationName("Raneen SMDR")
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
