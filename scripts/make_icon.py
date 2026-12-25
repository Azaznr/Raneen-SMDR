"""Generate packaging/raneen.ico + PNGs from the brand SVG.

Pure Python (raneen_smdr.brand rasterizer): no Pillow, no Qt, runs
on the Windows CI runner before PyInstaller/Inno Setup. The .ico is
a build artifact regenerated here, so the binary never needs to be
committed through the text-only GitHub push path.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "src"))
from raneen_smdr import brand  # noqa: E402

ROOT = pathlib.Path(__file__).parent.parent


def main() -> int:
    ico = ROOT / "packaging" / "raneen.ico"
    ico.write_bytes(brand.ico_bytes())
    for size in (256, 512):
        (ROOT / "packaging" / f"raneen-{size}.png").write_bytes(
            brand.render_png(brand.ICON_SVG, size, size))
    (ROOT / "packaging" / "logo.png").write_bytes(
        brand.render_png(brand.LOGO_SVG, 720))
    print(f"icon: {ico} ({ico.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
