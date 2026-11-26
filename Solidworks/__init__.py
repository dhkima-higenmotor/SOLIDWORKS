"""SOLIDWORKS standard-environment automation toolkit.

Backs up, restores and applies the SOLIDWORKS user settings kept in
``HKEY_CURRENT_USER\\Software\\SolidWorks``, adjusting machine-specific
paths when a backup from another PC is restored.

Read-only helpers::

    swconfig options    list the system-option sections and their coverage
    swconfig doctor     check installation and registry state

Interactive and write operations (GUI)::

    swconfig            launch the GUI (backup / restore / options / fonts / SmartCAD)
"""

from __future__ import annotations

__version__ = "0.1.0"

__all__ = ["__version__"]
