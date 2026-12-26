"""About tab: owner model sections, flow, licenses, i18n."""
import pytest

from raneen_smdr.ui.i18n import STRINGS

SECTIONS = ("overview", "how", "setup", "usage", "security", "licenses")


def test_about_i18n_keys_both_languages():
    keys = [k for k in STRINGS["ar"] if k.startswith("about_")]
    assert len(keys) >= 20
    for key in keys:
        assert STRINGS["en"].get(key), key
        assert STRINGS["ar"][key] != key
    for section in SECTIONS:
        assert STRINGS["ar"][f"about_{section}_title"]
        assert len(STRINGS["ar"][f"about_{section}_body"]) > 80
        assert len(STRINGS["en"][f"about_{section}_body"]) > 80
    assert STRINGS["ar"]["about_tagline"] == \
        "Call Detail Recording & Reporting"
    assert STRINGS["ar"]["about_free_badge"] == "مجاني"
    # Honest product rules survive in the copy, both languages.
    assert "سجل SMDR" in STRINGS["ar"]["about_overview_body"]
    assert "SMDR record" in STRINGS["en"]["about_overview_body"]
    assert "9000" in STRINGS["ar"]["about_setup_body"]
    assert "SMDR Only" in STRINGS["en"]["about_setup_body"]
    assert "Argon2id" in STRINGS["ar"]["about_security_body"]
    assert "غير مشفرة" in STRINGS["ar"]["about_security_body"]
    assert "not encrypted" in STRINGS["en"]["about_security_body"]


def test_licenses_mirror_third_party_notices():
    from pathlib import Path
    from raneen_smdr.about import LICENSES
    notices = (Path(__file__).resolve().parents[1]
               / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    for name, version, license_name in LICENSES:
        assert name.split(" (")[0] in notices, name
        if version not in ("Windows", "—"):
            assert version in notices, (name, version)
        assert license_name.split(" (")[0] in notices, license_name
    by_name = {n: lic for n, _v, lic in LICENSES}
    assert by_name["PySide6-Essentials (Qt for Python)"] == "LGPL-3.0"


try:
    from PySide6.QtWidgets import QApplication
    HAS_QT_WIDGETS = True
except Exception:  # libEGL absent in some Linux VMs
    HAS_QT_WIDGETS = False


@pytest.mark.skipif(not HAS_QT_WIDGETS,
                    reason="QtWidgets unavailable (libEGL)")
def test_about_tab_widgets_and_language_switch(tmp_path):
    app = QApplication.instance() or QApplication([])
    from raneen_smdr import VERSION
    from raneen_smdr.about import LICENSES
    from raneen_smdr.service_core import ServiceCore
    from raneen_smdr.ui.main_window import LocalBackend, MainWindow
    core = ServiceCore(str(tmp_path / "data"))
    try:
        opened = []
        MainWindow.open_guide = lambda self: opened.append(True)
        win = MainWindow(LocalBackend(core), lang="ar")
        assert win.tabs.count() == 7  # about still index 5
        assert win.about_tagline.text() == \
            "Call Detail Recording & Reporting"
        assert VERSION in win.about_version.text()
        assert win.about_free_badge.text() == "مجاني"
        assert set(win._about_titles) == set(SECTIONS)
        assert "نبذة عن البرنامج" in win._about_titles["overview"].text()
        assert "آلية عمل البرنامج" in win._about_titles["how"].text()
        assert "التراخيص وحقوق الملكية" in \
            win._about_titles["licenses"].text()
        assert set(win._flow_chips) == {
            "pbx", "service", "spool", "db", "ui"}
        assert "Avaya" in win._flow_chips["pbx"].text()
        assert "SQLite" in win._flow_chips["db"].text()
        assert all(a.text() == "◀" for a in win._flow_arrows)
        assert len(win._license_rows) == len(LICENSES)
        assert any("LGPL-3.0" in r.text() for r in win._license_rows)
        assert "©" in win.about_copyright.text()
        # Accordion: overview/how expanded, licenses collapsed,
        # header click toggles.
        assert not win._about_containers["overview"].isHidden()
        assert win._about_containers["licenses"].isHidden()
        win._about_titles["licenses"].click()
        assert not win._about_containers["licenses"].isHidden()
        assert "9000" in win._conn_diagrams["receive"].text()
        # License reader dialog: entries, copy writes clipboard.
        from raneen_smdr.support import load_license_entries
        dialog = win._text_dialog("t", load_license_entries())
        combo = dialog.findChild(type(win.gen_lang))
        assert combo.count() >= 12
        dialog.close()
        # Guide button routes through open_guide.
        win.about_guide_btn.click()
        assert opened == [True]
        # English switch relabels everything, arrows flip.
        win.apply_language("en")
        assert win.about_free_badge.text() == "Free"
        assert "About the program" in win._about_titles["overview"].text()
        assert "How it works" in win._about_titles["how"].text()
        assert "Licenses & copyright" in \
            win._about_titles["licenses"].text()
        assert all(a.text() == "▶" for a in win._flow_arrows)
        assert win.about_guide_btn.text() == \
            "Open the full setup guide"
        win.close()
    finally:
        core.stop()


def test_freeware_license_file_bilingual_and_referenced():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    text = (root / "LICENSE.txt").read_text(encoding="utf-8")
    # Arabic + English, proprietary freeware, not open source.
    assert "ليس" in text and "مفتوح المصدر" in text
    assert "NOT" in text and "open-source" in text
    assert "جميع الحقوق محفوظة" in text
    assert "All rights are reserved" in text
    # Free use incl. commercial internal; unmodified redistribution.
    assert "التجاري والداخلي" in text
    assert "commercial and internal" in text
    assert "دون أي تعديل" in text and "without modification" in text
    # Restrictions + ownership + as-is + third-party carve-out.
    for needle in ("بيع البرنامج", "الهندسة العكسية", "كما هو",
                   "sell, rent", "reverse engineer", '"as is"',
                   "LGPL-3.0", "THIRD_PARTY_NOTICES"):
        assert needle in text, needle
    # Referenced by installer license page, shipped file, README,
    # and the About licenses copy in both languages.
    installer = (root / "packaging" / "installer.iss").read_text(
        encoding="utf-8")
    assert "LicenseFile=..\\LICENSE.txt" in installer
    assert 'Source: "..\\LICENSE.txt"' in installer
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "proprietary freeware" in readme
    assert "LICENSE.txt" in readme
    assert "ليس مفتوح المصدر" in STRINGS["ar"]["about_licenses_body"]
    assert "not open-source" in STRINGS["en"]["about_licenses_body"]
    assert "LICENSE.txt" in STRINGS["ar"]["about_licenses_body"]
    assert "LICENSE.txt" in STRINGS["en"]["about_licenses_body"]


def test_trademark_disclaimer_everywhere():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    license_text = (root / "LICENSE.txt").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    for text in (license_text, readme):
        assert "Avaya and Avaya IP Office are trademarks" in text
        assert "not an official Avaya" in text
        assert "not endorsed by Avaya unless" in text
    assert "علامتان تجاريتان مملوكتان لمالكيهما" in license_text
    assert "ليس منتجًا رسميًا من Avaya" in license_text
    assert "علامتان تجاريتان مملوكتان لمالكيهما" in \
        STRINGS["ar"]["about_licenses_note"]
    assert "not endorsed by Avaya unless documented otherwise" in \
        STRINGS["en"]["about_licenses_note"]


def test_generated_license_assets_and_scripts():
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    notices = (root / "THIRD_PARTY_NOTICES.txt").read_text(
        encoding="utf-8")
    assert "PySide6-Essentials" in notices
    assert "LGPL-3.0" in notices
    assert "trademarks of their owners" in notices
    data = json.loads((root / "src" / "raneen_smdr" / "assets"
                       / "third_party_licenses.json").read_text(
                           encoding="utf-8"))
    assert len(data) >= 10
    assert any(e["name"] == "PySide6-Essentials" for e in data)
    for script in ("generate_licenses.py", "prepare_build.py"):
        assert (root / "scripts" / script).is_file()
    from raneen_smdr.support import load_license_entries
    entries = load_license_entries()
    assert entries[0][0].startswith("Raneen SMDR")
    assert "Freeware" in entries[0][1]
    assert any("LGPL" in title for title, _ in entries)
