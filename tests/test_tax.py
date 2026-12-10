from finapp import tax as T


def test_brackets_2025_26():
    cfg = T.year_config(2025)
    assert round(T.bracket_tax(100000, cfg["brackets"])) == 20788


def test_brackets_2026_27_and_later():
    assert round(T.bracket_tax(100000, T.year_config(2026)["brackets"])) == 20520
    assert round(T.bracket_tax(100000, T.year_config(2027)["brackets"])) == 20252
    # later years reuse 2027-28
    assert T.year_config(2035)["brackets"] == T.year_config(2027)["brackets"]


def test_lito_and_medicare():
    cfg = T.year_config(2026)
    assert T.lito(30000, cfg) == 700
    assert round(T.lito(45000, cfg)) == 325
    assert T.lito(70000, cfg) == 0
    assert T.medicare_levy(20000, cfg) == 0
    assert round(T.medicare_levy(100000, cfg)) == 2000


def test_exempt_income_not_taxed_and_franking_refund():
    cfg = T.year_config(2026)
    a = T.calculate(T.TaxInputs(salary=90000, exempt_income=10000), cfg)
    b = T.calculate(T.TaxInputs(salary=100000), cfg)
    assert a.taxable_income == 90000
    assert b.net_tax - a.net_tax > 3000
    r = T.calculate(T.TaxInputs(dividends=7000, franking_credits=3000), cfg)
    assert r.net_tax < 0  # excess franking credits refunded


def test_cgt_discount_and_losses():
    cfg = T.year_config(2026)
    r = T.calculate(T.TaxInputs(capital_gains_discountable=20000, capital_losses=5000), cfg)
    assert r.net_capital_gain == 7500


def test_mls_and_div293():
    cfg = T.year_config(2026)
    no_cover = T.calculate(T.TaxInputs(salary=150000, private_hospital_cover=False, family=False), cfg)
    assert no_cover.medicare_levy_surcharge > 0
    hi = T.calculate(T.TaxInputs(salary=260000, concessional_super=30000), cfg)
    assert round(hi.div293) == 4500
