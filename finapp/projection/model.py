"""Build a projection ``Scenario`` from the database for one plan."""
from __future__ import annotations

from .. import db, plans
from .engine import Scenario


def load_scenario(plan: str | None = None) -> Scenario:
    plan = plan or plans.active()
    settings = db.all_settings()
    infl = plans.get(plan).get("inflation_pct")
    if infl is not None:
        settings["inflation_pct"] = float(infl)
    return Scenario(
        people=db.records("people"),
        income_streams=db.records("income_streams"),
        budget=db.records("budget"),
        cash_accounts=db.records("cash_accounts"),
        holdings=db.records("holdings"),
        other_investments=db.records("other_investments"),
        properties=db.records("properties"),
        loans=db.records("loans"),
        super_accounts=db.records("super_accounts"),
        milestones=[m for m in db.records("milestones") if m.get("plan") == plan],
        allocation_rules=[r for r in db.records("allocation_rules") if r.get("plan") == plan],
        settings=settings,
    )
