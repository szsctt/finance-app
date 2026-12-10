"""Automatic transaction categorisation.

Order of precedence:
1. Your own rules (``category_rules`` table), highest priority first.
2. A small model learned from transactions you have categorised by hand.
3. Built-in rules for common Australian merchants (``DEFAULT_RULES``).
4. "Uncategorised".
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

import pandas as pd

DEFAULT_CATEGORIES = [
    # name, group, essential, exclude_from_spending
    ("Groceries", "Living", True, False),
    ("Dining & takeaway", "Lifestyle", False, False),
    ("Fuel", "Transport", True, False),
    ("Public transport & tolls", "Transport", True, False),
    ("Car costs", "Transport", True, False),
    ("Utilities", "Housing", True, False),
    ("Phone & internet", "Housing", True, False),
    ("Rent", "Housing", True, False),
    ("Mortgage repayment", "Financial", True, True),
    ("Home & garden", "Housing", False, False),
    ("Health & medical", "Living", True, False),
    ("Insurance", "Financial", True, False),
    ("Education & childcare", "Living", True, False),
    ("Kids", "Living", True, False),
    ("Pets", "Living", False, False),
    ("Shopping", "Lifestyle", False, False),
    ("Clothing", "Lifestyle", False, False),
    ("Subscriptions", "Lifestyle", False, False),
    ("Entertainment", "Lifestyle", False, False),
    ("Travel & holidays", "Lifestyle", False, False),
    ("Gifts & donations", "Lifestyle", False, False),
    ("Personal care", "Living", False, False),
    ("Fees & charges", "Financial", False, False),
    ("Government & tax", "Financial", True, False),
    ("Investments", "Financial", False, True),
    ("Salary", "Income", False, True),
    ("Other income", "Income", False, True),
    ("Interest income", "Income", False, True),
    ("Transfer", "Transfer", False, True),
    ("Cash withdrawal", "Other", False, False),
    ("Uncategorised", "Other", False, False),
]

# (pattern, category, direction). Patterns are case-insensitive substrings unless prefixed 're:'.
DEFAULT_RULES = [
    ("woolworths", "Groceries", "Debits"), ("coles", "Groceries", "Debits"), ("aldi", "Groceries", "Debits"),
    ("iga ", "Groceries", "Debits"), ("harris farm", "Groceries", "Debits"), ("foodworks", "Groceries", "Debits"),
    ("costco", "Groceries", "Debits"), ("drakes", "Groceries", "Debits"),
    ("mcdonald", "Dining & takeaway", "Debits"), ("kfc", "Dining & takeaway", "Debits"),
    ("hungry jack", "Dining & takeaway", "Debits"), ("uber eats", "Dining & takeaway", "Debits"),
    ("ubereats", "Dining & takeaway", "Debits"), ("menulog", "Dining & takeaway", "Debits"),
    ("doordash", "Dining & takeaway", "Debits"), ("domino", "Dining & takeaway", "Debits"),
    ("guzman", "Dining & takeaway", "Debits"), ("subway", "Dining & takeaway", "Debits"),
    ("cafe", "Dining & takeaway", "Debits"), ("coffee", "Dining & takeaway", "Debits"),
    ("restaurant", "Dining & takeaway", "Debits"), ("sushi", "Dining & takeaway", "Debits"),
    ("bp ", "Fuel", "Debits"), ("shell", "Fuel", "Debits"), ("ampol", "Fuel", "Debits"),
    ("caltex", "Fuel", "Debits"), ("7-eleven", "Fuel", "Debits"), ("united petrol", "Fuel", "Debits"),
    ("puma energy", "Fuel", "Debits"), ("freedom fuels", "Fuel", "Debits"), ("fuels", "Fuel", "Debits"),
    ("metro petroleum", "Fuel", "Debits"), ("eg group", "Fuel", "Debits"), ("liberty", "Fuel", "Debits"),
    ("translink", "Public transport & tolls", "Debits"), ("go card", "Public transport & tolls", "Debits"),
    ("opal", "Public transport & tolls", "Debits"), ("myki", "Public transport & tolls", "Debits"),
    ("linkt", "Public transport & tolls", "Debits"), ("transurban", "Public transport & tolls", "Debits"),
    ("uber", "Public transport & tolls", "Debits"), ("didi", "Public transport & tolls", "Debits"),
    ("racq", "Car costs", "Debits"), ("nrma", "Car costs", "Debits"), ("rego", "Car costs", "Debits"),
    ("tmr ", "Car costs", "Debits"), ("repco", "Car costs", "Debits"), ("supercheap", "Car costs", "Debits"),
    ("origin energy", "Utilities", "Debits"), ("agl", "Utilities", "Debits"), ("energyaustralia", "Utilities", "Debits"),
    ("alinta", "Utilities", "Debits"), ("red energy", "Utilities", "Debits"), ("urban utilities", "Utilities", "Debits"),
    ("powershop", "Utilities", "Debits"), ("ergon", "Utilities", "Debits"), ("simply energy", "Utilities", "Debits"),
    ("telstra", "Phone & internet", "Debits"), ("optus", "Phone & internet", "Debits"), ("vodafone", "Phone & internet", "Debits"),
    ("aussie broadband", "Phone & internet", "Debits"), ("tpg", "Phone & internet", "Debits"),
    ("belong", "Phone & internet", "Debits"), ("amaysim", "Phone & internet", "Debits"), ("boost mobile", "Phone & internet", "Debits"),
    ("bunnings", "Home & garden", "Debits"), ("ikea", "Home & garden", "Debits"), ("mitre 10", "Home & garden", "Debits"),
    ("chemist", "Health & medical", "Debits"), ("pharmacy", "Health & medical", "Debits"), ("priceline", "Health & medical", "Debits"),
    ("medical", "Health & medical", "Debits"), ("dental", "Health & medical", "Debits"), ("physio", "Health & medical", "Debits"),
    ("pathology", "Health & medical", "Debits"), ("hospital", "Health & medical", "Debits"),
    ("medibank", "Insurance", "Debits"), ("bupa", "Insurance", "Debits"), ("hcf", "Insurance", "Debits"),
    ("nib", "Insurance", "Debits"), ("ahm", "Insurance", "Debits"), ("allianz", "Insurance", "Debits"),
    ("suncorp ins", "Insurance", "Debits"), ("aami", "Insurance", "Debits"), ("budget direct", "Insurance", "Debits"),
    ("youi", "Insurance", "Debits"), ("insurance", "Insurance", "Debits"),
    ("childcare", "Education & childcare", "Debits"), ("early learning", "Education & childcare", "Debits"),
    ("school", "Education & childcare", "Debits"), ("university", "Education & childcare", "Debits"),
    ("vet ", "Pets", "Debits"), ("petbarn", "Pets", "Debits"), ("pet stock", "Pets", "Debits"), ("petstock", "Pets", "Debits"),
    ("kmart", "Shopping", "Debits"), ("target", "Shopping", "Debits"), ("big w", "Shopping", "Debits"),
    ("amazon", "Shopping", "Debits"), ("jb hi-fi", "Shopping", "Debits"), ("jb hifi", "Shopping", "Debits"),
    ("officeworks", "Shopping", "Debits"), ("harvey norman", "Shopping", "Debits"), ("ebay", "Shopping", "Debits"),
    ("myer", "Clothing", "Debits"), ("david jones", "Clothing", "Debits"), ("uniqlo", "Clothing", "Debits"),
    ("cotton on", "Clothing", "Debits"), ("tk maxx", "Clothing", "Debits"), ("best&less", "Clothing", "Debits"),
    ("best & less", "Clothing", "Debits"), ("rebel", "Clothing", "Debits"),
    ("netflix", "Subscriptions", "Debits"), ("spotify", "Subscriptions", "Debits"), ("stan.com", "Subscriptions", "Debits"),
    ("disney plus", "Subscriptions", "Debits"), ("disney+", "Subscriptions", "Debits"), ("binge", "Subscriptions", "Debits"),
    ("apple.com/bill", "Subscriptions", "Debits"), ("google", "Subscriptions", "Debits"), ("youtube", "Subscriptions", "Debits"),
    ("kayo", "Subscriptions", "Debits"), ("audible", "Subscriptions", "Debits"), ("microsoft", "Subscriptions", "Debits"),
    ("event cinemas", "Entertainment", "Debits"), ("hoyts", "Entertainment", "Debits"), ("ticketek", "Entertainment", "Debits"),
    ("ticketmaster", "Entertainment", "Debits"), ("steam", "Entertainment", "Debits"),
    ("qantas", "Travel & holidays", "Debits"), ("virgin aus", "Travel & holidays", "Debits"), ("jetstar", "Travel & holidays", "Debits"),
    ("airbnb", "Travel & holidays", "Debits"), ("booking.com", "Travel & holidays", "Debits"), ("hotel", "Travel & holidays", "Debits"),
    ("expedia", "Travel & holidays", "Debits"),
    ("hairdress", "Personal care", "Debits"), ("barber", "Personal care", "Debits"), ("gym", "Personal care", "Debits"),
    ("donation", "Gifts & donations", "Debits"), ("red cross", "Gifts & donations", "Debits"),
    ("fee", "Fees & charges", "Debits"), ("interest charged", "Fees & charges", "Debits"),
    ("ato ", "Government & tax", "Any"), ("australian taxation", "Government & tax", "Any"),
    ("commsec", "Investments", "Any"), ("vanguard", "Investments", "Any"), ("pearler", "Investments", "Any"),
    ("raiz", "Investments", "Any"), ("stake", "Investments", "Any"), ("selfwealth", "Investments", "Any"),
    ("home loan", "Mortgage repayment", "Debits"), ("loan repayment", "Mortgage repayment", "Debits"),
    ("atm", "Cash withdrawal", "Debits"), ("cash out", "Cash withdrawal", "Debits"),
    ("smartsalary", "Salary", "Credits"), ("maxxia", "Salary", "Credits"), ("remserv", "Salary", "Credits"),
    ("salary", "Salary", "Credits"), ("payroll", "Salary", "Credits"), ("wages", "Salary", "Credits"), ("pay ", "Salary", "Credits"),
    ("interest", "Interest income", "Credits"), ("dividend", "Other income", "Credits"),
    ("transfer", "Transfer", "Any"), ("tfr", "Transfer", "Any"), ("osko", "Transfer", "Any"),
    ("bpay", "Transfer", "Any"), ("internet banking", "Transfer", "Any"), ("payid", "Transfer", "Any"),
    ("credit card payment", "Transfer", "Any"), ("payment received", "Transfer", "Credits"),
]

_TOKEN = re.compile(r"[a-z][a-z&'\.\-]{1,}")
_STOP = {"pty", "ltd", "card", "visa", "eftpos", "purchase", "debit", "value", "date", "aus", "au", "australia",
         "qld", "nsw", "vic", "sa", "wa", "tas", "act", "nt", "brisbane", "sydney", "melbourne", "the", "and",
         "ref", "receipt", "tap", "pay", "via", "online", "www", "com", "net", "xx"}


def normalise(desc: str) -> str:
    s = str(desc or "").lower()
    s = re.sub(r"\d+", " ", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def tokens(desc: str) -> list[str]:
    return [t for t in _TOKEN.findall(normalise(desc)) if t not in _STOP]


def merchant_key(desc: str) -> str:
    """A short guess at the merchant, used to suggest new rules (first two meaningful words)."""
    toks = tokens(desc)
    return " ".join(toks[:2]) if toks else normalise(desc)[:20]


def _matches(pattern: str, text: str) -> bool:
    if pattern.startswith("re:"):
        try:
            return re.search(pattern[3:], text, re.I) is not None
        except re.error:
            return False
    return pattern.lower() in text


def _direction_ok(direction: str | None, amount: float) -> bool:
    if direction in (None, "", "Any"):
        return True
    return (direction == "Debits" and amount < 0) or (direction == "Credits" and amount > 0)


class Learner:
    """Multinomial naive Bayes over description tokens, trained on hand-categorised rows."""

    def __init__(self, min_confidence: float = 0.6):
        self.min_confidence = min_confidence
        self.cat_counts: Counter = Counter()
        self.token_counts: dict[str, Counter] = defaultdict(Counter)
        self.vocab: set = set()
        self.exact: dict[str, Counter] = defaultdict(Counter)

    def fit(self, descriptions, categories) -> "Learner":
        for d, c in zip(descriptions, categories):
            if not c or c == "Uncategorised":
                continue
            toks = tokens(d)
            self.cat_counts[c] += 1
            self.token_counts[c].update(toks)
            self.vocab.update(toks)
            self.exact[normalise(d)][c] += 1
        return self

    def predict(self, desc: str) -> tuple[str | None, float]:
        if not self.cat_counts:
            return None, 0.0
        ex = self.exact.get(normalise(desc))
        if ex:
            c, n = ex.most_common(1)[0]
            return c, n / sum(ex.values())
        toks = [t for t in tokens(desc) if t in self.vocab]
        if not toks:
            return None, 0.0
        total = sum(self.cat_counts.values())
        v = len(self.vocab)
        scores = {}
        for c, n in self.cat_counts.items():
            denom = sum(self.token_counts[c].values()) + v
            s = math.log(n / total)
            for t in toks:
                s += math.log((self.token_counts[c][t] + 1) / denom)
            scores[c] = s
        m = max(scores.values())
        exps = {c: math.exp(s - m) for c, s in scores.items()}
        z = sum(exps.values())
        best = max(exps, key=exps.get)
        return best, exps[best] / z


def categorise(df: pd.DataFrame, user_rules: pd.DataFrame | None = None,
               learner: Learner | None = None, overwrite_manual: bool = False) -> pd.DataFrame:
    """Fill ``category`` and ``category_source`` for each row of ``df``.

    Rows already categorised by hand (``category_source == 'manual'``) are kept
    unless ``overwrite_manual``.
    """
    df = df.copy()
    if "category_source" not in df:
        df["category_source"] = None
    if "category" not in df:
        df["category"] = None
    rules = []
    if user_rules is not None and len(user_rules):
        ur = user_rules.dropna(subset=["pattern"]).copy()
        ur["priority"] = pd.to_numeric(ur["priority"], errors="coerce").fillna(100)
        for r in ur.sort_values("priority", ascending=False).to_dict("records"):
            rules.append((str(r["pattern"]).lower(), r["category"], r.get("direction")))

    cats, sources = [], []
    for desc, amount, cat, src in zip(df["description"], df["amount"], df["category"], df["category_source"]):
        if src == "manual" and not overwrite_manual and cat:
            cats.append(cat)
            sources.append(src)
            continue
        text = normalise(desc)
        amt = float(amount or 0)
        found = None
        for pattern, c, direction in rules:
            if _matches(pattern, text) and _direction_ok(direction, amt):
                found = (c, "rule")
                break
        if not found and learner is not None:
            c, conf = learner.predict(desc)
            if c and conf >= learner.min_confidence:
                found = (c, "learned")
        if not found:
            for pattern, c, direction in DEFAULT_RULES:
                if _matches(pattern, text) and _direction_ok(direction, amt):
                    found = (c, "default")
                    break
        if not found:
            found = ("Other income" if amt > 0 else "Uncategorised", "none")
        cats.append(found[0])
        sources.append(found[1])
    df["category"] = cats
    df["category_source"] = sources
    return df
