"""Capturing and applying the standard definition.

* :func:`capture` — **defines the current settings of this PC as the standard**.
  Paths inside the repository are stored relatively so other PCs can reuse them.
* :func:`render` — turns the definition into ``standard.toml`` text (git friendly).
* :func:`plan_apply` — builds the plan that applies the definition to this PC.
"""

from __future__ import annotations

import json
import os
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from Solidworks import registry, solidworks
from Solidworks.environment import detect
from Solidworks.paths import RepoLayout
from Solidworks.restore import Op, Plan
from Solidworks.settings import (
    SETTING_SEPARATOR,
    STANDARD_FILE,
    DefaultTemplate,
    FileLocation,
    Standard,
)

HEADER = """\
# SOLIDWORKS standard environment definition
#
# This file is the single source of truth for "SOLIDWORKS on a PC that clones
# this repository must be configured like this".
#   - GUI > Standard > Capture from this system : rewrite this file from this PC
#   - GUI > Standard > Apply standard to system : configure this PC from this file
#
# key / value_name point at the registry location where SOLIDWORKS stores the value:
#   HKEY_CURRENT_USER\\Software\\SolidWorks\\SOLIDWORKS <year>\\<key>  ->  value_name
#
# paths are relative to the repository root (absolute paths and environment
# variables are accepted too).
# mode: merge = keep existing entries and add ours, replace = use only ours
"""


def standard_file_for(base: Path | str) -> Path:
    """Standard definition inside ``base`` when present, else the bundled copy."""
    candidate = Path(base) / "Solidworks" / STANDARD_FILE.name
    if candidate.is_file():
        return candidate
    return STANDARD_FILE


def looks_like_project(base: Path | str) -> bool:
    """Whether ``base`` is a checkout of this project."""
    root = Path(base)
    return (root / "Solidworks").is_dir() or (root / "pyproject.toml").is_file()


def capture_target_for(base: Path | str) -> Path:
    """Where ``Capture from this system`` writes: the base folder's own file."""
    root = Path(base)
    candidate = root / "Solidworks" / STANDARD_FILE.name
    if candidate.is_file() or looks_like_project(root):
        return candidate
    return STANDARD_FILE


def _literal(value: str) -> str:
    """TOML basic string (JSON escaping is compatible)."""
    return json.dumps(value, ensure_ascii=False)


def _relative(path_text: str, root: Path) -> Path | None:
    """Return the normalised absolute path when it lives inside the repository."""
    candidate = Path(path_text)
    try:
        candidate.resolve().relative_to(Path(root))
    except (ValueError, OSError):
        return None
    return candidate


def capture(
    layout: RepoLayout | None = None,
    version: int | None = None,
    source: Standard | None = None,
) -> Standard:
    """Read the current registry values and build the standard definition."""
    layout = layout or RepoLayout.discover()
    source = source or Standard.load(layout=layout)
    versions = solidworks.installed_versions()
    version = version or (max(versions) if versions else None)
    if version is None:
        raise RuntimeError("No SOLIDWORKS version found in the registry.")

    locations: list[FileLocation] = []
    for location in source.file_locations:
        current = registry.read_value(registry.key_path(version, location.key), location.value_name)
        captured = _repo_paths(current, layout.root)
        locations.append(replace(location, paths=tuple(captured or location.paths)))

    templates: list[DefaultTemplate] = []
    for template in source.default_templates:
        current = registry.read_value(registry.key_path(version, template.key), template.value_name)
        path = Path(current) if current else template.path
        templates.append(replace(template, path=path))

    capture_host = detect(layout.root)
    return replace(
        source,
        file_locations=tuple(locations),
        default_templates=tuple(templates),
        meta={
            "captured_at": _now(),
            "captured_host": capture_host.hostname,
            "solidworks": str(version),
        },
    )


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _repo_paths(value: str | None, root: Path) -> list[Path]:
    """Keep only the entries of a ``;`` list that live inside the repository."""
    if not value:
        return []
    found: list[Path] = []
    for item in value.split(SETTING_SEPARATOR):
        text = item.strip()
        if not text:
            continue
        path = _relative(text, root)
        if path is not None:
            found.append(path)
    return found


def render(standard: Standard, layout: RepoLayout | None = None) -> str:
    """Render the standard definition as TOML text."""
    layout = layout or RepoLayout.discover()
    lines: list[str] = [HEADER, "[profile]"]
    lines.append(f"name = {_literal(standard.name)}")
    lines.append(f"description = {_literal(standard.description)}")

    meta = standard.meta or {}
    if meta:
        lines.append("")
        lines.append("[meta]")
        for key, value in meta.items():
            lines.append(f"{key} = {_literal(str(value))}")

    for location in standard.file_locations:
        lines.append("")
        lines.append("[[file_location]]")
        lines.append(f"id = {_literal(location.id)}")
        lines.append(f"label = {_literal(location.label)}")
        lines.append(f"key = {_literal(location.key)}")
        lines.append(f"value_name = {_literal(location.value_name)}")
        lines.append(f"mode = {_literal(location.mode)}")
        paths = ", ".join(_literal(_portable(path, layout.root)) for path in location.paths)
        lines.append(f"paths = [{paths}]")

    for template in standard.default_templates:
        lines.append("")
        lines.append("[[default_template]]")
        lines.append(f"id = {_literal(template.id)}")
        lines.append(f"label = {_literal(template.label)}")
        lines.append(f"key = {_literal(template.key)}")
        lines.append(f"value_name = {_literal(template.value_name)}")
        lines.append(f"path = {_literal(_portable(template.path, layout.root))}")

    return "\n".join(lines) + "\n"


def _portable(path: Path, root: Path) -> str:
    """Relative (slash separated) when inside the repository, absolute otherwise."""
    try:
        return path.resolve().relative_to(Path(root)).as_posix()
    except (ValueError, OSError):
        return str(path)


def save(standard: Standard, path: Path, layout: RepoLayout | None = None) -> Path:
    path = Path(path)
    path.write_text(render(standard, layout), encoding="utf-8")
    return path


def plan_apply(standard: Standard, version: int) -> Plan:
    """Plan that applies the standard definition to the registry."""
    plan = Plan(source_version=version, target_version=version)

    for location in standard.file_locations:
        key = registry.key_path(version, location.key)
        current_entry = registry.read_value(key, location.value_name)
        current_type = (registry.read_typed_value(key, location.value_name) or {}).get(
            "type", "REG_SZ"
        )
        current_items = _split(current_entry)
        expected_items = [str(path) for path in location.paths]
        if current_entry is None:
            kind = "create"
            new_value = location.expected()
        elif location.mode == "replace":
            kind = "same" if _same_list(current_items, expected_items) else "update"
            new_value = location.expected()
        else:
            missing = [item for item in expected_items if not _contains(current_items, item)]
            kind = "update" if missing else "same"
            new_value = (
                SETTING_SEPARATOR.join(current_items + missing) if missing else current_entry
            )
        plan.ops.append(
            Op(
                key=key,
                name=location.value_name,
                type=current_type,
                new=new_value,
                old=current_entry,
                kind=kind,
                source_key=location.id,
            )
        )

    for template in standard.default_templates:
        key = registry.key_path(version, template.key)
        current_entry = registry.read_value(key, template.value_name)
        current_type = (registry.read_typed_value(key, template.value_name) or {}).get(
            "type", "REG_SZ"
        )
        expected = template.expected()
        if current_entry is None:
            kind = "create"
        elif os.path.normcase(current_entry.strip()) == os.path.normcase(expected):
            kind = "same"
        else:
            kind = "update"
        plan.ops.append(
            Op(
                key=key,
                name=template.value_name,
                type=current_type,
                new=expected,
                old=current_entry,
                kind=kind,
                source_key=template.id,
            )
        )
    return plan


def _split(value: str | None) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in value.split(SETTING_SEPARATOR) if item.strip()]


def _contains(items: list[str], expected: str) -> bool:
    target = os.path.normcase(expected.strip())
    return any(os.path.normcase(item) == target for item in items)


def _same_list(current: list[str], expected: list[str]) -> bool:
    return len(current) == len(expected) and all(_contains(current, item) for item in expected)
