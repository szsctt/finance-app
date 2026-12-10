import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture()
def demo_db(tmp_path, monkeypatch):
    from finapp import db, sample_data
    db.set_db_path(tmp_path / "t.db")
    sample_data.ensure_categories()
    sample_data.load_demo()
    return db
