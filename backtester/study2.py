"""
Pre-registered multi-asset trend study (fixed 2026-12-02, before this data was fetched).

Why: study 1 found no edge on the 9 forex pairs alone. Trend-following's documented
record comes from many UNRELATED markets offsetting each other's bad years, so this
tests that — once, with the rules set first.

Universes (daily, Twelve Data; ETFs dividend-adjusted. Amended before any results:
silver history = SLV ETF price, as the free data plan doesn't serve XAG/USD)
  A  Deriv-tradeable: 9 forex pairs + gold, silver, BTC, ETH            (13)
     run on BOTH the Deriv ×100 venue (1% max stop) and generic spot
  B  Diversified:     A + SPY, EFA, EEM, TLT, IEF, USO, DBA, DBB        (21)
     spot / ordinary-broker venue only (Deriv offers no multipliers on these)

Periods   DESIGN 2008–2018 | VALIDATE 2019–2023 | HOLDOUT 2024→now (one-time, logged)
Variants  donchian 55/20, 100/50 · ema_trend 50/200 · tsmom 120, 250  (trend only)
Sizing    0.5% of equity risked per trade (up to 21 markets can be open together)

Per universe×venue: the variant with the best DESIGN Sharpe (>= 30 trades) is the only
one carried to VALIDATE. PROMISING if VALIDATE Sharpe > 0.5, profit factor > 1.10 and
Sharpe above the 90th percentile of 20 random-entry runs. Promising runs get ONE
holdout run (--final), which must show Sharpe > 0 and profit factor > 1.0.
"""

import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from backtester import data
from backtester.engine import Venue, metrics, portfolio, simulate
from backtester.strategies import donchian, ema_trend, random_entries, tsmom
from backtester.study import DAILY, _fmt

RISK = 0.005
N_RANDOM = 20
CHOICES = data.CACHE / "study2_choices.json"
HOLDOUT_LOG = data.CACHE / "holdout_log.txt"

VARIANTS = {
    "donchian 55/20": lambda df: donchian(df, 55, 20),
    "donchian 100/50": lambda df: donchian(df, 100, 50),
    "ema 50/200": lambda df: ema_trend(df, 50, 200),
    "tsmom 120": lambda df: tsmom(df, 120),
    "tsmom 250": lambda df: tsmom(df, 250),
}

# Deriv multiplier commission (bps of notional at the minimum ×100), measured 2026-12-02.
DERIV_COMM = {"fx": 2.39, "XAUUSD": 1.2, "XAGUSD": 6.0, "BTCUSD": 3.1, "ETHUSD": 6.2}
# Spot / ordinary broker: round-trip cost (bps) and financing (bps per day held) by class.
SPOT_COST = {"fx": 3.0, "metal": 4.0, "crypto": 10.0, "etf": 2.0}
SPOT_FIN = {"fx": 0.3, "metal": 0.5, "crypto": 3.0, "etf": 0.0}


def cls(name: str) -> str:
    return data.EXTRA[name]["class"] if name in data.EXTRA else "fx"


def deriv_venue(name: str) -> Venue:
    return Venue("deriv_x100", "pct", 0.01, cost_bps=DERIV_COMM.get(name, DERIV_COMM["fx"]),
                 slip_bps=0.5, cap_loss=True)


def spot_venue(name: str) -> Venue:
    c = cls(name)
    return Venue("spot", "atr", 2.0, cost_bps=SPOT_COST[c], slip_bps=0.5, cap_loss=False, financing_bps_day=SPOT_FIN[c])


UNIVERSE_A = [p.replace("=X", "") for p in data.PAIRS] + ["XAUUSD", "XAGUSD", "BTCUSD", "ETHUSD"]
UNIVERSE_B = UNIVERSE_A + ["SPY", "EFA", "EEM", "TLT", "IEF", "USO", "DBA", "DBB"]
RUNS = [("A", UNIVERSE_A, "deriv", deriv_venue), ("A", UNIVERSE_A, "spot", spot_venue),
        ("B", UNIVERSE_B, "spot", spot_venue)]


def load(name: str) -> pd.DataFrame:
    return data.load("td", name if name in data.EXTRA else f"{name}=X", "1d")


def run_period(frames: dict, make_pos, venue_for, start: str, end: str) -> tuple[list, dict]:
    trades = []
    s, e = pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC")
    for name, df in frames.items():
        d = df[df.index < e]
        if len(d) < 260 or d.index[-1] < s:
            continue   # not listed yet (e.g. ETH before 2016) or no warm-up
        trades += [t for t in simulate(d, make_pos(d), venue_for(name), name) if t["t_in"] >= s]
    return trades, metrics(trades, portfolio(trades, RISK))


def study2(final: bool = False) -> None:
    print(__doc__)
    choices = {}
    for uni, names, vname, venue_for in RUNS:
        frames = {n: load(n) for n in names}
        print(f"\n{'═' * 100}\n Universe {uni} ({len(names)} markets) · {vname}\n{'═' * 100}")
        rand = []
        for seed in range(N_RANDOM):
            _, m = run_period(frames, lambda d, seed=seed: random_entries(d, 0.05, seed), venue_for, *DAILY["VALIDATE"])
            rand.append(m.get("sharpe", 0.0))
        r90 = float(np.percentile(rand, 90))
        print(f" Luck baseline (VALIDATE): Sharpe median {np.median(rand):+.2f}, 90th pct {r90:+.2f}")
        best, best_sh = None, -np.inf
        for label, fn in VARIANTS.items():
            _, m = run_period(frames, fn, venue_for, *DAILY["DESIGN"])
            print(f"   design   {label:<16} {_fmt(m)}")
            if m.get("trades", 0) >= 30 and m["sharpe"] > best_sh:
                best, best_sh = label, m["sharpe"]
        trades, v = run_period(frames, VARIANTS[best], venue_for, *DAILY["VALIDATE"])
        ok = (v.get("trades", 0) >= 30 and v["sharpe"] > 0.5 and v["profit_factor"] > 1.10 and v["sharpe"] > r90)
        print(f"   VALIDATE {best:<16} {_fmt(v)}  →  {'PROMISING' if ok else 'not promising'}")
        _by_class(trades)
        choices[f"{uni}|{vname}"] = {"variant": best, "promising": ok, "validate": v}
    CHOICES.write_text(json.dumps(choices, indent=1, default=str))
    promising = [k for k, c in choices.items() if c["promising"]]
    print(f"\n{'═' * 100}\n PROMISING after validation: {promising or 'none'}")
    if final:
        holdout(choices)
    elif promising:
        print(" Next: python -m backtester study2 --final   (one-time holdout for these)")


def holdout(choices: dict) -> None:
    seen = HOLDOUT_LOG.exists() and "study2" in HOLDOUT_LOG.read_text()
    print(f"\n HOLDOUT {DAILY['HOLDOUT'][0]}→now" + ("   ⚠ SECOND LOOK — no longer a clean holdout" if seen else ""))
    targets = {k: c for k, c in choices.items() if c["promising"]}
    if not targets:
        print("   nothing promising — holdout not used")
        return
    with HOLDOUT_LOG.open("a") as log:
        for key, c in targets.items():
            uni, vname = key.split("|")
            names = UNIVERSE_A if uni == "A" else UNIVERSE_B
            venue_for = deriv_venue if vname == "deriv" else spot_venue
            _, m = run_period({n: load(n) for n in names}, VARIANTS[c["variant"]], venue_for, *DAILY["HOLDOUT"])
            ok = m.get("trades", 0) >= 10 and m["sharpe"] > 0 and m["profit_factor"] > 1.0
            print(f"   {key} {c['variant']:<16} {_fmt(m)}  →  {'PASS' if ok else 'FAIL'}")
            log.write(f"{datetime.now(timezone.utc).isoformat()} study2 {key} {c['variant']} "
                      f"sharpe={m.get('sharpe', 0):.2f} pf={m.get('profit_factor', 0):.2f} {'PASS' if ok else 'FAIL'}\n")


def _by_class(trades: list) -> None:
    """Where the validate P&L came from (sum of R by asset class)."""
    g: dict[str, list] = {}
    for t in trades:
        g.setdefault(cls(t["pair"]), []).append(t["R"])
    print("     by class: " + " | ".join(f"{k} n={len(v)} ΣR={sum(v):+.1f}" for k, v in sorted(g.items())))
