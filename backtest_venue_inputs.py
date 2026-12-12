"""Backtest of the published Sunday-evening cell with the two outside inputs taken from the venue (12 Dec 2026).

    python backtest_venue_inputs.py      (from the repository root, in a git clone: it reads official/ at commit 420edc7)

The published cell was computed on the official price file as it stood at the study (commit 420edc7). The file has
since been refreshed for the paper weekends and now holds 7 more closes for the weekend of 13 Nov 2026 (closes that
arrived late), which add 6 trades to the cell. So the panel is built here, in a temporary folder, from official/ at
420edc7; the same cell on today's file is reported beside it as a sensitivity row (version a_now).

The published backtest is the study's cell venue = hyperliquid, entry = Rm (Sun 19:00 New York), signal = neutral,
exit = Rp (Sun 22:00 New York), X = 0.01 (results/posthoc_by_weekend.csv, as publish_dashboard.backtest_rows() reads it).
This script first rebuilds that cell through the study's own code path (analyze.prep, analyze.candidates, analyze.cell,
analyze.Costs) and stops if it does not match the published file to the cent. It then re-runs the same cell with:

  reference price   official = the official Friday close (as published)
                    venue    = close of the venue's 1-hour candle ending at the Friday cash close (16:00 New York, 13:00 on
                               half days), for the contract itself; skipped when that candle has fewer than 20 trades
                               (guard fixed before this backtest was run) - or, in version e, with no guard
  hedge ratio       official = slope on QQQ over 60 sessions of official closes (as published)
                    venue    = OLS slope of the contract's daily returns on xyz:XYZ100's, daily return = ratio of the
                               venue's candle closes at consecutive cash closes, the 60 sessions up to and including the
                               Friday; contract returns beyond +-40% left out; clipped to 0..3; 1.0 with fewer than 30 returns

  a  official reference, official beta (published)      b  venue reference (guard), official beta
  c  official reference, venue beta                     d  venue reference (guard), venue beta (accepted proposal)
  e  venue reference without the guard, venue beta (information only)

Everything else - signal time, 1% threshold, entry, exit, size, assumed costs, funding - is the study's code.
Only data up to the Friday cash close enters the reference and the hedge ratio.

Writes (new files only):
  results/venue_inputs_summary.csv      one row per version and sample
  results/venue_inputs_by_weekend.csv   one row per version and weekend
  results/venue_inputs_paired.csv       d minus a, per weekend, with the paired t-statistic in venue_inputs_summary
  results/venue_inputs_trades.csv       every trade of every version
  results/venue_inputs_checks.json      reproduction check, overlap a/d, guard removals, contracts without an official close
"""
import json
import pathlib
import subprocess
import tempfile

import numpy as np
import polars as pl
from scipy.stats import t as tdist

import analyze as an
import build_panel
import common
import stats as st
from common import DATA, H, HERE, RES, SEED, close_ms, load_official, price_table

BPS = 1e4
TICKET = 1_000.0
X = 0.01
GUARD = 20            # trades in the reference candle, fixed before the run
MAX_RET = 0.40        # contract daily returns beyond this are left out (stock splits)
WINDOW, MIN_OBS = 60, 30
INDEX_COIN = "xyz:XYZ100"
STUDY_COMMIT = "420edc7"   # last commit before the paper weekends refreshed official/daily.csv.gz; the published cell was run on it
VERSIONS = {
    "a": ("official", "official", "official reference, official beta (published)"),
    "b": ("venue_guard", "official", "venue reference (20-trade guard), official beta"),
    "c": ("official", "venue", "official reference, venue beta"),
    "d": ("venue_guard", "venue", "venue reference (20-trade guard), venue beta (accepted proposal)"),
    "e": ("venue_noguard", "venue", "venue reference without guard, venue beta (information)"),
}


# ------------------------------------------------------------------ panel from a given official price file
def build(official_commit=None):
    """Runs build_panel.main() into a temporary folder, with official/ taken from `official_commit` (None = working tree).
    Returns (panel_hl, folder of the official files used)."""
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="venue_inputs_"))
    off_dir = common.OFF
    if official_commit:
        off_dir = tmp / "official"; off_dir.mkdir()
        for f in ("daily.csv.gz", "splits.csv"):
            (off_dir / f).write_bytes(subprocess.run(["git", "-C", str(HERE), "show", f"{official_commit}:official/{f}"], check=True, capture_output=True).stdout)
    old_off, old_res = common.OFF, build_panel.RES
    common.OFF, build_panel.RES = off_dir, tmp
    try:
        build_panel.main()
        return pl.read_parquet(tmp / "panel_hl.parquet"), off_dir
    finally:
        common.OFF, build_panel.RES = old_off, old_res


# ------------------------------------------------------------------ venue hedge ratio
def venue_beta(off_dir):
    """Per contract and session d0: slope on xyz:XYZ100 over the 60 session returns ending at d0, from venue candle closes
    at each cash close (a candle with at least one trade, as everywhere in the study). Uses no price after d0's close."""
    old = common.OFF; common.OFF = off_dir
    off = load_official(); common.OFF = old
    sess = off.filter(pl.col("ticker") == "SPY").sort("date")["date"].to_list()
    pr = pl.DataFrame({"date": sess, "t_end": [close_ms(d) for d in sess]})
    pt = price_table(pl.read_parquet(DATA / "hl_candles_1h.parquet"), "coin", H)
    px = pr.join(pt.select("coin", "t_end", "px"), on="t_end", how="inner")
    wide = px.pivot(on="coin", index="date", values="px")
    wide = pl.DataFrame({"date": sess}).join(wide, on="date", how="left").sort("date")
    dates = wide["date"].to_list()
    x = wide[INDEX_COIN].to_numpy().astype(float)
    rx = np.full(len(x), np.nan); rx[1:] = x[1:] / x[:-1] - 1
    rows = []
    for coin in wide.columns:
        if coin in ("date", INDEX_COIN, "xyz:SP500"):
            continue
        p = wide[coin].to_numpy().astype(float)
        r = np.full(len(p), np.nan); r[1:] = p[1:] / p[:-1] - 1
        r[np.abs(r) > MAX_RET] = np.nan
        for i in range(len(p)):
            lo = max(0, i - WINDOW + 1)
            xs, ys = rx[lo:i + 1], r[lo:i + 1]
            ok = np.isfinite(xs) & np.isfinite(ys)
            n = int(ok.sum())
            if n >= MIN_OBS and np.var(xs[ok]) > 0:
                b = float(np.clip(np.cov(xs[ok], ys[ok])[0, 1] / np.var(xs[ok], ddof=1), 0.0, 3.0))
            else:
                b = 1.0
            rows.append((coin, dates[i], b, n))
    return pl.DataFrame(rows, schema=["coin", "d0", "vbeta", "vbeta_n"], orient="row")


# ------------------------------------------------------------------ panels per version
def panel(raw, vb, ref, beta):
    c = pl.col
    p = raw.join(vb, on=["coin", "d0"], how="left").with_columns(c("vbeta").fill_null(1.0), c("vbeta_n").fill_null(0),
                                                                   official_close=c("close0").is_not_null())
    if beta == "venue":
        p = p.with_columns(beta=c("vbeta"))
    if ref == "official":
        return an.prep(p, "hyperliquid")
    ok = c("P_F").is_not_null() & (c("P_F_n") >= (GUARD if ref == "venue_guard" else 1))
    # the venue price at Friday's close is the reference; the official close and the Monday open are not needed
    p = p.with_columns(close0=pl.when(ok).then(c("P_F")).otherwise(None), level_ok=ok, open1=pl.lit(1.0))
    return an.prep(p, "hyperliquid")


def trades(df, label):
    k = df.filter(pl.col("kind") == "weekend")
    cand = an.candidates(k, "hyperliquid", "Rm", "Rp", "neutral")
    kk = an.cell(cand, X, "fade")
    t = kk["take"]
    # weekly bookkeeping columns, looked up by contract and weekend
    key = k.select("coin", "cl", "vbeta_n", "official_close", "P_F_n")
    out = pl.DataFrame({"version": label, "cl": cand["cl"][t], "d0": cand["d0"][t], "coin": cand["coin"][t], "direction": kk["d"].astype(int),
                        "signal": cand["s"][t], "beta": cand["beta"][t], "gross_bps": kk["gross"] * BPS, "funding_bps": kk["fund"] * BPS,
                        "cost_bps": kk["cost"] * BPS, "net_bps": kk["net"] * BPS})
    return out.join(key, on=["coin", "cl"], how="left"), cand


# ------------------------------------------------------------------ statistics
def boot90(pnl, cl, allc, B=st.B_BOOT, seed=SEED):
    """90% range of the mean bps a trade from resampling whole weekends (stats.cell_stats' bootstrap, 5th/95th percentiles)."""
    allc = np.unique(allc); pos = np.searchsorted(allc, cl)
    S = np.bincount(pos, weights=pnl, minlength=len(allc)); n = np.bincount(pos, minlength=len(allc)).astype(float)
    idx = np.random.default_rng(seed).integers(0, len(allc), size=(B, len(allc)))
    with np.errstate(divide="ignore", invalid="ignore"):
        mb = S[idx].sum(axis=1) / n[idx].sum(axis=1)
    return [float(v) for v in np.nanpercentile(mb, [5, 95])]


def summarise(tr, allc, version, sample):
    d = tr.filter(pl.col("cl").is_in(allc.tolist()))
    pnl = d["net_bps"].to_numpy(); cl = d["cl"].to_numpy()
    s = st.cell_stats(pnl, cl, allc)
    lo, hi = boot90(pnl, cl, allc) if len(pnl) else (np.nan, np.nan)
    wk = d.group_by("cl").agg(pl.col("net_bps").mean().alias("m"), pl.col("net_bps").sum().alias("s"))
    return dict(version=version, sample=sample, weekends=len(allc), weekends_with_trades=s["clusters_with_trades"], trades=s["trades"],
                net_bps_mean=s["mean"], net_bps_median=s["median"], usd_total=float(pnl.sum() * TICKET / BPS),
                share_weekends_positive=float((wk["s"] > 0).mean()) if wk.height else np.nan, share_trades_positive=s["hit"],
                weekend_means_mean_bps=s["wk_mean"], weekend_means_t=s["wk_t"], boot90_lo_bps=lo, boot90_hi_bps=hi,
                mean_beta=float(d["beta"].mean()) if d.height else np.nan)


def paired(a, b, cls):
    """Per weekend: USD (weekends without a trade count 0) and mean bps a trade (weekends with trades in both)."""
    def wk(tr):
        return tr.group_by("cl").agg((pl.col("net_bps").sum() * TICKET / BPS).alias("usd"), pl.col("net_bps").mean().alias("bps"), pl.len().alias("n"))
    base = pl.DataFrame({"cl": cls.astype(np.int32)})
    w = base.join(wk(a), on="cl", how="left").join(wk(b), on="cl", how="left", suffix="_d")
    w = w.with_columns(pl.col("usd").fill_null(0.0), pl.col("usd_d").fill_null(0.0), pl.col("n").fill_null(0), pl.col("n_d").fill_null(0))
    return w.with_columns(diff_usd=pl.col("usd_d") - pl.col("usd"), diff_bps=pl.col("bps_d") - pl.col("bps"))


def tstat(v):
    v = np.asarray(v, float); v = v[np.isfinite(v)]
    if len(v) < 3 or np.std(v, ddof=1) == 0:
        return dict(n=len(v), mean=float(v.mean()) if len(v) else np.nan, t=np.nan, p_two_sided=np.nan)
    t = v.mean() / (np.std(v, ddof=1) / np.sqrt(len(v)))
    return dict(n=len(v), mean=float(v.mean()), sd=float(np.std(v, ddof=1)), t=float(t), p_two_sided=float(2 * tdist.sf(abs(t), len(v) - 1)))


def main():
    an.COSTS = an.Costs()
    raw, off_dir = build(STUDY_COMMIT)
    vb = venue_beta(off_dir)

    # 1. reproduce the published cell with the study's own path
    pub = pl.read_csv(RES / "posthoc_by_weekend.csv").filter((pl.col("venue") == "hyperliquid") & (pl.col("entry") == "Rm") & (pl.col("signal") == "neutral")
                                                             & (pl.col("exit") == "Rp") & (pl.col("X") == X))
    pa = panel(raw, vb, "official", "official")
    ka = pa.filter(pl.col("kind") == "weekend")
    hv = an.halves(ka)
    tr = {}
    cands = {}
    for v, (ref, beta, _) in VERSIONS.items():
        tr[v], cands[v] = trades(panel(raw, vb, ref, beta), v)
    a = tr["a"]
    rep = a.group_by("cl", "d0").agg(pl.len().alias("trades"), pl.col("net_bps").sum().alias("sum_net_bps")).sort("d0")
    rep = rep.with_columns(pl.col("d0").cast(pl.String).alias("weekend_d0")).join(pub.select("weekend_d0", pl.col("trades").alias("pub_trades"), pl.col("sum_net_bps").alias("pub_sum")),
                                                                                 on="weekend_d0", how="full", coalesce=True)
    ok = rep.height == pub.height and (rep["trades"] == rep["pub_trades"]).all() and float((rep["sum_net_bps"] - rep["pub_sum"]).abs().max()) < 1e-6
    check = dict(published_weekends=pub.height, published_trades=int(pub["trades"].sum()), published_usd=round(float(pub["sum_net_bps"].sum()) * TICKET / BPS, 2),
                 rebuilt_weekends=int(a["cl"].n_unique()), rebuilt_trades=a.height, rebuilt_usd=round(float(a["net_bps"].sum()) * TICKET / BPS, 2), identical=bool(ok))
    print("reproduction:", check)
    if not ok:
        raise SystemExit("the published cell is not reproduced; stopping")

    allc = hv["all"]
    # weekends on which >= 80% of version d's traded contracts have a venue beta from >= 30 returns
    cov = tr["d"].group_by("cl", "d0").agg((pl.col("vbeta_n") >= MIN_OBS).mean().alias("share_ge30"), pl.len().alias("n")).sort("cl")
    full = np.sort(cov.filter(pl.col("share_ge30") >= 0.8)["cl"].to_numpy())
    samples = {"all 29 weekends": allc, "later 14 weekends (study split)": hv["eval"], "venue beta estimated (>=80% of d's trades with >=30 returns)": full}

    summ = []
    for v, (_, _, lab) in VERSIONS.items():
        for sname, cls in samples.items():
            summ.append(dict(label=lab, **summarise(tr[v], cls, v, sname)))
    # sensitivity: version a on today's official file (late closes filled in)
    raw_now, _ = build(None)
    tr_now, _ = trades(panel(raw_now, vb, "official", "official"), "a_now")
    for sname, cls in samples.items():
        summ.append(dict(label="official reference, official beta, on today's official file (sensitivity)", **summarise(tr_now, cls, "a_now", sname)))
    summ = pl.DataFrame(summ)

    # 5. d minus a, weekend by weekend
    pw = paired(tr["a"], tr["d"], allc).join(ka.select("cl", "d0").unique(), on="cl", how="left").sort("cl")
    prow = []
    for sname, cls in samples.items():
        q = pw.filter(pl.col("cl").is_in(cls.tolist()))
        for what in ("diff_usd", "diff_bps"):
            prow.append(dict(sample=sname, measure={"diff_usd": "USD per weekend, d minus a", "diff_bps": "mean bps a trade per weekend, d minus a"}[what], **tstat(q[what].to_numpy())))
    # the same for b - a and c - a, to see which input moves the result
    for v in ("b", "c", "e"):
        pv = paired(tr["a"], tr[v], allc)
        for sname, cls in samples.items():
            q = pv.filter(pl.col("cl").is_in(cls.tolist()))
            for what in ("diff_usd", "diff_bps"):
                prow.append(dict(sample=sname, measure=f"{'USD per weekend' if what == 'diff_usd' else 'mean bps a trade per weekend'}, {v} minus a", **tstat(q[what].to_numpy())))
    ptab = pl.DataFrame(prow)

    # 4. overlap, guard, contracts without an official close
    key = lambda t: set(zip(t["coin"].to_list(), t["cl"].to_list(), t["direction"].to_list()))
    ka_, kd_ = key(tr["a"]), key(tr["d"])
    opp = {(c_, w) for (c_, w, x) in kd_} & {(c_, w) for (c_, w, x) in ka_}
    same_cw = {(c_, w) for (c_, w, x) in kd_ & ka_}
    flipped = len(opp - same_cw)
    d_only = tr["d"].filter(~pl.struct("coin", "cl", "direction").map_elements(lambda r: (r["coin"], r["cl"], r["direction"]) in ka_, return_dtype=pl.Boolean))
    a_only = tr["a"].filter(~pl.struct("coin", "cl", "direction").map_elements(lambda r: (r["coin"], r["cl"], r["direction"]) in kd_, return_dtype=pl.Boolean))
    both_a = tr["a"].filter(pl.struct("coin", "cl", "direction").map_elements(lambda r: (r["coin"], r["cl"], r["direction"]) in kd_, return_dtype=pl.Boolean))
    both_d = tr["d"].filter(pl.struct("coin", "cl", "direction").map_elements(lambda r: (r["coin"], r["cl"], r["direction"]) in ka_, return_dtype=pl.Boolean))

    # guard: contract-weekends that version e could evaluate (a valid signal and entry/exit) but whose reference candle has < 20 trades
    ce = cands["e"]
    k_e = panel(raw, vb, "venue_noguard", "venue").filter(pl.col("kind") == "weekend")
    ev = pl.DataFrame({"coin": ce["coin"], "cl": ce["cl"], "s": ce["s"]}).join(k_e.select("coin", "cl", "P_F_n", "official_close"), on=["coin", "cl"], how="left")
    guarded = ev.filter(pl.col("P_F_n") < GUARD)
    guarded_trades = tr["e"].filter(pl.col("P_F_n") < GUARD)
    top_guard = guarded.group_by("coin").len().sort(["len", "coin"], descending=[True, False]).head(10)
    # contracts without an official close that the venue version can trade
    cd = cands["d"]
    k_d = panel(raw, vb, "venue_guard", "venue").filter(pl.col("kind") == "weekend")
    dv = pl.DataFrame({"coin": cd["coin"], "cl": cd["cl"]}).join(k_d.select("coin", "cl", "official_close"), on=["coin", "cl"], how="left")
    no_off = dv.filter(~pl.col("official_close"))
    no_off_tr = tr["d"].filter(~pl.col("official_close"))
    # the inputs themselves, on the contract-weekends version a can evaluate
    ca = pl.DataFrame({"coin": cands["a"]["coin"], "cl": cands["a"]["cl"]}).join(
        ka.select("coin", "cl", "close0", "P_F", "P_F_n", "beta", "vbeta", "vbeta_n"), on=["coin", "cl"], how="left")
    est = ca.filter(pl.col("vbeta_n") >= MIN_OBS)
    refd = ca.filter(pl.col("P_F_n") >= GUARD).with_columns(dif=(pl.col("P_F") / pl.col("close0") - 1) * BPS)
    inputs = dict(contract_weekends=ca.height,
                  with_venue_beta_from_30_returns=est.height,
                  beta_corr_official_venue=float(np.corrcoef(est["beta"].to_numpy(), est["vbeta"].to_numpy())[0, 1]),
                  beta_median_abs_diff=float((est["vbeta"] - est["beta"]).abs().median()), beta_mean_official=float(est["beta"].mean()), beta_mean_venue=float(est["vbeta"].mean()),
                  beta_mean_official_where_venue_falls_back=float(ca.filter(pl.col("vbeta_n") < MIN_OBS)["beta"].mean()),
                  ref_venue_minus_official_bps_median=float(refd["dif"].median()), ref_abs_diff_bps_median=float(refd["dif"].abs().median()),
                  ref_abs_diff_bps_p90=float(refd["dif"].abs().quantile(0.9)), ref_share_abs_diff_ge_50bps=float((refd["dif"].abs() >= 50).mean()))
    checks = dict(
        reproduction=check,
        inputs_compared=inputs,
        guard_trades=GUARD, max_abs_daily_return=MAX_RET,
        weekends_venue_beta_estimated=[str(x) for x in cov.filter(pl.col("share_ge30") >= 0.8)["d0"].to_list()],
        venue_beta_coverage_by_weekend={str(r["d0"]): round(r["share_ge30"], 3) for r in cov.iter_rows(named=True)},
        overlap_a_d=dict(trades_a=tr["a"].height, trades_d=tr["d"].height, same_contract_weekend_direction=len(ka_ & kd_),
                         only_in_a_dropped=len(ka_ - kd_), only_in_d_added=len(kd_ - ka_), same_contract_weekend_opposite_direction=flipped,
                         shared_trades_mean_net_bps_a=float(both_a["net_bps"].mean()), shared_trades_mean_net_bps_d=float(both_d["net_bps"].mean()),
                         dropped_mean_net_bps=float(a_only["net_bps"].mean()) if a_only.height else None, dropped_usd=float(a_only["net_bps"].sum() * TICKET / BPS),
                         added_mean_net_bps=float(d_only["net_bps"].mean()) if d_only.height else None, added_usd=float(d_only["net_bps"].sum() * TICKET / BPS)),
        guard=dict(contract_weekends_evaluable_without_guard=ev.height, removed_by_guard=guarded.height,
                   removed_by_guard_without_official_close=int((~guarded["official_close"]).sum()),
                   trades_of_e_removed_by_guard=guarded_trades.height, their_mean_net_bps=float(guarded_trades["net_bps"].mean()) if guarded_trades.height else None,
                   their_usd=float(guarded_trades["net_bps"].sum() * TICKET / BPS),
                   most_often={r["coin"]: r["len"] for r in top_guard.iter_rows(named=True)}),
        no_official_close=dict(contract_weekends_evaluable_in_d_without_official_close=no_off.height, trades_in_d_without_official_close=no_off_tr.height,
                               their_mean_net_bps=float(no_off_tr["net_bps"].mean()) if no_off_tr.height else None,
                               their_usd=float(no_off_tr["net_bps"].sum() * TICKET / BPS),
                               contracts=sorted(set(no_off_tr["coin"].to_list()))),
    )

    byw = []
    for v in VERSIONS:
        w = tr[v].group_by("cl").agg(pl.len().alias("trades"), pl.col("net_bps").mean().alias("mean_net_bps"), pl.col("net_bps").median().alias("median_net_bps"),
                                     (pl.col("net_bps").sum() * TICKET / BPS).alias("usd"), (pl.col("vbeta_n") >= MIN_OBS).mean().alias("share_trades_venue_beta_ge30"),
                                     pl.col("beta").mean().alias("mean_beta"))
        w = pl.DataFrame({"cl": allc.astype(np.int32)}).join(w, on="cl", how="left").with_columns(version=pl.lit(v), trades=pl.col("trades").fill_null(0), usd=pl.col("usd").fill_null(0.0))
        byw.append(w)
    byw = pl.concat(byw).join(ka.select("cl", "d0").unique(), on="cl", how="left").with_columns(
        half=pl.when(pl.col("cl").is_in(hv["eval"].tolist())).then(pl.lit("later 14")).otherwise(pl.lit("earlier 15")),
        venue_beta_sample=pl.col("cl").is_in(full.tolist())).select("version", "d0", "half", "venue_beta_sample", "trades", "mean_net_bps", "median_net_bps", "usd",
                                                                    "mean_beta", "share_trades_venue_beta_ge30").sort("version", "d0")

    summ.write_csv(RES / "venue_inputs_summary.csv")
    byw.write_csv(RES / "venue_inputs_by_weekend.csv")
    pw.select("d0", pl.col("n").alias("trades_a"), pl.col("n_d").alias("trades_d"), pl.col("usd").alias("usd_a"), pl.col("usd_d"), "diff_usd",
              pl.col("bps").alias("mean_bps_a"), pl.col("bps_d").alias("mean_bps_d"), "diff_bps").write_csv(RES / "venue_inputs_paired.csv")
    ptab.write_csv(RES / "venue_inputs_paired_tests.csv")
    pl.concat([tr[v] for v in VERSIONS]).with_columns(pl.col("d0").cast(pl.String)).drop("cl").write_csv(RES / "venue_inputs_trades.csv")
    (RES / "venue_inputs_checks.json").write_text(json.dumps(checks, indent=1, default=str))

    with pl.Config(tbl_rows=200, tbl_cols=30, tbl_width_chars=260, fmt_str_lengths=70, float_precision=1):
        print(summ.drop("label").with_columns(pl.col("share_weekends_positive", "share_trades_positive").round(3)))
        print(ptab)
        print(pw)
    print(json.dumps(checks, indent=1, default=str))


if __name__ == "__main__":
    main()
