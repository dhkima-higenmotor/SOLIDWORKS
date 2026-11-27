"""More > SmartCAD view — backup, restore and team standard."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from Solidworks import smartcad
from Solidworks.formatting import format_bytes
from Solidworks.gui import theme


class SmartCadPage:
    """Back up and restore this PC's SmartCAD user settings."""

    def create_smartcad_view(self) -> ttk.Frame:
        view = ttk.Frame(self.content_frame)
        ttk.Label(view, text="SmartCAD", style="Title.TLabel").pack(anchor="w", padx=16, pady=10)

        settings_card = ttk.Frame(view, style="Card.TFrame")
        settings_card.pack(fill="x", padx=16, pady=4)
        ttk.Label(settings_card, text="Current Settings", style="CardTitle.TLabel").pack(
            anchor="w", padx=12, pady=(8, 2)
        )
        self.lbl_smartcad_desc = tk.Label(
            settings_card,
            text=(
                "Backs up the profile folder, HKCU settings and HKLM install info; "
                "restores with this PC's paths."
            ),
            bg=theme.CARD,
            fg=theme.MUTED,
            anchor="w",
            justify="left",
            wraplength=700,
        )
        self.lbl_smartcad_desc.pack(fill="x", padx=12)

        body = tk.Frame(settings_card, bg=theme.CARD)
        body.pack(fill="x", padx=12, pady=(4, 0))
        self.lbl_smartcad: dict[str, tk.Label] = {}
        for key, label in (
            ("product", "Product"),
            ("install", "Install"),
            ("data", "Data folder"),
            ("registry", "Registry"),
        ):
            row = tk.Frame(body, bg=theme.CARD)
            row.pack(fill="x", pady=1)
            tk.Label(row, text=label, bg=theme.CARD, fg=theme.TEXT, width=13, anchor="w").pack(
                side="left", anchor="n"
            )
            value = tk.Label(
                row,
                text="-",
                bg=theme.CARD,
                fg=theme.TEXT_STRONG,
                anchor="w",
                justify="left",
                wraplength=700,
            )
            value.pack(side="left", fill="x", expand=True)
            self.lbl_smartcad[key] = value

        create_row = tk.Frame(settings_card, bg=theme.CARD)
        create_row.pack(fill="x", padx=12, pady=(6, 8))
        tk.Label(create_row, text="Backup name:", bg=theme.CARD, fg=theme.TEXT, anchor="w").pack(
            side="left"
        )
        self.ent_smartcad_label = ttk.Entry(create_row)
        self.ent_smartcad_label.pack(side="left", fill="x", expand=True, padx=(6, 8))
        self.btn_smartcad_backup = ttk.Button(
            create_row,
            text="Create backup now",
            style="Primary.TButton",
            command=self.on_create_smartcad_backup,
        )
        self.btn_smartcad_backup.pack(side="left")
        ttk.Button(create_row, text="Open backup folder", command=self.on_open_smartcad_root).pack(
            side="left", padx=(8, 0)
        )
        list_card = ttk.Frame(view, style="Card.TFrame")
        list_card.pack(fill="both", expand=True, padx=16, pady=(4, 12))
        ttk.Label(list_card, text="Backups", style="CardTitle.TLabel").pack(
            anchor="w", padx=12, pady=(8, 2)
        )
        self.lbl_smartcad_hint = tk.Label(
            list_card, text="", bg=theme.CARD, fg=theme.MUTED, anchor="w", justify="left"
        )
        self.lbl_smartcad_hint.pack(fill="x", padx=12)

        buttons = tk.Frame(list_card, bg=theme.CARD)
        buttons.pack(fill="x", padx=12, pady=(4, 4))
        ttk.Button(buttons, text="Refresh", command=self.refresh_smartcad_view).pack(side="left")
        self.btn_smartcad_restore = ttk.Button(
            buttons,
            text="Restore selected",
            style="Primary.TButton",
            command=self.on_restore_smartcad_backup,
        )
        self.btn_smartcad_restore.pack(side="left", padx=(8, 0))
        ttk.Button(buttons, text="Open selected", command=self.on_open_smartcad_backup).pack(
            side="left", padx=(8, 0)
        )
        ttk.Button(
            buttons,
            text="Delete",
            style="Danger.TButton",
            command=self.on_delete_smartcad_backup,
        ).pack(side="right")

        tree_body = tk.Frame(list_card, bg=theme.CARD)
        tree_body.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        columns = ("created", "label", "product", "host", "files", "values", "size")
        self.tree_smartcad = ttk.Treeview(
            tree_body, columns=columns, show="headings", height=6, selectmode="browse"
        )
        for column, title, width, stretch, anchor in (
            ("created", "Created", 135, False, "w"),
            ("label", "Name", 145, True, "w"),
            ("product", "SmartCAD", 165, False, "w"),
            ("host", "PC", 100, False, "w"),
            ("files", "Files", 45, False, "e"),
            ("values", "Values", 55, False, "e"),
            ("size", "Size", 60, False, "e"),
        ):
            self.tree_smartcad.heading(column, text=title)
            self.tree_smartcad.column(column, width=width, stretch=stretch, anchor=anchor)
        self.tree_smartcad.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(tree_body, orient="vertical", command=self.tree_smartcad.yview)
        scroll.pack(side="right", fill="y")
        self.tree_smartcad.config(yscrollcommand=scroll.set)
        self.tree_smartcad.tag_configure(
            "standard", background="#ecfdf5", foreground=theme.ACCENT_DARK
        )
        self.tree_smartcad.bind("<Double-1>", lambda _event: self.on_open_smartcad_backup())

        self._smartcad_product: smartcad.Product | None = None
        self._smartcad_backups: list[smartcad.Backup] = []
        view.bind("<Configure>", self._on_smartcad_resize)
        return view

    def _on_smartcad_resize(self, event) -> None:
        wrap = max(320, event.width - 80)
        self.lbl_smartcad_desc.config(wraplength=wrap)
        for label in self.lbl_smartcad.values():
            label.config(wraplength=max(320, event.width - 190))

    # ------------------------------------------------------------------
    def refresh_smartcad_view(self) -> None:
        product = smartcad.current_product()
        install_ok = smartcad.is_installed()
        self._smartcad_product = product
        if product is None:
            self.lbl_smartcad["product"].config(
                text="not installed on this PC" if not install_ok else "not detected"
            )
            self.lbl_smartcad["install"].config(text="-")
            self.lbl_smartcad["data"].config(text="-")
            self.lbl_smartcad["registry"].config(text="-")
            self.btn_smartcad_backup.config(state="disabled")
        else:
            status = "installed" if product.installed else "not installed"
            self.lbl_smartcad["product"].config(text=f"{product.name} — {status}")
            self.lbl_smartcad["install"].config(
                text=str(product.install_dir) if product.install_dir else "not found"
            )
            self.lbl_smartcad["data"].config(text=str(product.data_dir))
            self.lbl_smartcad["registry"].config(text=f"HKCU\\{product.registry_key}")
            self.btn_smartcad_backup.config(state="normal" if product.data_exists else "disabled")

        root = smartcad.backup_root(self.layout.root)
        backups = smartcad.list_backups(root)
        self._smartcad_backups = backups
        standard = next((item for item in backups if item.is_team_standard), None)
        self.lbl_smartcad_hint.config(
            text=(
                f"{len(backups)} backup(s) · team standard: "
                f"{standard.label if standard else 'not set'}"
            )
        )

        tree = self.tree_smartcad
        tree.delete(*tree.get_children())
        for item in backups:
            product_name = item.product
            if product_name.startswith("SmartCAD "):
                product_name = product_name[len("SmartCAD ") :]
            tree.insert(
                "",
                "end",
                iid=str(item.path),
                tags=("standard",) if item.is_team_standard else (),
                values=(
                    ("★ " if item.is_team_standard else "") + item.display_created,
                    f"TEAM STANDARD — {item.label}" if item.is_team_standard else item.label,
                    product_name,
                    item.hostname,
                    f"{item.file_count}",
                    f"{item.value_count:,}",
                    format_bytes(item.byte_count),
                ),
            )

    # ------------------------------------------------------------------
    def on_create_smartcad_backup(self) -> None:
        label = self.ent_smartcad_label.get().strip() or "Manual backup"
        try:
            created = self.perform(
                "Backing up SmartCAD",
                lambda: smartcad.create(
                    smartcad.backup_root(self.layout.root),
                    label=label,
                    repo_root=self.layout.root,
                    on_log=lambda line: self.write_log(line, "info"),
                ),
            )
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self.write_log(f"SmartCAD backup failed: {exc}", "error")
            messagebox.showerror("SmartCAD backup failed", str(exc))
            return

        self.ent_smartcad_label.delete(0, "end")
        self.write_log(
            f"SmartCAD backup created: {created.path} "
            f"({created.file_count} files, {created.value_count:,} values)",
            "success",
        )
        self.refresh_smartcad_view()
        messagebox.showinfo(
            "SmartCAD backup complete",
            f"{created.path}\n\n"
            f"{created.file_count} files and {created.value_count:,} registry values saved.",
        )

    def _selected_smartcad_backup(self) -> smartcad.Backup | None:
        selection = self.tree_smartcad.selection()
        if not selection:
            return None
        path = selection[0]
        return next((item for item in self._smartcad_backups if str(item.path) == path), None)

    def on_open_smartcad_root(self) -> None:
        root = smartcad.backup_root(self.layout.root)
        root.mkdir(parents=True, exist_ok=True)
        self.open_path(root)

    def on_open_smartcad_backup(self) -> None:
        item = self._selected_smartcad_backup()
        if item is None:
            messagebox.showinfo("Select a backup", "Select a backup in the list first.")
            return
        self.open_path(item.path)

    def on_restore_smartcad_backup(self) -> None:
        if not smartcad.is_installed():
            self.write_log("SmartCAD is not installed; restore cancelled.", "warning")
            messagebox.showwarning(
                "SmartCAD is not installed",
                "SmartCAD was not found on this PC.\n\n"
                "Install SmartCAD first, then restore the backup.\n"
                "Restore cancelled.",
            )
            return

        item = self._selected_smartcad_backup()
        if item is None:
            messagebox.showinfo("Select a backup", "Select the backup to restore first.")
            return
        if smartcad.is_running():
            messagebox.showwarning(
                "SmartCAD is running",
                "Close SmartCAD before restoring its settings.",
            )
            return

        try:
            plan = self.perform(
                "Preparing SmartCAD restore",
                lambda: smartcad.plan_restore(item, repo_root=self.layout.root),
            )
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self.write_log(f"SmartCAD restore plan failed: {exc}", "error")
            messagebox.showerror("Cannot restore", str(exc))
            return
        if plan.empty:
            messagebox.showinfo("Nothing to restore", "This backup contains no SmartCAD settings.")
            return

        for warning in plan.warnings:
            self.write_log(f"SmartCAD restore warning: {warning}", "warning")

        prompt = (
            f"Restore {item.label}?\n\n{plan.summary()}\n\n"
            "Stored install, user-folder and repository paths are adjusted to this PC.\n"
            "PC-specific entries (recent files, dialog positions, printer binaries) are skipped.\n"
        )
        if plan.profile_renamed:
            prompt += (
                f"Active profile will be renamed to this Windows user: "
                f"{plan.source_profile} -> {plan.target_profile}.\n"
            )
        if plan.fonts_dir is not None:
            prompt += "Repository TrueType fonts (Add Fonts) will be installed automatically.\n"
        if not plan.cleanup.empty:
            preview = plan.cleanup.preview_items(limit=5, base_dir=plan.data_dir)
            lines = "\n".join(f"  - {entry}" for entry in preview)
            more = plan.cleanup.total - len(preview)
            if more > 0:
                lines += f"\n  - (+{more} more)"
            prompt += (
                f"Old/unnecessary SmartCAD leftovers to remove ({plan.cleanup.summary()}):\n"
                f"{lines}\n"
            )
        prompt += "The current settings are backed up automatically first."
        if plan.warnings:
            bullet_list = "\n".join(f"- {warning}" for warning in plan.warnings)
            prompt += f"\n\nWarnings:\n{bullet_list}"
        prompt += "\n\nContinue?"
        if not messagebox.askyesno("Restore SmartCAD settings", prompt):
            return

        safety = self.perform(
            "Backing up current SmartCAD",
            lambda: smartcad.safety_backup(self.layout.root, product=plan.product),
        )
        if safety is not None:
            self.write_log(f"Pre-restore SmartCAD backup: {safety.path}", "info")
        else:
            self.write_log(
                "Could not back up the current SmartCAD settings before restoring.",
                "warning",
            )

        try:
            report = self.perform(
                "Restoring SmartCAD",
                lambda: smartcad.execute(plan, on_log=lambda line: self.write_log(line, "info")),
            )
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self.write_log(f"SmartCAD restore failed: {exc}", "error")
            messagebox.showerror("SmartCAD restore failed", str(exc))
            self.refresh_smartcad_view()
            return

        if report.font_report is not None:
            self.write_log(f"SmartCAD fonts: {report.font_report.summary()}", "info")
        if report.admin_cleanup_skipped:
            for folder in report.admin_cleanup_skipped:
                self.write_log(
                    f"Skipped admin-protected leftover folder (requires admin): {folder}",
                    "info",
                )
            self.write_log(
                f"Optional Admin PowerShell cleanup: "
                f"{smartcad.admin_cleanup_command(report.admin_cleanup_skipped)}",
                "info",
            )
        for failure in report.failures:
            self.write_log(failure, "error")
        issues = smartcad.verify_paths(plan)
        for issue in issues[:10]:
            self.write_log(f"Missing SmartCAD path ({issue.name}): {issue.path}", "warning")
        if len(issues) > 10:
            self.write_log(f"... {len(issues) - 10} more missing SmartCAD path(s)", "warning")
        self.write_log(report.summary(), "success" if report.ok else "warning")
        self.refresh_smartcad_view()
        if report.ok:
            note = f"{report.summary()}."
            if issues:
                note += (
                    f"\n\nNote: {len(issues)} path setting(s) point to missing locations "
                    "(see System Log)."
                )
            if report.admin_cleanup_skipped:
                folder_lines = "\n".join(f"  - {path}" for path in report.admin_cleanup_skipped)
                note += (
                    "\n\nOld SmartCAD ProgramData folder(s) require administrator rights "
                    f"to remove (optional):\n{folder_lines}\n\n"
                    "Remove them now as administrator (UAC)?"
                )
                if messagebox.askyesno("SmartCAD restore complete", note):
                    removed, errors = self.perform(
                        "Removing old SmartCAD ProgramData",
                        lambda: smartcad.clean_admin_directories(
                            report.admin_cleanup_skipped,
                            on_log=lambda line: self.write_log(line, "info"),
                        ),
                    )
                    if errors:
                        for err in errors:
                            self.write_log(f"SmartCAD admin cleanup: {err}", "warning")
                        messagebox.showwarning(
                            "SmartCAD leftover cleanup",
                            f"Removed {len(removed)} folder(s); {len(errors)} error(s).\n\n"
                            + "\n".join(errors[:5]),
                        )
                    elif removed:
                        self.write_log(
                            f"Removed {len(removed)} admin-protected SmartCAD leftover folder(s).",
                            "success",
                        )
                        messagebox.showinfo(
                            "Cleanup complete",
                            f"Removed {len(removed)} old SmartCAD ProgramData folder(s).\n\n"
                            "Start SmartCAD again to use the restored settings.",
                        )
            else:
                note += "\n\nStart SmartCAD again to use the restored settings."
                messagebox.showinfo("SmartCAD restore complete", note)
        else:
            messagebox.showwarning(
                "SmartCAD restore partly failed",
                report.summary() + "\n\nSee the System Log for details.",
            )

    def on_delete_smartcad_backup(self) -> None:
        item = self._selected_smartcad_backup()
        if item is None:
            messagebox.showinfo("Select a backup", "Select the backup to delete first.")
            return
        if item.is_team_standard:
            messagebox.showwarning(
                "Team standard",
                "The team standard (SmartCAD\\backups\\standard) is managed by the project "
                "administrator and cannot be deleted here.",
            )
            return
        if not messagebox.askyesno("Delete backup", f"Delete this backup?\n\n{item.path}"):
            return
        try:
            smartcad.delete(item)
        except (smartcad.SmartCadError, OSError) as exc:
            messagebox.showerror("Cannot delete", str(exc))
            return
        self.write_log(f"SmartCAD backup deleted: {item.path}", "warning")
        self.refresh_smartcad_view()
