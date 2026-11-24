"""Unit tests for hubnet.db that need no database."""

import pytest

from hubnet import db


def test_missing_settings_raise_clear_error(monkeypatch, tmp_path):
    for name in db.REQUIRED_SETTINGS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(db.DatabaseConfigError, match="PGPASSWORD") as excinfo:
        db.load_settings()
    assert "change-me" not in str(excinfo.value)
