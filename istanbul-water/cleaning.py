"""Cleaning steps for the Istanbul dam / water data.

Every step is vectorized pandas (no row loops) and writes one entry to `Log`
(what the problem was, what it would have broken, how it was fixed, how many
rows it touched). The log becomes CLEANING_REPORT.md and the `cleaning_log` table.
"""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pandas as pd

RAW = Path(__file__).parent / "data" / "raw"

DAMS = {"omerli": "Ömerli", "darlik": "Darlık", "elmali": "Elmalı", "terkos": "Terkos",
        "alibey": "Alibey", "buyukcekmece": "Büyükçekmece", "sazlidere": "Sazlıdere",
        "kazandere": "Kazandere", "pabucdere": "Pabuçdere", "istrancalar": "Istrancalar"}
ALIASES = {"bcekmece": "buyukcekmece", "papucdere": "pabucdere", "istirancalar": "istrancalar"}
# The KML has no "Istrancalar" feature: the group is these five small dams.
ISTRANCA_MEMBERS = ["CESMEBASI(DUZDERE)", "BUYUKDERE(CILINGOZDERE)", "ELMALIDERE",
                    "KUZULUDERE", "SULTANBAHCEDERE(BAHCIVANDERE)"]
TR = str.maketrans("ıİçÇşŞğĞüÜöÖ", "iiccssgguuoo")
MONTHS = {"Ocak": 1, "Şubat": 2, "Mart": 3, "Nisan": 4, "Mayıs": 5, "Haziran": 6,
          "Temmuz": 7, "Ağustos": 8, "Eylül": 9, "Ekim": 10, "Kasım": 11, "Aralık": 12}
STUCK_DAYS = 60      # identical reading (not 0%, not full) this long gets flagged, not deleted
ZERO_RUN_DAYS = 7    # zero shorter than this, between real readings = glitch
DT_FORMAT = "%d/%m/%Y %H:%M:%S"


class Log:
    def __init__(self):
        self.steps, self.held, self.checks = [], [], {}

    def step(self, dataset, name, affected, problem, effect, fix, nuance=""):
        self.steps.append(dict(no=len(self.steps) + 1, dataset=dataset, name=name,
                               affected=int(affected), problem=problem, effect=effect,
                               fix=fix, nuance=nuance))

    def hold(self, dataset, reason, df):
        """Quarantine: rows we cannot fix without guessing are kept, with the reason."""
        if len(df):
            detail = df.to_json(orient="records", lines=True, force_ascii=False,
                                date_format="iso").splitlines()
            self.held.append(pd.DataFrame({"dataset": dataset, "reason": reason, "detail": detail}))


def fold(s):
    """Turkish text -> ascii lowercase letters only ('B.çekmece' -> 'bcekmece')."""
    return s.astype("string").str.translate(TR).str.lower().str.replace(r"[^a-z]", "", regex=True)


def dam_key(names):
    return fold(names).replace(ALIASES)


def _drop_empty_columns(df):
    return df.loc[:, ~df.columns.astype(str).str.startswith("Unnamed")]


def _run_length(s, by):
    """Length of the run of identical consecutive values each row belongs to, per group."""
    new = s.ne(s.groupby(by).shift())
    run_id = new.groupby(by).cumsum()
    return s.groupby([by, run_id]).transform("size")


# ---------------------------------------------------------------- dam list + map
def _kml_regex(name):
    # the KML lost every Turkish letter as '?': let '?' match any one character
    return "".join("." if ch == "?" else re.escape(ch) for ch in name.upper())


def _read_kml():
    ns = "{http://www.opengis.net/kml/2.2}"
    rows = []
    for pm in ET.parse(RAW / "dams_locations.kml").getroot().iter(ns + "Placemark"):
        d = {sd.get("name"): sd.text for sd in pm.iter(ns + "SimpleData")}
        xy = np.array([c.split(",")[:2] for c in pm.find(f".//{ns}coordinates").text.split()], float)
        rows.append({"kml_name": d["baraj_adi"], "service": d.get("hizmete_gi"),
                     "lon": xy[:, 0].mean(), "lat": xy[:, 1].mean()})
    return pd.DataFrame(rows)


def clean_dams(log):
    vol = pd.read_excel(RAW / "dams_max_volumes.xlsx").set_axis(["name", "max_volume_m3"], axis=1)
    vol["dam_key"] = dam_key(vol["name"])
    total = vol.loc[vol["dam_key"] == "toplam", "max_volume_m3"]
    vol = vol.loc[vol["dam_key"] != "toplam"]
    assert int(total.iloc[0]) == int(vol["max_volume_m3"].sum()), "Toplam row does not match the dams"
    log.step("dams", "drop the 'Toplam' row", 1,
             "The capacity table ends with a total row ('Toplam') mixed in with the dams.",
             "Summing the column, or joining by name, counts the total as an 11th dam and doubles every sum.",
             "Checked that it equals the sum of the 10 dams (868,683,000 m³), then removed it.",
             "The total row is useful as a check, not as data.")
    renamed = (vol["name"] != vol["dam_key"].map(DAMS)).sum()
    log.step("dams", "one key per dam across files", renamed,
             "Dam names are spelled differently in each file (Büyükçekmece / B.çekmece, Pabuçdere / "
             "Papuçdere, Istrancalar / ıstırancalar, Darlık / Darlik).",
             "A merge on the name silently drops those dams or fails to match them.",
             "`dam_key()` folds Turkish letters to ascii, removes punctuation and applies 3 aliases; "
             "every file is joined by this key, and the merges use `validate=` to prove one-to-one / many-to-one.",
             "The count shown is the names in the capacity file that differ from our spelling.")

    kml = _read_kml()
    ascii_names = {k: v.translate(TR).upper() for k, v in DAMS.items()}

    def which(name):
        rx = re.compile(_kml_regex(name))
        hit = [k for k, a in ascii_names.items() if rx.fullmatch(a)]
        if any(rx.fullmatch(m) for m in ISTRANCA_MEMBERS):
            hit.append("istrancalar")
        return hit[0] if len(hit) == 1 else None

    kml["dam_key"] = kml["kml_name"].map(which)
    matched = kml.dropna(subset=["dam_key"]).copy()
    matched["service_year"] = pd.to_numeric(matched["service"].str.extract(r"(\d{4})")[0])
    loc = matched.groupby("dam_key").agg(lon=("lon", "mean"), lat=("lat", "mean"),
                                         service_year=("service_year", "min"),
                                         parts=("kml_name", "size")).reset_index()
    loc["location_basis"] = np.where(loc["parts"] > 1, "mean of 5 small dams (assumed group)", "KML polygon centre")
    dam = vol[["dam_key", "max_volume_m3"]].merge(loc.drop(columns="parts"), on="dam_key",
                                                  how="left", validate="one_to_one")
    dam["name"] = dam["dam_key"].map(DAMS)
    assert set(dam["dam_key"]) == set(DAMS), "dam list does not match the 10 dams"
    log.step("dams", "KML names destroyed ('?')", int((kml["kml_name"].str.contains(r"\?")).sum()),
             "In the dam-location KML every Turkish letter was replaced by '?' (e.g. '?MERL?', 'PABU?DERE').",
             "The original letters cannot be recovered, so the names cannot be joined to the other files.",
             "Each '?' is treated as 'any one character' in a regular expression and matched against the known "
             "dam names; the 26 KML features give 10 dams (Istrancalar = 5 small dams, an assumption).",
             "A '?' pattern could match two dams: the code accepts a feature only if exactly one dam matches.")
    return dam


# ---------------------------------------------------------------- daily occupancy
def clean_occupancy(log):
    raw = _drop_empty_columns(pd.read_excel(RAW / "dams_daily_occupancy.xlsx"))
    log.step("occupancy", "empty trailing column", 1,
             "The sheet has an unnamed empty 12th column.", "It becomes an extra all-NaN 'dam'.",
             "Dropped every `Unnamed:` column.")
    t = raw["Tarih"]
    is_text = t.astype(str).str.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{4}")
    date = pd.to_datetime(t.where(~is_text), errors="coerce").fillna(
        pd.to_datetime(t.where(is_text), format="%d.%m.%Y", errors="coerce"))
    assert date.notna().all(), "unparsed dates"
    log.step("occupancy", "two date formats in one column", is_text.sum(),
             f"{int((~is_text).sum()):,} dates are real Excel dates, {int(is_text.sum())} (one block, 1 April to 8 August 2023) are text like '1.4.2023'.",
             "`pd.to_datetime` on the whole column raises no error and gives no NaT: it guesses month-first, so "
             "'1.4.2023' (1 April) becomes 4 January 2023 and '2.4.2023' becomes 4 February. The text days land in the "
             "wrong months, on top of real rows.",
             "Text rows are matched with a regex and parsed with the explicit day.month.year format; "
             "the rest are parsed as dates.",
             "The dangerous failure is the silent one: wrong dates look valid. The explicit format removes the guess.")
    dams = raw.columns.drop("Tarih")
    vals = raw[dams].apply(pd.to_numeric, errors="coerce")
    vals.columns = dam_key(pd.Series(dams)).to_numpy()
    assert set(vals.columns) == set(DAMS)
    pct = vals.max(axis=1) > 1.5
    vals = vals.where(~pct, vals / 100)
    log.step("occupancy", "fractions mixed with percentages", pct.sum(),
             "For the same block (1 April to 8 August 2023) occupancy is a percentage (60.65); before and after it is a fraction (0.65).",
             "Percentages read as fractions give 6,000% full; plots and weighted averages are ruined.",
             "A row whose largest value exceeds 1.5 is a percentage row and is divided by 100.",
             "The rows are detected by their values, not by the date: the test also confirms they are the same 130 rows."
             if bool((pct == is_text).all()) else "WARNING: percentage rows differ from text-date rows.")
    noise = ((vals > 1) & (vals <= 1 + 1e-9)).sum().sum()
    over = vals > 1 + 1e-9
    log.hold("occupancy", "occupancy above 100%", vals.assign(date=date)[over.any(axis=1)])
    vals = vals.mask(over).clip(upper=1)
    log.step("occupancy", "floating-point noise above 100%", noise,
             "A full dam is stored as 1.0000000000000024 (Sazlıdere, Pabuçdere).",
             "Occupancy above 100% fails range checks and misleads a reader.",
             "Values within 1e-9 above 1 are clipped to 1; anything larger would be quarantined (none).")
    long = vals.assign(date=date).melt(id_vars="date", var_name="dam_key", value_name="occupancy")
    dup = long.duplicated(["date", "dam_key"]).sum()
    assert dup == 0, "duplicate dates"
    full = pd.MultiIndex.from_product([pd.date_range(date.min(), date.max()), list(DAMS)], names=["date", "dam_key"])
    long = long.set_index(["date", "dam_key"]).reindex(full).sort_index().reset_index()
    log.checks["occupancy_calendar_days_missing"] = int(long["occupancy"].isna().groupby(long["date"]).all().sum())
    long["flag"] = None
    prev, nxt = long.groupby("dam_key")["occupancy"].shift(1), long.groupby("dam_key")["occupancy"].shift(-1)
    up = (long["occupancy"] - prev > 0.10) & (long["occupancy"] - nxt > 0.10)
    down = (long["occupancy"] - prev < -0.10) & (long["occupancy"] - nxt < -0.10)
    spike_day = (up | down).groupby(long["date"]).transform("sum") >= 5
    log.hold("occupancy", "whole row jumps and returns (5+ dams)", long[spike_day])
    long.loc[spike_day, ["occupancy", "flag"]] = [np.nan, "spike row"]
    log.step("occupancy", "a whole row of impossible values", spike_day.sum(),
             "On 25 Dec 2007 all ten dams jump together and return the next day (Kazandere 1.5% -> 88% -> 1.6%, "
             "Ömerli 12% -> 70% -> 12%).",
             "The system average shows 59.6% for one day instead of 25.7%: a fake flood in the middle of the 2007 drought.",
             "If 5 or more dams differ by more than 10 points from both neighbouring days in the same direction, "
             "the day is set to NaN and quarantined.",
             "Found by comparing with the Istanbul-wide CSV, which stays at 25.7%. A real storm rises over several "
             "days (7-8 Jan 2020), so it is not touched.")
    runs = _run_length(long["occupancy"], long["dam_key"])
    occ = long["occupancy"]
    constant = (runs >= STUCK_DAYS) & occ.between(0.001, 0.999)   # 0% and full (spillway) plateaus are real
    glitch = occ.eq(0) & (runs < ZERO_RUN_DAYS)
    long.loc[constant, "flag"] = f"constant {STUCK_DAYS}+ days"
    long.loc[glitch, "flag"] = "isolated zero"
    long.loc[glitch, "occupancy"] = np.nan
    log.step("occupancy", "constant readings: flagged, not removed", constant.sum(),
             f"Elmalı reads exactly 0.0052 for 301 days (2017), Kazandere 0.0575 for 137 days and Pabuçdere 0.0667 for "
             f"155 days (2007), Istrancalar 0.9966 for 525 days: the same value for {STUCK_DAYS}+ days.",
             "If it is a frozen sensor it hides the real level; if it is the reservoir's minimum (dead storage) "
             "it is a real reading, and deleting it would delete the driest days and push every average up.",
             f"Runs of >= {STUCK_DAYS} identical readings (not 0% and not 100%) get the flag 'constant {STUCK_DAYS}+ days'. "
             "The values are kept; the dashboard reports how much the system average changes without them.",
             "The data cannot tell a stuck sensor from a floor. We measured the effect instead of guessing: see the "
             "sensitivity check in the report.")
    zero_kept = int((occ.eq(0) & ~glitch).sum())
    log.step("occupancy", "zero is a measurement, not a gap", zero_kept,
             "Alibey reads 0 on 210 days, in four unbroken blocks between July and November (2000, 2005, 2007, 2008).",
             "Treating them as missing would remove the driest days from every statistic; treating them as a "
             "bug would make the dam look better than it was.",
             "Zeros that belong to a run of 7+ days are kept as real (empty reservoir). The KML says Alibey "
             "entered service in 1972, and each block ends in October-November, probably the first autumn rains.",
             f"{int(glitch.sum())} isolated zero day(s) between real readings are glitches: set to NaN and flagged.")
    return long


def clean_general_occupancy(log):
    g = pd.read_csv(RAW / "dams_general_occupancy.csv", parse_dates=["DATE"])
    g.columns = ["date", "general_pct", "reserved_million_m3"]
    d = g.duplicated("date", keep=False)
    conflict = d & g.groupby("date")["general_pct"].transform("nunique").gt(1)
    log.hold("general occupancy", "same date, two different values", g[conflict])
    g = g.loc[~conflict].drop_duplicates("date", keep="first")
    g["general_occupancy"] = g["general_pct"] / 100
    log.step("general occupancy", "repeated dates", int(d.sum()),
             "Two dates appear twice in the Istanbul-wide occupancy CSV: 7 Jan 2021 with identical rows, "
             "19 Apr 2020 with two different values (80.79% and 70.03%).",
             "A join on date duplicates every other table's row for that day; and 'keep the first' would keep 80.79%, "
             "which is wrong.",
             "An identical pair keeps one row. A conflicting pair is quarantined, both rows, and the day has no value "
             "in this source.",
             "The per-dam sheet gives 70.03% for 19 Apr 2020, so the second row was right; we saw that only because we "
             "compared the two sources. Picking by position (first / last) would have been a guess.")
    log.step("general occupancy", "percent to fraction", len(g),
             "This CSV stores occupancy as a percentage (44.62); the per-dam sheet stores fractions.",
             "The two sources cannot be compared or merged.",
             "Divided by 100. Unit of reserved water (388) is million m³: 44.62% x 868.7 M m³ = 387.6.")
    return g[["date", "general_occupancy", "reserved_million_m3"]]


# ---------------------------------------------------------------- rain + consumption
def clean_climate(log):
    raw = _drop_empty_columns(pd.read_excel(RAW / "dams_rain_consumption.xlsx"))
    cons_col = [c for c in raw.columns if "tüketim" in str(c)][0]
    rain_cols = raw.columns.drop(["Tarih", cons_col])
    rain = raw[rain_cols].copy()
    rain.columns = dam_key(pd.Series(rain_cols)).to_numpy()
    assert set(rain.columns) == set(DAMS)
    long = rain.assign(date=pd.to_datetime(raw["Tarih"])).melt("date", var_name="dam_key", value_name="rain_mm")
    consumption = pd.DataFrame({"date": pd.to_datetime(raw["Tarih"]),
                                "consumption_m3": pd.to_numeric(raw[cons_col], errors="coerce")})
    log.step("rain + consumption", "wide to long, one key per dam", len(rain_cols),
             "Ten dam columns with a different spelling from the occupancy sheet (Darlik, B.çekmece, ıstırancalar), "
             "plus an empty column and the city consumption in the same table.",
             "Rain per dam cannot be joined to occupancy per dam, and one table holds two different grains.",
             "Rain melted to (date, dam, rain_mm) with the shared dam key; consumption kept as one row per day.",
             "The sheet gives no unit for rain; mm per day is assumed (max 178 mm, plausible for one day).")
    med = consumption["consumption_m3"].rolling(31, center=True, min_periods=15).median()
    log.checks["consumption_days_35pct_from_median"] = int(((consumption["consumption_m3"] - med).abs() > 0.35 * med).sum())
    log.checks["consumption_missing_days"] = int(consumption["consumption_m3"].isna().sum())
    return long, consumption


# ---------------------------------------------------------------- monthly supply
def clean_supply(log):
    path = RAW / "water_supply_monthly.xlsx"
    with pd.ExcelFile(path) as book:   # the last sheet holds the data; the first two are metadata
        wide = book.parse(book.sheet_names[-1])
    log.step("supply", "metadata sheets inside the workbook", 2,
             "The workbook has 3 sheets: Turkish metadata, English metadata, and the data.",
             "Reading the first sheet gives a table of descriptions.",
             "The data sheet is selected by position (last).",
             "The metadata says 2009-2019 but the data runs to 2024: the description is stale.")
    long = wide.melt(id_vars="Ay", var_name="year", value_name="supply")
    long["month"] = long["Ay"].map(MONTHS)
    assert long["month"].notna().all()
    long["month"] = pd.to_datetime(dict(year=long["year"].astype(int), month=long["month"], day=1))
    long = long.drop(columns=["Ay", "year"]).sort_values("month").reset_index(drop=True)
    log.step("supply", "years as columns", wide.shape[1] - 1,
             "One column per year (2009...2024) and Turkish month names as rows.",
             "No date column: it cannot be joined to anything or plotted as a time series.",
             "`melt` to (month, supply) and Turkish month names mapped to a real first-of-month date.")
    by_year = long.groupby(long["month"].dt.year)["supply"].median()
    jump = by_year.loc[2020] / by_year.loc[2019]
    assert jump > 100, "expected a unit change between 2019 and 2020"
    old = long["month"].dt.year <= 2019
    long["supply_m3"] = long["supply"].where(~old, long["supply"] * 1000)
    log.step("supply", "unit changes inside one column", old.sum(),
             f"Monthly supply is ~55,000-85,000 up to 2019 and ~85,000,000 from 2020 (median jump x{jump:,.0f}).",
             "The series shows a 1000-fold jump in January 2020 that never happened.",
             "Values up to 2019 are thousands of m³; they are multiplied by 1000 so everything is in m³. "
             "The factor is only applied after the ratio test (x100 or more) confirms a unit change.",
             "Here the factor is known (1000). For a unit with no conversion factor the value is left missing, not guessed.")
    long["year"], long["m"] = long["month"].dt.year, long["month"].dt.month
    by_month = long.pivot(index="year", columns="m", values="supply_m3")
    ratio = (by_month / ((by_month.shift(1) + by_month.shift(-1)) / 2)).stack()
    odd = ratio[(ratio < 0.75) | (ratio > 1.35)].index
    flagged = pd.MultiIndex.from_frame(long[["year", "m"]]).isin(odd)
    long["flag"] = np.where(flagged, "suspect value", None)
    log.hold("supply", "month far from the same month in the years before and after", long[flagged])
    long.loc[flagged, "supply_m3"] = np.nan
    log.step("supply", "implausible month", flagged.sum(),
             "December 2019 is 51,278 (x1000 = 51 M m³) while December 2018 is 84.7 M m³ and December 2020 is 85.6 M m³.",
             "One month 40% too low creates a fake dip in the annual total.",
             "A month below 75% or above 135% of the average of the same month in the previous and next year "
             "is set to NaN and quarantined (judged against neighbouring years, because supply grows).",
             "Not corrected: nothing in the file says what the right value is.")
    late = long["supply_m3"].isna() & ~flagged
    log.step("supply", "future months are empty, not zero", late.sum(),
             "2024 has only January; February-December are empty cells.",
             "Filling with 0 would show supply collapsing to nothing; averaging the year would use one month.",
             "Left as NaN (not yet published).")
    return long[["month", "supply_m3", "flag"]]


# ---------------------------------------------------------------- water outages
def clean_outages(log):
    f1 = pd.read_excel(RAW / "outages_2022_2023.xlsx")
    f2 = pd.read_excel(RAW / "outages_2023_2024.xlsx", sheet_name=0)
    n_raw = len(f1) + len(f2)
    dup1, dup2 = f1.duplicated(), f2.duplicated()
    log.step("outages", "exact duplicate rows", dup1.sum() + dup2.sum(),
             f"{dup1.sum():,} of the {len(f1):,} rows of the 2022-2023 file are exact copies of another row.",
             "Every duration, district and cause is over-counted by about one third.",
             "`duplicated()` marks later copies of a complete row; the first copy is kept.",
             "Same fault number with a different neighbourhood is NOT a duplicate (see 'one row per neighbourhood').")
    f1, f2 = f1.loc[~dup1], f2.loc[~dup2]
    dur_check = (f1["SAAT_FARK"] * 60 + f1["DAKIKA_FARK"]).sub(
        (pd.to_datetime(f1["BITIS"], format=DT_FORMAT, errors="coerce")
         - pd.to_datetime(f1["BASLANGIC"], format=DT_FORMAT)).dt.total_seconds() / 60).abs().lt(2)
    a = f1.rename(columns={"ARIZA NUMARASI": "fault_id", "ILCE": "district", "MAHALLE": "neighborhood",
                           "ARIZA SEBEP": "cause", "SORUMLU": "unit", "BASLANGIC": "start", "BITIS": "end"})
    a = a.drop(columns=["SAAT_FARK", "DAKIKA_FARK"]).assign(source="2022-2023")
    b = f2.rename(columns={"ILCE": "district", "KESİNTİ SEBEP": "cause", "ARIZA KESİNTİ TARİHİ": "start",
                           "ARIZA BİTİS TARİHİ": "end", "CALISMA YERİ": "work_place", "MAHALLE": "neighborhood"})
    b = b.drop(columns=["work_place"]).assign(source="2023-2024")
    log.step("outages", "two different layouts", len(f2),
             "The 2023-2024 file has other column names, another order, no fault number, no responsible unit, "
             "and an empty second sheet ('SQL').",
             "Stacking the files misaligns every column.",
             "Columns are renamed to one schema before concatenation; the first sheet is selected explicitly.")
    true_min = (pd.to_datetime(f1["BITIS"], format=DT_FORMAT, errors="coerce")
                - pd.to_datetime(f1["BASLANGIC"], format=DT_FORMAT)).dt.total_seconds() / 60
    log.step("outages", "misleading duration columns", len(a),
             "DAKIKA_FARK is the minutes part after the hours (0-59), not the duration in minutes.",
             f"Taking it as minutes makes a 6 h 36 min outage last 36 minutes: its mean is {f1['DAKIKA_FARK'].mean():.1f} "
             f"minutes against a true mean of {true_min.mean():.1f}.",
             "Both columns are dropped; duration is recomputed as end - start.",
             f"Checked: hours x 60 + minutes matches end - start on {dur_check.mean():.1%} of rows, "
             "so the two columns are consistent with each other, just not what the name says.")
    both = pd.concat([a, b], ignore_index=True)
    for c in ("start", "end"):
        parsed = pd.to_datetime(both[c], format=DT_FORMAT, errors="coerce")
        bad_format = parsed.isna() & both[c].notna()
        assert not bad_format.any(), f"{c}: unparsed text"
        both[c] = parsed
    log.step("outages", "text dates", len(both),
             "Start and end are text 'dd/mm/yyyy hh:mm:ss'.", "Cannot subtract or group by month.",
             "`to_datetime` with the explicit format; any non-empty text that fails would stop the pipeline.")
    no_end = both["end"].isna()
    backwards = both["end"] < both["start"]
    log.hold("outages", "no end time", both[no_end])
    log.hold("outages", "end before start", both[backwards])
    log.step("outages", "no end / end before start", no_end.sum() + backwards.sum(),
             f"{no_end.sum()} outages have no end time and {backwards.sum()} end before they start.",
             "The duration is empty or negative; the mean duration is wrong.",
             "Quarantined, not repaired: there is no evidence for the right time.",
             "A missing end is not zero minutes. The fault is probably still open or unrecorded.")
    held_rows = both[no_end | backwards]
    both = both.loc[~(no_end | backwards)].copy()
    both["duration_min"] = (both["end"] - both["start"]).dt.total_seconds() / 60
    key = pd.MultiIndex.from_frame(both[["district", "start", "end"]])
    first = both["source"].eq("2022-2023").to_numpy()
    cross = both["source"].eq("2023-2024") & key.isin(key[first])
    in_window = int((both["source"].eq("2023-2024") & (both["start"] <= both.loc[first, "start"].max())).sum())
    both = both.loc[~cross]
    log.step("outages", "same outage in both files", cross.sum(),
             "The two files overlap in time (18 Feb - 25 May 2023).",
             "An outage present in both is counted twice in that period.",
             "A 2023-2024 row with the same district, start and end as a 2022-2023 row is dropped (the older file "
             "wins: it has the fault number and the responsible unit).",
             f"Only {int(cross.sum())} of the {in_window:,} second-file rows inside the overlap are also in the first "
             "file, so the files are different extracts, not copies. The key has no neighbourhood because the first "
             "file has one row per neighbourhood and the second one row with a list.")
    ids = both["fault_id"].astype("Int64").astype("string")
    missing = ids.isna()
    group = both.loc[missing].groupby(["district", "start", "end", "cause"], sort=False).ngroup()
    ids.loc[missing] = "B" + group.astype(str)
    both["fault_id"] = ids
    n_before = len(both)
    n_lists = int(both["neighborhood"].str.contains(",", na=False).sum())
    both["neighborhood"] = both["neighborhood"].str.split(",")
    both = both.explode("neighborhood")
    both["neighborhood"] = both["neighborhood"].str.strip().str.replace(r"\s+", " ", regex=True)
    log.step("outages", "several neighbourhoods in one cell", len(both) - n_before,
             f"{n_lists:,} cells (all in the 2023-2024 file) hold a list such as 'MADEN MAH,NİZAM MAH'.",
             "Grouping by neighbourhood counts the list as one place that does not exist.",
             "Split on the comma and `explode`: one row per (fault, neighbourhood).",
             "Rows are no longer faults: always count `fault_id.nunique()`. A fault without number "
             "(2023-2024 file) gets an id from district + start + end + cause.")
    nonstd = both["neighborhood"].str.contains("STANDART", na=False)
    both.loc[nonstd, "neighborhood"] = np.nan
    log.step("outages", "placeholder neighbourhood", nonstd.sum(),
             "Some neighbourhoods are 'ADALAR-STANDARTDIŞI ADRES' (non-standard address).",
             "A fake neighbourhood appears in rankings.", "Set to NaN: the district is still known.")
    both["diameter_mm"] = pd.to_numeric(both["cause"].str.extract(r"(\d+)\s*MM")[0])
    cause_n = both["cause"].nunique()
    both["cause"] = both["cause"].str.replace(r"^\d+\s*MM\s*ÇAPLI\s*", "", regex=True).str.strip()
    log.step("outages", "pipe size hidden in the cause text", both["diameter_mm"].notna().sum(),
             f"{cause_n} cause strings, many differing only by the pipe diameter ('100 MM ÇAPLI ŞEBEKE HATTI ARIZASI').",
             "The same kind of fault is split across several categories, and the diameter cannot be analysed.",
             "The number before 'MM' is extracted to `diameter_mm`; the cause keeps only the fault type.")
    unit_before = both["unit"].nunique()
    both["unit"] = (both["unit"].astype("string").str.translate(TR).str.upper()
                    .str.replace(r"[^A-Z ]", " ", regex=True).str.split().str.join(" "))
    log.step("outages", "responsible unit spelled many ways", unit_before - both["unit"].nunique(),
             f"{unit_before} spellings of the responsible unit (ISKI, İSKİ, BEYKOZ İSKİ, İSKİ BEYKOZ ...).",
             "One team appears as several in any ranking.",
             "Folded to ascii, upper-cased, punctuation removed and spaces collapsed.",
             "Only safe normalisation: 'BEYKOZ ISKI' and 'ISKI BEYKOZ' are still two spellings.")
    both["district"] = both["district"].str.strip()
    kept_faults = n_before
    assert n_raw == dup1.sum() + dup2.sum() + len(held_rows) + cross.sum() + kept_faults, "outage rows do not reconcile"
    log.checks["outage_reconciliation"] = (f"{n_raw:,} raw rows = {dup1.sum() + dup2.sum():,} exact duplicates + "
                                           f"{len(held_rows)} quarantined + {cross.sum()} in both files + "
                                           f"{kept_faults:,} kept")
    return both[["fault_id", "district", "neighborhood", "cause", "diameter_mm", "unit",
                 "start", "end", "duration_min", "source"]].reset_index(drop=True)


# ---------------------------------------------------------------- the daily table the dashboard uses
def build_system_daily(occ, dam, general, rain, consumption, log):
    w = occ.merge(dam[["dam_key", "max_volume_m3"]], on="dam_key", how="left", validate="many_to_one", indicator=True)
    assert (w["_merge"] == "both").all(), "occupancy row for an unknown dam"
    def weighted(col):
        ok = w[col].notna()
        num = (w[col] * w["max_volume_m3"]).where(ok).groupby(w["date"]).sum(min_count=1)
        cap = w["max_volume_m3"].where(ok).groupby(w["date"]).sum()
        return num / cap, cap

    w["without_constant"] = w["occupancy"].where(w["flag"].isna())
    all_days, covered = weighted("occupancy")
    sysd = pd.DataFrame({"occupancy": all_days, "coverage": covered / dam["max_volume_m3"].sum()})
    shift = (all_days - weighted("without_constant")[0]).abs() * 100
    log.checks["sensitivity_constant_flag"] = dict(days_affected=int((shift > 1e-9).sum()),
                                                   max_pp=float(shift.max()), mean_pp_on_affected=float(shift[shift > 1e-9].mean()))
    sysd = sysd.join(general.set_index("date")[["general_occupancy"]]).join(consumption.set_index("date"))
    sysd = sysd.join(rain.groupby("date")["rain_mm"].mean().rename("rain_mm"))
    both = sysd.dropna(subset=["occupancy", "general_occupancy"]).query("coverage >= 0.99")
    diff = (both["occupancy"] - both["general_occupancy"]).abs() * 100
    log.checks["cross_check"] = dict(days=len(both), median_pp=float(diff.median()),
                                     p95_pp=float(diff.quantile(0.95)), over_2pp=int((diff > 2).sum()),
                                     worst_day=f"{diff.idxmax():%d %b %Y}", worst_pp=float(diff.max()),
                                     worst_day_move_pp=float(all_days.diff().abs().loc[diff.idxmax()] * 100))
    log.step("system", "two sources for the same number", len(both),
             "Istanbul-wide occupancy exists twice: the CSV (2005-2021) and our capacity-weighted average of the 10 dams.",
             "If they disagree, one of the files is wrong and the dashboard would show whichever it read first.",
             "Occupancy of each dam x its maximum volume, summed and divided by the capacity that was measured that "
             "day; compared with the CSV on days with >= 99% of capacity measured.",
             f"Median difference {diff.median():.2f} percentage points; {int((diff > 2).sum())} days differ by more than 2 points.")
    return sysd.reset_index(names="date")


def run_all():
    log = Log()
    dam = clean_dams(log)
    occ = clean_occupancy(log)
    general = clean_general_occupancy(log)
    rain, consumption = clean_climate(log)
    supply = clean_supply(log)
    outage = clean_outages(log)
    system = build_system_daily(occ, dam, general, rain, consumption, log)
    held = pd.concat(log.held, ignore_index=True) if log.held else pd.DataFrame(columns=["dataset", "reason", "detail"])
    return dict(dam=dam, occupancy=occ, general=general, rain=rain, consumption=consumption, supply=supply,
                outage=outage, system_daily=system, quarantine=held, log=pd.DataFrame(log.steps), checks=log.checks)
