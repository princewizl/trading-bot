"""
Candidate strategies. Each returns the wanted position per bar ({-1, 0, 1}), decided
from data up to and including that bar's close. The engine executes it next bar.

The variant grids are deliberately small and fixed in advance — every extra variant
is another chance to fit noise (see study.py).
"""

import numpy as np
import pandas as pd


def donchian(df: pd.DataFrame, entry: int, exit: int) -> pd.Series:
    """Breakout: long above the prior `entry`-bar high, out below the prior `exit`-bar low."""
    hi_in, lo_in = df["high"].rolling(entry).max().shift(), df["low"].rolling(entry).min().shift()
    hi_out, lo_out = df["high"].rolling(exit).max().shift(), df["low"].rolling(exit).min().shift()
    c = df["close"].to_numpy()
    pos, d = np.zeros(len(df), dtype=int), 0
    for i in range(len(df)):
        if d == 1 and c[i] < lo_out.iat[i]:
            d = 0
        elif d == -1 and c[i] > hi_out.iat[i]:
            d = 0
        if d == 0:
            if c[i] > hi_in.iat[i]:
                d = 1
            elif c[i] < lo_in.iat[i]:
                d = -1
        pos[i] = d
    return pd.Series(pos, index=df.index)


def ema_trend(df: pd.DataFrame, fast: int, slow: int) -> pd.Series:
    """Always in the direction of the fast EMA relative to the slow EMA."""
    f = df["close"].ewm(span=fast, adjust=False).mean()
    s = df["close"].ewm(span=slow, adjust=False).mean()
    pos = np.sign(f - s).astype(int)
    pos.iloc[:slow] = 0
    return pos


def tsmom(df: pd.DataFrame, lookback: int, hold: int = 5) -> pd.Series:
    """Time-series momentum: sign of the last `lookback`-bar return, re-decided every `hold` bars."""
    sig = np.sign(df["close"] / df["close"].shift(lookback) - 1).fillna(0).astype(int)
    keep = pd.Series(np.arange(len(df)) % hold == 0, index=df.index)
    return sig.where(keep).ffill().fillna(0).astype(int)


def bollinger_revert(df: pd.DataFrame, n: int, k: float) -> pd.Series:
    """Mean reversion: buy a close below the lower band, sell above the upper, exit at the mean."""
    mid = df["close"].rolling(n).mean()
    sd = df["close"].rolling(n).std()
    c = df["close"].to_numpy()
    lo, hi, m = (mid - k * sd).to_numpy(), (mid + k * sd).to_numpy(), mid.to_numpy()
    pos, d = np.zeros(len(df), dtype=int), 0
    for i in range(len(df)):
        if d == 1 and c[i] >= m[i]:
            d = 0
        elif d == -1 and c[i] <= m[i]:
            d = 0
        if d == 0 and np.isfinite(lo[i]):
            if c[i] < lo[i]:
                d = 1
            elif c[i] > hi[i]:
                d = -1
        pos[i] = d
    return pd.Series(pos, index=df.index)


def random_entries(df: pd.DataFrame, change_prob: float, seed: int) -> pd.Series:
    """Luck baseline: random direction, switching with probability `change_prob` per bar."""
    rng = np.random.default_rng(seed)
    flips = rng.random(len(df)) < change_prob
    dirs = rng.choice([-1, 1], size=len(df))
    pos = pd.Series(np.where(flips, dirs, np.nan), index=df.index).ffill().fillna(0)
    return pos.astype(int)


# Fixed in advance: family -> {variant label: callable(df) -> pos}
FAMILIES = {
    "donchian": {f"{e}/{x}": (lambda df, e=e, x=x: donchian(df, e, x)) for e, x in ((20, 10), (55, 20), (100, 50))},
    "ema_trend": {f"{f}/{s}": (lambda df, f=f, s=s: ema_trend(df, f, s)) for f, s in ((20, 100), (50, 200))},
    "tsmom": {f"{lb}": (lambda df, lb=lb: tsmom(df, lb)) for lb in (60, 120, 250)},
    "bollinger": {f"{n}/{k}": (lambda df, n=n, k=k: bollinger_revert(df, n, k)) for n, k in ((20, 2.0), (50, 2.5))},
}
