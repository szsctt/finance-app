import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ... import charts, db
from ...importers import commsec
from .. import widgets as w


def render():
    st.title("Investments")
    tabs = st.tabs(["Shares & ETFs", "Cash accounts", "Other investments", "Income", "Growth"])
    with tabs[0]:
        shares_tab()
    with tabs[1]:
        w.edit_table("cash_accounts")
        cash = db.load("cash_accounts")
        if not cash.empty and cash["balance"].sum() > 0:
            c1, c2 = st.columns(2)
            with c1:
                w.chart(charts.donut(cash.set_index("name")["balance"], "Cash by account"))
            with c2:
                inc = (cash["balance"] * cash["interest_rate_pct"].fillna(0) / 100)
                w.chart(charts.hbar(pd.Series(inc.values, index=cash["name"]), "Interest (annual)"))
        st.caption("Offset accounts are entered with their loan under **Property & loans**.")
    with tabs[2]:
        w.edit_table("other_investments")
    with tabs[3]:
        income_tab()
    with tabs[4]:
        proj = w.projection()
        real = w.real_toggle("inv_real")
        yrs = proj.real() if real else proj.years
        w.chart(charts.stacked_area(yrs, "fy_label", ["Cash", "Offset accounts", "Shares", "Other investments"],
                                    "Liquid assets"))
        f = proj.flows[proj.flows.kind == "allocation"].copy()
        if not f.empty:
            if real:
                f["amount"] = f["amount"] / f["index"]
            f["amount"] = -f["amount"]
            piv = f.pivot_table(index="fy_label", columns="category", values="amount", aggfunc="sum").fillna(0).reset_index()
            w.chart(charts.stacked_bar_time(piv, "fy_label", [c for c in piv.columns if c != "fy_label"],
                                            "Cash flows by year"))


def shares_tab():
    with st.expander("Import from CommSec", expanded=db.load("holdings").empty):
        st.caption("CommSec: **Portfolio → Accounts → Download CSV** (holdings) or **Transactions → Download** (trade history, which also gives cost bases).")
        up = st.file_uploader("CommSec CSV", type=["csv"], key="commsec")
        owner = st.text_input("Owner", value="Joint", help="A name, 'Joint', or e.g. 'Alex:60,Sam:40'")
        if up:
            s = db.all_settings()
            try:
                imported, kind = commsec.parse(up.getvalue(), {"owner": owner, "yield": s["default_share_yield_pct"],
                                                               "franking": s["default_share_franking_pct"],
                                                               "growth": s["default_share_growth_pct"]})
            except Exception as e:  # noqa: BLE001
                st.error(f"Couldn't read that file: {e}. If you share a sample (with numbers changed), the importer can be adapted.")
                imported = None
            if imported is not None:
                st.write(f"Read a CommSec **{kind}** file: {len(imported)} holdings, "
                         f"market value {w.money((imported['units'] * imported['price']).sum())}.")
                st.dataframe(imported, hide_index=True, width="stretch")
                missing = imported.loc[imported["cost_base"].isna(), "name"].tolist()
                if missing:
                    st.warning("CommSec didn't include a purchase price for " + ", ".join(missing) +
                               ". Enter their cost base below so capital gains are right; until then the current value is used.")
                mode = st.radio("How to apply", ["Update matching codes and add new ones", "Replace all holdings"], horizontal=True)
                if st.button("Apply import", type="primary"):
                    cur = db.load("holdings")
                    out = imported if mode.startswith("Replace") or cur.empty else commsec.merge_into(cur, imported)
                    db.save("holdings", out)
                    w.invalidate()
                    st.success("Holdings updated")
                    st.rerun()
    st.caption("Yield, franking and growth are assumptions. Common ASX codes are pre-filled with rough values.")
    w.edit_table("holdings", caption=False)
    h = db.load("holdings")
    if h.empty:
        return
    h["value"] = h["units"].fillna(0) * h["price"].fillna(0)
    h["gain"] = h["value"] - h["cost_base"].fillna(0)
    h["dividends"] = h["value"] * h["dividend_yield_pct"].fillna(0) / 100
    h["franking"] = h["dividends"] * h["franking_pct"].fillna(0) / 100 * 0.3 / 0.7
    w.tiles([
        ("Market value", w.money(h["value"].sum()), None),
        ("Unrealised gain", w.money(h["gain"].sum()), "Before CGT discount"),
        ("Dividends / yr", w.money(h["dividends"].sum()), "Estimated from your yield assumptions"),
        ("Franking credits / yr", w.money(h["franking"].sum()), "Credited against your tax, refundable if excess"),
    ])
    c1, c2 = st.columns(2)
    with c1:
        w.chart(charts.donut(h.set_index("name")["value"], "Portfolio by holding"))
    with c2:
        fig = go.Figure()
        fig.add_bar(x=h["name"], y=h["cost_base"], name="Cost base", marker_color=charts.PALETTE[0])
        fig.add_bar(x=h["name"], y=h["gain"], name="Unrealised gain", marker_color=charts.POS)
        fig.update_layout(barmode="relative", title="Cost base and gain", height=380)
        w.chart(fig)
    fig = go.Figure()
    fig.add_bar(x=h["name"], y=h["dividends"], name="Cash dividend", marker_color=charts.PALETTE[0])
    fig.add_bar(x=h["name"], y=h["franking"], name="Franking credit", marker_color=charts.PALETTE[3])
    fig.update_layout(barmode="stack", title="Dividends and franking credits (annual)", height=360)
    w.chart(fig)


def income_tab():
    st.caption("Calculated from balances and your yield, interest and rent assumptions.")
    proj = w.projection()
    fy = w.year_picker(proj, "inv_inc_year")
    ctx = next(c for c in proj.contexts if c.fy == fy)
    f = proj.flows[(proj.flows.fy == fy) & (proj.flows.kind == "income")
                   & proj.flows.category.isin(["Dividends", "Interest", "Investment income", "Rent"])].copy()
    if f.empty:
        st.info("No investment income.")
        return
    f["source"] = f["label"].str.split(": ", n=1).str[-1]
    frank = ctx.extra.get("franking_credits", 0.0)
    w.tiles([(k, w.money(f.loc[f.category == k, "amount"].sum()), None)
             for k in ["Dividends", "Interest", "Investment income", "Rent"] if (f.category == k).any()]
            + [("Franking credits", w.money(frank), "Reduce tax; refunded if more than tax payable")])
    fig = go.Figure()
    cm = charts.color_map(["Dividends", "Interest", "Investment income", "Rent"])
    for cat in ["Dividends", "Interest", "Investment income", "Rent"]:
        part = f[f.category == cat]
        if part.empty:
            continue
        fig.add_bar(y=part["source"], x=part["amount"], name=cat, orientation="h", marker_color=cm[cat],
                    hovertemplate=f"{cat}: $%{{x:,.0f}}<extra></extra>")
    fig.update_layout(barmode="stack", title=f"Investment income, {ctx.cfg['label']}", height=150 + 32 * len(f),
                      hovermode="closest", xaxis_tickprefix="$", xaxis_tickformat=",", yaxis=dict(autorange="reversed"))
    w.chart(fig)
    real = w.real_toggle("inv_inc_real")
    g = proj.flows[(proj.flows.kind == "income") & proj.flows.category.isin(["Dividends", "Interest", "Investment income", "Rent"])].copy()
    if real:
        g["amount"] = g["amount"] / g["index"]
    piv = g.pivot_table(index="fy_label", columns="category", values="amount", aggfunc="sum").fillna(0).reset_index()
    w.chart(charts.stacked_bar_time(piv, "fy_label", [c for c in piv.columns if c != "fy_label"], "Investment income by year"))
