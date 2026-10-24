"""Undo chunk context manager (single Ctrl+Z per operation)."""
from __future__ import annotations

import contextlib
from typing import Generator

import maya.cmds as cmds


def open_undo_chunk(mc, name: str) -> None:
    """Open a named undo chunk on ``mc`` (the ``maya.cmds`` module the
    caller uses); a no-op outside Maya. Pair with ``close_undo_chunk``."""
    from control_me.compat import is_maya
    if is_maya():
        mc.undoInfo(openChunk=True, chunkName=name)


def close_undo_chunk(mc) -> None:
    """Close the chunk ``open_undo_chunk`` opened; a no-op outside Maya."""
    from control_me.compat import is_maya
    if is_maya():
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
