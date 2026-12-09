"""Silent Windows launcher for MUJI TodoList (runs via pythonw.exe without console)."""
import os
import sys

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from main import main

if __name__ == "__main__":
    main()
