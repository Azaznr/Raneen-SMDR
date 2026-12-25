# PyInstaller onedir spec: OS-admin account reset tool. Build on Windows.
a = Analysis(["../scripts/admin_entry.py"], pathex=["../src"],
             excludes=["tkinter", "PySide6"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True,
          name="RaneenSMDRAdmin", console=True, uac_admin=True)
coll = COLLECT(exe, a.binaries, a.datas, name="RaneenSMDRAdmin")
