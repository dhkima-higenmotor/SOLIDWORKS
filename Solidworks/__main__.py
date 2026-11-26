"""``python -m Solidworks`` entry point.

Runs the GUI when no argument is given, otherwise forwards to the CLI.
"""

from __future__ import annotations

from Solidworks.cli import main

raise SystemExit(main())
