# PyInstaller onedir spec: desktop UI. Build on Windows x64 only.
# Paths are anchored to this spec file (SPECPATH), not the caller's cwd.
# Entry MUST be the top-level launcher scripts/ui_entry.py, never a
# module inside the raneen_smdr package: PyInstaller runs the entry
# as __main__ with no parent package, so a package __main__.py entry
# crashes with "attempted relative import with no known parent
# package" (0.9.1-rc.2 installed-exe crash).
#
# PySide6 MUST be bundled explicitly. All PySide6 imports in the app
# are function-local (lazy UI import), and on the Windows runner the
# frozen exe shipped without PySide6 at all, crashing at startup
# with "No module named 'PySide6'" (0.9.1-rc.2 owner screenshot)
# while the simulator smoke passed because it never imports Qt.
# So: fail the build loudly if PySide6 is not importable in the
# build environment, and collect_all() it instead of relying on
# static analysis reaching the lazy imports.
import os

try:
    # Presence check only: importing QtWidgets here would also
    # require system GL libraries, which is not what this guards.
    import importlib.util
    import PySide6  # noqa: F401
    if importlib.util.find_spec("PySide6.QtWidgets") is None:
        raise ImportError("PySide6.QtWidgets not found")
except ImportError as exc:
    raise SystemExit(
        "ui.spec: PySide6 is not importable in the build "
        f"environment ({exc}). Install requirements.lock "
        "(PySide6-Essentials) before building; refusing to produce "
        "a UI exe without Qt.")

from PyInstaller.utils.hooks import collect_all, collect_data_files

ROOT = os.path.dirname(SPECPATH)
qt_datas, qt_binaries, qt_hiddenimports = collect_all("PySide6")
a = Analysis([os.path.join(ROOT, "scripts", "ui_entry.py")],
             pathex=[os.path.join(ROOT, "src")],
             datas=(collect_data_files("tzdata") + qt_datas
                    + [(os.path.join(ROOT, "src", "raneen_smdr", "assets"),
                        "raneen_smdr/assets"),
                       (os.path.join(ROOT, "docs", "avaya-setup-ar.md"),
                        "docs"),
                       (os.path.join(ROOT, "docs", "avaya-setup-en.md"),
                        "docs")]),
             binaries=qt_binaries,
             hiddenimports=(["win32pipe", "win32file", "win32security",
                             "PySide6", "PySide6.QtCore",
                             "PySide6.QtGui", "PySide6.QtWidgets",
                             "PySide6.QtPrintSupport", "PySide6.QtSvg"]
                            + qt_hiddenimports),
             excludes=["tkinter"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="RaneenSMDR",
          console=False, uac_admin=False,
          icon=os.path.join(SPECPATH, "raneen.ico"),
          version=os.path.join(SPECPATH, "version_info.txt"))
coll = COLLECT(exe, a.binaries, a.datas, name="RaneenSMDR")
