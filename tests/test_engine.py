from datetime import date

from finapp.projection import engine, model


def test_projection_runs_and_balances(demo_db):
    p = engine.run(model.load_scenario(), 30)
    y = p.years
    assert len(y) == 30
    assert y.notna().all().all()
    assert y["Net worth"].iloc[-1] > y["Net worth"].iloc[0]
    # cash flows balance: every dollar of surplus is allocated or funded
    for fy, f in p.flows.groupby("fy"):
        assert abs(f["amount"].sum()) < 1.0, fy
    # investment loan interest is deductible, home loan isn't
    first = p.tax[p.tax.fy == y.fy.iloc[0]]
    assert (first["deduct: Investment loan interest"] > 0).all()


def test_milestone_ends_income(demo_db):
    sc = model.load_scenario()
    fy0 = engine.taxmod.current_fy()
    sc.milestones = [{"date": date(fy0 + 1, 7, 1), "name": "x", "action": "End income stream",
                      "target": "Sam - consulting", "amount": None}]
    p = engine.run(sc, 4)
    inc = p.flows[(p.flows.label == "Sam - consulting")].groupby("fy")["amount"].sum()
    assert fy0 in inc.index and (fy0 + 1) not in inc.index


def test_owner_split():
    assert engine.parse_owner("Joint", ["A", "B"]) == {"A": 0.5, "B": 0.5}
    assert engine.parse_owner("A:75,B:25", ["A", "B"]) == {"A": 0.75, "B": 0.25}
    assert engine.parse_owner("b", ["A", "B"]) == {"B": 1.0}


def test_plans_are_independent(demo_db):
    from finapp import plans
    names = plans.names()
    assert len(names) == 2
    a, b = (engine.run(model.load_scenario(p), 25) for p in names)
    assert a.years["Net worth"].iloc[-1] != b.years["Net worth"].iloc[-1]
    plans.rename(names[1], "Alt")
    assert "Alt" in plans.names() and len(model.load_scenario("Alt").milestones) == 6
    plans.delete("Alt")
    assert plans.names() == [names[0]]


def test_offset_capped_at_loan_balance(demo_db):
    p = engine.run(model.load_scenario(), 30)
    y = p.years
    assert (y["Offset accounts"] <= y["Loans"] + 1).all()
    assert any("paid off from its offset" in n for n in p.notes)


def test_scoped_partial_save(demo_db):
    import pandas as pd
    from finapp.ui.widgets import save_edited
    full = demo_db.load("allocation_rules", include_id=True)
    view = full[full.plan == "Base plan"][["id", "name", "value"]].copy()
    view.loc[view.index[0], "value"] = 12345
    view = pd.concat([view, pd.DataFrame([{"id": None, "name": "New rule", "value": 5}])])
    save_edited("allocation_rules", full, view, {"plan": "Base plan"})
    after = demo_db.load("allocation_rules")
    assert len(after) == len(full) + 1
    assert (after[after.plan == "Base plan"]["value"] == 12345).any()
    assert after.loc[after.name == "New rule", "plan"].iloc[0] == "Base plan"
    assert (after.plan != "Base plan").sum() == (full.plan != "Base plan").sum()


def test_reinvested_income_is_taxed_but_not_spendable(demo_db):
    sc = model.load_scenario()
    for h in sc.holdings:
        h["reinvest"] = True
    a = engine.run(model.load_scenario(), 2)
    b = engine.run(sc, 2)
    fy = a.years.fy.iloc[0]
    tax = lambda p: p.tax[p.tax.fy == fy]["net_tax"].sum()  # noqa: E731
    assert abs(tax(a) - tax(b)) < 1  # same tax either way
    divs = a.flows[(a.flows.fy == fy) & (a.flows.category == "Dividends")]["amount"].sum()
    assert abs((a.years["Surplus"].iloc[0] - b.years["Surplus"].iloc[0]) - divs) < 1
    assert b.years["Reinvested income"].iloc[0] > divs - 1


def test_clear_all(demo_db):
    demo_db.clear_all()
    assert demo_db.is_empty()
    assert demo_db.load("transactions").empty and demo_db.load("plans").empty
