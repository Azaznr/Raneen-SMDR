# PyInstaller onedir spec: collector Windows service. Build on Windows.
from PyInstaller.utils.hooks import collect_data_files
a = Analysis(["../scripts/service_entry.py"], pathex=["../src"],
             datas=collect_data_files("tzdata"),
             hiddenimports=["win32timezone"], excludes=["tkinter", "PySide6"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True,
          name="RaneenSMDRCollector", console=True)
coll = COLLECT(exe, a.binaries, a.datas, name="RaneenSMDRCollector")
