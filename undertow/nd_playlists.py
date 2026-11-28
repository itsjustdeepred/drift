#!/usr/bin/env python3
"""CLI entry point kept at the top level for existing cron jobs: see undertow/native_playlists.py.

    python nd_playlists.py [--db PATH] [--data DIR] [user ...]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from undertow.native_playlists import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
