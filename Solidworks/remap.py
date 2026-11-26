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
ALT_SEPARATOR = "*"

_ABS_RE = re.compile(r"^[A-Za-z]:[\\/]")
_UNC_RE = re.compile(r"^\\\\[^\\/]+")
_LANG_SEGMENT_RE = re.compile(
    r"^(?P<prefix>.*?[\\/]lang)[\\/](?P<lang>[^\\/]+)(?P<tail>(?:[\\/].*)?)$",
    re.IGNORECASE,
)


def looks_absolute(text: str) -> bool:
    """``True`` for drive-letter or UNC paths."""
    stripped = text.strip()
    return bool(_ABS_RE.match(stripped) or _UNC_RE.match(stripped))


def is_placeholder(text: str) -> bool:
    """``True`` for Windows / SOLIDWORKS placeholder paths that should not be
    checked on disk or auto-replaced (e.g. ``%ProgramData%``, ``CURRENT_USER``).
    """
    return "%" in text or "$(" in text or "current_user" in text.lower()


def iter_path_parts(text: str) -> list[str]:
    """Extract individual path components from a ``;`` (or ``*``) separated list."""
    parts: list[str] = []
    for component in text.split(SEPARATOR):
        if ALT_SEPARATOR in component:
            subparts = component.split(ALT_SEPARATOR)
            if any(looks_absolute(part) for part in subparts):
                parts.extend(subparts)
                continue
        parts.append(component)
    return parts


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
    ]
    if (
        source.sw_install is not None
        and target.sw_install is not None
        and source.sw_install.parent != source.sw_install
        and source.sw_install.parent.name.lower().startswith("solidworks")
    ):
        candidates.append(
            PathRule(
                "install_root",
                "SOLIDWORKS Corp",
                str(source.sw_install.parent),
                str(target.sw_install.parent),
            )
        )
    candidates.extend(
        [
            PathRule(
                "programdata",
                "ProgramData",
                str(source.programdata),
                str(target.programdata),
            ),
            PathRule(
                "sw_data",
                "SOLIDWORKS Data",
                str(source.sw_data or ""),
                str(target.sw_data or ""),
            ),
            PathRule("home", "User profile", str(source.user_home), str(target.user_home)),
        ]
    )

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
        target_lang: str | None = None,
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
        self.target_lang = target_lang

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
            if ALT_SEPARATOR in component:
                subparts = component.split(ALT_SEPARATOR)
                if any(looks_absolute(part) for part in subparts):
                    mapped_subparts: list[str] = []
                    for subpart in subparts:
                        mapped, matched = self._rewrite_component(subpart)
                        if mapped != subpart:
                            changed = True
                        self._record_status(mapped, matched, unresolved, missing)
                        mapped_subparts.append(mapped)
                    rewritten.append(ALT_SEPARATOR.join(mapped_subparts))
                    continue

            mapped, matched = self._rewrite_component(component)
            if mapped != component:
                changed = True
            self._record_status(mapped, matched, unresolved, missing)
            rewritten.append(mapped)

        return RewriteResult(
            SEPARATOR.join(rewritten),
            changed,
            tuple(dict.fromkeys(unresolved)),
            tuple(dict.fromkeys(missing)),
        )

    # -- internals ------------------------------------------------------
    @staticmethod
    def _record_status(
        mapped: str, matched: bool, unresolved: list[str], missing: list[str]
    ) -> None:
        if not looks_absolute(mapped) or is_placeholder(mapped):
            return
        if not matched and not Path(mapped).exists():
            unresolved.append(mapped)
        elif matched and _is_directory_like(mapped) and not Path(mapped).exists():
            missing.append(mapped)

    def _rewrite_component(self, component: str) -> tuple[str, bool]:
        stripped = component.strip()
        if not stripped:
            return component, False
        if not looks_absolute(stripped):
            if self.year_pair:
                source_ver, target_ver = self.year_pair
                if re.fullmatch(rf"SOLIDWORKS[ ]+{source_ver}", stripped, re.IGNORECASE):
                    return f"SOLIDWORKS {target_ver}", True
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
        value = _resolve_lang_path(value, self.target_lang)
        return value, matched


def _resolve_lang_path(value: str, target_lang: str | None = None) -> str:
    """When a remapped ``...\\lang\\<lang>\\...`` path is missing because the
    target PC uses another SOLIDWORKS UI language (e.g. ``english`` instead of
    ``korean``), fall back to an installed language folder under ``...\\lang``.
    """
    match = _LANG_SEGMENT_RE.match(value)
    if not match:
        return value
    try:
        if Path(value).exists():
            return value
        lang_root = Path(match["prefix"])
        if not lang_root.is_dir():
            return value
        current_lang = match["lang"]
        if (lang_root / current_lang).is_dir():
            return value
        installed_dirs = sorted(
            (entry for entry in lang_root.iterdir() if entry.is_dir()),
            key=lambda entry: entry.name.lower(),
        )
    except OSError:
        return value

    if not installed_dirs:
        return value
    by_lower = {entry.name.lower(): entry for entry in installed_dirs}
    preferred: list[str] = []
    if target_lang:
        preferred.append(target_lang.lower())
    preferred.append("english")
    if len(installed_dirs) == 1:
        preferred.append(installed_dirs[0].name.lower())

    tail = match["tail"] or ""
    fallback: str | None = None
    seen: set[str] = {current_lang.lower()}
    for name in preferred:
        if name in seen:
            continue
        seen.add(name)
        cand_dir = by_lower.get(name)
        if cand_dir is None:
            continue
        rewritten = f"{match['prefix']}\\{cand_dir.name}{tail}"
        try:
            if Path(rewritten).exists():
                return rewritten
        except OSError:
            continue
        if fallback is None:
            fallback = rewritten
    return fallback or value


def _replace_prefix(value: str, source: str, target: str) -> str | None:
    source_base = source.rstrip("\\/")
    value_base = value.rstrip("\\/")
    if not source_base:
        return None
    if os.path.normcase(value_base) == os.path.normcase(source_base):
        suffix = value[len(value_base) :]
        return target.rstrip("\\/") + suffix
    prefix = os.path.normcase(source_base) + "\\"
    if os.path.normcase(value_base).startswith(prefix):
        return target.rstrip("\\/") + value[len(source_base) :]
    return None


def _replace_year(value: str, source_version: int, target_version: int) -> str:
    """Replace versioned SOLIDWORKS folder tokens (e.g. ``SOLIDWORKS 2026``,
    ``SOLIDWORKS CAM 2026``, ``SOLIDWORKS Inspection 2026``, ``swxauto2026``).
    """
    sw_pattern = re.compile(
        rf"(SOLIDWORKS(?:\s+[A-Za-z]+)*\s+){source_version}\b",
        re.IGNORECASE,
    )
    value = sw_pattern.sub(rf"\g<1>{target_version}", value)
    auto_pattern = re.compile(
        rf"(?<![A-Za-z0-9])(swxauto){source_version}\b",
        re.IGNORECASE,
    )
    return auto_pattern.sub(rf"\g<1>{target_version}", value)


def _is_directory_like(path: str) -> bool:
    """Treat a path without an extension as a folder (used for existence hints)."""
    tail = Path(path.rstrip("\\/")).name
    return "." not in tail
