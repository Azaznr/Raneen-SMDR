"""About-tab structure and third-party license data.

Qt-free so tests can verify the license list mirrors
THIRD_PARTY_NOTICES.md in any environment. Section/flow copy lives
in ui/i18n.py under about_* keys (Arabic + English).
"""
from __future__ import annotations

# (section key, icon) in display order — owner model 2026-12-26
SECTIONS = (
    ("overview", "ⓘ"), ("how", "⇄"), ("setup", "⚙"),
    ("usage", "▤"), ("security", "⛨"), ("licenses", "</>"),
)

# How-it-works flow: Avaya SMDR TCP -> collector service ->
# durable spool/parser -> SQLite -> UI/reports
FLOW_STEPS = ("pbx", "service", "spool", "db", "ui")

# (component, version, license) — mirrors THIRD_PARTY_NOTICES.md
LICENSES = (
    ("PySide6-Essentials (Qt for Python)", "6.12.1", "LGPL-3.0"),
    ("shiboken6", "6.12.1", "LGPL-3.0"),
    ("argon2-cffi", "25.1.0", "MIT"),
    ("argon2-cffi-bindings", "26.2.0", "MIT (Argon2: CC0/Apache-2.0)"),
    ("cffi", "2.1.1", "MIT"),
    ("pycparser", "3.12", "BSD-3-Clause"),
    ("openpyxl", "3.1.5", "MIT"),
    ("et-xmlfile", "2.0.0", "MIT"),
    ("pywin32", "Windows", "PSF-style"),
    ("tzdata (IANA)", "Windows", "Apache-2.0"),
    ("Python", "3.12", "PSF"),
    ("Astryx design-language inspiration (Meta)", "—", "MIT"),
)
