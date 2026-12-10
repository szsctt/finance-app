"""Projection steps. Each runs once per financial year, in the order of ``STEPS``."""
from __future__ import annotations

from datetime import date

from .. import tax as taxmod
from .engine import YearContext, parse_owner
from .milestones import apply_milestones

# Minimum pension drawdown rates by age (account-based pensions)
MIN_DRAWDOWN = [(65, 0.04), (75, 0.05), (80, 0.06), (85, 0.07), (90, 0.09), (95, 0.11), (200, 0.14)]


def _num(v, default=0.0) -> float:
    try:
        if v is None or v != v:  # NaN check
            return default
        return float(v)
    except (TypeError, ValueError):
        return default


def _fy_of(d) -> int | None:
    return taxmod.fy_start_year(d) if isinstance(d, date) else None


def init_state(sc) -> dict:
    people = [p["name"] for p in sc.people] or ["Me"]
    for h in sc.holdings:
        h["value"] = _num(h.get("units")) * _num(h.get("price"))
        h["cost_base"] = _num(h.get("cost_base"), h["value"]) or h["value"]
    for o in sc.other_investments:
        o["value"] = _num(o.get("value"))
        o["cost_base"] = _num(o.get("cost_base"), o["value"]) or o["value"]
    for c in sc.cash_accounts:
        c["balance"] = _num(c.get("balance"))
    for p in sc.properties:
        p["value"] = _num(p.get("value"))
        p["cost_base"] = _num(p.get("cost_base"), p["value"]) or p["value"]
        p["status"] = "planned" if (p.get("purchase_date") and p["purchase_date"] > date.today()) else "owned"
    for ln in sc.loans:
        ln["balance"] = _num(ln.get("balance"))
        ln["offset_balance"] = _num(ln.get("offset_balance"))
        ln["term_months"] = int(round(_num(ln.get("term_years"), 25) * 12))
        ln["io_months"] = int(round(_num(ln.get("interest_only_years")) * 12)) if ln.get("repayment_type") == "Interest only" else 0
        if ln.get("repayment_type") == "Interest only" and ln["io_months"] == 0:
            ln["io_months"] = ln["term_months"]
        ln["status"] = "planned" if (ln.get("start_date") and ln["start_date"] > date.today()) else "active"
        ln["planned_amount"] = ln["balance"]
    for s in sc.super_accounts:
        s["balance"] = _num(s.get("balance"))
    if not any(c.get("is_default") for c in sc.cash_accounts):
        if sc.cash_accounts:
            sc.cash_accounts[0]["is_default"] = True
        else:
            sc.cash_accounts.append({"name": "Cash", "owner": "Joint", "balance": 0.0, "interest_rate_pct": 0.0, "is_default": True})
    return {
        "sc": sc, "people": people,
        "people_rows": {p["name"]: p for p in sc.people},
        "income": sc.income_streams, "budget": sc.budget, "cash": sc.cash_accounts,
        "holdings": sc.holdings, "other": sc.other_investments, "properties": sc.properties,
        "loans": sc.loans, "super": sc.super_accounts, "milestones": sc.milestones,
        "rules": sc.allocation_rules, "settings": sc.settings,
        "carried_losses": {p["name"]: _num(p.get("carried_capital_losses")) for p in sc.people},
        "shortfall": 0.0,  # unfunded deficit (think: credit card / redraw)
        "pending": {},  # staged per-year items from milestones: person -> {...}
        "inflation": float(sc.settings.get("inflation_pct", 3.0)) / 100,
    }


# --- income ---------------------------------------------------------------------------

def income_step(state, ctx: YearContext):
    sg_rate = ctx.cfg["sg_rate"]
    contrib = state.setdefault("concessional", {})
    contrib.clear()
    for s in state["income"]:
        f = ctx.year_fraction(s.get("start_date"), s.get("end_date"))
        if f <= 0:
            continue
        person = s.get("person") or ctx.people[0]
        growth = (1 + _num(s.get("growth_above_inflation_pct")) / 100) ** ctx.t
        gross = _num(s.get("gross_annual")) * ctx.index * growth * f
        if gross <= 0:
            continue
        tax_free = min(gross, _num(s.get("tax_free_amount")) * ctx.index * growth * f + gross * _num(s.get("tax_free_pct")) / 100)
        sacrifice = min(_num(s.get("salary_sacrifice_annual")) * ctx.index * f, gross - tax_free)
        taxable = gross - tax_free - sacrifice
        ti = ctx.ti(person)
        typ = s.get("type") or "Salary/wages"
        if typ == "Salary/wages":
            ti.salary += taxable
        elif typ == "Self-employed":
            ti.business_income += taxable
        elif typ == "Tax-free":
            tax_free += taxable
            taxable = 0.0
        else:
            ti.other_taxable += taxable
        ti.exempt_income += tax_free
        if s.get("reportable_fringe_benefits"):
            ti.reportable_fringe_benefits += tax_free
        exp = _num(s.get("business_expenses_annual")) * ctx.index * f
        if exp:
            ctx.deduct(person, "Business expenses" if typ == "Self-employed" else "Work-related deductions", exp)
            ctx.add(f"{s['name']} expenses", -exp, "expense", "Work & business expenses", person)
        sg = sg_rate * gross if (s.get("super_guarantee") and typ == "Salary/wages") else 0.0
        contrib[person] = contrib.get(person, 0.0) + sg + sacrifice
        ctx.extra.setdefault("sg", {}).setdefault(person, 0.0)
        ctx.extra["sg"][person] += sg
        ctx.extra.setdefault("salary_sacrifice", {}).setdefault(person, 0.0)
        ctx.extra["salary_sacrifice"][person] += sacrifice
        ctx.add(s["name"], gross - sacrifice, "income", typ, person)
        if tax_free:
            ctx.extra.setdefault("tax_free_income", 0.0)
            ctx.extra["tax_free_income"] += tax_free


def expense_step(state, ctx: YearContext):
    for b in state["budget"]:
        f = ctx.year_fraction(b.get("start_date"), b.get("end_date"))
        amt = _num(b.get("annual_amount")) * (ctx.index if b.get("indexed", True) is not False else 1.0) * f
        if amt:
            ctx.add(b["name"], -amt, "expense", b.get("category") or "Other")


def cash_step(state, ctx: YearContext):
    for c in state["cash"]:
        interest = c["balance"] * _num(c.get("interest_rate_pct")) / 100
        if interest <= 0:
            continue
        for p, share in parse_owner(c.get("owner"), ctx.people).items():
            ctx.ti(p).interest += interest * share
        ctx.add(f"Interest: {c['name']}", interest, "income", "Interest")
        if c.get("reinvest", True) is not False:
            c["balance"] += interest
            ctx.add(f"Reinvested: {c['name']}", -interest, "reinvest", "Reinvested")


def shares_step(state, ctx: YearContext):
    corp = ctx.cfg["corporate_tax_rate_for_franking"]
    for h in state["holdings"]:
        v = h["value"]
        if v <= 0:
            continue
        div = v * _num(h.get("dividend_yield_pct")) / 100
        frank = div * _num(h.get("franking_pct")) / 100 * corp / (1 - corp)
        for p, share in parse_owner(h.get("owner"), ctx.people).items():
            ti = ctx.ti(p)
            ti.dividends += div * share
            ti.franking_credits += frank * share
        ctx.add(f"Dividends: {h['name']}", div, "income", "Dividends")
        if h.get("reinvest"):
            h["value"] += div
            h["cost_base"] += div  # DRP shares get a cost base equal to the dividend
            ctx.add(f"Reinvested: {h['name']}", -div, "reinvest", "Reinvested")
        ctx.extra["franking_credits"] = ctx.extra.get("franking_credits", 0.0) + frank
        h["value"] = v * (1 + _num(h.get("growth_pct")) / 100)


def other_investments_step(state, ctx: YearContext):
    for o in state["other"]:
        v = o["value"]
        if v <= 0:
            continue
        inc = v * _num(o.get("income_yield_pct")) / 100
        if inc:
            for p, share in parse_owner(o.get("owner"), ctx.people).items():
                if o.get("income_taxable", True) is not False:
                    ctx.ti(p).other_investment_income += inc * share
                else:
                    ctx.ti(p).exempt_income += inc * share
            ctx.add(f"Income: {o['name']}", inc, "income", "Investment income")
            if o.get("reinvest", True) is not False:
                o["value"] += inc
                o["cost_base"] += inc
                ctx.add(f"Reinvested: {o['name']}", -inc, "reinvest", "Reinvested")
        o["value"] = v * (1 + _num(o.get("growth_pct")) / 100)


# --- property & loans --------------------------------------------------------------------

def _loans_for(state, prop_name):
    return [ln for ln in state["loans"] if ln.get("property") == prop_name]


def property_step(state, ctx: YearContext):
    for p in state["properties"]:
        owners = parse_owner(p.get("owner"), ctx.people)
        if p["status"] == "planned":
            if _fy_of(p.get("purchase_date")) == ctx.fy:
                price = p["value"]  # value grew with growth_pct while planned (see end of loop)
                costs = _num(p.get("purchase_costs")) * ctx.index
                p["cost_base"] = price + costs
                p["status"] = "owned"
                p["acquired_fy"] = ctx.fy
                ctx.add(f"Buy {p['name']}", -(price + costs), "capital", "Property purchase")
                ctx.notes.append(f"Bought {p['name']} for ${price:,.0f} plus ${costs:,.0f} costs")
            else:
                p["value"] *= 1 + _num(p.get("growth_pct")) / 100
                continue
        if p["status"] != "owned":
            continue
        costs = sum(_num(p.get(k)) for k in ("council_rates", "insurance", "strata", "maintenance", "land_tax", "other_costs")) * ctx.index
        if p.get("is_home"):
            if costs:
                ctx.add(f"{p['name']} running costs", -costs, "property", "Home running costs")
        else:
            weeks = max(0.0, 52 - _num(p.get("vacancy_weeks")))
            rent = _num(p.get("rent_weekly")) * ctx.index * weeks
            mgmt = rent * _num(p.get("management_fee_pct")) / 100
            dep = _num(p.get("depreciation"))
            for person, share in owners.items():
                ctx.ti(person).rent += rent * share
                ctx.deduct(person, "Property expenses", (costs + mgmt + dep) * share)
            ctx.add(f"Rent: {p['name']}", rent, "income", "Rent")
            ctx.add(f"{p['name']} costs", -(costs + mgmt), "property", "Investment property costs")
        # sale at the end of the year containing the sale date
        if _fy_of(p.get("sale_date")) == ctx.fy:
            value = p["value"] * (1 + _num(p.get("growth_pct")) / 100)
            proceeds = value * (1 - _num(p.get("selling_costs_pct")) / 100)
            ctx.add(f"Sell {p['name']}", proceeds, "capital", "Property sale")
            for ln in _loans_for(state, p["name"]):
                if ln["balance"] > 0:
                    ctx.extra.setdefault("loan_payouts", []).append(ln["name"])
            if not p.get("is_home"):
                gain = proceeds - p["cost_base"]
                held_long = p.get("acquired_fy", -1) != ctx.fy
                for person, share in owners.items():
                    ti = ctx.ti(person)
                    if gain >= 0:
                        if held_long:
                            ti.capital_gains_discountable += gain * share
                        else:
                            ti.capital_gains_other += gain * share
                    else:
                        ti.capital_losses += -gain * share
            p["status"] = "sold"
            p["value"] = 0.0
            ctx.notes.append(f"Sold {p['name']} for ${value:,.0f}")
        else:
            p["value"] *= 1 + _num(p.get("growth_pct")) / 100


def _annuity(balance, monthly_rate, months) -> float:
    if months <= 0:
        return balance
    if monthly_rate == 0:
        return balance / months
    return balance * monthly_rate / (1 - (1 + monthly_rate) ** -months)


def loan_step(state, ctx: YearContext):
    props = {p["name"]: p for p in state["properties"]}
    payouts = set(ctx.extra.get("loan_payouts", []))
    for ln in state["loans"]:
        if ln["status"] == "planned":
            if _fy_of(ln.get("start_date")) == ctx.fy:
                ln["status"] = "active"
                ctx.add(f"Draw {ln['name']}", ln["balance"], "capital", "Loan drawdown")
            else:
                continue
        if ln["balance"] <= 0.005:
            ln["balance"] = 0.0
            continue
        prop = props.get(ln.get("property"))
        deductible = prop is not None and not prop.get("is_home")
        r = _num(ln.get("interest_rate_pct")) / 100 / 12
        extra_m = _num(ln.get("extra_repayment_annual")) * ctx.index / 12
        interest_total = principal_total = saved = 0.0
        payment = None
        for _ in range(12):
            if ln["balance"] <= 0.005:
                break
            net = max(0.0, ln["balance"] - ln["offset_balance"])
            interest = net * r
            saved += (ln["balance"] - net) * r
            if ln["io_months"] > 0:
                pay = interest
                ln["io_months"] -= 1
            else:
                if payment is None:
                    payment = _annuity(ln["balance"], r, max(1, ln["term_months"]))
                pay = payment
            principal = min(ln["balance"], max(0.0, pay - interest) + extra_m)
            ln["balance"] -= principal
            ln["term_months"] = max(0, ln["term_months"] - 1)
            interest_total += interest
            principal_total += principal
        ctx.add(f"Interest: {ln['name']}", -interest_total, "loan_interest", "Loan interest")
        ctx.add(f"Principal: {ln['name']}", -principal_total, "loan_principal", "Loan principal")
        ctx.extra.setdefault("offset_interest_saved", 0.0)
        ctx.extra["offset_interest_saved"] += saved
        if deductible:
            for person, share in parse_owner(prop.get("owner"), ctx.people).items():
                ctx.deduct(person, "Investment loan interest", interest_total * share)
        if ln["offset_balance"] >= ln["balance"] > 0 and ln["name"] not in payouts:
            # fully offset: no interest is being charged, so close the loan using the offset
            ln["offset_balance"] -= ln["balance"]
            ctx.notes.append(f"{ln['name']} paid off from its offset (${ln['balance']:,.0f})")
            ln["balance"] = 0.0
        if ln["balance"] <= 0.005 and ln["offset_balance"] > 0:
            _default_cash(state)["balance"] += ln["offset_balance"]
            ln["offset_balance"] = 0.0
        if ln["name"] in payouts and ln["balance"] > 0:
            ctx.add(f"Pay out {ln['name']}", -ln["balance"], "capital", "Loan payout")
            if ln["offset_balance"]:
                ctx.add(f"Offset released: {ln['name']}", ln["offset_balance"], "capital", "Offset withdrawal")
                ln["offset_balance"] = 0.0
            ln["balance"] = 0.0


# --- super ---------------------------------------------------------------------------------

def _min_drawdown(age: int) -> float:
    for limit, rate in MIN_DRAWDOWN:
        if age < limit:
            return rate
    return 0.14


def super_step(state, ctx: YearContext):
    contrib = state.get("concessional", {})
    pending = state["pending"]
    cap = ctx.cfg["concessional_cap"]
    ncc_cap = ctx.cfg["non_concessional_cap"]
    seen = set()
    for acc in state["super"]:
        person = acc.get("person") or ctx.people[0]
        prow = state["people_rows"].get(person, {})
        age = ctx.fy - int(_num(prow.get("birth_year"), ctx.fy - 40))
        retire_age = int(_num(prow.get("retirement_age"), 65))
        employer = contrib.get(person, 0.0) if person not in seen else 0.0
        ncc_extra = pending.get(person, {}).pop("ncc", 0.0) if person not in seen else 0.0
        seen.add(person)
        personal_cc = _num(acc.get("personal_concessional_annual")) * ctx.index
        ncc = _num(acc.get("non_concessional_annual")) * ctx.index + ncc_extra
        pension = age >= max(60, retire_age)
        if pension:
            personal_cc = ncc = 0.0
        if personal_cc:
            ctx.add(f"Personal super: {person}", -personal_cc, "super", "Super contributions", person)
            ctx.deduct(person, "Personal super contributions", personal_cc)
        if ncc:
            ctx.add(f"Non-concessional super: {person}", -ncc, "super", "Super contributions", person)
        concessional = employer + personal_cc
        ctx.ti(person).concessional_super += concessional
        if concessional > cap + 1:
            ctx.notes.append(f"{person}: concessional super ${concessional:,.0f} exceeds the ${cap:,.0f} cap")
        if ncc > ncc_cap + 1:
            ctx.notes.append(f"{person}: non-concessional super ${ncc:,.0f} exceeds the ${ncc_cap:,.0f} cap")
        net_in = concessional * (1 - ctx.cfg["super_contributions_tax"]) + ncc
        ret = _num(acc.get("return_pct"), 7) / 100
        fees = (_num(acc.get("admin_fees")) + _num(acc.get("insurance_premiums"))) * ctx.index
        bal = acc["balance"]
        drawdown = 0.0
        if pension and bal > 0:
            drawdown = bal * _min_drawdown(age)
            ctx.add(f"Super pension: {person}", drawdown, "income", "Super pension", person)
            ctx.ti(person).exempt_income += drawdown
        acc["balance"] = max(0.0, bal * (1 + ret) + net_in * (1 + ret / 2) - fees - drawdown * (1 + ret / 2))
        ctx.extra.setdefault("super_contrib", {})[person] = ctx.extra.get("super_contrib", {}).get(person, 0.0) + concessional + ncc


# --- tax --------------------------------------------------------------------------------------

def tax_step(state, ctx: YearContext):
    family = bool(state["settings"].get("household_is_family", True)) and len(ctx.people) > 1
    for person in ctx.people:
        ti = ctx.ti(person)
        ti.capital_losses += state["carried_losses"].get(person, 0.0)
        prow = state["people_rows"].get(person, {})
        ti.private_hospital_cover = prow.get("private_hospital_cover", True) is not False
        ti.family = family
        res = taxmod.calculate(ti, ctx.cfg)
        state["carried_losses"][person] = res.unused_capital_losses
        ctx.tax_results[person] = res
        ctx.add(f"Tax: {person}", -res.net_tax, "tax", "Income tax & Medicare", person)


# --- surplus allocation -------------------------------------------------------------------------

def _find(items, name):
    name = str(name or "").strip().lower()
    for it in items:
        if str(it.get("name", "")).strip().lower() == name:
            return it
    return None


def _default_cash(state):
    return next(c for c in state["cash"] if c.get("is_default")) if any(c.get("is_default") for c in state["cash"]) else state["cash"][0]


def _target_balance(state, rule):
    tt, tgt = rule.get("target_type"), rule.get("target")
    if tt == "Offset account":
        ln = _find(state["loans"], tgt)
        return ln["offset_balance"] if ln else 0.0
    if tt == "Cash account":
        c = _find(state["cash"], tgt) or _default_cash(state)
        return c["balance"]
    if tt == "Shares":
        h = _find(state["holdings"], tgt)
        return h["value"] if h else sum(x["value"] for x in state["holdings"])
    if tt == "Other investment":
        o = _find(state["other"], tgt)
        return o["value"] if o else 0.0
    if tt == "Extra loan repayment":
        ln = _find(state["loans"], tgt)
        return -(ln["balance"] if ln else 0.0)
    if tt == "Super (non-concessional)":
        accs = [a for a in state["super"] if a.get("person") == tgt]
        return sum(a["balance"] for a in accs)
    return 0.0


def _apply(state, ctx, rule, amount) -> float:
    tt, tgt = rule.get("target_type"), rule.get("target")
    if amount <= 0:
        return 0.0
    if tt == "Offset account":
        ln = _find(state["loans"], tgt) or next((x for x in state["loans"] if x["balance"] > 0), None)
        if not ln:
            return 0.0
        # money beyond the loan balance saves no interest, so leave it for the next rule
        amount = min(amount, max(0.0, ln["balance"] - ln["offset_balance"]))
        ln["offset_balance"] += amount
    elif tt == "Extra loan repayment":
        ln = _find(state["loans"], tgt)
        if not ln or ln["balance"] <= 0:
            return 0.0
        amount = min(amount, ln["balance"])
        ln["balance"] -= amount
    elif tt == "Cash account":
        (_find(state["cash"], tgt) or _default_cash(state))["balance"] += amount
    elif tt == "Shares":
        h = _find(state["holdings"], tgt)
        if not h:
            s = state["settings"]
            h = {"name": tgt or "New investments", "owner": "Joint", "value": 0.0, "cost_base": 0.0,
                 "dividend_yield_pct": s.get("default_share_yield_pct", 4.0),
                 "franking_pct": s.get("default_share_franking_pct", 70.0),
                 "growth_pct": s.get("default_share_growth_pct", 4.5)}
            state["holdings"].append(h)
        h["value"] += amount
        h["cost_base"] += amount
    elif tt == "Other investment":
        o = _find(state["other"], tgt)
        if not o:
            return 0.0
        o["value"] += amount
        o["cost_base"] += amount
    elif tt == "Super (non-concessional)":
        state["pending"].setdefault(tgt or ctx.people[0], {})
        # contributed at the start of next year so it is counted against that year's cap
        state["pending"][tgt or ctx.people[0]]["ncc"] = state["pending"][tgt or ctx.people[0]].get("ncc", 0.0) + amount
        return amount
    else:
        return 0.0
    return amount


def surplus_step(state, ctx: YearContext):
    surplus = sum(f.amount for f in ctx.flows if f.kind != "allocation")
    ctx.extra["surplus"] = surplus
    if surplus >= 0:
        remaining = surplus
        if state["shortfall"] > 0:
            pay = min(remaining, state["shortfall"])
            state["shortfall"] -= pay
            remaining -= pay
            ctx.add("Repay shortfall", -pay, "allocation", "Repay shortfall")
        rules = sorted([r for r in state["rules"] if r.get("active", True) is not False],
                       key=lambda r: _num(r.get("priority"), 99))
        for rule in rules:
            if remaining <= 0.005:
                break
            mode, val = rule.get("mode") or "% of remaining", _num(rule.get("value"))
            if mode == "Fixed $ per year":
                want = min(remaining, val * ctx.index)
            elif mode == "Top up to balance":
                want = min(remaining, max(0.0, val * ctx.index - _target_balance(state, rule)))
            else:
                want = remaining * max(0.0, min(100.0, val)) / 100
            got = _apply(state, ctx, rule, want)
            if got > 0:
                remaining -= got
                ctx.add(f"{rule.get('target_type')}: {rule.get('target') or ''}".strip(": "), -got, "allocation",
                        rule.get("name") or rule.get("target_type"))
        if remaining > 0.005:
            c = _default_cash(state)
            c["balance"] += remaining
            ctx.add(f"Cash: {c['name']}", -remaining, "allocation", "Left in cash")
    else:
        need = -surplus
        sources = sorted(state["cash"], key=lambda c: (not c.get("is_default"), -c["balance"]))
        for c in sources:
            take = min(need, max(0.0, c["balance"]))
            if take > 0:
                c["balance"] -= take
                need -= take
                ctx.add(f"From {c['name']}", take, "funding", "Drawn from cash")
        for ln in state["loans"]:
            take = min(need, max(0.0, ln["offset_balance"]))
            if take > 0:
                ln["offset_balance"] -= take
                need -= take
                ctx.add(f"From offset: {ln['name']}", take, "funding", "Drawn from offset")
        total_shares = sum(h["value"] for h in state["holdings"])
        if need > 0 and total_shares > 0:
            sell = min(need, total_shares)
            frac = sell / total_shares
            for h in state["holdings"]:
                proceeds = h["value"] * frac
                cost = h["cost_base"] * frac
                h["value"] -= proceeds
                h["cost_base"] -= cost
                gain = proceeds - cost
                owners = parse_owner(h.get("owner"), ctx.people)
                for p, share in owners.items():  # taxed next year (sale happens late in the year)
                    pend = state["pending"].setdefault(p, {})
                    key = "cg_disc" if gain >= 0 else "cg_loss"
                    pend[key] = pend.get(key, 0.0) + abs(gain) * share
            need -= sell
            ctx.add("Sell shares to cover shortfall", sell, "funding", "Shares sold")
            ctx.notes.append(f"Sold ${sell:,.0f} of shares to cover a shortfall")
        if need > 0.5:
            state["shortfall"] += need
            ctx.add("Unfunded shortfall", need, "funding", "Shortfall (debt)")
            ctx.notes.append(f"Shortfall of ${need:,.0f} with no cash or investments left to draw on")


def pending_tax_step(state, ctx: YearContext):
    """Bring in tax items staged in an earlier year (e.g. forced share sales)."""
    for p, pend in state["pending"].items():
        if p not in ctx.people:
            continue
        ti = ctx.ti(p)
        ti.capital_gains_discountable += pend.pop("cg_disc", 0.0)
        ti.capital_losses += pend.pop("cg_loss", 0.0)


# --- snapshot -------------------------------------------------------------------------------------

def snapshot_step(state, ctx: YearContext):
    row = {}
    cash = sum(c["balance"] for c in state["cash"])
    offsets = sum(ln["offset_balance"] for ln in state["loans"] if ln["status"] == "active")
    shares = sum(h["value"] for h in state["holdings"])
    other = sum(o["value"] for o in state["other"])
    props = {p["name"]: p["value"] for p in state["properties"] if p["status"] == "owned"}
    loans = {ln["name"]: ln["balance"] for ln in state["loans"] if ln["status"] == "active"}
    supers = {}
    for a in state["super"]:
        supers[a.get("person") or "?"] = supers.get(a.get("person") or "?", 0.0) + a["balance"]
    row.update({
        "Cash": cash, "Offset accounts": offsets, "Shares": shares, "Other investments": other,
        "Property": sum(props.values()), "Super": sum(supers.values()),
        "Loans": sum(loans.values()), "Shortfall debt": state["shortfall"],
    })
    for n, v in props.items():
        row[f"Property: {n}"] = v
    for n, v in loans.items():
        row[f"Loan: {n}"] = v
    for n, v in supers.items():
        row[f"Super: {n}"] = v
    row["Total assets"] = cash + offsets + shares + other + row["Property"] + row["Super"]
    row["Total liabilities"] = row["Loans"] + state["shortfall"]
    row["Net worth"] = row["Total assets"] - row["Total liabilities"]
    row["Net worth excl. super"] = row["Net worth"] - row["Super"]
    row["Net worth excl. home"] = row["Net worth"] - sum(v for p in state["properties"] if p["status"] == "owned" and p.get("is_home") for v in [p["value"]]) \
        + sum(ln["balance"] for ln in state["loans"] if ln["status"] == "active" and any(p["name"] == ln.get("property") and p.get("is_home") for p in state["properties"]))
    by_kind = {}
    for f in ctx.flows:
        by_kind[f.kind] = by_kind.get(f.kind, 0.0) + f.amount
    row["Income"] = by_kind.get("income", 0.0)
    row["Living expenses"] = -by_kind.get("expense", 0.0)
    row["Property costs"] = -by_kind.get("property", 0.0)
    row["Loan interest"] = -by_kind.get("loan_interest", 0.0)
    row["Loan principal"] = -by_kind.get("loan_principal", 0.0)
    row["Tax"] = -by_kind.get("tax", 0.0)
    row["Super contributions (personal)"] = -by_kind.get("super", 0.0)
    row["Surplus"] = ctx.extra.get("surplus", 0.0)
    row["Reinvested income"] = -by_kind.get("reinvest", 0.0)
    row["Employer super (SG)"] = sum(ctx.extra.get("sg", {}).values())
    row["Salary sacrifice"] = sum(ctx.extra.get("salary_sacrifice", {}).values())
    row["Franking credits"] = ctx.extra.get("franking_credits", 0.0)
    row["Offset interest saved"] = ctx.extra.get("offset_interest_saved", 0.0)
    row["Tax-free income"] = ctx.extra.get("tax_free_income", 0.0)
    for p, r in ctx.tax_results.items():
        row[f"Taxable income: {p}"] = r.taxable_income
        row[f"Tax: {p}"] = r.net_tax
    ctx.extra["snapshot"] = row


STEPS = [
    apply_milestones,
    pending_tax_step,
    income_step,
    expense_step,
    cash_step,
    shares_step,
    other_investments_step,
    property_step,
    loan_step,
    super_step,
    tax_step,
    surplus_step,
    snapshot_step,
]
