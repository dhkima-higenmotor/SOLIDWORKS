"""About view.

Uses the application default font only (no fixed-width font, no explicit font
family); the text is laid out with normal labels so it reflows with the window.
The card scrolls when the window is small.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from Solidworks import __version__
from Solidworks.gui import navigation, theme

WRAP_LENGTH = 620

FEATURES: tuple[tuple[str, str], ...] = (
    (
        "Quick Setup",
        "Back up existing SOLIDWORKS and SmartCAD settings first, then apply both team "
        "standards and install repository fonts automatically with live progress and a summary.",
    ),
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
    (
        "Add Fonts",
        "Install the fonts in Fonts_TrueType\\ for the current Windows user, so SOLIDWORKS "
        "can use them without administrator rights.",
    ),
    (
        "SmartCAD",
        "Back up and restore the SmartCAD profile folder and its HKCU registry settings, "
        "adjusting install and user paths to this PC; SmartCAD/backups/standard/ is the "
        "team standard.",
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


def _row(parent: tk.Misc, title: str, text: str, wrap_labels: list[tk.Widget]) -> None:
    row = tk.Frame(parent, bg=theme.CARD)
    row.pack(fill="x", pady=2)
    ttk.Label(row, text=title, style="Card.TLabel", width=14, anchor="nw").pack(
        side="left", anchor="nw"
    )
    label = ttk.Label(
        row,
        text=text,
        style="Card.TLabel",
        wraplength=WRAP_LENGTH,
        justify="left",
        anchor="w",
    )
    label.pack(side="left", fill="x", expand=True)
    wrap_labels.append(label)


def _heading(parent: tk.Misc, text: str) -> None:
    ttk.Label(parent, text=text, style="CardTitle.TLabel").pack(anchor="w", pady=(10, 2))


def create_about_view(app) -> ttk.Frame:
    view = ttk.Frame(app.content_frame)
    ttk.Label(view, text="About", style="Title.TLabel").pack(anchor="w", padx=16, pady=10)

    canvas = tk.Canvas(view, bg=theme.BG, highlightthickness=0, bd=0)
    scrollbar = ttk.Scrollbar(view, orient="vertical", command=canvas.yview)
    body = tk.Frame(canvas, bg=theme.BG)
    window = canvas.create_window((0, 0), window=body, anchor="nw")
    canvas.configure(yscrollcommand=scrollbar.set)
    canvas.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")

    wrap_labels: list[tk.Widget] = []
    card = ttk.Frame(body, style="Card.TFrame")
    card.pack(fill="both", expand=True, padx=16, pady=(4, 12))
    ttk.Label(card, text="SW Config", style="CardTitle.TLabel").pack(
        anchor="w", padx=12, pady=(8, 0)
    )
    ttk.Label(
        card,
        text="SOLIDWORKS standard environment toolkit",
        style="Card.TLabel",
    ).pack(anchor="w", padx=12)

    card_body = tk.Frame(card, bg=theme.CARD)
    card_body.pack(fill="both", expand=True, padx=12, pady=(2, 10))

    _heading(card_body, "What it does")
    for title, text in FEATURES:
        _row(card_body, title, text, wrap_labels)

    _heading(card_body, "Details")
    for title, text in NOTES:
        _row(card_body, title, text, wrap_labels)

    ttk.Label(card_body, text=f"version {__version__}", style="CardSub.TLabel").pack(
        anchor="w", pady=(12, 0)
    )

    def sync_scrollregion() -> None:
        bounds = canvas.bbox("all")
        if bounds is not None:
            canvas.configure(scrollregion=bounds)

    def on_body_configure(_event) -> None:
        sync_scrollregion()

    def on_canvas_configure(event) -> None:
        canvas.itemconfigure(window, width=event.width)
        wrap = max(320, event.width - 200)
        for label in wrap_labels:
            label.configure(wraplength=wrap)
        sync_scrollregion()

    def on_wheel(event) -> None:
        if app.current_view_index != navigation.VIEW_ABOUT:
            return
        first, last = canvas.yview()
        if first <= 0.0 and last >= 1.0:
            return  # everything fits
        canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    body.bind("<Configure>", on_body_configure)
    canvas.bind("<Configure>", on_canvas_configure)
    app.bind_all("<MouseWheel>", on_wheel, add="+")
    return view
