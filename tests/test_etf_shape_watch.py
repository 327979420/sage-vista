"""ETF shape watch: the 3W weekly structure before its trigger, the shared daily facts, and fail-soft publishing."""
import copy
import datetime as dt
import json
import pathlib
import tempfile
import unittest

from research.lab import calendars
from services.contracts.market_data import canonical_fingerprint
from services.scanner import etf_shape_watch as E
from services.scanner.cr056_inputs import normalized_comparison_rows

AS_OF = '2026-12-18'  # a Friday: its week is complete
WORKFLOW = pathlib.Path(__file__).parents[1] / '.github/workflows/daily-eod.yml'


def synthetic(keys, *, as_of=AS_OF, weeks=300):
    """Daily raw rows whose weekly closes follow straight lines between (week, close) key points."""
    sessions = [d for d in calendars._load('XNYS')['sessions'] if d <= as_of]
    by_week = {}
    for day in sessions:
        by_week.setdefault(dt.date.fromisoformat(day).isocalendar()[:2], []).append(day)
    weeks_list = [by_week[k] for k in sorted(by_week)][-weeks:]
    points = sorted(keys.items())

    def level(w):
        for (a, va), (b, vb) in zip(points, points[1:]):
            if a <= w <= b:
                return va + (vb - va) * (w - a) / (b - a)
        return points[0][1] if w < points[0][0] else points[-1][1]

    rows, previous = [], level(0)
    for w, days in enumerate(weeks_list):
        target = level(w)
        for i, day in enumerate(days, 1):
            close = previous + (target - previous) * i / len(days)
            last = rows[-1]['close'] if rows else close
            opening = (last + close) / 2
            rows.append({'date': day, 'open': round(opening, 4), 'high': round(max(opening, close) + 0.1, 4),
                         'low': round(min(opening, close) - 0.1, 4), 'close': round(close, 4),
                         'adjusted_close': round(close, 4), 'volume': 2_000_000})
        previous = target
    return rows


# Flat for four years, then a rise to H1, three falling pushes and flat bottoms near 111.
PULLBACK = {0: 100, 200: 100, 240: 130, 252: 111, 264: 125, 276: 111, 288: 121.5, 299: 112}
BROKEN = {**PULLBACK, 298: 112, 299: 124}
FLAT = {0: 100, 299: 100.5}


class WeeklyStructureTests(unittest.TestCase):
    def weekly(self, keys):
        rows = normalized_comparison_rows(synthetic(keys), as_of=AS_OF)
        return E.weekly_structure(rows, as_of=AS_OF)

    def test_three_falling_pushes_with_flat_bottoms_is_a_pullback(self):
        w = self.weekly(PULLBACK)
        self.assertEqual(w['stage'], 'pullback')
        self.assertEqual(len(w['pushes']), 3)
        self.assertGreaterEqual(len(w['bottoms']), 2)
        self.assertTrue(10 <= w['pullback_pct'] <= 20)
        self.assertLess(w['close'], w['line_now'])
        self.assertEqual(w['week_end'], AS_OF)
        self.assertTrue(w['chart'] and w['chart'][-1]['date'] == AS_OF)

    def test_a_close_over_the_push_line_is_broken(self):
        self.assertEqual(self.weekly(BROKEN)['stage'], 'broken')

    def test_no_pushes_no_structure(self):
        w = self.weekly(FLAT)
        self.assertEqual(w['stage'], 'none')
        self.assertNotIn('chart', w)

    def test_a_pullback_under_ten_percent_does_not_count(self):
        shallow = {0: 100, 200: 100, 240: 130, 252: 121, 264: 128, 276: 121, 288: 126.5, 299: 122}
        self.assertEqual(self.weekly(shallow)['stage'], 'none')

    def test_the_shared_span_setting_is_restored(self):
        saved = E.T.P['span']
        try:
            E.T.P['span'] = (10, 104)  # triangle.py's own default, which other research code relies on
            self.weekly(PULLBACK)
            self.assertEqual(E.T.P['span'], (10, 104))
        finally:
            E.T.P['span'] = saved

    def test_an_incomplete_week_is_not_judged(self):
        self.assertTrue(E.week_complete('2026-12-18'))
        self.assertFalse(E.week_complete('2026-12-17'))
        self.assertTrue(E.week_complete('2026-04-02'))  # Good Friday 2026-04-03: Thursday ends the week
        rows = normalized_comparison_rows(synthetic(PULLBACK, as_of='2026-12-17'), as_of='2026-12-17')
        self.assertLess(E.weekly_structure(rows, as_of='2026-12-17')['week_end'], '2026-12-17')


class PayloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = synthetic(PULLBACK)
        cls.raw = {s: raw for _, s, _, _ in E.ETFS}
        cls.payload = E.build(cls.raw, as_of=AS_OF)

    def reseal(self, payload):
        payload['content_fingerprint'] = canonical_fingerprint({k: v for k, v in payload.items() if k != 'content_fingerprint'})
        return payload

    def test_every_etf_is_reported_in_order_and_marked_notable(self):
        p = self.payload
        self.assertEqual([r['symbol'] for r in p['rows']], [s for _, s, _, _ in E.ETFS])
        self.assertEqual(p['counts']['weekly_pullback'], len(E.ETFS))
        self.assertTrue(all(r['notable'] for r in p['rows']))
        self.assertEqual(p['audit']['enters_3w_record'], False)

    def test_missing_or_stale_prices_are_reported_not_guessed(self):
        raw = dict(self.raw)
        raw['SPY'] = []
        raw['QQQ'] = [r for r in raw['QQQ'] if r['date'] < AS_OF]
        p = E.build(raw, as_of=AS_OF)
        rows = {r['symbol']: r for r in p['rows']}
        self.assertEqual(rows['SPY'], {'group': 'broad', 'symbol': 'SPY', 'name_zh': '标普500', 'name_en': 'S&P 500',
                                       'unavailable': True, 'reason': 'no_price_for_as_of'})
        self.assertTrue(rows['QQQ']['unavailable'])
        self.assertEqual(p['counts']['unavailable'], 2)

    def test_future_rows_are_ignored(self):
        later = self.raw['SPY'] + [{**self.raw['SPY'][-1], 'date': '2026-12-21', 'close': 999, 'adjusted_close': 999}]
        p = E.build({**self.raw, 'SPY': later}, as_of=AS_OF)
        self.assertEqual(p['rows'][0]['price'], self.payload['rows'][0]['price'])

    def test_validation_rejects_tampering(self):
        for change in (lambda p: p['rows'].pop(), lambda p: p['counts'].update(unavailable=3),
                       lambda p: p['audit'].update(enters_3w_record=True),
                       lambda p: p['rows'][0]['weekly'].update(stage='signal')):
            bad = self.reseal(change_copy(self.payload, change))
            with self.assertRaises(ValueError):
                E.validate(bad, AS_OF)
        unsealed = copy.deepcopy(self.payload)
        unsealed['rows'][0]['price'] = 1
        with self.assertRaises(ValueError):
            E.validate(unsealed, AS_OF)
        if self.payload['rows'][0].get('chart'):
            wrong = copy.deepcopy(self.payload)
            wrong['rows'][0]['state'] = 'retest'
            with self.assertRaises(ValueError):
                E.validate(self.reseal(wrong), AS_OF)

    def test_publish_is_idempotent(self):
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / 'etf-shape-watch.json'
            self.assertEqual(E.publish(self.payload, path)['result'], 'updated')
            self.assertEqual(E.publish(self.payload, path)['result'], 'already_current')
            self.assertEqual(json.loads(path.read_text())['as_of'], AS_OF)


def change_copy(payload, change):
    copied = copy.deepcopy(payload)
    change(copied)
    return copied


class WorkflowTests(unittest.TestCase):
    def test_daily_update_runs_the_watch_without_blocking_the_release(self):
        text = WORKFLOW.read_text()
        self.assertIn('python3 -m services.scanner.etf_shape_watch --as-of "${{ steps.update_result.outputs.as_of }}" '
                      '--out public/etf-shape-watch.json > etf-shape-result.json || echo \'{"result":"failed"}\' > etf-shape-result.json', text)
        self.assertIn('if [ -f public/etf-shape-watch.json ]; then git add public/etf-shape-watch.json; fi', text)
        # The release gate never reads the ETF result, so a failed watch cannot hold back the update.
        self.assertNotIn('etf-shape', text.split("python3 - <<'PYCODE'", 1)[1].split('PYCODE\n', 1)[0])


if __name__ == '__main__':
    unittest.main()
