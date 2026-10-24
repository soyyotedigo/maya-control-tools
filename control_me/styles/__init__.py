import os
from string import Template

from control_me.styles import palette


def load_stylesheet() -> str:
    """Read controlme.qss and fill in its $WINDOW/$BASE/... placeholders from palette.py.

    Template (not .format) on purpose: QSS uses `{ }` for every rule block,
    which .format would try to parse as its own placeholder syntax.
    """
    qss = os.path.join(os.path.dirname(__file__), "..", "resources", "styles", "controlme.qss")
    with open(qss, encoding="utf-8") as f:
        template = Template(f.read())
    return template.substitute(
        WINDOW=palette.WINDOW,
        BASE=palette.BASE,
        BORDER=palette.BORDER,
        HIGHLIGHT=palette.HIGHLIGHT,
        SLIDER_HANDLE=palette.SLIDER_HANDLE,
    )
