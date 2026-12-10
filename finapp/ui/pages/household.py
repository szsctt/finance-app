import json
from datetime import date

import pandas as pd
import streamlit as st

from ... import db, sample_data, tax as taxmod
from .. import widgets as w


def render():
    st.title("Household & settings")
    st.subheader("People")
    w.edit_table("people")

    st.subheader("Assumptions")
    s = db.all_settings()
    with st.form("settings"):
        c1, c2, c3 = st.columns(3)
        infl = c1.number_input("Inflation % p.a.", value=float(s["inflation_pct"]), step=0.25,
                               help="Used to grow expenses, wages, rents and costs, and to show results in today's dollars.")
        years = c2.number_input("Projection length (years)", value=int(s["projection_years"]), min_value=5, max_value=60)
        family = c3.checkbox("Treat as a family for Medicare levy surcharge", value=bool(s["household_is_family"]))
        c1, c2, c3 = st.columns(3)
        dy = c1.number_input("Default yield % for new share purchases", value=float(s["default_share_yield_pct"]))
        df_ = c2.number_input("Default franked % for new share purchases", value=float(s["default_share_franking_pct"]))
        dg = c3.number_input("Default growth % for new share purchases", value=float(s["default_share_growth_pct"]))
        idx = st.checkbox("Index tax brackets with inflation after the last known year", value=bool(s["index_tax_brackets"]),
                          help="Australian brackets are not indexed by law, so 'bracket creep' raises tax over time. Tick to assume future governments hand it back.")
        if st.form_submit_button("Save assumptions", type="primary"):
            for k, v in {"inflation_pct": infl, "projection_years": int(years), "household_is_family": family,
                         "default_share_yield_pct": dy, "default_share_franking_pct": df_,
                         "default_share_growth_pct": dg, "index_tax_brackets": idx}.items():
                db.set_setting(k, v)
            w.invalidate()
            st.toast("Saved")

    st.subheader("Tax rates in use")
    cfg = taxmod.load_config()
    rows = []
    for fy, c in cfg["years"].items():
        rows.append({"Year": fy, **{f"Rate above ${t:,.0f}": f"{r:.0%}" for t, r in c["brackets"][1:]},
                     "Medicare": f"{c['medicare_levy']:.0%}", "Super guarantee": f"{c['sg_rate']:.1%}",
                     "Concessional cap": f"${c['concessional_cap']:,.0f}", "Non-concessional cap": f"${c['non_concessional_cap']:,.0f}"})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption(f"Edit `{taxmod.CONFIG_PATH}` to change these. Later years reuse the last year shown; super caps and "
               "Medicare thresholds are indexed with inflation.")

    st.subheader("Your data")
    st.caption(f"Everything is stored locally in `{db.db_path()}`.")
    c1, c2, c3 = st.columns(3)
    c1.download_button("Download backup (JSON)", db.export_json(), file_name=f"finance-backup-{date.today()}.json",
                       mime="application/json")
    up = c2.file_uploader("Restore from backup", type=["json"], label_visibility="collapsed")
    if up and c2.button("Restore this backup (replaces current data)"):
        db.import_json(up.getvalue().decode())
        w.invalidate()
        st.success("Restored")
    with c3.popover("Demo data"):
        st.write("Replace everything with the demo household?")
        if st.button("Yes, load demo"):
            sample_data.load_demo()
            w.invalidate()
            st.rerun()
        if st.button("Clear all data"):
            for name in ("people", "income_streams", "budget", "cash_accounts", "holdings", "other_investments",
                         "properties", "loans", "super_accounts", "milestones", "allocation_rules", "category_rules"):
                db.save(name, pd.DataFrame())
            with db.connect() as con:
                con.execute("DELETE FROM transactions")
            w.invalidate()
            st.rerun()
