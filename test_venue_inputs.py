"""Offline checks of the venue inputs (PAPER_RULE.md, Addendum 6): calendar, hedge ratio, reference guard.
python test_venue_inputs.py      (no network, no files written; the weekly job runs it before working out a weekend)"""
import datetime as dt

import numpy as np

import fetch_history as fh
import market_calendar as cal
import paper_eval as pe

D = dt.date
UTC = dt.timezone.utc


def utc(ms):
    return dt.datetime.fromtimestamp(ms / 1000, UTC)


def test_calendar():
    w = cal.weekend(D(2026, 11, 22))
    assert w["last_session"] == D(2026, 11, 20) and w["close_hm"] == (16, 0) and w["in_rule"]
    assert utc(w["close_ms"]) == dt.datetime(2026, 11, 20, 21, 0, tzinfo=UTC)
    w = cal.weekend(D(2026, 11, 29))                     # Thanksgiving Thursday, half day on Friday
    assert w["last_session"] == D(2026, 11, 27) and w["close_hm"] == (13, 0) and w["in_rule"]
    assert utc(w["close_ms"]) == dt.datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
    assert not cal.is_session(D(2026, 11, 26))
    w = cal.weekend(D(2026, 12, 13))
    assert w["last_session"] == D(2026, 12, 11) and w["close_hm"] == (16, 0) and w["in_rule"]
    w = cal.weekend(D(2026, 12, 27))                     # Christmas Friday: the last session is Thursday 24 Dec, 13:00
    assert w["last_session"] == D(2026, 12, 24) and w["close_hm"] == (13, 0) and w["in_rule"] and w["reopen"] == D(2026, 12, 28)
    w = cal.weekend(D(2027, 1, 3))                       # New Year's Day Friday: Thursday 31 Dec, full day
    assert w["last_session"] == D(2026, 12, 31) and w["close_hm"] == (16, 0) and w["in_rule"]
    w = cal.weekend(D(2027, 1, 17))                      # Monday 18 Jan is a holiday: left out
    assert w["last_session"] == D(2027, 1, 15) and w["reopen"] == D(2027, 1, 19) and not w["in_rule"]
    assert not cal.weekend(D(2027, 2, 14))["in_rule"]    # Monday 15 Feb is a holiday
    assert cal.weekend(D(2027, 2, 21))["in_rule"]
    assert cal.sessions_up_to(D(2026, 11, 30), 3) == [D(2026, 11, 25), D(2026, 11, 27), D(2026, 11, 30)]
    for bad in (D(2025, 12, 31), D(2028, 1, 3)):
        try:
            cal.is_session(bad)
            raise AssertionError("outside the calendar must raise")
        except cal.OutsideCalendar:
            pass
    try:
        cal.weekend(D(2026, 12, 12))
        raise AssertionError("not a Sunday must raise")
    except ValueError:
        pass
    want = fh.wanted_closes(D(2026, 12, 11))
    assert want[cal.close_ms(D(2026, 11, 27)) - pe.H] == D(2026, 11, 27) and max(want.values()) == D(2026, 12, 11)
    assert len(cal.sessions_up_to(D(2026, 12, 11), 61)) == 61 and min(want.values()) <= cal.sessions_up_to(D(2026, 12, 11), 61)[0]


def series(window, x_ret, y_ret, x0=100.0, y0=50.0):
    """closes {(coin, date): (close, trades, volume)} from daily returns."""
    c, x, y = {}, x0, y0
    for i, d in enumerate(window):
        if i:
            x *= 1 + x_ret[i - 1]
            y *= 1 + y_ret[i - 1]
        c[(pe.INDEX, d)] = (x, 500, 1.0)
        c[("xyz:S", d)] = (y, 500, 1.0)
    return c


def test_hedge_ratio():
    window = cal.sessions_up_to(D(2026, 12, 11), 61)
    rng = np.random.default_rng(1)
    x = rng.normal(0, 0.01, 60)
    noise = rng.normal(0, 0.002, 60)
    b, n, drop = pe.venue_beta(series(window, x, 1.5 * x + noise), "xyz:S", window)
    assert n == 60 and drop == 0 and abs(b - 1.5) < 0.05, b
    b, n, _ = pe.venue_beta(series(window, x, 5.0 * x), "xyz:S", window)
    assert b == 3.0                                          # clipped above
    b, n, _ = pe.venue_beta(series(window, x, -1.0 * x), "xyz:S", window)
    assert b == 0.0                                          # clipped below
    c = series(window, x, 1.5 * x + noise)
    for d in window[:30]:                                    # 30 returns left: still estimated
        del c[("xyz:S", d)]
    b, n, _ = pe.venue_beta(c, "xyz:S", window)
    assert n == 30 and abs(b - 1.5) < 0.1
    del c[("xyz:S", window[30])]                             # 29 returns: fallback
    assert pe.venue_beta(c, "xyz:S", window)[:2] == (1.0, 29)
    c = series(window, x, 1.5 * x + noise)
    del c[(pe.INDEX, window[40])]                            # a missing index close removes the two returns around it
    assert pe.venue_beta(c, "xyz:S", window)[1] == 58
    # an 8-for-1 split on the 30th session: the unadjusted venue price drops to an eighth
    y = 1.5 * x + noise
    y_split = y.copy()
    y_split[29] = (1 + y[29]) / 8 - 1
    b_f, n_f, drop_f = pe.venue_beta(series(window, x, y_split), "xyz:S", window)
    b_raw, _, _ = pe.venue_beta(series(window, x, y_split), "xyz:S", window, max_abs_ret=None)
    assert drop_f == 1 and n_f == 59 and abs(b_f - 1.5) < 0.05, b_f
    assert abs(b_raw - 1.5) > 0.5, b_raw                     # without the 40% filter the split wrecks the estimate
    b_rev, _, drop_rev = pe.venue_beta(series(window, x, np.where(np.arange(60) == 10, 7.0, y)), "xyz:S", window)
    assert drop_rev == 1 and abs(b_rev - 1.5) < 0.05         # a 1-for-8 reverse split (+700%) too


class FakeRec:
    """Just enough of paper_eval.Recording: flat books 10 bps wide at 19:00 and 22:00, mids every 5 s."""

    def __init__(self, sunday, mids):
        self.mids, self.hour, self.books = mids, {}, {}
        for coin, m in mids.items():
            for t in (pe.ny_ms(sunday, 19), pe.ny_ms(sunday, 22)):
                lv = lambda f: "|".join(f"{m * f:.6f}:1000000" for _ in range(1))  # noqa: E731
                self.books.setdefault(coin, []).append({"recv_ms": str(t + 5000), "bids": lv(0.9995), "asks": lv(1.0005)})

    def mid_at(self, coin, t):
        return self.mids.get(coin)

    def books_from(self, coin, t):
        return (r for r in self.books.get(coin, []) if int(r["recv_ms"]) >= t)

    def funding_before(self, coin, t):
        return 0.0


def test_reference_guard():
    sunday = D(2026, 12, 13)
    window = cal.sessions_up_to(D(2026, 12, 11), 61)
    closes = {}
    for i, d in enumerate(window):
        closes[(pe.INDEX, d)] = (100.0 * (1 + 0.001 * (i % 3)), 900, 5.0)
        for coin in ("xyz:THIN", "xyz:OK", "xyz:SPLT"):
            closes[(coin, d)] = (10.0, 300, 100.0)
    last = window[-1]
    closes[("xyz:THIN", last)] = (10.0, 19, 100.0)          # 19 trades in the closing candle: skipped
    closes[("xyz:OK", last)] = (10.0, 20, 100.0)            # 20: used
    mids = {pe.INDEX: closes[(pe.INDEX, last)][0], "xyz:THIN": 10.5, "xyz:OK": 10.5, "xyz:SPLT": 1.25, "xyz:NOREF": 10.5}
    rec = FakeRec(sunday, mids)
    out, s = pe.evaluate_venue(sunday, rec, closes, {})
    assert s["skipped"]["thin_reference"] == ["THIN"] and s["skipped"]["no_reference"] == ["NOREF"]
    assert sorted(s["skipped"]["split_suspect"]) == ["SPLT/primary", "SPLT/signal_18", "SPLT/usd_10000"]
    prim = [r for r in out if r["cell"] == "primary"]
    assert [r["coin"] for r in prim] == ["xyz:OK"] and prim[0]["d"] == -1 and prim[0]["rule_row"] == 1 and prim[0]["reference_trades"] == 20
    assert abs(prim[0]["signal_pct"] - 5.0) < 1e-9 and s["last_session"] == "2026-12-11" and s["cash_close_new_york"] == "16:00"
    out2, s2 = pe.evaluate_venue(sunday, rec, closes, {}, min_ref_trades=0)
    assert sorted({r["coin"] for r in out2}) == ["xyz:OK", "xyz:THIN"] and not s2["skipped"]["thin_reference"]
    try:
        pe.evaluate_venue(D(2027, 1, 17), rec, closes, {})
        raise AssertionError("a weekend without a Monday session must be refused")
    except pe.NotRuleWeekend:
        pass


if __name__ == "__main__":
    test_calendar()
    test_hedge_ratio()
    test_reference_guard()
    print("venue inputs: all checks passed")
