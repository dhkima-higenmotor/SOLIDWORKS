"""Main window — same layout as GIT4SW (sidebar + stacked views + bottom log)."""

from __future__ import annotations

import contextlib
import os
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk

from Solidworks import __version__, environment
from Solidworks import backup as backup_module
from Solidworks.gui import navigation, theme
from Solidworks.gui.backup_page import BackupPage
from Solidworks.gui.dashboard import DashboardPage
from Solidworks.gui.fonts_page import FontsPage
from Solidworks.gui.options_page import OptionsPage
from Solidworks.gui.quick_setup_page import QuickSetupPage
from Solidworks.gui.restore_page import RestorePage
from Solidworks.gui.smartcad_page import SmartCadPage
from Solidworks.paths import RepoLayout


class SWConfigApp(
    DashboardPage,
    BackupPage,
    RestorePage,
    OptionsPage,
    FontsPage,
    SmartCadPage,
    QuickSetupPage,
    tk.Tk,
):
    """SOLIDWORKS standard environment GUI."""

    def __init__(self) -> None:
        super().__init__()
        self.layout = RepoLayout.discover()
        self.env = environment.detect(self.layout.root)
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
        icon_font = theme.sidebar_icon_font(self)
        self.sidebar_buttons: dict[int, tuple[tk.Frame, tk.Label, tk.Label]] = {}

        self.btn_dash = self._sidebar_button(
            sidebar, "📊", "Dashboard", button_font, icon_font, navigation.VIEW_DASHBOARD, top=True
        )
        self.btn_backup = self._sidebar_button(
            sidebar, "💾", "Backup", button_font, icon_font, navigation.VIEW_BACKUP
        )
        self.btn_restore = self._sidebar_button(
            sidebar, "🔄", "Restore", button_font, icon_font, navigation.VIEW_RESTORE
        )
        self.btn_options = self._sidebar_button(
            sidebar, "⚙️", "Check Options", button_font, icon_font, navigation.VIEW_OPTIONS
        )
        self._sidebar_category(sidebar, "More", theme.sidebar_category_font(self))
        self.btn_fonts = self._sidebar_button(
            sidebar, "🔤", "Add Fonts", button_font, icon_font, navigation.VIEW_FONTS
        )
        self.btn_smartcad = self._sidebar_button(
            sidebar, "📐", "SmartCAD", button_font, icon_font, navigation.VIEW_SMARTCAD
        )
        self.btn_about = self._sidebar_button(
            sidebar, "ℹ️", "About", button_font, icon_font, navigation.VIEW_ABOUT, bottom=True
        )
        self.btn_quick_setup = self._sidebar_button(
            sidebar,
            "⚡",
            "Quick Setup",
            button_font,
            icon_font,
            navigation.VIEW_QUICK_SETUP,
            bottom=True,
            pady=4,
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
            self.create_fonts_view(),
            self.create_smartcad_view(),
            self.create_quick_setup_view(),
            self.create_about_view(),
        ]
        self.switch_view(navigation.VIEW_DASHBOARD)

    def _sidebar_button(
        self,
        parent: tk.Misc,
        icon: str,
        label: str,
        font,
        icon_font,
        index: int,
        top: bool = False,
        bottom: bool = False,
        pady: int | tuple[int, int] | None = None,
    ) -> tk.Frame:
        """Sidebar entry with a fixed icon column and label column.

        The icon is right-aligned in its cell so the gap to the label is the
        same for every row, whatever glyph width the emoji has.
        """
        height = font.metrics("linespace") + 12
        holder = tk.Frame(
            parent, bg="#e5e7eb", cursor="hand2", height=height, bd=0, highlightthickness=0
        )
        holder.pack_propagate(False)
        if top:
            holder.pack(fill="x", pady=(24, 4) if pady is None else pady)
        elif bottom:
            holder.pack(fill="x", side="bottom", pady=(4, 24) if pady is None else pady)
        else:
            holder.pack(fill="x", pady=4 if pady is None else pady)

        icon_label = tk.Label(
            holder, text=icon, bg="#e5e7eb", fg="#374151", font=icon_font, anchor="e", bd=0
        )
        icon_label.place(x=18, y=0, width=22, height=height)
        text_label = tk.Label(
            holder, text=label, bg="#e5e7eb", fg="#374151", font=font, anchor="w", bd=0
        )
        text_label.place(x=42, y=0, relwidth=1, width=-48, height=height)

        for widget in (holder, icon_label, text_label):
            widget.bind("<Button-1>", lambda _event, i=index: self.switch_view(i))
            widget.bind("<Enter>", lambda _event, i=index: self._hover_sidebar(i, True))
            widget.bind("<Leave>", lambda _event, i=index: self._hover_sidebar(i, False))

        self.sidebar_buttons[index] = (holder, icon_label, text_label)
        return holder

    def _sidebar_category(self, parent: tk.Misc, label: str, font) -> None:
        """Non-clickable heading that groups the entries below it (``More``)."""
        height = font.metrics("linespace") + 14
        holder = tk.Frame(parent, bg=theme.CARD, height=height, bd=0)
        holder.pack(fill="x", pady=(20, 0))
        holder.pack_propagate(False)
        tk.Label(
            holder,
            text=label,
            bg=theme.CARD,
            fg=theme.MUTED,
            font=font,
            anchor="w",
            bd=0,
        ).place(x=18, y=3, relwidth=1, width=-24, height=height)

    def _paint_sidebar(self, index: int, selected: bool) -> None:
        background = theme.ACCENT if selected else "#e5e7eb"
        foreground = "#ffffff" if selected else "#374151"
        holder, icon_label, text_label = self.sidebar_buttons[index]
        for widget in (holder, icon_label, text_label):
            widget.configure(bg=background)
        icon_label.configure(fg=foreground, activebackground=background)
        text_label.configure(fg=foreground, activebackground=background)

    def _hover_sidebar(self, index: int, entered: bool) -> None:
        if index == self.current_view_index:
            return
        background = "#d1d5db" if entered else "#e5e7eb"
        for widget in self.sidebar_buttons[index]:
            widget.configure(bg=background)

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
        for button_index in self.sidebar_buttons:
            self._paint_sidebar(button_index, button_index == index)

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
        elif index == navigation.VIEW_FONTS:
            self.refresh_fonts_view()
        elif index == navigation.VIEW_SMARTCAD:
            self.refresh_smartcad_view()

    def refresh_all(self) -> None:
        self.env = environment.detect(self.layout.root)
        self.backups = backup_module.list_backups(backup_module.backup_root(self.layout.root))
        self.refresh_dashboard()
        self.refresh_backup_list()
        self.refresh_restore_view()
        self.refresh_smartcad_view()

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
