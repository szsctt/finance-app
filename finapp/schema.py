"""Declarative table definitions.

Every user-editable table in the app is described here once. The database layer
creates (and migrates) SQLite tables from these definitions, and the UI builds
its editable grids from them. To add a new kind of data:

1. Add a ``Table`` entry to ``TABLES`` below.
2. Call ``ui.widgets.edit_table("your_table")`` on any page.
3. (Optional) read it in a projection step (``finapp/projection/steps.py``).

New columns added to an existing table are added to the database automatically
on the next start, so existing data is kept.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Column:
    name: str
    kind: str = "text"  # text | number | int | bool | date | select | percent | money
    label: str | None = None
    default: Any = None
    options: list[str] | str | None = None  # list, or a dynamic key resolved by the UI (see widgets.OPTION_SOURCES)
    help: str | None = None
    required: bool = False

    @property
    def sql_type(self) -> str:
        return {
            "number": "REAL",
            "money": "REAL",
            "percent": "REAL",
            "int": "INTEGER",
            "bool": "INTEGER",
        }.get(self.kind, "TEXT")


@dataclass
class Table:
    name: str
    label: str
    columns: list[Column]
    description: str = ""
    key: str = "name"  # natural key used for references between tables
    extra_sql: list[str] = field(default_factory=list)

    def col(self, name: str) -> Column:
        return next(c for c in self.columns if c.name == name)

    @property
    def column_names(self) -> list[str]:
        return [c.name for c in self.columns]


OWNER_HELP = "A person's name, 'Joint' (split evenly), or a custom split like 'Alex:60,Sam:40'."

INCOME_TYPES = ["Salary/wages", "Self-employed", "Other taxable", "Government payment", "Tax-free"]

MILESTONE_ACTIONS_PLACEHOLDER = "milestone_actions"  # resolved dynamically from projection.milestones registry

TABLES: dict[str, Table] = {}


def _register(t: Table) -> Table:
    TABLES[t.name] = t
    return t


_register(Table(
    "people", "Household members",
    [
        Column("name", "text", "Name", required=True),
        Column("birth_year", "int", "Birth year", 1985),
        Column("retirement_age", "int", "Retirement age", 65,
               help="From this age (if 60+), super switches to pension phase and pays a tax-free drawdown."),
        Column("private_hospital_cover", "bool", "Private hospital cover", True,
               help="Without cover, the Medicare levy surcharge may apply above the income thresholds."),
        Column("carried_capital_losses", "money", "Carried-forward capital losses", 0.0),
    ],
    "",
))

_register(Table(
    "income_streams", "Income streams",
    [
        Column("name", "text", "Name", required=True),
        Column("person", "select", "Person", options="people"),
        Column("type", "select", "Type", "Salary/wages", options=INCOME_TYPES),
        Column("gross_annual", "money", "Gross annual ($)", 0.0,
               help="For self-employment: gross business revenue. In today's dollars."),
        Column("tax_free_amount", "money", "Tax-free amount ($/yr)", 0.0,
               help="Portion of this income that is exempt from income tax (excluded from taxable income)."),
        Column("tax_free_pct", "percent", "Tax-free %", 0.0,
               help="Alternative to a dollar amount: percentage of gross that is exempt."),
        Column("reportable_fringe_benefits", "bool", "Tax-free part is a reportable fringe benefit", False,
               help="Tick for salary packaging. The grossed-up amount counts toward the Medicare levy surcharge and Division 293 income tests, but is not taxed."),
        Column("salary_sacrifice_annual", "money", "Salary sacrifice to super ($/yr)", 0.0),
        Column("super_guarantee", "bool", "Employer pays super guarantee on top", True),
        Column("business_expenses_annual", "money", "Deductible expenses ($/yr)", 0.0,
               help="Work-related deductions, or business expenses for self-employment."),
        Column("growth_above_inflation_pct", "percent", "Growth above inflation %", 0.0),
        Column("start_date", "date", "Start date"),
        Column("end_date", "date", "End date"),
    ],
    "Annual amounts in today's dollars.",
))

_register(Table(
    "budget", "Planned expenses (budget)",
    [
        Column("name", "text", "Item", required=True),
        Column("category", "select", "Category", options="categories"),
        Column("annual_amount", "money", "Annual amount ($)", 0.0),
        Column("essential", "bool", "Essential", True),
        Column("indexed", "bool", "Rises with inflation", True),
        Column("start_date", "date", "Start date"),
        Column("end_date", "date", "End date"),
    ],
    "Annual living costs in today's dollars, used for projections. Property costs and loans are entered separately.",
))

_register(Table(
    "categories", "Expense categories",
    [
        Column("name", "text", "Category", required=True),
        Column("group", "select", "Group", "Living", options=["Living", "Housing", "Transport", "Lifestyle", "Financial", "Income", "Transfer", "Other"]),
        Column("essential", "bool", "Essential", True),
        Column("exclude_from_spending", "bool", "Exclude from spending totals", False,
               help="For transfers between your own accounts, income, and similar."),
    ],
))

_register(Table(
    "category_rules", "Categorisation rules",
    [
        Column("pattern", "text", "Description contains", required=True,
               help="Case-insensitive text to match. Use 're:' prefix for a regular expression."),
        Column("category", "select", "Category", options="categories"),
        Column("priority", "int", "Priority", 100, help="Higher priority rules win."),
        Column("direction", "select", "Applies to", "Any", options=["Any", "Debits", "Credits"]),
    ],
    "Your rules take priority over built-in rules.",
    key="pattern",
))

_register(Table(
    "cash_accounts", "Cash & interest-bearing accounts",
    [
        Column("name", "text", "Account", required=True),
        Column("owner", "text", "Owner", "Joint", help=OWNER_HELP),
        Column("balance", "money", "Balance ($)", 0.0),
        Column("interest_rate_pct", "percent", "Interest rate %", 4.5),
        Column("is_default", "bool", "Default account for leftover surplus", False),
        Column("reinvest", "bool", "Interest stays in account", True,
               help="Ticked: interest compounds in the account (still taxed). Unticked: interest joins the year's cash flow."),
    ],
))

_register(Table(
    "holdings", "Shares & ETFs",
    [
        Column("name", "text", "Code", required=True),
        Column("description", "text", "Description"),
        Column("owner", "text", "Owner", "Joint", help=OWNER_HELP),
        Column("units", "number", "Units", 0.0),
        Column("price", "money", "Last price ($)", 0.0),
        Column("cost_base", "money", "Total cost base ($)", 0.0),
        Column("dividend_yield_pct", "percent", "Dividend yield %", 4.0),
        Column("franking_pct", "percent", "Franked %", 70.0, help="Percentage of the dividend that is franked."),
        Column("growth_pct", "percent", "Capital growth % p.a.", 4.0),
        Column("acquired_date", "date", "Acquired"),
        Column("reinvest", "bool", "Reinvest dividends (DRP)", False,
               help="Ticked: dividends buy more of this holding (still taxed). Unticked: dividends join the year's cash flow."),
    ],
    "",
))

_register(Table(
    "other_investments", "Other investments",
    [
        Column("name", "text", "Investment", required=True),
        Column("owner", "text", "Owner", "Joint", help=OWNER_HELP),
        Column("value", "money", "Value ($)", 0.0),
        Column("cost_base", "money", "Cost base ($)", 0.0),
        Column("growth_pct", "percent", "Growth % p.a.", 3.0),
        Column("income_yield_pct", "percent", "Income yield %", 0.0),
        Column("income_taxable", "bool", "Income is taxable", True),
        Column("reinvest", "bool", "Reinvest income", True,
               help="Ticked: income is added to this investment (still taxed). Unticked: it joins the year's cash flow."),
    ],
    "Term deposits, bonds, managed funds, crypto, etc.",
))

_register(Table(
    "properties", "Properties",
    [
        Column("name", "text", "Property", required=True),
        Column("owner", "text", "Owner", "Joint", help=OWNER_HELP),
        Column("is_home", "bool", "Main residence (home)", False,
               help="Home: no rent, interest is not deductible, and no CGT on sale."),
        Column("value", "money", "Current value ($)", 0.0),
        Column("cost_base", "money", "Cost base ($)", 0.0, help="Purchase price plus purchase costs."),
        Column("growth_pct", "percent", "Growth % p.a.", 4.0),
        Column("rent_weekly", "money", "Rent ($/week)", 0.0),
        Column("vacancy_weeks", "number", "Vacancy (weeks/yr)", 2.0),
        Column("management_fee_pct", "percent", "Management fee %", 7.0),
        Column("council_rates", "money", "Council & water rates ($/yr)", 0.0),
        Column("insurance", "money", "Insurance ($/yr)", 0.0),
        Column("strata", "money", "Body corporate ($/yr)", 0.0),
        Column("maintenance", "money", "Maintenance ($/yr)", 0.0),
        Column("land_tax", "money", "Land tax ($/yr)", 0.0),
        Column("other_costs", "money", "Other costs ($/yr)", 0.0),
        Column("depreciation", "money", "Depreciation ($/yr)", 0.0),
        Column("purchase_date", "date", "Purchase date",
               help="A future date makes this a planned purchase: the price and purchase costs come out of cash that year (less any loan)."),
        Column("purchase_costs", "money", "Stamp duty & purchase costs ($)", 0.0),
        Column("sale_date", "date", "Planned sale date"),
        Column("selling_costs_pct", "percent", "Selling costs %", 2.5),
    ],
    "Costs are in today's dollars and rise with inflation.",
))

_register(Table(
    "loans", "Loans",
    [
        Column("name", "text", "Loan", required=True),
        Column("property", "select", "Secured against", options="properties_blank",
               help="Interest on loans against investment properties is tax-deductible."),
        Column("balance", "money", "Balance ($)", 0.0),
        Column("interest_rate_pct", "percent", "Interest rate %", 6.0),
        Column("repayment_type", "select", "Repayments", "Principal & interest", options=["Principal & interest", "Interest only"]),
        Column("term_years", "number", "Years remaining", 25.0),
        Column("interest_only_years", "number", "Interest-only years left", 0.0),
        Column("offset_balance", "money", "Offset balance ($)", 0.0),
        Column("extra_repayment_annual", "money", "Extra repayments ($/yr)", 0.0),
        Column("start_date", "date", "Start date", help="For a planned loan, when it is drawn."),
    ],
))

_register(Table(
    "super_accounts", "Super accounts",
    [
        Column("name", "text", "Fund", required=True),
        Column("person", "select", "Member", options="people"),
        Column("balance", "money", "Balance ($)", 0.0),
        Column("return_pct", "percent", "Net return % p.a.", 7.0, help="After investment fees and earnings tax."),
        Column("admin_fees", "money", "Admin fees ($/yr)", 80.0),
        Column("insurance_premiums", "money", "Insurance ($/yr)", 0.0),
        Column("personal_concessional_annual", "money", "Personal deductible contributions ($/yr)", 0.0),
        Column("non_concessional_annual", "money", "Non-concessional contributions ($/yr)", 0.0),
    ],
))

_register(Table(
    "plans", "Plans",
    [
        Column("name", "text", "Plan", required=True),
        Column("description", "text", "Description"),
        Column("inflation_pct", "percent", "Inflation % (blank = default)", None),
    ],
    "Each plan has its own milestones, cash flow rules and inflation rate. Everything else is shared.",
))

_register(Table(
    "milestones", "Milestones",
    [
        Column("date", "date", "Date", required=True),
        Column("name", "text", "Milestone"),
        Column("action", "select", "Action", options=MILESTONE_ACTIONS_PLACEHOLDER),
        Column("target", "text", "Applies to", help="Name of the income stream, budget item, rule, person, holding, etc."),
        Column("amount", "number", "Amount / value"),
        Column("notes", "text", "Notes"),
        Column("plan", "text", "Plan"),
    ],
    "Dated changes. Each applies from the start of the financial year containing its date.",
    key="name",
))

_register(Table(
    "allocation_rules", "Cash flow rules",
    [
        Column("priority", "int", "Order", 1),
        Column("name", "text", "Rule", required=True),
        Column("target_type", "select", "Send to", options=[
            "Offset account", "Extra loan repayment", "Cash account", "Shares", "Other investment",
            "Super (non-concessional)",
        ]),
        Column("target", "text", "Target name", help="Loan name, cash account, share code, investment name, or person (for super)."),
        Column("mode", "select", "How much", "% of remaining", options=["% of remaining", "Fixed $ per year", "Top up to balance"]),
        Column("value", "number", "Value", 100.0, help="Percent, dollars per year (today's $), or a target balance (today's $)."),
        Column("active", "bool", "Active", True),
        Column("plan", "text", "Plan"),
    ],
    "Surplus after spending, loans and tax is applied in order. Leftover goes to the default cash account. Shortfalls come from cash, then offsets, then shares.",
))

# Transactions are imported, not edited as a whole grid, so they keep a hash key.
TRANSACTIONS = Table(
    "transactions", "Bank transactions",
    [
        Column("date", "date", "Date"),
        Column("description", "text", "Description"),
        Column("amount", "money", "Amount"),
        Column("account", "text", "Account"),
        Column("category", "text", "Category"),
        Column("category_source", "text", "Categorised by"),
        Column("source_file", "text", "File"),
        Column("hash", "text", "Hash"),
    ],
    key="hash",
    extra_sql=["CREATE UNIQUE INDEX IF NOT EXISTS ix_tx_hash ON transactions(hash)"],
)
TABLES[TRANSACTIONS.name] = TRANSACTIONS
