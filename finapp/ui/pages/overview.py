import pandas as pd
import streamlit as st

from ... import charts, db, sample_data
from .. import widgets as w

ASSETS = ["Cash", "Offset accounts", "Shares", "Other investments", "Property", "Super"]
LIABS = ["Loans", "Shortfall debt"]


def render():
    st.title("Overview")
    w.plan_caption()
    if db.is_empty():
        st.info("No data yet. Load the demo household, or enter your own under **Household & settings**.")
        c1, c2 = st.columns(2)
        if c1.button("Load demo household", type="primary"):
            sample_data.load_demo()
            w.invalidate()
            st.rerun()
        c2.page_link(st.session_state["pages"]["household"], label="Household & settings →")
        return

    proj = w.projection()
    real = w.real_toggle("ov_real")
    yrs = proj.real() if real else proj.years
    y0 = proj.years.iloc[0]
    last = yrs.iloc[-1]
    w.tiles([
        ("Net worth today", w.money_short(y0["Net worth"]), "Includes super and property."),
        (f"Income {y0['fy_label']}", w.money_short(y0["Income"]), "Before tax. Includes rent, dividends and interest."),
        (f"Tax {y0['fy_label']}", w.money_short(y0["Tax"]), "Income tax and Medicare, after offsets and franking credits."),
        (f"Surplus {y0['fy_label']}", w.money_short(y0["Surplus"]), "After tax, spending, property costs and loan repayments."),
        (f"Net worth {last['fy_label']}", w.money_short(last["Net worth"]), "In today's dollars" if real else "Nominal dollars"),
    ])

    fy = w.year_picker(proj, "ov_year", "Year")
    w.chart(charts.projection_sankey(proj.flows, fy))

    c1, c2 = st.columns([2, 1])
    with c1:
        w.chart(charts.stacked_area(yrs, "fy_label", ASSETS + LIABS, "Net worth",
                                    line_col="Net worth", negative=LIABS))
    with c2:
        now = proj.years.iloc[0]
        w.chart(charts.donut(pd.Series({k: now[k] for k in ASSETS}), "Assets"))

    w.chart(charts.stacked_bar_time(yrs, "fy_label",
                                    ["Living expenses", "Property costs", "Loan interest", "Loan principal", "Tax", "Reinvested income", "Surplus"],
                                    "Outgoings by year"))
    if proj.notes:
        with st.expander(f"Events and warnings ({len(proj.notes)})"):
            for n in proj.notes:
                st.write("•", n)
