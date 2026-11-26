"""Backup view."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from Solidworks import backup as backup_module
from Solidworks.gui import navigation, theme
from Solidworks.settings import STANDARD_FILE


class BackupPage:
    """Back up the current settings into a sub-directory."""

    def create_backup_view(self) -> ttk.Frame:
        view = ttk.Frame(self.content_frame)
        ttk.Label(view, text="Backup", style="Title.TLabel").pack(anchor="w", padx=16, pady=10)

        # --- create a backup --------------------------------------------
        make_card = ttk.Frame(view, style="Card.TFrame")
        make_card.pack(fill="x", padx=16, pady=4)
        ttk.Label(make_card, text="Create a Backup", style="CardTitle.TLabel").pack(
            anchor="w", padx=12, pady=(8, 2)
        )
        ttk.Label(
            make_card,
            text=(
                "Saves this PC's entire SOLIDWORKS user settings into backups\\ under the "
                "repository.\nWhen restoring on another PC, install paths, user folders and "
                "version differences are adjusted automatically."
            ),
            style="CardSub.TLabel",
            justify="left",
        ).pack(anchor="w", padx=12, pady=(0, 4))

        form = tk.Frame(make_card, bg=theme.CARD)
        form.pack(fill="x", padx=12, pady=(2, 6))
        tk.Label(
            form, text="Backup name:", bg=theme.CARD, fg=theme.TEXT, width=13, anchor="w"
        ).pack(side="left")
        self.ent_backup_label = ttk.Entry(form)
        self.ent_backup_label.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.var_exclude_volatile = tk.BooleanVar(value=True)
        tk.Checkbutton(
            form,
            text="Exclude PC-specific entries (recent files, licenses, ...)",
            variable=self.var_exclude_volatile,
            bg=theme.CARD,
            fg=theme.TEXT,
            selectcolor=theme.CARD,
            activebackground=theme.CARD,
            activeforeground=theme.TEXT,
            highlightbackground=theme.CARD,
            highlightcolor=theme.CARD,
            font=("TkDefaultFont", 9),
            bd=0,
            padx=6,
        ).pack(side="left")

        make_buttons = tk.Frame(make_card, bg=theme.CARD)
        make_buttons.pack(fill="x", padx=12, pady=(0, 8))
        ttk.Button(
            make_buttons,
            text="Create backup now",
            style="Primary.TButton",
            command=self.on_create_backup,
        ).pack(side="left")
        ttk.Button(make_buttons, text="Open backup folder", command=self.on_open_backup_root).pack(
            side="left", padx=(8, 0)
        )

        # --- backup list ------------------------------------------------
        list_card = ttk.Frame(view, style="Card.TFrame")
        list_card.pack(fill="both", expand=True, padx=16, pady=4)
        ttk.Label(list_card, text="Backups", style="CardTitle.TLabel").pack(
            anchor="w", padx=12, pady=(8, 2)
        )

        tree_body = tk.Frame(list_card, bg=theme.CARD)
        tree_body.pack(fill="both", expand=True, padx=12, pady=(2, 4))
        columns = ("created", "label", "version", "host", "values", "folder")
        self.tree_backups = ttk.Treeview(
            tree_body, columns=columns, show="headings", height=7, selectmode="browse"
        )
        for column, title, width, anchor in (
            ("created", "Created", 150, "w"),
            ("label", "Name", 190, "w"),
            ("version", "SOLIDWORKS", 90, "center"),
            ("host", "PC", 120, "w"),
            ("values", "Values", 80, "e"),
            ("folder", "Folder", 260, "w"),
        ):
            self.tree_backups.heading(column, text=title)
            self.tree_backups.column(
                column, width=width, anchor=anchor, stretch=(column == "folder")
            )
        self.tree_backups.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(tree_body, orient="vertical", command=self.tree_backups.yview)
        scrollbar.pack(side="right", fill="y")
        self.tree_backups.config(yscrollcommand=scrollbar.set)
        self.tree_backups.bind("<Double-1>", lambda _event: self.on_open_selected_backup())

        list_buttons = tk.Frame(list_card, bg=theme.CARD)
        list_buttons.pack(fill="x", padx=12, pady=(0, 8))
        ttk.Button(list_buttons, text="Refresh", command=self.refresh_backup_list).pack(side="left")
        ttk.Button(list_buttons, text="Open selected", command=self.on_open_selected_backup).pack(
            side="left", padx=(8, 0)
        )
        ttk.Button(
            list_buttons,
            text="Go to restore",
            command=lambda: self.switch_view(navigation.VIEW_RESTORE),
        ).pack(side="left", padx=(8, 0))
        ttk.Button(
            list_buttons,
            text="Set as team standard",
            command=self.on_promote_standard,
        ).pack(side="left", padx=(8, 0))
        ttk.Button(
            list_buttons, text="Delete", style="Danger.TButton", command=self.on_delete_backup
        ).pack(side="right")
        return view

    # ------------------------------------------------------------------
    def refresh_backup_list(self) -> None:
        self.backups = backup_module.list_backups(backup_module.backup_root(self.layout.root))
        self.tree_backups.delete(*self.tree_backups.get_children())
        self.tree_backups.tag_configure(
            "standard", background="#ecfdf5", foreground=theme.ACCENT_DARK
        )
        for item in self.backups:
            standard = backup_module.is_team_standard(item)
            self.tree_backups.insert(
                "",
                "end",
                iid=str(item.path),
                tags=("standard",) if standard else (),
                values=(
                    "★ " + item.created[:19].replace("T", " ")
                    if standard
                    else item.created[:19].replace("T", " "),
                    f"TEAM STANDARD — {item.label}" if standard else item.label,
                    item.sw_version or "-",
                    item.environment.hostname,
                    f"{item.value_count:,}",
                    str(item.path),
                ),
            )
        self.refresh_dashboard()

    def _selected_backup(self):
        selection = self.tree_backups.selection()
        if not selection:
            return None
        path = selection[0]
        return next((item for item in self.backups if str(item.path) == path), None)

    def on_create_backup(self) -> None:
        label = self.ent_backup_label.get().strip() or "Manual backup"
        include_volatile = not self.var_exclude_volatile.get()
        try:
            created = self.perform(
                "Backing up",
                lambda: backup_module.create(
                    backup_module.backup_root(self.layout.root),
                    self.env,
                    label=label,
                    include_volatile=include_volatile,
                    standard_file=STANDARD_FILE,
                ),
            )
        except Exception as exc:  # noqa: BLE001 - shown to the user as-is
            self.write_log(f"Backup failed: {exc}", "error")
            messagebox.showerror("Backup failed", str(exc))
            return

        self.ent_backup_label.delete(0, "end")
        self.write_log(
            f"Backup created: {created.path} ({created.value_count:,} values)", "success"
        )
        self.refresh_backup_list()
        messagebox.showinfo(
            "Backup complete",
            f"Backup folder:\n{created.path}\n\n{created.value_count:,} values saved.",
        )

    def on_open_backup_root(self) -> None:
        root = backup_module.backup_root(self.layout.root)
        root.mkdir(parents=True, exist_ok=True)
        self.open_path(root)

    def on_open_selected_backup(self) -> None:
        selected = self._selected_backup()
        if selected is None:
            messagebox.showinfo("Select a backup", "Select a backup in the list first.")
            return
        self.open_path(selected.path)

    def on_delete_backup(self) -> None:
        selected = self._selected_backup()
        if selected is None:
            messagebox.showinfo("Select a backup", "Select the backup to delete first.")
            return
        if backup_module.is_team_standard(selected):
            messagebox.showwarning(
                "Team standard",
                "The team standard (backups\\standard) cannot be deleted.\n"
                "Replace it with another backup instead.",
            )
            return
        if not messagebox.askyesno("Delete backup", f"Delete this backup?\n\n{selected.path}"):
            return
        try:
            backup_module.delete(selected)
        except backup_module.BackupError as exc:
            messagebox.showerror("Cannot delete", str(exc))
            return
        self.write_log(f"Backup deleted: {selected.path}", "warning")
        self.refresh_backup_list()

    def on_promote_standard(self) -> None:
        """Copy the selected backup into ``backups/standard`` (team standard)."""
        selected = self._selected_backup()
        if selected is None:
            messagebox.showinfo("Select a backup", "Select the backup to promote first.")
            return
        if backup_module.is_team_standard(selected):
            messagebox.showinfo("Team standard", "This backup is already the team standard.")
            return
        if not messagebox.askyesno(
            "Set as team standard",
            f"Copy this backup to backups\\standard?\n\n{selected.path}\n\n"
            "That folder is tracked by git, so commit it afterwards to share the "
            "standard with the team.\n\nContinue?",
        ):
            return
        try:
            promoted = self.perform(
                "Setting team standard",
                lambda: backup_module.promote_standard(selected, self.layout.root),
            )
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self.write_log(f"Set as team standard failed: {exc}", "error")
            messagebox.showerror("Failed", str(exc))
            return
        self.write_log(
            f"Team standard updated from {selected.path.name} -> {promoted.path}", "success"
        )
        self.refresh_backup_list()
        messagebox.showinfo(
            "Team standard updated",
            f"backups\\standard now contains {promoted.value_count:,} values.\n\n"
            "Commit backups/standard/ to share it with the team.",
        )
