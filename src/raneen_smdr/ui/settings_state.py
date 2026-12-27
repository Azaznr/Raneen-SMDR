"""Pure helpers for the Settings page (unit-testable, no Qt)."""
from __future__ import annotations

import ipaddress

RETENTION_CHOICES = (0, 30, 90, 180, 365)
DATETIME_FORMATS = ("yyyy-MM-dd HH:mm:ss", "yyyy-MM-dd hh:mm AP",
                    "dd/MM/yyyy HH:mm", "dd/MM/yyyy hh:mm AP",
                    "MM/dd/yyyy hh:mm AP")
PAGE_SIZES = (25, 50, 100)
REFRESH_SECONDS = (5, 10, 30, 60, 300)
BACKUP_SCHEDULES = ("off", "daily", "weekly")


def format_bytes(size) -> str:
    """Human size in B/KB/MB/GB, Western digits (owner spec)."""
    try:
        value = float(size or 0)
    except (TypeError, ValueError):
        value = 0.0
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            text = f"{value:,.0f}" if unit == "B" else f"{value:,.2f}"
            return f"{text} {unit}"
        value /= 1024
    return f"{value:,.2f} GB"


def valid_ip(text: str, *, allow_unspecified: bool = False) -> bool:
    try:
        addr = ipaddress.ip_address((text or "").strip())
    except ValueError:
        return False
    return allow_unspecified or not addr.is_unspecified
