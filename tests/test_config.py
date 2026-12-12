"""Tests for control_me.config — no Maya required."""
from __future__ import annotations

import control_me
import control_me.config as config


def test_constants_have_expected_types():
    assert isinstance(config.VERSION, str)
    assert isinstance(config.WINDOW_TITLE, str)
    assert isinstance(config.MIN_WIDTH, int)
    assert isinstance(config.MIN_HEIGHT, int)
    assert isinstance(config.LOG_MAX_BYTES, int)
    assert isinstance(config.LOG_BACKUP_COUNT, int)
    assert isinstance(config.THUMBNAIL_CACHE_SIZE, int)


def test_version_and_author_come_from_the_package():
    """config re-exports rather than redeclares: control_me.__version__ is
    the single runtime source of truth, and tests/test_project_metadata.py
    ties that to pyproject.toml. A second literal here would be a third
    place to bump by hand."""
    assert config.VERSION == control_me.__version__
    assert config.AUTHOR == control_me.__author__
