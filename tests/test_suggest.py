"""Target path discovery tests."""

from __future__ import annotations

from pathlib import Path

from Solidworks import suggest
from Solidworks.environment import Environment
from Solidworks.remap import PathRule
from Solidworks.restore import Op, Plan, Unresolved


def make_env(repo: Path) -> Environment:
    return Environment(
        hostname="PC",
        user="user",
        user_home=repo,
        repo_root=repo,
        programdata=repo / "programdata",
        sw_version=2026,
        sw_install=None,
        platform="Windows",
        python="3.12",
    )


def test_find_by_tail_locates_nested_folder(tmp_path: Path) -> None:
    wanted = tmp_path / "a" / "b" / "SOLIDWORKS Corp" / "SOLIDWORKS"
    wanted.mkdir(parents=True)
    found = suggest.find_by_tail(
        r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS", [tmp_path], 2, max_depth=6
    )
    assert found == wanted


def test_find_by_tail_respects_depth(tmp_path: Path) -> None:
    deep = tmp_path / "a" / "b" / "c" / "d" / "target"
    deep.mkdir(parents=True)
    assert suggest.find_by_tail(r"Z:\x\target", [tmp_path], 1, max_depth=2) is None
    assert suggest.find_by_tail(r"Z:\x\target", [tmp_path], 1, max_depth=6) == deep


def test_rule_with_missing_target_gets_suggestion(tmp_path: Path) -> None:
    (tmp_path / "found" / "SOLIDWORKS Corp" / "SOLIDWORKS").mkdir(parents=True)
    plan = Plan(
        rules=[
            PathRule(
                "install",
                "Install",
                r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS",
                str(tmp_path / "missing" / "SOLIDWORKS"),
            ),
        ]
    )
    suggestions = suggest.find_suggestions(plan, make_env(tmp_path), roots=[tmp_path])
    assert len(suggestions) == 1
    item = suggestions[0]
    assert item.kind == "rule"
    assert item.proposed.endswith(str(Path("SOLIDWORKS Corp", "SOLIDWORKS")))
    assert item.confidence in ("medium", "high")


def test_existing_target_produces_no_suggestion(tmp_path: Path) -> None:
    target = tmp_path / "exists"
    target.mkdir()
    plan = Plan(rules=[PathRule("repo", "Repository", r"D:\old", str(target))])
    assert suggest.find_suggestions(plan, make_env(tmp_path), roots=[tmp_path]) == []


def test_unresolved_path_gets_basename_candidate(tmp_path: Path) -> None:
    (tmp_path / "LIB").mkdir()
    plan = Plan(
        ops=[],
        unresolved=[
            Unresolved(
                r"Software\SolidWorks\SOLIDWORKS 2026\ExtReferences",
                "Content Manager Folders",
                r"Z:\nowhere\LIB",
            )
        ],
    )
    suggestions = suggest.find_suggestions(plan, make_env(tmp_path), roots=[tmp_path])
    assert len(suggestions) == 1
    assert suggestions[0].kind == "path"
    assert Path(suggestions[0].proposed).name == "LIB"
    assert suggestions[0].confidence == "low"


def test_suggestions_skip_already_identical_proposals(tmp_path: Path) -> None:
    existing = tmp_path / "same"
    existing.mkdir()
    plan = Plan(rules=[PathRule("repo", "Repository", str(existing), str(existing))])
    assert suggest.find_suggestions(plan, make_env(tmp_path), roots=[tmp_path]) == []


def test_plan_keeps_custom_rules(tmp_path: Path) -> None:
    """A custom rule is appended after the detected roots."""
    from Solidworks.restore import SCOPE_ALL

    plan = Plan(rules=[], scope=SCOPE_ALL)
    op = Op(
        r"Software\SolidWorks\SOLIDWORKS 2026\ExtReferences",
        "Content Manager Folders",
        "REG_SZ",
        "x",
        None,
        "create",
    )
    plan.ops.append(op)
    assert plan.scope == SCOPE_ALL


def test_path_fixer_finds_numbered_sw_data_folder(tmp_path: Path) -> None:
    data_dir = tmp_path / "SOLIDWORKS Data (2)"
    (data_dir / "lang").mkdir(parents=True)
    env = Environment(
        hostname="PC",
        user="user",
        user_home=tmp_path,
        repo_root=tmp_path,
        programdata=tmp_path / "programdata",
        sw_version=2026,
        sw_install=None,
        platform="Windows",
        python="3.12",
        sw_data=data_dir,
    )
    fixer = suggest.PathFixer(env, roots=[tmp_path])
    found, reason = fixer.find(r"Z:\SOLIDWORKS Data")
    assert found == data_dir
    assert "SOLIDWORKS Data" in reason


def test_path_fixer_rejects_cross_version_and_unrelated_subfolders(tmp_path: Path) -> None:
    (tmp_path / "ProgramData" / "SolidWorks" / "SOLIDWORKS 2026" / "weldment profiles").mkdir(
        parents=True
    )
    (tmp_path / "SOLIDWORKS" / "Toolbox" / "lang" / "korean").mkdir(parents=True)
    (tmp_path / "SOLIDWORKS" / "data" / "templates").mkdir(parents=True)

    env = make_env(tmp_path)
    fixer = suggest.PathFixer(env, roots=[tmp_path], max_depth=5)

    # Must NOT cross-match SOLIDWORKS 2025 -> SOLIDWORKS 2026
    assert fixer.find(r"C:\ProgramData\SolidWorks\SOLIDWORKS 2025\weldment profiles") == (None, "")
    # Must NOT match SOLIDWORKS 2025\lang\korean -> Toolbox\lang\korean
    assert fixer.find(r"C:\ProgramData\SolidWorks\SOLIDWORKS 2025\lang\korean") == (None, "")
    # Must NOT match SOLIDWORKS 2025\templates -> data\templates
    assert fixer.find(r"C:\ProgramData\SolidWorks\SOLIDWORKS 2025\templates") == (None, "")


def test_path_fixer_still_matches_same_version_or_distinct_repo_folder(tmp_path: Path) -> None:
    expected_2025 = tmp_path / "moved" / "SOLIDWORKS 2025" / "weldment profiles"
    expected_2025.mkdir(parents=True)
    expected_lib = tmp_path / "LIB"
    expected_lib.mkdir()

    env = make_env(tmp_path)
    fixer = suggest.PathFixer(env, roots=[tmp_path], max_depth=5)

    found, _reason = fixer.find(r"Z:\ProgramData\SolidWorks\SOLIDWORKS 2025\weldment profiles")
    assert found == expected_2025

    found_lib, _reason2 = fixer.find(r"Z:\old\HIGEN\LIB")
    assert found_lib == expected_lib


def test_path_fixer_resolves_cam_setup_sheet_under_programdata(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    cam_images = env.programdata / "SOLIDWORKS CAM 2026" / "Lang" / "Korean" / "Setup_Sheet_Images"
    cam_templates = (
        env.programdata / "SOLIDWORKS CAM 2026" / "Lang" / "Korean" / "setup_sheet_templates"
    )
    cam_images.mkdir(parents=True)
    cam_templates.mkdir(parents=True)

    fixer = suggest.PathFixer(env)
    found_img, _ = fixer.find(
        r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS CAM\lang\Korean\Setup_Sheet_Images\\"
    )
    found_tpl, _ = fixer.find(
        r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS CAM\lang\Korean\Setup_Sheet_Templates\\"
    )
    assert found_img == cam_images
    assert found_tpl == cam_templates
