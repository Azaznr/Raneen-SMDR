# PyInstaller onedir spec: desktop UI. Build on Windows x64 only.
# Paths are anchored to this spec file (SPECPATH), not the caller's cwd.
# Entry MUST be the top-level launcher scripts/ui_entry.py, never a
# module inside the raneen_smdr package: PyInstaller runs the entry
# as __main__ with no parent package, so a package __main__.py entry
# crashes with "attempted relative import with no known parent
# package" (0.9.1-rc.2 installed-exe crash).
import os
from PyInstaller.utils.hooks import collect_data_files
ROOT = os.path.dirname(SPECPATH)
a = Analysis([os.path.join(ROOT, "scripts", "ui_entry.py")],
             pathex=[os.path.join(ROOT, "src")],
             datas=collect_data_files("tzdata"),
             hiddenimports=["win32pipe", "win32file", "win32security"],
             excludes=["tkinter"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="RaneenSMDR",
          console=False, uac_admin=False,
          version=os.path.join(SPECPATH, "version_info.txt"))
coll = COLLECT(exe, a.binaries, a.datas, name="RaneenSMDR")
