"""Windows Service host (pywin32, guarded) + console fallback.

Service name: RaneenSMDRCollector. Runs the collector core + named-pipe
IPC independent of any user session. On non-Windows (or without
pywin32) ``run_console`` runs the same core for development/testing.
"""
from __future__ import annotations

import os
import sys
import threading

from . import SERVICE_NAME
from .service_core import ServiceCore


def default_data_dir() -> str:
    if sys.platform == "win32":
        base = os.environ.get("ProgramData", r"C:\ProgramData")
        return os.path.join(base, "Raneen", "SMDR")
    return os.path.join(os.path.expanduser("~"), ".raneen-smdr")


def run_console(data_dir: str | None = None):  # pragma: no cover - manual
    from .ipc import IpcServer
    core = ServiceCore(data_dir or default_data_dir())
    core.start()
    server = IpcServer(core)
    port = server.start()
    print(f"Raneen SMDR collector running (IPC 127.0.0.1:{port}). Ctrl+C stops.")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
        core.stop()


try:  # pragma: no cover - Windows only
    import servicemanager
    import win32event
    import win32service
    import win32serviceutil

    class RaneenSMDRService(win32serviceutil.ServiceFramework):
        _svc_name_ = SERVICE_NAME
        _svc_display_name_ = "Raneen SMDR Collector"
        _svc_description_ = ("Collects Avaya IP Office SMDR call records "
                             "locally for Raneen SMDR.")

        def __init__(self, args):
            super().__init__(args)
            self.stop_event = win32event.CreateEvent(None, 0, 0, None)
            self.core = None

        def SvcStop(self):
            self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
            win32event.SetEvent(self.stop_event)

        def SvcDoRun(self):
            from .ipc import serve_named_pipe
            servicemanager.LogMsg(
                servicemanager.EVENTLOG_INFORMATION_TYPE,
                servicemanager.PYS_SERVICE_STARTED, (self._svc_name_, ""))
            self.core = ServiceCore(default_data_dir())
            self.core.start()
            ipc_thread = threading.Thread(
                target=serve_named_pipe, args=(self.core,), daemon=True)
            ipc_thread.start()
            win32event.WaitForSingleObject(self.stop_event,
                                           win32event.INFINITE)
            # Graceful: stop accepting, flush spool, close DB.
            self.core.stop()

    def service_main():  # pragma: no cover
        if len(sys.argv) == 1:
            servicemanager.Initialize()
            servicemanager.PrepareToHostSingle(RaneenSMDRService)
            servicemanager.StartServiceCtrlDispatcher()
        else:
            win32serviceutil.HandleCommandLine(RaneenSMDRService)

except ImportError:  # non-Windows / pywin32 absent
    RaneenSMDRService = None

    def service_main():
        run_console()
