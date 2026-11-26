"""SmartCAD backup / restore tests (the real registry is never written)."""

from __future__ import annotations

from pathlib import Path

import pytest

from Solidworks import registry, smartcad

REGISTRY_KEY = r"Software\SOFTLOID\SmartCAD 2026 Professional x64"

TREE = {
    "path": REGISTRY_KEY,
    "values": {"UILANG": {"type": "REG_SZ", "data": "KOR"}},
    "keys": {
        "Profiles": {
            "path": REGISTRY_KEY + r"\Profiles",
            "values": {"Count": {"type": "REG_DWORD", "data": 2}},
            "keys": {},
        }
    },
}


def make_product(tmp_path: Path, name: str = "SmartCAD 2026 Professional x64") -> smartcad.Product:
    data = tmp_path / "appdata" / name
    (data / "Profiles").mkdir(parents=True)
    (data / "Profiles" / "dhkma.xml").write_text("<Profile/>", encoding="utf-8")
    (data / "dhkma.CUI").write_bytes(b"cui")
    (data / "Spelling").mkdir()
    (data / "Spelling" / "ko_KR.dic").write_bytes(b"dictionary")
    (data / "Backup" / "Daily").mkdir(parents=True)
    (data / "Backup" / "Daily" / "old.CUI").write_bytes(b"internal backup")
    version, edition = smartcad.parse_product_name(name)
    return smartcad.Product(
        name=name,
        version=version,
        edition=edition,
        data_dir=data,
        registry_key=registry.join_path(smartcad.REGISTRY_ROOT, name),
    )


def test_parse_product_name() -> None:
    assert smartcad.parse_product_name("SmartCAD 2026 Professional x64") == (
        2026,
        "Professional x64",
    )
    assert smartcad.parse_product_name("SmartCAD") == (None, "")
    assert smartcad.compact_product_name(2026, "Professional x64") == "SmartCAD2026x64"
    assert smartcad.compact_product_name(None, "") == "SmartCAD"


def test_target_product_prefers_the_backed_up_version(tmp_path: Path) -> None:
    def installed(name: str, version: int) -> smartcad.Product:
        folder = tmp_path / f"install-{version}"
        folder.mkdir()
        (folder / "SmartCAD.exe").write_bytes(b"")
        return smartcad.Product(
            name=name,
            version=version,
            edition="Professional x64",
            data_dir=tmp_path / name,
            registry_key=registry.join_path(smartcad.REGISTRY_ROOT, name),
            install_dir=folder,
        )

    product_2025 = installed("SmartCAD 2025 Professional x64", 2025)
    product_2026 = installed("SmartCAD 2026 Professional x64", 2026)
    backup = smartcad.Backup(
        tmp_path / "backup",
        {
            "product": product_2025.name,
            "version": 2025,
            "edition": "Professional x64",
        },
    )

    selected = smartcad._select_target_product([product_2025, product_2026], backup)
    assert selected is not None
    assert selected.version == 2025


def test_create_writes_manifest_files_and_registry(tmp_path: Path) -> None:
    product = make_product(tmp_path)
    root = tmp_path / "SmartCAD" / "backups"

    created = smartcad.create(root, label="probe", product=product, registry_tree=TREE)

    assert created.path.is_dir()
    assert (created.path / smartcad.MANIFEST_NAME).is_file()
    assert (created.path / smartcad.REGISTRY_NAME).is_file()
    assert created.label == "probe"
    assert created.product == product.name
    assert created.version == 2026
    assert created.file_count == 3
    assert created.value_count == 2
    assert created.byte_count > 0
    assert not (created.path / smartcad.FILES_DIR / "Backup").exists()
    assert (created.path / smartcad.FILES_DIR / "dhkma.CUI").is_file()
    assert created.manifest["environment"]["user_home"]
    assert created.manifest["products"]
    assert created.manifest["install"]["registry_key"].endswith(product.name)


def test_create_never_uses_the_standard_name(tmp_path: Path) -> None:
    product = make_product(tmp_path)
    root = tmp_path / "SmartCAD" / "backups"
    created = smartcad.create(root, product=product, registry_tree=TREE)
    assert created.path.name != smartcad.STANDARD_DIR
    assert created.is_team_standard is False


def test_list_backups_puts_the_team_standard_first(tmp_path: Path) -> None:
    product = make_product(tmp_path)
    root = tmp_path / "SmartCAD" / "backups"
    first = smartcad.create(root, label="first", product=product, registry_tree=TREE)
    second = smartcad.create(root, label="second", product=product, registry_tree=TREE)
    smartcad.promote_standard(first, tmp_path)

    listed = smartcad.list_backups(root)
    assert listed[0].is_team_standard
    assert {item.path.name for item in listed[1:]} == {first.path.name, second.path.name}


def test_promote_standard_replaces_the_previous_one(tmp_path: Path) -> None:
    product = make_product(tmp_path)
    root = tmp_path / "SmartCAD" / "backups"
    first = smartcad.create(root, label="first", product=product, registry_tree=TREE)
    second = smartcad.create(root, label="second", product=product, registry_tree=TREE)

    smartcad.promote_standard(first, tmp_path)
    promoted = smartcad.promote_standard(second, tmp_path)

    assert promoted.path.name == smartcad.STANDARD_DIR
    assert promoted.label == "second"
    assert smartcad.team_standard(root).label == "second"


def test_delete_refuses_the_team_standard(tmp_path: Path) -> None:
    product = make_product(tmp_path)
    root = tmp_path / "SmartCAD" / "backups"
    created = smartcad.create(root, product=product, registry_tree=TREE)
    promoted = smartcad.promote_standard(created, tmp_path)

    with pytest.raises(smartcad.SmartCadError):
        smartcad.delete(promoted)
    assert promoted.path.exists()


def test_load_rejects_a_plain_folder(tmp_path: Path) -> None:
    with pytest.raises(smartcad.SmartCadError):
        smartcad.Backup.load(tmp_path)


def test_plan_restore_maps_to_the_current_product(tmp_path: Path) -> None:
    source_product = make_product(tmp_path, "SmartCAD 2025 Standard x64")
    root = tmp_path / "SmartCAD" / "backups"
    created = smartcad.create(root, label="portable", product=source_product, registry_tree=TREE)

    target_product = smartcad.Product(
        name="SmartCAD 2026 Professional x64",
        version=2026,
        edition="Professional x64",
        data_dir=tmp_path / "target" / "SmartCAD 2026 Professional x64",
        registry_key=REGISTRY_KEY,
    )
    plan = smartcad.plan_restore(
        created, target_product, repo_root=tmp_path, require_installed=False
    )

    assert plan.product is target_product
    assert plan.source_registry_key == source_product.registry_key
    assert plan.value_count == 2
    assert plan.files
    assert plan.rules
    assert all(target.is_relative_to(target_product.data_dir) for _source, target in plan.files)
    assert not plan.empty

    report = smartcad.execute(
        plan, registry_enabled=False, check_running=False, require_installed=False
    )
    assert report.ok
    assert report.files == len(plan.files)
    assert (target_product.data_dir / "dhkma.CUI").read_bytes() == b"cui"


def test_plan_restore_requires_an_installation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    product = make_product(tmp_path)
    created = smartcad.create(
        tmp_path / "SmartCAD" / "backups", product=product, registry_tree=TREE
    )
    monkeypatch.setattr(smartcad, "is_installed", lambda: False)

    with pytest.raises(smartcad.SmartCadNotInstalledError):
        smartcad.plan_restore(created)


def test_remap_text_maps_known_roots_and_keeps_boundaries() -> None:
    rules = [
        smartcad.PathRule(Path(r"C:\Users\old"), Path(r"C:\Users\new")),
        smartcad.PathRule(Path(r"D:\github\SOLIDWORKS"), Path(r"C:\work\SOLIDWORKS")),
    ]
    text = (
        r"C:\Users\old\AppData\Roaming\SOFTLOID\SmartCAD 2026 Professional x64"
        r";D:\github\SOLIDWORKS\templates"
        r";C:\Users\oldman\Documents"
    )
    result = smartcad.remap_text(text, rules)

    assert r"C:\Users\new\AppData\Roaming" in result
    assert r"C:\work\SOLIDWORKS\templates" in result
    assert r"C:\Users\oldman\Documents" in result


def test_build_remap_rules_covers_user_programdata_install_and_repo() -> None:
    source = {
        "user_home": r"C:\Users\old",
        "appdata": r"C:\Users\old\AppData\Roaming",
        "localappdata": r"C:\Users\old\AppData\Local",
        "programdata": r"C:\ProgramData",
        "repo_root": r"D:\github\SOLIDWORKS",
        "user": "old",
        "install_dir": r"C:\Program Files\SOFTLOID\SmartCAD 2026 Professional x64",
        "roaming_dir": r"C:\Users\old\AppData\Roaming\SOFTLOID\SmartCAD 2026 Professional x64",
        "local_dir": r"C:\Users\old\AppData\Local\SOFTLOID\SmartCAD2026x64",
        "programdata_dir": r"C:\ProgramData\SOFTLOID\old\SmartCAD2026x64",
    }
    target_product = smartcad.Product(
        name="SmartCAD 2027 Professional x64",
        version=2027,
        edition="Professional x64",
        data_dir=Path(r"C:\Users\new\AppData\Roaming\SOFTLOID\SmartCAD 2027 Professional x64"),
        registry_key=r"Software\SOFTLOID\SmartCAD 2027 Professional x64",
        local_dir=Path(r"C:\Users\new\AppData\Local\SOFTLOID\SmartCAD2027x64"),
        programdata_dir=Path(r"C:\ProgramData\SOFTLOID\new\SmartCAD2027x64"),
        install_dir=Path(r"C:\Program Files\SOFTLOID\SmartCAD 2027 Professional x64"),
    )
    target = {
        "user_home": r"C:\Users\new",
        "appdata": r"C:\Users\new\AppData\Roaming",
        "localappdata": r"C:\Users\new\AppData\Local",
        "programdata": r"C:\ProgramData",
        "repo_root": r"C:\work\SOLIDWORKS",
        "user": "new",
        "install_dir": str(target_product.install_dir),
        "roaming_dir": str(target_product.data_dir),
        "local_dir": str(target_product.local_dir),
        "programdata_dir": str(target_product.programdata_dir),
    }
    rules = smartcad.build_remap_rules(
        source,
        target,
        [
            {
                "name": "SmartCAD 2026 Professional x64",
                "version": 2026,
                "edition": "Professional x64",
            }
        ],
        target_product,
    )

    text = (
        r"C:\Users\old\Documents\drawing.dwg"
        r";C:\Users\old\Documents\SmartCAD2026x64\AutoSaveDrawing"
        r";C:\ProgramData\SOFTLOID\old\SmartCAD2026x64\Print Styles"
        r";C:\Program Files\SOFTLOID\SmartCAD 2026 Professional x64\Fonts"
        r";D:\github\SOLIDWORKS\Fonts_TrueType"
    )
    result = smartcad.remap_text(text, rules)

    assert r"C:\Users\new\Documents\drawing.dwg" in result
    assert r"C:\Users\new\Documents\SmartCAD2027x64\AutoSaveDrawing" in result
    assert r"C:\ProgramData\SOFTLOID\new\SmartCAD2027x64\Print Styles" in result
    assert r"C:\Program Files\SOFTLOID\SmartCAD 2027 Professional x64\Fonts" in result
    assert r"C:\work\SOLIDWORKS\Fonts_TrueType" in result


def test_remap_text_rewrites_xml_files(tmp_path: Path) -> None:
    path = tmp_path / "profile.xml"
    path.write_text(
        r"<Path>C:\Users\old\AppData\Roaming\SOFTLOID\SmartCAD 2026 Professional x64</Path>",
        encoding="utf-8",
    )
    rules = [
        smartcad.PathRule(
            Path(r"C:\Users\old\AppData\Roaming\SOFTLOID\SmartCAD 2026 Professional x64"),
            Path(r"C:\Users\new\AppData\Roaming\SOFTLOID\SmartCAD 2027 Professional x64"),
        )
    ]
    changed = smartcad._rewrite_text_file(path, smartcad.Remapper(rules))
    content = path.read_text(encoding="utf-8")
    assert changed is True
    assert r"C:\Users\new\AppData\Roaming\SOFTLOID\SmartCAD 2027 Professional x64" in content


def test_remap_registry_path_renames_the_product_key() -> None:
    source = r"Software\SOFTLOID\SmartCAD 2025 Standard x64"
    target = r"Software\SOFTLOID\SmartCAD 2026 Professional x64"
    assert smartcad.remap_registry_path(source, source, target) == target
    assert (
        smartcad.remap_registry_path(source + r"\Profiles\dhkma", source, target)
        == target + r"\Profiles\dhkma"
    )
    assert smartcad.remap_registry_path(r"Software\Other", source, target) == r"Software\Other"


def test_execute_refuses_while_smartcad_is_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    product = make_product(tmp_path)
    created = smartcad.create(
        tmp_path / "SmartCAD" / "backups",
        product=product,
        registry_tree=TREE,
    )
    plan = smartcad.plan_restore(created, product, require_installed=False)
    monkeypatch.setattr(smartcad, "is_running", lambda: True)

    with pytest.raises(smartcad.SmartCadError):
        smartcad.execute(plan, registry_enabled=False, require_installed=False)
