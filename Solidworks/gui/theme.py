"""GUI screen style, identical to the GIT4SW project.

Colours, borders, buttons and treeview settings mirror GIT4SW's ``setup_styles``.
"""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

BG = "#f3f4f6"
CARD = "#ffffff"
ACCENT = "#059669"
ACCENT_DARK = "#047857"
TEXT = "#1f2937"
TEXT_STRONG = "#111827"
MUTED = "#6b7280"
BORDER = "#e5e7eb"
SUCCESS = "#10b981"
WARNING = "#f59e0b"
DANGER = "#ef4444"

SIDEBAR_WIDTH = 200


def setup_styles(root: tk.Misc) -> ttk.Style:
    """Configure ttk styles exactly like GIT4SW."""
    style = ttk.Style(root)
    style.theme_use("clam")

    style.configure("TFrame", background=BG)
    style.configure(
        "Card.TFrame", background=CARD, relief="solid", borderwidth=1, bordercolor=BORDER
    )
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Card.TLabel", background=CARD, foreground=TEXT)
    style.configure("CardSub.TLabel", background=CARD, foreground=MUTED)
    style.configure("Sub.TLabel", background=BG, foreground=MUTED)
    style.configure(
        "Title.TLabel", background=BG, foreground=ACCENT, font=("TkDefaultFont", 14, "bold")
    )
    style.configure(
        "CardTitle.TLabel", background=CARD, foreground=ACCENT, font=("TkDefaultFont", 11, "bold")
    )
    style.configure(
        "Value.TLabel", background=CARD, foreground=TEXT_STRONG, font=("TkDefaultFont", 10, "bold")
    )

    # Buttons
    style.configure("TButton", padding=6, background="#e5e7eb", foreground=TEXT, borderwidth=0)
    style.map(
        "TButton",
        background=[("active", "#d1d5db"), ("disabled", BG)],
        foreground=[("active", TEXT_STRONG), ("disabled", "#9ca3af")],
    )
    style.configure(
        "Primary.TButton", padding=6, background=ACCENT, foreground="#ffffff", borderwidth=0
    )
    style.map(
        "Primary.TButton",
        background=[("active", ACCENT_DARK), ("disabled", BG)],
        foreground=[("active", "#ffffff"), ("disabled", "#9ca3af")],
    )
    style.configure(
        "Danger.TButton", padding=6, background=DANGER, foreground="#ffffff", borderwidth=0
    )
    style.map(
        "Danger.TButton",
        background=[("active", "#dc2626"), ("disabled", "#fee2e2")],
        foreground=[("active", "#ffffff"), ("disabled", "#f87171")],
    )

    # Progressbar
    style.configure(
        "Custom.Horizontal.TProgressbar",
        thickness=14,
        troughcolor=BORDER,
        background=ACCENT,
        lightcolor=ACCENT,
        darkcolor=ACCENT,
        bordercolor="#d1d5db",
    )

    # Treeview
    style.configure(
        "Treeview",
        background=CARD,
        fieldbackground=CARD,
        foreground=TEXT,
        font="TkDefaultFont",
        rowheight=22,
        borderwidth=0,
    )
    style.map(
        "Treeview", background=[("selected", "#e5e7eb")], foreground=[("selected", TEXT_STRONG)]
    )
    style.configure(
        "Treeview.Heading",
        background=BG,
        foreground="#374151",
        font="TkDefaultFont",
        borderwidth=1,
        relief="flat",
    )

    # Combobox
    style.configure(
        "TCombobox",
        fieldbackground="#ffffff",
        background="#e5e7eb",
        foreground=TEXT,
        selectbackground="#d1fae5",
        selectforeground="#065f46",
        borderwidth=1,
        relief="solid",
        padding=4,
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", "#ffffff"), ("disabled", BG)],
        foreground=[("disabled", "#9ca3af")],
        background=[("active", "#d1d5db"), ("readonly", "#e5e7eb")],
    )
    for option, value in (
        ("*TCombobox*Listbox.background", "#ffffff"),
        ("*TCombobox*Listbox.foreground", TEXT),
        ("*TCombobox*Listbox.selectBackground", "#d1fae5"),
        ("*TCombobox*Listbox.selectForeground", "#065f46"),
    ):
        root.option_add(option, value)

    # Entry
    style.configure(
        "TEntry",
        fieldbackground="#ffffff",
        background="#ffffff",
        foreground=TEXT,
        insertcolor=TEXT,
        borderwidth=1,
        relief="solid",
        padding=4,
    )
    style.map(
        "TEntry",
        fieldbackground=[("disabled", BG), ("readonly", "#f9fafb")],
        foreground=[("disabled", "#9ca3af")],
    )

    # Scrollbar
    style.configure(
        "TScrollbar",
        troughcolor=BG,
        background="#d1d5db",
        bordercolor=BG,
        lightcolor="#d1d5db",
        darkcolor="#d1d5db",
        arrowcolor="#4b5563",
        gripcount=0,
        arrowsize=11,
    )
    style.map(
        "TScrollbar",
        background=[("active", "#9ca3af"), ("disabled", BG)],
        arrowcolor=[("active", TEXT_STRONG)],
    )
    return style


def sidebar_font(root: tk.Misc) -> tkfont.Font:
    """Sidebar button font (two points larger than the default, bold)."""
    default = tkfont.nametofont("TkDefaultFont")
    size = default.cget("size")
    new_size = size + 2 if size > 0 else size - 2
    return tkfont.Font(family=default.cget("family"), size=new_size, weight="bold")


def sidebar_icon_font(root: tk.Misc) -> tkfont.Font:
    """Sidebar icon font (one point larger than the label, bold)."""
    default = tkfont.nametofont("TkDefaultFont")
    size = default.cget("size")
    new_size = size + 3 if size > 0 else size - 3
    return tkfont.Font(family=default.cget("family"), size=new_size, weight="bold")


def sidebar_category_font(root: tk.Misc) -> tkfont.Font:
    """Small muted heading for a sidebar category (``More``)."""
    default = tkfont.nametofont("TkDefaultFont")
    size = default.cget("size")
    new_size = max(8, size - 1) if size > 0 else size + 1
    return tkfont.Font(family=default.cget("family"), size=new_size, weight="bold")


def make_log_text(parent: tk.Misc) -> tk.Text:
    """Read-only log widget matching GIT4SW's System Log."""
    return tk.Text(
        parent,
        height=5,
        bg="#f9fafb",
        fg=TEXT,
        font="TkDefaultFont",
        relief="flat",
        highlightthickness=1,
        highlightbackground=BORDER,
        highlightcolor=ACCENT,
        state="disabled",
    )
