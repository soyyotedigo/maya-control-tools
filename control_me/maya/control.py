"""
Control — Maya rig control curve operations.

All public methods operate on Maya nodes via cmds.
This class is the bridge between the shape library and Maya.
"""
from __future__ import annotations

import maya.cmds as cmds

from control_me.logging_config import log
from control_me.maya import color, om2_utils
from control_me.model.shape_data import decode_cv_data, multi_curve_payload, shape_curves


def _create_curve_with_fallback(kwargs: dict, form: int) -> tuple[str, int]:
    """Create one curve via ``cmds.curve(**kwargs)``, retrying with
    progressively simpler kwargs if Maya rejects it outright, instead of
    letting one bad curve's stored geometry blow up the whole Replace/
    Combine operation it's part of.

    Reported live: a combined shape's own periodic (form=2) curve --
    stored with no explicit knot vector, relying on Maya to derive one
    from degree/point-count/periodic alone -- failed outright for one
    specific captured CV arrangement, even though the exact same points
    create fine as a flat, non-combined shape (isolated live in Maya:
    identical kwargs minus the transform-level ``name``). Retried here,
    in order: (1) as given; (2) with ``periodic`` dropped -- a periodic
    curve's implicit knot derivation is the likelier failure point, and
    the caller reconnects the endpoints with ``closeCurve`` afterward
    instead, the same lossy-but-always-works path form=1 already uses;
    (3) with ``knot`` dropped too, in case the stored knot vector itself
    (not the periodic flag) is what Maya actually rejected. Only if
    every fallback also fails does the ``RuntimeError`` propagate, same
    as before any of this existed.

    Returns ``(curve_name, form)`` -- ``form`` may come back lower than
    what was asked for (2 -> 1) if a periodic-curve fallback had to kick
    in, so the caller knows whether it still needs to call closeCurve.
    """
    attempts = [(dict(kwargs), form)]
    if kwargs.get("periodic"):
        no_periodic = {k: v for k, v in kwargs.items() if k != "periodic"}
        attempts.append((no_periodic, 1))
    if kwargs.get("knot"):
        no_knot = {k: v for k, v in attempts[-1][0].items() if k != "knot"}
        attempts.append((no_knot, attempts[-1][1]))

    last_error: RuntimeError | None = None
    for i, (attempt_kwargs, attempt_form) in enumerate(attempts):
        try:
            return cmds.curve(**attempt_kwargs), attempt_form
        except RuntimeError as exc:
            last_error = exc
            if i < len(attempts) - 1:
                log.warning(
                    "Control.create_from_db: cmds.curve failed (%s), "
                    "retrying with simpler parameters", exc
                )
    assert last_error is not None  # attempts is never empty
    raise last_error


def _rgb_override_or_none(shape: str) -> tuple[float, float, float] | None:
    """A shape's own override color as (r, g, b), or None when unset or
    index-based -- see get_all_shapes_data's own comment for why."""
    attrs = color.read_override_color(shape)
    if not attrs or not attrs.get("overrideRGBColors"):
        return None
    return (attrs["overrideColorR"], attrs["overrideColorG"], attrs["overrideColorB"])


def list_curve_shapes(mc, node: str, visible_only: bool = False) -> list:
    """``node``'s nurbsCurve shapes as full paths.

    ``visible_only`` drops intermediate ("Orig") shapes left by deformer
    history. ``mc`` is the caller's own ``maya.cmds`` reference, as in
    ``selected_transforms``, so a test's per-module ``cmds`` patch applies.
    """
    shapes = mc.listRelatives(node, shapes=True, type="nurbsCurve",
                              fullPath=True) or []
    if not visible_only:
        return shapes
    keep = []
    for sh in shapes:
        try:
            if mc.getAttr(f"{sh}.intermediateObject"):
                continue
        except Exception:
            pass
        keep.append(sh)
    return keep


def _add_curve_shapes(node: str, curves: list) -> None:
    """Build each ``shape_curves``-style curve dict and parent its shape
    under ``node``, applying a curve's own override color when it has one."""
    for s_data in curves:
        d = s_data.get("degree", 1)
        pts = [list(p) for p in s_data["cv_positions"]]
        form = s_data.get("form", 0)
        kwargs = {"degree": d, "point": pts}
        k = s_data.get("knots")
        # Guard: only pass knots when the stored length is correct.
        if k and len(k) == len(pts) + d - 1:
            kwargs["knot"] = k
        # form=2 (periodic) → use cmds.curve(periodic=True) directly.
        # This avoids creating an open curve then calling closeCurve,
        # which would distort the shape (preserveShape=0 is lossy).
        if form == 2:
            kwargs["periodic"] = True
        curve, effective_form = _create_curve_with_fallback(kwargs, form)
        if effective_form == 1:
            # form=1 (closed, non-periodic): connect endpoints only.
            cmds.closeCurve(curve, ch=False, preserveShape=1,
                            replaceOriginal=True)
        curve_color = s_data.get("color")
        for sh in (cmds.listRelatives(curve, shapes=True, fullPath=True) or []):
            new_sh = cmds.parent(sh, node, relative=True, shape=True)
            if curve_color and new_sh:
                color.set_override_rgb(new_sh, curve_color)
        cmds.delete(curve)


class Control:
    """Represents a rig control curve in the Maya scene."""

    def __init__(self, name: str = "control"):
        self.name = name

    # ------------------------------------------------------------------
    # Color
    # ------------------------------------------------------------------

    def set_color(self, rgb: tuple) -> None:
        """Override the display color of the control's shapes.

        Args:
            rgb: Tuple of (r, g, b) floats in 0-1 range.
        """
        shapes = cmds.listRelatives(self.name, shapes=True, fullPath=True) or []
        if shapes:
            color.set_override_rgb(shapes, rgb)

    # ------------------------------------------------------------------
    # Geometry queries
    # ------------------------------------------------------------------

    def get_shapes(self) -> list:
        return cmds.listRelatives(self.name, shapes=True, fullPath=True) or []

    def get_curve_shapes(self) -> list:
        """Non-intermediate nurbsCurve shapes only.

        Serialization must ignore intermediate "Orig" shapes left behind by
        deformer history, otherwise the saved shape count won't match what a
        snapshot restore sees (it only ever touches deformable curve shapes).
        """
        return list_curve_shapes(cmds, self.name, visible_only=True)

    def get_bounding_box(self) -> tuple:
        return cmds.exactWorldBoundingBox(self.name)

    def get_dimensions(self) -> tuple:
        bb = self.get_bounding_box()
        return bb[3] - bb[0], bb[4] - bb[1], bb[5] - bb[2]

    def get_max_dimension(self) -> float:
        return max(self.get_dimensions())

    def get_scale_factor(self) -> float:
        max_dim = self.get_max_dimension()
        return 0.0 if max_dim == 0 else 1.0 / max_dim

    def normalize_scale(self) -> None:
        """Scale the control so its largest dimension is 1 unit."""
        factor = self.get_scale_factor()
        if factor:
            cmds.scale(factor, factor, factor, self.name)
            cmds.makeIdentity(self.name, apply=True, t=1, r=1, s=1, n=0)

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------

    def get_cv_positions(self) -> list:
        """Return CV world positions as a list of (x, y, z) tuples.

        Uses openMaya API 2.0 (MFnNurbsCurve) for a single bulk read instead of
        one cmds.xform call per CV.  Falls back to cmds in standalone/mock mode.
        """
        shapes = self.get_shapes()
        if not shapes:
            return []
        try:
            positions = om2_utils.get_nurbs_cv_positions_or_none(
                shapes[0], space=om2_utils.WORLD_SPACE
            )
        except Exception:
            positions = None
        if positions is not None:
            return positions
        cvs = cmds.ls(f"{shapes[0]}.cv[*]", flatten=True)
        return [tuple(cmds.xform(cv, query=True, worldSpace=True, translation=True))
                for cv in cvs]

    def get_all_shapes_data(self, space: str = "world") -> list:
        """Return a list of dicts, one per NurbsCurve shape under this transform.

        Each dict has: cv_positions (list of (x,y,z)), degree (int), knots (list).

        ``space`` controls the coordinate frame CVs are returned in:
        ``"world"`` (default, back-compat) or ``"object"`` (local to the
        transform). Snapshots use object space so loads restore a shape
        glued to the target's current TRS without visual drift.

        Uses openMaya API 2.0 (MFnNurbsCurve) for bulk CV + knot reads.
        Falls back to cmds in standalone/mock mode.
        """
        result = []
        for shape in self.get_curve_shapes():
            mspace = om2_utils.OBJECT_SPACE if space == "object" else om2_utils.WORLD_SPACE
            try:
                data = om2_utils.get_nurbs_curve_data_or_none(shape, space=mspace)
            except Exception:
                data = None
            if data is not None:
                cv_pos = data["cv_positions"]
                degree = data["degree"]
                knots  = data["knots"]              # actual stored knot vector
                form   = cmds.getAttr(f"{shape}.form")
            else:
                cvs = cmds.ls(f"{shape}.cv[*]", flatten=True)
                xform_kwargs = ({"objectSpace": True} if space == "object"
                                else {"worldSpace": True})
                cv_pos = [
                    tuple(cmds.xform(cv, query=True, translation=True, **xform_kwargs))
                    for cv in cvs
                ]
                degree = cmds.getAttr(f"{shape}.degree")
                form   = cmds.getAttr(f"{shape}.form")
                knots  = list(range(len(cv_pos) + degree - 1))
            result.append({
                "cv_positions": cv_pos,
                "degree": degree,
                "knots": knots,
                "form": form,
                # An RGB override, as the same (r, g, b) tuple shape_data.py
                # stores everywhere else -- None when unset OR when it's an
                # index-based override (Maya's 0-31 color palette), which
                # the library's plain-RGB "color" has no slot for. Read via
                # Create from Selection / from edges, this is the one place
                # a scene control's own color ever reaches shapes_data --
                # nothing here read it before, so a colored control saved
                # to the library came back out with no color at all,
                # multi-curve or not.
                "color": _rgb_override_or_none(shape),
            })
        return result

    def get_position(self) -> tuple:
        """Return the world-space position of the transform node."""
        pos = cmds.xform(self.name, query=True, worldSpace=True, translation=True)
        return tuple(pos)

    def get_degree(self) -> int:
        """Return the degree of the first curve shape."""
        shapes = self.get_shapes()
        if not shapes:
            return 1
        return cmds.getAttr(f"{shapes[0]}.degree")

    def get_knots(self) -> list:
        """Return the knot vector of the first curve shape."""
        shapes = self.get_shapes()
        if not shapes:
            return []
        cvs = cmds.ls(f"{shapes[0]}.cv[*]", flatten=True)
        degree = cmds.getAttr(f"{shapes[0]}.degree")
        # Maya requires: len(knots) == len(CVs) + degree - 1
        return list(range(len(cvs) + degree - 1))

    def to_dict(self) -> dict:
        """Serialize control data for saving to the library."""
        cv_positions = self.get_cv_positions()
        return {
            "name": self.name,
            "cv_positions": cv_positions,
            "cv_count": len(cv_positions),
            "degree": self.get_degree(),
            "knots": self.get_knots(),
            "position": self.get_position(),
            "bounding_box": self.get_bounding_box(),
        }

    # ------------------------------------------------------------------
    # Class helpers
    # ------------------------------------------------------------------

    @classmethod
    def create_from_db(cls, shape_dict: dict) -> str:
        """Create a Maya curve from a database shape dict.

        Uses the stored CV positions and degree rather than the static
        SHAPES dict, so custom user shapes are supported too.

        A multi-curve shape (the "shapes" key, or a v2 "cv_data") applies
        each curve's own override color right after parenting its shape
        node, when that curve carries one -- see combine_shapes in
        shape_service.py, the one writer of per-curve color. The
        transform's own overall color (shape_dict["color"]) is applied
        separately by callers (create.py, replace.py) and is skipped
        there when None, which a combined shape's own row always is.

        Returns:
            The name of the created transform node.
        """
        import json

        label = shape_dict.get("label", "control")
        node_name = label.replace(" ", "_") + "_CTRL"

        # ``shapes`` key: list of dicts from get_all_shapes_data() — used when
        # replace_control is called with a live-captured shape rather than a DB row.
        shapes_list = shape_dict.get("shapes")
        if shapes_list:
            node = cmds.createNode("transform", name=node_name)
            _add_curve_shapes(node, shapes_list)
            cmds.xform(node, centerPivots=True)
            return node

        cv_raw = decode_cv_data(shape_dict.get("cv_data") or None)
        degree = shape_dict.get("degree", 1)
        knots_raw = shape_dict.get("knots")
        knots = json.loads(knots_raw) if knots_raw else None

        if cv_raw is None:
            # Circle — no CV data stored, use cmds.circle
            node = cmds.circle(
                name=node_name,
                radius=1.0,
                normal=(0, 1, 0),
                constructionHistory=False,
            )[0]
        elif multi_curve_payload(cv_raw) is not None:
            # Multi-shape: create a transform and parent each curve as a shape.
            node = cmds.createNode("transform", name=node_name)
            _add_curve_shapes(node, shape_curves(cv_raw, degree))
        else:
            single = shape_curves(cv_raw, degree)[0]
            cv_raw, single_form = single["cv_positions"], single["form"]
            kwargs = {"name": node_name, "degree": degree, "point": cv_raw}
            # Guard: only pass knots when the stored length is correct.
            if knots and len(knots) == len(cv_raw) + degree - 1:
                kwargs["knot"] = knots
            if single_form == 2:
                # Periodic: pass periodic=True so the curve is created
                # correctly in one step, avoiding the open→closeCurve path
                # that distorts the shape.
                kwargs["periodic"] = True
            node, effective_form = _create_curve_with_fallback(kwargs, single_form)
            if effective_form == 1:
                # Closed (non-periodic): connect endpoints, preserve shape.
                cmds.closeCurve(node, ch=False, preserveShape=1,
                                replaceOriginal=True)

        cmds.xform(node, centerPivots=True)
        return node
