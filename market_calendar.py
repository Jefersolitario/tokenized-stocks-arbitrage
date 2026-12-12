"""US cash-market calendar for the paper test (PAPER_RULE.md, Addendum 6). Standard library only.

Which days are sessions, and when each session's cash close is (16:00 New York, 13:00 on a half day). Used from the
weekend of 13 Dec 2026 on, instead of the dates in the outside price file.

Source: the NYSE holidays and early closes published at https://www.nyse.com/markets/hours-calendars, read on
12 Dec 2026, for 2026 and 2027. Dates outside FIRST..LAST raise an error instead of guessing: extend the tables (with a
dated addendum) before then. A closure the exchange announces at short notice must be added the same way.
"""
import datetime as dt
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
FIRST, LAST = dt.date(2026, 1, 1), dt.date(2027, 12, 31)
HOLIDAYS = {
    dt.date(2026, 1, 1), dt.date(2026, 1, 19), dt.date(2026, 2, 16), dt.date(2026, 4, 3), dt.date(2026, 5, 25),
    dt.date(2026, 6, 19), dt.date(2026, 7, 3), dt.date(2026, 9, 7), dt.date(2026, 11, 26), dt.date(2026, 12, 25),
    dt.date(2027, 1, 1), dt.date(2027, 1, 18), dt.date(2027, 2, 15), dt.date(2027, 3, 26), dt.date(2027, 5, 31),
    dt.date(2027, 6, 18), dt.date(2027, 7, 5), dt.date(2027, 9, 6), dt.date(2027, 11, 25), dt.date(2027, 12, 24),
}
EARLY_CLOSES = {dt.date(2026, 11, 27), dt.date(2026, 12, 24), dt.date(2027, 11, 26)}     # cash close at 13:00


class OutsideCalendar(ValueError):
    pass


def _check(d):
    if not FIRST <= d <= LAST:
        raise OutsideCalendar(f"{d} is outside the calendar in market_calendar.py ({FIRST} to {LAST}); extend it first")


def is_session(d):
    _check(d)
    return d.weekday() < 5 and d not in HOLIDAYS


def close_hm(d):
    """New York (hour, minute) of the cash close of session d."""
    if not is_session(d):
        raise ValueError(f"{d} is not a session")
    return (13, 0) if d in EARLY_CLOSES else (16, 0)


def close_ms(d):
    hh, mm = close_hm(d)
    return int(dt.datetime(d.year, d.month, d.day, hh, mm, tzinfo=NY).timestamp() * 1000)


def previous_session(d):
    """Last session strictly before d."""
    x = d - dt.timedelta(days=1)
    while not is_session(x):
        x -= dt.timedelta(days=1)
    return x


def next_session(d):
    """First session strictly after d."""
    x = d + dt.timedelta(days=1)
    while not is_session(x):
        x += dt.timedelta(days=1)
    return x


def sessions_up_to(d, n):
    """The n sessions ending with session d, oldest first."""
    if not is_session(d):
        raise ValueError(f"{d} is not a session")
    out = [d]
    while len(out) < n:
        out.append(previous_session(out[-1]))
    return out[::-1]


def weekend(sunday):
    """The weekend that ends on `sunday`: its last session, that session's close, and whether the rule covers it
    (the reopening must be on the Monday, so that external pricing resumes on the Sunday evening)."""
    if sunday.weekday() != 6:
        raise ValueError(f"{sunday} is not a Sunday")
    last = previous_session(sunday)
    reopen = next_session(sunday)
    return {"last_session": last, "close_hm": close_hm(last), "close_ms": close_ms(last), "reopen": reopen,
            "in_rule": reopen == sunday + dt.timedelta(days=1)}
