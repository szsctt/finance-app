import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ... import charts, db
from ...importers import commsec
from .. import widgets as w


def render():
    st.title("Investments")
    tabs = st.tabs(["Shares & ETFs", "Cash & interest accounts", "Other investments", "Growth over time"])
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
                w.chart(charts.hbar(pd.Series(inc.values, index=cash["name"]), "Interest per year"))
        st.caption("Offset accounts are entered against their loan on the **Property & loans** page.")
    with tabs[2]:
        w.edit_table("other_investments")
    with tabs[3]:
        proj = w.projection()
        real = w.real_toggle("inv_real")
        yrs = proj.real() if real else proj.years
        w.chart(charts.stacked_area(yrs, "fy_label", ["Cash", "Offset accounts", "Shares", "Other investments"],
                                    "Projected liquid investments"))
        f = proj.flows[proj.flows.kind == "allocation"].copy()
        if not f.empty:
            if real:
                f["amount"] = f["amount"] / f["index"]
            f["amount"] = -f["amount"]
            piv = f.pivot_table(index="fy_label", columns="category", values="amount", aggfunc="sum").fillna(0).reset_index()
            w.chart(charts.stacked_bar_time(piv, "fy_label", [c for c in piv.columns if c != "fy_label"],
                                            "Where each year's surplus is invested (your allocation rules)"))


def shares_tab():
    with st.expander("Import from CommSec", expanded=db.load("holdings").empty):
        st.markdown("In CommSec: **Portfolio → Accounts → Download CSV** (holdings), or **Transactions → Download** "
                    "(trade history, which also rebuilds cost bases). Upload either here.")
        up = st.file_uploader("CommSec CSV", type=["csv"], key="commsec")
        owner = st.text_input("Owner of these holdings", value="Joint", help="A name, 'Joint', or e.g. 'Alex:60,Sam:40'")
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
    st.caption("Yield, franking and growth are your assumptions; common ASX codes are pre-filled with rough values.")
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
    fig.update_layout(barmode="stack", title="Expected annual dividends and franking credits", height=360)
    w.chart(fig)
