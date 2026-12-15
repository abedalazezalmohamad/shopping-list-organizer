# Ahmed Altaha - 2409115853

**Role:** Dashboard & Parquet

## My Part

### Code: Dashboard (`dashboard.py`)
*   A Streamlit app with six pages: Reservoirs, Rain, Consumption, Outages, Data quality and Pipeline. It reads only `data/water.db`; if the file is missing it shows a message that tells the user to run `pipeline.py`.
*   Charts: the occupancy line, each dam and a map, a hexbin of 30-day rain against the 30-day change in occupancy, median against mean for consumption and for outage duration, and the two-source check.
*   Outages page: filters by district and period; faults are counted with `fault_id.nunique()` because one fault can have several rows; the first and last month are left out because the files cover them only partly.
*   Pipeline page (bonus): raw samples, every cleaning step with its counts, the database tables and the Parquet file.
*   The figures in the sentences under the charts are computed from the data when the page loads.

### Code: Parquet bonus (`query_parquet.py`)
*   An `argparse` script that reads one dam and two columns from `occupancy.parquet` with `columns=` and `filters=`, accepts only `YYYY-MM-DD` dates, and prints how many rows and columns it read out of the total.

### Presentation
*   Slides 12-16: the four story charts (why a line, why a hexbin, why median against mean) and the bonuses.

## Topics I Worked With
Streamlit, Plotly, matplotlib `hexbin`, `read_sql_query`, `read_parquet(columns=, filters=)`, `argparse`.
