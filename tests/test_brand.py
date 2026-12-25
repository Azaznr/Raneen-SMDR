"""Brand identity guards: owner logo, navy/teal tokens, icon, reports."""
import struct
import zipfile

from raneen_smdr import brand
from raneen_smdr.reports import build_report_html, export_xlsx
from raneen_smdr.ui.theme import TOKENS


def test_logo_assets_carry_owner_colours():
    logo = brand.LOGO_SVG.read_text()
    assert brand.NAVY in logo and brand.TEAL in logo
    dark = brand.LOGO_DARK_SVG.read_text()
    assert "#FFFFFF" in dark and brand.TEAL_BRIGHT in dark
    assert brand.NAVY in brand.ICON_SVG.read_text()


def test_theme_uses_navy_sidebar_and_teal_accent():
    assert TOKENS["light"]["sidebar"].upper() == brand.NAVY
    assert TOKENS["light"]["text"].upper() == brand.NAVY
    assert TOKENS["light"]["accent"].upper() == brand.TEAL_INK  # AA-darkened teal
    assert TOKENS["dark"]["accent"].upper() == brand.TEAL_BRIGHT


def test_render_png_and_ico():
    png = brand.render_png(brand.ICON_SVG, 64, 64)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", png[16:24]) == (64, 64)
    ico = brand.ico_bytes()
    reserved, kind, count = struct.unpack("<HHH", ico[:6])
    assert (reserved, kind) == (0, 1) and count == 7
    # every entry points at a PNG blob inside the file
    for i in range(count):
        entry = ico[6 + 16 * i:6 + 16 * (i + 1)]
        size, offset = struct.unpack("<II", entry[8:16])
        assert ico[offset:offset + 4] == b"\x89PNG"
        assert offset + size <= len(ico)


def test_report_html_has_logo_and_brand_header():
    html = build_report_html([], "شركة", "ar")
    assert "data:image/png;base64," in html
    assert "#142A40" in html


def test_xlsx_embeds_logo(tmp_path):
    dest = str(tmp_path / "r.xlsx")
    assert export_xlsx(iter([]), dest, "", "en") == 0
    with zipfile.ZipFile(dest) as zf:
        names = zf.namelist()
        assert "xl/media/logo.png" in names
        assert "xl/drawings/drawing1.xml" in names
        sheet = next(n for n in names if n.startswith("xl/worksheets/sheet"))
        assert b"drawing" in zf.read(sheet)
    from openpyxl import load_workbook
    assert load_workbook(dest).active is not None
