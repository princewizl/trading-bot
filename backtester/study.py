"""
Pre-registered study (fixed 2026-12-02, before any results were seen).

Data and periods
  daily (Twelve Data, Feb 2008+):  DESIGN 2008–2018 | VALIDATE 2019–2023 | HOLDOUT 2024→now
  4h    (Twelve Data, Feb 2024+):  DESIGN first 60% | VALIDATE last 40%   (too short for a holdout)

Procedure, per timeframe × venue × strategy family
  1. Run every variant in strategies.FAMILIES on all 9 pairs over DESIGN (1% risk/trade).
  2. Pick the variant with the best DESIGN Sharpe (>= 30 trades), and only that one.
  3. Report its VALIDATE result next to a luck baseline: 20 random-entry runs.

A family is PROMISING only if its chosen variant, on VALIDATE:
  Sharpe > 0.5, profit factor > 1.10, and Sharpe above the random runs' 90th percentile.
Promising variants then get ONE run on the daily HOLDOUT (--final), which must show
Sharpe > 0 and profit factor > 1.0. Holdout runs are logged; a second look is flagged.
Only after that does anything go to paper trading.
"""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from backtester import data
from backtester.engine import DERIV_X100, SPOT, Venue, metrics, portfolio, simulate
from backtester.strategies import FAMILIES, random_entries

logger = logging.getLogger(__name__)

VENUES = (DERIV_X100, SPOT)
RISK = 0.01
DAILY = {"DESIGN": ("2008-01-01", "2019-01-01"), "VALIDATE": ("2019-01-01", "2024-01-01"),
         "HOLDOUT": ("2024-01-01", "2100-01-01")}
CHOICES = data.CACHE / "study_choices.json"
HOLDOUT_LOG = data.CACHE / "holdout_log.txt"
CRITERIA = {"sharpe": 0.5, "profit_factor": 1.10}
N_RANDOM = 20


def run_period(frames: dict, make_pos, venue: Venue, start: str, end: str) -> tuple[list, dict]:
    """All pairs over [start, end): indicators warm up on earlier data; only trades
    entered inside the period count, and open trades are closed at its end."""
    trades = []
    s, e = pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC")
    for pair, df in frames.items():
        d = df[df.index < e]
        if len(d) < 50:
            continue
        pos = make_pos(d)
        trades += [t for t in simulate(d, pos, venue, pair) if t["t_in"] >= s]
    return trades, metrics(trades, portfolio(trades, RISK))


def random_baseline(frames, venue, start, end, change_prob=0.05) -> np.ndarray:
    sharpes = []
    for seed in range(N_RANDOM):
        _, m = run_period(frames, lambda d, seed=seed: random_entries(d, change_prob, seed), venue, start, end)
        sharpes.append(m.get("sharpe", 0.0))
    return np.array(sharpes)


def study(final: bool = False) -> None:
    print(__doc__)
    choices = {}
    for tf in ("1d", "4h"):
        frames = {p: data.load("td", p, tf) for p in data.PAIRS}
        periods = DAILY if tf == "1d" else _split_4h(frames)
        for venue in VENUES:
            print(f"\n{'═' * 100}\n {tf} · {venue.name}   DESIGN {periods['DESIGN'][0]}→{periods['DESIGN'][1]}"
                  f" · VALIDATE {periods['VALIDATE'][0]}→{periods['VALIDATE'][1]}\n{'═' * 100}")
            rand = random_baseline(frames, venue, *periods["VALIDATE"])
            r90 = float(np.percentile(rand, 90))
            print(f" Luck baseline (VALIDATE, {N_RANDOM} random-entry runs): Sharpe median {np.median(rand):+.2f}, "
                  f"90th pct {r90:+.2f}")
            for fam, variants in FAMILIES.items():
                print(f"\n {fam}")
                best, best_sh = None, -np.inf
                for label, fn in variants.items():
                    _, m = run_period(frames, fn, venue, *periods["DESIGN"])
                    print(f"   design   {label:<8} {_fmt(m)}")
                    if m.get("trades", 0) >= 30 and m["sharpe"] > best_sh:
                        best, best_sh = label, m["sharpe"]
                if best is None:
                    print("   no variant with >= 30 design trades")
                    continue
                _, v = run_period(frames, variants[best], venue, *periods["VALIDATE"])
                ok = (v.get("trades", 0) >= 30 and v["sharpe"] > CRITERIA["sharpe"]
                      and v["profit_factor"] > CRITERIA["profit_factor"] and v["sharpe"] > r90)
                print(f"   VALIDATE {best:<8} {_fmt(v)}  →  {'PROMISING' if ok else 'not promising'}")
                choices[f"{tf}|{venue.name}|{fam}"] = {"variant": best, "promising": ok, "validate": v}
    CHOICES.write_text(json.dumps(choices, indent=1, default=str))

    promising = [k for k, c in choices.items() if c["promising"]]
    print(f"\n{'═' * 100}\n PROMISING after validation: {promising or 'none'}")
    if final:
        holdout(choices)
    elif promising:
        print(" Next: python -m backtester study --final   (one-time daily holdout for these)")


def holdout(choices: dict) -> None:
    seen = HOLDOUT_LOG.exists()
    targets = {k: c for k, c in choices.items() if c["promising"] and k.startswith("1d|")}
    print(f"\n HOLDOUT {DAILY['HOLDOUT'][0]}→now" + ("   ⚠ SECOND LOOK — no longer a clean holdout" if seen else ""))
    if not targets:
        print("   nothing promising on daily data — holdout not used")
        return
    frames = {p: data.load("td", p, "1d") for p in data.PAIRS}
    with HOLDOUT_LOG.open("a") as log:
        for key, c in targets.items():
            _, vname, fam = key.split("|")
            venue = next(v for v in VENUES if v.name == vname)
            _, m = run_period(frames, FAMILIES[fam][c["variant"]], venue, *DAILY["HOLDOUT"])
            ok = m.get("trades", 0) >= 10 and m["sharpe"] > 0 and m["profit_factor"] > 1.0
            print(f"   {key} {c['variant']:<8} {_fmt(m)}  →  {'PASS' if ok else 'FAIL'}")
            log.write(f"{datetime.now(timezone.utc).isoformat()} {key} {c['variant']} "
                      f"sharpe={m.get('sharpe', 0):.2f} pf={m.get('profit_factor', 0):.2f} {'PASS' if ok else 'FAIL'}\n")


def crosscheck() -> None:
    """
    Do Twelve Data prices match what Deriv settles on? (1) Per pair, over the year both
    cover: correlation of daily returns and median close difference. (2) The 4h
    choices replayed on each source over Deriv's year (daily lookbacks of up to 250
    bars can't warm up on Deriv's ~260 daily bars, so daily isn't replayed).
    """
    print("Price agreement, daily closes (overlap):")
    for p in data.PAIRS:
        y, d = data.load("td", p, "1d")["close"], data.load("deriv", p, "1d")["close"]
        y.index, d.index = y.index.normalize(), d.index.normalize()
        j = pd.concat([y, d], axis=1, keys=["td", "deriv"]).dropna()
        corr = j.pct_change().corr().iloc[0, 1]
        diff = ((j["td"] / j["deriv"] - 1).abs() * 1e4).median()
        print(f"  {p:<9} days={len(j):4}  return corr {corr:.3f}  median |close diff| {diff:5.1f} bps")

    choices = json.loads(CHOICES.read_text())
    print("\n4h choices on each source (Deriv's year, after 60 days warm-up):")
    start = max(data.load("deriv", p, "4h").index[0] for p in data.PAIRS) + pd.Timedelta(days=60)
    for key, c in choices.items():
        tf, vname, fam = key.split("|")
        if tf != "4h":
            continue
        venue = next(v for v in VENUES if v.name == vname)
        for src in ("deriv", "td"):
            frames = {p: data.load(src, p, "4h") for p in data.PAIRS}
            _, m = run_period(frames, FAMILIES[fam][c["variant"]], venue, str(start.date()), "2100-01-01")
            print(f"  {key:<30} {c['variant']:<7} {src:<5} {_fmt(m)}")


def _split_4h(frames: dict) -> dict:
    idx = frames[data.PAIRS[0]].index
    cut = idx[int(len(idx) * 0.6)]
    return {"DESIGN": (str(idx[0].date()), str(cut.date())), "VALIDATE": (str(cut.date()), "2100-01-01")}


def _fmt(m: dict) -> str:
    if not m.get("trades"):
        return "no trades"
    return (f"n={m['trades']:4} ({m['per_year']:5.0f}/yr) win {m['win_rate']:4.0%} avgR {m['avg_R']:+.2f} "
            f"PF {m['profit_factor']:4.2f} | CAGR {m['cagr']:+6.1%} maxDD {m['max_dd']:6.1%} "
            f"Sharpe {m['sharpe']:+.2f} | stops {m['stops']:3.0%}")
