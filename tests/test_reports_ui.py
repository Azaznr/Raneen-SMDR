"""Export + UI smoke tests (Qt offscreen)."""
import os
from datetime import datetime

import pytest

pytest.importorskip("PySide6")

from raneen_smdr.reports import export_pdf, export_xlsx
from raneen_smdr.service_core import ServiceCore
from raneen_smdr.simulator import sample_records, send_records

BASE = datetime(2026, 12, 25, 9, 0, 0)


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


def seeded_core(tmp_path):
    import socket, time
    core = ServiceCore(str(tmp_path / "data"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    core.handle("setup.initialize", {
        "username": "admin", "password": "correct horse battery",
        "config": {"mode": "receive", "pbx_ip": "127.0.0.1",
                   "bind_ip": "127.0.0.1", "port": port,
                   "company_name": "شركة الاختبار"}}, None)
    send_records("127.0.0.1", port, sample_records(6, BASE))
    # Poll, never a fixed sleep: slow Windows CI runners flake on it.
    deadline = time.monotonic() + 10.0
    while core.db.stats()["legs"] < 6 and time.monotonic() < deadline:
        time.sleep(0.05)
    assert core.db.stats()["legs"] == 6
    return core


def test_xlsx_and_pdf_export(qapp, tmp_path):
    core = seeded_core(tmp_path)
    try:
        from raneen_smdr.db import CallFilter
        rows = list(core.db.iter_calls(CallFilter()))
        assert len(rows) == 6
        xlsx = str(tmp_path / "report.xlsx")
        assert export_xlsx(iter(rows), xlsx, "شركة الاختبار", "ar",
                           core.db.summary(CallFilter())) == 6
        from openpyxl import load_workbook
        wb = load_workbook(xlsx)
        ws = wb.active
        values = [c.value for row in ws.iter_rows() for c in row]
        assert "0555000111" in values  # leading zero preserved as text
        pdf = str(tmp_path / "report.pdf")
        assert export_pdf(rows, pdf, "شركة الاختبار", "ar") == 6
        assert open(pdf, "rb").read(4) == b"%PDF"
    finally:
        core.stop()


def test_formula_injection_neutralized(tmp_path):
    rows = [{"start_original": "2026/12/25 09:00:00", "caller": "=cmd|'x'",
             "called": "201", "dialed": "201", "direction": "incoming",
             "connected_s": 1, "ring_s": 1, "status": "connected",
             "pbx_call_id": "1", "parse_state": "accepted",
             "time_quality": "verified", "party1_device": "T1",
             "party2_device": "E201"}]
    xlsx = str(tmp_path / "inj.xlsx")
    export_xlsx(iter(rows), xlsx, "", "en")
    from openpyxl import load_workbook
    values = [c.value for row in load_workbook(xlsx).active.iter_rows()
              for c in row]
    assert "'=cmd|'x'" in values


def test_ui_login_and_logs(qapp, tmp_path):
    core = seeded_core(tmp_path)
    try:
        from raneen_smdr.ui.main_window import LocalBackend, MainWindow
        window = MainWindow(LocalBackend(core), lang="ar")
        assert window.stack.currentWidget() is window.login_page
        window.login_user.setText("admin")
        window.login_pass.setText("correct horse battery")
        window.do_login()
        assert window.stack.currentWidget() is window.logs_page
        window.f_from.setDate(window.f_from.date().addYears(-1))
        window.refresh_logs(page=1)
        assert window.table.rowCount() == 6
        window.show_page("settings")
        assert window.stack.currentWidget() is window.settings_page
        window.apply_language("en")
        assert window.nav_logs.text() == "Call Logs"
        window.apply_appearance("dark")
        window.logout()
        assert window.stack.currentWidget() is window.login_page
        assert window.table.rowCount() == 0  # no data after logout
    finally:
        core.stop()
