import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ... import charts, db
from ...projection.engine import parse_owner
from .. import widgets as w

DETAILS = ["name", "owner", "is_home", "value", "cost_base", "growth_pct", "purchase_date", "purchase_costs",
           "sale_date", "selling_costs_pct"]
COSTS = ["name", "rent_weekly", "vacancy_weeks", "management_fee_pct", "council_rates", "insurance", "strata",
         "maintenance", "land_tax", "other_costs", "depreciation"]
COST_LABELS = {"council_rates": "Rates", "insurance": "Insurance", "strata": "Body corporate",
               "maintenance": "Maintenance", "land_tax": "Land tax", "other_costs": "Other",
               "management": "Management fees"}


def render():
    st.title("Property & loans")
    tabs = st.tabs(["Properties", "Rent & costs", "Loans & offsets", "Charts"])
    with tabs[0]:
        w.edit_table("properties", key="prop_details", columns=DETAILS)
    with tabs[1]:
        st.caption("Annual amounts in today's dollars. Home costs reduce cash flow; investment property costs are also deductible.")
        w.edit_table("properties", key="prop_costs", columns=COSTS, caption=False, allow_add=False)
        cost_chart()
    with tabs[2]:
        st.caption("Interest on loans against investment properties is deductible. Offset balances reduce interest. "
                   "To send surplus cash to an offset, add an *Offset account* rule under Milestones & cash flows.")
        w.edit_table("loans", caption=False)
    with tabs[3]:
        charts_tab()


def cost_chart():
    props = db.load("properties")
    if props.empty:
        return
    rows = []
    for p in props.to_dict("records"):
        rent = (p.get("rent_weekly") or 0) * max(0, 52 - (p.get("vacancy_weeks") or 0)) if not p.get("is_home") else 0
        row = {"Property": p["name"], "Rent": rent}
        for k in ("council_rates", "insurance", "strata", "maintenance", "land_tax", "other_costs"):
            row[COST_LABELS[k]] = p.get(k) or 0
        row[COST_LABELS["management"]] = rent * (p.get("management_fee_pct") or 0) / 100
        rows.append(row)
    df = pd.DataFrame(rows)
    cost_cols = [c for c in df.columns if c not in ("Property", "Rent") and df[c].sum() > 0]
    fig = go.Figure()
    cm = charts.color_map(cost_cols)
    for c in cost_cols:
        fig.add_bar(y=df["Property"], x=df[c], name=c, orientation="h", marker_color=cm[c],
                    marker_line=dict(color="white", width=2), hovertemplate=f"{c}: $%{{x:,.0f}}<extra></extra>")
    fig.add_scatter(y=df["Property"], x=df["Rent"], mode="markers", name="Rent",
                    marker=dict(symbol="line-ns", size=26, line=dict(width=3, color="#191919")),
                    hovertemplate="Rent: $%{x:,.0f}<extra></extra>")
    fig.update_layout(barmode="stack", title="Annual costs and rent", height=170 + 60 * len(df), hovermode="closest",
                      xaxis_tickprefix="$", xaxis_tickformat=",")
    w.chart(fig)


def charts_tab():
    props = db.load("properties")
    loans = db.load("loans")
    if props.empty:
        st.info("No properties yet.")
        return
    proj = w.projection()
    real = w.real_toggle("prop_real")
    yrs = proj.real() if real else proj.years

    fig = go.Figure()
    for i, p in enumerate(props["name"]):
        col = f"Property: {p}"
        if col not in yrs:
            continue
        debt = sum(yrs.get(f"Loan: {ln}", 0) for ln in loans.loc[loans["property"] == p, "name"])
        color = charts.PALETTE[i % len(charts.PALETTE)]
        fig.add_scatter(x=yrs["fy_label"], y=yrs[col], name=f"{p} value", line=dict(color=color, width=2))
        fig.add_scatter(x=yrs["fy_label"], y=yrs[col] - debt, name=f"{p} equity", line=dict(color=color, width=2, dash="dot"))
    fig.update_layout(title="Value and equity", height=420, yaxis_tickprefix="$", yaxis_tickformat=",")
    w.chart(fig)

    c1, c2 = st.columns(2)
    with c1:
        loan_cols = [c for c in yrs.columns if c.startswith("Loan: ")]
        if loan_cols:
            w.chart(charts.lines(yrs, "fy_label", loan_cols, "Loan balances"))
    with c2:
        w.chart(charts.lines(yrs, "fy_label", ["Loan interest", "Offset interest saved"], "Interest and offset savings"))

    st.subheader("Rental cash flow")
    fy = w.year_picker(proj, "prop_year")
    ctx = next(c for c in proj.contexts if c.fy == fy)
    f = proj.flows[proj.flows.fy == fy]
    for p in props[~props["is_home"].fillna(False).astype(bool)].to_dict("records"):
        rent = f.loc[f.label == f"Rent: {p['name']}", "amount"].sum()
        costs = f.loc[f.label == f"{p['name']} costs", "amount"].sum()
        if rent == 0 and costs == 0:
            continue
        lnames = loans.loc[loans["property"] == p["name"], "name"].tolist()
        interest = f.loc[f.label.isin([f"Interest: {n}" for n in lnames]), "amount"].sum()
        principal = f.loc[f.label.isin([f"Principal: {n}" for n in lnames]), "amount"].sum()
        dep = p.get("depreciation") or 0
        taxable = rent + costs + interest - dep
        owners = parse_owner(p.get("owner"), ctx.people)
        tax_effect = -sum(taxable * share * ctx.tax_results[o].marginal_rate for o, share in owners.items()
                          if o in ctx.tax_results)
        steps = [("Rent", rent, "relative"), ("Costs & fees", costs, "relative"), ("Interest", interest, "relative"),
                 ("Principal", principal, "relative"), ("Before tax", 0, "total"),
                 ("Tax effect", tax_effect, "relative"), ("After tax", 0, "total")]
        fig = go.Figure(go.Waterfall(
            x=[s[0] for s in steps], y=[s[1] for s in steps], measure=[s[2] for s in steps],
            increasing=dict(marker_color=charts.POS), decreasing=dict(marker_color=charts.NEG),
            totals=dict(marker_color="#191919"), connector=dict(line=dict(color=charts.GREY, width=1)),
            hovertemplate="%{x}: $%{y:,.0f}<extra></extra>"))
        fig.update_layout(title=f"{p['name']}, {ctx.cfg['label']}", height=380, hovermode="closest")
        c1, c2 = st.columns([2, 1])
        with c1:
            w.chart(fig)
        with c2:
            st.metric("Taxable rental result", w.money(taxable),
                      help="Rent less costs, interest and depreciation. Negative means negatively geared.")
            st.metric("Tax effect", w.money(tax_effect), help="Approximate, at the owners' marginal rates.")
            col = f"Property: {p['name']}"
            value = proj.years.loc[proj.years.fy == fy, col].iloc[0] if col in proj.years else 0
            st.metric("Gross yield", f"{rent / value:.1%}" if value else "–")
