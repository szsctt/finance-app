from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ... import categorise, charts, db, sample_data
from ...importers import bank_csv
from .. import widgets as w


def _learner() -> categorise.Learner:
    tx = db.load("transactions")
    manual = tx[tx["category_source"] == "manual"]
    return categorise.Learner().fit(manual["description"], manual["category"])


def _spending(tx: pd.DataFrame, cats: pd.DataFrame) -> pd.DataFrame:
    excl = set(cats.loc[cats["exclude_from_spending"].fillna(False).astype(bool), "name"])
    s = tx[(tx["amount"] < 0) & (~tx["category"].isin(excl))].copy()
    s["spend"] = -s["amount"]
    grp = dict(zip(cats["name"], cats["group"]))
    ess = dict(zip(cats["name"], cats["essential"]))
    s["group"] = s["category"].map(grp).fillna("Other")
    s["essential"] = s["category"].map(ess).fillna(False).map(lambda v: "Essential" if v else "Discretionary")
    s["month"] = pd.to_datetime(s["date"]).dt.to_period("M").dt.to_timestamp()
    return s


def render():
    st.title("Spending")
    sample_data.ensure_categories()
    tabs = st.tabs(["Analysis", "Transactions", "Import statements", "Rules & categories", "Budget for projections"])
    with tabs[2]:
        import_tab()
    with tabs[1]:
        transactions_tab()
    with tabs[0]:
        analysis_tab()
    with tabs[3]:
        st.subheader("Your categorisation rules")
        st.caption("Rules are checked before anything else. Example: pattern `metro hospital`, category Salary, applies to Credits.")
        w.edit_table("category_rules", caption=False)
        if st.button("Re-categorise all transactions (keeps the ones you set by hand)"):
            recategorise()
        st.subheader("Categories")
        w.edit_table("categories", caption=False)
        with st.expander("Built-in merchant rules"):
            st.dataframe(pd.DataFrame(categorise.DEFAULT_RULES, columns=["Contains", "Category", "Applies to"]),
                         hide_index=True, width="stretch")
    with tabs[4]:
        budget_tab()


def recategorise():
    tx = db.load("transactions", include_id=True)
    if tx.empty:
        return
    out = categorise.categorise(tx, db.load("category_rules"), _learner())
    changed = out[(out["category"] != tx["category"]) | (out["category_source"] != tx["category_source"])]
    for r in changed.to_dict("records"):
        db.update_by_id("transactions", r["id"], {"category": r["category"], "category_source": r["category_source"]})
    st.toast(f"Updated {len(changed)} transactions")


def import_tab():
    st.markdown("Upload CSV exports from your bank (CommBank, ANZ, Westpac, NAB, ING, Macquarie, Up, Bendigo, etc.). "
                "Columns are detected automatically; duplicates are skipped, so overlapping statements are fine.")
    files = st.file_uploader("Bank statement CSVs", type=["csv"], accept_multiple_files=True)
    if not files:
        return
    for i, f in enumerate(files):
        with st.container(border=True):
            st.markdown(f"**{f.name}**")
            raw = f.getvalue()
            acct = st.text_input("Account name", value=f.name.rsplit(".", 1)[0], key=f"acct{i}")
            try:
                parsed, m = bank_csv.parse(raw, acct, f.name)
            except Exception as e:  # noqa: BLE001
                st.error(f"Couldn't read this file automatically: {e}")
                parsed, m = None, None
            raw_df, has_header = bank_csv.read_raw(raw, None if m is None else m.has_header)
            with st.expander("Column mapping" + (" (auto-detected)" if m else "")):
                cols = list(raw_df.columns)
                none = "—"
                c = st.columns(6)
                hh = c[0].checkbox("Has header", value=has_header, key=f"hh{i}")
                if hh != has_header:
                    raw_df, _ = bank_csv.read_raw(raw, hh)
                    cols = list(raw_df.columns)
                    m = bank_csv.guess_mapping(raw_df, hh)

                def pick(label, cur, k, allow_none=False):
                    opts = ([none] if allow_none else []) + cols
                    idx = opts.index(cur) if cur in opts else 0
                    v = c[k].selectbox(label, opts, index=idx, key=f"{label}{i}")
                    return None if v == none else v
                d = pick("Date", m.date if m else None, 1)
                desc = pick("Description", m.description if m else None, 2)
                amt = pick("Amount", m.amount if m else None, 3, True)
                deb = pick("Debit", m.debit if m else None, 4, True)
                cre = pick("Credit", m.credit if m else None, 5, True)
                st.dataframe(raw_df.head(5), width="stretch")
                new_m = bank_csv.Mapping(date=d, description=desc, amount=amt, debit=deb, credit=cre, has_header=hh)
                if m is None or new_m != m:
                    try:
                        parsed, m = bank_csv.parse(raw, acct, f.name, new_m)
                    except Exception as e:  # noqa: BLE001
                        st.error(str(e))
                        continue
            if parsed is None or parsed.empty:
                st.warning("No transactions found with this mapping.")
                continue
            parsed = categorise.categorise(parsed, db.load("category_rules"), _learner())
            st.write(f"{len(parsed)} transactions from {parsed['date'].min():%d %b %Y} to {parsed['date'].max():%d %b %Y}. "
                     f"Money in {w.money(parsed.loc[parsed.amount > 0, 'amount'].sum())}, "
                     f"money out {w.money(-parsed.loc[parsed.amount < 0, 'amount'].sum())}.")
            st.dataframe(parsed[["date", "description", "amount", "category", "category_source"]].head(15),
                         hide_index=True, width="stretch")
            if st.button("Import", key=f"imp{i}", type="primary"):
                n = db.append("transactions", parsed)
                st.success(f"Imported {n} new transactions ({len(parsed) - n} already in the database).")


def transactions_tab():
    tx = db.load("transactions", include_id=True)
    if tx.empty:
        st.info("No transactions yet. Use **Import statements**.")
        return
    cats = db.load("categories")["name"].tolist()
    c1, c2, c3, c4 = st.columns([2, 2, 2, 1])
    dmin, dmax = tx["date"].min(), tx["date"].max()
    rng = c1.date_input("Dates", value=(dmin, dmax), min_value=dmin, max_value=dmax, format="DD/MM/YYYY")
    acct = c2.multiselect("Accounts", sorted(tx["account"].dropna().unique()))
    catf = c3.multiselect("Categories", sorted(tx["category"].dropna().unique()))
    unc = c4.checkbox("Uncategorised only")
    q = st.text_input("Search description", placeholder="e.g. woolworths")
    f = tx.copy()
    if isinstance(rng, tuple) and len(rng) == 2:
        f = f[(f["date"] >= rng[0]) & (f["date"] <= rng[1])]
    if acct:
        f = f[f["account"].isin(acct)]
    if catf:
        f = f[f["category"].isin(catf)]
    if unc:
        f = f[f["category"].isin(["Uncategorised", None]) | f["category"].isna()]
    if q:
        f = f[f["description"].str.contains(q, case=False, na=False)]
    f = f.sort_values("date", ascending=False)
    st.caption(f"{len(f)} transactions shown. Change a category and save; tick *make rule* to apply it to every "
               "transaction from that merchant from now on.")
    view = f[["id", "date", "description", "amount", "account", "category", "category_source"]].copy()
    view.insert(6, "make rule", False)
    view.insert(0, "delete", False)
    with st.form("tx_form", border=False):
        edited = st.data_editor(
            view, hide_index=True, width="stretch", height=520, key="tx_editor",
            disabled=["id", "date", "description", "amount", "account", "category_source"],
            column_config={
                "id": None,
                "date": st.column_config.DateColumn("Date", format="DD/MM/YYYY"),
                "amount": st.column_config.NumberColumn("Amount", format="dollar"),
                "category": st.column_config.SelectboxColumn("Category", options=cats),
                "category_source": st.column_config.TextColumn("Categorised by", help="manual, rule, learned, default or none"),
                "make rule": st.column_config.CheckboxColumn("Make rule", help="Create a rule from this merchant"),
                "delete": st.column_config.CheckboxColumn("Delete"),
            })
        if st.form_submit_button("Save changes", type="primary"):
            save_tx_edits(view, edited)
            st.rerun()


def save_tx_edits(before: pd.DataFrame, after: pd.DataFrame):
    b = before.set_index("id")
    rules = db.load("category_rules")
    new_rules = []
    n = 0
    for r in after.to_dict("records"):
        rid = r["id"]
        if r["delete"]:
            db.delete_ids("transactions", [rid])
            continue
        if r["category"] != b.at[rid, "category"]:
            db.update_by_id("transactions", rid, {"category": r["category"], "category_source": "manual"})
            n += 1
        if r["make rule"]:
            key = categorise.merchant_key(r["description"])
            if key and key not in set(rules["pattern"].astype(str)) | {x["pattern"] for x in new_rules}:
                new_rules.append({"pattern": key, "category": r["category"], "priority": 150, "direction": "Any"})
    if new_rules:
        db.save("category_rules", pd.concat([rules, pd.DataFrame(new_rules)], ignore_index=True))
        recategorise()
    st.toast(f"Updated {n} categories, added {len(new_rules)} rules")


def analysis_tab():
    tx = db.load("transactions")
    if tx.empty:
        st.info("Import bank statements to see where your money goes.")
        return
    cats = db.load("categories")
    dmax = tx["date"].max()
    periods = {"Last 3 months": 92, "Last 6 months": 183, "Last 12 months": 365, "All": None}
    p = st.radio("Period", list(periods), index=2, horizontal=True)
    if periods[p]:
        tx = tx[tx["date"] >= dmax - timedelta(days=periods[p])]
    s = _spending(tx, cats)
    months = max(1, s["month"].nunique())
    income = tx[(tx["amount"] > 0) & (tx["category"].isin(["Salary", "Other income", "Interest income"]))]["amount"].sum()
    w.tiles([
        ("Spending", w.money(s["spend"].sum()), None),
        ("Per month (avg)", w.money(s["spend"].sum() / months), None),
        ("Income received", w.money(income), "Credits categorised as Salary, Other income or Interest income"),
        ("Uncategorised", w.money(s.loc[s.category == "Uncategorised", "spend"].sum()), "Fix these on the Transactions tab"),
    ])
    by_cat = s.groupby("category")["spend"].sum()
    c1, c2 = st.columns(2)
    with c1:
        w.chart(charts.donut(by_cat, "Spending by category"))
    with c2:
        w.chart(charts.treemap(s, ["group", "category"], "spend", "Spending by group and category"))

    top = charts.fold_other(by_cat, 7).index.tolist()
    s["cat7"] = s["category"].where(s["category"].isin(top), "Other")
    piv = s.pivot_table(index="month", columns="cat7", values="spend", aggfunc="sum").fillna(0).reset_index()
    order = [c for c in top if c in piv.columns] + (["Other"] if "Other" in piv.columns else [])
    w.chart(charts.stacked_bar_time(piv, "month", order, "Monthly spending by category"))

    c1, c2 = st.columns(2)
    with c1:
        ess = s.groupby("essential")["spend"].sum()
        w.chart(charts.donut(ess, "Essential vs discretionary"))
    with c2:
        s["merchant"] = s["description"].map(categorise.merchant_key).str.title()
        w.chart(charts.hbar(s.groupby("merchant")["spend"].sum().nlargest(12), "Top merchants"))

    # actual money flow: income categories -> spending categories / saved
    inc = tx[tx["amount"] > 0].groupby("category")["amount"].sum()
    inc = inc[~inc.index.isin(["Transfer"])]
    links = [(f"In: {k}", "Money in", v) for k, v in inc.items()]
    for k, v in charts.fold_other(by_cat, 9, "Other spending").items():
        links.append(("Money in", k, v))
    leftover = inc.sum() - by_cat.sum()
    if leftover > 0:
        links.append(("Money in", "Not spent", leftover))
    w.chart(charts.sankey(links, f"Money in and out ({p.lower()})", {"Money in": "#191919", "Not spent": charts.POS}))
    st.caption("Transfers between your own accounts, loan repayments and investments are excluded from spending "
               "(change this per category on the Rules & categories tab).")


def budget_tab():
    st.markdown("These annual amounts drive the projections. Build them from your transactions, then adjust.")
    tx = db.load("transactions")
    if not tx.empty:
        cats = db.load("categories")
        s = _spending(tx[tx["date"] >= tx["date"].max() - timedelta(days=365)], cats)
        span_days = max(30, (s["date"].max() - s["date"].min()).days + 1) if not s.empty else 365
        annual = (s.groupby("category")["spend"].sum() * 365 / span_days).round(-1)
        budget = db.load("budget")
        cmp = pd.DataFrame({"Actual (annualised)": annual,
                            "Budget": budget.groupby("category")["annual_amount"].sum()}).fillna(0)
        cmp = cmp[(cmp.sum(axis=1) > 0)].sort_values("Actual (annualised)", ascending=False)
        fig = go.Figure()
        fig.add_bar(x=cmp.index, y=cmp["Actual (annualised)"], name="Actual (annualised)", marker_color=charts.PALETTE[0])
        fig.add_bar(x=cmp.index, y=cmp["Budget"], name="Budget", marker_color=charts.PALETTE[1])
        fig.update_layout(title=f"Budget vs actual spending (annualised from {span_days} days)", barmode="group", height=400)
        w.chart(fig)
        if st.button("Replace budget with annualised actuals by category"):
            new = pd.DataFrame({"name": annual.index, "category": annual.index, "annual_amount": annual.values,
                                "essential": [bool(dict(zip(cats.name, cats.essential)).get(c)) for c in annual.index],
                                "indexed": True})
            keep = budget[~budget["category"].isin(annual.index)]
            db.save("budget", pd.concat([new, keep], ignore_index=True))
            w.invalidate()
            st.rerun()
    w.edit_table("budget")
