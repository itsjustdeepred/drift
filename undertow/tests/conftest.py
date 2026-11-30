"""Tests run offline: data goes to a temporary directory and no real service is contacted."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["UNDERTOW_DATA"] = tempfile.mkdtemp(prefix="undertow-test-")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
