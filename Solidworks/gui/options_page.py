"""System options view — coverage of every Tools > Options section."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from Solidworks import backup as backup_module
from Solidworks import options, restore
from Solidworks.gui import theme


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

        version_row = tk.Frame(body, bg=theme.CARD)
        version_row.pack(fill="x", pady=(0, 4))
        tk.Label(
            version_row, text="Version:", bg=theme.CARD, fg=theme.TEXT, width=13, anchor="w"
        ).pack(side="left")
        self.cb_options_version = ttk.Combobox(version_row, state="readonly", width=10)
        self.cb_options_version.pack(side="left")
        self.cb_options_version.bind(
            "<<ComboboxSelected>>", lambda _event: self.refresh_options_view()
        )
        self.lbl_options_versions = tk.Label(
            version_row, text="", bg=theme.CARD, fg=theme.MUTED, anchor="w"
        )
        self.lbl_options_versions.pack(side="left", padx=(10, 0))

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
        tk.Label(
            buttons,
            text="Read-only view: back up and restore from the Backup / Restore pages.",
            bg=theme.CARD,
            fg=theme.MUTED,
        ).pack(side="left", padx=(12, 0))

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
    def _available_versions(self) -> list[int]:
        versions = options.live_versions()
        if not versions and self.env.sw_version is not None:
            versions = [self.env.sw_version]
        return versions

    def _selected_version(self) -> int | None:
        versions = getattr(self, "_option_versions", [])
        index = self.cb_options_version.current()
        if 0 <= index < len(versions):
            return versions[index]
        return self.env.sw_version

    def _sync_version_choices(self) -> list[int]:
        versions = self._available_versions()
        self._option_versions = versions
        labels = [str(year) for year in versions]
        if list(self.cb_options_version["values"]) != labels:
            self.cb_options_version["values"] = labels
            preferred = self.env.sw_version if self.env.sw_version in versions else None
            index = versions.index(preferred) if preferred in versions else len(versions) - 1
            self.cb_options_version.current(max(index, 0))
        return versions

    def refresh_options_view(self) -> None:
        versions = self._sync_version_choices()
        if versions:
            self.lbl_options_versions.config(
                text=(
                    f"{len(versions)} version(s) on this PC"
                    if len(versions) > 1
                    else "single version on this PC"
                )
            )
        version = self._selected_version()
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
            backup_groups, backup_values = options.summary(
                options.tree_groups(latest.tree, version)
            )
            prefix = "Team standard" if backup_module.is_team_standard(latest) else "Latest backup"
            backup_text = (
                f"{prefix}: {latest.label} — {backup_groups} sections, "
                f"{backup_values:,} values (SOLIDWORKS {version})"
            )

        self.lbl_options_summary.config(
            text=(
                f"SOLIDWORKS {version} · {sections} sections · {values:,} values in "
                f"HKCU\\Software\\SolidWorks\\SOLIDWORKS {version}\n"
                f"Covered by a default backup: {covered_sections} sections · "
                f"{covered_values:,} values  |  excluded as PC-specific: "
                f"{excluded_sections} sections · {excluded_values:,} values\n"
                f"{backup_text}"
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
        version = self._selected_version()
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
        backup_sections = {group.name for group in options.tree_groups(backup.tree, version)}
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
