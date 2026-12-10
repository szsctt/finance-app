import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ... import charts, db
from .. import widgets as w


def render():
    st.title("Income")
    st.markdown("Add each salary, business or other income. **Tax-free amount / %** is excluded from taxable "
                "income (for example salary packaging or other exempt income). Tick *reportable fringe benefit* if it "
                "appears on your income statement as a reportable fringe benefit, so it counts for the Medicare levy "
                "surcharge and Division 293 tests.")
    w.edit_table("income_streams")
    streams = db.load("income_streams")
    if streams.empty:
        return
    proj = w.projection()
    y0 = proj.contexts[0]

    rows = []
    for s in streams.to_dict("records"):
        f = y0.year_fraction(s.get("start_date"), s.get("end_date"))
        g = (s.get("gross_annual") or 0) * f
        tf = min(g, (s.get("tax_free_amount") or 0) * f + g * (s.get("tax_free_pct") or 0) / 100)
        ss = min((s.get("salary_sacrifice_annual") or 0) * f, g - tf)
        rows.append({"Stream": s["name"], "Taxable": g - tf - ss if s.get("type") != "Tax-free" else 0,
                     "Tax-free": tf if s.get("type") != "Tax-free" else g, "Salary sacrifice": ss})
    df = pd.DataFrame(rows)
    c1, c2 = st.columns([3, 2])
    with c1:
        fig = go.Figure()
        for i, col in enumerate(["Taxable", "Tax-free", "Salary sacrifice"]):
            fig.add_bar(y=df["Stream"], x=df[col], name=col, orientation="h", marker_color=[charts.PALETTE[0], charts.POS, charts.PALETTE[6]][i],
                        marker_line=dict(color="white", width=2), hovertemplate=f"{col}: $%{{x:,.0f}}<extra></extra>")
        fig.update_layout(barmode="stack", title=f"Gross income by stream, {y0.cfg['label']}", height=150 + 60 * len(df),
                          hovermode="closest", xaxis_tickprefix="$", xaxis_tickformat=",")
        w.chart(fig)
    with c2:
        inc = proj.flows[(proj.flows.fy == y0.fy) & (proj.flows.kind == "income")].groupby("category")["amount"].sum()
        w.chart(charts.donut(inc, "All income by type this year"))

    st.subheader("Income over time")
    real = w.real_toggle("inc_real")
    f = proj.flows[proj.flows.kind == "income"].copy()
    if real:
        f["amount"] = f["amount"] / f["index"]
    piv = f.pivot_table(index="fy_label", columns="category", values="amount", aggfunc="sum").fillna(0).reset_index()
    cols = [c for c in piv.columns if c != "fy_label"]
    w.chart(charts.stacked_area(piv, "fy_label", cols, "Projected income by type"))
    yrs = proj.real() if real else proj.years
    w.chart(charts.lines(yrs, "fy_label", ["Employer super (SG)", "Salary sacrifice", "Tax-free income"],
                         "Super guarantee, salary sacrifice and tax-free income"))
