"""Research only: fetches the venue's hourly candles that the paper rule needs from the weekend of 13 Dec 2026 on
(PAPER_RULE.md, Addendum 6), for one recorded Sunday. Standard library only; public market-data endpoint, no key.

For every contract of the recording (the index contract xyz:XYZ100 and the stock contracts; not xyz:SP500) it asks
for about 100 days of 1-hour candles ending at the cash close of the last session before the weekend, and keeps only
the candle that ends at each cash close (market_calendar.py): its close, trade count and volume. Nothing after that
close is kept, so the file does not depend on the day it is fetched.

It runs after the recording has finished, in its own job of the workflow: it never runs inside the recorder.
Requests go through the recorder's own helper (record_quotes.post: honest User-Agent, back-off on HTTP 429, stop on a
refusal) and are paced at PAUSE seconds. The venue's published limit is 1,200 weight a minute per address; a candle
request weighs 20 plus more per 60 candles returned, so a 100-day request (about 2,400 candles) weighs about 60, and
one every 6 s is about 600 a minute.

Usage:
  python fetch_history.py 2026-12-13           writes quotes/2026-12-13/closes_RUN.csv.gz and closes_RUN.json
  python fetch_history.py --smoke DIR           3 contracts, last session before today, written to DIR (a test)

It refuses to run when the folder already holds a closes_*.csv.gz (recordings are append-only), and writes nothing
when any contract could not be fetched (exit 1): run it again later. RUN is "r" and the GitHub run number.
"""
import argparse
import csv
import datetime as dt
import gzip
import json
import os
import pathlib
import sys
import time

import market_calendar as cal
import record_quotes as rq

VERSION = "1.0"
HERE = pathlib.Path(__file__).resolve().parent
INDEX = "xyz:XYZ100"
DAYS = 100
PAUSE = 6.0
H = 3_600_000
HEADER = ["coin", "date", "t", "c", "n", "v"]


def coins_of(folder):
    """Contracts of the full recording(s) in the folder, index first, without xyz:SP500."""
    coins = []
    for p in sorted(folder.glob("run_*.json")):
        info = json.loads(p.read_text())
        if info.get("mode") == "full":
            coins += [c for c in info.get("coins", []) if c not in coins]
    coins = [c for c in coins if c != "xyz:SP500"]
    if INDEX not in coins:
        raise SystemExit(f"no full recording of {INDEX} in {folder}")
    return [INDEX] + [c for c in coins if c != INDEX]


def wanted_closes(last):
    """{t of the candle ending at the close: session date} for every session in the DAYS days up to `last`."""
    out, d = {}, last
    first = last - dt.timedelta(days=DAYS)
    while d >= first and d >= cal.FIRST:
        if cal.is_session(d):
            out[cal.close_ms(d) - H] = d
        d -= dt.timedelta(days=1)
    return out


def fetch(coins, last, folder, tag):
    end_ms = cal.close_ms(last)
    start_ms = end_ms - DAYS * 86_400_000
    want = wanted_closes(last)
    rows, per_coin, failed = [], {}, []
    t0 = time.time()
    for i, coin in enumerate(coins):
        got = None
        for attempt in range(3):
            got = rq.post({"type": "candleSnapshot", "req": {"coin": coin, "interval": "1h", "startTime": start_ms, "endTime": end_ms}},
                          timeout=30, attempts=2)
            if isinstance(got, list) or rq.state["stop"]:
                break
            time.sleep(PAUSE * (attempt + 2))
        if rq.state["stop"]:
            rq.log("refused by the venue: stopping, nothing written")
            return None
        if not isinstance(got, list):
            failed.append(coin)
            per_coin[coin] = None
        else:
            kept = 0
            for k in got:
                t = int(k.get("t"))
                if t in want and t + H <= end_ms:
                    rows.append([coin, want[t].isoformat(), t, k.get("c"), k.get("n"), k.get("v")])
                    kept += 1
            per_coin[coin] = {"candles": len(got), "closes": kept}
        if i % 10 == 0:
            rq.log(f"{i + 1}/{len(coins)} {coin}: {per_coin[coin]}; requests {rq.stats['requests']}, 429s {rq.stats['http_429']}")
        time.sleep(PAUSE)
    meta = {"version": VERSION, "run": tag, "fetched_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "last_session": last.isoformat(), "close_ms": end_ms, "request": {"interval": "1h", "startTime": start_ms, "endTime": end_ms},
            "sessions_wanted": len(want), "per_coin": per_coin, "failed": failed, "seconds": round(time.time() - t0),
            "stats": {k: rq.stats[k] for k in ("requests", "errors", "http_429", "refused")}}
    if failed:
        rq.log(f"could not fetch {len(failed)} contract(s): {' '.join(failed)}; nothing written")
        print(json.dumps(meta, indent=1))
        return None
    rows.sort(key=lambda r: (r[0], r[2]))
    tmp = folder / f".closes_{tag}.csv.gz.part"
    with gzip.open(tmp, "wt", encoding="utf-8", newline="", compresslevel=9) as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerows(rows)
    (folder / f"closes_{tag}.json").write_text(json.dumps(meta, indent=1) + "\n")
    tmp.rename(folder / f"closes_{tag}.csv.gz")
    rq.log(f"wrote {len(rows)} closes of {len(coins)} contracts to {folder / f'closes_{tag}.csv.gz'} in {meta['seconds']} s; "
           f"requests {rq.stats['requests']}, errors {rq.stats['errors']}, 429s {rq.stats['http_429']}")
    return folder / f"closes_{tag}.csv.gz"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("date", nargs="?")
    ap.add_argument("--smoke")
    a = ap.parse_args()
    tag = "r" + os.environ.get("GITHUB_RUN_ID", dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S"))
    if a.smoke:
        folder = pathlib.Path(a.smoke)
        folder.mkdir(parents=True, exist_ok=True)
        last = cal.previous_session(dt.datetime.now(cal.NY).date())
        coins = [INDEX, "xyz:TSLA", "xyz:NVDA"]
    else:
        sunday = dt.date.fromisoformat(a.date)
        folder = HERE / "quotes" / a.date
        last = cal.weekend(sunday)["last_session"]
        coins = coins_of(folder)
    have = sorted(folder.glob("closes_*.csv.gz"))
    if have:
        rq.log(f"{have[0].name} is already there: nothing fetched (recordings are never rewritten)")
        return 0
    rq.log(f"fetching {DAYS} days of 1-hour candles up to the close of {last} for {len(coins)} contracts, one request every {PAUSE:.0f} s")
    return 0 if fetch(coins, last, folder, tag) else 1


if __name__ == "__main__":
    sys.exit(main())
