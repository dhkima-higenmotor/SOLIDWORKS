"""Path remapping tests."""

from __future__ import annotations

from pathlib import Path

from Solidworks.environment import Environment
from Solidworks.remap import PathRule, Remapper, build_rules, looks_absolute


def make_env(
    repo: str, programdata: str = r"C:\ProgramData\SolidWorks", year: int = 2026
) -> Environment:
    return Environment(
        hostname="PC",
        user="user",
        user_home=Path(r"C:\Users\user"),
        repo_root=Path(repo),
        programdata=Path(programdata),
        sw_version=year,
        sw_install=Path(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS"),
        platform="Windows",
        python="3.12",
    )


def test_looks_absolute() -> None:
    assert looks_absolute(r"D:\github\SOLIDWORKS")
    assert looks_absolute("%ProgramData%\\SolidWorks") is False
    assert looks_absolute(r"\\server\share\folder")
    assert looks_absolute("templates") is False
    assert looks_absolute("") is False


def test_build_rules_maps_known_roots() -> None:
    source = make_env(r"D:\github\SOLIDWORKS")
    target = make_env(r"C:\work\SW")
    rules = {rule.kind: rule for rule in build_rules(source, target)}
    assert rules["repo"].target == r"C:\work\SW"
    assert rules["install"].source == r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS"
    assert rules["home"].target == r"C:\Users\user"
    # Identical values are inactive (shown as unchanged)
    assert rules["install"].active is False


def test_build_rules_skips_unknown_target() -> None:
    source = make_env(r"D:\github\SOLIDWORKS")
    target = Environment(
        hostname="PC",
        user="user",
        user_home=Path(r"C:\Users\user"),
        repo_root=Path(r"C:\work\SW"),
        programdata=Path(r"C:\ProgramData\SolidWorks"),
        sw_version=2026,
        sw_install=None,
        platform="Windows",
        python="3.12",
    )
    kinds = [rule.kind for rule in build_rules(source, target)]
    assert "install" not in kinds
    assert "repo" in kinds


def test_rewrite_repo_prefix_in_list() -> None:
    source = make_env(r"D:\github\SOLIDWORKS")
    target = make_env(r"C:\work\SW")
    remapper = Remapper(build_rules(source, target))
    result = remapper.rewrite(
        r"D:\github\SOLIDWORKS\templates;C:\ProgramData\SolidWorks\SOLIDWORKS 2026\templates"
    )
    assert result.changed
    assert result.text.startswith(r"C:\work\SW\templates;")
    assert result.text.endswith(r"C:\ProgramData\SolidWorks\SOLIDWORKS 2026\templates")


def test_rewrite_substitutes_version_segment() -> None:
    source = make_env(r"D:\github\SOLIDWORKS", year=2026)
    target = make_env(r"C:\work\SW", year=2025)
    remapper = Remapper(build_rules(source, target), 2026, 2025)
    result = remapper.rewrite(r"C:\ProgramData\SolidWorks\SOLIDWORKS 2026\Design Library")
    assert result.text == r"C:\ProgramData\SolidWorks\SOLIDWORKS 2025\Design Library"


def test_rewrite_maps_user_home() -> None:
    source = make_env(r"D:\github\SOLIDWORKS")
    target = Environment(
        hostname="PC",
        user="kim",
        user_home=Path(r"C:\Users\kim"),
        repo_root=Path(r"C:\work\SW"),
        programdata=Path(r"C:\ProgramData\SolidWorks"),
        sw_version=2026,
        sw_install=Path(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS"),
        platform="Windows",
        python="3.12",
    )
    result = Remapper(build_rules(source, target)).rewrite(r"C:\Users\user\AppData\Roaming")
    assert result.text == r"C:\Users\kim\AppData\Roaming"


def test_rewrite_flags_unknown_absolute_path() -> None:
    source = make_env(r"D:\github\SOLIDWORKS")
    target = make_env(r"C:\work\SW")
    result = Remapper(build_rules(source, target)).rewrite(r"Z:\nowhere\missing\folder")
    assert result.text == r"Z:\nowhere\missing\folder"
    assert result.unresolved == (r"Z:\nowhere\missing\folder",)


def test_rewrite_leaves_non_paths_alone() -> None:
    remapper = Remapper([PathRule("repo", "Repository", r"D:\github\SOLIDWORKS", r"C:\work\SW")])
    for text in ("1", "0", "", "*", "mm", "%ProgramData%\\SolidWorks"):
        result = remapper.rewrite(text)
        assert result.text == text
        assert result.changed is False
        assert result.unresolved == ()


def test_rewrite_is_case_insensitive() -> None:
    remapper = Remapper([PathRule("repo", "Repository", r"D:\github\SOLIDWORKS", r"C:\work\SW")])
    result = remapper.rewrite(r"d:\GITHUB\solidworks\LIB")
    assert result.text == r"C:\work\SW\LIB"
