"""Windows registry access.

SOLIDWORKS user settings (file locations, default templates, ...) live under::

    HKEY_CURRENT_USER\\Software\\SolidWorks\\SOLIDWORKS <year>\\<subkey>

``dump_tree`` / ``write_typed_value`` keep the value type (REG_SZ, REG_DWORD, ...)
so a backup can be restored faithfully.
"""

from __future__ import annotations

import base64
import re
import sys

if sys.platform == "win32":  # pragma: no cover - platform specific
    import winreg
else:  # pragma: no cover
    winreg = None  # type: ignore[assignment]

SW_ROOT = r"Software\SolidWorks"

HKEY_CURRENT_USER = winreg.HKEY_CURRENT_USER if winreg is not None else None
HKEY_LOCAL_MACHINE = winreg.HKEY_LOCAL_MACHINE if winreg is not None else None

_VERSION_RE = re.compile(r"^SOLIDWORKS\s+(?P<year>\d{4})$")


class RegistryUnavailableError(RuntimeError):
    """Raised when the Windows registry cannot be used."""


def _require_winreg():
    if winreg is None:
        raise RegistryUnavailableError("The Windows registry is only available on Windows.")
    return winreg


def _hive(hive):
    return _require_winreg().HKEY_CURRENT_USER if hive is None else hive


def parse_version_key(name: str) -> int | None:
    """Extract the year from a key name such as ``'SOLIDWORKS 2026'``."""
    match = _VERSION_RE.match(name.strip())
    return int(match["year"]) if match else None


def key_path(version: int, *subkeys: str) -> str:
    """Build the full path of a user-settings key."""
    parts = [SW_ROOT, f"SOLIDWORKS {version}", *(s for s in subkeys if s)]
    return "\\".join(parts)


def to_text(value: object) -> str | None:
    """Normalise a registry value to a display string."""
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        return ";".join(str(item) for item in value)
    if isinstance(value, bytes):
        return value.decode("utf-16-le", errors="replace").rstrip("\x00")
    return str(value)


def list_versions(hive=None) -> list[int]:
    """Installed SOLIDWORKS versions (years), oldest first."""
    wr = _require_winreg()
    try:
        with wr.OpenKey(_hive(hive), SW_ROOT) as key:
            versions: list[int] = []
            index = 0
            while True:
                try:
                    name = wr.EnumKey(key, index)
                except OSError:
                    break
                index += 1
                year = parse_version_key(name)
                if year is not None:
                    versions.append(year)
    except FileNotFoundError:
        return []
    return sorted(set(versions))


def key_exists(path: str, hive=None) -> bool:
    wr = _require_winreg()
    try:
        with wr.OpenKey(_hive(hive), path):
            return True
    except FileNotFoundError:
        return False


def read_value(path: str, name: str, hive=None) -> str | None:
    """Read a value as text. Returns ``None`` when the key or value is missing."""
    wr = _require_winreg()
    try:
        with wr.OpenKey(_hive(hive), path) as key:
            value, _kind = wr.QueryValueEx(key, name)
    except FileNotFoundError:
        return None
    return to_text(value)


def read_values(path: str, hive=None) -> dict[str, str]:
    """Read every value of a key as ``{name: text}``."""
    wr = _require_winreg()
    values: dict[str, str] = {}
    try:
        with wr.OpenKey(_hive(hive), path) as key:
            index = 0
            while True:
                try:
                    name, value, _kind = wr.EnumValue(key, index)
                except OSError:
                    break
                index += 1
                text = to_text(value)
                if text is not None:
                    values[name] = text
    except FileNotFoundError:
        return {}
    return values


def read_subkeys(path: str, hive=None) -> list[str]:
    wr = _require_winreg()
    try:
        with wr.OpenKey(_hive(hive), path) as key:
            names: list[str] = []
            index = 0
            while True:
                try:
                    names.append(wr.EnumKey(key, index))
                except OSError:
                    break
                index += 1
    except FileNotFoundError:
        return []
    return names


def write_value(path: str, name: str, value: str, hive=None) -> None:
    """Write a string value (creates the key when needed)."""
    wr = _require_winreg()
    with wr.CreateKeyEx(_hive(hive), path, 0, wr.KEY_WRITE) as key:
        wr.SetValueEx(key, name, 0, wr.REG_SZ, value)


def delete_value(path: str, name: str, hive=None) -> bool:
    """Delete a value. Returns ``False`` when it did not exist."""
    wr = _require_winreg()
    try:
        with wr.OpenKey(_hive(hive), path, 0, wr.KEY_WRITE) as key:
            wr.DeleteValue(key, name)
    except FileNotFoundError:
        return False
    return True


def delete_key(path: str, hive=None) -> bool:
    """Delete a key and everything below it. Returns ``False`` when absent."""
    wr = _require_winreg()
    root = _hive(hive)
    if not key_exists(path, hive):
        return False
    for name in read_subkeys(path, hive):
        delete_key(join_path(path, name), hive)
    try:
        wr.DeleteKey(root, path)
    except FileNotFoundError:
        return False
    return True


def delete_tree(path: str, hive=None) -> int:
    """Delete ``path`` if it exists, returning the number of keys removed."""
    if not key_exists(path, hive):
        return 0
    count = 1 + sum(delete_tree(join_path(path, name), hive) for name in read_subkeys(path, hive))
    delete_key(path, hive)
    return count


# ---------------------------------------------------------------------------
# Type-preserving dump / restore (backup and restore)
# ---------------------------------------------------------------------------

#: Registry type names treated as plain text
TEXT_TYPES = frozenset({"REG_SZ", "REG_EXPAND_SZ", "REG_LINK"})

_TYPE_ATTRS = (
    "REG_SZ",
    "REG_EXPAND_SZ",
    "REG_LINK",
    "REG_DWORD",
    "REG_QWORD",
    "REG_MULTI_SZ",
    "REG_BINARY",
)


def type_names() -> dict[int, str]:
    """Registry type code -> name."""
    wr = _require_winreg()
    names: dict[int, str] = {}
    for attr in _TYPE_ATTRS:
        code = getattr(wr, attr, None)
        if code is not None:
            names[int(code)] = attr
    return names


def type_codes() -> dict[str, int]:
    return {name: code for code, name in type_names().items()}


def join_path(path: str, name: str) -> str:
    return f"{path}\\{name}" if path else name


def encode_value(value: object, kind: int) -> dict:
    """Serialise a registry value as ``{"type": ..., "data": ...}``."""
    type_name = type_names().get(int(kind), "REG_SZ")
    if value is None:
        # Zero-length REG_BINARY and similar: keep an empty value.
        data: object = ""
    elif type_name == "REG_BINARY":
        data = base64.b64encode(bytes(value)).decode("ascii")  # type: ignore[arg-type]
    elif type_name == "REG_MULTI_SZ":
        items = value if isinstance(value, (list, tuple)) else [value]
        data = [str(item) for item in items]
    elif type_name in ("REG_DWORD", "REG_QWORD"):
        data = int(value)  # type: ignore[arg-type]
    else:
        data = str(value)
    return {"type": type_name, "data": data}


def decode_value(entry: dict) -> tuple[int, object]:
    """Turn an ``encode_value`` result back into ``(type code, value)``."""
    type_name = str(entry.get("type", "REG_SZ"))
    data = entry.get("data")
    if type_name == "REG_BINARY":
        payload: object = base64.b64decode(str(data or ""))
    elif type_name == "REG_MULTI_SZ":
        payload = [str(item) for item in (data or [])]
    elif type_name in ("REG_DWORD", "REG_QWORD"):
        payload = int(data or 0)
    elif type_name in TEXT_TYPES:
        payload = "" if data is None else str(data)
    else:
        payload = str(data or "")
    return type_codes().get(type_name, 1), payload


def _dump_values(wr, hive, path: str) -> dict[str, dict]:
    values: dict[str, dict] = {}
    try:
        with wr.OpenKey(hive, path) as key:
            index = 0
            while True:
                try:
                    name, value, kind = wr.EnumValue(key, index)
                except OSError:
                    break
                index += 1
                values[name] = encode_value(value, kind)
    except FileNotFoundError:
        pass
    return values


def dump_values(path: str, hive=None) -> dict[str, dict]:
    """Read all values of one key in type-preserving form (empty when missing)."""
    _require_winreg()
    return _dump_values(_require_winreg(), _hive(hive), path)


def dump_tree(path: str, hive=None) -> dict:
    """Recursively dump an entire key subtree (types preserved)."""
    _require_winreg()
    tree = {
        "path": path,
        "values": _dump_values(_require_winreg(), _hive(hive), path),
        "keys": {},
    }
    for name in read_subkeys(path, hive):
        tree["keys"][name] = dump_tree(join_path(path, name), hive)
    return tree


def iter_tree(tree: dict, prefix: str | None = None):
    """Flatten a dumped tree into ``(key path, value dict)`` pairs."""
    path = tree.get("path", "") if prefix is None else prefix
    yield path, tree.get("values", {})
    for name, child in tree.get("keys", {}).items():
        child_path = join_path(path, name) if prefix is None else join_path(prefix, name)
        yield from iter_tree(child, child_path)


def write_typed_value(path: str, name: str, type_name: str, data: object, hive=None) -> None:
    """Write a value with an explicit type (creates the key when needed)."""
    wr = _require_winreg()
    kind, payload = decode_value({"type": type_name, "data": data})
    with wr.CreateKeyEx(_hive(hive), path, 0, wr.KEY_WRITE) as key:
        wr.SetValueEx(key, name, 0, kind, payload)


def read_typed_value(path: str, name: str, hive=None) -> dict | None:
    """Read one value as ``{"type", "data"}`` (``None`` when missing)."""
    wr = _require_winreg()
    try:
        with wr.OpenKey(_hive(hive), path) as key:
            value, kind = wr.QueryValueEx(key, name)
    except FileNotFoundError:
        return None
    return encode_value(value, kind)
