import sys
from raneen_smdr.windows_service import service_main
if __name__ == "__main__":
    sys.argv = [sys.argv[0]] + sys.argv[1:]
    service_main()
