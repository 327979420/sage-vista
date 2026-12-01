"""SV-86: a missed daily run must be refilled, and no bar may be dropped by the candidate filter."""
import contextlib
import io
import json
import os
import pathlib
import tempfile
import unittest
from unittest.mock import patch

from services.scanner import resonance_tracker as T

SESSIONS = ["2026-08-24", "2026-08-25", "2026-08-26", "2026-08-27", "2026-08-28", "2026-08-31",
            "2026-09-01", "2026-09-02", "2026-09-03", "2026-09-04", "2026-09-08", "2026-09-09"]


def bar(day, price=100.0, volume=1_000_000):
    return {"date": day, "open": price, "high": price, "low": price, "close": price, "adjusted_close": price, "volume": volume}


def bulk(day, count=10, price=100.0, volume=1_000_000):
    return [{"code": f"S{i}", **bar(day, price, volume)} for i in range(count)]


def dates_of(*spans):
    return {f"S{i}": (days[0], days[-1], set(days)) for i, days in enumerate(spans)}


class MissingSessionTests(unittest.TestCase):
    def window(self, target):
        return [d for d in SESSIONS if d <= target][-T.BACKFILL_SESSIONS:]

    def test_nothing_missing_on_a_normal_day(self):
        held = SESSIONS[:9]
        self.assertEqual(T.missing_sessions(dates_of(*[held] * 5), self.window("2026-09-04"), "2026-09-04"), [])

    def test_four_failed_days_in_a_row_are_all_found(self):
        held = SESSIONS[:5]
        self.assertEqual(T.missing_sessions(dates_of(*[held] * 5), self.window("2026-09-04"), "2026-09-04"),
                         ["2026-08-31", "2026-09-01", "2026-09-02", "2026-09-03"])

    def test_hole_behind_the_latest_bar_is_found(self):
        held = [d for d in SESSIONS[:10] if d != "2026-09-02"]
        self.assertEqual(T.missing_sessions(dates_of(*[held] * 5), self.window("2026-09-08"), "2026-09-08"), ["2026-09-02"])

    def test_a_few_stocks_missing_a_day_is_not_a_hole(self):
        full = SESSIONS[:10]; gap = [d for d in full if d != "2026-09-02"]
        self.assertEqual(T.missing_sessions(dates_of(*[full] * 19, gap), self.window("2026-09-08"), "2026-09-08"), [])

    def test_delisted_and_new_listings_do_not_look_like_holes(self):
        full = SESSIONS[:10]
        self.assertEqual(T.missing_sessions(dates_of(*[full] * 4, SESSIONS[:3], SESSIONS[8:10]), self.window("2026-09-08"), "2026-09-08"), [])

    def test_cache_older_than_the_window_stops_the_run(self):
        with self.assertRaisesRegex(RuntimeError, "backfill by hand"):
            T.missing_sessions(dates_of(*[["2026-07-01", "2026-07-02"]] * 5), self.window("2026-09-08"), "2026-09-08")

    def test_empty_cache_has_nothing_to_judge(self):
        self.assertEqual(T.missing_sessions({}, self.window("2026-09-08"), "2026-09-08"), [])

    def test_reference_sessions_skip_holidays(self):
        rows = [{"date": d, "close": 1.0} for d in SESSIONS] + [{"date": "2026-09-07", "close": None}]
        with patch.object(T, "prices", return_value=rows) as fake:
            days = T.recent_sessions("2026-09-08")
        self.assertEqual(days[-1], "2026-09-08")
        self.assertNotIn("2026-09-07", days)
        self.assertEqual(len(days), T.BACKFILL_SESSIONS)
        self.assertEqual(fake.call_args.args[0], "SPY")


class CollectDaysTests(unittest.TestCase):
    def test_missing_days_are_fetched_and_a_holiday_never_takes_a_slot(self):
        asked = []
        def fetch(day, strict=False):
            asked.append((day, strict)); return bulk(day)
        days = T.collect_days("2026-09-08", SESSIONS[:11][-10:], ["2026-09-01", "2026-09-02"], fetch)
        self.assertEqual([d.isoformat() for d, _ in days], ["2026-09-01", "2026-09-02", "2026-09-03", "2026-09-04", "2026-09-08"])
        self.assertIn(("2026-09-08", True), asked)
        self.assertNotIn("2026-09-07", [d for d, _ in asked])

    def test_an_unavailable_missing_day_stops_the_run(self):
        fetch = lambda day, strict=False: bulk(day) if day != "2026-09-02" else []
        with self.assertRaisesRegex(RuntimeError, "2026-09-02"):
            T.collect_days("2026-09-08", SESSIONS[:11][-10:], ["2026-09-02"], fetch)

    def test_a_partial_bulk_file_counts_as_unavailable(self):
        fetch = lambda day, strict=False: bulk(day, 10) if day == "2026-09-08" else bulk(day, 4)
        with self.assertRaisesRegex(RuntimeError, "4 rows"):
            T.collect_days("2026-09-08", SESSIONS[:11][-10:], ["2026-09-02"], fetch)

    def test_the_two_recent_sessions_stay_best_effort(self):
        def fetch(day, strict=False):
            if day == "2026-09-03": raise RuntimeError("provider down")
            return bulk(day)
        days = T.collect_days("2026-09-08", SESSIONS[:11][-10:], [], fetch)
        self.assertEqual([d.isoformat() for d, _ in days], ["2026-09-04", "2026-09-08"])


class StoreBarsTests(unittest.TestCase):
    def test_low_price_and_low_volume_bars_are_kept(self):
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / "S0.json"
            path.write_text(json.dumps([bar("2026-09-01")]))
            T.store_bars(path, [bar("2026-09-02", price=3.0, volume=10)], "2026-09-02")
            self.assertEqual([r["date"] for r in json.loads(path.read_text())], ["2026-09-01", "2026-09-02"])

    def test_nothing_new_leaves_the_file_untouched(self):
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / "S0.json"
            path.write_text(json.dumps([bar("2026-09-01")])); before = path.read_bytes()
            T.store_bars(path, [bar("2026-09-01")], "2026-09-01")
            self.assertEqual(path.read_bytes(), before)


class RunTests(unittest.TestCase):
    """The whole tracker run, with the provider replaced by fixed bars."""

    def test_a_hole_is_refilled_and_low_priced_stocks_keep_their_bars(self):
        from datetime import date, timedelta
        days = []; d = date(2024, 9, 2)
        while len(days) < 520:
            if d.weekday() < 5: days.append(d.isoformat())
            d += timedelta(1)
        target = days[-1]; hole = days[-5:-1]
        series = {"SPY": [bar(x) for x in days]}
        # S0 ordinary, S1 under $5 on the last days: both must end with every bar.
        for code, price in (("S0", 50.0), ("S1", 50.0)):
            series[code] = [bar(x, price) for x in days]
        for i in range(-5, 0): series["S1"][i] = bar(days[i], 3.0)
        with tempfile.TemporaryDirectory() as folder:
            old = os.getcwd(); os.chdir(folder)
            try:
                cache = pathlib.Path("work/eodhd-cache"); cache.mkdir(parents=True)
                for code in ("S0", "S1"):
                    (cache / f"{code}.json").write_text(json.dumps([r for r in series[code] if r["date"] not in hole and r["date"] != target]))
                (cache / "SPY.json").write_text(json.dumps([r for r in series["SPY"] if r["date"] not in hole and r["date"] != target]))
                pathlib.Path("work/eodhd-active-common.json").write_text(json.dumps([{"Code": "S0"}, {"Code": "S1"}]))
                def fake_bulk(day, cache_dir="work/eodhd-bulk", strict=False):
                    return [{"code": c, **next(r for r in series[c] if r["date"] == day)} for c in ("S0", "S1") if any(r["date"] == day for r in series[c])]
                with patch.object(T, "bulk_day", side_effect=fake_bulk), patch.object(T, "prices", return_value=[{"date": x, "close": 1.0} for x in days]), \
                     patch.object(T, "latest_reference_day", return_value=target), contextlib.redirect_stderr(io.StringIO()) as log:
                    report = T.run(out="tracker.json")
                for code in ("S0", "S1"):
                    have = {r["date"] for r in json.loads((cache / f"{code}.json").read_text())}
                    self.assertTrue(set(hole) <= have, code)
                    self.assertIn(target, have)
            finally:
                os.chdir(old)
        self.assertIn(hole[0], log.getvalue())
        self.assertEqual(report["as_of"], target)


if __name__ == "__main__":
    unittest.main()
