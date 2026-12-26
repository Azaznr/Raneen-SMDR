"""Local account authentication.

Argon2id via argon2-cffi when available (the shipped dependency);
PBKDF2-HMAC-SHA256 fallback only for environments without the wheel,
documented in ADR-012. Passwords are never stored in plain text.
Login lockout after 5 failures; session tokens are 256-bit random,
in-memory only, idle-expired.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta, timezone

from .timeutil import utc_now

try:
    from argon2 import PasswordHasher
    from argon2.exceptions import VerifyMismatchError
    _hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
    HAS_ARGON2 = True
except Exception:  # pragma: no cover - fallback path
    HAS_ARGON2 = False

COMMON_PASSWORDS = {"password", "123456789012", "qwerty123456", "admin123456",
                    "password1234", "letmein12345"}


def validate_password(password: str) -> str | None:
    if len(password) < 12:
        return "PASSWORD_TOO_SHORT"
    if len(password) > 128:
        return "PASSWORD_TOO_LONG"
    if password.lower() in COMMON_PASSWORDS:
        return "PASSWORD_TOO_COMMON"
    return None


def validate_username(username: str) -> str | None:
    name = (username or "").strip()
    if not (3 <= len(name) <= 64):
        return "INVALID_USERNAME"
    if any(ch.isspace() or ord(ch) < 32 for ch in name):
        return "INVALID_USERNAME"
    return None


def password_strength(password: str, username: str = "") -> dict:
    """Pure scoring for the UI meter; acceptance stays
    validate_password (length + not-common). Rules are reported so
    the UI can show a live checklist without inventing policy."""
    pw = password or ""
    rules = {
        "length": len(pw) >= 12,
        "mixed_case": any(c.islower() for c in pw)
        and any(c.isupper() for c in pw),
        "digit": any(c.isdigit() for c in pw),
        "symbol": any(not c.isalnum() and not c.isspace() for c in pw),
        "not_common": pw.lower() not in COMMON_PASSWORDS,
        "not_username": not username
        or pw.lower() != username.strip().lower(),
    }
    score = sum(rules.values()) + (1 if len(pw) >= 20 else 0)
    level = ("weak" if score <= 2 else "fair" if score <= 4
             else "good" if score == 5 else "strong")
    return {"score": score, "max": 7, "level": level, "rules": rules,
            "acceptable": validate_password(pw) is None
            and rules["not_username"]}


def hash_password(password: str) -> str:
    if HAS_ARGON2:
        return _hasher.hash(password)
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)
    return f"pbkdf2$600000${salt.hex()}${digest.hex()}"


def verify_password(stored: str, password: str) -> bool:
    if stored.startswith("$argon2"):
        if not HAS_ARGON2:
            return False
        try:
            return _hasher.verify(stored, password)
        except Exception:
            return False
    if stored.startswith("pbkdf2$"):
        try:
            _, iterations, salt_hex, digest_hex = stored.split("$")
            digest = hashlib.pbkdf2_hmac("sha256", password.encode(),
                                         bytes.fromhex(salt_hex),
                                         int(iterations))
            return hmac.compare_digest(digest.hex(), digest_hex)
        except (ValueError, TypeError):
            return False
    return False


class AuthService:
    def __init__(self, db, idle_minutes: int = 15):
        self.db = db
        self.idle_seconds = max(5, min(idle_minutes, 60)) * 60
        self._sessions: dict[str, dict] = {}

    def account_exists(self) -> bool:
        return self.db.conn.execute(
            "SELECT 1 FROM app_account WHERE id=1").fetchone() is not None

    def create_account(self, username: str, password: str) -> str | None:
        if not (username or "").strip():
            return "INVALID_CREDENTIALS"
        error = validate_password(password)
        if error:
            return error
        if self.account_exists():
            return "ACCOUNT_EXISTS"
        with self.db._lock, self.db.conn:
            self.db.conn.execute(
                "INSERT INTO app_account(id,username,password_hash,changed_utc) "
                "VALUES (1,?,?,?)", (username.strip(), hash_password(password),
                                     utc_now()))
        self.db.log_event("info", "ACCOUNT_CREATED")
        return None

    def delete_account(self):
        """Rollback helper for a failed first-time setup only."""
        with self.db._lock, self.db.conn:
            self.db.conn.execute("DELETE FROM app_account WHERE id=1")
        self._sessions.clear()

    def login(self, username: str, password: str) -> tuple[str | None, str | None]:
        row = self.db.conn.execute(
            "SELECT username,password_hash,failed_count,locked_until_utc "
            "FROM app_account WHERE id=1").fetchone()
        if not row:
            return None, "NOT_CONFIGURED"
        now = datetime.now(timezone.utc)
        if row[3]:
            locked = datetime.fromisoformat(row[3].replace("Z", "+00:00"))
            if now < locked:
                return None, "ACCOUNT_LOCKED"
        ok = (username.strip() == row[0]
              and verify_password(row[1], password))
        if not ok:
            failed = row[2] + 1
            locked_until = None
            if failed >= 5:
                locked_until = (now + timedelta(minutes=5)).strftime(
                    "%Y-%m-%dT%H:%M:%S.%fZ")
                failed = 0
            with self.db._lock, self.db.conn:
                self.db.conn.execute(
                    "UPDATE app_account SET failed_count=?,locked_until_utc=? "
                    "WHERE id=1", (failed, locked_until))
            self.db.log_event("warning", "LOGIN_FAILED")
            time.sleep(min(0.5 * (row[2] + 1), 3.0))  # progressive delay
            return None, "INVALID_CREDENTIALS"
        with self.db._lock, self.db.conn:
            self.db.conn.execute(
                "UPDATE app_account SET failed_count=0,locked_until_utc=NULL "
                "WHERE id=1")
        token = secrets.token_hex(32)
        self._sessions[token] = {"username": row[0], "last": time.monotonic()}
        self.db.log_event("info", "LOGIN_OK")
        return token, None

    def validate_session(self, token: str | None) -> bool:
        if not token or token not in self._sessions:
            return False
        session = self._sessions[token]
        if time.monotonic() - session["last"] > self.idle_seconds:
            del self._sessions[token]
            return False
        session["last"] = time.monotonic()
        return True

    def logout(self, token: str | None):
        self._sessions.pop(token, None)

    def change_password(self, token: str, current: str, new: str) -> str | None:
        if not self.validate_session(token):
            return "AUTH_REQUIRED"
        error = validate_password(new)
        if error:
            return error
        row = self.db.conn.execute(
            "SELECT username,password_hash FROM app_account WHERE id=1"
        ).fetchone()
        if new.lower() == (row[0] or "").lower():
            return "PASSWORD_IS_USERNAME"
        if not verify_password(row[1], current):
            return "INVALID_CREDENTIALS"
        if new == current:
            return "PASSWORD_UNCHANGED"
        with self.db._lock, self.db.conn:
            self.db.conn.execute(
                "UPDATE app_account SET password_hash=?,changed_utc=? WHERE id=1",
                (hash_password(new), utc_now()))
        self._sessions = {token: self._sessions[token]}  # revoke others
        self.db.log_event("info", "PASSWORD_CHANGED")
        return None

    def username(self) -> str | None:
        row = self.db.conn.execute(
            "SELECT username FROM app_account WHERE id=1").fetchone()
        return row[0] if row else None

    def change_username(self, token: str, current_password: str,
                        new_username: str) -> str | None:
        """Username change is its own operation (owner spec), gated
        by the current password; sessions keep working under the
        new name, other sessions are revoked like a password change."""
        if not self.validate_session(token):
            return "AUTH_REQUIRED"
        error = validate_username(new_username)
        if error:
            return error
        row = self.db.conn.execute(
            "SELECT username,password_hash FROM app_account WHERE id=1"
        ).fetchone()
        if not row or not verify_password(row[1], current_password):
            return "INVALID_CREDENTIALS"
        name = new_username.strip()
        if name == row[0]:
            return "USERNAME_UNCHANGED"
        with self.db._lock, self.db.conn:
            self.db.conn.execute(
                "UPDATE app_account SET username=?,changed_utc=? WHERE id=1",
                (name, utc_now()))
        self._sessions = {token: {**self._sessions[token],
                                  "username": name}}
        self.db.log_event("info", "USERNAME_CHANGED")
        return None

    def reset_account(self, username: str, new_password: str) -> str | None:
        """Local recovery: invoked only by the OS-admin tool, never via IPC
        without elevation. Preserves all call data."""
        error = validate_password(new_password)
        if error:
            return error
        with self.db._lock, self.db.conn:
            self.db.conn.execute(
                "INSERT INTO app_account(id,username,password_hash,changed_utc) "
                "VALUES (1,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                "username=excluded.username,password_hash=excluded.password_hash,"
                "changed_utc=excluded.changed_utc,failed_count=0,"
                "locked_until_utc=NULL",
                (username.strip(), hash_password(new_password), utc_now()))
        self._sessions.clear()
        self.db.log_event("warning", "ACCOUNT_RESET_BY_OS_ADMIN")
        return None
