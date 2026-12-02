"""bot_service: signal-only switch, Deriv result retries through outages, UNKNOWN reconciliation."""

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

import config


def frame(n, freq):
    idx = pd.date_range(end=pd.Timestamp.now(tz="UTC").floor(freq), periods=n, freq=freq, tz="UTC")
    close = 1.1 + np.cumsum(np.random.default_rng(1).normal(0, 0.00005, n))
    o = np.r_[close[0], close[:-1]]
    return pd.DataFrame({"open": o, "high": np.maximum(o, close) + 3e-5, "low": np.minimum(o, close) - 3e-5,
                         "close": close, "volume": 0.0}, index=idx)


class FakeDeriv:
    name, is_demo, account_id = "Deriv", True, "DOT1"

    def __init__(self):
        self.balance, self.buys, self.results, self.lookups = 9000.0, 0, {}, 0

    def connected(self): return True
    def refresh_balance(self): return self.balance
    def symbol_for(self, s): return config.DERIV_SYMBOLS.get(s)
    def ticker_for(self, s): return s, ""
    def history_results(self, limit=50): return {}

    def buy(self, *a, **k):
        self.buys += 1
        return {"order_id": "X", "expiry": 0, "payout": 0.8, "stake": 50}, ""

    def pushed_result(self, oid, stake, ticker):
        self.lookups += 1
        return self.results.get(oid)


@pytest.fixture
def bs(fresh_db, monkeypatch):
    import bot_service
    sent = []
    monkeypatch.setattr(bot_service.notify, "signal", lambda sig, placed, amount, reason="": sent.append((sig.symbol, placed, reason)))
    monkeypatch.setattr(bot_service.notify, "result", lambda *a, **k: None)
    monkeypatch.setattr(bot_service.notify, "alert", lambda *a, **k: None)
    monkeypatch.setattr(bot_service, "is_session_active", lambda s: (True, "LONDON"))
    monkeypatch.setattr(bot_service, "pair_session_now", lambda s: "LONDON")
    monkeypatch.setattr(bot_service, "blackout_now", lambda: "")
    monkeypatch.setattr(bot_service, "is_news_blocked", lambda s: (False, ""))
    monkeypatch.setattr(bot_service, "next_news_events", lambda s, look_ahead_hours=2: [])
    monkeypatch.setattr(bot_service, "fetch_many", lambda items: {k: frame(500, "5min" if k[1] == "5m" else "1h") for k in items})
    monkeypatch.setattr(config, "BROKER", "deriv")
    bot_service._last_check.clear()
    bot_service.sent = sent
    return bot_service


def eurusd_always_signals(bs):
    strategy = bs.TrendFollowingStrategy()
    real = strategy.analyze

    def analyze(symbol, df, htf_df=None):
        sig = real(symbol, df, htf_df)
        if symbol == "EURUSD=X":
            sig.direction, sig.strength, sig.confidence_label = "BUY", 0.8, "MEDIUM"
            sig.checks_passed, sig.checks_failed = ["a"] * 8, ["b"] * 2
        return sig

    strategy.analyze = analyze
    return strategy


def open_trade(db, oid, minutes_late):
    exp = (datetime.now(timezone.utc) - timedelta(minutes=minutes_late)).isoformat()
    db.insert_open_trade({"order_id": oid, "broker": "deriv", "placed_at": exp, "expires_at": exp,
                          "pair": "EURUSD=X", "ticker": "frxEURUSD", "direction": "BUY", "stake": 52.0})


def test_signal_only_never_buys(bs, monkeypatch):
    monkeypatch.setattr(config, "TRADING_ENABLED", False)
    broker = FakeDeriv()
    bs.scan(eurusd_always_signals(bs), broker, dry_run=False)
    assert broker.buys == 0
    assert ("EURUSD=X", False, "signal-only mode (TRADING_ENABLED=false)") in bs.sent
    assert bs._mode(broker, False).startswith("SIGNAL-ONLY")


def test_auto_trade_buys_when_enabled(bs, monkeypatch):
    monkeypatch.setattr(config, "TRADING_ENABLED", True)
    broker = FakeDeriv()
    bs.scan(eurusd_always_signals(bs), broker, dry_run=False)
    assert broker.buys == 1


def test_deriv_outage_keeps_trade_open_and_retries_slowly(bs, fresh_db):
    broker = FakeDeriv()
    open_trade(fresh_db, "111", minutes_late=30)          # old code gave up at 10 min
    bs.settle_open_trades(broker, 0.0)
    assert [t["order_id"] for t in fresh_db.open_trades()] == ["111"]
    n = broker.lookups
    bs.settle_open_trades(broker, 0.0)                   # immediately again: throttled
    assert broker.lookups == n
    bs._last_check.clear()
    broker.results["111"] = ("WIN", 41.6, "contract")
    bs.settle_open_trades(broker, 0.0)
    assert not fresh_db.open_trades()


def test_unknown_trades_are_reconciled_from_the_broker(bs, fresh_db):
    broker = FakeDeriv()
    open_trade(fresh_db, "222", minutes_late=60)
    fresh_db.settle_trade("222", "UNKNOWN", None, 9000, "none")
    broker.results["222"] = ("LOSS", -52.7, "contract")
    bs.reconcile_unknown(broker)
    with fresh_db.connect() as c:
        row = c.execute("SELECT status, profit, result_source FROM trades WHERE order_id='222'").fetchone()
    assert tuple(row) == ("LOSS", -52.7, "contract-late")
