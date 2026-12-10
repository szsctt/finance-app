import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ... import charts, db, plans
from .. import widgets as w

METRICS = ["Net worth", "Net worth excl. super", "Net worth excl. home", "Super", "Loans", "Surplus", "Tax",
           "Income", "Living expenses", "Cash", "Offset accounts", "Shares"]


def render():
    st.title("Plans")
    st.caption("Each plan has its own milestones, cash flow rules and inflation rate. Household data is shared.")
    manage()
    st.subheader("Compare")
    names = plans.names()
    chosen = st.multiselect("Plans", names, default=names[:4])
    if not chosen:
        return
    real = w.real_toggle("cmp_real")
    projs = {p: w.projection(p) for p in chosen}
    yrs = {p: (pr.real() if real else pr.years) for p, pr in projs.items()}
    cm = charts.color_map(chosen)

    metric = st.selectbox("Measure", METRICS)
    fig = go.Figure()
    for p, y in yrs.items():
        fig.add_scatter(x=y["fy_label"], y=y.get(metric, 0), name=p, mode="lines", line=dict(width=2, color=cm[p]),
                        hovertemplate=f"{p}: $%{{y:,.0f}}<extra></extra>")
    fig.update_layout(title=metric, height=420, yaxis_tickprefix="$", yaxis_tickformat=",")
    w.chart(fig)

    c1, c2 = st.columns(2)
    with c1:
        fig = go.Figure()
        for p, y in yrs.items():
            fig.add_scatter(x=y["fy_label"], y=y["Cash"] + y["Offset accounts"] + y["Shares"] + y["Other investments"],
                            name=p, mode="lines", line=dict(width=2, color=cm[p]))
        fig.update_layout(title="Liquid assets", height=360, yaxis_tickprefix="$", yaxis_tickformat=",")
        w.chart(fig)
    with c2:
        fig = go.Figure()
        for p, y in yrs.items():
            fig.add_scatter(x=y["fy_label"], y=y["Loans"], name=p, mode="lines", line=dict(width=2, color=cm[p]))
        fig.update_layout(title="Debt", height=360, yaxis_tickprefix="$", yaxis_tickformat=",")
        w.chart(fig)

    st.subheader("Summary")
    rows = []
    for p, y in yrs.items():
        n = len(y)
        debt_free = y.loc[y["Loans"] < 1, "fy_label"]
        row = {"Plan": p}
        for k in (5, 10, 20):
            if k < n:
                row[f"Net worth, year {k}"] = y["Net worth"].iloc[k]
        row["Net worth, final year"] = y["Net worth"].iloc[-1]
        row["Total tax"] = y["Tax"].sum()
        row["Total surplus"] = y["Surplus"].sum()
        row["Debt-free"] = debt_free.iloc[0] if len(debt_free) else "–"
        row["Shortfall years"] = int((y["Surplus"] < 0).sum())
        rows.append(row)
    df = pd.DataFrame(rows).set_index("Plan")
    st.dataframe(df.style.format({c: "${:,.0f}" for c in df.columns if c not in ("Debt-free", "Shortfall years")}),
                 width="stretch")
    st.caption("Today's dollars." if real else "Nominal dollars.")


def manage():
    df = db.load("plans", include_id=True)
    active = plans.active()
    with st.form("plans_form", border=False):
        edited = st.data_editor(
            df, hide_index=True, width="stretch", num_rows="fixed", key="plans_editor",
            column_config={"id": None, "name": st.column_config.TextColumn("Plan", required=True),
                           "description": st.column_config.TextColumn("Description"),
                           "inflation_pct": st.column_config.NumberColumn("Inflation %", help="Blank uses the default from Household & settings", format="%.2f")})
        if st.form_submit_button("Save"):
            old = dict(zip(df["id"], df["name"]))
            for r in edited.to_dict("records"):
                if r["name"] and r["name"] != old[r["id"]]:
                    plans.rename(old[r["id"]], r["name"])
                db.update_by_id("plans", r["id"], {"description": r["description"], "inflation_pct": r["inflation_pct"]})
            w.invalidate()
            st.rerun()
    c1, c2, c3 = st.columns([2, 1, 1])
    new = c1.text_input("New plan name", placeholder=f"e.g. {active} – buy second property", label_visibility="collapsed")
    if c2.button(f"Copy '{active}'", disabled=not new or new in plans.names()):
        plans.duplicate(active, new)
        plans.set_active(new)
        w.invalidate()
        st.rerun()
    if len(plans.names()) > 1:
        with c3.popover(f"Delete '{active}'"):
            st.write(f"Delete '{active}' and its milestones and cash flow rules?")
            if st.button("Delete", type="primary"):
                plans.delete(active)
                w.invalidate()
                st.rerun()
