# Paper test of the Sunday-evening fade: rule and pass marks

Fixed on 22 Nov 2026, before the first recording (the reopening of Sunday 22 Nov 2026). No money, no orders: the
recorder saves public order books, and the trades below are worked out afterwards from the recorded prices.

Any later change to this file is added at the end as a dated addendum, before the next recording, and never applied
to weekends already recorded. A change made after looking at results is labelled post hoc.

## Why

The weekend study (PREREG.md, results/) found that part of the weekend drift of Hyperliquid's tokenized-stock
contracts reverses between 19:00 and 22:00 New York time on Sunday. In trade prices the fade below earned +52 bps a
trade after assumed costs on the later 14 of 29 weekends. The independent review confirmed the numbers and put the
forward edge at about +30 bps a trade (90% range -15 to +65), with the open question being executable prices at
19:00 and 22:00, which no past data has. This test measures exactly that.

## What is recorded

`record_quotes.py`, every Sunday from 17:00-17:30 to 22:30 New York time, for the study's 86 stock and fund
contracts and the two index contracts on the `xyz` market: order books (every 20 s around 18:00, 19:00, 20:05 and
22:00, every 60 s otherwise), mid prices every 5 s, mark and reference prices and funding every 60 s, and 1-minute
and 1-hour trade candles. Weekends whose reopening is not on a Sunday evening (a market holiday on Monday) are not
recorded and are left out of the test.

## The rule

All times are New York time on the Sunday. "Friday" is the last cash session before the weekend.

1. **Hedge ratio.** `beta` = slope of the stock's daily close-to-close return on QQQ's over the 60 sessions ending
   on Friday, official closes only, clipped to 0 to 3, set to 1.0 when fewer than 30 returns exist. (As in the study.)
2. **Signal at 19:00:00.**
   - `spread` = stock contract's mid at 19:00:00 / Friday's official close of the stock - 1.
   - `index move` = xyz:XYZ100's mid at 19:00:00 / xyz:XYZ100's price at Friday's cash close (the close of the hourly
     trade candle ending at 16:00 on Friday) - 1.
   - `signal` = `spread` - `beta` x `index move`.
   - The mid at a time is the last recorded 5-second mid at or before that time, no older than 30 s.
3. **Trade** when |`signal`| is 1% or more.
   - `signal` above +1%: sell 1,000 USD of the stock contract and buy `beta` x 1,000 USD of xyz:XYZ100.
   - `signal` below -1%: buy 1,000 USD of the stock contract and sell `beta` x 1,000 USD of xyz:XYZ100.
4. **Entry** at 19:00:00 and **exit** at 22:00:00, each as a market order against the first book snapshot recorded
   at or after that time (no later than 60 s after it). The fill price of each leg is the average price of walking
   the recorded book levels for that leg's size. A contract with no usable book at entry is not traded; one with no
   usable book at exit is closed at the next usable snapshot.
5. **Costs.** The venue's taker fee on each of the four fills, as its fee schedule gives it on that day for these
   markets at the base tier (0.9 bps in growth mode on 22 Nov 2026, 9 bps otherwise), and the funding paid or received
   on both legs between entry and exit. The spread is already in the fill prices.
6. **Result** of a trade: profit of both legs after costs, in bps of the 1,000 USD stock leg.
7. A contract is skipped for a weekend when its Friday close is missing or a split takes effect over that weekend.

This is the **primary** cell and the only one that decides. Three more are reported beside it and decide nothing:
- the signal fixed at 18:00:00 instead of 19:00:00, same entry and exit (the reviewer's cleaner signal);
- the primary without trades whose stock-leg entry cost exceeds 20 bps;
- the primary at 10,000 USD for the stock leg.

## Pass marks

- **After 3 recorded weekends, a cost check.** Take every stock-leg fill of the primary cell (entries and exits).
  - Mean cost against the mid of 15 bps a fill or less: carry on.
  - More than 25 bps a fill: stop. The edge cannot pay.
  - In between: carry on to 6 weekends and check again with the same marks.
- **After 12 recorded weekends, the result.** Mean result per trade of the primary cell, and the t-statistic of the
  per-weekend means.
  - More than +25 bps a trade with t above 2: put a pilot with real money at 1,000 USD a trade to the owner.
  - Otherwise: stop.
- **Early stop.** After 6 or more weekends, a mean result at or below zero stops the test.

These marks are strict on purpose. If the true edge is 25 to 30 bps a trade, the 12-weekend mark is passed less than
half the time; an edge that small, at about 65 USD a weekend, is not worth running.

## Assumptions that are the owner's to change

Base fee tier with no discount and no front-end fee; taker execution on all four fills; 1,000 USD for the stock leg
(about 3,100 USD gross with the hedge on average); no margin or leverage limit modelled.

## Addendum 1 (23 Nov 2026, after the first recording)

1. **An early look, at the owner's request.** On 23 Nov the first weekend was worked out with `paper_eval.py`: the
   primary cell made +58.2 bps a trade on 30 trades (median +28.6; +36 without the best trade), and its stock fills
   cost 7.2 bps on average. This is one weekend and was looked at outside the schedule above. It changes no rule and no
   pass mark; the checks after 3 and after 12 weekends stand, and this weekend is the first of them.
2. **Friday closes that arrive late.** On 23 Nov the price source had no Friday close yet for 24 of the 86 contracts,
   so the rule skipped them. A weekend is worked out again once its official closes are complete, and that later
   figure is the one that counts. Until then those contracts are shown apart, with the venue's own price at Friday's
   cash close as a stand-in (`reference = venue`), which is not part of the rule. This was written after the stand-in
   figure had been seen (+114 bps on 14 trades); it follows from the rule's use of official closes and is not a choice
   between variants.
3. **Funding** is taken from the recorded funding rate just before each hourly payment while the position is open.
   The venue's payment history is not downloaded.
4. **Recorder changes from the second weekend on; the rule is unchanged.** It keeps 20 book levels a side instead of
   8 (on the first weekend 10 of 30 trades of the 10,000 USD cell could not be filled from 8 levels). It may start
   from 16:45 and waits for 17:00. It stands aside when a recording is already running. Its files carry the number of
   the run that wrote them.
5. **How a recording is started.** GitHub started the scheduled job four and a half hours late on 22 Nov, and that
   recording was started by hand at 17:41. The schedule on main now has a start time every half hour.

## Addendum 2 (23 Nov 2026): moved to its own repository

The study, the recorder and the recordings moved from the branch `claude/research-weekend-basis` of
`Jefersolitario/All-In-tracker` to this repository, at the owner's request. Nothing in the rule or the pass marks
changes. Recordings now go to `quotes/` on `main`, and the schedule runs from this repository (HISTORY.md maps the
old commit hashes to the ones here).

## Addendum 3 (23 Nov 2026): published weekends are final

The fade is now published to the portfolio dashboard (`publish_dashboard.py`, `dashboard/`), whose contract is
append-only: a published day never changes. So item 2 of Addendum 1 is withdrawn. A weekend is final as first worked
out, with the contracts that had an official Friday close at that time. The first weekend stays at 30 trades on 62
contracts and +174.67 USD at 1,000 USD a trade. Contracts whose close arrives later are reported for information only
and change nothing published.

Put to the owner on the same day, to be settled by an addendum before the second recording: taking the stock's
reference price and the hedge ratio from the venue's own prices, so that each weekend can be worked out and published
on Monday without an outside price file.

## Addendum 4 (7 Dec 2026): second weekend published; dashboard role changed to `portfolio`

- The weekend of 29 Nov 2026 was worked out on 6 Dec (UTC), once the price source had the closes of Friday 27 Nov (a
  half day, close at 13:00 New York) for 80 of the 86 contracts: 11 trades, -76.7 bps a trade after costs (-84.32 USD),
  median -40.5, 4 of 11 positive. Nine of the 11 trades sold the stock contract. The five losing sells (SHAZ, KORU,
  DRAM, SNDK, MU) were in contracts whose stocks kept rising: KORU's official price went from 6.01 on Friday to 7.00 at
  Monday's open, SHAZ's from 17.28 to 19.12, DRAM's from 37.57 to 40.22. The weekend is published as worked out and is
  final.
- Two weekends so far: +90.35 USD on 41 trades (+22 bps a trade pooled; the two weekend means are +58.2 and -76.7).
  Stock fills cost 7.2 and 6.7 bps on average.
- At the owner's request the strategy's role on the portfolio dashboard is `portfolio` from 7 Dec 2026 (it was
  `monitor`), so its rows are counted in the dashboard's portfolio figures. This is a choice about what the dashboard
  adds up. The rule, its cells and the pass marks above are unchanged, and the change is not evidence that the rule
  works: the 3-weekend and 12-weekend marks still decide.
- Still open: the weekly evaluation needs the outside price file and is run by hand (the proposal at the end of
  Addendum 3 has not been answered).

## Addendum 5 (12 Dec 2026): third weekend; the 3-weekend cost check

- Weekend of 6 Dec 2026, worked out on 12 Dec with the closes of Friday 4 Dec for 76 of the 86 contracts: 21 trades,
  +88.5 bps a trade after costs (+185.87 USD), median +57.9, 15 of 21 positive. One trade lost 522 bps, of which 325
  were the cost of its two stock fills (UMC: 124 bps in, 201 bps out, a book too thin for 1,000 USD).
- **Cost check after 3 recorded weekends: passed, carry on.** The 124 stock-leg fills of the primary cell cost 10.4 bps
  on average against the mid (median 3.4); by weekend 7.2, 6.7 and 17.0. The mark was 15 or less.
- Three weekends: +276.22 USD on 62 trades, +44.6 bps a trade pooled (median +30.5). The weekend means are +58.2, -76.7
  and +88.5: mean +23.4, t 0.46. Nothing can be read from that yet; the 12-weekend mark decides.
- Which contracts have a Friday close depends on the day the weekend is worked out, because the price source fills in
  late (10 contracts still lacked 4 Dec on 12 Dec). That is a weakness of doing this by hand. The proposal at the end
  of Addendum 3 would remove it and is still unanswered.

## Addendum 6 (12 Dec 2026): venue inputs from the weekend of 13 Dec 2026; each weekend worked out and published by the scheduled job

Accepted by the owner on 12 Dec 2026 and written before the recording of Sunday 13 Dec 2026. It answers the proposal
at the end of Addendum 3.

**What this is and is not.** It is written after three weekends were seen. Its basis is coverage (the rule skipped 24,
6 and 10 of 86 contracts for lack of an official close), removing the hand step, and removing the choice of the day on
which a weekend is worked out (which contracts were in depended on it). Its basis is not profit. Three weekends cannot
rank the two versions, and the comparison below is not evidence for either.

**From the weekend of 13 Dec 2026 on, every cell takes both inputs from the venue's own prices.** "The last session"
is the last US cash session before the weekend; its cash close is 16:00 New York, 13:00 on a half day.

1. **Reference price** (replaces "Friday's official close of the stock" in item 2 of the rule): the close of the
   venue's 1-hour candle that ends at the cash close of the last session, for the contract itself. The contract is
   skipped that weekend, and listed as skipped for a thin reference, when that candle has fewer than 20 trades. (On
   29 Nov one contract's closing candle held 2 trades and stood 220 bps from the official close.) The index
   contract's price at the cash close is taken from the same kind of candle, as before, with no trade-count guard.
2. **Hedge ratio** (replaces item 1 of the rule): OLS slope of the contract's daily returns on xyz:XYZ100's daily
   returns, a daily return being the ratio of the venue's candle closes at consecutive cash closes, over the last 60
   sessions up to and including the last session (61 closes). A return needs both closes of both contracts. Clipped
   to 0 to 3. Contract returns beyond plus or minus 40% in a day are left out (stock splits: venue prices are not
   adjusted). With fewer than 30 usable returns, 1.0. Only candles ending at or before the last cash close are used.
3. **Calendar.** Sessions and their closing times come from `market_calendar.py`, not from the outside price file:
   the NYSE holidays and early closes for 2026 and 2027 as published on nyse.com (read on 12 Dec 2026). Among them:
   Thursday 24 Dec 2026 closes at 13:00, Friday 25 Dec 2026 and Friday 1 Jan 2027 are holidays, so are Monday
   18 Jan and Monday 15 Feb 2027, so the weekends of 17 Jan and 14 Feb 2027 are left out (the rule covers only
   weekends whose reopening is on a Sunday evening). A date outside 2026-2027 stops the work with an error rather
   than a guess; extending the calendar, or adding a closure announced at short notice, is done by a dated addendum.
4. **Item 7 of the rule (splits) from venue prices.** A contract whose mid at the signal time is more than 40% away
   from its reference price is skipped for that cell and listed as a suspected split. It did not occur on the three
   recorded weekends.
5. **Unchanged:** the signal time, the 1% threshold, entry and exit, sizes, costs, the three side cells and the pass
   marks. Weekends 1 to 3 (22 Nov, 29 Nov, 6 Dec 2026) stay exactly as published, with official inputs. The
   12-weekend mark counts every recorded weekend as published: three with official inputs, the rest with venue
   inputs. The strategy id on the dashboard stays `sunday_fade_1k`; its description names the switch date.
6. **How a weekend is worked out now.** After a full recording, a second job of the `weekend-quotes` workflow
   fetches the venue's hourly candles (`fetch_history.py`: about 100 days, keeping only the candle that ends at each
   cash close, into `quotes/<date>/closes_<run>.csv.gz`), runs `paper_eval.py <date>` and `publish_dashboard.py`,
   and pushes the results to `main`. It publishes only when `paper_gate.py` finds the recording complete: a full
   recording that ended without refusals, and a two-sided book at both 19:00 and 22:00, within the rule's
   tolerances, for at least 90% of the recorded stock contracts. Otherwise it
   publishes nothing and says why, and the weekend can be worked out later with the same code from the same files.
   The venue serves only its most recent 5,000 or so hourly candles, so a weekend left that way must be fetched within
   about three months.

**The three recorded weekends both ways** (primary cell, 1,000 USD a trade; the venue rows use the study's candles
and the recordings as history):

| Inputs | Trades | USD | bps a trade, pooled | Mean cost of a stock fill |
|---|---|---|---|---|
| Official, as published | 62 | +276.22 | +44.6 | 10.4 bps |
| Venue reference and venue hedge ratio, complete history, no guard | 88 | +497.49 | +56.5 | 13.2 bps |
| The same with the 20-trade guard (and the 40% filter): the rule from 13 Dec | 73 | +483.55 | +66.2 | 6.7 bps |

By weekend, the last row is 39 trades and +286.43 USD, 16 and -82.30, 18 and +279.42 (weekend means +73.4, -51.4 and
+155.2 bps). The guard left out 10, 14 and 15 contracts; their closing candles are thin because they trade little,
so it also leaves out the thinnest books, which is why the cost of a fill falls. With full coverage and no guard a
stock fill cost 13.2 bps on average against 10.4 as published; the mark is 15. None of these differences is a reason
for the change. A re-run of the 29-weekend backtest with venue inputs is being done separately and will be reported
to the owner.
