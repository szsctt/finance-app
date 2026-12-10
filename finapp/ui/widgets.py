"""Reusable Streamlit pieces: schema-driven editable tables, cached projection, tiles."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from .. import db, plans
from ..projection import engine, model
from ..projection.milestones import ACTIONS
from ..schema import TABLES


def _names(table: str) -> list[str]:
    try:
        return [n for n in db.load(table)["name"].dropna().astype(str).tolist() if n]
    except Exception:
        return []


# Dynamic dropdown sources referenced by ``Column.options`` strings in schema.py.
OPTION_SOURCES = {
    "people": lambda: _names("people"),
    "categories": lambda: _names("categories"),
    "properties_blank": lambda: [""] + _names("properties"),
    "milestone_actions": lambda: list(ACTIONS),
}


def column_config(table: str) -> dict:
    t = TABLES[table]
    cfg = {}
    for c in t.columns:
        label = c.label or c.name
        if c.kind == "text":
            cfg[c.name] = st.column_config.TextColumn(label, help=c.help, required=c.required)
        elif c.kind == "money":
            cfg[c.name] = st.column_config.NumberColumn(label, help=c.help, format="localized", default=c.default)
        elif c.kind == "percent":
            cfg[c.name] = st.column_config.NumberColumn(label, help=c.help, format="%.2f", default=c.default)
        elif c.kind == "number":
            cfg[c.name] = st.column_config.NumberColumn(label, help=c.help, default=c.default)
        elif c.kind == "int":
            cfg[c.name] = st.column_config.NumberColumn(label, help=c.help, format="%d", step=1, default=c.default)
        elif c.kind == "bool":
            cfg[c.name] = st.column_config.CheckboxColumn(label, help=c.help, default=c.default)
        elif c.kind == "date":
            cfg[c.name] = st.column_config.DateColumn(label, help=c.help, format="DD/MM/YYYY")
        elif c.kind == "select":
            opts = c.options if isinstance(c.options, list) else OPTION_SOURCES.get(c.options, lambda: [])()
            cfg[c.name] = st.column_config.SelectboxColumn(label, help=c.help, options=opts, default=c.default)
    return cfg


def edit_table(table: str, key: str | None = None, height: int | None = None, caption: bool = True,
               hide: list[str] | None = None, columns: list[str] | None = None, scope: dict | None = None,
               allow_add: bool = True) -> pd.DataFrame:
    """Editable grid for any table in schema.TABLES, with a Save button.

    ``columns`` shows a subset of columns (others are kept as they are).
    ``scope`` shows and edits only rows matching e.g. {"plan": "Base plan"}; new rows get those values.
    """
    t = TABLES[table]
    if caption and t.description:
        st.caption(t.description)
    full = db.load(table, include_id=True)
    view = full
    if scope:
        for k, v in scope.items():
            view = view[view[k] == v]
    shown = ["id"] + [c for c in (columns or t.column_names) if c not in (scope or {})]
    view = view[shown].reset_index(drop=True)
    cfg = column_config(table)
    cfg["id"] = None
    for h in (hide or []) + list(scope or {}):
        cfg[h] = None
    with st.form(key or f"form_{table}", border=False):
        edited = st.data_editor(view, column_config=cfg, num_rows="dynamic" if allow_add else "fixed",
                                width="stretch", hide_index=True, key=(key or table) + "_editor",
                                height=height or "auto")
        if st.form_submit_button("Save", type="primary"):
            n = save_edited(table, full, edited, scope)
            invalidate()
            st.toast(f"Saved {n} rows")
            st.rerun()
    return view


def save_edited(table: str, full: pd.DataFrame, edited: pd.DataFrame, scope: dict | None) -> int:
    """Merge an edited (possibly partial, possibly scoped) view back into the full table."""
    t = TABLES[table]
    by_id = {int(r["id"]): r for r in full.to_dict("records") if r.get("id") is not None}
    out = []
    for r in edited.to_dict("records"):
        rid = r.get("id")
        rid = None if rid is None or pd.isna(rid) else int(rid)
        base = dict(by_id[rid]) if rid in by_id else {c.name: c.default for c in t.columns}
        base.update({k: v for k, v in r.items() if k != "id"})
        base.update(scope or {})
        out.append(base)
    # rows outside the view are kept; rows in the view but removed by the user are dropped
    view_ids = {int(i) for i in full["id"]} if not scope else {
        int(r["id"]) for r in full.to_dict("records") if all(r.get(k) == v for k, v in scope.items())}
    kept = [r for i, r in by_id.items() if i not in view_ids]
    return db.save(table, pd.DataFrame(kept + out, columns=["id"] + t.column_names).drop(columns="id"))


def invalidate():
    get_projection.clear()


@st.cache_data(show_spinner="Running projection…")
def get_projection(_version: str, plan: str) -> engine.Projection:
    return engine.run(model.load_scenario(plan))


def data_version() -> str:
    """Changes whenever anything the projection reads changes."""
    import hashlib
    h = hashlib.sha1()
    with db.connect() as con:
        for name in TABLES:
            if name == "transactions":
                continue
            for row in con.execute(f'SELECT * FROM "{name}" ORDER BY id'):
                h.update(repr(row).encode())
        for row in con.execute("SELECT * FROM settings ORDER BY key"):
            h.update(repr(row).encode())
    return h.hexdigest()


def projection(plan: str | None = None) -> engine.Projection:
    return get_projection(data_version(), plan or plans.active())


def money(v) -> str:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "–"
    return f"-${-v:,.0f}" if v < 0 else f"${v:,.0f}"


def money_short(v) -> str:
    """$1.52M / $271,696 style for tiles, where space is tight."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "–"
    if abs(v) >= 1_000_000:
        s = f"${abs(v) / 1_000_000:,.2f}M"
        return "-" + s if v < 0 else s
    return money(v)


def tiles(items: list[tuple[str, str, str | None]]):
    """Row of metric tiles: (label, value, help)."""
    cols = st.columns(len(items))
    for c, (label, value, help_) in zip(cols, items):
        c.metric(label, value, help=help_, border=True)


def real_toggle(key: str = "real") -> bool:
    return st.toggle("Today's dollars", value=True, key=key,
                     help="Adjust future amounts for inflation. Off shows nominal dollars.")


def year_picker(proj: engine.Projection, key: str = "year", label: str = "Financial year") -> int:
    labels = proj.years["fy_label"].tolist()
    lab = st.select_slider(label, options=labels, value=labels[0], key=key)
    return int(proj.years.loc[proj.years["fy_label"] == lab, "fy"].iloc[0])


def chart(fig, **kw):
    st.plotly_chart(fig, width="stretch", **kw)


def plan_caption():
    st.caption(f"Plan: **{plans.active()}** (change in the sidebar)")
