"""Add Fonts tests (the real user font folder is never touched)."""

from __future__ import annotations

from pathlib import Path

import pytest

from Solidworks import fonts
from Solidworks.paths import RepoLayout


def write(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def make_source(tmp_path: Path) -> Path:
    source = tmp_path / "src"
    source.mkdir()
    write(source / "alpha.ttf", b"alpha")
    write(source / "beta.otf", b"beta")
    return source


def test_read_font_names_from_repository_font() -> None:
    root = RepoLayout.discover().fonts_truetype
    path = root / "NotoSansKR-Regular.otf"
    if not path.is_file():
        pytest.skip("repository font not available")
    assert fonts.read_font_names(path) == ("Noto Sans KR", "Regular")
    assert fonts.display_name("Noto Sans KR", "Regular") == "Noto Sans KR"
    assert fonts.display_name("Noto Sans KR", "Thin") == "Noto Sans KR Thin"


def test_read_font_names_from_collection() -> None:
    path = RepoLayout.discover().fonts_truetype / "simsun.ttc"
    if not path.is_file():
        pytest.skip("repository font collection not available")
    assert fonts.read_font_names(path) == ("SimSun", "Regular")


def test_registry_value_name_uses_kind() -> None:
    assert (
        fonts.registry_value_name("Noto Sans KR", "Thin", "OpenType")
        == "Noto Sans KR Thin (OpenType)"
    )
    assert fonts.font_kind(Path("x.otf")) == "OpenType"
    assert fonts.font_kind(Path("x.TTC")) == "TrueType"


def test_user_font_dir_is_below_local_appdata() -> None:
    parts = [part.casefold() for part in fonts.user_font_dir().parts]
    assert parts[-3:] == ["microsoft", "windows", "fonts"]


def test_plan_lists_missing_fonts(tmp_path: Path) -> None:
    source = make_source(tmp_path)
    plan = fonts.build_plan(source, tmp_path / "fonts", register=False)

    assert [status.font.name for status in plan.statuses] == ["alpha.ttf", "beta.otf"]
    assert [status.font.name for status in plan.to_copy] == ["alpha.ttf", "beta.otf"]
    assert plan.copy_bytes == len(b"alpha") + len(b"beta")
    assert plan.to_register == []


def test_plan_reuses_identical_file_under_another_name(tmp_path: Path) -> None:
    source = make_source(tmp_path)
    destination = tmp_path / "fonts"
    write(destination / "renamed.ttf", b"alpha")

    plan = fonts.build_plan(source, destination, register=False)
    alpha = next(item for item in plan.statuses if item.font.name == "alpha.ttf")
    beta = next(item for item in plan.statuses if item.font.name == "beta.otf")

    assert alpha.copy is False
    assert alpha.target == destination / "renamed.ttf"
    assert beta.copy is True


def test_plan_picks_a_free_name_for_a_different_file(tmp_path: Path) -> None:
    source = make_source(tmp_path)
    destination = tmp_path / "fonts"
    write(destination / "beta.otf", b"an older beta")

    plan = fonts.build_plan(source, destination, register=False)
    beta = next(item for item in plan.statuses if item.font.name == "beta.otf")
    assert beta.target == destination / "beta_1.otf"


def test_registry_actions(tmp_path: Path) -> None:
    source = make_source(tmp_path)
    destination = tmp_path / "fonts"
    write(destination / "alpha.ttf", b"alpha")
    write(destination / "other.ttf", b"other")

    same = fonts.build_plan(
        source,
        destination,
        user_fonts={"alpha (TrueType)": str(destination / "alpha.ttf")},
        system_font_names=set(),
    )
    alpha = next(item for item in same.statuses if item.font.name == "alpha.ttf")
    assert alpha.registry_action == "registered"

    elsewhere = fonts.build_plan(
        source,
        destination,
        user_fonts={"alpha (TrueType)": str(destination / "other.ttf")},
        system_font_names=set(),
    )
    assert elsewhere.statuses[0].registry_action == "elsewhere"

    broken = fonts.build_plan(
        source,
        destination,
        user_fonts={"alpha (TrueType)": str(destination / "missing.ttf")},
        system_font_names=set(),
    )
    assert broken.statuses[0].registry_action == "register"

    system = fonts.build_plan(
        source,
        destination,
        user_fonts={},
        system_font_names={"Alpha (TrueType)"},
    )
    assert system.statuses[0].registry_action == "elsewhere"
    assert system.statuses[0].copy is False

    collection = fonts.build_plan(
        source,
        destination,
        user_fonts={},
        system_font_names={"Alpha & Beta (TrueType)"},
    )
    assert collection.statuses[0].registry_action == "elsewhere"
    assert collection.statuses[0].copy is False


def test_elsewhere_fonts_are_not_copied_or_loaded_into_gdi(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = make_source(tmp_path)
    destination = tmp_path / "fonts"
    plan = fonts.build_plan(
        source,
        destination,
        user_fonts={},
        system_font_names={"alpha (TrueType)"},
    )
    alpha = next(item for item in plan.statuses if item.font.name == "alpha.ttf")
    beta = next(item for item in plan.statuses if item.font.name == "beta.otf")
    assert alpha.registry_action == "elsewhere"
    assert alpha.copy is False
    assert beta.registry_action == "register"
    assert beta.copy is True

    notified: list[Path] = []
    registered: list[tuple[str, Path]] = []
    monkeypatch.setattr(
        fonts, "write_registry", lambda name, path: registered.append((name, Path(path)))
    )
    monkeypatch.setattr(fonts, "notify_font_change", lambda paths: notified.extend(paths))

    report = fonts.execute(plan)
    assert report.ok
    assert not (destination / "alpha.ttf").exists()
    assert (destination / "beta.otf").is_file()
    assert registered == [("beta (OpenType)", destination / "beta.otf")]
    assert notified == [destination / "beta.otf"]


def _make_minimal_sfnt(family: str, style: str = "Regular", *, variable: bool = False) -> bytes:
    """Build a minimal valid SFNT header + ``name`` table (+ optional ``fvar`` table)."""
    import struct

    strings = [(1, family), (2, style)]
    if style != "Regular":
        strings.append((16, family))
        strings.append((17, style))
    encoded = [(nid, text.encode("utf-16-be")) for nid, text in strings]
    str_offset = 6 + len(encoded) * 12
    records = bytearray(struct.pack(">HHH", 0, len(encoded), str_offset))
    blob = bytearray()
    for nid, data in encoded:
        records.extend(struct.pack(">HHHHHH", 3, 1, 0x0409, nid, len(data), len(blob)))
        blob.extend(data)
    name_table = bytes(records + blob)

    tables: list[tuple[bytes, bytes]] = [(b"name", name_table)]
    if variable:
        tables.append((b"fvar", b"\x00" * 16))
    tables.sort(key=lambda item: item[0])

    header = bytearray(struct.pack(">4sHHHH", b"\x00\x01\x00\x00", len(tables), 16, 0, 0))
    offset = 12 + len(tables) * 16
    body = bytearray()
    for tag, content in tables:
        header.extend(struct.pack(">4sIII", tag, 0, offset, len(content)))
        body.extend(content)
        offset += len(content)
    return bytes(header + body)


def test_installed_variable_font_skips_static_weights_of_same_family(tmp_path: Path) -> None:
    source = tmp_path / "src"
    source.mkdir()
    write(source / "NotoSansKR-Regular.otf", _make_minimal_sfnt("Noto Sans KR", "Regular"))
    write(source / "NotoSansKR-Bold.otf", _make_minimal_sfnt("Noto Sans KR", "Bold"))
    write(source / "NotoSansKR-Medium.otf", _make_minimal_sfnt("Noto Sans KR Medium", "Regular"))
    write(source / "NotoSerifKR-Regular.otf", _make_minimal_sfnt("Noto Serif KR", "Regular"))

    sys_dir = tmp_path / "win_fonts"
    vf_path = write(
        sys_dir / "NotoSansKR-VF.ttf",
        _make_minimal_sfnt("Noto Sans KR", "Regular", variable=True),
    )
    assert fonts.is_variable_font(vf_path) is True
    assert fonts.is_variable_font(source / "NotoSansKR-Regular.otf") is False

    plan = fonts.build_plan(
        source,
        tmp_path / "user_fonts",
        user_fonts={},
        system_fonts={"Noto Sans KR (TrueType)": str(vf_path)},
    )
    by_name = {status.font.name: status for status in plan.statuses}
    for static_name in ("NotoSansKR-Regular.otf", "NotoSansKR-Bold.otf", "NotoSansKR-Medium.otf"):
        assert by_name[static_name].registry_action == "elsewhere"
        assert by_name[static_name].copy is False

    # Unrelated family is still installed normally.
    assert by_name["NotoSerifKR-Regular.otf"].registry_action == "register"
    assert by_name["NotoSerifKR-Regular.otf"].copy is True


def test_execute_copies_only_missing_files(tmp_path: Path) -> None:
    source = make_source(tmp_path)
    destination = tmp_path / "fonts"
    write(destination / "alpha.ttf", b"alpha")
    plan = fonts.build_plan(source, destination, register=False)

    report = fonts.execute(plan)

    assert report.ok
    assert [item.font.name for item in report.copied] == ["beta.otf"]
    assert [item.font.name for item in report.skipped] == ["alpha.ttf"]
    assert (destination / "beta.otf").read_bytes() == b"beta"
    assert (destination / "alpha.ttf").read_bytes() == b"alpha"


def test_second_run_copies_nothing(tmp_path: Path) -> None:
    source = make_source(tmp_path)
    destination = tmp_path / "fonts"
    fonts.execute(fonts.build_plan(source, destination, register=False))

    plan = fonts.build_plan(source, destination, register=False)
    assert plan.to_copy == []
    assert len(plan.present) == 2
