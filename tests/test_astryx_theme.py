"""Astryx design-language guards: semantic tokens, AA contrast,
component coverage in QSS, RTL nav alignment."""
from raneen_smdr.ui.theme import TOKENS, stylesheet


def _lum(hex_color):
    channels = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
              for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(a, b):
    x, y = _lum(a), _lum(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


# (foreground token, background token) pairs actually rendered as text
TEXT_PAIRS = [
    ("text", "surface"), ("text", "raised"), ("muted", "surface"),
    ("muted", "raised"), ("muted", "sunken"),
    ("on_accent", "accent"), ("on_accent", "accent_hover"),
    ("accent", "accent_soft"), ("accent", "raised"),
    ("success_ink", "success_soft"), ("warning_ink", "warning_soft"),
    ("danger_ink", "danger_soft"), ("info_ink", "info_soft"),
    ("sidebar_text", "sidebar"), ("sidebar_muted", "sidebar"),
]


def test_token_parity_and_roles():
    assert set(TOKENS["light"]) == set(TOKENS["dark"])
    for role in ("surface", "raised", "sunken", "border", "text",
                 "muted", "accent", "accent_soft", "on_accent",
                 "success_ink", "warning_ink", "danger_ink",
                 "info_ink", "focus", "sidebar"):
        assert role in TOKENS["light"]


def test_text_contrast_aa_both_modes():
    for mode, tokens in TOKENS.items():
        for fg, bg in TEXT_PAIRS:
            ratio = _contrast(tokens[fg], tokens[bg])
            assert ratio >= 4.5, f"{mode} {fg} on {bg}: {ratio:.2f}"


def test_stylesheet_covers_all_components():
    for mode in ("light", "dark"):
        css = stylesheet(mode)
        for selector in ("QWidget#sidebar", "QPushButton#nav",
                         "QFrame#card", "QLabel#kpiNumber",
                         "QPushButton#primary", "QPushButton#danger",
                         "QLineEdit:focus", "QComboBox QAbstractItemView",
                         "QTableView", "QHeaderView::section",
                         "QTabBar::tab:selected", "QLabel#badgeSuccess",
                         "QLabel#bannerErr", "QLabel#bannerWarn",
                         "QDialog", "QMessageBox", "QMenu",
                         "QScrollBar:vertical", "QProgressBar",
                         "QPushButton:disabled", "QToolTip",
                         "QLabel#emptyTitle", "QLabel#formLabel"):
            assert selector in css, f"{mode} missing {selector}"
        # radius family 12/8/999 only
        assert "border-radius: 12px" in css
        assert "border-radius: 8px" in css
        assert "border-radius: 999px" in css


def test_nav_alignment_follows_direction():
    assert "text-align: right" in stylesheet("light", rtl=True)
    assert "text-align: left" in stylesheet("light", rtl=False)
