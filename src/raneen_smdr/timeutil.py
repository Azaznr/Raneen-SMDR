"""Time helpers shared by persistence, auth, collector, and pipeline.

Kept dependency-free so transport/auth code never imports the database
module just to timestamp an event.
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone

# Windows registry TimeZoneKeyName -> IANA. Only the zones a local
# Avaya install plausibly uses; anything unmapped falls back to the
# tzinfo key / UTC offset match, then Asia/Riyadh (product default).
_WINDOWS_TZ = {
    "Arab Standard Time": "Asia/Riyadh",
    "Arabian Standard Time": "Asia/Dubai",
    "Arabic Standard Time": "Asia/Baghdad",
    "Middle East Standard Time": "Asia/Beirut",
    "Israel Standard Time": "Asia/Jerusalem",
    "Jordan Standard Time": "Asia/Amman",
    "Syria Standard Time": "Asia/Damascus",
    "Egypt Standard Time": "Africa/Cairo",
    "Turkey Standard Time": "Europe/Istanbul",
    "Iran Standard Time": "Asia/Tehran",
    "Afghanistan Standard Time": "Asia/Kabul",
    "Pakistan Standard Time": "Asia/Karachi",
    "India Standard Time": "Asia/Kolkata",
    "Bangladesh Standard Time": "Asia/Dhaka",
    "SE Asia Standard Time": "Asia/Bangkok",
    "Singapore Standard Time": "Asia/Singapore",
    "China Standard Time": "Asia/Shanghai",
    "Tokyo Standard Time": "Asia/Tokyo",
    "Korea Standard Time": "Asia/Seoul",
    "W. Europe Standard Time": "Europe/Berlin",
    "Romance Standard Time": "Europe/Paris",
    "GMT Standard Time": "Europe/London",
    "Greenwich Standard Time": "Atlantic/Reykjavik",
    "UTC": "UTC",
    "Eastern Standard Time": "America/New_York",
    "Central Standard Time": "America/Chicago",
    "Mountain Standard Time": "America/Denver",
    "Pacific Standard Time": "America/Los_Angeles",
    "AUS Eastern Standard Time": "Australia/Sydney",
    "New Zealand Standard Time": "Pacific/Auckland",
    "South Africa Standard Time": "Africa/Johannesburg",
    "Russian Standard Time": "Europe/Moscow",
    "Ekaterinburg Standard Time": "Asia/Yekaterinburg",
    "N. Central Asia Standard Time": "Asia/Novosibirsk",
    "North Asia Standard Time": "Asia/Krasnoyarsk",
    "Yakutsk Standard Time": "Asia/Yakutsk",
    "Vladivostok Standard Time": "Asia/Vladivostok",
}

# Curated head of the dropdown (product region first); the full IANA
# list follows so any PBX zone remains selectable without free text.
PREFERRED_TIMEZONES = [
    "Asia/Riyadh", "Asia/Dubai", "Asia/Qatar", "Asia/Kuwait",
    "Asia/Bahrain", "Asia/Muscat", "Asia/Baghdad", "Asia/Amman",
    "Asia/Beirut", "Asia/Damascus", "Asia/Jerusalem", "Africa/Cairo",
    "Europe/Istanbul", "Asia/Tehran", "Asia/Karachi", "Asia/Kolkata",
    "UTC", "Europe/London", "Europe/Paris", "Europe/Berlin",
    "America/New_York", "America/Chicago", "America/Denver",
    "America/Los_Angeles",
]


def utc_now() -> str:
    """Current UTC time as ISO-8601 with microseconds and a Z suffix."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def available_timezones() -> list[str]:
    """All selectable IANA zones: preferred first, then the rest A-Z."""
    try:
        from zoneinfo import available_timezones as _all
        rest = sorted(z for z in _all() if z not in PREFERRED_TIMEZONES)
    except Exception:
        rest = []
    return list(PREFERRED_TIMEZONES) + rest


def is_valid_timezone(name: str | None) -> bool:
    if not name or not isinstance(name, str):
        return False
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(name.strip())
        return True
    except Exception:
        return False


def system_timezone() -> str:
    """The OS time zone as an IANA name (never free-text guessing).

    Windows: registry TimeZoneKeyName mapped to IANA. Elsewhere the
    local tzinfo key (zoneinfo) when present. Falls back to
    Asia/Riyadh, the product default, only when detection fails.
    """
    if sys.platform == "win32":
        try:
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Control\TimeZoneInformation")
            name, _ = winreg.QueryValueEx(key, "TimeZoneKeyName")
            mapped = _WINDOWS_TZ.get(str(name).strip())
            if mapped and is_valid_timezone(mapped):
                return mapped
        except Exception:
            pass
    local = datetime.now().astimezone().tzinfo
    key = getattr(local, "key", None)
    if key and is_valid_timezone(key):
        return key
    return "Asia/Riyadh"


_QT_TO_STRFTIME = (("yyyy", "%Y"), ("MM", "%m"), ("dd", "%d"),
                   ("HH", "%H"), ("hh", "%I"), ("mm", "%M"),
                   ("ss", "%S"), ("AP", "%p"))


def format_datetime(value, fmt: str = "yyyy-MM-dd HH:mm:ss",
                    tz_name: str | None = None) -> str:
    """Format an ISO/UTC timestamp for display in tz_name using a
    Qt-style pattern (the settings choices). Unparseable values are
    returned unchanged — never invent a time."""
    if not value:
        return "—"
    text = str(value)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    if tz_name:
        try:
            from zoneinfo import ZoneInfo
            parsed = parsed.astimezone(ZoneInfo(tz_name))
        except Exception:
            pass
    pattern = fmt or "yyyy-MM-dd HH:mm:ss"
    for token, replacement in _QT_TO_STRFTIME:
        pattern = pattern.replace(token, replacement)
    return parsed.strftime(pattern)
