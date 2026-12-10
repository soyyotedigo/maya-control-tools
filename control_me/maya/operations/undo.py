"""Undo chunk context manager (single Ctrl+Z per operation)."""
from __future__ import annotations

import contextlib
from typing import Generator

import maya.cmds as cmds

# The selection each open chunk started with, innermost last, with
# whether Maya was in object selection mode then.
_selections_at_open: list = []


def _is_component(name: str) -> bool:
    # Node names cannot hold a ".", so one means a component: "ctl.cv[0:7]".
    return "." in name


def _give_back_selection(mc, before: list) -> None:
    """Undo a selection the operation's own commands made.

    Aztek (a Maya-based application) selects the components that
    ``move``/``rotate``/``scale`` act on, where Maya leaves the selection
    alone: after Rotate the user had CVs selected instead of the control,
    and the next button failed on them. Only a switch to components is
    reverted -- an operation that selects nodes on purpose (Create selects
    the new control) keeps that.
    """
    after = mc.ls(selection=True, long=True) or []
    if not any(_is_component(n) for n in after) or any(_is_component(n) for n in before):
        return
    still_there = [n for n in before if mc.objExists(n)]
    if still_there:
        mc.select(still_there, replace=True)
    else:
        mc.select(clear=True)


def _in_object_mode(mc) -> bool:
    return bool(mc.selectMode(query=True, object=True))


def _give_back_object_mode(mc, was_object_mode: bool) -> None:
    """Put Maya back in object selection mode if the operation left it.

    Aztek switches to component mode the moment a command selects a
    component -- and ``move`` of CVs selects them -- and stays there: after
    dropping a shape into the viewport the user was left picking CVs
    instead of controls. Maya never switches on its own.
    """
    if was_object_mode and not _in_object_mode(mc):
        mc.selectMode(object=True)


def open_undo_chunk(mc, name: str) -> None:
    """Open a named undo chunk on ``mc`` (the ``maya.cmds`` module the
    caller uses); a no-op outside Maya. Pair with ``close_undo_chunk``."""
    from control_me.compat import is_maya
    if is_maya():
        mc.undoInfo(openChunk=True, chunkName=name)
        _selections_at_open.append((list(mc.ls(selection=True, long=True) or []),
                                    _in_object_mode(mc)))


def close_undo_chunk(mc) -> None:
    """Close the chunk ``open_undo_chunk`` opened; a no-op outside Maya.

    Gives the selection back first, inside the chunk, so one Ctrl+Z still
    undoes the whole operation (see _give_back_selection).
    """
    from control_me.compat import is_maya
    if is_maya():
        if _selections_at_open:
            selection, object_mode = _selections_at_open.pop()
            _give_back_selection(mc, selection)
            _give_back_object_mode(mc, object_mode)
        mc.undoInfo(closeChunk=True)


@contextlib.contextmanager
def undo_chunk(name: str) -> Generator[None, None, None]:
    """Wrap Maya commands so the entire operation is undone in one Ctrl+Z.

    Usage::

        with undo_chunk("Create Control"):
            cmds.curve(...)
            cmds.parent(...)

    Safe to call in a non-Maya environment (becomes a no-op there).
    """
    open_undo_chunk(cmds, name)
    try:
        yield
    finally:
        close_undo_chunk(cmds)
