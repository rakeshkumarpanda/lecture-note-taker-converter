"""Entry point for the bundled engine (PyInstaller). Same as `python -m lecturenotes`."""
import multiprocessing
import sys

from lecturenotes.cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
