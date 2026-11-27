"""Back up and restore this PC's SmartCAD settings.

SmartCAD (SOFTLOID) keeps the user settings in two places:

* ``%APPDATA%\\SOFTLOID\\SmartCAD <version> <edition>`` -- CUI menus, profiles,
  templates, colors, spelling and catalogs
* ``HKCU\\Software\\SOFTLOID\\SmartCAD <version> <edition>`` -- every Tools >
  Options value, dialog states and the recent file list

A backup copies both trees below ``SmartCAD/backups/<time>/`` and records the
installation (``HKLM\\SOFTWARE\\SOFTLOID\\...``), the user folders and the
repository root, so a restore on another PC can rewrite every stored path.
The folder named ``standard`` is the team standard (tracked by git).
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from Solidworks import fonts, registry

REGISTRY_ROOT = r"Software\SOFTLOID"
HKLM_ROOTS = (r"SOFTWARE\SOFTLOID", r"SOFTWARE\WOW6432Node\SOFTLOID")
BACKUP_DIR = Path("SmartCAD") / "backups"
STANDARD_DIR = "standard"
MANIFEST_NAME = "manifest.json"
REGISTRY_NAME = "registry.json"
FILES_DIR = "files"
SCHEMA = 2
#: SmartCAD keeps its own rolling CUI backups here; copying them is noise.
EXCLUDED_DIRS = frozenset({"backup"})
#: Settings files that may contain absolute paths in plain text.
TEXT_SUFFIXES = frozenset({".xml", ".cui", ".atc", ".pgp", ".arg", ".ini", ".cfg", ".txt"})
INSTALL_VALUE_NAMES = ("InstallDir", "InstallLocation", "Install Path")
#: Git LFS pointer files start with this line (never overwrite real templates with them).
_GIT_LFS_PREFIX = b"version https://git-lfs.github.com/spec/v1"
#: PC-specific registry subkeys skipped on restore (relative to the product root).
VOLATILE_SUBKEYS = frozenset(
    {
        "recent file list",
        "setup",
        r"settings\dialogs",
    }
)
#: PC-specific subkey tail segments skipped under any profile.
VOLATILE_PROFILE_SUBKEYS = frozenset(
    {
        "cuibackup",
        r"config\settings\dialogs",
    }
)
#: PC-specific registry value names skipped on restore (case-insensitive).
VOLATILE_VALUES = frozenset(
    {
        "printersettingspublic",
        "printersettingsprivate",
        "_lastusedpath",
        "pinnedrecentfiles",
    }
)
#: Root-level value names skipped on restore so a fresh install still runs first-run setup.
VOLATILE_ROOT_VALUES = frozenset({"installed"})
#: Semicolon-delimited search path registry values whose missing bare drive roots are pruned.
SEARCH_PATH_VALUES = frozenset({"srchpath", "srchpathext"})
#: Registry value names checked during post-restore path verification.
_PATH_VALUE_SUFFIXES = ("path", "prefix", "dir", "pat", "fontmap", "outputfolder")
_BARE_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]?$")
_DRIVE_PATH_RE = re.compile(r"^[A-Za-z]:[\\/]")
#: Profile file extensions renamed alongside the active profile.
_PROFILE_FILE_SUFFIXES = frozenset({".cui", ".xml"})
_INVALID_PROFILE_CHARS_RE = re.compile(r'[\\/:*?"<>|]+')
_WINDOWS_RESERVED_NAMES = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"com{i}" for i in range(1, 10)}
    | {f"lpt{i}" for i in range(1, 10)}
)
#: UI font values substituted on English Windows when Malgun Gothic is absent.
_UI_FONT_VALUES = frozenset({"cmdbarfont", "plotstampfontname"})
_MALGUN_ALIASES = frozenset({"맑은 고딕", "malgun gothic"})
_FALLBACK_UI_FONT = "Noto Sans KR"
#: Stray file suffixes inside the SmartCAD roaming folder removed during cleanup.
_STALE_FILE_SUFFIXES = frozenset({".tmp", ".bak"})
#: Windows LCID for language adaptation when target only has ENG language pack.
_LANG_IDS = {"KOR": 1042, "ENG": 1033}
#: Subfolders inside SmartCAD's ProgramData folder that confirm first-run initialization.
_PROGRAMDATA_MARKERS = ("Print Styles", "Printers")
#: Empty runtime subfolders created on demand by SmartCAD (safe to ensure after first-run).
_RUNTIME_PROGRAMDATA_SUBDIRS = ("AutoSaveDrawing", "PDFImportImagePath")
#: Registry path values under Profiles\<profile>\Config -> expected subfolder name(s).
_SUBFOLDER_CONFIG_VALUES: dict[str, tuple[str, ...]] = {
    "PRINTSTYLEPATH": ("Print Styles",),
    "PRINTERCONFIGDIR": ("Printers",),
    "TEXLIBPATH": ("Textures",),
    "SAVEFILEPATH": ("AutoSaveDrawing",),
    "PDFIMAGEPATH_SL": ("PDFImportImagePath",),
}
FONTS_DIR = "Fonts_TrueType"

EXE_NAME = "SmartCAD.exe"
_CREATE_NO_WINDOW = 0x08000000
_PRODUCT_RE = re.compile(r"^SmartCAD(?:\s+(?P<year>\d{4}))?(?P<edition>.*)$", re.IGNORECASE)
_BITNESS_RE = re.compile(r"^(x64|x86|arm64)$", re.IGNORECASE)


class SmartCadError(RuntimeError):
    """Raised when SmartCAD settings cannot be backed up or restored."""


class SmartCadNotInstalledError(SmartCadError):
    """Raised when SmartCAD is not installed on this PC."""


# ---------------------------------------------------------------------------
# System environment
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Environment:
    """Current paths of one Windows account."""

    hostname: str
    user: str
    user_home: Path
    appdata: Path
    localappdata: Path
    programdata: Path
    repo_root: Path
    documents: Path | None = None
    temp: Path | None = None

    def to_dict(self) -> dict:
        data = {
            "hostname": self.hostname,
            "user": self.user,
            "user_home": str(self.user_home),
            "appdata": str(self.appdata),
            "localappdata": str(self.localappdata),
            "programdata": str(self.programdata),
            "repo_root": str(self.repo_root),
        }
        if self.documents is not None:
            data["documents"] = str(self.documents)
        if self.temp is not None:
            data["temp"] = str(self.temp)
        return data


def _current_user(home: Path | None = None) -> str:
    return os.environ.get("USERNAME") or os.environ.get("USER") or (home or Path.home()).name


def user_documents_dir(user_home: Path | None = None) -> Path:
    """Real Windows Documents folder (handles OneDrive folder redirection)."""
    home = user_home or Path.home()
    if sys.platform == "win32":
        for subkey in (
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders",
        ):
            try:
                value = registry.read_value(subkey, "Personal")
            except (registry.RegistryUnavailableError, OSError):
                break
            if value:
                expanded = os.path.expandvars(value.strip())
                if expanded and "%" not in expanded:
                    return Path(expanded)
    return home / "Documents"


def system_environment(repo_root: Path | str | None = None) -> Environment:
    home = Path.home()
    appdata = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    localappdata = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
    programdata = Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData")
    temp = Path(os.environ.get("TEMP") or os.environ.get("TMP") or localappdata / "Temp")
    return Environment(
        hostname=socket.gethostname(),
        user=_current_user(home),
        user_home=home,
        appdata=appdata,
        localappdata=localappdata,
        programdata=programdata,
        repo_root=Path(repo_root or Path.cwd()).resolve(),
        documents=user_documents_dir(home),
        temp=temp,
    )


def roaming_root() -> Path:
    """``%APPDATA%\\SOFTLOID``."""
    return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "SOFTLOID"


def appdata_root() -> Path:
    """Backward-compatible alias of :func:`roaming_root`."""
    return roaming_root()


def local_root() -> Path:
    """``%LOCALAPPDATA%\\SOFTLOID``."""
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "SOFTLOID"


def programdata_root() -> Path:
    """``%PROGRAMDATA%``."""
    return Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData")


def _programdata_product_root() -> Path:
    return programdata_root() / "SOFTLOID" / _current_user()


def _program_files_roots() -> list[Path]:
    roots: list[Path] = []
    for variable in ("PROGRAMFILES", "PROGRAMW6432", "PROGRAMFILES(X86)"):
        value = os.environ.get(variable)
        if value:
            candidate = Path(value)
            if candidate not in roots:
                roots.append(candidate)
    if not roots:
        roots = [Path(r"C:\Program Files"), Path(r"C:\Program Files (x86)")]
    return roots


# ---------------------------------------------------------------------------
# Installation and product detection
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Installation:
    """One SmartCAD installation found in the registry or Program Files."""

    name: str
    version: int | None
    edition: str
    folder: Path
    registry_key: str
    values: dict[str, str] = field(default_factory=dict)

    @property
    def exists(self) -> bool:
        return (self.folder / EXE_NAME).is_file()


def parse_product_name(name: str) -> tuple[int | None, str]:
    """``'SmartCAD 2026 Professional x64'`` -> ``(2026, 'Professional x64')``."""
    match = _PRODUCT_RE.match(str(name).strip())
    if match is None:
        return None, ""
    year = int(match["year"]) if match["year"] else None
    return year, str(match["edition"] or "").strip()


def compact_product_name(version: int | None, edition: str) -> str:
    """Folder name under ``%LOCALAPPDATA%``/``%PROGRAMDATA%`` (``SmartCAD2026x64``)."""
    bitness = ""
    parts = str(edition).split()
    if parts and _BITNESS_RE.match(parts[-1]):
        bitness = parts[-1]
    return f"SmartCAD{version or ''}{bitness}"


def _installation(
    name: str, folder: Path, registry_key: str, values: dict[str, str]
) -> Installation:
    version, edition = parse_product_name(name)
    return Installation(
        name=name,
        version=version,
        edition=edition,
        folder=Path(folder),
        registry_key=registry_key,
        values=dict(values),
    )


def _default_install_folder(name: str) -> Path:
    for root in _program_files_roots():
        candidate = root / "SOFTLOID" / name
        if candidate.is_dir():
            return candidate
    return _program_files_roots()[0] / "SOFTLOID" / name


def detect_installations() -> list[Installation]:
    """Every SmartCAD installation on this PC (HKLM and Program Files)."""
    found: dict[str, Installation] = {}
    hive = registry.HKEY_LOCAL_MACHINE
    if hive is not None:
        for root in HKLM_ROOTS:
            try:
                names = registry.read_subkeys(root, hive=hive)
            except registry.RegistryUnavailableError:
                break
            except OSError:
                continue
            for name in names:
                if not name.casefold().startswith("smartcad"):
                    continue
                key_path = registry.join_path(root, name)
                values, install = _read_install_registry(key_path, hive)
                folder = (
                    Path(os.path.expandvars(install)) if install else _default_install_folder(name)
                )
                found[name.casefold()] = _installation(name, folder, key_path, values)

    for root in _program_files_roots():
        container = root / "SOFTLOID"
        if not container.is_dir():
            continue
        try:
            folders = sorted(container.glob("SmartCAD*"), key=lambda item: item.name.casefold())
        except OSError:
            continue
        for folder in folders:
            if not folder.is_dir() or folder.name.casefold() in found:
                continue
            name = folder.name
            found[name.casefold()] = _installation(
                name, folder, registry.join_path(r"SOFTWARE\SOFTLOID", name), {}
            )
    return sorted(found.values(), key=lambda item: (item.version or 0, item.name.casefold()))


def _read_install_registry(key_path: str, hive) -> tuple[dict[str, str], str]:
    """Read the install values; ``InstallDir`` lives in a version subkey (``14.22``)."""
    try:
        values = registry.read_values(key_path, hive=hive)
    except (registry.RegistryUnavailableError, OSError):
        values = {}
    install = next((str(values[key]) for key in INSTALL_VALUE_NAMES if values.get(key)), "")
    try:
        subkeys = registry.read_subkeys(key_path, hive=hive)
    except (registry.RegistryUnavailableError, OSError):
        subkeys = []
    curver = str(values.get("CurVer") or "").strip()
    if curver:
        preferred = [name for name in subkeys if name.casefold() == curver.casefold()]
        others = [name for name in subkeys if name.casefold() != curver.casefold()]
        subkeys = preferred + others
    for subkey in subkeys:
        try:
            sub_values = registry.read_values(registry.join_path(key_path, subkey), hive=hive)
        except (registry.RegistryUnavailableError, OSError):
            continue
        sub_install = next(
            (str(sub_values[key]) for key in INSTALL_VALUE_NAMES if sub_values.get(key)), ""
        )
        if sub_install:
            merged = {**values, **sub_values}
            merged["Version"] = subkey
            return merged, sub_install
    return values, install


def _has_programdata_markers(folder: Path | None) -> bool:
    """True when ``folder`` contains SmartCAD first-run ProgramData markers."""
    if folder is None:
        return False
    for marker in _PROGRAMDATA_MARKERS:
        try:
            if (folder / marker).is_dir():
                return True
        except OSError:
            continue
    return False


def _read_existing_config_paths(registry_key: str) -> dict[str, Path]:
    """Read existing on-disk path settings from HKCU ``<registry_key>\\Profiles\\*\\Config``."""
    if not registry_key:
        return {}
    profiles_key = registry.join_path(registry_key, "Profiles")
    try:
        profile_subkeys = registry.read_subkeys(profiles_key)
    except (registry.RegistryUnavailableError, OSError):
        return {}
    if not profile_subkeys:
        return {}

    ordered: list[str] = []
    by_folded = {name.casefold(): name for name in profile_subkeys}
    try:
        prof_values = registry.read_values(profiles_key)
    except (registry.RegistryUnavailableError, OSError):
        prof_values = {}
    for value_name in ("", *(k for k in prof_values if k != "")):
        raw = str(prof_values.get(value_name) or "").strip()
        matched = by_folded.get(raw.casefold())
        if matched and matched not in ordered:
            ordered.append(matched)
    if "default" in by_folded and by_folded["default"] not in ordered:
        ordered.append(by_folded["default"])
    for name in profile_subkeys:
        if name not in ordered:
            ordered.append(name)

    wanted = {*(k.casefold() for k in _SUBFOLDER_CONFIG_VALUES), "logfilepath"}
    found: dict[str, Path] = {}
    for profile in ordered:
        config_key = registry.join_path(registry.join_path(profiles_key, profile), "Config")
        try:
            values = registry.read_values(config_key)
        except (registry.RegistryUnavailableError, OSError):
            continue
        for name, raw in values.items():
            folded = name.casefold()
            if folded not in wanted or folded in found:
                continue
            text = str(raw or "").strip()
            if not text or not _DRIVE_PATH_RE.match(text):
                continue
            candidate = Path(text.rstrip("\\/"))
            try:
                if candidate.is_dir():
                    found[folded] = candidate
            except OSError:
                continue
        if len(found) == len(wanted):
            break
    return found


def needs_first_run(product: Product) -> bool:
    """True when SmartCAD is installed but has not initialized this user's data yet."""
    if not product.installed:
        return False
    if not product.data_exists:
        return True
    if product.programdata_dir is not None and not _has_programdata_markers(
        product.programdata_dir
    ):
        return True
    try:
        return not registry.key_exists(product.registry_key)
    except (registry.RegistryUnavailableError, OSError):
        return False


def is_installed() -> bool:
    """True when a ``SmartCAD.exe`` installation exists on this PC."""
    return any(item.exists for item in detect_installations())


@dataclass(frozen=True, slots=True)
class Product:
    """One SmartCAD profile plus its installation and companion folders."""

    name: str
    version: int | None
    edition: str
    data_dir: Path
    registry_key: str
    local_dir: Path | None = None
    programdata_dir: Path | None = None
    install_dir: Path | None = None

    @property
    def data_exists(self) -> bool:
        return self.data_dir.is_dir()

    @property
    def installed(self) -> bool:
        return bool(self.install_dir) and (self.install_dir / EXE_NAME).is_file()

    @property
    def install_registry_key(self) -> str:
        return registry.join_path(r"SOFTWARE\SOFTLOID", self.name)


def _local_product_dir(version: int | None, edition: str) -> Path:
    base = local_root()
    compact = compact_product_name(version, edition)
    candidate = base / compact
    if candidate.is_dir():
        return candidate
    if base.is_dir():
        for entry in base.iterdir():
            if entry.is_dir() and entry.name.casefold() == compact.casefold():
                return entry
    return candidate


def _matches_product_folder(folder_name: str, compact: str, version: int | None, name: str) -> bool:
    folded = folder_name.casefold()
    if folded == compact.casefold():
        return True
    if name and folded == name.casefold():
        return True
    return bool(version is not None and folded.startswith("smartcad") and str(version) in folded)


def _programdata_product_dir(
    version: int | None,
    edition: str,
    *,
    name: str = "",
    data_dir: Path | None = None,
    local_dir: Path | None = None,
    install_dir: Path | None = None,
    registry_key: str = "",
) -> Path:
    user_root = _programdata_product_root()
    compact = compact_product_name(version, edition)
    default = user_root / compact
    if _has_programdata_markers(default):
        return default

    # 1. Inspect the target PC's existing HKCU config paths (handles version layout differences).
    if registry_key:
        existing = _read_existing_config_paths(registry_key)
        for cfg_name, expected_names in _SUBFOLDER_CONFIG_VALUES.items():
            cfg_path = existing.get(cfg_name.casefold())
            if cfg_path is None:
                continue
            if any(
                cfg_path.name.casefold() == exp.casefold() for exp in expected_names
            ) and _has_programdata_markers(cfg_path.parent):
                return cfg_path.parent
        log_path = existing.get("logfilepath")
        if log_path is not None and _has_programdata_markers(log_path):
            return log_path

    # 2. Scan plausible on-disk SmartCAD ProgramData / Roaming / Local / Install locations.
    candidates: list[Path] = []
    seen: set[str] = set()

    def add_candidate(path: Path | None) -> None:
        if path is None:
            return
        norm = _normalise_path(path)
        if norm not in seen:
            seen.add(norm)
            candidates.append(path)

    if name:
        add_candidate(user_root / name)
    if user_root.is_dir():
        try:
            for entry in sorted(user_root.iterdir(), key=lambda item: item.name.casefold()):
                if entry.is_dir() and _matches_product_folder(entry.name, compact, version, name):
                    add_candidate(entry)
        except OSError:
            pass

    softloid_root = user_root.parent
    if softloid_root.name.casefold() == "softloid" and softloid_root.is_dir():
        add_candidate(softloid_root / compact)
        if name:
            add_candidate(softloid_root / name)
        try:
            for entry in sorted(softloid_root.iterdir(), key=lambda item: item.name.casefold()):
                if entry.is_dir() and _matches_product_folder(entry.name, compact, version, name):
                    add_candidate(entry)
        except OSError:
            pass

    add_candidate(data_dir)
    add_candidate(local_dir)
    add_candidate(install_dir)

    for candidate in candidates:
        if _has_programdata_markers(candidate):
            return candidate
    return default


def _find_install_folder(name: str) -> Path | None:
    candidate = _default_install_folder(name)
    return candidate if candidate.is_dir() else None


def detect_products() -> list[Product]:
    """Every SmartCAD profile found in ``%APPDATA%`` or the registry, oldest first."""
    installations = detect_installations()
    by_name = {item.name.casefold(): item for item in installations}
    names: dict[str, tuple[str, Path]] = {}
    base = roaming_root()
    if base.is_dir():
        for entry in sorted(base.iterdir(), key=lambda item: item.name.casefold()):
            if entry.is_dir() and entry.name.casefold().startswith("smartcad"):
                names.setdefault(entry.name.casefold(), (entry.name, entry))
    try:
        registry_names = registry.read_subkeys(REGISTRY_ROOT)
    except (registry.RegistryUnavailableError, OSError):
        registry_names = []
    for name in registry_names:
        if name.casefold().startswith("smartcad"):
            names.setdefault(name.casefold(), (name, base / name))
    for installation in installations:
        names.setdefault(
            installation.name.casefold(), (installation.name, base / installation.name)
        )

    products: list[Product] = []
    for name, data_dir in names.values():
        version, edition = parse_product_name(name)
        installation = by_name.get(name.casefold())
        install_dir = (
            installation.folder if installation is not None else _find_install_folder(name)
        )
        registry_key = registry.join_path(REGISTRY_ROOT, name)
        local_dir = _local_product_dir(version, edition)
        products.append(
            Product(
                name=name,
                version=version,
                edition=edition,
                data_dir=data_dir,
                registry_key=registry_key,
                local_dir=local_dir,
                programdata_dir=_programdata_product_dir(
                    version,
                    edition,
                    name=name,
                    data_dir=data_dir,
                    local_dir=local_dir,
                    install_dir=install_dir,
                    registry_key=registry_key,
                ),
                install_dir=install_dir,
            )
        )
    products.sort(key=lambda item: (item.version or 0, item.name.casefold()))
    return products


def current_product(products: list[Product] | None = None) -> Product | None:
    """The SmartCAD profile in use (installed first, then newest version/files)."""
    products = detect_products() if products is None else list(products)
    if not products:
        return None
    return max(
        products,
        key=lambda item: (
            item.installed,
            item.version or 0,
            item.data_exists,
            _modified(item.data_dir),
        ),
    )


def _select_target_product(products: list[Product], backup: Backup) -> Product | None:
    """Prefer an installed copy of the backed-up version, else the newest installed."""
    installed = [item for item in products if item.installed]
    if not installed:
        return current_product(products)
    version = backup.version
    if version is not None:
        matching = [item for item in installed if item.version == version]
        if matching:
            edition = str(backup.manifest.get("edition") or "").casefold()
            same_edition = [item for item in matching if item.edition.casefold() == edition]
            if same_edition:
                matching = same_edition
            return max(matching, key=lambda item: item.name.casefold())
    return current_product(products)


def _modified(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def is_running() -> bool:
    """Return ``True`` when ``SmartCAD.exe`` is running."""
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


def directory_stats(path: Path) -> tuple[int, int]:
    """``(file count, bytes)`` below ``path`` (ignoring unreadable entries)."""
    files = 0
    total = 0
    if not path.is_dir():
        return files, total
    for entry in path.rglob("*"):
        try:
            if entry.is_file():
                files += 1
                total += entry.stat().st_size
        except OSError:
            continue
    return files, total


# ---------------------------------------------------------------------------
# Path mapping
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class PathRule:
    """Replace ``source`` with ``target`` in stored settings."""

    source: Path
    target: Path


class Remapper:
    """Replace the longest matching path prefix in one pass."""

    def __init__(self, rules: list[PathRule]) -> None:
        self._targets: dict[str, str] = {}
        for rule in sorted(rules, key=lambda item: len(str(item.source)), reverse=True):
            old = str(rule.source).rstrip("\\/")
            new = str(rule.target).rstrip("\\/")
            if not old or len(old) < 4 or old.casefold() == new.casefold():
                continue
            self._targets.setdefault(old.casefold(), new)
        self._pattern: re.Pattern[str] | None = None
        if self._targets:
            alternatives = "|".join(
                re.escape(item) for item in sorted(self._targets, key=len, reverse=True)
            )
            self._pattern = re.compile(
                rf"(?i)(?<![A-Za-z0-9_])(?:{alternatives})(?=$|[\\/;\"'<>,\r\n\t])"
            )

    @property
    def active(self) -> bool:
        return self._pattern is not None

    def remap(self, text: str) -> str:
        if self._pattern is None:
            return text
        return self._pattern.sub(lambda match: self._targets[match.group(0).casefold()], text)


def remap_text(text: str, rules: list[PathRule]) -> str:
    """Rewrite every known source path in ``text`` (used by tests and the GUI)."""
    return Remapper(rules).remap(str(text))


def _prune_missing_drive_roots(value: str) -> str:
    """Drop bare drive roots (e.g. ``D:\\``) from search paths when that drive is absent."""
    parts = value.split(";")
    kept: list[str] = []
    for part in parts:
        stripped = part.strip()
        if stripped and _BARE_DRIVE_RE.match(stripped):
            drive_root = stripped.rstrip("\\/") + "\\"
            try:
                if not Path(drive_root).exists():
                    continue
            except OSError:
                continue
        kept.append(part)
    return ";".join(kept)


def remap_registry_data(
    entry: dict,
    remapper: Remapper,
    *,
    value_name: str = "",
    ui_font_fallback: str = "",
) -> object:
    """Rewrite a dumped registry value while keeping its type."""
    kind = str(entry.get("type") or "REG_SZ").upper()
    data = entry.get("data")
    if kind in registry.TEXT_TYPES:
        text = remapper.remap(str(data or ""))
        folded_name = value_name.casefold()
        if folded_name in SEARCH_PATH_VALUES:
            text = _prune_missing_drive_roots(text)
        if (
            ui_font_fallback
            and folded_name in _UI_FONT_VALUES
            and text.strip().casefold() in _MALGUN_ALIASES
        ):
            text = ui_font_fallback
        return text
    if kind == "REG_MULTI_SZ":
        items = data if isinstance(data, (list, tuple)) else [data]
        return [remapper.remap(str(item)) for item in items]
    return data


def build_remap_rules(
    source: dict,
    target: dict,
    source_products: list[dict],
    target_product: Product,
) -> list[PathRule]:
    """Build the source -> target path pairs for a restore on this PC."""
    rules: list[PathRule] = []

    def add(old: object, new: object) -> None:
        if not old or not new:
            return
        old_path = Path(str(old))
        new_path = Path(str(new))
        if not old_path.is_absolute() or not new_path.is_absolute():
            return
        if len(str(old_path).rstrip("\\/")) < 4:
            return
        if _normalise_path(old_path) == _normalise_path(new_path):
            return
        rules.append(PathRule(old_path, new_path))

    for key in ("user_home", "appdata", "localappdata", "programdata", "repo_root"):
        add(source.get(key), target.get(key))
    add(source.get("install_dir"), target.get("install_dir"))
    add(source.get("roaming_dir"), target.get("roaming_dir"))
    add(source.get("local_dir"), target.get("local_dir"))
    add(source.get("programdata_dir"), target.get("programdata_dir"))

    source_docs = source.get("documents") or (
        Path(str(source["user_home"])) / "Documents" if source.get("user_home") else None
    )
    target_docs = target.get("documents") or (
        Path(str(target["user_home"])) / "Documents" if target.get("user_home") else None
    )
    add(source_docs, target_docs)

    source_temp = source.get("temp") or (
        Path(str(source["localappdata"])) / "Temp" if source.get("localappdata") else None
    )
    target_temp = target.get("temp") or (
        Path(str(target["localappdata"])) / "Temp" if target.get("localappdata") else None
    )
    add(source_temp, target_temp)

    source_programdata = source.get("programdata")
    target_programdata = target.get("programdata")
    source_user = source.get("user")
    target_user = target.get("user")
    if source_programdata and target_programdata and source_user and target_user:
        target_pd_user = Path(str(target_programdata)) / "SOFTLOID" / str(target_user)
        if target_product.programdata_dir is not None and _normalise_path(
            target_product.programdata_dir.parent
        ) == _normalise_path(Path(str(target_programdata)) / "SOFTLOID"):
            # Target SmartCAD uses ProgramData\SOFTLOID\<product> without a per-user folder.
            target_pd_user = target_product.programdata_dir
        add(
            Path(str(source_programdata)) / "SOFTLOID" / str(source_user),
            target_pd_user,
        )

    source_home = source.get("user_home")
    source_repo = source.get("repo_root")
    if source_home:
        repo_name = Path(str(source_repo)).name if source_repo else "SOLIDWORKS"
        add(Path(str(source_home)) / "github" / repo_name, target.get("repo_root"))

    for product in source_products:
        add(product.get("roaming_dir"), target.get("roaming_dir"))
        add(product.get("local_dir"), target.get("local_dir"))
        add(product.get("programdata_dir"), target.get("programdata_dir"))
        add(product.get("install_dir"), target.get("install_dir"))
        if source_docs and target_docs and product.get("version"):
            add(
                Path(str(source_docs))
                / compact_product_name(
                    _to_int(product.get("version")), str(product.get("edition") or "")
                ),
                Path(str(target_docs))
                / compact_product_name(target_product.version, target_product.edition),
            )

    unique: dict[str, PathRule] = {}
    for rule in rules:
        unique.setdefault(_normalise_path(rule.source), rule)
    return sorted(unique.values(), key=lambda item: len(str(item.source)), reverse=True)


def _normalise_path(path: Path | str) -> str:
    try:
        value = os.path.abspath(str(path))
    except OSError:  # pragma: no cover - defensive
        value = str(path)
    return os.path.normcase(value.rstrip("\\/"))


def _to_int(value: object) -> int | None:
    try:
        return int(value) if value else None
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Backups
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Backup:
    """One folder below ``SmartCAD/backups``."""

    path: Path
    manifest: dict

    @classmethod
    def load(cls, path: Path | str) -> Backup:
        folder = Path(path)
        manifest = _read_manifest(folder)
        if manifest is None:
            raise SmartCadError(f"Not a SmartCAD backup: {folder}")
        return cls(folder, manifest)

    @property
    def is_team_standard(self) -> bool:
        return self.path.name.casefold() == STANDARD_DIR

    @property
    def created(self) -> str:
        return str(self.manifest.get("created") or "")

    @property
    def display_created(self) -> str:
        return self.created[:19].replace("T", " ") or self.path.name

    @property
    def label(self) -> str:
        return str(self.manifest.get("label") or self.path.name)

    @property
    def product(self) -> str:
        return str(self.manifest.get("product") or "-")

    @property
    def version(self) -> int | None:
        value = self.manifest.get("version")
        try:
            return int(value) if value else None
        except (TypeError, ValueError):
            return None

    @property
    def hostname(self) -> str:
        return str(self.manifest.get("hostname") or "-")

    @property
    def user(self) -> str:
        return str(self.manifest.get("user") or "")

    @property
    def stats(self) -> dict:
        stats = self.manifest.get("stats")
        return stats if isinstance(stats, dict) else {}

    @property
    def file_count(self) -> int:
        return _stat_int(self.stats, "files")

    @property
    def byte_count(self) -> int:
        return _stat_int(self.stats, "bytes")

    @property
    def value_count(self) -> int:
        return _stat_int(self.stats, "values")

    @property
    def install(self) -> dict:
        install = self.manifest.get("install")
        return install if isinstance(install, dict) else {}


def backup_root(repo_root: Path | str) -> Path:
    return Path(repo_root) / BACKUP_DIR


def list_backups(root: Path | str) -> list[Backup]:
    """Team standard first, then newest first. Invalid folders are ignored."""
    folder = Path(root)
    if not folder.is_dir():
        return []
    items: list[Backup] = []
    for entry in folder.iterdir():
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        manifest = _read_manifest(entry)
        if manifest is not None:
            items.append(Backup(entry, manifest))
    standard = [item for item in items if item.is_team_standard]
    others = sorted(
        (item for item in items if not item.is_team_standard),
        key=lambda item: (item.created, item.path.name),
        reverse=True,
    )
    return standard + others


def team_standard(root: Path | str) -> Backup | None:
    for item in list_backups(root):
        if item.is_team_standard:
            return item
    return None


def create(
    root: Path | str,
    *,
    label: str = "",
    product: Product | None = None,
    registry_tree: dict | None = None,
    repo_root: Path | str | None = None,
    on_log=None,
) -> Backup:
    """Back up the current SmartCAD settings (files, HKCU key and install info)."""
    log = on_log or (lambda _line: None)
    folder = Path(root)
    target_product = product or current_product()
    if target_product is None:
        raise SmartCadError("SmartCAD settings were not found on this PC.")
    if not target_product.data_dir.is_dir():
        raise SmartCadError(f"SmartCAD settings folder not found: {target_product.data_dir}")

    repo = Path(repo_root) if repo_root is not None else _repo_root_for(folder)
    env = _target_environment(target_product, repo)
    products = [_product_record(item) for item in detect_products()]
    if not any(item["name"].casefold() == target_product.name.casefold() for item in products):
        products.append(_product_record(target_product))

    folder.mkdir(parents=True, exist_ok=True)
    created_at = datetime.now()
    target = _free_folder(folder, created_at.strftime("%Y%m%d-%H%M%S"))
    temporary = folder / f".{target.name}.tmp"
    if temporary.exists():
        shutil.rmtree(temporary)
    temporary.mkdir()

    try:
        files, total_bytes = _copy_tree(
            target_product.data_dir,
            temporary / FILES_DIR,
            on_log=lambda line: log(f"copy {line}"),
        )
        tree = registry_tree
        if tree is None:
            tree = _dump_registry(target_product.registry_key)
        values, keys = _count_tree(tree)
        install = _install_record(target_product)
        manifest = {
            "schema": SCHEMA,
            "created": created_at.isoformat(timespec="seconds"),
            "label": label.strip() or "Manual backup",
            "hostname": env.get("hostname") or socket.gethostname(),
            "user": env.get("user") or "",
            "product": target_product.name,
            "version": target_product.version,
            "edition": target_product.edition,
            "data_dir": str(target_product.data_dir),
            "registry_key": target_product.registry_key,
            "environment": env,
            "products": products,
            "install": install,
            "excluded": sorted(EXCLUDED_DIRS),
            "stats": {
                "files": files,
                "bytes": total_bytes,
                "values": values,
                "keys": keys,
            },
        }
        _write_json(temporary / MANIFEST_NAME, manifest)
        _write_json(temporary / REGISTRY_NAME, tree)
        os.replace(temporary, target)
    except Exception:
        shutil.rmtree(temporary, ignore_errors=True)
        raise
    log(
        f"backup {target} ({files} files, {total_bytes:,} bytes, "
        f"{values:,} registry values, {keys} keys)"
    )
    return Backup.load(target)


def delete(backup: Backup) -> None:
    if backup.is_team_standard:
        raise SmartCadError("The team standard cannot be deleted; replace it instead.")
    shutil.rmtree(backup.path)


def safety_backup(
    repo_root: Path | str,
    *,
    product: Product | None = None,
    on_log=None,
) -> Backup | None:
    """Best-effort backup of ``product`` (or the current profile) before a restore."""
    try:
        return create(
            backup_root(repo_root),
            label="Before restore",
            product=product,
            repo_root=repo_root,
            on_log=on_log,
        )
    except (SmartCadError, OSError):
        return None


# ---------------------------------------------------------------------------
# Restore
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class PathIssue:
    """A restored registry path setting that points to a missing folder or file."""

    key: str
    name: str
    path: str


@dataclass(slots=True)
class CleanupPlan:
    """Unnecessary old-version / stale-profile SmartCAD leftovers to remove on restore."""

    directories: list[Path] = field(default_factory=list)
    files: list[Path] = field(default_factory=list)
    registry_keys: list[str] = field(default_factory=list)
    registry_values: list[tuple[str, str]] = field(default_factory=list)
    skipped_installed: list[str] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return (
            not self.directories
            and not self.files
            and not self.registry_keys
            and not self.registry_values
        )

    @property
    def total(self) -> int:
        return (
            len(self.directories)
            + len(self.files)
            + len(self.registry_keys)
            + len(self.registry_values)
        )

    def preview_items(self, limit: int = 5, *, base_dir: Path | None = None) -> list[str]:
        items: list[str] = []
        for folder in self.directories:
            items.append(f"folder: {folder}")
        for stale_file in self.files:
            label = str(stale_file)
            if base_dir is not None:
                with contextlib.suppress(ValueError):
                    label = str(stale_file.relative_to(base_dir))
            items.append(f"file: {label}")
        for key_path in self.registry_keys:
            items.append(f"registry: HKCU\\{key_path}")
        for key_path, value_name in self.registry_values:
            items.append(f"registry value: HKCU\\{key_path}\\{value_name}")
        return items[:limit]

    def summary(self) -> str:
        parts: list[str] = []
        if self.directories:
            parts.append(f"{len(self.directories)} folder(s)")
        if self.files:
            parts.append(f"{len(self.files)} file(s)")
        if self.registry_keys:
            parts.append(f"{len(self.registry_keys)} registry key(s)")
        if self.registry_values:
            parts.append(f"{len(self.registry_values)} registry value(s)")
        return ", ".join(parts) if parts else "nothing to clean"


@dataclass(slots=True)
class RestorePlan:
    """What a restore will write where."""

    backup: Backup
    product: Product
    source_registry_key: str
    registry_tree: dict
    files: list[tuple[Path, Path]] = field(default_factory=list)
    rules: list[PathRule] = field(default_factory=list)
    value_count: int = 0
    key_count: int = 0
    skipped_volatile: int = 0
    lfs_pointers: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    source_profile: str = ""
    target_profile: str = ""
    fonts_dir: Path | None = None
    cleanup: CleanupPlan = field(default_factory=CleanupPlan)
    adapted_language: str = ""

    @property
    def data_dir(self) -> Path:
        return self.product.data_dir

    @property
    def empty(self) -> bool:
        return not self.files and self.value_count == 0

    @property
    def profile_renamed(self) -> bool:
        return bool(
            self.source_profile
            and self.target_profile
            and self.source_profile.casefold() != self.target_profile.casefold()
        )

    def summary(self) -> str:
        text = (
            f"{len(self.files)} file(s), {self.value_count:,} registry value(s), "
            f"{len(self.rules)} path adjustment(s) -> {self.product.name}"
        )
        notes: list[str] = []
        if self.profile_renamed:
            notes.append(f"profile {self.source_profile} -> {self.target_profile}")
        if self.adapted_language:
            notes.append(f"lang -> {self.adapted_language}")
        if self.skipped_volatile:
            notes.append(f"{self.skipped_volatile} PC-specific value(s) skipped")
        if not self.cleanup.empty:
            notes.append(f"clean {self.cleanup.summary()}")
        if self.fonts_dir is not None:
            notes.append("auto Add Fonts")
        if notes:
            text += f" ({'; '.join(notes)})"
        return text


@dataclass(slots=True)
class RestoreReport:
    files: int = 0
    values: int = 0
    text_files: int = 0
    remapped_values: int = 0
    cleaned_dirs: int = 0
    cleaned_files: int = 0
    cleaned_keys: int = 0
    cleaned_values: int = 0
    admin_cleanup_skipped: list[Path] = field(default_factory=list)
    font_report: fonts.FontReport | None = None
    failures: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failures

    @property
    def cleaned_total(self) -> int:
        return self.cleaned_dirs + self.cleaned_files + self.cleaned_keys + self.cleaned_values

    def summary(self) -> str:
        text = f"{self.files} file(s) and {self.values:,} registry value(s) restored"
        if self.text_files:
            text += f", {self.text_files} text file(s) adjusted"
        if self.remapped_values:
            text += f", {self.remapped_values} registry value(s) adjusted"
        if self.cleaned_total:
            cleaned_parts: list[str] = []
            if self.cleaned_dirs:
                cleaned_parts.append(f"{self.cleaned_dirs} folder(s)")
            if self.cleaned_files:
                cleaned_parts.append(f"{self.cleaned_files} file(s)")
            if self.cleaned_keys:
                cleaned_parts.append(f"{self.cleaned_keys} registry key(s)")
            if self.cleaned_values:
                cleaned_parts.append(f"{self.cleaned_values} registry value(s)")
            text += f", cleaned {' / '.join(cleaned_parts)}"
        if self.admin_cleanup_skipped:
            text += f", {len(self.admin_cleanup_skipped)} admin-protected folder(s) skipped"
        if self.font_report is not None:
            added = len(self.font_report.copied)
            registered = len(self.font_report.registered)
            if added or registered:
                text += f", {added} font(s) added ({registered} registered)"
            else:
                text += ", fonts up to date"
        if self.failures:
            text += f", {len(self.failures)} failure(s)"
        return text


def _sanitize_profile_name(name: str) -> str:
    cleaned = _INVALID_PROFILE_CHARS_RE.sub("", str(name or "")).strip().strip(".")
    if not cleaned:
        return ""
    stem = cleaned.split(".", 1)[0].casefold()
    if stem in _WINDOWS_RESERVED_NAMES:
        return ""
    return cleaned


def detect_active_profile(tree: dict) -> str:
    """Return the active non-Default SmartCAD profile name in ``tree``, or ``''``."""
    keys = tree.get("keys")
    if not isinstance(keys, dict):
        return ""
    profiles_node = next(
        (node for key, node in keys.items() if key.casefold() == "profiles"),
        None,
    )
    if not isinstance(profiles_node, dict):
        return ""
    profile_keys = profiles_node.get("keys")
    if not isinstance(profile_keys, dict) or not profile_keys:
        return ""
    by_folded = {name.casefold(): name for name in profile_keys}
    values = profiles_node.get("values")
    if isinstance(values, dict):
        ordered_names = [""] + [name for name in values if name != ""]
        for value_name in ordered_names:
            entry = values.get(value_name)
            if not isinstance(entry, dict):
                continue
            candidate = str(entry.get("data") or "").strip()
            if not candidate or candidate.casefold() == "default":
                continue
            matched = by_folded.get(candidate.casefold())
            if matched:
                return matched
    return ""


def _rewrite_subtree_paths(node: dict, new_path: str) -> dict:
    children: dict[str, dict] = {}
    for child_name, child_node in node.get("keys", {}).items():
        children[child_name] = _rewrite_subtree_paths(
            child_node, registry.join_path(new_path, child_name)
        )
    return {
        "path": new_path,
        "values": dict(node.get("values", {})),
        "keys": children,
    }


def _rename_profile_in_tree(tree: dict, root: str, old_name: str, new_name: str) -> dict:
    """Rename ``Profiles\\<old_name>`` and active-profile references to ``new_name``."""
    if not old_name or not new_name or old_name.casefold() == new_name.casefold():
        return tree
    root_path = str(tree.get("path") or root)
    top_keys = dict(tree.get("keys", {}))
    profiles_key_name = next(
        (key for key in top_keys if key.casefold() == "profiles"),
        None,
    )
    if profiles_key_name is None:
        return tree
    profiles_node = top_keys[profiles_key_name]
    profiles_path = str(
        profiles_node.get("path") or registry.join_path(root_path, profiles_key_name)
    )

    new_profile_values: dict[str, dict] = {}
    for value_name, entry in profiles_node.get("values", {}).items():
        if (
            isinstance(entry, dict)
            and str(entry.get("data") or "").strip().casefold() == old_name.casefold()
        ):
            updated = dict(entry)
            updated["data"] = new_name
            new_profile_values[value_name] = updated
        else:
            new_profile_values[value_name] = entry

    new_profile_keys: dict[str, dict] = {}
    for child_name, child_node in profiles_node.get("keys", {}).items():
        if child_name.casefold() == old_name.casefold():
            renamed_path = registry.join_path(profiles_path, new_name)
            new_profile_keys[new_name] = _rewrite_subtree_paths(child_node, renamed_path)
        elif child_name.casefold() == new_name.casefold():
            # Replaced by the renamed active profile.
            continue
        else:
            new_profile_keys[child_name] = child_node

    top_keys[profiles_key_name] = {
        "path": profiles_path,
        "values": new_profile_values,
        "keys": new_profile_keys,
    }
    return {
        "path": root_path,
        "values": dict(tree.get("values", {})),
        "keys": top_keys,
    }


def _rename_profile_file(relative: Path, old_name: str, new_name: str) -> Path:
    if (
        old_name
        and new_name
        and old_name.casefold() != new_name.casefold()
        and relative.suffix.lower() in _PROFILE_FILE_SUFFIXES
        and relative.stem.casefold() == old_name.casefold()
    ):
        return relative.with_name(f"{new_name}{relative.suffix}")
    return relative


def _profile_file_rules(
    source_env: dict,
    source_products: list[dict],
    target_product: Product,
    old_name: str,
    new_name: str,
    files_dir: Path,
) -> list[PathRule]:
    if not old_name or not new_name or old_name.casefold() == new_name.casefold():
        return []
    suffixes: dict[str, str] = {".cui": ".CUI", ".xml": ".xml"}
    if files_dir.is_dir():
        for entry in files_dir.rglob("*"):
            if (
                entry.is_file()
                and entry.suffix.lower() in _PROFILE_FILE_SUFFIXES
                and entry.stem.casefold() == old_name.casefold()
            ):
                suffixes[entry.suffix.lower()] = entry.suffix

    roaming_dirs: list[Path] = []
    for raw in [source_env.get("roaming_dir"), *(p.get("roaming_dir") for p in source_products)]:
        if raw:
            candidate = Path(str(raw))
            if candidate.is_absolute() and candidate not in roaming_dirs:
                roaming_dirs.append(candidate)

    rules: list[PathRule] = []
    for src_roaming in roaming_dirs:
        for suffix in suffixes.values():
            old_file = src_roaming / f"{old_name}{suffix}"
            new_file = target_product.data_dir / f"{new_name}{suffix}"
            if _normalise_path(old_file) != _normalise_path(new_file):
                rules.append(PathRule(old_file, new_file))
    return rules


def _installed_font_names() -> set[str]:
    names = {fonts.normalise_registry_name(n) for n in fonts.read_system_font_names()}
    names.update(fonts.normalise_registry_name(n) for n in fonts.read_registered_fonts())
    return names


def resolve_ui_font_fallback(installed_names: set[str] | None = None) -> str:
    """Return a Korean-capable fallback font when Malgun Gothic is not installed."""
    names = _installed_font_names() if installed_names is None else installed_names
    if any(fonts._name_installed(alias, names) for alias in _MALGUN_ALIASES):
        return ""
    for candidate in (_FALLBACK_UI_FONT, "Arial Unicode MS"):
        if fonts._name_installed(candidate, names):
            return candidate
    return ""


def install_repository_fonts(
    fonts_dir: Path,
    *,
    destination: Path | None = None,
    on_log=None,
) -> fonts.FontReport:
    """Run ``Add Fonts`` for ``Fonts_TrueType`` (idempotent, per-user, no admin)."""
    log = on_log or (lambda _line: None)
    try:
        font_plan = fonts.build_plan(fonts_dir, destination=destination, register=True)
    except fonts.FontError as exc:
        report = fonts.FontReport()
        report.errors.append(str(exc))
        return report
    if not font_plan.to_copy and not font_plan.to_register:
        report = fonts.FontReport(
            skipped=list(font_plan.present),
            already=[s for s in font_plan.statuses if s.registry_action == "registered"],
            elsewhere=list(font_plan.elsewhere),
        )
        log("fonts: all repository fonts are already installed")
        return report
    return fonts.execute(font_plan, on_log=log)


def is_git_lfs_pointer(path: Path) -> bool:
    """True when ``path`` is an un-fetched Git LFS pointer stub instead of real data."""
    try:
        if not path.is_file() or path.stat().st_size > 1024:
            return False
        with path.open("rb") as handle:
            head = handle.read(len(_GIT_LFS_PREFIX))
    except OSError:
        return False
    return head == _GIT_LFS_PREFIX


def _relative_registry_subkey(path: str, root: str) -> str:
    value = str(path).strip("\\")
    base = str(root).strip("\\")
    if value.casefold() == base.casefold():
        return ""
    prefix = base + "\\"
    if value.casefold().startswith(prefix.casefold()):
        return value[len(prefix) :]
    return value


def is_volatile_key(path: str, root: str) -> bool:
    """True when a registry subkey holds PC-specific state that should not be copied."""
    rel = _relative_registry_subkey(path, root).casefold()
    if not rel:
        return False
    for subkey in VOLATILE_SUBKEYS:
        if rel == subkey or rel.startswith(subkey + "\\"):
            return True
    parts = rel.split("\\")
    if len(parts) >= 3 and parts[0] == "profiles":
        profile_tail = "\\".join(parts[2:])
        for tail in VOLATILE_PROFILE_SUBKEYS:
            if profile_tail == tail or profile_tail.startswith(tail + "\\"):
                return True
    return False


def is_volatile_value(path: str, root: str, name: str) -> bool:
    """True when a single registry value holds PC-specific state."""
    folded = name.casefold()
    if folded in VOLATILE_VALUES:
        return True
    rel = _relative_registry_subkey(path, root)
    return not rel and folded in VOLATILE_ROOT_VALUES


def _filter_volatile_tree(tree: dict, root: str) -> tuple[dict, int]:
    """Strip PC-specific keys and values from ``tree`` and return ``(filtered, skipped)``."""
    skipped = 0

    def walk(node: dict, current_path: str) -> dict | None:
        nonlocal skipped
        if is_volatile_key(current_path, root):
            dropped_values, _dropped_keys = _count_tree(node)
            skipped += dropped_values
            return None
        kept_values: dict[str, dict] = {}
        for name, entry in node.get("values", {}).items():
            if is_volatile_value(current_path, root, name):
                skipped += 1
            else:
                kept_values[name] = entry
        kept_keys: dict[str, dict] = {}
        for child_name, child_node in node.get("keys", {}).items():
            child_path = child_node.get("path") or registry.join_path(current_path, child_name)
            filtered_child = walk(child_node, child_path)
            if filtered_child is not None:
                kept_keys[child_name] = filtered_child
        return {"path": current_path, "values": kept_values, "keys": kept_keys}

    root_path = str(tree.get("path") or root)
    result = walk(tree, root_path) or {"path": root_path, "values": {}, "keys": {}}
    return result, skipped


def _tree_ui_language(tree: dict) -> str:
    settings = tree.get("keys", {}).get("Settings", {})
    values = settings.get("values", {}) if isinstance(settings, dict) else {}
    entry = values.get("UILANG")
    if isinstance(entry, dict):
        return str(entry.get("data") or "").strip()
    return ""


def _resolve_target_ui_language(target_product: Product, backup_lang: str) -> str:
    """Return an installed language pack name when ``backup_lang`` is missing on target."""
    if not backup_lang or not target_product.install_dir:
        return ""
    lang_root = target_product.install_dir / "Lang"
    if not lang_root.is_dir():
        return ""
    installed = {
        entry.name.casefold(): entry.name for entry in lang_root.iterdir() if entry.is_dir()
    }
    if backup_lang.casefold() in installed:
        return ""
    if "eng" in installed:
        return installed["eng"]
    return sorted(installed.values())[0] if installed else ""


def _adapt_tree_language(
    tree: dict,
    old_lang: str,
    new_lang: str,
    active_profile: str,
) -> dict:
    """Rewrite ``UILANG``, ``UILANGID``, ``Profiles\\<lang>`` and ``lang\\<old>`` help paths."""
    if not old_lang or not new_lang or old_lang.casefold() == new_lang.casefold():
        return tree
    lang_re = re.compile(rf"(?i)(\\lang\\){re.escape(old_lang)}(?=$|\\|;)")

    def transform(node: dict, rel_parts: tuple[str, ...]) -> dict:
        values: dict[str, dict] = {}
        for name, entry in node.get("values", {}).items():
            if not isinstance(entry, dict):
                values[name] = entry
                continue
            updated = dict(entry)
            if rel_parts == ("settings",):
                if name.casefold() == "uilang":
                    updated["data"] = new_lang
                elif name.casefold() == "uilangid" and new_lang.upper() in _LANG_IDS:
                    updated["data"] = _LANG_IDS[new_lang.upper()]
            elif len(rel_parts) >= 3 and rel_parts[0] == "profiles" and rel_parts[2] == "config":
                if name.casefold() == "uilang":
                    updated["data"] = new_lang
                elif isinstance(updated.get("data"), str):
                    updated["data"] = lang_re.sub(rf"\g<1>{new_lang}", updated["data"])
            values[name] = updated

        if rel_parts == ("profiles",):
            # Move Profiles\<old_lang> active profile pointer to Profiles\<new_lang>.
            old_key = next((k for k in values if k.casefold() == old_lang.casefold()), None)
            profile_val = (
                str(values[old_key].get("data") or "") if old_key is not None else active_profile
            )
            if old_key is not None:
                del values[old_key]
            if profile_val:
                values[new_lang] = {"type": "REG_SZ", "data": profile_val}

        children = {
            child_name: transform(child_node, (*rel_parts, child_name.casefold()))
            for child_name, child_node in node.get("keys", {}).items()
        }
        return {"path": node.get("path", ""), "values": values, "keys": children}

    return transform(tree, ())


def plan_cleanup(
    target_product: Product,
    *,
    products: list[Product] | None = None,
    source_profile: str = "",
    target_profile: str = "",
    planned_targets: set[str] | None = None,
    scan_registry: bool = True,
    registry_subkeys: list[str] | None = None,
    target_profile_subkeys: list[str] | None = None,
    target_profile_values: dict[str, str] | None = None,
    original_language: str = "",
    adapted_language: str = "",
) -> CleanupPlan:
    """Find old/uninstalled SmartCAD version remnants and stale profile leftovers.

    Never marks ``target_product`` or any other *installed* SmartCAD version for removal.
    """
    plan = CleanupPlan()
    all_products = detect_products() if products is None else list(products)
    keep_names = {target_product.name.casefold()}
    target_compact = compact_product_name(target_product.version, target_product.edition)
    keep_compacts = {target_compact.casefold()}
    keep_dirs = {_normalise_path(target_product.data_dir)}
    if target_product.local_dir is not None:
        keep_dirs.add(_normalise_path(target_product.local_dir))
    if target_product.programdata_dir is not None:
        keep_dirs.add(_normalise_path(target_product.programdata_dir))

    for item in all_products:
        if item.installed:
            keep_names.add(item.name.casefold())
            keep_compacts.add(compact_product_name(item.version, item.edition).casefold())
            keep_dirs.add(_normalise_path(item.data_dir))
            if item.local_dir is not None:
                keep_dirs.add(_normalise_path(item.local_dir))
            if item.programdata_dir is not None:
                keep_dirs.add(_normalise_path(item.programdata_dir))
            if item.name.casefold() != target_product.name.casefold():
                plan.skipped_installed.append(item.name)

    seen_dirs: set[str] = set()

    def scan_container(container: Path | None, *, match_compact: bool) -> None:
        if container is None or not container.is_dir():
            return
        try:
            entries = sorted(container.iterdir(), key=lambda entry: entry.name.casefold())
        except OSError:
            return
        for entry in entries:
            if not entry.is_dir():
                continue
            folded = entry.name.casefold()
            if not folded.startswith("smartcad"):
                continue
            norm = _normalise_path(entry)
            if norm in keep_dirs or norm in seen_dirs:
                continue
            if folded in keep_names:
                continue
            if match_compact and folded in keep_compacts:
                continue
            seen_dirs.add(norm)
            plan.directories.append(entry)

    # 1. Orphaned directories for uninstalled SmartCAD versions (Roaming, Local, ProgramData).
    scan_container(target_product.data_dir.parent, match_compact=False)
    if target_product.local_dir is not None:
        scan_container(target_product.local_dir.parent, match_compact=True)
    if target_product.programdata_dir is not None:
        pd_parent = target_product.programdata_dir.parent
        pd_in_softloid = (
            pd_parent.name.casefold() == "softloid"
            or pd_parent.parent.name.casefold() == "softloid"
        )
        same_as_known = _normalise_path(pd_parent) == _normalise_path(
            target_product.data_dir.parent
        ) or (
            target_product.local_dir is not None
            and _normalise_path(pd_parent) == _normalise_path(target_product.local_dir.parent)
        )
        if pd_in_softloid and not same_as_known:
            scan_container(pd_parent, match_compact=True)

    # 2. Stale profile files (old source_profile .CUI/.xml) and .tmp/.bak inside target data_dir.
    keep_files = planned_targets or set()
    profile_renamed = bool(
        source_profile and target_profile and source_profile.casefold() != target_profile.casefold()
    )
    if target_product.data_dir.is_dir():
        try:
            candidates = sorted(
                target_product.data_dir.rglob("*"), key=lambda item: str(item).casefold()
            )
        except OSError:
            candidates = []
        for entry in candidates:
            if not entry.is_file():
                continue
            if _normalise_path(entry) in keep_files:
                continue
            suffix = entry.suffix.lower()
            if suffix in _STALE_FILE_SUFFIXES or (
                profile_renamed
                and suffix in _PROFILE_FILE_SUFFIXES
                and entry.stem.casefold() == source_profile.casefold()
            ):
                plan.files.append(entry)

    # 3. Orphaned HKCU\Software\SOFTLOID\SmartCAD* keys and stale renamed profile subkey.
    if scan_registry or registry_subkeys is not None:
        if registry_subkeys is None:
            try:
                subkeys = registry.read_subkeys(REGISTRY_ROOT)
            except (registry.RegistryUnavailableError, OSError):
                subkeys = []
        else:
            subkeys = list(registry_subkeys)
        for name in sorted(subkeys, key=str.casefold):
            if not name.casefold().startswith("smartcad"):
                continue
            if name.casefold() in keep_names:
                continue
            plan.registry_keys.append(registry.join_path(REGISTRY_ROOT, name))

    if profile_renamed and (scan_registry or target_profile_subkeys is not None):
        profiles_key = registry.join_path(target_product.registry_key, "Profiles")
        if target_profile_subkeys is None:
            try:
                prof_keys = registry.read_subkeys(profiles_key)
            except (registry.RegistryUnavailableError, OSError):
                prof_keys = []
        else:
            prof_keys = list(target_profile_subkeys)
        for name in prof_keys:
            if name.casefold() == source_profile.casefold():
                plan.registry_keys.append(registry.join_path(profiles_key, name))

    if (profile_renamed or adapted_language) and (
        scan_registry or target_profile_values is not None
    ):
        profiles_key = registry.join_path(target_product.registry_key, "Profiles")
        if target_profile_values is None:
            try:
                prof_values = registry.read_values(profiles_key)
            except (registry.RegistryUnavailableError, OSError):
                prof_values = {}
        else:
            prof_values = dict(target_profile_values)
        active_lang = (adapted_language or original_language).casefold()
        for value_name, value_data in sorted(prof_values.items(), key=lambda kv: kv[0].casefold()):
            if not value_name:
                continue
            folded_name = value_name.casefold()
            is_replaced_lang = bool(
                adapted_language
                and original_language
                and folded_name == original_language.casefold()
            )
            is_ghost_profile = bool(
                profile_renamed
                and folded_name != active_lang
                and str(value_data).strip().casefold() == source_profile.casefold()
            )
            if is_replaced_lang or is_ghost_profile:
                plan.registry_values.append((profiles_key, value_name))

    return plan


def _collect_plan_warnings(
    backup: Backup,
    target_product: Product,
    tree: dict,
    lfs_pointers: list[Path],
    *,
    require_installed: bool,
    adapted_language: str = "",
    original_language: str = "",
) -> list[str]:
    warnings: list[str] = []
    if require_installed and needs_first_run(target_product):
        warnings.append(
            "SmartCAD has not completed first-run setup for this user "
            "(ProgramData Print Styles/Printers may be missing). "
            "Launch and close SmartCAD once before restoring."
        )
    if lfs_pointers:
        names = ", ".join(item.name for item in lfs_pointers[:4])
        extra = f" (+{len(lfs_pointers) - 4} more)" if len(lfs_pointers) > 4 else ""
        warnings.append(
            f"{len(lfs_pointers)} backup file(s) are un-fetched Git LFS pointers "
            f"({names}{extra}). Run 'git lfs install && git lfs pull' before restoring."
        )
    if backup.version and target_product.version and backup.version != target_product.version:
        warnings.append(
            f"Version mismatch: backup is SmartCAD {backup.version}, "
            f"target is SmartCAD {target_product.version}. "
            "CUI menus and options may need review after restoring."
        )
    source_edition = str(backup.manifest.get("edition") or "").strip()
    if (
        source_edition
        and target_product.edition
        and source_edition.casefold() != target_product.edition.casefold()
    ):
        warnings.append(
            f"Edition mismatch: backup is '{source_edition}', target is '{target_product.edition}'."
        )
    if adapted_language and original_language:
        warnings.append(
            f"Language pack mismatch: backup uses UILANG='{original_language}', "
            f"adapted automatically to installed '{adapted_language}'."
        )
    else:
        ui_lang = _tree_ui_language(tree)
        if ui_lang and target_product.install_dir:
            lang_root = target_product.install_dir / "Lang"
            if lang_root.is_dir() and not (lang_root / ui_lang).is_dir():
                warnings.append(
                    f"Language pack mismatch: backup uses UILANG='{ui_lang}', "
                    f"which was not found under {lang_root}."
                )
    return warnings


def _subfolder_remap_rules(
    source_env: dict,
    source_products: list[dict],
    target_product: Product,
    *,
    scan_registry: bool = True,
) -> list[PathRule]:
    """Map ProgramData subfolders to real target locations when layouts differ across versions."""
    source_pd_dirs: list[Path] = []
    seen_src: set[str] = set()
    for raw in [
        source_env.get("programdata_dir"),
        *(item.get("programdata_dir") for item in source_products),
    ]:
        if not raw:
            continue
        candidate = Path(str(raw))
        if not candidate.is_absolute():
            continue
        norm = _normalise_path(candidate)
        if norm not in seen_src:
            seen_src.add(norm)
            source_pd_dirs.append(candidate)
    if not source_pd_dirs:
        return []

    existing_cfg = _read_existing_config_paths(target_product.registry_key) if scan_registry else {}
    fallback_roots = [
        folder
        for folder in (
            target_product.programdata_dir,
            target_product.data_dir,
            target_product.local_dir,
            target_product.install_dir,
        )
        if folder is not None
    ]

    rules: list[PathRule] = []
    for cfg_name, subfolder_names in _SUBFOLDER_CONFIG_VALUES.items():
        primary_sub = subfolder_names[0]
        # If target_product.programdata_dir already contains this subfolder, the main rule suffices.
        if target_product.programdata_dir is not None:
            try:
                if (target_product.programdata_dir / primary_sub).is_dir():
                    continue
            except OSError:
                pass

        resolved: Path | None = existing_cfg.get(cfg_name.casefold())
        if resolved is None:
            for root in fallback_roots:
                for sub_name in subfolder_names:
                    probe = root / sub_name
                    try:
                        if probe.is_dir():
                            resolved = probe
                            break
                    except OSError:
                        continue
                if resolved is not None:
                    break
        if resolved is None:
            continue

        for src_pd in source_pd_dirs:
            src_sub = src_pd / primary_sub
            if _normalise_path(src_sub) != _normalise_path(resolved):
                rules.append(PathRule(src_sub, resolved))
    return rules


def plan_restore(
    backup: Backup,
    product: Product | None = None,
    *,
    repo_root: Path | str | None = None,
    require_installed: bool = True,
    include_volatile: bool = False,
    profile_name: str | None = None,
    install_fonts: bool = True,
    clean_leftovers: bool = True,
) -> RestorePlan:
    """Map a backup onto this PC, adjusting installation, profile, language and user paths."""
    if require_installed and not is_installed():
        raise SmartCadNotInstalledError(
            "SmartCAD is not installed on this PC. Install SmartCAD before restoring."
        )

    detected = detect_products() if (product is None or require_installed) else []
    target_product = product
    if target_product is None:
        target_product = _select_target_product(detected, backup)
    if target_product is None:
        raise SmartCadNotInstalledError(
            "SmartCAD is not installed on this PC. Install SmartCAD before restoring."
        )
    if require_installed and not target_product.installed:
        installed = current_product(detected)
        if installed is None or not installed.installed:
            raise SmartCadNotInstalledError(
                "SmartCAD is not installed on this PC. Install SmartCAD before restoring."
            )
        target_product = installed

    repo = Path(repo_root) if repo_root is not None else _repo_root_for(backup.path)
    target_env = _target_environment(target_product, repo)
    source_env = _source_paths(backup.manifest)
    source_products = _source_products(backup.manifest)
    rules = build_remap_rules(source_env, target_env, source_products, target_product)
    subfolder_rules = _subfolder_remap_rules(
        source_env,
        source_products,
        target_product,
        scan_registry=require_installed,
    )
    if subfolder_rules:
        merged_sub: dict[str, PathRule] = {}
        for rule in (*subfolder_rules, *rules):
            merged_sub.setdefault(_normalise_path(rule.source), rule)
        rules = sorted(merged_sub.values(), key=lambda item: len(str(item.source)), reverse=True)

    raw_tree = _read_registry_tree(backup.path) or {
        "path": str(backup.manifest.get("registry_key") or target_product.registry_key),
        "values": {},
        "keys": {},
    }
    source_key = str(
        backup.manifest.get("registry_key") or raw_tree.get("path") or target_product.registry_key
    )
    if include_volatile:
        tree, skipped_volatile = raw_tree, 0
    else:
        tree, skipped_volatile = _filter_volatile_tree(raw_tree, source_key)

    source_profile = detect_active_profile(tree)
    desired_profile = _sanitize_profile_name(
        profile_name if profile_name is not None else str(target_env.get("user") or "")
    )
    if source_profile and desired_profile and desired_profile.casefold() != "default":
        target_profile = desired_profile
    else:
        target_profile = source_profile

    files_dir = backup.path / FILES_DIR
    if source_profile and target_profile and source_profile.casefold() != target_profile.casefold():
        tree = _rename_profile_in_tree(tree, source_key, source_profile, target_profile)
        extra_rules = _profile_file_rules(
            source_env,
            source_products,
            target_product,
            source_profile,
            target_profile,
            files_dir,
        )
        merged_rules: dict[str, PathRule] = {}
        for rule in (*extra_rules, *rules):
            merged_rules.setdefault(_normalise_path(rule.source), rule)
        rules = sorted(merged_rules.values(), key=lambda item: len(str(item.source)), reverse=True)

    original_lang = _tree_ui_language(tree)
    adapted_lang = _resolve_target_ui_language(target_product, original_lang)
    if adapted_lang:
        tree = _adapt_tree_language(
            tree,
            original_lang,
            adapted_lang,
            target_profile or source_profile or "Default",
        )

    files: list[tuple[Path, Path]] = []
    lfs_pointers: list[Path] = []
    if files_dir.is_dir():
        for source in sorted(files_dir.rglob("*"), key=lambda item: str(item).casefold()):
            if not source.is_file():
                continue
            relative = source.relative_to(files_dir)
            if is_git_lfs_pointer(source):
                lfs_pointers.append(source)
            target_rel = _rename_profile_file(relative, source_profile, target_profile)
            files.append((source, target_product.data_dir / target_rel))
    values, keys = _count_tree(tree)
    warnings = _collect_plan_warnings(
        backup,
        target_product,
        tree,
        lfs_pointers,
        require_installed=require_installed,
        adapted_language=adapted_lang,
        original_language=original_lang,
    )
    fonts_candidate = repo / FONTS_DIR
    fonts_dir = fonts_candidate if (install_fonts and fonts_candidate.is_dir()) else None
    if clean_leftovers:
        cleanup = plan_cleanup(
            target_product,
            products=detected if require_installed else [target_product],
            source_profile=source_profile,
            target_profile=target_profile,
            planned_targets={_normalise_path(target) for _src, target in files},
            scan_registry=require_installed,
            original_language=original_lang,
            adapted_language=adapted_lang,
        )
    else:
        cleanup = CleanupPlan()
    return RestorePlan(
        backup=backup,
        product=target_product,
        source_registry_key=source_key,
        registry_tree=tree,
        files=files,
        rules=rules,
        value_count=values,
        key_count=keys,
        skipped_volatile=skipped_volatile,
        lfs_pointers=lfs_pointers,
        warnings=warnings,
        source_profile=source_profile,
        target_profile=target_profile,
        fonts_dir=fonts_dir,
        cleanup=cleanup,
        adapted_language=adapted_lang,
    )


def _make_writable(path: Path | str) -> None:
    """Clear the Windows read-only attribute so a file can be overwritten or deleted."""
    with contextlib.suppress(OSError):
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)


def _remove_readonly_onexc(func, path: str, exc: BaseException) -> None:
    if isinstance(exc, PermissionError):
        _make_writable(path)
        func(path)
        return
    raise exc


def _is_programdata_cleanup_dir(stale_dir: Path, plan: RestorePlan) -> bool:
    """True when ``stale_dir`` sits under ProgramData (where old folders may be admin-owned)."""
    norm = _normalise_path(stale_dir)
    pd_roots: list[Path] = [programdata_root()]
    if plan.product.programdata_dir is not None:
        pd_parent = plan.product.programdata_dir.parent
        user_parents = {_normalise_path(plan.product.data_dir.parent)}
        if plan.product.local_dir is not None:
            user_parents.add(_normalise_path(plan.product.local_dir.parent))
        if _normalise_path(pd_parent) not in user_parents:
            pd_roots.append(pd_parent)
    for root in pd_roots:
        root_norm = _normalise_path(root)
        if norm == root_norm or norm.startswith(root_norm + os.sep):
            return True
    return False


def admin_cleanup_command(directories: list[Path]) -> str:
    """Return a PowerShell command to remove admin-protected leftover folders."""
    commands: list[str] = []
    for folder in directories:
        quoted = "'" + str(folder).replace("'", "''") + "'"
        commands.append(f"Remove-Item -LiteralPath {quoted} -Recurse -Force")
    return "; ".join(commands)


def _is_safe_admin_cleanup_dir(folder: Path, protected_dirs: set[str]) -> bool:
    """Only allow elevated deletion of uninstalled ``SOFTLOID\\...\\SmartCAD*`` folders."""
    name = folder.name.casefold()
    if not name.startswith("smartcad"):
        return False
    parent = folder.parent
    in_softloid = (
        parent.name.casefold() == "softloid" or parent.parent.name.casefold() == "softloid"
    )
    if not in_softloid:
        return False
    return _normalise_path(folder) not in protected_dirs


def clean_admin_directories(
    directories: list[Path],
    *,
    products: list[Product] | None = None,
    on_log=None,
) -> tuple[list[Path], list[str]]:
    """Remove admin-protected SmartCAD leftover folders via one elevated PowerShell run."""
    import tempfile

    from Solidworks import organize

    log = on_log or (lambda _line: None)
    all_products = detect_products() if products is None else list(products)
    protected: set[str] = set()
    for item in all_products:
        if not item.installed:
            continue
        for folder in (item.data_dir, item.local_dir, item.programdata_dir, item.install_dir):
            if folder is not None:
                protected.add(_normalise_path(folder))

    targets: list[Path] = []
    errors: list[str] = []
    for folder in directories:
        path = Path(folder)
        if not _is_safe_admin_cleanup_dir(path, protected):
            errors.append(f"skipped unsafe or active folder: {path}")
            continue
        if path.exists():
            targets.append(path)

    if not targets:
        return [], errors

    with tempfile.TemporaryDirectory(prefix="swconfig-smartcad-clean-") as temp_dir:
        log_path = Path(temp_dir) / "cleanup.log"
        lines = [
            "$ErrorActionPreference = 'Continue'",
            f"$log = {organize.ps_quote(str(log_path))}",
            "Set-Content -LiteralPath $log -Value 'start' -Encoding UTF8",
            organize._PS_HELPERS,
        ]
        for target in targets:
            lines.append(f"Remove-DirTree {organize.ps_quote(str(target))}")
        lines.append("Step 'done'")
        ok, output = organize.run_elevated("\n".join(lines) + "\n", log_path)

    if output:
        for line in output.splitlines():
            stripped = line.strip()
            if stripped.startswith("OK: "):
                log(f"cleaned (admin) {stripped[4:]}")
            elif stripped.startswith("ERR: "):
                detail = stripped[5:]
                errors.append(detail)
                log(f"admin cleanup failed: {detail}")
    elif not ok:
        errors.append("Administrator cleanup was cancelled or failed to run.")

    removed: list[Path] = []
    for target in targets:
        if not target.exists():
            removed.append(target)
        elif not any(str(target).casefold() in err.casefold() for err in errors):
            errors.append(f"{target}: folder still exists after administrator cleanup")
    return removed, errors


def execute(
    plan: RestorePlan,
    *,
    on_log=None,
    registry_enabled: bool = True,
    check_running: bool = True,
    require_installed: bool = True,
    install_fonts: bool = True,
    clean_leftovers: bool = True,
) -> RestoreReport:
    """Clean leftovers, install fonts, and write the planned files and registry values."""
    log = on_log or (lambda _line: None)
    if check_running and is_running():
        raise SmartCadError("Close SmartCAD before restoring its settings.")
    if require_installed and not plan.product.installed:
        raise SmartCadNotInstalledError(
            "SmartCAD is not installed on this PC. Restore was cancelled."
        )
    if plan.empty:
        raise SmartCadError("This backup has no SmartCAD settings.")

    report = RestoreReport()
    if clean_leftovers and not plan.cleanup.empty:
        for stale_file in plan.cleanup.files:
            try:
                _make_writable(stale_file)
                stale_file.unlink(missing_ok=True)
            except OSError as exc:
                report.failures.append(f"cleanup {stale_file}: {exc}")
                continue
            report.cleaned_files += 1
            log(f"cleaned file {stale_file}")
        for stale_dir in plan.cleanup.directories:
            try:
                if stale_dir.exists():
                    shutil.rmtree(stale_dir, onexc=_remove_readonly_onexc)
            except PermissionError as exc:
                if _is_programdata_cleanup_dir(stale_dir, plan):
                    report.admin_cleanup_skipped.append(stale_dir)
                    log(
                        f"skipped admin-protected leftover folder (requires administrator): "
                        f"{stale_dir}"
                    )
                    continue
                report.failures.append(f"cleanup {stale_dir}: {exc}")
                continue
            except OSError as exc:
                report.failures.append(f"cleanup {stale_dir}: {exc}")
                continue
            report.cleaned_dirs += 1
            log(f"cleaned folder {stale_dir}")
        if registry_enabled:
            target_root_folded = plan.product.registry_key.casefold()
            for stale_key in plan.cleanup.registry_keys:
                if (
                    not _is_within(stale_key, REGISTRY_ROOT)
                    or stale_key.casefold() == REGISTRY_ROOT.casefold()
                    or stale_key.casefold() == target_root_folded
                ):
                    report.failures.append(f"cleanup skipped unsafe key {stale_key}")
                    continue
                try:
                    removed = registry.delete_tree(stale_key)
                except (registry.RegistryUnavailableError, OSError) as exc:
                    report.failures.append(f"cleanup HKCU\\{stale_key}: {exc}")
                    continue
                if removed:
                    report.cleaned_keys += 1
                    log(f"cleaned registry HKCU\\{stale_key}")
            for key_path, value_name in plan.cleanup.registry_values:
                if not _is_within(key_path, plan.product.registry_key):
                    report.failures.append(f"cleanup skipped unsafe value {key_path}\\{value_name}")
                    continue
                try:
                    removed_val = registry.delete_value(key_path, value_name)
                except (registry.RegistryUnavailableError, OSError) as exc:
                    report.failures.append(f"cleanup HKCU\\{key_path}\\{value_name}: {exc}")
                    continue
                if removed_val:
                    report.cleaned_values += 1
                    log(f"cleaned registry value HKCU\\{key_path}\\{value_name}")

    if (
        install_fonts
        and registry_enabled
        and plan.fonts_dir is not None
        and plan.fonts_dir.is_dir()
    ):
        font_report = install_repository_fonts(plan.fonts_dir, on_log=log)
        report.font_report = font_report
        for err in font_report.errors:
            report.failures.append(f"font: {err}")

    remapper = Remapper(plan.rules)
    for directory in (plan.product.local_dir, plan.product.programdata_dir):
        if directory is None:
            continue
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            report.failures.append(f"{directory}: {exc}")
    if plan.product.programdata_dir is not None and _has_programdata_markers(
        plan.product.programdata_dir
    ):
        _ensure_runtime_programdata_subdirs(plan, remapper, report)
    try:
        plan.data_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise SmartCadError(f"Cannot create {plan.data_dir}: {exc}") from exc

    lfs_set = set(plan.lfs_pointers)
    for source, target in plan.files:
        if source in lfs_set or is_git_lfs_pointer(source):
            report.failures.append(
                f"{target}: skipped Git LFS pointer (run 'git lfs install && git lfs pull')"
            )
            continue
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                _make_writable(target)
            shutil.copy2(source, target)
            _make_writable(target)
        except OSError as exc:
            report.failures.append(f"{target}: {exc}")
            continue
        report.files += 1
        if _rewrite_text_file(target, remapper):
            report.text_files += 1
        log(f"wrote {target}")

    if registry_enabled:
        ui_font_fallback = resolve_ui_font_fallback()
        if ui_font_fallback:
            log(f"Malgun Gothic not installed; using '{ui_font_fallback}' for SmartCAD UI fonts")
        source_root = plan.source_registry_key
        target_root = plan.product.registry_key
        for path, entries in registry.iter_tree(plan.registry_tree):
            target_path = remap_registry_path(path, source_root, target_root)
            if not _is_within(target_path, target_root):
                report.failures.append(f"skipped {path} (outside {target_root})")
                continue
            for name, entry in entries.items():
                try:
                    data = remap_registry_data(
                        entry,
                        remapper,
                        value_name=name,
                        ui_font_fallback=ui_font_fallback,
                    )
                    registry.write_typed_value(
                        target_path,
                        name,
                        str(entry.get("type", "REG_SZ")),
                        data,
                    )
                except (OSError, TypeError, ValueError, KeyError) as exc:
                    report.failures.append(f"{target_path}\\{name}: {exc}")
                    continue
                report.values += 1
                if data != entry.get("data"):
                    report.remapped_values += 1
        log(f"wrote {report.values:,} registry value(s)")
    return report


def _ensure_runtime_programdata_subdirs(
    plan: RestorePlan, remapper: Remapper, report: RestoreReport
) -> None:
    """Create empty on-demand runtime folders (e.g. AutoSaveDrawing) referenced by the plan."""
    pd_dir = plan.product.programdata_dir
    if pd_dir is None:
        return
    targets = {_normalise_path(pd_dir / sub): pd_dir / sub for sub in _RUNTIME_PROGRAMDATA_SUBDIRS}
    needed: set[str] = set()
    for _path, entries in registry.iter_tree(plan.registry_tree):
        for name, entry in entries.items():
            kind = str(entry.get("type") or "REG_SZ").upper()
            if kind not in registry.TEXT_TYPES:
                continue
            remapped = str(remap_registry_data(entry, remapper, value_name=name) or "")
            for raw_part in remapped.split(";"):
                candidate = raw_part.strip()
                if not candidate or not _DRIVE_PATH_RE.match(candidate):
                    continue
                norm = _normalise_path(candidate)
                if norm in targets:
                    needed.add(norm)
    for norm in sorted(needed):
        folder = targets[norm]
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            report.failures.append(f"{folder}: {exc}")


def verify_paths(plan: RestorePlan) -> list[PathIssue]:
    """Check that remapped path settings in ``plan`` point to existing locations."""
    remapper = Remapper(plan.rules)
    source_root = plan.source_registry_key
    target_root = plan.product.registry_key
    issues: list[PathIssue] = []
    seen: set[tuple[str, str]] = set()
    for path, entries in registry.iter_tree(plan.registry_tree):
        target_key = remap_registry_path(path, source_root, target_root)
        if not _is_within(target_key, target_root):
            continue
        for name, entry in entries.items():
            kind = str(entry.get("type") or "REG_SZ").upper()
            if kind not in registry.TEXT_TYPES:
                continue
            folded = name.casefold()
            if "path" not in folded and not any(
                folded.endswith(suffix) for suffix in _PATH_VALUE_SUFFIXES
            ):
                continue
            remapped = str(remap_registry_data(entry, remapper, value_name=name) or "")
            for raw_part in remapped.split(";"):
                candidate = raw_part.strip()
                if not candidate or not _DRIVE_PATH_RE.match(candidate):
                    continue
                dedupe = (name.casefold(), candidate.casefold())
                if dedupe in seen:
                    continue
                seen.add(dedupe)
                try:
                    exists = Path(candidate).exists()
                except OSError:
                    exists = False
                if not exists:
                    issues.append(PathIssue(key=target_key, name=name, path=candidate))
    return issues


def remap_registry_path(path: str, source_root: str, target_root: str) -> str:
    """Move a key below the backed-up product key to this PC's product key."""
    value = str(path)
    source = str(source_root).rstrip("\\")
    target = str(target_root).rstrip("\\")
    if value.casefold() == source.casefold():
        return target
    prefix = source + "\\"
    if value.casefold().startswith(prefix.casefold()):
        return target + value[len(source) :]
    return value


def _is_within(path: str, root: str) -> bool:
    value = str(path).casefold()
    key = str(root).rstrip("\\").casefold()
    return value == key or value.startswith(key + "\\")


# ---------------------------------------------------------------------------
# Manifest helpers
# ---------------------------------------------------------------------------
def _repo_root_for(path: Path) -> Path:
    resolved = Path(path).resolve()
    for candidate in (resolved, *resolved.parents):
        if (
            candidate.name.casefold() == "backups"
            and candidate.parent.name.casefold() == "smartcad"
        ):
            return candidate.parent.parent
    return Path.cwd()


def _target_environment(product: Product, repo_root: Path) -> dict:
    env = system_environment(repo_root).to_dict()
    env.update(
        {
            "install_dir": str(product.install_dir) if product.install_dir else "",
            "roaming_dir": str(product.data_dir),
            "local_dir": str(product.local_dir) if product.local_dir else "",
            "programdata_dir": str(product.programdata_dir) if product.programdata_dir else "",
            "registry_key": product.registry_key,
            "install_registry_key": product.install_registry_key,
        }
    )
    return env


def _source_paths(manifest: dict) -> dict:
    data = manifest.get("environment")
    if isinstance(data, dict) and data:
        source = {str(key): value for key, value in data.items()}
    else:
        source = {}
        data_dir = manifest.get("data_dir")
        if data_dir:
            source["roaming_dir"] = str(data_dir)
            home = _home_from_appdata(Path(str(data_dir)))
            if home is not None:
                source["user_home"] = str(home)
                source["appdata"] = str(home / "AppData" / "Roaming")
                source["localappdata"] = str(home / "AppData" / "Local")
        if manifest.get("registry_key"):
            source["registry_key"] = str(manifest["registry_key"])
        if manifest.get("product"):
            source["product"] = str(manifest["product"])
    if not source.get("roaming_dir") and manifest.get("data_dir"):
        source["roaming_dir"] = str(manifest["data_dir"])
    if not source.get("install_dir"):
        install = manifest.get("install")
        if isinstance(install, dict):
            values = install.get("values")
            source["install_dir"] = str(
                install.get("folder")
                or (values.get("InstallDir") if isinstance(values, dict) else "")
                or ""
            )
    return source


def _home_from_appdata(data_dir: Path) -> Path | None:
    for parent in data_dir.parents:
        if parent.name.casefold() == "appdata":
            return parent.parent
    return None


def _source_products(manifest: dict) -> list[dict]:
    items = manifest.get("products")
    if isinstance(items, list):
        return [item for item in items if isinstance(item, dict)]
    product = manifest.get("product")
    if not product:
        return []
    return [
        {
            "name": str(product),
            "roaming_dir": manifest.get("data_dir"),
            "local_dir": manifest.get("local_dir"),
            "programdata_dir": manifest.get("programdata_dir"),
            "install_dir": manifest.get("install_dir"),
        }
    ]


def _product_record(product: Product) -> dict:
    return {
        "name": product.name,
        "version": product.version,
        "edition": product.edition,
        "roaming_dir": str(product.data_dir),
        "local_dir": str(product.local_dir) if product.local_dir else "",
        "programdata_dir": str(product.programdata_dir) if product.programdata_dir else "",
        "install_dir": str(product.install_dir) if product.install_dir else "",
    }


def _install_record(product: Product) -> dict:
    values: dict[str, str] = {}
    folder = str(product.install_dir) if product.install_dir else ""
    hive = registry.HKEY_LOCAL_MACHINE
    if hive is not None:
        values, install = _read_install_registry(product.install_registry_key, hive)
        if install and not folder:
            folder = install
    return {
        "registry_key": product.install_registry_key,
        "values": values,
        "folder": folder,
    }


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------
def _dump_registry(key: str) -> dict:
    try:
        return registry.dump_tree(key)
    except (registry.RegistryUnavailableError, OSError):
        return {"path": key, "values": {}, "keys": {}}


def _count_tree(tree: dict) -> tuple[int, int]:
    values = 0
    keys = 0
    for _path, entries in registry.iter_tree(tree):
        keys += 1
        values += len(entries)
    return values, keys


def _copy_tree(source: Path, destination: Path, *, on_log=None) -> tuple[int, int]:
    log = on_log or (lambda _line: None)
    files = 0
    total = 0
    for path in source.rglob("*"):
        relative = path.relative_to(source)
        if relative.parts and relative.parts[0].casefold() in EXCLUDED_DIRS:
            continue
        target = destination / relative
        try:
            if path.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if not path.is_file():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
            size = path.stat().st_size
        except OSError as exc:
            raise SmartCadError(f"Cannot copy {path}: {exc}") from exc
        files += 1
        total += size
        log(str(relative))
    return files, total


def _rewrite_text_file(path: Path, remapper: Remapper) -> bool:
    """Rewrite source paths inside a text settings file (best effort)."""
    if not remapper.active or path.suffix.lower() not in TEXT_SUFFIXES:
        return False
    try:
        if path.stat().st_size > 8 * 1024 * 1024:
            return False
        raw = path.read_bytes()
    except OSError:
        return False
    text, encoding = _decode_text(raw)
    if text is None:
        return False
    updated = remapper.remap(text)
    if updated == text:
        return False
    try:
        _make_writable(path)
        path.write_text(updated, encoding=encoding, newline="")
    except OSError:
        return False
    return True


def _decode_text(raw: bytes) -> tuple[str | None, str]:
    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            return raw.decode("utf-8-sig"), "utf-8-sig"
        except UnicodeDecodeError:
            return None, ""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16"), "utf-16"
        except UnicodeDecodeError:
            return None, ""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        if b"\x00" in raw:
            return None, ""
        try:
            return raw.decode("cp949"), "cp949"
        except UnicodeDecodeError:
            return None, ""
    if "\x00" in text:
        return None, ""
    return text, "utf-8"


def _free_folder(root: Path, name: str) -> Path:
    candidate = root / name
    index = 2
    while candidate.exists():
        candidate = root / f"{name}-{index}"
        index += 1
    return candidate


def _stat_int(stats: dict, key: str) -> int:
    try:
        return int(stats.get(key) or 0)
    except (TypeError, ValueError):
        return 0


def _read_manifest(folder: Path) -> dict | None:
    path = folder / MANIFEST_NAME
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or "product" not in data:
        return None
    return data


def _read_registry_tree(folder: Path) -> dict | None:
    path = folder / REGISTRY_NAME
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or "keys" not in data:
        return None
    return data


def _write_json(path: Path, data: dict) -> None:
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
