"""Standard view — capture the current settings / apply the definition.

The paths inside ``standard.toml`` are relative to the project folder, so the
page shows which folder is used as the base and lets the user point it at
another location (the project may be installed or cloned elsewhere).
"""

from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from Solidworks import restore
from Solidworks import standard as standard_module
from Solidworks.gui import theme
from Solidworks.settings import Standard


class StandardPage:
    """View, capture and apply the standard definition (standard.toml)."""

    def create_standard_view(self) -> ttk.Frame:
        view = ttk.Frame(self.content_frame)
        ttk.Label(view, text="Standard", style="Title.TLabel").pack(anchor="w", padx=16, pady=10)

        info_card = ttk.Frame(view, style="Card.TFrame")
        info_card.pack(fill="x", padx=16, pady=4)
        ttk.Label(info_card, text="Definition File", style="CardTitle.TLabel").pack(
            anchor="w", padx=12, pady=(8, 2)
        )

        base_row = tk.Frame(info_card, bg=theme.CARD)
        base_row.pack(fill="x", padx=12, pady=(2, 2))
        tk.Label(
            base_row, text="Base folder:", bg=theme.CARD, fg=theme.TEXT, width=13, anchor="w"
        ).pack(side="left")
        self.lbl_std_base = tk.Label(
            base_row,
            text="",
            bg=theme.CARD,
            fg=theme.TEXT_STRONG,
            anchor="w",
            justify="left",
        )
        self.lbl_std_base.pack(side="left", fill="x", expand=True)
        ttk.Button(base_row, text="Change folder…", command=self.on_change_base).pack(
            side="right", padx=(8, 0)
        )
        ttk.Button(base_row, text="Use default", command=self.on_reset_base).pack(side="right")

        info_body = tk.Frame(info_card, bg=theme.CARD)
        info_body.pack(fill="x", padx=12, pady=(2, 4))
        self.lbl_std_name = tk.Label(
            info_body,
            text="",
            bg=theme.CARD,
            fg=theme.TEXT_STRONG,
            anchor="w",
            font=("TkDefaultFont", 10, "bold"),
        )
        self.lbl_std_name.pack(fill="x")
        self.lbl_std_detail = tk.Label(
            info_body, text="", bg=theme.CARD, fg=theme.TEXT, anchor="w", justify="left"
        )
        self.lbl_std_detail.pack(fill="x", pady=(2, 0))
        self.lbl_std_file = tk.Label(
            info_body,
            text="",
            bg=theme.CARD,
            fg=theme.TEXT,
            anchor="w",
            justify="left",
            wraplength=1000,
        )
        self.lbl_std_file.pack(fill="x", pady=(2, 0))
        self.lbl_std_meta = tk.Label(
            info_body,
            text="",
            bg=theme.CARD,
            fg=theme.MUTED,
            anchor="w",
            justify="left",
            font=("TkDefaultFont", 9),
        )
        self.lbl_std_meta.pack(fill="x", pady=(2, 0))

        buttons = tk.Frame(info_card, bg=theme.CARD)
        buttons.pack(fill="x", padx=12, pady=(4, 8))
        ttk.Button(
            buttons,
            text="Capture from this system",
            style="Primary.TButton",
            command=self.on_capture_standard,
        ).pack(side="left")
        ttk.Button(buttons, text="Apply standard to system", command=self.on_apply_standard).pack(
            side="left", padx=(8, 0)
        )
        ttk.Button(buttons, text="Open standard.toml", command=self.on_open_standard_file).pack(
            side="left", padx=(8, 0)
        )

        list_card = ttk.Frame(view, style="Card.TFrame")
        list_card.pack(fill="both", expand=True, padx=16, pady=(4, 12))
        ttk.Label(list_card, text="Entries", style="CardTitle.TLabel").pack(
            anchor="w", padx=12, pady=(8, 2)
        )
        ttk.Label(
            list_card,
            text=(
                "Relative paths are resolved against the base folder; absolute paths are used "
                "as they are."
            ),
            style="CardSub.TLabel",
        ).pack(anchor="w", padx=12, pady=(0, 4))

        body = tk.Frame(list_card, bg=theme.CARD)
        body.pack(fill="both", expand=True, padx=12, pady=(2, 8))
        self.tree_standard = ttk.Treeview(
            body,
            columns=("kind", "label", "location", "value", "status"),
            show="headings",
            height=9,
        )
        for column, title, width, stretch, anchor in (
            ("kind", "Kind", 104, False, "w"),
            ("label", "Item", 168, False, "w"),
            ("location", "Stored at", 286, False, "w"),
            ("value", "Standard value (resolved)", 400, True, "w"),
            ("status", "Status", 90, False, "w"),
        ):
            self.tree_standard.heading(column, text=title)
            self.tree_standard.column(column, width=width, stretch=stretch, anchor=anchor)
        self.tree_standard.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(body, orient="vertical", command=self.tree_standard.yview)
        scroll.pack(side="right", fill="y")
        self.tree_standard.config(yscrollcommand=scroll.set)
        self.tree_standard.tag_configure("missing", foreground=theme.WARNING)
        return view

    # ------------------------------------------------------------------
    def refresh_standard_view(self) -> None:
        meta = self.standard.meta
        custom = self.base_path != self.default_base_path()
        self.lbl_std_base.config(
            text=f"{self.base_path}" + ("   (custom)" if custom else "   (default)")
        )
        self.lbl_std_name.config(text=self.standard.name)
        self.lbl_std_detail.config(
            text=(
                f"{self.standard.description}\n"
                f"{len(self.standard.file_locations)} file location(s) · "
                f"{len(self.standard.default_templates)} default template(s)"
            )
        )
        self.lbl_std_file.config(text=f"standard.toml: {self.standard_path}")
        self.lbl_std_meta.config(
            text=(
                f"Captured: {meta.get('captured_at', '-')} · {meta.get('captured_host', '-')} · "
                f"SOLIDWORKS {meta.get('solidworks', '-')}"
            )
        )

        self.tree_standard.delete(*self.tree_standard.get_children())
        for location in self.standard.file_locations:
            self._insert_row(
                "File location",
                location.label,
                f"{location.key}\\{location.value_name}",
                " ; ".join(str(path) for path in location.paths),
                location.paths,
            )
        for template in self.standard.default_templates:
            self._insert_row(
                "Default template",
                template.label,
                f"{template.key}\\{template.value_name}",
                str(template.path),
                (template.path,),
            )

    def _insert_row(
        self,
        kind: str,
        label: str,
        location: str,
        value: str,
        paths,
    ) -> None:
        missing = [path for path in paths if not path.exists()]
        status = "OK" if not missing else f"missing {len(missing)}"
        self.tree_standard.insert(
            "",
            "end",
            values=(kind, label, location, value, status),
            tags=("missing",) if missing else (),
        )

    # ------------------------------------------------------------------
    def on_change_base(self) -> None:
        chosen = filedialog.askdirectory(
            title="Select the project folder used for standard paths",
            initialdir=str(self.base_path),
            mustexist=True,
        )
        if not chosen:
            return
        self.set_base_path(chosen)

    def on_reset_base(self) -> None:
        if self.base_path == self.default_base_path():
            messagebox.showinfo("Base folder", "The default project folder is already in use.")
            return
        self.set_base_path(None)

    def on_open_standard_file(self) -> None:
        self.open_path(self.standard_path)

    def on_capture_standard(self) -> None:
        target = standard_module.capture_target_for(self.base_path)
        if not messagebox.askyesno(
            "Capture standard",
            "Define this PC's SOLIDWORKS settings as the standard.\n"
            f"This overwrites:\n{target}\n\nContinue?",
        ):
            return
        try:
            captured = self.perform(
                "Capturing standard",
                lambda: standard_module.capture(self.layout, self.env.sw_version),
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            standard_module.save(captured, target, self.layout)
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self.write_log(f"Capture failed: {exc}", "error")
            messagebox.showerror("Capture failed", str(exc))
            return

        self.standard_path = standard_module.standard_file_for(self.base_path)
        self.standard = Standard.load(self.standard_path, self.layout)
        self.refresh_standard_view()
        self.refresh_dashboard()
        self.write_log(
            f"Standard captured: {target} (SOLIDWORKS {captured.meta.get('solidworks')})",
            "success",
        )
        messagebox.showinfo(
            "Standard captured",
            "The current system settings were saved as the standard.\n\n"
            "Commit the file with git to share it with other PCs.",
        )

    def on_apply_standard(self) -> None:
        if self.env.sw_version is None:
            messagebox.showerror("Cannot apply", "No SOLIDWORKS installation found.")
            return
        try:
            plan = self.perform(
                "Building apply plan",
                lambda: standard_module.plan_apply(self.standard, self.env.sw_version),
            )
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self.write_log(f"Apply plan failed: {exc}", "error")
            messagebox.showerror("Apply failed", str(exc))
            return

        counts = plan.counts()
        if counts["create"] + counts["update"] == 0:
            messagebox.showinfo("Nothing to change", "This PC already matches the standard.")
            return
        if not messagebox.askyesno(
            "Apply standard",
            f"Apply {counts['create']} addition(s) and {counts['update']} change(s).\n\nContinue?",
        ):
            return
        if not self._security_note():
            return

        try:
            result = self.perform("Applying standard", lambda: restore.execute(plan))
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self.write_log(f"Apply failed: {exc}", "error")
            messagebox.showerror("Apply failed", str(exc))
            return

        self.write_log(f"Standard applied: {result.written} written", "success")
        messagebox.showinfo("Standard applied", f"{result.written} entries applied.")
        self.refresh_all()
        self.compare_standard()
