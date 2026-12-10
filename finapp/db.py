"""SQLite storage. One local file; tables come from ``schema.TABLES``."""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from .schema import TABLES, Table

DEFAULT_DB = Path(os.environ.get("FINAPP_DB", Path(__file__).resolve().parent.parent / "data" / "finance.db"))

_db_path: Path = DEFAULT_DB


def set_db_path(path: str | Path) -> None:
    global _db_path
    _db_path = Path(path)
    init_db()


def db_path() -> Path:
    return _db_path


@contextmanager
def connect():
    _db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(_db_path)
    try:
        yield con
        con.commit()
    finally:
        con.close()


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def init_db() -> None:
    """Create tables and add any columns that are new in the schema."""
    with connect() as con:
        con.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
        for t in TABLES.values():
            cols = ", ".join(f"{_quote(c.name)} {c.sql_type}" for c in t.columns)
            con.execute(f"CREATE TABLE IF NOT EXISTS {_quote(t.name)} (id INTEGER PRIMARY KEY AUTOINCREMENT, {cols})")
            existing = {r[1] for r in con.execute(f"PRAGMA table_info({_quote(t.name)})")}
            for c in t.columns:
                if c.name not in existing:
                    con.execute(f"ALTER TABLE {_quote(t.name)} ADD COLUMN {_quote(c.name)} {c.sql_type}")
            for sql in t.extra_sql:
                con.execute(sql)


def _coerce_out(t: Table, df: pd.DataFrame) -> pd.DataFrame:
    """Convert stored values to Python/pandas types the UI and engine expect."""
    for c in t.columns:
        if c.name not in df.columns:
            df[c.name] = c.default
        if c.kind == "date":
            df[c.name] = pd.to_datetime(df[c.name], errors="coerce").dt.date
            df[c.name] = df[c.name].astype(object).where(df[c.name].notna(), None)
        elif c.kind == "bool":
            df[c.name] = df[c.name].map(lambda v: None if v is None or (isinstance(v, float) and pd.isna(v)) else bool(v)).astype(object)
        elif c.kind in ("number", "money", "percent"):
            df[c.name] = pd.to_numeric(df[c.name], errors="coerce").astype(float)
        elif c.kind == "int":
            df[c.name] = pd.to_numeric(df[c.name], errors="coerce").astype("Int64")
        else:
            df[c.name] = df[c.name].astype(object).where(df[c.name].notna(), None)
    return df


def _coerce_in(value, kind: str):
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if kind == "date":
        if isinstance(value, (date, datetime)):
            return value.isoformat()[:10]
        ts = pd.to_datetime(value, errors="coerce", dayfirst=True)
        return None if pd.isna(ts) else ts.date().isoformat()
    if kind == "bool":
        return int(bool(value))
    if kind in ("number", "money", "percent"):
        return float(value)
    if kind == "int":
        return int(value)
    return str(value)


def load(table: str, include_id: bool = False) -> pd.DataFrame:
    t = TABLES[table]
    with connect() as con:
        df = pd.read_sql_query(f"SELECT * FROM {_quote(table)} ORDER BY id", con)
    df = _coerce_out(t, df)
    cols = (["id"] if include_id else []) + t.column_names
    return df[cols].reset_index(drop=True)


def records(table: str) -> list[dict]:
    """Rows as plain dicts with NaN turned into None (handy for the engine)."""
    df = load(table)
    out = []
    for row in df.to_dict("records"):
        out.append({k: (None if _isnull(v) else v) for k, v in row.items()})
    return out


def _isnull(v) -> bool:
    try:
        return bool(pd.isna(v))
    except (TypeError, ValueError):
        return False


def save(table: str, df: pd.DataFrame) -> int:
    """Replace the whole table with ``df`` (used for the small, user-edited tables)."""
    t = TABLES[table]
    df = df.copy()
    req = [c.name for c in t.columns if c.required]
    for r in req:
        if r in df.columns:
            df = df[df[r].map(lambda v: not _isnull(v) and str(v).strip() != "")]
    rows = []
    for rec in df.to_dict("records"):
        rows.append([_coerce_in(rec.get(c.name, c.default), c.kind) for c in t.columns])
    with connect() as con:
        con.execute(f"DELETE FROM {_quote(table)}")
        if rows:
            cols = ", ".join(_quote(c) for c in t.column_names)
            qs = ", ".join("?" for _ in t.columns)
            con.executemany(f"INSERT INTO {_quote(table)} ({cols}) VALUES ({qs})", rows)
    return len(rows)


def append(table: str, df: pd.DataFrame, ignore_duplicates: bool = True) -> int:
    t = TABLES[table]
    rows = [[_coerce_in(rec.get(c.name), c.kind) for c in t.columns] for rec in df.to_dict("records")]
    if not rows:
        return 0
    cols = ", ".join(_quote(c) for c in t.column_names)
    qs = ", ".join("?" for _ in t.columns)
    verb = "INSERT OR IGNORE" if ignore_duplicates else "INSERT"
    with connect() as con:
        before = con.total_changes
        con.executemany(f"{verb} INTO {_quote(table)} ({cols}) VALUES ({qs})", rows)
        return con.total_changes - before


def update_by_id(table: str, row_id: int, values: dict) -> None:
    t = TABLES[table]
    sets = ", ".join(f"{_quote(k)} = ?" for k in values)
    params = [_coerce_in(v, t.col(k).kind) for k, v in values.items()] + [int(row_id)]
    with connect() as con:
        con.execute(f"UPDATE {_quote(table)} SET {sets} WHERE id = ?", params)


def delete_ids(table: str, ids: list[int]) -> None:
    if not ids:
        return
    with connect() as con:
        con.executemany(f"DELETE FROM {_quote(table)} WHERE id = ?", [(int(i),) for i in ids])


# --- settings (key/value, JSON encoded) ---------------------------------------------

DEFAULT_SETTINGS = {
    "inflation_pct": 3.0,
    "projection_years": 30,
    "index_tax_brackets": False,
    "default_share_yield_pct": 4.0,
    "default_share_franking_pct": 70.0,
    "default_share_growth_pct": 4.5,
    "household_is_family": True,
}


def get_setting(key: str, default=None):
    with connect() as con:
        row = con.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    if row is None:
        return DEFAULT_SETTINGS.get(key, default)
    return json.loads(row[0])


def set_setting(key: str, value) -> None:
    with connect() as con:
        con.execute("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, json.dumps(value)))


def all_settings() -> dict:
    out = dict(DEFAULT_SETTINGS)
    with connect() as con:
        for k, v in con.execute("SELECT key, value FROM settings"):
            out[k] = json.loads(v)
    return out


def is_empty() -> bool:
    with connect() as con:
        return con.execute("SELECT COUNT(*) FROM people").fetchone()[0] == 0


def clear_all(keep_transactions: bool = False, keep_settings: bool = True) -> None:
    """Delete all user data. Categories come back as defaults on next start."""
    with connect() as con:
        for name in TABLES:
            if keep_transactions and name in ("transactions", "categories", "category_rules"):
                continue
            con.execute(f"DELETE FROM {_quote(name)}")
        if keep_settings:
            con.execute("DELETE FROM settings WHERE key = 'active_plan'")
        else:
            con.execute("DELETE FROM settings")


def export_json() -> str:
    """Whole database as JSON, for backups."""
    data = {"settings": all_settings()}
    for name in TABLES:
        df = load(name)
        data[name] = json.loads(df.to_json(orient="records", date_format="iso"))
    return json.dumps(data, indent=1, default=str)


def import_json(text: str) -> None:
    data = json.loads(text)
    for name in TABLES:
        if name in data:
            df = pd.DataFrame(data[name])
            if name == "transactions":
                with connect() as con:
                    con.execute("DELETE FROM transactions")
                append(name, df)
            else:
                save(name, df)
    for k, v in data.get("settings", {}).items():
        set_setting(k, v)
