"""Build the KPI marts with DuckDB: the SQL is in marts.sql, this only registers inputs.

    python -m hub.marts --run run          # after hub.run_all

Inputs: ``<run>/gold/published`` (or ``--gold``) and ``<run>/features``.
Output: ``<run>/marts.duckdb`` plus one CSV per mart in ``<run>/marts``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb
import pandas as pd

SQL = Path(__file__).with_name("marts.sql")
MARTS = ["mart_fulfilment_monthly", "mart_dealer_performance", "mart_lost_sales_parts", "mart_abc_xyz",
         "mart_order_plan", "mart_fleet_by_age", "mart_quality"]


def _gold(folder: Path, name: str) -> pd.DataFrame:
    for ext, reader in ((".parquet", pd.read_parquet), (".csv", pd.read_csv)):
        p = folder / f"{name}{ext}"
        if p.exists():
            return reader(p)
    raise FileNotFoundError(f"{name} not found in {folder}")


def _optional(folder: Path, name: str, columns: list[str]) -> pd.DataFrame:
    try:
        return _gold(folder, name)
    except FileNotFoundError:
        return pd.DataFrame({c: pd.Series(dtype="object") for c in columns})


def build(gold: Path, features: Path, db_path: Path | str = ":memory:") -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(db_path))
    inputs = {
        "orders": _gold(gold, "gld_mc_spareparts_orders"),
        "stock": _gold(gold, "gld_stock_position"),
        "dealers": _optional(gold, "dealers", ["Dealer_Code", "Dealer_Name", "Province", "Type"]),
        "forecast": pd.read_csv(features / "feat_forecast.csv"),
        "segments": pd.read_csv(features / "feat_abc_xyz_fsn.csv"),
        "part_types": pd.read_csv(features / "feat_part_type.csv"),
        "buffers": pd.read_csv(features / "feat_buffers.csv"),
        "order_proposal": pd.read_csv(features / "feat_order_proposal.csv"),
        "uio": pd.read_csv(features / "feat_uio_by_age.csv"),
    }
    q = features / "quality_report.json"
    inputs["quality"] = pd.DataFrame(json.loads(q.read_text())["checks"]) if q.exists() else pd.DataFrame(
        columns=["table", "check", "severity", "passed", "failed_rows", "total_rows"])
    for name, df in inputs.items():
        con.register(f"{name}_df", df)
        con.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM {name}_df")
    con.execute(SQL.read_text())
    return con


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=Path("run"))
    parser.add_argument("--gold", type=Path)
    args = parser.parse_args(argv)
    gold = args.gold or args.run / "gold" / "published"
    con = build(gold, args.run / "features", args.run / "marts.duckdb")
    out = args.run / "marts"
    out.mkdir(exist_ok=True)
    for m in MARTS:
        df = con.execute(f"SELECT * FROM {m}").df()
        df.to_csv(out / f"{m}.csv", index=False)
        print(f"{m}: {len(df)} rows")


if __name__ == "__main__":
    main()
