"""
ControlMe — Maya rig control shape library manager.
"""

# The canonical version is declared in pyproject.toml's [project] table, but
# Maya 2022-2024 run Python < 3.11 (no tomllib) and this tool ships without
# pip installs, so the runtime reads this literal instead of parsing the TOML.
# tests/test_project_metadata.py enforces that both stay identical -- bump
# them together on every change.
__version__ = "1.118.25"
__author__ = "Cesar Daniel Franco"
