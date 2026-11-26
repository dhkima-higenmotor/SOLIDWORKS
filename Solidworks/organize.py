"""Remove SOLIDWORKS versions that are no longer wanted.

``organize`` finds every SOLIDWORKS trace on this PC -- programs, registry
trees, ProgramData/AppData folders, Start Menu groups -- and removes the
versions the user does not keep, including the leftovers an earlier uninstall
failed to clean.

Nothing is deleted without an explicit plan: :func:`plan_organize` only reads,
:func:`execute` performs the removal (MSI uninstall first, then registry keys,
then folders) and :func:`discover` runs again afterwards to report what is
left.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

try:  # Windows only, like :mod:`Solidworks.registry`
    import winreg
except ImportError:  # pragma: no cover - the tool targets Windows
    winreg = None  # type: ignore[assignment]

from Solidworks import backup, registry, solidworks
from Solidworks.environment import Environment

UNINSTALL_ROOT = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
SOLIDWORKS_CORP = Path(r"C:\Program Files\SOLIDWORKS Corp")

YEAR_RE = re.compile(r"(?<!\d)(20\d{2})(?!\d)")
FAMILY_RE = re.compile(r"solidworks|edrawings|3dexperience", re.IGNORECASE)
GUID_RE = re.compile(
    r"^\{[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}$"
)

#: Folder names below ProgramData/AppData that belong to one version
VERSIONED_PREFIXES = ("SOLIDWORKS",)

_CREATE_NO_WINDOW = 0x08000000
RUNNING_ERROR = "SOLIDWORKS is running. Close it before organizing."
ADMIN_HINT = "Windows asks for administrator rights (UAC) to remove programs and machine folders."


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Product:
    """One MSI product registered in the uninstall list."""

    code: str
    name: str
    year: int
    install_location: Path | None = None

    @property
    def is_main(self) -> bool:
        """The product whose name starts with exactly ``SOLIDWORKS <year>``."""
        return bool(re.match(rf"^SOLIDWORKS\s+{self.year}\b", self.name, re.IGNORECASE))


@dataclass(frozen=True, slots=True)
class RegistryKey:
    """A registry tree that belongs to one version."""

    hive: str  # "HKCU" | "HKLM"
    path: str

    @property
    def admin(self) -> bool:
        return self.hive == "HKLM"

    def ps_path(self) -> str:
        prefix = "HKCU:" if self.hive == "HKCU" else "HKLM:"
        return f"{prefix}\\{self.path}"

    def label(self) -> str:
        return f"{self.hive}\\{self.path}"


@dataclass(slots=True)
class Version:
    """Everything found for one SOLIDWORKS year."""

    year: int
    products: list[Product] = field(default_factory=list)
    install_folder: Path | None = None
    user_key: bool = False
    machine_key: bool = False
    programdata: list[Path] = field(default_factory=list)
    appdata: list[Path] = field(default_factory=list)
    start_menu: list[Path] = field(default_factory=list)

    @property
    def installed(self) -> bool:
        return bool(self.products)

    @property
    def state(self) -> str:
        return "installed" if self.installed else "leftover"

    @property
    def data_folders(self) -> list[Path]:
        return [*self.programdata, *self.appdata]

    def summary(self) -> str:
        parts = [self.state]
        if self.products:
            parts.append(f"{len(self.products)} product(s)")
        if self.install_folder:
            parts.append("program files")
        if self.user_key or self.machine_key:
            parts.append("registry")
        if self.data_folders:
            parts.append(f"{len(self.data_folders)} data folder(s)")
        if self.start_menu:
            parts.append(f"{len(self.start_menu)} shortcut group(s)")
        return " · ".join(parts)


@dataclass(slots=True)
class RemovalPlan:
    """What :func:`execute` would delete."""

    keep: set[int]
    versions: list[Version] = field(default_factory=list)
    keep_folders: list[Path] = field(default_factory=list)
    products: list[Product] = field(default_factory=list)
    registry_keys: list[RegistryKey] = field(default_factory=list)
    folders: list[Path] = field(default_factory=list)  # machine wide (admin)
    user_folders: list[Path] = field(default_factory=list)  # current user
    start_menu: list[Path] = field(default_factory=list)
    install_folders: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not self.versions

    @property
    def years(self) -> list[int]:
        return sorted(version.year for version in self.versions)

    @property
    def needs_admin(self) -> bool:
        return bool(
            self.products
            or self.install_folders
            or self.folders
            or self.start_menu
            or any(key.admin for key in self.registry_keys)
        )

    def counts(self) -> dict[str, int]:
        return {
            "versions": len(self.versions),
            "products": len(self.products),
            "keys": len(self.registry_keys),
            "folders": len(self.folders) + len(self.user_folders) + len(self.start_menu),
            "install": len(self.install_folders),
        }

    def summary(self) -> str:
        counts = self.counts()
        return (
            f"{counts['versions']} version(s) · {counts['products']} product(s) · "
            f"{counts['keys']} registry key(s) · {counts['folders']} folder(s)"
        )


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------
def _year_in(text: str) -> int | None:
    match = YEAR_RE.search(text)
    return int(match.group(1)) if match else None


def _scan_versioned(root: Path) -> dict[int, list[Path]]:
    """Children of ``root`` whose name carries a SOLIDWORKS year."""
    found: dict[int, list[Path]] = {}
    if not root.is_dir():
        return found
    try:
        children = sorted(root.iterdir())
    except OSError:
        return found
    for child in children:
        if not child.is_dir() or not child.name.upper().startswith(VERSIONED_PREFIXES):
            continue
        year = _year_in(child.name)
        if year is not None:
            found.setdefault(year, []).append(child)
    return found


def _start_menu_roots() -> list[Path]:
    roots = [
        Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData"))
        / "Microsoft/Windows/Start Menu/Programs"
    ]
    appdata = os.environ.get("APPDATA")
    if appdata:
        roots.append(Path(appdata) / "Microsoft/Windows/Start Menu/Programs")
    return roots


def _data_roots(env: Environment | None) -> tuple[Path, list[Path]]:
    """``(ProgramData\\SolidWorks, [%APPDATA%\\SolidWorks, %LOCALAPPDATA%\\SolidWorks])``."""
    programdata = (
        Path(env.programdata)
        if env is not None
        else Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "SolidWorks"
    )
    user_roots: list[Path] = []
    for variable in ("APPDATA", "LOCALAPPDATA"):
        base = os.environ.get(variable)
        if base:
            user_roots.append(Path(base) / "SolidWorks")
    return programdata, user_roots


def _uninstall_products() -> list[Product]:
    """SOLIDWORKS-family products in the uninstall list (64- and 32-bit views)."""
    if winreg is None:
        return []
    products: dict[str, Product] = {}
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            root = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, UNINSTALL_ROOT, 0, winreg.KEY_READ | view
            )
        except OSError:
            continue
        with root:
            index = 0
            while True:
                try:
                    name = winreg.EnumKey(root, index)
                except OSError:
                    break
                index += 1
                try:
                    with winreg.OpenKey(root, name) as entry:
                        display = str(winreg.QueryValueEx(entry, "DisplayName")[0])
                        try:
                            location = str(winreg.QueryValueEx(entry, "InstallLocation")[0])
                        except OSError:
                            location = ""
                except OSError:
                    continue
                if not FAMILY_RE.search(display):
                    continue
                if not GUID_RE.match(name):
                    continue  # not an MSI product (Installation Manager, ...)
                year = _year_in(display)
                if year is None:
                    continue  # shared component (Login Manager, CEF, ...)
                products[name] = Product(
                    code=name,
                    name=display,
                    year=year,
                    install_location=Path(location) if location.strip() else None,
                )
    return sorted(products.values(), key=lambda product: (product.year, product.name))


def _install_folder(year: int) -> Path | None:
    try:
        for hive in (registry.HKEY_LOCAL_MACHINE, registry.HKEY_CURRENT_USER):
            value = registry.read_value(
                registry.key_path(year, "Setup"), "SolidWorks Folder", hive=hive
            )
            if value:
                return Path(value.rstrip("\\/"))
    except registry.RegistryUnavailableError:
        return None
    return None


def _key_exists(year: int, hive) -> bool:
    try:
        return registry.key_exists(registry.key_path(year), hive)
    except registry.RegistryUnavailableError:
        return False


def discover(env: Environment | None = None) -> list[Version]:
    """Group every SOLIDWORKS trace on this PC by version year."""
    products = _uninstall_products()
    by_year: dict[int, list[Product]] = {}
    for product in products:
        by_year.setdefault(product.year, []).append(product)

    programdata: dict[int, list[Path]] = {}
    appdata: dict[int, list[Path]] = {}
    data_root, user_roots = _data_roots(env)
    for year, items in _scan_versioned(data_root).items():
        programdata.setdefault(year, []).extend(items)
    for root in user_roots:
        for year, items in _scan_versioned(root).items():
            appdata.setdefault(year, []).extend(items)

    start_menu: dict[int, list[Path]] = {}
    for root in _start_menu_roots():
        for year, items in _scan_versioned(root).items():
            start_menu.setdefault(year, []).extend(items)

    years = set(by_year) | set(programdata) | set(appdata) | set(start_menu)
    try:
        years |= set(registry.list_versions(registry.HKEY_CURRENT_USER))
        years |= set(registry.list_versions(registry.HKEY_LOCAL_MACHINE))
    except registry.RegistryUnavailableError:
        pass

    versions: list[Version] = []
    for year in sorted(years):
        folder = _install_folder(year)
        versions.append(
            Version(
                year=year,
                products=sorted(by_year.get(year, []), key=lambda product: product.name),
                install_folder=folder,
                user_key=_key_exists(year, registry.HKEY_CURRENT_USER),
                machine_key=_key_exists(year, registry.HKEY_LOCAL_MACHINE),
                programdata=programdata.get(year, []),
                appdata=appdata.get(year, []),
                start_menu=start_menu.get(year, []),
            )
        )
    return versions


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------
def _is_shared(path: Path, keep_folders: list[Path]) -> bool:
    """True when a kept version installs into ``path`` or shares its parent."""
    for folder in keep_folders:
        if folder == path or path in folder.parents or folder in path.parents:
            return True
    return False


def build_plan(
    versions: list[Version],
    keep: set[int],
    running: bool = False,
) -> RemovalPlan:
    """Decide what to delete so that only ``keep`` remains."""
    plan = RemovalPlan(keep=set(keep))
    if running:
        plan.blockers.append(RUNNING_ERROR)
    if not keep:
        plan.warnings.append("No version is kept: every SOLIDWORKS install will be removed.")

    keep_folders = [
        version.install_folder
        for version in versions
        if version.year in keep and version.install_folder is not None
    ]
    plan.keep_folders = list(keep_folders)
    removed = [version for version in versions if version.year not in keep]
    plan.versions = removed

    for version in removed:
        plan.products.extend(version.products)
        if version.user_key:
            plan.registry_keys.append(RegistryKey("HKCU", registry.key_path(version.year)))
        if version.machine_key:
            plan.registry_keys.append(RegistryKey("HKLM", registry.key_path(version.year)))
        plan.folders.extend(version.programdata)
        plan.user_folders.extend(version.appdata)
        plan.start_menu.extend(version.start_menu)

        folder = version.install_folder
        if folder is not None:
            if _is_shared(folder, keep_folders):
                plan.warnings.append(
                    f"{folder} is shared with a kept version; the uninstaller removes only "
                    "its own files."
                )
            else:
                plan.install_folders.append(folder)

    # Uninstall the main product last so component uninstallers still work.
    plan.products.sort(key=lambda product: (product.is_main, product.name))
    # Remove children before their parents, without duplicates.
    plan.folders = _unique(sorted(plan.folders, key=lambda path: (-len(path.parts), str(path))))
    plan.user_folders = _unique(
        sorted(plan.user_folders, key=lambda path: (-len(path.parts), str(path)))
    )
    plan.start_menu = _unique(plan.start_menu)
    plan.install_folders = _unique(plan.install_folders)
    plan.registry_keys = _unique(plan.registry_keys)
    if plan.needs_admin:
        plan.warnings.append(ADMIN_HINT)
    return plan


def _unique(items: list) -> list:
    """Drop duplicates while keeping the order."""
    seen: set[str] = set()
    result = []
    for item in items:
        key = item.label() if isinstance(item, RegistryKey) else str(item)
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def plan_organize(
    keep: set[int],
    versions: list[Version] | None = None,
    env: Environment | None = None,
    running: bool | None = None,
) -> RemovalPlan:
    """Discover the installed versions and plan the removal."""
    if versions is None:
        versions = discover(env)
    if running is None:
        running = solidworks.is_running()
    return build_plan(versions, keep, running)


def plan_keep_latest(
    versions: list[Version] | None = None,
    env: Environment | None = None,
    running: bool | None = None,
) -> tuple[int | None, RemovalPlan | None]:
    """Plan removal of every SOLIDWORKS version except the newest **installed** one.

    Returns ``(None, None)`` when only one version is present or when no real
    installed version (``version.installed``) is detected, so a leftover key
    can never cause a real installation to be removed.
    """
    if versions is None:
        versions = discover(env)
    if len(versions) <= 1:
        return None, None
    installed = [version for version in versions if version.installed]
    if not installed:
        return None, None
    keep_year = max(version.year for version in installed)
    if running is None:
        running = solidworks.is_running()
    plan = build_plan(versions, {keep_year}, running)
    if plan.empty:
        return keep_year, None
    return keep_year, plan


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------
def ps_quote(text: str) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def script_for(plan: RemovalPlan, log_path: Path) -> str:
    """Elevated PowerShell script: MSI uninstalls, then machine-wide cleanup."""
    lines = [
        "$ErrorActionPreference = 'SilentlyContinue'",
        f"$log = {ps_quote(str(log_path))}",
        "Set-Content -LiteralPath $log -Value 'start' -Encoding UTF8",
        "function Step($text) { Add-Content -LiteralPath $log -Value $text -Encoding UTF8 }",
    ]
    for product in plan.products:
        lines += [
            f"Step {ps_quote(f'uninstall {product.code} {product.name}')}",
            "$p = Start-Process -FilePath msiexec.exe -ArgumentList "
            f"@('/x', {ps_quote(product.code)}, '/qn', '/norestart') -Wait -PassThru",
            "Step ('exit ' + $p.ExitCode)",
        ]
    for key in plan.registry_keys:
        if not key.admin:
            continue
        target = ps_quote(key.ps_path())
        lines += [
            f"Step {ps_quote(f'key {key.label()}')}",
            f"if (Test-Path -LiteralPath {target}) {{ "
            f"Remove-Item -LiteralPath {target} -Recurse -Force }}",
        ]
    for path in [*plan.install_folders, *plan.folders, *plan.start_menu]:
        target = ps_quote(str(path))
        lines += [
            f"Step {ps_quote(f'folder {path}')}",
            f"if (Test-Path -LiteralPath {target}) {{ "
            f"Remove-Item -LiteralPath {target} -Recurse -Force }}",
        ]
    if plan.install_folders and not _kept_under(plan, SOLIDWORKS_CORP):
        lines += [
            f"Step {ps_quote(f'empty {SOLIDWORKS_CORP}')}",
            f"if (Test-Path -LiteralPath {ps_quote(str(SOLIDWORKS_CORP))}) {{ "
            f"if (-not (Get-ChildItem -LiteralPath {ps_quote(str(SOLIDWORKS_CORP))} -Force)) {{ "
            f"Remove-Item -LiteralPath {ps_quote(str(SOLIDWORKS_CORP))} -Force }} }}",
        ]
    lines.append("Step 'done'")
    return "\n".join(lines) + "\n"


def _kept_under(plan: RemovalPlan, parent: Path) -> bool:
    """True when a kept version still needs ``parent``."""
    return any(
        folder == parent or parent in folder.parents or folder in parent.parents
        for folder in plan.keep_folders
    )


@dataclass(slots=True)
class Report:
    """Outcome of :func:`execute`."""

    ok: bool = False
    steps: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    remaining: list[str] = field(default_factory=list)

    def summary(self) -> str:
        if not self.ok:
            return "Organize stopped: " + "; ".join(self.failures or ["unknown error"])
        text = f"{len(self.steps)} item(s) removed"
        if self.remaining:
            text += f" · {len(self.remaining)} trace(s) left"
        return text


def run_elevated(script: str, log_path: Path) -> tuple[bool, str]:
    """Run the cleanup script with administrator rights (one UAC prompt)."""
    script_path = log_path.with_suffix(".ps1")
    script_path.write_text(script, encoding="utf-8-sig")
    command = (
        "$p = Start-Process -FilePath 'powershell' -Verb RunAs -Wait -PassThru "
        f"-ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File',"
        f"{ps_quote(str(script_path))}); exit $p.ExitCode"
    )
    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=3600,
            creationflags=_CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    output = log_path.read_text(encoding="utf-8", errors="replace") if log_path.is_file() else ""
    return completed.returncode == 0, output


def _remove_tree(path: Path, report: Report) -> None:
    if not path.exists():
        return
    try:
        shutil.rmtree(path)
    except OSError as exc:
        report.failures.append(f"{path}: {exc}")
    else:
        report.steps.append(str(path))


def execute(plan: RemovalPlan, on_log=None) -> Report:
    """Delete everything in ``plan``; returns what remains afterwards."""
    report = Report()

    def log(message: str) -> None:
        if on_log is not None:
            on_log(message)

    if plan.blockers:
        report.failures.extend(plan.blockers)
        return report
    if plan.empty:
        report.ok = True
        return report

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    log_path = Path(tempfile.gettempdir()) / f"swconfig-organize-{stamp}.log"

    if plan.needs_admin:
        log("Running the elevated cleanup (approve the Windows prompt)…")
        ok, output = run_elevated(script_for(plan, log_path), log_path)
        for line in output.splitlines():
            line = line.strip()
            if line and line not in ("start", "done"):
                report.steps.append(line)
                log(line)
        if not ok:
            # Do not continue with user-level deletions: the program removal
            # did not happen, so the install would be left half organised.
            report.failures.append(
                "The elevated cleanup did not finish (UAC cancelled?); nothing else was removed."
            )
            report.ok = False
            return report

    for key in plan.registry_keys:
        if key.admin:
            continue
        try:
            removed = registry.delete_tree(key.path, registry.HKEY_CURRENT_USER)
        except OSError as exc:
            report.failures.append(f"{key.label()}: {exc}")
        else:
            if removed:
                report.steps.append(key.label())
                log(f"removed {key.label()}")

    for folder in plan.user_folders:
        _remove_tree(folder, report)
        log(f"removed {folder}")

    # Report anything the removal did not clean up.
    for version in discover():
        if version.year in plan.keep:
            continue
        traces: list[str] = []
        if version.products:
            traces.append(f"{len(version.products)} product(s)")
        if version.user_key:
            traces.append("HKCU key")
        if version.machine_key:
            traces.append("HKLM key")
        traces.extend(str(path) for path in version.data_folders)
        traces.extend(str(path) for path in version.start_menu)
        if traces:
            report.remaining.append(f"SOLIDWORKS {version.year}: " + ", ".join(traces))

    report.ok = not report.failures
    return report


# ---------------------------------------------------------------------------
# Rendering / helpers
# ---------------------------------------------------------------------------
def render_plan(plan: RemovalPlan, limit: int = 80) -> str:
    """Human readable summary of a removal plan."""
    if plan.empty:
        return "Nothing to remove: every installed version is kept."
    lines = [f"Remove {plan.summary()}", ""]
    for version in plan.versions:
        lines.append(f"SOLIDWORKS {version.year} — {version.summary()}")
        if version.install_folder:
            lines.append(f"    program: {version.install_folder}")
        for product in version.products:
            lines.append(f"    uninstall: {product.name}")
        for path in version.data_folders:
            lines.append(f"    data: {path}")
        for path in version.start_menu:
            lines.append(f"    shortcut: {path}")
    for key in plan.registry_keys:
        lines.append(f"    registry: {key.label()}")
    if len(lines) > limit:
        lines = [*lines[:limit], f"… {len(lines) - limit} more line(s)"]
    if plan.warnings:
        lines += ["", *plan.warnings]
    return "\n".join(lines)


def pre_organize_backup(repo_root: Path, env: Environment, years: list[int]) -> Path | None:
    """Save the current settings before deleting anything (best effort)."""
    label = "Before organize: remove " + ", ".join(str(year) for year in years)
    try:
        created = backup.create(backup.backup_root(repo_root), env, label=label)
    except Exception:  # noqa: BLE001 - never block the cleanup on a backup problem
        return None
    return created.path
