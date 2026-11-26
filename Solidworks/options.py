"""Inventory of the SOLIDWORKS system options (Tools > Options).

Every system option SOLIDWORKS exposes is stored in the registry below::

    HKEY_CURRENT_USER\\Software\\SolidWorks\\SOLIDWORKS <year>\\<section>

One sub-key per option section (General, Drawings, Performance, ...). Because a
backup dumps the whole ``Software\\SolidWorks`` tree, all of them are captured;
this module enumerates the sections so the GUI and the CLI can show **exactly**
what is covered, and which sections differ from a backup.

Out of scope on purpose: ``HKLM`` values (machine-wide defaults installed by an
administrator), the Toolbox database and other add-in data files.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from Solidworks import registry

#: Registry section -> English label shown in the UI.
#: Sections not listed are displayed with their registry name.
GROUP_LABELS: dict[str, str] = {
    "General": "General",
    "MBD": "MBD",
    "Drawings": "Drawings",
    "Colors": "Colors",
    "Color Schemes": "Color Schemes",
    "Themes": "Colors - Themes",
    "Auto Dimension Sketch": "Sketch - Auto dimension",
    "Auto Dimension Drawing": "Drawings - Auto dimension",
    "Dimensions": "Dimensions",
    "Edges": "Display - Edges",
    "Planes": "Display - Planes",
    "Viewpoint": "Display - View",
    "graphics": "Display - Graphics quality",
    "Default Lighting": "Display - Lighting",
    "Reference Triad": "Display - Reference triad",
    "TriadConsistency": "Display - Triad consistency",
    "Performance": "Performance",
    "Assemblies": "Assembly",
    "ExtReferences": "External References",
    "Document Templates": "Default Templates",
    "FeatureWorks": "FeatureWorks",
    "Hole Wizard": "Hole Wizard / Toolbox",
    "SolidWorks Toolbox": "Toolbox",
    "SolidWorks Toolbox Browser": "Toolbox - Browser",
    "Search": "Search",
    "Collab": "Collaboration",
    "ImportSettings": "Import",
    "Export Settings": "Export",
    "IgesSettings": "Export - IGES",
    "ByMeExport": "Export - 3DEXPERIENCE",
    "SheetMetal": "Sheet Metal",
    "Weldments": "Weldments",
    "Routing": "Routing",
    "Simulation": "Simulation",
    "Simulation Pro Premium": "Simulation - Professional",
    "Simulations Results": "Simulation - Results",
    "Costing Options": "Costing",
    "Sustainability": "Sustainability",
    "eDrawings": "eDrawings",
    "LineFont": "Line Font",
    "LineFontWeight": "Line Font Weight",
    "Crosshatch": "Crosshatch",
    "Material": "Material",
    "Textures": "Textures",
    "Feature Colors": "Feature Colors",
    "PlasticsMode": "Plastics",
    "PhotoView": "PhotoView",
    "Animator": "Animator",
    "Ink Markup": "Ink Markup",
    "Pen Sketch": "Pen Sketch",
    "Quick View": "Quick View",
    "ContentManager": "File Locations - Design Library",
    "File Utilities": "File Utilities",
    "Utilities": "Utilities",
    "SW on ACIS": "Import - ACIS",
    "SW Event Log": "Event log",
    "Customization": "Customization",
    "Menu Customizations": "Menus and toolbars",
    "Toolbars": "Toolbars",
    "User Interface": "User interface",
    "MainFrm": "Window layout",
    "DockingPaneLayouts": "Docking layout",
    "Recent File List": "Recent files",
    "Recent Folder List": "Recent folders",
    "Recent Macro File List": "Recent macros",
    "Pinned File List": "Pinned files",
    "Licenses": "Licenses",
    "Security": "Security",
    "Diagnostics": "Diagnostics",
    "Startup": "Startup",
    "AddInsStartup": "Add-in startup",
    "IM": "Instant messaging",
    "Setup": "Installation",
    "User Defined Macros": "Macros",
    "Spelling Settings": "Spelling",
    "DesignCheck": "Design Checker",
    "Defeature": "Defeature",
    "Direct Edit": "Direct edit",
    "Convert view to sketch": "Convert view to sketch",
    "Compression": "Compression",
    "AutoFix": "AutoFix",
    "GhostMissingRefs": "Missing references",
    "Regeneration": "Regeneration",
    "SolidWorks Journal": "Journal",
    "PDMWorks Workgroup": "PDMWorks Workgroup",
}

#: Pseudo section for values stored directly on the version key (normally empty)
ROOT_SECTION = "(root)"
GROUP_LABELS[ROOT_SECTION] = "General (version root)"

#: PC-specific sections that are excluded from backups by default
VOLATILE_KEYS = frozenset(
    {
        "Recent File List",
        "Recent Folder List",
        "Recent Macro File List",
        "SW Event Log",
        "Licenses",
        "Security",
        "Diagnostics",
        "IM",
        "AddInsStartup",
        "Startup",
        "MainFrm",
        "DockingPaneLayouts",
    }
)

EXCLUDE_LEGEND = (
    "Recent file/folder lists, licenses, security, diagnostics, startup entries, window placement"
)


@dataclass(frozen=True, slots=True)
class OptionGroup:
    """One system-option section."""

    name: str
    label: str
    key: str
    values: int


def version_root(version: int) -> str:
    """Registry path of the version node that holds the system options."""
    return registry.key_path(version)


def label_of(name: str) -> str:
    return GROUP_LABELS.get(name, name)


_VERSION_SEGMENT_RE = re.compile(r"^SOLIDWORKS\s+(?P<year>\d{4})$", re.IGNORECASE)


def version_of(path: str) -> int | None:
    """Year of the ``SOLIDWORKS <year>`` node contained in a registry path."""
    for segment in path.split("\\"):
        match = _VERSION_SEGMENT_RE.match(segment.strip())
        if match:
            return int(match["year"])
    return None


def version_of_key(key_path: str) -> int | None:
    """Year of a ``...\\SOLIDWORKS <year>`` key (any position)."""
    return version_of(key_path)


def section_name(path: str) -> str | None:
    """Section name (first node under its version key) of a registry path."""
    ring = version_of(path)
    if ring is None:
        return None
    root = version_root(ring)
    if path == root:
        return ROOT_SECTION
    prefix = root + "\\"
    if not path.startswith(prefix):
        return None
    remainder = path[len(prefix) :]
    if not remainder:
        return ROOT_SECTION
    return remainder.split("\\")[0]


def section_of(path: str, version: int | None) -> str | None:
    """Section name when ``path`` belongs to ``version`` (else ``None``)."""
    if not version or version_of(path) != version:
        return None
    return section_name(path)


def live_versions() -> list[int]:
    """SOLIDWORKS versions that have a settings tree for the current user."""
    return registry.list_versions()


def tree_versions(tree: dict) -> list[int]:
    """SOLIDWORKS versions contained in a backup tree."""
    node = _find_node(tree, registry.SW_ROOT) or tree
    years: set[int] = set()
    for name in node.get("keys", {}):
        year = registry.parse_version_key(name)
        if year is not None:
            years.add(year)
    return sorted(years)


def count_values(path: str, hive=None) -> int:
    """Number of values in a key and all of its sub-keys."""
    total = len(registry.dump_values(path, hive))
    for sub in registry.read_subkeys(path, hive):
        total += count_values(registry.join_path(path, sub), hive)
    return total


def live_groups(version: int) -> list[OptionGroup]:
    """Read the current PC's option sections and their value counts."""
    groups: list[OptionGroup] = []
    root_key = version_root(version)
    root_values = len(registry.dump_values(root_key))
    if root_values:
        groups.append(OptionGroup(ROOT_SECTION, label_of(ROOT_SECTION), root_key, root_values))
    for name in registry.read_subkeys(root_key):
        key = registry.join_path(root_key, name)
        groups.append(OptionGroup(name, label_of(name), key, count_values(key)))
    return sorted(groups, key=lambda group: (-group.values, group.name))


def _find_node(tree: dict, path: str) -> dict | None:
    if tree.get("path") == path:
        return tree
    for child in tree.get("keys", {}).values():
        found = _find_node(child, path)
        if found is not None:
            return found
    return None


def tree_groups(tree: dict, version: int) -> list[OptionGroup]:
    """Option sections contained in a backup tree (empty sections included)."""
    root = version_root(version)
    node = _find_node(tree, root)
    if node is None:
        return []
    counts: dict[str, int] = {}
    if node.get("values"):
        counts[ROOT_SECTION] = len(node["values"])
    for name, child in node.get("keys", {}).items():
        counts[name] = sum(len(values) for _path, values in registry.iter_tree(child))
    groups = [
        OptionGroup(name, label_of(name), registry.join_path(root, name), values)
        for name, values in counts.items()
    ]
    return sorted(groups, key=lambda group: (-group.values, group.name))


def summary(groups: list[OptionGroup]) -> tuple[int, int]:
    """``(number of sections, number of values)``."""
    return len(groups), sum(group.values for group in groups)


def is_excluded_section(name: str) -> bool:
    """Whether this section is PC-specific and skipped by default."""
    return name in VOLATILE_KEYS


def split_groups(groups: list[OptionGroup]) -> tuple[list[OptionGroup], list[OptionGroup]]:
    """Split into ``(sections covered by a default backup, PC-specific sections)``."""
    covered = [group for group in groups if not is_excluded_section(group.name)]
    excluded = [group for group in groups if is_excluded_section(group.name)]
    return covered, excluded


def is_option_path(path: str, version: int | None = None) -> bool:
    """Whether a registry path belongs to a system-option tree.

    ``version`` is accepted for backwards compatibility; when omitted (or
    ``None``) every ``SOLIDWORKS <year>`` subtree counts, which is what a PC
    with several accumulated versions needs.
    """
    found = version_of(path)
    if found is None:
        return False
    return version is None or found == version


def plan_groups(plan, version: int | None = None) -> dict[str, dict[str, int]]:
    """Count add/change/same operations per option section within a restore plan.

    ``version=None`` aggregates every ``SOLIDWORKS <year>`` subtree.
    """
    stats: dict[str, dict[str, int]] = {}
    for op in plan.ops:
        section = section_of(op.key, version) if version is not None else section_name(op.key)
        if section is None:
            continue
        bucket = stats.setdefault(section, {"create": 0, "update": 0, "same": 0})
        bucket[op.kind] = bucket.get(op.kind, 0) + 1
    return stats


def plan_versions(plan) -> dict[int, dict[str, int]]:
    """Count operations per SOLIDWORKS version (for multi-version backups)."""
    stats: dict[int, dict[str, int]] = {}
    for op in plan.ops:
        year = version_of(op.key)
        if year is None:
            continue
        bucket = stats.setdefault(year, {"create": 0, "update": 0, "same": 0})
        bucket[op.kind] = bucket.get(op.kind, 0) + 1
    return stats
