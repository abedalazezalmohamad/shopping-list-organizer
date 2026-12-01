import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

# Make the project modules importable when the tests are run from the project folder
PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
import blood_club
from database import ClubDatabase
from rules import BLOOD_TYPES, Donor, call_list, can_donate, can_receive, next_available

TODAY = date.today()
DAY = date(2026, 6, 1)

# Standard red-cell compatibility chart: patient type -> donor types that are safe
CHART = {
    "O-": {"O-"},
    "O+": {"O-", "O+"},
    "A-": {"O-", "A-"},
    "A+": {"O-", "O+", "A-", "A+"},
    "B-": {"O-", "B-"},
    "B+": {"O-", "O+", "B-", "B+"},
    "AB-": {"O-", "A-", "B-", "AB-"},
    "AB+": set(BLOOD_TYPES),
}


def make_donor(**changes):
    fields = dict(id=1, name="Sara", phone="+905551112233", blood_type="A+", sex="F",
                  birth_date=date(2000, 1, 1), weight_kg=60, last_donation=None)
    fields.update(changes)
    return Donor(**fields)


class RuleTests(unittest.TestCase):
    """The Kizilay rules and the blood compatibility chart, without any database."""

    def test_compatibility_matches_the_chart(self):
        for patient in BLOOD_TYPES:
            for donor in BLOOD_TYPES:
                with self.subTest(patient=patient, donor=donor):
                    self.assertEqual(can_receive(patient, donor), donor in CHART[patient])

    def test_men_wait_90_days(self):
        donor = make_donor(sex="M", last_donation=DAY - timedelta(days=89))
        decision = can_donate(donor, DAY)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.next_date, DAY + timedelta(days=1))
        self.assertTrue(can_donate(make_donor(sex="M", last_donation=DAY - timedelta(days=90)), DAY).allowed)

    def test_women_wait_120_days(self):
        self.assertFalse(can_donate(make_donor(sex="F", last_donation=DAY - timedelta(days=119)), DAY).allowed)
        self.assertTrue(can_donate(make_donor(sex="F", last_donation=DAY - timedelta(days=120)), DAY).allowed)

    def test_age_limits(self):
        cases = {date(2008, 6, 2): False,  # 17, birthday tomorrow
                 date(2008, 6, 1): True,   # 18 today
                 date(1961, 6, 2): True,   # still 64
                 date(1961, 6, 1): False}  # 65 today
        for birth, allowed in cases.items():
            with self.subTest(birth=birth):
                self.assertEqual(can_donate(make_donor(birth_date=birth), DAY).allowed, allowed)

    def test_weight_limit(self):
        self.assertFalse(can_donate(make_donor(weight_kg=49), DAY).allowed)
        self.assertTrue(can_donate(make_donor(weight_kg=50), DAY).allowed)

    def test_donation_before_the_last_one_is_refused(self):
        decision = can_donate(make_donor(last_donation=DAY), DAY - timedelta(days=200))
        self.assertFalse(decision.allowed)
        self.assertIn("date order", decision.reason)

    def test_call_list_order(self):
        donors = [
            make_donor(id=1, name="Universal", blood_type="O-"),
            make_donor(id=2, name="Recent", blood_type="A+", last_donation=DAY - timedelta(days=200)),
            make_donor(id=3, name="Never", blood_type="A+"),
            make_donor(id=4, name="Other", blood_type="O+"),
            make_donor(id=5, name="Waiting", blood_type="A+", last_donation=DAY - timedelta(days=10)),
            make_donor(id=6, name="Wrong", blood_type="B+"),
        ]
        names = [d.name for d in call_list(donors, "A+", DAY)]
        self.assertEqual(names, ["Never", "Recent", "Other", "Universal"])
        soonest = next_available(donors, "A+", DAY)
        self.assertEqual((soonest[0], soonest[1].name), (DAY + timedelta(days=110), "Waiting"))


class InputTests(unittest.TestCase):
    """Bad input must give a usage message (exit code 2), never a traceback."""

    def run_cli(self, *args):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output), self.assertRaises(SystemExit) as stop:
            blood_club.main(list(args))
        return stop.exception.code, output.getvalue()

    def test_bad_values_are_rejected(self):
        good = {"--name": "Sara Ali", "--phone": "+90 555 111 22 33", "--blood-type": "A+",
                "--sex": "F", "--birth-date": "2000-01-31", "--weight": "58"}
        bad = {
            "--name": ["", "S", "<script>", "Sara; rm -rf /", "a" * 61],
            "--phone": ["abc", "123", "+90+555", "9" * 16],
            "--blood-type": ["C+", "A", "0-", ""],
            "--sex": ["X", ""],
            "--birth-date": ["31/01/2000", "2000-02-30", "yesterday", str(TODAY + timedelta(days=1)), "1850-01-01"],
            "--weight": ["-5", "0", "abc", "55.5", "9" * 5000],
        }
        for option, values in bad.items():
            for value in values:
                with self.subTest(option=option, value=value[:30]):
                    args = ["donor", "add"]
                    for key, good_value in good.items():
                        args += [key, value if key == option else good_value]
                    code, text = self.run_cli(*args)
                    self.assertEqual(code, 2)
                    self.assertNotIn("Traceback", text)

    def test_bad_ids_are_rejected(self):
        for value in ["0", "-1", "abc", "1" * 30]:
            with self.subTest(value=value):
                code, text = self.run_cli("donor", "show", value)
                self.assertEqual(code, 2)
                self.assertNotIn("Traceback", text)

    def test_missing_command_shows_usage(self):
        code, text = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("usage", text)


class CommandTests(unittest.TestCase):
    """Runs real commands against a temporary database, so real data is never touched."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db_path = Path(folder.name) / "test.db"
        patcher = mock.patch.object(blood_club, "DB_PATH", self.db_path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cli(self, *args):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            code = blood_club.main(list(args))
        return code, output.getvalue()

    def add_donor(self, name="Sara Ali", phone="+90 555 111 22 33", blood="A+", sex="F", weight="58"):
        return self.run_cli("donor", "add", "--name", name, "--phone", phone, "--blood-type", blood,
                            "--sex", sex, "--birth-date", "2000-01-01", "--weight", weight)

    def test_donor_is_saved_and_reopened(self):
        self.assertEqual(self.add_donor(name="Ayşe Yılmaz")[0], 0)
        db = ClubDatabase(self.db_path)  # a new connection, like starting the program again
        try:
            donor = db.get_donor(1)
        finally:
            db.close()
        self.assertEqual((donor.name, donor.phone, donor.blood_type), ("Ayşe Yılmaz", "+905551112233", "A+"))
        self.assertIn("Ayşe Yılmaz", self.run_cli("donor", "list")[1])

    def test_duplicate_phone_is_refused(self):
        self.add_donor()
        code, text = self.add_donor(name="Other Person", phone="+905551112233")
        self.assertEqual(code, 1)
        self.assertIn("already has the phone number", text)

    def test_second_donation_too_soon_is_refused_and_not_saved(self):
        self.add_donor()
        first = TODAY - timedelta(days=30)
        self.assertEqual(self.run_cli("donate", "1", "--date", str(first))[0], 0)
        code, text = self.run_cli("donate", "1")
        self.assertEqual(code, 1)
        self.assertIn("REFUSED", text)
        self.assertIn(str(first + timedelta(days=120)), text)
        self.assertIn("Donations (1)", self.run_cli("donor", "show", "1")[1])

    def test_weight_update_changes_the_decision(self):
        _, text = self.add_donor(weight="45")
        self.assertIn("cannot donate", text)
        code, text = self.run_cli("donor", "update", "1", "--weight", "55")
        self.assertEqual(code, 0)
        self.assertIn("Sara Ali can donate", text)

    def test_short_request_raises_alert_then_completes(self):
        self.add_donor()
        _, text = self.run_cli("request", "add", "--hospital", "City Hospital", "--blood-type", "A+", "--units", "2")
        self.assertIn("1. Sara Ali", text)
        self.assertIn("ALERT: request #1 is short by 1 unit(s)", text)
        self.assertIn("Kizilay blood center", text)

        self.add_donor(name="Omar Yusuf", phone="05321234567", blood="O-", sex="M")
        self.assertIn("still needs 1", self.run_cli("donate", "1", "--request", "1")[1])
        _, text = self.run_cli("donate", "2", "--request", "1")
        self.assertIn("Request #1 is complete", text)
        self.assertIn("complete", self.run_cli("request", "list")[1])
        self.assertEqual(self.run_cli("donate", "2", "--request", "1")[0], 1)  # complete requests take no more

    def test_incompatible_donor_is_refused(self):
        self.add_donor(blood="AB+")
        _, text = self.run_cli("request", "add", "--hospital", "City Hospital", "--blood-type", "O-", "--units", "1")
        self.assertIn("Next step: ask the Kizilay blood center for 1 unit(s) of O-", text)
        code, text = self.run_cli("donate", "1", "--request", "1")
        self.assertEqual(code, 1)
        self.assertIn("cannot receive", text)

    def test_cancelled_request_takes_no_donations(self):
        self.add_donor()
        self.run_cli("request", "add", "--hospital", "City Hospital", "--blood-type", "A+", "--units", "1")
        self.assertEqual(self.run_cli("request", "cancel", "1")[0], 0)
        self.assertIn("already cancelled", self.run_cli("donate", "1", "--request", "1")[1])

    def test_donor_with_history_cannot_be_removed(self):
        self.add_donor()
        self.add_donor(name="New Donor", phone="05001112233")
        self.run_cli("donate", "1")
        code, text = self.run_cli("donor", "remove", "1")
        self.assertEqual(code, 1)
        self.assertIn("history must be kept", text)
        self.assertEqual(self.run_cli("donor", "remove", "2")[0], 0)
        self.assertNotIn("New Donor", self.run_cli("donor", "list")[1])

    def test_unknown_ids_give_a_clear_message(self):
        for args in (["donor", "show", "99"], ["donate", "99"], ["request", "match", "99"]):
            with self.subTest(args=args):
                code, text = self.run_cli(*args)
                self.assertEqual(code, 1)
                self.assertIn("no ", text)

    def test_damaged_data_file_gives_a_clear_message(self):
        self.db_path.write_bytes(b"this is not a database" * 100)
        code, text = self.run_cli("donor", "list")
        self.assertEqual(code, 1)
        self.assertIn("cannot open the data file", text)
        self.assertNotIn("Traceback", text)

    def test_ctrl_c_exits_cleanly(self):
        with mock.patch.object(blood_club, "ClubDatabase", side_effect=KeyboardInterrupt):
            code, text = self.run_cli("donor", "list")
        self.assertEqual(code, 130)
        self.assertIn("Cancelled", text)


class ScriptTests(unittest.TestCase):
    def test_script_starts_from_a_fresh_process(self):
        result = subprocess.run([sys.executable, str(PROJECT / "blood_club.py"), "--help"],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("donor", result.stdout)


if __name__ == "__main__":
    unittest.main()
