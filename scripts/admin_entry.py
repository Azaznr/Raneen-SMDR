"""PyInstaller entry point for RaneenSMDRAdmin.exe (OS-admin reset).

Top-level launcher outside the package, absolute imports only:
PyInstaller runs the entry as __main__ with no parent package, so
relative imports here would crash the installed exe. See
scripts/ui_entry.py for the full explanation.
"""
import sys
from raneen_smdr.__main__ import main
if __name__ == "__main__":
    raise SystemExit(main(["admin-reset"] + sys.argv[1:]))
