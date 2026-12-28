from datetime import date, datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from renewal_orbit import OrbitError, due_on, forecast, load_obligation, local_date

ROOT = Path(__file__).resolve().parents[1]


def item(**changes):
    data = dict(id="sample", first_due="2024-01-31", interval_months=1,
                anchor="day", notice_days=10, timezone="Asia/Kolkata")
    data.update(changes)
    return data


class RecurrenceTests(unittest.TestCase):
    def test_monthly_anchor_does_not_drift(self):
        ob = load_obligation(item())
        self.assertEqual([date(2024, 1, 31), date(2024, 2, 29), date(2024, 3, 31), date(2024, 4, 30)],
                         [due_on(ob, n) for n in range(4)])

    def test_day_30_restores_after_february(self):
        ob = load_obligation(item(first_due="2023-01-30"))
        self.assertEqual(date(2023, 3, 30), due_on(ob, 2))

    def test_eom_is_distinct_from_day(self):
        a = load_obligation(item(first_due="2024-02-29", anchor="day"))
        b = load_obligation(item(first_due="2024-02-29", anchor="end_of_month"))
        self.assertEqual(date(2024, 3, 29), due_on(a, 1))
        self.assertEqual(date(2024, 3, 31), due_on(b, 1))

    def test_leap_year_restores(self):
        ob = load_obligation(item(first_due="2024-02-29", interval_months=12))
        self.assertEqual(date(2025, 2, 28), due_on(ob, 1))
        self.assertEqual(date(2028, 2, 29), due_on(ob, 4))

    def test_century_nonleap(self):
        ob = load_obligation(item(first_due="2096-02-29", interval_months=12))
        self.assertEqual(date(2100, 2, 28), due_on(ob, 4))

    def test_interval_crosses_year(self):
        self.assertEqual(date(2025, 1, 30), due_on(load_obligation(item(first_due="2024-10-30", interval_months=3)), 1))

    def test_no_negative_occurrence(self):
        with self.assertRaises(OrbitError):
            due_on(load_obligation(item()), -1)

    def test_calendar_overflow(self):
        with self.assertRaises(OrbitError):
            due_on(load_obligation(item(first_due="9999-12-31")), 1)

    def test_local_midnight(self):
        instant = datetime(2024, 3, 1, 0, 30, tzinfo=timezone.utc)
        self.assertEqual(date(2024, 2, 29), local_date(instant, "America/New_York"))
        self.assertEqual(date(2024, 3, 1), local_date(instant, "Asia/Kolkata"))

    def test_naive_instant_rejected(self):
        with self.assertRaises(OrbitError):
            local_date(datetime(2024, 3, 1), "UTC")


class ForecastTests(unittest.TestCase):
    def test_window_open_at_start(self):
        windows = forecast([item()], "2024-02-21", "2024-02-22")["windows"]
        self.assertEqual(1, len(windows))
        self.assertEqual("2024-02-19", windows[0]["notice_open"])
        self.assertTrue(windows[0]["open_at_start"])
        self.assertFalse(windows[0]["due_in_query"])

    def test_both_boundaries_inclusive(self):
        self.assertEqual(1, len(forecast([item()], "2024-02-19", "2024-02-19")["windows"]))
        self.assertEqual(1, len(forecast([item()], "2024-02-29", "2024-02-29")["windows"]))
        self.assertEqual([], forecast([item()], "2024-03-01", "2024-03-01")["windows"])

    def test_due_after_query_still_visible(self):
        windows = forecast([item()], "2024-02-01", "2024-02-19")["windows"]
        self.assertEqual("2024-02-29", windows[0]["due"])
        self.assertTrue(windows[0]["opens_in_query"])

    def test_zero_notice(self):
        x = item(notice_days=0)
        self.assertEqual([], forecast([x], "2024-02-28", "2024-02-28")["windows"])
        self.assertEqual(1, len(forecast([x], "2024-02-29", "2024-02-29")["windows"]))

    def test_no_before_first_occurrence(self):
        self.assertEqual([], forecast([item()], "2023-12-01", "2023-12-31")["windows"])

    def test_long_notice_overlapping_windows(self):
        windows = forecast([item(notice_days=70)], "2024-02-01", "2024-02-01")["windows"]
        self.assertEqual(["2024-02-29", "2024-03-31"], [w["due"] for w in windows])

    def test_far_historical_anchor(self):
        windows = forecast([item(first_due="1900-01-31")], "2024-02-29", "2024-02-29")["windows"]
        self.assertEqual(1489, windows[0]["occurrence"])

    def test_last_supported_date(self):
        self.assertEqual("9999-12-31", forecast([item(first_due="9999-12-31")], "9999-12-31", "9999-12-31")["windows"][0]["due"])

    def test_order_invariance(self):
        a, b = item(id="a"), item(id="b")
        self.assertEqual(forecast([a,b], "2024-02-01", "2024-03-31"), forecast([b,a], "2024-02-01", "2024-03-31"))

    def test_invalid_horizon(self):
        for start, end in [("2024-01-02","2024-01-01"), ("2024-01-01","2030-01-01"), ("2024-01-1","2024-01-02")]:
            with self.subTest(start=start,end=end), self.assertRaises(OrbitError):
                forecast([], start, end)

    def test_duplicate_ids(self):
        with self.assertRaises(OrbitError):
            forecast([item(),item()], "2024-01-01","2024-02-01")

    def test_invalid_fields(self):
        for changes in [dict(first_due="2024-02-30"), dict(interval_months=True), dict(interval_months=0), dict(notice_days=-1),
                        dict(notice_days=733), dict(anchor="eom"), dict(anchor="end_of_month",first_due="2024-01-15"),
                        dict(timezone="Fake/Zone"), dict(id="a b"), dict(extra="x"), dict(first_due="0001-01-01")]:
            with self.subTest(changes=changes), self.assertRaises(OrbitError):
                load_obligation(item(**changes))

    def test_record_limit(self):
        with self.assertRaises(OrbitError):
            forecast([item()] * 1001,"2024-01-01","2024-02-01")


class CLITests(unittest.TestCase):
    def run_cli(self, file):
        return subprocess.run([sys.executable, "-B", "-m", "renewal_orbit", "--obligations", str(file),
                               "--from","2024-02-15","--through","2024-03-31"], cwd=ROOT, capture_output=True,text=True)

    def test_cli_example(self):
        p = self.run_cli(ROOT / "examples/obligations.json")
        self.assertEqual(0,p.returncode,p.stderr)
        self.assertEqual(3,len(json.loads(p.stdout)["windows"]))

    def test_cli_invalid_json_and_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "bad.json"
            for contents in ["{", '[{"id":"a","id":"b"}]']:
                file.write_text(contents)
                p = self.run_cli(file)
                self.assertEqual(2,p.returncode)
                self.assertEqual("",p.stdout)
                self.assertNotIn("Traceback",p.stderr)

    def test_input_size_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "large.json"
            file.write_bytes(b"x" * 2_000_001)
            p = self.run_cli(file)
            self.assertEqual(2,p.returncode)
            self.assertIn("bytes",p.stderr)


if __name__ == "__main__":
    unittest.main()
