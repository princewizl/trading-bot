"""
Price history for research, cached as CSV under data/history/ (git-ignored).

Sources:
  td        Twelve Data (TWELVEDATA_API_KEY): 5000 bars per request — daily since 2008,
            4h since early 2024. Long enough to judge daily strategies; Deriv only serves
            ~1 year. (Yahoo/yfinance refuses automated downloads with HTTP 429.)
  deriv     1h / 4h / 1d for the last year from Deriv's public feed — the prices the
            broker actually settles on. Used to cross-check results on recent data.
"""

import json
import logging
import time
from pathlib import Path

import pandas as pd
import requests

import config

logger = logging.getLogger(__name__)

CACHE = Path("data/history")
PAIRS = list(config.TRADING_PAIRS)

# Non-forex instruments for the multi-asset study (daily only). "class" sets costs in study2.
EXTRA = {
    "XAUUSD": {"td": "XAU/USD", "class": "metal"},     # Deriv multiplier: frxXAUUSD
    # Silver: the free Twelve Data plan lacks XAG/USD, so the SLV ETF's price stands in
    # (tracks spot silver less a small fee); still costed as Deriv's frxXAGUSD.
    "XAGUSD": {"td": "SLV", "class": "metal"},         # Deriv multiplier: frxXAGUSD
    "BTCUSD": {"td": "BTC/USD", "class": "crypto"},    # Deriv multiplier: cryBTCUSD
    "ETHUSD": {"td": "ETH/USD", "class": "crypto"},    # Deriv multiplier: cryETHUSD
    "SPY": {"td": "SPY", "class": "etf"},              # US stocks
    "EFA": {"td": "EFA", "class": "etf"},              # developed ex-US stocks
    "EEM": {"td": "EEM", "class": "etf"},              # emerging-market stocks
    "TLT": {"td": "TLT", "class": "etf"},              # long US Treasuries
    "IEF": {"td": "IEF", "class": "etf"},              # 7-10y US Treasuries
    "USO": {"td": "USO", "class": "etf"},              # crude oil
    "DBA": {"td": "DBA", "class": "etf"},              # agriculture
    "DBB": {"td": "DBB", "class": "etf"},              # industrial metals
}
DERIV_WS = "wss://api.derivws.com/trading/v1/options/ws/public"
GRAN = {"1h": 3600, "4h": 14400, "1d": 86400}


def load(source: str, pair: str, tf: str) -> pd.DataFrame:
    """Cached OHLC (lowercase columns, UTC index). Raises if not fetched yet."""
    path = _path(source, pair, tf)
    if not path.exists():
        raise FileNotFoundError(f"{path} missing — run: python -m backtester fetch")
    df = pd.read_csv(path, index_col=0, parse_dates=True)
    df.index = pd.to_datetime(df.index, utc=True)
    return df


def fetch_extra(refresh: bool = False) -> None:
    """Daily history for the EXTRA instruments (Twelve Data; ETFs dividend-adjusted)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    for name, spec in EXTRA.items():
        if refresh or not _path("td", name, "1d").exists():
            _save(_twelvedata(name, "1d", spec["td"], adjust=spec["class"] == "etf"), "td", name, "1d")
            time.sleep(8)


def fetch_all(refresh: bool = False) -> None:
    """Download what isn't cached yet (refresh=True re-downloads everything)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    for pair in PAIRS:
        for tf in ("1d", "4h"):
            if refresh or not _path("td", pair, tf).exists():
                _save(_twelvedata(pair, tf), "td", pair, tf)
                time.sleep(8)   # free tier: 8 requests / minute
        for tf in ("1h", "4h", "1d"):
            if not refresh and _path("deriv", pair, tf).exists():
                continue
            try:
                _save(_deriv(pair, tf), "deriv", pair, tf)
            except Exception as e:
                logger.warning(f"Deriv history {pair} {tf} failed: {e}")


# ── Sources ───────────────────────────────────────────────────────────────

def _twelvedata(pair: str, tf: str, symbol: str | None = None, adjust: bool = False) -> pd.DataFrame:
    sym = symbol or f"{pair[:3]}/{pair[3:6]}"
    params = {"symbol": sym, "interval": {"1d": "1day", "4h": "4h"}[tf], "outputsize": 5000,
              "timezone": "UTC", "order": "ASC", "apikey": config.TWELVEDATA_API_KEY}
    if adjust:
        params["adjust"] = "all"   # splits + dividends — matters for bond ETFs
    for attempt in range(4):
        try:
            r = requests.get("https://api.twelvedata.com/time_series", params=params, timeout=60).json()
            if r.get("code") == 429:          # per-minute credit limit
                raise RuntimeError("rate limited")
            break
        except Exception as e:
            if attempt == 3:
                raise
            logger.warning(f"Twelve Data {sym} {tf}: {e} — retrying in {15 * (attempt + 1)}s")
            time.sleep(15 * (attempt + 1))
    if r.get("status") != "ok":
        raise RuntimeError(f"Twelve Data {sym} {tf}: {r.get('message')}")
    df = pd.DataFrame(r["values"]).set_index("datetime")
    return _clean(df)


def _deriv(pair: str, tf: str) -> pd.DataFrame:
    import websocket
    sym = config.DERIV_SYMBOLS[pair]
    ws = websocket.create_connection(DERIV_WS, timeout=30)
    rows, end = [], "latest"
    try:
        for _ in range(20):   # Deriv serves ~1 year; pages are <= 5000 candles
            ws.send(json.dumps({"ticks_history": sym, "end": end, "count": 5000,
                                "style": "candles", "granularity": GRAN[tf]}))
            r = json.loads(ws.recv())
            candles = r.get("candles") or []
            if "error" in r or not candles:
                break
            new = [c for c in candles if not rows or c["epoch"] < rows[0]["epoch"]]
            if not new:
                break
            rows = new + rows
            end = candles[0]["epoch"] - 1
            time.sleep(0.2)
    finally:
        ws.close()
    df = pd.DataFrame(rows)
    df.index = pd.to_datetime(df.pop("epoch"), unit="s", utc=True)
    return _clean(df.astype(float))


# ── Helpers ───────────────────────────────────────────────────────────────

def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns=str.lower)[["open", "high", "low", "close"]].astype(float)
    df.index = pd.to_datetime(df.index, utc=True)
    df = df[~df.index.duplicated()].sort_index().dropna()
    df = df[(df > 0).all(axis=1)]
    # Free FX feeds have occasional bad prints: drop bars far outside their neighbours.
    ref = df["close"].rolling(5, center=True, min_periods=1).median()
    bad = ((df["high"] / ref - 1).abs() > 0.08) | ((df["low"] / ref - 1).abs() > 0.08)
    df = df[~bad]
    df["high"] = df[["open", "high", "close"]].max(axis=1)
    df["low"] = df[["open", "low", "close"]].min(axis=1)
    return df


def _path(source: str, pair: str, tf: str) -> Path:
    return CACHE / f"{source}_{pair.replace('=X', '')}_{tf}.csv"


def _save(df: pd.DataFrame, source: str, pair: str, tf: str) -> None:
    df.to_csv(_path(source, pair, tf))
    logger.info(f"{source:5} {pair:9} {tf}: {len(df):6} bars {df.index[0]:%Y-%m-%d} → {df.index[-1]:%Y-%m-%d}")
