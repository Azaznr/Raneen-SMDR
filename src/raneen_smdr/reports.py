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


def row_values(row: dict, lang: str = "ar") -> list:
    exts = sorted({(row.get("party1_device") or ""), (row.get("party2_device") or "")})
    ext_text = ", ".join(e[1:] for e in exts if e[:1].upper() == "E" and e[1:].isdigit())
    values = []
    for key, _en, _ar in COLUMNS:
        if key == "extensions":
            values.append(ext_text or "—")
        elif key == "direction":
            values.append(DIRECTION_LABELS[lang].get(row.get(key), row.get(key) or "—"))
        elif key == "status":
            values.append(STATUS_LABELS[lang].get(row.get(key), row.get(key) or "—"))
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
                cancel=None) -> int:
    """Write-only XLSX, streamed. Returns row count. Atomic via temp file."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Call Records" if lang == "en" else "سجلات المكالمات")
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    title = (f"{company} — Raneen SMDR" if company else "Raneen SMDR")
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
        ws.append([_safe_cell(v) for v in row_values(row, lang)])
        count += 1
        if progress and count % 1000 == 0:
            progress(count)
    if summary:
        ws2 = wb.create_sheet("Summary" if lang == "en" else "الملخص")
        for key, value in summary.items():
            ws2.append([key, value])
    tmp = dest_path + ".tmp"
    wb.save(tmp)
    os.replace(tmp, dest_path)
    return count


def build_report_html(rows: list[dict], company: str = "", lang: str = "ar",
                      summary: dict | None = None) -> str:
    import html as html_mod
    rtl = lang == "ar"
    headers = "".join(f"<th>{html_mod.escape(ar if rtl else en)}</th>"
                      for _k, en, ar in COLUMNS)
    body_rows = []
    for row in rows:
        cells = "".join(
            f"<td>{html_mod.escape(str(v))}</td>" for v in row_values(row, lang))
        body_rows.append(f"<tr>{cells}</tr>")
    title = html_mod.escape(company or "Raneen SMDR")
    unit = ("وحدة القياس: سجلات SMDR (أجزاء)، ليست مكالمات فريدة" if rtl
            else "Unit: SMDR records (legs), not unique calls")
    total = summary.get("total_records", len(rows)) if summary else len(rows)
    return f"""<!DOCTYPE html><html dir="{'rtl' if rtl else 'ltr'}"><head>
<meta charset="utf-8"><style>
body {{ font-family: 'Segoe UI', Tahoma, sans-serif; font-size: 10pt; color:#16222d; }}
h1 {{ font-size: 16pt; margin: 0 0 4px; }} .meta {{ color:#5b6b7a; font-size:9pt; }}
table {{ border-collapse: collapse; width: 100%; margin-top: 12px; }}
th {{ background:#eef2f5; border:1px solid #dde5ec; padding:6px; font-size:9pt; }}
td {{ border:1px solid #dde5ec; padding:5px 6px; font-size:9pt; }}
</style></head><body>
<h1>{title} — Raneen SMDR</h1>
<div class="meta">{unit} · {'الإجمالي' if rtl else 'Total'}: {total} ·
{datetime.now().strftime('%Y-%m-%d %H:%M')}</div>
<table><thead><tr>{headers}</tr></thead>
<tbody>{''.join(body_rows)}</tbody></table>
</body></html>"""


def export_pdf(rows: list[dict], dest_path: str, company: str = "",
               lang: str = "ar", summary: dict | None = None) -> int:
    """PDF via Qt for correct Arabic shaping. Requires a QApplication
    (offscreen is fine)."""
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument

    tmp = dest_path + ".tmp"
    writer = QPdfWriter(tmp)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageLayout(QPageLayout(
        QPageSize(QPageSize.PageSizeId.A4),
        QPageLayout.Orientation.Landscape,
        QMarginsF(12, 12, 12, 12), QPageLayout.Unit.Millimeter))
    writer.setTitle("Raneen SMDR Report")
    doc = QTextDocument()
    doc.setHtml(build_report_html(rows, company, lang, summary))
    doc.setPageSize(writer.pageLayout().paintRectPixels(writer.resolution()).size())
    doc.print_(writer)
    os.replace(tmp, dest_path)
    return len(rows)
