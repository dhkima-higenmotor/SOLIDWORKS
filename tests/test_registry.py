"""Registry path / value helper tests (pure functions)."""

from __future__ import annotations

from Solidworks import registry


def test_parse_version_key_accepts_year_keys() -> None:
    assert registry.parse_version_key("SOLIDWORKS 2026") == 2026
    assert registry.parse_version_key("SOLIDWORKS 2025") == 2025


def test_parse_version_key_ignores_other_keys() -> None:
    assert registry.parse_version_key("SOLIDWORKS CAM") is None
    assert registry.parse_version_key("AddInsStartup") is None
    assert registry.parse_version_key("SOLIDWORKS ") is None


def test_key_path_builds_user_settings_path() -> None:
    assert registry.key_path(2026) == r"Software\SolidWorks\SOLIDWORKS 2026"
    assert (
        registry.key_path(2026, "ExtReferences")
        == r"Software\SolidWorks\SOLIDWORKS 2026\ExtReferences"
    )
    assert registry.key_path(2026, "Document Templates") == (
        r"Software\SolidWorks\SOLIDWORKS 2026\Document Templates"
    )


def test_to_text_normalizes_registry_values() -> None:
    assert registry.to_text(None) is None
    assert registry.to_text("C:\\a") == "C:\\a"
    assert registry.to_text(["C:\\a", "C:\\b"]) == "C:\\a;C:\\b"
    assert registry.to_text(7) == "7"
    assert registry.to_text("C:\\a\x00".encode("utf-16-le")) == "C:\\a"
