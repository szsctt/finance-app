from finapp import categorise, sample_data
from finapp.importers import bank_csv, commsec


def test_bank_formats(tmp_path):
    sample_data.write_sample_files(tmp_path)
    cba, m = bank_csv.parse((tmp_path / "commbank_example.csv").read_bytes(), "CBA")
    assert not m.has_header and len(cba) > 50
    wbc, m2 = bank_csv.parse((tmp_path / "westpac_example.csv").read_bytes(), "WBC")
    assert m2.debit and m2.credit
    assert abs(cba["amount"].sum() - wbc["amount"].sum()) < 0.01
    assert cba["hash"].is_unique


def test_nab_and_anz_layouts():
    nab = ("Date,Amount,Account Number,,Transaction Type,Transaction Details,Balance,Category,Merchant Name\n"
           "03 Dec 24,-45.20,123,,EFTPOS,WOOLWORTHS 1234,1000.00,Groceries,Woolworths\n"
           "04 Dec 24,2500.00,123,,CREDIT,SALARY ACME,3500.00,Income,\n")
    df, m = bank_csv.parse(nab, "NAB")
    assert m.description == "Transaction Details" and m.amount == "Amount"
    assert list(df["amount"]) == [-45.2, 2500.0]
    anz = '01/12/2024,"-12.50","GUZMAN Y GOMEZ BRISBANE"\n02/12/2024,"-80.00","BP CONNECT"\n'
    df, _ = bank_csv.parse(anz, "ANZ")
    assert df["description"].iloc[0].startswith("GUZMAN")


def test_categorise_defaults_rules_and_learning():
    import pandas as pd
    df = pd.DataFrame({"description": ["WOOLWORTHS 1234", "MYSTERY CAFE XYZ", "ODD SHOP 1", "ODD SHOP 2"],
                       "amount": [-50, -5, -10, -12]})
    rules = pd.DataFrame([{"pattern": "mystery", "category": "Entertainment", "priority": 100, "direction": "Any"}])
    out = categorise.categorise(df, rules)
    assert list(out["category"][:2]) == ["Groceries", "Entertainment"]
    learner = categorise.Learner().fit(["ODD SHOP 9"] * 3, ["Pets"] * 3)
    out = categorise.categorise(df, None, learner)
    assert out["category"].iloc[2] == "Pets"


def test_commsec(tmp_path):
    sample_data.write_sample_files(tmp_path)
    h, kind = commsec.parse((tmp_path / "commsec_holdings_example.csv").read_bytes())
    assert kind == "holdings" and len(h) == 4
    vas = h[h.name == "VAS"].iloc[0]
    assert vas.units == 400 and vas.price == 104.5 and vas.cost_base == 36000 and vas.franking_pct == 75
    t, kind = commsec.parse((tmp_path / "commsec_transactions_example.csv").read_bytes())
    assert kind == "transactions"
    vgs = t[t.name == "VGS"].iloc[0]
    assert vgs.units == 180 and round(vgs.cost_base) == round(19019.95 * 0.9)


def test_commsec_real_holdings_layout():
    """Real CommSec export: preamble lines, CHESS/Issuer Sponsored sections, Subtotal/Total rows."""
    from pathlib import Path
    raw = (Path(__file__).parent / "fixtures" / "commsec_holdings_real_layout.csv").read_bytes()
    h, kind = commsec.parse(raw)
    assert kind == "holdings"
    assert h["name"].tolist() == ["BHP", "BOQ", "CBA", "MAP", "RGS", "RHC", "S32", "SUN", "TLS", "WDS"]
    assert (h["units"] == 20).all() and (h["price"] == 1).all()
    assert round(h.loc[h.name == "MAP", "cost_base"].iloc[0], 2) == 8.66  # 20 units x $0.433
    assert h.loc[h.name == "BHP", "cost_base"].isna().all()  # purchase price 0 means unknown


def test_real_cba_and_bankwest_layouts():
    from pathlib import Path
    fx = Path(__file__).parent / "fixtures"
    cba, m = bank_csv.parse((fx / "cba_with_header.csv").read_bytes(), "CBA")
    assert m.amount == "Amount" and m.description == "Description" and len(cba) == 12
    assert cba["amount"].iloc[0] == -0.47
    bw, m = bank_csv.parse((fx / "bankwest.csv").read_bytes(), "Bankwest")
    assert m.description == "Narration" and m.debit == "Debit" and m.credit == "Credit"
    assert len(bw) == 6  # two pending AUTHORISATION ONLY rows skipped
    assert (bw["amount"] == -20).all()
    cats = categorise.categorise(bw)["category"].tolist()
    assert cats.count("Groceries") == 2 and "Fuel" in cats and "Clothing" in cats
