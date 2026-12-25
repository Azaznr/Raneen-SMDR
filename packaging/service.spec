# PyInstaller onedir spec: collector Windows service. Build on Windows.
# Entry is a top-level launcher in scripts/ (absolute imports
# only); never point Analysis at a package module, which
# PyInstaller runs as __main__ with no parent package.
import os
from PyInstaller.utils.hooks import collect_data_files
ROOT = os.path.dirname(SPECPATH)
a = Analysis([os.path.join(ROOT, "scripts", "service_entry.py")],
             pathex=[os.path.join(ROOT, "src")],
             datas=collect_data_files("tzdata"),
             hiddenimports=["win32timezone", "win32service",
                            "win32serviceutil", "win32event",
                            "servicemanager", "win32pipe", "win32file",
                            "win32security"],
             excludes=["tkinter", "PySide6"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True,
          name="RaneenSMDRCollector", console=True,
          version=os.path.join(SPECPATH, "version_info.txt"))
coll = COLLECT(exe, a.binaries, a.datas, name="RaneenSMDRCollector")
