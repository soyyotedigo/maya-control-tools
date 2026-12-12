"""Library Undo/Redo -- ShapeService history over a real temporary SQLite DB."""
from __future__ import annotations

import pytest

from control_me.database import manager
from control_me.model.shape_service import UNDO_LIMIT, LibraryChangedElsewhere, ShapeService

_LINE = [{"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None}]
_TOUCHING = [{"cv_positions": [(1, 0, 0), (2, 0, 0)], "degree": 1, "knots": None}]


@pytest.fixture(autouse=True)
def temp_db(monkeypatch, tmp_path):
    monkeypatch.setattr("control_me.paths.get_db_path", lambda: str(tmp_path / "lib.db"))
    manager.initialize()


@pytest.fixture
def svc():
    service = ShapeService(history=True)
    service.save_shape("a", "A", _LINE)
    service.save_shape("b", "B", _TOUCHING)
    return service


def _names(svc):
    return sorted(s["name"] for s in svc.list_shapes())


def test_join_can_be_undone_and_redone(svc):
    """Reported live: Join between two shapes could not be undone."""
    before = _names(svc)
    new_name, _label = svc.join_shapes(["a", "b"])
    assert new_name in _names(svc)
    assert svc.undo_label() == "Join"

    assert svc.undo() == "Join"
    assert _names(svc) == before

    assert svc.redo() == "Join"
    assert new_name in _names(svc)


def test_rename_delete_and_color_each_undo_exactly(svc):
    snapshot = manager.snapshot_library()
    new_key = svc.rename_shape("a", "Renamed")
    svc.update_color(new_key, (1.0, 0.0, 0.0))
    svc.delete_shape("b")

    assert svc.undo() == "Delete"
    assert svc.undo() == "Color"
    assert svc.undo() == "Rename"
    assert manager.snapshot_library() == snapshot


def _failing_restore(*_args, **_kwargs):
    raise RuntimeError("disk full")


def test_a_failed_undo_leaves_the_history_untouched(svc, monkeypatch):
    """The stacks used to move before the restore ran, so a failed restore
    left Undo/Redo describing a library state that never happened."""
    svc.rename_shape("a", "Renamed")
    monkeypatch.setattr(manager, "restore_library", _failing_restore)

    with pytest.raises(RuntimeError):
        svc.undo()

    assert svc.undo_label() == "Rename"
    assert svc.redo_label() is None


def test_a_failed_redo_leaves_the_history_untouched(svc, monkeypatch):
    svc.rename_shape("a", "Renamed")
    svc.undo()
    undo_label_before = svc.undo_label()
    monkeypatch.setattr(manager, "restore_library", _failing_restore)

    with pytest.raises(RuntimeError):
        svc.redo()

    assert svc.redo_label() == "Rename"
    assert svc.undo_label() == undo_label_before


def test_a_group_is_one_step(svc):
    with svc.undo_group("Delete"):
        svc.delete_shape("a")
        svc.delete_shape("b")
    assert _names(svc) == []
    svc.undo()
    assert _names(svc) == ["a", "b"]
    assert svc.undo_label() == "Save Shape"  # the fixture's own saves


def test_a_step_that_changes_nothing_is_not_recorded(svc):
    label = svc.undo_label()
    svc.delete_shape("does_not_exist")
    assert svc.undo_label() == label


def test_a_new_step_clears_redo(svc):
    svc.delete_shape("a")
    svc.undo()
    assert svc.redo_label() == "Delete"
    svc.update_color("a", (0.0, 1.0, 0.0))
    assert svc.redo_label() is None


def test_history_is_capped(svc):
    for i in range(UNDO_LIMIT + 5):
        svc.update_color("a", (i / 100.0, 0.0, 0.0))
    steps = 0
    while svc.undo():
        steps += 1
    assert steps == UNDO_LIMIT


def test_history_is_off_by_default():
    plain = ShapeService()
    plain.save_shape("c", "C", _LINE)
    assert plain.undo_label() is None
    assert plain.undo() is None


def test_undo_refuses_to_erase_a_change_made_outside_the_panel(svc):
    """Found by the architecture audit: Undo restored the whole library
    snapshot, so a shape a script had imported meanwhile (through
    ``control_me.api``, a ShapeService without history) vanished."""
    svc.rename_shape("a", "Renamed")
    ShapeService().save_shape("from_script", "From script", _LINE)
    after_script = manager.snapshot_library()

    with pytest.raises(LibraryChangedElsewhere):
        svc.undo()

    assert manager.snapshot_library() == after_script
    assert svc.undo_label() is None and svc.redo_label() is None


def test_redo_refuses_to_erase_a_change_made_outside_the_panel(svc):
    svc.rename_shape("a", "Renamed")
    svc.undo()
    ShapeService().save_shape("from_script", "From script", _LINE)
    after_script = manager.snapshot_library()

    with pytest.raises(LibraryChangedElsewhere):
        svc.redo()

    assert manager.snapshot_library() == after_script
    assert svc.undo_label() is None and svc.redo_label() is None


def test_undo_and_redo_still_walk_the_whole_history(svc):
    """Each step checks the library against the one it records, so a long
    undo/redo chain of the panel's own steps must still pass every check."""
    snapshot = manager.snapshot_library()
    for i in range(3):
        svc.update_color("a", (i / 10.0, 0.0, 0.0))
    after = manager.snapshot_library()
    assert [svc.undo() for _ in range(3)] == ["Color"] * 3
    assert manager.snapshot_library() == snapshot
    assert [svc.redo() for _ in range(3)] == ["Color"] * 3
    assert manager.snapshot_library() == after
