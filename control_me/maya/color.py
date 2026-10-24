"""Shape-level colour override helpers.

Single source of truth for reading, applying, setting, and resetting the
``overrideEnabled``/``overrideRGBColors``/``overrideColor*`` attrs on
nurbsCurve shapes — used by ``replace_control``, mirror, scene snapshots,
and the toolbar recolor actions.
"""

from __future__ import annotations

import maya.cmds as cmds

_RGB_ATTRS = ("overrideColorR", "overrideColorG", "overrideColorB")


def read_override_color(shape: str, *, strict: bool = False) -> dict | None:
    """Capture a shape's override-colour attrs, or None when not overridden.

    Returns ``None`` when ``overrideEnabled`` is False/unset, so unset
    controls round-trip as unset (instead of being forced to black).
    """
    try:
        if not cmds.getAttr(f"{shape}.overrideEnabled"):
            return None
        attrs: dict[str, bool | int | float] = {
            "overrideEnabled": True,
            "overrideRGBColors": bool(cmds.getAttr(f"{shape}.overrideRGBColors")),
            "overrideColor": int(cmds.getAttr(f"{shape}.overrideColor")),
        }
        for attr in _RGB_ATTRS:
            attrs[attr] = float(cmds.getAttr(f"{shape}.{attr}"))
        return attrs
    except Exception:
        if strict:
            raise
        return None


def apply_override_color(shapes: list[str], attrs: dict | None, *, strict: bool = False) -> None:
    """Write every captured override attr from *attrs* onto each shape."""
    if not attrs:
        if strict:
            for shape in shapes:
                cmds.setAttr(f"{shape}.overrideEnabled", False)
        return
    for sh in shapes:
        for attr, value in attrs.items():
            try:
                cmds.setAttr(f"{sh}.{attr}", value)
            except Exception:
                if strict:
                    raise
                pass


def set_override_rgb(shapes: list[str], rgb: tuple[float, float, float]) -> None:
    """Enable RGB colour override on every shape and set it to *rgb*."""
    for sh in shapes:
        cmds.setAttr(f"{sh}.overrideEnabled", True)
        cmds.setAttr(f"{sh}.overrideRGBColors", True)
        cmds.setAttr(f"{sh}.overrideColorR", rgb[0])
        cmds.setAttr(f"{sh}.overrideColorG", rgb[1])
        cmds.setAttr(f"{sh}.overrideColorB", rgb[2])


def reset_override(shapes: list[str]) -> None:
    """Disable the colour override on every shape."""
    for sh in shapes:
        cmds.setAttr(f"{sh}.overrideEnabled", False)
