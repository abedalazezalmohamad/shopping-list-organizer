"""Bonus: read only the columns and rows we need from the Parquet files written by pipeline.py.

    python query_parquet.py --dam omerli --from 2020-01-01 --to 2020-12-31
"""
import argparse
import sys
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

PARQUET = Path(__file__).parent / "data" / "parquet" / "occupancy.parquet"


def main(argv=None):
    p = argparse.ArgumentParser(description="Read one dam and one period from occupancy.parquet.")
    p.add_argument("--dam", default="omerli", help="dam key, e.g. omerli, terkos, alibey (default: omerli)")
    p.add_argument("--from", dest="start", default="2020-01-01", help="first day, YYYY-MM-DD")
    p.add_argument("--to", dest="end", default="2020-12-31", help="last day, YYYY-MM-DD")
    a = p.parse_args(argv)
    try:  # strict format: pd.Timestamp("31-01-2020") would be accepted and guessed
        start, end = (pd.to_datetime(d, format="%Y-%m-%d") for d in (a.start, a.end))
    except ValueError:
        p.error("dates must look like 2020-01-31 (year-month-day)")
    if start > end:
        p.error("--from must not be after --to")
    if not PARQUET.exists():
        print(f"{PARQUET.name} not found. Run `python pipeline.py` first.")
        return 2
    meta = pq.ParquetFile(PARQUET).metadata
    df = pd.read_parquet(PARQUET, columns=["date", "occupancy"],
                         filters=[("dam_key", "==", a.dam), ("date", ">=", start), ("date", "<=", end)])
    if df.empty:
        print(f"No rows for dam '{a.dam}' between {a.start} and {a.end}.")
        return 1
    print(df.describe().loc[["count", "min", "max"]].to_string())
    print(f"\nLoaded {len(df):,} of {meta.num_rows:,} rows and 2 of {meta.num_columns} columns "
          f"(the file has {meta.num_row_groups} row groups, one per dam).")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(130)
