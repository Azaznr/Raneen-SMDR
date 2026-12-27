"""Pure Call Logs presentation state: pagination, service/PBX status
separation, and empty-state selection. Kept Qt-free so the rules
(owner models, 2026-12-26) are unit-testable without a display.

Windows service state and PBX connection state are different facts:
the service can be Running while the PBX is merely Listening (receive
mode, no record yet), Not Configured, or Connection Failed.
"""
from __future__ import annotations

from datetime import datetime, timezone


def pagination(total: int, page: int, page_size: int) -> dict:
    """Clamp page into range. Zero records is page 1 of 1 with both
    directions disabled (owner bug: 'page 17 of 1-0')."""
    total = max(0, int(total or 0))
    page_size = max(1, int(page_size or 50))
    pages = max(1, (total + page_size - 1) // page_size)
    page = min(max(1, int(page or 1)), pages)
    return {"total": total, "page": page, "pages": pages,
            "prev_enabled": total > 0 and page > 1,
            "next_enabled": total > 0 and page < pages}


# Collector state -> PBX connection badge key. 'reconnecting' and
# 'degraded' mean the PBX link is not established: Connection Failed,
# never dressed up as connected. A stopped collector under a running
# service likewise has no PBX connection.
_PBX = {
    "connected": "pbx_connected",
    "listening": "pbx_listening",
    "unconfigured": "pbx_not_configured",
    "reconnecting": "pbx_failed",
    "degraded": "pbx_failed",
    "stopped": "pbx_failed",
}


def pbx_badge_key(collector_state: str | None) -> str:
    return _PBX.get(str(collector_state or "unconfigured"),
                    "pbx_failed")


def service_badge_key(reachable: bool) -> str:
    return "service_running" if reachable else "service_stopped"


def empty_state(*, loading: bool = False, service_reachable: bool = True,
                collector_state: str | None = None,
                filtered_total: int = 0,
                db_total: int | None = None) -> str | None:
    """Which empty panel replaces the table, or None when rows show.

    Distinguishes: loading / service unreachable / connection not
    configured / database has no records at all / records exist but
    none match the current search."""
    if loading:
        return "loading"
    if not service_reachable:
        return "unreachable"
    if filtered_total > 0:
        return None
    if str(collector_state or "") == "unconfigured":
        return "not_configured"
    if db_total is not None and db_total > 0:
        return "no_match"
    return "no_records"


def format_duration(seconds) -> str:
    """HH:MM:SS with Western digits; unknown stays an em dash."""
    if seconds is None:
        return "—"
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def records_signature(status: dict | None) -> tuple:
    """Cheap change detector for auto-refresh polling: the stored
    record count plus the newest record time. Polling compares this
    instead of re-querying the page, so an unchanged log never
    flickers and a new record reloads exactly once."""
    status = status or {}
    db = status.get("db") or {}
    return (db.get("legs"), db.get("newest_record_utc"))


def _parse_utc(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def clock_drift_date(status: dict | None,
                     threshold_days: int = 2) -> str | None:
    """Record date (yyyy-MM-dd) when the PBX clock is far off.

    Compares the newest record's own timestamp with when it was
    actually received: a PBX still on 2006 delivers records today
    stamped 2006, which the current-month date filter then hides
    (owner trial). A quiet weekend is not drift — old records
    received old compare equal. Returns None when clocks agree
    within the threshold or data is missing."""
    status = status or {}
    db = status.get("db") or {}
    newest = _parse_utc(db.get("newest_record_utc"))
    if newest is None:
        return None
    received = _parse_utc(status.get("last_received_utc")
                           or db.get("last_received_utc")) \
        or datetime.now(timezone.utc)
    if abs((received - newest).days) > threshold_days:
        return newest.strftime("%Y-%m-%d")
    return None
