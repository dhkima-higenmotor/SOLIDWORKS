"""Installation and registry checks (read-only).

Used by ``swconfig doctor``. Nothing is modified.
"""

from __future__ import annotations

import os
import sys
import unicodedata
from dataclasses import dataclass
from enum import StrEnum

from Solidworks import backup, registry, solidworks
from Solidworks.paths import RepoLayout

MIN_PYTHON = (3, 12)


class Status(StrEnum):
    PASS = "PASS"
    WARN = "WARN"
    FAIL = "FAIL"
    SKIP = "SKIP"


_MARK = {Status.PASS: "OK", Status.WARN: "WARN", Status.FAIL: "FAIL", Status.SKIP: "SKIP"}


@dataclass(frozen=True, slots=True)
class Check:
    status: Status
    title: str
    detail: str = ""


def collect(layout: RepoLayout, version: int | None = None) -> list[Check]:
    """Collect every check in display order."""
    checks: list[Check] = []
    checks.extend(_check_platform())
    checks.append(_check_repository(layout))
    checks.append(_check_team_standard(layout))
    checks.append(_check_installation(solidworks.find_installation(version)))
    checks.append(_check_versions())
    checks.append(_check_running())
    return checks


def _check_platform() -> list[Check]:
    checks = [
        Check(
            Status.PASS if os.name == "nt" else Status.FAIL,
            "Operating system",
            f"{sys.platform}" if os.name == "nt" else f"{sys.platform} (Windows only)",
        )
    ]
    ok = sys.version_info >= MIN_PYTHON
    checks.append(
        Check(
            Status.PASS if ok else Status.FAIL,
            "Python",
            f"{sys.version.split()[0]} (requires >={MIN_PYTHON[0]}.{MIN_PYTHON[1]})",
        )
    )
    return checks


def _check_repository(layout: RepoLayout) -> Check:
    missing = layout.missing_assets()
    if missing:
        return Check(Status.FAIL, "Repository assets", "missing: " + ", ".join(missing))
    return Check(
        Status.PASS, "Repository assets", f"{layout.root} ({len(layout.as_dict())} folders)"
    )


def _check_team_standard(layout: RepoLayout) -> Check:
    item = backup.team_standard(layout.root)
    if item is None:
        return Check(
            Status.WARN,
            "Team standard",
            "backups/standard not found — ask the project administrator to update "
            "backups/standard/.",
        )
    stats = item.option_stats or {}
    detail = f"{item.label} · {item.created[:19].replace('T', ' ')} · {item.value_count:,} values"
    if stats.get("groups"):
        detail += f" · options {stats['groups']} sections"
    return Check(Status.PASS, "Team standard", detail)


def _check_installation(installation: solidworks.Installation | None) -> Check:
    if installation is None:
        return Check(Status.FAIL, "SOLIDWORKS install", "no installation found in the registry.")
    versions = solidworks.installed_versions()
    if not installation.exists:
        return Check(
            Status.FAIL,
            "SOLIDWORKS install",
            f"{installation.version} — executable not found: {installation.exe}",
        )
    return Check(
        Status.PASS,
        "SOLIDWORKS install",
        f"{installation.version} ({installation.folder}) · registered: "
        + ", ".join(str(v) for v in versions),
    )


def _check_versions() -> Check:
    """List every SOLIDWORKS version this PC carries (accumulated installs)."""
    try:
        settings = registry.list_versions()
        installed = registry.list_versions(registry.HKEY_LOCAL_MACHINE)
    except registry.RegistryUnavailableError:
        return Check(Status.SKIP, "Installed versions", "registry unavailable")

    def names(years: list[int]) -> str:
        return ", ".join(str(year) for year in years) if years else "-"

    if not settings and not installed:
        return Check(Status.WARN, "Installed versions", "no SOLIDWORKS version found")

    detail = f"settings trees: {names(settings)} · installed (machine): {names(installed)}"
    if len(settings) > 1:
        detail += " — several versions: backups and restores handle all of them"
    return Check(Status.PASS, "Installed versions", detail)


def _check_running() -> Check:
    if solidworks.is_running():
        return Check(
            Status.WARN, "Running state", "running — close SOLIDWORKS before applying settings."
        )
    return Check(Status.PASS, "Running state", "not running")


def _width(text: str) -> int:
    """Terminal display width (wide characters such as CJK take two cells)."""
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)


def _pad(text: str, width: int) -> str:
    return text + " " * max(0, width - _width(text))


def render(checks: list[Check]) -> str:
    """Render the checks as a readable table."""
    title_width = max((_width(check.title) for check in checks), default=0)
    lines = [
        f"[{_MARK[check.status]:<4}] {_pad(check.title, title_width)}  {check.detail}".rstrip()
        for check in checks
    ]
    lines.append("")
    lines.append(summary(checks))
    return "\n".join(lines)


def summary(checks: list[Check]) -> str:
    counts = {status: sum(1 for check in checks if check.status is status) for status in Status}
    return (
        f"passed {counts[Status.PASS]} · warnings {counts[Status.WARN]} · "
        f"failed {counts[Status.FAIL]} · skipped {counts[Status.SKIP]}"
    )


def exit_code(checks: list[Check]) -> int:
    return 1 if any(check.status is Status.FAIL for check in checks) else 0
