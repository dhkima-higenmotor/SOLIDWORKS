"""Small display helpers shared by the GUI and the CLI."""

from __future__ import annotations


def format_bytes(value: int | float) -> str:
    """``16477961`` -> ``'15.7 MB'``."""
    size = float(max(value, 0))
    if size < 1024:
        return f"{size:.0f} B"
    for unit in ("KB", "MB", "GB"):
        size /= 1024
        if size < 1024:
            return f"{size:.1f} {unit}"
    return f"{size / 1024:.1f} TB"
