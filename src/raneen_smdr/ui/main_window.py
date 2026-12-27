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
    QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPushButton, QScrollArea, QSpinBox,
    QStackedWidget, QTableWidget, QTextBrowser, QTextEdit,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from .. import VERSION
from ..about import FLOW_STEPS, LICENSES, SECTIONS
from ..brand import ICON_SVG, LOGO_DARK_SVG, LOGO_SVG
from ..reports import (COLUMNS, export_pdf, export_xlsx,
                       print_report as render_print_report, row_values)
from ..firewall import collector_program_path, launch_elevated_repair
from ..support import CHANNELS, find_guide, load_license_entries, mailto_url
from ..timeutil import available_timezones, system_timezone
from .i18n import Translator
from .log_state import (clock_drift_date, empty_state, format_duration,
                        pagination, pbx_badge_key, records_signature,
                        service_badge_key)
from .settings_state import (BACKUP_SCHEDULES, DATETIME_FORMATS,
                             PAGE_SIZES, REFRESH_SECONDS,
                             RETENTION_CHOICES, format_bytes, valid_ip)
from ..timeutil import format_datetime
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
        self._collector_state = "unconfigured"
        self._empty_kind = None
        self._db_total = None
        self._dt_format = "yyyy-MM-dd HH:mm:ss"
        self._display_tz = system_timezone()
        self._auto_refresh = True
        self._records_signature = None
        self._clock_drift_date = None
        self._exporting = False
        self._config = {}
        self.setWindowTitle("Raneen SMDR")
        self.setWindowIcon(app_icon())
        self.resize(1366, 768)
        self._build()
        self.apply_language(lang)
        self.apply_appearance(appearance)
        self._health_timer = QTimer(self)
        self._health_timer.setInterval(5000)
        self._health_timer.timeout.connect(self.refresh_health)
        self._auto_timer = QTimer(self)
        self._auto_timer.timeout.connect(self._auto_refresh_logs)
        self.refresh_health()

    # -- auth gate / health -------------------------------------------------
    def error_text(self, code) -> str:
        """Friendly localized message; raw codes never reach the UI."""
        code = str(code or "")
        if code.startswith("RESTORE_FAILED"):
            code = "INTEGRITY_FAILED"
        if code.startswith("BIND_FAILED") or "already in use" in code \
                or "Errno 98" in code or "Errno 10048" in code:
            code = "BIND_FAILED"
        return self.tr.t(f"err_{code}") if f"err_{code}" in \
            __import__("raneen_smdr.ui.i18n", fromlist=["STRINGS"]) \
            .STRINGS[self.tr.lang] else self.tr.t("err_generic")

    # -- status badges: service != PBX connection -------------------------
    _BADGE_KINDS = {"service_running": "badgeSuccess",
                    "service_stopped": "badgeDanger",
                    "pbx_connected": "badgeSuccess",
                    "pbx_listening": "badgeWarning",
                    "pbx_not_configured": "badgeNeutral",
                    "pbx_failed": "badgeDanger"}

    def _set_badge(self, label, text, kind):
        label.setText(text)
        label.setObjectName(self._BADGE_KINDS.get(kind, "badgeNeutral"))
        label.style().unpolish(label)
        label.style().polish(label)

    def _update_status_badges(self, service_reachable, collector_state=None):
        """Two separate facts, two badges (owner model): the Windows
        service Running/Stopped, and the PBX link Connected /
        Listening / Not Configured / Connection Failed."""
        if collector_state is not None:
            self._collector_state = collector_state
        self.service_available = bool(service_reachable)
        svc = service_badge_key(service_reachable)
        self._set_badge(self.service_badge,
                        f"{self.tr.t('service')}: {self.tr.t(svc)}", svc)
        pbx = pbx_badge_key(self._collector_state) if service_reachable \
            else "pbx_failed"
        self._set_badge(
            self.pbx_badge,
            f"{self.tr.t('pbx_connection')}: {self.tr.t(pbx)}", pbx)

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
            self._update_status_badges(False)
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
        self._update_status_badges(True, health.get("state"))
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
        self.service_badge = QLabel(objectName="badgeNeutral")
        self.service_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.service_badge.setWordWrap(True)
        side.addWidget(self.service_badge)
        self.pbx_badge = QLabel(objectName="badgeNeutral")
        self.pbx_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pbx_badge.setWordWrap(True)
        side.addWidget(self.pbx_badge)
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

    @staticmethod
    def _this_pc_ips() -> list[str]:
        """This PC's LAN IPv4 addresses, shown to the customer as
        the exact destination to enter in Avaya Manager."""
        import socket
        found = []
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None,
                                           socket.AF_INET):
                ip = info[4][0]
                if ip not in found and not ip.startswith(
                        ("127.", "169.254.")):
                    found.append(ip)
        except OSError:
            pass
        return found

    def _avaya_values_text(self, port: int, ips=None) -> str:
        ips = ips or self._this_pc_ips()
        ip = ips[0] if ips else "—"
        return self.tr.t("avaya_values_body").format(ip=ip, port=port)

    def _copy_text(self, text: str, button=None):
        QApplication.clipboard().setText(text)
        if button is not None:
            button.setText(self.tr.t("copied"))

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
        # Exact values to type into Avaya Manager, copyable: the
        # customer should never guess which IP goes where.
        self.setup_avaya_title = QLabel(objectName="formLabel")
        inner.addWidget(self.setup_avaya_title)
        self.setup_avaya_values = QLabel(objectName="bannerWarn")
        self.setup_avaya_values.setWordWrap(True)
        self.setup_avaya_values.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        inner.addWidget(self.setup_avaya_values)
        self.setup_copy_btn = QPushButton()
        self.setup_copy_btn.setMaximumWidth(220)
        self.setup_copy_btn.clicked.connect(lambda: self._copy_text(
            self.setup_avaya_values.text(), self.setup_copy_btn))
        inner.addWidget(self.setup_copy_btn)
        self.setup_port.valueChanged.connect(
            lambda _v: self._render_setup_avaya_values())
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
        # PBX clock-drift warning: records stamped far from today
        # (e.g. PBX on 2006) fall outside the date filter and look
        # missing; say so instead of showing an empty log.
        self.clock_banner = QLabel(objectName="bannerWarn")
        self.clock_banner.setWordWrap(True)
        self.clock_banner.hide()
        outer.addWidget(self.clock_banner)

        # KPI cards: chip + label on one line, number below, unit
        # stated once under the row (records/legs, not unique calls).
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(16)
        self.kpis = {}
        for key in ("total_records", "incoming", "outgoing", "internal",
                    "not_connected"):
            card, inner = self._card()
            inner.setSpacing(4)
            top = QHBoxLayout()
            top.setSpacing(8)
            chip = QLabel("●", objectName=(
                "kpiChipDanger" if key == "not_connected" else "kpiChip"))
            label = QLabel(objectName="kpiLabel")
            label.setWordWrap(True)
            top.addWidget(chip)
            top.addWidget(label, 1)
            number = QLabel("0", objectName="kpiNumber")
            self._western(number)
            inner.addLayout(top)
            inner.addWidget(number)
            self.kpis[key] = (number, label)
            kpi_row.addWidget(card, 1)
        outer.addLayout(kpi_row)
        self.unit_label = QLabel(objectName="caption")
        outer.addWidget(self.unit_label)

        # Filters: label above every field, two wrapping rows of
        # four, generous minimum widths — nothing truncates at
        # 1366px (owner screenshot: fields squeezed into one row).
        filter_card, filter_inner = self._card()
        grid = QGridLayout()
        grid.setSpacing(12)
        grid.setHorizontalSpacing(16)
        self.f_extension = self._western(QLineEdit())
        self.f_phone = self._western(QLineEdit())
        self.f_from = self._western(QDateEdit(calendarPopup=True))
        self.f_to = self._western(QDateEdit(calendarPopup=True))
        for date_edit in (self.f_from, self.f_to):
            date_edit.setDisplayFormat("yyyy-MM-dd")
            date_edit.calendarWidget().setLocale(
                QLocale(QLocale.Language.English,
                        QLocale.Country.UnitedStates))
        today = datetime.now().date()
        from PySide6.QtCore import QDate
        self.f_from.setDate(QDate(today.year, today.month, 1))
        self.f_to.setDate(QDate(today.year, today.month, today.day))
        self.f_direction = QComboBox()
        self.f_status = QComboBox()
        self.f_min = self._western(QSpinBox(minimum=0, maximum=86400))
        self.f_max = self._western(QSpinBox(minimum=0, maximum=86400))
        for spin in (self.f_min, self.f_max):
            spin.setGroupSeparatorShown(False)
        self._filter_labels = {}
        fields = (("extension", self.f_extension),
                  ("phone", self.f_phone),
                  ("from", self.f_from), ("to", self.f_to),
                  ("direction", self.f_direction),
                  ("status", self.f_status),
                  ("min_duration", self.f_min),
                  ("max_duration", self.f_max))
        for i, (key, widget) in enumerate(fields):
            cell = QVBoxLayout()
            cell.setSpacing(4)
            label = QLabel(objectName="filterLabel")
            label.setWordWrap(True)
            self._filter_labels[key] = label
            widget.setMinimumWidth(150)
            cell.addWidget(label)
            cell.addWidget(widget)
            grid.addLayout(cell, i // 4, i % 4)
        for col in range(4):
            grid.setColumnStretch(col, 1)
        filter_inner.addLayout(grid)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.search_btn = QPushButton(objectName="primary")
        self.search_btn.clicked.connect(lambda: self.refresh_logs(page=1))
        self.reset_btn = QPushButton()
        self.reset_btn.clicked.connect(self.reset_filters)
        actions.addStretch(1)
        actions.addWidget(self.reset_btn)
        actions.addWidget(self.search_btn)
        filter_inner.addLayout(actions)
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

        # Empty state lives INSIDE the table area (stacked with the
        # table), never as a strip under a blank grid.
        self.empty_card, empty_inner = self._card()
        empty_inner.addStretch(1)
        self.empty_icon = QLabel(objectName="emptyIcon")
        self.empty_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label = QLabel(objectName="emptyTitle")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.empty_hint = QLabel(objectName="emptyHint")
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_hint.setWordWrap(True)
        self.empty_badge = QLabel(objectName="badgeNeutral")
        self.empty_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_action = QPushButton(objectName="primary")
        self.empty_action.clicked.connect(self._empty_action_clicked)
        # Full-width rows with centered text: AlignCenter in the
        # layout shrinks word-wrapped labels and clips them.
        for widget in (self.empty_icon, self.empty_label,
                       self.empty_hint):
            empty_inner.addWidget(widget)
        badge_row = QHBoxLayout()
        badge_row.addStretch(1)
        badge_row.addWidget(self.empty_badge)
        badge_row.addStretch(1)
        empty_inner.addLayout(badge_row)
        action_row = QHBoxLayout()
        action_row.addStretch(1)
        action_row.addWidget(self.empty_action)
        action_row.addStretch(1)
        empty_inner.addLayout(action_row)
        empty_inner.addStretch(1)

        self.table_stack = QStackedWidget()
        self.table_stack.addWidget(self.table)
        self.table_stack.addWidget(self.empty_card)
        outer.addWidget(self.table_stack, 1)

        footer = QHBoxLayout()
        self.prev_btn = QPushButton()
        self.prev_btn.clicked.connect(
            lambda: self.refresh_logs(page=max(1, self.page - 1)))
        self.next_btn = QPushButton()
        self.next_btn.clicked.connect(
            lambda: self.refresh_logs(page=self.page + 1))
        self.page_label = QLabel(objectName="caption")
        self._western(self.page_label)
        self.page_size_box = self._western(QComboBox())
        self.page_size_box.addItems(["25", "50", "100"])
        self.page_size_box.setCurrentText("50")
        self.page_size_box.currentTextChanged.connect(
            lambda v: setattr(self, "page_size", int(v))
            or self.refresh_logs(page=1))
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
        self._render_pagination()
        return page

    _EMPTY_ICONS = {"loading": "◌", "unreachable": "⚠",
                    "not_configured": "◎", "no_records": "▤",
                    "no_match": "⌕"}

    def _show_empty(self, kind):
        """Render one distinguished empty state in the table area."""
        self._empty_kind = kind
        if kind is None:
            self.table_stack.setCurrentWidget(self.table)
            return
        t = self.tr.t
        self.empty_icon.setText(self._EMPTY_ICONS.get(kind, "▤"))
        self.empty_label.setText(t(f"empty_{kind}"))
        self.empty_hint.setText(t(f"empty_{kind}_hint"))
        if kind == "not_configured":
            self._set_badge(self.empty_badge, t("pbx_not_configured"),
                            "pbx_not_configured")
            self.empty_badge.show()
            self.empty_action.setText(t("empty_go_settings"))
            self.empty_action.show()
        elif kind == "unreachable":
            self._set_badge(self.empty_badge, t("service_stopped"),
                            "service_stopped")
            self.empty_badge.show()
            self.empty_action.setText(t("retry"))
            self.empty_action.show()
        elif kind == "no_match":
            self.empty_badge.hide()
            self.empty_action.setText(t("reset"))
            self.empty_action.show()
        else:
            self.empty_badge.hide()
            self.empty_action.hide()
        self.table_stack.setCurrentWidget(self.empty_card)

    def _empty_action_clicked(self):
        if self._empty_kind == "not_configured":
            self.show_page("settings")
        elif self._empty_kind == "no_match":
            self.reset_filters()
        elif self._empty_kind == "unreachable":
            self.refresh_logs()

    def _render_pagination(self):
        state = pagination(self.total, self.page, self.page_size)
        self.page = state["page"]
        self.prev_btn.setEnabled(state["prev_enabled"])
        self.next_btn.setEnabled(state["next_enabled"])
        if state["total"] == 0:
            self.page_label.setText(
                f"0 {self.tr.t('records_word')}")
        else:
            self.page_label.setText(
                f"{self.tr.t('page')} {state['page']} "
                f"{self.tr.t('of')} {state['pages']} · "
                f"{state['total']:,} {self.tr.t('records_word')}")
        return state

    # -- settings ---------------------------------------------------------
    # Functional groups, narrow fields/buttons, descriptions under
    # technical settings, inline success/error banners, and an
    # unsaved-changes guard (owner spec 2026-12-26).
    _FIELD_MAX = 420

    def _group(self, title_key):
        from PySide6.QtWidgets import QGroupBox
        box = QGroupBox()
        box.setMaximumWidth(820)
        inner = QVBoxLayout(box)
        inner.setContentsMargins(16, 16, 16, 16)
        inner.setSpacing(12)
        self._group_titles.append((title_key, box))
        return box, inner

    def _hint_label(self, key):
        label = QLabel(objectName="caption")
        label.setWordWrap(True)
        label.setMaximumWidth(760)
        self._hint_labels.append((key, label))
        return label

    def _banner(self):
        label = QLabel(objectName="bannerInfo")
        label.setWordWrap(True)
        label.setMaximumWidth(760)
        label.hide()
        return label

    @staticmethod
    def _show_banner(label, text, ok=True):
        label.setObjectName("bannerOk" if ok else "bannerErr")
        label.setText(text)
        label.show()
        label.style().unpolish(label)
        label.style().polish(label)

    def _form(self, parent_layout):
        form = QFormLayout()
        form.setSpacing(12)
        form.setHorizontalSpacing(16)
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        parent_layout.addLayout(form)
        return form

    def _row(self, form, labels, key, widget, tab):
        label = QLabel(objectName="formLabel")
        labels[key] = label
        widget.setMaximumWidth(self._FIELD_MAX)
        widget.setMinimumWidth(300)
        form.addRow(label, widget)
        self._watch_dirty(widget, tab)
        return widget

    def _watch_dirty(self, widget, tab):
        def mark(*_args):
            if not getattr(self, "_loading_settings", False):
                self._settings_dirty.add(tab)
        if isinstance(widget, QLineEdit):
            widget.textChanged.connect(mark)
        elif isinstance(widget, QComboBox):
            widget.currentIndexChanged.connect(mark)
            if widget.isEditable():
                widget.editTextChanged.connect(mark)
        elif isinstance(widget, QSpinBox):
            widget.valueChanged.connect(mark)
        else:
            from PySide6.QtWidgets import QCheckBox
            if isinstance(widget, QCheckBox):
                widget.toggled.connect(mark)

    def _password_field(self, tab):
        field = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        field.setMaximumWidth(self._FIELD_MAX)
        field.setMinimumWidth(260)
        toggle = QPushButton()
        toggle.setCheckable(True)
        toggle.setMaximumWidth(110)
        self._show_toggles.append(toggle)

        def flip(checked, f=field, b=toggle):
            f.setEchoMode(QLineEdit.EchoMode.Normal if checked
                          else QLineEdit.EchoMode.Password)
            b.setText(self.tr.t("hide_password" if checked
                                 else "show_password"))
        toggle.toggled.connect(flip)
        wrap = QWidget()
        row = QHBoxLayout(wrap)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(field, 1)
        row.addWidget(toggle)
        wrap.setMaximumWidth(self._FIELD_MAX + 118)
        self._watch_dirty(field, tab)
        return field, wrap

    def _settings_scroll(self, *groups):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        page = QWidget()
        scroll.setWidget(page)
        outer = QVBoxLayout(page)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.setSpacing(16)
        for group in groups:
            outer.addWidget(group)
        outer.addStretch(1)
        return scroll

    def _settings_page(self):
        from PySide6.QtWidgets import QCheckBox, QProgressBar
        self._group_titles, self._hint_labels = [], []
        self._show_toggles = []
        self._settings_dirty = set()
        self._loading_settings = False
        self._current_tab = 0
        self._pending_logo_b64 = None
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.setSpacing(16)
        self.settings_title = QLabel(objectName="pageTitle")
        outer.addWidget(self.settings_title)
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs, 1)
        self.tabs.currentChanged.connect(self._tab_changed)

        # ---- Account: current / username / password separated ----
        self._acc_labels = {}
        group, inner = self._group("group_account_current")
        form = self._form(inner)
        self.acc_current_user = QLineEdit(readOnly=True)
        self._western(self.acc_current_user)
        self._row(form, self._acc_labels, "current_username",
                  self.acc_current_user, 0)
        account_groups = [group]

        group, inner = self._group("group_change_username")
        form = self._form(inner)
        self.acc_new_user = QLineEdit()
        self._row(form, self._acc_labels, "new_username",
                  self.acc_new_user, 0)
        self.acc_user_pass, wrap = self._password_field(0)
        self._row(form, self._acc_labels, "current_password", wrap, 0)
        inner.addWidget(self._hint_label("username_hint"))
        self.change_user_btn = QPushButton(objectName="primary")
        self.change_user_btn.setMaximumWidth(260)
        self.change_user_btn.clicked.connect(self.change_username)
        inner.addWidget(self.change_user_btn)
        self.acc_user_banner = self._banner()
        inner.addWidget(self.acc_user_banner)
        account_groups.append(group)

        group, inner = self._group("group_change_password")
        form = self._form(inner)
        self.acc_current, wrap = self._password_field(0)
        self._row(form, self._acc_labels, "current_password_pw", wrap, 0)
        self.acc_new, wrap = self._password_field(0)
        self._row(form, self._acc_labels, "new_password", wrap, 0)
        self.acc_confirm, wrap = self._password_field(0)
        self._row(form, self._acc_labels, "confirm", wrap, 0)
        self.strength_bar = QProgressBar(minimum=0, maximum=7)
        self.strength_bar.setMaximumWidth(self._FIELD_MAX)
        self.strength_bar.setTextVisible(False)
        self.strength_label = QLabel(objectName="caption")
        self._row(form, self._acc_labels, "password_strength",
                  self.strength_bar, 0)
        inner.addWidget(self.strength_label)
        self._rule_labels = {}
        for rule in ("length", "mixed_case", "digit", "symbol",
                     "not_common", "not_username"):
            label = QLabel(objectName="caption")
            self._rule_labels[rule] = label
            inner.addWidget(label)
        self.match_label = QLabel(objectName="caption")
        inner.addWidget(self.match_label)
        self.change_pass_btn = QPushButton(objectName="primary")
        self.change_pass_btn.setMaximumWidth(260)
        self.change_pass_btn.clicked.connect(self.change_password)
        inner.addWidget(self.change_pass_btn)
        self.acc_pass_banner = self._banner()
        inner.addWidget(self.acc_pass_banner)
        account_groups.append(group)
        self.acc_new.textChanged.connect(self._update_strength)
        self.acc_confirm.textChanged.connect(self._update_strength)
        self.tabs.addTab(self._settings_scroll(*account_groups), "")

        # ---- Connection ----
        self._cfg_labels = {}
        group, inner = self._group("group_connection")
        form = self._form(inner)
        self.cfg_mode = QComboBox()
        self._row(form, self._cfg_labels, "mode", self.cfg_mode, 1)
        self.mode_explain = self._hint_label("mode_receive_explain")
        inner.addWidget(self.mode_explain)
        self.cfg_pbx = self._western(QLineEdit())
        self.cfg_pbx.setPlaceholderText("192.168.1.10")
        self._row(form, self._cfg_labels, "pbx_ip", self.cfg_pbx, 1)
        self.pbx_hint = self._hint_label("pbx_ip_receive_hint")
        inner.addWidget(self.pbx_hint)
        self.cfg_bind = self._western(QComboBox())
        self.cfg_bind.setEditable(True)
        self.cfg_bind.addItem("0.0.0.0")
        self._row(form, self._cfg_labels, "bind_ip", self.cfg_bind, 1)
        self.bind_hint = self._hint_label("bind_ip_hint")
        inner.addWidget(self.bind_hint)
        self.cfg_port = self._western(QSpinBox(minimum=1, maximum=65535))
        self.cfg_port.setGroupSeparatorShown(False)
        self._row(form, self._cfg_labels, "port", self.cfg_port, 1)
        inner.addWidget(self._hint_label("port_hint"))
        self.cfg_tz = self._tz_combo()
        self._row(form, self._cfg_labels, "pbx_timezone", self.cfg_tz, 1)
        inner.addWidget(self._hint_label("pbx_timezone_hint"))
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.test_btn = QPushButton()
        self.test_btn.setMaximumWidth(220)
        self.test_btn.clicked.connect(self.test_connection)
        self.apply_btn = QPushButton(objectName="primary")
        self.apply_btn.setMaximumWidth(220)
        self.apply_btn.clicked.connect(self.apply_connection)
        buttons.addWidget(self.test_btn)
        buttons.addWidget(self.apply_btn)
        buttons.addStretch(1)
        inner.addLayout(buttons)
        self.conn_banner = self._banner()
        inner.addWidget(self.conn_banner)
        inner.addWidget(self._hint_label("test_ok_note"))
        conn_groups = [group]
        self.cfg_mode.currentIndexChanged.connect(
            self._update_mode_fields)

        group, inner = self._group("group_status")
        form = self._form(inner)
        self._status_labels = {}
        self.conn_service_status = QLabel(objectName="caption")
        self.conn_pbx_status = QLabel(objectName="caption")
        self.conn_last_received = QLabel(objectName="caption")
        for key, widget in (("status_service", self.conn_service_status),
                            ("status_pbx", self.conn_pbx_status),
                            ("status_last_received",
                             self.conn_last_received)):
            label = QLabel(objectName="formLabel")
            self._status_labels[key] = label
            form.addRow(label, widget)
        self.conn_status = self.conn_pbx_status  # legacy alias
        conn_groups.append(group)

        group, inner = self._group("group_avaya_setup")
        inner.addWidget(self._hint_label("avaya_setup_summary"))
        self.conn_avaya_values = QLabel(objectName="bannerWarn")
        self.conn_avaya_values.setWordWrap(True)
        self.conn_avaya_values.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        inner.addWidget(self.conn_avaya_values)
        conn_groups.append(group)

        # Guided diagnosis: service Running + listening + zero
        # frames is the exact customer trap; explain it in plain
        # language with the values to check and one repair button.
        group, inner = self._group("group_diagnosis")
        self.diagnosis_label = QLabel(objectName="caption")
        self.diagnosis_label.setWordWrap(True)
        inner.addWidget(self.diagnosis_label)
        diag_buttons = QHBoxLayout()
        diag_buttons.setSpacing(8)
        self.repair_btn = QPushButton(objectName="primary")
        self.repair_btn.setMaximumWidth(220)
        self.repair_btn.clicked.connect(self.repair_connection)
        self.conn_copy_btn = QPushButton()
        self.conn_copy_btn.setMaximumWidth(220)
        self.conn_copy_btn.clicked.connect(lambda: self._copy_text(
            self.conn_avaya_values.text(), self.conn_copy_btn))
        diag_buttons.addWidget(self.repair_btn)
        diag_buttons.addWidget(self.conn_copy_btn)
        diag_buttons.addStretch(1)
        inner.addLayout(diag_buttons)
        self.diagnosis_group = group
        conn_groups.append(group)
        self.tabs.addTab(self._settings_scroll(*conn_groups), "")

        # ---- General ----
        self._gen_labels = {}
        group, inner = self._group("group_company")
        form = self._form(inner)
        self.gen_company = QLineEdit()
        self._row(form, self._gen_labels, "company", self.gen_company, 2)
        self.logo_preview = QLabel(objectName="caption")
        self.logo_preview.setMaximumHeight(64)
        self._row(form, self._gen_labels, "company_logo",
                  self.logo_preview, 2)
        logo_buttons = QHBoxLayout()
        logo_buttons.setSpacing(8)
        self.logo_choose_btn = QPushButton()
        self.logo_choose_btn.setMaximumWidth(200)
        self.logo_choose_btn.clicked.connect(self.choose_logo)
        self.logo_remove_btn = QPushButton()
        self.logo_remove_btn.setMaximumWidth(200)
        self.logo_remove_btn.clicked.connect(self.remove_logo)
        logo_buttons.addWidget(self.logo_choose_btn)
        logo_buttons.addWidget(self.logo_remove_btn)
        logo_buttons.addStretch(1)
        inner.addLayout(logo_buttons)
        inner.addWidget(self._hint_label("company_logo_hint"))
        general_groups = [group]

        group, inner = self._group("group_display")
        form = self._form(inner)
        self.gen_lang = QComboBox()
        self.gen_lang.addItems(["العربية", "English"])
        self._row(form, self._gen_labels, "language", self.gen_lang, 2)
        self.gen_appearance = QComboBox()
        self._row(form, self._gen_labels, "appearance",
                  self.gen_appearance, 2)
        self.gen_tz = self._tz_combo()
        self._row(form, self._gen_labels, "display_timezone",
                  self.gen_tz, 2)
        inner.addWidget(self._hint_label("display_timezone_hint"))
        self.gen_dt_format = self._western(QComboBox())
        self.gen_dt_format.addItems(list(DATETIME_FORMATS))
        self._row(form, self._gen_labels, "datetime_format",
                  self.gen_dt_format, 2)
        general_groups.append(group)

        group, inner = self._group("group_logs_display")
        form = self._form(inner)
        self.gen_page_size = self._western(QComboBox())
        for size in PAGE_SIZES:
            self.gen_page_size.addItem(str(size), size)
        self._row(form, self._gen_labels, "default_page_size",
                  self.gen_page_size, 2)
        self.gen_auto_refresh = QCheckBox()
        self._row(form, self._gen_labels, "auto_refresh",
                  self.gen_auto_refresh, 2)
        self.gen_refresh_seconds = QComboBox()
        self._row(form, self._gen_labels, "auto_refresh_interval",
                  self.gen_refresh_seconds, 2)
        self.gen_save = QPushButton(objectName="primary")
        self.gen_save.setMaximumWidth(220)
        self.gen_save.clicked.connect(self.save_general)
        inner.addWidget(self.gen_save)
        self.gen_banner = self._banner()
        inner.addWidget(self.gen_banner)
        general_groups.append(group)
        self.tabs.addTab(self._settings_scroll(*general_groups), "")

        # ---- Data ----
        group, inner = self._group("group_data_info")
        form = self._form(inner)
        self._data_labels, self._data_values = {}, {}
        for key in ("db_size", "total_records", "oldest_record",
                    "newest_record", "db_path"):
            label = QLabel(objectName="formLabel")
            value = QLabel(objectName="caption")
            value.setWordWrap(True)
            value.setMinimumWidth(340)
            if key in ("db_path", "db_size"):
                self._western(value)
            value.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse)
            self._data_labels[key] = label
            self._data_values[key] = value
            form.addRow(label, value)
        self.data_stats = self._data_values["db_size"]  # legacy alias
        data_groups = [group]

        group, inner = self._group("group_retention")
        form = self._form(inner)
        self.retention = QComboBox()
        self.retention_label = QLabel(objectName="formLabel")
        form.addRow(self.retention_label, self.retention)
        self.retention.setMaximumWidth(self._FIELD_MAX)
        self._watch_dirty(self.retention, 3)
        inner.addWidget(self._hint_label("retention_hint"))
        self.retention_save_btn = QPushButton(objectName="danger")
        self.retention_save_btn.setMaximumWidth(280)
        self.retention_save_btn.clicked.connect(self.save_retention)
        inner.addWidget(self.retention_save_btn)
        self.retention_banner = self._banner()
        inner.addWidget(self.retention_banner)
        data_groups.append(group)

        group, inner = self._group("group_backup")
        form = self._form(inner)
        self.backup_schedule = QComboBox()
        self._backup_labels = {}
        self._row(form, self._backup_labels, "backup_schedule",
                  self.backup_schedule, 3)
        inner.addWidget(self._hint_label("backup_schedule_hint"))
        self.last_backup_label = QLabel(objectName="caption")
        self.last_backup_label.setWordWrap(True)
        self._row(form, self._backup_labels, "last_backup",
                  self.last_backup_label, 3)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.backup_schedule_btn = QPushButton()
        self.backup_schedule_btn.setMaximumWidth(240)
        self.backup_schedule_btn.clicked.connect(
            self.save_backup_schedule)
        self.backup_btn = QPushButton(objectName="primary")
        self.backup_btn.setMaximumWidth(260)
        self.backup_btn.clicked.connect(self.backup)
        self.restore_btn = QPushButton(objectName="danger")
        self.restore_btn.setMaximumWidth(220)
        self.restore_btn.clicked.connect(self.restore)
        self.diag_btn = QPushButton()
        self.diag_btn.setMaximumWidth(300)
        self.diag_btn.clicked.connect(self.diagnostics)
        for btn in (self.backup_schedule_btn, self.backup_btn,
                    self.restore_btn, self.diag_btn):
            buttons.addWidget(btn)
        buttons.addStretch(1)
        inner.addLayout(buttons)
        self.data_banner = self._banner()
        inner.addWidget(self.data_banner)
        data_groups.append(group)
        self.tabs.addTab(self._settings_scroll(*data_groups), "")

        # Contact / About / Updates (unchanged tabs)
        self.tabs.addTab(self._contact_tab(), "")
        self.tabs.addTab(self._about_tab(), "")
        updates = QWidget()
        inner = QVBoxLayout(updates)
        inner.setContentsMargins(24, 24, 24, 24)
        inner.setSpacing(12)
        self.updates_label = QLabel(objectName="caption")
        self.updates_label.setWordWrap(True)
        inner.addWidget(self.updates_label)
        inner.addStretch(1)
        self.tabs.addTab(updates, "")
        self._update_mode_fields()
        self._update_strength()
        return page

    def _update_mode_fields(self):
        receive = self.cfg_mode.currentData() != "connect"
        for widget in (self.cfg_bind,
                       self._cfg_labels.get("bind_ip"), self.bind_hint):
            if widget is not None:
                widget.setVisible(receive)
        self.mode_explain.setText(self.tr.t(
            "mode_receive_explain" if receive
            else "mode_connect_explain"))
        self.pbx_hint.setText(self.tr.t(
            "pbx_ip_receive_hint" if receive
            else "pbx_ip_connect_hint"))

    def _update_strength(self):
        from ..auth import password_strength
        result = password_strength(
            self.acc_new.text(),
            self.acc_current_user.text().strip())
        self.strength_bar.setValue(result["score"])
        self.strength_label.setText(
            f"{self.tr.t('strength_' + result['level'])}"
            if self.acc_new.text() else "")
        for rule, label in self._rule_labels.items():
            ok = result["rules"][rule]
            label.setText(("✓ " if ok else "○ ")
                          + self.tr.t(f"rule_{rule}"))
            label.setObjectName("caption")
        if self.acc_confirm.text():
            match = self.acc_new.text() == self.acc_confirm.text()
            self.match_label.setText(
                ("✓ " if match else "✗ ")
                + self.tr.t("passwords_match" if match
                             else "confirm_mismatch"))
        else:
            self.match_label.setText("")

    def _confirm_discard(self) -> bool:
        if not self._settings_dirty:
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(self.tr.t("unsaved_title"))
        box.setText(self.tr.t("unsaved_warning"))
        discard = box.addButton(
            self.tr.t("discard_changes"),
            QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(self.tr.t("stay"),
                      QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is discard:
            self._settings_dirty.clear()
            return True
        return False

    def _tab_changed(self, index):
        if getattr(self, "_loading_settings", False) \
                or index == self._current_tab:
            self._current_tab = index
            return
        if self._current_tab in self._settings_dirty \
                and not self._confirm_discard():
            self._loading_settings = True
            self.tabs.setCurrentIndex(self._current_tab)
            self._loading_settings = False
            return
        self._current_tab = index


    # -- about --------------------------------------------------------------

    def _about_tab(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        page = QWidget()
        scroll.setWidget(page)
        outer = QVBoxLayout(page)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.setSpacing(16)

        # Header card: logo, tagline, version, free badge
        card, inner = self._card()
        head = QHBoxLayout()
        head.setSpacing(16)
        self.about_logo = logo_label(LOGO_SVG, 280)
        head.addWidget(self.about_logo)
        titles = QVBoxLayout()
        titles.setSpacing(4)
        self.about_tagline = QLabel(objectName="caption")
        self.about_tagline.setLayoutDirection(
            Qt.LayoutDirection.LeftToRight)
        self.about_version = QLabel(objectName="caption")
        self.about_version.setLayoutDirection(
            Qt.LayoutDirection.LeftToRight)
        titles.addWidget(self.about_tagline)
        titles.addWidget(self.about_version)
        head.addLayout(titles, 1)
        self.about_free_badge = QLabel(objectName="badgeSuccess")
        self.about_free_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head.addWidget(self.about_free_badge,
                       alignment=Qt.AlignmentFlag.AlignTop)
        inner.addLayout(head)
        outer.addWidget(card)

        # Section cards
        self._about_titles = {}
        self._about_bodies = {}
        self._about_containers = {}
        self._flow_chips = {}
        self._flow_arrows = []
        for key, icon in SECTIONS:
            card, inner = self._card()
            # Accordion: header toggles the section body; overview
            # and how-it-works start expanded.
            title = QPushButton(objectName="accordionHeader")
            title.setCheckable(True)
            title.setChecked(key in ("overview", "how"))
            title.setProperty("aboutIcon", icon)
            title.setProperty("aboutKey", key)
            inner.addWidget(title)
            container = QWidget()
            body_layout = QVBoxLayout(container)
            body_layout.setContentsMargins(0, 0, 0, 0)
            body_layout.setSpacing(12)
            inner.addWidget(container)
            inner = body_layout
            container.setVisible(title.isChecked())
            title.toggled.connect(container.setVisible)
            title.toggled.connect(
                lambda _checked, k=key: self._about_header_text(k))
            body = QLabel(objectName="bodyText")
            body.setWordWrap(True)
            body.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse)
            inner.addWidget(body)
            self._about_titles[key] = title
            self._about_bodies[key] = body
            self._about_containers[key] = container
            if key == "how":
                flow = QHBoxLayout()
                flow.setSpacing(8)
                for i, step in enumerate(FLOW_STEPS):
                    if i:
                        arrow = QLabel(objectName="flowArrow")
                        arrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
                        flow.addWidget(arrow)
                        self._flow_arrows.append(arrow)
                    chip = QLabel(objectName="flowChip")
                    chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    chip.setWordWrap(True)
                    flow.addWidget(chip, 1)
                    self._flow_chips[step] = chip
                inner.addLayout(flow)
            if key == "setup":
                self._conn_diagrams = {}
                for mode in ("receive", "connect"):
                    chip = QLabel(objectName="flowChip")
                    chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    chip.setWordWrap(True)
                    inner.addWidget(chip)
                    self._conn_diagrams[mode] = chip
                self.about_guide_btn = QPushButton()
                self.about_guide_btn.clicked.connect(self.open_guide)
                inner.addWidget(self.about_guide_btn)
            if key == "licenses":
                self._license_rows = []
                for name, version, license_name in LICENSES:
                    row = QLabel(
                        f"{name}  ·  {version}  ·  {license_name}",
                        objectName="licenseRow")
                    row.setLayoutDirection(
                        Qt.LayoutDirection.LeftToRight)
                    row.setTextInteractionFlags(
                        Qt.TextInteractionFlag.TextSelectableByMouse)
                    inner.addWidget(row)
                    self._license_rows.append(row)
                self.about_licenses_note = QLabel(objectName="caption")
                self.about_licenses_note.setWordWrap(True)
                inner.addWidget(self.about_licenses_note)
                self.about_copyright = QLabel(objectName="caption")
                self.about_copyright.setWordWrap(True)
                inner.addWidget(self.about_copyright)
                self.about_licenses_btn = QPushButton()
                self.about_licenses_btn.clicked.connect(
                    self.open_licenses)
                inner.addWidget(self.about_licenses_btn)
            outer.addWidget(card)
        outer.addStretch(1)
        return scroll

    # -- contact / support center ------------------------------------------
    _CHANNEL_ICONS = {"email": "✉", "whatsapp": "☎",
                      "github": "⌘", "website": "◎"}
    _SUPPORT_ICONS = {"report": "⚠", "suggest": "✦",
                      "guide": "▤", "diagnostics": "⛨"}

    def _open_url(self, url: str):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl(url))

    def _copy_text(self, text: str, button: QPushButton):
        QApplication.clipboard().setText(text)
        button.setText(self.tr.t("contact_copied"))
        QTimer.singleShot(
            1500, lambda: button.setText(self.tr.t("contact_copy")))

    def _contact_tab(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        page = QWidget()
        scroll.setWidget(page)
        outer = QVBoxLayout(page)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.setSpacing(16)

        card, inner = self._card()
        head = QHBoxLayout()
        head.setSpacing(16)
        icon = QLabel("🎧", objectName="supportIcon")
        icon.setFixedSize(48, 48)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head.addWidget(icon)
        titles = QVBoxLayout()
        titles.setSpacing(4)
        self.contact_title = QLabel(objectName="pageTitle")
        self.contact_subtitle = QLabel(objectName="caption")
        self.contact_subtitle.setWordWrap(True)
        titles.addWidget(self.contact_title)
        titles.addWidget(self.contact_subtitle)
        head.addLayout(titles, 1)
        inner.addLayout(head)

        self.contact_channels_title = QLabel(objectName="sectionTitle")
        inner.addWidget(self.contact_channels_title)
        self._channel_labels = {}
        self._channel_buttons = []
        for key, value, url, copy_value in CHANNELS:
            row = QHBoxLayout()
            row.setSpacing(12)
            chip = QLabel(self._CHANNEL_ICONS[key],
                          objectName="channelIcon")
            chip.setFixedSize(40, 40)
            chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
            row.addWidget(chip)
            texts = QVBoxLayout()
            texts.setSpacing(0)
            name = QLabel(objectName="formLabel")
            hint = QLabel(objectName="caption")
            shown = QLabel(value, objectName="channelValue")
            shown.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            shown.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse)
            texts.addWidget(name)
            texts.addWidget(hint)
            texts.addWidget(shown)
            row.addLayout(texts, 1)
            open_btn = QPushButton()
            open_btn.clicked.connect(
                lambda _=False, u=url: self._open_url(u))
            copy_btn = QPushButton()
            copy_btn.clicked.connect(
                lambda _=False, v=copy_value, b=copy_btn:
                self._copy_text(v, b))
            row.addWidget(open_btn)
            row.addWidget(copy_btn)
            self._channel_labels[key] = (name, hint, shown)
            self._channel_buttons += [open_btn, copy_btn]
            inner.addLayout(row)
        outer.addWidget(card)

        self.support_help_title = QLabel(objectName="sectionTitle")
        outer.addWidget(self.support_help_title)
        grid = QGridLayout()
        grid.setSpacing(12)
        self._support_cards = {}
        actions = {
            "report": lambda: self._open_url(mailto_url(
                self.tr.t("support_report_subject"), VERSION,
                self.tr.t("support_report_body"))),
            "suggest": lambda: self._open_url(mailto_url(
                self.tr.t("support_suggest_subject"), VERSION,
                self.tr.t("support_suggest_body"))),
            "guide": self.open_guide,
            "diagnostics": self.diagnostics,
        }
        for i, key in enumerate(("report", "suggest",
                                 "guide", "diagnostics")):
            btn = QPushButton(objectName="supportCard")
            btn.setMinimumHeight(96)
            btn.clicked.connect(actions[key])
            grid.addWidget(btn, i // 2, i % 2)
            self._support_cards[key] = btn
        outer.addLayout(grid)

        privacy = QFrame(objectName="privacyCard")
        priv = QVBoxLayout(privacy)
        priv.setContentsMargins(16, 16, 16, 16)
        priv.setSpacing(4)
        self.privacy_title = QLabel(objectName="sectionTitle")
        self.privacy_text = QLabel(objectName="caption")
        self.privacy_text.setWordWrap(True)
        priv.addWidget(self.privacy_title)
        priv.addWidget(self.privacy_text)
        outer.addWidget(privacy)
        outer.addStretch(1)
        return scroll

    def _about_header_text(self, key):
        title = self._about_titles[key]
        marker = "▾" if title.isChecked() else "▸"
        title.setText(f"{marker}  {title.property('aboutIcon')}  "
                      f"{self.tr.t(f'about_{key}_title')}")

    def _text_dialog(self, title, entries):
        """Offline reader: pick an entry, read it, copy it."""
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.resize(760, 560)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        combo = QComboBox()
        combo.addItems([name for name, _text in entries])
        layout.addWidget(combo)
        view = QTextEdit(readOnly=True)
        view.setPlainText(entries[0][1] if entries else "")
        layout.addWidget(view, 1)
        combo.currentIndexChanged.connect(
            lambda i: view.setPlainText(entries[i][1]))
        buttons = QHBoxLayout()
        copy_btn = QPushButton(self.tr.t("contact_copy"))
        copy_btn.clicked.connect(
            lambda: self._copy_text(view.toPlainText(), copy_btn))
        close_btn = QPushButton(self.tr.t("close"), objectName="primary")
        close_btn.clicked.connect(dialog.accept)
        buttons.addWidget(copy_btn)
        buttons.addStretch(1)
        buttons.addWidget(close_btn)
        layout.addLayout(buttons)
        return dialog

    def open_licenses(self):
        entries = load_license_entries()
        dialog = self._text_dialog(
            self.tr.t("about_licenses_dialog"), entries)
        dialog.exec()

    def open_guide(self):
        """Offline local guide, read inside the app (no internet,
        no external viewer dependency)."""
        guide = find_guide(self.tr.lang)
        if guide is None:
            QMessageBox.information(self, "Raneen SMDR",
                                    self.tr.t("guide_not_found"))
            return
        text = guide.read_text(encoding="utf-8", errors="replace")
        dialog = QDialog(self)
        dialog.setWindowTitle(self.tr.t("about_guide_dialog"))
        dialog.resize(760, 560)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        view = QTextBrowser()
        view.setMarkdown(text)
        layout.addWidget(view, 1)
        buttons = QHBoxLayout()
        copy_btn = QPushButton(self.tr.t("contact_copy"))
        copy_btn.clicked.connect(
            lambda: self._copy_text(text, copy_btn))
        close_btn = QPushButton(self.tr.t("close"), objectName="primary")
        close_btn.clicked.connect(dialog.accept)
        buttons.addWidget(copy_btn)
        buttons.addStretch(1)
        buttons.addWidget(close_btn)
        layout.addLayout(buttons)
        dialog.exec()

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
        self._render_setup_avaya_values()
        for combo in (self.setup_mode, self.cfg_mode):
            current = combo.currentData() or "receive"
            combo.clear()
            combo.addItem(t("receive"), "receive")
            combo.addItem(t("connect"), "connect")
            combo.setCurrentIndex(max(0, combo.findData(current)))
        self.logs_title.setText(t("call_logs"))
        self.refresh_btn.setText(t("refresh"))
        self._render_clock_banner()
        for key, (_num, label) in self.kpis.items():
            label.setText(t(key))
        self.unit_label.setText(t("unit_note"))
        self.f_extension.setPlaceholderText(t("extension"))
        self.f_phone.setPlaceholderText(t("phone"))
        for key, label in self._filter_labels.items():
            label.setText(t(key))
        self.search_btn.setText(t("search"))
        self.reset_btn.setText(t("reset"))
        self.prev_btn.setText(t("previous"))
        self.next_btn.setText(t("next"))
        self.excel_btn.setText(t("export_excel"))
        self.pdf_btn.setText(t("export_pdf"))
        self.print_btn.setText(t("print"))
        self.table.setHorizontalHeaderLabels(
            [ar if self.tr.rtl else en for _k, en, ar in COLUMNS])
        self._update_status_badges(self.service_available)
        self._render_pagination()
        if self._empty_kind is not None:
            self._show_empty(self._empty_kind)
        self.settings_title.setText(t("settings"))
        for i, key in enumerate(("account", "connection", "general", "data",
                                 "contact", "about", "updates")):
            self.tabs.setTabText(i, t(key))
        for key, label in {**self._acc_labels, **self._cfg_labels,
                           **self._gen_labels}.items():
            label.setText(t(key))
        self.change_pass_btn.setText(t("change_password"))
        self.change_user_btn.setText(t("change_username"))
        for toggle in self._show_toggles:
            toggle.setText(t("hide_password" if toggle.isChecked()
                             else "show_password"))
        for key, box in self._group_titles:
            box.setTitle(t(key))
        for key, label in self._hint_labels:
            label.setText(t(key))
        for key, label in {**self._status_labels,
                           **self._data_labels,
                           **self._backup_labels}.items():
            label.setText(t(key))
        self._acc_labels["current_password_pw"].setText(
            t("current_password"))
        self._update_mode_fields()
        self._update_strength()
        self.test_btn.setText(t("test_connection"))
        self.apply_btn.setText(t("apply"))
        self.repair_btn.setText(t("repair_connection"))
        self.conn_copy_btn.setText(t("copy_avaya_values"))
        if hasattr(self, "_last_status"):
            self._render_diagnosis(self._last_status)
        self.gen_save.setText(t("save"))
        self.logo_choose_btn.setText(t("choose_logo"))
        self.logo_remove_btn.setText(t("remove_logo"))
        if not self._pending_logo_b64 and not (
                self._config.get("company_logo_b64")):
            self.logo_preview.setText(t("no_logo"))
        self.gen_auto_refresh.setText(t("auto_refresh"))
        refresh_value = self.gen_refresh_seconds.currentData() or 5
        self.gen_refresh_seconds.clear()
        for seconds in REFRESH_SECONDS:
            label = (f"{seconds} {t('seconds_word')}" if seconds < 60
                     else f"{seconds // 60} "
                     f"{t('minute_word' if seconds == 60 else 'minutes_word')}")
            self.gen_refresh_seconds.addItem(label, seconds)
        self.gen_refresh_seconds.setCurrentIndex(
            max(0, self.gen_refresh_seconds.findData(refresh_value)))
        self.retention_label.setText(t("retention_policy"))
        retention_value = self.retention.currentData() or 0
        self.retention.clear()
        for days in RETENTION_CHOICES:
            self.retention.addItem(
                t("retention_permanent") if days == 0
                else t("retention_days_option").format(days=days), days)
        self.retention.setCurrentIndex(
            max(0, self.retention.findData(retention_value)))
        self.retention_save_btn.setText(t("save_retention"))
        schedule_value = self.backup_schedule.currentData() or "off"
        self.backup_schedule.clear()
        for schedule in BACKUP_SCHEDULES:
            self.backup_schedule.addItem(t(f"schedule_{schedule}"),
                                         schedule)
        self.backup_schedule.setCurrentIndex(
            max(0, self.backup_schedule.findData(schedule_value)))
        self.backup_schedule_btn.setText(t("save_backup_schedule"))
        self.backup_btn.setText(t("manual_backup"))
        self.restore_btn.setText(t("restore"))
        self.diag_btn.setText(t("diagnostics"))
        appearance_value = self.gen_appearance.currentData() or "system"
        self.gen_appearance.clear()
        self.gen_appearance.addItem(t("system"), "system")
        self.gen_appearance.addItem(t("light"), "light")
        self.gen_appearance.addItem(t("dark"), "dark")
        self.gen_appearance.setCurrentIndex(
            max(0, self.gen_appearance.findData(appearance_value)))
        for combo, values in (
                (self.f_direction, ("all", "incoming", "outgoing", "internal",
                                    "unknown")),
                (self.f_status, ("all", "connected", "not_connected",
                                 "unknown"))):
            combo.clear()
            for value in values:
                combo.addItem(t(value), "" if value == "all" else value)
        self.contact_title.setText(t("contact"))
        self.contact_subtitle.setText(t("contact_subtitle"))
        self.contact_channels_title.setText(t("contact_channels"))
        align = (Qt.AlignmentFlag.AlignRight if self.tr.rtl
                 else Qt.AlignmentFlag.AlignLeft)
        for key, (name, hint, shown) in self._channel_labels.items():
            name.setText(t(f"contact_{key}"))
            hint.setText(t(f"contact_{key}_hint"))
            for label in (name, hint, shown):
                label.setAlignment(align)
        for i, btn in enumerate(self._channel_buttons):
            btn.setText(t("contact_open") if i % 2 == 0
                        else t("contact_copy"))
        self.support_help_title.setText(t("support_help"))
        for key, btn in self._support_cards.items():
            btn.setText(f"{self._SUPPORT_ICONS[key]}  "
                        f"{t(f'support_{key}')}\n"
                        f"{t(f'support_{key}_hint')}")
        self.privacy_title.setText("⛨  " + t("support_privacy_title"))
        self.privacy_text.setText(t("support_privacy"))
        self.about_tagline.setText(t("about_tagline"))
        self.about_version.setText(f"Version {VERSION}")
        self.about_free_badge.setText(t("about_free_badge"))
        for key in self._about_titles:
            self._about_header_text(key)
            self._about_bodies[key].setText(t(f"about_{key}_body"))
        for mode, chip in self._conn_diagrams.items():
            chip.setText(t(f"about_conn_{mode}"))
        for step, chip in self._flow_chips.items():
            chip.setText(t(f"about_flow_{step}"))
        for arrow in self._flow_arrows:
            arrow.setText("◀" if self.tr.rtl else "▶")
        self.about_guide_btn.setText(t("about_setup_open_guide"))
        self.about_licenses_btn.setText(t("about_licenses_read"))
        self.about_licenses_note.setText(t("about_licenses_note"))
        self.about_copyright.setText(t("about_copyright"))
        self.updates_label.setText(
            f"Raneen SMDR · {t('version')} {VERSION}\n"
            f"{t('check_updates')}")
        self.apply_appearance(self.appearance)

    def apply_appearance(self, appearance: str):
        mode = appearance
        if mode == "system":
            scheme = QApplication.instance().styleHints().colorScheme()
            mode = "dark" if scheme == Qt.ColorScheme.Dark else "light"
        css = stylesheet(mode, rtl=self.tr.rtl)
        self.setStyleSheet(css)
        app = QApplication.instance()
        if app is not None:
            # QMessageBox/QFileDialog/QDialog are separate top-level
            # windows; a MainWindow-only stylesheet left them with
            # the OS palette (black box, navy text - owner shot).
            app.setStyleSheet(css)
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
        if self.authenticated and name == "logs" \
                and self.stack.currentWidget() is self.settings_page \
                and not self._confirm_discard():
            return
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
            self._apply_display_config(
                self.backend.call("config.get").get("config", {}))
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

    def _render_setup_avaya_values(self):
        if not hasattr(self, "setup_avaya_values"):
            return
        self.setup_avaya_title.setText(
            self.tr.t("avaya_values_title"))
        self.setup_avaya_values.setText(
            self._avaya_values_text(self.setup_port.value()))
        self.setup_copy_btn.setText(self.tr.t("copy_avaya_values"))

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
        self._auto_timer.stop()
        self._records_signature = None
        self._clock_drift_date = None
        self.clock_banner.hide()
        self._settings_dirty.clear()
        self._set_authenticated(False)
        self.table.setRowCount(0)
        self.rows = []
        self.total = 0
        self.page = 1
        self._render_pagination()
        self._show_empty(None)
        for number, _label in self.kpis.values():
            number.setText("0")
        for field in (self.login_pass, self.acc_current, self.acc_new,
                      self.acc_user_pass,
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
        today = datetime.now().date()
        from PySide6.QtCore import QDate
        self.f_from.setDate(QDate(today.year, today.month, 1))
        self.f_to.setDate(QDate(today.year, today.month, today.day))
        self.f_direction.setCurrentIndex(0)
        self.f_status.setCurrentIndex(0)
        self.f_min.setValue(0)
        self.f_max.setValue(0)
        self.refresh_logs(page=1)

    def refresh_logs(self, page: int | None = None,
                     auto: bool = False):
        if not self.authenticated:
            return
        if page is not None:
            self.page = max(1, page)
        # Auto-refresh must not count as user activity (idle lock)
        # nor flash the loading panel over visible rows.
        scroll = selected_id = None
        if auto:
            scroll = (self.table.verticalScrollBar().value(),
                      self.table.horizontalScrollBar().value())
            current = self.table.currentRow()
            if 0 <= current < len(self.rows):
                selected_id = self.rows[current].get("id")
        else:
            self._last_activity = datetime.now()
            self._show_empty("loading")
            QApplication.processEvents()
        filt = self.current_filter()
        result = self.backend.call("calls.query", {
            "filter": filt, "page": self.page, "page_size": self.page_size})
        if not result.get("ok"):
            error = result.get("error")
            if error == "AUTH_REQUIRED":
                self.logout()
                return
            if error in ("SERVICE_UNAVAILABLE", "SERVICE_ACCESS_DENIED"):
                # Service unreachable is its own empty state; the
                # session is kept so Retry can recover in place.
                self.rows, self.total = [], 0
                self.table.setRowCount(0)
                self._update_status_badges(False)
                self.status_label.setText(
                    f"{self.tr.t('last_received')}: —")
                self._render_pagination()
                self._show_empty(empty_state(service_reachable=False))
                return
            self._show_empty(None)
            return
        summary = self.backend.call("calls.summary", {"filter": filt})
        status = self.backend.call("collector.status")
        self.rows, self.total = result["rows"], result["total"]
        state = pagination(self.total, self.page, self.page_size)
        if state["page"] != self.page:
            # Stale page beyond the end (records shrank / old page
            # number): re-query the real last page instead of
            # showing an empty grid with a nonsense label.
            self.refresh_logs(page=state["page"], auto=auto)
            return
        self.table.setRowCount(len(self.rows))
        for r, row in enumerate(self.rows):
            for c, value in enumerate(row_values(
                    row, self.tr.lang, self._dt_format,
                    self._display_tz)):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(r, c, item)
        for key, (number, _label) in self.kpis.items():
            number.setText(f"{int(summary.get(key, 0) or 0):,}")
        self._render_pagination()
        collector_state = status.get("state", "unconfigured") \
            if status.get("ok") else "unconfigured"
        self._update_status_badges(True, collector_state)
        db_stats = status.get("db") or {}
        self._db_total = db_stats.get("legs")
        self._show_empty(empty_state(
            collector_state=collector_state,
            filtered_total=self.total, db_total=self._db_total))
        last = status.get("last_received_utc")
        self.status_label.setText(
            f"{self.tr.t('last_received')}: "
            f"{format_datetime(last, self._dt_format, self._display_tz) if last else self.tr.t('waiting')}")
        self._records_signature = records_signature(status)
        self._clock_drift_date = clock_drift_date(status)
        self._render_clock_banner()
        if auto:
            if selected_id is not None:
                for r, row in enumerate(self.rows):
                    if row.get("id") == selected_id:
                        self.table.selectRow(r)
                        break
            if scroll is not None:
                self.table.verticalScrollBar().setValue(scroll[0])
                self.table.horizontalScrollBar().setValue(scroll[1])

    def _detail_rows(self, detail: dict):
        """(main, additional) localized label/value rows for the
        record-details dialog (owner model). Durations HH:MM:SS,
        Western digits; unknown values stay an em dash."""
        t = self.tr.t
        exts = sorted({detail.get("party1_device") or "",
                       detail.get("party2_device") or ""})
        extension = ", ".join(
            e[1:] for e in exts
            if e[:1].upper() == "E" and e[1:].isdigit()) or "—"
        direction = t(detail.get("direction") or "unknown")
        status = t(detail.get("status") or "unknown")
        parse_state = t(f"parse_{detail.get('parse_state')}")
        if parse_state.startswith("parse_"):
            parse_state = detail.get("parse_state") or "—"
        main = [
            (t("detail_call_id"), detail.get("pbx_call_id") or "—"),
            (t("detail_direction"), direction),
            (t("detail_caller"), detail.get("caller") or "—"),
            (t("detail_extension"), extension),
            (t("detail_start"), detail.get("start_original") or "—"),
            (t("detail_ring"), format_duration(detail.get("ring_s"))),
            (t("detail_connected_duration"),
             format_duration(detail.get("connected_s"))),
            (t("detail_hold"), format_duration(detail.get("hold_s"))),
            (t("detail_record_state"), parse_state),
        ]

        def party(device, name):
            parts = [str(x) for x in (device, name) if x]
            return " · ".join(parts) or "—"

        additional = [
            (t("detail_called"), detail.get("called") or "—"),
            (t("detail_dialed"), detail.get("dialed") or "—"),
            (t("detail_party1"), party(detail.get("party1_device"),
                                       detail.get("party1_name"))),
            (t("detail_party2"), party(detail.get("party2_device"),
                                       detail.get("party2_name"))),
            (t("status"), status),
            (t("detail_park"), format_duration(detail.get("park_s"))),
            (t("detail_continuation"),
             t("yes") if detail.get("continuation") else t("no")),
            (t("detail_time_quality"),
             detail.get("time_quality") or "—"),
            (t("detail_received"), detail.get("received_utc") or "—"),
        ]
        return main, additional

    def build_detail_dialog(self, detail: dict) -> QDialog:
        """Double-click record details: status badge, main fields,
        expandable additional data + raw SMDR record, copy button.
        Split from show_detail so tests can inspect without exec()."""
        t = self.tr.t
        dialog = QDialog(self)
        dialog.setWindowTitle(t("detail_title"))
        dialog.setMinimumWidth(520)
        inner = QVBoxLayout(dialog)
        inner.setContentsMargins(24, 24, 24, 24)
        inner.setSpacing(12)
        head = QHBoxLayout()
        title = QLabel(t("detail_title"), objectName="dialogTitle")
        head.addWidget(title)
        head.addStretch(1)
        status = detail.get("status") or "unknown"
        badge = QLabel(t(status), objectName=(
            "badgeSuccess" if status == "connected"
            else "badgeDanger" if status == "not_connected"
            else "badgeNeutral"))
        dialog.status_badge = badge
        head.addWidget(badge)
        inner.addLayout(head)

        main_rows, additional_rows = self._detail_rows(detail)

        def add_form(rows):
            form = QFormLayout()
            form.setSpacing(8)
            form.setHorizontalSpacing(24)
            for label, value in rows:
                value_label = QLabel(str(value), objectName="detailValue")
                self._western(value_label)
                value_label.setTextInteractionFlags(
                    Qt.TextInteractionFlag.TextSelectableByMouse)
                value_label.setWordWrap(True)
                form.addRow(QLabel(label, objectName="detailKey"),
                            value_label)
            return form

        inner.addLayout(add_form(main_rows))

        # Additional data + raw record, collapsed by default so the
        # dialog stays uncluttered (owner model).
        toggle = QPushButton(objectName="accordionHeader")
        toggle.setCheckable(True)
        toggle.setText(f"▸  {t('detail_additional')}")
        extra = QWidget()
        extra_layout = QVBoxLayout(extra)
        extra_layout.setContentsMargins(0, 0, 0, 0)
        extra_layout.setSpacing(8)
        extra_layout.addLayout(add_form(additional_rows))
        raw_label = QLabel(t("detail_raw"), objectName="detailKey")
        raw_text = QTextEdit(objectName="rawRecord")
        raw_text.setReadOnly(True)
        raw_text.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        raw_text.setPlainText(detail.get("raw_record") or "—")
        raw_text.setMaximumHeight(96)
        extra_layout.addWidget(raw_label)
        extra_layout.addWidget(raw_text)
        extra.hide()
        dialog.extra_section = extra
        dialog.raw_text = raw_text

        def _toggle(checked):
            extra.setVisible(checked)
            toggle.setText(
                f"{'▾' if checked else '▸'}  {t('detail_additional')}")
            dialog.adjustSize()

        toggle.toggled.connect(_toggle)
        dialog.extra_toggle = toggle
        inner.addWidget(toggle)
        inner.addWidget(extra)

        copy_text = "\n".join(
            [f"{label}: {value}" for label, value in main_rows]
            + [f"{label}: {value}" for label, value in additional_rows]
            + [f"{t('detail_raw')}:",
               detail.get("raw_record") or "—"])
        buttons = QHBoxLayout()
        copy_btn = QPushButton(t("copy_details"))
        dialog.copy_btn = copy_btn

        def _copy():
            QApplication.clipboard().setText(copy_text)
            copy_btn.setText(t("copied"))
            QTimer.singleShot(
                1500, lambda: copy_btn.setText(t("copy_details")))

        copy_btn.clicked.connect(_copy)
        close = QPushButton(t("close"), objectName="primary")
        close.clicked.connect(dialog.accept)
        buttons.addWidget(copy_btn, 1)
        buttons.addWidget(close)
        inner.addLayout(buttons)
        return dialog

    def show_detail(self, index):
        if not (0 <= index.row() < len(self.rows)):
            return
        row = self.rows[index.row()]
        detail = self.backend.call("calls.detail",
                                   {"leg_id": row["id"]}).get("detail") or row
        self.build_detail_dialog(detail).exec()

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
        return rows, summary, config

    def export(self, kind: str):
        self._exporting = True
        try:
            self._export(kind)
        finally:
            self._exporting = False

    def _export(self, kind: str):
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
        rows, summary, config = self._export_rows()
        company = config.get("company_name", "")
        import base64
        logo = base64.b64decode(config["company_logo_b64"]) \
            if config.get("company_logo_b64") else None
        try:
            if kind == "xlsx":
                export_xlsx(iter(rows), path, company, self.tr.lang, summary,
                            company_logo=logo,
                            datetime_format=self._dt_format,
                            display_timezone=self._display_tz)
            else:
                export_pdf(rows, path, company, self.tr.lang, summary,
                           company_logo=logo,
                           datetime_format=self._dt_format,
                           display_timezone=self._display_tz,
                           period=self._report_period())
            QMessageBox.information(self, "Raneen SMDR", self.tr.t("saved"))
        except Exception as exc:
            QMessageBox.warning(self, self.tr.t("error"),
                                f"{self.tr.t('err_generic')} "
                                f"({type(exc).__name__})")

    def _report_period(self) -> str:
        return (f"{self.f_from.date().toString('yyyy-MM-dd')} — "
                f"{self.f_to.date().toString('yyyy-MM-dd')}")

    def print_report(self):
        self._exporting = True
        try:
            self._print_report()
        finally:
            self._exporting = False

    def _print_report(self):
        from PySide6.QtPrintSupport import QPrintDialog, QPrinter
        from ..reports import _a4_landscape_layout
        rows, summary, config = self._export_rows()
        company = config.get("company_name", "")
        import base64
        logo = base64.b64decode(config["company_logo_b64"]) \
            if config.get("company_logo_b64") else None
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setPageLayout(_a4_landscape_layout())
        if QPrintDialog(printer, self).exec():
            render_print_report(
                rows, printer, company, self.tr.lang, summary,
                company_logo=logo, datetime_format=self._dt_format,
                display_timezone=self._display_tz,
                period=self._report_period())

    # -- settings -------------------------------------------------------------
    def _apply_display_config(self, config: dict):
        self._config = dict(config or {})
        self._dt_format = config.get("datetime_format",
                                     "yyyy-MM-dd HH:mm:ss")
        self._display_tz = config.get("display_timezone") \
            or system_timezone()
        self.page_size = config.get("default_page_size", 50)
        if hasattr(self, "page_size_box"):
            self.page_size_box.setCurrentText(str(self.page_size))
        self._auto_refresh = bool(config.get("auto_refresh", True))
        seconds = config.get("auto_refresh_seconds", 5)
        if self._auto_refresh and self.authenticated:
            self._auto_timer.start(int(seconds) * 1000)
        else:
            self._auto_timer.stop()

    def _render_clock_banner(self):
        if getattr(self, "_clock_drift_date", None):
            self.clock_banner.setText(self.tr.t("clock_drift").format(
                date=self._clock_drift_date))
            self.clock_banner.show()
        elif hasattr(self, "clock_banner"):
            self.clock_banner.hide()

    def _auto_refresh_paused(self) -> bool:
        """Never reload under a modal dialog (record details,
        confirmations, file pickers) or during export/print; the
        signature stays stale so the next poll catches up."""
        return self._exporting or \
            QApplication.activeModalWidget() is not None

    def _auto_refresh_logs(self):
        """Poll collector status only (cheap IPC); reload the page
        once when the stored-record signature changes. Badges,
        last-received and the clock banner update every poll even
        without new records; KPIs update with the reload."""
        if not (self.authenticated and self._auto_refresh
                and self.stack.currentWidget() is self.logs_page):
            return
        if self._auto_refresh_paused():
            return
        status = self.backend.call("collector.status")
        if not status.get("ok"):
            if status.get("error") == "AUTH_REQUIRED":
                self.logout()
                return
            self._update_status_badges(False)
            return
        self._update_status_badges(
            True, status.get("state", "unconfigured"))
        last = status.get("last_received_utc")
        self.status_label.setText(
            f"{self.tr.t('last_received')}: "
            f"{format_datetime(last, self._dt_format, self._display_tz) if last else self.tr.t('waiting')}")
        self._clock_drift_date = clock_drift_date(status)
        self._render_clock_banner()
        if records_signature(status) != self._records_signature:
            self.refresh_logs(auto=True)

    def load_settings(self):
        if not self.authenticated:
            return
        self._loading_settings = True
        try:
            config = self.backend.call("config.get").get("config", {})
            self._apply_display_config(config)
            me = self.backend.call("auth.me")
            self.acc_current_user.setText(me.get("username") or "")
            self.acc_new_user.clear()
            for field in (self.acc_user_pass, self.acc_current,
                          self.acc_new, self.acc_confirm):
                field.clear()
            self._update_strength()
            self.cfg_mode.setCurrentIndex(
                max(0, self.cfg_mode.findData(
                    config.get("mode", "receive"))))
            self.cfg_pbx.setText(config.get("pbx_ip", ""))
            bind = config.get("bind_ip", "0.0.0.0")
            ips = self.backend.call("net.local_ips").get("ips") or []
            self.cfg_bind.clear()
            for ip in ["0.0.0.0", *ips]:
                if self.cfg_bind.findText(ip) < 0:
                    self.cfg_bind.addItem(ip)
            self.cfg_bind.setCurrentText(bind)
            self.cfg_port.setValue(config.get("port", 9000))
            self.cfg_tz.setCurrentText(
                config.get("pbx_timezone") or system_timezone())
            self._update_mode_fields()
            self.gen_company.setText(config.get("company_name", ""))
            self._pending_logo_b64 = None
            self._render_logo_preview(config.get("company_logo_b64") or "")
            self.gen_lang.setCurrentIndex(
                0 if config.get("language", "ar") == "ar" else 1)
            self.gen_appearance.setCurrentIndex(max(
                0, self.gen_appearance.findData(
                    config.get("appearance", "system"))))
            self.gen_tz.setCurrentText(
                config.get("display_timezone") or system_timezone())
            self.gen_dt_format.setCurrentText(
                config.get("datetime_format", DATETIME_FORMATS[0]))
            self.gen_page_size.setCurrentIndex(max(
                0, self.gen_page_size.findData(
                    config.get("default_page_size", 50))))
            self.gen_auto_refresh.setChecked(
                bool(config.get("auto_refresh", True)))
            self.gen_refresh_seconds.setCurrentIndex(max(
                0, self.gen_refresh_seconds.findData(
                    config.get("auto_refresh_seconds", 5))))
            self.retention.setCurrentIndex(max(
                0, self.retention.findData(
                    config.get("retention_days", 0))))
            self.backup_schedule.setCurrentIndex(max(
                0, self.backup_schedule.findData(
                    config.get("backup_schedule", "off"))))
            status = self.backend.call("collector.status")
            state = status.get("state") or "unconfigured"
            reachable = bool(status.get("ok"))
            self._update_status_badges(reachable, state)
            self.conn_service_status.setText(self.tr.t(
                "service_running" if reachable else "service_stopped"))
            self.conn_pbx_status.setText(
                self.tr.t(pbx_badge_key(state)) if reachable
                else self.tr.t("pbx_failed"))
            self._last_status = status
            self._render_diagnosis(status)
            last = status.get("last_received_utc")
            self.conn_last_received.setText(
                format_datetime(last, self._dt_format, self._display_tz)
                if last else self.tr.t("waiting"))
            stats = self.backend.call("data.stats")
            self._render_data_stats(stats)
            self._settings_dirty.clear()
        finally:
            self._loading_settings = False

    def _render_data_stats(self, stats: dict):
        values = self._data_values
        values["db_size"].setText(format_bytes(stats.get("db_bytes", 0)))
        values["total_records"].setText(f"{stats.get('legs', 0):,}")
        for key in ("oldest_record", "newest_record"):
            raw = stats.get(f"{key}_utc")
            values[key].setText(
                format_datetime(raw, self._dt_format, self._display_tz)
                if raw else self.tr.t("none_yet"))
        values["db_path"].setText(stats.get("db_path") or "—")
        last = stats.get("last_backup")
        self.last_backup_label.setText(
            f"{format_datetime(last.get('utc'), self._dt_format, self._display_tz)}"
            f" · {last.get('path') or last.get('filename') or ''}"
            if last else self.tr.t("none_yet"))

    def _render_logo_preview(self, b64: str):
        if not b64:
            self.logo_preview.setPixmap(self.logo_preview.pixmap()
                                        .__class__())
            self.logo_preview.setText(self.tr.t("no_logo"))
            return
        import base64
        from PySide6.QtGui import QPixmap
        pixmap = QPixmap()
        if pixmap.loadFromData(base64.b64decode(b64)):
            self.logo_preview.setText("")
            self.logo_preview.setPixmap(pixmap.scaledToHeight(
                56, Qt.TransformationMode.SmoothTransformation))
        else:
            self.logo_preview.setText(self.tr.t("err_INVALID_LOGO"))

    def choose_logo(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "", "", "Images (*.png *.jpg *.jpeg)")
        if not path:
            return
        import base64
        import os
        if os.path.getsize(path) > 512 * 1024:
            self._show_banner(self.gen_banner,
                              self.tr.t("err_INVALID_LOGO"), ok=False)
            return
        with open(path, "rb") as fh:
            raw = fh.read()
        if not (raw.startswith(b"\x89PNG\r\n\x1a\n")
                or raw.startswith(b"\xff\xd8\xff")):
            self._show_banner(self.gen_banner,
                              self.tr.t("err_INVALID_LOGO"), ok=False)
            return
        self._pending_logo_b64 = base64.b64encode(raw).decode()
        self._render_logo_preview(self._pending_logo_b64)
        self._settings_dirty.add(2)
        self._show_banner(self.gen_banner, self.tr.t("logo_set"))

    def remove_logo(self):
        self._pending_logo_b64 = ""
        self._render_logo_preview("")
        self._settings_dirty.add(2)

    def _connection_params(self):
        return {"mode": self.cfg_mode.currentData(),
                "pbx_ip": self.cfg_pbx.text().strip(),
                "bind_ip": self.cfg_bind.currentText().strip()
                or "0.0.0.0",
                "port": self.cfg_port.value(),
                "pbx_timezone": self.cfg_tz.currentText()}

    def _validate_connection_inputs(self) -> str | None:
        params = self._connection_params()
        if not params["pbx_ip"]:
            return "PBX_IP_REQUIRED"
        if not valid_ip(params["pbx_ip"]):
            return "INVALID_PBX_IP"
        if params["mode"] == "receive" and not valid_ip(
                params["bind_ip"], allow_unspecified=True):
            return "INVALID_BIND_IP"
        if not (1 <= params["port"] <= 65535):
            return "INVALID_PORT"
        return None

    def _render_diagnosis(self, status: dict):
        port = status.get("port") or self.cfg_port.value()
        ips = status.get("local_ips") or self._this_pc_ips()
        self.conn_avaya_values.setText(
            self._avaya_values_text(port, ips))
        waiting = (status.get("state") == "listening"
                   and not status.get("frames_received"))
        self.diagnosis_group.setVisible(bool(waiting))
        if not waiting:
            return
        ip = ips[0] if ips else "—"
        text = self.tr.t("diagnosis_waiting").format(ip=ip, port=port)
        profiles = status.get("network_profiles") or []
        if any(str(p.get("NetworkCategory", "")).lower() == "public"
               for p in profiles):
            text += "\n" + self.tr.t("diagnosis_public_network")
        self.diagnosis_label.setText(text)

    def repair_connection(self):
        result = launch_elevated_repair(
            self.cfg_port.value(), collector_program_path())
        self._show_banner(
            self.conn_banner,
            self.tr.t("repair_started" if result.get("ok")
                      else "repair_failed"),
            ok=bool(result.get("ok")))

    def test_connection(self):
        error = self._validate_connection_inputs()
        if error:
            self._show_banner(self.conn_banner,
                              self.error_text(error), ok=False)
            return
        result = self.backend.call("collector.test",
                                   self._connection_params())
        if result.get("ok"):
            detail = result.get("detail")
            text = self.tr.t(detail) if detail in (
                "already_listening", "port_free", "tcp_connected",
                "already_connected") else self.tr.t("saved")
            self._show_banner(self.conn_banner, text)
        else:
            self._show_banner(self.conn_banner,
                              self.error_text(result.get("error")),
                              ok=False)

    def apply_connection(self):
        error = self._validate_connection_inputs()
        if error:
            self._show_banner(self.conn_banner,
                              self.error_text(error), ok=False)
            return
        result = self.backend.call("config.apply",
                                   self._connection_params())
        if result.get("ok"):
            self._settings_dirty.discard(1)
            self._show_banner(self.conn_banner, self.tr.t("saved"))
            self.load_settings()
            self._show_banner(self.conn_banner, self.tr.t("saved"))
        else:
            self._show_banner(self.conn_banner,
                              self.error_text(result.get("error")),
                              ok=False)

    def save_general(self):
        lang = "ar" if self.gen_lang.currentIndex() == 0 else "en"
        appearance = self.gen_appearance.currentData()
        params = {
            "company_name": self.gen_company.text().strip(),
            "language": lang,
            "display_timezone": self.gen_tz.currentText(),
            "appearance": appearance,
            "datetime_format": self.gen_dt_format.currentText(),
            "default_page_size": self.gen_page_size.currentData(),
            "auto_refresh": self.gen_auto_refresh.isChecked(),
            "auto_refresh_seconds":
                self.gen_refresh_seconds.currentData()}
        if self._pending_logo_b64 is not None:
            params["company_logo_b64"] = self._pending_logo_b64
        result = self.backend.call("config.apply", params)
        if result.get("ok"):
            self._settings_dirty.discard(2)
            self._apply_display_config(result.get("config") or params)
            self.apply_language(lang)
            self.apply_appearance(appearance)
            self.load_settings()
            self._show_banner(self.gen_banner,
                              self.tr.t("general_saved"))
        else:
            self._show_banner(self.gen_banner,
                              self.error_text(result.get("error")),
                              ok=False)

    def change_username(self):
        result = self.backend.call("auth.change_username", {
            "current_password": self.acc_user_pass.text(),
            "new_username": self.acc_new_user.text().strip()})
        if result.get("ok"):
            self.acc_current_user.setText(self.acc_new_user.text().strip())
            self.acc_new_user.clear()
            self.acc_user_pass.clear()
            self._settings_dirty.discard(0)
            self._show_banner(self.acc_user_banner,
                              self.tr.t("username_changed"))
        else:
            self._show_banner(self.acc_user_banner,
                              self.error_text(result.get("error")),
                              ok=False)

    def change_password(self):
        if self.acc_new.text() != self.acc_confirm.text():
            self._show_banner(self.acc_pass_banner,
                              self.tr.t("confirm_mismatch"), ok=False)
            return
        result = self.backend.call("auth.change_password", {
            "current": self.acc_current.text(),
            "new": self.acc_new.text()})
        if result.get("ok"):
            for field in (self.acc_current, self.acc_new,
                          self.acc_confirm):
                field.clear()
            self._update_strength()
            self._settings_dirty.discard(0)
            self._show_banner(self.acc_pass_banner,
                              self.tr.t("password_changed"))
        else:
            self._show_banner(self.acc_pass_banner,
                              self.error_text(result.get("error")),
                              ok=False)

    def save_retention(self):
        days = self.retention.currentData() or 0
        if days > 0:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle(self.tr.t("retention_confirm_title"))
            box.setText(self.tr.t("retention_confirm").format(days=days))
            yes = box.addButton(self.tr.t("save_retention"),
                                QMessageBox.ButtonRole.DestructiveRole)
            box.addButton(self.tr.t("stay"),
                          QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is not yes:
                return
        result = self.backend.call("data.retention_apply",
                                   {"days": days, "confirm": True})
        if result.get("ok"):
            self._settings_dirty.discard(3)
            text = (self.tr.t("retention_saved").format(
                        deleted=result.get("deleted", 0))
                    if days else self.tr.t("retention_permanent_saved"))
            self._show_banner(self.retention_banner, text)
            self._render_data_stats(self.backend.call("data.stats"))
        else:
            self._show_banner(self.retention_banner,
                              self.error_text(result.get("error")),
                              ok=False)

    def save_backup_schedule(self):
        result = self.backend.call("data.backup_schedule", {
            "schedule": self.backup_schedule.currentData()})
        if result.get("ok"):
            self._settings_dirty.discard(3)
            self._show_banner(self.data_banner,
                              self.tr.t("backup_schedule_saved"))
        else:
            self._show_banner(self.data_banner,
                              self.error_text(result.get("error")),
                              ok=False)

    def backup(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "", "raneen-smdr-backup.sqlite3", "SQLite (*.sqlite3)")
        if not path:
            return
        import shutil
        result = self.backend.call("data.backup")
        if not result.get("ok"):
            self._show_banner(self.data_banner,
                              self.error_text(result.get("error")),
                              ok=False)
            return
        try:
            shutil.copyfile(result["path"], path)
            shutil.copyfile(result["path"] + ".manifest.json",
                            path + ".manifest.json")
        except OSError as exc:
            self._show_banner(
                self.data_banner,
                f"{self.tr.t('err_generic')} ({exc.strerror or exc})",
                ok=False)
            return
        self._show_banner(self.data_banner,
                          self.tr.t("backup_created"))
        self._render_data_stats(self.backend.call("data.stats"))

    def restore(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "", "", "SQLite (*.sqlite3)")
        if not path:
            return
        import os
        import shutil
        import uuid
        stats = self.backend.call("data.stats")
        staging = stats.get("staging_dir")
        if not staging:
            self._show_banner(self.data_banner,
                              self.tr.t("service_unavailable"),
                              ok=False)
            return
        name = f"restore-{uuid.uuid4().hex}.sqlite3"
        staged = os.path.join(staging, name)
        try:
            shutil.copyfile(path, staged)
            manifest = path + ".manifest.json"
            if os.path.exists(manifest):
                shutil.copyfile(manifest, staged + ".manifest.json")
        except OSError as exc:
            self._show_banner(
                self.data_banner,
                f"{self.tr.t('err_generic')} ({exc.strerror or exc})",
                ok=False)
            return
        # Verify integrity/checksum/schema BEFORE any confirmation
        # or swap; a bad file never reaches restore.
        details = self.backend.call("data.verify_backup",
                                    {"filename": name})
        if not details.get("ok"):
            self._show_banner(self.data_banner,
                              self.error_text(details.get("error")),
                              ok=False)
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(self.tr.t("restore_verify_title"))
        box.setText(self.tr.t("restore_verified").format(
            legs=f"{details.get('legs') or 0:,}",
            oldest=format_datetime(details.get("oldest_record_utc"),
                                   self._dt_format, self._display_tz),
            newest=format_datetime(details.get("newest_record_utc"),
                                   self._dt_format, self._display_tz)))
        yes = box.addButton(self.tr.t("restore"),
                            QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(self.tr.t("stay"),
                      QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is not yes:
            return
        result = self.backend.call("data.restore", {"filename": name})
        if result.get("ok"):
            QMessageBox.information(self, "Raneen SMDR",
                                    self.tr.t("restore_done"))
            self.logout()
        else:
            self._show_banner(self.data_banner,
                              self.error_text(result.get("error")),
                              ok=False)

    def diagnostics(self):
        result = self.backend.call("diagnostics.get")
        if not result.get("ok"):
            self._show_banner(self.data_banner,
                              self.error_text(result.get("error")),
                              ok=False)
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "", "raneen-smdr-diagnostics.json", "JSON (*.json)")
        if path:
            import json
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(result, fh, ensure_ascii=False, indent=2,
                          default=str)
            self._show_banner(self.data_banner,
                              self.tr.t("diagnostics_saved"))
