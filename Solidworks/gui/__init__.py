"""SOLIDWORKS standard environment GUI (tkinter/ttk).

Uses the same style as the GIT4SW project (clam theme, #059669 accent,
sidebar + cards + System Log).
"""

from __future__ import annotations


def run() -> int:
    """Launch the GUI and return the process exit code."""
    from Solidworks.gui.app import SWConfigApp

    app = SWConfigApp()
    app.mainloop()
    return 0
