"""Frozen-exe entry-point regression tests.

0.9.1-rc.2 crashed on Windows right after install:

    File "raneen_smdr\\__main__.py", line 89, in <module>
    File "raneen_smdr\\__main__.py", line 20, in main
    ImportError: attempted relative import with no known parent package

Root cause: packaging/ui.spec pointed PyInstaller at the package
module src/raneen_smdr/__main__.py. PyInstaller runs its entry script
as a top-level __main__ with no parent package, so relative imports
in that module fail. The service/admin specs already used top-level
launchers in scripts/; the UI spec did not.

These tests simulate the frozen context (entry script executed as a
top-level module with no parent package) for every spec, without
needing PyInstaller or Windows.
"""
import ast
import importlib.util
import os
import pathlib
import re
import socket
import subprocess
import sys
import threading

ROOT = pathlib.Path(__file__).parent.parent
SPECS = ["ui.spec", "service.spec", "admin.spec"]


def spec_entry(spec_name: str) -> pathlib.Path:
    """First Analysis([...]) path in a spec, resolved against ROOT."""
    text = (ROOT / "packaging" / spec_name).read_text()
    match = re.search(r"Analysis\(\[os\.path\.join\(ROOT,\s*([^)]+)\)\]",
                      text)
    assert match, f"{spec_name}: cannot find Analysis entry path"
    parts = re.findall(r'"([^"]+)"', match.group(1))
    return ROOT.joinpath(*parts)


def test_every_spec_entry_is_top_level_launcher_outside_package():
    for spec in SPECS:
        entry = spec_entry(spec)
        assert entry.exists(), f"{spec}: entry {entry} missing"
        # Entry must live in scripts/, never inside the package:
        # a package module run as __main__ has no parent package.
        assert entry.parent == ROOT / "scripts", (
            f"{spec}: entry {entry} is not a scripts/ launcher")
        assert "raneen_smdr" not in entry.parts[:-1]


def test_launchers_use_absolute_imports_only():
    for spec in SPECS:
        entry = spec_entry(spec)
        tree = ast.parse(entry.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert node.level == 0, (
                    f"{entry.name}: relative import "
                    f"{'.' * node.level}{node.module or ''} would "
                    f"crash the frozen exe")
        # And it must actually import the package absolutely.
        assert "from raneen_smdr" in entry.read_text()


def test_package_main_has_no_relative_imports():
    """Defense in depth: even run as a plain script, __main__.py
    must not die on a relative import."""
    tree = ast.parse(
        (ROOT / "src" / "raneen_smdr" / "__main__.py").read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0


def _load_as_top_level(entry: pathlib.Path):
    """Execute a launcher the way PyInstaller does: top-level module,
    __package__ empty. The __main__ guard keeps main() from running,
    but every top-level import executes."""
    name = f"frozen_sim_{entry.stem}"
    spec = importlib.util.spec_from_file_location(name, entry)
    module = importlib.util.module_from_spec(spec)
    assert not module.__package__
    spec.loader.exec_module(module)
    return module


def test_launchers_import_in_frozen_context():
    for spec in SPECS:
        module = _load_as_top_level(spec_entry(spec))
        assert module is not None


def _run_frozen(entry: pathlib.Path, args, **kwargs):
    """Run a launcher as a script: exactly PyInstaller's invocation
    (entry executed as __main__, no parent package)."""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src")
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    return subprocess.run(
        [sys.executable, str(entry), *args],
        capture_output=True, text=True, timeout=60, env=env, **kwargs)


def test_ui_launcher_runs_command_as_main_script():
    """Functional frozen simulation: ui_entry.py as __main__ running
    a real command that reaches the imports inside main() (the exact
    line-20 import that crashed), sending one simulator record to a
    loopback listener."""
    received = []
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]

    def accept():
        conn, _ = listener.accept()
        with conn:
            received.append(conn.recv(65536))

    thread = threading.Thread(target=accept, daemon=True)
    thread.start()
    try:
        result = _run_frozen(
            ROOT / "scripts" / "ui_entry.py",
            ["simulator", "--host", "127.0.0.1",
             "--port", str(port), "--count", "1"])
    finally:
        listener.close()
    thread.join(timeout=5)
    assert result.returncode == 0, result.stderr
    assert "attempted relative import" not in result.stderr
    assert received and b"," in received[0]


def test_admin_launcher_runs_as_main_script():
    result = _run_frozen(ROOT / "scripts" / "admin_entry.py",
                         ["--help"])
    assert result.returncode == 0, result.stderr
    assert "attempted relative import" not in result.stderr


def test_workflow_copy_in_docs_is_identical():
    assert (ROOT / "docs" / "build-windows-workflow.yml").read_text() == \
        (ROOT / ".github" / "workflows" / "build-windows.yml").read_text()


def test_workflow_has_frozen_entry_smoke():
    workflow = (ROOT / "docs" / "build-windows-workflow.yml").read_text()
    assert "relative-import guard" in workflow
    assert "MainWindowHandle" in workflow


def test_ui_spec_bundles_pyside6_explicitly():
    """0.9.1-rc.2 shipped a UI exe without PySide6: every PySide6
    import is function-local, and nothing failed when the bundle
    lacked Qt. The spec must collect_all PySide6, refuse to build
    when it is not importable, and never exclude it."""
    spec = (ROOT / "packaging" / "ui.spec").read_text()
    assert 'collect_all("PySide6")' in spec
    assert "import PySide6" in spec
    assert "refusing to produce" in spec
    assert '"PySide6.QtWidgets"' in spec
    assert '"PySide6.QtPrintSupport"' in spec
    excludes = spec.split("excludes=")[1]
    assert "PySide6" not in excludes


def test_ui_check_command_imports_pyside6():
    """The frozen smoke target must import Qt; the simulator
    command does not, which is how the missing-PySide6 bundle
    passed CI."""
    main = (ROOT / "src" / "raneen_smdr" / "__main__.py").read_text()
    assert '"ui-check"' in main
    assert "from PySide6.QtWidgets import QApplication" in main
    workflow = (ROOT / "docs" / "build-windows-workflow.yml").read_text()
    assert '"ui-check"' in workflow
    assert "_internal\\PySide6" in workflow
    assert "import PySide6" in workflow


def test_ui_launcher_ui_check_as_main_script():
    try:
        from PySide6.QtWidgets import QApplication  # noqa: F401
    except ImportError as exc:  # e.g. Linux VM without libEGL
        import pytest
        pytest.skip(f"QtWidgets not importable here: {exc}")
    result = _run_frozen(ROOT / "scripts" / "ui_entry.py", ["ui-check"])
    assert result.returncode == 0, result.stderr
    assert "ui-check ok" in result.stdout
