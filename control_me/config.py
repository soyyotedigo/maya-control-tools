"""
Central configuration constants for ControlMe.

Everything the app needs to know about itself lives here as a plain module
constant. Nothing is parsed at runtime: Maya 2022 ships Python 3.7 and Maya
2024 ships 3.10, neither of which has ``tomllib``, and ControlMe installs
without pip -- so a config file read at import time would silently do nothing
on most of the supported Maya versions. Editing a value means editing this
file (or, for the version, ``control_me/__init__.py``).

``VERSION`` and ``AUTHOR`` are re-exported from the package so that
``control_me.__version__`` stays the single source of truth while existing
callers keep importing them from here.
"""

from pathlib import Path

from control_me import __author__, __version__

# ── App ───────────────────────────────────────────────────────────────────────
VERSION = __version__
AUTHOR = __author__
WINDOW_TITLE = "ControlMe"
MIN_WIDTH = 500
MIN_HEIGHT = 400

# ── Colours ───────────────────────────────────────────────────────────────────
# Default "By side" colours (0-1 RGB): left, right, centre. The user's own
# choice lives in Settings > Sides.
DEFAULT_SIDE_COLORS = {
    "l": (0.90, 0.29, 0.29),
    "r": (0.29, 0.48, 0.90),
    "c": (0.90, 0.78, 0.29),
}

# ── Logging ───────────────────────────────────────────────────────────────────
LOG_MAX_BYTES = 5242880  # 5 MB
LOG_BACKUP_COUNT = 5
LOG_FILE_LEVEL = "DEBUG"
LOG_CONSOLE_LEVEL = "INFO"

# ── Thumbnails ────────────────────────────────────────────────────────────────
THUMBNAIL_CACHE_SIZE = 256

# ── Sub-shapes ────────────────────────────────────────────────────────────────
# A combined shape's Sub-shapes are meant for a handful of rig curves
# (FK/IK/Pole, that kind of thing) -- inline-expanding one with far more
# than that is both unusable (nobody browses hundreds of rows one at a
# time) and slow (the grid renders one full thumbnail icon per row).
# Reported live: a shape saved with 5430 curves (almost certainly an
# accidental dense-mesh capture, not an intentional control) made
# View > Expand All Sub-shapes take over 2 seconds, nearly all of it
# rendering that one shape's rows. Above this count, expand-inline is
# refused (both the arrow click and Expand All) with an explanation,
# instead of building thousands of list rows no one can usefully browse.
MAX_INLINE_SUBSHAPES = 50

# ── Asset paths ───────────────────────────────────────────────────────────────
ICONS_DIR = Path(__file__).parent / "resources" / "icons"

# ── Maya internal identifiers (not user-editable — must not change) ───────────
SETTINGS_KEY = "ControlMe"
WORKSPACE_CONTROL_NAME = "ControlMeWorkspaceControl"
