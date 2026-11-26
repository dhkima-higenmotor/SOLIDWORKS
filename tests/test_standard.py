"""Standard definition capture / render / apply tests."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from Solidworks import standard
from Solidworks.paths import RepoLayout
from Solidworks.settings import Standard

SOLIDWORKS_FILE_LOCATIONS = {
    "Document Template Folders": (
        r"{root}\templates;C:\ProgramData\SolidWorks\SOLIDWORKS 2026\templates"
    ),
    "Sheet Format Folders": r"{root}\templates",
    "BOM Template Folders": r"{root}\templates",
    "Custom Property Folders": r"{root}\templates",
    "Revision Table Template Folders": r"{root}\templates",
    "Content Manager Folders": (
        r"{root}\LIB;C:\ProgramData\SolidWorks\SOLIDWORKS 2026\Design Library"
    ),
}

TEMPLATES = {
    "Default Part template": r"{root}\templates\HIGEN_PRT.prtdot",
    "Default Assy template": r"{root}\templates\HIGEN_ASSY.asmdot",
    "Default Draw template": r"{root}\templates\HIGEN_A3.drwdot",
}


def _fake_read_value(path: str, name: str, hive=None) -> str | None:
    root = str(Path(__file__).resolve().parents[1])
    for table in (SOLIDWORKS_FILE_LOCATIONS, TEMPLATES):
        if name in table:
            return table[name].format(root=root)
    return None


@pytest.fixture()
def layout(tmp_path: Path) -> RepoLayout:
    return RepoLayout(tmp_path)


def test_capture_reads_registry_and_keeps_repo_paths_only(
    layout: RepoLayout, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(standard.registry, "read_value", _fake_read_value)
    monkeypatch.setattr(standard, "detect", lambda repo_root=None: _env_stub(layout.root))
    # capture uses the repository's definition only as the list of entries
    source = Standard.load(layout=RepoLayout.discover())
    captured = standard.capture(layout=RepoLayout.discover(), version=2026, source=source)

    library = next(item for item in captured.file_locations if item.id == "design_library")
    assert [str(path) for path in library.paths] == [str(RepoLayout.discover().root / "LIB")]
    assert captured.meta["solidworks"] == "2026"
    assert captured.meta["captured_host"] == "TESTPC"


def test_render_roundtrips_through_toml(layout: RepoLayout) -> None:
    std = Standard(
        name="test-standard",
        description="description",
        file_locations=(
            standard.FileLocation(
                id="design_library",
                label="Design Library",
                key="ExtReferences",
                value_name="Content Manager Folders",
                mode="merge",
                paths=(layout.root / "LIB",),
            ),
        ),
        default_templates=(
            standard.DefaultTemplate(
                id="part",
                label="Part default template",
                key="Document Templates",
                value_name="Default Part template",
                path=layout.root / "templates" / "HIGEN_PRT.prtdot",
            ),
        ),
        meta={"solidworks": "2026"},
    )
    text = standard.render(std, layout)
    data = tomllib.loads(text)
    assert data["profile"]["name"] == "test-standard"
    assert data["file_location"][0]["paths"] == ["LIB"]
    assert data["default_template"][0]["path"] == "templates/HIGEN_PRT.prtdot"

    reloaded = Standard.load(layout=layout)  # bundled definition still loads
    assert reloaded.name


def test_render_keeps_absolute_paths_outside_repo(layout: RepoLayout) -> None:
    outside = Path(r"C:\ProgramData\SolidWorks\templates")
    std = Standard(
        name="x",
        description="",
        file_locations=(
            standard.FileLocation(
                "bom", "BOM Templates", "ExtReferences", "BOM Template Folders", "merge", (outside,)
            ),
        ),
        default_templates=(),
    )
    text = standard.render(std, layout)
    data = tomllib.loads(text)
    assert data["file_location"][0]["paths"] == ["C:\\ProgramData\\SolidWorks\\templates"]


def test_save_writes_file(tmp_path: Path, layout: RepoLayout) -> None:
    std = Standard(name="x", description="", file_locations=(), default_templates=())
    target = tmp_path / "out.toml"
    standard.save(std, target, layout)
    assert target.is_file()


def test_plan_apply_creates_when_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(standard.registry, "read_value", lambda *args, **kwargs: None)
    monkeypatch.setattr(standard.registry, "read_typed_value", lambda *args, **kwargs: None)
    std = Standard.load(layout=RepoLayout.discover())
    plan = standard.plan_apply(std, 2026)
    assert plan.counts()["create"] == len(std.file_locations) + len(std.default_templates)


def test_plan_apply_appends_missing_repo_path(monkeypatch: pytest.MonkeyPatch) -> None:
    repo = RepoLayout.discover().root
    monkeypatch.setattr(
        standard.registry,
        "read_value",
        lambda path, name, hive=None: r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\lang\korean",
    )
    monkeypatch.setattr(standard.registry, "read_typed_value", lambda *a, **k: None)
    std = Standard.load(layout=RepoLayout.discover())
    plan = standard.plan_apply(std, 2026)
    library = next(op for op in plan.ops if op.name == "Content Manager Folders")
    assert library.kind == "update"
    assert str(repo / "LIB") in str(library.new)
    assert library.new.startswith(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\lang\korean;")


def test_plan_apply_detects_identical(monkeypatch: pytest.MonkeyPatch) -> None:
    std = Standard.load(layout=RepoLayout.discover())
    values = {item.value_name: item.expected() for item in std.file_locations}
    values.update({item.value_name: item.expected() for item in std.default_templates})
    monkeypatch.setattr(
        standard.registry, "read_value", lambda path, name, hive=None: values.get(name)
    )
    monkeypatch.setattr(standard.registry, "read_typed_value", lambda *a, **k: None)
    plan = standard.plan_apply(std, 2026)
    assert plan.counts()["update"] == 0
    assert plan.counts()["create"] == 0


def _env_stub(root: Path):
    from Solidworks.environment import Environment

    return Environment(
        hostname="TESTPC",
        user="tester",
        user_home=Path(r"C:\Users\tester"),
        repo_root=root,
        programdata=Path(r"C:\ProgramData\SolidWorks"),
        sw_version=2026,
        sw_install=Path(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS"),
        platform="Windows",
        python="3.12",
    )
