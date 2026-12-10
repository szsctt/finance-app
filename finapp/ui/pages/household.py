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
                               help="Default for all plans. A plan can override it.")
        years = c2.number_input("Projection length (years)", value=int(s["projection_years"]), min_value=5, max_value=60)
        family = c3.checkbox("Family for Medicare levy surcharge", value=bool(s["household_is_family"]))
        c1, c2, c3 = st.columns(3)
        dy = c1.number_input("Yield % for new shares", value=float(s["default_share_yield_pct"]))
        df_ = c2.number_input("Franked % for new shares", value=float(s["default_share_franking_pct"]))
        dg = c3.number_input("Growth % for new shares", value=float(s["default_share_growth_pct"]))
        idx = st.checkbox("Index tax brackets after the last known year", value=bool(s["index_tax_brackets"]),
                          help="Brackets aren't indexed by law, so bracket creep raises tax over time.")
        if st.form_submit_button("Save", type="primary"):
            for k, v in {"inflation_pct": infl, "projection_years": int(years), "household_is_family": family,
                         "default_share_yield_pct": dy, "default_share_franking_pct": df_,
                         "default_share_growth_pct": dg, "index_tax_brackets": idx}.items():
                db.set_setting(k, v)
            w.invalidate()
            st.toast("Saved")

    st.subheader("Tax rates")
    cfg = taxmod.load_config()
    rows = []
    for fy, c in cfg["years"].items():
        rows.append({"Year": fy, **{f"Rate above ${t:,.0f}": f"{r:.0%}" for t, r in c["brackets"][1:]},
                     "Medicare": f"{c['medicare_levy']:.0%}", "Super guarantee": f"{c['sg_rate']:.1%}",
                     "Concessional cap": f"${c['concessional_cap']:,.0f}", "Non-concessional cap": f"${c['non_concessional_cap']:,.0f}"})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption(f"Set in `{taxmod.CONFIG_PATH}`. Later years reuse the last year; super caps and Medicare thresholds are indexed.")

    st.subheader("Data")
    st.caption(f"Stored in `{db.db_path()}`.")
    c1, c2, c3 = st.columns(3)
    c1.download_button("Download backup", db.export_json(), file_name=f"finance-backup-{date.today()}.json",
                       mime="application/json")
    up = c2.file_uploader("Restore from backup", type=["json"], label_visibility="collapsed")
    if up and c2.button("Restore (replaces current data)"):
        db.import_json(up.getvalue().decode())
        w.invalidate()
        st.success("Restored")
    c1, c2, _ = st.columns(3)
    with c1.popover("Clear all data", icon=":material/delete:"):
        st.write("Delete all people, income, spending, investments, property, super, plans and rules? "
                 "Download a backup first if you might want it back.")
        keep_tx = st.checkbox("Keep bank transactions and categories")
        keep_settings = st.checkbox("Keep assumptions (inflation etc.)", value=True)
        if st.button("Delete everything", type="primary"):
            db.clear_all(keep_transactions=keep_tx, keep_settings=keep_settings)
            w.invalidate()
            st.rerun()
    with c2.popover("Load demo household"):
        st.write("Replace all data with the demo household?")
        if st.button("Load demo", type="primary"):
            sample_data.load_demo()
            w.invalidate()
            st.rerun()
