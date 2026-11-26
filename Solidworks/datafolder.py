"""Consolidate ``C:\\SOLIDWORKS Data`` copies left by repeated installs.

Every SOLIDWORKS install creates a Toolbox/Hole Wizard data folder. Installing
again next to an existing one makes Windows pick ``SOLIDWORKS Data (1)``,
``(2)``, ... and the folders pile up (about 500 MB each).

This module finds the folder the remaining SOLIDWORKS actually uses (the
``Toolbox Data Location`` setting), renames it to the plain
``C:\\SOLIDWORKS Data`` name, points the settings at the new path and removes
the other copies.
"""

from __future__ import annotations

import re
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from Solidworks import registry
from Solidworks.organize import ps_quote, run_elevated

BASE = Path(r"C:\SOLIDWORKS Data")
PREFIX = "solidworks data"
SETTING_KEY = "General"
SETTING_VALUE = "Toolbox Data Location"

#: Number of ``C:\\SOLIDWORKS Data (n)`` junctions created for older links
LINK_COUNT = 9

#: A real Toolbox data folder contains at least one of these
MARKERS = ("lang", "browser", "swbrowser.sldedb")

RUNNING_ERROR = "SOLIDWORKS is running. Close it before moving the data folder."


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------
def _looks_like_data(path: Path) -> bool:
    try:
        return path.is_dir() and any((path / marker).exists() for marker in MARKERS)
    except OSError:
        return False


def candidates(root: Path | None = None) -> list[Path]:
    """Every ``SOLIDWORKS Data*`` folder next to ``BASE`` (plain name included)."""
    root = root or BASE.parent
    found: list[Path] = []
    try:
        children = sorted(root.iterdir())
    except OSError:
        return found
    for child in children:
        try:
            if child.is_dir() and child.name.lower().startswith(PREFIX):
                found.append(child)
        except OSError:
            continue
    return found


def setting_path(version: int) -> Path | None:
    """``Toolbox Data Location`` of ``version`` (HKCU first, then HKLM)."""
    key = registry.join_path(registry.key_path(version), SETTING_KEY)
    try:
        for hive in (registry.HKEY_CURRENT_USER, registry.HKEY_LOCAL_MACHINE):
            value = registry.read_value(key, SETTING_VALUE, hive=hive)
            if value:
                return Path(value.rstrip("\\/"))
    except registry.RegistryUnavailableError:
        return None
    return None


def _iter_values(hive, limit: int = 12):
    """Yield ``(key, name, type, data)`` for text values below ``Software\\SolidWorks``."""
    root = registry.SW_ROOT

    def walk(path: str, depth: int):
        if depth > limit:
            return
        try:
            values = registry.dump_values(path, hive)
        except (OSError, registry.RegistryUnavailableError):
            values = {}
        for name, entry in values.items():
            if entry.get("type") in registry.TEXT_TYPES:
                yield path, name, str(entry.get("type")), str(entry.get("data") or "")
        try:
            subkeys = registry.read_subkeys(path, hive)
        except (OSError, registry.RegistryUnavailableError):
            subkeys = []
        for sub in subkeys:
            yield from walk(registry.join_path(path, sub), depth + 1)

    try:
        yield from walk(root, 0)
    except registry.RegistryUnavailableError:
        return


def references(path: Path) -> list[tuple[str, str, str, str, str]]:
    """Settings whose text mentions ``path``: ``(hive, key, name, type, data)``."""
    needle = re.compile(re.escape(str(path)), re.IGNORECASE)
    found: list[tuple[str, str, str, str, str]] = []
    for hive, label in (
        (registry.HKEY_CURRENT_USER, "HKCU"),
        (registry.HKEY_LOCAL_MACHINE, "HKLM"),
    ):
        for key, name, type_name, data in _iter_values(hive):
            if needle.search(data):
                found.append((label, key, name, type_name, data))
    return found


def rewritten(text: str, old: Path, new: Path) -> str:
    """Replace ``old`` with ``new`` in a setting, keeping any trailing separator."""
    pattern = re.compile(re.escape(str(old)), re.IGNORECASE)
    return pattern.sub(lambda _match: str(new), text)


def is_link(path: Path) -> bool:
    """True for a symbolic link or a directory junction."""
    try:
        return path.is_junction() or path.is_symlink()
    except OSError:
        return False


def points_to(link: Path, target: Path) -> bool:
    """True when ``link`` resolves to ``target``."""
    try:
        return link.resolve() == target.resolve()
    except OSError:
        return False


def link_names(base: Path = BASE) -> list[Path]:
    """The numbered names that redirect to ``base`` (``(1)`` .. ``(9)``)."""
    return [base.parent / f"{base.name} ({index})" for index in range(1, LINK_COUNT + 1)]


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------
@dataclass(slots=True)
class DataPlan:
    """What :func:`execute` would do."""

    version: int | None = None
    base: Path = BASE
    in_use: Path | None = None
    delete_base: bool = False
    rename: bool = False
    delete: list[Path] = field(default_factory=list)
    links: list[Path] = field(default_factory=list)
    link_conflicts: list[Path] = field(default_factory=list)
    registry: list[tuple[str, str, str, str, str]] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not (self.delete_base or self.rename or self.delete or self.links or self.registry)

    @property
    def needs_admin(self) -> bool:
        return bool(self.delete_base or self.rename or self.delete or self.links)

    def summary(self) -> str:
        parts: list[str] = []
        if self.rename:
            parts.append(f"rename {self.in_use} -> {self.base}")
        if self.delete_base:
            parts.append(f"delete {self.base}")
        if self.delete:
            parts.append(f"delete {len(self.delete)} folder(s)")
        if self.links:
            parts.append(f"link {len(self.links)} name(s)")
        if self.registry:
            parts.append(f"update {len(self.registry)} setting(s)")
        return " · ".join(parts) if parts else "Nothing to organize."


def plan_data_organize(
    version: int | None,
    running: bool = False,
    base: Path | None = None,
    root: Path | None = None,
) -> DataPlan:
    """Plan the consolidation of the Toolbox data folders."""
    plan = DataPlan(version=version, base=base or BASE)
    if running:
        plan.blockers.append(RUNNING_ERROR)
    if version is None:
        plan.blockers.append("No SOLIDWORKS version to work with.")
        return plan

    base = plan.base
    in_use = setting_path(version)
    folders = candidates(root)
    if in_use is None:
        plan.blockers.append(
            "Cannot tell which data folder SOLIDWORKS uses "
            f"(no {SETTING_KEY}\\{SETTING_VALUE} setting)."
        )
        return plan
    if not in_use.is_dir():
        plan.blockers.append(f"The configured data folder does not exist: {in_use}")
        return plan
    if not _looks_like_data(in_use):
        plan.blockers.append(f"Not a SOLIDWORKS data folder: {in_use}")
        return plan

    plan.in_use = in_use
    if in_use != base:
        if base.exists():
            if _looks_like_data(base):
                plan.delete_base = True
            else:
                plan.warnings.append(f"{base} is not a SOLIDWORKS data folder; it is kept.")
        plan.rename = True
        plan.registry = references(in_use)
        if not plan.registry:
            plan.warnings.append(
                "No setting mentions the current folder; only the folder is moved."
            )
        if in_use.drive.lower() != base.drive.lower():
            plan.warnings.append(
                "The folder is on another drive: Windows copies it instead of moving."
            )

    for folder in folders:
        if folder in (in_use, base):
            continue
        if not _looks_like_data(folder):
            plan.warnings.append(f"Skipped (not a data folder): {folder}")
            continue
        plan.delete.append(folder)

    plan.delete.sort(key=lambda path: str(path))
    _plan_links(plan, base, in_use)
    return plan


def _plan_links(plan: DataPlan, base: Path, in_use: Path) -> None:
    """Add ``(1)``..``(9)`` junctions that redirect to ``base``."""
    for target in link_names(base):
        if target == base:
            continue
        # The folder in use is renamed to base, so its number becomes free.
        if plan.rename and target == in_use:
            plan.links.append(target)
            continue
        if target in plan.delete:
            plan.links.append(target)
            continue
        if is_link(target):
            if points_to(target, base):
                continue  # already redirects to the right folder
            plan.link_conflicts.append(target)
            continue
        if target.exists():
            plan.link_conflicts.append(target)
            continue
        if not plan.rename and not base.is_dir():
            continue
        plan.links.append(target)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------
@dataclass(slots=True)
class DataReport:
    ok: bool = False
    steps: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    remaining: list[str] = field(default_factory=list)

    def summary(self) -> str:
        if not self.ok:
            return "Data path not organized: " + "; ".join(self.failures or ["unknown error"])
        text = f"{len(self.steps)} step(s) done"
        if self.remaining:
            text += f" · {len(self.remaining)} item(s) left"
        return text


def script_for(plan: DataPlan, log_path: Path) -> str:
    """Elevated script: drop/move folders, then update machine-level settings."""
    lines = [
        "$ErrorActionPreference = 'SilentlyContinue'",
        f"$log = {ps_quote(str(log_path))}",
        "Set-Content -LiteralPath $log -Value 'start' -Encoding UTF8",
        "function Step($text) { Add-Content -LiteralPath $log -Value $text -Encoding UTF8 }",
    ]
    if plan.delete_base:
        target = ps_quote(str(plan.base))
        lines += [
            f"Step {ps_quote(f'delete {plan.base}')}",
            f"if (Test-Path -LiteralPath {target}) {{ "
            f"Remove-Item -LiteralPath {target} -Recurse -Force }}",
        ]
    if plan.rename and plan.in_use is not None:
        source = ps_quote(str(plan.in_use))
        target = ps_quote(str(plan.base))
        lines += [
            f"Step {ps_quote(f'move {plan.in_use} -> {plan.base}')}",
            f"if (Test-Path -LiteralPath {source}) {{ "
            f"Move-Item -LiteralPath {source} -Destination {target} -Force }}",
        ]
    for folder in plan.delete:
        target = ps_quote(str(folder))
        lines += [
            f"Step {ps_quote(f'delete {folder}')}",
            f"if (Test-Path -LiteralPath {target}) {{ "
            f"Remove-Item -LiteralPath {target} -Recurse -Force }}",
        ]
    for link in plan.links:
        target = ps_quote(str(link))
        lines += [
            f"Step {ps_quote(f'link {link}')}",
            f"if (-not (Test-Path -LiteralPath {target})) {{ "
            f"New-Item -ItemType Junction -Path {target} "
            f"-Target {ps_quote(str(plan.base))} | Out-Null }}",
        ]
    for hive, key, name, type_name, data in plan.registry:
        if hive != "HKLM" or plan.in_use is None:
            continue
        new_data = rewritten(data, plan.in_use, plan.base)
        ps_type = "ExpandString" if type_name == "REG_EXPAND_SZ" else "String"
        lines += [
            f"Step {ps_quote(f'setting {key}\\{name}')}",
            f"Set-ItemProperty -LiteralPath {ps_quote('HKLM:\\' + key)} "
            f"-Name {ps_quote(name)} -Value {ps_quote(new_data)} -Type {ps_type}",
        ]
    lines.append("Step 'done'")
    return "\n".join(lines) + "\n"


def execute(plan: DataPlan, on_log=None) -> DataReport:
    """Apply the plan (folder moves need administrator rights)."""
    report = DataReport()

    def log(message: str) -> None:
        if on_log is not None:
            on_log(message)

    if plan.blockers:
        report.failures.extend(plan.blockers)
        return report
    if plan.empty:
        report.ok = True
        return report

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    log_path = Path(tempfile.gettempdir()) / f"swconfig-data-{stamp}.log"

    if plan.needs_admin:
        log("Running the elevated cleanup (approve the Windows prompt)…")
        ok, output = run_elevated(script_for(plan, log_path), log_path)
        for line in output.splitlines():
            line = line.strip()
            if line and line not in ("start", "done"):
                report.steps.append(line)
                log(line)
        if not ok:
            report.failures.append(
                "The elevated cleanup did not finish (UAC cancelled?); nothing else was changed."
            )
            return report

    # User-level settings are writable without elevation.
    if plan.in_use is not None:
        for hive, key, name, type_name, data in plan.registry:
            if hive != "HKCU":
                continue
            new_data = rewritten(data, plan.in_use, plan.base)
            try:
                registry.write_typed_value(key, name, type_name, new_data)
            except OSError as exc:
                report.failures.append(f"{key}\\{name}: {exc}")
            else:
                report.steps.append(f"{key}\\{name}")
                log(f"updated {key}\\{name}")

    # Verify: the setting must point at the plain folder, copies must be gone and
    # the numbered names must be links to it.
    if plan.version is not None:
        current = setting_path(plan.version)
        if current is None or current != plan.base:
            report.remaining.append(f"setting still points to {current}")
    for folder in candidates(plan.base.parent):
        if folder == plan.base:
            continue
        if is_link(folder):
            if not points_to(folder, plan.base):
                report.remaining.append(f"{folder} points elsewhere")
            continue
        report.remaining.append(str(folder))
    for link in plan.links:
        if not is_link(link) or not points_to(link, plan.base):
            report.remaining.append(f"link missing: {link}")
    if not plan.base.exists():
        report.remaining.append(f"{plan.base} is missing")

    report.ok = not report.failures and not report.remaining
    return report


def render_plan(plan: DataPlan) -> str:
    """Human readable preview of a data-folder plan."""
    if plan.blockers:
        return "\n".join(plan.blockers)
    if plan.empty:
        return f"{plan.base} is already the only data folder in use."

    lines = [plan.summary(), ""]
    if plan.rename and plan.in_use is not None:
        lines.append(f"in use now: {plan.in_use}")
        lines.append(f"new path  : {plan.base}")
        if plan.delete_base:
            lines.append(f"delete    : {plan.base} (not used by SOLIDWORKS)")
    for folder in plan.delete:
        lines.append(f"delete    : {folder}")
    if plan.links:
        lines.append(
            f"link      : {len(plan.links)} name(s) -> {plan.base} "
            f"({', '.join(link.name for link in plan.links[:3])}"
            + (", …" if len(plan.links) > 3 else "")
            + ")"
        )
    for conflict in plan.link_conflicts:
        lines.append(f"keep      : {conflict} (not a link)")
    for hive, key, name, _type_name, data in plan.registry:
        lines.append(f"setting   : {hive}\\{key}\\{name} = {data}")
    if plan.warnings:
        lines += ["", *plan.warnings]
    return "\n".join(lines)


__all__ = [
    "BASE",
    "DataPlan",
    "DataReport",
    "candidates",
    "execute",
    "plan_data_organize",
    "references",
    "rewritten",
    "script_for",
    "setting_path",
]
