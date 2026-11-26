"""Check rendering tests."""

from __future__ import annotations

from Solidworks import doctor
from Solidworks.doctor import Check, Status


def test_render_aligns_titles() -> None:
    checks = [
        Check(Status.PASS, "Operating system", "Windows"),
        Check(Status.WARN, "BOM Templates", "missing standard path"),
    ]
    text = doctor.render(checks)
    lines = text.splitlines()
    assert lines[0].startswith("[OK  ]")
    assert lines[1].startswith("[WARN]")
    assert "passed 1 · warnings 1 · failed 0 · skipped 0" in text


def test_exit_code_only_fails_on_fail_status() -> None:
    assert doctor.exit_code([Check(Status.PASS, "a")]) == 0
    assert doctor.exit_code([Check(Status.WARN, "a")]) == 0
    assert doctor.exit_code([Check(Status.FAIL, "a")]) == 1
    assert doctor.exit_code([Check(Status.SKIP, "a"), Check(Status.FAIL, "b")]) == 1
