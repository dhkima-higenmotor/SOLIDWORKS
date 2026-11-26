"""Loading of the standard definition (``standard.toml``).

The definition file declares "SOLIDWORKS on a PC that clones this repository
must be configured like this". ``doctor`` compares the current registry against
it, and ``standard.plan_apply`` writes it back to the registry.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, cast

from Solidworks.paths import RepoLayout, resolve_path

#: Standard definition shipped with the package
STANDARD_FILE = Path(__file__).with_name("standard.toml")

#: Separator used by SOLIDWORKS to list multiple paths in one value
SETTING_SEPARATOR = ";"

Mode = Literal["merge", "replace"]


class StandardError(ValueError):
    """Raised when the standard definition file is invalid."""


@dataclass(frozen=True, slots=True)
class FileLocation:
    """A file-location entry (Tools > Options > File Locations)."""

    id: str
    label: str
    key: str
    value_name: str
    mode: Mode
    paths: tuple[Path, ...]

    def expected(self) -> str:
        return SETTING_SEPARATOR.join(str(path) for path in self.paths)


@dataclass(frozen=True, slots=True)
class DefaultTemplate:
    """A default-template entry (Tools > Options > Default Templates)."""

    id: str
    label: str
    key: str
    value_name: str
    path: Path

    def expected(self) -> str:
        return str(self.path)


@dataclass(frozen=True, slots=True)
class Standard:
    """The whole standard definition."""

    name: str
    description: str
    file_locations: tuple[FileLocation, ...]
    default_templates: tuple[DefaultTemplate, ...]
    meta: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path | str | None = None, layout: RepoLayout | None = None) -> Standard:
        source = Path(path) if path else STANDARD_FILE
        layout = layout or RepoLayout.discover()
        try:
            data = tomllib.loads(source.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise StandardError(f"Standard definition file not found: {source}") from None
        except tomllib.TOMLDecodeError as exc:
            raise StandardError(f"{source}: TOML syntax error ({exc})") from exc

        profile = data.get("profile", {})
        standard = cls(
            name=str(profile.get("name") or source.stem),
            description=str(profile.get("description") or ""),
            file_locations=tuple(
                _parse_file_location(item, index + 1, source, layout.root)
                for index, item in enumerate(data.get("file_location", []))
            ),
            default_templates=tuple(
                _parse_default_template(item, index + 1, source, layout.root)
                for index, item in enumerate(data.get("default_template", []))
            ),
            meta={str(key): str(value) for key, value in (data.get("meta") or {}).items()},
        )
        if not standard.file_locations and not standard.default_templates:
            raise StandardError(f"{source}: no entries defined.")
        return standard

    def missing_targets(self) -> list[Path]:
        """Paths referenced by the definition that do not exist on this PC."""
        paths: list[Path] = []
        for location in self.file_locations:
            paths.extend(location.paths)
        paths.extend(template.path for template in self.default_templates)
        return [path for path in paths if not path.exists()]


def _require(item: dict, field_name: str, where: str) -> object:
    if field_name not in item:
        raise StandardError(f"{where}: missing required field '{field_name}'.")
    return item[field_name]


def _parse_file_location(item: dict, index: int, source: Path, root: Path) -> FileLocation:
    where = f"{source.name}: [[file_location]] #{index}"
    mode = str(item.get("mode", "merge")).lower()
    if mode not in ("merge", "replace"):
        raise StandardError(f"{where}: 'mode' must be 'merge' or 'replace' (got {mode!r}).")
    raw_paths = item.get("paths") or []
    if not isinstance(raw_paths, list) or not raw_paths:
        raise StandardError(f"{where}: 'paths' must list at least one path.")
    return FileLocation(
        id=str(_require(item, "id", where)),
        label=str(item.get("label") or item.get("id")),
        key=str(_require(item, "key", where)),
        value_name=str(_require(item, "value_name", where)),
        mode=cast(Mode, mode),
        paths=tuple(resolve_path(str(raw), root) for raw in raw_paths),
    )


def _parse_default_template(item: dict, index: int, source: Path, root: Path) -> DefaultTemplate:
    where = f"{source.name}: [[default_template]] #{index}"
    return DefaultTemplate(
        id=str(_require(item, "id", where)),
        label=str(item.get("label") or item.get("id")),
        key=str(_require(item, "key", where)),
        value_name=str(_require(item, "value_name", where)),
        path=resolve_path(str(_require(item, "path", where)), root),
    )
