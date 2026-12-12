"""Tests for control_me.api — the public scripting surface.

The acting functions are checked against fake `control_me.maya.operations`
modules rather than Maya: what matters here is the API's own contract --
which record it resolves, what it forwards, and what it returns -- not that
the operations underneath work, which is `tests/test_operations.py`'s job.
"""

from __future__ import annotations

import sys
import types

import pytest

from control_me import api


@pytest.fixture
def library(monkeypatch):
    """A two-shape library, standing in for the SQLite one."""
    shapes = {
        "circle": {"name": "circle", "label": "Circle", "data": "[]"},
        "cube": {"name": "cube", "label": "Cube", "data": "[]"},
    }

    class FakeService:
        def initialize(self):
            pass

        def get_shape(self, name):
            return shapes.get(name)

        def get_shape_labels(self):
            return {key: value["label"] for key, value in shapes.items()}

    monkeypatch.setattr(api, "_service", FakeService)
    return shapes


@pytest.fixture
def fake_operations(monkeypatch):
    """Stand in for control_me.maya.operations, which needs a live Maya."""
    calls = []
    module = types.ModuleType("control_me.maya.operations")
    module.drop_controls_at_origin = lambda records: calls.append(("drop", records)) or ["circle1"]
    module.replace_controls_in_selection = lambda record, **kw: (
        calls.append(("replace", record, kw)) or 3
    )
    module.mirror_selected_controls = lambda axis: calls.append(("mirror", axis)) or (2, 1, 0)
    module.set_selected_controls_color = lambda rgb: calls.append(("color", rgb)) or 4
    module.reset_selected_controls_color = lambda: calls.append(("reset_color",)) or 4
    monkeypatch.setitem(sys.modules, "control_me.maya.operations", module)
    return calls


# ---------------------------------------------------------------------------
# Asking
# ---------------------------------------------------------------------------


def test_shapes_lists_the_library_keys(library):
    """Names, not labels: these are what create() and replace() accept."""
    assert api.shapes() == ["circle", "cube"]


def test_shape_returns_the_full_record(library):
    assert api.shape("circle")["label"] == "Circle"


# ---------------------------------------------------------------------------
# The contract for an unknown name
# ---------------------------------------------------------------------------


def test_an_unknown_shape_is_a_no_op_everywhere(library, fake_operations):
    """The chosen contract: unknown names never raise and never build.

    This is the whole API's failure behaviour in one place -- every acting
    function resolves through _resolve_shape first. It is pinned here because
    a later "helpful" raise would break every caller written against it.
    """
    assert api.shape("nope") is None
    assert api.create("nope") is None
    assert api.replace("nope") == 0

    assert fake_operations == [], "an unknown shape must not reach Maya at all"


# ---------------------------------------------------------------------------
# Building
# ---------------------------------------------------------------------------


def test_create_passes_the_resolved_record_and_returns_the_node(library, fake_operations):
    assert api.create("circle") == "circle1"

    kind, records = fake_operations[0]
    assert kind == "drop"
    assert records == [library["circle"]]


def test_replace_forwards_its_flags_and_returns_the_count(library, fake_operations):
    assert api.replace("cube", rename=True, recolor=False) == 3

    kind, record, kwargs = fake_operations[0]
    assert kind == "replace"
    assert record == library["cube"]
    assert kwargs == {"replace_name": True, "replace_color": False}


def test_replace_defaults_keep_the_name_and_take_the_library_colour(library, fake_operations):
    """The defaults are part of the public contract, not an implementation
    detail: a swap that silently renamed rigged controls would be a bad
    surprise in a batch run."""
    api.replace("cube")

    _, _, kwargs = fake_operations[0]
    assert kwargs == {"replace_name": False, "replace_color": True}


def test_mirror_and_colour_pass_through(library, fake_operations):
    assert api.mirror("y") == (2, 1, 0)
    assert api.color((1.0, 0.0, 0.0)) == 4
    assert api.reset_color() == 4

    assert fake_operations == [
        ("mirror", "y"),
        ("color", (1.0, 0.0, 0.0)),
        ("reset_color",),
    ]


def test_mirror_defaults_to_x(library, fake_operations):
    api.mirror()

    assert fake_operations[0] == ("mirror", "x")


# ---------------------------------------------------------------------------
# Snapshots
# ---------------------------------------------------------------------------


def test_snapshot_functions_delegate_to_scene_snapshot(monkeypatch):
    calls = []
    module = types.ModuleType("control_me.maya.scene_snapshot")
    module.save_scene_snapshot = lambda path: calls.append(("save", path)) or "saved"
    module.load_scene_snapshot = lambda path: calls.append(("load", path)) or "loaded"
    monkeypatch.setitem(sys.modules, "control_me.maya.scene_snapshot", module)

    assert api.save_snapshot("/tmp/a.json") == "saved"
    assert api.load_snapshot("/tmp/a.json") == "loaded"
    assert calls == [("save", "/tmp/a.json"), ("load", "/tmp/a.json")]


# ---------------------------------------------------------------------------
# The surface itself
# ---------------------------------------------------------------------------


def test_all_matches_the_documented_surface():
    """__all__ is the promise. A helper that leaks into it becomes public by
    accident, and something dropped from it silently stops being part of the
    API while still working -- both only surface at the next rename."""
    assert api.__all__ == [
        "shapes",
        "shape",
        "export_shapes",
        "import_shapes",
        "create",
        "replace",
        "mirror",
        "color",
        "reset_color",
        "save_snapshot",
        "load_snapshot",
        "save_controls_snapshot",
        "load_controls_snapshot",
    ]


def test_component_snapshot_api_forwards_explicit_controls(monkeypatch):
    calls = []
    module = types.ModuleType("control_me.maya.scene_snapshot")
    module.save_component_snapshot = lambda path, controls: (
        calls.append((path, controls)) or "saved"
    )
    module.load_component_snapshot = lambda path, controls, **kwargs: (
        calls.append((path, controls, kwargs)) or "loaded"
    )
    monkeypatch.setitem(sys.modules, "control_me.maya.scene_snapshot", module)
    assert api.save_controls_snapshot("controls.json", ["|root|ctl"]) == "saved"
    assert (
        api.load_controls_snapshot("controls.json", ["|root|ctl"], allow_rebuild=True) == "loaded"
    )
    assert calls == [
        ("controls.json", ["|root|ctl"]),
        ("controls.json", ["|root|ctl"], {"allow_rebuild": True}),
    ]
    for name in api.__all__:
        assert callable(getattr(api, name)), name


def test_no_maya_or_qt_import_at_module_level():
    """Every Maya import lives inside a function body, so `import
    control_me.api` costs nothing and `shapes()`/`shape()` work outside Maya.

    Checked against the source rather than `sys.modules`: outside Maya
    `maya.cmds` is never importable in the first place, so an
    "is it in sys.modules?" assertion passes here no matter what the module
    does -- it would only start meaning something under mayapy, which is
    exactly where nobody would notice it had stopped.
    """
    import ast
    from pathlib import Path

    source = (Path(api.__file__)).read_text(encoding="utf-8")
    tree = ast.parse(source)

    top_level = []
    for node in tree.body:  # body only: nested imports are the whole point
        if isinstance(node, ast.Import):
            top_level += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            top_level.append(node.module or "")

    offenders = [
        name
        for name in top_level
        if name.split(".")[0] in {"maya", "PySide2", "PySide6", "shiboken2", "shiboken6"}
    ]
    assert offenders == [], (
        "these must be imported inside the functions that need them: " + ", ".join(offenders)
    )


# ---------------------------------------------------------------------------
# Sharing the library -- against a real temporary database
# ---------------------------------------------------------------------------


@pytest.fixture
def temp_library(monkeypatch, tmp_path):
    from control_me.database import manager

    monkeypatch.setattr("control_me.paths.get_db_path", lambda: str(tmp_path / "lib.db"))
    manager.initialize()
    line = [{"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None}]
    manager.save_custom_shape("arrow", "Arrow", line)
    manager.save_custom_shape("ring", "Ring", line)
    return manager


def test_export_shapes_writes_the_whole_library_by_default(temp_library, tmp_path):
    path = str(tmp_path / "all.json")

    exported = api.export_shapes(path)

    assert sorted(exported) == sorted(api.shapes())
    assert {"arrow", "ring", "circle"} <= set(exported)  # built-ins too


@pytest.fixture
def fresh_library(monkeypatch, tmp_path):
    """A library file that does not exist yet -- a fresh install where the
    panel was never opened."""
    monkeypatch.setattr("control_me.paths.get_db_path", lambda: str(tmp_path / "new.db"))


def test_a_script_finds_the_built_in_shapes_without_opening_the_panel(
    fresh_library, fake_operations
):
    """Found by the architecture audit: only the panel seeded the built-in
    shapes, so a script on a fresh install (or under mayapy) saw an empty
    library and ``create("circle")`` quietly built nothing."""
    assert "circle" in api.shapes()
    assert api.create("circle") == "circle1"
    assert fake_operations[0][0] == "drop"


def test_a_deleted_built_in_stays_deleted_for_scripts(fresh_library):
    from control_me.database import manager

    api.shapes()  # seeds
    manager.delete_shape("circle")

    assert "circle" not in api.shapes()


def test_export_then_import_moves_shapes_between_libraries(temp_library, tmp_path):
    path = str(tmp_path / "picked.json")
    assert api.export_shapes(path, ["arrow", "nope"]) == ["arrow"]
    temp_library.delete_shape("arrow")

    result = api.import_shapes(path)

    assert result.imported == ["arrow"]
    assert result.skipped == []
    assert "arrow" in api.shapes()
