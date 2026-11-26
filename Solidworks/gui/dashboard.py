"""Dashboard view."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from Solidworks import backup as backup_module
from Solidworks.gui import navigation, theme
from Solidworks.gui.about import create_about_view


class DashboardPage:
    """Summary of this system, the standard definition and the latest backup."""

    def create_dashboard_view(self) -> ttk.Frame:
        view = ttk.Frame(self.content_frame)
        ttk.Label(view, text="Dashboard", style="Title.TLabel").pack(anchor="w", padx=16, pady=10)

        self.lbl_dash: dict[str, tk.Label] = {}

        # --- current system --------------------------------------------
        system_card = ttk.Frame(view, style="Card.TFrame")
        system_card.pack(fill="x", padx=16, pady=4)
        ttk.Label(system_card, text="Current System", style="CardTitle.TLabel").pack(
            anchor="w", padx=12, pady=(8, 2)
        )
        system_body = tk.Frame(system_card, bg=theme.CARD)
        system_body.pack(fill="x", padx=12, pady=(2, 8))
        for key, label in (
            ("solidworks", "SOLIDWORKS:"),
            ("install", "Install path:"),
            ("repo", "Repository:"),
            ("programdata", "ProgramData:"),
            ("user", "User:"),
        ):
            row = tk.Frame(system_body, bg=theme.CARD)
            row.pack(fill="x", pady=1)
            tk.Label(row, text=label, bg=theme.CARD, fg=theme.TEXT, width=15, anchor="w").pack(
                side="left"
            )
            value = tk.Label(row, text="", bg=theme.CARD, fg=theme.TEXT_STRONG, anchor="w")
            value.pack(side="left", fill="x", expand=True)
            self.lbl_dash[key] = value

        # --- standard definition ---------------------------------------
        standard_card = ttk.Frame(view, style="Card.TFrame")
        standard_card.pack(fill="x", padx=16, pady=4)
        ttk.Label(standard_card, text="Standard Definition", style="CardTitle.TLabel").pack(
            anchor="w", padx=12, pady=(8, 2)
        )
        standard_body = tk.Frame(standard_card, bg=theme.CARD)
        standard_body.pack(fill="x", padx=12, pady=(2, 4))
        self.lbl_dash_standard = tk.Label(
            standard_body, text="", bg=theme.CARD, fg=theme.TEXT, justify="left", anchor="w"
        )
        self.lbl_dash_standard.pack(fill="x")

        standard_buttons = tk.Frame(standard_card, bg=theme.CARD)
        standard_buttons.pack(fill="x", padx=12, pady=(4, 8))
        ttk.Button(
            standard_buttons,
            text="Compare with standard",
            command=self.compare_standard,
        ).pack(side="left")
        ttk.Button(
            standard_buttons,
            text="View standard",
            command=lambda: self.switch_view(navigation.VIEW_STANDARD),
        ).pack(side="left", padx=(8, 0))
        ttk.Button(
            standard_buttons,
            text="Refresh",
            command=self.on_refresh_all,
        ).pack(side="left", padx=(8, 0))

        # --- latest backup ---------------------------------------------
        backup_card = ttk.Frame(view, style="Card.TFrame")
        backup_card.pack(fill="x", padx=16, pady=4)
        ttk.Label(backup_card, text="Latest Backup", style="CardTitle.TLabel").pack(
            anchor="w", padx=12, pady=(8, 2)
        )
        backup_body = tk.Frame(backup_card, bg=theme.CARD)
        backup_body.pack(fill="x", padx=12, pady=(2, 4))
        self.lbl_dash_backup = tk.Label(
            backup_body, text="", bg=theme.CARD, fg=theme.TEXT, justify="left", anchor="w"
        )
        self.lbl_dash_backup.pack(fill="x")

        backup_buttons = tk.Frame(backup_card, bg=theme.CARD)
        backup_buttons.pack(fill="x", padx=12, pady=(4, 8))
        ttk.Button(
            backup_buttons,
            text="Create new backup",
            style="Primary.TButton",
            command=self.on_create_backup,
        ).pack(side="left")
        ttk.Button(
            backup_buttons,
            text="Go to restore",
            command=lambda: self.switch_view(navigation.VIEW_RESTORE),
        ).pack(side="left", padx=(8, 0))
        return view

    # ------------------------------------------------------------------
    def refresh_dashboard(self) -> None:
        env = self.env
        sw_text = f"{env.sw_version}" if env.sw_version else "not detected"
        self.lbl_dash["solidworks"].config(text=sw_text)
        self.lbl_dash["install"].config(text=str(env.sw_install) if env.sw_install else "-")
        self.lbl_dash["repo"].config(text=str(env.repo_root))
        self.lbl_dash["programdata"].config(text=str(env.programdata))
        self.lbl_dash["user"].config(text=f"{env.user} @ {env.hostname}")

        captured = self.standard.meta.get("captured_at", "")
        self.lbl_dash_standard.config(
            text=(
                f"{self.standard.name} — file locations "
                f"{len(self.standard.file_locations)}, default templates "
                f"{len(self.standard.default_templates)}\n"
                f"Captured: {captured or '(no capture record)'}"
            )
        )

        team = backup_module.team_standard(self.layout.root)
        others = [item for item in self.backups if not backup_module.is_team_standard(item)]
        lines: list[str] = []
        if team is not None:
            lines.append(
                f"Team standard: {team.label} · "
                f"{team.created[:19].replace('T', ' ')} · {team.value_count:,} values"
            )
        else:
            lines.append("Team standard: not set (Backup page > 'Set as team standard')")
        if others:
            latest = others[0]
            stats = latest.option_stats
            lines.append(
                f"Latest backup: {latest.created[:19].replace('T', ' ')} · {latest.label} · "
                f"{latest.value_count:,} values"
            )
            if stats:
                lines.append(
                    f"System options: {stats.get('groups', 0)} sections, "
                    f"{stats.get('values', 0):,} values"
                )
        else:
            lines.append("No local backups yet. Use 'Create new backup'.")
        self.lbl_dash_backup.config(text="\n".join(lines))

    def on_refresh_all(self) -> None:
        self.refresh_all()
        self.write_log("Environment refreshed.", "info")

    def create_about_view(self) -> ttk.Frame:
        return create_about_view(self)
