import sys
from raneen_smdr.__main__ import main
if __name__ == "__main__":
    raise SystemExit(main(["admin-reset"] + sys.argv[1:]))
