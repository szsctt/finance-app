import plotly.graph_objects as go
import streamlit as st

from ... import charts, db
from .. import widgets as w


def render():
    st.title("Superannuation")
    st.markdown("Employer super guarantee and salary sacrifice come from **Income**. Add personal deductible or "
                "after-tax contributions here, or plan lump sums as milestones. From retirement age (60+), the "
                "projection switches each account to an account-based pension paying the minimum drawdown, tax-free.")
    w.edit_table("super_accounts")
    accs = db.load("super_accounts")
    if accs.empty:
        return
    proj = w.projection()
    ctx = proj.contexts[0]
    cap = ctx.cfg["concessional_cap"]

    st.subheader(f"Contributions vs caps, {ctx.cfg['label']}")
    people = sorted(set(accs["person"].dropna()))
    fig = go.Figure()
    sg = ctx.extra.get("sg", {})
    ss = ctx.extra.get("salary_sacrifice", {})
    personal = {p: ctx.tax[p].deductions.get("Personal super contributions", 0.0) if p in ctx.tax else 0.0 for p in people}
    for name, vals, color in [("Employer SG", sg, charts.PALETTE[0]), ("Salary sacrifice", ss, charts.PALETTE[6]),
                              ("Personal deductible", personal, charts.PALETTE[2])]:
        fig.add_bar(y=people, x=[vals.get(p, 0.0) for p in people], name=name, orientation="h", marker_color=color,
                    marker_line=dict(color="white", width=2), hovertemplate=f"{name}: $%{{x:,.0f}}<extra></extra>")
    fig.add_vline(x=cap, line_dash="dash", line_color=charts.NEG, annotation_text=f"Concessional cap ${cap:,.0f}")
    fig.update_layout(barmode="stack", height=150 + 60 * len(people), hovermode="closest",
                      title="Concessional (before-tax) contributions", xaxis_tickprefix="$", xaxis_tickformat=",")
    w.chart(fig)
    room = {p: cap - sg.get(p, 0) - ss.get(p, 0) - personal.get(p, 0) for p in people}
    w.tiles([(f"{p}: cap space left", w.money(v), "Unused cap may be carried forward for 5 years if your total super balance is under $500k.")
             for p, v in room.items()])

    st.subheader("Projected balances")
    real = w.real_toggle("super_real")
    yrs = proj.real() if real else proj.years
    cols = [f"Super: {p}" for p in people if f"Super: {p}" in yrs]
    w.chart(charts.lines(yrs, "fy_label", cols, "Super balance by person"))
    peo = db.load("people").set_index("name")
    tiles = []
    for p in people:
        if p not in peo.index or f"Super: {p}" not in yrs:
            continue
        ry = int(peo.at[p, "birth_year"] or 0) + int(peo.at[p, "retirement_age"] or 65)
        row = yrs[yrs.fy == ry]
        if not row.empty:
            tiles.append((f"{p} at retirement ({ry})", w.money_short(row[f"Super: {p}"].iloc[0]),
                          "Today's dollars" if real else "Nominal dollars"))
    if tiles:
        w.tiles(tiles)
