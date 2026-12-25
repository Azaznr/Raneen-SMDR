# PyInstaller onedir spec: desktop UI. Build on Windows x64 only.
from PyInstaller.utils.hooks import collect_data_files
a = Analysis(["../src/raneen_smdr/__main__.py"], pathex=["../src"],
             datas=collect_data_files("tzdata"), hiddenimports=[],
             excludes=["tkinter"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="RaneenSMDR",
          console=False, uac_admin=False)
coll = COLLECT(exe, a.binaries, a.datas, name="RaneenSMDR")
