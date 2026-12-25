"""Time helpers shared by persistence, auth, collector, and pipeline.

Kept dependency-free so transport/auth code never imports the database
module just to timestamp an event.
"""
from __future__ import annotations

from datetime import datetime, timezone


def utc_now() -> str:
    """Current UTC time as ISO-8601 with microseconds and a Z suffix."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
