# Third-Party Notices

Runtime dependencies (pinned in `requirements.lock`, installed on the
Windows build runner; pywin32/tzdata are Windows-only):

| Component | Version | License |
|---|---|---|
| PySide6-Essentials (Qt for Python) | 6.12.1 | LGPL-3.0 (Qt) — dynamic linking via separate DLLs in the onedir bundle; review obligations before public distribution |
| shiboken6 | 6.12.1 | LGPL-3.0 |
| argon2-cffi | 25.1.0 | MIT |
| argon2-cffi-bindings | 26.2.0 | MIT (bundles Argon2 reference code, CC0/Apache-2.0) |
| cffi | 2.1.1 | MIT |
| pycparser | 3.12 | BSD-3-Clause |
| openpyxl | 3.1.5 | MIT |
| et-xmlfile | 2.0.0 | MIT |
| pywin32 | runner-resolved | PSF-style |
| tzdata | runner-resolved | Apache-2.0 (IANA data, public domain) |
| Python | 3.12 | PSF |

Build-only: PyInstaller 6.11.1 (GPL with bootloader exception),
Inno Setup 6 (freeware, installer only), pytest 9.2.0 (MIT, tests only).

Astryx design-language inspiration — Meta, MIT. No Astryx code or
React components are included in this product.
