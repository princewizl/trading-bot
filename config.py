import os
from dotenv import load_dotenv

load_dotenv()

# ─── Trading Pairs ─────────────────────────────────────────────────────────
TRADING_PAIRS = [
    "EURUSD=X",
    "GBPUSD=X",
    "USDJPY=X",
    "AUDUSD=X",
    "USDCAD=X",
    "EURGBP=X",
    "GBPJPY=X",
    "EURJPY=X",
    "EURCHF=X",
]

# Human-readable names for emails
PAIR_DISPLAY = {
    "EURUSD=X": "EUR/USD",
    "GBPUSD=X": "GBP/USD",
    "USDJPY=X": "USD/JPY",
    "AUDUSD=X": "AUD/USD",
    "USDCAD=X": "USD/CAD",
    "EURGBP=X": "EUR/GBP",
    "GBPJPY=X": "GBP/JPY",
    "EURJPY=X": "EUR/JPY",
    "EURCHF=X": "EUR/CHF",
}

# ─── Timeframes ─────────────────────────────────────────────────────────────
SIGNAL_INTERVAL  = "5m"    # Signal generation timeframe (M5)
TREND_INTERVAL   = "1h"    # Higher-timeframe trend filter (H1)
SIGNAL_PERIOD    = "5d"    # History to fetch for M5
TREND_PERIOD     = "30d"   # History to fetch for H1

# Recommended binary option expiry for each signal timeframe
EXPIRY_MINUTES   = 5       # Recommended trade expiry in minutes

# ─── Accuracy-Tuned Strategy Parameters ─────────────────────────────────────
EMA_FAST   = 8
EMA_SLOW   = 21
EMA_TREND  = 50            # Used on M5

# Higher-timeframe EMAs (applied to H1 data)
HTF_EMA_FAST = 10
HTF_EMA_SLOW = 30

ADX_PERIOD    = 14
# REVERTED to the Jul 15 config (Oct 18). The Jul 19-20 gates (ADX band 30-50,
# RSI hard gate, GBP/USD SELL-only, 15-17 UTC blackout) were each fitted on 6-34
# trades. Balance truth afterwards: Jul 21 – Sep 18 lost 24.5% over 62 trades
# (-0.45%/trade) vs -0.03%/trade before, and frequency fell from ~8/day to ~2/day.
# Re-add a gate only once shadow_report.py shows it helps on a large sample.
ADX_HARD_MIN  = 22         # Hard floor — signal blocked entirely below this, regardless of other checks
ADX_HARD_MAX  = None       # Hard ceiling (None = off). Was 50 Jul 20 – Oct 18.
ADX_THRESHOLD = 33         # Soft check inside the 10-confluence scoring (one of 10 checks)
                           # ADX 33-40 is the sweet spot: 60.7% WR, +$1,333 on 28 trades

RSI_PERIOD       = 14
RSI_OVERBOUGHT   = 72
RSI_OVERSOLD     = 28
RSI_HARD_GATE    = False   # True = block BUY at RSI >= RSI_OVERBOUGHT, SELL at <= RSI_OVERSOLD.
                           # Was on Jul 19 – Oct 18 (fitted on 2 trades); see ADX note above.
RSI_BULL_MIN     = 42      # RSI must be in this zone for a BUY
RSI_BULL_MAX     = 68
RSI_BEAR_MIN     = 32      # RSI must be in this zone for a SELL
RSI_BEAR_MAX     = 58

ATR_PERIOD = 14

VOLUME_MA_PERIOD = 20      # Volume must be above this moving average
VOLUME_MIN_RATIO = 1.1     # Volume must be 10% above MA to confirm

# ─── Bollinger Bands ────────────────────────────────────────────────────────
BB_PERIOD           = 20
BB_STD              = 2.0
BB_SQUEEZE_THRESHOLD = 0.0025  # BB width/price < 0.25% = squeeze on forex

# ─── MACD ───────────────────────────────────────────────────────────────────
MACD_FAST   = 12
MACD_SLOW   = 26
MACD_SIGNAL = 9

# ─── Data Source ─────────────────────────────────────────────────────────────
# Primary: Deriv WebSocket feed (real-time, no account needed — uses DERIV_APP_ID)
# Fallback: yfinance (15-30 min delay)
# OANDA removed: not available in Nigeria

# ─── Correlated Pair Filter ─────────────────────────────────────────────────
# When two pairs in the same group fire the same direction in one scan,
# only the highest-strength signal is sent — the rest are redundant.
CORRELATION_GROUPS = [
    ["EURUSD=X", "GBPUSD=X", "AUDUSD=X"],                       # USD quote pairs
    ["EURUSD=X", "EURGBP=X", "EURJPY=X", "EURCHF=X"],           # EUR base pairs
    ["GBPUSD=X", "EURGBP=X", "GBPJPY=X"],                       # GBP base pairs
    ["GBPJPY=X", "EURJPY=X", "USDJPY=X"],                       # JPY quote pairs
]

# Minimum fraction of checks that must pass to emit a signal
MIN_SIGNAL_STRENGTH = 0.75  # 75% = at least 8 of 10 checks must pass

# Per-pair direction restrictions — only the listed direction(s) will trade.
# Data-driven: GBP/JPY BUY has 50% WR on 20 trades (-$854); SELL has 71.4% WR.
# GBP/JPY trending DOWN during London session is the primary regime for this pair.
PAIR_DIRECTION_RESTRICT: dict[str, str] = {
    "GBPJPY=X": "SELL",   # BUY blocked: 50% WR = coin flip; SELL: 71% WR
}

# Sessions the bot may TRADE in (setups in the others are still paper-logged).
# London + New York only from 2026-11-17: over Oct 19 – Nov 16, live-rule setups won
# 56.5% (London) / 55.3% (NY) vs 41.1% (Tokyo) / 45.0% (Sydney) at 15m, and the
# Tokyo + Sydney trades lost $743 of the $634 net loss. Pre-registered test of this
# change: shadow_report.py "SESSION test" (fresh data only).
TRADE_SESSIONS = {s.strip().upper() for s in os.getenv("TRADE_SESSIONS", "LONDON,NEW_YORK").split(",") if s.strip()}

# Minimum candles between two signals on the same pair
SIGNAL_COOLDOWN_MINUTES = 15

# ─── Twelve Data (real-time forex feed, fallback when Deriv WebSocket fails) ──
# Sign up free: https://twelvedata.com/ → Dashboard → API Keys
TWELVEDATA_API_KEY = os.getenv("TWELVEDATA_API_KEY", "")

# ─── IQ Option Integration ───────────────────────────────────────────────────
# Sign up free: iqoption.com — demo account starts with $10,000 virtual
# Add to .env:  IQ_EMAIL, IQ_PASSWORD, IQ_DEMO=true
IQ_EMAIL    = os.getenv("IQ_EMAIL", "")
IQ_PASSWORD = os.getenv("IQ_PASSWORD", "")
IQ_DEMO     = os.getenv("IQ_DEMO", "true").lower() == "true"   # true = practice/$10k virtual

# yfinance symbol → IQ Option ticker (binary options only)
# USDJPY: IQ Option does not list it as a binary/turbo asset — signal emails only
# AUDUSD: AUDUSD-OTC ticker does not exist in IQ Option asset list (KeyError) — signal emails only
# EURGBP: removed — 47.8% win rate (below 58.8% break-even at 70% payout), signal emails only
# EURJPY / EURCHF: newly added — IQ asset status logged at connect to confirm support
IQ_SYMBOLS = {
    "EURUSD=X": "EURUSD",
    "GBPUSD=X": "GBPUSD",
    "USDCAD=X": "USDCAD",
    "GBPJPY=X": "GBPJPY",
    "EURJPY=X": "EURJPY",
    "EURCHF=X": "EURCHF",
}

# Deriv price feed (still used for real-time OHLCV data — no account needed)
DERIV_APP_ID = os.getenv("DERIV_APP_ID", "1089")
DERIV_SYMBOLS = {
    "EURUSD=X": "frxEURUSD",
    "GBPUSD=X": "frxGBPUSD",
    "USDJPY=X": "frxUSDJPY",
    "AUDUSD=X": "frxAUDUSD",
    "USDCAD=X": "frxUSDCAD",
    "EURGBP=X": "frxEURGBP",
    "GBPJPY=X": "frxGBPJPY",
    "EURJPY=X": "frxEURJPY",
    "EURCHF=X": "frxEURCHF",
}

# ─── Email Settings ─────────────────────────────────────────────────────────
EMAIL_SENDER    = os.getenv("EMAIL_SENDER", "")       # your Gmail address
EMAIL_PASSWORD  = os.getenv("EMAIL_PASSWORD", "")     # Gmail App Password (not your login password)
EMAIL_RECIPIENT = os.getenv("EMAIL_RECIPIENT", "")    # where signals are sent
SMTP_HOST       = os.getenv("SMTP_HOST", "smtp.hmailplus.com")
SMTP_PORT       = int(os.getenv("SMTP_PORT", "587"))

# ─── Currency ───────────────────────────────────────────────────────────────
CURRENCY = "₦"   # Nigerian Naira

# ─── Risk / Session Limits ───────────────────────────────────────────────────
ACCOUNT_BALANCE      = float(os.getenv("ACCOUNT_BALANCE", "50000"))
TRADE_AMOUNT_PCT     = 0.02    # Stake = 2% of live Deriv balance
MAX_TRADE_AMOUNT     = 10_000.0  # No cap — 2% rule governs; IQ Option's own limit is the real ceiling
MIN_TRADE_AMOUNT     = 1.0    # Deriv minimum stake (most forex pairs)
MAX_CONSECUTIVE_LOSSES = 3
MAX_DAILY_SIGNALS    = 50      # Cap emails per day

# ─── Martingale (keep disabled — extremely high risk) ───────────────────────
MARTINGALE_ENABLED    = False
MARTINGALE_MULTIPLIER = 2.0
MARTINGALE_MAX_STEPS  = 3

# ─── Legacy Pocket Option settings (unused in email-only mode) ──────────────
TRADING_MODE        = "signal"
POCKET_OPTION_SSID  = os.getenv("PO_SSID", "")
PO_ASSET_MAP        = {
    "EURUSD=X": "#EURUSD_otc", "GBPUSD=X": "#GBPUSD_otc",
    "USDJPY=X": "#USDJPY_otc", "AUDUSD=X": "#AUDUSD_otc",
    "USDCAD=X": "#USDCAD_otc", "EURGBP=X": "#EURGBP_otc",
    "GBPJPY=X": "#GBPJPY_otc",
}
TRADE_EXPIRY_SECONDS = EXPIRY_MINUTES * 60

# ─── Bot service (bot_service.py — long-running, replaces GitHub Actions) ───
# Scan this many seconds before each M5 candle closes. Turbo expiry snaps to the
# whole minute nearest now+5m, so an order placed ~15s before the close expires
# exactly on the next M5 close — one trade spans exactly one candle.
SCAN_LEAD_SECONDS = 25
# OTC is IQ Option's own synthetic price feed, not the market the strategy reads
# from Deriv — the signal has no bearing on it. Off unless explicitly enabled.
ALLOW_OTC   = os.getenv("ALLOW_OTC", "false").lower() == "true"
# Skip a placement when IQ's turbo payout is below this. Break-even WR = 1 / (1 + payout):
# 0.84 → 54.3%, 0.75 → 57.1%. The payout is also stored per trade for analysis.
MIN_PAYOUT  = float(os.getenv("MIN_PAYOUT", "0.75"))
# Give up waiting for a result this long after expiry and record UNKNOWN.
# IQ's pushes/history are short-lived; Deriv keeps every contract readable by id, so a
# Deriv outage shouldn't turn settled trades into UNKNOWN (3 did on 2026-11-23).
RESULT_GIVE_UP_SECONDS = 600
RESULT_GIVE_UP_SECONDS_DERIV = 24 * 3600
RESULT_RETRY_EVERY_SECONDS = 60   # once past the normal window, re-check at most this often

# Master switch for placing orders. false = signal-only: scan, notify, paper-log, stay
# connected to settle anything open — but never buy. Off since 2026-12-02: 6.5 weeks of
# real-market data showed no edge (411 Deriv trades, 49.6% vs ~53.7% break-even).
TRADING_ENABLED = os.getenv("TRADING_ENABLED", "true").lower() == "true"

# Which broker places the trades.
#   deriv — real-market forex Rise/Fall on the same feed the strategy reads; min 15-minute expiry.
#   iq    — IQ Option turbo. IQ only offers these pairs as OTC (synthetic prices), so with
#           ALLOW_OTC=false nothing can be placed; kept for reference.
BROKER = os.getenv("BROKER", "deriv").lower()
BROKER_EXPIRY_MINUTES = {"deriv": 15, "iq": EXPIRY_MINUTES}[BROKER]

DERIV_API_TOKEN    = os.getenv("DERIV_API_TOKEN", "")
DERIV_TRADE_APP_ID = os.getenv("DERIV_TRADE_APP_ID", "")
DERIV_ACCOUNT_ID   = os.getenv("DERIV_ACCOUNT_ID", "")

# ─── Logging ────────────────────────────────────────────────────────────────
LOG_FILE        = "logs/bot.log"
TRADE_LOG_FILE  = "logs/trades.csv"
