"""Plans: named sets of milestones, cash flow rules and assumptions over the same household data."""
from __future__ import annotations

import pandas as pd

from . import db

DEFAULT_PLAN = "Base plan"
PLAN_TABLES = ("milestones", "allocation_rules")


def names() -> list[str]:
    ensure()
    return db.load("plans")["name"].dropna().astype(str).tolist()


def ensure() -> None:
    """Make sure at least one plan exists and every plan-scoped row belongs to a plan."""
    plans = db.load("plans")
    if plans.empty:
        db.save("plans", pd.DataFrame([{"name": DEFAULT_PLAN, "description": "Current settings"}]))
        plans = db.load("plans")
    first = str(plans["name"].iloc[0])
    with db.connect() as con:
        for t in PLAN_TABLES:
            con.execute(f'UPDATE "{t}" SET plan = ? WHERE plan IS NULL OR plan = ""', (first,))


def active() -> str:
    ns = names()
    cur = db.get_setting("active_plan")
    return cur if cur in ns else ns[0]


def set_active(name: str) -> None:
    db.set_setting("active_plan", name)


def get(name: str) -> dict:
    df = db.load("plans")
    row = df[df["name"] == name]
    return {} if row.empty else {k: (None if pd.isna(v) else v) for k, v in row.iloc[0].to_dict().items()}


def duplicate(source: str, new_name: str) -> None:
    plans = db.load("plans")
    src = plans[plans["name"] == source].copy()
    src["name"] = new_name
    src["description"] = f"Copy of {source}"
    db.save("plans", pd.concat([plans, src], ignore_index=True))
    for t in PLAN_TABLES:
        df = db.load(t)
        add = df[df["plan"] == source].copy()
        add["plan"] = new_name
        db.save(t, pd.concat([df, add], ignore_index=True))


def rename(old: str, new: str) -> None:
    with db.connect() as con:
        con.execute('UPDATE plans SET name = ? WHERE name = ?', (new, old))
        for t in PLAN_TABLES:
            con.execute(f'UPDATE "{t}" SET plan = ? WHERE plan = ?', (new, old))
    if db.get_setting("active_plan") == old:
        set_active(new)


def delete(name: str) -> None:
    with db.connect() as con:
        con.execute('DELETE FROM plans WHERE name = ?', (name,))
        for t in PLAN_TABLES:
            con.execute(f'DELETE FROM "{t}" WHERE plan = ?', (name,))
    ensure()
