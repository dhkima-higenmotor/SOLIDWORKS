"""``swconfig`` command line interface.

The same features as the GUI, scriptable::

    swconfig            launch the GUI (no arguments)
    swconfig gui        launch the GUI
    swconfig doctor     installation / registry checks (read-only)
    swconfig paths      repository asset folders
    swconfig options    system-option sections and their coverage
    swconfig backup     back up the current settings
    swconfig restore    restore a backup (--dry-run to only show the plan)
    swconfig fonts      install the repository fonts for this user
    swconfig smartcad   back up / restore the SmartCAD settings
    swconfig quick-setup   restore SOLIDWORKS + SmartCAD standards and install fonts
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from Solidworks import (
    __version__,
    backup,
    datafolder,
    doctor,
    environment,
    fonts,
    options,
    organize,
    quick_setup,
    restore,
    smartcad,
    solidworks,
)
from Solidworks.formatting import format_bytes
from Solidworks.paths import RepoLayout, RepoNotFoundError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="swconfig",
        description="SOLIDWORKS standard environment tool (run without arguments for the GUI)",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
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
    p_options.add_argument(
        "--all",
        action="store_true",
        dest="all_versions",
        help="summarise every SOLIDWORKS version installed on this PC",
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
    p_restore.add_argument(
        "backup",
        type=Path,
        metavar="BACKUP_DIR",
        help="backup folder (or 'standard' for the team standard)",
    )
    p_restore.add_argument("--dry-run", action="store_true", help="show the plan without applying")
    p_restore.add_argument("--yes", action="store_true", help="apply without confirmation")
    p_restore.add_argument(
        "--scope",
        choices=["all", "options"],
        default="all",
        help="apply everything or only the system options tree (default: all)",
    )
    p_restore.add_argument(
        "--target-version",
        dest="target_version",
        type=int,
        default=None,
        metavar="YEAR",
        help="SOLIDWORKS version on this PC to restore into (default: newest active)",
    )
    p_restore.add_argument(
        "--no-fix-paths",
        action="store_false",
        dest="fix_paths",
        help="do not search this PC for missing folders while planning",
    )
    p_restore.add_argument(
        "--clean-old-versions",
        action="store_true",
        dest="clean_old_versions",
        help="remove older SOLIDWORKS versions (keep newest installed) before restoring",
    )
    p_restore.add_argument(
        "--limit",
        type=int,
        default=40,
        metavar="N",
        help="number of plan lines to print (default 40)",
    )

    p_organize = sub.add_parser(
        "organize",
        help="remove SOLIDWORKS versions that are not kept (programs, registry, data)",
    )
    p_organize.add_argument(
        "--keep",
        default="",
        metavar="YEARS",
        help="versions to keep, comma separated (default: keep every version)",
    )
    p_organize.add_argument("--dry-run", action="store_true", help="show what would be removed")
    p_organize.add_argument("--yes", action="store_true", help="perform the removal without asking")

    p_data = sub.add_parser(
        "organize-data",
        help="keep one 'C:\\SOLIDWORKS Data' folder and remove the duplicates",
    )
    p_data.add_argument(
        "--dry-run", action="store_true", help="show what would be moved or deleted"
    )
    p_data.add_argument("--yes", action="store_true", help="perform the cleanup without asking")

    p_fonts = sub.add_parser(
        "fonts",
        help="install the repository fonts for the current Windows user",
    )
    p_fonts.add_argument(
        "--source",
        type=Path,
        default=None,
        metavar="FOLDER",
        help="font folder (default: Fonts_TrueType)",
    )
    p_fonts.add_argument("--dry-run", action="store_true", help="only show the plan")
    p_fonts.add_argument(
        "--no-register",
        action="store_true",
        help="copy the files without registering them with Windows",
    )
    p_fonts.add_argument("--yes", action="store_true", help="install without asking")

    p_smartcad = sub.add_parser(
        "smartcad",
        help="SmartCAD settings: list, backup, restore and team standard",
    )
    smartcad_sub = p_smartcad.add_subparsers(dest="smartcad_command", metavar="command")
    smartcad_sub.add_parser("list", help="show the current profile and the backups")
    p_sc_backup = smartcad_sub.add_parser("backup", help="back up the current SmartCAD settings")
    p_sc_backup.add_argument("--label", default="", metavar="NAME", help="backup name")
    p_sc_restore = smartcad_sub.add_parser("restore", help="restore a SmartCAD backup")
    p_sc_restore.add_argument(
        "backup",
        type=Path,
        metavar="BACKUP",
        help="backup folder (or 'standard' for the team standard)",
    )
    p_sc_restore.add_argument("--dry-run", action="store_true", help="only show the plan")
    p_sc_restore.add_argument("--yes", action="store_true", help="apply without asking")
    p_sc_restore.add_argument(
        "--include-volatile",
        action="store_true",
        dest="include_volatile",
        help="also restore PC-specific entries (recent files, dialogs, printer binaries)",
    )
    p_sc_restore.add_argument(
        "--no-fonts",
        action="store_true",
        dest="no_fonts",
        help="do not automatically install repository TrueType fonts (Add Fonts)",
    )
    p_sc_restore.add_argument(
        "--no-clean",
        action="store_true",
        dest="no_clean",
        help="do not remove uninstalled older SmartCAD version leftovers or stale files",
    )
    sub.add_parser(
        "quick-setup",
        help="restore SOLIDWORKS & SmartCAD team standards and install fonts automatically",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command in (None, "gui"):
        from Solidworks.gui import run

        return run()

    try:
        layout = RepoLayout.discover()
    except RepoNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.command == "paths":
        return _cmd_paths(layout)
    if args.command == "doctor":
        return _cmd_doctor(layout, args)
    if args.command == "options":
        return _cmd_options(layout, args)
    if args.command == "backup":
        return _cmd_backup(layout, args)
    if args.command == "restore":
        return _cmd_restore(layout, args)
    if args.command == "organize":
        return _cmd_organize(layout, args)
    if args.command == "organize-data":
        return _cmd_organize_data(layout, args)
    if args.command == "fonts":
        return _cmd_fonts(layout, args)
    if args.command == "smartcad":
        return _cmd_smartcad(layout, args)
    if args.command == "quick-setup":
        return _cmd_quick_setup(layout)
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
    checks = doctor.collect(layout, args.sw_version)
    print(doctor.render(checks))
    return doctor.exit_code(checks)


# ----------------------------------------------------------------------
# options
# ----------------------------------------------------------------------
def _cmd_options(layout: RepoLayout, args: argparse.Namespace) -> int:
    if getattr(args, "all_versions", False):
        versions = options.live_versions()
        if not versions:
            print("error: no SOLIDWORKS settings found for this user.", file=sys.stderr)
            return 2
        print(f"SOLIDWORKS versions on this PC: {', '.join(str(v) for v in versions)}")
        for year in versions:
            groups = options.live_groups(year)
            covered, _excluded = options.split_groups(groups)
            sections, values = options.summary(groups)
            covered_sections, covered_values = options.summary(covered)
            print(
                f"  {year}: {sections} sections · {values:,} values "
                f"(covered {covered_sections} sections · {covered_values:,} values)"
            )
        return 0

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
            source = backup.Backup.load(_resolve_backup_path(layout, args.diff))
        except backup.BackupError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        plan = restore.plan_restore(source, env, scope=restore.SCOPE_OPTIONS, fix_paths=False)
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

    target_env = restore.target_environment(env, args.target_version)
    plan = restore.plan_restore(source, target_env, scope=args.scope, fix_paths=args.fix_paths)
    print(f"Backup: {source.path}")
    if backup.is_team_standard(source):
        print("Team standard: yes")
    print(f"Source: {source.environment.hostname} (SOLIDWORKS {source.sw_version})")
    print(f"Target: {target_env.hostname} (SOLIDWORKS {target_env.sw_version})")
    print(f"Scope: {'system options only' if args.scope == 'options' else 'all settings'}")
    if plan.version_note():
        print(f"Convert: {plan.version_note()}")
    if plan.skipped_versions:
        print(f"Skipped: {plan.skipped_note()}")
    print(f"Plan: {plan.summary()}")
    for rule in plan.rules:
        if rule.active:
            print(f"  path: {rule.source} -> {rule.target}")

    gap_issue = restore.version_gap_issue(plan.source_version, plan.target_version)
    keep_year, org_plan = organize.plan_keep_latest(env=env, running=solidworks.is_running())
    if args.target_version is not None and args.target_version != keep_year:
        keep_year, org_plan = None, None

    if args.dry_run:
        if gap_issue:
            print(f"WARNING: {gap_issue}")
        if keep_year is not None and org_plan is not None:
            removed = ", ".join(str(year) for year in org_plan.years)
            print(
                f"Note: multiple SOLIDWORKS versions found (keep {keep_year}, older: {removed}). "
                "Use --clean-old-versions to remove older versions before restoring."
            )
        if solidworks.needs_first_run(target_env.sw_version):
            print(
                f"Note: SOLIDWORKS {target_env.sw_version} has not been launched yet; "
                "restore will launch and close it automatically first."
            )
        for op in plan.changes[: args.limit]:
            print(f"  [{op.label}] {op.key}\\{op.name}")
            print(f"      from: {op.display_old}")
            print(f"      to:   {op.display_new}")
        if len(plan.changes) > args.limit:
            print(f"  ... {len(plan.changes) - args.limit} more")
        for fix in plan.auto_fixes[: args.limit]:
            print(f"  [auto-fix] {fix.old} -> {fix.new} ({fix.name})")
        for item in plan.unresolved:
            print(f"  [needs review] {item.path} ({item.name})")
        advisories = restore.collect_advisories(plan, target_env)
        if advisories:
            print("\nRecommendations:")
            print(restore.format_advisories(advisories))
        return 0

    if gap_issue:
        print(f"error: {gap_issue}", file=sys.stderr)
        return 1

    if not plan.changes:
        print("Nothing to change.")
        return 0

    run_cleanup = False
    if keep_year is not None and org_plan is not None:
        if org_plan.blockers:
            for blocker in org_plan.blockers:
                print(f"warning: cannot clean older versions ({blocker})", file=sys.stderr)
        elif args.clean_old_versions:
            run_cleanup = True
        elif not args.yes:
            removed = ", ".join(f"SOLIDWORKS {year}" for year in org_plan.years)
            print(
                f"\nMultiple SOLIDWORKS versions detected (keep SOLIDWORKS {keep_year}, "
                f"remove {removed}: {org_plan.summary()})."
            )
            choice = (
                input("Clean older versions before restoring? [c=clean / s=skip / N=cancel] ")
                .strip()
                .lower()
            )
            if choice in ("c", "clean"):
                run_cleanup = True
            elif choice not in ("s", "skip"):
                print("Cancelled.")
                return 1

    if run_cleanup and org_plan is not None:
        saved = organize.pre_organize_backup(layout.root, env, org_plan.years)
        if saved is not None:
            print(f"Settings saved before cleanup: {saved}")
        report = organize.execute(org_plan, on_log=lambda line: print(f"  {line}"))
        print(report.summary())
        if not report.ok:
            for failure in report.failures:
                print(f"  failed: {failure}", file=sys.stderr)
            print("error: older version cleanup failed; restore cancelled.", file=sys.stderr)
            return 1
        env = environment.detect(layout.root)
        target_env = restore.target_environment(env, args.target_version)
        plan = restore.plan_restore(source, target_env, scope=args.scope, fix_paths=args.fix_paths)
        print(f"Recalculated plan: {plan.summary()}")
        gap_issue = restore.version_gap_issue(plan.source_version, plan.target_version)
        if gap_issue:
            print(f"error: {gap_issue}", file=sys.stderr)
            return 1
        if not plan.changes:
            print("Nothing to change.")
            return 0

    if target_env.sw_version is not None and solidworks.needs_first_run(target_env.sw_version):
        print(
            f"SOLIDWORKS {target_env.sw_version} has not been launched yet; "
            "initializing automatically..."
        )
        ok, message = solidworks.initialize_first_run(
            target_env.sw_version, on_log=lambda line: print(f"  {line}")
        )
        if not ok:
            print(f"error: {message}", file=sys.stderr)
            return 1
        env = environment.detect(layout.root)
        target_env = restore.target_environment(env, args.target_version)
        plan = restore.plan_restore(source, target_env, scope=args.scope, fix_paths=args.fix_paths)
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

    issues = restore.verify_paths(plan)
    if issues:
        print(f"Path check: {len(issues)} path(s) still point to a missing location")
        for issue in issues[:10]:
            print(f"  {issue.name}: {issue.path}")
    else:
        print("Path check: every path setting exists")
    advisories = restore.collect_advisories(plan, target_env)
    if advisories:
        print("\nRecommendations:")
        print(restore.format_advisories(advisories))
    return 0 if result.failed == 0 else 1


# ----------------------------------------------------------------------
# organize
# ----------------------------------------------------------------------
def _cmd_organize(layout: RepoLayout, args: argparse.Namespace) -> int:
    env = environment.detect(layout.root)
    versions = organize.discover(env)
    if not versions:
        print("No SOLIDWORKS version found on this PC.")
        return 0

    print("SOLIDWORKS versions on this PC:")
    for version in versions:
        print(f"  {version.year:<5} {version.state:<9} {version.summary()}")
        print(f"        program: {version.install_folder or '-'}")
        for path in version.data_folders:
            print(f"        data   : {path}")

    keep = {version.year for version in versions}
    if args.keep:
        try:
            keep = {int(part) for part in args.keep.replace(" ", "").split(",") if part}
        except ValueError:
            print(
                f"error: --keep expects years like 2026,2025 (got {args.keep!r})", file=sys.stderr
            )
            return 2
        unknown = keep - {version.year for version in versions}
        if unknown:
            print(
                "warning: not found on this PC: "
                + ", ".join(str(year) for year in sorted(unknown)),
                file=sys.stderr,
            )

    print()
    plan = organize.build_plan(versions, keep, running=solidworks.is_running())
    print(organize.render_plan(plan))
    if plan.blockers:
        for blocker in plan.blockers:
            print(f"error: {blocker}", file=sys.stderr)
        return 1
    if args.dry_run or plan.empty:
        return 0
    if not args.yes:
        print("\nRe-run with --yes to delete the items above.", file=sys.stderr)
        return 1

    saved = organize.pre_organize_backup(layout.root, env, plan.years)
    if saved is not None:
        print(f"Settings saved before organize: {saved}")
    report = organize.execute(plan, on_log=lambda line: print(f"  {line}"))
    print(report.summary())
    if report.remaining_traces or report.remaining or report.failures:
        details = organize.render_remaining(report)
        if details:
            print()
            print(details)
    return 0 if report.ok else 1


# ----------------------------------------------------------------------
# organize-data
# ----------------------------------------------------------------------
def _cmd_organize_data(layout: RepoLayout, args: argparse.Namespace) -> int:
    env = environment.detect(layout.root)
    versions = organize.discover(env)
    if len(versions) != 1:
        print(
            "error: keep exactly one SOLIDWORKS version before organizing the data path "
            f"(found {len(versions)}).",
            file=sys.stderr,
        )
        return 2
    version = versions[0].year

    plan = datafolder.plan_data_organize(version, running=solidworks.is_running())
    print(f"SOLIDWORKS {version}")
    print(f"Data folder in use: {plan.in_use or '(unknown)'}")
    print(f"Target folder     : {plan.base}")
    print()
    print(datafolder.render_plan(plan))
    if plan.blockers:
        for blocker in plan.blockers:
            print(f"error: {blocker}", file=sys.stderr)
        return 1
    if args.dry_run or plan.empty:
        return 0
    if not args.yes:
        print("\nRe-run with --yes to apply the changes above.", file=sys.stderr)
        return 1

    saved = organize.pre_organize_backup(layout.root, env, [version])
    if saved is not None:
        print(f"Settings saved before the change: {saved}")
    report = datafolder.execute(plan, on_log=lambda line: print(f"  {line}"))
    print(report.summary())
    for failure in report.failures:
        print(f"  failed: {failure}", file=sys.stderr)
    for item in report.remaining:
        print(f"  still present: {item}")
    return 0 if report.ok else 1


# ----------------------------------------------------------------------
# fonts
# ----------------------------------------------------------------------
def _cmd_fonts(layout: RepoLayout, args: argparse.Namespace) -> int:
    source = args.source or layout.fonts_truetype
    try:
        plan = fonts.build_plan(source, register=not args.no_register)
    except fonts.FontError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(f"Source      : {plan.source}")
    print(f"Destination : {plan.destination}")
    print(f"Plan        : {plan.summary()}")
    for status in plan.statuses:
        state = "add " if status.copy else "have"
        print(f"  [{state}] {status.font.name}  ({status.registry_label})")
    print(f"Size to copy: {format_bytes(plan.copy_bytes)}")
    if not plan.to_copy and not plan.to_register:
        print("Nothing to add.")
        return 0
    if args.dry_run:
        return 0
    if not args.yes:
        print("\nRe-run with --yes to install the fonts above.", file=sys.stderr)
        return 1

    report = fonts.execute(plan, on_log=lambda line: print(f"  {line}"))
    print(report.summary())
    for error in report.errors:
        print(f"  error: {error}", file=sys.stderr)
    return 0 if report.ok else 1


# ----------------------------------------------------------------------
# smartcad
# ----------------------------------------------------------------------
def _cmd_smartcad(layout: RepoLayout, args: argparse.Namespace) -> int:
    command = getattr(args, "smartcad_command", None) or "list"
    root = smartcad.backup_root(layout.root)

    if command == "list":
        product = smartcad.current_product()
        installed = smartcad.is_installed()
        if product is None:
            print(
                "SmartCAD settings were not found on this PC."
                if installed
                else "SmartCAD is not installed on this PC."
            )
        else:
            files, size = smartcad.directory_stats(product.data_dir)
            print(f"Product : {product.name} ({'installed' if installed else 'not installed'})")
            print(f"Install : {product.install_dir or 'not found'}")
            print(f"Data    : {product.data_dir} ({files} files, {format_bytes(size)})")
            print(f"Registry: HKCU\\{product.registry_key}")
        print(f"Backups : {root}")
        backups = smartcad.list_backups(root)
        if not backups:
            print("  (no backups yet)")
        for item in backups:
            mark = "★" if item.is_team_standard else " "
            print(
                f"  {mark} {item.display_created}  {item.label}  "
                f"{item.product}  {item.file_count} files, "
                f"{item.value_count:,} values, {format_bytes(item.byte_count)}"
            )
        return 0

    if command == "backup":
        try:
            created = smartcad.create(root, label=args.label or "CLI backup", repo_root=layout.root)
        except smartcad.SmartCadError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"Backup created: {created.path}")
        print(
            f"  {created.file_count} files · {format_bytes(created.byte_count)} · "
            f"{created.value_count:,} registry values"
        )
        return 0

    if command == "restore":
        if not smartcad.is_installed():
            print(
                "error: SmartCAD is not installed on this PC. Restore cancelled.",
                file=sys.stderr,
            )
            return 2
        install_fonts = not bool(getattr(args, "no_fonts", False))
        clean_leftovers = not bool(getattr(args, "no_clean", False))
        try:
            source = _resolve_smartcad_backup(root, args.backup)
            plan = smartcad.plan_restore(
                source,
                repo_root=layout.root,
                include_volatile=bool(getattr(args, "include_volatile", False)),
                install_fonts=install_fonts,
                clean_leftovers=clean_leftovers,
            )
        except smartcad.SmartCadError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2

        print(f"Backup : {source.path}")
        print(f"Target : {plan.product.name} — {plan.data_dir}")
        if plan.profile_renamed:
            print(f"Profile: {plan.source_profile} -> {plan.target_profile}")
        if plan.adapted_language:
            print(f"Lang   : adapted to {plan.adapted_language}")
        if plan.fonts_dir is not None:
            print(f"Fonts  : {plan.fonts_dir} (auto Add Fonts)")
        if not plan.cleanup.empty:
            print(f"Cleanup: {plan.cleanup.summary()}")
            for folder in plan.cleanup.directories[:5]:
                print(f"  remove folder  : {folder}")
            for stale_file in plan.cleanup.files[:5]:
                print(f"  remove file    : {stale_file}")
            for key_path in plan.cleanup.registry_keys[:5]:
                print(f"  remove registry: HKCU\\{key_path}")
            for key_path, value_name in plan.cleanup.registry_values[:5]:
                print(f"  remove value   : HKCU\\{key_path}\\{value_name}")
        print(f"Plan   : {plan.summary()}")
        for rule in plan.rules[:10]:
            print(f"  path: {rule.source} -> {rule.target}")
        if len(plan.rules) > 10:
            print(f"  ... {len(plan.rules) - 10} more path adjustment(s)")
        for warning in plan.warnings:
            print(f"  warning: {warning}", file=sys.stderr)
        if plan.empty:
            print("Nothing to restore.")
            return 0
        if args.dry_run:
            return 0
        if smartcad.is_running():
            print("error: close SmartCAD before restoring its settings.", file=sys.stderr)
            return 1
        if not args.yes:
            print("\nRe-run with --yes to apply the settings above.", file=sys.stderr)
            return 1

        safety = smartcad.safety_backup(layout.root, product=plan.product)
        if safety is not None:
            print(f"Pre-restore backup: {safety.path}")
        try:
            report = smartcad.execute(
                plan,
                on_log=lambda line: print(f"  {line}"),
                install_fonts=install_fonts,
                clean_leftovers=clean_leftovers,
            )
        except smartcad.SmartCadError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(report.summary())
        if report.font_report is not None:
            print(f"Fonts  : {report.font_report.summary()}")
        if report.admin_cleanup_skipped:
            print("Admin-protected leftover folder(s) skipped (optional):")
            for folder in report.admin_cleanup_skipped:
                print(f"  {folder}")
            print(
                f"  Remove manually (Admin PowerShell): "
                f"{smartcad.admin_cleanup_command(report.admin_cleanup_skipped)}"
            )
        for failure in report.failures:
            print(f"  failed: {failure}", file=sys.stderr)
        issues = smartcad.verify_paths(plan)
        if issues:
            print(f"Path check: {len(issues)} path(s) still point to a missing location")
            for issue in issues[:10]:
                print(f"  {issue.name}: {issue.path}")
        else:
            print("Path check: every path setting exists")
        return 0 if report.ok else 1

    print(f"error: unknown smartcad command: {command}", file=sys.stderr)
    return 2


def _resolve_smartcad_backup(root: Path, value: Path) -> smartcad.Backup:
    if str(value).casefold() == smartcad.STANDARD_DIR:
        candidate = root / smartcad.STANDARD_DIR
    elif value.is_absolute():
        candidate = value
    elif (root / value).is_dir():
        candidate = root / value
    else:
        candidate = value
    return smartcad.Backup.load(candidate)


# ----------------------------------------------------------------------
# quick-setup
# ----------------------------------------------------------------------
def _cmd_quick_setup(layout: RepoLayout) -> int:
    def on_event(event: quick_setup.ProgressEvent) -> None:
        if event.kind == "step_start":
            print(f"[{event.step_index}/{event.total_steps}] {event.title} — {event.message}")
        elif event.kind == "step_progress":
            print(f"  {event.message}")
        elif event.kind == "log" and event.level in ("warning", "error"):
            stream = sys.stderr if event.level == "error" else sys.stdout
            print(f"  {event.level}: {event.message}", file=stream)
        elif event.kind == "step_done" and event.step_result is not None:
            step = event.step_result
            print(f"  => [{step.status_label.upper()}] {step.summary} ({step.duration:.1f}s)")

    report = quick_setup.run_quick_setup(layout, on_event=on_event)
    print()
    print(report.format_summary())
    return 0 if report.overall_status != quick_setup.STATUS_FAILED else 1
