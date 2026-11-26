"""Entry point for the desktop app. PyInstaller builds from this file too."""
import sys

from desktop.launcher import main

if __name__ == "__main__":
    sys.exit(main())
