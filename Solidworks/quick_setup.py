"""One-click Quick Setup — back up existing settings, apply team standards and install fonts.

Runs four steps in sequence with no interactive prompts:

1. **Backup** — automatically back up existing SOLIDWORKS and SmartCAD settings
   before any restore begins.
2. **SOLIDWORKS** — restore ``backups/standard`` onto this PC (auto first-run
   initialization if needed, automatic path remapping/fixing, path verification).
3. **Add Fonts** — copy and register ``Fonts_TrueType`` for the current user.
4. **SmartCAD** — restore ``SmartCAD/backups/standard`` onto this PC (skip
   gracefully when SmartCAD is not installed; fonts already handled in step 3).

Every step reports structured :class:`ProgressEvent` updates so both the GUI
and CLI can display live progress and a structured completion summary.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from Solidworks import backup, environment, fonts, organize, restore, smartcad, solidworks
from Solidworks.paths import RepoLayout

STATUS_PENDING = "pending"
STATUS_RUNNING = "running"
STATUS_OK = "ok"
STATUS_WARNING = "warning"
STATUS_SKIPPED = "skipped"
STATUS_FAILED = "failed"

STEP_BACKUP = "backup"
STEP_SOLIDWORKS = "solidworks"
STEP_FONTS = "fonts"
STEP_SMARTCAD = "smartcad"

STEP_ORDER: tuple[tuple[str, str, str], ...] = (
    (STEP_BACKUP, "Backup", "Back up existing SOLIDWORKS and SmartCAD settings"),
    (STEP_SOLIDWORKS, "SOLIDWORKS", "Restore team standard (backups/standard)"),
    (STEP_FONTS, "Add Fonts", "Install repository fonts (Fonts_TrueType)"),
    (STEP_SMARTCAD, "SmartCAD", "Restore team standard (SmartCAD/backups/standard)"),
)

STATUS_LABELS: dict[str, str] = {
    STATUS_PENDING: "Pending",
    STATUS_RUNNING: "Running",
    STATUS_OK: "Done",
    STATUS_WARNING: "Warning",
    STATUS_SKIPPED: "Skipped",
    STATUS_FAILED: "Failed",
}


@dataclass(slots=True)
class StepResult:
    """Outcome of one Quick Setup step."""

    key: str
    title: str
    status: str = STATUS_PENDING
    summary: str = ""
    details: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    duration: float = 0.0

    @property
    def status_label(self) -> str:
        return STATUS_LABELS.get(self.status, self.status)


@dataclass(slots=True)
class QuickSetupReport:
    """Aggregated result of a full Quick Setup run."""

    steps: list[StepResult] = field(default_factory=list)
    duration: float = 0.0

    @property
    def overall_status(self) -> str:
        if not self.steps:
            return STATUS_SKIPPED
        statuses = {step.status for step in self.steps}
        if STATUS_FAILED in statuses:
            return STATUS_FAILED
        if STATUS_WARNING in statuses:
            return STATUS_WARNING
        if all(status == STATUS_SKIPPED for status in statuses):
            return STATUS_SKIPPED
        return STATUS_OK

    @property
    def ok(self) -> bool:
        return self.overall_status in (STATUS_OK, STATUS_SKIPPED)

    def counts(self) -> dict[str, int]:
        counts = {
            STATUS_OK: 0,
            STATUS_WARNING: 0,
            STATUS_SKIPPED: 0,
            STATUS_FAILED: 0,
        }
        for step in self.steps:
            if step.status in counts:
                counts[step.status] += 1
        return counts

    def headline(self) -> str:
        counts = self.counts()
        parts: list[str] = []
        if counts[STATUS_OK]:
            parts.append(f"{counts[STATUS_OK]} succeeded")
        if counts[STATUS_WARNING]:
            parts.append(f"{counts[STATUS_WARNING]} warning(s)")
        if counts[STATUS_SKIPPED]:
            parts.append(f"{counts[STATUS_SKIPPED]} skipped")
        if counts[STATUS_FAILED]:
            parts.append(f"{counts[STATUS_FAILED]} failed")
        verdict = {
            STATUS_OK: "Quick Setup complete",
            STATUS_WARNING: "Quick Setup complete with warnings",
            STATUS_SKIPPED: "Quick Setup finished (nothing applied)",
            STATUS_FAILED: "Quick Setup finished with errors",
        }.get(self.overall_status, "Quick Setup finished")
        detail = ", ".join(parts) if parts else "no steps"
        return f"{verdict} — {detail} ({self.duration:.1f}s)"

    def format_summary(self) -> str:
        """Render a multi-line human-readable summary of every step."""
        lines: list[str] = [self.headline(), ""]
        for idx, step in enumerate(self.steps, 1):
            badge = step.status_label.upper()
            lines.append(f"{idx}. [{badge}] {step.title} ({step.duration:.1f}s)")
            if step.summary:
                lines.append(f"   {step.summary}")
            for detail in step.details:
                lines.append(f"   - {detail}")
            for warning in step.warnings:
                lines.append(f"   ! {warning}")
            for error in step.errors:
                lines.append(f"   x {error}")
            lines.append("")

        applied_any = any(
            step.status in (STATUS_OK, STATUS_WARNING)
            and "already up to date" not in step.summary.casefold()
            for step in self.steps
        )
        if applied_any:
            lines.append(
                "Next step: restart SOLIDWORKS and SmartCAD (if open) to apply all settings "
                "and fonts."
            )
        return "\n".join(lines).rstrip()


@dataclass(frozen=True, slots=True)
class ProgressEvent:
    """Real-time notification emitted while Quick Setup runs."""

    kind: str  # "step_start" | "step_progress" | "log" | "step_done" | "done"
    step_key: str = ""
    title: str = ""
    message: str = ""
    level: str = "info"  # "info" | "success" | "warning" | "error"
    step_index: int = 0
    total_steps: int = len(STEP_ORDER)
    step_result: StepResult | None = None
    report: QuickSetupReport | None = None


EventCallback = Callable[[ProgressEvent], None]


StepRunner = Callable[
    [RepoLayout, Callable[[str], None], Callable[[str, str], None]],
    StepResult,
]


def run_quick_setup(
    layout: RepoLayout,
    *,
    on_event: EventCallback | None = None,
) -> QuickSetupReport:
    """Back up existing settings, then run SOLIDWORKS restore, Add Fonts, and SmartCAD restore."""
    emit: EventCallback = on_event or (lambda _event: None)
    started = time.monotonic()
    total = len(STEP_ORDER)
    runners: dict[str, StepRunner] = {
        STEP_BACKUP: _run_backup_step,
        STEP_SOLIDWORKS: _run_solidworks_step,
        STEP_FONTS: _run_fonts_step,
        STEP_SMARTCAD: _run_smartcad_step,
    }

    results: list[StepResult] = []
    for index, (step_key, title, description) in enumerate(STEP_ORDER, 1):
        emit(
            ProgressEvent(
                kind="step_start",
                step_key=step_key,
                title=title,
                message=description,
                step_index=index,
                total_steps=total,
            )
        )
        step_started = time.monotonic()

        def emit_progress(
            msg: str, *, _k: str = step_key, _t: str = title, _i: int = index
        ) -> None:
            emit(
                ProgressEvent(
                    kind="step_progress",
                    step_key=_k,
                    title=_t,
                    message=msg,
                    step_index=_i,
                    total_steps=total,
                )
            )

        def emit_log(
            msg: str,
            level: str = "info",
            *,
            _k: str = step_key,
            _t: str = title,
            _i: int = index,
        ) -> None:
            emit(
                ProgressEvent(
                    kind="log",
                    step_key=_k,
                    title=_t,
                    message=msg,
                    level=level,
                    step_index=_i,
                    total_steps=total,
                )
            )

        try:
            step_result = runners[step_key](layout, emit_progress, emit_log)
        except Exception as exc:  # noqa: BLE001 - isolate step failure so remaining steps run
            step_result = StepResult(
                key=step_key,
                title=title,
                status=STATUS_FAILED,
                summary=str(exc),
                errors=[str(exc)],
            )
            emit_log(f"{title} failed: {exc}", "error")
        step_result.duration = max(0.0, time.monotonic() - step_started)
        results.append(step_result)
        emit(
            ProgressEvent(
                kind="step_done",
                step_key=step_key,
                title=title,
                message=step_result.summary,
                level=_level_for_status(step_result.status),
                step_index=index,
                total_steps=total,
                step_result=step_result,
            )
        )

    report = QuickSetupReport(steps=results, duration=max(0.0, time.monotonic() - started))
    emit(
        ProgressEvent(
            kind="done",
            message=report.headline(),
            level=_level_for_status(report.overall_status),
            step_index=total,
            total_steps=total,
            report=report,
        )
    )
    return report


def _level_for_status(status: str) -> str:
    return {
        STATUS_OK: "success",
        STATUS_WARNING: "warning",
        STATUS_SKIPPED: "info",
        STATUS_FAILED: "error",
    }.get(status, "info")


# ---------------------------------------------------------------------------
# Step 1: Pre-restore backup (SOLIDWORKS + SmartCAD)
# ---------------------------------------------------------------------------
def _run_backup_step(
    layout: RepoLayout,
    progress: Callable[[str], None],
    log: Callable[[str, str], None],
) -> StepResult:
    result = StepResult(key=STEP_BACKUP, title="Backup")
    saved_targets: list[str] = []
    skipped_targets: list[str] = []

    # 1a. SOLIDWORKS existing settings
    progress("Backing up existing SOLIDWORKS settings...")
    env = environment.detect(layout.root)
    if env.sw_version is None:
        skipped_targets.append("SOLIDWORKS (not installed)")
        log("SOLIDWORKS is not installed; skipping SOLIDWORKS backup.", "info")
    elif solidworks.needs_first_run(env.sw_version):
        skipped_targets.append(f"SOLIDWORKS {env.sw_version} (not initialized yet)")
        log(
            f"SOLIDWORKS {env.sw_version} has no existing user settings yet; "
            "skipping SOLIDWORKS backup.",
            "info",
        )
    else:
        try:
            sw_backup = backup.create(
                backup.backup_root(layout.root),
                env,
                label="Before Quick Setup",
            )
        except Exception as exc:  # noqa: BLE001 - continue to SmartCAD backup
            result.warnings.append(f"SOLIDWORKS backup failed: {exc}")
            log(f"SOLIDWORKS backup failed: {exc}", "warning")
        else:
            saved_targets.append(f"SOLIDWORKS ({sw_backup.value_count:,} values)")
            result.details.append(f"SOLIDWORKS backup: {sw_backup.path}")
            log(f"SOLIDWORKS backup created: {sw_backup.path}", "info")

    # 1b. SmartCAD existing settings
    progress("Backing up existing SmartCAD settings...")
    if not smartcad.is_installed():
        skipped_targets.append("SmartCAD (not installed)")
        log("SmartCAD is not installed; skipping SmartCAD backup.", "info")
    else:
        product = smartcad.current_product()
        if product is None or not product.data_exists:
            skipped_targets.append("SmartCAD (no existing profile)")
            log("No existing SmartCAD profile folder found; skipping SmartCAD backup.", "info")
        else:
            try:
                sc_backup = smartcad.create(
                    smartcad.backup_root(layout.root),
                    label="Before Quick Setup",
                    product=product,
                    repo_root=layout.root,
                )
            except Exception as exc:  # noqa: BLE001 - non-fatal warning
                result.warnings.append(f"SmartCAD backup failed: {exc}")
                log(f"SmartCAD backup failed: {exc}", "warning")
            else:
                saved_targets.append(
                    f"SmartCAD ({sc_backup.file_count} files, {sc_backup.value_count:,} values)"
                )
                result.details.append(f"SmartCAD backup: {sc_backup.path}")
                log(f"SmartCAD backup created: {sc_backup.path}", "info")

    if skipped_targets:
        result.details.append("Skipped: " + ", ".join(skipped_targets))

    if result.warnings:
        result.status = STATUS_WARNING
        result.summary = (
            "Backed up " + " · ".join(saved_targets) + " (with warnings)"
            if saved_targets
            else "Pre-restore backup failed (see warnings)"
        )
    elif saved_targets:
        result.status = STATUS_OK
        result.summary = "Backed up " + " · ".join(saved_targets)
    else:
        result.status = STATUS_SKIPPED
        result.summary = "No existing SOLIDWORKS or SmartCAD settings to back up"

    log(f"Backup: {result.summary}", _level_for_status(result.status))
    return result


# ---------------------------------------------------------------------------
# Step 2: SOLIDWORKS team standard restore
# ---------------------------------------------------------------------------
def _run_solidworks_step(
    layout: RepoLayout,
    progress: Callable[[str], None],
    log: Callable[[str, str], None],
) -> StepResult:
    result = StepResult(key=STEP_SOLIDWORKS, title="SOLIDWORKS")

    progress("Loading SOLIDWORKS team standard...")
    source = backup.team_standard(layout.root)
    if source is None:
        result.status = STATUS_FAILED
        result.summary = "Team standard backup not found (backups/standard)"
        result.errors.append("backups/standard/manifest.json was not found.")
        log(result.summary, "error")
        return result

    log(
        f"Loaded SOLIDWORKS standard: {source.label} (SOLIDWORKS {source.sw_version or '-'})",
        "info",
    )

    progress("Detecting SOLIDWORKS installation...")
    env = environment.detect(layout.root)
    if env.sw_version is None:
        result.status = STATUS_SKIPPED
        result.summary = "SOLIDWORKS is not installed on this PC"
        result.details.append("No SOLIDWORKS installation detected; skipped.")
        log(result.summary, "info")
        return result

    if solidworks.is_running():
        result.status = STATUS_WARNING
        result.summary = "SOLIDWORKS is running — close it and run Quick Setup again"
        result.warnings.append(
            "Skipped SOLIDWORKS restore because SLDWORKS.exe is currently running."
        )
        log(result.summary, "warning")
        return result

    target_env = restore.target_environment(env, None)
    gap_issue = restore.version_gap_issue(source.sw_version, target_env.sw_version)
    if gap_issue:
        result.status = STATUS_FAILED
        result.summary = (
            f"Version gap too large (standard {source.sw_version} vs PC {target_env.sw_version})"
        )
        result.errors.append(gap_issue.splitlines()[0])
        log(result.summary, "error")
        return result

    keep_year, org_plan = organize.plan_keep_latest(env=env, running=False)
    if keep_year is not None and org_plan is not None:
        older = ", ".join(f"SOLIDWORKS {year}" for year in org_plan.years)
        note = (
            f"Multiple SOLIDWORKS versions detected ({older}); restoring into SOLIDWORKS "
            f"{keep_year}. Use Dashboard > Organize to remove older versions."
        )
        result.details.append(note)
        log(note, "info")

    if target_env.sw_version is not None and solidworks.needs_first_run(target_env.sw_version):
        progress(f"Initializing SOLIDWORKS {target_env.sw_version} (first-time launch)...")
        log(
            f"SOLIDWORKS {target_env.sw_version} has not been launched yet; "
            "initializing automatically...",
            "info",
        )
        ok, message = solidworks.initialize_first_run(
            target_env.sw_version,
            on_log=lambda line: log(line, "info"),
        )
        if not ok:
            result.status = STATUS_FAILED
            result.summary = f"First-run initialization failed: {message}"
            result.errors.append(message)
            log(result.summary, "error")
            return result
        log(f"SOLIDWORKS {target_env.sw_version} initialized.", "success")
        env = environment.detect(layout.root)
        target_env = restore.target_environment(env, None)
        gap_issue = restore.version_gap_issue(source.sw_version, target_env.sw_version)
        if gap_issue:
            result.status = STATUS_FAILED
            result.summary = (
                f"Version gap too large (standard {source.sw_version} vs PC "
                f"{target_env.sw_version})"
            )
            result.errors.append(gap_issue.splitlines()[0])
            log(result.summary, "error")
            return result

    progress("Building restore plan...")
    plan = restore.plan_restore(source, target_env, scope=restore.SCOPE_ALL, fix_paths=True)
    version_note = plan.version_note() or (
        f"SOLIDWORKS {target_env.sw_version}" if target_env.sw_version else ""
    )
    counts = plan.counts()
    log(f"Restore plan: {plan.summary()}", "info")

    if plan.auto_fixes:
        result.details.append(f"Auto-fixed {len(plan.auto_fixes)} missing folder path(s)")
    if plan.skipped_versions:
        result.details.append(f"Skipped versions: {plan.skipped_note()}")

    if counts["create"] + counts["update"] == 0:
        advisories = restore.collect_advisories(plan, target_env)
        for item in advisories:
            result.details.append(f"Note [{item.title}]: {item.detail.splitlines()[0]}")
        result.status = STATUS_OK
        suffix = f" ({version_note})" if version_note else ""
        result.summary = f"Already up to date{suffix}"
        result.details.append(
            f"Matches team standard '{source.label}' ({counts['same']:,} values checked)"
        )
        log(f"SOLIDWORKS: {result.summary}", "success")
        return result

    progress(f"Applying {counts['create']} addition(s) and {counts['update']} change(s)...")
    exec_result = restore.execute(plan)
    result.details.append(
        f"Applied {exec_result.written:,} registry value(s) from '{source.label}'"
        + (f" ({version_note})" if version_note else "")
    )
    if exec_result.failed:
        for err in exec_result.errors[:10]:
            result.errors.append(err)
            log(err, "error")
        if len(exec_result.errors) > 10:
            result.errors.append(f"... {len(exec_result.errors) - 10} more error(s)")

    progress("Verifying restored paths...")
    issues = restore.verify_paths(plan)
    if issues:
        result.warnings.append(f"{len(issues)} path setting(s) point to missing locations")
        for issue in issues[:5]:
            line = f"{issue.name}: {issue.path}"
            result.warnings.append(line)
            log(f"Missing SOLIDWORKS path — {line}", "warning")
        if len(issues) > 5:
            result.warnings.append(f"... {len(issues) - 5} more missing path(s)")

    advisories = restore.collect_advisories(plan, target_env)
    for item in advisories:
        note = f"Note [{item.title}]: {item.detail.splitlines()[0]}"
        result.details.append(note)
        log(note, "info")

    if exec_result.failed and exec_result.written == 0:
        result.status = STATUS_FAILED
        result.summary = f"Restore failed ({exec_result.failed} error(s))"
    elif exec_result.failed:
        result.status = STATUS_WARNING
        result.summary = f"{exec_result.written:,} applied, {exec_result.failed} failed"
    elif issues:
        result.status = STATUS_WARNING
        result.summary = f"{exec_result.written:,} entries applied · {len(issues)} missing path(s)"
    else:
        result.status = STATUS_OK
        suffix = f" · {version_note}" if version_note else ""
        result.summary = f"{exec_result.written:,} entries applied{suffix}"

    log(f"SOLIDWORKS: {result.summary}", _level_for_status(result.status))
    return result


# ---------------------------------------------------------------------------
# Step 2: Add Fonts
# ---------------------------------------------------------------------------
def _run_fonts_step(
    layout: RepoLayout,
    progress: Callable[[str], None],
    log: Callable[[str, str], None],
) -> StepResult:
    result = StepResult(key=STEP_FONTS, title="Add Fonts")

    progress("Scanning repository fonts...")
    try:
        plan = fonts.build_plan(layout.fonts_truetype, register=True)
    except fonts.FontError as exc:
        result.status = STATUS_FAILED
        result.summary = str(exc)
        result.errors.append(str(exc))
        log(f"Add Fonts failed: {exc}", "error")
        return result

    log(f"Fonts plan: {plan.summary()}", "info")
    if not plan.to_copy and not plan.to_register:
        result.status = STATUS_OK
        result.summary = f"Already up to date ({len(plan.statuses)} font(s) installed)"
        result.details.append(f"Destination: {plan.destination}")
        log(f"Add Fonts: {result.summary}", "success")
        return result

    progress(
        f"Installing {len(plan.to_copy)} font file(s) and registering "
        f"{len(plan.to_register)} font(s)..."
    )
    report = fonts.execute(plan, on_log=lambda line: log(line, "info"))
    result.details.append(f"Destination: {plan.destination}")
    if report.errors:
        for err in report.errors:
            result.errors.append(err)
            log(err, "error")
        result.status = (
            STATUS_FAILED if not report.copied and not report.registered else STATUS_WARNING
        )
    else:
        result.status = STATUS_OK

    result.summary = report.summary()
    log(f"Add Fonts: {result.summary}", _level_for_status(result.status))
    return result


# ---------------------------------------------------------------------------
# Step 3: SmartCAD team standard restore
# ---------------------------------------------------------------------------
def _run_smartcad_step(
    layout: RepoLayout,
    progress: Callable[[str], None],
    log: Callable[[str, str], None],
) -> StepResult:
    result = StepResult(key=STEP_SMARTCAD, title="SmartCAD")

    progress("Checking SmartCAD installation...")
    if not smartcad.is_installed():
        result.status = STATUS_SKIPPED
        result.summary = "SmartCAD is not installed on this PC"
        result.details.append("Install SmartCAD first if needed, then run Quick Setup again.")
        log(result.summary, "info")
        return result

    sc_root = smartcad.backup_root(layout.root)
    source = smartcad.team_standard(sc_root)
    if source is None:
        result.status = STATUS_FAILED
        result.summary = "SmartCAD team standard not found (SmartCAD/backups/standard)"
        result.errors.append("SmartCAD/backups/standard/manifest.json was not found.")
        log(result.summary, "error")
        return result

    if smartcad.is_running():
        result.status = STATUS_WARNING
        result.summary = "SmartCAD is running — close it and run Quick Setup again"
        result.warnings.append(
            "Skipped SmartCAD restore because SmartCAD.exe is currently running."
        )
        log(result.summary, "warning")
        return result

    progress("Preparing SmartCAD restore plan...")
    try:
        plan = smartcad.plan_restore(
            source,
            repo_root=layout.root,
            install_fonts=False,  # Repository fonts were already handled in Step 2.
            clean_leftovers=True,
        )
    except smartcad.SmartCadNotInstalledError as exc:
        result.status = STATUS_SKIPPED
        result.summary = str(exc)
        log(result.summary, "info")
        return result
    except smartcad.SmartCadError as exc:
        result.status = STATUS_FAILED
        result.summary = str(exc)
        result.errors.append(str(exc))
        log(f"SmartCAD restore plan failed: {exc}", "error")
        return result

    if plan.empty:
        result.status = STATUS_SKIPPED
        result.summary = "SmartCAD team standard contains no settings"
        log(result.summary, "info")
        return result

    log(f"SmartCAD plan: {plan.summary()}", "info")
    if plan.profile_renamed:
        result.details.append(f"Profile renamed: {plan.source_profile} -> {plan.target_profile}")
    if plan.adapted_language:
        result.details.append(f"UI language adapted to {plan.adapted_language}")
    for warning in plan.warnings:
        result.warnings.append(warning)
        log(f"SmartCAD warning: {warning}", "warning")

    progress(f"Restoring {len(plan.files)} file(s) and {plan.value_count:,} registry value(s)...")
    try:
        report = smartcad.execute(
            plan,
            on_log=lambda line: log(line, "info"),
            install_fonts=False,
            clean_leftovers=True,
        )
    except smartcad.SmartCadError as exc:
        result.status = STATUS_FAILED
        result.summary = str(exc)
        result.errors.append(str(exc))
        log(f"SmartCAD restore failed: {exc}", "error")
        return result

    result.details.append(f"Target: {plan.product.name} ({plan.data_dir})")
    if report.admin_cleanup_skipped:
        for folder in report.admin_cleanup_skipped:
            result.details.append(f"Skipped admin-protected leftover folder (optional): {folder}")
        cmd = smartcad.admin_cleanup_command(report.admin_cleanup_skipped)
        result.details.append(f"Remove manually (Admin PowerShell): {cmd}")
        log(f"Optional manual cleanup (Admin PowerShell): {cmd}", "info")
    if report.failures:
        for failure in report.failures[:10]:
            result.errors.append(failure)
            log(failure, "error")
        if len(report.failures) > 10:
            result.errors.append(f"... {len(report.failures) - 10} more failure(s)")

    progress("Verifying SmartCAD paths...")
    issues = smartcad.verify_paths(plan)
    if issues:
        result.warnings.append(f"{len(issues)} SmartCAD path setting(s) point to missing locations")
        for issue in issues[:5]:
            line = f"{issue.name}: {issue.path}"
            result.warnings.append(line)
            log(f"Missing SmartCAD path — {line}", "warning")
        if len(issues) > 5:
            result.warnings.append(f"... {len(issues) - 5} more missing path(s)")

    if not report.ok and report.files == 0 and report.values == 0:
        result.status = STATUS_FAILED
        result.summary = report.summary()
    elif not report.ok:
        result.status = STATUS_WARNING
        result.summary = report.summary()
    elif issues or plan.lfs_pointers:
        result.status = STATUS_WARNING
        result.summary = (
            f"{report.files} file(s), {report.values:,} value(s) restored · "
            f"{len(issues)} missing path(s)"
            if issues
            else report.summary()
        )
    else:
        result.status = STATUS_OK
        result.summary = report.summary()

    log(f"SmartCAD: {result.summary}", _level_for_status(result.status))
    return result
