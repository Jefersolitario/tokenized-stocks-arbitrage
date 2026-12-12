# tokenized-stocks-arbitrage

Research on the weekend prices of tokenized US stocks (Hyperliquid's `xyz` stock contracts and Binance's stock tokens)
against the cash market, and a paper test of the one trade the research left standing. No money, no keys, no orders:
everything here reads public market data.

A word on the name: this is not an arbitrage. Nothing forces these prices together by a set time. What is being tested
is a statistical fade with a hedge.

## What was found (22 Nov 2026)

The question was whether tokenized stocks drift over the weekend and converge to Monday's cash open.

| Claim | Verdict after independent review | Grade |
|---|---|---|
| The token converges to Monday's open, so fade the spread on Monday | Not supported. By Monday 08:00 UTC the cash open goes to where the token already is (slope 0.94, 95% interval 0.68 to 1.15, 29 weekends). Fading there loses 50 bps a trade. | strong that nothing is left by Monday |
| Part of the weekend drift reverses | Yes, but on Sunday evening New York time: a third to a half of it, mostly between 19:00 and 21:00. | strong that it exists, moderate on its size |
| Fading that reversal pays after real costs | Unknown. In trade prices: +73 bps a trade on 29 weekends, +52 on the later 14, shrinking. Forward estimate about +30 bps (90% range -15 to +65), about 65 USD a weekend at 1,000 USD a trade. | weak at 1,000 USD, none at 10,000 USD |

The pre-registration is `PREREG.md`; the result tables are in `results/`; `python report_numbers.py key` prints every
quoted number with the file it comes from.

## What runs now: the paper test

The backtest could not answer what an order really costs at 19:00 and 22:00 New York on a Sunday. So:

- **`record_quotes.py`** records public order books of the 86 stock and fund contracts and the two index contracts
  every Sunday from 17:00 to 22:30 New York time: books every 20 seconds around 18:00, 19:00, 20:05 and 22:00 and
  every minute otherwise, mid prices every 5 seconds, reference prices and funding every minute. Files go to
  `quotes/<date>/`.
- **`PAPER_RULE.md`** fixes the rule and the pass marks. It was written before the first recording, and later
  changes are dated addenda. In short: the two-leg fade (stock contract against beta times `xyz:XYZ100`) at a 1%
  threshold, entered at 19:00 and closed at 22:00 New York at recorded book prices. After 3 weekends it carries on
  only if a stock fill costs 15 bps or less on average; after 12, a real-money pilot is considered only above +25 bps
  a trade with a per-weekend t above 2.
- **`paper_eval.py <date>`** works out a recorded weekend under that rule and writes `results/paper/`. It refuses to
  overwrite a weekend already worked out.
- **`publish_dashboard.py`** publishes the backtest and the paper weekends for the portfolio dashboard, in its results
  contract, under `dashboard/` (strategy `sunday_fade_1k`; role `portfolio` since 7 Dec 2026, `monitor` before).
  Published weekends never change.
- **From the weekend of 13 Dec 2026 this runs by itself** (PAPER_RULE.md, Addendum 6). The reference price and the
  hedge ratio come from the venue's own hourly candles, and the sessions from the calendar in `market_calendar.py`,
  so the official price file is no longer needed for new weekends. After the Sunday recording, a second job of the
  workflow checks that the recording is complete (`paper_gate.py`), fetches about 100 days of hourly closes
  (`fetch_history.py`, into `quotes/<date>/closes_<run>.csv.gz`), runs `paper_eval.py` and `publish_dashboard.py`,
  and pushes the result to `main`, usually before 23:15 New York. The first three weekends stay as published, with official
  inputs; they were worked out by hand with `official/daily.csv.gz`.
- **Safeguards of the weekly job** (PAPER_RULE.md, Addendum 6):
  - A contract is skipped that weekend when its closing hour on Friday has fewer than 20 trades (a thin or stale
    reference price).
  - A contract is skipped when its price at the signal time on Sunday is more than 40% from Friday's reference, as a
    suspected stock split.
  - The weekend is published only if at least 90% of the recorded stock contracts have a two-sided order book at
    both 19:00 and 22:00 New York. Otherwise nothing is published and the run says why.

First weekend (22 Nov 2026): +58 bps a trade after costs on 30 trades, median +29, with one trade supplying 40% of
the total. Second weekend (29 Nov 2026): -77 bps a trade on 11 trades, median -41; most were sells of contracts whose
stocks kept rising. Third weekend (6 Dec 2026): +89 bps a trade on 21 trades, median +58. Three weekends: +276 USD on
62 trades at 1,000 USD a trade; the cost check after three weekends passed (10.4 bps a stock fill against a mark of
15). Three weekends are three observations.

### The schedule

`.github/workflows/weekend-quotes.yml` has a start time every half hour from Sunday 15:05 UTC to Monday 02:35 UTC,
because GitHub starts scheduled jobs late, by hours on some evenings. A run outside Sunday 16:45 to 22:30 New York
stops within seconds, and so does one that finds a recording already running. Expect about two dozen runs in the
Actions list each Sunday, all but one lasting a few seconds.

- **Start one by hand:** Actions, `weekend-quotes`, Run workflow; or change the number in `quotes/START` and push.
- **Stop it:** disable the `weekend-quotes` workflow in the Actions tab.
- A change to `record_quotes.py` or to the workflow runs a 150-second test and saves its output under
  `quotes/smoke/`; the second job then fetches the hourly history of three contracts into the same folder as a test
  of the fetch, and never works out or publishes a weekend.
- **The weekly result.** Each run shows two jobs, `record` and `evaluate`. After the run that recorded, `evaluate`
  either publishes (a commit "paper: weekend of <date> worked out and published" on `main`, with
  `results/paper/<date>_*`, `quotes/<date>/closes_*` and `dashboard/`) or says in its summary why it did not. On the
  runs that only looked at the clock, `evaluate` is skipped or says that the run recorded nothing.
- **Work out a recorded Sunday later:** Actions, `weekend-quotes`, Run workflow, with `evaluate_date` set to the
  Sunday (records nothing). Or by hand from the repository root: `python fetch_history.py <date>`, then
  `python paper_eval.py <date>` and `python publish_dashboard.py`. The answer does not depend on the day this is done,
  as long as the hourly history is fetched within about three months.

## Layout

| Path | What |
|---|---|
| `PREREG.md` | The study's pre-registration and its three addenda |
| `fetch.py`, `fetch_config.json` | How the venue data was downloaded on 22 Nov 2026 |
| `data/` | Venue candles, funding and order-book snapshots as downloaded |
| `official/`, `official.py` | Official daily opens and closes, and how the file is built |
| `build_panel.py`, `analyze.py`, `posthoc*.py`, `spreads.py`, `audit.py`, `stats.py`, `common.py` | The study |
| `results/` | Every result table of the study; `results/paper/` holds the paper test |
| `report_numbers.py` | Prints the numbers quoted in the report |
| `test_stats.py`, `synth_test.py` | Checks of the statistics on synthetic data |
| `PAPER_RULE.md`, `record_quotes.py`, `paper_eval.py`, `quotes/` | The paper test |
| `market_calendar.py`, `fetch_history.py`, `paper_gate.py`, `test_venue_inputs.py` | Venue inputs and the weekly job (Addendum 6) and their offline checks |
| `publish_dashboard.py`, `dashboard/` | The series the portfolio dashboard reads |
| `HISTORY.md` | Where the commit history comes from, with old and new hashes |

## Reproduce the study

With Python 3.13 and `pip install -r requirements.txt`, from the committed data:

```
python build_panel.py && python spreads.py && python audit.py && python analyze.py && python posthoc.py
python this_weekend.py && python coverage_check.py && python posthoc_next_trade.py && python fee_history_check.py && python posthoc_breadth.py
python report_numbers.py key
python test_stats.py && python synth_test.py
python test_venue_inputs.py && python record_quotes.py --selftest
```

Do not re-run `fetch.py` to check the study. The venue serves only its most recent 5,000 or so candles per interval,
so a new download replaces the earliest weekends of the sample with later ones.

## Data

- **Venue data:** public endpoints of Hyperliquid (`api.hyperliquid.xyz/info`) and Binance spot, no key. The sample
  holds only contracts that were still listed on 22 Nov 2026: the venue returns no history for delisted ones.
- **Official prices:** daily opens and closes from a public copy of Yahoo daily bars. `official/official_notes.txt`
  lists what each ticker covers. Used by the study and by the paper weekends before 13 Dec 2026; not needed after.
- **Costs:** Hyperliquid's taker fee for these markets was 0.9 bps a fill in growth mode on 22 Nov 2026 (9 bps
  otherwise). The paper test's result depends on that staying so.

## History

This work was done on 22 and 23 Nov 2026 on a research branch of `Jefersolitario/All-In-tracker` and moved here with
its commit dates intact. `HISTORY.md` explains the move and maps the old hashes to the new ones.
