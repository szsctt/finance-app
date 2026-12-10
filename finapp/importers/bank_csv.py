"""Bank statement CSV import with automatic column detection.

Handles the common Australian layouts:
* CommBank: no header — Date, Amount, Description, Balance
* ANZ: no header — Date, Amount, Description
* Westpac: header with Date, Narrative, Debit Amount, Credit Amount, Balance
* Bankwest: header with Transaction Date, Narration, Debit, Credit (pending "AUTHORISATION ONLY" rows skipped)
* NAB: header with Date, Amount, ..., Transaction Details, Balance, Category, Merchant Name
* Most others with Date / Description / Amount (or Debit/Credit) headers

If detection guesses wrong, pass an explicit ``mapping`` (the UI offers this).
"""
from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass

import pandas as pd

DATE_HINTS = ("date", "posted", "transaction date", "effective")
DESC_HINTS = ("description", "narrative", "narration", "details", "transaction details", "memo", "payee", "merchant", "particulars")
AMOUNT_HINTS = ("amount", "value", "amt")
DEBIT_HINTS = ("debit", "withdrawal", "money out", "paid out")
CREDIT_HINTS = ("credit", "deposit", "money in", "paid in")
SKIP_HINTS = ("balance", "category", "serial", "account", "bsb")


PENDING = re.compile(r"^\s*(authori[sz]ation only|pending)\b", re.I)


@dataclass
class Mapping:
    date: str | int
    description: str | int
    amount: str | int | None = None
    debit: str | int | None = None
    credit: str | int | None = None
    has_header: bool = True
    dayfirst: bool = True


def _read(raw: bytes | str) -> str:
    if isinstance(raw, bytes):
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
    return raw


def _to_amount(s: pd.Series) -> pd.Series:
    def conv(v):
        if v is None or (isinstance(v, float) and pd.isna(v)):
            return 0.0
        t = str(v).strip().replace("$", "").replace(",", "").replace(" ", "")
        if not t:
            return 0.0
        neg = t.startswith("(") and t.endswith(")")
        t = t.strip("()")
        if t.upper().endswith("CR"):
            t = t[:-2]
        elif t.upper().endswith("DR"):
            t, neg = t[:-2], True
        try:
            x = float(t)
        except ValueError:
            return float("nan")
        return -x if neg else x
    return s.map(conv)


def _looks_like_date(series: pd.Series) -> float:
    parsed = pd.to_datetime(series.astype(str), errors="coerce", dayfirst=True, format="mixed")
    return parsed.notna().mean()


def _looks_numeric(series: pd.Series) -> float:
    return _to_amount(series).notna().mean() if len(series) else 0


def detect_header(text: str) -> bool:
    first = text.splitlines()[0] if text else ""
    cells = [c.strip().strip('"') for c in first.split(",")]
    if any(re.match(r"^\d{1,4}[/\-.]\d{1,2}[/\-.]\d{1,4}$", c) for c in cells):
        return False
    return any(any(h in c.lower() for h in DATE_HINTS + DESC_HINTS + AMOUNT_HINTS) for c in cells)


def _find(cols: list[str], hints: tuple, exclude: tuple = ()) -> str | None:
    lc = {c: str(c).lower().strip() for c in cols}
    for h in hints:
        for c in cols:
            if lc[c] == h:
                return c
    for h in hints:
        for c in cols:
            if h in lc[c] and not any(x in lc[c] for x in exclude):
                return c
    return None


def guess_mapping(df: pd.DataFrame, has_header: bool) -> Mapping:
    cols = list(df.columns)
    if has_header:
        date_c = _find(cols, DATE_HINTS)
        debit_c = _find(cols, DEBIT_HINTS, exclude=("card",))
        credit_c = _find(cols, CREDIT_HINTS, exclude=("card",))
        amount_c = _find(cols, AMOUNT_HINTS, exclude=DEBIT_HINTS + CREDIT_HINTS)
        desc_c = _find(cols, DESC_HINTS)
        if desc_c is None:
            texty = [c for c in cols if c not in (date_c, amount_c, debit_c, credit_c)
                     and _looks_numeric(df[c].head(50)) < 0.5]
            desc_c = max(texty, key=lambda c: df[c].astype(str).str.len().mean()) if texty else cols[1]
        if amount_c is None and not (debit_c and credit_c):
            numeric = [c for c in cols if c not in (date_c, desc_c) and _looks_numeric(df[c].head(50)) > 0.8
                       and not any(s in str(c).lower() for s in SKIP_HINTS)]
            amount_c = numeric[0] if numeric else None
        return Mapping(date=date_c or cols[0], description=desc_c, amount=amount_c,
                       debit=None if amount_c else debit_c, credit=None if amount_c else credit_c, has_header=True)
    # Headerless: find the date column, then the first numeric column (amount), then the longest text column.
    sample = df.head(50)
    date_c = max(cols, key=lambda c: _looks_like_date(sample[c]))
    numeric = [c for c in cols if c != date_c and _looks_numeric(sample[c]) > 0.9]
    amount_c = numeric[0] if numeric else cols[1]
    texty = [c for c in cols if c not in (date_c, *numeric)]
    desc_c = max(texty, key=lambda c: sample[c].astype(str).str.len().mean()) if texty else cols[-1]
    return Mapping(date=date_c, description=desc_c, amount=amount_c, has_header=False)


def read_raw(raw: bytes | str, has_header: bool | None = None) -> tuple[pd.DataFrame, bool]:
    text = _read(raw)
    if has_header is None:
        has_header = detect_header(text)
    df = pd.read_csv(io.StringIO(text), header=0 if has_header else None, dtype=str,
                     skip_blank_lines=True, on_bad_lines="skip", index_col=False)
    df = df.dropna(how="all")
    if not has_header:
        df.columns = [f"col{i + 1}" for i in range(df.shape[1])]
    return df, has_header


def parse(raw: bytes | str, account: str = "", source_file: str = "",
          mapping: Mapping | None = None, skip_pending: bool = True) -> tuple[pd.DataFrame, Mapping]:
    df, has_header = read_raw(raw, None if mapping is None else mapping.has_header)
    m = mapping or guess_mapping(df, has_header)
    out = pd.DataFrame()
    out["date"] = pd.to_datetime(df[m.date].astype(str).str.strip(), errors="coerce", dayfirst=m.dayfirst, format="mixed").dt.date
    out["description"] = df[m.description].astype(str).str.strip().str.replace(r"\s+", " ", regex=True)
    if m.amount is not None:
        out["amount"] = _to_amount(df[m.amount])
    else:
        debit = _to_amount(df[m.debit]).fillna(0).abs() if m.debit is not None else 0
        credit = _to_amount(df[m.credit]).fillna(0).abs() if m.credit is not None else 0
        out["amount"] = credit - debit
    out["account"] = account
    out["source_file"] = source_file
    out = out.dropna(subset=["date", "amount"])
    if skip_pending:
        # Card authorisations reappear as normal transactions once they settle, so keeping both double-counts.
        out = out[~out["description"].str.match(PENDING, na=False)]
    out = out.reset_index(drop=True)
    out["hash"] = make_hashes(out)
    return out, m


def make_hashes(df: pd.DataFrame) -> list[str]:
    """Stable id per transaction. Identical rows on the same day get an occurrence counter."""
    seen: dict[str, int] = {}
    hashes = []
    for d, desc, amt, acct in zip(df["date"], df["description"], df["amount"], df["account"]):
        base = f"{d}|{str(desc).lower()}|{float(amt):.2f}|{acct}"
        n = seen.get(base, 0)
        seen[base] = n + 1
        hashes.append(hashlib.sha1(f"{base}|{n}".encode()).hexdigest())
    return hashes
