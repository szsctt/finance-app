# Household finance app

A local, Python-only web app for analysing household finances and projecting them forward,
built around Australian tax rules. Runs on your own computer; your data stays in a local SQLite file.

Built with [Streamlit](https://streamlit.io) (UI), [Plotly](https://plotly.com/python/) (charts),
pandas and SQLite.

## Quick start

```bash
./run.sh            # first run creates .venv and installs requirements
```

Then open http://localhost:8501. On first launch, click **Load demo household** to explore with
made-up data, or go to **Household & settings** to start entering your own.

Manual alternative:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Data is stored in `data/finance.db` (git-ignored). Set `FINAPP_DB=/path/to/file.db` to use another
file. **Household & settings → Download backup** exports everything as JSON.

## What it does

| Page | Highlights |
|---|---|
| **Overview** | Net worth, this year's income/tax/surplus, money flows Sankey, assets vs debts over time |
| **Projections** | Year-by-year net worth, cash flow and Sankey, in today's dollars or nominal; CSV download |
| **Income** | Multiple salary, self-employment and other streams; a **tax-free portion** ($ or %) excluded from taxable income, optionally treated as a reportable fringe benefit (salary packaging); salary sacrifice; work/business deductions; start/end dates |
| **Spending** | Import bank CSVs (CommBank, ANZ, Westpac, NAB and most others auto-detected, with manual column mapping as fallback); duplicate-safe; automatic categorisation (your rules → a model learned from your corrections → built-in Australian merchant rules); edit categories inline and turn a correction into a rule; donut, treemap, monthly stacked bars, top merchants, money-in/money-out Sankey; build the projection budget from actual spending |
| **Investments** | Shares/ETFs with dividend yield, **franking %** and growth; **CommSec import** (holdings CSV or transaction history); cash & interest accounts; other investments (term deposits, bonds, crypto...); per-holding choice to **reinvest income** (DRP, compounding interest) or add it to cash flow; investment income summary |
| **Property & loans** | Home and investment properties, rent, vacancy, management fees and costs, depreciation; P&I or interest-only loans with **offset accounts** and extra repayments; negative gearing; planned purchases and sales with CGT |
| **Super** | Balances, SG, salary sacrifice, personal deductible and non-concessional contributions, cap checks, Division 293, pension-phase drawdown from retirement |
| **Tax** | Per-person bracket chart, marginal/average rate curve, income → taxable income waterfall, tax bill build-up (LITO, Medicare levy, MLS, Div 293, franking credits), value of the tax-free income, what-if calculator |
| **Milestones & cash flows** | Dated milestones (pay rise, retire, one-off costs, sell shares, change rules, interest rate changes...), a timeline, and **cash flow rules** for the surplus (e.g. top up emergency fund to $30k, 60% to offset, rest into VAS) |
| **Plans** | Several plans over the same household data, each with its own milestones, cash flow rules and inflation rate; copy a plan, switch in the sidebar, compare side by side |

## Tax settings

Rates live in `finapp/config/tax_au.json` (2024-25 to 2027-28):

* Resident brackets: 16% → **15% from 1 July 2026** → **14% from 1 July 2027**; 30% to $135k, 37% to $190k, 45% above.
* Medicare levy 2% with low-income phase-in; Medicare levy surcharge tiers; LITO.
* Super guarantee 12%; concessional cap $30k (2025-26) → $32.5k (2026-27); non-concessional cap $120k → $130k; Div 293 at $250k.
* 50% CGT discount; franking credits grossed up at 30% and refundable.

Years after the last listed year reuse it. Brackets stay fixed (bracket creep) unless you tick
*index tax brackets* in settings; super caps and Medicare thresholds are indexed with inflation.

### Simplifications to be aware of

* The projection runs in whole financial years starting with the current one; balances you enter are treated as at the start of that year. Milestones apply from the start of the financial year containing their date; income and budget start/end dates are pro-rated by month.
* Medicare levy low-income reduction uses the single threshold per person. No HELP/HECS, SAPTO, PAYG instalment timing, or Division 296 ($3m super) tax.
* Capital gains assume assets are held over 12 months (except property bought and sold in the same year). Losses offset non-discountable gains first.
* Super returns are entered net of fees and earnings tax.
* Money sent to an offset is capped at the loan balance (extra flows to the next rule). Once a loan is fully offset it is closed using the offset and the remainder moves to the default cash account.
* This is a planning tool, not tax advice.

## Project layout

```
app.py                       Streamlit entry point (navigation)
finapp/
  schema.py                  Every table, declared once (drives DB + editable grids)
  db.py                      SQLite storage with automatic column migration, backup/restore
  tax.py                     Australian tax calculator (returns every step for charts)
  categorise.py              Transaction categorisation (rules, learner, defaults)
  charts.py                  Plotly chart builders
  importers/bank_csv.py      Bank statement CSV parser
  importers/commsec.py       CommSec holdings / transactions parser
  projection/engine.py       Year loop, Flow ledger, Scenario/Projection types
  projection/steps.py        One function per part of the model (income, property, super, tax, surplus...)
  projection/milestones.py   Milestone actions registry
  ui/widgets.py              Schema-driven editable tables, cached projection, tiles
  ui/pages/                  One module per page + PAGES registry
tests/                       pytest suite (tax, importers, engine, every page renders)
```

## Adding features

The app is built so most additions touch one or two files:

* **New data** (e.g. HELP debt, car lease): add a `Table(...)` to `finapp/schema.py`. The SQLite table is created
  (or new columns added to an existing table) on the next start, and `widgets.edit_table("name")` gives you an
  editable grid on any page.
* **New modelling**: write `def my_step(state, ctx)` in `finapp/projection/steps.py` and add it to `STEPS`
  before `tax_step`. Record money with `ctx.add(label, amount, kind, category, person)` and tax items with
  `ctx.ti(person)` / `ctx.deduct(person, label, amount)`. Charts and Sankeys pick up new flows automatically.
* **New milestone type**: add a function decorated with `@action("Name", "help")` in
  `finapp/projection/milestones.py`; it appears in the Plan page dropdown.
* **New page**: create `finapp/ui/pages/my_page.py` with a `render()` function and add one line to `PAGES` in
  `finapp/ui/pages/__init__.py`.
* **New bank format**: usually auto-detected; otherwise extend the hints in `importers/bank_csv.py`.
* **New tax year**: add a block to `finapp/config/tax_au.json`.

Run the tests with `pip install pytest && pytest`.
