"""DerivBroker against a scripted fake websocket (no network)."""

import json
import time

from execution import deriv_broker as dbk


class FakeWS:
    def __init__(self, script):
        self.script, self.sent, self.q = script, [], []

    def send(self, raw):
        m = json.loads(raw)
        self.sent.append(m)
        kind = next(k for k in m if k != "req_id")
        resp = self.script[kind](m) if callable(self.script[kind]) else self.script[kind]
        self.q.append({**resp, "req_id": m["req_id"]})

    def settimeout(self, t): pass
    def recv(self): return json.dumps(self.q.pop(0))
    def close(self): pass


def make(script):
    b = dbk.DerivBroker("tok", "app", "DOT1")
    b.ws, b._last_io = FakeWS(script), time.time()
    return b


BASE = {
    "balance": {"balance": {"balance": 10000.0, "currency": "USD"}},
    "ping": {"ping": "pong"},
    "proposal": lambda m: {"proposal": {"id": "P1", "ask_price": m["amount"], "payout": round(m["amount"] * 1.85, 2)}},
    "buy": {"buy": {"contract_id": 555, "buy_price": 200.0, "balance_after": 9800.0, "start_time": 1}},
}


def test_low_payout_is_refused_before_buying():
    b = make(dict(BASE))
    res, why = b.buy("frxEURUSD", "BUY", 200.0, 15, min_payout=0.90)
    assert res is None and "payout 85%" in why
    assert not any("buy" in m for m in b.ws.sent)


def test_buys_the_quoted_proposal():
    b = make(dict(BASE))
    res, _ = b.buy("frxEURUSD", "SELL", 200.0, 15, min_payout=0.70)
    q = [m for m in b.ws.sent if "proposal" in m][-1]
    assert q["contract_type"] == "PUT" and q["duration"] == 15 and q["duration_unit"] == "m"
    assert [m for m in b.ws.sent if "buy" in m][-1]["buy"] == "P1"
    assert res["order_id"] == "555" and abs(res["payout"] - 0.85) < 1e-9


def test_requotes_at_the_payout_cap():
    def capped(m):
        if m["basis"] == "stake":
            return {"error": {"code": "ContractBuyValidationError", "details": {"field": "amount"},
                              "message": "Minimum stake of 0.50 and maximum payout of 100.00. Current payout is 352.29."}}
        return {"proposal": {"id": "P2", "ask_price": 56.77, "payout": m["amount"]}}

    b = make({**BASE, "proposal": capped})
    res, _ = b.buy("frxEURUSD", "BUY", 200.0, 15, min_payout=0.65)
    first, second = [m for m in b.ws.sent if "proposal" in m]
    assert first["basis"] == "stake" and second["basis"] == "payout" and second["amount"] == 100.0
    assert res and [m for m in b.ws.sent if "buy" in m][-1]["buy"] == "P2"


def test_result_is_read_by_contract_id():
    state = {"sold": False}
    poc = lambda m: {"proposal_open_contract": (
        {"is_sold": 1, "status": "won", "buy_price": "200.00", "sell_price": "370.00"} if state["sold"] else {"is_sold": 0})}
    b = make({**BASE, "proposal_open_contract": poc})
    assert b.pushed_result("555", 200.0, "frxEURUSD") is None
    state["sold"] = True
    assert b.pushed_result("555", 200.0, "frxEURUSD") == ("WIN", 170.0, "contract")
