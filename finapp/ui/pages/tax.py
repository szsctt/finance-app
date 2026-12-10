import copy

import pandas as pd
import streamlit as st

from ... import charts, tax as taxmod
from .. import widgets as w


def render():
    st.title("Tax")
    proj = w.projection()
    if proj.tax.empty:
        st.info("Add people and income first.")
        return
    fy = w.year_picker(proj, "tax_year")
    ctx = next(c for c in proj.contexts if c.fy == fy)
    res = ctx.tax_results
    st.caption(f"Using {ctx.cfg['rates_from']} rates. Australian resident rates; see Household & settings for the table.")

    w.tiles([(f"{p}: tax", w.money(r.net_tax),
              f"Taxable {w.money(r.taxable_income)}, tax-free {w.money(r.exempt_income)}, "
              f"average rate {r.average_rate:.1%}, marginal rate {r.marginal_rate:.0%}") for p, r in res.items()]
            + [("Household tax", w.money(sum(r.net_tax for r in res.values())), None)])

    w.chart(charts.bracket_chart(res, ctx.cfg))
    w.chart(charts.rate_curve(ctx.cfg, {p: r.taxable_income for p, r in res.items()}))

    for p, r in res.items():
        st.subheader(p)
        c1, c2 = st.columns(2)
        with c1:
            w.chart(charts.tax_waterfall(r, p))
        with c2:
            w.chart(charts.tax_components(r, p))
        with st.expander(f"{p}: details"):
            items = [("Assessable", k, v) for k, v in r.assessable.items()] + \
                    [("Deduction", k, -v) for k, v in r.deductions.items()] + [
                    ("Result", "Taxable income", r.taxable_income), ("Result", "Tax-free (exempt) income", r.exempt_income),
                    ("Tax", "Tax on taxable income", r.gross_tax), ("Tax", "Low income tax offset", -r.lito),
                    ("Tax", "Medicare levy", r.medicare_levy), ("Tax", "Medicare levy surcharge", r.medicare_levy_surcharge),
                    ("Tax", "Division 293 (super)", r.div293), ("Tax", "Franking credits", -r.franking_offset),
                    ("Tax", "Net tax", r.net_tax)]
            st.dataframe(pd.DataFrame(items, columns=["Type", "Item", "Amount"]).style.format({"Amount": "${:,.0f}"}),
                         hide_index=True, width="stretch")
            if r.exempt_income:
                saved = taxmod.calculate(_with_taxable(ctx.tax[p], r.exempt_income), ctx.cfg).net_tax - r.net_tax
                st.info(f"The tax-free part of {p}'s income ({w.money(r.exempt_income)}) saves about {w.money(saved)} "
                        "in tax compared with it being taxed as salary.")

    st.subheader("What if?")
    c1, c2, c3 = st.columns(3)
    who = c1.selectbox("Person", list(res))
    extra = c2.number_input("Extra taxable income ($)", value=10000, step=1000)
    deduction = c3.number_input("Extra deduction ($)", value=0, step=1000)
    ti = copy.deepcopy(ctx.tax[who])
    ti.other_taxable += extra
    ti.deductions["What-if deduction"] = ti.deductions.get("What-if deduction", 0) + deduction
    new = taxmod.calculate(ti, ctx.cfg)
    diff = new.net_tax - res[who].net_tax
    net_change = extra - deduction
    st.write(f"Tax changes by **{w.money(diff)}**"
             + (f", i.e. {diff / net_change:.1%} of the net change in income." if net_change else "."))

    st.subheader("Tax over time")
    real = w.real_toggle("tax_real")
    t = proj.tax.copy()
    if real:
        t["net_tax"] = t["net_tax"] / t["index"]
    piv = t.pivot_table(index="fy_label", columns="person", values="net_tax", aggfunc="sum").reset_index()
    w.chart(charts.stacked_bar_time(piv, "fy_label", [c for c in piv.columns if c != "fy_label"], "Net tax by person"))
    rates = proj.tax.pivot_table(index="fy_label", columns="person", values="average_rate").reset_index()
    fig = charts.lines(rates, "fy_label", [c for c in rates.columns if c != "fy_label"], "Average tax rate", y_title="")
    fig.update_traces(hovertemplate="%{y:.1%}")
    fig.update_layout(yaxis_tickformat=".0%")
    w.chart(fig)


def _with_taxable(ti, amount):
    t = copy.deepcopy(ti)
    t.salary += amount
    return t
