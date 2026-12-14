#!/usr/bin/env python3
"""
RockShiny Studio's local server: python3 server.py [--port 8765], then open
http://127.0.0.1:8765/ . It serves index.html and the preset library, and
measures the recordings you upload (a .wav: one note becomes a preset, a song
is taken apart into its instruments). Needs Python 3.8+ and numpy.

index.html also opens straight from disk: everything but the measuring works there.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rockshiny_studio.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["serve"] + sys.argv[1:]))
