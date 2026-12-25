"""Astryx design language for Qt: semantic tokens, 4px spacing, radius
12/8/999, hairline borders, one soft shadow family, green identity.
Tokens mirror ~/workspace/custom-skills/astryx_frontend_design/SKILL.md.
"""
from __future__ import annotations

TOKENS = {
    "light": {
        "surface": "#f4f6f8", "raised": "#ffffff", "sunken": "#eef2f5",
        "border": "#dde5ec", "text": "#16222d", "muted": "#5b6b7a",
        "accent": "#0f7a5c", "accent_soft": "#e2f2ec", "on_accent": "#ffffff",
        "sidebar": "#0d2f28", "sidebar_text": "#d7e6df",
        "success": "#1d8a5f", "warning": "#b7791f", "danger": "#c0392b",
        "danger_soft": "#fbeae8", "warning_soft": "#faf0dc",
        "success_soft": "#e2f2ec",
    },
    "dark": {
        "surface": "#10161d", "raised": "#18212b", "sunken": "#0c1218",
        "border": "#26313d", "text": "#e8eef3", "muted": "#93a5b5",
        "accent": "#2fbf94", "accent_soft": "#173a30", "on_accent": "#06231a",
        "sidebar": "#0a201b", "sidebar_text": "#c4d8cf",
        "success": "#3ecf8e", "warning": "#e0a93e", "danger": "#ff8a7a",
        "danger_soft": "#3d1a16", "warning_soft": "#3a2d12",
        "success_soft": "#173a30",
    },
}


def stylesheet(mode: str) -> str:
    t = TOKENS.get(mode, TOKENS["light"])
    return f"""
    * {{ font-family: "Segoe UI", Tahoma, sans-serif; font-size: 14px;
         color: {t['text']}; }}
    QMainWindow, QWidget#root {{ background: {t['surface']}; }}
    QWidget#sidebar {{ background: {t['sidebar']}; }}
    QLabel#brand {{ color: #ffffff; font-size: 18px; font-weight: 700; }}
    QLabel#brandSub {{ color: {t['sidebar_text']}; font-size: 11px; }}
    QPushButton#nav {{ background: transparent; color: {t['sidebar_text']};
        border: none; border-radius: 8px; padding: 10px 14px;
        text-align: left; font-size: 14px; }}
    QPushButton#nav:hover {{ background: rgba(255,255,255,0.08); }}
    QPushButton#nav[active="true"] {{ background: {t['accent_soft']};
        color: {t['accent']}; font-weight: 700; }}
    QLabel#pageTitle {{ font-size: 20px; font-weight: 700; }}
    QLabel#sectionTitle {{ font-size: 15px; font-weight: 700; }}
    QLabel#caption, QLabel.muted {{ color: {t['muted']}; font-size: 12px; }}
    QFrame#card {{ background: {t['raised']}; border: 1px solid {t['border']};
        border-radius: 12px; }}
    QLabel#kpiNumber {{ font-size: 28px; font-weight: 700; }}
    QLabel#kpiLabel {{ color: {t['muted']}; font-size: 12px; }}
    QPushButton {{ background: {t['raised']}; border: 1px solid {t['border']};
        border-radius: 8px; padding: 8px 16px; min-height: 24px; }}
    QPushButton:hover {{ border-color: {t['accent']}; }}
    QPushButton#primary {{ background: {t['accent']}; color: {t['on_accent']};
        border: none; font-weight: 700; }}
    QPushButton#danger {{ background: {t['danger_soft']};
        color: {t['danger']}; border: 1px solid {t['danger']}; }}
    QLineEdit, QComboBox, QSpinBox, QDateEdit {{
        background: {t['raised']}; border: 1px solid {t['border']};
        border-radius: 8px; padding: 8px 10px; min-height: 22px; }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateEdit:focus {{
        border: 2px solid {t['accent']}; }}
    QTableView {{ background: {t['raised']}; border: 1px solid {t['border']};
        border-radius: 12px; gridline-color: {t['border']};
        selection-background-color: {t['accent_soft']};
        selection-color: {t['text']}; }}
    QHeaderView::section {{ background: {t['sunken']}; color: {t['muted']};
        border: none; border-bottom: 1px solid {t['border']};
        padding: 8px; font-size: 12px; font-weight: 600; }}
    QTabWidget::pane {{ border: 1px solid {t['border']}; border-radius: 12px;
        background: {t['raised']}; }}
    QTabBar::tab {{ padding: 8px 16px; border-radius: 8px; color: {t['muted']}; }}
    QTabBar::tab:selected {{ background: {t['accent_soft']};
        color: {t['accent']}; font-weight: 700; }}
    QLabel#badge {{ border-radius: 999px; padding: 3px 10px;
        font-size: 12px; font-weight: 600; background: {t['accent_soft']};
        color: {t['accent']}; }}
    QLabel#bannerWarn {{ background: {t['warning_soft']};
        border: 1px solid {t['warning']}; border-radius: 8px; padding: 10px; }}
    QLabel#bannerErr {{ background: {t['danger_soft']};
        border: 1px solid {t['danger']}; border-radius: 8px; padding: 10px; }}
    """
