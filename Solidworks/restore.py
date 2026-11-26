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

from Solidworks import options, registry
from Solidworks.backup import VOLATILE_KEYS, Backup
from Solidworks.environment import Environment
from Solidworks.remap import PathRule, Remapper, build_rules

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
    rules: list[PathRule] = field(default_factory=list)
    source_version: int | None = None
    target_version: int | None = None
    scope: str = SCOPE_ALL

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
        return " · ".join(parts)

    def version_note(self) -> str:
        if not self.source_version or not self.target_version:
            return ""
        if self.source_version == self.target_version:
            return f"SOLIDWORKS {self.target_version}"
        return f"SOLIDWORKS {self.source_version} -> {self.target_version}"


def retarget_key(path: str, source_version: int | None, target_version: int | None) -> str:
    """Replace the ``SOLIDWORKS 2026`` node with the target version node."""
    if not source_version or not target_version or source_version == target_version:
        return path
    pattern = re.compile(rf"SOLIDWORKS[ ]+{source_version}\b", re.IGNORECASE)
    return pattern.sub(f"SOLIDWORKS {target_version}", path)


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
) -> Plan:
    """Build the plan that applies ``backup`` to the ``target`` PC.

    ``scope="options"`` restricts the plan to the system-options tree
    (``Software\\SolidWorks\\SOLIDWORKS <year>``); ``"all"`` applies the whole
    backup except volatile keys.
    """
    source = backup.environment
    active_rules = rules if rules is not None else build_rules(source, target, overrides)
    remapper = Remapper(active_rules, backup.sw_version, target.sw_version)
    plan = Plan(
        rules=active_rules,
        source_version=backup.sw_version,
        target_version=target.sw_version,
        scope=scope,
    )

    cache: dict[str, dict] = {}

    for source_path, values in registry.iter_tree(backup.tree):
        if not include_volatile and is_volatile(source_path):
            continue
        if scope == SCOPE_OPTIONS and not options.is_option_path(source_path, backup.sw_version):
            continue
        target_path = retarget_key(source_path, backup.sw_version, target.sw_version)
        if target_path not in cache:
            cache[target_path] = registry.dump_values(target_path)
        current = cache[target_path]

        for name, entry in values.items():
            type_name = str(entry.get("type", "REG_SZ"))
            data = entry.get("data")
            new_data, unresolved, missing = _remap_value(remapper, type_name, data)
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
