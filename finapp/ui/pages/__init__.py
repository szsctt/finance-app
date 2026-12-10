"""Page registry. To add a page: create a module with ``render()`` and add a line here."""
from . import compare, household, income, investments, overview, plan, projections, property, spending, superannuation, tax

# (key, section, title, icon, module)
PAGES = [
    ("overview", "Summary", "Overview", ":material/dashboard:", overview),
    ("projections", "Summary", "Projections", ":material/trending_up:", projections),
    ("income", "Money in & out", "Income", ":material/payments:", income),
    ("spending", "Money in & out", "Spending", ":material/receipt_long:", spending),
    ("investments", "Wealth", "Investments", ":material/show_chart:", investments),
    ("property", "Wealth", "Property & loans", ":material/home:", property),
    ("super", "Wealth", "Super", ":material/savings:", superannuation),
    ("tax", "Planning", "Tax", ":material/account_balance:", tax),
    ("plan", "Planning", "Milestones & cash flows", ":material/flag:", plan),
    ("plans", "Planning", "Plans", ":material/compare_arrows:", compare),
    ("household", "Setup", "Household & settings", ":material/settings:", household),
]
