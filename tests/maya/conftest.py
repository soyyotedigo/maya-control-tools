"""
mayapy session bootstrap for real Maya integration tests.

Run with:
    mayapy -m pytest tests/maya/ -v
    mayapy -m pytest tests/ -m maya         # same set, via the marker

The rest of the suite is written against mocked ``maya.cmds`` and belongs
in a plain Python interpreter (``pytest tests/``), not under mayapy: those
tests patch ``cmds`` but not OpenMaya, so with a real Maya loaded their
fake node names reach the real API and fail. Widget tests are skipped
automatically there — ``maya.standalone`` installs a QGuiApplication, which
cannot host QWidgets.

Maya standalone is initialized once per session to avoid the overhead
of re-initializing for every test module.
"""
import os

import maya.standalone

maya.standalone.initialize(name="python")

import pytest  # noqa: E402 — must come after standalone.initialize


def pytest_collection_modifyitems(items):
    """Auto-apply the ``maya`` marker to every test collected under this
    directory, so individual test functions don't need decorating.

    pytest hands this hook the whole session's items, not just the ones
    below this conftest — hence the explicit path check. Without it every
    test in the repo gets marked, and ``-m "not maya"`` deselects all of
    them.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    for item in items:
        if os.path.abspath(str(item.fspath)).startswith(here + os.sep):
            item.add_marker(pytest.mark.maya)


def _host_deforms_curves() -> bool:
    """Whether this host can put a deformer on a NURBS curve.

    Maya can; Aztek (a Maya-based application) deforms meshes only and
    refuses every deformer on a curve with "is not a mesh" -- so the
    tests that build a deformed control have nothing to test there.
    """
    import maya.cmds as cmds

    probe = cmds.circle(constructionHistory=False)[0]
    try:
        cmds.cluster(probe)
        return True
    except RuntimeError:
        return False
    finally:
        cmds.file(new=True, force=True)


needs_curve_deformers = pytest.mark.skipif(
    not _host_deforms_curves(),
    reason="this host cannot deform curves (Aztek deforms meshes only)",
)


@pytest.fixture(scope="session", autouse=True)
def maya_session():
    """Yield after standalone is initialized; uninitialize on teardown."""
    yield
    maya.standalone.uninitialize()


@pytest.fixture
def empty_scene():
    """Provide a clean Maya scene; reset before and after each test."""
    import maya.cmds as cmds
    cmds.file(new=True, force=True)
    yield
    cmds.file(new=True, force=True)
