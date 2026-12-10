"""Plotly chart builders. Pages call these; each returns a ``go.Figure``."""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio

from . import tax as taxmod

PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
GREY = "#9c9c9c"
POS, NEG = "#008a17", "#ec4647"

pio.templates["finapp"] = go.layout.Template(layout=go.Layout(
    colorway=PALETTE,
    font=dict(family="Inter, -apple-system, Segoe UI, sans-serif", size=13),
    hovermode="x unified",
    margin=dict(l=10, r=10, t=50, b=10),
    legend=dict(orientation="h", yanchor="top", y=-0.12, xanchor="left", x=0, traceorder="normal"),
    xaxis=dict(showgrid=False),
    yaxis=dict(gridcolor="rgba(128,128,128,0.15)", zeroline=False),
    bargap=0.25,
))
pio.templates.default = "plotly_white+finapp"


def money(v: float) -> str:
    return f"-${-v:,.0f}" if v < 0 else f"${v:,.0f}"


def fold_other(s: pd.Series, keep: int = 7, label: str = "Other") -> pd.Series:
    s = s.sort_values(ascending=False)
    if len(s) <= keep + 1:
        return s
    return pd.concat([s.iloc[:keep], pd.Series({label: s.iloc[keep:].sum()})])


def color_map(names) -> dict:
    """Stable colours: same name -> same colour within one chart."""
    return {n: (PALETTE[i] if i < len(PALETTE) else GREY) for i, n in enumerate(names)}


def donut(s: pd.Series, title: str, keep: int = 7) -> go.Figure:
    s = fold_other(s[s > 0], keep)
    cm = color_map(s.index)
    fig = go.Figure(go.Pie(labels=s.index, values=s.values, hole=0.55, sort=False,
                           marker=dict(colors=[cm[n] for n in s.index], line=dict(color="white", width=2)),
                           textinfo="label+percent", textposition="outside",
                           hovertemplate="%{label}<br>$%{value:,.0f} (%{percent})<extra></extra>"))
    fig.update_layout(title=title, showlegend=False, height=380,
                      annotations=[dict(text=f"<b>{money(s.sum())}</b>", showarrow=False, font_size=16)])
    return fig


def hbar(s: pd.Series, title: str, color=PALETTE[0]) -> go.Figure:
    s = s.sort_values()
    fig = go.Figure(go.Bar(x=s.values, y=s.index, orientation="h", marker_color=color,
                           text=[money(v) for v in s.values], textposition="outside",
                           hovertemplate="%{y}: $%{x:,.0f}<extra></extra>"))
    fig.update_layout(title=title, height=max(250, 28 * len(s) + 80), hovermode="closest",
                      xaxis=dict(showticklabels=False))
    return fig


def treemap(df: pd.DataFrame, path: list[str], value: str, title: str) -> go.Figure:
    import plotly.express as px
    fig = px.treemap(df, path=path, values=value, color=path[0], color_discrete_sequence=PALETTE)
    fig.update_traces(texttemplate="%{label}<br>$%{value:,.0f}", hovertemplate="%{label}: $%{value:,.0f}<extra></extra>")
    fig.update_layout(title=title, height=420, margin=dict(t=50, l=0, r=0, b=0))
    return fig


def stacked_bar_time(df: pd.DataFrame, x: str, cols: list[str], title: str, y_title: str = "$",
                     negative: list[str] | None = None) -> go.Figure:
    fig = go.Figure()
    cm = color_map(cols)
    for c in cols:
        sign = -1 if negative and c in negative else 1
        fig.add_bar(x=df[x], y=sign * df[c], name=c, marker_color=cm[c],
                    hovertemplate=f"{c}: $%{{y:,.0f}}<extra></extra>")
    fig.update_layout(title=title, barmode="relative", yaxis_title=y_title, height=420)
    return fig


def stacked_area(df: pd.DataFrame, x: str, cols: list[str], title: str, line_col: str | None = None,
                 negative: list[str] | None = None) -> go.Figure:
    fig = go.Figure()
    cm = color_map(cols)
    for c in cols:
        if c not in df or not df[c].abs().sum():
            continue
        sign = -1 if negative and c in negative else 1
        fig.add_scatter(x=df[x], y=sign * df[c], name=c, mode="lines", stackgroup="neg" if sign < 0 else "pos",
                        line=dict(width=0.5, color=cm[c]), hovertemplate=f"{c}: $%{{y:,.0f}}<extra></extra>")
    if line_col:
        fig.add_scatter(x=df[x], y=df[line_col], name=line_col, mode="lines",
                        line=dict(width=3, color="#191919"), hovertemplate=f"{line_col}: $%{{y:,.0f}}<extra></extra>")
    fig.update_layout(title=title, height=460)
    return fig


def lines(df: pd.DataFrame, x: str, cols: list[str], title: str, y_title="$") -> go.Figure:
    fig = go.Figure()
    cm = color_map(cols)
    for c in cols:
        fig.add_scatter(x=df[x], y=df[c], name=c, mode="lines", line=dict(width=2, color=cm[c]),
                        hovertemplate=f"{c}: $%{{y:,.0f}}<extra></extra>")
    fig.update_layout(title=title, yaxis_title=y_title, height=400)
    return fig


def sankey(links: list[tuple[str, str, float]], title: str, node_colors: dict | None = None, height=560) -> go.Figure:
    links = [(a, b, v) for a, b, v in links if v > 0.5]
    nodes = []
    for a, b, _ in links:
        for n in (a, b):
            if n not in nodes:
                nodes.append(n)
    idx = {n: i for i, n in enumerate(nodes)}
    node_colors = node_colors or {}
    default = {n: PALETTE[i % len(PALETTE)] for i, n in enumerate(nodes)}
    colors = [node_colors.get(n, default[n]) for n in nodes]

    def rgba(hexc, a=0.35):
        h = hexc.lstrip("#")
        return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{a})"

    totals = {}
    for a, b, v in links:
        totals[b] = totals.get(b, 0) + v
        totals.setdefault(a, 0)
    out_tot = {}
    for a, b, v in links:
        out_tot[a] = out_tot.get(a, 0) + v
    labels = [f"{n}  {money(max(totals.get(n, 0), out_tot.get(n, 0)))}" for n in nodes]
    fig = go.Figure(go.Sankey(
        arrangement="snap",
        node=dict(label=labels, color=colors, pad=14, thickness=16, line=dict(width=0),
                  hovertemplate="%{label}<extra></extra>"),
        link=dict(source=[idx[a] for a, _, _ in links], target=[idx[b] for _, b, _ in links],
                  value=[v for *_, v in links],
                  color=[rgba(colors[idx[a]] if node_colors.get(b) == "#191919" else colors[idx[b]]) for a, b, _ in links],
                  hovertemplate="%{source.label} → %{target.label}<br>$%{value:,.0f}<extra></extra>"),
    ))
    fig.update_layout(title=title, height=height, hovermode="closest", font_size=12)
    return fig


def projection_sankey(flows: pd.DataFrame, fy: int, title: str | None = None) -> go.Figure:
    """Where the money went in one projected year: income sources -> uses -> where the surplus went."""
    f = flows[flows["fy"] == fy]
    links = []
    hub = "Cash in"
    inc = f[(f["kind"] == "income")].groupby("label")["amount"].sum()
    inc = fold_other(inc[inc > 0], 9, "Other income")
    for lbl, v in inc.items():
        links.append((lbl, hub, v))
    cap_in = f[(f["kind"].isin(["capital", "funding"])) & (f["amount"] > 0)].groupby("category")["amount"].sum()
    for lbl, v in cap_in.items():
        links.append((lbl, hub, v))
    tax_ = f[f["kind"] == "tax"]
    refund = -tax_[tax_["amount"] > 0]["amount"].sum()
    if refund < 0:
        links.append(("Tax refunds", hub, -refund))
    out_groups = {
        "tax": "Tax", "expense": None, "property": "Property costs", "loan_interest": "Loan interest",
        "loan_principal": "Loan principal", "super": "Super contributions",
    }
    for kind, node in out_groups.items():
        part = f[(f["kind"] == kind) & (f["amount"] < 0)]
        if part.empty:
            continue
        if kind == "expense":
            by = fold_other(-part.groupby("category")["amount"].sum(), 8, "Other spending")
            total = by.sum()
            links.append((hub, "Living expenses", total))
            for c, v in by.items():
                links.append(("Living expenses", c, v))
        else:
            links.append((hub, node, -part["amount"].sum()))
    cap_out = f[(f["kind"] == "capital") & (f["amount"] < 0)].groupby("category")["amount"].sum()
    for lbl, v in cap_out.items():
        links.append((hub, lbl, -v))
    alloc = f[f["kind"] == "allocation"].groupby("label")["amount"].sum()
    if not alloc.empty:
        links.append((hub, "Surplus", -alloc.sum()))
        for lbl, v in alloc.items():
            links.append(("Surplus", lbl, -v))
    colors = {hub: "#191919", "Tax": NEG, "Surplus": POS, "Living expenses": PALETTE[1]}
    return sankey(links, title or f"Where the money goes, {taxmod.fy_label(fy)}", colors)


def bracket_chart(results: dict, cfg: dict) -> go.Figure:
    """Each person's taxable income split into the brackets, coloured by rate."""
    brackets = cfg["brackets"]
    rates = [r for _, r in brackets]
    seq = ["#cce3fd", "#9dc8f7", "#519ced", "#2370cd", "#0e3d7e"]
    fig = go.Figure()
    people = list(results)
    for i, (thr, rate) in enumerate(brackets):
        upper = brackets[i + 1][0] if i + 1 < len(brackets) else None
        xs, txt = [], []
        for p in people:
            fill = results[p].brackets[i]
            xs.append(fill["income_in_bracket"])
            txt.append(f"{rate:.0%}: {money(fill['income_in_bracket'])} → tax {money(fill['tax'])}")
        label = f"{rate:.0%} ({money(thr)}–{money(upper) if upper else '+'})"
        fig.add_bar(y=people, x=xs, orientation="h", name=label, marker_color=seq[i % len(seq)],
                    marker_line=dict(color="white", width=2), hovertext=txt, hovertemplate="%{hovertext}<extra></extra>")
    for p in people:
        r = results[p]
        if r.exempt_income > 0:
            fig.add_bar(y=[p], x=[r.exempt_income], orientation="h", name="Tax-free income",
                        marker_color=POS, marker_pattern_shape="/", showlegend=p == people[0],
                        hovertemplate=f"Tax-free: {money(r.exempt_income)}<extra></extra>")
    for thr, _ in brackets[1:]:
        fig.add_vline(x=thr, line_dash="dot", line_color=GREY)
    fig.update_layout(barmode="stack", title=f"Taxable income by tax bracket, {cfg.get('label', '')}",
                      height=160 + 70 * len(people), hovermode="closest", xaxis_tickprefix="$", xaxis_tickformat=",")
    return fig


def rate_curve(cfg: dict, people_incomes: dict, max_income: float | None = None) -> go.Figure:
    top = max_income or max(250000, max(people_incomes.values(), default=0) * 1.3)
    xs = np.linspace(0, top, 400)
    taxes = np.array([taxmod.simple_tax(x, cfg) for x in xs])
    avg = np.where(xs > 0, taxes / np.maximum(xs, 1), 0)
    marg = np.gradient(taxes, xs)
    fig = go.Figure()
    fig.add_scatter(x=xs, y=marg, name="Marginal rate (incl. Medicare)", line=dict(color=PALETTE[0], width=2, shape="hv"),
                    hovertemplate="$%{x:,.0f}: %{y:.1%}<extra>marginal</extra>")
    fig.add_scatter(x=xs, y=avg, name="Average rate", line=dict(color=PALETTE[1], width=2),
                    hovertemplate="$%{x:,.0f}: %{y:.1%}<extra>average</extra>")
    for i, (p, inc) in enumerate(people_incomes.items()):
        t = taxmod.simple_tax(inc, cfg)
        fig.add_scatter(x=[inc], y=[t / inc if inc else 0], mode="markers+text", text=[p], textposition="top center",
                        marker=dict(size=12, color=PALETTE[2 + i % 6], line=dict(color="white", width=2)),
                        name=p, showlegend=False, hovertemplate=f"{p}: $%{{x:,.0f}}, avg %{{y:.1%}}<extra></extra>")
    fig.update_layout(title=f"Tax rates by taxable income, {cfg.get('label', '')}", yaxis_tickformat=".0%",
                      xaxis_tickprefix="$", xaxis_tickformat=",", height=400, hovermode="closest")
    return fig


def tax_waterfall(r: taxmod.TaxResult, person: str) -> go.Figure:
    steps = [("Assessable income", r.total_assessable, "absolute")]
    for k, v in r.deductions.items():
        steps.append((k, -v, "relative"))
    steps.append(("Taxable income", r.taxable_income, "total"))
    fig = go.Figure(go.Waterfall(
        x=[s[0] for s in steps], y=[s[1] for s in steps], measure=[s[2] for s in steps],
        increasing=dict(marker_color=PALETTE[0]), decreasing=dict(marker_color=NEG), totals=dict(marker_color="#1b64be"),
        text=[money(s[1]) for s in steps], textposition="outside", connector=dict(line=dict(color=GREY, width=1)),
        hovertemplate="%{x}: $%{y:,.0f}<extra></extra>",
    ))
    fig.update_layout(title=f"{person}: from income to taxable income", height=380, hovermode="closest", showlegend=False)
    return fig


def tax_components(r: taxmod.TaxResult, person: str) -> go.Figure:
    steps = [("Tax on brackets", r.gross_tax, "relative"), ("Low income offset", -r.lito, "relative"),
             ("Medicare levy", r.medicare_levy, "relative"), ("Medicare levy surcharge", r.medicare_levy_surcharge, "relative"),
             ("Division 293", r.div293, "relative"), ("Franking credits", -r.franking_offset, "relative"),
             ("Net tax", r.net_tax, "total")]
    steps = [s for s in steps if abs(s[1]) > 0.5 or s[2] == "total"]
    fig = go.Figure(go.Waterfall(
        x=[s[0] for s in steps], y=[s[1] for s in steps], measure=[s[2] for s in steps],
        increasing=dict(marker_color=NEG), decreasing=dict(marker_color=POS), totals=dict(marker_color="#191919"),
        text=[money(s[1]) for s in steps], textposition="outside", connector=dict(line=dict(color=GREY, width=1)),
        hovertemplate="%{x}: $%{y:,.0f}<extra></extra>",
    ))
    fig.update_layout(title=f"{person}: how the tax bill is built", height=380, hovermode="closest", showlegend=False)
    return fig


def loan_paths(years: pd.DataFrame, loan_cols: list[str], title="Loan balances") -> go.Figure:
    return lines(years, "fy_label", loan_cols, title)


def timeline(events: pd.DataFrame, title="Plan timeline") -> go.Figure:
    """events: date, label, group"""
    fig = go.Figure()
    groups = list(dict.fromkeys(events["group"]))
    cm = color_map(groups)
    for g in groups:
        e = events[events["group"] == g]
        fig.add_scatter(x=e["date"], y=[g] * len(e), mode="markers+text", text=e["label"], textposition="top center",
                        marker=dict(size=14, color=cm[g], line=dict(color="white", width=2), symbol="diamond"),
                        name=g, hovertemplate="%{x|%d %b %Y}: %{text}<extra></extra>")
    fig.add_vline(x=pd.Timestamp.today(), line_dash="dot", line_color=GREY)
    fig.update_layout(title=title, height=180 + 60 * len(groups), hovermode="closest", showlegend=False,
                      yaxis=dict(showgrid=False))
    return fig
