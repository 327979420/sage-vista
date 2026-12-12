"""Late GitHub backup runs of the research lab skip the close-to-settlement gap instead of failing."""
import datetime as dt
import pathlib
import unittest

from research.lab.calendars import awaiting_settlement, nyse_close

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


class WorkflowGateTests(unittest.TestCase):
    def test_only_scheduled_runs_are_gated(self):
        text = WORKFLOW.read_text()
        self.assertIn("python3 -m research.lab.calendars awaiting-settlement", text)
        self.assertIn('if [ "${{ github.event_name }}" != "schedule" ]; then echo "proceed=true"', text)
        run = text.split("\n  run:\n", 1)[1]
        self.assertTrue(run.startswith("    needs: gate\n    if: needs.gate.outputs.proceed == 'true'\n"))


if __name__ == "__main__":
    unittest.main()
