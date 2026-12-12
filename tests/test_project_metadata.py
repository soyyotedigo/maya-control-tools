"""Keep the package version in sync with pyproject.toml.

pyproject.toml is the canonical version source, but Maya 2022-2024 run
Python < 3.11 (no ``tomllib``) and ControlMe installs without pip, so the
runtime exposes ``control_me.__version__`` instead of reading the TOML. This
test enforces that both declarations stay identical — parsing with a plain
regex for the same interpreter-compatibility reason.
"""
from __future__ import annotations

import re
from pathlib import Path

import control_me

PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"


def test_package_version_matches_pyproject():
    text = PYPROJECT.read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
    assert match, "pyproject.toml must declare a [project] version"
    assert control_me.__version__ == match.group(1), (
        "pyproject.toml's [project] version and control_me.__version__ have "
        "drifted apart -- both must be bumped together on every change."
    )
