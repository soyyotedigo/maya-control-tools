"""Tests for ``control_me.maya.scene_snapshot`` — no Maya required.

Patches ``control_me.maya.scene_snapshot.cmds`` (and the ``Control`` it uses)
so the save/load round-trip can be exercised against an in-memory fake
scene.
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

# Inject the Maya mock so anything in the module path that imports
# ``maya.cmds`` at module level resolves to the stub.
import control_me.compat

control_me.compat.ensure_maya_mock()


# ---------------------------------------------------------------------------
# Fake scene fixture
# ---------------------------------------------------------------------------


class FakeScene:
    """Tiny scene model: transforms own one nurbsCurve shape, with attrs."""

    def __init__(self):
        # transform_long → {"shape": str, "color": dict|None, "trs": dict,
        #                    "locked": set[str]}
        self.transforms: dict[str, dict] = {}
        # attr full name (transform.attrName) → value
        self.attr_values: dict[str, object] = {}
        # Long paths of the "selected" transforms, for selected_transforms().
        self.selection: list[str] = []
        # transforms whose .translate/.rotate/.scale are returned as tuples
        # by getAttr (Maya returns a list containing one 3-tuple).

    # ---- scene authoring helpers -----------------------------------------
    def add_control(
        self,
        name: str,
        *,
        parent: str = "",
        uuid: str | None = None,
        translate=(0, 0, 0),
        rotate=(0, 0, 0),
        scale=(1, 1, 1),
        color: dict | None = None,
        locked: set[str] | None = None,
    ):
        """Add a control. ``parent`` is a long path, so two controls can
        share a short name under different parents — the case that used to
        silently drop one of them from the snapshot."""
        long_path = f"{parent}|{name}"
        shape = f"{long_path}|{name}Shape"
        self.transforms[long_path] = {
            "short": name,
            "shape": shape,
            "uuid": uuid or f"UUID-{len(self.transforms)}-{name}",
            "color": color,
            "trs": {"translate": list(translate), "rotate": list(rotate), "scale": list(scale)},
            "pivot": {
                "rotatePivot": [0.0, 0.0, 0.0],
                "scalePivot": [0.0, 0.0, 0.0],
                "rotatePivotTranslate": [0.0, 0.0, 0.0],
                "scalePivotTranslate": [0.0, 0.0, 0.0],
            },
            "locked": locked or set(),
        }
        return long_path

    def rename(self, long_path: str, new_short: str) -> str:
        """Rename in place, keeping the UUID — what Maya does."""
        entry = self.transforms.pop(long_path)
        parent = long_path.rpartition("|")[0]
        new_path = f"{parent}|{new_short}"
        entry["short"] = new_short
        entry["shape"] = f"{new_path}|{new_short}Shape"
        self.transforms[new_path] = entry
        return new_path

    # ---- cmds stub --------------------------------------------------------
    def build_cmds_mock(self) -> MagicMock:
        scene = self

        m = MagicMock()

        def resolve(query):
            """Long path wins, then UUID, then short name — as Maya's ls does."""
            if query in scene.transforms:
                return [query]
            by_uuid = [lp for lp, t in scene.transforms.items() if t.get("uuid") == query]
            if by_uuid:
                return by_uuid
            return [lp for lp, t in scene.transforms.items() if t["short"] == query]

        def ls(*args, **kwargs):
            if kwargs.get("selection"):
                return list(scene.selection)
            if kwargs.get("type") == "nurbsCurve":
                return [t["shape"] for t in scene.transforms.values()]
            if args:
                hits = resolve(args[0])
                if kwargs.get("uuid"):
                    return [scene.transforms[lp]["uuid"] for lp in hits]
                return hits
            return []

        def listRelatives(node, **kwargs):
            if kwargs.get("parent"):
                for lp, t in scene.transforms.items():
                    if node == t["shape"]:
                        return [lp]
                return []
            if kwargs.get("shapes"):
                t = scene.transforms.get(node)
                return [t["shape"]] if t else []
            return []

        def getAttr(attr, **kwargs):
            # Locked queries.
            if kwargs.get("lock"):
                node, _, channel = attr.partition(".")
                t = scene.transforms.get(node)
                return bool(t and channel in t["locked"])

            # intermediateObject probe — never intermediate in our fake.
            if attr.endswith(".intermediateObject"):
                return False

            node, _, channel = attr.partition(".")

            # TRS reads — getAttr on .translate / .rotate / .scale returns
            # [(x, y, z)] in real Maya.
            if channel in ("rotatePivot", "scalePivot",
                           "rotatePivotTranslate", "scalePivotTranslate"):
                t = scene.transforms.get(node)
                return [tuple(t["pivot"][channel])] if t else [(0.0, 0.0, 0.0)]

            if channel in ("translate", "rotate", "scale"):
                t = scene.transforms.get(node)
                if t:
                    return [tuple(t["trs"][channel])]
                # Maybe queried on a shape's parent transform via path.
                for lp, td in scene.transforms.items():
                    if lp == node:
                        return [tuple(td["trs"][channel])]
                return [(0.0, 0.0, 0.0)]

            # Colour override probes — these run against the shape.
            for lp, t in scene.transforms.items():
                if attr.startswith(t["shape"]):
                    suffix = attr.split(".", 1)[1]
                    color = t["color"]
                    if suffix == "overrideEnabled":
                        return bool(color)
                    if color is None:
                        return 0
                    return color.get(suffix, 0)

            return scene.attr_values.get(attr, 0)

        def setAttr(attr, *value, **kwargs):
            node, _, channel = attr.partition(".")
            t = scene.transforms.get(node)
            if t:
                if channel in t["pivot"]:
                    t["pivot"][channel] = [float(v) for v in value]
                    return
                if channel in ("translateX", "translateY", "translateZ"):
                    idx = "XYZ".index(channel[-1])
                    t["trs"]["translate"][idx] = float(value[0])
                    return
                if channel in ("rotateX", "rotateY", "rotateZ"):
                    idx = "XYZ".index(channel[-1])
                    t["trs"]["rotate"][idx] = float(value[0])
                    return
                if channel in ("scaleX", "scaleY", "scaleZ"):
                    idx = "XYZ".index(channel[-1])
                    t["trs"]["scale"][idx] = float(value[0])
                    return
            # Colour override writes — store on the relevant transform's color.
            for lp, td in scene.transforms.items():
                if attr.startswith(td["shape"]):
                    suffix = attr.split(".", 1)[1]
                    if td["color"] is None:
                        td["color"] = {}
                    td["color"][suffix] = value[0]
                    return
            scene.attr_values[attr] = value[0] if len(value) == 1 else value

        m.ls.side_effect = ls
        m.listRelatives.side_effect = listRelatives
        m.getAttr.side_effect = getAttr
        m.setAttr.side_effect = setAttr
        m.connectionInfo.return_value = False
        m.listConnections.return_value = None  # nothing in the rig reads these curves
        m.listHistory.return_value = []
        m.curve.side_effect = lambda **kw: "tempCurve#"
        m.delete.return_value = None
        m.parent.return_value = None
        m.undoInfo.return_value = None
        m.file.return_value = "untitled.ma"
        return m


# ---------------------------------------------------------------------------
# get_all_shapes_data stub — keeps tests independent of Control internals
# ---------------------------------------------------------------------------


def _stub_control_class():
    """Patch ``Control.get_all_shapes_data`` to return a deterministic shape."""
    fake_shape = {
        "cv_positions": [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0)],
        "degree": 1,
        "knots": [0, 1, 2],
        "form": 0,
    }
    inst = MagicMock()
    inst.get_all_shapes_data.return_value = [fake_shape]
    return MagicMock(return_value=inst), fake_shape


@pytest.fixture
def scoped_scene(monkeypatch):
    from control_me.maya import scene_snapshot

    scene = FakeScene()
    active = scene.add_control("active_ctl")
    other = scene.add_control("other_ctl")
    commands = scene.build_cmds_mock()
    commands.listConnections.return_value = []
    control, shape = _stub_control_class()
    monkeypatch.setattr(scene_snapshot, "cmds", commands)
    monkeypatch.setattr(scene_snapshot.color_utils, "cmds", commands)
    monkeypatch.setattr(scene_snapshot, "Control", control)
    return scene_snapshot, scene, commands, control, active, other


def test_component_save_is_explicit_and_preserves_absent_records(scoped_scene, tmp_path):
    snapshot, scene, commands, _, active, other = scoped_scene
    path = str(tmp_path / "controls.json")
    snapshot.save_component_snapshot(path, [other])
    before = json.loads((tmp_path / "controls.json").read_text())["controls"][0]
    snapshot.save_component_snapshot(path, [active])
    entries = json.loads((tmp_path / "controls.json").read_text())["controls"]
    assert entries[0] == before
    assert [entry["name"] for entry in entries] == ["other_ctl", "active_ctl"]
    assert entries[1]["shape_names"] == ["active_ctlShape"]
    assert all("transform" not in entry for entry in entries)


def test_component_save_does_not_replace_absent_record_by_uuid(scoped_scene, tmp_path):
    snapshot, scene, commands, _, active, other = scoped_scene
    path = tmp_path / "controls.json"
    snapshot.save_component_snapshot(str(path), [other])
    document = json.loads(path.read_text())
    document["controls"][0]["uuid"] = scene.transforms[active]["uuid"]
    path.write_text(json.dumps(document))
    absent = document["controls"][0]
    snapshot.save_component_snapshot(str(path), [active])
    entries = json.loads(path.read_text())["controls"]
    assert entries[0] == absent
    assert len(entries) == 2


def test_component_load_ignores_uuid_outside_exact_scope(scoped_scene, tmp_path, monkeypatch):
    snapshot, scene, commands, _, active, other = scoped_scene
    path = tmp_path / "controls.json"
    snapshot.save_component_snapshot(str(path), [active, other])
    document = json.loads(path.read_text())
    document["controls"][0]["uuid"] = scene.transforms[other]["uuid"]
    path.write_text(json.dumps(document))
    applied = []
    monkeypatch.setattr(
        snapshot, "_apply_shapes_data", lambda node, *args, **kwargs: applied.append(node)
    )
    result = snapshot.load_component_snapshot(str(path), [active])
    assert applied == [active]
    assert result.replaced == ["active_ctl"]
    assert result.matched_by == {active: "name"}


def test_component_save_rejects_ambiguous_or_empty_control_without_writing(scoped_scene, tmp_path):
    snapshot, scene, commands, control, active, other = scoped_scene
    scene.add_control("active_ctl", parent="|another")
    path = str(tmp_path / "controls.json")
    with pytest.raises(ValueError, match="Expected one explicit"):
        snapshot.save_component_snapshot(path, ["active_ctl"])
    control.return_value.get_all_shapes_data.return_value = []
    with pytest.raises(ValueError, match="no curve shapes"):
        snapshot.save_component_snapshot(path, [active])
    assert not (tmp_path / "controls.json").exists()


def test_component_load_preflights_every_record_before_writes(scoped_scene, tmp_path):
    snapshot, _, commands, _, active, other = scoped_scene
    path = tmp_path / "controls.json"
    snapshot.save_component_snapshot(str(path), [active, other])
    document = json.loads(path.read_text())
    document["controls"][1]["shapes"][0]["cv_positions"][0][0] = float("nan")
    path.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="Invalid snapshot curve"):
        snapshot.load_component_snapshot(str(path), [active, other])
    commands.xform.assert_not_called()
    commands.delete.assert_not_called()


def test_component_load_rejects_connected_topology_rebuild(scoped_scene, tmp_path):
    snapshot, _, commands, control, active, _ = scoped_scene
    path = str(tmp_path / "controls.json")
    snapshot.save_component_snapshot(path, [active])
    control.return_value.get_all_shapes_data.return_value = []
    commands.listConnections.return_value = ["curveInfo1"]
    with pytest.raises(ValueError, match="connected or protected"):
        snapshot.load_component_snapshot(path, [active], allow_rebuild=True)
    commands.delete.assert_not_called()


def test_component_load_propagates_cv_write_failure(scoped_scene, tmp_path, monkeypatch):
    snapshot, _, commands, _, active, _ = scoped_scene
    path = str(tmp_path / "controls.json")
    snapshot.save_component_snapshot(path, [active])
    monkeypatch.setattr(snapshot, "_topology_matches", lambda *args: True)
    commands.xform.side_effect = RuntimeError("CV is locked")
    with pytest.raises(RuntimeError, match="CV is locked"):
        snapshot.load_component_snapshot(path, [active])


def test_component_load_resets_disabled_color_override(scoped_scene, tmp_path, monkeypatch):
    snapshot, scene, commands, _, active, _ = scoped_scene
    path = str(tmp_path / "controls.json")
    snapshot.save_component_snapshot(path, [active])
    scene.transforms[active]["color"] = {"overrideEnabled": True}
    monkeypatch.setattr(snapshot, "_topology_matches", lambda *args: True)
    snapshot.load_component_snapshot(path, [active])
    assert scene.transforms[active]["color"]["overrideEnabled"] is False


# ---------------------------------------------------------------------------
# 1. save_scene_snapshot — writes valid JSON with expected payload
# ---------------------------------------------------------------------------


def test_save_scene_snapshot_writes_payload(tmp_path):
    from control_me.maya import scene_snapshot

    scene = FakeScene()
    scene.add_control(
        "arm_L_CTRL",
        translate=(1.0, 2.0, 3.0),
        color={
            "overrideEnabled": True,
            "overrideRGBColors": True,
            "overrideColor": 0,
            "overrideColorR": 1.0,
            "overrideColorG": 0.0,
            "overrideColorB": 0.0,
        },
    )
    scene.add_control("hip_CTRL")

    cmds_mock = scene.build_cmds_mock()
    ControlMock, fake_shape = _stub_control_class()

    dest = tmp_path / "snap.json"
    with patch.object(scene_snapshot, "cmds", cmds_mock), patch.object(
        scene_snapshot.color_utils, "cmds", cmds_mock
    ), patch.object(scene_snapshot, "Control", ControlMock):
        result = scene_snapshot.save_scene_snapshot(str(dest))

    assert result.count == 2
    assert set(result.saved) == {"arm_L_CTRL", "hip_CTRL"}

    payload = json.loads(dest.read_text())
    assert payload["format"] == scene_snapshot.SNAPSHOT_FORMAT
    assert payload["version"] == scene_snapshot.SNAPSHOT_VERSION
    names = [c["name"] for c in payload["controls"]]
    assert set(names) == {"arm_L_CTRL", "hip_CTRL"}

    arm = next(c for c in payload["controls"] if c["name"] == "arm_L_CTRL")
    assert "transform" not in arm  # TRS is intentionally not captured
    assert arm["colors"][0]["overrideColorR"] == 1.0
    assert arm["shapes"][0]["degree"] == 1


# ---------------------------------------------------------------------------
# 1b. save_selection_snapshot — only the selected controls are saved
# ---------------------------------------------------------------------------


def test_save_selection_snapshot_only_saves_selected(tmp_path):
    from control_me.maya import scene_snapshot

    scene = FakeScene()
    scene.add_control("arm_L_CTRL")
    hip = scene.add_control("hip_CTRL")
    scene.selection = [hip]  # only hip_CTRL is selected

    cmds_mock = scene.build_cmds_mock()
    ControlMock, _ = _stub_control_class()

    dest = tmp_path / "sel_snap.json"
    with patch.object(scene_snapshot, "cmds", cmds_mock), patch.object(
        scene_snapshot.color_utils, "cmds", cmds_mock
    ), patch.object(scene_snapshot, "Control", ControlMock):
        result = scene_snapshot.save_selection_snapshot(str(dest))

    assert result.count == 1
    assert result.saved == ["hip_CTRL"]

    payload = json.loads(dest.read_text())
    names = [c["name"] for c in payload["controls"]]
    assert names == ["hip_CTRL"]


# ---------------------------------------------------------------------------
# 2. round-trip — save then load, all controls report replaced
# ---------------------------------------------------------------------------


def test_save_load_round_trip(tmp_path):
    from control_me.maya import scene_snapshot

    scene = FakeScene()
    scene.add_control(
        "arm_L_CTRL",
        color={
            "overrideEnabled": True,
            "overrideRGBColors": True,
            "overrideColor": 0,
            "overrideColorR": 1.0,
            "overrideColorG": 0.0,
            "overrideColorB": 0.0,
        },
    )
    scene.add_control("hip_CTRL")

    cmds_mock = scene.build_cmds_mock()
    ControlMock, _ = _stub_control_class()

    dest = tmp_path / "snap.json"
    with patch.object(scene_snapshot, "cmds", cmds_mock), patch.object(
        scene_snapshot.color_utils, "cmds", cmds_mock
    ), patch.object(scene_snapshot, "Control", ControlMock), patch(
        "control_me.maya.operations.undo.cmds", cmds_mock
    ), patch("control_me.compat.is_maya", return_value=False):
        scene_snapshot.save_scene_snapshot(str(dest))

        # Mutate pose AND colour so we can verify only colour comes back.
        scene.transforms["|arm_L_CTRL"]["trs"]["translate"] = [99.0, 99.0, 99.0]
        scene.transforms["|arm_L_CTRL"]["color"] = None

        result = scene_snapshot.load_scene_snapshot(str(dest))

    assert set(result.replaced) == {"arm_L_CTRL", "hip_CTRL"}
    assert result.missing == []
    assert result.ambiguous == []
    # Pose is NOT restored — TRS edits in the scene are preserved.
    assert scene.transforms["|arm_L_CTRL"]["trs"]["translate"] == [99.0, 99.0, 99.0]
    # Colour IS restored.
    assert scene.transforms["|arm_L_CTRL"]["color"]["overrideColorR"] == 1.0


# ---------------------------------------------------------------------------
# 2b. a combined control's curves each keep their OWN colour — regression for
# a bug where save only read shape[0]'s colour and load applied that single
# colour to every curve, silently collapsing a multi-coloured combined
# control onto one colour on every round trip.
# ---------------------------------------------------------------------------


def test_multi_shape_control_colors_round_trip_independently(tmp_path):
    from control_me.maya import scene_snapshot

    transform = "|combo"
    shape_a = f"{transform}|comboShape1"
    shape_b = f"{transform}|comboShape2"
    shapes = [shape_a, shape_b]
    colors = {
        shape_a: {
            "overrideEnabled": True,
            "overrideRGBColors": True,
            "overrideColor": 0,
            "overrideColorR": 1.0,
            "overrideColorG": 0.0,
            "overrideColorB": 0.0,
        },
        shape_b: {
            "overrideEnabled": True,
            "overrideRGBColors": True,
            "overrideColor": 0,
            "overrideColorR": 0.0,
            "overrideColorG": 1.0,
            "overrideColorB": 0.0,
        },
    }

    cmds_mock = MagicMock()

    def ls(*args, **kwargs):
        if kwargs.get("type") == "nurbsCurve":
            return list(shapes)
        return []

    def listRelatives(node, **kwargs):
        if kwargs.get("parent"):
            return [transform] if node in shapes else []
        if kwargs.get("shapes"):
            return list(shapes) if node == transform else []
        return []

    def getAttr(attr, **kwargs):
        if attr.endswith(".intermediateObject"):
            return False
        for sh, color in colors.items():
            if attr.startswith(sh):
                suffix = attr.split(".", 1)[1]
                if suffix == "overrideEnabled":
                    return bool(color)
                return color.get(suffix, 0)
        return 0

    def setAttr(attr, *value, **kwargs):
        for sh in shapes:
            if attr.startswith(sh):
                colors.setdefault(sh, {})[attr.split(".", 1)[1]] = value[0]
                return

    cmds_mock.ls.side_effect = ls
    cmds_mock.listRelatives.side_effect = listRelatives
    cmds_mock.getAttr.side_effect = getAttr
    cmds_mock.setAttr.side_effect = setAttr
    cmds_mock.file.return_value = "untitled.ma"
    cmds_mock.listConnections.return_value = None
    cmds_mock.listHistory.return_value = []

    fake_shapes_data = [
        {"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": [0, 1], "form": 0},
        {"cv_positions": [(0, 0, 1), (1, 0, 1)], "degree": 1, "knots": [0, 1], "form": 0},
    ]
    ControlMock = MagicMock(
        return_value=MagicMock(get_all_shapes_data=MagicMock(return_value=fake_shapes_data))
    )

    dest = tmp_path / "combo_snap.json"
    with patch.object(scene_snapshot, "cmds", cmds_mock), patch.object(
        scene_snapshot.color_utils, "cmds", cmds_mock
    ), patch.object(scene_snapshot, "Control", ControlMock):
        scene_snapshot.save_scene_snapshot(str(dest))

    payload = json.loads(dest.read_text())
    entry = payload["controls"][0]
    assert entry["colors"][0]["overrideColorR"] == 1.0
    assert entry["colors"][0]["overrideColorG"] == 0.0
    assert entry["colors"][1]["overrideColorR"] == 0.0
    assert entry["colors"][1]["overrideColorG"] == 1.0

    # Scramble both curves to the same colour, then load back.
    for sh in shapes:
        colors[sh] = {
            "overrideEnabled": True,
            "overrideRGBColors": True,
            "overrideColor": 0,
            "overrideColorR": 0.5,
            "overrideColorG": 0.5,
            "overrideColorB": 0.5,
        }

    with patch.object(scene_snapshot, "cmds", cmds_mock), patch.object(
        scene_snapshot.color_utils, "cmds", cmds_mock
    ), patch("control_me.maya.operations.undo.cmds", cmds_mock), patch(
        "control_me.compat.is_maya", return_value=False
    ):
        result = scene_snapshot.load_scene_snapshot(str(dest))

    assert result.replaced == ["combo"]
    assert colors[shape_a]["overrideColorR"] == 1.0
    assert colors[shape_a]["overrideColorG"] == 0.0
    assert colors[shape_b]["overrideColorR"] == 0.0
    assert colors[shape_b]["overrideColorG"] == 1.0


# ---------------------------------------------------------------------------
# 3. missing match — snapshot references a name not in the scene
# ---------------------------------------------------------------------------


def test_load_reports_missing(tmp_path):
    from control_me.maya import scene_snapshot

    payload = {
        "format": scene_snapshot.SNAPSHOT_FORMAT,
        "version": scene_snapshot.SNAPSHOT_VERSION,
        "controls": [
            {
                "name": "ghost_CTRL",
                "shapes": [
                    {
                        "cv_positions": [(0, 0, 0), (1, 0, 0)],
                        "degree": 1,
                        "knots": [0, 1],
                        "form": 0,
                    }
                ],
                "color": None,
            }
        ],
    }
    path = tmp_path / "snap.json"
    path.write_text(json.dumps(payload))

    scene = FakeScene()
    scene.add_control("arm_L_CTRL")
    cmds_mock = scene.build_cmds_mock()

    with patch.object(scene_snapshot, "cmds", cmds_mock), patch.object(
        scene_snapshot.color_utils, "cmds", cmds_mock
    ), patch("control_me.maya.operations.undo.cmds", cmds_mock), patch(
        "control_me.compat.is_maya", return_value=False
    ):
        result = scene_snapshot.load_scene_snapshot(str(path))

    assert result.missing == ["ghost_CTRL"]
    assert result.replaced == []


# ---------------------------------------------------------------------------
# 4. ambiguous — two scene transforms share the snapshot's short name
# ---------------------------------------------------------------------------


def test_load_reports_ambiguous(tmp_path):
    from control_me.maya import scene_snapshot

    payload = {
        "format": scene_snapshot.SNAPSHOT_FORMAT,
        "version": scene_snapshot.SNAPSHOT_VERSION,
        "controls": [
            {
                "name": "arm_L_CTRL",
                "shapes": [
                    {
                        "cv_positions": [(0, 0, 0), (1, 0, 0)],
                        "degree": 1,
                        "knots": [0, 1],
                        "form": 0,
                    }
                ],
                "color": None,
            }
        ],
    }
    path = tmp_path / "snap.json"
    path.write_text(json.dumps(payload))

    # Two transforms with the same short name (different groups).
    scene = FakeScene()
    scene.add_control("arm_L_CTRL", parent="|grpA")
    scene.add_control("arm_L_CTRL", parent="|grpB")
    cmds_mock = scene.build_cmds_mock()

    with patch.object(scene_snapshot, "cmds", cmds_mock), patch.object(
        scene_snapshot.color_utils, "cmds", cmds_mock
    ), patch("control_me.maya.operations.undo.cmds", cmds_mock), patch(
        "control_me.compat.is_maya", return_value=False
    ):
        result = scene_snapshot.load_scene_snapshot(str(path))

    assert result.ambiguous == ["arm_L_CTRL"]
    assert result.replaced == []


# ---------------------------------------------------------------------------
# 5. bad format / version — raises ValueError
# ---------------------------------------------------------------------------


def test_load_rejects_unknown_format(tmp_path):
    from control_me.maya import scene_snapshot

    path = tmp_path / "snap.json"
    path.write_text(json.dumps({"format": "something_else", "version": 1}))

    with pytest.raises(ValueError):
        scene_snapshot.load_scene_snapshot(str(path))


def test_load_rejects_unsupported_version(tmp_path):
    from control_me.maya import scene_snapshot

    path = tmp_path / "snap.json"
    path.write_text(
        json.dumps(
            {
                "format": scene_snapshot.SNAPSHOT_FORMAT,
                "version": 999,
                "controls": [],
            }
        )
    )

    with pytest.raises(ValueError):
        scene_snapshot.load_scene_snapshot(str(path))


# ---------------------------------------------------------------------------
# 6. merge save — second save replaces matching entries and appends new ones
# ---------------------------------------------------------------------------


def test_save_merges_into_existing_snapshot(tmp_path):
    from control_me.maya import scene_snapshot

    # Pre-existing snapshot with an entry NOT in the scene (preserved) and
    # one entry that will be replaced by the upcoming save.
    pre = {
        "format": scene_snapshot.SNAPSHOT_FORMAT,
        "version": scene_snapshot.SNAPSHOT_VERSION,
        "saved_at": "2020-01-01T00:00:00",
        "controls": [
            {
                "name": "old_only_CTRL",
                "shapes": [{"cv_positions": [(9, 9, 9)], "degree": 1, "knots": [0], "form": 0}],
                "color": None,
            },
            {
                "name": "arm_L_CTRL",
                "shapes": [{"cv_positions": [(0, 0, 0)], "degree": 1, "knots": [0], "form": 0}],
                "color": None,
            },
        ],
    }
    dest = tmp_path / "snap.json"
    dest.write_text(json.dumps(pre))

    # Scene has arm_L_CTRL (will replace) and hip_CTRL (will append).
    scene = FakeScene()
    scene.add_control("arm_L_CTRL")
    scene.add_control("hip_CTRL")

    cmds_mock = scene.build_cmds_mock()
    ControlMock, fake_shape = _stub_control_class()

    with patch.object(scene_snapshot, "cmds", cmds_mock), patch.object(
        scene_snapshot.color_utils, "cmds", cmds_mock
    ), patch.object(scene_snapshot, "Control", ControlMock):
        result = scene_snapshot.save_scene_snapshot(str(dest))

    assert result.replaced == ["arm_L_CTRL"]
    assert result.added == ["hip_CTRL"]

    payload = json.loads(dest.read_text())
    names = [c["name"] for c in payload["controls"]]
    # old_only_CTRL is preserved at its original index 0.
    assert names == ["old_only_CTRL", "arm_L_CTRL", "hip_CTRL"]
    # arm_L_CTRL's shapes were replaced with fresh data (3 CVs, not 1).
    arm = next(c for c in payload["controls"] if c["name"] == "arm_L_CTRL")
    assert len(arm["shapes"][0]["cv_positions"]) == 3


def test_save_rejects_non_snapshot_file(tmp_path):
    from control_me.maya import scene_snapshot

    dest = tmp_path / "snap.json"
    dest.write_text(json.dumps({"format": "something_else", "version": 1}))

    scene = FakeScene()
    scene.add_control("arm_L_CTRL")
    cmds_mock = scene.build_cmds_mock()
    ControlMock, _ = _stub_control_class()

    with patch.object(scene_snapshot, "cmds", cmds_mock), patch.object(
        scene_snapshot.color_utils, "cmds", cmds_mock
    ), patch.object(scene_snapshot, "Control", ControlMock):
        with pytest.raises(ValueError):
            scene_snapshot.save_scene_snapshot(str(dest))

    # File must not have been overwritten.
    assert json.loads(dest.read_text())["format"] == "something_else"


def test_save_empty_scene_leaves_file_untouched(tmp_path):
    from control_me.maya import scene_snapshot

    dest = tmp_path / "snap.json"
    pre = {
        "format": scene_snapshot.SNAPSHOT_FORMAT,
        "version": scene_snapshot.SNAPSHOT_VERSION,
        "saved_at": "2020-01-01T00:00:00",
        "controls": [
            {
                "name": "old_CTRL",
                "shapes": [{"cv_positions": [(0, 0, 0)], "degree": 1, "knots": [0], "form": 0}],
                "color": None,
            }
        ],
    }
    dest.write_text(json.dumps(pre))

    scene = FakeScene()  # empty
    cmds_mock = scene.build_cmds_mock()
    ControlMock, _ = _stub_control_class()

    with patch.object(scene_snapshot, "cmds", cmds_mock), patch.object(
        scene_snapshot.color_utils, "cmds", cmds_mock
    ), patch.object(scene_snapshot, "Control", ControlMock):
        result = scene_snapshot.save_scene_snapshot(str(dest))

    assert result.saved == []
    # saved_at unchanged → file truly untouched.
    assert json.loads(dest.read_text())["saved_at"] == "2020-01-01T00:00:00"


# ---------------------------------------------------------------------------
# Identity-based matching (snapshot v2)
# ---------------------------------------------------------------------------


def _snapshot_patches(scene_snapshot, cmds_mock, ControlMock):
    """The four patches every save/load test needs, as one context stack."""
    return (
        patch.object(scene_snapshot, "cmds", cmds_mock),
        patch.object(scene_snapshot.color_utils, "cmds", cmds_mock),
        patch.object(scene_snapshot, "Control", ControlMock),
        patch("control_me.maya.operations.undo.cmds", cmds_mock),
    )


def _save(scene_snapshot, scene, path):
    cmds_mock = scene.build_cmds_mock()
    ControlMock, _ = _stub_control_class()
    a, b, c, d = _snapshot_patches(scene_snapshot, cmds_mock, ControlMock)
    with a, b, c, d:
        return scene_snapshot.save_scene_snapshot(str(path))


def _load(scene_snapshot, scene, path):
    cmds_mock = scene.build_cmds_mock()
    ControlMock, _ = _stub_control_class()
    a, b, c, d = _snapshot_patches(scene_snapshot, cmds_mock, ControlMock)
    with a, b, c, d, patch("control_me.compat.is_maya", return_value=False):
        return scene_snapshot.load_scene_snapshot(str(path))


def test_save_keeps_both_controls_that_share_a_short_name(tmp_path):
    """Two controls named the same must both reach the file.

    Keyed by short name, the second silently overwrote the first and one of
    them never got saved at all — no error, no warning, just a control
    missing from a backup nobody would check until they needed it.
    """
    from control_me.maya import scene_snapshot

    scene = FakeScene()
    scene.add_control("arm_CTRL", parent="|grpA")
    scene.add_control("arm_CTRL", parent="|grpB")

    result = _save(scene_snapshot, scene, tmp_path / "snap.json")

    payload = json.loads((tmp_path / "snap.json").read_text())
    assert len(payload["controls"]) == 2
    assert {c["path"] for c in payload["controls"]} == {"|grpA|arm_CTRL", "|grpB|arm_CTRL"}
    assert len(result.saved) == 2


def test_save_records_identity_alongside_the_name(tmp_path):
    from control_me.maya import scene_snapshot

    scene = FakeScene()
    scene.add_control("arm_CTRL", uuid="ABC-123")

    _save(scene_snapshot, scene, tmp_path / "snap.json")

    entry = json.loads((tmp_path / "snap.json").read_text())["controls"][0]
    assert entry["name"] == "arm_CTRL"
    assert entry["path"] == "|arm_CTRL"
    assert entry["uuid"] == "ABC-123"


def test_load_finds_a_control_that_was_renamed(tmp_path):
    """A rename must not lose the control. Renaming is ordinary rig work."""
    from control_me.maya import scene_snapshot

    scene = FakeScene()
    path = scene.add_control("arm_CTRL", uuid="ABC-123")
    _save(scene_snapshot, scene, tmp_path / "snap.json")

    scene.rename(path, "shoulder_CTRL")  # same node, same UUID

    result = _load(scene_snapshot, scene, tmp_path / "snap.json")

    assert result.replaced == ["arm_CTRL"]
    assert result.matched_by["|shoulder_CTRL"] == "uuid"
    assert result.missing == []


def test_load_disambiguates_duplicates_by_path(tmp_path):
    """Same short name under two parents resolves by full path, not ambiguity."""
    from control_me.maya import scene_snapshot

    scene = FakeScene()
    scene.add_control("arm_CTRL", parent="|grpA", uuid="A-1")
    scene.add_control("arm_CTRL", parent="|grpB", uuid="B-1")
    _save(scene_snapshot, scene, tmp_path / "snap.json")

    result = _load(scene_snapshot, scene, tmp_path / "snap.json")

    assert len(result.replaced) == 2
    assert result.ambiguous == []
    assert set(result.matched_by.values()) == {"uuid"}


def test_load_matches_across_namespaces_as_a_last_resort(tmp_path):
    """A snapshot from charA applies to charB, and says so.

    Maya renames a namespace on its own when a rig is referenced twice, so
    a snapshot that only matched the exact namespace would be dead the
    moment the reference came in under a different one.
    """
    from control_me.maya import scene_snapshot

    saved = FakeScene()
    saved.add_control("charA:leg_CTRL", uuid="A-LEG")
    _save(scene_snapshot, saved, tmp_path / "snap.json")

    # Different scene: same rig, different namespace, different UUIDs.
    other = FakeScene()
    other.add_control("charB:leg_CTRL", uuid="B-LEG")

    result = _load(scene_snapshot, other, tmp_path / "snap.json")

    assert result.replaced == ["charA:leg_CTRL"]
    assert result.matched_by["|charB:leg_CTRL"] == "namespace"
    assert result.loosely_matched == ["|charB:leg_CTRL"]


def test_namespace_fallback_never_overrides_an_exact_match(tmp_path):
    """The loose step is last, so it cannot steal a control already matched."""
    from control_me.maya import scene_snapshot

    saved = FakeScene()
    saved.add_control("charA:leg_CTRL", uuid="A-LEG")
    _save(scene_snapshot, saved, tmp_path / "snap.json")

    # Both the original and a same-named control in another namespace.
    both = FakeScene()
    both.add_control("charA:leg_CTRL", uuid="A-LEG")
    both.add_control("charB:leg_CTRL", uuid="B-LEG")

    result = _load(scene_snapshot, both, tmp_path / "snap.json")

    assert result.matched_by["|charA:leg_CTRL"] == "uuid"
    assert result.loosely_matched == []


def test_v1_snapshots_still_load(tmp_path):
    """Entries with only a name resolve through the name step, as before."""
    from control_me.maya import scene_snapshot

    payload = {
        "format": scene_snapshot.SNAPSHOT_FORMAT,
        "version": 1,
        "controls": [
            {
                "name": "arm_CTRL",
                "shapes": [
                    {
                        "cv_positions": [(0, 0, 0), (1, 0, 0)],
                        "degree": 1,
                        "knots": [0, 1],
                        "form": 0,
                    }
                ],
                "color": None,
            }
        ],
    }
    path = tmp_path / "old.json"
    path.write_text(json.dumps(payload))

    scene = FakeScene()
    scene.add_control("arm_CTRL")

    result = _load(scene_snapshot, scene, path)

    assert result.replaced == ["arm_CTRL"]
    assert result.matched_by["|arm_CTRL"] == "name"


def test_saving_over_a_v1_file_updates_rather_than_duplicates(tmp_path):
    """Upgrading the format must not double every control already in the file."""
    from control_me.maya import scene_snapshot

    dest = tmp_path / "snap.json"
    dest.write_text(
        json.dumps(
            {
                "format": scene_snapshot.SNAPSHOT_FORMAT,
                "version": 1,
                "controls": [
                    {
                        "name": "arm_CTRL",
                        "shapes": [
                            {"cv_positions": [(9, 9, 9)], "degree": 1, "knots": [0], "form": 0}
                        ],
                        "color": None,
                    }
                ],
            }
        )
    )

    scene = FakeScene()
    scene.add_control("arm_CTRL")

    result = _save(scene_snapshot, scene, dest)

    payload = json.loads(dest.read_text())
    assert len(payload["controls"]) == 1
    assert payload["version"] == scene_snapshot.SNAPSHOT_VERSION
    assert result.replaced == ["arm_CTRL"]
    assert result.added == []


# ---------------------------------------------------------------------------
# 18. undo safety of the in-place CV restore path
# ---------------------------------------------------------------------------


def test_set_cv_positions_uses_only_undoable_cmds_calls():
    """The in-place CV restore must go through cmds (undoable), never the
    OpenMaya API directly.

    ``MFnNurbsCurve.setCVPositions`` (the API's own bulk CV setter) does
    not register with Maya's undo queue at all. A restore that used it
    left ``load_scene_snapshot``'s ``undo_chunk`` wrapper around an EMPTY
    chunk, so a single ``cmds.undo()`` after loading a snapshot skipped
    straight past the restored shapes to whatever real command came
    before them -- confirmed live in Maya: undoing a snapshot load undid
    the control's own creation instead of the shape restore. Asserting
    only ``cmds.xform`` calls here is the regression guard a mocked
    ``cmds`` can give without a real Maya undo queue to check against.
    """
    from control_me.maya import scene_snapshot

    cmds_mock = MagicMock()
    pts = [(0, 0, 0), (1, 0, 0), (2, 1, 0), (0, 1, 0)]

    with patch.object(scene_snapshot, "cmds", cmds_mock):
        scene_snapshot._set_cv_positions("arm_CTRLShape", pts)

    assert cmds_mock.xform.call_count == len(pts)
    for i, (call, pt) in enumerate(zip(cmds_mock.xform.call_args_list, pts)):
        args, kwargs = call
        assert args == (f"arm_CTRLShape.cv[{i}]",)
        assert kwargs["objectSpace"] is True
        assert kwargs["translation"] == list(pt)


# ---------------------------------------------------------------------------
# Pivot (v4)
# ---------------------------------------------------------------------------


def test_pivot_round_trips_through_save_and_load(tmp_path):
    """The pivot is saved with the control and put back on load, all four
    attributes together, so a pivot moved since the save comes back."""
    from control_me.maya import scene_snapshot

    scene = FakeScene()
    ctl = scene.add_control("arm_CTRL")
    scene.transforms[ctl]["pivot"]["rotatePivot"] = [1.0, 2.0, 3.0]
    scene.transforms[ctl]["pivot"]["rotatePivotTranslate"] = [0.5, 0.0, 0.0]
    path = tmp_path / "snap.json"
    _save(scene_snapshot, scene, path)

    payload = json.loads(path.read_text())
    assert payload["version"] == 4
    assert payload["controls"][0]["pivot"]["rotatePivot"] == [1.0, 2.0, 3.0]

    scene.transforms[ctl]["pivot"]["rotatePivot"] = [9.0, 9.0, 9.0]
    scene.transforms[ctl]["pivot"]["rotatePivotTranslate"] = [0.0, 0.0, 0.0]
    _load(scene_snapshot, scene, path)

    assert scene.transforms[ctl]["pivot"]["rotatePivot"] == [1.0, 2.0, 3.0]
    assert scene.transforms[ctl]["pivot"]["rotatePivotTranslate"] == [0.5, 0.0, 0.0]


def test_load_leaves_a_locked_pivot_alone(tmp_path):
    from control_me.maya import scene_snapshot

    scene = FakeScene()
    ctl = scene.add_control("arm_CTRL", locked={"rotatePivot"})
    scene.transforms[ctl]["pivot"]["rotatePivot"] = [1.0, 0.0, 0.0]
    path = tmp_path / "snap.json"
    _save(scene_snapshot, scene, path)

    scene.transforms[ctl]["pivot"]["rotatePivot"] = [5.0, 0.0, 0.0]
    result = _load(scene_snapshot, scene, path)

    assert result.replaced == ["arm_CTRL"]  # the rest of the control still loads
    assert scene.transforms[ctl]["pivot"]["rotatePivot"] == [5.0, 0.0, 0.0]


def test_a_v3_snapshot_without_pivot_still_loads_and_keeps_the_pivot(tmp_path):
    from control_me.maya import scene_snapshot

    scene = FakeScene()
    ctl = scene.add_control("arm_CTRL")
    path = tmp_path / "snap.json"
    _save(scene_snapshot, scene, path)
    payload = json.loads(path.read_text())
    payload["version"] = 3
    del payload["controls"][0]["pivot"]
    path.write_text(json.dumps(payload))

    scene.transforms[ctl]["pivot"]["rotatePivot"] = [7.0, 0.0, 0.0]
    result = _load(scene_snapshot, scene, path)

    assert result.replaced == ["arm_CTRL"]
    assert scene.transforms[ctl]["pivot"]["rotatePivot"] == [7.0, 0.0, 0.0]


def test_component_load_rejects_a_malformed_pivot_before_writing(scoped_scene, tmp_path):
    snapshot, _, commands, _, active, _ = scoped_scene
    path = tmp_path / "controls.json"
    snapshot.save_component_snapshot(str(path), [active])
    document = json.loads(path.read_text())
    document["controls"][0]["pivot"]["rotatePivot"] = [0.0, "x", 0.0]
    path.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="Invalid snapshot pivot"):
        snapshot.load_component_snapshot(str(path), [active])
    commands.xform.assert_not_called()
