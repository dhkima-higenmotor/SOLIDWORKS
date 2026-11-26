"""Detection of the SOLIDWORKS installation and running state."""

from __future__ import annotations

import contextlib
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from Solidworks import registry

EXE_NAME = "SLDWORKS.exe"

#: Fallback installation folder when the registry has no value
DEFAULT_FOLDER = Path(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS")

_CREATE_NO_WINDOW = 0x08000000
FIRST_RUN_TIMEOUT = 90.0
CLOSE_TIMEOUT = 15.0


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
    """SOLIDWORKS versions (years) registered for the current user or machine.

    Includes ``HKLM`` so a freshly installed SOLIDWORKS (before its first run
    creates ``HKCU`` keys) is still detected.
    """
    versions: set[int] = set()
    try:
        versions.update(registry.list_versions())
    except registry.RegistryUnavailableError:
        return []
    with contextlib.suppress(registry.RegistryUnavailableError):
        versions.update(registry.list_versions(registry.HKEY_LOCAL_MACHINE))
    return sorted(versions)


def _machine_install_folder(version: int) -> Path | None:
    """Read ``HKLM\\SOFTWARE\\SolidWorks\\SOLIDWORKS <year>\\Setup\\SolidWorks Folder``."""
    try:
        value = registry.read_value(
            registry.key_path(version, "Setup"),
            "SolidWorks Folder",
            hive=registry.HKEY_LOCAL_MACHINE,
        )
    except registry.RegistryUnavailableError:
        return None
    return Path(value.rstrip("\\/")) if value else None


def active_versions() -> list[int]:
    """SOLIDWORKS versions whose executable actually exists on this PC.

    Filters out leftover ``HKCU`` keys left behind after an uninstall whenever
    at least one real installation is verified.
    """
    versions = installed_versions()
    if not versions:
        return []
    verified: list[int] = []
    for year in versions:
        folder = _machine_install_folder(year)
        if folder is not None and (folder / EXE_NAME).is_file():
            verified.append(year)
    return verified or versions


def find_installation(version: int | None = None) -> Installation | None:
    """Locate the installation folder of ``version`` (default: newest active)."""
    versions = active_versions() if version is None else installed_versions()
    if not versions:
        return None
    if version is None:
        version = max(versions)
    elif version not in versions:
        return None

    folder = _machine_install_folder(version)
    return Installation(version=version, folder=folder or DEFAULT_FOLDER)


def is_running() -> bool:
    """Return ``True`` when ``SLDWORKS.exe`` is running."""
    if sys.platform != "win32":
        return False
    try:
        completed = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {EXE_NAME}", "/NH"],
            capture_output=True,
            timeout=15,
            creationflags=_CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return EXE_NAME.encode("ascii").lower() in (completed.stdout or b"").lower()


def needs_first_run(version: int | None) -> bool:
    """Return ``True`` when ``version`` is installed on disk but has no initialized
    ``HKCU\\Software\\SolidWorks\\SOLIDWORKS <year>`` user settings tree yet.
    """
    if version is None:
        return False
    installation = find_installation(version)
    if installation is None or not installation.exists:
        return False
    root = registry.key_path(version)
    try:
        if not registry.key_exists(root, registry.HKEY_CURRENT_USER):
            return True
        return len(registry.read_subkeys(root, registry.HKEY_CURRENT_USER)) == 0
    except registry.RegistryUnavailableError:
        return False


def _stop_process(proc: subprocess.Popen, close_timeout: float = CLOSE_TIMEOUT) -> None:
    """Ask ``proc`` to close gracefully, falling back to forced termination."""
    if proc.poll() is not None:
        return
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid)],
            capture_output=True,
            timeout=10,
            creationflags=_CREATE_NO_WINDOW,
        )
    try:
        proc.wait(timeout=close_timeout)
        return
    except subprocess.TimeoutExpired:
        pass
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            capture_output=True,
            timeout=10,
            creationflags=_CREATE_NO_WINDOW,
        )
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(timeout=10)


def initialize_first_run(
    version: int,
    timeout: float = FIRST_RUN_TIMEOUT,
    poll_interval: float = 1.0,
    settle_seconds: float = 2.0,
    on_log=None,
) -> tuple[bool, str]:
    """Launch SOLIDWORKS once so it creates initial ``HKCU`` settings, then close it."""

    def log(message: str) -> None:
        if on_log is not None:
            on_log(message)

    if not needs_first_run(version):
        return True, f"SOLIDWORKS {version} is already initialized."

    installation = find_installation(version)
    if installation is None or not installation.exists:
        return False, f"SOLIDWORKS {version} executable not found."

    if is_running():
        return False, "SOLIDWORKS is already running. Close it first."

    log(f"Launching {installation.exe} to initialize user settings...")
    try:
        proc = subprocess.Popen(
            [str(installation.exe)],
            creationflags=_CREATE_NO_WINDOW,
        )
    except OSError as exc:
        return False, f"Could not launch SOLIDWORKS {version}: {exc}"

    deadline = time.monotonic() + timeout
    initialized = False
    while time.monotonic() < deadline:
        if not needs_first_run(version):
            initialized = True
            log("Initial user settings detected; waiting briefly before closing...")
            if settle_seconds > 0:
                time.sleep(settle_seconds)
            break
        if proc.poll() is not None:
            initialized = not needs_first_run(version)
            break
        time.sleep(poll_interval)

    log("Closing SOLIDWORKS...")
    _stop_process(proc)

    # Wait briefly for any child/helper SLDWORKS.exe process to finish exiting.
    close_deadline = time.monotonic() + CLOSE_TIMEOUT
    while is_running() and time.monotonic() < close_deadline:
        time.sleep(0.5)

    if not initialized:
        initialized = not needs_first_run(version)
    if not initialized:
        return (
            False,
            f"SOLIDWORKS {version} did not finish creating initial user settings "
            f"within {int(timeout)}s.",
        )
    if is_running():
        return False, f"SOLIDWORKS {version} is still running after initialization."
    log(f"SOLIDWORKS {version} initialized and closed.")
    return True, f"SOLIDWORKS {version} initialized."
