"""Tests for control_me.views.maya_integration (outside Maya)."""
from __future__ import annotations

import os
import sys
import types
from unittest.mock import MagicMock, patch

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from control_me.compat import QtCore, QtGui, QtWidgets
from control_me.config import VERSION, WINDOW_TITLE, WORKSPACE_CONTROL_NAME
from control_me.views.maya_integration import (
    ViewportDropFilter,
    install_viewport_drop,
    maya_main_window,
    show_as_workspace_control,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_mime_event(event_type, shape_key: str | None):
    """Build a mock QEvent whose mimeData carries an optional shape-key payload."""
    mime = MagicMock()
    mime.hasFormat.return_value = shape_key is not None
    if shape_key is not None:
        mime.data.return_value = shape_key.encode("utf-8")
    event = MagicMock()
    event.type.return_value = event_type
    event.mimeData.return_value = mime
    return event


# ---------------------------------------------------------------------------
# maya_main_window
# ---------------------------------------------------------------------------

def test_maya_main_window_returns_none_outside_maya():
    with patch("control_me.views.maya_integration.is_maya", return_value=False):
        assert maya_main_window() is None


# ---------------------------------------------------------------------------
# install_viewport_drop
# ---------------------------------------------------------------------------

def test_install_viewport_drop_returns_none_outside_maya(qapp):
    parent = QtWidgets.QWidget()
    with patch("control_me.views.maya_integration.is_maya", return_value=False):
        result = install_viewport_drop(parent, lambda key: None)
    parent.close()
    assert result is None


# ---------------------------------------------------------------------------
# ViewportDropFilter
# ---------------------------------------------------------------------------

class TestViewportDropFilter:
    @pytest.fixture
    def vp(self, qapp):
        w = QtWidgets.QWidget()
        yield w
        w.close()

    @pytest.fixture
    def drop_filter(self, vp):
        parent = QtWidgets.QWidget()
        flt = ViewportDropFilter([vp], parent=parent)
        yield flt
        parent.close()

    def test_drag_enter_accepts_correct_mime(self, drop_filter, vp):
        event = _make_mime_event(QtCore.QEvent.DragEnter, "circle")
        assert drop_filter.eventFilter(vp, event) is True
        event.acceptProposedAction.assert_called_once()

    def test_drag_enter_ignores_wrong_mime(self, drop_filter, vp):
        event = _make_mime_event(QtCore.QEvent.DragEnter, None)
        assert drop_filter.eventFilter(vp, event) is False

    def test_drag_move_accepts_correct_mime(self, drop_filter, vp):
        event = _make_mime_event(QtCore.QEvent.DragMove, "arrow")
        assert drop_filter.eventFilter(vp, event) is True
        event.acceptProposedAction.assert_called_once()

    def test_drop_emits_shape_dropped_signal(self, drop_filter, vp):
        received = []
        drop_filter.shape_dropped.connect(lambda value: received.append(value))
        event = _make_mime_event(QtCore.QEvent.Drop, "cube")
        assert drop_filter.eventFilter(vp, event) is True
        assert received == ["cube"]

    def test_drop_ignores_wrong_mime(self, drop_filter, vp):
        received = []
        drop_filter.shape_dropped.connect(lambda value: received.append(value))
        event = _make_mime_event(QtCore.QEvent.Drop, None)
        assert drop_filter.eventFilter(vp, event) is False
        assert received == []

    def test_unrelated_event_type_returns_false(self, drop_filter, vp):
        event = MagicMock()
        event.type.return_value = 99  # not DragEnter / DragMove / Drop
        assert drop_filter.eventFilter(vp, event) is False

    def test_viewport_has_accept_drops_set_on_init(self, qapp):
        vp = QtWidgets.QWidget()
        parent = QtWidgets.QWidget()
        ViewportDropFilter([vp], parent=parent)
        assert vp.acceptDrops() is True
        vp.close()
        parent.close()

    def test_multiple_viewports_all_have_accept_drops(self, qapp):
        vp1, vp2 = QtWidgets.QWidget(), QtWidgets.QWidget()
        parent = QtWidgets.QWidget()
        ViewportDropFilter([vp1, vp2], parent=parent)
        assert vp1.acceptDrops() is True
        assert vp2.acceptDrops() is True
        vp1.close()
        vp2.close()
        parent.close()


# ---------------------------------------------------------------------------
# show_as_workspace_control — outside Maya fallback path
# ---------------------------------------------------------------------------

def test_show_as_workspace_control_outside_maya_shows_window(qapp):
    """Outside Maya the function creates a plain ControlMe window and shows it."""
    with patch("control_me.views.maya_integration.is_maya", return_value=False):
        with patch("control_me.views.main_view.ControlMe") as MockControlMe:
            instance = MagicMock()
            MockControlMe.return_value = instance
            show_as_workspace_control()
    instance.show.assert_called_once()


# ---------------------------------------------------------------------------
# show_as_workspace_control — the docked tab's label follows the version
# ---------------------------------------------------------------------------

class _RetainingCmds:
    """The part of ``cmds`` that matters here, with Maya's real retain rule.

    ``retain=True`` puts the control's label in Maya's saved workspace layout.
    Measured live in Maya 2026: re-creating a control whose name is already in
    that layout **restores the saved label and discards the ``label`` kwarg**,
    and ``deleteUI`` does not clear it either -- only an explicit
    ``edit=True, label=...`` writes a new one. That asymmetry is the whole
    reason this fake exists; a mock that simply records kwargs would report a
    label the panel never actually shows.
    """

    def __init__(self, retained_label: str | None = None):
        self.retained_label = retained_label
        self._exists = retained_label is not None
        self.deleted: list[str] = []

    def workspaceControl(self, name, **kw):
        if kw.get("exists"):
            return self._exists
        if kw.get("q") or kw.get("query"):
            return self.retained_label
        if kw.get("e") or kw.get("edit"):
            if "label" in kw:
                self.retained_label = kw["label"]
            self._exists = True
            return name
        # Creation. Maya restores the retained label when there is one.
        self._exists = True
        if self.retained_label is None:
            self.retained_label = kw.get("label")
        return name

    def deleteUI(self, name, **_kw):
        self.deleted.append(name)
        self._exists = False  # the label survives in the workspace layout


# Panels without a Qt widget behind them: these tests are about the label.
_NO_PANEL_WIDGET = MagicMock()
_NO_PANEL_WIDGET.MQtUtil.findControl.return_value = 0


def _show_with(fake_cmds, **kwargs):
    maya_pkg = types.ModuleType("maya")
    maya_pkg.cmds = fake_cmds
    saved = {k: sys.modules.get(k) for k in ("maya", "maya.cmds")}
    sys.modules["maya"] = maya_pkg
    sys.modules["maya.cmds"] = fake_cmds
    try:
        with patch("control_me.views.maya_integration.is_maya", return_value=True):
            with patch("control_me.views.maya_integration._populate_workspace"), \
                 patch("control_me.views.maya_integration.omui", _NO_PANEL_WIDGET,
                       create=True):
                show_as_workspace_control(install_dir="/tmp/controlme", **kwargs)
    finally:
        for key, value in saved.items():
            if value is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = value
        # With mocked Maya UI modules nothing ever destroys the "old panel",
        # so its deletion flag would stay up and stall every later populate.
        _clear_deleting_flag()


def _clear_deleting_flag():
    from control_me.views import maya_integration as mi

    app = QtWidgets.QApplication.instance()
    if app is not None:
        app.setProperty(mi._DELETING_PROPERTY, False)


def test_force_reload_updates_the_docked_tab_label_after_a_version_bump():
    """The tab is the title the user sees while the panel is docked.

    Recreating the control passes `label=` at creation, which Maya throws away
    for a retained control -- so the tab went on advertising whatever version
    was installed when the layout was first saved. Seen live showing v1.23.7
    twenty releases later, while the widget's windowTitle was current.
    """
    cmds = _RetainingCmds(retained_label="ControlMe  v1.0.0")

    _show_with(cmds, force_reload=True)

    assert cmds.deleted == [WORKSPACE_CONTROL_NAME]
    assert cmds.retained_label == f"{WINDOW_TITLE}  v{VERSION}"


def test_first_creation_labels_the_tab_with_the_current_version():
    """No retained layout yet — the creation kwarg is honoured, and the
    follow-up edit must not undo it."""
    cmds = _RetainingCmds(retained_label=None)

    _show_with(cmds)

    assert cmds.retained_label == f"{WINDOW_TITLE}  v{VERSION}"


def test_existing_panel_without_force_reload_also_refreshes_the_label():
    """The already-working branch, pinned so it cannot regress alongside."""
    cmds = _RetainingCmds(retained_label="ControlMe  v1.0.0")

    _show_with(cmds, force_reload=False)

    assert cmds.deleted == []
    assert cmds.retained_label == f"{WINDOW_TITLE}  v{VERSION}"


# ---------------------------------------------------------------------------
# Filling the panel in a Maya-based app that builds and deletes it late (Aztek)
# ---------------------------------------------------------------------------

class _DeleteLaterCmds:
    """``cmds`` as Aztek answers it: ``deleteUI`` drops the name at once,
    but the panel's widget is destroyed only on a later pass of the loop."""

    def __init__(self):
        self.exists = True

    def workspaceControl(self, name, **kw):
        return self.exists if kw.get("exists") else name

    def deleteUI(self, name, **_kw):
        self.exists = False


@pytest.fixture
def aztek(qapp, monkeypatch):
    """The panel ``findControl`` answers with, and the hooks around it.

    Aztek answers ``findControl`` with the ``QDockWidget`` itself rather
    than its content widget, so that is what this hands out.
    """
    from control_me.views import maya_integration as mi

    panel = QtWidgets.QDockWidget()
    panel.setWidget(QtWidgets.QWidget())
    state = types.SimpleNamespace(panel=panel, retries=[], built=[])

    omui = MagicMock()
    omui.MQtUtil.findControl.side_effect = lambda _name: 1 if state.panel else 0
    monkeypatch.setattr(mi, "omui", omui, raising=False)
    monkeypatch.setattr(mi, "wrapInstance", lambda _ptr, _cls: state.panel,
                        raising=False)
    monkeypatch.setattr(mi, "isValid", lambda _w: True, raising=False)
    monkeypatch.setattr(mi.QtCore.QTimer, "singleShot",
                        lambda _ms, fn: state.retries.append(fn))

    class FakeControlMe(QtWidgets.QWidget):
        def __init__(self, parent=None, docked=False):
            super().__init__(parent)
            state.built.append(parent)

    FakeControlMe.__name__ = "ControlMe"
    monkeypatch.setattr("control_me.views.main_view.ControlMe", FakeControlMe)
    yield state
    _clear_deleting_flag()


def _use_cmds(monkeypatch, cmds):
    maya_pkg = types.ModuleType("maya")
    maya_pkg.cmds = cmds
    monkeypatch.setitem(sys.modules, "maya", maya_pkg)
    monkeypatch.setitem(sys.modules, "maya.cmds", cmds)


def _destroy(widget):
    widget.deleteLater()
    QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)


def test_the_panel_is_filled_inside_the_dock_not_on_it(aztek):
    """Aztek's findControl hands back the QDockWidget: filling that one left
    ControlMe stuck at 640x480 in a corner of the dock."""
    from control_me.views import maya_integration as mi

    mi._populate_workspace()

    assert aztek.built == [aztek.panel.widget()]


def test_a_panel_not_built_yet_is_filled_once_it_is(aztek):
    """Right after creation Aztek has no widget for the panel yet."""
    from control_me.views import maya_integration as mi

    panel, aztek.panel = aztek.panel, None
    mi._populate_workspace()
    assert aztek.built == [] and len(aztek.retries) == 1

    aztek.panel = panel
    aztek.retries.pop()()

    assert aztek.built == [panel.widget()]


def test_a_panel_that_never_appears_is_reported(aztek, caplog):
    from control_me.views import maya_integration as mi

    aztek.panel = None
    mi._populate_workspace(_retries=0)

    assert aztek.built == [] and aztek.retries == []
    assert "never got a widget" in caplog.text


def test_a_reload_waits_for_the_old_panel_to_be_destroyed(aztek, monkeypatch):
    """The double-click reload in Aztek: the old panel is deleted, a new one
    created, and until the old one's widget is destroyed findControl still
    answers with it. Filled then, ControlMe went down with it and the new
    panel stayed empty."""
    from control_me.views import maya_integration as mi

    _use_cmds(monkeypatch, _DeleteLaterCmds())
    old = aztek.panel

    assert mi.delete_workspace_panel() is True
    mi._populate_workspace()
    assert aztek.built == [], "filled the panel that is being deleted"

    new = QtWidgets.QDockWidget()
    new.setWidget(QtWidgets.QWidget())
    aztek.panel = new
    _destroy(old)
    aztek.retries.pop()()

    assert aztek.built == [new.widget()]


def test_a_panel_destroyed_inside_deleteui_does_not_hold_up_the_fill(aztek, monkeypatch):
    """Maya destroys the widget inside deleteUI: nothing to wait for."""
    from control_me.views import maya_integration as mi

    class MayaCmds(_DeleteLaterCmds):
        def deleteUI(self, name, **_kw):
            super().deleteUI(name)
            _destroy(aztek.panel)

    _use_cmds(monkeypatch, MayaCmds())
    mi.delete_workspace_panel()
    aztek.panel = QtWidgets.QDockWidget()
    aztek.panel.setWidget(QtWidgets.QWidget())

    mi._populate_workspace()

    assert aztek.built == [aztek.panel.widget()]


def test_deleting_a_panel_that_is_not_there_does_nothing(aztek, monkeypatch):
    from control_me.views import maya_integration as mi

    cmds = _DeleteLaterCmds()
    cmds.exists = False
    _use_cmds(monkeypatch, cmds)

    assert mi.delete_workspace_panel() is False
    assert not mi._old_panel_still_there()


# ---------------------------------------------------------------------------
# Dragging a shape into the viewport of a Maya-based app (Aztek)
# ---------------------------------------------------------------------------

class AztekViewportWidget(QtWidgets.QWidget):
    """Stands in for ``az::ViewportWidget``: matched by its class name."""


class _PanelCmds:
    def getPanel(self, **_kw):
        return ["modelPanel4"]


@pytest.fixture
def viewport_host(qapp, monkeypatch):
    """Maya UI hooks for install_viewport_drop; ``panels`` is what
    findControl finds for a model panel (Aztek: nothing)."""
    from control_me.views import maya_integration as mi

    state = types.SimpleNamespace(panel_widget=None)
    omui = MagicMock()
    omui.MQtUtil.findControl.side_effect = lambda _name: 1 if state.panel_widget else 0
    monkeypatch.setattr(mi, "omui", omui, raising=False)
    monkeypatch.setattr(mi, "wrapInstance", lambda _ptr, _cls: state.panel_widget,
                        raising=False)
    monkeypatch.setattr(mi, "is_maya", lambda: True)
    _use_cmds(monkeypatch, _PanelCmds())
    return state


def _drag_into(widget, key):
    """Drag ``key`` over ``widget`` and drop it, as Qt delivers it.

    Returns whether the drag was accepted on entering.
    """
    from control_me.views.images_view import _MIME_TYPE

    mime = QtCore.QMimeData()
    mime.setData(_MIME_TYPE, QtCore.QByteArray(key.encode("utf-8")))
    point = QtCore.QPoint(5, 5)
    enter = QtGui.QDragEnterEvent(point, QtCore.Qt.CopyAction, mime,
                                  QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
    QtWidgets.QApplication.sendEvent(widget, enter)
    drop = QtGui.QDropEvent(QtCore.QPointF(point), QtCore.Qt.CopyAction, mime,
                            QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
    QtWidgets.QApplication.sendEvent(widget, drop)
    return enter.isAccepted()


def test_a_shape_dragged_into_an_aztek_viewport_is_dropped(viewport_host):
    """Aztek lists its model panels, but findControl finds none of them: the
    drop was never installed, and dragging a shape in did nothing."""
    viewport = AztekViewportWidget()
    viewport.show()
    owner = QtWidgets.QWidget()  # owns the filter: keep it alive
    dropped = []

    drop_filter = install_viewport_drop(owner, lambda key: dropped.append(key))

    assert drop_filter is not None
    assert _drag_into(viewport, "circle") is True
    assert dropped == ["circle"]


def test_in_maya_the_drop_goes_on_the_model_panels(viewport_host):
    """Where findControl finds the model panel, that is where the drop goes,
    whatever else is open."""
    viewport_host.panel_widget = QtWidgets.QWidget()
    elsewhere = AztekViewportWidget()
    owner = QtWidgets.QWidget()  # owns the filter: keep it alive
    dropped = []

    install_viewport_drop(owner, lambda key: dropped.append(key))

    _drag_into(elsewhere, "square")
    _drag_into(viewport_host.panel_widget, "circle")
    assert dropped == ["circle"]
