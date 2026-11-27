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
from dataclasses import dataclass, field, replace
from pathlib import Path

from Solidworks import environment, options, registry, solidworks, suggest
from Solidworks.backup import VOLATILE_KEYS, Backup
from Solidworks.environment import Environment
from Solidworks.remap import (
    PathRule,
    Remapper,
    build_rules,
    is_placeholder,
    iter_path_parts,
    looks_absolute,
)

#: Display labels per operation kind
KIND_LABELS = {"create": "Add", "update": "Change", "same": "Same"}

#: Restore everything the backup contains
SCOPE_ALL = "all"
#: Restore only the Tools > Options registry tree (SOLIDWORKS <year> node)
SCOPE_OPTIONS = "options"
#: Maximum major-release difference allowed between backup and target PC
MAX_VERSION_GAP = 1
#: Known SOLIDWORKS factory default dummy file paths that do not exist on disk
_DUMMY_PATHS = frozenset({r"c:\import.xls"})
#: Known SOLIDWORKS CAM factory-default Setup Sheet paths under Program Files that do not exist
_BENIGN_CAM_SETUP_SHEET_VALUES = frozenset({"ssimgpath", "sstemplatepath"})
_BENIGN_CAM_SETUP_SHEET_RE = re.compile(
    r"solidworks\s+cam[\\/]lang[\\/][^\\/]+[\\/]setup_sheet_(?:images|templates)[\\/]*$",
    re.IGNORECASE,
)


def _is_benign_missing_path(key: str, name: str, path: str) -> bool:
    """True for known SOLIDWORKS default/lazy-created paths that are harmless when absent.

    Covers:
    * Built-in dummy paths (e.g. ``c:\\import.xls``).
    * Optional spell-check user dictionary (``swdictionary.dic``) whose parent folder exists.
    * SOLIDWORKS CAM default ``Setup_Sheet_Images`` / ``Setup_Sheet_Templates`` paths under
      ``Program Files\\...\\SOLIDWORKS CAM\\lang\\<lang>\\`` (absent even on fresh installs).
    """
    stripped = path.strip()
    if not stripped:
        return False
    norm = os.path.normcase(stripped)
    if norm in _DUMMY_PATHS:
        return True

    key_lower = key.casefold()
    name_lower = name.casefold()
    tail = Path(stripped.rstrip("\\/")).name.casefold()

    if tail == "swdictionary.dic" and (
        name_lower.startswith("user dictionary") or key_lower.endswith(r"\spelling settings")
    ):
        try:
            if Path(stripped).parent.is_dir():
                return True
        except OSError:
            pass

    return bool(
        name_lower in _BENIGN_CAM_SETUP_SHEET_VALUES
        and "solidworks cam" in key_lower
        and _BENIGN_CAM_SETUP_SHEET_RE.search(stripped)
    )


@dataclass(frozen=True, slots=True)
class Advisory:
    """Post-restore recommendation shown to the user."""

    kind: str  # "language" | "dummy_path" | "onedrive_documents"
    title: str
    detail: str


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


_ADDIN_YEAR_RE = re.compile(r"^(?P<prefix>.*?\s)?(?P<year>20\d{2})$")


def _addin_version(path: str) -> tuple[int, int] | None:
    """For add-in keys like ``Software\\SolidWorks\\SOLIDWORKS CAM\\2026`` or
    ``...\\EDMApp 2026``, return ``(segment_index, year)``; otherwise ``None``.
    """
    segments = path.split("\\")
    if len(segments) < 4:
        return None
    if segments[0].lower() != "software" or segments[1].lower() != "solidworks":
        return None
    product = segments[2].strip()
    if not product.upper().startswith("SOLIDWORKS "):
        return None
    match = _ADDIN_YEAR_RE.match(segments[3].strip())
    if not match:
        return None
    return 3, int(match["year"])


def retarget_with_map(path: str, mapping: dict[int, int | None]) -> str | None:
    """Map a registry path to the target version subtree.

    Returns ``None`` when the version is not restored on this PC.
    """
    year = options.version_of(path)
    if year is not None:
        if year not in mapping:
            return None
        target_year = mapping[year]
        if target_year is None:
            return None
        if target_year == year:
            return path
        pattern = re.compile(rf"SOLIDWORKS[ ]+{year}\b", re.IGNORECASE)
        return pattern.sub(f"SOLIDWORKS {target_year}", path, count=1)

    addin = _addin_version(path)
    if addin is not None:
        index, addin_year = addin
        if addin_year not in mapping:
            return path
        target_year = mapping[addin_year]
        if target_year is None:
            return None
        if target_year == addin_year:
            return path
        segments = path.split("\\")
        segments[index] = re.sub(rf"{addin_year}$", str(target_year), segments[index], count=1)
        return "\\".join(segments)

    return path


def _source_sw_data(backup: Backup) -> Path | None:
    """Infer the source PC's Toolbox Data Location from ``backup.tree`` when
    an older ``manifest.json`` does not record ``environment.sw_data``.
    """
    if backup.environment.sw_data is not None:
        return backup.environment.sw_data
    versions = options.tree_versions(backup.tree)
    preferred = [backup.sw_version] if backup.sw_version else []
    for year in [*preferred, *sorted(versions, reverse=True)]:
        if year is None:
            continue
        wanted = registry.key_path(year, "General")
        for path, values in registry.iter_tree(backup.tree):
            if path.lower() == wanted.lower():
                entry = values.get("Toolbox Data Location")
                if entry and entry.get("data"):
                    text = str(entry["data"]).strip().rstrip("\\/")
                    if text and looks_absolute(text):
                        return Path(text)
    return None


def source_environment(backup: Backup) -> Environment:
    """Return the backup's source environment, filling in ``sw_data`` from the
    registry tree when an older ``manifest.json`` does not record it.
    """
    source = backup.environment
    if source.sw_data is None:
        inferred = _source_sw_data(backup)
        if inferred is not None:
            source = replace(source, sw_data=inferred)
    return source


def version_gap_issue(source_version: int | None, target_version: int | None) -> str | None:
    """Return an advisory message when the version gap exceeds :data:`MAX_VERSION_GAP`.

    Used to stop restore when the target PC runs a much older (or much newer)
    major release than the backup and recommend installing the matching release.
    """
    if not source_version or not target_version:
        return None
    gap = abs(source_version - target_version)
    if gap <= MAX_VERSION_GAP:
        return None
    return (
        f"The SOLIDWORKS version difference is too large ({gap} major releases): "
        f"backup is SOLIDWORKS {source_version}, while this PC is targeting "
        f"SOLIDWORKS {target_version}.\n\n"
        f"Restoring across large version gaps can cause incompatible UI/binary settings.\n"
        f"Please install SOLIDWORKS {source_version} (or a newer version) first, "
        "then run Restore again."
    )


def _find_onedrive_documents(user_home: Path) -> Path | None:
    """Return a OneDrive-redirected ``Documents`` folder under ``user_home``, if any."""
    candidates: list[Path] = [user_home / "OneDrive" / "Documents"]
    try:
        for child in sorted(user_home.iterdir()):
            if child.is_dir() and child.name.lower().startswith("onedrive"):
                candidates.append(child / "Documents")
    except OSError:
        pass
    seen: set[str] = set()
    for candidate in candidates:
        key = os.path.normcase(str(candidate))
        if key in seen:
            continue
        seen.add(key)
        try:
            if candidate.is_dir():
                return candidate
        except OSError:
            continue
    return None


def _is_empty_or_missing_dir(path: Path) -> bool:
    try:
        if not path.is_dir():
            return True
        return next(path.iterdir(), None) is None
    except OSError:
        return False


def collect_advisories(plan: Plan, target: Environment) -> list[Advisory]:
    """Collect actionable post-restore recommendations for the target PC.

    Covers:
    1. Non-path language values (e.g. ``CurrentLanguage = korean``) when that
       language folder is not installed under ``target.sw_install\\lang``.
    2. Known SOLIDWORKS factory dummy paths (e.g. ``c:\\import.xls``) left as
       unresolved.
    3. OneDrive-redirected ``Documents`` when ``Dimension Favorite Folders``
       still points to an empty local ``Documents`` folder.
    """
    advisories: list[Advisory] = []

    # 1. Non-path UI language mismatch
    if target.sw_install is not None:
        lang_root = target.sw_install / "lang"
        try:
            lang_root_exists = lang_root.is_dir()
        except OSError:
            lang_root_exists = False
        if lang_root_exists:
            mismatched: list[str] = []
            for op in plan.ops:
                if op.name.lower() != "currentlanguage" or op.type not in registry.TEXT_TYPES:
                    continue
                lang_val = str(op.new or "").strip()
                if not lang_val or looks_absolute(lang_val):
                    continue
                try:
                    installed = (lang_root / lang_val).is_dir()
                except OSError:
                    installed = True
                if not installed:
                    mismatched.append(f"{op.key}\\{op.name} = {lang_val}")
            if mismatched:
                advisories.append(
                    Advisory(
                        kind="language",
                        title="Non-path UI language setting",
                        detail=(
                            "The following language value(s) do not match an installed SOLIDWORKS "
                            f"language folder under {lang_root}:\n"
                            + "\n".join(f"  - {item}" for item in mismatched[:5])
                            + "\nRecommendation: Open SOLIDWORKS and verify the language setting "
                            "in Tools > Options > General and Design Checker options."
                        ),
                    )
                )

    # 2. Known SOLIDWORKS default dummy paths (e.g. c:\import.xls)
    dummy_items: list[str] = []
    seen_dummy: set[str] = set()
    for item in plan.unresolved:
        if os.path.normcase(item.path.strip()) in _DUMMY_PATHS:
            label = f"{item.name}: {item.path}"
            if label not in seen_dummy:
                seen_dummy.add(label)
                dummy_items.append(label)
    if dummy_items:
        advisories.append(
            Advisory(
                kind="dummy_path",
                title="SOLIDWORKS default dummy path",
                detail=(
                    "Built-in SOLIDWORKS default dummy path(s) were kept as-is:\n"
                    + "\n".join(f"  - {item}" for item in dummy_items)
                    + "\nRecommendation: You can safely ignore this unless you actively use "
                    "SOLIDWORKS Electrical / Routing Excel import (in which case set your "
                    "actual Excel file path in Tools > Options)."
                ),
            )
        )

    # 3. OneDrive Documents redirection with empty local Documents folder
    local_docs = target.user_home / "Documents"
    onedrive_docs = _find_onedrive_documents(target.user_home)
    if onedrive_docs is not None and _is_empty_or_missing_dir(local_docs):
        local_norm = os.path.normcase(str(local_docs))
        affected: list[str] = []
        for op in plan.ops:
            if op.type not in registry.TEXT_TYPES:
                continue
            for part in iter_path_parts(str(op.new or "")):
                if os.path.normcase(part.strip().rstrip("\\/")) == local_norm:
                    affected.append(op.name)
                    break
        if affected:
            unique_names = ", ".join(dict.fromkeys(affected))
            advisories.append(
                Advisory(
                    kind="onedrive_documents",
                    title="OneDrive Documents folder detected",
                    detail=(
                        f"{unique_names} points to {local_docs}, which is empty, while "
                        f"OneDrive Documents exists at {onedrive_docs}.\n"
                        "Recommendation: If your Documents folder is managed by OneDrive, "
                        f"update the path to {onedrive_docs} in "
                        "SOLIDWORKS > Tools > Options > File Locations."
                    ),
                )
            )

    return advisories


def format_advisories(advisories: list[Advisory]) -> str:
    """Format advisories into a readable multi-section notice."""
    blocks = [f"{idx}. [{item.title}]\n{item.detail}" for idx, item in enumerate(advisories, 1)]
    return "\n\n".join(blocks)


def target_environment(base: Environment, target_version: int | None = None) -> Environment:
    """Adjust ``base`` to target a specific SOLIDWORKS version on this PC.

    When ``target_version`` differs from ``base.sw_version``, its install folder
    and Toolbox data folder are re-detected for that version.
    """
    if target_version is None or target_version == base.sw_version:
        return base
    install = base.sw_install
    installation = solidworks.find_installation(target_version)
    if installation is not None and installation.exists:
        install = installation.folder
    sw_data = environment.detect_sw_data(target_version) or base.sw_data
    return replace(base, sw_version=target_version, sw_install=install, sw_data=sw_data)


def _version_pair_for(
    source_path: str,
    version_map: dict[int, int | None],
    fallback_source: int | None,
    fallback_target: int | None,
) -> tuple[int | None, int | None]:
    """Return ``(source_year, target_year)`` applicable to ``source_path``."""
    year = options.version_of(source_path)
    if year is None:
        addin = _addin_version(source_path)
        year = addin[1] if addin is not None else None
    if year is not None and year in version_map:
        return year, version_map[year]
    return fallback_source, fallback_target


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
    target_version: int | None = None,
) -> Plan:
    """Build the plan that applies ``backup`` to the ``target`` PC.

    ``scope="options"`` restricts the plan to the system-options tree
    (``Software\\SolidWorks\\SOLIDWORKS <year>``); ``"all"`` applies the whole
    backup except volatile keys.

    ``fix_paths`` validates the remapped path settings and replaces folder paths
    that do not exist here with a folder found on this PC (see
    :class:`Solidworks.suggest.PathFixer`). Each replacement is recorded in
    :attr:`Plan.auto_fixes`.

    ``target_version`` lets the user choose a specific SOLIDWORKS version on
    multi-version PCs instead of defaulting to ``target.sw_version``.
    """
    source = source_environment(backup)
    effective_target = target_environment(target, target_version)
    active_rules = rules if rules is not None else build_rules(source, effective_target, overrides)
    version_map = version_map_for(backup, effective_target)
    remappers: dict[tuple[int | None, int | None], Remapper] = {}

    def remapper_for(source_path: str) -> Remapper:
        pair = _version_pair_for(
            source_path, version_map, backup.sw_version, effective_target.sw_version
        )
        if pair not in remappers:
            remappers[pair] = Remapper(active_rules, pair[0], pair[1])
        return remappers[pair]

    fixer = suggest.PathFixer(effective_target) if fix_paths else None
    plan = Plan(
        rules=active_rules,
        source_version=backup.sw_version,
        target_version=effective_target.sw_version,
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
        remapper = remapper_for(source_path)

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
                    if not _is_benign_missing_path(target_path, name, path):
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
            for part in iter_path_parts(value):
                candidate = part.strip()
                if not candidate or not looks_absolute(candidate) or is_placeholder(candidate):
                    continue
                if not exists(candidate) and not _is_benign_missing_path(
                    op.key, op.name, candidate
                ):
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
