# Istanbul water: dams, rain, consumption and outages

Istanbul's municipality publishes its water data as open data, but the files are messy: two date formats in one
column, a unit that changes from one row to the next, dam names spelled differently in every file, a `?` in place of
every Turkish letter, and a third of the outage rows are exact duplicates. This project takes those files, cleans
them step by step in code, stores the result in a database and shows it in a web dashboard.

The question the dashboard answers: **what empties Istanbul's reservoirs, the lack of rain or the water we use?**

```
data/raw/ (8 messy files)  ->  cleaning.py  ->  SQLite + Parquet  ->  Streamlit dashboard
                                   |
                                   +->  CLEANING_REPORT.md (every problem and its fix)
```

## Run it

Tested on Python 3.14 on Windows.

```
pip install -r requirements.txt
python pipeline.py
streamlit run dashboard.py
```

`pipeline.py` reads `data/raw/`, cleans it, and creates `data/water.db` (SQLite), `data/parquet/` and
`CLEANING_REPORT.md`. The database and the Parquet files are generated, so they are not in the repository: run
`pipeline.py` once before the dashboard or `query_parquet.py`.

```
python pipeline.py --help
python query_parquet.py --dam omerli --from 2020-01-01 --to 2020-12-31
python -m unittest discover -s tests -v
```

Options of `pipeline.py`: `--db`, `--parquet` and `--report` change where the outputs go; they must stay inside this
folder. If a raw file is missing the program prints which one and exits with code 2.

## What is in the repository

| Path | What it does |
|---|---|
| `cleaning.py` | All cleaning steps (vectorized pandas, no row loops). Each step writes what the problem was, what it would have broken, the fix and the number of rows it touched. `run_all()` returns the clean tables. |
| `db.py` | The SQLite schema (primary keys, foreign keys, checks, indexes) and the code that loads the tables. |
| `pipeline.py` | The command line entry point: clean, write the database, write the Parquet files, write `CLEANING_REPORT.md`. |
| `dashboard.py` | The Streamlit dashboard, six pages. It only reads `data/water.db`. |
| `query_parquet.py` | Bonus: reads one dam and two columns from `occupancy.parquet` without loading the rest. |
| `CLEANING_REPORT.md` | Generated report: every problem found, its effect, the fix, the nuance, the checks and the quarantine. |
| `tests/test_cleaning.py` | 20 `unittest` tests. |
| `contributions/` | One file per team member: what each one did. |
| `data/raw/` | The eight raw files, unchanged, from data.ibb.gov.tr (below). |
| `requirements.txt` | Python packages. |

### Raw data (`data/raw/`)

| File | Content | Dataset on data.ibb.gov.tr |
|---|---|---|
| `dams_daily_occupancy.xlsx` | daily occupancy of 10 dams, 2000-2024 | istanbul-barajlari-gunluk-doluluk-oranlari |
| `dams_general_occupancy.csv` | Istanbul-wide occupancy and stored water, 2005-2021 | istanbul-dam-occupany-rates-data |
| `dams_rain_consumption.xlsx` | rain per dam and daily city consumption, 2011-2024 | istanbul-barajlarina-dusen-gunluk-toplam-yagis-miktari |
| `dams_max_volumes.xlsx` | maximum volume of each dam | istanbul-barajlari-maksimum-biriktirme-hacimleri |
| `dams_locations.kml` | dam locations | istanbul-barajlari-konum-bilgileri |
| `water_supply_monthly.xlsx` | clean water supplied per month | istanbul-a-verilen-temiz-su-miktarlari |
| `outages_2022_2023.xlsx`, `outages_2023_2024.xlsx` | water outages, 25,646 rows | istanbul-da-meydana-gelen-su-kesintileri |

Dataset address: `https://data.ibb.gov.tr/dataset/<name from the last column>`.

## Cleaning

29 steps, listed one by one with their numbers in [CLEANING_REPORT.md](CLEANING_REPORT.md). The decisions that
needed judgement rather than a function call:

* **Zero or missing?** A dam at 0% for weeks (Alibey, in four different summers) is real, so it is kept. A single 0
  between two normal readings is a glitch, so it becomes missing. A day with no reading stays missing: it is not 0.
* **Constant readings** (the same value for 60+ days) could be a stuck sensor or a reservoir at its lowest level.
  They are flagged, not deleted, and the report measures how much the system average would change if they were removed.
* **Conflicting duplicates** (19 Apr 2020 appears twice in the CSV with 80.79% and 70.03%) are quarantined, not
  resolved by "keep the first". The per-dam file shows 70.03%.
* **Rows we cannot fix without guessing** (outages with no end time, a row where all ten dams jump together and
  return the next day) go to the `quarantine` table with the reason. For the outages the code asserts that raw rows = kept +
  removed + quarantined.
* **Two sources for one number**: the CSV and the capacity-weighted average of the ten dams agree to a median of
  0.003 percentage points over 5,936 days.

Not cleaned, and assumed: rain has no unit in the file (taken as mm per day); Istrancalar has no location of its own in
the KML, so its map point is the mean of five small dams; free-text outage fields are not normalised; the ten dams are
not Istanbul's only water source, so occupancy is not the number of days of water left.

## Database (`data/water.db`)

`dam` (10 rows) is referenced by `occupancy` and `rain` through a foreign key. The other tables are `system_daily`
(one row per day: weighted occupancy, coverage, CSV occupancy, consumption, rain), `supply`, `outage`, `quarantine`,
`cleaning_log` and `check_result`.

## Dashboard pages

Reservoirs (occupancy over time, each dam, map), Rain (30-day rain against the 30-day change in occupancy), Consumption
(median and mean per year, supply), Outages (filters by district and period, duration, causes, pipe diameter), Data
quality (readings per dam, the two-source check, quarantine) and Pipeline (raw samples, every cleaning step, the tables,
the Parquet file). The figures in the sentences under the charts (medians, percentages, dates) are computed from the
data when the page loads.

## Team

| Name | Student ID | GitHub |
|---|---|---|
| Abed Alazez Al Mohamad | 2309116389 | abedalazezalmohamad |
| Ahmed Altaha | 2409115853 | Ahmedaltaha |
| Abdulsalam Badr Abdulsalam Mansour | 2409115802 | absimansor34-sketch |

See the `contributions/` folder for each member's part.
