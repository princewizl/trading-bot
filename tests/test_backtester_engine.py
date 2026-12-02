"""Known-answer checks for backtester.engine."""

import numpy as np
import pandas as pd

from backtester.engine import DERIV_X100, SPOT, Venue, metrics, portfolio, simulate
from backtester.strategies import donchian, ema_trend, random_entries

IDX = pd.date_range("2020-01-01", periods=600, freq="1D", tz="UTC")


def ohlc(close, wick=0.001):
    o = np.r_[close[0], close[:-1]]
    return pd.DataFrame({"open": o, "high": np.maximum(o, close) * (1 + wick),
                         "low": np.minimum(o, close) * (1 - wick), "close": close}, index=IDX[:len(close)])


def test_uptrend_makes_trend_following_profitable():
    rng = np.random.default_rng(0)
    up = np.cumprod(1 + 0.002 + rng.normal(0, 0.003, 600))
    trades = simulate(ohlc(up), donchian(ohlc(up), 20, 10), SPOT, "UP")
    assert metrics(trades, portfolio(trades))["avg_R"] > 0
    assert all(t["dir"] == 1 for t in trades[:3])


def test_gap_through_stop_fills_at_open_unless_loss_is_capped():
    c = np.r_[np.ones(31), 0.95, 0.95]
    df = ohlc(c, wick=0.0)
    df.iloc[31, df.columns.get_loc("open")] = 0.95          # true 5% opening gap
    df["high"] = df[["open", "close"]].max(axis=1)
    df["low"] = df[["open", "close"]].min(axis=1)
    pos = pd.Series(0, index=df.index)
    pos.iloc[29:] = 1
    spot = simulate(df, pos, Venue("t", "pct", 0.01, 0, 0, cap_loss=False), "G")
    deriv = simulate(df, pos, Venue("t", "pct", 0.01, 0, 0, cap_loss=True), "G")
    assert spot[0]["R"] < -4.5                     # gap costs ~5R on spot
    assert abs(deriv[0]["R"] + 1) < 1e-9          # multiplier stop-out caps it at -1R


def test_random_entries_lose_only_costs():
    # No stops: synthetic bars are single jumps, so a stop would fill at a price that never traded.
    nostop = Venue("nostop", "pct", 0.5, cost_bps=2.39, slip_bps=0.5, cap_loss=True)
    net = []
    for seed in range(300):
        w = np.cumprod(1 + np.random.default_rng(1000 + seed).normal(0, 0.006, 600))
        df = ohlc(w, wick=0.0)
        net += [t["R"] * 0.5 for t in simulate(df, random_entries(df, 0.05, seed), nostop, "RW")]
    net = np.array(net) * 1e4
    cost = nostop.cost_bps + 2 * nostop.slip_bps
    assert abs(net.mean() + cost) < 3 * net.std() / np.sqrt(len(net))


def test_fills_on_the_bar_after_the_signal():
    rng = np.random.default_rng(0)
    up = np.cumprod(1 + 0.002 + rng.normal(0, 0.003, 600))
    pos = ema_trend(ohlc(up), 5, 20)
    first = simulate(ohlc(up), pos, SPOT, "UP")[0]
    assert first["t_in"] > pos[pos != 0].index[0]


def test_same_bar_entry_and_stop_books_after_its_entry():
    trades = [
        {"pair": "A", "dir": 1, "t_in": IDX[5], "t_out": IDX[5], "entry": 1, "exit": 0.99, "reason": "stop", "R": -1.0},
        {"pair": "B", "dir": 1, "t_in": IDX[1], "t_out": IDX[5], "entry": 1, "exit": 1.02, "reason": "signal", "R": 2.0},
    ]
    eq = portfolio(trades, 0.01)
    assert abs(eq.iloc[-1] - 1.02 * 0.99) < 1e-9   # B's exit books first, then A is sized on the new equity


def test_deriv_venue_matches_measured_costs():
    assert DERIV_X100.stop_value == 0.01 and DERIV_X100.cap_loss and DERIV_X100.cost_bps == 2.39
