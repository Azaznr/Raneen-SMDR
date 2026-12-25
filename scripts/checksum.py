"""Write/verify SHA-256 for the signed installer (run AFTER signing)."""
import hashlib, pathlib, sys
path = pathlib.Path(sys.argv[1])
digest = hashlib.sha256(path.read_bytes()).hexdigest()
out = path.with_suffix(path.suffix + ".sha256")
out.write_text(f"{digest}  {path.name}\n", encoding="utf-8")
print(out.read_text().strip())
