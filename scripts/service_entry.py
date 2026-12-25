"""PyInstaller entry point for RaneenSMDRCollector.exe (service).

Top-level launcher outside the package, absolute imports only:
PyInstaller runs the entry as __main__ with no parent package, so
relative imports here would crash the installed exe. See
scripts/ui_entry.py for the full explanation.
"""
import sys
from raneen_smdr.windows_service import service_main
if __name__ == "__main__":
    sys.argv = [sys.argv[0]] + sys.argv[1:]
    service_main()
