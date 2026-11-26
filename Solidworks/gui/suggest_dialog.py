"""Dialog that proposes automatically discovered target paths."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from Solidworks.gui import theme
from Solidworks.suggest import Suggestion


class SuggestionDialog(tk.Toplevel):
    """Modal list of candidate paths; the user keeps the ones to apply."""

    def __init__(self, parent: tk.Misc, suggestions: list[Suggestion]) -> None:
        super().__init__(parent)
        self.suggestions = suggestions
        self.result: list[Suggestion] = []

        self.title("Find and edit target path")
        self.geometry("1180x500")
        self.minsize(900, 380)
        self.configure(bg=theme.BG)
        self.transient(parent)
        self.grab_set()

        ttk.Label(self, text="Suggested Target Paths", style="Title.TLabel").pack(
            anchor="w", padx=16, pady=(12, 6)
        )

        card = ttk.Frame(self, style="Card.TFrame")
        card.pack(fill="both", expand=True, padx=16, pady=4)
        ttk.Label(
            card,
            text=(
                "Found by scanning this PC for folders that match the missing or unresolved "
                "paths.\nAll rows are selected; deselect the ones you do not want, then press "
                "'Apply selected'."
            ),
            style="CardSub.TLabel",
            justify="left",
        ).pack(anchor="w", padx=12, pady=(8, 6))

        body = tk.Frame(card, bg=theme.CARD)
        body.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        self.tree = ttk.Treeview(
            body,
            columns=("kind", "source", "current", "proposed", "reason", "confidence"),
            show="headings",
            selectmode="extended",
            height=10,
        )
        for column, title, width, stretch in (
            ("kind", "Kind", 88, False),
            ("source", "Source path", 240, True),
            ("current", "Current target", 175, True),
            ("proposed", "Suggested target", 240, True),
            ("reason", "Why", 300, True),
            ("confidence", "Confidence", 85, False),
        ):
            self.tree.heading(column, text=title)
            self.tree.column(column, width=width, stretch=stretch, anchor="w")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        scroll.pack(side="right", fill="y")
        self.tree.config(yscrollcommand=scroll.set)

        for index, suggestion in enumerate(suggestions):
            self.tree.insert(
                "",
                "end",
                iid=str(index),
                values=(
                    "Known root" if suggestion.kind == "rule" else "Value path",
                    suggestion.source,
                    suggestion.current,
                    suggestion.proposed,
                    suggestion.reason,
                    suggestion.confidence,
                ),
            )
        self.tree.selection_set(self.tree.get_children())

        buttons = tk.Frame(card, bg=theme.CARD)
        buttons.pack(fill="x", padx=12, pady=(0, 10))
        ttk.Button(buttons, text="Select all", command=self._select_all).pack(side="left")
        ttk.Button(buttons, text="Clear", command=self._clear).pack(side="left", padx=(8, 0))
        ttk.Button(buttons, text="Cancel", command=self._cancel).pack(side="right")
        ttk.Button(
            buttons, text="Apply selected", style="Primary.TButton", command=self._apply
        ).pack(side="right", padx=(0, 8))

        self.bind("<Escape>", lambda _event: self._cancel())
        self.bind("<Return>", lambda _event: self._apply())

    # ------------------------------------------------------------------
    def _select_all(self) -> None:
        self.tree.selection_set(self.tree.get_children())

    def _clear(self) -> None:
        self.tree.selection_remove(self.tree.get_children())

    def _cancel(self) -> None:
        self.result = []
        self.destroy()

    def _apply(self) -> None:
        self.result = [self.suggestions[int(iid)] for iid in self.tree.selection()]
        self.destroy()


def ask_suggestions(parent: tk.Misc, suggestions: list[Suggestion]) -> list[Suggestion]:
    """Show the dialog and return the suggestions the user accepted."""
    dialog = SuggestionDialog(parent, suggestions)
    parent.wait_window(dialog)
    return dialog.result
