"""Demo household so every screen has something to show. Replace it with your own data."""
from __future__ import annotations

import random
from datetime import date, timedelta

import pandas as pd

from . import categorise, db, plans, tax as taxmod
from .importers import bank_csv


def default_categories() -> pd.DataFrame:
    return pd.DataFrame(categorise.DEFAULT_CATEGORIES, columns=["name", "group", "essential", "exclude_from_spending"])


def ensure_categories() -> None:
    if db.load("categories").empty:
        db.save("categories", default_categories())


def load_demo() -> None:
    fy = taxmod.current_fy()
    d = lambda y, m=7, day=1: date(y, m, day)  # noqa: E731
    db.save("people", pd.DataFrame([
        {"name": "Alex", "birth_year": 1984, "retirement_age": 62, "private_hospital_cover": True, "carried_capital_losses": 0},
        {"name": "Sam", "birth_year": 1986, "retirement_age": 65, "private_hospital_cover": True, "carried_capital_losses": 0},
    ]))
    db.save("income_streams", pd.DataFrame([
        {"name": "Alex - hospital salary", "person": "Alex", "type": "Salary/wages", "gross_annual": 145000,
         "tax_free_amount": 9010, "tax_free_pct": 0, "reportable_fringe_benefits": True,
         "salary_sacrifice_annual": 5000, "super_guarantee": True, "business_expenses_annual": 1200,
         "growth_above_inflation_pct": 0.5, "start_date": None, "end_date": None},
        {"name": "Sam - consulting", "person": "Sam", "type": "Self-employed", "gross_annual": 95000,
         "tax_free_amount": 0, "tax_free_pct": 0, "reportable_fringe_benefits": False, "salary_sacrifice_annual": 0,
         "super_guarantee": False, "business_expenses_annual": 14000, "growth_above_inflation_pct": 0,
         "start_date": None, "end_date": None},
    ]))
    ensure_categories()
    db.save("budget", pd.DataFrame([
        {"name": "Groceries", "category": "Groceries", "annual_amount": 15600, "essential": True, "indexed": True},
        {"name": "Utilities", "category": "Utilities", "annual_amount": 4200, "essential": True, "indexed": True},
        {"name": "Phone & internet", "category": "Phone & internet", "annual_amount": 1900, "essential": True, "indexed": True},
        {"name": "Transport", "category": "Fuel", "annual_amount": 5200, "essential": True, "indexed": True},
        {"name": "Car costs", "category": "Car costs", "annual_amount": 3500, "essential": True, "indexed": True},
        {"name": "Health insurance", "category": "Insurance", "annual_amount": 4800, "essential": True, "indexed": True},
        {"name": "Medical", "category": "Health & medical", "annual_amount": 2500, "essential": True, "indexed": True},
        {"name": "Childcare", "category": "Education & childcare", "annual_amount": 14000, "essential": True, "indexed": True,
         "end_date": d(fy + 3, 1, 31)},
        {"name": "School fees", "category": "Education & childcare", "annual_amount": 6000, "essential": True, "indexed": True,
         "start_date": d(fy + 3, 2, 1)},
        {"name": "Dining out", "category": "Dining & takeaway", "annual_amount": 6500, "essential": False, "indexed": True},
        {"name": "Holidays", "category": "Travel & holidays", "annual_amount": 9000, "essential": False, "indexed": True},
        {"name": "Shopping & clothing", "category": "Shopping", "annual_amount": 6000, "essential": False, "indexed": True},
        {"name": "Subscriptions", "category": "Subscriptions", "annual_amount": 1100, "essential": False, "indexed": True},
        {"name": "Gifts", "category": "Gifts & donations", "annual_amount": 2000, "essential": False, "indexed": True},
    ]))
    db.save("cash_accounts", pd.DataFrame([
        {"name": "Everyday", "owner": "Joint", "balance": 6000, "interest_rate_pct": 0.0, "is_default": False},
        {"name": "High-interest savings", "owner": "Joint", "balance": 22000, "interest_rate_pct": 4.75, "is_default": True},
    ]))
    db.save("holdings", pd.DataFrame([
        {"name": "VAS", "description": "Vanguard Australian Shares ETF", "owner": "Joint", "units": 400, "price": 104.5,
         "cost_base": 36000, "dividend_yield_pct": 3.6, "franking_pct": 75, "growth_pct": 4.5, "acquired_date": d(2019, 3, 1)},
        {"name": "VGS", "description": "Vanguard International Shares ETF", "owner": "Joint", "units": 180, "price": 148.0,
         "cost_base": 19000, "dividend_yield_pct": 1.8, "franking_pct": 0, "growth_pct": 6.0, "acquired_date": d(2020, 8, 1)},
        {"name": "CBA", "description": "Commonwealth Bank", "owner": "Alex", "units": 60, "price": 165.0,
         "cost_base": 5400, "dividend_yield_pct": 2.9, "franking_pct": 100, "growth_pct": 4.0, "acquired_date": d(2016, 5, 1)},
    ]))
    db.save("other_investments", pd.DataFrame([
        {"name": "Term deposit", "owner": "Sam", "value": 20000, "cost_base": 20000, "growth_pct": 0, "income_yield_pct": 4.4, "income_taxable": True},
    ]))
    db.save("properties", pd.DataFrame([
        {"name": "Home", "owner": "Joint", "is_home": True, "value": 1150000, "cost_base": 780000, "growth_pct": 5.0,
         "council_rates": 2600, "insurance": 2100, "maintenance": 3000, "purchase_date": d(2018, 9, 1)},
        {"name": "Investment unit", "owner": "Joint", "is_home": False, "value": 640000, "cost_base": 560000, "growth_pct": 4.0,
         "rent_weekly": 650, "vacancy_weeks": 2, "management_fee_pct": 7, "council_rates": 2100, "insurance": 1600,
         "strata": 4200, "maintenance": 1500, "land_tax": 0, "depreciation": 4500, "purchase_date": d(2021, 4, 1),
         "selling_costs_pct": 2.5, "sale_date": d(fy + 15, 3, 1)},
    ]))
    db.save("loans", pd.DataFrame([
        {"name": "Home loan", "property": "Home", "balance": 520000, "interest_rate_pct": 5.89,
         "repayment_type": "Principal & interest", "term_years": 23, "interest_only_years": 0,
         "offset_balance": 45000, "extra_repayment_annual": 0},
        {"name": "Investment loan", "property": "Investment unit", "balance": 470000, "interest_rate_pct": 6.19,
         "repayment_type": "Interest only", "term_years": 26, "interest_only_years": 3,
         "offset_balance": 0, "extra_repayment_annual": 0},
    ]))
    db.save("super_accounts", pd.DataFrame([
        {"name": "HESTA", "person": "Alex", "balance": 215000, "return_pct": 7.0, "admin_fees": 80, "insurance_premiums": 450},
        {"name": "AustralianSuper", "person": "Sam", "balance": 138000, "return_pct": 7.0, "admin_fees": 80, "insurance_premiums": 300,
         "personal_concessional_annual": 8000},
    ]))
    db.save("plans", pd.DataFrame([{"name": plans.DEFAULT_PLAN, "description": "Offset first, then invest in VAS"}]))
    db.save("milestones", pd.DataFrame([
        {"date": d(fy + 2, 7, 1), "name": "Alex promotion", "action": "Change income by %", "target": "Alex - hospital salary", "amount": 10},
        {"date": d(fy + 3, 9, 1), "name": "Replace car", "action": "One-off expense", "target": "New car", "amount": 45000},
        {"date": d(fy + 5, 1, 1), "name": "Kitchen renovation", "action": "One-off expense", "target": "Renovation", "amount": 60000},
        {"date": d(2046, 7, 1), "name": "Alex retires", "action": "End income stream", "target": "Alex - hospital salary"},
        {"date": d(2051, 7, 1), "name": "Sam retires", "action": "End income stream", "target": "Sam - consulting"},
        {"date": d(2046, 7, 1), "name": "Retirement spending", "action": "Change expense by %", "target": "All", "amount": -15},
    ]))
    db.save("allocation_rules", pd.DataFrame([
        {"priority": 1, "name": "Emergency fund", "target_type": "Cash account", "target": "High-interest savings",
         "mode": "Top up to balance", "value": 30000, "active": True},
        {"priority": 2, "name": "Offset the home loan", "target_type": "Offset account", "target": "Home loan",
         "mode": "% of remaining", "value": 60, "active": True},
        {"priority": 3, "name": "Invest the rest", "target_type": "Shares", "target": "VAS",
         "mode": "% of remaining", "value": 100, "active": True},
    ]))
    plans.ensure()
    plans.duplicate(plans.DEFAULT_PLAN, "Retire early, all to offset")
    db.save("plans", db.load("plans").assign(description=lambda d: d["description"].where(
        d["name"] == plans.DEFAULT_PLAN, "Alex retires 3 years earlier; all surplus to the home loan offset")))
    rules = db.load("allocation_rules")
    alt = rules["plan"] == "Retire early, all to offset"
    rules.loc[alt & (rules["name"] == "Offset the home loan"), "value"] = 100
    db.save("allocation_rules", rules)
    ms = db.load("milestones")
    early = (ms["plan"] == "Retire early, all to offset") & ms["name"].isin(["Alex retires", "Retirement spending"])
    ms.loc[early, "date"] = date(2043, 7, 1)
    db.save("milestones", ms)
    plans.set_active(plans.DEFAULT_PLAN)
    if db.load("category_rules").empty:
        db.save("category_rules", pd.DataFrame([
            {"pattern": "metro hospital", "category": "Salary", "priority": 200, "direction": "Credits"},
        ]))
    # a few months of bank transactions
    with db.connect() as con:
        con.execute("DELETE FROM transactions")
    tx = demo_transactions()
    tx = categorise.categorise(tx, db.load("category_rules"))
    db.append("transactions", tx)


def demo_transactions(months: int = 6, seed: int = 7) -> pd.DataFrame:
    rnd = random.Random(seed)
    end = date.today().replace(day=1) - timedelta(days=1)
    start = (end - timedelta(days=30 * months)).replace(day=1)
    merchants = [
        ("WOOLWORTHS 1234 BRISBANE", -140, 2), ("COLES 0567 CARINDALE", -95, 1.5), ("ALDI STORES PADDINGTON", -60, 1),
        ("BP CONNECT ASHGROVE", -78, 1), ("AMPOL FOODARY", -70, 0.6), ("TRANSLINK GO CARD", -30, 0.5),
        ("UBER *EATS", -42, 0.8), ("GUZMAN Y GOMEZ", -28, 0.5), ("CAFE BRUNO", -14, 2),
        ("NETFLIX.COM", -22.99, 0.25), ("SPOTIFY P2", -15.99, 0.25), ("ORIGIN ENERGY", -320, 0.25),
        ("TELSTRA BILL", -89, 0.25), ("BUNNINGS 456", -65, 0.4), ("KMART 1123", -55, 0.5),
        ("PRICELINE PHARMACY", -35, 0.4), ("MEDIBANK PRIVATE", -400, 0.25), ("GOODSTART EARLY LEARNING", -280, 1),
        ("PETBARN", -70, 0.2), ("QANTAS AIRWAYS", -650, 0.05), ("JB HI-FI", -180, 0.1), ("MYSTERY MERCHANT 22", -40, 0.2),
    ]
    rows = []
    dday = start
    while dday <= end:
        for name, amt, per_week in merchants:
            if rnd.random() < per_week / 7:
                rows.append({"date": dday, "description": name, "amount": round(amt * rnd.uniform(0.6, 1.4), 2)})
        if dday.weekday() == 3 and dday.isocalendar()[1] % 2 == 0:
            rows.append({"date": dday, "description": "METRO HOSPITAL SALARY", "amount": 3850.00})
        if dday.day == 15:
            rows.append({"date": dday, "description": "SAM CONSULTING INVOICE PAYMENT", "amount": 6800.00})
            rows.append({"date": dday, "description": "TRANSFER TO HOME LOAN", "amount": -3100.00})
        if dday.day == 28:
            rows.append({"date": dday, "description": "INTEREST CREDIT", "amount": 82.15})
        dday += timedelta(days=1)
    df = pd.DataFrame(rows)
    df["account"] = "Everyday"
    df["source_file"] = "demo"
    df["hash"] = bank_csv.make_hashes(df)
    return df


def write_sample_files(folder) -> None:
    """CSV files in real bank/CommSec layouts, for trying the importers."""
    from pathlib import Path
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    tx = demo_transactions(3, seed=11)
    # CommBank: no header, Date, Amount, Description, Balance
    bal = 5000.0
    lines = []
    for r in tx.to_dict("records"):
        bal += r["amount"]
        lines.append(f'{r["date"]:%d/%m/%Y},"{r["amount"]:+.2f}","{r["description"]}","{bal:+.2f}"')
    (folder / "commbank_example.csv").write_text("\n".join(lines) + "\n")
    # Westpac style
    w = ["Bank Account,Date,Narrative,Debit Amount,Credit Amount,Balance,Categories,Serial"]
    for r in tx.to_dict("records"):
        deb = f"{-r['amount']:.2f}" if r["amount"] < 0 else ""
        cre = f"{r['amount']:.2f}" if r["amount"] > 0 else ""
        w.append(f'032000123456,{r["date"]:%d/%m/%Y},"{r["description"]}",{deb},{cre},,OTHER,')
    (folder / "westpac_example.csv").write_text("\n".join(w) + "\n")
    (folder / "commsec_holdings_example.csv").write_text(
        "Code,Avail Units,Purchase $,Last $,Mkt Value $,Profit/Loss $,Profit/Loss %,Change $,Change %\n"
        "VAS,400,90.00,104.50,41800.00,5800.00,16.11,0.35,0.34\n"
        "VGS,180,105.56,148.00,26640.00,7640.00,40.21,-0.42,-0.28\n"
        "CBA,60,90.00,165.00,9900.00,4500.00,83.33,1.10,0.67\n"
        "NDQ,120,38.20,52.10,6252.00,1668.00,36.39,0.15,0.29\n"
    )
    (folder / "commsec_transactions_example.csv").write_text(
        "Date,Reference,Details,Debit($),Credit($),Balance($)\n"
        "01/03/2019,C123,B 400 VAS @ 90.000000,36019.95,,-36019.95\n"
        "01/08/2020,C124,B 200 VGS @ 95.000000,19019.95,,-55039.90\n"
        "15/02/2023,C125,S 20 VGS @ 110.000000,,2180.05,-52859.85\n"
        "10/05/2016,C126,B 60 CBA @ 90.000000,5419.95,,-58279.80\n"
    )
