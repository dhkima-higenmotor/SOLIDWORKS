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
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from Solidworks import registry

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

    def to_dict(self) -> dict:
        return {
            "hostname": self.hostname,
            "user": self.user,
            "user_home": str(self.user_home),
            "appdata": str(self.appdata),
            "localappdata": str(self.localappdata),
            "programdata": str(self.programdata),
            "repo_root": str(self.repo_root),
        }


def system_environment(repo_root: Path | str | None = None) -> Environment:
    home = Path.home()
    appdata = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    localappdata = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
    programdata = Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData")
    return Environment(
        hostname=socket.gethostname(),
        user=os.environ.get("USERNAME") or os.environ.get("USER") or "",
        user_home=home,
        appdata=appdata,
        localappdata=localappdata,
        programdata=programdata,
        repo_root=Path(repo_root or Path.cwd()).resolve(),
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
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    return programdata_root() / "SOFTLOID" / user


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
            except (registry.RegistryUnavailableError, OSError):
                break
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


def _programdata_product_dir(version: int | None, edition: str) -> Path:
    return _programdata_product_root() / compact_product_name(version, edition)


def _find_install_folder(name: str) -> Path | None:
    candidate = _default_install_folder(name)
    return candidate if candidate.is_dir() else None


def detect_products() -> list[Product]:
    """Every SmartCAD profile found in ``%APPDATA%`` or the registry, oldest first."""
    installations = detect_installations()
    by_name = {item.name.casefold(): item for item in installations}
    names: dict[str, Path] = {}
    base = roaming_root()
    if base.is_dir():
        for entry in sorted(base.iterdir(), key=lambda item: item.name.casefold()):
            if entry.is_dir() and entry.name.casefold().startswith("smartcad"):
                names[entry.name] = entry
    try:
        registry_names = registry.read_subkeys(REGISTRY_ROOT)
    except (registry.RegistryUnavailableError, OSError):
        registry_names = []
    for name in registry_names:
        if name.casefold().startswith("smartcad") and name not in names:
            names[name] = base / name
    for installation in installations:
        names.setdefault(installation.name, base / installation.name)

    products: list[Product] = []
    for name, data_dir in names.items():
        version, edition = parse_product_name(name)
        installation = by_name.get(name.casefold())
        install_dir = (
            installation.folder if installation is not None else _find_install_folder(name)
        )
        products.append(
            Product(
                name=name,
                version=version,
                edition=edition,
                data_dir=data_dir,
                registry_key=registry.join_path(REGISTRY_ROOT, name),
                local_dir=_local_product_dir(version, edition),
                programdata_dir=_programdata_product_dir(version, edition),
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
            text=True,
            timeout=15,
            creationflags=_CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return EXE_NAME.lower() in (completed.stdout or "").lower()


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
            self._pattern = re.compile(rf"(?i)(?:{alternatives})(?![A-Za-z0-9_.-])")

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


def remap_registry_data(entry: dict, remapper: Remapper) -> object:
    """Rewrite a dumped registry value while keeping its type."""
    kind = str(entry.get("type") or "REG_SZ").upper()
    data = entry.get("data")
    if kind in registry.TEXT_TYPES:
        return remapper.remap(str(data or ""))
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

    source_programdata = source.get("programdata")
    target_programdata = target.get("programdata")
    source_user = source.get("user")
    target_user = target.get("user")
    if source_programdata and target_programdata and source_user and target_user:
        add(
            Path(str(source_programdata)) / "SOFTLOID" / str(source_user),
            Path(str(target_programdata)) / "SOFTLOID" / str(target_user),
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
        source_home = source.get("user_home")
        target_home = target.get("user_home")
        if source_home and target_home and product.get("version"):
            add(
                Path(str(source_home))
                / "Documents"
                / compact_product_name(
                    _to_int(product.get("version")), str(product.get("edition") or "")
                ),
                Path(str(target_home))
                / "Documents"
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


def promote_standard(backup: Backup, repo_root: Path | str) -> Backup:
    """Copy ``backup`` to ``SmartCAD/backups/standard`` (the team standard)."""
    if backup.is_team_standard:
        raise SmartCadError("This backup is already the team standard.")
    root = backup_root(repo_root)
    root.mkdir(parents=True, exist_ok=True)
    target = root / STANDARD_DIR
    temporary = root / f".{STANDARD_DIR}.tmp"
    previous = root / f".{STANDARD_DIR}.old"
    for stale in (temporary, previous):
        if stale.exists():
            shutil.rmtree(stale)
    try:
        shutil.copytree(backup.path, temporary)
    except Exception:
        shutil.rmtree(temporary, ignore_errors=True)
        raise
    moved_previous = False
    try:
        if target.exists():
            os.replace(target, previous)
            moved_previous = True
        os.replace(temporary, target)
    except OSError:
        if moved_previous and not target.exists():
            os.replace(previous, target)
        raise
    finally:
        shutil.rmtree(temporary, ignore_errors=True)
        shutil.rmtree(previous, ignore_errors=True)
    return Backup.load(target)


def delete(backup: Backup) -> None:
    if backup.is_team_standard:
        raise SmartCadError("The team standard cannot be deleted; replace it instead.")
    shutil.rmtree(backup.path)


def safety_backup(repo_root: Path | str, *, on_log=None) -> Backup | None:
    """Best-effort backup of the current settings before a restore."""
    try:
        return create(
            backup_root(repo_root),
            label="Before restore",
            repo_root=repo_root,
            on_log=on_log,
        )
    except (SmartCadError, OSError):
        return None


# ---------------------------------------------------------------------------
# Restore
# ---------------------------------------------------------------------------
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

    @property
    def data_dir(self) -> Path:
        return self.product.data_dir

    @property
    def empty(self) -> bool:
        return not self.files and self.value_count == 0

    def summary(self) -> str:
        return (
            f"{len(self.files)} file(s), {self.value_count:,} registry value(s), "
            f"{len(self.rules)} path adjustment(s) -> {self.product.name}"
        )


@dataclass(slots=True)
class RestoreReport:
    files: int = 0
    values: int = 0
    text_files: int = 0
    remapped_values: int = 0
    failures: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failures

    def summary(self) -> str:
        text = f"{self.files} file(s) and {self.values:,} registry value(s) restored"
        if self.text_files:
            text += f", {self.text_files} text file(s) adjusted"
        if self.remapped_values:
            text += f", {self.remapped_values} registry value(s) adjusted"
        if self.failures:
            text += f", {len(self.failures)} failure(s)"
        return text


def plan_restore(
    backup: Backup,
    product: Product | None = None,
    *,
    repo_root: Path | str | None = None,
    require_installed: bool = True,
) -> RestorePlan:
    """Map a backup onto this PC, adjusting installation and user paths."""
    if require_installed and not is_installed():
        raise SmartCadNotInstalledError(
            "SmartCAD is not installed on this PC. Install SmartCAD before restoring."
        )

    target_product = product
    if target_product is None:
        target_product = _select_target_product(detect_products(), backup)
    if target_product is None:
        raise SmartCadNotInstalledError(
            "SmartCAD is not installed on this PC. Install SmartCAD before restoring."
        )
    if require_installed and not target_product.installed:
        installed = current_product()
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

    tree = _read_registry_tree(backup.path) or {
        "path": str(backup.manifest.get("registry_key") or target_product.registry_key),
        "values": {},
        "keys": {},
    }
    source_key = str(
        backup.manifest.get("registry_key") or tree.get("path") or target_product.registry_key
    )
    files_dir = backup.path / FILES_DIR
    files: list[tuple[Path, Path]] = []
    if files_dir.is_dir():
        for source in sorted(files_dir.rglob("*"), key=lambda item: str(item).casefold()):
            if not source.is_file():
                continue
            relative = source.relative_to(files_dir)
            files.append((source, target_product.data_dir / relative))
    values, keys = _count_tree(tree)
    return RestorePlan(
        backup=backup,
        product=target_product,
        source_registry_key=source_key,
        registry_tree=tree,
        files=files,
        rules=rules,
        value_count=values,
        key_count=keys,
    )


def execute(
    plan: RestorePlan,
    *,
    on_log=None,
    registry_enabled: bool = True,
    check_running: bool = True,
    require_installed: bool = True,
) -> RestoreReport:
    """Write the planned files and registry values back to this PC."""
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
    remapper = Remapper(plan.rules)
    for directory in (plan.product.local_dir, plan.product.programdata_dir):
        if directory is None:
            continue
        with contextlib.suppress(OSError):
            directory.mkdir(parents=True, exist_ok=True)
    try:
        plan.data_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise SmartCadError(f"Cannot create {plan.data_dir}: {exc}") from exc

    for source, target in plan.files:
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        except OSError as exc:
            report.failures.append(f"{target}: {exc}")
            continue
        report.files += 1
        if _rewrite_text_file(target, remapper):
            report.text_files += 1
        log(f"wrote {target}")

    if registry_enabled:
        source_root = plan.source_registry_key
        target_root = plan.product.registry_key
        for path, entries in registry.iter_tree(plan.registry_tree):
            target_path = remap_registry_path(path, source_root, target_root)
            if not _is_within(target_path, target_root):
                report.failures.append(f"skipped {path} (outside {target_root})")
                continue
            for name, entry in entries.items():
                try:
                    data = remap_registry_data(entry, remapper)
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
    if resolved.name.casefold() == "backups" and resolved.parent.name.casefold() == "smartcad":
        return resolved.parent.parent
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
