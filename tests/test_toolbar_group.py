"""Tests for the collapsible toolbar group."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from control_me.compat import QtWidgets
from control_me.views.toolbar_group import CollapsibleToolGroup


def _text(widget):
    """Compat shim: real Qt exposes ``text()`` as a method; the headless test
    stub (used when PySide2/6 isn't installed) stores it as a plain attribute."""
    text = widget.text
    return text() if callable(text) else text


# ``isHidden`` rather than ``isVisible``: under real Qt a widget that has never
# been shown reports isVisible() False regardless of the collapse state, while
# isHidden() tracks the explicit setVisible call we actually care about.


@pytest.fixture
def group(qapp):
    members = [QtWidgets.QPushButton(), QtWidgets.QPushButton()]
    widget = CollapsibleToolGroup("Mirror", members)
    yield widget, members
    widget.close()


def test_starts_expanded_with_members_shown(group):
    widget, _ = group

    assert widget.is_expanded() is True
    assert widget.container.isHidden() is False


def test_can_start_collapsed(qapp):
    widget = CollapsibleToolGroup("Color", [QtWidgets.QPushButton()], expanded=False)

    assert widget.is_expanded() is False
    assert widget.container.isHidden() is True
    widget.close()


def test_collapsing_hides_the_label_along_with_the_widgets(group):
    """The label is part of what collapses, as in Rig Picker.

    Its label is a child of the widget its disclosure toggle hides, so a
    collapsed group there is a bare chevron. Keeping the group name
    standing while its buttons vanish is the divergence this pins shut.
    """
    widget, _ = group

    widget.toggle()

    assert widget.is_expanded() is False
    assert widget.container.isHidden() is True
    assert widget.label.isHidden() is True


def test_chevron_survives_collapsing(group):
    """Without it the group would be unreachable once collapsed."""
    widget, _ = group

    widget.toggle()

    assert widget.chevron.isHidden() is False


def test_collapsed_chevron_tooltip_still_names_the_group(group):
    """The tooltip is the only remaining handle on the group's identity."""
    widget, _ = group

    widget.toggle()

    assert "Mirror" in widget.chevron.toolTip()


def test_expanding_brings_the_label_back(group):
    """A child hidden in its own right does not reappear with its parent."""
    widget, _ = group

    widget.toggle()
    widget.toggle()

    assert widget.is_expanded() is True
    assert widget.label.isHidden() is False


def test_toggle_round_trips(group):
    widget, _ = group

    widget.toggle()
    widget.toggle()

    assert widget.is_expanded() is True
    assert widget.container.isHidden() is False


def test_toggled_signal_reports_new_state(group):
    widget, _ = group
    seen = []
    widget.toggled.connect(lambda value: seen.append(value))

    widget.toggle()
    widget.toggle()

    assert seen == [False, True]


def test_set_expanded_to_current_state_emits_nothing(group):
    widget, _ = group
    seen = []
    widget.toggled.connect(lambda value: seen.append(value))

    widget.set_expanded(True)

    assert seen == []


def test_clicking_the_chevron_toggles(group):
    widget, _ = group

    widget.chevron.clicked.emit()

    assert widget.is_expanded() is False


def test_label_shows_the_group_title(group):
    widget, _ = group

    assert "Mirror" in _text(widget.label)
