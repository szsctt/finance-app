"""Household finance app. Run with:  streamlit run app.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st  # noqa: E402

from finapp import db, sample_data  # noqa: E402
from finapp.ui.pages import PAGES  # noqa: E402

st.set_page_config(page_title="Household finances", page_icon=":material/savings:", layout="wide")
db.init_db()
sample_data.ensure_categories()

pages, by_section = {}, {}
for key, section, title, icon, module in PAGES:
    page = st.Page(module.render, title=title, icon=icon, url_path=key, default=(key == "overview"))
    pages[key] = page
    by_section.setdefault(section, []).append(page)
st.session_state["pages"] = pages

nav = st.navigation(by_section)
with st.sidebar:
    st.caption(f"Data: `{db.db_path().name}` (stored locally)")
nav.run()
