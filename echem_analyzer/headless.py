"""Running without a window (command line, self-test, tests; no Qt import)."""
from __future__ import annotations

import os
import sys


def use_system_fonts() -> None:
    """Qt's offscreen platform brings no fonts on Windows, so text in figures and PDFs comes out empty: give it the system's.

    Call it before the ``QApplication`` is created.
    """
    if sys.platform == "win32" and os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Fonts"))
