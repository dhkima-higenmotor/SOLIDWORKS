"""Automatic discovery of plausible target paths for a restore.

``Re-run auto detection`` only recalculates the four known roots (repository,
SOLIDWORKS install, ProgramData, user profile). When a mapped folder does not
exist on this PC, or when a value contains a path that no rule covers, the user
has to type a target by hand.

This module looks for those missing folders on this PC and proposes candidates
for the user to confirm. It never changes anything by itself.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from Solidworks.environment import Environment
from Solidworks.remap import ALT_SEPARATOR, is_placeholder, looks_absolute

if TYPE_CHECKING:  # avoid a runtime import cycle (restore imports this module)
    from Solidworks.restore import Plan

#: Directory levels searched below each root
MAX_DEPTH = 3
#: Maximum number of directories visited per scan (keeps the UI responsive)
NODE_BUDGET = 4000
_SW_DATA_PREFIX = "solidworks data"
_SW_DATA_MARKERS = ("lang", "browser", "swbrowser.sldedb")
_SW_YEAR_RE = re.compile(r"SOLIDWORKS(?:\s+[A-Za-z]+)*\s+(20\d{2})\b", re.IGNORECASE)

#: Generic single-segment folder names that must never be matched blindly by automatic PathFixer
_GENERIC_AUTO_NAMES = frozenset(
    {
        "templates",
        "lang",
        "korean",
        "english",
        "data",
        "documents",
        "docs",
        "temp",
        "tmp",
        "bin",
        "files",
        "default",
        "common",
        "shared",
        "images",
        "img",
        "icons",
        "fonts",
        "macros",
        "logs",
        "backup",
        "backups",
        "config",
        "settings",
        "profiles",
        "styles",
    }
)


@dataclass(frozen=True, slots=True)
class Suggestion:
    """One proposed target path."""

    kind: str  # "rule" (known root) or "path" (single value path)
    source: str
    current: str
    proposed: str
    reason: str
    confidence: str  # "high" | "medium" | "low"


def existing_drives() -> list[str]:
    """Drive letters that currently exist (``C:``, ``D:``, ...)."""
    drives: list[str] = []
    for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        if Path(f"{letter}:\\").exists():
            drives.append(f"{letter}:")
    return drives


def search_roots(target: Environment) -> list[Path]:
    """Places worth searching, most specific first."""
    candidates = [
        target.repo_root,
        target.repo_root.parent,
        target.user_home,
        target.programdata,
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")),
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")),
    ]
    if target.sw_version is not None:
        candidates.insert(4, target.programdata / f"SOLIDWORKS {target.sw_version}")
        candidates.insert(5, target.programdata / f"SOLIDWORKS CAM {target.sw_version}")
    if target.sw_data is not None:
        candidates.insert(0, target.sw_data)
    if target.sw_install is not None:
        candidates.insert(0, target.sw_install)
        candidates.insert(1, target.sw_install.parent)
    candidates.extend(Path(f"{drive}\\") for drive in existing_drives())

    roots: list[Path] = []
    seen: set[str] = set()
    for root in candidates:
        try:
            if not root.exists() or not root.is_dir():
                continue
        except OSError:
            continue
        key = os.path.normcase(str(root))
        if key in seen:
            continue
        seen.add(key)
        roots.append(root)
    return roots


def _tail(path_text: str, length: int) -> tuple[str, ...]:
    parts = [part for part in Path(path_text).parts if part not in ("\\", "/")]
    return tuple(parts[-length:]) if len(parts) >= length else ()


def _ends_with_tail(path: Path, tail: tuple[str, ...]) -> bool:
    if not tail:
        return False
    parts = [part.lower() for part in path.parts if part not in ("\\", "/")]
    return len(parts) >= len(tail) and tuple(parts[-len(tail) :]) == tail


def _sw_year_in(text: str) -> int | None:
    match = _SW_YEAR_RE.search(text)
    return int(match.group(1)) if match else None


def is_compatible_auto_candidate(source_text: str, candidate: Path) -> bool:
    """Guard automatic ``PathFixer`` replacements against misleading matches.

    * A path belonging to a specific SOLIDWORKS year (e.g. ``SOLIDWORKS 2025``)
      must only auto-match a folder carrying that **same** year — never another
      SOLIDWORKS version or an unrelated unversioned subfolder such as
      ``Toolbox\\lang\\korean`` or ``data\\templates``.
    * A path outside ``Toolbox`` must not be auto-replaced by a folder inside
      ``Toolbox``.
    """
    cand_text = str(candidate)
    src_year = _sw_year_in(source_text)
    cand_year = _sw_year_in(cand_text)
    if src_year is not None and cand_year != src_year:
        return False
    src_parts = {part.lower() for part in Path(source_text).parts}
    cand_parts = {part.lower() for part in candidate.parts}
    return not ("toolbox" in cand_parts and "toolbox" not in src_parts)


def find_by_tail(
    path_text: str,
    roots: Iterable[Path],
    tail_length: int = 2,
    max_depth: int = MAX_DEPTH,
    budget: int = NODE_BUDGET,
    predicate: Callable[[Path], bool] | None = None,
) -> Path | None:
    """Find a folder whose path ends with the last ``tail_length`` segments."""
    tail = tuple(part.lower() for part in _tail(path_text, tail_length))
    if not tail:
        return None
    remaining = [budget]
    for root in roots:
        found = _walk(root, tail, max_depth, remaining, predicate)
        if found is not None:
            return found
        if remaining[0] <= 0:
            break
    return None


def _walk(
    root: Path,
    tail: tuple[str, ...],
    max_depth: int,
    remaining: list[int],
    predicate: Callable[[Path], bool] | None = None,
) -> Path | None:
    stack: list[tuple[Path, int]] = [(root, 0)]
    while stack:
        if remaining[0] <= 0:
            return None
        current, depth = stack.pop()
        remaining[0] -= 1
        if _ends_with_tail(current, tail) and (predicate is None or predicate(current)):
            return current
        if depth >= max_depth:
            continue
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append((Path(entry.path), depth + 1))
                    except OSError:
                        continue
        except OSError:
            continue
    return None


def drive_alternatives(path_text: str) -> list[Path]:
    """Same relative path on another drive, when it exists."""
    path = Path(path_text)
    if not path.is_absolute():
        return []
    parts = path.parts
    if not parts or not parts[0].endswith(":\\"):
        return []
    tail = parts[1:]
    found: list[Path] = []
    for drive in existing_drives():
        candidate = Path(f"{drive}\\").joinpath(*tail)
        try:
            if candidate.exists():
                found.append(candidate)
        except OSError:
            continue
    return found


def _sw_data_candidates(path_text: str, target: Environment | None = None) -> list[Path]:
    """When ``path_text`` points at a ``SOLIDWORKS Data*`` folder, locate the
    corresponding Toolbox data folder on this PC (including numbered copies
    such as ``C:\\SOLIDWORKS Data (2)``).
    """
    name = Path(path_text.rstrip("\\/")).name.lower()
    if not name.startswith(_SW_DATA_PREFIX):
        return []
    found: list[Path] = []
    seen: set[str] = set()

    def add(candidate: Path) -> None:
        key = os.path.normcase(str(candidate))
        if key in seen:
            return
        try:
            if candidate.is_dir():
                seen.add(key)
                found.append(candidate)
        except OSError:
            return

    if target is not None and target.sw_data is not None:
        add(target.sw_data)
    for drive in existing_drives():
        root = Path(f"{drive}\\")
        try:
            children = sorted(root.iterdir())
        except OSError:
            continue
        for child in children:
            try:
                if (
                    child.is_dir()
                    and child.name.lower().startswith(_SW_DATA_PREFIX)
                    and any((child / marker).exists() for marker in _SW_DATA_MARKERS)
                ):
                    add(child)
            except OSError:
                continue
    return found


def _alternatives(
    source: str,
    current: str,
    roots: list[Path],
    max_depth: int,
    budget: int,
    target: Environment | None = None,
) -> list[tuple[Path, str, str]]:
    """Candidate targets for one path, best first."""
    results: list[tuple[Path, str, str]] = []
    seen: set[str] = set()

    def add(candidate: Path, reason: str, confidence: str) -> None:
        key = os.path.normcase(str(candidate))
        if key in seen or os.path.normcase(str(candidate)) == os.path.normcase(current):
            return
        seen.add(key)
        results.append((candidate, reason, confidence))

    # 1. The path already exists on this PC under the same name.
    try:
        if Path(source).exists():
            add(Path(source), "the same path already exists on this PC", "high")
    except OSError:
        pass

    # 2. Same relative path on another drive.
    for candidate in drive_alternatives(source):
        add(candidate, "the same relative path exists on another drive", "high")

    # 2b. Numbered SOLIDWORKS Data folder on this PC (e.g. SOLIDWORKS Data (2)).
    for candidate in _sw_data_candidates(source, target):
        add(candidate, "SOLIDWORKS Data folder exists on this PC", "high")

    # 3. Folder ending with the same segments (2 then 1).
    for length in (2, 1):
        candidate = find_by_tail(source, roots, length, max_depth, budget)
        if candidate is not None:
            label = "\\".join(_tail(source, length))
            add(
                candidate,
                f"folder ending with '{label}' exists on this PC",
                "medium" if length > 1 else "low",
            )
            break
    return results


def find_suggestions(
    plan: Plan,
    target: Environment,
    roots: list[Path] | None = None,
    max_depth: int = MAX_DEPTH,
    budget: int = NODE_BUDGET,
) -> list[Suggestion]:
    """Propose target paths for missing known roots and unresolved values."""
    search = roots if roots is not None else search_roots(target)
    suggestions: list[Suggestion] = []
    seen_sources: set[str] = set()

    for rule in plan.rules:
        try:
            if Path(rule.target).exists():
                continue
        except OSError:
            continue
        for candidate, reason, confidence in _alternatives(
            rule.source, rule.target, search, max_depth, budget, target
        ):
            suggestions.append(
                Suggestion("rule", rule.source, rule.target, str(candidate), reason, confidence)
            )
            break

    for item in plan.unresolved:
        if item.path in seen_sources:
            continue
        seen_sources.add(item.path)
        for candidate, reason, confidence in _alternatives(
            item.path, item.path, search, max_depth, budget, target
        ):
            suggestions.append(
                Suggestion("path", item.path, item.path, str(candidate), reason, confidence)
            )
            break
    return suggestions


@dataclass(frozen=True, slots=True)
class Fix:
    """One path corrected automatically during a restore."""

    old: str
    new: str
    reason: str


class PathFixer:
    """Find replacements for directory paths that do not exist on this PC.

    Only folders are resolved: guessing a file path would be unsafe, so file
    values are left to the regular path remapping. Searches are cached and
    capped so a restore stays responsive.
    """

    def __init__(
        self,
        target: Environment,
        roots: list[Path] | None = None,
        max_depth: int = MAX_DEPTH,
        budget: int = NODE_BUDGET,
        max_lookups: int = 40,
    ) -> None:
        self.target = target
        self.roots = roots if roots is not None else search_roots(target)
        self.max_depth = max_depth
        self.budget = budget
        self.max_lookups = max_lookups
        self._cache: dict[str, tuple[Path | None, str]] = {}
        self._lookups = 0

    def find(self, path_text: str) -> tuple[Path | None, str]:
        key = os.path.normcase(path_text)
        if key in self._cache:
            return self._cache[key]
        if self._lookups >= self.max_lookups:
            return None, ""
        self._lookups += 1

        result: tuple[Path | None, str] = (None, "")
        for candidate in _sw_data_candidates(path_text, self.target):
            result = (candidate, "SOLIDWORKS Data folder exists on this PC")
            break
        if result[0] is None:
            for candidate in drive_alternatives(path_text):
                result = (candidate, "same relative path exists on another drive")
                break
        if result[0] is None:
            basename = Path(path_text.rstrip("\\/")).name.lower()
            allow_single = _sw_year_in(path_text) is None and basename not in _GENERIC_AUTO_NAMES
            lengths = (2, 1) if allow_single else (2,)
            for length in lengths:
                candidate = find_by_tail(
                    path_text,
                    self.roots,
                    length,
                    self.max_depth,
                    self.budget,
                    predicate=lambda path: is_compatible_auto_candidate(path_text, path),
                )
                if candidate is not None:
                    label = "\\".join(_tail(path_text, length))
                    result = (candidate, f"folder ending with '{label}' exists on this PC")
                    break
        self._cache[key] = result
        return result


def _fix_single_part(part: str, fixer: PathFixer, fixes: list[Fix]) -> str:
    candidate_text = part.strip()
    if not candidate_text or not looks_absolute(candidate_text):
        return part
    if is_placeholder(candidate_text):
        return part
    if Path(candidate_text).exists():
        return part
    # Only folders: a file name would be a guess we cannot verify.
    if "." in Path(candidate_text).name:
        return part
    found, reason = fixer.find(candidate_text)
    if found is None:
        return part
    fixes.append(Fix(candidate_text, str(found), reason))
    return str(found)


def fix_path_list(text: str, fixer: PathFixer) -> tuple[str, list[Fix]]:
    """Rewrite the components of a ``;`` (or ``*``) list that point at missing folders."""
    if not text or fixer is None:
        return text, []
    parts = text.split(";")
    fixes: list[Fix] = []
    for index, part in enumerate(parts):
        if ALT_SEPARATOR in part:
            subparts = part.split(ALT_SEPARATOR)
            if any(looks_absolute(item) for item in subparts):
                parts[index] = ALT_SEPARATOR.join(
                    _fix_single_part(item, fixer, fixes) for item in subparts
                )
                continue
        parts[index] = _fix_single_part(part, fixer, fixes)
    return ";".join(parts), fixes
