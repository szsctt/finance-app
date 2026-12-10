"""CommSec import.

Two CommSec exports are understood:

1. **Holdings CSV** (Portfolio > Accounts > Download CSV). Column names vary a
   little between versions, so they are matched by keywords, e.g.
   ``Code, Avail Units, Purchase $, Last $, Mkt Value $, Profit/Loss $ ...``.
2. **Transactions CSV** (Portfolio > Transactions > Download), either the
   cash-ledger style with a ``Details`` column like ``B 100 VAS @ 95.000000``,
   or the trade style with ``Type, Code, Quantity, Unit Price, Brokerage``.
   Holdings and cost bases are rebuilt from the buys and sells.

The result is a DataFrame shaped like the ``holdings`` table. Fields CommSec
does not provide (dividend yield, franking, growth) come from
``KNOWN_SECURITIES`` or the app defaults and can be edited afterwards.
"""
from __future__ import annotations

import io
import re

import pandas as pd

# Rough, editable starting assumptions for popular ASX codes: (yield %, franked %, description)
KNOWN_SECURITIES = {
    "VAS": (3.6, 75, "Vanguard Australian Shares ETF"),
    "A200": (3.7, 75, "Betashares Australia 200 ETF"),
    "IOZ": (3.6, 75, "iShares Core S&P/ASX 200 ETF"),
    "STW": (3.6, 75, "SPDR S&P/ASX 200 ETF"),
    "VHY": (5.0, 75, "Vanguard Australian High Yield ETF"),
    "VGS": (1.8, 0, "Vanguard MSCI Index International Shares ETF"),
    "IVV": (1.2, 0, "iShares S&P 500 ETF"),
    "NDQ": (0.5, 0, "Betashares Nasdaq 100 ETF"),
    "VDHG": (3.5, 25, "Vanguard Diversified High Growth ETF"),
    "DHHF": (2.5, 25, "Betashares Diversified All Growth ETF"),
    "VAF": (3.5, 0, "Vanguard Australian Fixed Interest ETF"),
    "CBA": (3.0, 100, "Commonwealth Bank"),
    "BHP": (4.5, 100, "BHP Group"),
    "CSL": (1.5, 0, "CSL"),
    "NAB": (4.5, 100, "National Australia Bank"),
    "WBC": (4.5, 100, "Westpac"),
    "ANZ": (5.5, 70, "ANZ Group"),
    "WES": (2.8, 100, "Wesfarmers"),
    "WOW": (2.8, 100, "Woolworths Group"),
    "MQG": (3.0, 40, "Macquarie Group"),
    "TLS": (4.0, 100, "Telstra"),
    "RIO": (5.0, 100, "Rio Tinto"),
    "FMG": (7.0, 100, "Fortescue"),
    "WDS": (6.0, 100, "Woodside Energy"),
    "BOQ": (6.0, 100, "Bank of Queensland"),
    "SUN": (5.0, 100, "Suncorp Group"),
    "S32": (3.0, 100, "South32"),
    "RHC": (2.5, 100, "Ramsay Health Care"),
    "AFI": (3.5, 100, "Australian Foundation Investment Co"),
    "ARG": (4.0, 100, "Argo Investments"),
}


def _norm(c: str) -> str:
    return re.sub(r"[^a-z]", "", str(c).lower())


def _num(v) -> float:
    if v is None:
        return float("nan")
    s = str(v).replace("$", "").replace(",", "").replace("%", "").strip()
    if s in ("", "-", "nan", "None"):
        return float("nan")
    neg = s.startswith("(") and s.endswith(")")
    try:
        x = float(s.strip("()"))
    except ValueError:
        return float("nan")
    return -x if neg else x


def _pick(cols: list[str], *keys: str, exclude: tuple = ()) -> str | None:
    n = {c: _norm(c) for c in cols}
    for k in keys:
        for c in cols:
            if n[c] == k:
                return c
    for k in keys:
        for c in cols:
            if k in n[c] and not any(x in n[c] for x in exclude):
                return c
    return None


def _read_csv(raw: bytes | str) -> pd.DataFrame:
    text = raw.decode("utf-8-sig", errors="replace") if isinstance(raw, bytes) else raw
    lines = text.splitlines()
    # Skip any preamble lines before the real header (CommSec sometimes adds account info lines)
    start = 0
    for i, line in enumerate(lines[:15]):
        low = line.lower()
        if ("code" in low or "details" in low or "security" in low) and "," in line:
            start = i
            break
    return pd.read_csv(io.StringIO("\n".join(lines[start:])), dtype=str, on_bad_lines="skip", index_col=False).dropna(how="all")


def detect_kind(df: pd.DataFrame) -> str:
    cols = [_norm(c) for c in df.columns]
    if any("details" == c for c in cols) or (any("quantity" in c for c in cols) and any(c in ("type", "buysell") for c in cols)):
        return "transactions"
    return "holdings"


def _with_defaults(rows: list[dict], defaults: dict) -> pd.DataFrame:
    out = []
    for r in rows:
        code = r["name"].upper().split(".")[0]
        y, f, desc = KNOWN_SECURITIES.get(code, (defaults.get("yield", 4.0), defaults.get("franking", 70.0), ""))
        out.append({
            "name": code,
            "description": r.get("description") or desc,
            "owner": defaults.get("owner", "Joint"),
            "units": r["units"],
            "price": r["price"],
            "cost_base": r["cost_base"],
            "dividend_yield_pct": y,
            "franking_pct": f,
            "growth_pct": defaults.get("growth", 4.5),
            "acquired_date": r.get("acquired_date"),
        })
    return pd.DataFrame(out)


def parse_holdings(df: pd.DataFrame, defaults: dict) -> pd.DataFrame:
    cols = list(df.columns)
    code = _pick(cols, "code", "asxcode", "security", "ticker", "stock")
    units = _pick(cols, "availunits", "units", "quantity", "holding", "qty")
    purchase = _pick(cols, "purchase", "avgprice", "averageprice", "costprice", "purchaseprice")
    cost_total = _pick(cols, "totalcost", "costbase", "cost", exclude=("price",))
    last = _pick(cols, "last", "lastprice", "price", "marketprice", "close", exclude=("purchase", "cost", "change"))
    mkt = _pick(cols, "mktvalue", "marketvalue", "value", exclude=("change",))
    desc = _pick(cols, "description", "name", "securityname", "company")
    if code is None or units is None:
        raise ValueError(f"Couldn't find code/units columns in: {cols}")
    rows = []
    for r in df.to_dict("records"):
        c = str(r.get(code) or "").strip()
        if not c or c.lower() in ("total", "nan") or not re.match(r"^[A-Za-z0-9]{2,6}(\.[A-Z]{2,3})?$", c):
            continue
        u = _num(r.get(units))
        if pd.isna(u) or u == 0:
            continue
        price = _num(r.get(last)) if last else float("nan")
        if pd.isna(price) and mkt:
            price = _num(r.get(mkt)) / u
        if cost_total:
            cb = _num(r.get(cost_total))
        elif purchase:
            cb = _num(r.get(purchase)) * u
        else:
            cb = float("nan")
        if not pd.isna(cb) and cb <= 0:
            cb = float("nan")  # CommSec shows 0 when it doesn't know the purchase price; leave blank for you to fill in
        rows.append({"name": c, "units": u, "price": price, "cost_base": cb,
                     "description": str(r.get(desc) or "") if desc and desc != code else ""})
    return _with_defaults(rows, defaults)


_DETAIL = re.compile(r"^\s*([BS])\s+([\d,\.]+)\s+([A-Z0-9]{2,6})\s*@\s*\$?([\d,\.]+)", re.I)


def parse_transactions(df: pd.DataFrame, defaults: dict) -> pd.DataFrame:
    cols = list(df.columns)
    date_c = _pick(cols, "date", "tradedate")
    trades = []  # (date, side, code, qty, price, total_cost_incl_brokerage)
    details = _pick(cols, "details", "description")
    if _pick(cols, "details") or (details and df[details].astype(str).str.match(_DETAIL).any()):
        debit = _pick(cols, "debit")
        credit = _pick(cols, "credit")
        for r in df.to_dict("records"):
            m = _DETAIL.match(str(r.get(details) or ""))
            if not m:
                continue
            side, qty, code, price = m.group(1).upper(), _num(m.group(2)), m.group(3).upper(), _num(m.group(4))
            total = _num(r.get(debit)) if side == "B" and debit else _num(r.get(credit)) if credit else float("nan")
            if pd.isna(total):
                total = qty * price
            trades.append((r.get(date_c), side, code, qty, price, total))
    else:
        typ = _pick(cols, "type", "buysell", "side")
        code = _pick(cols, "code", "security", "ticker")
        qty_c = _pick(cols, "quantity", "units", "qty")
        price_c = _pick(cols, "unitprice", "price", "avgprice")
        brok = _pick(cols, "brokerage", "fees")
        net = _pick(cols, "netamount", "consideration", "total")
        for r in df.to_dict("records"):
            side = str(r.get(typ) or "").strip().upper()[:1]
            if side not in ("B", "S"):
                continue
            q, p = abs(_num(r.get(qty_c))), _num(r.get(price_c))
            b = _num(r.get(brok)) if brok else 0.0
            b = 0.0 if pd.isna(b) else b
            total = abs(_num(r.get(net))) if net and not pd.isna(_num(r.get(net))) else q * p + (b if side == "B" else -b)
            trades.append((r.get(date_c), side, str(r.get(code)).strip().upper(), q, p, total))

    trades.sort(key=lambda t: pd.to_datetime(t[0], dayfirst=True, errors="coerce") or pd.Timestamp.min)
    book: dict[str, dict] = {}
    for d, side, code, qty, price, total in trades:
        h = book.setdefault(code, {"units": 0.0, "cost": 0.0, "last": price, "first": d})
        if side == "B":
            h["units"] += qty
            h["cost"] += total
        else:
            if h["units"] > 0:
                h["cost"] *= max(0.0, 1 - qty / h["units"])
            h["units"] -= qty
        h["last"] = price
    rows = []
    for code, h in book.items():
        if h["units"] > 1e-9:
            dt = pd.to_datetime(h["first"], dayfirst=True, errors="coerce")
            rows.append({"name": code, "units": h["units"], "price": h["last"], "cost_base": h["cost"],
                         "acquired_date": None if pd.isna(dt) else dt.date()})
    return _with_defaults(rows, defaults)


def parse(raw: bytes | str, defaults: dict | None = None) -> tuple[pd.DataFrame, str]:
    defaults = defaults or {}
    df = _read_csv(raw)
    kind = detect_kind(df)
    out = parse_transactions(df, defaults) if kind == "transactions" else parse_holdings(df, defaults)
    return out, kind


def merge_into(existing: pd.DataFrame, imported: pd.DataFrame, replace_units: bool = True) -> pd.DataFrame:
    """Update existing holdings by code (keeping your yield/franking/growth/owner edits) and add new ones."""
    existing = existing.copy()
    for rec in imported.to_dict("records"):
        mask = existing["name"].astype(str).str.upper() == rec["name"]
        if mask.any():
            i = existing.index[mask][0]
            for k in ("units", "price", "cost_base"):
                if rec.get(k) is not None and not pd.isna(rec.get(k)) and (replace_units or k == "price"):
                    existing.at[i, k] = rec[k]
            if not existing.at[i, "description"] and rec.get("description"):
                existing.at[i, "description"] = rec["description"]
        else:
            existing = pd.concat([existing, pd.DataFrame([rec])], ignore_index=True)
    return existing
