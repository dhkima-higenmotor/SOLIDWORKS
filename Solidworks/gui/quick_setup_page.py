"""Quick Setup view — live progress and completion summary in the content area."""

from __future__ import annotations

import contextlib
import queue
import threading
import tkinter as tk
from datetime import datetime
from tkinter import ttk

from Solidworks import quick_setup
from Solidworks.gui import theme

_STATUS_BADGES: dict[str, tuple[str, str, str]] = {
    quick_setup.STATUS_PENDING: ("○ Pending", "#f3f4f6", theme.MUTED),
    quick_setup.STATUS_RUNNING: ("● Running", "#fef3c7", "#b45309"),
    quick_setup.STATUS_OK: ("✓ Done", "#d1fae5", theme.ACCENT_DARK),
    quick_setup.STATUS_WARNING: ("⚠ Warning", "#fef3c7", "#b45309"),
    quick_setup.STATUS_SKIPPED: ("– Skipped", "#f3f4f6", theme.MUTED),
    quick_setup.STATUS_FAILED: ("✗ Failed", "#fee2e2", "#b91c1c"),
}

_VERDICT_COLORS: dict[str, str] = {
    quick_setup.STATUS_OK: theme.ACCENT_DARK,
    quick_setup.STATUS_WARNING: "#b45309",
    quick_setup.STATUS_SKIPPED: theme.MUTED,
    quick_setup.STATUS_FAILED: theme.DANGER,
}


class QuickSetupPage:
    """One-click standard setup view (SOLIDWORKS, Add Fonts, SmartCAD)."""

    def create_quick_setup_view(self) -> ttk.Frame:
        view = ttk.Frame(self.content_frame)
        ttk.Label(view, text="Quick Setup", style="Title.TLabel").pack(anchor="w", padx=16, pady=10)

        # --- Progress card ----------------------------------------------
        progress_card = ttk.Frame(view, style="Card.TFrame")
        progress_card.pack(fill="x", padx=16, pady=4)

        header = tk.Frame(progress_card, bg=theme.CARD)
        header.pack(fill="x", padx=12, pady=(8, 2))
        ttk.Label(header, text="Setup Progress", style="CardTitle.TLabel").pack(side="left")
        self.btn_qs_run = ttk.Button(
            header,
            text="Run Quick Setup",
            style="Primary.TButton",
            command=self.start_quick_setup,
        )
        self.btn_qs_run.pack(side="right")

        self.lbl_qs_desc = tk.Label(
            progress_card,
            text=(
                "Automatically backs up existing SOLIDWORKS and SmartCAD settings, then restores "
                "both team standards and installs repository TrueType fonts with no prompts."
            ),
            bg=theme.CARD,
            fg=theme.MUTED,
            anchor="w",
            justify="left",
            wraplength=760,
        )
        self.lbl_qs_desc.pack(fill="x", padx=12, pady=(0, 6))

        self.lbl_qs_overall = tk.Label(
            progress_card,
            text="Ready — click 'Run Quick Setup' to begin.",
            bg=theme.CARD,
            fg=theme.TEXT_STRONG,
            font=("TkDefaultFont", 10, "bold"),
            anchor="w",
            justify="left",
        )
        self.lbl_qs_overall.pack(fill="x", padx=12, pady=(0, 4))

        self.pb_qs = ttk.Progressbar(
            progress_card,
            style="Custom.Horizontal.TProgressbar",
            mode="determinate",
            maximum=len(quick_setup.STEP_ORDER) * 100,
            value=0,
        )
        self.pb_qs.pack(fill="x", padx=12, pady=(0, 8))

        steps_box = tk.Frame(
            progress_card,
            bg=theme.BORDER,
            bd=0,
            highlightthickness=1,
            highlightbackground=theme.BORDER,
        )
        steps_box.pack(fill="x", padx=12, pady=(0, 10))

        self._qs_step_widgets: dict[str, tuple[tk.Label, tk.Label, tk.Label]] = {}
        for idx, (key, title, description) in enumerate(quick_setup.STEP_ORDER):
            row = tk.Frame(steps_box, bg=theme.CARD)
            row.pack(fill="x", pady=(0 if idx == 0 else 1, 0))

            badge = tk.Label(
                row,
                text="○ Pending",
                bg="#f3f4f6",
                fg=theme.MUTED,
                font=("TkDefaultFont", 9, "bold"),
                width=11,
                anchor="center",
                pady=2,
            )
            badge.pack(side="left", padx=(8, 10), pady=4)

            tk.Label(
                row,
                text=f"{idx + 1}. {title}",
                bg=theme.CARD,
                fg=theme.TEXT_STRONG,
                font=("TkDefaultFont", 10, "bold"),
                width=14,
                anchor="w",
            ).pack(side="left", pady=4)

            detail = tk.Label(
                row,
                text=description,
                bg=theme.CARD,
                fg=theme.MUTED,
                anchor="w",
                justify="left",
                wraplength=460,
            )
            detail.pack(side="left", fill="x", expand=True, padx=(4, 8), pady=4)

            duration = tk.Label(
                row,
                text="",
                bg=theme.CARD,
                fg=theme.MUTED,
                width=7,
                anchor="e",
            )
            duration.pack(side="right", padx=(0, 10), pady=4)

            self._qs_step_widgets[key] = (badge, detail, duration)

        # --- Summary & Live Activity card -------------------------------
        output_card = ttk.Frame(view, style="Card.TFrame")
        output_card.pack(fill="both", expand=True, padx=16, pady=(4, 12))

        self.lbl_qs_output_title = ttk.Label(
            output_card, text="Summary & Live Activity", style="CardTitle.TLabel"
        )
        self.lbl_qs_output_title.pack(anchor="w", padx=12, pady=(8, 4))

        output_body = tk.Frame(output_card, bg=theme.CARD)
        output_body.pack(fill="both", expand=True, padx=12, pady=(0, 10))
        self.txt_qs_output = tk.Text(
            output_body,
            height=12,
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
        self.txt_qs_output.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(output_body, orient="vertical", command=self.txt_qs_output.yview)
        scroll.pack(side="right", fill="y")
        self.txt_qs_output.config(yscrollcommand=scroll.set)

        self.txt_qs_output.tag_config(
            "heading", foreground=theme.ACCENT_DARK, font=("TkDefaultFont", 10, "bold")
        )
        self.txt_qs_output.tag_config(
            "step", foreground=theme.TEXT_STRONG, font=("TkDefaultFont", 9, "bold")
        )
        self.txt_qs_output.tag_config("ok", foreground=theme.ACCENT_DARK)
        self.txt_qs_output.tag_config("warning", foreground="#b45309")
        self.txt_qs_output.tag_config("error", foreground=theme.DANGER)
        self.txt_qs_output.tag_config("muted", foreground=theme.MUTED)
        self.txt_qs_output.tag_config("info", foreground=theme.TEXT)

        self._qs_running = False
        self._qs_queue: queue.Queue[quick_setup.ProgressEvent] = queue.Queue()
        self._qs_activity_lines: list[tuple[str, str]] = []
        self._qs_last_report: quick_setup.QuickSetupReport | None = None
        self._qs_step_subprogress = 0

        self._set_qs_output_placeholder()
        view.bind("<Configure>", self._on_qs_resize)
        return view

    def _on_qs_resize(self, event) -> None:
        self.lbl_qs_desc.config(wraplength=max(320, event.width - 80))
        self.lbl_qs_overall.config(wraplength=max(320, event.width - 80))
        detail_wrap = max(200, event.width - 390)
        for _badge, detail, _duration in self._qs_step_widgets.values():
            detail.config(wraplength=detail_wrap)

    def _set_qs_output_placeholder(self) -> None:
        self.txt_qs_output.config(state="normal")
        self.txt_qs_output.delete("1.0", "end")
        self.txt_qs_output.insert(
            "end",
            "Quick Setup performs these steps automatically:\n"
            "  1. Backup     — save existing SOLIDWORKS and SmartCAD settings first\n"
            "  2. SOLIDWORKS — restore backups/standard "
            "(auto first-run init, path remap, path check)\n"
            "  3. Add Fonts  — install Fonts_TrueType for this Windows user\n"
            "  4. SmartCAD   — restore SmartCAD/backups/standard (skipped if not installed)\n\n"
            "Click 'Run Quick Setup' above to begin.\n",
            "muted",
        )
        self.txt_qs_output.config(state="disabled")

    # ------------------------------------------------------------------
    # Entry points
    # ------------------------------------------------------------------
    def start_quick_setup(self) -> None:
        """Start an unattended Quick Setup run in a background worker thread."""
        if self._qs_running:
            return
        self._qs_running = True
        self.is_busy = True
        self._qs_queue = queue.Queue()
        self._qs_activity_lines = []
        self._qs_last_report = None
        self._qs_step_subprogress = 0

        self.btn_qs_run.config(state="disabled", text="Running…")
        self.lbl_qs_output_title.config(text="Live Progress")
        self.lbl_qs_overall.config(
            text=f"Starting Quick Setup (0 / {len(quick_setup.STEP_ORDER)})…",
            fg="#b45309",
        )
        self.pb_qs.config(value=0)
        for key, _title, description in quick_setup.STEP_ORDER:
            self._paint_qs_step(key, quick_setup.STATUS_PENDING, description, "")

        self.txt_qs_output.config(state="normal")
        self.txt_qs_output.delete("1.0", "end")
        self.txt_qs_output.config(state="disabled")

        self.set_status("● Quick Setup", theme.WARNING)
        self.write_log("Quick Setup started (Backup, SOLIDWORKS, Add Fonts, SmartCAD).", "info")

        layout = self.layout

        def worker() -> None:
            try:
                quick_setup.run_quick_setup(layout, on_event=self._qs_queue.put)
            except Exception as exc:  # noqa: BLE001 - defensive guard
                fallback = quick_setup.QuickSetupReport(
                    steps=[
                        quick_setup.StepResult(
                            key="quick_setup",
                            title="Quick Setup",
                            status=quick_setup.STATUS_FAILED,
                            summary=str(exc),
                            errors=[str(exc)],
                        )
                    ]
                )
                self._qs_queue.put(
                    quick_setup.ProgressEvent(
                        kind="done",
                        message=fallback.headline(),
                        level="error",
                        report=fallback,
                    )
                )

        threading.Thread(target=worker, daemon=True).start()
        self.after(80, self._poll_quick_setup)

    # ------------------------------------------------------------------
    # Queue polling & UI updates
    # ------------------------------------------------------------------
    def _poll_quick_setup(self) -> None:
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return

        finished_report: quick_setup.QuickSetupReport | None = None
        while True:
            try:
                event = self._qs_queue.get_nowait()
            except queue.Empty:
                break
            if event.kind == "done":
                finished_report = event.report
            else:
                self._handle_qs_event(event)

        if finished_report is not None:
            self._finish_quick_setup(finished_report)
        elif self._qs_running:
            self.after(80, self._poll_quick_setup)

    def _handle_qs_event(self, event: quick_setup.ProgressEvent) -> None:
        if event.kind == "step_start":
            self._qs_step_subprogress = 15
            self.lbl_qs_overall.config(
                text=f"Step {event.step_index} of {event.total_steps} — {event.title}…",
                fg="#b45309",
            )
            self._paint_qs_step(event.step_key, quick_setup.STATUS_RUNNING, event.message, "")
            self.pb_qs.config(value=(event.step_index - 1) * 100 + self._qs_step_subprogress)
            self._append_qs_activity(f"[{event.title}] {event.message}", "step")
        elif event.kind == "step_progress":
            self._qs_step_subprogress = min(85, self._qs_step_subprogress + 18)
            self._paint_qs_step(event.step_key, quick_setup.STATUS_RUNNING, event.message, "")
            self.pb_qs.config(value=(event.step_index - 1) * 100 + self._qs_step_subprogress)
            self._append_qs_activity(f"[{event.title}] {event.message}", "info")
        elif event.kind == "log":
            tag = {
                "success": "ok",
                "warning": "warning",
                "error": "error",
            }.get(event.level, "info")
            prefix = f"[{event.title}] " if event.title else ""
            self._append_qs_activity(f"{prefix}{event.message}", tag)
            self.write_log(f"Quick Setup {prefix}{event.message}", event.level)
        elif event.kind == "step_done" and event.step_result is not None:
            step = event.step_result
            self._paint_qs_step(step.key, step.status, step.summary, f"{step.duration:.1f}s")
            self.pb_qs.config(value=event.step_index * 100)

    def _finish_quick_setup(self, report: quick_setup.QuickSetupReport) -> None:
        self._qs_running = False
        self.is_busy = False
        self._qs_last_report = report

        self.set_status("● Idle", theme.SUCCESS)
        self.btn_qs_run.config(state="normal", text="Run Quick Setup")
        self.render_quick_setup_summary(report, self._qs_activity_lines)

        log_kind = {
            quick_setup.STATUS_OK: "success",
            quick_setup.STATUS_WARNING: "warning",
            quick_setup.STATUS_SKIPPED: "info",
            quick_setup.STATUS_FAILED: "error",
        }.get(report.overall_status, "info")
        self.write_log(report.headline(), log_kind)

        with contextlib.suppress(Exception):
            self.refresh_all()

    def render_quick_setup_summary(
        self,
        report: quick_setup.QuickSetupReport,
        activity_lines: list[tuple[str, str]] | None = None,
    ) -> None:
        """Render a completed QuickSetupReport into the right content area."""
        self.pb_qs.config(value=len(quick_setup.STEP_ORDER) * 100)
        self.lbl_qs_overall.config(
            text=report.headline(),
            fg=_VERDICT_COLORS.get(report.overall_status, theme.TEXT_STRONG),
        )
        self.lbl_qs_output_title.config(text="Result Summary")
        self.btn_qs_run.config(state="normal", text="Run Quick Setup")

        for step in report.steps:
            if step.key in self._qs_step_widgets:
                self._paint_qs_step(step.key, step.status, step.summary, f"{step.duration:.1f}s")

        txt = self.txt_qs_output
        txt.config(state="normal")
        txt.delete("1.0", "end")

        for idx, step in enumerate(report.steps, 1):
            badge_text = _STATUS_BADGES.get(step.status, (step.status_label, "", ""))[0]
            step_tag = {
                quick_setup.STATUS_OK: "ok",
                quick_setup.STATUS_WARNING: "warning",
                quick_setup.STATUS_SKIPPED: "muted",
                quick_setup.STATUS_FAILED: "error",
            }.get(step.status, "info")
            txt.insert("end", f"{idx}. {step.title}  ", "step")
            txt.insert("end", f"[{badge_text}]", step_tag)
            txt.insert("end", f"  ({step.duration:.1f}s)", "muted")
            if step.summary:
                txt.insert("end", f"  —  {step.summary}\n", "info")
            else:
                txt.insert("end", "\n")
            for detail in step.details:
                txt.insert("end", f"   • {detail}\n", "muted")
            for warning in step.warnings:
                txt.insert("end", f"   ⚠ {warning}\n", "warning")
            for error in step.errors:
                txt.insert("end", f"   ✗ {error}\n", "error")
            if idx < len(report.steps):
                txt.insert("end", "\n")

        applied_any = any(
            step.status in (quick_setup.STATUS_OK, quick_setup.STATUS_WARNING)
            and "already up to date" not in step.summary.casefold()
            for step in report.steps
        )
        if applied_any:
            txt.insert(
                "end",
                "\nNext step: restart SOLIDWORKS and SmartCAD (if open) to apply all restored "
                "settings and newly installed fonts.\n",
                "ok",
            )

        if activity_lines:
            txt.insert("end", "\n─── Execution Log ───\n", "muted")
            for line, tag in activity_lines:
                txt.insert("end", f"{line}\n", tag)

        txt.see("1.0")
        txt.config(state="disabled")

    def _paint_qs_step(self, key: str, status: str, message: str, duration_text: str) -> None:
        widgets = self._qs_step_widgets.get(key)
        if widgets is None:
            return
        badge, detail, duration = widgets
        label, bg, fg = _STATUS_BADGES.get(status, _STATUS_BADGES[quick_setup.STATUS_PENDING])
        badge.config(text=label, bg=bg, fg=fg)
        detail_fg = {
            quick_setup.STATUS_RUNNING: theme.TEXT_STRONG,
            quick_setup.STATUS_OK: theme.TEXT_STRONG,
            quick_setup.STATUS_WARNING: "#b45309",
            quick_setup.STATUS_FAILED: theme.DANGER,
        }.get(status, theme.MUTED)
        detail.config(text=message, fg=detail_fg)
        duration.config(text=duration_text)

    def _append_qs_activity(self, text: str, tag: str = "info") -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        line = f"[{stamp}] {text}"
        self._qs_activity_lines.append((line, tag))
        txt = self.txt_qs_output
        txt.config(state="normal")
        txt.insert("end", f"{line}\n", tag)
        txt.see("end")
        txt.config(state="disabled")
