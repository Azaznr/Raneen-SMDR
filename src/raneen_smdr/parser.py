"""Avaya IP Office SMDR parser.

Field map follows the IP Office Manager SMDR documentation (1-based
positions documented in the engineering reference, section 7.1). The
parser is deliberately conservative:

- one output row per accepted SMDR record/leg (never a "unique call");
- Call ID is never treated as unique;
- connected time does not prove a human answered;
- missing optional fields become None, never invented zeros;
- unknown categorical values become "unknown" plus a quality flag;
- extra/future fields are preserved in ``extra``.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

PARSER_VERSION = "1.0"
PROFILE = "ipoffice-12x"

# 1-based documented positions -> contract names.
FIELD_NAMES = [
    "call_start", "connected_time", "ring_time", "caller", "direction",
    "called_number", "dialed_number", "account_code", "is_internal",
    "call_id", "continuation", "party1_device", "party1_name",
    "party2_device", "party2_name", "hold_time", "park_time",
    "auth_valid", "auth_code", "user_charged", "call_charge", "currency",
    "amount_last_change", "call_units", "units_last_change",
    "cost_per_unit", "mark_up", "external_targeting_cause",
    "external_targeter_id", "external_targeted_number", "server_id",
    "unique_id_1", "unique_id_2", "unique_id_3", "record_time",
    "consent", "number_verification",
]

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_DT_FORMATS = (
    "%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M",
    "%d/%m/%Y %H:%M:%S", "%m/%d/%Y %H:%M:%S", "%Y-%m-%dT%H:%M:%S",
    "%d/%m/%y %H:%M:%S", "%m/%d/%y %H:%M:%S",
)


@dataclass
class ParsedLeg:
    start_original: str
    start_utc: str | None
    record_time_original: str | None
    record_utc: str | None
    time_quality: str  # verified | ambiguous | unresolved
    connected_s: int | None
    ring_s: int | None
    hold_s: int | None
    park_s: int | None
    caller: str | None
    called: str | None
    dialed: str | None
    direction_raw: str | None
    is_internal: int | None
    direction: str  # incoming | outgoing | internal | unknown
    status: str  # connected | not_connected | unknown
    pbx_call_id: str
    continuation: int | None
    party1_device: str | None
    party1_name: str | None
    party2_device: str | None
    party2_name: str | None
    extensions: list[str] = field(default_factory=list)
    numbers: list[tuple[str, str, str, int]] = field(default_factory=list)
    extra: dict = field(default_factory=dict)
    quality_flags: list[str] = field(default_factory=list)


@dataclass
class ParseResult:
    leg: ParsedLeg | None
    error_code: str | None = None
    field_count: int = 0

    @property
    def ok(self) -> bool:
        return self.leg is not None


def normalize_number(value: str | None) -> str:
    """Search normalization: Arabic-Indic digits -> ASCII, strip display
    separators, keep leading + and zeros. Never rewrites 05 -> +966."""
    if not value:
        return ""
    v = value.strip().translate(_ARABIC_DIGITS)
    if "@" in v:  # SIP URI: keep user part for search, original preserved
        v = v.split("@", 1)[0]
        v = re.sub(r"^sip:", "", v, flags=re.I)
    v = re.sub(r"[\s\-().]", "", v)
    return v


def _parse_dt(value: str) -> datetime | None:
    value = (value or "").strip()
    for fmt in _DT_FORMATS:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def _to_utc(local: datetime, tz_name: str) -> tuple[str | None, str]:
    """Convert PBX-local naive time to UTC ISO. DST-ambiguous/nonexistent
    local times are flagged, not silently guessed."""
    try:
        tz = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        return None, "unresolved"
    # Detect ambiguity: both folds map to different offsets and round-trip.
    candidates = []
    for fold in (0, 1):
        aware = local.replace(tzinfo=tz, fold=fold)
        utc = aware.astimezone(timezone.utc)
        back = utc.astimezone(tz).replace(tzinfo=None)
        if back == local:
            candidates.append(utc)
    if not candidates:
        return None, "ambiguous"  # nonexistent local time (DST gap)
    quality = "ambiguous" if len({c.isoformat() for c in candidates}) > 1 else "verified"
    return candidates[0].strftime("%Y-%m-%dT%H:%M:%S.000000Z"), quality


def _duration(value: str, flags: list[str], name: str) -> int | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        if ":" in value:
            parts = [int(p or 0) for p in value.split(":")]
            if any(p < 0 for p in parts):
                raise ValueError
            while len(parts) < 3:
                parts.insert(0, 0)
            return parts[-3] * 3600 + parts[-2] * 60 + parts[-1]
        seconds = int(float(value))
        if seconds < 0:
            raise ValueError
        return seconds
    except ValueError:
        flags.append(f"bad_duration:{name}")
        return None


def _device_extension(device: str | None) -> str:
    """E-prefixed party device is a candidate internal party/extension.
    Other prefixes (T trunk, V voicemail...) are not extensions."""
    device = (device or "").strip()
    if device[:1].upper() == "E":
        digits = "".join(ch for ch in device if ch.isdigit())
        return digits
    return ""


def parse_record(payload: bytes, pbx_timezone: str = "Asia/Riyadh") -> ParseResult:
    """Parse one framed SMDR record (bytes without line terminator)."""
    try:
        text = payload.decode("utf-8-sig")
    except UnicodeDecodeError:
        return ParseResult(None, "BAD_ENCODING")
    text = text.strip("\r\n")
    if not text.strip():
        return ParseResult(None, "EMPTY_FRAME")
    try:
        row = next(csv.reader(io.StringIO(text)))
    except Exception:
        return ParseResult(None, "CSV_PARSE_ERROR")
    field_count = len(row)
    if field_count < 10:
        return ParseResult(None, "TOO_FEW_FIELDS", field_count)

    data = {name: (row[i].strip() if i < field_count else "")
            for i, name in enumerate(FIELD_NAMES)}
    flags: list[str] = []
    extra = {name: data[name] for name in FIELD_NAMES[7:8] + FIELD_NAMES[17:]
             if data.get(name)}
    if field_count > len(FIELD_NAMES):
        extra["_extra_fields"] = row[len(FIELD_NAMES):]
        flags.append("extra_fields")

    start_local = _parse_dt(data["call_start"])
    if start_local is None:
        return ParseResult(None, "BAD_START_TIME", field_count)
    start_utc, time_quality = _to_utc(start_local, pbx_timezone)
    if time_quality != "verified":
        flags.append(f"time_{time_quality}")

    record_original = data["record_time"] or None
    record_utc = None
    if record_original:
        rec_local = _parse_dt(record_original)
        if rec_local:
            record_utc, _ = _to_utc(rec_local, pbx_timezone)
        else:
            flags.append("bad_record_time")

    connected = _duration(data["connected_time"], flags, "connected")
    ring = _duration(data["ring_time"], flags, "ring")
    hold = _duration(data["hold_time"], flags, "hold")
    park = _duration(data["park_time"], flags, "park")

    direction_raw = data["direction"].upper() or None
    internal_raw = data["is_internal"].strip().lower()
    if internal_raw in ("1", "y", "yes", "true"):
        is_internal: int | None = 1
    elif internal_raw in ("0", "n", "no", "false"):
        is_internal = 0
    else:
        is_internal = None
        if internal_raw:
            flags.append("bad_is_internal")

    if is_internal == 1:
        direction = "internal"
    elif is_internal == 0 and direction_raw == "I":
        direction = "incoming"
    elif is_internal == 0 and direction_raw == "O":
        direction = "outgoing"
    else:
        direction = "unknown"
        flags.append("direction_unknown")

    if connected is None:
        status = "unknown"
    elif connected > 0:
        status = "connected"
    else:
        status = "not_connected"

    cont_raw = data["continuation"].strip()
    continuation = int(cont_raw) if cont_raw in ("0", "1") else None
    if cont_raw and continuation is None:
        flags.append("bad_continuation")

    ext1 = _device_extension(data["party1_device"])
    ext2 = _device_extension(data["party2_device"])
    extensions = sorted({e for e in (ext1, ext2) if e})

    numbers: list[tuple[str, str, str, int]] = []

    def add_number(role: str, original: str | None, is_ext: int = 0):
        if original:
            numbers.append((role, original, normalize_number(original), is_ext))

    add_number("caller", data["caller"] or None)
    add_number("called", data["called_number"] or None)
    add_number("dialed", data["dialed_number"] or None)
    if ext1:
        numbers.append(("party1_ext", ext1, ext1, 1))
    if ext2:
        numbers.append(("party2_ext", ext2, ext2, 1))
    add_number("external_target", data["external_targeted_number"] or None)

    leg = ParsedLeg(
        start_original=data["call_start"], start_utc=start_utc,
        record_time_original=record_original, record_utc=record_utc,
        time_quality=time_quality, connected_s=connected, ring_s=ring,
        hold_s=hold, park_s=park,
        caller=data["caller"] or None, called=data["called_number"] or None,
        dialed=data["dialed_number"] or None, direction_raw=direction_raw,
        is_internal=is_internal, direction=direction, status=status,
        pbx_call_id=data["call_id"], continuation=continuation,
        party1_device=data["party1_device"] or None,
        party1_name=data["party1_name"] or None,
        party2_device=data["party2_device"] or None,
        party2_name=data["party2_name"] or None,
        extensions=extensions, numbers=numbers, extra=extra,
        quality_flags=flags,
    )
    return ParseResult(leg, None, field_count)
