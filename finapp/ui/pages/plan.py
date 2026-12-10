from datetime import date

import pandas as pd
import streamlit as st

from ... import charts, db
from ...projection.milestones import ACTIONS
from .. import widgets as w


def render():
    st.title("Plan")
    st.markdown("A plan is your current situation plus **milestones** (dated changes) and **surplus rules** "
                "(where spare cash goes each year). Start and end dates on income, budget items, properties and loans "
                "also act as milestones.")

    st.subheader("Milestones")
    w.edit_table("milestones", caption=True)
    with st.expander("Available milestone actions"):
        st.dataframe(pd.DataFrame([{"Action": k, "Applies to": v["target"], "What it does": v["help"]}
                                   for k, v in ACTIONS.items()]), hide_index=True, width="stretch")

    events = timeline_events()
    if not events.empty:
        w.chart(charts.timeline(events))

    st.subheader("Where surplus cash goes")
    w.edit_table("allocation_rules")
    proj = w.projection()
    fy = w.year_picker(proj, "plan_year")
    f = proj.flows[(proj.flows.fy == fy) & (proj.flows.kind.isin(["allocation", "funding"]))]
    surplus = proj.years.loc[proj.years.fy == fy, "Surplus"].iloc[0]
    if surplus >= 0:
        links = [("Surplus", r["category"], -r["amount"]) for r in f[f.kind == "allocation"].to_dict("records")]
        w.chart(charts.sankey(links, f"Surplus of {w.money(surplus)} allocated", {"Surplus": charts.POS}, height=380))
    else:
        st.warning(f"Shortfall of {w.money(-surplus)} this year, funded from:")
        st.dataframe(f[["label", "amount"]], hide_index=True)


def timeline_events() -> pd.DataFrame:
    ev = []
    for m in db.records("milestones"):
        if m.get("date"):
            ev.append({"date": m["date"], "label": m.get("name") or m.get("action"), "group": "Milestones"})
    for s in db.records("income_streams"):
        for k, lab in (("start_date", "starts"), ("end_date", "ends")):
            if s.get(k) and s[k] > date.today():
                ev.append({"date": s[k], "label": f"{s['name']} {lab}", "group": "Income"})
    for b in db.records("budget"):
        for k, lab in (("start_date", "starts"), ("end_date", "ends")):
            if b.get(k) and b[k] > date.today():
                ev.append({"date": b[k], "label": f"{b['name']} {lab}", "group": "Expenses"})
    for p in db.records("properties"):
        if p.get("purchase_date") and p["purchase_date"] > date.today():
            ev.append({"date": p["purchase_date"], "label": f"Buy {p['name']}", "group": "Property"})
        if p.get("sale_date"):
            ev.append({"date": p["sale_date"], "label": f"Sell {p['name']}", "group": "Property"})
    for p in db.records("people"):
        if p.get("birth_year") and p.get("retirement_age"):
            ev.append({"date": date(int(p["birth_year"]) + int(p["retirement_age"]), 7, 1),
                       "label": f"{p['name']} reaches {int(p['retirement_age'])}", "group": "People"})
    return pd.DataFrame(ev)
