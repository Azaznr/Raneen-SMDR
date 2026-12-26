"""Contact Us support center: owner channels, cards, guide, i18n."""
import pytest

from raneen_smdr import support
from raneen_smdr.ui.i18n import STRINGS


def test_owner_channels_exact():
    by_key = {k: (v, u, c) for k, v, u, c in support.CHANNELS}
    assert by_key["email"][1] == "mailto:aziz@oprasolutions.com"
    assert by_key["whatsapp"] == (
        "+966507746779", "https://wa.me/966507746779", "+966507746779")
    assert by_key["github"][1] == "https://github.com/Azaznr/Raneen-SMDR"
    assert by_key["website"][1] == "https://new.oprasolutions.com"


def test_mailto_carries_version_only_no_data():
    url = support.mailto_url("مشكلة", "0.9.1-rc.4", "صف المشكلة:")
    assert url.startswith("mailto:aziz@oprasolutions.com?subject=")
    assert "0.9.1-rc.4" in url
    assert "0555" not in url and "legs" not in url


def test_guide_resolves_in_repo_both_languages():
    for lang in ("ar", "en"):
        guide = support.find_guide(lang)
        assert guide is not None and guide.is_file()
        assert guide.name == f"avaya-setup-{lang}.md"


def test_i18n_contact_keys_both_languages():
    keys = [k for k in STRINGS["ar"]
            if k.startswith(("contact_", "support_", "guide_"))]
    assert len(keys) >= 25
    for key in keys:
        assert STRINGS["en"].get(key), key
        assert STRINGS["ar"][key] != key


try:
    from PySide6.QtWidgets import QApplication
    HAS_QT_WIDGETS = True
except Exception:  # libEGL absent in some Linux VMs
    HAS_QT_WIDGETS = False


@pytest.mark.skipif(not HAS_QT_WIDGETS,
                    reason="QtWidgets unavailable (libEGL)")
def test_contact_tab_widgets_and_language_switch(tmp_path):
    app = QApplication.instance() or QApplication([])
    from raneen_smdr.service_core import ServiceCore
    from raneen_smdr.ui.main_window import LocalBackend, MainWindow
    core = ServiceCore(str(tmp_path / "data"))
    try:
        win = MainWindow(LocalBackend(core), lang="ar")
        # 7 tabs, contact is index 4 with 4 channels x open/copy
        assert win.tabs.count() == 7
        assert len(win._channel_buttons) == 8
        assert set(win._support_cards) == {
            "report", "suggest", "guide", "diagnostics"}
        assert "تواصل معنا" in win.contact_title.text()
        assert "الإبلاغ عن مشكلة" in win._support_cards["report"].text()
        assert "خصوصية" in win.privacy_title.text()
        # copy button writes clipboard
        win._channel_buttons[1].click()
        assert app.clipboard().text() == "aziz@oprasolutions.com"
        # open buttons route through _open_url with exact URLs
        opened = []
        win._open_url = opened.append
        win._channel_buttons[2].click()  # whatsapp open
        assert opened == ["https://wa.me/966507746779"]
        win._support_cards["report"].click()
        assert opened[-1].startswith("mailto:aziz@oprasolutions.com")
        # English switch relabels everything
        win.apply_language("en")
        assert win.contact_title.text() == "Contact Us"
        assert "Report a problem" in win._support_cards["report"].text()
        assert win._channel_buttons[0].text() == "Open"
        win.close()
    finally:
        core.stop()
