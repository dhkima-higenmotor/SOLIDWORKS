"""System options view — coverage of every Tools > Options section."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from Solidworks import backup as backup_module
from Solidworks import options, restore
from Solidworks.gui import navigation, theme


class OptionsPage:
    """Show which system-option sections a backup covers and how they differ."""

    def create_options_view(self) -> ttk.Frame:
        view = ttk.Frame(self.content_frame)
        ttk.Label(view, text="System Options", style="Title.TLabel").pack(
            anchor="w", padx=16, pady=10
        )

        coverage_card = ttk.Frame(view, style="Card.TFrame")
        coverage_card.pack(fill="x", padx=16, pady=4)
        ttk.Label(coverage_card, text="Coverage", style="CardTitle.TLabel").pack(
            anchor="w", padx=12, pady=(8, 2)
        )
        body = tk.Frame(coverage_card, bg=theme.CARD)
        body.pack(fill="x", padx=12, pady=(2, 4))
        self.lbl_options_summary = tk.Label(
            body,
            text="",
            bg=theme.CARD,
            fg=theme.TEXT_STRONG,
            anchor="w",
            justify="left",
            font=("TkDefaultFont", 10, "bold"),
        )
        self.lbl_options_summary.pack(fill="x")
        tk.Label(
            body,
            text=(
                "Every Tools > Options value lives in the registry below "
                "HKCU\\Software\\SolidWorks\\SOLIDWORKS <year>, so a backup contains all of them. "
                "Press 'Verify against backup' to compare section by section."
            ),
            bg=theme.CARD,
            fg=theme.MUTED,
            anchor="w",
            justify="left",
            wraplength=900,
        ).pack(fill="x", pady=(4, 0))

        buttons = tk.Frame(coverage_card, bg=theme.CARD)
        buttons.pack(fill="x", padx=12, pady=(6, 8))
        ttk.Button(buttons, text="Refresh", command=self.refresh_options_view).pack(side="left")
        ttk.Button(buttons, text="Verify against backup", command=self.on_verify_options).pack(
            side="left", padx=(8, 0)
        )
        ttk.Button(
            buttons,
            text="Back up everything",
            style="Primary.TButton",
            command=self.on_create_backup,
        ).pack(side="left", padx=(8, 0))
        ttk.Button(
            buttons, text="Restore options only…", command=self.on_goto_options_restore
        ).pack(side="left", padx=(8, 0))

        list_card = ttk.Frame(view, style="Card.TFrame")
        list_card.pack(fill="both", expand=True, padx=16, pady=(4, 12))
        ttk.Label(list_card, text="Sections", style="CardTitle.TLabel").pack(
            anchor="w", padx=12, pady=(8, 2)
        )
        tree_body = tk.Frame(list_card, bg=theme.CARD)
        tree_body.pack(fill="both", expand=True, padx=12, pady=(2, 8))
        self.tree_options = ttk.Treeview(
            tree_body, columns=("label", "section", "values", "status"), show="headings", height=12
        )
        for column, title, width, stretch, anchor in (
            ("label", "Section", 260, False, "w"),
            ("section", "Registry key", 260, False, "w"),
            ("values", "Values", 90, False, "e"),
            ("status", "Vs backup", 380, True, "w"),
        ):
            self.tree_options.heading(column, text=title)
            self.tree_options.column(column, width=width, stretch=stretch, anchor=anchor)
        self.tree_options.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(tree_body, orient="vertical", command=self.tree_options.yview)
        scroll.pack(side="right", fill="y")
        self.tree_options.config(yscrollcommand=scroll.set)
        return view

    # ------------------------------------------------------------------
    def refresh_options_view(self) -> None:
        version = self.env.sw_version
        if version is None:
            self.lbl_options_summary.config(text="No SOLIDWORKS installation found.")
            self.tree_options.delete(*self.tree_options.get_children())
            return

        groups = self.perform("Reading system options", lambda: options.live_groups(version))
        self._options_groups = groups
        sections, values = options.summary(groups)
        covered, excluded = options.split_groups(groups)
        covered_sections, covered_values = options.summary(covered)
        excluded_sections, excluded_values = options.summary(excluded)

        latest = self._options_backup()
        backup_text = "(no backup yet)"
        if latest is not None:
            stats = latest.option_stats
            backup_groups, backup_values = options.summary(
                options.tree_groups(latest.tree, latest.sw_version or version)
            )
            prefix = "Team standard" if backup_module.is_team_standard(latest) else "Latest backup"
            backup_text = (
                f"{prefix}: {latest.label} — {stats.get('groups', backup_groups)} sections, "
                f"{stats.get('values', backup_values):,} values"
            )

        self.lbl_options_summary.config(
            text=(
                f"SOLIDWORKS {version} · {sections} sections · {values:,} values in "
                f"HKCU\\Software\\SolidWorks\\SOLIDWORKS {version}\n"
                f"Covered by a default backup: {covered_sections} sections · "
                f"{covered_values:,} values  |  excluded as PC-specific: "
                f"{excluded_sections} sections · {excluded_values:,} values\n"
                f"Latest backup: {backup_text}"
            )
        )
        self._fill_options_tree(groups)

    def _fill_options_tree(
        self,
        groups,
        stats: dict[str, dict[str, int]] | None = None,
        backup_sections: set[str] | None = None,
    ) -> None:
        self.tree_options.delete(*self.tree_options.get_children())
        known = backup_sections if backup_sections is not None else set()
        for group in groups:
            status = "-"
            if options.is_excluded_section(group.name):
                status = "excluded (PC-specific)"
            elif stats is not None:
                if group.name not in known:
                    status = "not in backup"
                else:
                    counts = stats.get(group.name, {"create": 0, "update": 0, "same": 0})
                    changes = counts.get("create", 0) + counts.get("update", 0)
                    status = f"{changes} value(s) differ" if changes else "same"
            self.tree_options.insert(
                "",
                "end",
                iid=group.name,
                values=(group.label, group.name, f"{group.values:,}", status),
            )

    def on_verify_options(self) -> None:
        version = self.env.sw_version
        if version is None:
            messagebox.showerror("Cannot verify", "No SOLIDWORKS installation found.")
            return
        backup = self._options_backup()
        if backup is None:
            messagebox.showinfo("No backup", "Create a backup first.")
            return
        try:
            plan = self.perform(
                "Comparing system options",
                lambda: restore.plan_restore(backup, self.env, scope=restore.SCOPE_OPTIONS),
            )
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self.write_log(f"Options comparison failed: {exc}", "error")
            messagebox.showerror("Comparison failed", str(exc))
            return

        stats = options.plan_groups(plan, version)
        groups = getattr(self, "_options_groups", None) or options.live_groups(version)
        backup_sections = {
            group.name for group in options.tree_groups(backup.tree, backup.sw_version or version)
        }
        self._fill_options_tree(groups, stats, backup_sections)
        counts = plan.counts()
        self.write_log(
            f"System options vs '{backup.label}': add {counts['create']}, "
            f"change {counts['update']}, same {counts['same']}",
            "info",
        )
        messagebox.showinfo(
            "System options",
            f"{plan.summary()}\n\nRestore from the Restore page with scope 'System options only'.",
        )

    def _options_backup(self):
        if self.selected_backup is not None:
            return self.selected_backup
        return self.backups[0] if self.backups else None

    def on_goto_options_restore(self) -> None:
        self.switch_view(navigation.VIEW_RESTORE)
        with_scope = getattr(self, "cb_scope", None)
        if with_scope is not None:
            with_scope.current(1)  # System options only
            backup = self._options_backup()
            if backup is not None and not self.cb_backup.get():
                index = next(
                    (i for i, item in enumerate(self.backups) if item.path == backup.path), 0
                )
                self.cb_backup.current(index)
            if self.selected_backup is not None:
                self._rebuild_plan()
            else:
                self.write_log("Choose a backup and press Load to continue.", "info")
