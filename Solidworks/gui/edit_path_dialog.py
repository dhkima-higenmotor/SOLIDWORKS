"""Dialog for editing one target path, styled like the main window."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import ttk

from Solidworks.gui import theme


class EditPathDialog(tk.Toplevel):
    """Wide, application-styled replacement for ``simpledialog.askstring``."""

    def __init__(
        self,
        parent: tk.Misc,
        source: str,
        current: str,
        title: str = "Edit target path",
    ) -> None:
        super().__init__(parent)
        self.result: str | None = None
        self.var_value = tk.StringVar(value=current)

        self.title(title)
        self.minsize(900, 330)
        self.configure(bg=theme.BG)
        self.transient(parent)
        self.grab_set()

        ttk.Label(self, text="Edit Target Path", style="Title.TLabel").pack(
            anchor="w", padx=16, pady=(12, 6)
        )

        card = ttk.Frame(self, style="Card.TFrame")
        card.pack(fill="both", expand=True, padx=16, pady=4)

        body = tk.Frame(card, bg=theme.CARD)
        body.pack(fill="both", expand=True, padx=14, pady=(10, 4))

        self._field(body, "Source (backup PC)", source, theme.MUTED)
        self._separator(body)
        self._field(body, "Current target", current, theme.TEXT)

        ttk.Label(body, text="New target", style="Card.TLabel").pack(anchor="w", pady=(10, 2))
        self.entry = ttk.Entry(body, textvariable=self.var_value, width=120)
        self.entry.pack(fill="x")
        self.entry.select_range(0, "end")
        self.entry.icursor("end")
        self.entry.bind("<KeyRelease>", self._on_changed)

        self.lbl_status = tk.Label(
            body,
            text="",
            bg=theme.CARD,
            fg=theme.MUTED,
            anchor="w",
            justify="left",
            font="TkDefaultFont",
        )
        self.lbl_status.pack(fill="x", pady=(6, 0))
        self._update_status()

        ttk.Label(
            body,
            text=(
                "The path is used as-is for this session of the restore; nothing is written "
                "until 'Run restore'."
            ),
            style="CardSub.TLabel",
            anchor="w",
            justify="left",
        ).pack(fill="x", pady=(10, 0))

        buttons = tk.Frame(card, bg=theme.CARD)
        buttons.pack(fill="x", padx=14, pady=(6, 12))
        ttk.Button(buttons, text="Cancel", command=self._cancel).pack(side="right")
        ttk.Button(buttons, text="OK", style="Primary.TButton", command=self._apply).pack(
            side="right", padx=(0, 8)
        )

        self.bind("<Return>", lambda _event: self._apply())
        self.bind("<Escape>", lambda _event: self._cancel())
        self.after(50, self._place_over_parent)

    # ------------------------------------------------------------------
    def _field(self, parent: tk.Misc, title: str, value: str, color: str) -> None:
        ttk.Label(parent, text=title, style="Card.TLabel").pack(anchor="w", pady=(0, 2))
        tk.Label(
            parent,
            text=value or "(none)",
            bg=theme.CARD,
            fg=color,
            anchor="w",
            justify="left",
            wraplength=980,
            font="TkDefaultFont",
        ).pack(fill="x")

    def _separator(self, parent: tk.Misc) -> None:
        tk.Frame(parent, bg=theme.BORDER, height=1).pack(fill="x", pady=(10, 0))

    def _place_over_parent(self) -> None:
        """Center the dialog over the main window, keeping it on screen."""
        parent = self.master
        try:
            width, height = 1040, self.winfo_reqheight() + 40
            self.geometry(f"{width}x{height}")
            x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
            y = parent.winfo_rooty() + (parent.winfo_height() - height) // 3
            x = max(0, min(x, self.winfo_screenwidth() - width))
            y = max(0, min(y, self.winfo_screenheight() - height))
            self.geometry(f"{width}x{height}+{x}+{y}")
        except tk.TclError:
            pass
        self.entry.focus_set()

    def _on_changed(self, _event=None) -> None:
        self._update_status()

    def _update_status(self) -> None:
        value = self.var_value.get().strip()
        if not value:
            self.lbl_status.config(text="Enter a target path.", fg=theme.MUTED)
            return
        try:
            exists = Path(value).exists()
        except OSError:
            exists = False
        if exists:
            self.lbl_status.config(text="Path exists.", fg=theme.ACCENT)
        else:
            self.lbl_status.config(
                text="Path does not exist yet — it is still used for this restore.",
                fg=theme.WARNING,
            )

    def _cancel(self) -> None:
        self.result = None
        self.destroy()

    def _apply(self) -> None:
        value = self.var_value.get().strip()
        if not value:
            self.lbl_status.config(text="Enter a target path.", fg=theme.DANGER)
            return
        self.result = value
        self.destroy()


def ask_target_path(
    parent: tk.Misc,
    source: str,
    current: str,
    title: str = "Edit target path",
) -> str | None:
    """Show the dialog and return the entered path (``None`` when cancelled)."""
    dialog = EditPathDialog(parent, source=source, current=current, title=title)
    parent.wait_window(dialog)
    return dialog.result
