"""Repository layout and asset path resolution."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

#: Asset identifier -> path relative to the repository root
REPO_ASSETS: dict[str, str] = {
    "templates": "templates",
    "design_library": "LIB",
    "materials": "Materials",
    "logo": "Logo",
    "images": "img",
    "fonts_truetype": "Fonts_TrueType",
    "fonts_autocad": "Fonts_AutoCAD",
    "smartcad": "SmartCAD",
}

_ROOT_MARKERS = ("pyproject.toml", ".git")


class RepoNotFoundError(RuntimeError):
    """Raised when the repository root cannot be located."""


def find_repo_root(start: Path | str | None = None) -> Path:
    """Walk up from ``start`` until a directory containing a root marker is found."""
    current = Path(start).resolve() if start else Path(__file__).resolve()
    for candidate in (current, *current.parents):
        if any((candidate / marker).exists() for marker in _ROOT_MARKERS):
            return candidate
    raise RepoNotFoundError(f"Repository root not found: {current}")


def resolve_path(value: str, root: Path) -> Path:
    """Expand ``~``/environment variables and resolve relative paths against ``root``."""
    expanded = Path(os.path.expandvars(os.path.expanduser(value)))
    return expanded if expanded.is_absolute() else (root / expanded)


@dataclass(frozen=True, slots=True)
class RepoLayout:
    """Asset paths rooted at the repository directory."""

    root: Path

    @classmethod
    def discover(cls, start: Path | str | None = None) -> RepoLayout:
        return cls(root=find_repo_root(start))

    def asset(self, name: str) -> Path:
        try:
            relative = REPO_ASSETS[name]
        except KeyError:
            known = ", ".join(sorted(REPO_ASSETS))
            raise KeyError(f"Unknown asset '{name}' (available: {known})") from None
        return self.root / relative

    def as_dict(self) -> dict[str, Path]:
        return {name: self.root / relative for name, relative in REPO_ASSETS.items()}

    def missing_assets(self) -> list[str]:
        return [name for name, path in self.as_dict().items() if not path.exists()]

    def __getattr__(self, name: str) -> Path:
        # Allow shorthand access such as ``layout.templates``.
        if name in REPO_ASSETS:
            return self.root / REPO_ASSETS[name]
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {name!r}")
