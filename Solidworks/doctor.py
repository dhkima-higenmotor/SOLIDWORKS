"""Installation and registry checks (read-only).

Used by ``swconfig doctor``. Nothing is modified.
"""

from __future__ import annotations

import os
import sys
import unicodedata
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from Solidworks import registry, solidworks
from Solidworks.paths import RepoLayout
from Solidworks.settings import SETTING_SEPARATOR, Standard, StandardError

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


def collect(
    layout: RepoLayout,
    standard_path: Path | None = None,
    version: int | None = None,
) -> list[Check]:
    """Collect every check in display order."""
    checks: list[Check] = []
    checks.extend(_check_platform())
    checks.append(_check_repository(layout))

    standard: Standard | None = None
    try:
        standard = Standard.load(standard_path, layout)
    except StandardError as exc:
        checks.append(Check(Status.FAIL, "Standard definition", str(exc)))
    else:
        checks.append(
            Check(
                Status.PASS,
                "Standard definition",
                f"{standard.name} "
                f"(file locations {len(standard.file_locations)}, "
                f"default templates {len(standard.default_templates)})",
            )
        )
        missing = standard.missing_targets()
        checks.append(
            Check(
                Status.WARN if missing else Status.PASS,
                "Referenced files",
                "all present" if not missing else "missing: " + ", ".join(str(p) for p in missing),
            )
        )

    installation = solidworks.find_installation(version)
    checks.append(_check_installation(installation))
    checks.append(_check_running())

    if standard is not None and installation is not None:
        checks.extend(_check_registry(standard, installation.version))
    else:
        checks.append(
            Check(Status.SKIP, "Registry comparison", "no standard definition or install info.")
        )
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


def _check_running() -> Check:
    if solidworks.is_running():
        return Check(
            Status.WARN, "Running state", "running — close SOLIDWORKS before applying settings."
        )
    return Check(Status.PASS, "Running state", "not running")


def _check_registry(standard: Standard, version: int) -> list[Check]:
    checks: list[Check] = []
    for location in standard.file_locations:
        path = registry.key_path(version, location.key)
        current = registry.read_value(path, location.value_name)
        if current is None:
            checks.append(Check(Status.WARN, location.label, "not set — using defaults"))
            continue
        absent = [p for p in location.paths if not _contains(current, str(p))]
        if absent:
            checks.append(
                Check(
                    Status.WARN,
                    location.label,
                    "missing standard path: " + ", ".join(str(p) for p in absent),
                )
            )
        else:
            checks.append(Check(Status.PASS, location.label, current))

    for template in standard.default_templates:
        path = registry.key_path(version, template.key)
        current = registry.read_value(path, template.value_name)
        expected = template.expected()
        if current is None:
            checks.append(Check(Status.WARN, template.label, f"not set (standard: {expected})"))
        elif _same_path(current, expected):
            checks.append(Check(Status.PASS, template.label, current))
        else:
            checks.append(
                Check(Status.WARN, template.label, f"current: {current} (standard: {expected})")
            )
    return checks


def _contains(value: str, expected: str) -> bool:
    """Whether a ``;`` separated list contains ``expected`` (case-insensitive)."""
    target = os.path.normcase(expected.strip())
    items = (item.strip() for item in value.split(SETTING_SEPARATOR))
    return any(os.path.normcase(item) == target for item in items)


def _same_path(left: str, right: str) -> bool:
    return os.path.normcase(left.strip()) == os.path.normcase(right.strip())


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
