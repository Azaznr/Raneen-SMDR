"""Excel / PDF report generation from filtered call records.

Phone numbers are written as text (leading zeros preserved) and any
value that could be interpreted as a formula is neutralized. PDF uses
Qt (QPdfWriter + QTextDocument) for Arabic RTL shaping; printing uses
the same document via QPrinter.
"""
from __future__ import annotations

import os
from datetime import datetime

COLUMNS = [
    ("start_original", "Date & Time", "التاريخ والوقت"),
    ("extensions", "Extension(s)", "التحويلة"),
    ("caller", "Caller", "المتصل"),
    ("called", "Called", "المطلوب"),
    ("dialed", "Dialed", "الرقم المُدار"),
    ("direction", "Direction", "الاتجاه"),
    ("connected_s", "Connected (s)", "مدة الاتصال (ث)"),
    ("ring_s", "Ring (s)", "مدة الرنين (ث)"),
    ("status", "Status", "الحالة"),
    ("pbx_call_id", "Call ID", "معرف المكالمة"),
    ("parse_state", "Record state", "حالة السجل"),
    ("time_quality", "Time quality", "جودة الوقت"),
]

DIRECTION_LABELS = {
    "ar": {"incoming": "وارد", "outgoing": "صادر", "internal": "داخلي",
           "unknown": "غير معروف"},
    "en": {"incoming": "Incoming", "outgoing": "Outgoing",
           "internal": "Internal", "unknown": "Unknown"},
}
STATUS_LABELS = {
    "ar": {"connected": "متصلة", "not_connected": "غير متصلة",
           "unknown": "غير معروفة"},
    "en": {"connected": "Connected", "not_connected": "Not connected",
           "unknown": "Unknown"},
}


def row_values(row: dict, lang: str = "ar", datetime_format: str | None = None,
               display_timezone: str | None = None) -> list:
    exts = sorted({(row.get("party1_device") or ""), (row.get("party2_device") or "")})
    ext_text = ", ".join(e[1:] for e in exts if e[:1].upper() == "E" and e[1:].isdigit())
    values = []
    for key, _en, _ar in COLUMNS:
        if key == "extensions":
            values.append(ext_text or "—")
        elif key == "start_original" and datetime_format \
                and row.get("start_utc"):
            from .timeutil import format_datetime
            values.append(format_datetime(row["start_utc"],
                                          datetime_format,
                                          display_timezone))
        elif key == "direction":
            values.append(DIRECTION_LABELS[lang].get(row.get(key), row.get(key) or "—"))
        elif key == "status":
            values.append(STATUS_LABELS[lang].get(row.get(key), row.get(key) or "—"))
        elif key in ("parse_state", "time_quality"):
            labels = {
                "ar": {"accepted": "مقبول", "quarantined": "معزول",
                       "verified": "موثّق", "suspected": "مشتبه",
                       "unknown": "غير معروف"},
                "en": {"accepted": "Accepted", "quarantined": "Quarantined",
                       "verified": "Verified", "suspected": "Suspected",
                       "unknown": "Unknown"},
            }[lang]
            values.append(labels.get(row.get(key), row.get(key) or "—"))
        else:
            value = row.get(key)
            values.append("—" if value is None or value == "" else value)
    return values


def _safe_cell(value):
    """Neutralize spreadsheet formula injection; keep phones as text."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def export_xlsx(rows, dest_path: str, company: str = "", lang: str = "ar",
                summary: dict | None = None, progress=None,
                cancel=None, company_logo: bytes | None = None,
                datetime_format: str | None = None,
                display_timezone: str | None = None) -> int:
    """Write-only XLSX, streamed. Returns row count. Atomic via temp file."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Call Records" if lang == "en" else "سجلات المكالمات")
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    title = (f"{company} — Raneen SMDR" if company else "Raneen SMDR")
    ws.row_dimensions[1].height = 56  # room for the logo image
    ws.append([title])
    ws.append([("Generated" if lang == "en" else "تاريخ الإصدار") + ": "
               + datetime.now().strftime("%Y-%m-%d %H:%M")])
    ws.append([("Unit: SMDR records (legs), not unique calls" if lang == "en"
                else "وحدة القياس: سجلات SMDR (أجزاء)، ليست مكالمات فريدة")])
    headers = [ar if lang == "ar" else en for _k, en, ar in COLUMNS]
    ws.append(headers)
    count = 0
    for row in rows:
        if cancel is not None and cancel():
            wb.close()
            raise InterruptedError("export cancelled")
        ws.append([_safe_cell(v) for v in row_values(
            row, lang, datetime_format, display_timezone)])
        count += 1
        if progress and count % 1000 == 0:
            progress(count)
    if summary:
        ws2 = wb.create_sheet("Summary" if lang == "en" else "الملخص")
        for key, value in summary.items():
            ws2.append([key, value])
    tmp = dest_path + ".tmp"
    wb.save(tmp)
    _inject_logo_xlsx(tmp, company_logo)
    os.replace(tmp, dest_path)
    return count


def _inject_logo_xlsx(path: str, company_logo: bytes | None = None) -> None:
    """Embed the brand logo PNG into the first sheet.

    openpyxl image support needs Pillow (not a dependency) and the
    write-only workbook cannot carry images, so the drawing part is
    injected into the XLSX zip directly: media + drawing + rels +
    content-type overrides. Failure leaves a valid logo-less file.
    """
    import zipfile
    from xml.etree import ElementTree as ET

    from .brand import LOGO_SVG, render_png
    try:
        # Company logo (PNG) replaces the brand mark when set;
        # JPEG cannot ride the PNG drawing part, brand is fallback.
        png = company_logo if company_logo and \
            company_logo.startswith(b"\x89PNG") else \
            render_png(LOGO_SVG, 360)
        with zipfile.ZipFile(path) as zin:
            names = zin.namelist()
            sheet = next(n for n in names
                         if n.startswith("xl/worksheets/sheet"))
            parts = {n: zin.read(n) for n in names}
        ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
              "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
              "ct": "http://schemas.openxmlformats.org/package/2006/content-types",
              "pr": "http://schemas.openxmlformats.org/package/2006/relationships"}
        for prefix, uri in ns.items():
            ET.register_namespace("" if prefix in ("m", "ct", "pr") else prefix,
                                  uri)
        # Sheet: <drawing r:id="rIdLogo"/> after sheetData.
        root = ET.fromstring(parts[sheet])
        drawing = ET.SubElement(root, f"{{{ns['m']}}}drawing")
        drawing.set(f"{{{ns['r']}}}id", "rIdLogo")
        parts[sheet] = ET.tostring(root, xml_declaration=True,
                                   encoding="UTF-8")
        rels_name = sheet.replace("xl/worksheets/",
                                  "xl/worksheets/_rels/") + ".rels"
        if rels_name in parts:
            rels = ET.fromstring(parts[rels_name])
        else:
            rels = ET.Element(f"{{{ns['pr']}}}Relationships")
        rel = ET.SubElement(rels, f"{{{ns['pr']}}}Relationship")
        rel.set("Id", "rIdLogo")
        rel.set("Type", ns["r"] + "/drawing")
        rel.set("Target", "../drawings/drawing1.xml")
        parts[rels_name] = ET.tostring(rels, xml_declaration=True,
                                       encoding="UTF-8")
        # Drawing anchored at A1, ~360x74 px (EMU: 9525 per px).
        cx, cy = 360 * 9525, 74 * 9525
        parts["xl/drawings/drawing1.xml"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/'
            'drawingml/2006/spreadsheetDrawing" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/'
            '2006/relationships"><xdr:oneCellAnchor>'
            '<xdr:from><xdr:col>0</xdr:col><xdr:colOff>0</xdr:colOff>'
            '<xdr:row>0</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
            f'<xdr:ext cx="{cx}" cy="{cy}"/><xdr:pic><xdr:nvPicPr>'
            '<xdr:cNvPr id="1" name="Raneen SMDR logo"/><xdr:cNvPicPr/>'
            '</xdr:nvPicPr><xdr:blipFill><a:blip r:embed="rIdImg"/>'
            '<a:stretch><a:fillRect/></a:stretch></xdr:blipFill>'
            '<xdr:spPr><a:xfrm><a:off x="0" y="0"/>'
            f'<a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr>'
            '</xdr:pic><xdr:clientData/></xdr:oneCellAnchor></xdr:wsDr>'
        ).encode()
        parts["xl/drawings/_rels/drawing1.xml.rels"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<Relationships xmlns="{ns["pr"]}">'
            f'<Relationship Id="rIdImg" Type="{ns["r"]}/image" '
            'Target="../media/logo.png"/></Relationships>').encode()
        parts["xl/media/logo.png"] = png
        ct = ET.fromstring(parts["[Content_Types].xml"])
        for part_name, ctype in (
                ("/xl/drawings/drawing1.xml",
                 "application/vnd.openxmlformats-officedocument.drawing+xml"),
                ("/xl/media/logo.png", "image/png")):
            if not any(el.get("PartName") == part_name
                       or el.get("Extension") == "png" and "png" in part_name
                       for el in ct):
                el = ET.SubElement(ct, f"{{{ns['ct']}}}Override")
                el.set("PartName", part_name)
                el.set("ContentType", ctype)
        parts["[Content_Types].xml"] = ET.tostring(
            ct, xml_declaration=True, encoding="UTF-8")
        tmp = path + ".logo"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for name, data in parts.items():
                zout.writestr(name, data)
        os.replace(tmp, path)
    except Exception:
        pass  # logo is decoration; never fail an export for it


# Column widths (%) summing to 100 so the table always fills the
# printable width instead of shrinking to content.
_COLUMN_WIDTHS = [12, 6, 10, 10, 10, 7, 7, 7, 8, 8, 8, 7][:len(COLUMNS)]


def build_report_html(rows: list[dict], company: str = "", lang: str = "ar",
                      summary: dict | None = None,
                      company_logo: bytes | None = None,
                      datetime_format: str | None = None,
                      display_timezone: str | None = None,
                      period: str = "") -> str:
    import html as html_mod
    rtl = lang == "ar"
    headers = "".join(
        f'<th width="{w}%">{html_mod.escape(ar if rtl else en)}</th>'
        for (_k, en, ar), w in zip(COLUMNS, _COLUMN_WIDTHS))
    body_rows = []
    for row in rows:
        cells = "".join(
            f"<td>{html_mod.escape(str(v))}</td>" for v in row_values(
                row, lang, datetime_format, display_timezone))
        body_rows.append(f"<tr>{cells}</tr>")
    title = html_mod.escape(company or "Raneen SMDR")
    from .brand import logo_png_data_uri
    try:
        if company_logo:
            import base64
            mime = ("image/png" if company_logo.startswith(b"\x89PNG")
                    else "image/jpeg")
            src = (f"data:{mime};base64,"
                   + base64.b64encode(company_logo).decode())
        else:
            src = logo_png_data_uri(360)
        logo_img = (f'<img src="{src}" width="220" '
                    'alt="Raneen SMDR">')
    except Exception:
        logo_img = ""
    unit = ("وحدة القياس: سجلات SMDR (أجزاء)، ليست مكالمات فريدة" if rtl
            else "Unit: SMDR records (legs), not unique calls")
    total = summary.get("total_records", len(rows)) if summary else len(rows)
    period_html = ""
    if period:
        label = "الفترة" if rtl else "Period"
        period_html = f"{label}: {html_mod.escape(period)} · "
    # Sizes in px: the document is laid out at 96 dpi (see
    # _render_report), so 13px ≈ 10pt on paper — readable, and the
    # table spans the full printable width at any device resolution.
    return f"""<!DOCTYPE html><html dir="{'rtl' if rtl else 'ltr'}"><head>
<meta charset="utf-8"><style>
body {{ font-family: 'Segoe UI', Tahoma, sans-serif; font-size: 13px; color:#142A40; }}
h1 {{ font-size: 22px; margin: 0 0 4px; }} .meta {{ color:#47617a; font-size:12px; }}
table.data {{ border-collapse: collapse; width: 100%; margin-top: 12px; }}
table.data th {{ background:#142A40; color:#ffffff; border:1px solid #142A40; padding:4px 3px; font-size:11px; }}
table.data td {{ border:1px solid #d7e0e8; padding:3px; font-size:11px; }}
</style></head><body>
<table width="100%" cellpadding="0" cellspacing="0"><tr>
<td width="32%">{logo_img}</td>
<td width="68%" align="{'left' if rtl else 'right'}"><h1>{title} — Raneen SMDR</h1>
<div class="meta">{period_html}{'الإجمالي' if rtl else 'Total'}: {total} ·
{datetime.now().strftime('%Y-%m-%d %H:%M')}</div>
<div class="meta">{unit}</div></td>
</tr></table>
<table class="data" width="100%" cellpadding="0" cellspacing="0"><thead><tr>{headers}</tr></thead>
<tbody>{''.join(body_rows)}</tbody></table>
</body></html>"""


_LAYOUT_DPI = 96.0  # document layout units; painter scales to device


def _a4_landscape_layout():
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout, QPageSize
    return QPageLayout(QPageSize(QPageSize.PageSizeId.A4),
                       QPageLayout.Orientation.Landscape,
                       QMarginsF(10, 10, 10, 10),
                       QPageLayout.Unit.Millimeter)


def _layout_document(html: str, layout):
    """Lay the report out at 96 dpi in the layout's printable area.

    Returns (document, page_width, page_height, footer_height) in
    layout units. Kept separate so tests can assert the table fills
    the printable width without a PDF renderer."""
    from PySide6.QtCore import QSizeF
    from PySide6.QtGui import QPageLayout, QTextDocument, QTextTable

    paint_pt = layout.paintRect(QPageLayout.Unit.Point)
    page_w = paint_pt.width() / 72.0 * _LAYOUT_DPI
    page_h = paint_pt.height() / 72.0 * _LAYOUT_DPI
    footer_h = 22.0
    doc = QTextDocument()
    doc.setDocumentMargin(0)
    doc.setHtml(html)
    doc.setPageSize(QSizeF(page_w, page_h - footer_h))
    # Repeat the column header row on every page.
    for block in doc.rootFrame().childFrames():
        if isinstance(block, QTextTable) and block.rows() > 1:
            fmt = block.format()
            fmt.setHeaderRowCount(1)
            block.setFormat(fmt)
    return doc, page_w, page_h, footer_h


def _render_report(device, html: str, lang: str = "ar") -> int:
    """Paint the report document onto a QPdfWriter or QPrinter.

    The document is laid out once at 96 dpi in the device's printable
    area and the painter scales it to the device resolution. Laying
    out directly at the device resolution was the tiny-content bug:
    QPdfWriter defaults to 1200 dpi, so the page size in pixels was
    ~12x the layout the fonts were sized for and everything shrank
    into a corner. Returns the page count.
    """
    from PySide6.QtCore import QRectF, QSizeF
    from PySide6.QtGui import (QColor, QFont, QPageLayout, QPainter,
                               QTextDocument)

    layout = device.pageLayout()
    doc, page_w, page_h, footer_h = _layout_document(html, layout)
    pages = max(1, doc.pageCount())
    margins_pt = layout.margins(QPageLayout.Unit.Point)
    margin_x = margins_pt.left() / 72.0 * _LAYOUT_DPI
    margin_y = margins_pt.top() / 72.0 * _LAYOUT_DPI
    scale = device.resolution() / _LAYOUT_DPI
    painter = QPainter(device)
    try:
        for page in range(pages):
            if page:
                device.newPage()
            painter.save()
            painter.scale(scale, scale)
            painter.translate(margin_x, margin_y)
            clip = QRectF(0, page * (page_h - footer_h),
                          page_w, page_h - footer_h)
            painter.translate(0, -page * (page_h - footer_h))
            doc.drawContents(painter, clip)
            painter.restore()
            painter.save()
            painter.scale(scale, scale)
            painter.setPen(QColor("#47617a"))
            font = QFont()
            font.setPixelSize(11)
            painter.setFont(font)
            label = (f"صفحة {page + 1} من {pages}" if lang == "ar"
                     else f"Page {page + 1} of {pages}")
            painter.drawText(
                QRectF(margin_x, margin_y + page_h - footer_h + 4,
                       page_w, footer_h),
                0x84,  # AlignHCenter | AlignTop
                label)
            painter.restore()
    finally:
        painter.end()
    return pages


def export_pdf(rows: list[dict], dest_path: str, company: str = "",
               lang: str = "ar", summary: dict | None = None,
               company_logo: bytes | None = None,
               datetime_format: str | None = None,
               display_timezone: str | None = None,
               period: str = "") -> int:
    """PDF via Qt for correct Arabic shaping. Requires a QApplication
    (offscreen is fine)."""
    from PySide6.QtGui import QPdfWriter

    tmp = dest_path + ".tmp"
    writer = QPdfWriter(tmp)
    writer.setResolution(300)
    writer.setPageLayout(_a4_landscape_layout())
    writer.setTitle("Raneen SMDR Report")
    _render_report(writer, build_report_html(
        rows, company, lang, summary, company_logo, datetime_format,
        display_timezone, period), lang)
    os.replace(tmp, dest_path)
    return len(rows)


def print_report(rows: list[dict], printer, company: str = "",
                 lang: str = "ar", summary: dict | None = None,
                 company_logo: bytes | None = None,
                 datetime_format: str | None = None,
                 display_timezone: str | None = None,
                 period: str = "") -> int:
    """Print through the exact same layout path as PDF export."""
    return _render_report(printer, build_report_html(
        rows, company, lang, summary, company_logo, datetime_format,
        display_timezone, period), lang)
