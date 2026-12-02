"""Trading-session gate (config.TRADE_SESSIONS = London + New York)."""

from datetime import datetime, timezone
from unittest import mock

from data import session


def at(h, m=0):
    real = datetime

    class Fixed(datetime):
        @classmethod
        def now(cls, tz=None):
            return real(2026, 11, 18, h, m, tzinfo=timezone.utc)   # a Wednesday

    return mock.patch.object(session, "datetime", Fixed)


def test_tokyo_hours_are_labelled_but_not_traded():
    with at(3):
        assert session.pair_session_now("EURJPY=X") == "TOKYO"
        ok, reason = session.is_session_active("EURJPY=X")
        assert not ok and "LONDON" in reason
        assert not session.is_session_active("AUDUSD=X")[0]


def test_overlap_prefers_the_traded_session():
    with at(8, 30):
        assert session.is_session_active("EURJPY=X") == (True, "LONDON")


def test_new_york_trades_and_blackout_blocks():
    with at(15, 0):
        assert session.is_session_active("USDJPY=X") == (True, "NEW_YORK")
    with at(13, 30):
        ok, reason = session.is_session_active("USDJPY=X")
        assert not ok and "blackout" in reason
