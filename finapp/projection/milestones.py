"""Milestone actions.

A milestone is a dated change to the plan. Each action is a small function
registered with ``@action("Name", "help text")``. To add a new kind of
milestone, write one more function here; it appears in the Plan page's
dropdown automatically.

Amounts are in today's dollars unless the help text says otherwise. A
milestone applies from the start of the financial year that contains its date.
"""
from __future__ import annotations

from datetime import date, timedelta

from .. import tax as taxmod

ACTIONS: dict[str, dict] = {}


def action(name: str, help: str, target: str = ""):
    def deco(fn):
        ACTIONS[name] = {"fn": fn, "help": help, "target": target}
        return fn
    return deco


def _find(items, name):
    n = str(name or "").strip().lower()
    return [it for it in items if str(it.get("name", "")).strip().lower() == n]


def _num(v, d=0.0):
    try:
        return d if v is None or v != v else float(v)
    except (TypeError, ValueError):
        return d


@action("Set income amount", "Sets an income stream's gross annual amount (today's $).", "Income stream")
def _set_income(state, ctx, m):
    for s in _find(state["income"], m["target"]):
        s["gross_annual"] = _num(m["amount"]) / ((1 + _num(s.get("growth_above_inflation_pct")) / 100) ** ctx.t or 1)


@action("Change income by %", "Raises (or with a negative value, lowers) an income stream by a percentage.", "Income stream")
def _change_income(state, ctx, m):
    for s in _find(state["income"], m["target"]):
        s["gross_annual"] = _num(s.get("gross_annual")) * (1 + _num(m["amount"]) / 100)


@action("End income stream", "Stops an income stream from this date (e.g. resigning, retiring).", "Income stream")
def _end_income(state, ctx, m):
    for s in _find(state["income"], m["target"]):
        s["end_date"] = m["date"] - timedelta(days=1)


@action("Set salary sacrifice", "Sets annual salary sacrifice to super for an income stream (today's $).", "Income stream")
def _set_ss(state, ctx, m):
    for s in _find(state["income"], m["target"]):
        s["salary_sacrifice_annual"] = _num(m["amount"])


def _budget_targets(state, target):
    hits = _find(state["budget"], target)
    if not hits:
        hits = [b for b in state["budget"] if str(b.get("category", "")).lower() == str(target or "").lower()]
    if not hits and str(target or "").lower() in ("all", "*"):
        hits = state["budget"]
    return hits


@action("Set expense amount", "Sets a budget item (or every item in a category) to an annual amount (today's $). Creates the item if missing.", "Budget item or category")
def _set_exp(state, ctx, m):
    hits = _budget_targets(state, m["target"])
    if not hits:
        state["budget"].append({"name": m["target"], "category": m["target"], "annual_amount": _num(m["amount"]), "indexed": True})
        return
    per = _num(m["amount"]) / len(hits)
    for b in hits:
        b["annual_amount"] = per


@action("Change expense by %", "Changes a budget item, a category, or 'All' by a percentage.", "Budget item, category or All")
def _chg_exp(state, ctx, m):
    for b in _budget_targets(state, m["target"]):
        b["annual_amount"] = _num(b.get("annual_amount")) * (1 + _num(m["amount"]) / 100)


@action("End expense", "Stops a budget item or category from this date (e.g. childcare ends).", "Budget item or category")
def _end_exp(state, ctx, m):
    for b in _budget_targets(state, m["target"]):
        b["end_date"] = m["date"] - timedelta(days=1)


@action("One-off expense", "A single cost this year, e.g. a car or renovation (today's $).", "Description")
def _one_off_exp(state, ctx, m):
    ctx.add(m.get("name") or m["target"] or "One-off expense", -_num(m["amount"]) * ctx.index, "expense", "One-off")


@action("One-off tax-free income", "A single tax-free receipt, e.g. inheritance or gift (today's $).", "Description")
def _one_off_inc(state, ctx, m):
    ctx.add(m.get("name") or m["target"] or "One-off income", _num(m["amount"]) * ctx.index, "income", "One-off")


@action("One-off taxable income", "A single taxable amount for a person, e.g. a bonus (today's $).", "Person")
def _one_off_taxable(state, ctx, m):
    person = m["target"] if m["target"] in ctx.people else ctx.people[0]
    amt = _num(m["amount"]) * ctx.index
    ctx.ti(person).other_taxable += amt
    ctx.add(m.get("name") or "Taxable one-off", amt, "income", "One-off", person)


@action("Invest lump sum in shares", "Buys shares from cash (today's $). Target is a code; a new holding is created if needed.", "Share code")
def _buy_shares(state, ctx, m):
    from .steps import _apply
    amt = _num(m["amount"]) * ctx.index
    got = _apply(state, ctx, {"target_type": "Shares", "target": m["target"] or "New investments"}, amt)
    ctx.add(f"Buy shares: {m['target'] or 'portfolio'}", -got, "capital", "Share purchase")


@action("Sell shares", "Sells shares worth this amount (today's $) from a code, or 'All' proportionally. CGT is calculated.", "Share code or All")
def _sell_shares(state, ctx, m):
    from .engine import parse_owner
    hs = state["holdings"] if str(m["target"] or "all").lower() in ("all", "*", "") else _find(state["holdings"], m["target"])
    total = sum(h["value"] for h in hs)
    if total <= 0:
        return
    sell = min(total, _num(m["amount"]) * ctx.index) if _num(m["amount"]) > 0 else total
    for h in hs:
        frac = sell / total
        proceeds, cost = h["value"] * frac, h["cost_base"] * frac
        h["value"] -= proceeds
        h["cost_base"] -= cost
        gain = proceeds - cost
        for p, share in parse_owner(h.get("owner"), ctx.people).items():
            ti = ctx.ti(p)
            if gain >= 0:
                ti.capital_gains_discountable += gain * share
            else:
                ti.capital_losses += -gain * share
    ctx.add(f"Sell shares: {m['target'] or 'All'}", sell, "capital", "Share sale")


@action("Non-concessional super contribution", "After-tax lump sum into a person's super this year (today's $).", "Person")
def _ncc(state, ctx, m):
    person = m["target"] if m["target"] in ctx.people else ctx.people[0]
    amt = _num(m["amount"]) * ctx.index
    state["pending"].setdefault(person, {})
    state["pending"][person]["ncc"] = state["pending"][person].get("ncc", 0.0) + amt


@action("Change allocation rule value", "Changes the value of a surplus allocation rule (by rule name).", "Rule name")
def _rule(state, ctx, m):
    for r in _find(state["rules"], m["target"]):
        r["value"] = _num(m["amount"])


@action("Turn allocation rule on/off", "Amount 1 turns the rule on, 0 turns it off.", "Rule name")
def _rule_toggle(state, ctx, m):
    for r in _find(state["rules"], m["target"]):
        r["active"] = bool(_num(m["amount"]))


@action("Set loan interest rate", "Sets a loan's interest rate % (target a loan name, or 'All').", "Loan name or All")
def _loan_rate(state, ctx, m):
    loans = state["loans"] if str(m["target"] or "").lower() in ("all", "*", "") else _find(state["loans"], m["target"])
    for ln in loans:
        ln["interest_rate_pct"] = _num(m["amount"])


@action("Set rent", "Sets weekly rent for a property (today's $).", "Property")
def _rent(state, ctx, m):
    for p in _find(state["properties"], m["target"]):
        p["rent_weekly"] = _num(m["amount"])


@action("Set inflation rate", "Changes the assumed inflation rate % from this year on.", "")
def _infl(state, ctx, m):
    state["inflation"] = _num(m["amount"], 3.0) / 100


@action("Note only", "Marks an event on the timeline without changing numbers.", "")
def _note(state, ctx, m):
    pass


def apply_milestones(state, ctx):
    for m in state["milestones"]:
        d = m.get("date")
        if not isinstance(d, date) or taxmod.fy_start_year(d) != ctx.fy:
            continue
        a = ACTIONS.get(m.get("action") or "Note only")
        if a is None:
            ctx.notes.append(f"Unknown milestone action '{m.get('action')}'")
            continue
        a["fn"](state, ctx, m)
        ctx.notes.append(f"Milestone: {m.get('name') or m.get('action')}")
