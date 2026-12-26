"""Astryx design language for Qt (skill: astryx_frontend_design).

Semantic tokens only — components consume roles, never raw hex.
4px spacing scale, radius family 12/8/999, hairline borders, flat
midnight-navy sidebar, one primary action per screen, status colour
only in badges/banners. Light/dark are token swaps, not overrides.
Owner identity: Midnight Navy #142A40 + Teal #00A89C (brand.py);
Astryx supplies structure and discipline. Teal is darkened/lifted
per mode so text pairs stay WCAG AA.
"""
from __future__ import annotations

TOKENS = {
    "light": {
        "surface": "#f2f5f8", "raised": "#ffffff", "sunken": "#e8eef3",
        "border": "#d7e0e8", "border_strong": "#b9c9d6",
        "text": "#142a40", "muted": "#47617a",
        "accent": "#00776e", "accent_hover": "#00665e",
        "accent_soft": "#e0f2f0", "on_accent": "#ffffff",
        "sidebar": "#142a40", "sidebar_text": "#d6e4ef",
        "sidebar_muted": "#9fb6c9",
        "success": "#00a89c", "success_ink": "#00776e",
        "success_soft": "#e0f2f0",
        "warning": "#b7791f", "warning_ink": "#8a5a12",
        "warning_soft": "#faf0dc",
        "danger": "#c0392b", "danger_ink": "#a93226",
        "danger_soft": "#fbeae8", "on_danger": "#ffffff",
        "info": "#2f6fd0", "info_ink": "#1d4fb8", "info_soft": "#e6eefb",
        "focus": "#00776e", "disabled_bg": "#e8eef3",
        "disabled_text": "#7d93a6", "hover": "#eaf3f2",
    },
    "dark": {
        "surface": "#0b1b2a", "raised": "#12283d", "sunken": "#081522",
        "border": "#223a52", "border_strong": "#33506e",
        "text": "#e8f0f6", "muted": "#a9bfd2",
        "accent": "#2ec4b6", "accent_hover": "#5ad1c4",
        "accent_soft": "#123b3a", "on_accent": "#06231f",
        "sidebar": "#0e2236", "sidebar_text": "#d6e4ef",
        "sidebar_muted": "#9fb6c9",
        "success": "#2ec4b6", "success_ink": "#2ec4b6",
        "success_soft": "#123b3a",
        "warning": "#e0a93e", "warning_ink": "#e0a93e",
        "warning_soft": "#3a2d12",
        "danger": "#ff8a7a", "danger_ink": "#ff8a7a",
        "danger_soft": "#3d1a16", "on_danger": "#3d100c",
        "info": "#7aa8f0", "info_ink": "#a8c8ff", "info_soft": "#1b2c47",
        "focus": "#2ec4b6", "disabled_bg": "#10243a",
        "disabled_text": "#63798e", "hover": "#18334d",
    },
}


def stylesheet(mode: str, rtl: bool = True) -> str:
    t = TOKENS.get(mode, TOKENS["light"])
    align = "right" if rtl else "left"
    return f"""
    * {{ font-family: "Segoe UI", Tahoma, sans-serif; font-size: 14px;
         color: {t['text']}; }}
    QMainWindow, QWidget#root, QDialog, QMessageBox {{
        background: {t['surface']}; }}
    QWidget {{ background: transparent; }}
    QToolTip {{ background: {t['raised']}; color: {t['text']};
        border: 1px solid {t['border']}; border-radius: 8px;
        padding: 4px 8px; font-size: 12px; }}

    /* AppShell sidebar: flat midnight-navy block, active accent-soft pill */
    QWidget#sidebar {{ background: {t['sidebar']}; }}
    QLabel#brandMark {{ background: {t['accent_soft']};
        color: {t['accent']}; border-radius: 8px; font-size: 16px;
        font-weight: 700; padding: 4px 0; }}
    QLabel#brand {{ color: #ffffff; font-size: 18px; font-weight: 700; }}
    QLabel#brandSub {{ color: {t['sidebar_muted']}; font-size: 12px; }}
    QLabel#navCaption {{ color: {t['sidebar_muted']}; font-size: 12px;
        font-weight: 600; }}
    QPushButton#nav {{ background: transparent; color: {t['sidebar_text']};
        border: none; border-radius: 8px; padding: 8px 12px;
        min-height: 24px; text-align: {align}; font-size: 14px; }}
    QPushButton#nav:hover {{ background: rgba(255,255,255,0.08);
        border: none; }}
    QPushButton#nav:focus {{ border: 1px solid {t['accent']}; }}
    QPushButton#nav[active="true"] {{ background: {t['accent_soft']};
        color: {t['accent']}; font-weight: 700; }}
    QLabel#badge {{ border-radius: 999px; padding: 4px 12px;
        font-size: 12px; font-weight: 600; background: {t['accent_soft']};
        color: {t['accent']}; }}

    /* Typography roles */
    QLabel#pageTitle {{ font-size: 20px; font-weight: 700; }}
    QLabel#sectionTitle {{ font-size: 15px; font-weight: 700; }}
    QLabel#caption, QLabel#muted {{ color: {t['muted']}; font-size: 12px; }}
    QLabel#formLabel {{ font-size: 13px; font-weight: 600; }}
    QLabel#detailKey {{ color: {t['muted']}; font-size: 12px;
        font-weight: 600; }}
    QLabel#emptyTitle {{ font-size: 15px; font-weight: 700;
        color: {t['muted']}; }}
    QLabel#emptyHint {{ color: {t['muted']}; font-size: 12px; }}
    QLabel#emptyIcon {{ font-size: 32px; color: {t['muted']}; }}
    QLabel#filterLabel {{ font-size: 12px; font-weight: 600;
        color: {t['muted']}; }}
    QLabel#detailValue {{ font-size: 13px; font-weight: 600; }}
    QTextEdit#rawRecord {{ font-family: Consolas, monospace;
        font-size: 12px; background: {t['sunken']}; }}

    /* Cards + KPI */
    QFrame#card {{ background: {t['raised']};
        border: 1px solid {t['border']}; border-radius: 12px; }}
    QLabel#kpiChip {{ color: {t['accent']}; font-size: 12px; }}
    QLabel#kpiChipDanger {{ color: {t['danger_ink']}; font-size: 12px; }}
    QLabel#kpiNumber {{ font-size: 28px; font-weight: 700; }}
    QLabel#kpiLabel {{ color: {t['muted']}; font-size: 12px;
        font-weight: 600; }}

    /* Support center: icon chips, channel rows, clickable cards */
    QLabel#supportIcon {{ background: {t['sidebar']}; color: #ffffff;
        border-radius: 12px; font-size: 20px; font-weight: 700;
        padding: 8px 0; }}
    QLabel#channelIcon {{ background: {t['accent_soft']};
        color: {t['accent']}; border-radius: 8px; font-size: 16px;
        font-weight: 700; padding: 4px 0; }}
    QLabel#channelValue {{ color: {t['accent']}; font-size: 13px;
        font-weight: 600; }}
    QPushButton#supportCard {{ background: {t['raised']};
        border: 1px solid {t['border']}; border-radius: 12px;
        padding: 16px; text-align: {align}; }}
    QPushButton#supportCard:hover {{ background: {t['hover']};
        border-color: {t['accent']}; }}
    QPushButton#supportCard:focus {{ border: 1px solid {t['focus']}; }}
    QFrame#privacyCard {{ background: {t['accent_soft']};
        border: 1px solid {t['border']}; border-radius: 12px; }}
    QScrollArea {{ border: none; background: transparent; }}

    /* About: body text, flow diagram chips, license rows */
    QLabel#bodyText {{ font-size: 13px; }}
    QLabel#flowChip {{ background: {t['accent_soft']};
        color: {t['accent']}; border: 1px solid {t['border']};
        border-radius: 12px; padding: 12px 8px; font-size: 12px;
        font-weight: 700; }}
    QLabel#flowArrow {{ color: {t['accent']}; font-size: 16px;
        font-weight: 700; }}
    QPushButton#accordionHeader {{ background: transparent;
        border: none; padding: 4px 0; text-align: {align};
        font-size: 15px; font-weight: 700; color: {t['text']}; }}
    QPushButton#accordionHeader:hover {{ background: transparent;
        color: {t['accent']}; border: none; }}
    QPushButton#accordionHeader:focus {{ border: 1px solid {t['focus']};
        border-radius: 8px; }}
    QLabel#licenseRow {{ font-size: 12px; padding: 4px 0;
        border-bottom: 1px solid {t['border']}; }}

    /* Buttons: one primary, secondary outline, danger soft */
    QPushButton {{ background: {t['raised']};
        border: 1px solid {t['border']}; border-radius: 8px;
        padding: 8px 16px; min-height: 24px; }}
    QPushButton:hover {{ background: {t['hover']};
        border-color: {t['border_strong']}; }}
    QPushButton:pressed {{ background: {t['sunken']}; }}
    QPushButton:focus {{ border: 1px solid {t['focus']}; }}
    QPushButton:disabled {{ background: {t['disabled_bg']};
        color: {t['disabled_text']}; border-color: {t['border']}; }}
    QPushButton#primary {{ background: {t['accent']};
        color: {t['on_accent']}; border: 1px solid {t['accent']};
        font-weight: 700; }}
    QPushButton#primary:hover {{ background: {t['accent_hover']};
        border-color: {t['accent_hover']}; }}
    QPushButton#primary:disabled {{ background: {t['disabled_bg']};
        color: {t['disabled_text']}; border-color: {t['border']}; }}
    QPushButton#danger {{ background: {t['danger_soft']};
        color: {t['danger_ink']}; border: 1px solid {t['danger']}; }}
    QPushButton#danger:hover {{ border-color: {t['danger_ink']}; }}

    /* Forms: 40px fields, focus ring, error/disabled states */
    QLineEdit, QComboBox, QSpinBox, QDateEdit, QTextEdit {{
        background: {t['raised']}; border: 1px solid {t['border']};
        border-radius: 8px; padding: 8px 12px; min-height: 24px;
        selection-background-color: {t['accent_soft']};
        selection-color: {t['text']}; }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateEdit:focus,
    QTextEdit:focus {{ border: 1px solid {t['focus']}; }}
    QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled,
    QDateEdit:disabled {{ background: {t['disabled_bg']};
        color: {t['disabled_text']}; }}
    QComboBox::drop-down {{ border: none; width: 24px; }}
    QComboBox QAbstractItemView {{ background: {t['raised']};
        border: 1px solid {t['border']}; border-radius: 8px;
        padding: 4px; selection-background-color: {t['accent_soft']};
        selection-color: {t['text']}; outline: none; }}
    QSpinBox::up-button, QSpinBox::down-button,
    QDateEdit::up-button, QDateEdit::down-button {{
        border: none; width: 20px; background: transparent; }}
    QCalendarWidget QWidget {{ background: {t['raised']}; }}
    QCheckBox, QRadioButton {{ spacing: 8px; }}
    QCheckBox::indicator, QRadioButton::indicator {{
        width: 16px; height: 16px; border: 1px solid {t['border_strong']};
        border-radius: 4px; background: {t['raised']}; }}
    QCheckBox::indicator:checked {{ background: {t['accent']};
        border-color: {t['accent']}; }}
    QProgressBar {{ background: {t['sunken']}; border: none;
        border-radius: 999px; height: 8px; text-align: center;
        color: {t['muted']}; font-size: 12px; }}
    QProgressBar::chunk {{ background: {t['accent']};
        border-radius: 999px; }}

    /* Table: sunken header, hairlines, hover/alternate tint */
    QTableView, QTableWidget {{ background: {t['raised']};
        alternate-background-color: {t['surface']};
        border: 1px solid {t['border']}; border-radius: 12px;
        gridline-color: {t['border']};
        selection-background-color: {t['accent_soft']};
        selection-color: {t['text']}; outline: none; }}
    QTableView::item, QTableWidget::item {{ padding: 4px 8px;
        border: none; }}
    QTableView::item:hover, QTableWidget::item:hover {{
        background: {t['hover']}; }}
    QHeaderView::section {{ background: {t['sunken']};
        color: {t['muted']}; border: none;
        border-bottom: 1px solid {t['border']}; padding: 8px;
        font-size: 12px; font-weight: 600; min-height: 24px; }}
    QHeaderView::section:hover {{ color: {t['text']}; }}
    QTableCornerButton::section {{ background: {t['sunken']};
        border: none; }}

    /* Tabs */
    QTabWidget::pane {{ border: 1px solid {t['border']};
        border-radius: 12px; background: {t['raised']}; top: -1px; }}
    QTabBar {{ background: transparent; }}
    QTabBar::tab {{ padding: 8px 16px; margin: 0 2px;
        border: 1px solid transparent; border-radius: 8px;
        color: {t['muted']}; min-height: 24px; }}
    QTabBar::tab:hover {{ background: {t['hover']}; color: {t['text']}; }}
    QTabBar::tab:selected {{ background: {t['accent_soft']};
        color: {t['accent']}; font-weight: 700; }}
    QTabBar::tab:focus {{ border-color: {t['focus']}; }}

    /* Badges + banners: soft status, ink text (AA) */
    QLabel#badgeSuccess {{ border-radius: 999px; padding: 4px 12px;
        font-size: 12px; font-weight: 600;
        background: {t['success_soft']}; color: {t['success_ink']}; }}
    QLabel#badgeWarning {{ border-radius: 999px; padding: 4px 12px;
        font-size: 12px; font-weight: 600;
        background: {t['warning_soft']}; color: {t['warning_ink']}; }}
    QLabel#badgeDanger {{ border-radius: 999px; padding: 4px 12px;
        font-size: 12px; font-weight: 600;
        background: {t['danger_soft']}; color: {t['danger_ink']}; }}
    QLabel#badgeInfo {{ border-radius: 999px; padding: 4px 12px;
        font-size: 12px; font-weight: 600;
        background: {t['info_soft']}; color: {t['info_ink']}; }}
    QLabel#badgeNeutral {{ border-radius: 999px; padding: 4px 12px;
        font-size: 12px; font-weight: 600;
        background: {t['sunken']}; color: {t['muted']}; }}
    QLabel#bannerWarn {{ background: {t['warning_soft']};
        color: {t['warning_ink']}; border: 1px solid {t['warning']};
        border-radius: 8px; padding: 8px 12px; }}
    QLabel#bannerErr {{ background: {t['danger_soft']};
        color: {t['danger_ink']}; border: 1px solid {t['danger']};
        border-radius: 8px; padding: 8px 12px; }}
    QLabel#bannerOk {{ background: {t['success_soft']};
        color: {t['success_ink']}; border: 1px solid {t['success']};
        border-radius: 8px; padding: 8px 12px; }}
    QLabel#bannerInfo {{ background: {t['info_soft']};
        color: {t['info_ink']}; border: 1px solid {t['info']};
        border-radius: 8px; padding: 8px 12px; }}

    /* Settings groups: functional cards, unified field rhythm */
    QGroupBox {{ background: {t['raised']};
        border: 1px solid {t['border']}; border-radius: 12px;
        margin-top: 12px; padding: 16px; font-weight: 700; }}
    QGroupBox::title {{ subcontrol-origin: margin;
        subcontrol-position: top {align}; padding: 0 8px;
        color: {t['text']}; }}

    /* Dialogs, menus, scrollbars. Dialogs are separate top-level
       windows: they must carry their own surface + ink in BOTH
       modes (owner screenshot: black QMessageBox, navy text).
       The stylesheet is also applied at QApplication level so
       every popup inherits it. */
    QDialog, QMessageBox, QFileDialog, QInputDialog {{
        background: {t['surface']}; color: {t['text']}; }}
    QDialog QWidget, QMessageBox QWidget, QFileDialog QWidget {{
        color: {t['text']}; }}
    QDialog QLabel, QMessageBox QLabel, QFileDialog QLabel {{
        color: {t['text']}; background: transparent; }}
    QDialog QLabel#dialogTitle {{ font-size: 16px; font-weight: 700; }}
    QMessageBox QLabel {{ font-size: 14px; }}
    QMessageBox QLabel#qt_msgbox_label,
    QMessageBox QLabel#qt_msgbox_informativelabel {{
        color: {t['text']}; }}
    QMessageBox QPushButton, QDialog QPushButton {{
        background: {t['raised']}; color: {t['text']};
        border: 1px solid {t['border']}; border-radius: 8px;
        padding: 8px 16px; min-width: 88px; }}
    QMessageBox QPushButton:hover, QDialog QPushButton:hover {{
        background: {t['hover']}; border-color: {t['border_strong']}; }}
    QMessageBox QPushButton:default {{ background: {t['accent']};
        color: {t['on_accent']}; border-color: {t['accent']};
        font-weight: 700; }}
    QFileDialog QListView, QFileDialog QTreeView,
    QDialog QListView, QDialog QTreeView {{
        background: {t['raised']}; color: {t['text']};
        border: 1px solid {t['border']}; border-radius: 8px;
        selection-background-color: {t['accent_soft']};
        selection-color: {t['text']}; }}
    QDialog QTextEdit, QDialog QTextBrowser {{
        background: {t['raised']}; color: {t['text']}; }}
    QMenu {{ background: {t['raised']}; border: 1px solid {t['border']};
        border-radius: 8px; padding: 4px; }}
    QMenu::item {{ padding: 8px 16px; border-radius: 4px; }}
    QMenu::item:selected {{ background: {t['accent_soft']};
        color: {t['text']}; }}
    QScrollBar:vertical {{ background: transparent; width: 12px;
        margin: 0; }}
    QScrollBar::handle:vertical {{ background: {t['border_strong']};
        border-radius: 999px; min-height: 32px; }}
    QScrollBar::handle:vertical:hover {{ background: {t['muted']}; }}
    QScrollBar:horizontal {{ background: transparent; height: 12px;
        margin: 0; }}
    QScrollBar::handle:horizontal {{ background: {t['border_strong']};
        border-radius: 999px; min-width: 32px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QSplitter::handle {{ background: {t['border']}; }}
    """
