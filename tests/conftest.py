"""
Test setup. Run from the repo root:  pip install pytest && pytest -q

Every test gets its own throwaway SQLite database and never touches the network,
the broker, push services or email.
"""

import os
import sys
import tempfile

# Must happen before data.db is imported anywhere: it reads BOT_DB_PATH at import time.
os.environ.setdefault("BOT_DB_PATH", os.path.join(tempfile.mkdtemp(), "bot.db"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402


@pytest.fixture
def fresh_db(tmp_path, monkeypatch):
    from data import db
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "bot.db"))
    db.init()
    return db
