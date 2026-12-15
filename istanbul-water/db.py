"""SQLite schema and loading. Foreign keys tie every daily fact to one of the 10 dams."""
import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE dam (
    dam_key TEXT PRIMARY KEY, name TEXT NOT NULL,
    max_volume_m3 INTEGER NOT NULL CHECK (max_volume_m3 > 0),
    service_year INTEGER, lon REAL, lat REAL, location_basis TEXT);
CREATE TABLE occupancy (
    date TEXT NOT NULL, dam_key TEXT NOT NULL REFERENCES dam (dam_key),
    occupancy REAL CHECK (occupancy BETWEEN 0 AND 1), flag TEXT,
    PRIMARY KEY (date, dam_key));
CREATE TABLE rain (
    date TEXT NOT NULL, dam_key TEXT NOT NULL REFERENCES dam (dam_key),
    rain_mm REAL CHECK (rain_mm >= 0), PRIMARY KEY (date, dam_key));
CREATE TABLE system_daily (
    date TEXT PRIMARY KEY, occupancy REAL, coverage REAL, general_occupancy REAL,
    consumption_m3 REAL, rain_mm REAL);
CREATE TABLE supply (month TEXT PRIMARY KEY, supply_m3 REAL, flag TEXT);
CREATE TABLE outage (
    fault_id TEXT NOT NULL, district TEXT NOT NULL, neighborhood TEXT, cause TEXT,
    diameter_mm REAL, unit TEXT, start TEXT NOT NULL, end TEXT NOT NULL,
    duration_min REAL CHECK (duration_min >= 0), source TEXT);
CREATE INDEX outage_district ON outage (district);
CREATE INDEX outage_fault ON outage (fault_id);
CREATE TABLE quarantine (dataset TEXT, reason TEXT, detail TEXT);
CREATE TABLE cleaning_log (
    no INTEGER PRIMARY KEY, dataset TEXT, name TEXT, affected INTEGER,
    problem TEXT, effect TEXT, fix TEXT, nuance TEXT);
CREATE TABLE check_result (name TEXT PRIMARY KEY, value TEXT);
"""

DATE_COLUMNS = {"occupancy": ["date"], "rain": ["date"], "system_daily": ["date"], "supply": ["month"]}


def write_db(tables, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA foreign_keys = ON")
        con.executescript(SCHEMA)
        for name in ("dam", "occupancy", "rain", "system_daily", "supply", "outage", "quarantine"):
            df = tables[name].copy()
            for col in DATE_COLUMNS.get(name, []):
                df[col] = df[col].dt.strftime("%Y-%m-%d")
            if name == "outage":
                for col in ("start", "end"):
                    df[col] = df[col].dt.strftime("%Y-%m-%d %H:%M:%S")
            df.to_sql(name, con, if_exists="append", index=False)
        tables["log"].to_sql("cleaning_log", con, if_exists="append", index=False)
        con.executemany("INSERT INTO check_result VALUES (?, ?)",
                        [(k, json.dumps(v, ensure_ascii=False)) for k, v in tables["checks"].items()])
        con.commit()
    finally:
        con.close()
