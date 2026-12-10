import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ... import charts, db
from ...projection.engine import parse_owner
from .. import widgets as w


def render():
    st.title("Property & loans")
    st.subheader("Properties")
    w.edit_table("properties")
    st.subheader("Loans and offset accounts")
    st.caption("Link each loan to a property. Interest on loans against investment properties is deductible; "
               "the offset balance reduces the interest charged.")
    w.edit_table("loans", caption=False)

    props = db.load("properties")
    loans = db.load("loans")
    if props.empty:
        return
    proj = w.projection()
    real = w.real_toggle("prop_real")
    yrs = proj.real() if real else proj.years

    # equity per property over time
    fig = go.Figure()
    for i, p in enumerate(props["name"]):
        col = f"Property: {p}"
        if col not in yrs:
            continue
        debt = sum(yrs.get(f"Loan: {ln}", 0) for ln in loans.loc[loans["property"] == p, "name"])
        fig.add_scatter(x=yrs["fy_label"], y=yrs[col], name=f"{p} value", line=dict(color=charts.PALETTE[i], width=2))
        fig.add_scatter(x=yrs["fy_label"], y=yrs[col] - debt, name=f"{p} equity",
                        line=dict(color=charts.PALETTE[i], width=2, dash="dot"))
    fig.update_layout(title="Property value and equity", height=420, yaxis_tickprefix="$", yaxis_tickformat=",")
    w.chart(fig)

    c1, c2 = st.columns(2)
    with c1:
        loan_cols = [c for c in yrs.columns if c.startswith("Loan: ")]
        if loan_cols:
            w.chart(charts.lines(yrs, "fy_label", loan_cols, "Loan balances"))
    with c2:
        w.chart(charts.lines(yrs, "fy_label", ["Loan interest", "Offset interest saved"], "Interest paid and saved by offsets"))

    st.subheader("Investment property cash flow")
    fy = w.year_picker(proj, "prop_year")
    ctx = next(c for c in proj.contexts if c.fy == fy)
    f = proj.flows[proj.flows.fy == fy]
    for p in props[~props["is_home"].fillna(False).astype(bool)].to_dict("records"):
        rent = f.loc[f.label == f"Rent: {p['name']}", "amount"].sum()
        if rent == 0 and f.loc[f.label == f"{p['name']} costs", "amount"].sum() == 0:
            continue
        costs = f.loc[f.label == f"{p['name']} costs", "amount"].sum()
        lnames = loans.loc[loans["property"] == p["name"], "name"].tolist()
        interest = f.loc[f.label.isin([f"Interest: {n}" for n in lnames]), "amount"].sum()
        principal = f.loc[f.label.isin([f"Principal: {n}" for n in lnames]), "amount"].sum()
        dep = p.get("depreciation") or 0
        taxable = rent + costs + interest - dep
        owners = parse_owner(p.get("owner"), ctx.people)
        tax_effect = -sum(taxable * share * ctx.tax_results[o].marginal_rate for o, share in owners.items()
                          if o in ctx.tax_results)
        steps = [("Rent", rent, "relative"), ("Costs & fees", costs, "relative"), ("Interest", interest, "relative"),
                 ("Principal", principal, "relative"), ("Pre-tax cash flow", 0, "total"),
                 ("Tax effect", tax_effect, "relative"), ("After-tax cash flow", 0, "total")]
        fig = go.Figure(go.Waterfall(
            x=[s[0] for s in steps], y=[s[1] for s in steps], measure=[s[2] for s in steps],
            increasing=dict(marker_color=charts.POS), decreasing=dict(marker_color=charts.NEG),
            totals=dict(marker_color="#191919"), connector=dict(line=dict(color=charts.GREY, width=1)),
            hovertemplate="%{x}: $%{y:,.0f}<extra></extra>"))
        fig.update_layout(title=f"{p['name']}: cash flow {ctx.cfg['label']}", height=380, hovermode="closest")
        c1, c2 = st.columns([2, 1])
        with c1:
            w.chart(fig)
        with c2:
            st.metric("Taxable rental result", w.money(taxable),
                      help="Rent − costs − interest − depreciation. Negative = negatively geared; the loss reduces tax on other income.")
            st.metric("Tax effect (at marginal rate)", w.money(tax_effect),
                      help="Approximate tax saved (+) or added (−) because of this property.")
            col = f"Property: {p['name']}"
            value = proj.years.loc[proj.years.fy == fy, col].iloc[0] if col in proj.years else 0
            st.metric("Gross yield", f"{rent / value:.1%}" if value else "–", help="Rent ÷ property value")
