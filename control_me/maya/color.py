"""Shape-level colour override helpers.

Single source of truth for reading, applying, setting, and resetting the
``overrideEnabled``/``overrideRGBColors``/``overrideColor*`` attrs on
nurbsCurve shapes — used by ``replace_control``, mirror, scene snapshots,
and the toolbar recolor actions.
"""

from __future__ import annotations

import maya.cmds as cmds

from control_me.logging_config import log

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


_SET_RGB_ATTRS = ("overrideEnabled", "overrideRGBColors") + _RGB_ATTRS


def _settable(plug: str) -> bool:
    try:
        return bool(cmds.getAttr(plug, settable=True))
    except Exception:  # a host without the flag: let setAttr decide
        return True


def set_override_rgb(shapes: list[str], rgb: tuple[float, float, float]) -> None:
    """Enable RGB colour override on every shape and set it to *rgb*.

    A shape whose override the rig owns (a display layer holding the shape,
    a locked or connected attr) is left as it is and logged: it would
    otherwise stop the whole batch half-way, as Emma's root control did.
    """
    for sh in shapes:
        blocked = [a for a in _SET_RGB_ATTRS if not _settable(f"{sh}.{a}")]
        if blocked:
            log.warning("%s: colour not changed -- %s is locked or driven by the rig "
                        "(a display layer?).", sh.rpartition("|")[2], blocked[0])
            continue
        cmds.setAttr(f"{sh}.overrideEnabled", True)
        cmds.setAttr(f"{sh}.overrideRGBColors", True)
        cmds.setAttr(f"{sh}.overrideColorR", rgb[0])
        cmds.setAttr(f"{sh}.overrideColorG", rgb[1])
        cmds.setAttr(f"{sh}.overrideColorB", rgb[2])


def reset_override(shapes: list[str]) -> None:
    """Disable the colour override on every shape."""
    for sh in shapes:
        cmds.setAttr(f"{sh}.overrideEnabled", False)


# Drawing-override attrs that do something other than colour. A rig may
# drive or set any of them (an IK/FK switch hiding a control through
# overrideVisibility), and they only work while overrideEnabled is on.
_NON_COLOR_OVERRIDES = (
    ("overrideVisibility", True),
    ("overrideDisplayType", 0),
    ("overrideLevelOfDetail", 0),
    ("overrideShading", True),
    ("overrideTexturing", True),
    ("overridePlayback", True),
)


def _override_does_more_than_color(shape: str) -> bool:
    plugs = [f"{shape}.overrideEnabled"] + [f"{shape}.{a}" for a, _ in _NON_COLOR_OVERRIDES]
    if any(cmds.listConnections(p, source=True, destination=False) for p in plugs
           if cmds.objExists(p)):
        return True
    return any(cmds.getAttr(f"{shape}.{attr}") != default
               for attr, default in _NON_COLOR_OVERRIDES
               if cmds.objExists(f"{shape}.{attr}"))


def clear_override_color(shapes: list[str]) -> None:
    """Take the colour off every shape without touching what else its
    drawing override does: when the override also hides, templates or
    otherwise changes the shape, it stays on and only the colour resets."""
    for sh in shapes:
        if not cmds.getAttr(f"{sh}.overrideEnabled"):
            continue
        if _override_does_more_than_color(sh):
            cmds.setAttr(f"{sh}.overrideRGBColors", False)
            cmds.setAttr(f"{sh}.overrideColor", 0)
        else:
            cmds.setAttr(f"{sh}.overrideEnabled", False)
