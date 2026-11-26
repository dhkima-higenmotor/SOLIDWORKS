"""Path remapping.

Values in a backup contain absolute paths of the source PC. When restoring on
another PC the installation folder, ProgramData, user profile and repository
may all differ, so the known roots are rewritten for the target machine.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from Solidworks.environment import Environment

SEPARATOR = ";"

_ABS_RE = re.compile(r"^[A-Za-z]:[\\/]")
_UNC_RE = re.compile(r"^\\\\[^\\/]+")


def looks_absolute(text: str) -> bool:
    """``True`` for drive-letter or UNC paths."""
    stripped = text.strip()
    return bool(_ABS_RE.match(stripped) or _UNC_RE.match(stripped))


def same_path(left: str | Path, right: str | Path) -> bool:
    return os.path.normcase(str(left).rstrip("\\/")) == os.path.normcase(str(right).rstrip("\\/"))


@dataclass(frozen=True, slots=True)
class PathRule:
    """Source prefix -> target prefix."""

    kind: str
    label: str
    source: str
    target: str

    @property
    def active(self) -> bool:
        return not same_path(self.source, self.target)


def build_rules(
    source: Environment,
    target: Environment,
    overrides: dict[str, str] | None = None,
) -> list[PathRule]:
    """Build remap rules from the well-known roots.

    ``overrides`` maps ``{source prefix: target prefix}`` and reflects edits made
    in the GUI.
    """
    overrides = {key: value for key, value in (overrides or {}).items() if key and value}
    candidates: list[PathRule] = [
        PathRule("repo", "Repository", str(source.repo_root), str(target.repo_root)),
        PathRule(
            "install",
            "SOLIDWORKS install",
            str(source.sw_install or ""),
            str(target.sw_install or ""),
        ),
        PathRule(
            "programdata",
            "ProgramData",
            str(source.programdata),
            str(target.programdata),
        ),
        PathRule("home", "User profile", str(source.user_home), str(target.user_home)),
    ]

    rules: list[PathRule] = []
    seen: set[str] = set()
    for rule in candidates:
        if not rule.source:
            continue
        target_value = overrides.get(rule.source, rule.target)
        if not target_value:
            # Without a target the rule is skipped (reported as "needs review").
            continue
        key = os.path.normcase(rule.source)
        if key in seen:
            continue
        seen.add(key)
        rules.append(PathRule(rule.kind, rule.label, rule.source, target_value))
    return rules


@dataclass(frozen=True, slots=True)
class RewriteResult:
    """Result of remapping a single string."""

    text: str
    changed: bool = False
    unresolved: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()


class Remapper:
    """Rewrite absolute paths inside a string value (a ``;`` separated list)."""

    def __init__(
        self,
        rules: list[PathRule],
        source_version: int | None = None,
        target_version: int | None = None,
    ) -> None:
        self.rules = sorted(
            (rule for rule in rules if rule.source),
            key=lambda rule: len(rule.source.rstrip("\\/")),
            reverse=True,
        )
        if source_version and target_version and source_version != target_version:
            self.year_pair = (source_version, target_version)
        else:
            self.year_pair = None

    # -- public API -----------------------------------------------------
    def rewrite(self, text: str) -> RewriteResult:
        if not text:
            return RewriteResult(text)
        components = text.split(SEPARATOR)
        rewritten: list[str] = []
        changed = False
        unresolved: list[str] = []
        missing: list[str] = []

        for component in components:
            mapped, matched = self._rewrite_component(component)
            if mapped != component:
                changed = True
            if looks_absolute(mapped):
                if not matched and not Path(mapped).exists():
                    unresolved.append(mapped)
                elif matched and _is_directory_like(mapped) and not Path(mapped).exists():
                    missing.append(mapped)
            rewritten.append(mapped)

        return RewriteResult(
            SEPARATOR.join(rewritten),
            changed,
            tuple(dict.fromkeys(unresolved)),
            tuple(dict.fromkeys(missing)),
        )

    # -- internals ------------------------------------------------------
    def _rewrite_component(self, component: str) -> tuple[str, bool]:
        stripped = component.strip()
        if not stripped or not looks_absolute(stripped):
            return component, False
        value = stripped
        matched = False
        for rule in self.rules:
            replaced = _replace_prefix(value, rule.source, rule.target)
            if replaced is not None:
                value = replaced
                matched = True
                break
        if self.year_pair:
            value = _replace_year(value, *self.year_pair)
        return value, matched


def _replace_prefix(value: str, source: str, target: str) -> str | None:
    source_base = source.rstrip("\\/")
    value_base = value.rstrip("\\/")
    if not source_base:
        return None
    if os.path.normcase(value_base) == os.path.normcase(source_base):
        return target.rstrip("\\/")
    prefix = os.path.normcase(source_base) + "\\"
    if os.path.normcase(value_base).startswith(prefix):
        return target.rstrip("\\/") + value[len(source_base) :]
    return None


def _replace_year(value: str, source_version: int, target_version: int) -> str:
    pattern = re.compile(rf"SOLIDWORKS[ ]+{source_version}\b", re.IGNORECASE)
    return pattern.sub(f"SOLIDWORKS {target_version}", value)


def _is_directory_like(path: str) -> bool:
    """Treat a path without an extension as a folder (used for existence hints)."""
    tail = Path(path.rstrip("\\/")).name
    return "." not in tail
