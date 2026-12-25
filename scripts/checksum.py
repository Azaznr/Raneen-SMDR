"""Write/verify SHA-256 for the signed installer (run AFTER signing).

Top-level launcher like its sibling scripts: importing this module has
no side effects; work happens in main().
"""
import hashlib
import pathlib
import sys


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: checksum.py <installer.exe>", file=sys.stderr)
        return 2
    path = pathlib.Path(argv[1])
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    out = path.with_suffix(path.suffix + ".sha256")
    out.write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    print(out.read_text().strip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
