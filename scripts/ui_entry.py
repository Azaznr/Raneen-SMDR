"""PyInstaller entry point for the desktop UI (RaneenSMDR.exe).

This launcher MUST stay outside the ``raneen_smdr`` package and use
absolute imports only. PyInstaller runs the entry script as a top-level
``__main__`` module with no parent package, so pointing a spec directly
at ``src/raneen_smdr/__main__.py`` crashes the installed exe with
``ImportError: attempted relative import with no known parent package``
(observed on Windows after installing 0.9.1-rc.2). Importing the package
here loads ``raneen_smdr.__main__`` as a proper submodule instead.
"""
import sys

from raneen_smdr.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
