"""The file map has to keep up with the files.

`docs/architecture.md` and the structure block in `AGENTS.md` are the map
every session starts from -- a person opening the repo, or an agent asked to
put a feature "in the right place". A stale map does not fail loudly: it just
sends the next change to the wrong file, and the reader has no way to tell
which entries they can still trust.

The failure this guards against is forgetting, not misjudging, and a walk of
the package does not forget. It is also not hypothetical here: `AGENTS.md`
listed `main.py` for a release after the file was deleted, and still says
`app.compat` for a package renamed to `control_me` long ago.

Adding a module? Give it a row in `docs/architecture.md` -- say what it OWNS,
not what it contains.
"""
from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PACKAGE = REPO_ROOT / "control_me"
# AGENTS.md stays in the development repo; the public copy runs these
# tests too, against the docs it has.
DOCS = tuple(doc for doc in (REPO_ROOT / "docs" / "architecture.md", REPO_ROOT / "AGENTS.md")
             if doc.exists())

# Named in the docs but not modules of the package: repo-root scripts, the
# installed module's files, and test helpers.
_NOT_PACKAGE_MODULES = {
    "__init__.py",
    "install_control_me.py",
    "installer.py",
    "install_wizard.py",
    "userSetup.py",
    "conftest.py",
}

# Bare names in a tree block (AGENTS.md) as well as backticked ones in prose
# and tables (architecture.md) -- both are the map, and both can rot.
_MODULE_NAME = re.compile(r"`?\b([A-Za-z_][A-Za-z0-9_]*(?:/[A-Za-z0-9_]+)*\.py)`?")


def _package_modules() -> set[str]:
    return {
        path.name
        for path in PACKAGE.rglob("*.py")
        if path.name != "__init__.py"
    }


def _documented_modules() -> set[str]:
    documented = set()
    for doc in DOCS:
        for match in _MODULE_NAME.findall(doc.read_text(encoding="utf-8")):
            documented.add(match.split("/")[-1])
    return documented


def test_every_module_is_documented():
    undocumented = sorted(_package_modules() - _documented_modules())

    assert undocumented == [], (
        "these modules have no row in docs/architecture.md: "
        + ", ".join(undocumented)
    )


def test_no_documented_module_has_been_deleted_or_renamed():
    """The other direction, and the one that misleads hardest: a name that no
    longer exists reads as current until someone goes looking for it. This is
    the check that would have caught `main.py` sitting in AGENTS.md's tree
    after the file was gone."""
    real = _package_modules()
    ghosts = sorted(
        name
        for name in _documented_modules()
        if name not in real
        and name not in _NOT_PACKAGE_MODULES
        and not name.startswith("test_")
    )

    assert ghosts == [], "documented but gone from the package: " + ", ".join(ghosts)
