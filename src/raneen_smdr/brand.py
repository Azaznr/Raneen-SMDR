"""Raneen SMDR brand identity (owner logo, 2026-12-25).

Concept: letter R (Raneen) + connection waves (PBX/telephony) +
bar columns (call analytics/reports). Colours: Midnight Navy
#142A40 (trust/professionalism) and Teal #00A89C (technology/data
analysis). Source artwork shipped as text SVG assets so it survives
the GitHub push path; PNG/ICO are generated from the SVG by
scripts/make_icon.py (pure Python, no Pillow dependency) and the
CI workflow regenerates them before packaging, so the binary icon
never has to be committed.
"""
from __future__ import annotations

import re
import struct
import zlib
from pathlib import Path

NAVY = "#142A40"
TEAL = "#00A89C"
TEAL_INK = "#00776E"      # teal darkened to AA for text on white
TEAL_BRIGHT = "#2EC4B6"   # teal lifted to AA on navy (dark surfaces)

ASSETS = Path(__file__).parent / "assets"
LOGO_SVG = ASSETS / "logo.svg"            # navy/teal, light surfaces
LOGO_DARK_SVG = ASSETS / "logo-dark.svg"  # white/teal, navy/dark surfaces
SYMBOL_SVG = ASSETS / "symbol.svg"
ICON_SVG = ASSETS / "icon.svg"            # navy rounded square + symbol


# -- pure-Python SVG rasterizer (paths are M/L/C/Z only) -------------------
_TOKEN = re.compile(r"[MLCZmlcz]|-?\d+(?:\.\d+)?")


def _flatten(d: str):
    """Flatten one path's subpaths to polygons (cubic sampled)."""
    tokens = _TOKEN.findall(d)
    polys, poly, i, cmd, cur, start = [], [], 0, None, (0.0, 0.0), (0.0, 0.0)

    def num():
        nonlocal i
        value = float(tokens[i])
        i += 1
        return value

    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
            if cmd in "Zz":
                if poly:
                    polys.append(poly)
                    poly = []
                cur = start
                continue
        if cmd in "Mm":
            cur = (num(), num())
            start = cur
            if poly:
                polys.append(poly)
            poly = [cur]
            cmd = "L"
        elif cmd in "Ll":
            cur = (num(), num())
            poly.append(cur)
        elif cmd in "Cc":
            p1, p2, p3 = (num(), num()), (num(), num()), (num(), num())
            steps = 24
            for s in range(1, steps + 1):
                t = s / steps
                u = 1 - t
                poly.append((
                    u ** 3 * cur[0] + 3 * u * u * t * p1[0]
                    + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                    u ** 3 * cur[1] + 3 * u * u * t * p1[1]
                    + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))
            cur = p3
        else:  # pragma: no cover - artwork uses M/L/C/Z only
            i += 1
    if poly:
        polys.append(poly)
    return polys


def _parse_svg(svg_text: str):
    viewbox = [float(v) for v in re.search(
        r'viewBox="([\d.\s-]+)"', svg_text).group(1).split()]
    shapes = []  # (fill_rgb, polygons) in viewBox coordinates
    # Rounded-rect background (icon) first, then transformed paths.
    rect = re.search(r'<rect[^>]*rx="([\d.]+)"[^>]*fill="(#[0-9A-Fa-f]{6})"',
                     svg_text)
    if rect:
        shapes.append(("rounded", rect.group(2), float(rect.group(1))))
    transform = re.search(
        r'translate\(([\d.-]+) ([\d.-]+)\) scale\(([\d.]+)\)', svg_text)
    tx = ty = 0.0
    scale = 1.0
    if transform:
        tx, ty, scale = (float(transform.group(1)),
                         float(transform.group(2)),
                         float(transform.group(3)))
    for fill, d in re.findall(r'<path fill="(#[0-9A-Fa-f]{6})"[^>]* d="([^"]+)"',
                              svg_text):
        polys = [[(x * scale + tx, y * scale + ty) for x, y in poly]
                 for poly in _flatten(d)]
        shapes.append(("path", fill, polys))
    return viewbox, shapes


def _rgb(hex_color: str):
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def render_png(svg_path, width: int, height: int | None = None) -> bytes:
    """Rasterize a brand SVG to PNG bytes (RGBA, even-odd fill,
    2x supersampling). No Pillow/Qt needed: reports and the icon
    generator run anywhere, including the Windows CI runner."""
    text = Path(svg_path).read_text(encoding="utf-8")
    (vx, vy, vw, vh), shapes = _parse_svg(text)
    if height is None:
        height = max(1, round(width * vh / vw))
    ss = 2
    w, h = width * ss, height * ss
    pixels = bytearray(w * h * 4)
    for shape in shapes:
        kind, fill = shape[0], _rgb(shape[1])
        if kind == "rounded":
            radius = shape[2] / vw * w
            for y in range(h):
                for x in range(w):
                    cx = min(max(x, radius), w - radius)
                    cy = min(max(y, radius), h - radius)
                    if (x - cx) ** 2 + (y - cy) ** 2 <= radius ** 2:
                        o = (y * w + x) * 4
                        pixels[o:o + 4] = bytes((*fill, 255))
            continue
        # Scanline even-odd fill over all subpaths of this colour.
        edges = []
        for poly in shape[2]:
            pts = [((x - vx) / vw * w, (y - vy) / vh * h) for x, y in poly]
            for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
                if y1 != y2:
                    edges.append((min(y1, y2), max(y1, y2), x1, y1, x2, y2))
        for y in range(h):
            yc = y + 0.5
            nodes = sorted(
                x1 + (yc - y1) * (x2 - x1) / (y2 - y1)
                for lo, hi, x1, y1, x2, y2 in edges if lo <= yc < hi)
            for a, b in zip(nodes[::2], nodes[1::2]):
                for x in range(max(0, int(a)), min(w, int(b) + 1)):
                    if a <= x + 0.5 < b:
                        o = (y * w + x) * 4
                        pixels[o:o + 4] = bytes((*fill, 255))
    # Downsample ss x ss (box average, premultiplied by alpha).
    out = bytearray(width * height * 4)
    for y in range(height):
        for x in range(width):
            acc = [0, 0, 0, 0]
            for dy in range(ss):
                for dx in range(ss):
                    o = ((y * ss + dy) * w + x * ss + dx) * 4
                    a = pixels[o + 3]
                    acc[0] += pixels[o] * a
                    acc[1] += pixels[o + 1] * a
                    acc[2] += pixels[o + 2] * a
                    acc[3] += a
            o = (y * width + x) * 4
            if acc[3]:
                out[o] = acc[0] // acc[3]
                out[o + 1] = acc[1] // acc[3]
                out[o + 2] = acc[2] // acc[3]
                out[o + 3] = acc[3] // (ss * ss)
    return _png_bytes(bytes(out), width, height)


def _png_bytes(rgba: bytes, width: int, height: int) -> bytes:
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + rgba[y * width * 4:(y + 1) * width * 4]
                   for y in range(height))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height,
                                         8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def ico_bytes(sizes=(16, 24, 32, 48, 64, 128, 256)) -> bytes:
    """Multi-size Windows .ico (PNG-compressed entries) from icon.svg."""
    images = [(size, render_png(ICON_SVG, size, size)) for size in sizes]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, png in images:
        entries += struct.pack(
            "<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32,
            len(png), offset)
        blobs += png
        offset += len(png)
    return header + entries + blobs


def logo_png_data_uri(width: int = 360) -> str:
    """Full logo as a data URI for report HTML (PDF/print header)."""
    import base64
    png = render_png(LOGO_SVG, width)
    return "data:image/png;base64," + base64.b64encode(png).decode()
