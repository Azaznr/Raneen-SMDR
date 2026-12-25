"""Desktop UI: exactly two main screens (Call Logs, Settings) plus
Login and First-time Setup. Astryx design language, Arabic RTL /
English LTR, light/dark/system. The GUI talks to the service core via
IPC (or an in-process core for development); it never opens SQLite.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from PySide6.QtCore import QLocale, Qt, QTimer
from PySide6.QtGui import QShortcut, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDateEdit, QDialog, QFileDialog, QFormLayout,
    QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QPushButton, QSpinBox, QStackedWidget, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from .. import VERSION
from ..brand import ICON_SVG, LOGO_DARK_SVG, LOGO_SVG
from ..reports import COLUMNS, export_pdf, export_xlsx, row_values
from ..timeutil import available_timezones, system_timezone
from .i18n import Translator
from .theme import stylesheet


def logo_label(svg_path, width: int) -> QLabel:
    """Brand logo rendered from the shipped SVG (QtSvg); falls back
    to the wordmark text if rendering is unavailable."""
    label = QLabel(objectName="brandLogo")
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    try:
        from PySide6.QtCore import QByteArray
        from PySide6.QtGui import QIcon, QPixmap
        from PySide6.QtSvg import QSvgRenderer
        renderer = QSvgRenderer(QByteArray(svg_path.read_bytes()))
        height = max(1, round(width * renderer.defaultSize().height()
                              / renderer.defaultSize().width()))
        pixmap = QPixmap(width * 2, height * 2)
        pixmap.fill(Qt.GlobalColor.transparent)
        from PySide6.QtGui import QPainter
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        pixmap.setDevicePixelRatio(2)
        label.setPixmap(pixmap)
        label.setFixedSize(width, height)
    except Exception:
        label.setText("Raneen SMDR")
    return label


def app_icon():
    from PySide6.QtGui import QIcon
    return QIcon(str(ICON_SVG))


class LocalBackend:
    """In-process core (development / single-process trial only)."""

    def __init__(self, core):
        self.core, self.token = core, None

    def call(self, op, params=None):
        response = self.core.handle(op, params or {}, self.token)
        if op == "auth.login" and response.get("ok"):
            self.token = response["token"]
        if op == "auth.logout":
            self.token = None
        return response


class PipeBackend:
    """Installed product: GUI talks to the Windows collector service
    over the named pipe; it never opens SQLite/ProgramData directly."""

    def __init__(self):
        from ..ipc import NamedPipeClient
        self.client = NamedPipeClient()

    def call(self, op, params=None):
        try:
            return self.client.call(op, params or {})
        except ConnectionError as exc:
            code = str(exc)
            if code not in ("SERVICE_UNAVAILABLE",
                            "SERVICE_ACCESS_DENIED"):
                code = "SERVICE_UNAVAILABLE"
            return {"ok": False, "error": code}


class MainWindow(QMainWindow):
    def __init__(self, backend, lang="ar", appearance="system"):
        super().__init__()
        self.backend = backend
        self.tr = Translator(lang)
        self.appearance = appearance
        self.page, self.page_size, self.total = 1, 50, 0
        self.rows: list[dict] = []
        # Auth gate: nothing beyond setup/login is reachable until
        # login succeeds. Nav starts hidden/disabled and show_page
        # refuses; the service also rejects unauthenticated ops.
        self.authenticated = False
        self.service_available = False
        self.setup_required = True
        self.setWindowTitle("Raneen SMDR")
        self.setWindowIcon(app_icon())
        self.resize(1366, 768)
        self._build()
        self.apply_language(lang)
        self.apply_appearance(appearance)
        self._health_timer = QTimer(self)
        self._health_timer.setInterval(5000)
        self._health_timer.timeout.connect(self.refresh_health)
        self.refresh_health()

    # -- auth gate / health -------------------------------------------------
    def error_text(self, code) -> str:
        """Friendly localized message; raw codes never reach the UI."""
        code = str(code or "")
        if code.startswith("CONNECT_FAILED"):
            code = "CONNECT_FAILED"
        if code.startswith("BIND_FAILED") or "already in use" in code \
                or "Errno 98" in code or "Errno 10048" in code:
            code = "BIND_FAILED"
        return self.tr.t(f"err_{code}") if f"err_{code}" in \
            __import__("raneen_smdr.ui.i18n", fromlist=["STRINGS"]) \
            .STRINGS[self.tr.lang] else self.tr.t("err_generic")

    def _set_authenticated(self, value: bool):
        self.authenticated = value
        for widget in (self.nav_logs, self.nav_settings, self.logout_btn):
            widget.setVisible(value)
            widget.setEnabled(value)
        if not value:
            for btn in (self.nav_logs, self.nav_settings):
                btn.setProperty("active", False)
                btn.style().unpolish(btn)
                btn.style().polish(btn)

    def refresh_health(self):
        """Route by real state: unavailable -> guidance+retry (never
        a dead login), no account -> setup wizard, else login.
        Authenticated sessions are left alone."""
        if self.authenticated:
            return
        health = self.backend.call("health.get")
        if not health.get("ok"):
            self.service_available = False
            self._set_authenticated(False)
            self.stack.setCurrentWidget(self.login_page)
            denied = health.get("error") == "SERVICE_ACCESS_DENIED"
            self.login_error.setText(self.tr.t(
                "service_access_denied" if denied
                else "service_unavailable_guidance"))
            self.login_error.show()
            self.retry_btn.show()
            self.login_btn.setEnabled(False)
            self.login_user.setEnabled(False)
            self.login_pass.setEnabled(False)
            self.service_badge.setText(
                self.tr.t("service_unavailable_short"))
            self.service_badge.setToolTip(self.login_error.text())
            if not self._health_timer.isActive():
                self._health_timer.start()
            return
        self._health_timer.stop()
        self.service_available = True
        self.retry_btn.hide()
        self.login_btn.setEnabled(True)
        self.login_user.setEnabled(True)
        self.login_pass.setEnabled(True)
        self.login_error.hide()
        self.service_badge.setText(
            f"{self.tr.t('service')}: {self.tr.t('connected_state')}")
        self.service_badge.setToolTip("")
        self.setup_required = bool(
            health.get("setup_required", not health.get("configured")))
        self._set_authenticated(False)
        self.stack.setCurrentWidget(
            self.setup_page if self.setup_required else self.login_page)

    # -- construction -------------------------------------------------------
    def _build(self):
        root = QWidget(objectName="root")
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        sidebar = QWidget(objectName="sidebar")
        sidebar.setFixedWidth(240)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 24, 16, 16)
        side.setSpacing(8)
        # Full logo (white/teal variant on the navy sidebar).
        self.brand_logo = logo_label(LOGO_DARK_SVG, 200)
        self.brand_sub = QLabel("Avaya SMDR", objectName="brandSub")
        side.addWidget(self.brand_logo)
        side.addWidget(self.brand_sub)
        side.addSpacing(24)
        self.nav_logs = QPushButton(objectName="nav")
        self.nav_settings = QPushButton(objectName="nav")
        self.nav_logs.clicked.connect(lambda: self.show_page("logs"))
        self.nav_settings.clicked.connect(lambda: self.show_page("settings"))
        side.addWidget(self.nav_logs)
        side.addWidget(self.nav_settings)
        side.addStretch(1)
        self.service_badge = QLabel(objectName="badge")
        self.service_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.service_badge.setWordWrap(True)
        side.addWidget(self.service_badge)
        self.logout_btn = QPushButton(objectName="nav")
        self.logout_btn.clicked.connect(self.logout)
        side.addWidget(self.logout_btn)
        layout.addWidget(sidebar)

        self.stack = QStackedWidget()
        self.login_page = self._login_page()
        self.setup_page = self._setup_page()
        self.logs_page = self._logs_page()
        self.settings_page = self._settings_page()
        for page in (self.login_page, self.setup_page, self.logs_page,
                     self.settings_page):
            self.stack.addWidget(page)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)
        QShortcut(QKeySequence("Ctrl+R"), self, self.refresh_logs)
        self._idle = QTimer(self)
        self._idle.setInterval(60_000)
        self._idle.timeout.connect(self._check_idle)
        self._last_activity = datetime.now()

    def _card(self) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame(objectName="card")
        inner = QVBoxLayout(card)
        inner.setContentsMargins(16, 16, 16, 16)
        inner.setSpacing(12)
        return card, inner

    def _login_page(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.addStretch(1)
        card, inner = self._card()
        card.setMaximumWidth(420)
        card.setMinimumWidth(360)
        self.login_logo = logo_label(LOGO_SVG, 280)
        inner.addWidget(self.login_logo,
                        alignment=Qt.AlignmentFlag.AlignCenter)
        self.login_title = QLabel(objectName="pageTitle")
        self.login_sub = QLabel("Raneen SMDR · Avaya SMDR",
                                objectName="caption")
        self.login_user_label = QLabel(objectName="formLabel")
        self.login_user = QLineEdit()
        self.login_pass_label = QLabel(objectName="formLabel")
        self.login_pass = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.login_error = QLabel(objectName="bannerErr")
        self.login_error.hide()
        self.login_error.setWordWrap(True)
        self.login_btn = QPushButton(objectName="primary")
        self.login_btn.clicked.connect(self.do_login)
        self.retry_btn = QPushButton(objectName="primary")
        self.retry_btn.clicked.connect(self.refresh_health)
        self.retry_btn.hide()
        self.login_pass.returnPressed.connect(self.do_login)
        inner.addWidget(self.login_title)
        inner.addWidget(self.login_sub)
        inner.addWidget(self.login_error)
        inner.addWidget(self.login_user_label)
        inner.addWidget(self.login_user)
        inner.addWidget(self.login_pass_label)
        inner.addWidget(self.login_pass)
        inner.addWidget(self.login_btn)
        inner.addWidget(self.retry_btn)
        outer.addWidget(card, alignment=Qt.AlignmentFlag.AlignCenter)
        outer.addStretch(1)
        return page

    def _tz_combo(self, value=None):
        combo = QComboBox()
        combo.setEditable(False)
        combo.addItems(available_timezones())
        combo.setCurrentText(value or system_timezone())
        combo.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        return combo

    @staticmethod
    def _western(widget):
        """Western digits in numeric/IP fields even under Arabic UI
        (owner screenshot: port rendered ٩٠٠٠)."""
        widget.setLocale(QLocale(QLocale.Language.English,
                                QLocale.Country.UnitedStates))
        widget.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        return widget

    def _setup_page(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(24, 24, 24, 24)
        card, inner = self._card()
        card.setMaximumWidth(640)
        self.setup_logo = logo_label(LOGO_SVG, 280)
        inner.addWidget(self.setup_logo,
                        alignment=Qt.AlignmentFlag.AlignCenter)
        self.setup_title = QLabel(objectName="pageTitle")
        inner.addWidget(self.setup_title)
        self.setup_hint = QLabel(objectName="caption")
        self.setup_hint.setWordWrap(True)
        inner.addWidget(self.setup_hint)
        form = QFormLayout()
        form.setSpacing(12)
        form.setHorizontalSpacing(16)
        self.setup_lang = QComboBox()
        self.setup_lang.addItems(["العربية", "English"])
        self.setup_user = QLineEdit()
        self.setup_pass = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.setup_confirm = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.setup_company = QLineEdit()
        self.setup_mode = QComboBox()
        self.setup_pbx = self._western(QLineEdit())
        self.setup_bind = self._western(QLineEdit("0.0.0.0"))
        self.setup_port = self._western(
            QSpinBox(minimum=1, maximum=65535, value=9000))
        self.setup_port.setGroupSeparatorShown(False)
        self.setup_tz = self._tz_combo()  # system zone, dropdown only
        self._setup_labels = {}
        for key, widget in (("language", self.setup_lang),
                            ("company", self.setup_company),
                            ("username", self.setup_user),
                            ("password", self.setup_pass),
                            ("confirm", self.setup_confirm),
                            ("mode", self.setup_mode),
                            ("pbx_ip", self.setup_pbx),
                            ("bind_ip", self.setup_bind),
                            ("port", self.setup_port),
                            ("timezone", self.setup_tz)):
            label = QLabel(objectName="formLabel")
            self._setup_labels[key] = label
            form.addRow(label, widget)
        inner.addLayout(form)
        self.setup_error = QLabel(objectName="bannerErr")
        self.setup_error.hide()
        self.setup_error.setWordWrap(True)
        inner.addWidget(self.setup_error)
        self.setup_btn = QPushButton(objectName="primary")
        self.setup_btn.clicked.connect(self.do_setup)
        inner.addWidget(self.setup_btn)
        outer.addWidget(card, alignment=Qt.AlignmentFlag.AlignCenter)
        outer.addStretch(1)
        return page

    def _logs_page(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.setSpacing(16)
        header = QHBoxLayout()
        self.logs_title = QLabel(objectName="pageTitle")
        self.status_label = QLabel(objectName="caption")
        self.refresh_btn = QPushButton()
        self.refresh_btn.clicked.connect(self.refresh_logs)
        header.addWidget(self.logs_title)
        header.addStretch(1)
        header.addWidget(self.status_label)
        header.addWidget(self.refresh_btn)
        outer.addLayout(header)

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(16)
        self.kpis = {}
        for key in ("total_records", "incoming", "outgoing", "internal",
                    "not_connected"):
            card, inner = self._card()
            inner.setSpacing(4)
            chip = QLabel("●", objectName=(
                "kpiChipDanger" if key == "not_connected" else "kpiChip"))
            number = QLabel("0", objectName="kpiNumber")
            label = QLabel(objectName="kpiLabel")
            inner.addWidget(chip)
            inner.addWidget(label)
            inner.addWidget(number)
            self.kpis[key] = (number, label)
            kpi_row.addWidget(card, 1)
        outer.addLayout(kpi_row)
        self.unit_label = QLabel(objectName="caption")
        outer.addWidget(self.unit_label)

        filter_card, filter_inner = self._card()
        filters = QHBoxLayout()
        filters.setSpacing(8)
        self.f_extension = QLineEdit()
        self.f_phone = QLineEdit()
        self.f_from = QDateEdit(calendarPopup=True)
        self.f_to = QDateEdit(calendarPopup=True)
        today = datetime.now().date()
        from PySide6.QtCore import QDate
        self.f_from.setDate(QDate(today.year, today.month, 1))
        self.f_to.setDate(QDate(today.year, today.month, today.day))
        self.f_direction = QComboBox()
        self.f_status = QComboBox()
        self.f_min = self._western(QSpinBox(minimum=0, maximum=86400))
        self.f_max = self._western(QSpinBox(minimum=0, maximum=86400))
        self.search_btn = QPushButton(objectName="primary")
        self.search_btn.clicked.connect(lambda: self.refresh_logs(page=1))
        self.reset_btn = QPushButton()
        self.reset_btn.clicked.connect(self.reset_filters)
        for widget in (self.f_extension, self.f_phone, self.f_from, self.f_to,
                       self.f_direction, self.f_status, self.f_min,
                       self.f_max, self.search_btn, self.reset_btn):
            filters.addWidget(widget)
        filter_inner.addLayout(filters)
        outer.addWidget(filter_card)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.doubleClicked.connect(self.show_detail)
        outer.addWidget(self.table, 1)
        self.empty_card, empty_inner = self._card()
        self.empty_label = QLabel(objectName="emptyTitle")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_hint = QLabel(objectName="emptyHint")
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_inner.addWidget(self.empty_label)
        empty_inner.addWidget(self.empty_hint)
        self.empty_card.hide()
        outer.addWidget(self.empty_card)

        footer = QHBoxLayout()
        self.prev_btn = QPushButton()
        self.prev_btn.clicked.connect(
            lambda: self.refresh_logs(page=max(1, self.page - 1)))
        self.next_btn = QPushButton()
        self.next_btn.clicked.connect(lambda: self.refresh_logs(page=self.page + 1))
        self.page_label = QLabel(objectName="caption")
        self.page_size_box = QComboBox()
        self.page_size_box.addItems(["25", "50", "100"])
        self.page_size_box.setCurrentText("50")
        self.page_size_box.currentTextChanged.connect(
            lambda v: setattr(self, "page_size", int(v)) or self.refresh_logs(page=1))
        self.excel_btn = QPushButton()
        self.excel_btn.clicked.connect(lambda: self.export("xlsx"))
        self.pdf_btn = QPushButton()
        self.pdf_btn.clicked.connect(lambda: self.export("pdf"))
        self.print_btn = QPushButton()
        self.print_btn.clicked.connect(self.print_report)
        for widget in (self.prev_btn, self.page_label, self.next_btn,
                       self.page_size_box):
            footer.addWidget(widget)
        footer.addStretch(1)
        for widget in (self.excel_btn, self.pdf_btn, self.print_btn):
            footer.addWidget(widget)
        outer.addLayout(footer)
        return page

    def _settings_page(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.setSpacing(16)
        self.settings_title = QLabel(objectName="pageTitle")
        outer.addWidget(self.settings_title)
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs, 1)

        # Account
        account = QWidget()
        form = QFormLayout(account)
        form.setContentsMargins(24, 24, 24, 24)
        form.setSpacing(12)
        form.setHorizontalSpacing(16)
        self.acc_user = QLineEdit()
        self.acc_current = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.acc_new = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.acc_confirm = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self._acc_labels = {}
        for key, widget in (("username", self.acc_user),
                            ("current_password", self.acc_current),
                            ("new_password", self.acc_new),
                            ("confirm", self.acc_confirm)):
            label = QLabel(objectName="formLabel")
            self._acc_labels[key] = label
            form.addRow(label, widget)
        self.change_pass_btn = QPushButton(objectName="primary")
        self.change_pass_btn.clicked.connect(self.change_password)
        form.addRow(self.change_pass_btn)
        self.tabs.addTab(account, "")

        # Connection
        conn = QWidget()
        form = QFormLayout(conn)
        form.setContentsMargins(24, 24, 24, 24)
        form.setSpacing(12)
        form.setHorizontalSpacing(16)
        self.cfg_mode = QComboBox()
        self.cfg_pbx = self._western(QLineEdit())
        self.cfg_bind = self._western(QLineEdit())
        self.cfg_port = self._western(
            QSpinBox(minimum=1, maximum=65535))
        self.cfg_port.setGroupSeparatorShown(False)
        self.cfg_tz = self._tz_combo()
        self._cfg_labels = {}
        for key, widget in (("mode", self.cfg_mode), ("pbx_ip", self.cfg_pbx),
                            ("bind_ip", self.cfg_bind), ("port", self.cfg_port),
                            ("timezone", self.cfg_tz)):
            label = QLabel(objectName="formLabel")
            self._cfg_labels[key] = label
            form.addRow(label, widget)
        self.conn_status = QLabel(objectName="caption")
        form.addRow(self.conn_status)
        buttons = QHBoxLayout()
        self.test_btn = QPushButton()
        self.test_btn.clicked.connect(self.test_connection)
        self.apply_btn = QPushButton(objectName="primary")
        self.apply_btn.clicked.connect(self.apply_connection)
        buttons.addWidget(self.test_btn)
        buttons.addWidget(self.apply_btn)
        form.addRow(buttons)
        self.tabs.addTab(conn, "")

        # General
        general = QWidget()
        form = QFormLayout(general)
        form.setContentsMargins(24, 24, 24, 24)
        form.setSpacing(12)
        form.setHorizontalSpacing(16)
        self.gen_company = QLineEdit()
        self.gen_lang = QComboBox()
        self.gen_lang.addItems(["العربية", "English"])
        self.gen_tz = self._tz_combo()
        self.gen_appearance = QComboBox()
        self._gen_labels = {}
        for key, widget in (("company", self.gen_company),
                            ("language", self.gen_lang),
                            ("timezone", self.gen_tz),
                            ("appearance", self.gen_appearance)):
            label = QLabel(objectName="formLabel")
            self._gen_labels[key] = label
            form.addRow(label, widget)
        self.gen_save = QPushButton(objectName="primary")
        self.gen_save.clicked.connect(self.save_general)
        form.addRow(self.gen_save)
        self.tabs.addTab(general, "")

        # Data
        data = QWidget()
        inner = QVBoxLayout(data)
        inner.setContentsMargins(24, 24, 24, 24)
        inner.setSpacing(12)
        self.data_stats = QLabel(objectName="caption")
        inner.addWidget(self.data_stats)
        self.retention = self._western(QSpinBox(minimum=0, maximum=3650))
        self.retention_label = QLabel(objectName="formLabel")
        row = QHBoxLayout()
        row.addWidget(self.retention_label)
        row.addWidget(self.retention)
        inner.addLayout(row)
        self.backup_btn = QPushButton()
        self.backup_btn.clicked.connect(self.backup)
        self.restore_btn = QPushButton(objectName="danger")
        self.restore_btn.clicked.connect(self.restore)
        self.diag_btn = QPushButton()
        self.diag_btn.clicked.connect(self.diagnostics)
        for btn in (self.backup_btn, self.restore_btn, self.diag_btn):
            inner.addWidget(btn)
        inner.addStretch(1)
        self.tabs.addTab(data, "")

        # Contact / About / Updates (no invented contact details)
        for index in range(3):
            tab = QWidget()
            inner = QVBoxLayout(tab)
            inner.setContentsMargins(24, 24, 24, 24)
            inner.setSpacing(12)
            if index == 1:  # About: full logo above the text
                self.about_logo = logo_label(LOGO_SVG, 320)
                inner.addWidget(self.about_logo)
            label = QLabel(objectName="caption")
            label.setWordWrap(True)
            inner.addWidget(label)
            inner.addStretch(1)
            self.tabs.addTab(tab, "")
            if not hasattr(self, "_info_labels"):
                self._info_labels = []
            self._info_labels.append(label)
        return page

    # -- language / appearance ----------------------------------------------
    def apply_language(self, lang: str):
        self.tr = Translator(lang)
        t = self.tr.t
        app = QApplication.instance()
        if app:
            app.setLayoutDirection(Qt.LayoutDirection.RightToLeft if self.tr.rtl
                                   else Qt.LayoutDirection.LeftToRight)
        self.nav_logs.setText(t("call_logs"))
        self.nav_settings.setText(t("settings"))
        self.logout_btn.setText(t("logout"))
        self.login_title.setText(t("login"))
        self.login_user_label.setText(t("username"))
        self.login_pass_label.setText(t("password"))
        self.login_user.setPlaceholderText(t("username"))
        self.login_pass.setPlaceholderText(t("password"))
        self.login_btn.setText(t("login"))
        self.setup_title.setText(t("setup_title"))
        self.setup_hint.setText(t("setup_required_hint"))
        self.retry_btn.setText(t("retry"))
        self.setup_pass.setPlaceholderText(t("password_hint"))
        for key, label in self._setup_labels.items():
            label.setText(t(key))
        self.setup_btn.setText(t("finish"))
        for combo in (self.setup_mode, self.cfg_mode):
            combo.clear()
            combo.addItem(t("receive"), "receive")
            combo.addItem(t("connect"), "connect")
        self.logs_title.setText(t("call_logs"))
        self.refresh_btn.setText(t("refresh"))
        for key, (_num, label) in self.kpis.items():
            label.setText(t(key))
        self.unit_label.setText(t("unit_note"))
        self.f_extension.setPlaceholderText(t("extension"))
        self.f_phone.setPlaceholderText(t("phone"))
        self.f_min.setPrefix(t("min_duration") + " ")
        self.f_max.setPrefix(t("max_duration") + " ")
        self.search_btn.setText(t("search"))
        self.reset_btn.setText(t("reset"))
        self.prev_btn.setText(t("previous"))
        self.next_btn.setText(t("next"))
        self.excel_btn.setText(t("export_excel"))
        self.pdf_btn.setText(t("export_pdf"))
        self.print_btn.setText(t("print"))
        self.table.setHorizontalHeaderLabels(
            [ar if self.tr.rtl else en for _k, en, ar in COLUMNS])
        self.settings_title.setText(t("settings"))
        for i, key in enumerate(("account", "connection", "general", "data",
                                 "contact", "about", "updates")):
            self.tabs.setTabText(i, t(key))
        for key, label in {**self._acc_labels, **self._cfg_labels,
                           **self._gen_labels}.items():
            label.setText(t(key))
        self.change_pass_btn.setText(t("change_password"))
        self.test_btn.setText(t("test_connection"))
        self.apply_btn.setText(t("apply"))
        self.gen_save.setText(t("save"))
        self.retention_label.setText(t("retention"))
        self.backup_btn.setText(t("backup"))
        self.restore_btn.setText(t("restore"))
        self.diag_btn.setText(t("diagnostics"))
        self.gen_appearance.clear()
        self.gen_appearance.addItem(t("system"), "system")
        self.gen_appearance.addItem(t("light"), "light")
        self.gen_appearance.addItem(t("dark"), "dark")
        for combo, values in (
                (self.f_direction, ("all", "incoming", "outgoing", "internal",
                                    "unknown")),
                (self.f_status, ("all", "connected", "not_connected",
                                 "unknown"))):
            combo.clear()
            for value in values:
                combo.addItem(t(value), "" if value == "all" else value)
        self._info_labels[0].setText(t("free_product"))
        self._info_labels[1].setText(
            f"Raneen SMDR · {t('version')} {VERSION}\n{t('privacy')}")
        self._info_labels[2].setText(t("check_updates"))
        self.apply_appearance(self.appearance)

    def apply_appearance(self, appearance: str):
        mode = appearance
        if mode == "system":
            scheme = QApplication.instance().styleHints().colorScheme()
            mode = "dark" if scheme == Qt.ColorScheme.Dark else "light"
        self.setStyleSheet(stylesheet(mode, rtl=self.tr.rtl))
        # Logo variant follows the card surface: navy wordmark on
        # light, white wordmark on dark. Sidebar is always navy.
        variant = LOGO_DARK_SVG if mode == "dark" else LOGO_SVG
        for attr, width in (("login_logo", 280), ("setup_logo", 280),
                            ("about_logo", 320)):
            label = getattr(self, attr, None)
            if label is not None:
                fresh = logo_label(variant, width)
                label.setPixmap(fresh.pixmap())
                label.setFixedSize(fresh.size())

    # -- actions --------------------------------------------------------------
    def show_page(self, name: str):
        if not self.authenticated:
            # Locked until login: nav clicks/shortcuts cannot reach
            # Call Logs or Settings (owner auth-bypass screenshot).
            self.refresh_health()
            return
        self._last_activity = datetime.now()
        self.nav_logs.setProperty("active", name == "logs")
        self.nav_settings.setProperty("active", name == "settings")
        for btn in (self.nav_logs, self.nav_settings):
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self.stack.setCurrentWidget(
            self.logs_page if name == "logs" else self.settings_page)
        if name == "logs":
            self.refresh_logs()
        else:
            self.load_settings()

    def do_login(self):
        response = self.backend.call("auth.login", {
            "username": self.login_user.text(),
            "password": self.login_pass.text()})
        if response.get("ok"):
            self.login_error.hide()
            self.login_pass.clear()
            self._set_authenticated(True)
            self._idle.start()
            self.show_page("logs")
        else:
            if response.get("error") in ("SERVICE_UNAVAILABLE",
                                         "SERVICE_ACCESS_DENIED",
                                         "NOT_CONFIGURED"):
                self.refresh_health()
                return
            self.login_error.setText(
                self.error_text(response.get("error")))
            self.login_error.show()

    def do_setup(self):
        if self.setup_pass.text() != self.setup_confirm.text():
            self.setup_error.setText(self.tr.t("confirm_mismatch"))
            self.setup_error.show()
            return
        lang = "ar" if self.setup_lang.currentIndex() == 0 else "en"
        response = self.backend.call("setup.initialize", {
            "username": self.setup_user.text(),
            "password": self.setup_pass.text(),
            "config": {"mode": self.setup_mode.currentData(),
                       "pbx_ip": self.setup_pbx.text().strip(),
                       "bind_ip": self.setup_bind.text().strip() or "0.0.0.0",
                       "port": self.setup_port.value(),
                       "pbx_timezone": self.setup_tz.currentText(),
                       "display_timezone": self.setup_tz.currentText(),
                       "company_name": self.setup_company.text().strip(),
                       "language": lang}})
        if response.get("ok"):
            self.setup_pass.clear()
            self.setup_confirm.clear()
            self.apply_language(lang)
            self.refresh_health()  # now routes to login
        else:
            self.setup_error.setText(
                self.error_text(response.get("error")))
            self.setup_error.show()

    def logout(self):
        if self.authenticated:
            self.backend.call("auth.logout")
        self._idle.stop()
        self._set_authenticated(False)
        self.table.setRowCount(0)
        self.rows = []
        self.total = 0
        for number, _label in self.kpis.values():
            number.setText("0")
        for field in (self.login_pass, self.acc_current, self.acc_new,
                      self.acc_confirm, self.setup_pass,
                      self.setup_confirm):
            field.clear()
        self.refresh_health()

    def _check_idle(self):
        config = self.backend.call("config.get").get("config", {})
        minutes = config.get("idle_lock_minutes", 15)
        if datetime.now() - self._last_activity > timedelta(minutes=minutes):
            self.logout()

    def current_filter(self) -> dict:
        tz = timezone.utc
        start = datetime(self.f_from.date().year(), self.f_from.date().month(),
                         self.f_from.date().day(), tzinfo=tz)
        end = datetime(self.f_to.date().year(), self.f_to.date().month(),
                       self.f_to.date().day(), tzinfo=tz) + timedelta(days=1)
        return {
            "extension": self.f_extension.text().strip(),
            "phone_contains": self.f_phone.text().strip(),
            "date_from_utc": start.strftime("%Y-%m-%dT%H:%M:%S.000000Z"),
            "date_to_utc": end.strftime("%Y-%m-%dT%H:%M:%S.000000Z"),
            "directions": [self.f_direction.currentData()]
            if self.f_direction.currentData() else [],
            "statuses": [self.f_status.currentData()]
            if self.f_status.currentData() else [],
            "min_connected_s": self.f_min.value() or None,
            "max_connected_s": self.f_max.value() or None,
        }

    def reset_filters(self):
        self.f_extension.clear()
        self.f_phone.clear()
        self.f_direction.setCurrentIndex(0)
        self.f_status.setCurrentIndex(0)
        self.f_min.setValue(0)
        self.f_max.setValue(0)
        self.refresh_logs(page=1)

    def refresh_logs(self, page: int | None = None):
        if not self.authenticated:
            return
        if page is not None:
            self.page = page
        self._last_activity = datetime.now()
        filt = self.current_filter()
        result = self.backend.call("calls.query", {
            "filter": filt, "page": self.page, "page_size": self.page_size})
        summary = self.backend.call("calls.summary", {"filter": filt})
        status = self.backend.call("collector.status")
        if not result.get("ok"):
            if result.get("error") in ("AUTH_REQUIRED",
                                       "SERVICE_UNAVAILABLE",
                                       "SERVICE_ACCESS_DENIED"):
                self.logout()
            return
        self.rows, self.total = result["rows"], result["total"]
        self.table.setRowCount(len(self.rows))
        for r, row in enumerate(self.rows):
            for c, value in enumerate(row_values(row, self.tr.lang)):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(r, c, item)
        for key, (number, _label) in self.kpis.items():
            number.setText(str(summary.get(key, 0)))
        pages = max(1, (self.total + self.page_size - 1) // self.page_size)
        self.page_label.setText(
            f"{self.tr.t('page')} {self.page} {self.tr.t('of')} {pages}"
            f" · {self.total}")
        self.empty_label.setText(self.tr.t("no_data"))
        self.empty_hint.setText(self.tr.t("no_data_hint"))
        self.empty_card.setVisible(self.total == 0)
        state = status.get("state", "unconfigured")
        # Collector states: listening|connected|reconnecting|degraded|
        # unconfigured|stopped. 'connected' (connect mode) is healthy.
        label = {"connected": "connected_state"}.get(state, state)
        if label not in ('listening', 'connected_state', 'reconnecting',
                         'degraded', 'unconfigured', 'stopped'):
            label = 'degraded'
        self.service_badge.setText(
            f"{self.tr.t('service')}: {self.tr.t(label)}")
        self.status_label.setText(
            f"{self.tr.t('last_received')}: "
            f"{status.get('last_received_utc') or self.tr.t('waiting')}")

    def show_detail(self, index):
        row = self.rows[index.row()]
        detail = self.backend.call("calls.detail",
                                   {"leg_id": row["id"]}).get("detail") or row
        dialog = QDialog(self)
        dialog.setWindowTitle(self.tr.t("details"))
        dialog.setMinimumWidth(480)
        inner = QVBoxLayout(dialog)
        inner.setContentsMargins(24, 24, 24, 24)
        inner.setSpacing(12)
        title = QLabel(self.tr.t("details"), objectName="dialogTitle")
        inner.addWidget(title)
        form = QFormLayout()
        form.setSpacing(8)
        form.setHorizontalSpacing(16)
        inner.addLayout(form)
        for key in ("start_original", "caller", "called", "dialed",
                    "party1_device", "party1_name", "party2_device",
                    "party2_name", "pbx_call_id", "continuation",
                    "connected_s", "ring_s", "hold_s", "park_s",
                    "direction", "status", "time_quality", "parse_state"):
            value = QLabel(str(detail.get(key, "—")))
            value.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse)
            value.setWordWrap(True)
            form.addRow(QLabel(key, objectName="detailKey"), value)
        close = QPushButton(self.tr.t("close"), objectName="primary")
        close.clicked.connect(dialog.accept)
        inner.addWidget(close)
        dialog.exec()

    def _export_rows(self):
        result = self.backend.call("calls.query", {
            "filter": self.current_filter(), "page": 1, "page_size": 500})
        rows = result.get("rows", [])
        total, page = result.get("total", 0), 2
        while len(rows) < total:
            result = self.backend.call("calls.query", {
                "filter": self.current_filter(), "page": page,
                "page_size": 500})
            page_rows = result.get("rows", [])
            if not page_rows:
                break  # total shrank mid-export; never loop forever
            rows.extend(page_rows)
            page += 1
        summary = self.backend.call(
            "calls.summary", {"filter": self.current_filter()})
        config = self.backend.call("config.get").get("config", {})
        return rows, summary, config.get("company_name", "")

    def export(self, kind: str):
        filt = self.current_filter()
        if not any([filt["extension"], filt["phone_contains"],
                    filt["directions"], filt["statuses"]]):
            if QMessageBox.question(self, "Raneen SMDR",
                                    self.tr.t("export_all_confirm")) \
                    != QMessageBox.StandardButton.Yes:
                return
        path, _ = QFileDialog.getSaveFileName(
            self, "", f"raneen-smdr.{kind}",
            "Excel (*.xlsx)" if kind == "xlsx" else "PDF (*.pdf)")
        if not path:
            return
        rows, summary, company = self._export_rows()
        try:
            if kind == "xlsx":
                export_xlsx(iter(rows), path, company, self.tr.lang, summary)
            else:
                export_pdf(rows, path, company, self.tr.lang, summary)
            QMessageBox.information(self, "Raneen SMDR", self.tr.t("saved"))
        except Exception as exc:
            QMessageBox.warning(self, self.tr.t("error"), str(exc))

    def print_report(self):
        from PySide6.QtGui import QTextDocument
        from PySide6.QtPrintSupport import QPrintDialog, QPrinter
        from ..reports import build_report_html
        rows, summary, company = self._export_rows()
        printer = QPrinter()
        if QPrintDialog(printer, self).exec():
            doc = QTextDocument()
            doc.setHtml(build_report_html(rows, company, self.tr.lang, summary))
            doc.print_(printer)

    # -- settings -------------------------------------------------------------
    def load_settings(self):
        if not self.authenticated:
            return
        config = self.backend.call("config.get").get("config", {})
        self.cfg_mode.setCurrentIndex(
            0 if config.get("mode") == "receive" else 1)
        self.cfg_pbx.setText(config.get("pbx_ip", ""))
        self.cfg_bind.setText(config.get("bind_ip", "0.0.0.0"))
        self.cfg_port.setValue(config.get("port", 9000))
        self.cfg_tz.setCurrentText(config.get("pbx_timezone") or system_timezone())
        self.gen_company.setText(config.get("company_name", ""))
        self.gen_lang.setCurrentIndex(
            0 if config.get("language", "ar") == "ar" else 1)
        self.gen_tz.setCurrentText(config.get("display_timezone") or system_timezone())
        self.retention.setValue(config.get("retention_days", 0))
        status = self.backend.call("collector.status")
        state = status.get("state") or "unconfigured"
        label = {"connected": "connected_state"}.get(state, state)
        if label not in ("listening", "connected_state", "reconnecting",
                         "degraded", "unconfigured", "stopped"):
            label = "degraded"
        self.conn_status.setText(
            f"{self.tr.t(label)} · {self.tr.t('last_received')}: "
            f"{status.get('last_received_utc') or self.tr.t('waiting')}")
        stats = self.backend.call("data.stats")
        self.data_stats.setText(
            f"{self.tr.t('db_size')}: {stats.get('db_bytes', 0)} B · "
            f"{self.tr.t('total_records')}: {stats.get('legs', 0)}")

    def _connection_params(self):
        return {"mode": self.cfg_mode.currentData(),
                "pbx_ip": self.cfg_pbx.text().strip(),
                "bind_ip": self.cfg_bind.text().strip() or "0.0.0.0",
                "port": self.cfg_port.value(),
                "pbx_timezone": self.cfg_tz.currentText()}

    def test_connection(self):
        result = self.backend.call("collector.test", self._connection_params())
        detail = result.get("detail")
        QMessageBox.information(
            self, "Raneen SMDR",
            self.tr.t(detail) if detail in ("already_listening",
                                            "port_free", "tcp_connected")
            else self.error_text(result.get("error")))

    def apply_connection(self):
        result = self.backend.call("config.apply", self._connection_params())
        QMessageBox.information(
            self, "Raneen SMDR",
            self.tr.t("saved") if result.get("ok")
            else self.error_text(result.get("error")))
        self.load_settings()

    def save_general(self):
        lang = "ar" if self.gen_lang.currentIndex() == 0 else "en"
        appearance = self.gen_appearance.currentData()
        result = self.backend.call("config.apply", {
            "company_name": self.gen_company.text().strip(),
            "language": lang,
            "display_timezone": self.gen_tz.currentText(),
            "appearance": appearance,
            "retention_days": self.retention.value()})
        if result.get("ok"):
            self.apply_language(lang)
            self.apply_appearance(appearance)
            QMessageBox.information(self, "Raneen SMDR", self.tr.t("saved"))

    def change_password(self):
        if self.acc_new.text() != self.acc_confirm.text():
            QMessageBox.warning(self, self.tr.t("error"),
                                self.tr.t("confirm_mismatch"))
            return
        result = self.backend.call("auth.change_password", {
            "current": self.acc_current.text(), "new": self.acc_new.text()})
        QMessageBox.information(
            self, "Raneen SMDR",
            self.tr.t("saved") if result.get("ok")
            else self.error_text(result.get("error")))

    def backup(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "", "raneen-smdr-backup.sqlite3", "SQLite (*.sqlite3)")
        if not path:
            return
        import shutil
        if hasattr(self.backend, "core"):
            self.backend.core.db.backup_to(path)
        else:
            # Service creates the consistent backup in backups/; GUI
            # copies it (and its manifest) to the chosen destination.
            result = self.backend.call("data.backup")
            if not result.get("ok"):
                QMessageBox.warning(self, "Raneen SMDR",
                                    self.error_text(result.get("error")))
                return
            shutil.copyfile(result["path"], path)
            manifest = result["path"] + ".manifest.json"
            try:
                shutil.copyfile(manifest, path + ".manifest.json")
            except OSError as exc:
                # Backup without its checksum manifest is not the
                # verified artifact the user expects; say so.
                QMessageBox.warning(
                    self, "Raneen SMDR",
                    f"backup saved but manifest copy failed: {exc}")
                return
        QMessageBox.information(self, "Raneen SMDR", self.tr.t("saved"))

    def restore(self):
        if QMessageBox.question(self, "Raneen SMDR",
                                self.tr.t("restore_confirm")) \
                != QMessageBox.StandardButton.Yes:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "", "", "SQLite (*.sqlite3)")
        if not path:
            return
        if hasattr(self.backend, "core"):
            from ..backup import restore_database
            ok, message = restore_database(self.backend.core, path)
        else:
            # Stage the candidate where the service can validate it;
            # the service only accepts a basename inside staging/.
            import os
            import shutil
            import uuid
            stats = self.backend.call("data.stats")
            staging = stats.get("staging_dir")
            if not staging:
                QMessageBox.warning(self, "Raneen SMDR",
                                    self.tr.t("service_unavailable"))
                return
            name = f"restore-{uuid.uuid4().hex}.sqlite3"
            shutil.copyfile(path, os.path.join(staging, name))
            manifest = path + ".manifest.json"
            if os.path.exists(manifest):
                shutil.copyfile(manifest,
                                os.path.join(staging, name + ".manifest.json"))
            result = self.backend.call("data.restore", {"filename": name})
            ok = bool(result.get("ok"))
            message = self.tr.t("saved") if ok else \
                self.error_text(result.get("error"))
        QMessageBox.information(self, "Raneen SMDR", message)
        if ok:
            self.logout()

    def diagnostics(self):
        result = self.backend.call("diagnostics.get")
        path, _ = QFileDialog.getSaveFileName(
            self, "", "raneen-smdr-diagnostics.json", "JSON (*.json)")
        if path:
            import json
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(result, fh, ensure_ascii=False, indent=2,
                          default=str)
