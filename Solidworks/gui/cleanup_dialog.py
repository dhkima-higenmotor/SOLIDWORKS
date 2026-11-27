"""Confirmation dialog for cleaning older SOLIDWORKS versions before restore."""

from __future__ import annotations

import contextlib
import os
import subprocess
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from Solidworks import organize, registry
from Solidworks.gui import theme


class CleanupDialog(tk.Toplevel):
    """Ask whether to remove older SOLIDWORKS versions before running restore.

    Returns one of ``"clean"``, ``"skip"`` or ``"cancel"``.
    """

    def __init__(
        self,
        parent: tk.Misc,
        keep_year: int,
        plan: organize.RemovalPlan,
    ) -> None:
        super().__init__(parent)
        self.result = "cancel"

        self.title("Multiple SOLIDWORKS versions detected")
        self.minsize(760, 440)
        self.configure(bg=theme.BG)
        self.transient(parent)
        self.grab_set()

        ttk.Label(self, text="Multiple SOLIDWORKS Versions Detected", style="Title.TLabel").pack(
            anchor="w", padx=16, pady=(12, 4)
        )

        card = ttk.Frame(self, style="Card.TFrame")
        card.pack(fill="both", expand=True, padx=16, pady=(4, 12))

        removed_years = ", ".join(f"SOLIDWORKS {year}" for year in plan.years)
        intro = (
            f"This PC has multiple SOLIDWORKS versions installed or left over.\n"
            f"Keeping only the newest installed version (SOLIDWORKS {keep_year}) and removing "
            f"{removed_years} prevents path/version conflicts during restore.\n\n"
            "Current settings are backed up automatically before removal. "
            "If you need an older version for project compatibility, "
            "choose 'Restore without cleaning'."
        )
        tk.Label(
            card,
            text=intro,
            bg=theme.CARD,
            fg=theme.TEXT,
            anchor="w",
            justify="left",
            wraplength=710,
            font="TkDefaultFont",
        ).pack(fill="x", padx=14, pady=(10, 6))

        preview_frame = tk.Frame(card, bg=theme.CARD)
        preview_frame.pack(fill="both", expand=True, padx=14, pady=(2, 8))
        text = tk.Text(
            preview_frame,
            height=11,
            bg="#f9fafb",
            fg=theme.TEXT,
            font="TkDefaultFont",
            relief="flat",
            highlightthickness=1,
            highlightbackground=theme.BORDER,
            wrap="word",
        )
        text.insert("1.0", organize.render_plan(plan))
        text.config(state="disabled")
        text.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(preview_frame, orient="vertical", command=text.yview)
        scroll.pack(side="right", fill="y")
        text.config(yscrollcommand=scroll.set)

        buttons = tk.Frame(card, bg=theme.CARD)
        buttons.pack(fill="x", padx=14, pady=(4, 12))
        ttk.Button(buttons, text="Cancel", command=lambda: self._choose("cancel")).pack(
            side="right"
        )
        ttk.Button(
            buttons,
            text="Restore without cleaning",
            command=lambda: self._choose("skip"),
        ).pack(side="right", padx=(0, 8))
        ttk.Button(
            buttons,
            text=f"Clean older versions (keep {keep_year}) & restore",
            style="Primary.TButton",
            command=lambda: self._choose("clean"),
        ).pack(side="right", padx=(0, 8))

        self.bind("<Escape>", lambda _event: self._choose("cancel"))
        self.protocol("WM_DELETE_WINDOW", lambda: self._choose("cancel"))
        self.after(50, self._place_over_parent)

    def _place_over_parent(self) -> None:
        parent = self.master
        try:
            width, height = 780, 480
            x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
            y = parent.winfo_rooty() + (parent.winfo_height() - height) // 3
            x = max(0, min(x, self.winfo_screenwidth() - width))
            y = max(0, min(y, self.winfo_screenheight() - height))
            self.geometry(f"{width}x{height}+{x}+{y}")
        except tk.TclError:
            pass

    def _choose(self, value: str) -> None:
        self.result = value
        self.destroy()


def ask_multiversion_cleanup(
    parent: tk.Misc,
    keep_year: int,
    plan: organize.RemovalPlan,
) -> str:
    """Show the dialog and return ``"clean"``, ``"skip"``, or ``"cancel"``."""
    dialog = CleanupDialog(parent, keep_year=keep_year, plan=plan)
    parent.wait_window(dialog)
    return dialog.result


_READONLY_NAV_KEYS = frozenset(
    {
        "Left",
        "Right",
        "Up",
        "Down",
        "Home",
        "End",
        "Prior",
        "Next",
        "Shift_L",
        "Shift_R",
        "Control_L",
        "Control_R",
        "Alt_L",
        "Alt_R",
        "Tab",
        "ISO_Left_Tab",
    }
)


_REGEDIT_KEY = r"Software\Microsoft\Windows\CurrentVersion\Applets\Regedit"


def _full_regedit_path(reg_path: str) -> str:
    """Expand ``HKLM\\...`` / ``HKCU\\...`` into Regedit's ``LastKey`` format."""
    expanded = reg_path.strip()
    upper = expanded.upper()
    if upper.startswith("HKLM\\"):
        expanded = "HKEY_LOCAL_MACHINE\\" + expanded[5:]
    elif upper.startswith("HKCU\\"):
        expanded = "HKEY_CURRENT_USER\\" + expanded[5:]
    root_label = "Computer"
    with contextlib.suppress(OSError, registry.RegistryUnavailableError):
        existing = registry.read_value(_REGEDIT_KEY, "LastKey", hive=registry.HKEY_CURRENT_USER)
        if existing and "\\" in existing:
            root_label = existing.split("\\", 1)[0]
    if expanded.upper().startswith(("HKEY_",)):
        return f"{root_label}\\{expanded}"
    return expanded


def _open_in_regedit(reg_path: str) -> bool:
    """Set Regedit's LastKey to ``reg_path`` and launch Registry Editor."""
    with contextlib.suppress(OSError, registry.RegistryUnavailableError):
        registry.write_value(
            _REGEDIT_KEY,
            "LastKey",
            _full_regedit_path(reg_path),
            hive=registry.HKEY_CURRENT_USER,
        )
    try:
        os.startfile("regedit.exe")  # noqa: S606 - Windows only
    except OSError:
        return False
    return True


def _open_in_explorer(folder: Path) -> bool:
    """Open Windows Explorer selecting ``folder`` (or its nearest existing parent)."""
    target = folder
    while not target.exists() and target != target.parent:
        target = target.parent
    if not target.exists():
        return False
    try:
        if target == folder:
            subprocess.Popen(["explorer.exe", f"/select,{target}"])
        else:
            os.startfile(str(target))  # noqa: S606 - Windows only
    except OSError:
        return False
    return True


class RemainingTracesDialog(tk.Toplevel):
    """Modal popup showing remaining SOLIDWORKS file/registry paths in selectable text."""

    def __init__(
        self,
        parent: tk.Misc,
        title: str,
        report: organize.Report,
        *,
        subtitle: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.title(title)
        self.minsize(780, 460)
        self.configure(bg=theme.BG)
        self.transient(parent)
        self.grab_set()
        self._report = report

        ttk.Label(self, text=report.summary(), style="Title.TLabel").pack(
            anchor="w", padx=16, pady=(12, 4)
        )

        card = ttk.Frame(self, style="Card.TFrame")
        card.pack(fill="both", expand=True, padx=16, pady=(4, 12))

        note = subtitle or (
            "Some older SOLIDWORKS traces could not be removed automatically.\n"
            "Drag with the mouse to select and copy any path below (Ctrl+C), "
            "or use the buttons below to copy paths or open Explorer / Registry Editor directly."
        )
        tk.Label(
            card,
            text=note,
            bg=theme.CARD,
            fg=theme.TEXT,
            anchor="w",
            justify="left",
            wraplength=730,
            font="TkDefaultFont",
        ).pack(fill="x", padx=14, pady=(10, 6))

        self._body_text = organize.render_remaining(report) or report.summary()
        self._paths_text = "\n".join(organize.remaining_paths(report))
        self._folder_traces = [t for t in report.remaining_traces if t.kind == "folder"]
        self._reg_traces = [t for t in report.remaining_traces if t.kind in ("product", "registry")]

        box = tk.Frame(card, bg=theme.CARD)
        box.pack(fill="both", expand=True, padx=14, pady=(2, 8))
        box.grid_rowconfigure(0, weight=1)
        box.grid_columnconfigure(0, weight=1)

        text = tk.Text(
            box,
            height=15,
            bg="#f9fafb",
            fg=theme.TEXT_STRONG,
            font="TkFixedFont",
            relief="flat",
            highlightthickness=1,
            highlightbackground=theme.BORDER,
            wrap="none",
            cursor="xterm",
        )
        text.insert("1.0", self._body_text)
        text.grid(row=0, column=0, sticky="nsew")

        yscroll = ttk.Scrollbar(box, orient="vertical", command=text.yview)
        yscroll.grid(row=0, column=1, sticky="ns")
        xscroll = ttk.Scrollbar(box, orient="horizontal", command=text.xview)
        xscroll.grid(row=1, column=0, sticky="ew")
        text.config(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)

        text.bind("<Key>", self._on_key)
        text.bind("<<Paste>>", lambda _e: "break")
        text.bind("<<Cut>>", lambda _e: "break")
        text.bind("<<Clear>>", lambda _e: "break")
        text.bind("<Button-2>", lambda _e: "break")
        text.bind("<Button-3>", self._show_context_menu)
        self._text = text

        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="Copy", command=self._copy_selection)
        menu.add_command(label="Select All", command=self._select_all)
        menu.add_separator()
        menu.add_command(label="Copy paths only", command=self._copy_paths)
        menu.add_command(label="Copy all", command=self._copy_all)
        self._menu = menu

        actions = tk.Frame(card, bg=theme.CARD)
        actions.pack(fill="x", padx=14, pady=(2, 2))
        if self._folder_traces:
            ttk.Button(actions, text="Open folder", command=self._open_folder).pack(
                side="left", padx=(0, 6)
            )
        if self._reg_traces:
            ttk.Button(actions, text="Open Registry Editor", command=self._open_regedit).pack(
                side="left", padx=(0, 6)
            )
        self._status_label = tk.Label(actions, text="", bg=theme.CARD, fg=theme.SUCCESS, anchor="w")
        self._status_label.pack(side="left", padx=(6, 0))

        buttons = tk.Frame(card, bg=theme.CARD)
        buttons.pack(fill="x", padx=14, pady=(4, 12))
        ttk.Button(buttons, text="Close", style="Primary.TButton", command=self.destroy).pack(
            side="right"
        )
        ttk.Button(buttons, text="Copy all", command=self._copy_all).pack(side="right", padx=(0, 8))
        if self._paths_text:
            ttk.Button(buttons, text="Copy paths only", command=self._copy_paths).pack(
                side="right", padx=(0, 8)
            )

        self.bind("<Escape>", lambda _event: self.destroy())
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.after(50, self._place_over_parent)

    def _selected_text(self) -> str:
        try:
            return self._text.get("sel.first", "sel.last").strip()
        except tk.TclError:
            return ""

    def _on_key(self, event: tk.Event) -> str | None:
        ctrl = bool(event.state & 0x4)
        key = event.keysym.lower()
        if ctrl and key == "c":
            self._copy_selection()
            return "break"
        if ctrl and key == "a":
            self._select_all()
            return "break"
        if event.keysym in _READONLY_NAV_KEYS:
            return None
        return "break"

    def _select_all(self) -> None:
        self._text.tag_add("sel", "1.0", "end-1c")
        self._text.focus_set()

    def _copy_selection(self) -> None:
        selected = self._selected_text()
        if selected:
            self.clipboard_clear()
            self.clipboard_append(selected)
            self._status_label.config(text="Copied selection to clipboard.")

    def _copy_paths(self) -> None:
        if not self._paths_text:
            return
        self.clipboard_clear()
        self.clipboard_append(self._paths_text)
        self._status_label.config(text="Copied paths to clipboard.")

    def _copy_all(self) -> None:
        self.clipboard_clear()
        self.clipboard_append(self._body_text)
        self._status_label.config(text="Copied all details to clipboard.")

    def _open_folder(self) -> None:
        selected = self._selected_text()
        target: Path | None = None
        if (
            selected
            and "\n" not in selected
            and not selected.upper().startswith(("HKLM\\", "HKCU\\"))
        ):
            candidate = Path(selected)
            if candidate.exists() or candidate.parent.exists():
                target = candidate
        if target is None and self._folder_traces:
            target = Path(self._folder_traces[0].path)
        if target is not None and _open_in_explorer(target):
            self._status_label.config(text=f"Opened Explorer: {target}")
        else:
            self._status_label.config(text="Could not open folder in Explorer.")

    def _open_regedit(self) -> None:
        selected = self._selected_text()
        reg_target: str | None = None
        if (
            selected
            and "\n" not in selected
            and selected.upper().startswith(("HKLM\\", "HKCU\\", "HKEY_"))
        ):
            reg_target = selected
        elif self._reg_traces:
            reg_target = self._reg_traces[0].path
        if reg_target and _open_in_regedit(reg_target):
            self._status_label.config(text="Opened Registry Editor.")
        else:
            self._status_label.config(text="Could not open Registry Editor.")

    def _show_context_menu(self, event: tk.Event) -> None:
        self._text.focus_set()
        try:
            self._menu.tk_popup(event.x_root, event.y_root)
        finally:
            self._menu.grab_release()

    def _place_over_parent(self) -> None:
        parent = self.master
        try:
            width, height = 840, 520
            x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
            y = parent.winfo_rooty() + (parent.winfo_height() - height) // 3
            x = max(0, min(x, self.winfo_screenwidth() - width))
            y = max(0, min(y, self.winfo_screenheight() - height))
            self.geometry(f"{width}x{height}+{x}+{y}")
        except tk.TclError:
            pass


def show_remaining_traces(
    parent: tk.Misc,
    title: str,
    report: organize.Report,
    *,
    subtitle: str | None = None,
) -> None:
    """Display remaining leftover paths in a selectable/copyable modal dialog."""
    dialog = RemainingTracesDialog(parent, title, report, subtitle=subtitle)
    parent.wait_window(dialog)
