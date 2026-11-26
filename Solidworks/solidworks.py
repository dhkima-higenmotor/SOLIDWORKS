"""Detection of the SOLIDWORKS installation and running state."""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from Solidworks import registry

EXE_NAME = "SLDWORKS.exe"

#: Fallback installation folder when the registry has no value
DEFAULT_FOLDER = Path(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS")

_CREATE_NO_WINDOW = 0x08000000


@dataclass(frozen=True, slots=True)
class Installation:
    """One installed SOLIDWORKS copy."""

    version: int
    folder: Path

    @property
    def exe(self) -> Path:
        return self.folder / EXE_NAME

    @property
    def exists(self) -> bool:
        return self.exe.is_file()


def installed_versions() -> list[int]:
    """SOLIDWORKS versions (years) registered for the current user."""
    try:
        return registry.list_versions()
    except registry.RegistryUnavailableError:
        return []


def find_installation(version: int | None = None) -> Installation | None:
    """Locate the installation folder of ``version`` (default: the newest)."""
    versions = installed_versions()
    if not versions:
        return None
    version = max(versions) if version is None else version

    folder: Path | None = None
    try:
        # HKLM\SOFTWARE\SolidWorks\SOLIDWORKS <year>\Setup -> "SolidWorks Folder"
        value = registry.read_value(
            registry.key_path(version, "Setup"),
            "SolidWorks Folder",
            hive=registry.HKEY_LOCAL_MACHINE,
        )
    except registry.RegistryUnavailableError:
        value = None
    if value:
        folder = Path(value)
    return Installation(version=version, folder=folder or DEFAULT_FOLDER)


def is_running() -> bool:
    """Return ``True`` when ``SLDWORKS.exe`` is running."""
    if sys.platform != "win32":
        return False
    try:
        completed = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {EXE_NAME}", "/NH"],
            capture_output=True,
            text=True,
            timeout=15,
            creationflags=_CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return EXE_NAME.lower() in (completed.stdout or "").lower()
