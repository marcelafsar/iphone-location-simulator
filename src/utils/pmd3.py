"""
pymobiledevice3 command helper.

All calls to the pymobiledevice3 CLI go through pmd3_base() so that every
command runs with the same interpreter. With `sudo`, PATH can differ and a
bare `pymobiledevice3` may be missing or point to another Python install.
"""

import shutil
import sys
from typing import List


def pmd3_base() -> List[str]:
    """Return the command prefix that starts the pymobiledevice3 CLI."""
    if getattr(sys, "frozen", False):
        # In a PyInstaller build, sys.executable is the app itself and
        # cannot run `-m`, so use the CLI found on PATH.
        return [shutil.which("pymobiledevice3") or "pymobiledevice3"]
    return [sys.executable, "-m", "pymobiledevice3"]
