"""``swconfig`` command line interface.

The same features as the GUI, scriptable::

    swconfig            launch the GUI (no arguments)
    swconfig gui        launch the GUI
    swconfig doctor     installation / registry checks (read-only)
    swconfig paths      repository asset folders
    swconfig standard   preview the standard definition (--capture to rewrite it)
    swconfig backup     back up the current settings
    swconfig restore    restore a backup (--dry-run to only show the plan)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from Solidworks import __version__, backup, config, doctor, environment, options, restore
from Solidworks import standard as standard_module
from Solidworks.paths import RepoLayout, RepoNotFoundError
from Solidworks.settings import Standard, StandardError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="swconfig",
        description="SOLIDWORKS standard environment tool (run without arguments for the GUI)",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--base",
        type=Path,
        default=None,
        metavar="DIR",
        help="project folder used to resolve standard paths (default: configured or detected)",
    )
    sub = parser.add_subparsers(dest="command", metavar="command")

    sub.add_parser("gui", help="launch the GUI")

    p_doctor = sub.add_parser("doctor", help="check installation and registry (read-only)")
    p_doctor.add_argument(
        "--sw-version",
        dest="sw_version",
        type=int,
        metavar="YEAR",
        help="SOLIDWORKS version to check (default: newest installed)",
    )
    p_doctor.add_argument(
        "--standard",
        type=Path,
        default=None,
        metavar="FILE",
        help="standard definition file (default: <base>/Solidworks/standard.toml or bundled)",
    )

    sub.add_parser("paths", help="show repository asset folders")

    p_options = sub.add_parser("options", help="list the system option sections and their coverage")
    p_options.add_argument(
        "--sw-version",
        dest="sw_version",
        type=int,
        metavar="YEAR",
        default=None,
        help="SOLIDWORKS version to inspect (default: newest installed)",
    )
    p_options.add_argument(
        "--diff",
        type=Path,
        metavar="BACKUP_DIR",
        default=None,
        help="compare the sections with a backup",
    )

    p_standard = sub.add_parser("standard", help="preview or capture the standard definition")
    p_standard.add_argument(
        "--standard",
        type=Path,
        default=None,
        metavar="FILE",
        help="standard definition file (default: <base>/Solidworks/standard.toml or bundled)",
    )
    p_standard.add_argument(
        "--capture", action="store_true", help="capture the current system settings as the standard"
    )

    p_backup = sub.add_parser("backup", help="back up the current settings")
    p_backup.add_argument("--label", default="", metavar="NAME", help="backup name")
    p_backup.add_argument(
        "--all",
        action="store_true",
        dest="include_volatile",
        help="also include PC-specific entries (recent files, licenses, ...)",
    )

    p_restore = sub.add_parser("restore", help="restore a backup")
    p_restore.add_argument("backup", type=Path, metavar="BACKUP_DIR", help="backup folder")
    p_restore.add_argument("--dry-run", action="store_true", help="show the plan without applying")
    p_restore.add_argument("--yes", action="store_true", help="apply without confirmation")
    p_restore.add_argument(
        "--scope",
        choices=["all", "options"],
        default="all",
        help="apply everything or only the system options tree (default: all)",
    )
    p_restore.add_argument(
        "--limit",
        type=int,
        default=40,
        metavar="N",
        help="number of plan lines to print (default 40)",
    )

    p_promote = sub.add_parser(
        "promote-standard",
        help="copy a backup to backups/standard (the team standard tracked by git)",
    )
    p_promote.add_argument(
        "backup",
        type=Path,
        nargs="?",
        default=None,
        metavar="BACKUP_DIR",
        help="backup folder (default: newest non-standard backup)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command in (None, "gui"):
        from Solidworks.gui import run

        return run()

    try:
        layout = RepoLayout(root=args.base) if args.base else config.current_layout()
    except RepoNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.command == "paths":
        return _cmd_paths(layout)
    if args.command == "doctor":
        return _cmd_doctor(layout, args)
    if args.command == "options":
        return _cmd_options(layout, args)
    if args.command == "standard":
        return _cmd_standard(layout, args)
    if args.command == "backup":
        return _cmd_backup(layout, args)
    if args.command == "restore":
        return _cmd_restore(layout, args)
    if args.command == "promote-standard":
        return _cmd_promote_standard(layout, args)
    return 0


# ----------------------------------------------------------------------
# paths
# ----------------------------------------------------------------------
def _cmd_paths(layout: RepoLayout) -> int:
    print(f"Repository root: {layout.root}")
    print()
    width = max(len(name) for name in layout.as_dict())
    for name, path in layout.as_dict().items():
        mark = "OK  " if path.exists() else "MISS"
        print(f"  [{mark}] {name.ljust(width)}  {path}")
    return 0


# ----------------------------------------------------------------------
# doctor
# ----------------------------------------------------------------------
def _cmd_doctor(layout: RepoLayout, args: argparse.Namespace) -> int:
    checks = doctor.collect(
        layout, args.standard or standard_module.standard_file_for(layout.root), args.sw_version
    )
    print(doctor.render(checks))
    return doctor.exit_code(checks)


# ----------------------------------------------------------------------
# options
# ----------------------------------------------------------------------
def _cmd_options(layout: RepoLayout, args: argparse.Namespace) -> int:
    env = environment.detect(layout.root)
    version = args.sw_version or env.sw_version
    if version is None:
        print("error: no SOLIDWORKS installation found.", file=sys.stderr)
        return 2

    groups = options.live_groups(version)
    covered, excluded = options.split_groups(groups)
    sections, values = options.summary(groups)
    covered_sections, covered_values = options.summary(covered)
    excluded_sections, excluded_values = options.summary(excluded)
    print(f"System options - SOLIDWORKS {version}")
    print(f"  registry: HKCU\\{options.version_root(version)}")
    print(f"  total    : {sections} sections · {values:,} values")
    print(f"  covered  : {covered_sections} sections · {covered_values:,} values (default backup)")
    print(
        f"  excluded : {excluded_sections} sections · {excluded_values:,} values "
        f"({options.EXCLUDE_LEGEND})"
    )

    stats = None
    if args.diff is not None:
        try:
            source = backup.Backup.load(args.diff)
        except backup.BackupError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        plan = restore.plan_restore(source, env, scope=restore.SCOPE_OPTIONS)
        stats = options.plan_groups(plan, version)
        print(f"  vs backup {source.path.name}: {plan.summary()}")

    print()
    width = max((len(group.label) for group in groups), default=0)
    for group in groups:
        line = f"  {group.label.ljust(width)}  {group.values:>5,}  {group.name}"
        if options.is_excluded_section(group.name):
            line += "  [excluded]"
        elif stats is not None:
            counts = stats.get(group.name, {"create": 0, "update": 0, "same": 0})
            changes = counts.get("create", 0) + counts.get("update", 0)
            if changes:
                status = f"{changes} differ"
            elif counts.get("same", 0):
                status = "same"
            else:
                status = "not in backup"
            line += f"  [{status}]"
        print(line)
    return 0


# ----------------------------------------------------------------------
# standard
# ----------------------------------------------------------------------
def _cmd_standard(layout: RepoLayout, args: argparse.Namespace) -> int:
    standard_path = args.standard or standard_module.standard_file_for(layout.root)
    try:
        standard = Standard.load(standard_path, layout)
    except StandardError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.capture:
        env = environment.detect(layout.root)
        target = args.standard or standard_module.capture_target_for(layout.root)
        try:
            captured = standard_module.capture(layout, env.sw_version, standard)
            target.parent.mkdir(parents=True, exist_ok=True)
            standard_module.save(captured, target, layout)
        except Exception as exc:  # noqa: BLE001 - reported to the user
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"Standard captured: {target}")
        print(
            f"  SOLIDWORKS {captured.meta.get('solidworks')} @ {captured.meta.get('captured_host')}"
        )
        return 0

    print(f"Standard: {standard.name}")
    if standard.description:
        print(f"Description: {standard.description}")
    print(f"Base folder: {layout.root}")
    print(f"Definition file: {standard_path}")
    if standard.meta:
        captured_at = standard.meta.get("captured_at", "-")
        captured_host = standard.meta.get("captured_host", "-")
        print(f"Captured: {captured_at} @ {captured_host}")

    if standard.file_locations:
        print()
        print("File locations")
        for location in standard.file_locations:
            print(f"  - {location.label} [{location.mode}]")
            print(f"      {registry_relative(location.key, location.value_name)}")
            for path in location.paths:
                print(f"      {path}")

    if standard.default_templates:
        print()
        print("Default templates")
        for template in standard.default_templates:
            print(f"  - {template.label}")
            print(f"      {registry_relative(template.key, template.value_name)}")
            print(f"      {template.path}")
    return 0


def registry_relative(key: str, value_name: str) -> str:
    return f"SOLIDWORKS <year>\\{key}\\{value_name}"


# ----------------------------------------------------------------------
# backup
# ----------------------------------------------------------------------
def _cmd_backup(layout: RepoLayout, args: argparse.Namespace) -> int:
    env = environment.detect(layout.root)
    label = args.label or "CLI backup"
    try:
        created = backup.create(
            backup.backup_root(layout.root),
            env,
            label=label,
            include_volatile=args.include_volatile,
            standard_file=standard_module.standard_file_for(layout.root),
        )
    except Exception as exc:  # noqa: BLE001 - reported to the user
        print(f"error: backup failed ({exc})", file=sys.stderr)
        return 1
    print(f"Backup created: {created.path}")
    print(f"  {created.value_count:,} values · SOLIDWORKS {created.sw_version} · {env.hostname}")
    stats = created.option_stats
    if stats:
        print(
            f"  system options: {stats.get('groups', 0)} sections · "
            f"{stats.get('values', 0):,} values"
        )
    return 0


# ----------------------------------------------------------------------
# restore
# ----------------------------------------------------------------------
def _resolve_backup_path(layout: RepoLayout, value: Path) -> Path:
    """Accept ``standard`` or a folder name inside ``backups/`` as well as a full path."""
    if value.is_absolute() or value.exists():
        return value
    candidate = backup.backup_root(layout.root) / value
    return candidate if candidate.exists() else value


def _cmd_restore(layout: RepoLayout, args: argparse.Namespace) -> int:
    env = environment.detect(layout.root)
    try:
        source = backup.Backup.load(_resolve_backup_path(layout, args.backup))
    except backup.BackupError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    plan = restore.plan_restore(source, env, scope=args.scope)
    print(f"Backup: {source.path}")
    if backup.is_team_standard(source):
        print("Team standard: yes")
    print(f"Source: {source.environment.hostname} (SOLIDWORKS {source.sw_version})")
    print(f"Target: {env.hostname} (SOLIDWORKS {env.sw_version})")
    print(f"Scope: {'system options only' if args.scope == 'options' else 'all settings'}")
    if plan.version_note():
        print(f"Convert: {plan.version_note()}")
    print(f"Plan: {plan.summary()}")
    for rule in plan.rules:
        if rule.active:
            print(f"  path: {rule.source} -> {rule.target}")

    if args.dry_run:
        for op in plan.changes[: args.limit]:
            print(f"  [{op.label}] {op.key}\\{op.name}")
            print(f"      from: {op.display_old}")
            print(f"      to:   {op.display_new}")
        if len(plan.changes) > args.limit:
            print(f"  ... {len(plan.changes) - args.limit} more")
        for item in plan.unresolved:
            print(f"  [needs review] {item.path} ({item.name})")
        return 0

    if not plan.changes:
        print("Nothing to change.")
        return 0
    if not args.yes:
        answer = input("Apply these changes? [y/N] ").strip().lower()
        if answer not in ("y", "yes"):
            print("Cancelled.")
            return 1

    safety = backup.create(backup.backup_root(layout.root), env, label="Pre-restore backup")
    print(f"Pre-restore backup: {safety.path}")
    result = restore.execute(plan)
    print(f"Restore finished: {result.written} written, {result.failed} failed")
    for error in result.errors[:5]:
        print(f"  failed: {error}", file=sys.stderr)
    return 0 if result.failed == 0 else 1


# ----------------------------------------------------------------------
# promote-standard
# ----------------------------------------------------------------------
def _cmd_promote_standard(layout: RepoLayout, args: argparse.Namespace) -> int:
    root = backup.backup_root(layout.root)
    if args.backup is not None:
        try:
            source = backup.Backup.load(_resolve_backup_path(layout, args.backup))
        except backup.BackupError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    else:
        candidates = [
            item for item in backup.list_backups(root) if not backup.is_team_standard(item)
        ]
        if not candidates:
            print("error: no backup available to promote.", file=sys.stderr)
            return 2
        source = candidates[0]

    if backup.is_team_standard(source):
        print("That backup is already the team standard.")
        return 1

    try:
        promoted = backup.promote_standard(source, layout.root)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Team standard updated: {promoted.path}")
    print(f"  from {source.path.name} · {promoted.value_count:,} values")
    print("  commit backups/standard/ to share it with the team.")
    return 0
