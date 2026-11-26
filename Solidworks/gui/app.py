"""Main window — same layout as GIT4SW (sidebar + stacked views + bottom log)."""

from __future__ import annotations

import contextlib
import os
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk

from Solidworks import __version__, doctor, environment
from Solidworks import backup as backup_module
from Solidworks import config as config_module
from Solidworks import standard as standard_module
from Solidworks.gui import navigation, theme
from Solidworks.gui.backup_page import BackupPage
from Solidworks.gui.dashboard import DashboardPage
from Solidworks.gui.options_page import OptionsPage
from Solidworks.gui.restore_page import RestorePage
from Solidworks.gui.standard_page import StandardPage
from Solidworks.paths import RepoLayout, RepoNotFoundError
from Solidworks.settings import Standard, StandardError


class SWConfigApp(DashboardPage, BackupPage, RestorePage, OptionsPage, StandardPage, tk.Tk):
    """SOLIDWORKS standard environment GUI."""

    def __init__(self) -> None:
        super().__init__()
        self.user_config = config_module.load()
        self.base_path = config_module.resolve_base(self.user_config)
        self.layout = RepoLayout(root=self.base_path)
        self.standard_path = standard_module.standard_file_for(self.base_path)
        self.env = environment.detect(self.layout.root)
        self.standard: Standard = Standard.load(self.standard_path, self.layout)
        self.backups: list[backup_module.Backup] = []
        self.selected_backup: backup_module.Backup | None = None
        self.plan = None
        self.overrides: dict[str, str] = {}
        self.extra_rules: list = []
        self.current_view_index = 0
        self.is_busy = False

        self.title("SW Config — SOLIDWORKS Standard Environment")
        self.geometry("1120x720")
        self.minsize(980, 620)
        self.configure(bg=theme.BG)
        self._set_icon()

        theme.setup_styles(self)
        self.init_ui()
        self.refresh_all()
        self.write_log(f"SW Config {__version__} started — repository {self.layout.root}")

    # ------------------------------------------------------------------
    # layout
    # ------------------------------------------------------------------
    def init_ui(self) -> None:
        # Bottom log (the GIT4SW System Log card)
        self.log_container = ttk.Frame(self, style="Card.TFrame")
        self.log_container.pack(fill="x", side="bottom")

        log_header = tk.Frame(self.log_container, bg=theme.CARD)
        log_header.pack(fill="x", padx=12, pady=(6, 2))
        ttk.Label(log_header, text="System Log", style="CardTitle.TLabel").pack(side="left")

        btn_clear = tk.Button(
            log_header,
            text="Clear",
            command=self.clear_log,
            font=("TkDefaultFont", 9, "bold"),
            bg="#e5e7eb",
            fg=theme.TEXT,
            activebackground="#d1d5db",
            activeforeground=theme.TEXT_STRONG,
            bd=0,
            relief="flat",
            padx=12,
            pady=3,
            cursor="hand2",
        )
        btn_clear.pack(side="right")

        self.lbl_status_indicator = tk.Label(
            log_header,
            text="● Idle",
            fg=theme.SUCCESS,
            bg=theme.CARD,
            font="TkDefaultFont",
        )
        self.lbl_status_indicator.pack(side="right", padx=(0, 15))

        log_body = tk.Frame(self.log_container, bg=theme.CARD)
        log_body.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        self.txt_log = theme.make_log_text(log_body)
        self.txt_log.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(log_body, orient="vertical", command=self.txt_log.yview)
        scrollbar.pack(side="right", fill="y")
        self.txt_log.config(yscrollcommand=scrollbar.set)

        # Body (sidebar + content)
        self.main_container = tk.Frame(self, bg=theme.BG)
        self.main_container.pack(fill="both", expand=True, side="top")

        sidebar = tk.Frame(self.main_container, bg=theme.CARD, width=theme.SIDEBAR_WIDTH, bd=0)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        button_font = theme.sidebar_font(self)

        self.btn_dash = self._sidebar_button(
            sidebar, " 📊 Dashboard", button_font, navigation.VIEW_DASHBOARD, top=True
        )
        self.btn_backup = self._sidebar_button(
            sidebar, " 💾 Backup", button_font, navigation.VIEW_BACKUP
        )
        self.btn_restore = self._sidebar_button(
            sidebar, " ♻️ Restore", button_font, navigation.VIEW_RESTORE
        )
        self.btn_options = self._sidebar_button(
            sidebar, " ⚙️ Options", button_font, navigation.VIEW_OPTIONS
        )
        self.btn_standard = self._sidebar_button(
            sidebar, " 📐 Standard", button_font, navigation.VIEW_STANDARD
        )
        self.btn_about = self._sidebar_button(
            sidebar, " ℹ️ About", button_font, navigation.VIEW_ABOUT, bottom=True
        )

        divider = tk.Frame(self.main_container, bg=theme.BORDER, width=1)
        divider.pack(side="left", fill="y")

        self.content_frame = tk.Frame(self.main_container, bg=theme.BG)
        self.content_frame.pack(side="right", fill="both", expand=True)

        self.views = [
            self.create_dashboard_view(),
            self.create_backup_view(),
            self.create_restore_view(),
            self.create_options_view(),
            self.create_standard_view(),
            self.create_about_view(),
        ]
        self.switch_view(navigation.VIEW_DASHBOARD)

    def _sidebar_button(
        self,
        parent: tk.Misc,
        text: str,
        font,
        index: int,
        top: bool = False,
        bottom: bool = False,
    ) -> tk.Button:
        button = tk.Button(
            parent,
            text=text,
            fg="#374151",
            bg="#e5e7eb",
            activebackground="#d1d5db",
            activeforeground=theme.TEXT_STRONG,
            font=font,
            bd=0,
            anchor="w",
            padx=20,
            cursor="hand2",
            command=lambda: self.switch_view(index),
        )
        if top:
            button.pack(fill="x", pady=(24, 4))
        elif bottom:
            button.pack(fill="x", side="bottom", pady=(4, 24))
        else:
            button.pack(fill="x", pady=4)
        return button

    def _set_icon(self) -> None:
        for candidate in (
            self.layout.root / "Logo" / "GIT4SW.ico",
            self.layout.root / "Logo" / "solidworks.ico",
            self.layout.root / "GIT4SW.ico",
        ):
            if candidate.is_file():
                with contextlib.suppress(Exception):
                    self.iconbitmap(default=str(candidate))
                return
        for ico in sorted(self.layout.root.glob("**/*.ico"))[:1]:
            with contextlib.suppress(Exception):
                self.iconbitmap(str(ico))

    # ------------------------------------------------------------------
    # view switching
    # ------------------------------------------------------------------
    def switch_view(self, index: int) -> None:
        self.current_view_index = index
        buttons = {
            navigation.VIEW_DASHBOARD: self.btn_dash,
            navigation.VIEW_BACKUP: self.btn_backup,
            navigation.VIEW_RESTORE: self.btn_restore,
            navigation.VIEW_OPTIONS: self.btn_options,
            navigation.VIEW_STANDARD: self.btn_standard,
            navigation.VIEW_ABOUT: self.btn_about,
        }
        for idx, button in buttons.items():
            if idx == index:
                button.config(
                    bg=theme.ACCENT,
                    fg="#ffffff",
                    activebackground=theme.ACCENT_DARK,
                    activeforeground="#ffffff",
                )
            else:
                button.config(
                    bg="#e5e7eb",
                    fg="#374151",
                    activebackground="#d1d5db",
                    activeforeground=theme.TEXT_STRONG,
                )

        for idx, view in enumerate(self.views):
            if idx == index:
                view.pack(fill="both", expand=True)
            else:
                view.pack_forget()

        if index == navigation.VIEW_DASHBOARD:
            self.refresh_dashboard()
        elif index == navigation.VIEW_BACKUP:
            self.refresh_backup_list()
        elif index == navigation.VIEW_RESTORE:
            self.refresh_restore_view()
        elif index == navigation.VIEW_OPTIONS:
            self.refresh_options_view()
        elif index == navigation.VIEW_STANDARD:
            self.refresh_standard_view()

    def refresh_all(self) -> None:
        self.env = environment.detect(self.layout.root)
        self.backups = backup_module.list_backups(backup_module.backup_root(self.layout.root))
        self.refresh_dashboard()
        self.refresh_backup_list()
        self.refresh_restore_view()
        self.refresh_standard_view()

    # ------------------------------------------------------------------
    # log / status
    # ------------------------------------------------------------------
    def write_log(self, message: str, kind: str = "info") -> None:
        tags = {
            "success": ("SUCCESS: ", theme.SUCCESS),
            "error": ("ERROR: ", theme.DANGER),
            "warning": ("WARNING: ", theme.WARNING),
            "info": ("INFO: ", "#3b82f6"),
        }
        prefix, _color = tags.get(kind, tags["info"])
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.txt_log.config(state="normal")
        self.txt_log.insert("end", f"[{stamp}] ", "timestamp")
        self.txt_log.insert("end", prefix, kind)
        self.txt_log.insert("end", f"{message}\n")
        self.txt_log.tag_config("timestamp", foreground=theme.MUTED)
        self.txt_log.tag_config("info", foreground="#3b82f6")
        self.txt_log.tag_config("success", foreground=theme.SUCCESS)
        self.txt_log.tag_config("warning", foreground=theme.WARNING)
        self.txt_log.tag_config("error", foreground=theme.DANGER)
        self.txt_log.see("end")
        self.txt_log.config(state="disabled")
        self.update_idletasks()

    def clear_log(self) -> None:
        self.txt_log.config(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.config(state="disabled")

    def set_status(self, text: str, color: str) -> None:
        self.lbl_status_indicator.config(text=text, fg=color)

    def perform(self, label: str, func):
        """Run a potentially slow operation while showing the busy state."""
        self.set_status(f"● {label}", theme.WARNING)
        self.config(cursor="watch")
        self.update_idletasks()
        try:
            return func()
        finally:
            self.config(cursor="")
            self.set_status("● Idle", theme.SUCCESS)
            self.update_idletasks()

    # ------------------------------------------------------------------
    # shared actions
    # ------------------------------------------------------------------
    def open_path(self, path: Path) -> None:
        if not Path(path).exists():
            messagebox.showwarning("Path not found", f"Cannot find path.\n{path}")
            return
        try:
            os.startfile(str(path))  # noqa: S606 - Windows only
        except OSError as exc:
            messagebox.showerror("Cannot open", f"{path}\n{exc}")

    def compare_standard(self) -> None:
        """Compare this PC against the standard definition and log the result."""
        checks = self.perform("Comparing standard", lambda: doctor.collect(self.layout))
        for check in checks:
            kind = {
                doctor.Status.PASS: "success",
                doctor.Status.WARN: "warning",
                doctor.Status.FAIL: "error",
                doctor.Status.SKIP: "info",
            }[check.status]
            self.write_log(f"[{check.status.value}] {check.title} — {check.detail}", kind)
        self.write_log(doctor.summary(checks), "info")
        messagebox.showinfo(
            "Standard comparison",
            f"{doctor.summary(checks)}\n\nSee the System Log at the bottom for details.",
        )

    def _security_note(self) -> bool:
        """Warn and ask before changing settings while SOLIDWORKS is running."""
        if not self.is_solidworks_running():
            return True
        return messagebox.askyesno(
            "SOLIDWORKS is running",
            "SOLIDWORKS is currently running.\n"
            "Settings changed while it runs may be overwritten when it closes.\n\n"
            "Continue anyway?",
        )

    def is_solidworks_running(self) -> bool:
        from Solidworks import solidworks

        return solidworks.is_running()

    # ------------------------------------------------------------------
    # base folder (where standard.toml relative paths resolve)
    # ------------------------------------------------------------------
    def default_base_path(self) -> Path:
        try:
            return config_module.default_base()
        except RepoNotFoundError:
            return self.base_path

    def set_base_path(self, path: Path | str | None) -> None:
        """Point the standard paths at another project folder (persisted per user)."""
        try:
            self.user_config = config_module.set_base_path(path)
        except (NotADirectoryError, OSError) as exc:
            messagebox.showerror("Base folder", str(exc))
            return

        self.base_path = config_module.resolve_base(self.user_config)
        self.layout = RepoLayout(root=self.base_path)
        self.standard_path = standard_module.standard_file_for(self.base_path)
        self.env = environment.detect(self.layout.root)
        try:
            self.standard = Standard.load(self.standard_path, self.layout)
        except StandardError as exc:
            self.write_log(f"Standard definition error: {exc}", "error")

        self.selected_backup = None
        self.plan = None
        self.refresh_all()
        self.refresh_standard_view()
        self.write_log(f"Base folder set to {self.base_path}", "info")
