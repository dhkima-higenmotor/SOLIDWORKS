"""Dashboard view."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from Solidworks import backup as backup_module
from Solidworks import datafolder, organize
from Solidworks.gui import navigation, theme
from Solidworks.gui.about import create_about_view
from Solidworks.gui.cleanup_dialog import show_remaining_traces

KEEP_ON = "☑"
KEEP_OFF = "☐"


class DashboardPage:
    """Summary of this system, the team standard, the latest backup and a
    tool that removes SOLIDWORKS versions that are no longer wanted."""

    def create_dashboard_view(self) -> ttk.Frame:
        view = ttk.Frame(self.content_frame)

        # Scrollable page: the cards below do not fit a small window.
        canvas = tk.Canvas(view, bg=theme.BG, highlightthickness=0, bd=0)
        scrollbar = ttk.Scrollbar(view, orient="vertical", command=canvas.yview)
        body = tk.Frame(canvas, bg=theme.BG)
        window = canvas.create_window((0, 0), window=body, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.dashboard_canvas = canvas
        self.dashboard_body = body
        self.dashboard_window = window
        body.bind("<Configure>", lambda _event: self._sync_dashboard_scrollregion())
        canvas.bind("<Configure>", self._on_dashboard_resize)
        self.bind_all("<MouseWheel>", self._on_dashboard_wheel, add="+")

        ttk.Label(body, text="Dashboard", style="Title.TLabel").pack(anchor="w", padx=16, pady=10)

        self.lbl_dash: dict[str, tk.Label] = {}

        # --- current system --------------------------------------------
        system_card = ttk.Frame(body, style="Card.TFrame")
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

        # --- latest backup ---------------------------------------------
        backup_card = ttk.Frame(body, style="Card.TFrame")
        backup_card.pack(fill="x", padx=16, pady=4)
        ttk.Label(backup_card, text="Latest Backup", style="CardTitle.TLabel").pack(
            anchor="w", padx=12, pady=(8, 2)
        )
        backup_body = tk.Frame(backup_card, bg=theme.CARD)
        backup_body.pack(fill="x", padx=12, pady=(2, 8))
        self.lbl_dash_backup = tk.Label(
            backup_body, text="", bg=theme.CARD, fg=theme.TEXT, justify="left", anchor="w"
        )
        self.lbl_dash_backup.pack(fill="x")

        # --- organize ---------------------------------------------------
        organize_card = ttk.Frame(body, style="Card.TFrame")
        organize_card.pack(fill="x", padx=16, pady=(4, 12))
        ttk.Label(organize_card, text="Organize SOLIDWORKS", style="CardTitle.TLabel").pack(
            anchor="w", padx=12, pady=(8, 2)
        )
        self.lbl_organize_desc = tk.Label(
            organize_card,
            text=(
                "Every SOLIDWORKS version found on this PC, including leftovers of an "
                "earlier uninstall. Click a row to keep (☑) or remove (☐) it; "
                "'Organize' deletes everything that is not kept."
            ),
            bg=theme.CARD,
            fg=theme.MUTED,
            anchor="w",
            justify="left",
            wraplength=900,
        )
        self.lbl_organize_desc.pack(fill="x", padx=12)

        tree_body = tk.Frame(organize_card, bg=theme.CARD)
        tree_body.pack(fill="x", padx=12, pady=(6, 4))
        self.tree_organize = ttk.Treeview(
            tree_body,
            columns=("keep", "version", "state", "program", "data"),
            show="headings",
            height=4,
        )
        for column, title, width, stretch, anchor in (
            ("keep", "Keep", 50, False, "center"),
            ("version", "Version", 130, False, "w"),
            ("state", "State", 90, False, "w"),
            ("program", "Program folder", 330, True, "w"),
            ("data", "Data / registry", 420, True, "w"),
        ):
            self.tree_organize.heading(column, text=title)
            self.tree_organize.column(column, width=width, stretch=stretch, anchor=anchor)
        self.tree_organize.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(tree_body, orient="vertical", command=self.tree_organize.yview)
        scroll.pack(side="right", fill="y")
        self.tree_organize.config(yscrollcommand=scroll.set)
        self.tree_organize.bind("<Button-1>", self._on_organize_click)
        self.tree_organize.bind("<space>", self._on_organize_space)

        controls = tk.Frame(organize_card, bg=theme.CARD)
        controls.pack(fill="x", padx=12, pady=(0, 8))
        ttk.Button(
            controls, text="Organize…", style="Danger.TButton", command=self.on_organize
        ).pack(side="left")
        self.btn_organize_data = ttk.Button(
            controls,
            text="Organize SOLIDWORKS Data path",
            command=self.on_organize_data,
            state="disabled",
        )
        self.btn_organize_data.pack(side="left", padx=(8, 0))
        self.lbl_organize_hint = tk.Label(
            controls, text="", bg=theme.CARD, fg=theme.MUTED, anchor="w", justify="left"
        )
        self.lbl_organize_hint.pack(side="left", padx=(12, 0))

        self.organize_versions: list[organize.Version] = []
        self.organize_keep: set[int] = set()
        return view

    # ------------------------------------------------------------------
    # dashboard scrolling
    # ------------------------------------------------------------------
    def _sync_dashboard_scrollregion(self) -> None:
        canvas = getattr(self, "dashboard_canvas", None)
        if canvas is None:
            return
        bounds = canvas.bbox("all")
        if bounds is not None:
            canvas.configure(scrollregion=bounds)

    def _on_dashboard_resize(self, event) -> None:
        canvas = self.dashboard_canvas
        canvas.itemconfigure(self.dashboard_window, width=event.width)
        label = getattr(self, "lbl_organize_desc", None)
        if label is not None:
            label.configure(wraplength=max(320, event.width - 80))
        self._sync_dashboard_scrollregion()

    def _on_dashboard_wheel(self, event) -> None:
        """Scroll the dashboard page with the wheel (only while it is shown)."""
        if self.current_view_index != navigation.VIEW_DASHBOARD:
            return
        canvas = getattr(self, "dashboard_canvas", None)
        if canvas is None:
            return
        first, last = canvas.yview()
        if first <= 0.0 and last >= 1.0:
            return  # everything fits
        canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    # ------------------------------------------------------------------
    def refresh_dashboard(self) -> None:
        env = self.env
        sw_text = f"{env.sw_version}" if env.sw_version else "not detected"
        self.lbl_dash["solidworks"].config(text=sw_text)
        self.lbl_dash["install"].config(text=str(env.sw_install) if env.sw_install else "-")
        self.lbl_dash["repo"].config(text=str(env.repo_root))
        self.lbl_dash["programdata"].config(text=str(env.programdata))
        self.lbl_dash["user"].config(text=f"{env.user} @ {env.hostname}")

        others = [item for item in self.backups if not backup_module.is_team_standard(item)]
        lines: list[str] = []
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
            lines.append("No local backups yet. Create one from the Backup page.")
        self.lbl_dash_backup.config(text="\n".join(lines))

        self.refresh_organize()
        self.after_idle(self._sync_dashboard_scrollregion)

    # ------------------------------------------------------------------
    # organize SOLIDWORKS
    # ------------------------------------------------------------------
    def refresh_organize(self) -> None:
        self.organize_versions = organize.discover()
        years = {version.year for version in self.organize_versions}
        if not self.organize_keep:
            self.organize_keep = set(years)
        self.organize_keep &= years
        self._paint_organize()

    def _paint_organize(self) -> None:
        tree = self.tree_organize
        tree.delete(*tree.get_children())
        for version in self.organize_versions:
            keep = version.year in self.organize_keep
            data_parts = [str(path) for path in version.data_folders]
            keys = []
            if version.user_key:
                keys.append("HKCU key")
            if version.machine_key:
                keys.append("HKLM key")
            tree.insert(
                "",
                "end",
                iid=str(version.year),
                values=(
                    KEEP_ON if keep else KEEP_OFF,
                    f"SOLIDWORKS {version.year}",
                    version.state,
                    str(version.install_folder or "-"),
                    "; ".join([*data_parts, *keys]) or "-",
                ),
            )
        if len(self.organize_versions) > 1:
            text = f"{len(self.organize_versions)} versions found · {len(self.organize_keep)} kept"
        else:
            text = "Only one version found."
        self.lbl_organize_hint.config(text=text)
        single = len(self.organize_versions) == 1
        self.btn_organize_data.config(state="normal" if single else "disabled")

    def _toggle_organize(self, year: int) -> None:
        if year in self.organize_keep:
            self.organize_keep.discard(year)
        else:
            self.organize_keep.add(year)
        self._paint_organize()

    def _on_organize_click(self, event) -> None:
        row = self.tree_organize.identify_row(event.y)
        column = self.tree_organize.identify_column(event.x)
        if not row or column != "#1":
            return
        self._toggle_organize(int(row))

    def _on_organize_space(self, _event) -> None:
        row = self.tree_organize.focus()
        if row:
            self._toggle_organize(int(row))

    def on_organize(self) -> None:
        """Remove every version that is not kept (irreversible)."""
        if not self.organize_versions:
            messagebox.showinfo("Organize SOLIDWORKS", "No SOLIDWORKS version found.")
            return
        plan = organize.build_plan(
            self.organize_versions, self.organize_keep, running=self.is_solidworks_running()
        )
        if plan.blockers:
            messagebox.showwarning("Cannot organize", "\n".join(plan.blockers))
            return
        if plan.empty:
            messagebox.showinfo(
                "Organize SOLIDWORKS",
                "Nothing to remove: every installed version is kept.",
            )
            return

        preview = organize.render_plan(plan)
        if not messagebox.askyesno(
            "Organize SOLIDWORKS",
            f"{preview}\n\n"
            "Programs, registry keys and data folders listed above will be deleted.\n"
            "This cannot be undone. Continue?",
        ):
            self.write_log("Organize cancelled.", "info")
            return

        answer = simpledialog.askstring(
            "Final confirmation",
            f"Type REMOVE to delete {plan.summary()}:",
            parent=self,
        )
        if (answer or "").strip().upper() != "REMOVE":
            self.write_log("Organize cancelled (confirmation text did not match).", "info")
            return

        saved = organize.pre_organize_backup(self.layout.root, self.env, plan.years)
        if saved is not None:
            self.write_log(f"Settings saved before organize: {saved}", "info")
        else:
            self.write_log("Could not create a pre-organize backup; continuing.", "warning")

        report = self._run_organize(plan)
        if report is None:
            self.write_log("Organize stopped before any change.", "error")
            self.refresh_all()
            return

        for item in report.steps[:50]:
            self.write_log(f"removed: {item}", "info")
        for failure in report.failures:
            self.write_log(failure, "error")
        if report.remaining_traces:
            for trace in report.remaining_traces:
                suffix = f" ({trace.detail})" if trace.detail else ""
                self.write_log(f"still present [{trace.kind}]: {trace.path}{suffix}", "warning")
        elif report.remaining:
            for trace in report.remaining:
                self.write_log(f"still present: {trace}", "warning")
        self.write_log(report.summary(), "success" if report.ok else "error")

        self.organize_keep = set()
        self.refresh_all()
        if report.ok:
            messagebox.showinfo(
                "Organize SOLIDWORKS",
                f"{report.summary()}.\n\nSee the System Log for details.",
            )
        elif report.remaining_traces or report.remaining:
            show_remaining_traces(self, "Organize SOLIDWORKS — Remaining Traces", report)
        else:
            messagebox.showwarning(
                "Organize SOLIDWORKS",
                report.summary() + "\n\nSee the System Log for details.",
            )

    def _run_with_progress(self, title: str, note: str, func):
        """Run a slow, destructive operation in a worker behind a modal window."""
        dialog = tk.Toplevel(self)
        dialog.title(title)
        dialog.configure(bg=theme.BG)
        dialog.transient(self)
        dialog.geometry("680x340")
        dialog.grab_set()
        ttk.Label(dialog, text=note, style="Sub.TLabel").pack(anchor="w", padx=12, pady=(12, 4))
        bar = ttk.Progressbar(dialog, mode="indeterminate")
        bar.pack(fill="x", padx=12)
        bar.start(15)
        body = tk.Frame(dialog, bg=theme.CARD)
        body.pack(fill="both", expand=True, padx=12, pady=8)
        text = tk.Text(
            body,
            height=10,
            bg="#f9fafb",
            fg=theme.TEXT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=theme.BORDER,
            state="disabled",
        )
        text.pack(fill="both", expand=True)

        messages: queue.Queue[str] = queue.Queue()
        result: dict[str, object] = {}

        def append(line: str) -> None:
            text.config(state="normal")
            text.insert("end", line + "\n")
            text.see("end")
            text.config(state="disabled")

        def worker() -> None:
            try:
                result["value"] = func(messages.put)
            except Exception as exc:  # noqa: BLE001 - reported in the UI
                result["error"] = exc
            finally:
                messages.put("__done__")

        def poll() -> None:
            finished = False
            while True:
                try:
                    line = messages.get_nowait()
                except queue.Empty:
                    break
                if line == "__done__":
                    finished = True
                else:
                    append(line)
            if finished:
                bar.stop()
                dialog.grab_release()
                dialog.destroy()
            else:
                self.after(150, poll)

        threading.Thread(target=worker, daemon=True).start()
        self.after(150, poll)
        self.wait_window(dialog)

        if "error" in result:
            self.write_log(f"{title} failed: {result['error']}", "error")
            return None
        return result.get("value")

    def _run_organize(self, plan) -> organize.Report | None:
        report = self._run_with_progress(
            "Organizing SOLIDWORKS",
            "Removing the selected versions. Approve the Windows prompt when it appears.",
            lambda log: organize.execute(plan, on_log=log),
        )
        self.write_log("Organize finished.", "info")
        return report if isinstance(report, organize.Report) else None

    def on_organize_data(self) -> None:
        """Rename the data folder SOLIDWORKS uses to C:\\SOLIDWORKS Data and
        remove the duplicates left by earlier installs."""
        if len(self.organize_versions) != 1:
            messagebox.showinfo(
                "SOLIDWORKS Data",
                "Keep exactly one SOLIDWORKS version before organizing the data path.",
            )
            return
        version = self.organize_versions[0].year
        plan = datafolder.plan_data_organize(version, running=self.is_solidworks_running())
        if plan.blockers:
            messagebox.showwarning("Cannot organize the data path", "\n".join(plan.blockers))
            return
        if plan.empty:
            messagebox.showinfo(
                "SOLIDWORKS Data",
                f"Nothing to do: {plan.base} is the only data folder and is in use.",
            )
            return

        preview = datafolder.render_plan(plan)
        if not messagebox.askyesno(
            "Organize SOLIDWORKS Data path",
            f"{preview}\n\nThe folders above are deleted or renamed. Continue?",
        ):
            self.write_log("Data path organize cancelled.", "info")
            return

        answer = simpledialog.askstring(
            "Final confirmation",
            f"Type REMOVE to delete {len(plan.delete)} data folder(s):",
            parent=self,
        )
        if (answer or "").strip().upper() != "REMOVE":
            self.write_log("Data path organize cancelled (confirmation did not match).", "info")
            return

        saved = organize.pre_organize_backup(self.layout.root, self.env, [version])
        if saved is not None:
            self.write_log(f"Settings saved before data path organize: {saved}", "info")

        report = self._run_with_progress(
            "Organizing SOLIDWORKS Data",
            "Consolidating the data folders. Approve the Windows prompt when it appears.",
            lambda log: datafolder.execute(plan, on_log=log),
        )
        if not isinstance(report, datafolder.DataReport):
            self.write_log("Data path organize did not finish.", "error")
            self.refresh_all()
            return

        for step in report.steps[:50]:
            self.write_log(f"data: {step}", "info")
        for failure in report.failures:
            self.write_log(failure, "error")
        for item in report.remaining:
            self.write_log(f"still present: {item}", "warning")
        self.write_log(report.summary(), "success" if report.ok else "error")
        self.refresh_all()
        (messagebox.showinfo if report.ok else messagebox.showwarning)(
            "Organize SOLIDWORKS Data path",
            f"{report.summary()}.\n\nSee the System Log for details.",
        )

    def create_about_view(self) -> ttk.Frame:
        return create_about_view(self)
