"""
Maya UI integration — keeps Maya/Qt plumbing out of ``ControlMe``.

Responsibilities:
  - Resolve the Maya main window as a ``QWidget`` parent.
  - Install a drop event filter on Maya viewports.
  - Create and restore the tool's ``workspaceControl`` (docking panel).

``ControlMe`` (``main_view.py``) imports only the small delegating
helpers from this module, so the widget itself never touches
``maya.OpenMayaUI`` or ``shiboken``.
"""
from __future__ import annotations

from typing import Callable

from control_me.compat import QtCore, QtWidgets, is_maya
from control_me.config import VERSION, WINDOW_TITLE, WORKSPACE_CONTROL_NAME
from control_me.logging_config import log
from control_me.views.images_view import _MIME_TYPE

if is_maya():
    import maya.OpenMayaUI as omui

    try:
        from shiboken2 import wrapInstance  # Maya ≤ 2024 (PySide2)
    except ImportError:
        from shiboken6 import wrapInstance  # Maya 2025+ (PySide6)


# ---------------------------------------------------------------------------
# Main window resolution
# ---------------------------------------------------------------------------

def maya_main_window() -> QtWidgets.QWidget | None:
    """Return Maya's main window wrapped as a Qt widget, or ``None`` outside Maya."""
    if not is_maya():
        return None
    ptr = omui.MQtUtil.mainWindow()
    return wrapInstance(int(ptr), QtWidgets.QWidget)


# ---------------------------------------------------------------------------
# Viewport drag-and-drop
# ---------------------------------------------------------------------------

class ViewportDropFilter(QtCore.QObject):
    """Event filter installed on Maya viewport widgets.

    Accepts drops carrying a ``_MIME_TYPE`` payload and emits
    ``shape_dropped(key)`` so listeners can create a control.
    """

    shape_dropped = QtCore.Signal(str)

    def __init__(self, viewport_widgets, parent=None):
        super().__init__(parent)
        for vp in viewport_widgets:
            # Install on the panel widget and every child so the drop
            # lands regardless of which sub-widget the cursor is over.
            vp.setAcceptDrops(True)
            vp.installEventFilter(self)
            for child in vp.findChildren(QtWidgets.QWidget):
                child.setAcceptDrops(True)
                child.installEventFilter(self)

    def eventFilter(self, obj, event):
        t = event.type()
        if t == QtCore.QEvent.DragEnter:
            if event.mimeData().hasFormat(_MIME_TYPE):
                event.acceptProposedAction()
                return True
        elif t == QtCore.QEvent.DragMove:
            if event.mimeData().hasFormat(_MIME_TYPE):
                event.acceptProposedAction()
                return True
        elif t == QtCore.QEvent.Drop:
            if event.mimeData().hasFormat(_MIME_TYPE):
                key = bytes(event.mimeData().data(_MIME_TYPE)).decode("utf-8")
                self.shape_dropped.emit(key)
                event.acceptProposedAction()
                return True
        return False


def install_viewport_drop(
    parent: QtWidgets.QWidget,
    on_drop: Callable[[str], None],
) -> ViewportDropFilter | None:
    """Install a drop filter on every Maya model panel viewport.

    Args:
        parent:  QObject that owns the filter (keeps it alive).
        on_drop: Callback invoked with the dragged shape key payload.

    Returns:
        The installed filter (store the reference to keep it alive) or
        ``None`` when running outside Maya or no model panels exist.
    """
    if not is_maya():
        return None
    try:
        import maya.cmds as cmds

        panels = cmds.getPanel(type="modelPanel") or []
        vp_widgets = []
        for panel in panels:
            ctrl = omui.MQtUtil.findControl(panel)
            if ctrl:
                vp_widgets.append(wrapInstance(int(ctrl), QtWidgets.QWidget))
        if not vp_widgets:
            log.warning("install_viewport_drop: no model panel widgets found")
            return None
        drop_filter = ViewportDropFilter(vp_widgets, parent=parent)
        drop_filter.shape_dropped.connect(on_drop)
        log.info(
            "install_viewport_drop: installed on %d viewport(s)", len(vp_widgets)
        )
        return drop_filter
    except Exception:
        log.exception("install_viewport_drop failed")
        return None


# ---------------------------------------------------------------------------
# Scene selection
# ---------------------------------------------------------------------------

def _kill_stale_selection_jobs(callback_name: str, event: str = "SelectionChanged") -> int:
    """Kill selection scriptJobs left behind by a previous panel.

    Maya's job list is the only handle that survives a hot reload: purging
    ``control_me.*`` from ``sys.modules`` throws away any registry we keep in
    Python, and Qt's destruction signals do not reliably reach a widget
    Maya tore down from C++. Matching on the bound method's name in the job
    description is crude, but it is the one identifier Maya exposes.

    Returns how many were killed.
    """
    import maya.cmds as cmds

    killed = 0
    for entry in cmds.scriptJob(listJobs=True) or []:
        if event not in entry or callback_name not in entry:
            continue
        try:
            job_id = int(entry.split(":", 1)[0])
        except ValueError:
            continue
        if cmds.scriptJob(exists=job_id):
            cmds.scriptJob(kill=job_id, force=True)
            killed += 1
    if killed:
        log.info("install_selection_watch: cleared %d stale scriptJob(s)", killed)
    return killed


def install_selection_watch(
    on_change: Callable[[], None], parent_ui: str | None = None
) -> int | None:
    """Run *on_change* whenever the Maya scene selection changes.

    Returns the scriptJob id to hand to :func:`remove_selection_watch`, or
    ``None`` outside Maya.

    Pass *parent_ui* — a Maya UI name, normally the workspaceControl — and
    Maya kills the job itself when that UI dies. Do it whenever there is a
    name to give: Qt's ``destroyed`` signal does not reliably reach Python
    when Maya tears the panel down from C++, so a job relying on it alone
    survives its widget and accumulates on every reload.
    """
    if not is_maya():
        return None
    try:
        import maya.cmds as cmds

        _kill_stale_selection_jobs(on_change.__name__)
        kwargs: dict[str, object] = {"event": ["SelectionChanged", on_change]}
        if parent_ui and cmds.control(parent_ui, exists=True):
            kwargs["parent"] = parent_ui
        job_id = cmds.scriptJob(**kwargs)
        log.info(
            "install_selection_watch: scriptJob %s installed (parent=%s)",
            job_id, kwargs.get("parent"),
        )
        return job_id
    except Exception:
        log.exception("install_selection_watch failed")
        return None


def install_undo_watch(
    on_change: Callable[[], None], parent_ui: str | None = None
) -> list[int]:
    """Run *on_change* whenever Maya undoes or redoes something.

    Returns the scriptJob ids (one per event) to hand to
    :func:`remove_undo_watch`; an empty list outside Maya. Same *parent_ui*
    behaviour as :func:`install_selection_watch`.
    """
    if not is_maya():
        return []
    try:
        import maya.cmds as cmds

        jobs = []
        for event in ("Undo", "Redo"):
            _kill_stale_selection_jobs(on_change.__name__, event=event)
            kwargs: dict[str, object] = {"event": [event, on_change]}
            if parent_ui and cmds.control(parent_ui, exists=True):
                kwargs["parent"] = parent_ui
            jobs.append(cmds.scriptJob(**kwargs))
        log.info("install_undo_watch: scriptJobs %s installed", jobs)
        return jobs
    except Exception:
        log.exception("install_undo_watch failed")
        return []


def remove_undo_watch(job_ids: list[int] | None) -> None:
    """Kill the scriptJobs created by :func:`install_undo_watch`."""
    for job_id in job_ids or []:
        remove_selection_watch(job_id)


def remove_selection_watch(job_id: int | None) -> None:
    """Kill a scriptJob created by :func:`install_selection_watch`."""
    if job_id is None or not is_maya():
        return
    try:
        import maya.cmds as cmds

        if cmds.scriptJob(exists=job_id):
            cmds.scriptJob(kill=job_id, force=True)
            log.info("remove_selection_watch: scriptJob %s killed", job_id)
    except Exception:
        log.exception("remove_selection_watch failed for job %s", job_id)


# ---------------------------------------------------------------------------
# workspaceControl docking
# ---------------------------------------------------------------------------

def show_as_workspace_control(
    install_dir: str | None = None, force_reload: bool = False
) -> None:
    """Open ControlMe as a fully dockable Maya workspaceControl.

    Behaves like native Maya panels (Outliner, Script Editor):
    - Can be docked, tabbed, or floated anywhere in the Maya UI.
    - Maya remembers its position across sessions (retain=True).

    Args:
        install_dir:  Path that contains the ``app/`` package.  Defaults
                      to the repo root inferred from this file's location.
        force_reload: When True the existing panel is destroyed and
                      recreated so hot-reloaded code takes effect.
                      Pass True from the Script Editor; leave False for
                      shelf-button / normal launches.

    Falls back to a plain floating window when called outside Maya.
    """
    import os

    if not is_maya():
        from control_me.views.main_view import ControlMe
        win = ControlMe()
        win.show()
        return

    import maya.cmds as cmds

    if install_dir is None:
        install_dir = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )

    exists = cmds.workspaceControl(WORKSPACE_CONTROL_NAME, exists=True)

    if exists and not force_reload:
        # Panel already exists — just raise it and refresh the content.
        # Re-apply the label so the docked tab picks up version bumps;
        # Maya only honors the label kwarg at creation otherwise.
        cmds.workspaceControl(
            WORKSPACE_CONTROL_NAME,
            edit=True,
            restore=True,
            label=f"{WINDOW_TITLE}  v{VERSION}",
        )
        _populate_workspace()
        return

    if exists:
        cmds.deleteUI(WORKSPACE_CONTROL_NAME)

    path_str = install_dir.replace("\\", "/")
    ui_script = (
        "import sys\n"
        "_p = r'{path}'\n"
        "if _p not in sys.path: sys.path.insert(0, _p)\n"
        "from control_me.views.maya_integration import _populate_workspace\n"
        "_populate_workspace()"
    ).format(path=path_str)

    cmds.workspaceControl(
        WORKSPACE_CONTROL_NAME,
        label=f"{WINDOW_TITLE}  v{VERSION}",
        dockToMainWindow=("right", 1),
        initialWidth=520,
        initialHeight=600,
        widthProperty="free",
        heightProperty="free",
        uiScript=ui_script,
        retain=True,  # saved in Maya's workspace layout → proper docking
    )
    # Re-apply the label. `retain=True` means Maya has this control's label
    # saved in the workspace layout, and on re-creation it restores that saved
    # value and DISCARDS the `label` kwarg above -- so after a version bump the
    # docked tab kept showing the previous version indefinitely, while the
    # widget's own windowTitle was already correct. Only an explicit edit
    # takes, which is the same reason the `exists and not force_reload` branch
    # above has to re-apply it too.
    cmds.workspaceControl(
        WORKSPACE_CONTROL_NAME,
        edit=True,
        label=f"{WINDOW_TITLE}  v{VERSION}",
    )
    _populate_workspace()


# Object name of the scroll area wrapping the docked panel, so a re-populate
# can find and drop the previous one along with the ControlMe inside it.
_SCROLL_NAME = "ControlMeScroll"


def wrap_in_scroll_area(widget: QtWidgets.QWidget) -> QtWidgets.QScrollArea:
    """Put ``widget`` in a scroll area that lets the dock shrink past it.

    Above the widget's own minimum size nothing changes: the scroll area
    resizes it to fill the dock and every layout compresses as before.
    Below it, the widget stays at its minimum and the scroll area clips
    it, showing a scrollbar to reach the rest -- requested live, so a
    docked panel can be dragged narrower than its content needs instead
    of stopping dead at that floor.
    """
    scroll = QtWidgets.QScrollArea()
    scroll.setObjectName(_SCROLL_NAME)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
    scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
    scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
    # No floor of its own: the viewport can get as small as the dock.
    scroll.setMinimumSize(0, 0)
    scroll.setWidget(widget)
    return scroll


def _populate_workspace() -> None:
    """Fill the workspaceControl with a fresh ControlMe widget.

    Called by ``show_as_workspace_control`` on first creation and by
    Maya's ``uiScript`` whenever the panel is restored (e.g. after
    toggling visibility or reopening the workspace layout).
    """
    # Lazy import to avoid a circular dependency with main_view.
    from control_me.views.main_view import ControlMe

    ptr = omui.MQtUtil.findControl(WORKSPACE_CONTROL_NAME)
    if not ptr:
        return

    parent = wrapInstance(int(ptr), QtWidgets.QWidget)

    # Remove any previously embedded ControlMe widget. Matched by class NAME,
    # not by the class object: a hot reload (force_reload, or purging
    # control_me.* from sys.modules) rebinds ControlMe to a fresh class, and
    # findChildren(ControlMe) then walks straight past the widgets built from
    # the old one — they stay embedded forever, holding their scriptJobs open.
    for child in parent.findChildren(QtWidgets.QWidget):
        if type(child).__name__ == ControlMe.__name__:
            child.close()
            child.setParent(None)
            child.deleteLater()
    # The scroll area each populate wraps the panel in (see
    # wrap_in_scroll_area) -- emptied above, removed here so reloads don't
    # stack empty ones in the dock.
    for child in parent.findChildren(QtWidgets.QScrollArea, _SCROLL_NAME):
        child.setParent(None)
        child.deleteLater()

    if parent.layout() is None:
        layout = QtWidgets.QVBoxLayout(parent)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

    widget = ControlMe(parent=parent, docked=True)
    widget.setSizePolicy(
        QtWidgets.QSizePolicy.Expanding,
        QtWidgets.QSizePolicy.Expanding,
    )
    parent.layout().addWidget(wrap_in_scroll_area(widget))
    widget.show()
