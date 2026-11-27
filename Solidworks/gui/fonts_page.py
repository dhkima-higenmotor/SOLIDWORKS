"""More > Add Fonts view."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from Solidworks import fonts
from Solidworks.formatting import format_bytes
from Solidworks.gui import theme


class FontsPage:
    """Install the fonts in ``Fonts_TrueType`` for the current Windows user."""

    def create_fonts_view(self) -> ttk.Frame:
        view = ttk.Frame(self.content_frame)
        ttk.Label(view, text="Add Fonts", style="Title.TLabel").pack(anchor="w", padx=16, pady=10)

        card = ttk.Frame(view, style="Card.TFrame")
        card.pack(fill="both", expand=True, padx=16, pady=(4, 12))
        ttk.Label(card, text="Install Repository Fonts", style="CardTitle.TLabel").pack(
            anchor="w", padx=12, pady=(8, 2)
        )
        self.lbl_fonts_desc = tk.Label(
            card,
            text=(
                "Copies every font in Fonts_TrueType\\ into your personal font folder and "
                "registers it for this Windows user, so SOLIDWORKS and the other CAD tools "
                "can use it. No administrator rights are needed."
            ),
            bg=theme.CARD,
            fg=theme.MUTED,
            anchor="w",
            justify="left",
            wraplength=700,
        )
        self.lbl_fonts_desc.pack(fill="x", padx=12)

        body = tk.Frame(card, bg=theme.CARD)
        body.pack(fill="x", padx=12, pady=(8, 2))
        self.lbl_fonts: dict[str, tk.Label] = {}
        for key, label, initial in (
            ("source", "Source", "-"),
            ("destination", "Destination", "-"),
            ("state", "Status", "Checking fonts…"),
        ):
            row = tk.Frame(body, bg=theme.CARD)
            row.pack(fill="x", pady=1)
            tk.Label(row, text=label, bg=theme.CARD, fg=theme.TEXT, width=13, anchor="w").pack(
                side="left", anchor="n"
            )
            value = tk.Label(
                row,
                text=initial,
                bg=theme.CARD,
                fg=theme.TEXT_STRONG,
                anchor="w",
                justify="left",
                wraplength=700,
            )
            value.pack(side="left", fill="x", expand=True)
            self.lbl_fonts[key] = value

        buttons = tk.Frame(card, bg=theme.CARD)
        buttons.pack(fill="x", padx=12, pady=(4, 8))
        self.btn_add_fonts = ttk.Button(
            buttons,
            text="Add fonts",
            style="Primary.TButton",
            command=self.on_add_fonts,
            state="disabled",
        )
        self.btn_add_fonts.pack(side="left")
        ttk.Button(buttons, text="Refresh", command=self.refresh_fonts_view).pack(
            side="left", padx=(8, 0)
        )
        ttk.Button(buttons, text="Open font folder", command=self.on_open_font_folder).pack(
            side="left", padx=(8, 0)
        )
        ttk.Button(buttons, text="Open source folder", command=self.on_open_font_source).pack(
            side="left", padx=(8, 0)
        )

        tree_body = tk.Frame(card, bg=theme.CARD)
        tree_body.pack(fill="both", expand=True, padx=12, pady=(0, 10))
        columns = ("font", "family", "style", "size", "file", "windows")
        self.tree_fonts = ttk.Treeview(
            tree_body, columns=columns, show="headings", height=10, selectmode="browse"
        )
        for column, title, width, stretch, anchor in (
            ("font", "Font file", 200, True, "w"),
            ("family", "Family", 140, True, "w"),
            ("style", "Style", 85, False, "w"),
            ("size", "Size", 60, False, "e"),
            ("file", "File", 60, False, "center"),
            ("windows", "Windows", 150, False, "w"),
        ):
            self.tree_fonts.heading(column, text=title)
            self.tree_fonts.column(column, width=width, stretch=stretch, anchor=anchor)
        self.tree_fonts.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(tree_body, orient="vertical", command=self.tree_fonts.yview)
        scroll.pack(side="right", fill="y")
        self.tree_fonts.config(yscrollcommand=scroll.set)
        self.tree_fonts.tag_configure("add", foreground="#b45309")
        self.tree_fonts.tag_configure("ok", foreground=theme.ACCENT_DARK)

        self._font_plan: fonts.FontPlan | None = None
        view.bind("<Configure>", self._on_fonts_resize)
        return view

    def _on_fonts_resize(self, event) -> None:
        wrap = max(320, event.width - 80)
        self.lbl_fonts_desc.config(wraplength=wrap)
        for label in self.lbl_fonts.values():
            label.config(wraplength=max(320, event.width - 190))

    # ------------------------------------------------------------------
    def refresh_fonts_view(self) -> None:
        self._font_plan = None
        self.btn_add_fonts.config(state="disabled")
        try:
            plan = self.perform(
                "Checking fonts", lambda: fonts.build_plan(self.layout.fonts_truetype)
            )
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self.write_log(f"Font check failed: {exc}", "error")
            self.lbl_fonts["source"].config(text=str(self.layout.fonts_truetype))
            self.lbl_fonts["destination"].config(text=str(fonts.user_font_dir()))
            self.lbl_fonts["state"].config(text=f"Cannot read the font folder: {exc}")
            self.tree_fonts.delete(*self.tree_fonts.get_children())
            return

        self._font_plan = plan
        total_bytes = sum(status.font.size for status in plan.statuses)
        self.lbl_fonts["source"].config(
            text=f"{plan.source}  ({len(plan.statuses)} fonts, {format_bytes(total_bytes)})"
        )
        self.lbl_fonts["destination"].config(text=str(plan.destination))
        self.lbl_fonts["state"].config(text=plan.summary())

        tree = self.tree_fonts
        tree.delete(*tree.get_children())
        for status in sorted(
            plan.statuses, key=lambda item: (not item.copy, item.font.name.casefold())
        ):
            tree.insert(
                "",
                "end",
                iid=str(status.font.path),
                tags=("add" if status.copy else "ok",),
                values=(
                    status.font.name,
                    status.font.family,
                    status.font.style or "-",
                    format_bytes(status.font.size),
                    "Add" if status.copy else "Installed",
                    status.registry_label,
                ),
            )
        if plan.to_copy or plan.to_register:
            self.btn_add_fonts.config(state="normal")

    # ------------------------------------------------------------------
    def on_add_fonts(self) -> None:
        plan = self._font_plan
        if plan is None:
            self.refresh_fonts_view()
            plan = self._font_plan
        if plan is None:
            return
        if not plan.to_copy and not plan.to_register:
            messagebox.showinfo(
                "Add Fonts", "Every repository font is already installed for this user."
            )
            return

        question = ""
        if plan.to_copy:
            question += (
                f"Add {len(plan.to_copy)} font file(s) ({format_bytes(plan.copy_bytes)}) to:\n"
                f"{plan.destination}\n\n"
            )
        if plan.to_register:
            question += f"{len(plan.to_register)} font(s) will be registered for this user.\n"
        question += "Existing fonts are never overwritten.\n\nContinue?"
        if plan.elsewhere:
            question += (
                f"\n\n{len(plan.elsewhere)} font(s) are already provided by Windows and will be "
                "skipped to avoid font conflicts."
            )
        if not messagebox.askyesno("Add Fonts", question):
            return

        try:
            report = self.perform(
                "Adding fonts",
                lambda: fonts.execute(plan, on_log=lambda line: self.write_log(line, "info")),
            )
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self.write_log(f"Add Fonts failed: {exc}", "error")
            messagebox.showerror("Add Fonts failed", str(exc))
            self.refresh_fonts_view()
            return

        for error in report.errors:
            self.write_log(error, "error")
        self.write_log(report.summary(), "success" if report.ok else "warning")
        self.refresh_fonts_view()
        if report.ok:
            messagebox.showinfo(
                "Add Fonts",
                f"{report.summary()}.\n\nRestart SOLIDWORKS (or the CAD program) to see "
                "the new fonts.",
            )
        else:
            messagebox.showwarning(
                "Add Fonts partly failed",
                report.summary() + "\n\nSee the System Log for details.",
            )

    def on_open_font_folder(self) -> None:
        destination = fonts.user_font_dir()
        destination.mkdir(parents=True, exist_ok=True)
        self.open_path(destination)

    def on_open_font_source(self) -> None:
        self.open_path(self.layout.fonts_truetype)
