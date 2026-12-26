"""Official support channels (owner-supplied, 2026-12-26).

Single source of truth for the Contact Us support center. Links are
only opened when the user clicks; nothing is sent automatically and
no telemetry exists. Mailto bodies carry the app version only — never
call records, numbers, or diagnostics (the user attaches those
explicitly if they choose).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from urllib.parse import quote

SUPPORT_EMAIL = "aziz@oprasolutions.com"
WHATSAPP_NUMBER = "+966507746779"
WHATSAPP_URL = "https://wa.me/966507746779"
GITHUB_URL = "https://github.com/Azaznr/Raneen-SMDR"
WEBSITE_URL = "https://new.oprasolutions.com"
WEBSITE_LABEL = "new.oprasolutions.com"

# (key, display value, url to open, value copied to clipboard)
CHANNELS = (
    ("email", SUPPORT_EMAIL, f"mailto:{SUPPORT_EMAIL}", SUPPORT_EMAIL),
    ("whatsapp", WHATSAPP_NUMBER, WHATSAPP_URL, WHATSAPP_NUMBER),
    ("github", "Azaznr/Raneen-SMDR", GITHUB_URL, GITHUB_URL),
    ("website", WEBSITE_LABEL, WEBSITE_URL, WEBSITE_URL),
)


def mailto_url(subject: str, version: str, body_hint: str = "") -> str:
    """Support mailto with a prefilled subject and version line only."""
    body = f"Raneen SMDR {version}\n\n{body_hint}".strip()
    return (f"mailto:{SUPPORT_EMAIL}"
            f"?subject={quote(subject)}&body={quote(body)}")


def guide_candidates(lang: str = "ar") -> list[Path]:
    """Where the bundled user guide may live: PyInstaller bundle,
    installed {app}/docs next to the UI exe, or the repo checkout."""
    name = "avaya-setup-ar.md" if lang == "ar" else "avaya-setup-en.md"
    roots = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(Path(meipass))
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        roots += [exe_dir, exe_dir.parent]
    roots.append(Path(__file__).resolve().parents[2])  # repo root
    candidates = []
    for root in roots:
        candidates += [root / "docs" / name, root / name,
                       root / "AVAYA_LIVE_UAT.md",
                       root / "licenses" / "AVAYA_LIVE_UAT.md"]
    return candidates


def find_guide(lang: str = "ar") -> Path | None:
    for candidate in guide_candidates(lang):
        if candidate.is_file():
            return candidate
    return None


def _resource_candidates(filename: str) -> list[Path]:
    roots = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(Path(meipass))
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        roots += [exe_dir, exe_dir.parent]
    roots.append(Path(__file__).resolve().parents[2])  # repo root
    candidates = []
    for root in roots:
        candidates += [root / filename, root / "licenses" / filename,
                       root / "docs" / filename]
    return candidates


def find_resource(filename: str) -> Path | None:
    for candidate in _resource_candidates(filename):
        if candidate.is_file():
            return candidate
    return None


def load_license_entries() -> list[tuple[str, str]]:
    """(title, full text) for in-app reading/copying, offline.

    Own LICENSE.txt first, then generated THIRD_PARTY_NOTICES.txt,
    then per-component texts from the bundled generated JSON.
    """
    import json
    entries: list[tuple[str, str]] = []
    for filename, title in (("LICENSE.txt", "Raneen SMDR — LICENSE"),
                            ("THIRD_PARTY_NOTICES.txt",
                             "Third-Party Notices")):
        path = find_resource(filename)
        if path is not None:
            entries.append((title, path.read_text(
                encoding="utf-8", errors="replace")))
    asset = Path(__file__).resolve().parent / "assets" / \
        "third_party_licenses.json"
    if asset.is_file():
        try:
            for item in json.loads(asset.read_text(encoding="utf-8")):
                entries.append((
                    f"{item['name']} {item['version']} — "
                    f"{item['license']}",
                    item.get("text") or ""))
        except Exception:
            pass
    return entries
