"""Confirmation dialog for cleaning older SOLIDWORKS versions before restore."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from Solidworks import organize
from Solidworks.gui import theme


class CleanupDialog(tk.Toplevel):
    """Ask whether to remove older SOLIDWORKS versions before running restore.

    Returns one of ``"clean"``, ``"skip"`` or ``"cancel"``.
    """

    def __init__(
        self,
        parent: tk.Misc,
        keep_year: int,
        plan: organize.RemovalPlan,
    ) -> None:
        super().__init__(parent)
        self.result = "cancel"

        self.title("Multiple SOLIDWORKS versions detected")
        self.minsize(760, 440)
        self.configure(bg=theme.BG)
        self.transient(parent)
        self.grab_set()

        ttk.Label(self, text="Multiple SOLIDWORKS Versions Detected", style="Title.TLabel").pack(
            anchor="w", padx=16, pady=(12, 4)
        )

        card = ttk.Frame(self, style="Card.TFrame")
        card.pack(fill="both", expand=True, padx=16, pady=(4, 12))

        removed_years = ", ".join(f"SOLIDWORKS {year}" for year in plan.years)
        intro = (
            f"This PC has multiple SOLIDWORKS versions installed or left over.\n"
            f"Keeping only the newest installed version (SOLIDWORKS {keep_year}) and removing "
            f"{removed_years} prevents path/version conflicts during restore.\n\n"
            "Current settings are backed up automatically before removal. "
            "If you need an older version for project compatibility, "
            "choose 'Restore without cleaning'."
        )
        tk.Label(
            card,
            text=intro,
            bg=theme.CARD,
            fg=theme.TEXT,
            anchor="w",
            justify="left",
            wraplength=710,
            font="TkDefaultFont",
        ).pack(fill="x", padx=14, pady=(10, 6))

        preview_frame = tk.Frame(card, bg=theme.CARD)
        preview_frame.pack(fill="both", expand=True, padx=14, pady=(2, 8))
        text = tk.Text(
            preview_frame,
            height=11,
            bg="#f9fafb",
            fg=theme.TEXT,
            font="TkDefaultFont",
            relief="flat",
            highlightthickness=1,
            highlightbackground=theme.BORDER,
            wrap="word",
        )
        text.insert("1.0", organize.render_plan(plan))
        text.config(state="disabled")
        text.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(preview_frame, orient="vertical", command=text.yview)
        scroll.pack(side="right", fill="y")
        text.config(yscrollcommand=scroll.set)

        buttons = tk.Frame(card, bg=theme.CARD)
        buttons.pack(fill="x", padx=14, pady=(4, 12))
        ttk.Button(buttons, text="Cancel", command=lambda: self._choose("cancel")).pack(
            side="right"
        )
        ttk.Button(
            buttons,
            text="Restore without cleaning",
            command=lambda: self._choose("skip"),
        ).pack(side="right", padx=(0, 8))
        ttk.Button(
            buttons,
            text=f"Clean older versions (keep {keep_year}) & restore",
            style="Primary.TButton",
            command=lambda: self._choose("clean"),
        ).pack(side="right", padx=(0, 8))

        self.bind("<Escape>", lambda _event: self._choose("cancel"))
        self.protocol("WM_DELETE_WINDOW", lambda: self._choose("cancel"))
        self.after(50, self._place_over_parent)

    def _place_over_parent(self) -> None:
        parent = self.master
        try:
            width, height = 780, 480
            x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
            y = parent.winfo_rooty() + (parent.winfo_height() - height) // 3
            x = max(0, min(x, self.winfo_screenwidth() - width))
            y = max(0, min(y, self.winfo_screenheight() - height))
            self.geometry(f"{width}x{height}+{x}+{y}")
        except tk.TclError:
            pass

    def _choose(self, value: str) -> None:
        self.result = value
        self.destroy()


def ask_multiversion_cleanup(
    parent: tk.Misc,
    keep_year: int,
    plan: organize.RemovalPlan,
) -> str:
    """Show the dialog and return ``"clean"``, ``"skip"``, or ``"cancel"``."""
    dialog = CleanupDialog(parent, keep_year=keep_year, plan=plan)
    parent.wait_window(dialog)
    return dialog.result
