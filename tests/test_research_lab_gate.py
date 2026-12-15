"""Late GitHub backup runs of the research lab skip the close-to-settlement gap instead of failing."""
import datetime as dt
import pathlib
import unittest

from research.lab.calendars import awaiting_settlement, nyse_close, skip_late_backup
from research.lab.run_queue import in_eod_window

UTC = dt.timezone.utc
WORKFLOW = pathlib.Path(__file__).resolve().parents[1] / ".github/workflows/research-lab.yml"


def utc(*parts):
    return dt.datetime(*parts, tzinfo=UTC)


class AwaitingSettlementTests(unittest.TestCase):
    def test_runs_that_failed_in_the_gap_are_skipped(self):
        # Red runs seen: 11-30 21:24, 12-07 21:51, 12-11 21:28 (snapshot guard), 12-12 01:30 (window guard).
        for now in (utc(2026, 11, 30, 21, 24), utc(2026, 12, 7, 21, 51), utc(2026, 12, 11, 21, 28), utc(2026, 12, 12, 1, 30)):
            self.assertTrue(awaiting_settlement(now), now)

    def test_runs_outside_the_gap_proceed(self):
        # Normal morning runs, late runs during the next session (12-08 15:58 and 20:23 were fine), weekends.
        for now in (utc(2026, 12, 12, 4, 30), utc(2026, 12, 12, 4, 45), utc(2026, 12, 8, 15, 58), utc(2026, 12, 8, 20, 23), utc(2026, 12, 13, 13, 0), utc(2026, 12, 14, 12, 0)):
            self.assertFalse(awaiting_settlement(now), now)

    def test_gap_ends_exactly_when_the_window_ends(self):
        self.assertTrue(awaiting_settlement(utc(2026, 12, 12, 4, 29, 59)))
        self.assertFalse(awaiting_settlement(utc(2026, 12, 12, 4, 30)))

    def test_close_follows_daylight_saving_and_early_closes(self):
        self.assertEqual(nyse_close("2026-12-11"), utc(2026, 12, 11, 21, 0))
        self.assertEqual(nyse_close("2026-07-15"), utc(2026, 7, 15, 20, 0))
        self.assertEqual(nyse_close("2026-12-24"), utc(2026, 12, 24, 18, 0))
        self.assertFalse(awaiting_settlement(utc(2026, 7, 15, 19, 59)))
        self.assertTrue(awaiting_settlement(utc(2026, 7, 15, 20, 0)))
        self.assertFalse(awaiting_settlement(utc(2026, 12, 24, 17, 59)))
        self.assertTrue(awaiting_settlement(utc(2026, 12, 24, 18, 0)))

    def test_holiday_and_naive_time(self):
        self.assertFalse(awaiting_settlement(utc(2026, 12, 25, 22, 0)))  # Christmas: no session closed that day
        with self.assertRaises(ValueError):
            awaiting_settlement(dt.datetime(2026, 12, 11, 21, 16))
        with self.assertRaises(ValueError):
            nyse_close("2026-12-12")


class SkipLateBackupTests(unittest.TestCase):
    def test_weekend_night_runs_that_failed_are_skipped(self):
        # Red runs after #197: the app-data step refused inside the window though no session was waiting.
        for now in (utc(2026, 12, 13, 0, 6), utc(2026, 12, 13, 23, 45)):
            self.assertFalse(awaiting_settlement(now), now)
            self.assertTrue(skip_late_backup(now), now)

    def test_the_gap_after_a_close_is_still_skipped(self):
        for now in (utc(2026, 11, 30, 21, 24), utc(2026, 12, 7, 21, 51), utc(2026, 12, 11, 21, 28), utc(2026, 12, 12, 1, 30), utc(2026, 12, 9, 23, 26)):
            self.assertTrue(skip_late_backup(now), now)

    def test_runs_that_succeeded_still_proceed(self):
        for now in (utc(2026, 12, 8, 15, 58), utc(2026, 12, 8, 20, 23), utc(2026, 12, 12, 20, 10), utc(2026, 12, 13, 19, 33), utc(2026, 12, 12, 4, 45), utc(2026, 12, 14, 12, 0)):
            self.assertFalse(skip_late_backup(now), now)

    def test_margin_before_the_window_and_its_end(self):
        # Sunday: no session waits, so only the window decides.
        self.assertFalse(skip_late_backup(utc(2026, 12, 13, 22, 59, 59)))
        self.assertTrue(skip_late_backup(utc(2026, 12, 13, 23, 0)))
        self.assertTrue(skip_late_backup(utc(2026, 12, 14, 4, 29, 59)))
        self.assertFalse(skip_late_backup(utc(2026, 12, 14, 4, 30)))
        with self.assertRaises(ValueError):
            skip_late_backup(dt.datetime(2026, 12, 13, 23, 45))

    def test_window_matches_the_publishers_guard(self):
        # The gate keeps its own copy of the window so its sparse checkout stays small; it must not drift.
        from research.lab import calendars
        start = utc(2026, 12, 13, 0, 0)
        for minute in range(0, 24 * 60, 7):
            now = start + dt.timedelta(minutes=minute)
            self.assertEqual(calendars._in_eod_window(now), in_eod_window(now), now)


class WorkflowGateTests(unittest.TestCase):
    def test_only_scheduled_runs_are_gated(self):
        text = WORKFLOW.read_text()
        self.assertIn("python3 -m research.lab.calendars skip-late-backup", text)
        self.assertIn('if [ "${{ github.event_name }}" != "schedule" ]; then echo "proceed=true"', text)
        run = text.split("\n  run:\n", 1)[1]
        self.assertTrue(run.startswith("    needs: gate\n    if: needs.gate.outputs.proceed == 'true'\n"))


if __name__ == "__main__":
    unittest.main()
