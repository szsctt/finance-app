"""Build a projection ``Scenario`` from the database."""
from __future__ import annotations

from .. import db
from .engine import Scenario


def load_scenario() -> Scenario:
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
        milestones=db.records("milestones"),
        allocation_rules=db.records("allocation_rules"),
        settings=db.all_settings(),
    )
