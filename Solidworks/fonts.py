"""Install the repository fonts for the current Windows user.

SOLIDWORKS and the other CAD tools only list fonts installed in Windows, so a
font that is merely copied somewhere is not visible.  Windows installs a font
**for one user** by copying the file into::

    %LOCALAPPDATA%\\Microsoft\\Windows\\Fonts

and registering it below::

    HKEY_CURRENT_USER\\Software\\Microsoft\\Windows NT\\CurrentVersion\\Fonts

Both steps are done here, so no administrator rights are needed.  Fonts that
already exist in the folder (under any name) are not copied again, and a font
whose family is already installed is never registered twice.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path

FONT_EXTENSIONS: frozenset[str] = frozenset({".ttf", ".otf", ".ttc", ".otc"})
FONT_REGISTRY_KEY = r"Software\Microsoft\Windows NT\CurrentVersion\Fonts"
WINDOWS_FONTS_KEY = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"

#: Name-table ids: 1/2 = family/subfamily, 16/17 = typographic family/subfamily.
_FAMILY_IDS = (16, 1)
_STYLE_IDS = (17, 2)
_REGULAR_STYLES = frozenset({"regular", "normal", "roman"})

_KIND_BY_SUFFIX = {".otf": "OpenType", ".otc": "OpenType"}
_SFNT_TAGS = (b"\x00\x01\x00\x00", b"OTTO", b"true", b"typ1")
_PARENTHETICAL_RE = re.compile(r"\s*\((?:TrueType|OpenType)\)\s*$", re.IGNORECASE)


class FontError(RuntimeError):
    """Raised when fonts cannot be scanned or installed."""


# ---------------------------------------------------------------------------
# Paths and font metadata
# ---------------------------------------------------------------------------
def user_font_dir() -> Path:
    """Per-user font folder (``%UserProfile%\\AppData\\Local\\Microsoft\\Windows\\Fonts``)."""
    base = os.environ.get("LOCALAPPDATA")
    local = Path(base) if base else Path.home() / "AppData" / "Local"
    return local / "Microsoft" / "Windows" / "Fonts"


def font_kind(path: Path) -> str:
    return _KIND_BY_SUFFIX.get(Path(path).suffix.lower(), "TrueType")


def display_name(family: str, style: str) -> str:
    """Font name as Windows writes it into the Fonts key."""
    family = " ".join(str(family).split())
    style = " ".join(str(style).split())
    if not style or style.casefold() in _REGULAR_STYLES:
        return family
    if style.casefold() in family.casefold():
        return family
    return f"{family} {style}"


def registry_value_name(family: str, style: str, kind: str) -> str:
    return f"{display_name(family, style)} ({kind})"


def normalise_registry_name(name: str) -> str:
    """``'Noto Sans KR Thin (TrueType)'`` -> ``'noto sans kr thin'``."""
    return _PARENTHETICAL_RE.sub("", str(name)).strip().casefold()


@dataclass(frozen=True, slots=True)
class FontFile:
    """One font file in the repository."""

    path: Path
    name: str
    size: int
    sha256: str
    family: str
    style: str
    kind: str

    @property
    def display(self) -> str:
        return display_name(self.family, self.style)

    @property
    def registry_name(self) -> str:
        return registry_value_name(self.family, self.style, self.kind)


@dataclass(frozen=True, slots=True)
class FontStatus:
    """What the plan will do with one font."""

    font: FontFile
    target: Path
    copy: bool
    registry_action: str  # register | registered | elsewhere | off

    @property
    def registry_label(self) -> str:
        return {
            "register": "To register",
            "registered": "Registered",
            "elsewhere": "Already installed",
            "off": "Not registered",
        }.get(self.registry_action, self.registry_action)


@dataclass(slots=True)
class FontPlan:
    """Preview of an Add Fonts run."""

    source: Path
    destination: Path
    statuses: list[FontStatus] = field(default_factory=list)

    @property
    def to_copy(self) -> list[FontStatus]:
        return [status for status in self.statuses if status.copy]

    @property
    def present(self) -> list[FontStatus]:
        return [status for status in self.statuses if not status.copy]

    @property
    def to_register(self) -> list[FontStatus]:
        return [status for status in self.statuses if status.registry_action == "register"]

    @property
    def elsewhere(self) -> list[FontStatus]:
        return [status for status in self.statuses if status.registry_action == "elsewhere"]

    @property
    def copy_bytes(self) -> int:
        return sum(status.font.size for status in self.to_copy)

    def summary(self) -> str:
        text = (
            f"{len(self.statuses)} font(s): {len(self.to_copy)} to add, "
            f"{len(self.present)} already installed"
        )
        if self.to_register:
            text += f", {len(self.to_register)} to register"
        if self.elsewhere:
            text += f", {len(self.elsewhere)} already provided by Windows"
        return text


# ---------------------------------------------------------------------------
# Scanning
# ---------------------------------------------------------------------------
def scan_fonts(source: Path | str) -> list[FontFile]:
    """Return every supported font below ``source`` (sorted by file name)."""
    root = Path(source)
    if not root.is_dir():
        raise FontError(f"Font folder not found: {root}")

    files = [
        path
        for path in root.rglob("*")
        if path.is_file() and path.suffix.lower() in FONT_EXTENSIONS
    ]
    fonts: list[FontFile] = []
    for path in sorted(files, key=lambda item: item.name.casefold()):
        try:
            size = path.stat().st_size
        except OSError as exc:
            raise FontError(f"Cannot read {path}: {exc}") from exc
        family, style = read_font_names(path)
        fonts.append(
            FontFile(
                path=path,
                name=path.name,
                size=size,
                sha256=file_digest(path),
                family=family or path.stem,
                style=style,
                kind=font_kind(path),
            )
        )
    return fonts


def file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_font_names(path: Path | str) -> tuple[str, str]:
    """Read ``(family, style)`` from the font's ``name`` table.

    Understands TrueType, OpenType and TrueType collections.  Returns
    ``("", "")`` when the file cannot be parsed; callers then fall back to the
    file name.
    """
    family, style, _is_variable = _read_font_metadata(path)
    return family, style


def is_variable_font(path: Path | str) -> bool:
    """True when ``path`` is an OpenType/TrueType variable font (contains an ``fvar`` table)."""
    _family, _style, is_var = _read_font_metadata(path)
    return is_var


def _read_font_metadata(path: Path | str) -> tuple[str, str, bool]:
    """Read ``(family, style, has_fvar)`` from the font's table directory and ``name`` table."""
    path = Path(path)
    try:
        with path.open("rb") as handle:
            header = handle.read(12)
            if len(header) < 12:
                return "", "", False
            if header[:4] == b"ttcf":
                if struct.unpack(">I", header[8:12])[0] < 1:
                    return "", "", False
                first = struct.unpack(">I", handle.read(4))[0]
                handle.seek(first)
                header = handle.read(12)
                if len(header) < 12:
                    return "", "", False
            if header[:4] not in _SFNT_TAGS:
                return "", "", False
            table_count = struct.unpack(">H", header[4:6])[0]
            name_record = None
            has_fvar = False
            for _ in range(table_count):
                record = handle.read(16)
                if len(record) < 16:
                    return "", "", False
                tag = record[:4]
                if tag == b"name":
                    name_record = record
                elif tag == b"fvar":
                    has_fvar = True
            if name_record is None:
                return "", "", has_fvar
            offset, length = struct.unpack(">II", name_record[8:16])
            handle.seek(offset)
            table = handle.read(length)
    except OSError:
        return "", "", False
    family, style = _names_from_table(table)
    return family, style, has_fvar


def _names_from_table(table: bytes) -> tuple[str, str]:
    if len(table) < 6:
        return "", ""
    _version, count, string_offset = struct.unpack(">HHH", table[:6])
    if count == 0 or string_offset > len(table):
        return "", ""
    records: dict[int, list[tuple[int, int, str]]] = {}
    for index in range(count):
        start = 6 + index * 12
        if start + 12 > len(table):
            break
        platform, encoding, language, name_id, length, offset = struct.unpack(
            ">HHHHHH", table[start : start + 12]
        )
        if name_id not in (*_FAMILY_IDS, *_STYLE_IDS):
            continue
        raw = table[string_offset + offset : string_offset + offset + length]
        text = _decode_name(platform, encoding, raw)
        if text:
            records.setdefault(name_id, []).append((platform, language, text))

    family = _pick_name(records, _FAMILY_IDS)
    style = _pick_name(records, _STYLE_IDS)
    return family, style


def _decode_name(platform: int, encoding: int, raw: bytes) -> str:
    if not raw:
        return ""
    if platform in (0, 3):  # Unicode / Windows: UTF-16 big endian
        return raw.decode("utf-16-be", errors="replace").replace("\x00", "").strip()
    if platform == 1:  # Macintosh Roman
        return raw.decode("mac_roman", errors="replace").replace("\x00", "").strip()
    return raw.decode("latin-1", errors="replace").replace("\x00", "").strip()


def _pick_name(records: dict[int, list[tuple[int, int, str]]], ids: tuple[int, ...]) -> str:
    for name_id in ids:
        candidates = records.get(name_id)
        if not candidates:
            continue
        for _platform, _language, text in sorted(candidates, key=_name_priority):
            cleaned = " ".join(text.split())
            if cleaned:
                return cleaned
    return ""


def _name_priority(record: tuple[int, int, str]) -> int:
    platform, language, _text = record
    if platform == 3 and language == 0x0409:
        return 0
    if platform == 3:
        return 1
    if platform == 0:
        return 2
    if platform == 1 and language == 0:
        return 3
    return 4


# ---------------------------------------------------------------------------
# Windows font registry
# ---------------------------------------------------------------------------
def read_registered_fonts() -> dict[str, str]:
    """Values of ``HKCU\\...\\Fonts`` (``{display name: file path}``)."""
    if sys.platform != "win32":
        return {}
    try:
        import winreg
    except ImportError:  # pragma: no cover - Windows only
        return {}
    values: dict[str, str] = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, FONT_REGISTRY_KEY) as key:
            index = 0
            while True:
                try:
                    name, value, _kind = winreg.EnumValue(key, index)
                except OSError:
                    break
                index += 1
                if isinstance(value, str):
                    values[name] = value
    except OSError:
        pass
    return values


def read_system_fonts() -> dict[str, str]:
    """Values of ``HKLM\\...\\Fonts`` (``{display name: file path}``)."""
    if sys.platform != "win32":
        return {}
    try:
        import winreg
    except ImportError:  # pragma: no cover - Windows only
        return {}
    values: dict[str, str] = {}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, WINDOWS_FONTS_KEY) as key:
            index = 0
            while True:
                try:
                    name, value, _kind = winreg.EnumValue(key, index)
                except OSError:
                    break
                index += 1
                if isinstance(value, str) and value.strip():
                    values[name] = value
    except OSError:
        pass
    return values


def read_system_font_names() -> set[str]:
    """Value names registered for all users (``HKLM\\...\\Fonts``)."""
    if sys.platform != "win32":
        return set()
    try:
        import winreg
    except ImportError:  # pragma: no cover - Windows only
        return set()
    names: set[str] = set()
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, WINDOWS_FONTS_KEY) as key:
            index = 0
            while True:
                try:
                    name, value, _kind = winreg.EnumValue(key, index)
                except OSError:
                    break
                index += 1
                if isinstance(value, str) and value.strip():
                    names.add(name)
    except OSError:
        pass
    return names


def _installed_variable_families(
    installed_fonts: dict[str, str],
    candidate_bases: set[str],
) -> set[str]:
    """Return normalised family names covered by already-installed variable fonts.

    Installing static font weights (especially OpenType CFF ``.otf``) alongside an
    already-installed variable TrueType font of the same family (e.g. ``NotoSansKR-VF.ttf``)
    causes GDI/DirectWrite glyph-ID collisions on Windows.
    """
    if not installed_fonts or not candidate_bases:
        return set()
    first_tokens = {name.split()[0] for name in candidate_bases if name.split()}
    families: set[str] = set()
    for reg_name, raw_value in installed_fonts.items():
        if not raw_value or not str(raw_value).strip():
            continue
        base = normalise_registry_name(reg_name)
        tokens = base.split()
        if not tokens or tokens[0] not in first_tokens:
            continue
        path = _registered_path(raw_value)
        if not path.is_file():
            continue
        family, _style, is_var = _read_font_metadata(path)
        if is_var:
            if family:
                families.add(" ".join(family.split()).casefold())
            families.add(base)
    return families


def _covered_by_variable_family(value_name: str, variable_families: set[str]) -> bool:
    """True when ``value_name`` belongs to a family already supplied by a variable font."""
    if not variable_families:
        return False
    base = normalise_registry_name(value_name)
    return any(base == fam or base.startswith(fam + " ") for fam in variable_families)


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------
def build_plan(
    source: Path | str,
    destination: Path | str | None = None,
    *,
    register: bool = True,
    user_fonts: dict[str, str] | None = None,
    system_font_names: set[str] | None = None,
    system_fonts: dict[str, str] | None = None,
) -> FontPlan:
    """Compare the repository fonts with the user font folder.

    ``user_fonts`` / ``system_font_names`` / ``system_fonts`` are injectable for tests.
    """
    source_path = Path(source)
    destination_path = Path(destination) if destination is not None else user_font_dir()
    fonts = scan_fonts(source_path)
    if register:
        registered = read_registered_fonts() if user_fonts is None else dict(user_fonts)
        if system_fonts is not None:
            sys_fonts = dict(system_fonts)
            system_names = set(sys_fonts)
        elif system_font_names is not None:
            sys_fonts = {}
            system_names = set(system_font_names)
        else:
            sys_fonts = read_system_fonts()
            system_names = set(sys_fonts)
    else:
        registered, sys_fonts, system_names = {}, {}, set()

    existing = _content_index(destination_path, {font.size for font in fonts})
    user_bases = {normalise_registry_name(name) for name in registered}
    system_bases = {normalise_registry_name(name) for name in system_names}
    candidate_bases = {normalise_registry_name(font.registry_name) for font in fonts}
    variable_families = (
        _installed_variable_families({**sys_fonts, **registered}, candidate_bases)
        if register
        else set()
    )
    target_names: dict[str, str] = {}
    for name, value in registered.items():
        target_names.setdefault(_normalise_path(_registered_path(value)), name)

    plan = FontPlan(source=source_path, destination=destination_path)
    used_targets: set[str] = set()
    for font in fonts:
        existing_file = existing.get(font.sha256)
        target = (
            existing_file
            if existing_file is not None
            else _free_target(destination_path, font.name, used_targets)
        )
        copy = existing_file is None

        action = "off"
        if register:
            value_name = font.registry_name
            already_named = target_names.get(_normalise_path(target))
            if _covered_by_variable_family(value_name, variable_families):
                # Do not install static weights alongside an already-installed variable font.
                action = "elsewhere"
                copy = False
            elif already_named is not None:
                action = "registered"
            elif value_name in registered:
                current = _registered_path(registered[value_name])
                if _same_path(current, target):
                    action = "registered"
                elif current.exists():
                    action = "elsewhere"
                    copy = False
                else:
                    action = "register"  # repair an entry pointing at a missing file
            elif _name_installed(value_name, user_bases | system_bases):
                action = "elsewhere"
                copy = False
            else:
                action = "register"

        if copy or existing_file is not None:
            used_targets.add(_normalise_path(target))

        plan.statuses.append(
            FontStatus(font=font, target=target, copy=copy, registry_action=action)
        )
    return plan


def _name_installed(value_name: str, installed: set[str]) -> bool:
    """True when a registered family covers ``value_name``.

    Windows names font collections after every face (``'SimSun & NSimSun'``),
    so an ampersand name also counts for each of its parts.
    """
    base = normalise_registry_name(value_name)
    if base in installed:
        return True
    for name in installed:
        if "&" in name and base in {part.strip() for part in name.split("&")}:
            return True
    return False


def _content_index(destination: Path, sizes: set[int]) -> dict[str, Path]:
    """Map SHA-256 -> existing destination file (only sizes we care about)."""
    index: dict[str, Path] = {}
    if not destination.is_dir():
        return index
    for path in sorted(destination.iterdir(), key=lambda item: item.name.casefold()):
        if not path.is_file() or path.suffix.lower() not in FONT_EXTENSIONS:
            continue
        try:
            if path.stat().st_size not in sizes:
                continue
            digest = file_digest(path)
        except OSError:
            continue
        index.setdefault(digest, path)
    return index


def _free_target(destination: Path, filename: str, used: set[str]) -> Path:
    candidate = destination / filename
    if not candidate.exists() and _normalise_path(candidate) not in used:
        return candidate
    stem = Path(filename).stem
    suffix = Path(filename).suffix
    for index in range(1, 1000):
        candidate = destination / f"{stem}_{index}{suffix}"
        if not candidate.exists() and _normalise_path(candidate) not in used:
            return candidate
    raise FontError(f"No free file name for {filename} in {destination}")


# ---------------------------------------------------------------------------
# Install
# ---------------------------------------------------------------------------
@dataclass(slots=True)
class FontReport:
    copied: list[FontStatus] = field(default_factory=list)
    skipped: list[FontStatus] = field(default_factory=list)
    registered: list[FontStatus] = field(default_factory=list)
    already: list[FontStatus] = field(default_factory=list)
    elsewhere: list[FontStatus] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def summary(self) -> str:
        text = f"{len(self.copied)} font file(s) copied, {len(self.registered)} registered"
        if self.skipped:
            text += f", {len(self.skipped)} already present"
        if self.elsewhere:
            text += f", {len(self.elsewhere)} already installed by Windows"
        if self.errors:
            text += f", {len(self.errors)} error(s)"
        return text


def execute(plan: FontPlan, *, on_log=None) -> FontReport:
    """Copy and register the fonts of ``plan`` (per-user, no admin rights)."""
    log = on_log or (lambda _line: None)
    report = FontReport()
    try:
        plan.destination.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        report.errors.append(f"Cannot create {plan.destination}: {exc}")
        return report

    added: list[Path] = []
    for status in plan.statuses:
        if status.copy:
            try:
                shutil.copy2(status.font.path, status.target)
            except OSError as exc:
                report.errors.append(f"{status.font.name}: {exc}")
                continue
            report.copied.append(status)
            if status.registry_action == "off":
                added.append(status.target)
            log(f"copied {status.font.name} -> {status.target}")

        if status.registry_action == "register":
            try:
                write_registry(status.font.registry_name, status.target)
            except (OSError, FontError) as exc:
                report.errors.append(f"{status.font.registry_name}: {exc}")
                continue
            report.registered.append(status)
            added.append(status.target)
            log(f"registered {status.font.registry_name}")
        elif status.registry_action == "registered":
            report.already.append(status)
        elif status.registry_action == "elsewhere":
            report.elsewhere.append(status)

        if not status.copy:
            report.skipped.append(status)

    if added:
        notify_font_change(list(dict.fromkeys(added)))
    return report


def write_registry(value_name: str, path: Path) -> None:
    """Register one font file for the current user."""
    if sys.platform != "win32":
        raise FontError("Fonts can only be registered on Windows.")
    import winreg

    with winreg.CreateKeyEx(
        winreg.HKEY_CURRENT_USER, FONT_REGISTRY_KEY, 0, winreg.KEY_SET_VALUE
    ) as key:
        winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, str(path))


def notify_font_change(paths: list[Path]) -> None:
    """Make the new fonts visible to running applications (best effort)."""
    if sys.platform != "win32" or not paths:
        return
    try:
        import ctypes

        gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        gdi32.AddFontResourceW.argtypes = [ctypes.c_wchar_p]
        gdi32.AddFontResourceW.restype = ctypes.c_int
        user32.SendMessageTimeoutW.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_size_t,
            ctypes.c_ssize_t,
            ctypes.c_uint,
            ctypes.c_uint,
            ctypes.c_void_p,
        ]
        for path in paths:
            gdi32.AddFontResourceW(str(path))
        hwnd_broadcast = 0xFFFF
        wm_fontchange = 0x001D
        smto_abortifhung = 0x0002
        user32.SendMessageTimeoutW(
            hwnd_broadcast, wm_fontchange, 0, 0, smto_abortifhung, 1000, None
        )
    except Exception:  # noqa: BLE001 - font registration already succeeded
        pass


# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------
def _registered_path(value: str) -> Path:
    path = Path(os.path.expandvars(str(value).strip()))
    if not path.is_absolute():
        windows = Path(os.environ.get("WINDIR") or r"C:\Windows") / "Fonts"
        path = windows / path
    return path


def _same_path(left: Path, right: Path) -> bool:
    return _normalise_path(left) == _normalise_path(right)


def _normalise_path(path: Path | str) -> str:
    try:
        value = os.path.abspath(str(path))
    except OSError:  # pragma: no cover - defensive
        value = str(path)
    return os.path.normcase(value)
