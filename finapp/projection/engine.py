"""Year-by-year household projection.

How it works
------------
Each financial year runs the functions in ``STEPS`` in order. A step reads and
updates the mutable ``state`` (balances, holdings, loans...) and records money
movements as ``Flow`` objects plus tax items in ``ctx.tax[person]``. Then tax is
calculated, the cash surplus (or shortfall) is allocated using your rules, and
a snapshot row is stored.

To add a new feature (say, a HECS/HELP debt or a car lease), write a step
function ``def my_step(state, ctx): ...`` and add it to ``STEPS`` in
``steps.py`` before ``tax_step``. Charts and the Sankey diagram pick up new
flows automatically from their ``kind`` and ``category``.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from .. import tax as taxmod


@dataclass
class Flow:
    label: str
    amount: float  # + money in, - money out (household cash)
    kind: str  # income | expense | property | loan_interest | loan_principal | super | tax | capital | allocation | funding
    category: str = ""
    person: str | None = None


@dataclass
class YearContext:
    fy: int
    t: int
    index: float  # price level relative to today (1.0 in the first year)
    inflation: float
    cfg: dict
    people: list[str]
    flows: list[Flow] = field(default_factory=list)
    tax: dict = field(default_factory=dict)  # person -> TaxInputs
    tax_results: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    extra: dict = field(default_factory=dict)  # free-form per-year values for new features/charts

    @property
    def start(self) -> date:
        return date(self.fy, 7, 1)

    @property
    def end(self) -> date:
        return date(self.fy + 1, 6, 30)

    def add(self, label, amount, kind, category="", person=None):
        if abs(amount) > 0.005:
            self.flows.append(Flow(label, float(amount), kind, category or label, person))

    def ti(self, person: str) -> taxmod.TaxInputs:
        if person not in self.tax:
            self.tax[person] = taxmod.TaxInputs()
        return self.tax[person]

    def deduct(self, person: str, label: str, amount: float):
        d = self.ti(person).deductions
        d[label] = d.get(label, 0.0) + amount

    def year_fraction(self, start, end) -> float:
        """Share of this FY that falls between ``start`` and ``end`` (None = open-ended), by month."""
        s = max(self.start, start) if start else self.start
        e = min(self.end, end) if end else self.end
        if s > e:
            return 0.0
        months = (e.year - s.year) * 12 + (e.month - s.month) + 1
        return max(0.0, min(1.0, months / 12))


def parse_owner(owner: str | None, people: list[str]) -> dict[str, float]:
    """'Joint' -> equal split; 'Alex' -> 100%; 'Alex:60,Sam:40' -> custom split."""
    if not people:
        return {}
    if not owner or str(owner).strip().lower() in ("joint", "both", "all", "household", ""):
        return {p: 1 / len(people) for p in people}
    s = str(owner).strip()
    if ":" in s:
        parts = {}
        for chunk in s.split(","):
            if ":" in chunk:
                n, v = chunk.split(":", 1)
                try:
                    parts[n.strip()] = float(v)
                except ValueError:
                    pass
        total = sum(parts.values()) or 1
        return {n: v / total for n, v in parts.items() if n in people} or {p: 1 / len(people) for p in people}
    match = [p for p in people if p.lower() == s.lower()]
    return {match[0]: 1.0} if match else {p: 1 / len(people) for p in people}


@dataclass
class Scenario:
    """Everything the engine needs. Built from the database by ``model.load_scenario``."""
    people: list[dict]
    income_streams: list[dict]
    budget: list[dict]
    cash_accounts: list[dict]
    holdings: list[dict]
    other_investments: list[dict]
    properties: list[dict]
    loans: list[dict]
    super_accounts: list[dict]
    milestones: list[dict]
    allocation_rules: list[dict]
    settings: dict
    start_fy: int | None = None


@dataclass
class Projection:
    years: pd.DataFrame  # one row per FY with totals and balances (nominal $)
    flows: pd.DataFrame  # every flow: fy, label, amount, kind, category, person
    tax: pd.DataFrame  # per person per FY
    notes: list[str]
    contexts: list[YearContext]

    def real(self, df: pd.DataFrame | None = None) -> pd.DataFrame:
        """Convert money columns to today's dollars using each year's price index."""
        df = (self.years if df is None else df).copy()
        idx = df["index"]
        for c in df.columns:
            if c not in ("fy", "fy_label", "t", "index", "inflation") and pd.api.types.is_numeric_dtype(df[c]):
                df[c] = df[c] / idx
        return df


def run(scenario: Scenario, years: int | None = None, steps=None) -> Projection:
    from .steps import STEPS, init_state  # local import keeps the registry easy to extend

    steps = steps or STEPS
    settings = scenario.settings
    n = int(years or settings.get("projection_years", 30))
    start = scenario.start_fy or taxmod.current_fy()
    state = init_state(copy.deepcopy(scenario))
    people = [p["name"] for p in scenario.people] or ["Me"]

    rows, flows, taxrows, ctxs, notes = [], [], [], [], []
    index = 1.0
    inflation = float(settings.get("inflation_pct", 3.0)) / 100
    for t in range(n):
        fy = start + t
        state["inflation"] = inflation
        cfg = taxmod.year_config(fy, inflation, bool(settings.get("index_tax_brackets", False)))
        ctx = YearContext(fy=fy, t=t, index=index, inflation=inflation, cfg=cfg, people=people)
        for step in steps:
            step(state, ctx)
        inflation = state["inflation"]  # milestones may change it
        row = ctx.extra.pop("snapshot")
        row.update({"fy": fy, "fy_label": taxmod.fy_label(fy), "t": t, "index": index, "inflation": inflation})
        rows.append(row)
        for f in ctx.flows:
            flows.append({"fy": fy, "fy_label": taxmod.fy_label(fy), "index": index, **f.__dict__})
        for p, r in ctx.tax_results.items():
            taxrows.append({
                "fy": fy, "fy_label": taxmod.fy_label(fy), "index": index, "person": p,
                "taxable_income": r.taxable_income, "exempt_income": r.exempt_income,
                "gross_tax": r.gross_tax, "lito": r.lito, "medicare_levy": r.medicare_levy,
                "mls": r.medicare_levy_surcharge, "franking_offset": r.franking_offset, "div293": r.div293,
                "net_tax": r.net_tax, "marginal_rate": r.marginal_rate, "average_rate": r.average_rate,
                **{f"assess: {k}": v for k, v in r.assessable.items()},
                **{f"deduct: {k}": v for k, v in r.deductions.items()},
            })
        notes.extend(f"{taxmod.fy_label(fy)}: {m}" for m in ctx.notes)
        ctxs.append(ctx)
        index *= 1 + inflation
    years_df = pd.DataFrame(rows).fillna(0.0)
    first = ["fy", "fy_label", "t", "index", "inflation"]
    years_df = years_df[first + [c for c in years_df.columns if c not in first]]
    return Projection(years_df, pd.DataFrame(flows), pd.DataFrame(taxrows).fillna(0.0), notes, ctxs)
