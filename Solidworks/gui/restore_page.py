"""Restore view — automatic path adjustment, preview and execution."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from Solidworks import backup as backup_module
from Solidworks import restore, suggest
from Solidworks.gui import theme
from Solidworks.gui.edit_path_dialog import ask_target_path
from Solidworks.gui.suggest_dialog import ask_suggestions
from Solidworks.remap import PathRule, build_rules

MAX_PREVIEW_LINES = 400

SCOPE_ALL_LABEL = "All settings"
SCOPE_OPTIONS_LABEL = "System options only"


class RestorePage:
    """Restore a backup onto this PC."""

    def create_restore_view(self) -> ttk.Frame:
        view = ttk.Frame(self.content_frame)
        ttk.Label(view, text="Restore", style="Title.TLabel").pack(anchor="w", padx=16, pady=10)

        # --- select a backup --------------------------------------------
        pick_card = ttk.Frame(view, style="Card.TFrame")
        pick_card.pack(fill="x", padx=16, pady=4)
        ttk.Label(pick_card, text="Select Backup", style="CardTitle.TLabel").pack(
            anchor="w", padx=12, pady=(8, 2)
        )
        pick_row = tk.Frame(pick_card, bg=theme.CARD)
        pick_row.pack(fill="x", padx=12, pady=(2, 4))
        self.cb_backup = ttk.Combobox(pick_row, state="readonly", width=46)
        self.cb_backup.pack(side="left", fill="x", expand=True)
        ttk.Button(
            pick_row, text="Load", style="Primary.TButton", command=self.on_load_backup
        ).pack(side="left", padx=(8, 0))
        self.lbl_team_badge = tk.Label(
            pick_row,
            text="★ TEAM STANDARD",
            bg=theme.ACCENT,
            fg="#ffffff",
            padx=10,
            pady=3,
            font=("TkDefaultFont", 9, "bold"),
        )
        self.cb_backup.bind("<<ComboboxSelected>>", lambda _event: self._update_team_badge())

        scope_row = tk.Frame(pick_card, bg=theme.CARD)
        scope_row.pack(fill="x", padx=12, pady=(0, 4))
        tk.Label(scope_row, text="Scope:", bg=theme.CARD, fg=theme.TEXT, width=13, anchor="w").pack(
            side="left"
        )
        self.cb_scope = ttk.Combobox(
            scope_row,
            state="readonly",
            width=28,
            values=[SCOPE_ALL_LABEL, SCOPE_OPTIONS_LABEL],
        )
        self.cb_scope.current(0)
        self.cb_scope.pack(side="left")
        self.cb_scope.bind("<<ComboboxSelected>>", lambda _event: self._on_scope_changed())
        tk.Label(
            scope_row,
            text="System options only restores the Tools > Options tree.",
            bg=theme.CARD,
            fg=theme.MUTED,
        ).pack(side="left", padx=(10, 0))

        fix_row = tk.Frame(pick_card, bg=theme.CARD)
        fix_row.pack(fill="x", padx=12, pady=(0, 4))
        self.var_fix_paths = tk.BooleanVar(value=True)
        tk.Checkbutton(
            fix_row,
            text="Auto-fix missing paths (search this PC for the right folder)",
            variable=self.var_fix_paths,
            command=self._on_fix_option_changed,
            bg=theme.CARD,
            fg=theme.TEXT,
            selectcolor=theme.CARD,
            activebackground=theme.CARD,
            activeforeground=theme.TEXT,
            highlightbackground=theme.CARD,
            highlightcolor=theme.CARD,
            font=("TkDefaultFont", 9),
            bd=0,
            padx=0,
        ).pack(side="left")
        tk.Label(
            fix_row,
            text="Paths are validated after the restore either way.",
            bg=theme.CARD,
            fg=theme.MUTED,
        ).pack(side="left", padx=(10, 0))
        self.lbl_restore_info = tk.Label(
            pick_card, text="", bg=theme.CARD, fg=theme.MUTED, anchor="w", justify="left"
        )
        self.lbl_restore_info.pack(fill="x", padx=12, pady=(0, 8))

        # --- path adjustment --------------------------------------------
        rule_card = ttk.Frame(view, style="Card.TFrame")
        rule_card.pack(fill="both", expand=True, padx=16, pady=4)
        ttk.Label(rule_card, text="Path Adjustment", style="CardTitle.TLabel").pack(
            anchor="w", padx=12, pady=(8, 2)
        )
        ttk.Label(
            rule_card,
            text=(
                "Paths from the backed-up PC are converted to this PC automatically. "
                "Double-click a row to change the target path."
            ),
            style="CardSub.TLabel",
        ).pack(anchor="w", padx=12, pady=(0, 4))
        rule_body = tk.Frame(rule_card, bg=theme.CARD)
        rule_body.pack(fill="both", expand=True, padx=12, pady=(2, 4))
        self.tree_rules = ttk.Treeview(
            rule_body, columns=("source", "target", "status"), show="headings", height=5
        )
        for column, title, width, stretch in (
            ("source", "Source (backup PC)", 300, True),
            ("target", "Target (this PC)", 300, True),
            ("status", "Status", 80, False),
        ):
            self.tree_rules.heading(column, text=title)
            self.tree_rules.column(column, width=width, stretch=stretch, anchor="w")
        self.tree_rules.pack(side="left", fill="both", expand=True)
        rule_scroll = ttk.Scrollbar(rule_body, orient="vertical", command=self.tree_rules.yview)
        rule_scroll.pack(side="right", fill="y")
        self.tree_rules.config(yscrollcommand=rule_scroll.set)
        self.tree_rules.bind("<Double-1>", self.on_edit_rule)

        rule_buttons = tk.Frame(rule_card, bg=theme.CARD)
        rule_buttons.pack(fill="x", padx=12, pady=(0, 8))
        ttk.Button(rule_buttons, text="Re-run auto detection", command=self.on_auto_detect).pack(
            side="left"
        )
        ttk.Button(rule_buttons, text="Edit target path", command=self.on_edit_rule).pack(
            side="left", padx=(8, 0)
        )
        ttk.Button(
            rule_buttons,
            text="Find and Edit target path automatically",
            command=self.on_find_paths,
        ).pack(side="left", padx=(8, 0))

        # --- preview ----------------------------------------------------
        preview_card = ttk.Frame(view, style="Card.TFrame")
        preview_card.pack(fill="both", expand=True, padx=16, pady=(4, 12))
        ttk.Label(preview_card, text="Preview", style="CardTitle.TLabel").pack(
            anchor="w", padx=12, pady=(8, 2)
        )
        self.lbl_plan_summary = tk.Label(
            preview_card,
            text="Load a backup to begin.",
            bg=theme.CARD,
            fg=theme.TEXT_STRONG,
            anchor="w",
            font=("TkDefaultFont", 10, "bold"),
        )
        self.lbl_plan_summary.pack(fill="x", padx=12)

        preview_body = tk.Frame(preview_card, bg=theme.CARD)
        preview_body.pack(fill="both", expand=True, padx=12, pady=(4, 4))
        self.txt_preview = tk.Text(
            preview_body,
            height=9,
            bg="#f9fafb",
            fg=theme.TEXT,
            font="TkDefaultFont",
            relief="flat",
            highlightthickness=1,
            highlightbackground=theme.BORDER,
            highlightcolor=theme.ACCENT,
            state="disabled",
            wrap="word",
        )
        self.txt_preview.pack(side="left", fill="both", expand=True)
        preview_scroll = ttk.Scrollbar(
            preview_body, orient="vertical", command=self.txt_preview.yview
        )
        preview_scroll.pack(side="right", fill="y")
        self.txt_preview.config(yscrollcommand=preview_scroll.set)

        preview_buttons = tk.Frame(preview_card, bg=theme.CARD)
        preview_buttons.pack(fill="x", padx=12, pady=(0, 8))
        ttk.Button(preview_buttons, text="Preview again", command=self.on_preview).pack(side="left")
        ttk.Button(
            preview_buttons,
            text="Run restore",
            style="Primary.TButton",
            command=self.on_execute_restore,
        ).pack(side="left", padx=(8, 0))
        return view

    # ------------------------------------------------------------------
    def refresh_restore_view(self) -> None:
        self.cb_backup["values"] = [self._backup_label(item) for item in self.backups]
        if self.backups and not self.cb_backup.get():
            self.cb_backup.current(0)
        self._update_team_badge()
        if self.selected_backup is None:
            self._set_preview_text("Select a backup and press [Load].")
            self.lbl_plan_summary.config(text="Load a backup to begin.")

    def _backup_label(self, item: backup_module.Backup) -> str:
        stamp = item.created[:19].replace("T", " ")
        if backup_module.is_team_standard(item):
            return f"★ TEAM STANDARD — {stamp} | {item.label}"
        return f"{stamp} | {item.label} | {item.path.name}"

    def _selected_list_backup(self) -> backup_module.Backup | None:
        index = self.cb_backup.current()
        if 0 <= index < len(self.backups):
            return self.backups[index]
        return None

    def _update_team_badge(self) -> None:
        item = self._selected_list_backup()
        if item is not None and backup_module.is_team_standard(item):
            self.lbl_team_badge.pack(side="left", padx=(8, 0))
        else:
            self.lbl_team_badge.pack_forget()

    def _set_preview_text(self, text: str) -> None:
        self.txt_preview.config(state="normal")
        self.txt_preview.delete("1.0", "end")
        self.txt_preview.insert("1.0", text)
        self.txt_preview.config(state="disabled")

    def _scope_value(self) -> str:
        return restore.SCOPE_OPTIONS if self.cb_scope.current() == 1 else restore.SCOPE_ALL

    def _on_scope_changed(self) -> None:
        self.write_log(f"Restore scope: {self.cb_scope.get()}", "info")
        if self.selected_backup is not None:
            self._rebuild_plan()

    def _on_fix_option_changed(self) -> None:
        state = "on" if self.var_fix_paths.get() else "off"
        self.write_log(f"Auto-fix missing paths: {state}", "info")
        if self.selected_backup is not None:
            self._rebuild_plan()

    def on_load_backup(self) -> None:
        index = self.cb_backup.current()
        if index < 0 or index >= len(self.backups):
            messagebox.showinfo("Select a backup", "Select a backup first.")
            return
        self.selected_backup = self.backups[index]
        self.overrides.clear()
        self.extra_rules.clear()
        if backup_module.is_team_standard(self.selected_backup):
            self.write_log(
                f"Team standard loaded: {self.selected_backup.path} ({self.selected_backup.label})",
                "success",
            )
        else:
            self.write_log(f"Backup loaded: {self.selected_backup.path}", "info")
        self._rebuild_plan()

    def _current_rules(self) -> list[PathRule]:
        """Detected roots plus any custom mapping added by the user."""
        if self.selected_backup is None:
            return []
        rules = build_rules(self.selected_backup.environment, self.env, self.overrides)
        for rule in self.extra_rules:
            rules.append(
                PathRule(
                    rule.kind,
                    rule.label,
                    rule.source,
                    self.overrides.get(rule.source, rule.target),
                )
            )
        return rules

    def _set_target(self, source: str, target: str) -> None:
        """Route an edited mapping to the custom rule list or the overrides."""
        for index, rule in enumerate(self.extra_rules):
            if rule.source == source:
                self.extra_rules[index] = PathRule(rule.kind, rule.label, source, target)
                self.overrides.pop(source, None)
                return
        self.overrides[source] = target

    def _rebuild_plan(self) -> None:
        if self.selected_backup is None:
            return
        try:
            self.plan = self.perform(
                "Building restore plan",
                lambda: restore.plan_restore(
                    self.selected_backup,
                    self.env,
                    rules=self._current_rules(),
                    include_same=True,
                    scope=self._scope_value(),
                    fix_paths=bool(self.var_fix_paths.get()),
                ),
            )
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self.plan = None
            self.write_log(f"Restore plan failed: {exc}", "error")
            messagebox.showerror("Restore plan failed", str(exc))
            return
        self._refresh_plan_widgets()

    def _refresh_plan_widgets(self) -> None:
        backup = self.selected_backup
        if backup is None or self.plan is None:
            return
        source_env = backup.environment
        heading = "Team standard" if backup_module.is_team_standard(backup) else "Backup"
        self.lbl_restore_info.config(
            text=(
                f"{heading}: {backup.created[:19].replace('T', ' ')} · {backup.label} · "
                f"{source_env.hostname} ({source_env.user}) · "
                f"SOLIDWORKS {backup.sw_version or '-'} -> "
                f"this PC SOLIDWORKS {self.env.sw_version or '-'} · "
                f"scope: {self.cb_scope.get()}"
            )
        )

        self.tree_rules.delete(*self.tree_rules.get_children())
        seen_rows: set[str] = set()
        for rule in self.plan.rules:
            if rule.source in seen_rows:
                continue
            seen_rows.add(rule.source)
            status = "Adjusted" if rule.active else "Same"
            self.tree_rules.insert(
                "", "end", iid=rule.source, values=(rule.source, rule.target, status)
            )

        summary = self.plan.summary()
        if self.plan.version_note():
            summary = f"{summary}  |  {self.plan.version_note()}"
        if self.plan.skipped_versions:
            summary = f"{summary}  |  {self.plan.skipped_note()}"
        self.lbl_plan_summary.config(text=summary)

        lines: list[str] = []
        for op in self.plan.changes[:MAX_PREVIEW_LINES]:
            lines.append(f"[{op.label}] {op.key}\\{op.name}")
            lines.append(f"    from: {op.display_old}")
            lines.append(f"    to:   {op.display_new}")
        if len(self.plan.changes) > MAX_PREVIEW_LINES:
            lines.append(f"... {len(self.plan.changes) - MAX_PREVIEW_LINES} more")

        if self.plan.unresolved:
            lines.append("")
            lines.append(
                "[Needs review] paths that could not be adjusted — set the target manually"
            )
            for item in self.plan.unresolved:
                lines.append(f"    {item.path}   ({item.name})")
        if self.plan.missing:
            lines.append("")
            lines.append("[Missing target] converted, but the path does not exist on this PC")
            for item in self.plan.missing:
                lines.append(f"    {item.path}   ({item.name})")
        if self.plan.auto_fixes:
            lines.append("")
            lines.append("[Auto-fixed] folder paths replaced with locations found on this PC")
            for fix in self.plan.auto_fixes[:30]:
                lines.append(f"    {fix.old}  ->  {fix.new}   ({fix.name})")
            if len(self.plan.auto_fixes) > 30:
                lines.append(f"    ... {len(self.plan.auto_fixes) - 30} more")
        if not lines:
            lines.append("Nothing to change. This PC already matches the backup.")
        self._set_preview_text("\n".join(lines))

    def on_preview(self) -> None:
        if self.selected_backup is None:
            messagebox.showinfo("Select a backup", "Load a backup first.")
            return
        self._rebuild_plan()
        self.write_log(f"Restore plan: {self.plan.summary() if self.plan else '-'}", "info")

    def verify_path_settings(self) -> None:
        """Confirm that the path settings written by the restore really exist."""
        if self.plan is None:
            return
        issues = restore.verify_paths(self.plan)
        if not issues:
            self.write_log(
                "Path check: every path setting points to an existing location.", "success"
            )
            messagebox.showinfo("Path check", "All path settings are valid.")
            return

        self.write_log(f"Path check: {len(issues)} path(s) still missing.", "warning")
        for issue in issues[:15]:
            self.write_log(f"   {issue.name}: {issue.path}", "warning")
        messagebox.showwarning(
            "Path check",
            f"{len(issues)} path setting(s) still point to a missing location.\n\n"
            + "\n".join(f"{issue.name}: {issue.path}" for issue in issues[:8])
            + "\n\nUse 'Find and Edit target path automatically' or edit the path manually.",
        )

    def on_auto_detect(self) -> None:
        if self.selected_backup is None:
            messagebox.showinfo("Select a backup", "Load a backup first.")
            return
        self.overrides.clear()
        self.extra_rules.clear()
        self._rebuild_plan()
        self.write_log("Paths re-detected and the plan recalculated.", "info")

    def on_edit_rule(self, event=None) -> None:
        item_id = None
        if event is not None and getattr(event, "y", None) is not None:
            row = self.tree_rules.identify_row(event.y)
            item_id = row or None
        if item_id is None:
            selection = self.tree_rules.selection()
            item_id = selection[0] if selection else None
        if item_id is None:
            messagebox.showinfo("Select a path", "Select a path row to edit.")
            return

        values = self.tree_rules.item(item_id, "values")
        source, target = str(values[0]), str(values[1])
        new_target = ask_target_path(self, source=source, current=target)
        if not new_target:
            return
        self._set_target(source, new_target.strip())
        self._rebuild_plan()
        self.write_log(f"Path changed: {source} -> {new_target}", "info")

    def on_find_paths(self) -> None:
        """Scan this PC for candidate targets and let the user pick the ones to apply."""
        if self.selected_backup is None or self.plan is None:
            messagebox.showinfo("Select a backup", "Load a backup first.")
            return
        try:
            suggestions = self.perform(
                "Searching target paths",
                lambda: suggest.find_suggestions(self.plan, self.env),
            )
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self.write_log(f"Path search failed: {exc}", "error")
            messagebox.showerror("Path search failed", str(exc))
            return

        if not suggestions:
            self.write_log("Automatic path search found no candidates.", "info")
            messagebox.showinfo(
                "No candidates",
                "Every target path already resolves, or no matching folder was found "
                "on this PC.\n\nUse 'Edit target path' to type a path manually.",
            )
            return

        chosen = ask_suggestions(self, suggestions)
        if not chosen:
            self.write_log("Automatic path search cancelled.", "info")
            return
        for suggestion in chosen:
            self._set_target(suggestion.source, suggestion.proposed)
        self._rebuild_plan()
        self.write_log(
            f"Applied {len(chosen)} suggested path(s) out of {len(suggestions)} candidate(s).",
            "success",
        )

    def on_execute_restore(self) -> None:
        if self.selected_backup is None or self.plan is None:
            messagebox.showinfo("Select a backup", "Load a backup and review the preview first.")
            return
        counts = self.plan.counts()
        if counts["create"] + counts["update"] == 0:
            messagebox.showinfo("Nothing to change", "This PC already matches the backup.")
            return

        question = (
            f"Backup: {self.selected_backup.label}\n\n"
            f"Apply {counts['create']} addition(s) and {counts['update']} change(s) "
            "to this PC's registry.\n"
            "The current settings are backed up automatically first.\n\nContinue?"
        )
        if self.plan.has_warnings:
            question += (
                f"\n\n⚠ {len(self.plan.unresolved)} path(s) need review and "
                f"{len(self.plan.missing)} target path(s) are missing."
            )
        if not messagebox.askyesno("Run restore", question):
            return
        if not self._security_note():
            return

        try:
            safety = self.perform(
                "Pre-restore backup",
                lambda: backup_module.create(
                    backup_module.backup_root(self.layout.root),
                    self.env,
                    label="Pre-restore backup",
                ),
            )
            self.write_log(f"Pre-restore backup: {safety.path}", "info")
            result = self.perform("Restoring", lambda: restore.execute(self.plan))
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self.write_log(f"Restore failed: {exc}", "error")
            messagebox.showerror("Restore failed", str(exc))
            return

        if result.failed:
            self.write_log(
                f"Restore finished ({result.written} written), {result.failed} failed: "
                f"{result.errors[:3]}",
                "warning",
            )
            messagebox.showwarning(
                "Restore partly failed",
                f"{result.written} written, {result.failed} failed\n\n"
                + "\n".join(result.errors[:5]),
            )
        else:
            self.write_log(f"Restore finished: {result.written} written", "success")
            messagebox.showinfo(
                "Restore complete",
                f"{result.written} entries applied.\n\nRestart SOLIDWORKS to pick them up.",
            )

        self.refresh_all()
        self.write_log("Restore finished; verifying path settings.", "info")
        self.verify_path_settings()
