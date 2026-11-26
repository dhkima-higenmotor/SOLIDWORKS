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


def test_build_rules_maps_sw_data() -> None:
    source = Environment(
        hostname="OLD",
        user="user",
        user_home=Path(r"C:\Users\user"),
        repo_root=Path(r"D:\github\SOLIDWORKS"),
        programdata=Path(r"C:\ProgramData\SolidWorks"),
        sw_version=2026,
        sw_install=Path(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS"),
        platform="Windows",
        python="3.12",
        sw_data=Path(r"C:\SOLIDWORKS Data"),
    )
    target = Environment(
        hostname="NEW",
        user="user",
        user_home=Path(r"C:\Users\user"),
        repo_root=Path(r"D:\github\SOLIDWORKS"),
        programdata=Path(r"C:\ProgramData\SolidWorks"),
        sw_version=2026,
        sw_install=Path(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS"),
        platform="Windows",
        python="3.12",
        sw_data=Path(r"D:\SOLIDWORKS Data (2)"),
    )
    rules = {rule.kind: rule for rule in build_rules(source, target)}
    assert rules["sw_data"].active is True
    remapper = Remapper(list(rules.values()))
    assert remapper.rewrite("C:\\SOLIDWORKS Data\\").text == "D:\\SOLIDWORKS Data (2)\\"
    assert remapper.rewrite(r"C:\SOLIDWORKS Data").text == r"D:\SOLIDWORKS Data (2)"


def test_build_rules_maps_sibling_install_root() -> None:
    source = make_env(r"D:\github\SOLIDWORKS")
    target = Environment(
        hostname="NEW",
        user="user",
        user_home=Path(r"C:\Users\user"),
        repo_root=Path(r"E:\work\SW"),
        programdata=Path(r"C:\ProgramData\SolidWorks"),
        sw_version=2026,
        sw_install=Path(r"D:\Apps\SOLIDWORKS Corp\SOLIDWORKS"),
        platform="Windows",
        python="3.12",
    )
    rules = build_rules(source, target)
    assert any(rule.kind == "install_root" and rule.active for rule in rules)
    remapper = Remapper(rules)
    result = remapper.rewrite(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS CAM\lang\Korean")
    assert result.text == r"D:\Apps\SOLIDWORKS Corp\SOLIDWORKS CAM\lang\Korean"
    assert result.unresolved == ()


def test_rewrite_placeholder_is_not_unresolved() -> None:
    source = make_env(r"D:\github\SOLIDWORKS", year=2026)
    target = make_env(r"C:\work\SW", year=2025)
    remapper = Remapper(build_rules(source, target), 2026, 2025)
    result = remapper.rewrite(r"C:\Users\CURRENT_USER\AppData\Roaming\SolidWorks\SOLIDWORKS 2026")
    assert result.text == r"C:\Users\CURRENT_USER\AppData\Roaming\SolidWorks\SOLIDWORKS 2025"
    assert result.unresolved == ()
    assert result.missing == ()


def test_rewrite_updates_exact_version_string_only() -> None:
    remapper = Remapper([], 2026, 2025)
    assert remapper.rewrite("SOLIDWORKS 2026").text == "SOLIDWORKS 2025"
    assert remapper.rewrite("2026-11-17 22:10:35").text == "2026-11-17 22:10:35"


def test_rewrite_falls_back_to_installed_language_folder(tmp_path: Path) -> None:
    install_dir = tmp_path / "SOLIDWORKS"
    en_sheet = install_dir / "lang" / "english" / "sheetformat"
    en_sheet.mkdir(parents=True)

    remapper = Remapper(
        [
            PathRule(
                "install",
                "SOLIDWORKS install",
                r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS",
                str(install_dir),
            )
        ]
    )
    result = remapper.rewrite(
        r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\lang\korean\sheetformat"
    )
    assert result.text == str(en_sheet)
    assert result.missing == ()
    assert result.unresolved == ()


def test_rewrite_keeps_language_when_korean_is_installed(tmp_path: Path) -> None:
    install_dir = tmp_path / "SOLIDWORKS"
    kr_dir = install_dir / "lang" / "korean"
    en_dir = install_dir / "lang" / "english"
    kr_dir.mkdir(parents=True)
    en_dir.mkdir(parents=True)

    remapper = Remapper(
        [
            PathRule(
                "install",
                "SOLIDWORKS install",
                r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS",
                str(install_dir),
            )
        ]
    )
    result = remapper.rewrite(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\lang\korean")
    assert result.text == str(kr_dir)


def test_rewrite_falls_back_to_sole_non_english_language(tmp_path: Path) -> None:
    install_dir = tmp_path / "SOLIDWORKS"
    jp_dir = install_dir / "lang" / "japanese"
    jp_dir.mkdir(parents=True)

    remapper = Remapper(
        [
            PathRule(
                "install",
                "SOLIDWORKS install",
                r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS",
                str(install_dir),
            )
        ]
    )
    result = remapper.rewrite(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\lang\korean")
    assert result.text == str(jp_dir)


def test_rewrite_handles_star_delimited_paths() -> None:
    remapper = Remapper(
        [
            PathRule(
                "install",
                "SOLIDWORKS install",
                r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS",
                r"D:\SW\SOLIDWORKS",
            )
        ]
    )
    raw = (
        r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\DsgnChk\Data\ANSI.swstd*"
        r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\DsgnChk\Data\ISO.swstd"
    )
    result = remapper.rewrite(raw)
    assert result.changed is True
    assert result.text == (
        r"D:\SW\SOLIDWORKS\DsgnChk\Data\ANSI.swstd*D:\SW\SOLIDWORKS\DsgnChk\Data\ISO.swstd"
    )


def test_rewrite_substitutes_addin_and_swxauto_years() -> None:
    source = make_env(r"D:\github\SOLIDWORKS", year=2026)
    target = make_env(r"C:\work\SW", year=2025)
    remapper = Remapper(build_rules(source, target), 2026, 2025)

    assert (
        remapper.rewrite(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS CAM 2026\Posts").text
        == r"C:\ProgramData\SolidWorks\SOLIDWORKS CAM 2025\Posts"
    )
    assert (
        remapper.rewrite(
            r"C:\ProgramData\SolidWorks\SOLIDWORKS Inspection 2026 AddIn\Templates"
        ).text
        == r"C:\ProgramData\SolidWorks\SOLIDWORKS Inspection 2025 AddIn\Templates"
    )
    assert (
        remapper.rewrite(r"C:\Users\user\AppData\Local\Temp\SWBackupDirectory\swxauto2026").text
        == r"C:\Users\user\AppData\Local\Temp\SWBackupDirectory\swxauto2025"
    )
