"""Australian resident individual income tax.

The calculation is deliberately transparent: ``calculate`` returns every step so
the Tax page can chart it. Rates live in ``config/tax_au.json``.

Simplifications (documented in the README):
* Medicare levy low-income reduction uses the single threshold per person.
* No HELP/HECS repayments, SAPTO, or PAYG instalment timing.
* Capital losses offset non-discountable gains first, then discountable ones.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parent / "config" / "tax_au.json"
RFB_GROSS_UP = 1.8868  # Type 2 gross-up factor for reportable fringe benefits


def load_config() -> dict:
    return json.loads(CONFIG_PATH.read_text())


_CONFIG = load_config()


def fy_label(start_year: int) -> str:
    return f"{start_year}-{str(start_year + 1)[-2:]}"


def fy_start_year(d: date) -> int:
    return d.year if d.month >= 7 else d.year - 1


def current_fy(today: date | None = None) -> int:
    return fy_start_year(today or date.today())


def year_config(fy: int, assumed_inflation: float = 0.03, index_brackets: bool = False) -> dict:
    """Tax settings for financial year starting ``fy``. Later years reuse the last known year."""
    years = _CONFIG["years"]
    known = sorted(int(k[:4]) for k in years)
    use = min(max(fy, known[0]), known[-1])
    cfg = copy.deepcopy(years[fy_label(use)])
    cfg["label"] = fy_label(fy)
    cfg["rates_from"] = fy_label(use)
    if fy > known[-1]:
        # Super caps, Medicare thresholds and MLS tiers are indexed each year in reality;
        # approximate with the assumed inflation since the last known year.
        f = (1 + assumed_inflation) ** (fy - known[-1])
        step = 2500
        cfg["concessional_cap"] = step * int(cfg["concessional_cap"] * f // step)
        cfg["non_concessional_cap"] = 4 * cfg["concessional_cap"]
        for k in ("medicare_low_income_single", "medicare_low_income_family"):
            cfg[k] = cfg[k] * f
        for k in ("mls_single", "mls_family"):
            cfg[k] = [[t * f, r] for t, r in cfg[k]]
        if index_brackets:
            cfg["brackets"] = [[t * f, r] for t, r in cfg["brackets"]]
    return cfg


def bracket_tax(income: float, brackets: list) -> float:
    tax = 0.0
    for i, (threshold, rate) in enumerate(brackets):
        upper = brackets[i + 1][0] if i + 1 < len(brackets) else float("inf")
        if income > threshold:
            tax += (min(income, upper) - threshold) * rate
    return tax


def bracket_fill(income: float, brackets: list) -> list[dict]:
    """How much of ``income`` falls in each bracket and the tax on it (for charts)."""
    out = []
    for i, (threshold, rate) in enumerate(brackets):
        upper = brackets[i + 1][0] if i + 1 < len(brackets) else None
        portion = max(0.0, min(income, upper if upper is not None else income) - threshold)
        out.append({
            "bracket": f"${threshold:,.0f}–{'$' + format(upper, ',.0f') if upper else '+'}",
            "lower": threshold, "upper": upper, "rate": rate,
            "income_in_bracket": portion, "tax": portion * rate,
        })
    return out


def marginal_rate(income: float, brackets: list) -> float:
    rate = 0.0
    for threshold, r in brackets:
        if income > threshold:
            rate = r
    return rate


def lito(taxable: float, cfg: dict) -> float:
    p = cfg["lito"]
    amt = p["max"]
    if taxable > p["t1"]:
        amt -= (min(taxable, p["t2"]) - p["t1"]) * p["r1"]
    if taxable > p["t2"]:
        amt -= (taxable - p["t2"]) * p["r2"]
    return max(0.0, amt)


def medicare_levy(taxable: float, cfg: dict) -> float:
    full = taxable * cfg["medicare_levy"]
    thr = cfg["medicare_low_income_single"]
    if taxable <= thr:
        return 0.0
    return min(full, (taxable - thr) * 0.10)


def mls_rate(income_for_mls: float, cfg: dict, family: bool) -> float:
    tiers = cfg["mls_family" if family else "mls_single"]
    rate = 0.0
    for threshold, r in tiers:
        if income_for_mls > threshold:
            rate = r
    return rate


@dataclass
class TaxInputs:
    """One person's year. Amounts are annual dollars."""
    salary: float = 0.0
    business_income: float = 0.0  # net of business expenses handled via deductions
    other_taxable: float = 0.0
    interest: float = 0.0
    dividends: float = 0.0  # cash dividends
    franking_credits: float = 0.0
    rent: float = 0.0
    other_investment_income: float = 0.0
    capital_gains_discountable: float = 0.0  # gross gains on assets held > 12 months
    capital_gains_other: float = 0.0
    capital_losses: float = 0.0  # this year + carried forward
    deductions: dict = field(default_factory=dict)  # label -> amount (work, business, property, interest, super...)
    exempt_income: float = 0.0
    reportable_fringe_benefits: float = 0.0  # the (un-grossed) packaged amount
    concessional_super: float = 0.0  # SG + salary sacrifice + personal deductible (for Div 293)
    private_hospital_cover: bool = True
    family: bool = True


@dataclass
class TaxResult:
    fy: str
    assessable: dict
    deductions: dict
    net_capital_gain: float
    unused_capital_losses: float
    taxable_income: float
    exempt_income: float
    gross_tax: float
    lito: float
    medicare_levy: float
    medicare_levy_surcharge: float
    franking_offset: float
    div293: float
    net_tax: float  # what the person pays (negative = refund of excess franking)
    marginal_rate: float
    average_rate: float
    brackets: list

    @property
    def total_assessable(self) -> float:
        return sum(self.assessable.values())


def net_capital_gain(disc: float, other: float, losses: float, discount: float) -> tuple[float, float]:
    remaining = losses
    use = min(remaining, other)
    other -= use
    remaining -= use
    use = min(remaining, disc)
    disc -= use
    remaining -= use
    return other + disc * (1 - discount), remaining


def calculate(inp: TaxInputs, cfg: dict) -> TaxResult:
    ncg, unused = net_capital_gain(inp.capital_gains_discountable, inp.capital_gains_other,
                                   inp.capital_losses, cfg["cgt_discount"])
    assessable = {
        "Salary & wages": inp.salary,
        "Business income": inp.business_income,
        "Other taxable income": inp.other_taxable,
        "Interest": inp.interest,
        "Dividends": inp.dividends,
        "Franking credits (gross-up)": inp.franking_credits,
        "Rent": inp.rent,
        "Other investment income": inp.other_investment_income,
        "Net capital gain": ncg,
    }
    assessable = {k: v for k, v in assessable.items() if abs(v) > 0.005}
    deductions = {k: v for k, v in inp.deductions.items() if abs(v) > 0.005}
    taxable = max(0.0, sum(assessable.values()) - sum(deductions.values()))
    taxable = float(int(taxable))  # ATO rounds taxable income down to whole dollars

    gross = bracket_tax(taxable, cfg["brackets"])
    lo = min(lito(taxable, cfg), gross)
    ml = medicare_levy(taxable, cfg)

    rfb_grossed = inp.reportable_fringe_benefits * RFB_GROSS_UP
    # Net investment losses (e.g. negative gearing) are added back for MLS/Div 293 income tests
    property_loss = max(0.0, deductions.get("Property expenses", 0) + deductions.get("Investment loan interest", 0) - inp.rent)
    mls_income = taxable + rfb_grossed + property_loss
    mls = 0.0 if inp.private_hospital_cover else taxable * mls_rate(mls_income, cfg, inp.family)

    div293_income = taxable + rfb_grossed + property_loss + inp.concessional_super
    thr = cfg["div293_threshold"]
    div293 = 0.0
    if div293_income > thr:
        div293 = 0.15 * min(inp.concessional_super, div293_income - thr)

    franking = inp.franking_credits
    net = gross - lo + ml + mls - franking + div293

    return TaxResult(
        fy=cfg.get("label", ""), assessable=assessable, deductions=deductions,
        net_capital_gain=ncg, unused_capital_losses=unused, taxable_income=taxable,
        exempt_income=inp.exempt_income, gross_tax=gross, lito=lo, medicare_levy=ml,
        medicare_levy_surcharge=mls, franking_offset=franking, div293=div293, net_tax=net,
        marginal_rate=marginal_rate(taxable, cfg["brackets"]) + (cfg["medicare_levy"] if taxable > thr_ml(cfg) else 0),
        average_rate=(net / (taxable + inp.exempt_income)) if (taxable + inp.exempt_income) > 0 else 0.0,
        brackets=bracket_fill(taxable, cfg["brackets"]),
    )


def thr_ml(cfg: dict) -> float:
    return cfg["medicare_low_income_single"] * 1.25


def simple_tax(taxable: float, cfg: dict) -> float:
    """Income tax + Medicare levy - LITO, for rate curves."""
    gross = bracket_tax(taxable, cfg["brackets"])
    return gross - min(lito(taxable, cfg), gross) + medicare_levy(taxable, cfg)
