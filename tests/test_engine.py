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
