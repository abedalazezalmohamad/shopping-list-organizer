"""Web dashboard (Streamlit). Reads data/water.db, which `python pipeline.py` builds.

    streamlit run dashboard.py
"""
import json
import sqlite3
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import plotly.express as px
import pyarrow.parquet as pq
import streamlit as st
from plotly.subplots import make_subplots

ROOT = Path(__file__).parent
DB = ROOT / "data" / "water.db"

st.set_page_config(page_title="Istanbul water", layout="wide")
if not DB.exists():
    st.error("data/water.db not found. Run `python pipeline.py` in this folder first, then reload this page.")
    st.stop()


@st.cache_data
def q(sql, dates=()):
    with sqlite3.connect(DB) as con:
        return pd.read_sql_query(sql, con, parse_dates=list(dates))


@st.cache_data
def raw_sample(name, **kw):
    return pd.read_excel(ROOT / "data" / "raw" / name, **kw)


def pct(x):
    return f"{x:.1%}"


system = q("SELECT * FROM system_daily", ["date"]).set_index("date")
good = system.loc[system["coverage"] >= 0.9, "occupancy"].dropna()   # days with >= 90% of capacity measured


# ------------------------------------------------------------------ pages
def page_overview():
    st.header("Are Istanbul's reservoirs full?")
    now_day, now = good.index[-1], good.iloc[-1]
    before = good.asof(now_day - pd.DateOffset(years=1))
    low_day = good.idxmin()
    a, b, c = st.columns(3)
    a.metric(f"Capacity-weighted occupancy, {now_day:%d %b %Y}", pct(now))
    b.metric("Same day one year earlier", pct(before), f"{(now - before) * 100:+.1f} points", delta_color="off")
    c.metric(f"Lowest day on record ({low_day:%d %b %Y})", pct(good.min()))
    fig = px.line(good.reset_index(), x="date", y="occupancy")
    fig.update_yaxes(tickformat=".0%", range=[0, 1], title="occupancy of the 10 dams")
    fig.update_xaxes(rangeslider_visible=True, title=None)
    st.plotly_chart(fig, width="stretch")
    st.caption("Each dam's occupancy x its maximum volume, summed, divided by the capacity that was measured that day. "
               "Days with under 90% of the capacity measured are left out (gaps, not zeros).")
    dams = q(f"""SELECT d.name, d.max_volume_m3, d.lon, d.lat, o.occupancy FROM occupancy o
                 JOIN dam d USING (dam_key) WHERE o.date = '{now_day:%Y-%m-%d}'""").dropna(subset=["occupancy"])
    left, right = st.columns(2)
    bar = px.bar(dams.sort_values("occupancy"), x="occupancy", y="name", orientation="h", title="Each dam, latest day")
    bar.update_xaxes(tickformat=".0%", range=[0, 1])
    left.plotly_chart(bar, width="stretch")
    mp = px.scatter_map(dams, lat="lat", lon="lon", size="max_volume_m3", color="occupancy", hover_name="name",
                        color_continuous_scale="Blues", range_color=[0, 1], zoom=7.3, map_style="open-street-map",
                        title="Bubble size = maximum volume")
    right.plotly_chart(mp, width="stretch")


def page_rain():
    st.header("Does rain refill the reservoirs?")
    rain30 = system["rain_mm"].rolling(30, min_periods=30).sum()
    change30 = system["occupancy"].diff(30) * 100
    pair = pd.DataFrame({"rain30": rain30, "change30": change30}).dropna()
    deciles = pd.qcut(pair["rain30"], 10, duplicates="drop")
    med = pair.groupby(deciles, observed=True).agg(rain=("rain30", "median"), change=("change30", "median"))
    fig, ax = plt.subplots(figsize=(8, 4.8))
    hb = ax.hexbin(pair["rain30"], pair["change30"], gridsize=30, mincnt=1, cmap="Blues")
    fig.colorbar(hb, ax=ax, label="number of days")
    ax.plot(med["rain"], med["change"], "o-", color="firebrick", label="median per rain decile")
    ax.axhline(0, color="grey", lw=0.8)
    ax.set(xlabel="rain in the last 30 days (mm, average of the 10 dams)",
           ylabel="change in occupancy over the same 30 days (points)")
    ax.legend()
    st.pyplot(fig)
    dry, wet = med.iloc[0], med.iloc[-1]
    break_even = med.loc[med["change"] >= 0, "rain"].min()
    st.markdown(f"* In the driest tenth of 30-day windows (about {dry['rain']:.0f} mm of rain) the median change is "
                f"**{dry['change']:+.1f} points**; in the wettest tenth ({wet['rain']:.0f} mm) it is **{wet['change']:+.1f}**.\n"
                f"* The median 30 days stops losing water at about **{break_even:.0f} mm** of rain (first decile with a median change of 0 or more).")
    st.caption(f"{len(pair):,} days, 2011-2024. The windows overlap, so they are not independent days. Why hexbin: a scatter plot of this many days is one blue blob; the cell colour "
               "shows where days pile up. The red line is a median, so a few storm days do not drag it.")


def page_consumption():
    st.header("How much water does the city use?")
    cons = system["consumption_m3"].dropna()
    yearly = cons.groupby(cons.index.year).agg(median="median", mean="mean", days="count")
    long = yearly.reset_index(names="year").melt(["year", "days"], ["median", "mean"], "statistic", "m3_per_day")
    fig = px.bar(long, x="year", y="m3_per_day", color="statistic", barmode="group", hover_data=["days"],
                 title="Daily consumption by year (m³ per day)")
    st.plotly_chart(fig, width="stretch")
    full = yearly[yearly["days"] >= 360]
    first, last = full.iloc[0], full.iloc[-1]
    st.markdown(f"* Median daily use: **{first['median'] / 1e6:.2f} M m³** in {full.index[0]}, **{last['median'] / 1e6:.2f} M m³** in "
                f"{full.index[-1]} ({last['median'] / first['median'] - 1:+.1%}).\n"
                f"* The year {yearly.index[-1]} has only {int(yearly['days'].iloc[-1])} days, so it is shown but not compared.")
    both = system.loc[system.index >= cons.index[0], ["consumption_m3", "occupancy"]].rolling(30, min_periods=20).mean()
    two = make_subplots(specs=[[{"secondary_y": True}]])
    two.add_scatter(x=both.index, y=both["consumption_m3"], name="consumption (30-day mean)", secondary_y=False)
    two.add_scatter(x=both.index, y=both["occupancy"], name="occupancy (30-day mean)", secondary_y=True)
    two.update_yaxes(title_text="m³ per day", secondary_y=False)
    two.update_yaxes(title_text="occupancy", tickformat=".0%", secondary_y=True)
    st.plotly_chart(two, width="stretch")
    supply = q("SELECT month, supply_m3 FROM supply", ["month"])
    sup = px.line(supply, x="month", y="supply_m3", title="Clean water supplied to Istanbul (m³ per month)")
    st.plotly_chart(sup, width="stretch")
    st.caption("December 2019 is a gap on purpose: its value is far below the Decembers around it and nothing says why "
               "(CLEANING_REPORT.md, supply section). 2024 stops after January because the later months were empty, not zero.")


def page_outages():
    st.header("Where does the water stop?")
    out = q("SELECT * FROM outage", ["start", "end"])
    full_start, full_end = out["start"].min(), out["start"].max()
    districts = st.sidebar.multiselect("Districts", sorted(out["district"].unique()))
    days = st.sidebar.date_input("Period", (out["start"].min().date(), out["start"].max().date()))
    if districts:
        out = out[out["district"].isin(districts)]
    if len(days) == 2:
        out = out[out["start"].dt.normalize().between(pd.Timestamp(days[0]), pd.Timestamp(days[1]))]
    if out.empty:
        st.warning("No outages for this selection.")
        return
    faults = out.drop_duplicates("fault_id")
    a, b, c = st.columns(3)
    a.metric("Distinct faults", f"{faults['fault_id'].nunique():,}", help=f"{len(out):,} rows: one row per fault and neighbourhood")
    b.metric("Median duration", f"{faults['duration_min'].median() / 60:.1f} h")
    c.metric("Mean duration", f"{faults['duration_min'].mean() / 60:.1f} h",
             help="Much higher than the median: a few very long outages pull the mean up")
    monthly = faults.groupby(faults["start"].dt.to_period("M").dt.to_timestamp())["fault_id"].nunique().rename("faults")
    edge = [full_start.to_period("M").to_timestamp(), full_end.to_period("M").to_timestamp()]
    monthly = monthly.drop(edge, errors="ignore")   # the first and last month of the files are partial
    st.plotly_chart(px.line(monthly.reset_index(), x="start", y="faults", markers=True, title="Faults started per month"),
                    width="stretch")
    st.caption(f"{edge[0]:%b %Y} and {edge[1]:%b %Y} are left out: the files start on {full_start:%d %b %Y} and end on "
               f"{full_end:%d %b %Y}, so those two months are incomplete and would look like a drop in faults.")
    stats = faults.groupby("district")["duration_min"].agg(median="median", mean="mean", faults="count")
    top = stats.sort_values("faults", ascending=False).head(15).reset_index()
    top[["median", "mean"]] = top[["median", "mean"]] / 60
    long = top.melt(["district", "faults"], ["median", "mean"], "statistic", "hours")
    st.plotly_chart(px.bar(long, x="district", y="hours", color="statistic", barmode="group",
                           title="Outage duration in the 15 districts with most faults (hours)"), width="stretch")
    gap = (top["mean"] - top["median"]).idxmax()
    st.markdown(f"* The mean is above the median everywhere; the gap is widest in **{top.loc[gap, 'district']}** "
                f"({top.loc[gap, 'median']:.1f} h median, {top.loc[gap, 'mean']:.1f} h mean): a few very long outages.")
    left, right = st.columns(2)
    left.plotly_chart(px.bar(faults["cause"].value_counts().head(10).sort_values().reset_index(), x="count", y="cause",
                             orientation="h", title="Most common causes"), width="stretch")
    right.plotly_chart(px.histogram(faults.dropna(subset=["diameter_mm"]), x="diameter_mm", nbins=20,
                                    title="Pipe diameter in pipe faults (mm)"), width="stretch")


def page_quality():
    st.header("How far can we trust the data?")
    cov = q("""SELECT d.name AS dam, COUNT(*) AS days, COUNT(o.occupancy) AS measured,
               SUM(o.flag IS NOT NULL) AS flagged FROM occupancy o JOIN dam d USING (dam_key) GROUP BY d.name""")
    cov["missing"] = cov["days"] - cov["measured"]
    st.subheader("Readings per dam: size vs count")
    st.dataframe(cov, hide_index=True)
    st.caption("`days` counts every calendar day (size), `measured` counts real readings (count); `missing` is the difference. "
               "A missing reading is not a zero. `flagged` = readings kept but marked (constant for 60+ days, isolated zero, spike row).")
    both = system.dropna(subset=["occupancy", "general_occupancy"]).query("coverage >= 0.99")
    diff = ((both["occupancy"] - both["general_occupancy"]) * 100).rename("points")
    fig = px.scatter(diff.reset_index(), x="date", y="points",
                     title="Two sources, one number: our weighted average minus the Istanbul-wide CSV (percentage points)")
    st.plotly_chart(fig, width="stretch")
    st.markdown(f"Median gap **{diff.abs().median():.3f}** points, 95th percentile {diff.abs().quantile(0.95):.3f}. "
                f"The largest gap is {diff.abs().max():.1f} points on {diff.abs().idxmax():%d %b %Y}.")
    checks = q("SELECT name, value FROM check_result").set_index("name")["value"].map(json.loads)
    sens = checks["sensitivity_constant_flag"]
    st.markdown(f"Readings that stay constant for 60+ days are flagged, not deleted. Removing them would move the system average "
                f"on {sens['days_affected']:,} days, by at most {sens['max_pp']:.1f} points (mean {sens['mean_pp_on_affected']:.1f}).")
    st.subheader("Quarantine")
    held = q("SELECT dataset, reason, COUNT(*) AS rows FROM quarantine GROUP BY dataset, reason")
    st.dataframe(held, hide_index=True)
    with st.expander("Show the quarantined rows"):
        st.dataframe(q("SELECT * FROM quarantine"), hide_index=True)


def page_pipeline():
    st.header("The pipeline, stage by stage")
    log = q("SELECT * FROM cleaning_log")
    tables = q("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")["name"]
    counts = {t: q(f"SELECT COUNT(*) AS n FROM {t}")["n"][0] for t in tables}
    a, b, c, d = st.columns(4)
    a.metric("1. Messy files", len(list((ROOT / "data" / "raw").glob("*"))))
    b.metric("2. Cleaning steps", len(log))
    c.metric("3. SQLite tables", len(tables), f"{sum(counts.values()):,} rows")
    d.metric("4. Dashboard pages", 5)
    st.subheader("1. Messy data")
    with st.expander("From 1 April to 8 August 2023 the date becomes text and the unit becomes a percentage"):
        st.dataframe(raw_sample("dams_daily_occupancy.xlsx").iloc[8192:8199, :5].astype(str))
    with st.expander("Two of the duration columns do not mean what they say"):
        st.dataframe(raw_sample("outages_2022_2023.xlsx").head(6))
    with st.expander("Supply: years as columns, and a 1000-fold unit change between 2019 and 2020"):
        sup = raw_sample("water_supply_monthly.xlsx", sheet_name=2)
        st.dataframe(sup[["Ay", 2018, 2019, 2020, 2021]])
    st.subheader("2. Every cleaning step")
    for ds, steps in log.groupby("dataset", sort=False):
        st.markdown(f"**{ds}**")
        for r in steps.itertuples():
            with st.expander(f"{r.no}. {r.name}: {r.affected:,} affected"):
                st.markdown(f"**Problem:** {r.problem}\n\n**What it breaks:** {r.effect}\n\n**Fix:** {r.fix}")
                if r.nuance:
                    st.markdown(f"**Nuance:** {r.nuance}")
    st.subheader("3. The database")
    st.dataframe(pd.DataFrame({"table": counts.keys(), "rows": counts.values()}), hide_index=True)
    st.caption("`occupancy` and `rain` point to `dam` with a foreign key: a row for an unknown dam cannot be inserted.")
    st.subheader("Parquet (bonus)")
    pf = ROOT / "data" / "parquet" / "occupancy.parquet"
    if pf.exists():
        meta = pq.ParquetFile(pf).metadata
        st.markdown(f"`occupancy.parquet`: {pf.stat().st_size / 1e6:.1f} MB, {meta.num_rows:,} rows, {meta.num_row_groups} row groups "
                    "(one per dam). `python query_parquet.py` reads one dam and two columns without touching the rest.")


PAGES = {"Reservoirs": page_overview, "Rain": page_rain, "Consumption": page_consumption,
         "Outages": page_outages, "Data quality": page_quality, "Pipeline": page_pipeline}
PAGES[st.sidebar.radio("Page", list(PAGES))]()
