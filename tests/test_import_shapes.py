"""ShapeService.import_shapes / export_shapes -- every record is accounted for."""
from __future__ import annotations

import json
import sqlite3

import pytest

from control_me.database import manager
from control_me.model.shape_service import ShapeService

_LINE = [{"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None}]


@pytest.fixture(autouse=True)
def temp_db(monkeypatch, tmp_path):
    monkeypatch.setattr("control_me.paths.get_db_path", lambda: str(tmp_path / "lib.db"))
    manager.initialize()


def _record(name, cv_data: str | None = "[[0,0,0],[1,0,0]]", **extra):
    return {"name": name, "label": name.title(), "cv_data": cv_data, "degree": 1, **extra}


def _write(tmp_path, payload):
    path = tmp_path / "shapes.json"
    path.write_text(json.dumps(payload))
    return str(path)


def test_a_bad_record_is_reported_with_its_reason(tmp_path):
    """Bad records used to vanish under ``except Exception: pass``: the caller
    got the good names back and no way to tell what was lost, or why."""
    path = _write(tmp_path, [
        _record("good"),
        _record("broken", cv_data="not-json"),
        {"label": "No Name", "cv_data": "[[0,0,0]]"},
    ])

    result = ShapeService().import_shapes(path)

    assert result.imported == ["good"]
    skipped = dict(result.skipped)
    assert set(skipped) == {"broken", "#2"}
    assert "cv_data" in skipped["broken"]
    assert "name" in skipped["#2"]


@pytest.mark.parametrize("cv_data", ["[]", '{"a": 1}', "[[0, 0]]", '[["x", 0, 0]]'])
def test_curves_without_usable_cvs_are_skipped_not_saved(tmp_path, cv_data):
    """These decoded without error and were saved as empty or garbage curves."""
    path = _write(tmp_path, [_record("bad", cv_data=cv_data)])

    result = ShapeService().import_shapes(path)

    assert result.imported == []
    assert [name for name, _ in result.skipped] == ["bad"]
    assert manager.get_shape("bad") is None


def test_a_bad_color_skips_the_record_instead_of_half_saving_it(tmp_path):
    """The shape used to be saved first and the colour applied after, so a
    bad colour left a shape in the library that was reported as failed."""
    path = _write(tmp_path, [_record("tinted", color="[1, 2]")])

    result = ShapeService().import_shapes(path)

    assert result.imported == []
    assert manager.get_shape("tinted") is None


def test_a_builtin_circle_without_cv_data_still_imports(tmp_path):
    path = _write(tmp_path, [_record("ring", cv_data=None)])

    assert ShapeService().import_shapes(path).imported == ["ring"]


def test_overwriting_an_existing_shape_is_reported(tmp_path):
    ShapeService().save_shape("arrow", "Arrow", _LINE)
    path = _write(tmp_path, [_record("arrow"), _record("fresh")])

    result = ShapeService().import_shapes(path)

    assert result.imported == ["arrow", "fresh"]
    assert result.replaced == ["arrow"]


def test_a_file_that_is_not_a_list_of_shapes_raises(tmp_path):
    path = _write(tmp_path, {"name": "lonely"})

    with pytest.raises(ValueError, match="list"):
        ShapeService().import_shapes(path)


def test_a_storage_failure_propagates_instead_of_being_skipped(tmp_path, monkeypatch):
    """A database error is not a bad record: swallowing it would report a
    broken library as a file with some bad rows."""
    def failing_save(**_kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(manager, "save_custom_shape", failing_save)
    path = _write(tmp_path, [_record("good")])

    with pytest.raises(sqlite3.OperationalError):
        ShapeService().import_shapes(path)


def test_export_then_import_round_trips_and_reports_what_was_written(tmp_path):
    svc = ShapeService()
    svc.save_shape("arrow", "Arrow", _LINE)
    path = str(tmp_path / "out.json")

    written = svc.export_shapes(path, ["arrow", "missing"])
    svc.delete_shape("arrow")
    result = svc.import_shapes(path)

    assert written == ["arrow"]
    assert result.imported == ["arrow"]
    assert result.skipped == []
