"""
Bar-by-bar simulator for one pair, and a portfolio combiner.

No lookahead: a position decided on bar t's CLOSE is executed at bar t+1's OPEN.
Stops are checked against each bar's high/low; a gap through the stop fills at
the open (worse), except where the venue caps the loss (Deriv multiplier stop-out).

Every trade is expressed in R — profit as a multiple of the amount risked — so
results compare across pairs and venues. The portfolio risks a fixed fraction of
current equity per trade.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Venue:
    name: str
    stop: str                 # "pct" (fixed % from entry) or "atr" (k × ATR(14))
    stop_value: float         # 0.01 = 1%, or ATR multiple
    cost_bps: float           # commission/spread per round trip, bps of notional
    slip_bps: float           # extra slippage per side, bps
    cap_loss: bool            # loss can't exceed the stake (multiplier stop-out)
    financing_bps_day: float = 0.0


# Deriv multipliers: min ×100, so a 1% adverse move stops the position out at -100% of the
# stake. Commission measured 2026-12-02: $2.39 per $10,000 notional (2.39 bps), at every
# multiplier. Overnight charges on forex multipliers: unverified — set 0, check on demo.
DERIV_X100 = Venue("deriv_x100", "pct", 0.01, cost_bps=2.39, slip_bps=0.5, cap_loss=True)
# Generic spot forex (MT5-type broker): ~1.5 bps spread per side, wide ATR stop, no loss cap.
SPOT = Venue("spot", "atr", 2.0, cost_bps=3.0, slip_bps=0.5, cap_loss=False, financing_bps_day=0.3)


def simulate(df: pd.DataFrame, pos: pd.Series, venue: Venue, pair: str = "") -> list[dict]:
    """Run one pair. pos[t] in {-1, 0, 1} is the position wanted after bar t closes."""
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    t = df.index
    p = pos.reindex(df.index).fillna(0).to_numpy().astype(int)
    atr = _atr(df).to_numpy()
    slip = venue.slip_bps * 1e-4

    trades: list[dict] = []
    d = 0                 # current direction
    entry = stop = stop_frac = 0.0
    t_in = None
    blocked = 0           # after a stop, don't re-enter that direction until the signal changes

    def close(i, price, reason):
        nonlocal d
        exit_px = price * (1 - d * slip)
        ret = d * (exit_px / entry - 1)
        days = max((t[i] - t_in).total_seconds() / 86400, 0)
        cost = venue.cost_bps * 1e-4 + venue.financing_bps_day * 1e-4 * days
        r = (ret - cost) / stop_frac
        if venue.cap_loss:
            r = max(r, -1.0 - venue.cost_bps * 1e-4 / stop_frac)
        trades.append({"pair": pair, "dir": d, "t_in": t_in, "t_out": t[i], "entry": entry,
                       "exit": exit_px, "reason": reason, "R": r})
        d = 0

    for i in range(1, len(df)):
        want = p[i - 1]
        if blocked and want != blocked:
            blocked = 0
        if d and want != d:
            close(i, o[i], "signal")
        if not d and want and want != blocked:
            k = atr[i - 1]
            if venue.stop == "atr" and not np.isfinite(k):
                continue
            d = want
            entry = o[i] * (1 + d * slip)
            stop_frac = venue.stop_value if venue.stop == "pct" else venue.stop_value * k / entry
            stop = entry * (1 - d * stop_frac)
            t_in = t[i]
        if d:
            hit = (d == 1 and l[i] <= stop) or (d == -1 and h[i] >= stop)
            if hit:
                fill = min(o[i], stop) if d == 1 else max(o[i], stop)
                blocked = d
                close(i, fill, "stop")
    if d:
        close(len(df) - 1, c[-1], "end")
    return trades


def portfolio(trades: list[dict], risk: float = 0.01) -> pd.Series:
    """Equity (start 1.0) from all pairs' trades, risking `risk` × equity at each entry.
    Realised P&L only, booked at exit; returns a daily series."""
    if not trades:
        return pd.Series(dtype=float)
    # At one timestamp: other trades' exits (0), then entries (1), then exits of trades that
    # opened and stopped inside that same bar (2) — an exit must never precede its own entry.
    events = sorted(
        [(tr["t_in"], 1, i) for i, tr in enumerate(trades)]
        + [(tr["t_out"], 2 if tr["t_out"] == tr["t_in"] else 0, i) for i, tr in enumerate(trades)],
        key=lambda e: (e[0], e[1]),
    )
    eq, stake, pts = 1.0, {}, []
    for ts, kind, i in events:
        if kind == 1:
            stake[i] = risk * eq
        else:
            eq += trades[i]["R"] * stake.pop(i)
            eq = max(eq, 0.0)
            pts.append((ts, eq))
    s = pd.Series([v for _, v in pts], index=pd.DatetimeIndex([k for k, _ in pts]))
    s = s[~s.index.duplicated(keep="last")]
    return s.resample("1D").last().ffill()


def metrics(trades: list[dict], equity: pd.Series) -> dict:
    if not trades or equity.empty:
        return {"trades": 0}
    r = np.array([tr["R"] for tr in trades])
    years = max((equity.index[-1] - equity.index[0]).days / 365.25, 1e-9)
    total = equity.iloc[-1] - 1
    cagr = equity.iloc[-1] ** (1 / years) - 1 if equity.iloc[-1] > 0 else -1.0
    dd = (equity / equity.cummax() - 1).min()
    rets = equity.pct_change().dropna()
    sharpe = rets.mean() / rets.std() * np.sqrt(252) if rets.std() > 0 else 0.0
    wins, losses = r[r > 0].sum(), -r[r < 0].sum()
    return {
        "trades": len(r), "per_year": len(r) / years, "win_rate": float((r > 0).mean()),
        "avg_R": float(r.mean()), "profit_factor": float(wins / losses) if losses else float("inf"),
        "total": float(total), "cagr": float(cagr), "max_dd": float(dd), "sharpe": float(sharpe),
        "stops": float(np.mean([tr["reason"] == "stop" for tr in trades])),
    }


def _atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    prev = df["close"].shift()
    tr = pd.concat([df["high"] - df["low"], (df["high"] - prev).abs(), (df["low"] - prev).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean()
