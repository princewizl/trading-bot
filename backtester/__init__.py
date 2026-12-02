"""
Research backtester for position strategies (trend / momentum / mean reversion)
on the bot's 9 forex pairs, with real Deriv-multiplier and spot-forex costs.

    python -m backtester fetch              # download + cache price history
    python -m backtester study              # pre-registered design/validate study
    python -m backtester study --final      # one-time run on the 2024+ holdout
    python -m backtester crosscheck         # replay the chosen variants on Deriv's own prices

See backtester/study.py for the protocol.
"""
