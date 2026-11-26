"""Backup restore.

Two steps:

1. :func:`plan_restore` compares a backup with the current PC and produces an
   **apply plan** only. Path remapping, SOLIDWORKS version changes and the
   add/change/same classification all happen here.
2. :func:`execute` writes just the values that actually differ.

Showing the plan first means the user can review every change before applying.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from Solidworks import options, registry, solidworks, suggest
from Solidworks.backup import VOLATILE_KEYS, Backup
from Solidworks.environment import Environment
from Solidworks.remap import PathRule, Remapper, build_rules, looks_absolute

#: Display labels per operation kind
KIND_LABELS = {"create": "Add", "update": "Change", "same": "Same"}

#: Restore everything the backup contains
SCOPE_ALL = "all"
#: Restore only the Tools > Options registry tree (SOLIDWORKS <year> node)
SCOPE_OPTIONS = "options"


@dataclass(frozen=True, slots=True)
class Unresolved:
    """A path that could not be adjusted automatically."""

    key: str
    name: str
    path: str


@dataclass(frozen=True, slots=True)
class AutoFix:
    """A path that was corrected automatically while building the plan."""

    key: str
    name: str
    old: str
    new: str
    reason: str


@dataclass(frozen=True, slots=True)
class PathIssue:
    """A path setting that still does not exist after the restore."""

    key: str
    name: str
    path: str


@dataclass(frozen=True, slots=True)
class Op:
    """One registry value to apply."""

    key: str
    name: str
    type: str
    new: object
    old: object | None
    kind: str
    old_type: str | None = None
    source_key: str = ""
    note: str = ""

    @property
    def label(self) -> str:
        return KIND_LABELS.get(self.kind, self.kind)

    @property
    def display_new(self) -> str:
        return _short(self.new)

    @property
    def display_old(self) -> str:
        return "(none)" if self.old is None else _short(self.old)


def _short(value: object, limit: int = 120) -> str:
    items = (
        ";".join(str(item) for item in value) if isinstance(value, (list, tuple)) else str(value)
    )
    return items if len(items) <= limit else items[: limit - 3] + "..."


@dataclass(slots=True)
class Plan:
    """Restore / apply plan."""

    ops: list[Op] = field(default_factory=list)
    unresolved: list[Unresolved] = field(default_factory=list)
    missing: list[Unresolved] = field(default_factory=list)
    auto_fixes: list[AutoFix] = field(default_factory=list)
    rules: list[PathRule] = field(default_factory=list)
    source_version: int | None = None
    target_version: int | None = None
    scope: str = SCOPE_ALL
    #: source version -> target version (``None`` = version skipped)
    version_map: dict[int, int | None] = field(default_factory=dict)
    #: source versions that are not restored here, with the reason
    skipped_versions: dict[int, str] = field(default_factory=dict)

    @property
    def changes(self) -> list[Op]:
        return [op for op in self.ops if op.kind != "same"]

    def counts(self) -> dict[str, int]:
        counts = {"create": 0, "update": 0, "same": 0}
        for op in self.ops:
            counts[op.kind] = counts.get(op.kind, 0) + 1
        return counts

    @property
    def has_warnings(self) -> bool:
        return bool(self.unresolved or self.missing)

    def summary(self) -> str:
        counts = self.counts()
        parts = [
            f"Add {counts['create']}",
            f"Change {counts['update']}",
            f"Same {counts['same']}",
        ]
        if self.unresolved:
            parts.append(f"Needs review {len(self.unresolved)}")
        if self.missing:
            parts.append(f"Missing target {len(self.missing)}")
        if self.auto_fixes:
            parts.append(f"Auto-fixed {len(self.auto_fixes)}")
        if self.skipped_versions:
            parts.append(f"Skipped {len(self.skipped_versions)} version(s)")
        return " · ".join(parts)

    def version_note(self) -> str:
        """Human readable version mapping, e.g. ``SOLIDWORKS 2025 -> 2026``."""
        active = {
            source: target for source, target in self.version_map.items() if target is not None
        }
        if not active:
            if not self.source_version or not self.target_version:
                return ""
            if self.source_version == self.target_version:
                return f"SOLIDWORKS {self.target_version}"
            return f"SOLIDWORKS {self.source_version} -> {self.target_version}"
        if len(active) == 1:
            source, target = next(iter(active.items()))
            if source == target:
                return f"SOLIDWORKS {target}"
            return f"SOLIDWORKS {source} -> {target}"
        return "SOLIDWORKS " + " · ".join(
            f"{source}->{target}" if source != target else str(target)
            for source, target in sorted(active.items(), reverse=True)
        )

    def skipped_note(self) -> str:
        """Why some SOLIDWORKS version trees are not restored here."""
        if not self.skipped_versions:
            return ""
        return "; ".join(
            f"SOLIDWORKS {year}: {reason}" for year, reason in sorted(self.skipped_versions.items())
        )


def build_version_map(
    source_versions: list[int],
    target_versions: list[int],
    target_version: int | None,
) -> dict[int, int | None]:
    """Decide which SOLIDWORKS version subtree goes where.

    * the newest version in the backup is applied to this PC's newest version
    * other versions are restored into the same version when it is installed here
    * versions that are not installed here are skipped (no orphan keys)
    """
    installed = set(target_versions)
    if not source_versions:
        return {}
    newest_source = max(source_versions)
    newest_target = target_version or newest_source

    mapping: dict[int, int | None] = {newest_source: newest_target}
    used: set[int] = {newest_target}
    for year in sorted(source_versions, reverse=True):
        if year == newest_source:
            continue
        if year in installed and year not in used:
            mapping[year] = year
            used.add(year)
        else:
            mapping[year] = None
    return mapping


def version_map_for(backup: Backup, target: Environment) -> dict[int, int | None]:
    source_versions = options.tree_versions(backup.tree)
    if not source_versions and backup.sw_version:
        source_versions = [backup.sw_version]
    return build_version_map(source_versions, solidworks.installed_versions(), target.sw_version)


def retarget_key(path: str, source_version: int | None, target_version: int | None) -> str:
    """Replace the ``SOLIDWORKS 2026`` node with the target version node."""
    if not source_version or not target_version or source_version == target_version:
        return path
    pattern = re.compile(rf"SOLIDWORKS[ ]+{source_version}\b", re.IGNORECASE)
    return pattern.sub(f"SOLIDWORKS {target_version}", path)


def retarget_with_map(path: str, mapping: dict[int, int | None]) -> str | None:
    """Map a registry path to the target version subtree.

    Returns ``None`` when the version is not restored on this PC.
    """
    year = options.version_of(path)
    if year is None:
        return path
    if year not in mapping:
        return None
    target_year = mapping[year]
    if target_year is None:
        return None
    if target_year == year:
        return path
    pattern = re.compile(rf"SOLIDWORKS[ ]+{year}\b", re.IGNORECASE)
    return pattern.sub(f"SOLIDWORKS {target_year}", path, count=1)


def is_volatile(path: str) -> bool:
    return any(segment in VOLATILE_KEYS for segment in path.split("\\"))


def plan_restore(
    backup: Backup,
    target: Environment,
    rules: list[PathRule] | None = None,
    overrides: dict[str, str] | None = None,
    include_volatile: bool = False,
    include_same: bool = True,
    scope: str = SCOPE_ALL,
    fix_paths: bool = True,
) -> Plan:
    """Build the plan that applies ``backup`` to the ``target`` PC.

    ``scope="options"`` restricts the plan to the system-options tree
    (``Software\\SolidWorks\\SOLIDWORKS <year>``); ``"all"`` applies the whole
    backup except volatile keys.

    ``fix_paths`` validates the remapped path settings and replaces folder paths
    that do not exist here with a folder found on this PC (see
    :class:`Solidworks.suggest.PathFixer`). Each replacement is recorded in
    :attr:`Plan.auto_fixes`.
    """
    source = backup.environment
    active_rules = rules if rules is not None else build_rules(source, target, overrides)
    remapper = Remapper(active_rules, backup.sw_version, target.sw_version)
    version_map = version_map_for(backup, target)
    fixer = suggest.PathFixer(target) if fix_paths else None
    plan = Plan(
        rules=active_rules,
        source_version=backup.sw_version,
        target_version=target.sw_version,
        scope=scope,
        version_map=version_map,
    )

    cache: dict[str, dict] = {}
    installed = set(solidworks.installed_versions())

    for source_path, values in registry.iter_tree(backup.tree):
        if not include_volatile and is_volatile(source_path):
            continue
        if scope == SCOPE_OPTIONS and not options.is_option_path(source_path):
            continue
        target_path = retarget_with_map(source_path, version_map)
        if target_path is None:
            year = options.version_of(source_path)
            if year is not None:
                if year in installed:
                    plan.skipped_versions[year] = (
                        "settings of the newer version are applied to this version"
                    )
                else:
                    plan.skipped_versions[year] = "not installed on this PC"
            continue
        if target_path not in cache:
            cache[target_path] = registry.dump_values(target_path)
        current = cache[target_path]

        for name, entry in values.items():
            type_name = str(entry.get("type", "REG_SZ"))
            data = entry.get("data")
            new_data, unresolved, missing = _remap_value(remapper, type_name, data)
            if fixer is not None:
                new_data, fixes = _auto_fix(new_data, type_name, fixer)
                if fixes:
                    for fix in fixes:
                        plan.auto_fixes.append(
                            AutoFix(target_path, name, fix.old, fix.new, fix.reason)
                        )
                    replaced = {fix.old for fix in fixes}
                    unresolved = [path for path in unresolved if path not in replaced]
                    missing = [path for path in missing if path not in replaced]
            existing = current.get(name)
            old_data = existing.get("data") if existing else None
            if existing is None:
                kind = "create"
            elif _same_value(type_name, new_data, existing):
                kind = "same"
            else:
                kind = "update"
            if kind == "same" and not include_same:
                continue
            # Do not report warnings for values that already match this PC.
            if kind != "same":
                for path in unresolved:
                    plan.unresolved.append(Unresolved(target_path, name, path))
                for path in missing:
                    plan.missing.append(Unresolved(target_path, name, path))
            plan.ops.append(
                Op(
                    key=target_path,
                    name=name,
                    type=type_name,
                    new=new_data,
                    old=old_data,
                    kind=kind,
                    old_type=existing.get("type") if existing else None,
                    source_key=source_path,
                )
            )
    return plan


def _remap_value(
    remapper: Remapper, type_name: str, data: object
) -> tuple[object, list[str], list[str]]:
    unresolved: list[str] = []
    missing: list[str] = []
    if type_name in registry.TEXT_TYPES:
        result = remapper.rewrite(str(data or ""))
        unresolved.extend(result.unresolved)
        missing.extend(result.missing)
        return result.text, unresolved, missing
    if type_name == "REG_MULTI_SZ":
        items: list[str] = []
        for item in data or []:
            result = remapper.rewrite(str(item))
            unresolved.extend(result.unresolved)
            missing.extend(result.missing)
            items.append(result.text)
        return items, unresolved, missing
    return data, unresolved, missing


def _same_value(type_name: str, new_data: object, existing: dict) -> bool:
    if str(existing.get("type")) != type_name:
        return False
    old = existing.get("data")
    if isinstance(new_data, str) and isinstance(old, str):
        return os.path.normcase(new_data.strip()) == os.path.normcase(old.strip())
    return new_data == old


def _auto_fix(
    value: object, type_name: str, fixer: suggest.PathFixer
) -> tuple[object, list[suggest.Fix]]:
    """Replace missing folder paths in a value with folders found on this PC."""
    if type_name in registry.TEXT_TYPES:
        return suggest.fix_path_list(str(value or ""), fixer)
    if type_name == "REG_MULTI_SZ":
        items: list[str] = []
        fixes: list[suggest.Fix] = []
        for item in value or []:
            text, item_fixes = suggest.fix_path_list(str(item), fixer)
            items.append(text)
            fixes.extend(item_fixes)
        return items, fixes
    return value, []


def verify_paths(plan: Plan, include_same: bool = False) -> list[PathIssue]:
    """Check the path settings of a plan; returns the ones still missing.

    Run this after :func:`execute` to confirm that every folder the restore
    wrote actually exists on this PC.
    """
    issues: list[PathIssue] = []
    known: dict[str, bool] = {}

    def exists(text: str) -> bool:
        key = os.path.normcase(text)
        if key not in known:
            try:
                known[key] = Path(text).exists()
            except OSError:
                known[key] = False
        return known[key]

    for op in plan.ops:
        if op.kind == "same" and not include_same:
            continue
        if op.type in registry.TEXT_TYPES:
            values = [str(op.new or "")]
        elif op.type == "REG_MULTI_SZ":
            values = [str(item) for item in (op.new or [])]
        else:
            continue
        for value in values:
            for part in value.split(";"):
                candidate = part.strip()
                if not candidate or not looks_absolute(candidate):
                    continue
                if not exists(candidate):
                    issues.append(PathIssue(op.key, op.name, candidate))
    return issues


@dataclass(frozen=True, slots=True)
class ExecuteResult:
    written: int = 0
    failed: int = 0
    errors: tuple[str, ...] = ()


def execute(plan: Plan, include_same: bool = False) -> ExecuteResult:
    """Apply the plan to the registry."""
    written = 0
    failed = 0
    errors: list[str] = []
    for op in plan.ops:
        if op.kind == "same" and not include_same:
            continue
        try:
            registry.write_typed_value(op.key, op.name, op.type, op.new)
        except OSError as exc:  # permission / lock errors
            failed += 1
            errors.append(f"{op.key}\\{op.name}: {exc}")
        else:
            written += 1
    return ExecuteResult(written=written, failed=failed, errors=tuple(errors))
