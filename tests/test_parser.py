"""Golden parser fixtures (synthetic, anonymized)."""
from datetime import datetime

from raneen_smdr.parser import normalize_number, parse_record
from raneen_smdr.simulator import make_record

BASE = datetime(2026, 12, 25, 9, 30, 0)


def test_incoming_connected():
    result = parse_record(make_record(BASE).rstrip(b"\r\n"))
    assert result.ok
    leg = result.leg
    assert leg.direction == "incoming"
    assert leg.status == "connected"
    assert leg.connected_s == 90 and leg.ring_s == 5
    assert leg.caller == "0555000111"
    assert leg.extensions == ["201"]
    assert leg.time_quality == "verified"
    assert leg.start_utc == "2026-12-25T06:30:00.000000Z"  # Riyadh UTC+3


def test_outgoing_and_internal():
    out = parse_record(make_record(
        BASE, direction="O", party1="E201", party2="T9001").rstrip(b"\r\n"))
    assert out.leg.direction == "outgoing"
    internal = parse_record(make_record(
        BASE, direction="O", is_internal=1, party1="E201",
        party2="E202").rstrip(b"\r\n"))
    assert internal.leg.direction == "internal"
    assert internal.leg.extensions == ["201", "202"]


def test_unconnected_and_unknown():
    un = parse_record(make_record(BASE, connected="00:00:00").rstrip(b"\r\n"))
    assert un.leg.status == "not_connected"
    unk = parse_record(make_record(BASE, connected="").rstrip(b"\r\n"))
    assert unk.leg.status == "unknown" and unk.leg.connected_s is None
    bad_dir = parse_record(make_record(
        BASE, direction="X", is_internal="").rstrip(b"\r\n"))
    assert bad_dir.leg.direction == "unknown"
    assert "direction_unknown" in bad_dir.leg.quality_flags


def test_quarantine_cases():
    assert parse_record(b"").error_code == "EMPTY_FRAME"
    assert parse_record(b"a,b,c").error_code == "TOO_FEW_FIELDS"
    bad_time = make_record(BASE).replace(b"2026/12/25", b"not-a-date")
    assert parse_record(bad_time.rstrip(b"\r\n")).error_code == "BAD_START_TIME"
    assert parse_record(b"\xff\xfe\x00bad").error_code == "BAD_ENCODING"


def test_arabic_name_and_extra_fields():
    record = make_record(BASE, party2_name="أحمد المهندس")
    result = parse_record(record.rstrip(b"\r\n") + b",future1,future2")
    assert result.ok
    assert result.leg.party2_name == "أحمد المهندس"
    assert result.leg.extra["_extra_fields"] == ["future1", "future2"]


def test_number_normalization():
    assert normalize_number("٠٥٥٥ ٠٠٠-١١١") == "0555000111"
    assert normalize_number("+966 55 000 1111") == "+966550001111"
    assert normalize_number("sip:201@pbx.local") == "201"
    assert normalize_number("0555000111") == "0555000111"  # no +966 rewrite


def test_hold_park_and_continuation():
    result = parse_record(make_record(
        BASE, hold="12", park="3", continuation=1).rstrip(b"\r\n"))
    assert result.leg.hold_s == 12 and result.leg.park_s == 3
    assert result.leg.continuation == 1
