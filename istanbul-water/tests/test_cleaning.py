import io
import re
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pandas as pd

import cleaning
import db
import pipeline
import query_parquet


class HelperTests(unittest.TestCase):
    def test_dam_key_folds_turkish_letters_and_aliases(self):
        names = pd.Series(["Büyükçekmece", "B.çekmece", "Papuçdere", "ıstırancalar", "Darlık ", "DARLIK"])
        self.assertEqual(list(cleaning.dam_key(names)),
                         ["buyukcekmece", "buyukcekmece", "pabucdere", "istrancalar", "darlik", "darlik"])

    def test_run_length_is_counted_per_group(self):
        s = pd.Series([1, 1, 1, 2, 2, 1, 5, 5])
        by = pd.Series(["a"] * 6 + ["b"] * 2)
        self.assertEqual(list(cleaning._run_length(s, by)), [3, 3, 3, 2, 2, 1, 2, 2])

    def test_run_length_never_joins_missing_values(self):
        s = pd.Series([0.5, None, None, 0.5])
        self.assertEqual(list(cleaning._run_length(s, pd.Series(["a"] * 4))), [1, 1, 1, 1])

    def test_kml_question_mark_matches_exactly_one_character(self):
        pattern = cleaning._kml_regex("?MERL?")
        self.assertTrue(re.fullmatch(pattern, "ÖMERLİ"))
        self.assertFalse(re.fullmatch(pattern, "MERL"))
        self.assertFalse(re.fullmatch(pattern, "TERKOS"))


class PipelineOutputTests(unittest.TestCase):
    """Runs the real cleaning once on data/raw and checks what it produced."""

    @classmethod
    def setUpClass(cls):
        cls.t = cleaning.run_all()

    def test_every_logged_step_touched_something_and_explains_itself(self):
        log = self.t["log"]
        self.assertGreaterEqual(len(log), 15)
        self.assertTrue((log["affected"] > 0).all())
        self.assertTrue(log[["problem", "effect", "fix"]].apply(lambda c: c.str.len() > 20).all().all())

    def test_ten_dams_with_a_location_and_the_published_total_capacity(self):
        dam = self.t["dam"]
        self.assertEqual(len(dam), 10)
        self.assertEqual(int(dam["max_volume_m3"].sum()), 868_683_000)
        self.assertTrue(dam[["lon", "lat"]].notna().all().all())

    def test_occupancy_is_one_row_per_dam_and_day_within_zero_and_one(self):
        occ = self.t["occupancy"]
        self.assertFalse(occ.duplicated(["date", "dam_key"]).any())
        self.assertEqual(len(occ), 10 * occ["date"].nunique())
        self.assertTrue(occ["occupancy"].dropna().between(0, 1).all())

    def test_text_dates_are_read_day_first_and_percent_rows_become_fractions(self):
        occ = self.t["occupancy"].set_index(["dam_key", "date"])["occupancy"]
        self.assertAlmostEqual(occ[("omerli", pd.Timestamp("2023-04-01"))], 0.6065, places=6)
        self.assertLess(occ[("omerli", pd.Timestamp("2023-01-04"))], 0.9)   # not overwritten by "1.4.2023"

    def test_whole_row_spike_is_blanked_but_real_zeros_are_kept(self):
        occ = self.t["occupancy"]
        spike = occ[occ["date"] == "2007-12-25"]
        self.assertTrue(spike["occupancy"].isna().all())
        self.assertTrue((spike["flag"] == "spike row").all())
        alibey = occ[occ["dam_key"] == "alibey"]
        self.assertGreaterEqual(int((alibey["occupancy"] == 0).sum()), 200)

    def test_conflicting_duplicate_date_in_the_csv_is_quarantined_not_guessed(self):
        general = self.t["general"]
        self.assertNotIn(pd.Timestamp("2020-04-19"), set(general["date"]))
        held = self.t["quarantine"]
        self.assertEqual(int(((held["dataset"] == "general occupancy")).sum()), 2)

    def test_supply_unit_change_is_fixed_and_the_odd_month_is_flagged(self):
        s = self.t["supply"].dropna(subset=["supply_m3"])
        self.assertTrue(s["supply_m3"].between(4e7, 1.2e8).all())
        self.assertIsNotNone(self.t["supply"].set_index("month").loc[pd.Timestamp("2019-12-01"), "flag"])

    def test_outage_duration_is_end_minus_start_not_the_minutes_column(self):
        o = self.t["outage"]
        minutes = (o["end"] - o["start"]).dt.total_seconds() / 60
        self.assertTrue(((o["duration_min"] - minutes).abs() < 1e-6).all())
        self.assertTrue((o["duration_min"] >= 0).all())
        self.assertFalse(o["neighborhood"].str.contains(",", na=False).any())

    def test_outage_rows_reconcile(self):
        self.assertIn("25,646 raw rows = 6,352 exact duplicates", self.t["checks"]["outage_reconciliation"])
        self.assertEqual(self.t["outage"]["fault_id"].nunique(), 12910)

    def test_system_average_agrees_with_the_second_source(self):
        check = self.t["checks"]["cross_check"]
        self.assertLess(check["median_pp"], 0.01)
        self.assertLessEqual(check["over_2pp"], 1)

    def test_system_daily_has_no_value_where_nothing_was_measured(self):
        s = self.t["system_daily"]
        self.assertTrue(s.loc[s["coverage"] == 0, "occupancy"].isna().all())


class DatabaseTests(unittest.TestCase):
    def test_database_enforces_foreign_keys_and_keeps_every_row(self):
        t = cleaning.run_all()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "w.db"
            db.write_db(t, path)
            con = sqlite3.connect(path)
            con.execute("PRAGMA foreign_keys = ON")
            self.assertEqual(con.execute("SELECT COUNT(*) FROM occupancy").fetchone()[0], len(t["occupancy"]))
            self.assertEqual(con.execute("PRAGMA foreign_key_check").fetchall(), [])
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute("INSERT INTO occupancy (date, dam_key, occupancy) VALUES ('2030-01-01', 'nosuchdam', 0.5)")
            con.close()


class CommandLineTests(unittest.TestCase):
    def test_missing_raw_folder_gives_a_message_not_a_traceback(self):
        original = cleaning.RAW
        with tempfile.TemporaryDirectory() as tmp:
            cleaning.RAW = Path(tmp)
            try:
                out = io.StringIO()
                with redirect_stdout(out):
                    code = pipeline.main([])
            finally:
                cleaning.RAW = original
        self.assertEqual(code, 2)
        self.assertIn("Missing input file", out.getvalue())

    def test_output_path_outside_the_project_is_refused(self):
        with self.assertRaises(SystemExit) as cm, redirect_stderr(io.StringIO()):
            pipeline.main(["--db", "../outside.db"])
        self.assertEqual(cm.exception.code, 2)

    def test_parquet_script_reads_only_one_dam_and_two_columns(self):
        t = cleaning.run_all()
        with tempfile.TemporaryDirectory() as tmp:
            pipeline.write_parquet(t, Path(tmp))
            original = query_parquet.PARQUET
            query_parquet.PARQUET = Path(tmp) / "occupancy.parquet"
            try:
                out = io.StringIO()
                with redirect_stdout(out):
                    code = query_parquet.main(["--dam", "omerli", "--from", "2020-03-01", "--to", "2020-03-05"])
            finally:
                query_parquet.PARQUET = original
        self.assertEqual(code, 0)
        self.assertIn("Loaded 5 of 85,200 rows and 2 of 4 columns", out.getvalue())

    def test_parquet_script_rejects_a_date_it_would_have_guessed(self):
        with self.assertRaises(SystemExit) as cm, redirect_stderr(io.StringIO()):
            query_parquet.main(["--from", "01-02-2020"])
        self.assertEqual(cm.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
