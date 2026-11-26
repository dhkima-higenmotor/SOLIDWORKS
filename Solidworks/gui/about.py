"""About view.

Uses the application default font only (no fixed-width font, no explicit font
family); the text is laid out with normal labels so it reflows with the window.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from Solidworks import __version__
from Solidworks.gui import theme

WRAP_LENGTH = 780

FEATURES: tuple[tuple[str, str], ...] = (
    (
        "Backup",
        "Store this PC's SOLIDWORKS user settings under backups\\ in the repository.",
    ),
    (
        "Restore",
        "Bring another PC's backup here, adjusting install paths, user folders and "
        "SOLIDWORKS versions automatically.",
    ),
    (
        "Options",
        "Read-only view of every system-option section (Tools > Options): coverage, "
        "PC-specific exclusions and a section-by-section comparison with a backup.",
    ),
    (
        "Organize",
        "Find every SOLIDWORKS version on this PC and remove the ones you do not keep: "
        "programs, registry keys, data folders and shortcuts.",
    ),
    (
        "Team standard",
        "backups/standard/ is kept in git as the team standard and pinned first in the "
        "Restore list, so a fresh install reaches the team settings in one step.",
    ),
)

NOTES: tuple[tuple[str, str], ...] = (
    (
        "Backed up",
        "HKEY_CURRENT_USER\\Software\\SolidWorks (entire subtree, value types preserved as JSON).",
    ),
    (
        "Excluded",
        "PC-specific entries (recent files, licenses, security, startup, window layout) — "
        "7 of about 80 sections on a typical SOLIDWORKS 2026 install.",
    ),
    (
        "Style",
        "Identical to the GIT4SW project: clam theme, #059669 accent, sidebar + cards + "
        "System Log.",
    ),
)


def _row(parent: tk.Misc, title: str, text: str) -> None:
    row = tk.Frame(parent, bg=theme.CARD)
    row.pack(fill="x", pady=2)
    ttk.Label(row, text=title, style="Card.TLabel", width=14, anchor="nw").pack(
        side="left", anchor="nw"
    )
    ttk.Label(
        row,
        text=text,
        style="Card.TLabel",
        wraplength=WRAP_LENGTH,
        justify="left",
        anchor="w",
    ).pack(side="left", fill="x", expand=True)


def _heading(parent: tk.Misc, text: str) -> None:
    ttk.Label(parent, text=text, style="CardTitle.TLabel").pack(anchor="w", pady=(10, 2))


def create_about_view(app) -> ttk.Frame:
    view = ttk.Frame(app.content_frame)
    ttk.Label(view, text="About", style="Title.TLabel").pack(anchor="w", padx=16, pady=10)

    card = ttk.Frame(view, style="Card.TFrame")
    card.pack(fill="both", expand=True, padx=16, pady=4)
    ttk.Label(card, text="SW Config", style="CardTitle.TLabel").pack(
        anchor="w", padx=12, pady=(8, 0)
    )
    ttk.Label(
        card,
        text="SOLIDWORKS standard environment toolkit",
        style="Card.TLabel",
    ).pack(anchor="w", padx=12)

    body = tk.Frame(card, bg=theme.CARD)
    body.pack(fill="both", expand=True, padx=12, pady=(2, 10))

    _heading(body, "What it does")
    for title, text in FEATURES:
        _row(body, title, text)

    _heading(body, "Details")
    for title, text in NOTES:
        _row(body, title, text)

    ttk.Label(body, text=f"version {__version__}", style="CardSub.TLabel").pack(
        anchor="w", pady=(12, 0)
    )
    return view
