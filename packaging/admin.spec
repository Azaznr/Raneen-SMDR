# PyInstaller onedir spec: OS-admin account reset tool. Build on Windows.
# Entry is a top-level launcher in scripts/ (absolute imports
# only); never point Analysis at a package module, which
# PyInstaller runs as __main__ with no parent package.
import os
ROOT = os.path.dirname(SPECPATH)
a = Analysis([os.path.join(ROOT, "scripts", "admin_entry.py")],
             pathex=[os.path.join(ROOT, "src")],
             excludes=["tkinter", "PySide6"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True,
          name="RaneenSMDRAdmin", console=True, uac_admin=True,
          version=os.path.join(SPECPATH, "version_info.txt"))
coll = COLLECT(exe, a.binaries, a.datas, name="RaneenSMDRAdmin")
