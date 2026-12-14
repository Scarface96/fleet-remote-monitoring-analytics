"""Load the CSV files into SQLite and run the SQL files in sql/."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = ROOT / "sql"


def load_tables(data_dir: Path) -> dict[str, pd.DataFrame]:
    machines = pd.read_csv(data_dir / "machines.csv")
    tele = pd.read_csv(data_dir / "telemetry.csv.gz", parse_dates=["ts"])
    fails = pd.read_csv(data_dir / "failures.csv", parse_dates=["failed_at", "restored_at"])
    return {"machines": machines, "telemetry": tele, "failures": fails}


def connect(tables: dict[str, pd.DataFrame]) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    for name, df in tables.items():
        out = df.copy()
        for col in out.select_dtypes(include="datetime").columns:
            out[col] = out[col].dt.strftime("%Y-%m-%d %H:%M:%S")
        out.to_sql(name, con, index=False)
    con.execute("CREATE INDEX ix_tele ON telemetry(machine_id, ts)")
    return con


def run_sql(con: sqlite3.Connection, filename: str) -> pd.DataFrame:
    query = (SQL_DIR / filename).read_text()
    return pd.read_sql_query(query, con)
