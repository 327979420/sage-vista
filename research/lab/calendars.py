"""Verified, offline exchange sessions; no third-party runtime dependencies.

Next/previous are strictly after/before the supplied ISO date. Unknown dates
outside the exported coverage raise rather than silently assuming weekdays.
"""
import bisect
import datetime as dt
from functools import lru_cache
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / 'data/calendars'
ALIASES = {'US': 'XNYS', 'NYSE': 'XNYS', 'HK': 'XHKG', 'HKEX': 'XHKG'}


@lru_cache(maxsize=2)
def _load(market):
    if market not in ('XNYS', 'XHKG'):
        raise ValueError(f'unknown market: {market}')
    data = json.loads((ROOT / f'{market.lower()}-2005-2030.json').read_text())
    payload = {k: data[k] for k in ('sessions', 'early_closes')}
    raw = json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()
    if hashlib.sha256(raw).hexdigest() != data['header']['sha256']:
        raise ValueError('calendar hash mismatch')
    if data['sessions'] != sorted(set(data['sessions'])):
        raise ValueError('calendar sessions not sorted and unique')
    return data


def _checked(market, day):
    day = dt.date.fromisoformat(str(day)).isoformat()
    data = _load(ALIASES.get(market.upper(), market.upper()))
    if not data['header']['start'] <= day <= data['header']['end']:
        raise ValueError(f'calendar date out of bounds: {day}')
    return data['sessions'], day


def is_session(market, day):
    sessions, day = _checked(market, day)
    i = bisect.bisect_left(sessions, day)
    return i < len(sessions) and sessions[i] == day


def next_session(market, day):
    sessions, day = _checked(market, day)
    i = bisect.bisect_right(sessions, day)
    if i == len(sessions):
        raise ValueError('next session outside calendar coverage')
    return sessions[i]


def previous_session(market, day):
    sessions, day = _checked(market, day)
    i = bisect.bisect_left(sessions, day) - 1
    if i < 0:
        raise ValueError('previous session outside calendar coverage')
    return sessions[i]


def last_session_of_month(market, day):
    sessions, day = _checked(market, day)
    i = bisect.bisect_right(sessions, day[:7] + '-31') - 1
    if i < 0 or sessions[i][:7] != day[:7]:
        raise ValueError('month outside calendar coverage')
    return sessions[i]


def settled_session(market, now):
    """Last session whose daily bar is final: the 23:30-04:30 UTC update window after its close has ended.

    A provider may serve a provisional bar minutes after the close; a record that keeps the first value it sees must not use it.
    """
    if now.tzinfo is None:
        raise ValueError('settled_session needs an aware time')
    day = (now.astimezone(dt.timezone.utc) - dt.timedelta(hours=4, minutes=30)).date().isoformat()
    return previous_session(market, day)


NYSE_CLOSE_LOCAL = dt.time(16, 0)


def nyse_close(day):
    """UTC close of an XNYS session: the exported early close, else 16:00 New York time."""
    from zoneinfo import ZoneInfo
    if not is_session('XNYS', day):
        raise ValueError(f'not an XNYS session: {day}')
    early = _load('XNYS')['early_closes'].get(day)
    if early:
        return dt.datetime.fromisoformat(early)
    local = dt.datetime.combine(dt.date.fromisoformat(day), NYSE_CLOSE_LOCAL, ZoneInfo('America/New_York'))
    return local.astimezone(dt.timezone.utc)


def awaiting_settlement(now):
    """True between an XNYS close and the end of the 23:30-04:30 UTC window that settles it.

    A run in that gap can only see a provisional bar for the session that just closed; the
    lab's guards then refuse to publish and the run fails. Scheduled backup runs skip it.
    """
    if now.tzinfo is None:
        raise ValueError('awaiting_settlement needs an aware time')
    from zoneinfo import ZoneInfo
    today = now.astimezone(ZoneInfo('America/New_York')).date().isoformat()
    if is_session('XNYS', today) and now >= nyse_close(today):
        closed = today
    else:
        closed = previous_session('XNYS', today)
    return closed > settled_session('XNYS', now)


LATE_BACKUP_MARGIN = dt.timedelta(minutes=30)


def _in_eod_window(t):
    """Same rule as run_queue.in_eod_window, kept here so the gate needs only this file."""
    t = t.astimezone(dt.timezone.utc)
    minutes = t.hour * 60 + t.minute
    return minutes >= 23 * 60 + 30 or minutes < 4 * 60 + 30


def skip_late_backup(now):
    """True when a late scheduled backup run of the research lab should not start.

    Either the last session is not settled yet, or the 23:30-04:30 UTC window is open or opens
    within 30 minutes: the app-data step refuses to publish inside it whatever the day, so late
    runs on weekend nights failed too (12-13 00:06 and 23:45 UTC). A run reaches that step
    4-10 minutes after it starts.
    """
    if now.tzinfo is None:
        raise ValueError('skip_late_backup needs an aware time')
    near_window = _in_eod_window(now) or _in_eod_window(now + LATE_BACKUP_MARGIN)
    return near_window or awaiting_settlement(now)


if __name__ == '__main__':
    import sys
    checks = {'awaiting-settlement': awaiting_settlement, 'skip-late-backup': skip_late_backup}
    if len(sys.argv) != 2 or sys.argv[1] not in checks:
        raise SystemExit('usage: python3 -m research.lab.calendars awaiting-settlement|skip-late-backup')
    print('true' if checks[sys.argv[1]](dt.datetime.now(dt.timezone.utc)) else 'false')
