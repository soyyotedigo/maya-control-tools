"""
Collapsible toolbar group — a disclosure chevron, a fixed label, and the
widgets the chevron folds away.

Layout mirrors Rig Picker's toolbar: only the chevron lives outside the
collapsible container, so collapsing hides the group's label along with
its widgets and leaves a single chevron behind. The chevron's tooltip
names the group, which is what identifies it once collapsed.
"""

from __future__ import annotations

from control_me.compat import QtCore, QtGui, QtWidgets
from control_me.config import ICONS_DIR

# Rig Picker's own overflow chevrons, reused here rather than Maya's
# teDownArrow/teRightArrow — this widget already mirrors Rig Picker's
# collapsible-toolbar layout (see module docstring), so the chevron glyph
# matches too instead of looking like an unrelated Maya-native control.
_ICON_EXPANDED = str(ICONS_DIR / "ui" / "overflow_open.png")
_ICON_COLLAPSED = str(ICONS_DIR / "ui" / "overflow_closed.png")

_CHEVRON_SIZE = QtCore.QSize(16, 30)
# The chevron PNGs are 7x20. A square icon size makes QIcon scale them to
# fit by height, halving them to 3.5px wide -- and since the two glyphs are
# 3px and 4px wide, that lands one of them on a sub-pixel width where
# antialiasing all but erases it. Native size, as Rig Picker renders them.
_CHEVRON_ICON_SIZE = QtCore.QSize(7, 20)


class CollapsibleToolGroup(QtWidgets.QWidget):
    """A labelled cluster of toolbar widgets that can be folded away.

    Args:
        title:    Group name shown in the fixed label, e.g. ``"Mirror"``.
        widgets:  Widgets to fold away. They are re-parented into an inner
                  container; hiding that container is the whole mechanism.
        expanded: Starting state.
    """

    toggled = QtCore.Signal(bool)  # True when expanded

    def __init__(
        self, title: str, widgets: list, expanded: bool = True, parent=None
    ) -> None:
        super().__init__(parent)
        self._expanded = bool(expanded)

        # Without this the wrapper inherits Expanding and stretches to fill the
        # window, dragging the whole toolbar row down with it — the member
        # buttons' fixed sizes only constrain the buttons, not their container.
        self.setSizePolicy(
            QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Fixed
        )

        self.chevron = QtWidgets.QPushButton()
        self.chevron.setFlat(True)
        self.chevron.setFixedSize(_CHEVRON_SIZE)
        self.chevron.setIconSize(_CHEVRON_ICON_SIZE)
        self.chevron.setProperty("toolButton", True)
        self.chevron.setToolTip(f"{title}\n\nShow or hide the {title} buttons.")
        self.chevron.clicked.connect(self.toggle)

        self.label = QtWidgets.QLabel(f"{title}:")

        # The label goes INSIDE the container, so collapsing takes the group
        # name with the buttons and leaves only the chevron — the same shape
        # Rig Picker's disclosure groups have, where the label is a child of
        # the widget its toggle hides. A collapsed group is then identified by
        # its chevron's tooltip rather than by standing text.
        self.container = QtWidgets.QWidget()
        self.container.setSizePolicy(
            QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Fixed
        )
        inner = QtWidgets.QHBoxLayout(self.container)
        inner.setContentsMargins(0, 0, 0, 0)
        # Pin the container to exactly what its buttons need. Without this a
        # toolbar wider than the panel gets squeezed and the fixed-size buttons
        # overlap each other instead of the row simply running out of room.
        inner.setSizeConstraint(QtWidgets.QLayout.SetFixedSize)
        inner.addWidget(self.label)
        for widget in widgets:
            inner.addWidget(widget)

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSizeConstraint(QtWidgets.QLayout.SetMinimumSize)
        layout.addWidget(self.chevron)
        layout.addWidget(self.container)

        self._refresh()

    def is_expanded(self) -> bool:
        return self._expanded

    def set_expanded(self, expanded: bool) -> None:
        expanded = bool(expanded)
        if expanded == self._expanded:
            return
        self._expanded = expanded
        self._refresh()
        self.toggled.emit(expanded)

    def toggle(self) -> None:
        self.set_expanded(not self._expanded)

    def _refresh(self) -> None:
        path = _ICON_EXPANDED if self._expanded else _ICON_COLLAPSED
        self.chevron.setIcon(QtGui.QIcon(path))
        self.container.setVisible(self._expanded)
        # Toggled explicitly as well as living inside the container: hiding a
        # parent leaves a child's own hidden flag untouched, so this states
        # the intent rather than leaning on Qt's visibility propagation. It
        # has to be set back to True when expanding, since a child hidden in
        # its own right would not reappear with its parent.
        self.label.setVisible(self._expanded)
