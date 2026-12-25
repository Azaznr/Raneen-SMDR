# PyInstaller onedir spec: desktop UI. Build on Windows x64 only.
# Paths are anchored to this spec file (SPECPATH), not the caller's cwd.
import os
from PyInstaller.utils.hooks import collect_data_files
ROOT = os.path.dirname(SPECPATH)
a = Analysis([os.path.join(ROOT, "src", "raneen_smdr", "__main__.py")],
             pathex=[os.path.join(ROOT, "src")],
             datas=collect_data_files("tzdata"),
             hiddenimports=["win32pipe", "win32file", "win32security"],
             excludes=["tkinter"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="RaneenSMDR",
          console=False, uac_admin=False,
          version=os.path.join(SPECPATH, "version_info.txt"))
coll = COLLECT(exe, a.binaries, a.datas, name="RaneenSMDR")
