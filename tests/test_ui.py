"""Smoke test: every page renders with the demo data without raising."""
import pytest
from streamlit.testing.v1 import AppTest

from finapp.ui.pages import PAGES


def _script(db_file: str, key: str):
    import sys
    sys.path.insert(0, ROOT)  # noqa: F821  (injected below)
    from finapp import db
    from finapp.ui.pages import PAGES
    db.set_db_path(db_file)
    dict((p[0], p[4]) for p in PAGES)[key].render()


@pytest.mark.parametrize("key", [p[0] for p in PAGES])
def test_page_renders(demo_db, key):
    from pathlib import Path
    root = str(Path(__file__).resolve().parent.parent)
    at = AppTest.from_function(_script, args=(str(demo_db.db_path()), key), default_timeout=90)
    at.session_state  # noqa: B018
    import builtins
    builtins.ROOT = root
    at.run()
    assert not at.exception, [e.message for e in at.exception] + [str(e.stack_trace) for e in at.exception]
