"""Decides whether a recorded Sunday may be worked out and published by the weekly job (PAPER_RULE.md, Addendum 6).
Standard library only; reads local files; never fails the job: it says yes or no, and why.

  python paper_gate.py --run r123 [--record-result success]   after a recording job: the run that just recorded
  python paper_gate.py --date 2026-12-13                        by hand (Actions tab, input evaluate_date)

Yes only when all of these hold:
  - the recording is a full one (not the 150-second test), it ended, and the venue refused nothing (run_*.json);
    after a recording job, also that the job itself succeeded;
  - the date is a Sunday from 13 Dec 2026 on whose weekend the rule covers (market_calendar.py: the market reopens on
    the Monday), and results/paper/<date>_* does not exist yet;
  - books exist where the rule needs them: xyz:XYZ100 has a two-sided book within 60 s after 19:00 and after 22:00 and
    a mid within 30 s before 19:00, and at least 90% of the recorded stock contracts have a two-sided book in both
    windows.
Writes publish=true|false, date=..., smoke_dir=... to $GITHUB_OUTPUT when it is set.
"""
import argparse
import csv
import datetime as dt
import gzip
import json
import os
import pathlib
import sys

import market_calendar as cal

HERE = pathlib.Path(__file__).resolve().parent
QUOTES = HERE / "quotes"
INDEX = "xyz:XYZ100"
SWITCH = dt.date(2026, 12, 13)
BOOK_MAX_LATE, MID_MAX_AGE, MIN_SHARE = 60_000, 30_000, 0.90
csv.field_size_limit(10_000_000)


def ny_ms(day, hh):
    return int(dt.datetime(day.year, day.month, day.day, hh, 0, tzinfo=cal.NY).timestamp() * 1000)


def books_ok(folder, sunday, coins):
    t19, t22 = ny_ms(sunday, 19), ny_ms(sunday, 22)
    seen = {19: set(), 22: set()}
    for p in sorted(folder.glob("books_*.csv.gz")):
        for r in csv.DictReader(gzip.open(p, "rt")):
            t = int(r["recv_ms"])
            if not (r["bids"] and r["asks"]):
                continue
            if t19 <= t <= t19 + BOOK_MAX_LATE:
                seen[19].add(r["coin"])
            elif t22 <= t <= t22 + BOOK_MAX_LATE:
                seen[22].add(r["coin"])
    mid_ok = False
    for p in sorted(folder.glob("mids_*.csv.gz")):
        rd = csv.reader(gzip.open(p, "rt"))
        head = next(rd)
        if INDEX not in head:
            continue
        k = head.index(INDEX)
        for row in rd:
            if t19 - MID_MAX_AGE <= int(row[0]) <= t19 and row[k]:
                mid_ok = True
    stocks = [c for c in coins if c not in (INDEX, "xyz:SP500")]
    both = [c for c in stocks if c in seen[19] and c in seen[22]]
    why = []
    if INDEX not in seen[19] or INDEX not in seen[22]:
        why.append(f"no book of {INDEX} within 60 s after 19:00 ({INDEX in seen[19]}) and 22:00 ({INDEX in seen[22]})")
    if not mid_ok:
        why.append(f"no mid of {INDEX} within 30 s before 19:00")
    if not stocks or len(both) < MIN_SHARE * len(stocks):
        why.append(f"only {len(both)} of {len(stocks)} stock contracts have books at both 19:00 and 22:00 (need 90%)")
    return why, f"books at 19:00 and 22:00 for {len(both)} of {len(stocks)} stock contracts"


def check_date(sunday, runs):
    """runs: the run_*.json contents that vouch for the recording. Returns the reasons for no ([] = yes) and a note."""
    why = []
    if sunday.weekday() != 6:
        return [f"{sunday} is not a Sunday"], ""
    if sunday < SWITCH:
        return [f"{sunday} is before 13 Dec 2026: such weekends were worked out by hand with official inputs"], ""
    try:
        wk = cal.weekend(sunday)
    except cal.OutsideCalendar as e:
        return [str(e)], ""
    if not wk["in_rule"]:
        return [f"the market reopens on {wk['reopen']}, not on Monday: the rule leaves this weekend out"], ""
    have = sorted(p.name for p in (HERE / "results" / "paper").glob(f"{sunday}_*"))
    if have:
        return [f"already worked out: {', '.join(have)}"], ""
    for info in runs:
        if info.get("mode") != "full":
            why.append(f"run {info.get('run')} is a {info.get('mode')} run, not a full recording")
        if not info.get("ended_utc"):
            why.append(f"run {info.get('run')} did not finish (no ended_utc in its run file)")
        if (info.get("stats") or {}).get("refused", 0):
            why.append(f"the venue refused requests during run {info.get('run')}")
    if why:
        return why, ""
    coins = sorted({c for info in runs for c in info.get("coins", [])})
    more, note = books_ok(QUOTES / str(sunday), sunday, coins)
    return more, f"last session {wk['last_session']} (close {wk['close_hm'][0]:02d}:{wk['close_hm'][1]:02d} New York); {note}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run")
    ap.add_argument("--record-result", default="success")
    ap.add_argument("--date")
    a = ap.parse_args()
    out = {"publish": "false", "date": "", "smoke_dir": ""}
    why, note = [], ""
    if a.date:
        sunday = dt.date.fromisoformat(a.date)
        out["date"] = a.date
        runs = [json.loads(p.read_text()) for p in sorted((QUOTES / a.date).glob("run_*.json"))]
        full = [r for r in runs if r.get("mode") == "full"]
        if not full:
            why = [f"no full recording in quotes/{a.date}/"]
        else:
            finished = [r for r in full if r.get("ended_utc")]
            if any((r.get("stats") or {}).get("refused", 0) for r in full):
                why = ["the venue refused requests during a recording of that evening"]
            elif not finished:
                why = ["no recording of that evening finished"]
            else:
                why, note = check_date(sunday, finished)
    else:
        found = sorted(QUOTES.glob(f"*/run_{a.run}.json")) + sorted(QUOTES.glob(f"smoke/*/run_{a.run}.json"))
        if not found:
            why = [f"run {a.run} recorded nothing (outside the recording window, or it stood aside for a recording already running)"]
        else:
            info = json.loads(found[0].read_text())
            if info.get("mode") == "smoke":
                out["smoke_dir"] = found[0].parent.relative_to(HERE).as_posix()
                why = ["this was the 150-second test recording: nothing is worked out or published"]
            elif a.record_result != "success":
                out["date"] = info.get("new_york_date", "")
                why = [f"the recording job ended with '{a.record_result}'"]
            else:
                out["date"] = info.get("new_york_date", "")
                why, note = check_date(dt.date.fromisoformat(out["date"]), [info])
    if why:
        msg = f"Not publishing {out['date'] or ''}: " + "; ".join(why)
        print(("::notice::" if out["smoke_dir"] or "recorded nothing" in why[0] else "::warning::") + msg)
    else:
        out["publish"] = "true"
        msg = f"Recording of {out['date']} is complete: {note}. Working it out and publishing."
        print("::notice::" + msg)
    for name in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY"):
        if os.environ.get(name):
            with open(os.environ[name], "a") as f:
                f.write("".join(f"{k}={v}\n" for k, v in out.items()) if name == "GITHUB_OUTPUT" else f"**Paper weekend:** {msg}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
