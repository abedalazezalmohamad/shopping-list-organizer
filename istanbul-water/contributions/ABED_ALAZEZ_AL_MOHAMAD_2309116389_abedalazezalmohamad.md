# Abed Alazez Al Mohamad - 2309116389

**Role:** Data Cleaning & Pipeline

## My Part

### Code: Cleaning (`cleaning.py`)
*   The 29 cleaning steps. Each one is logged with the problem, what it would break, the fix, the nuance and the number of rows it touched (`Log.step`). Rows that cannot be fixed without guessing go to quarantine (`Log.hold`).
*   Dates and units: the block of text dates (`1.4.2023`) is parsed with an explicit day.month.year format, percentage rows are divided by 100, floating-point noise above 100% is clipped.
*   Zeros and constant readings: `_run_length()` measures each run of equal values. A run of zeros of 7+ days is kept as real; a shorter run between real readings becomes missing; and readings that stay constant for 60+ days are flagged (not deleted) with a sensitivity check of how much they change the system average.
*   Checks between two sources: the whole-row spike on 25 Dec 2007 and the conflicting duplicate date on 19 Apr 2020 are quarantined.
*   Keys: `fold()`, `dam_key()` and the KML `?` regular expression; every merge uses `validate=` and `indicator=True`.
*   Supply and outages: the x1000 unit change proven by a ratio test, the misleading `DAKIKA_FARK` column, `explode` of neighbourhood lists, and the reconciliation `assert` (raw rows = copies + quarantined + overlap + kept).

### Code: Database and pipeline (`db.py`, `pipeline.py`)
*   The SQLite schema with primary keys, foreign keys, `CHECK` constraints and indexes, and the code that loads the tables.
*   `pipeline.py`: the `argparse` command that runs the cleaning and writes the database, the Parquet files and `CLEANING_REPORT.md`. A missing raw file or a path outside the project gives a message and exit code 2, never a traceback.

### Data and setup
*   `data/raw/`: the eight raw files from data.ibb.gov.tr, `requirements.txt` and `.gitignore`.

### Presentation
*   Slides 1-6: the introduction and the first four cleaning steps.

## Topics I Worked With
Vectorized pandas (`groupby`, `shift`, `cumsum`, `melt`, `explode`, `merge` with `validate`), `to_datetime(format=)`, quarantine and reconciliation asserts, SQLite constraints, `argparse`, Parquet.
