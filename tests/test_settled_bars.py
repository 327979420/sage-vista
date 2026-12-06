"""Forward and paper accounts only use sessions whose daily update window has ended (SV-87).

A delayed Research Lab run on 2026-11-30 at 21:24 UTC, 24 minutes after the close, stored that day's provisional prices for good.
"""
import datetime as dt
import json
import pathlib
import unittest
from unittest import mock

from research.lab import calendars, forward, paper
from tests.test_paper import CONFIG, DAYS, SLEEVES, book

ROOT = pathlib.Path(__file__).resolve().parents[1]


def utc(text):
    return dt.datetime.fromisoformat(text + "+00:00")


class SettledSessionTests(unittest.TestCase):
    def check(self, now, want):
        self.assertEqual(calendars.settled_session("US", utc(now)), want)

    def test_the_run_that_stored_early_prices(self):
        self.check("2026-11-30T21:24:50", "2026-11-27")

    def test_settled_exactly_when_the_window_ends(self):
        self.check("2026-12-01T04:29:59", "2026-11-27")
        self.check("2026-12-01T04:30:00", "2026-11-30")
        self.check("2026-12-01T04:37:43", "2026-11-30")

    def test_inside_the_window_the_day_is_not_settled(self):
        self.check("2026-11-30T23:30:00", "2026-11-27")
        self.check("2026-12-01T00:17:00", "2026-11-27")

    def test_weekend_holiday_and_early_close(self):
        self.check("2026-11-28T13:44:00", "2026-11-27")   # Saturday: Friday's early close is final
        self.check("2026-11-27T18:12:00", "2026-11-25")   # 12 minutes after an early close, day after Thanksgiving
        self.check("2026-11-30T04:37:00", "2026-11-27")   # Monday morning

    def test_both_clock_regimes(self):
        self.check("2026-07-15T20:30:00", "2026-07-14")   # summer close is 20:00 UTC
        self.check("2026-07-16T04:30:00", "2026-07-15")

    def test_other_timezones_are_converted_and_naive_times_refused(self):
        melbourne = dt.timezone(dt.timedelta(hours=11))
        self.assertEqual(calendars.settled_session("US", dt.datetime(2026, 12, 1, 8, 24, tzinfo=melbourne)), "2026-11-27")
        with self.assertRaises(ValueError):
            calendars.settled_session("US", dt.datetime(2026, 12, 1, 5, 0))


class PaperTests(unittest.TestCase):
    config = {**CONFIG, "start": "2026-10-26"}

    def run_main(self, now, rows=()):
        with mock.patch.object(paper, "forward_rows", return_value=iter(rows)), \
             mock.patch.object(paper, "fetch_prices", return_value=book()), \
             mock.patch.object(paper, "SERIES", pathlib.Path(self.folder) / "series.json"), \
             mock.patch.object(paper, "publish") as publish, mock.patch("builtins.print"):
            paper.main(["--publish"], now=utc(now))
        return publish.call_args[0][1]

    def setUp(self):
        import tempfile
        box = tempfile.TemporaryDirectory(); self.addCleanup(box.cleanup); self.folder = box.name

    def test_late_run_after_the_close_stays_on_the_previous_session(self):
        snap = self.run_main("2026-11-30T21:24:50")
        self.assertEqual(snap["as_of"], "2026-11-27")
        self.assertEqual(json.loads((pathlib.Path(self.folder) / "series.json").read_text())[-1]["date"], "2026-11-27")

    def test_normal_morning_run_is_unchanged(self):
        snap = self.run_main("2026-12-01T04:37:43")
        full = paper.compute(json.loads(paper.CONFIG.read_text()), book(), [])
        self.assertEqual(snap, full)
        self.assertEqual(snap["as_of"], "2026-11-30")

    def test_early_price_cannot_change_the_result(self):
        wrong = book()
        for s in wrong.values():
            s["close"][-1] *= 1.5
        limit = "2026-11-27"
        self.assertEqual(paper.compute(self.config, book(), [], limit), paper.compute(self.config, wrong, [], limit))

    def test_satellite_exit_after_the_limit_is_not_booked(self):
        days = [d for d in DAYS if d >= "2026-11-23"]
        cand = {"event_id": "a", "symbol": "AAA", "signal_date": days[0], "priority": 0, "entry_date": days[1], "entry_price": 100.0,
                "stop": 90.0, "fills": [(days[-1], 90.0, 1.0)], "data_ended": False, "closes": [(d, 100.0) for d in days[1:]]}
        late = {**cand, "event_id": "b", "symbol": "BBB", "entry_date": days[-1], "fills": [], "closes": [(days[-1], 100.0)]}
        self.assertEqual(days[-1], "2026-11-30")
        snap = paper.compute(self.config, book(), [cand, late], "2026-11-27")
        self.assertEqual((snap["satellite"]["open_positions"], snap["satellite"]["trades"]), (1, []))
        self.assertEqual(snap["series"][-1]["date"], "2026-11-27")
        full = paper.compute(self.config, book(), [cand, late])
        self.assertEqual([t["event_id"] for t in full["satellite"]["trades"]], ["a"])
        self.assertEqual(full["satellite"]["open_positions"], 1)

    def test_candidates_are_not_modified(self):
        days = [d for d in DAYS if d >= "2026-11-23"]
        cand = {"event_id": "a", "symbol": "AAA", "signal_date": days[0], "priority": 0, "entry_date": days[1], "entry_price": 100.0,
                "stop": 90.0, "fills": [(days[-1], 90.0, 1.0)], "data_ended": False, "closes": [(d, 100.0) for d in days[1:]]}
        before = json.dumps(cand)
        paper.compute(self.config, book(), [cand], "2026-11-27")
        self.assertEqual(json.dumps(cand), before)

    def test_nothing_settled_yet(self):
        self.assertIsNone(paper.compute(self.config, book(), [], "2026-10-23"))


class ForwardTests(unittest.TestCase):
    def prices(self):
        symbols = {"SPY", "TLT", "GLD", "SHY", "AGG"} | set(SLEEVES)
        one = book()["SHY"]
        return {s: {**one, "open": [100 * 1.0003 ** i for i in range(len(DAYS))], "close": [100 * 1.0003 ** i for i in range(len(DAYS))]} for s in symbols}

    def run_main(self, now):
        with mock.patch.object(forward, "fetch_prices", return_value=self.prices()), \
             mock.patch.object(forward, "publish") as publish, mock.patch("builtins.print"):
            forward.main(["--publish"], now=utc(now))
        return publish.call_args[0][1]

    def test_late_run_after_the_close_stays_on_the_previous_session(self):
        self.assertEqual(self.run_main("2026-11-30T21:24:50")["as_of"], "2026-11-27")

    def test_normal_morning_run_is_unchanged(self):
        config = json.loads((ROOT / "research/lab/forward/config.json").read_text())
        self.assertEqual(self.run_main("2026-12-01T04:37:43"), forward.compute(config, self.prices()))

    def test_inside_the_window_nothing_is_published(self):
        with mock.patch.object(forward, "fetch_prices") as fetch, mock.patch.object(forward, "publish") as publish, mock.patch("builtins.print"):
            forward.main(["--publish"], now=utc("2026-12-01T00:17:00"))
        fetch.assert_not_called(); publish.assert_not_called()


if __name__ == "__main__":
    unittest.main()
