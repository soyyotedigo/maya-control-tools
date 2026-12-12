"""Tests for mirror.py's naming logic — no Maya required.

mirror_name() and detect_side_tokens() are pure string functions; the module
just needs maya.cmds importable to load at all (its other functions call
into it), hence the mock ensured below, same pattern as test_operations.py.
"""
from __future__ import annotations

import control_me.compat

control_me.compat.ensure_maya_mock()

from control_me.maya.operations.mirror import detect_side_tokens, mirror_name

# ---------------------------------------------------------------------------
# mirror_name — built-in patterns (no user_tokens)
# ---------------------------------------------------------------------------

def test_builtin_suffix_pattern():
    assert mirror_name("arm_L") == "arm_R"
    assert mirror_name("arm_R") == "arm_L"


def test_builtin_prefix_pattern():
    assert mirror_name("L_arm") == "R_arm"


def test_builtin_infix_pattern():
    assert mirror_name("arm_L_ctl") == "arm_R_ctl"


def test_no_match_returns_none():
    assert mirror_name("arm_izq") is None


def test_namespace_is_preserved():
    assert mirror_name("guides:L_arm") == "guides:R_arm"


def test_dag_path_is_stripped():
    assert mirror_name("|root|arm_L") == "arm_R"


# ---------------------------------------------------------------------------
# mirror_name — user_tokens override
# ---------------------------------------------------------------------------

def test_user_tokens_tried_first():
    assert mirror_name("arm_izq", user_tokens=("_izq", "_der")) == "arm_der"
    assert mirror_name("arm_der", user_tokens=("_izq", "_der")) == "arm_izq"


def test_user_tokens_fall_through_to_builtin():
    """A name the custom pair doesn't match still hits the built-ins."""
    assert mirror_name("arm_L", user_tokens=("_izq", "_der")) == "arm_R"


def test_user_tokens_take_priority_over_builtin():
    """When both would match, the user's own pair wins."""
    assert mirror_name("arm_L", user_tokens=("_L", "_R")) == "arm_R"


# ---------------------------------------------------------------------------
# detect_side_tokens
# ---------------------------------------------------------------------------

def test_detects_consistent_suffix_pattern():
    names = ["arm_L", "arm_R", "leg_L", "leg_R", "spine"]
    assert detect_side_tokens(names) == ("_L", "_R")


def test_detects_prefix_pattern():
    names = ["L_arm", "R_arm", "L_leg", "R_leg"]
    assert detect_side_tokens(names) == ("L_", "R_")


def test_returns_none_when_no_pattern_scores():
    assert detect_side_tokens(["spine", "root", "cog"]) is None


def test_detects_pattern_through_full_dag_paths():
    """cmds.ls(long=True) is what the presenter actually feeds this -- full
    paths, not short names. A real rig hierarchy (everything but a
    top-level node has ancestors in its path) must still score correctly,
    not silently return None because the counterpart set held long paths
    while the computed counterpart was short."""
    names = [
        "|grp|guides:C_head|L_hair_01_jnt",
        "|grp|guides:C_head|R_hair_01_jnt",
        "|grp|guides:C_head|L_hair_02_jnt",
        "|grp|guides:C_head|R_hair_02_jnt",
    ]
    assert detect_side_tokens(names) == ("L_", "R_")


def test_scores_by_real_counterparts_not_bare_substring():
    """A name that merely contains a token isn't enough -- only pairs whose
    computed counterpart is actually present in the scene count.

    Two names contain the "_L_" infix, but neither has a real "_R_"
    counterpart in the scene, so that candidate scores 0. "_l_"/"_r_" has
    fewer raw substring hits but both are real counterparts of each other,
    so it should win.
    """
    names = ["panel_L_ignore", "other_L_thing", "cog_l_arm", "cog_r_arm"]
    assert detect_side_tokens(names) == ("_l_", "_r_")
