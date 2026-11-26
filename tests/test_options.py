"""System option inventory tests."""

from __future__ import annotations

from Solidworks import options, restore
from Solidworks.restore import Op, Plan


def test_section_and_label_mapping() -> None:
    root = options.version_root(2026)
    assert options.section_of(root + r"\General", 2026) == "General"
    assert options.section_of(root + r"\General\Sub", 2026) == "General"
    assert options.section_of(root, 2026) == options.ROOT_SECTION
    assert options.section_of(r"Software\SolidWorks\AllowList", 2026) is None
    assert options.label_of("ExtReferences") == "External References"
    assert options.label_of("Unknown Section") == "Unknown Section"


def test_version_of_and_tree_versions() -> None:
    assert options.version_of(r"Software\SolidWorks\SOLIDWORKS 2025\Drawings") == 2025
    assert options.version_of(r"Software\SolidWorks\AllowList") is None
    root = options.version_root(2026)
    tree = {
        "path": r"Software\SolidWorks",
        "values": {},
        "keys": {
            "SOLIDWORKS 2025": {
                "path": r"Software\SolidWorks\SOLIDWORKS 2025",
                "values": {},
                "keys": {},
            },
            "SOLIDWORKS 2026": {"path": root, "values": {}, "keys": {}},
            "AllowList": {"path": r"Software\SolidWorks\AllowList", "values": {}, "keys": {}},
        },
    }
    assert options.tree_versions(tree) == [2025, 2026]


def test_is_option_path() -> None:
    root = options.version_root(2026)
    assert options.is_option_path(root + r"\Drawings") is True
    assert options.is_option_path(root + r"\Drawings", 2026) is True
    assert options.is_option_path(r"Software\SolidWorks\SOLIDWORKS 2025\Drawings") is True
    assert options.is_option_path(r"Software\SolidWorks\SOLIDWORKS 2025\Drawings", 2026) is False
    assert options.is_option_path(r"Software\SolidWorks\AllowList") is False


def test_tree_groups_counts_sections() -> None:
    root = options.version_root(2026)
    tree = {
        "path": r"Software\SolidWorks",
        "values": {},
        "keys": {
            "SOLIDWORKS 2026": {
                "path": root,
                "values": {},
                "keys": {
                    "General": {
                        "path": root + r"\General",
                        "values": {
                            "a": {"type": "REG_DWORD", "data": 1},
                            "b": {"type": "REG_DWORD", "data": 2},
                        },
                        "keys": {
                            "Nested": {
                                "path": root + r"\General\Nested",
                                "values": {"c": {"type": "REG_SZ", "data": "x"}},
                                "keys": {},
                            }
                        },
                    },
                    "Drawings": {
                        "path": root + r"\Drawings",
                        "values": {"d": {"type": "REG_DWORD", "data": 3}},
                        "keys": {},
                    },
                },
            },
            "AllowList": {
                "path": r"Software\SolidWorks\AllowList",
                "values": {"e": {"type": "REG_SZ", "data": "y"}},
                "keys": {},
            },
        },
    }
    groups = {group.name: group for group in options.tree_groups(tree, 2026)}
    assert groups["General"].values == 3  # nested values count too
    assert groups["Drawings"].values == 1
    assert "AllowList" not in groups
    assert options.summary(list(groups.values())) == (2, 4)


def test_plan_groups_classifies_operations() -> None:
    root = options.version_root(2026)
    plan = Plan(
        source_version=2026,
        target_version=2026,
        ops=[
            Op(root + r"\General", "a", "REG_DWORD", 1, None, "create"),
            Op(root + r"\General", "b", "REG_DWORD", 2, 1, "update"),
            Op(root + r"\Drawings", "c", "REG_DWORD", 3, 3, "same"),
            Op(r"Software\SolidWorks\AllowList", "d", "REG_SZ", "x", None, "create"),
        ],
    )
    stats = options.plan_groups(plan, 2026)
    assert stats["General"] == {"create": 1, "update": 1, "same": 0}
    assert stats["Drawings"] == {"create": 0, "update": 0, "same": 1}
    assert "AllowList" not in stats


def test_scope_constants_are_distinct() -> None:
    assert restore.SCOPE_ALL != restore.SCOPE_OPTIONS
