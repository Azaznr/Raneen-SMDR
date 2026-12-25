"""Direct tests for modules the desloppify baseline flagged as having
no direct coverage (auth, i18n, theme, timeutil) plus regression tests
for the contract bugs the subjective review found (collector default
callback arity, oversized newline frame, IPC message shape)."""
import json
import struct

import pytest

from raneen_smdr.auth import hash_password, validate_password, verify_password
from raneen_smdr.collector import Collector, Framer
from raneen_smdr.ipc import encode_message, read_message
from raneen_smdr.timeutil import utc_now
from raneen_smdr.ui.i18n import STRINGS, Translator
from raneen_smdr.ui.theme import TOKENS, stylesheet


def test_utc_now_format():
    stamp = utc_now()
    assert stamp.endswith("Z") and "T" in stamp and len(stamp) == 27


def test_password_hash_roundtrip_and_policy():
    stored = hash_password("correct horse battery")
    assert stored != "correct horse battery"
    assert verify_password(stored, "correct horse battery")
    assert not verify_password(stored, "wrong password here")
    assert validate_password("short") is not None
    assert validate_password("long-enough-password") is None


def test_i18n_key_parity_and_fallback():
    assert set(STRINGS["ar"]) == set(STRINGS["en"])
    assert Translator("ar").rtl is True
    assert Translator("en").rtl is False
    assert Translator("xx").lang == "ar"  # unknown falls back to Arabic
    assert Translator("en").t("no_such_key") == "no_such_key"


def test_theme_tokens_parity_and_stylesheet():
    assert set(TOKENS["light"]) == set(TOKENS["dark"])
    for mode in ("light", "dark", "unknown-mode"):
        css = stylesheet(mode)
        assert "QWidget" in css and "#" in css


def test_collector_default_callback_accepts_three_args():
    # Regression: default on_frame took 2 args, _deliver passes 3.
    collector = Collector("receive", "192.0.2.1", 0)
    collector._deliver(b"frame", "192.0.2.1")
    collector._deliver(b"frame", "192.0.2.1", force_quarantine=True)
    assert collector.stats.accepted == 2
    assert collector.stats.last_received_utc is not None


def test_collector_rejects_unknown_mode():
    with pytest.raises(ValueError):
        Collector("carrier-pigeon", "", 0)


def test_framer_oversized_newline_frame_quarantined():
    framer = Framer(max_frame=8)
    frames = framer.feed(b"123456789012345\nok\n")
    assert frames == []
    assert framer.oversized is True
    assert len(framer.leftover()) == 8  # bounded quarantine sample


def test_framer_normal_frames_unchanged():
    framer = Framer(max_frame=64)
    assert framer.feed(b"a\r\nb\npartial") == [b"a", b"b"]
    assert framer.leftover() == b"partial"
    assert framer.oversized is False


def _reader(payload: bytes):
    stream = iter([payload[:4], payload[4:]])
    return lambda _n: next(stream)


def test_ipc_read_message_rejects_non_object():
    body = json.dumps(["not", "a", "dict"]).encode()
    payload = struct.pack("<I", len(body)) + body
    with pytest.raises(ValueError):
        read_message(_reader(payload))


def test_ipc_read_message_rejects_non_object_params():
    payload = encode_message({"op": "x", "params": [1, 2]})
    with pytest.raises(ValueError):
        read_message(_reader(payload))


def test_ipc_read_message_accepts_object():
    payload = encode_message({"op": "health.get", "params": {}})
    assert read_message(_reader(payload))["op"] == "health.get"
