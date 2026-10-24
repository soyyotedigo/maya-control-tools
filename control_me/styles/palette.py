"""
Palette constants shared by the stylesheet and runtime-built styles.

These are Maya 2026's own QPalette roles, read from a live session, so the
tool matches the panels docked beside it instead of inventing a theme.
Two roles are easy to conflate and must not be: PANELS are ``#444444``
and INPUT FIELDS are ``#2b2b2b``.

This is the single source for the roles ``controlme.qss`` can't hardcode:
``load_stylesheet()`` (in ``__init__.py``) fills the QSS file's
``$WINDOW``/``$BASE``/... placeholders from these constants, and the
widgets that build a stylesheet at runtime (colour swatches, whose
background IS the user's picked colour) read them directly instead of
duplicating hex values. Change a colour here and it updates everywhere.
"""

from __future__ import annotations

WINDOW = "#444444"
BASE = "#2b2b2b"
BORDER = "#5d5d5d"
SWATCH_EMPTY_BG = "#2b2b2b"

# Maya's Highlight role — its selection blue, and the colour Rig Picker
# highlights with too.
HIGHLIGHT = "#5285a6"
TOOLBAR_HOVER = HIGHLIGHT

# Maya's slider handle: a pale grey bar, not a coloured dot.
SLIDER_HANDLE = "#bdbdbd"
