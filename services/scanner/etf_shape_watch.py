"""Broad-market and sector ETF shapes: the daily picker's logic plus the 3W weekly structure. Observation only.

Daily: the daily picker's own evaluate_shape (three pushes + multi-bottom support; "retest" is the pullback after a
breakout) and the favourite-pattern v3 check, through daily_shape_picker.compare_symbol.
Weekly: the 3W weekly triangle structure at the last completed week, before its trigger: research/lab/triangle.py push
lines and bottoms, converging, with shape 1.5's pullback (10%..60% from the first push), flat-bottom (last bottom at
most 10% over the lowest) and three-year-low rules; "trigger" adds the 3W signal-week conditions (bullish week near the last bottom, weekly
MACD golden cross under the zero line after four weeks below). No trade plan is made.
3W excludes funds by design (triangle15.FUNDS): nothing here enters the 3W record, the paper account or any ranking.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path

from research.lab import buysystem as BS, calendars, triangle as T
from research.lab.v3weekly import pivots
from services.contracts.market_data import canonical_fingerprint
from services.scanner.cr056_daily import encoded, replace_bytes
from services.scanner.cr056_inputs import normalized_comparison_rows
from services.scanner.daily_shape_picker import compare_symbol, evaluate_shape
from services.scanner.favorite_pattern_tracker import _atr

VERSION = 'etf-shape-watch-v1'
HISTORY_DAYS = 2200  # about six years: 90-week push span plus the 156-week low check before the first push
WEEKLY_BARS_SHOWN = 120
# Broad market; the 11 S&P sector SPDRs (the standard sector set on StockCharts and Finviz); liquid US industry ETFs.
ETFS = (
    ('broad', 'SPY', '标普500', 'S&P 500'), ('broad', 'QQQ', '纳斯达克100', 'Nasdaq 100'),
    ('broad', 'DIA', '道琼斯', 'Dow Jones'), ('broad', 'IWM', '罗素2000', 'Russell 2000'),
    ('broad', 'MDY', '标普中盘400', 'S&P MidCap 400'), ('broad', 'RSP', '标普500等权', 'S&P 500 equal weight'),
    ('sector', 'XLK', '科技', 'Technology'), ('sector', 'XLC', '通信', 'Communication'),
    ('sector', 'XLY', '可选消费', 'Consumer discretionary'), ('sector', 'XLP', '必需消费', 'Consumer staples'),
    ('sector', 'XLE', '能源', 'Energy'), ('sector', 'XLF', '金融', 'Financials'), ('sector', 'XLV', '医疗', 'Health care'),
    ('sector', 'XLI', '工业', 'Industrials'), ('sector', 'XLB', '原材料', 'Materials'),
    ('sector', 'XLRE', '房地产', 'Real estate'), ('sector', 'XLU', '公用事业', 'Utilities'),
    ('industry', 'SMH', '半导体', 'Semiconductors'), ('industry', 'IGV', '软件', 'Software'),
    ('industry', 'XBI', '生物科技', 'Biotech'), ('industry', 'KRE', '地区银行', 'Regional banks'),
    ('industry', 'ITB', '住宅建筑', 'Homebuilders'), ('industry', 'XRT', '零售', 'Retail'),
    ('industry', 'XOP', '油气开采', 'Oil and gas E&P'), ('industry', 'XME', '金属矿业', 'Metals and mining'),
    ('industry', 'IYT', '运输', 'Transports'), ('industry', 'GDX', '金矿', 'Gold miners'),
)
AUDIT = {'future_data_used': False, 'account_connected': False, 'enters_3w_record': False, 'main_ranking_changed': False}
DAILY_KEYS = ('state', 'state_zh', 'shape_zh', 'bottom_confirmed', 'bottom', 'three_push', 'price', 'invalidation_price',
              'explanation_zh', 'window_fingerprint')


def week_complete(as_of):
    """The weekly bar holding `as_of` is complete when the next NYSE session falls in another ISO week."""
    nxt = calendars.next_session('US', as_of)
    return dt.date.fromisoformat(nxt).isocalendar()[:2] != dt.date.fromisoformat(as_of).isocalendar()[:2]


def weekly_structure(rows, *, as_of):
    """The 3W weekly structure at the last completed week. `rows` are adjusted daily rows ending on `as_of`."""
    series = {k: [r[k] for r in rows] for k in ('date', 'open', 'high', 'low', 'close', 'volume')}
    W = BS.periods(series, 'week')
    t = len(W['close']) - (1 if week_complete(as_of) else 2)
    if t < 80:
        return {'stage': 'none', 'reason': 'insufficient_weekly_history'}
    bars = [{'date': W['date'][k], 'open': W['open'][k], 'high': W['high'][k], 'low': W['low'][k],
             'close': W['close'][k]} for k in range(t + 1)]
    saved = T.P['span']
    T.P['span'] = (10, 90)  # shape 1.5, as triangle15.signals sets it
    try:
        highs = pivots([b['high'] for b in bars], 'high')
        best = None
        for ln in T.push_lines(bars, highs, t, broken=None):
            bots = T.bottoms_of(bars, ln['pushes'], t + 1)
            if not bots or len(bots) < 2 or not T.converging(ln['line'], bots, ln['pushes'][0], t):  # bottoms_of may return None
                continue
            first = bars[ln['pushes'][0]]['high']
            lowest = min(v for _, v in bots)
            pullback = (first - lowest) / first
            if not (T.P['min_pullback'] <= pullback <= 0.60 and bots[-1][1] <= lowest * 1.10):
                continue
            h1 = ln['pushes'][0]  # shape 1.5: the lowest bottom may not undercut the prior three years' low by over 10%
            if lowest < min(b['low'] for b in bars[max(0, h1 - 156):h1 + 1]) * 0.9:
                continue
            if best is None or ln['pushes'][-1] > best['pushes'][-1]:
                best = {**ln, 'bottoms': bots, 'pullback': pullback}
    finally:
        T.P['span'] = saved
    hist = [a - b for a, b in zip(W['dif'], W['dea'])]
    macd = {'dif': round(W['dif'][t], 4), 'dea': round(W['dea'][t], 4), 'hist': round(hist[t], 4)}
    week = {'week_end': W['date'][t], 'close': round(bars[t]['close'], 4), 'macd': macd}
    if best is None:
        return {'stage': 'none', **week}
    line_now = best['line'](t)
    atr = _atr(bars)
    last_bottom = best['bottoms'][-1][1]
    trigger = (bars[t]['close'] > bars[t]['open'] and bars[t]['low'] <= last_bottom + 1.5 * atr[t]
               and hist[t] > 0 and all(hist[j] < 0 for j in range(t - 4, t)) and W['dif'][t] < 0)
    broken = bars[t]['close'] > line_now * 1.01
    stage = 'broken' if broken else 'trigger' if trigger else 'pullback'
    start = max(0, min(best['pushes'][0] - 10, t + 1 - WEEKLY_BARS_SHOWN))
    point = lambda i, price: {'date': bars[i]['date'], 'price': round(price, 4)}
    return {'stage': stage, **week, 'pullback_pct': round(best['pullback'] * 100, 1),
            'pushes': [point(i, bars[i]['high']) for i in best['pushes']],
            'bottoms': [point(i, v) for i, v in best['bottoms']],
            'line_now': round(line_now, 4), 'last_bottom': round(last_bottom, 4),
            'chart': [{k: (round(b[k], 4) if k != 'date' else b[k]) for k in ('date', 'open', 'high', 'low', 'close')}
                      for b in bars[start:]]}


def evaluate(group, symbol, name_zh, name_en, raw, *, as_of):
    """One ETF row; a missing or stale price is reported, never guessed."""
    base = {'group': group, 'symbol': symbol, 'name_zh': name_zh, 'name_en': name_en}
    prefix = [r for r in raw if r.get('date') and r['date'] <= as_of]
    if not prefix or prefix[-1]['date'] != as_of:
        return {**base, 'unavailable': True, 'reason': 'no_price_for_as_of'}
    digest = hashlib.sha256(encoded(prefix)).hexdigest()
    try:
        daily = compare_symbol(symbol, prefix, as_of=as_of, source_sha256=digest)
        rows = normalized_comparison_rows(prefix, as_of=as_of)
        weekly = weekly_structure(rows, as_of=as_of)
    except (ValueError, TypeError, KeyError, IndexError) as error:
        return {**base, 'unavailable': True, 'reason': str(error)[:120]}
    old = daily['old']
    row = {**base, **{k: daily[k] for k in DAILY_KEYS}, 'source_sha256': digest,
           'favorite': {'stage': old['stage'], 'stage_zh': old['stage_zh'], 'match_count': old['match_count']},
           'weekly': weekly}
    if daily['selected']:
        row['chart'] = daily['chart']
    row['notable'] = daily['state'] == 'retest' or weekly['stage'] in ('pullback', 'trigger')
    return row


def build(raw_by_symbol, *, as_of):
    rows = [evaluate(g, s, zh, en, raw_by_symbol.get(s) or [], as_of=as_of) for g, s, zh, en in ETFS]
    live = [r for r in rows if not r.get('unavailable')]
    counts = {'weekly_pullback': sum(r['weekly']['stage'] == 'pullback' for r in live),
              'weekly_trigger': sum(r['weekly']['stage'] == 'trigger' for r in live),
              'daily_retest': sum(r['state'] == 'retest' for r in live),
              'unavailable': len(rows) - len(live)}
    payload = {'version': VERSION, 'as_of': as_of, 'result_role': 'etf_shape_observation',
               'weekly_complete': week_complete(as_of), 'counts': counts, 'rows': rows, 'audit': AUDIT,
               'source_identity': canonical_fingerprint({r['symbol']: r.get('source_sha256') for r in rows}),
               'purpose_zh': '大盘和行业 ETF 的日线、周线三推回调观察，供人工核图；不是信号，不进 3W 记录和模拟账户。'}
    payload['content_fingerprint'] = canonical_fingerprint(payload)
    return validate(payload, as_of)


def validate(payload, as_of):
    if payload.get('version') != VERSION or payload.get('as_of') != as_of:
        raise ValueError('etf_watch_version_or_date_mismatch')
    if payload.get('result_role') != 'etf_shape_observation' or payload.get('audit') != AUDIT:
        raise ValueError('etf_watch_role_or_audit_mismatch')
    plain = {k: v for k, v in payload.items() if k != 'content_fingerprint'}
    if canonical_fingerprint(plain) != payload.get('content_fingerprint'):
        raise ValueError('etf_watch_content_hash_mismatch')
    if [r['symbol'] for r in payload['rows']] != [s for _, s, _, _ in ETFS]:
        raise ValueError('etf_watch_universe_mismatch')
    live = [r for r in payload['rows'] if not r.get('unavailable')]
    if len(payload['rows']) - len(live) != payload['counts']['unavailable']:
        raise ValueError('etf_watch_counts_mismatch')
    for row in live:
        if row.get('chart'):
            facts = evaluate_shape(row['chart'], as_of=as_of)
            if any(facts[k] != row[k] for k in DAILY_KEYS):
                raise ValueError('etf_watch_daily_fact_mismatch:' + row['symbol'])
        if row['weekly']['stage'] not in ('none', 'pullback', 'trigger', 'broken'):
            raise ValueError('etf_watch_weekly_stage_unknown')
    return payload


def fetch(symbol, *, as_of):
    from services.scanner.eodhd import prices
    start = (dt.date.fromisoformat(as_of) - dt.timedelta(days=HISTORY_DAYS)).isoformat()
    return prices(symbol, start=start, end=as_of)


def publish(payload, path):
    content = encoded(payload)
    changed = not path.exists() or path.read_bytes() != content
    if changed:
        replace_bytes(path, content)
    return {'result': 'updated' if changed else 'already_current', 'changed': changed, 'as_of': payload['as_of'],
            **payload['counts']}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--as-of', required=True)
    parser.add_argument('--out', default='public/etf-shape-watch.json')
    args = parser.parse_args(argv)
    raw = {}
    for _, symbol, _, _ in ETFS:
        try:
            raw[symbol] = fetch(symbol, as_of=args.as_of)
        except RuntimeError:
            raw[symbol] = []  # reported per row as unavailable
    payload = build(raw, as_of=args.as_of)
    if payload['counts']['unavailable'] == len(ETFS):
        raise SystemExit('no ETF prices for ' + args.as_of)
    print(json.dumps(publish(payload, Path(args.out)), ensure_ascii=False))


if __name__ == '__main__':
    main()
