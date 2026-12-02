"""Quick Pullback-Pop: one long swing on cbBTC, long only.

Entry: a 10 bps pullback off the running maximum close arms the entry;
enter when the close bounces 10 bps off the lowest close since arming.
Forced entry when 28 batches remain if no entry happened yet. In: at
most 2 x $100 lots per batch. Out: +50 bps take profit, or exit when 11
batches remain, 2 x $100.05 slices per batch, last slice sells all that
remains. DONE guard tops fills up to 20. Integer arithmetic only.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

SYMBOL = "CBBTC"
N = 240
D = 10
CONF = 10
TP = 50
NLOTS = 10
BUY_PER_BATCH = 2
SELL_PER_BATCH = 2
END_EXIT = 11
FORCED_AT = 28
ENTRY_UNTIL = 33
LOT = 100000000
SLICE = 100050000

_state = "WAIT"
_run_max = 0
_armed = False
_low = 0
_entry_close = 0
_tobuy = 0
_fills = 0
_entered = False


def _ceil_div(a, b):
    return (a + b - 1) // b


def _slice_qty(close):
    return _ceil_div(SLICE * 10000000, close)


def _buy_order(slip):
    return {"side": "buy", "client_id": None, "symbol": SYMBOL,
            "notional_quote_units": LOT, "max_slippage_bps": slip}


def _sell_order(qty, slip):
    return {"side": "sell", "client_id": None, "symbol": SYMBOL,
            "qty": qty, "max_slippage_bps": slip}


def _with_ids(orders, seq):
    for i, o in enumerate(orders):
        o["client_id"] = "qpp3-" + str(seq) + "-" + str(i)
    return orders


def _final_sells(s, qty, close, need, per, slip):
    value = s.value(SYMBOL, qty, close)
    sq = _slice_qty(close)
    # k slices plus one sell-all = k + 1 fills, at most `need` fills in
    # total; keep at least one unit of value in the remainder.
    k = min(per, need) - 1
    cap = (value - 1) // SLICE
    if k > cap:
        k = cap
    if k > 15:
        k = 15
    if k < 0:
        k = 0
    rest = qty - k * sq
    while rest <= 0 and k > 0:
        k = k - 1
        rest = qty - k * sq
    if rest > 0 and s.value(SYMBOL, rest, close) == 0 and k > 0:
        k = k - 1
        rest = qty - k * sq
    orders = []
    for _ in range(k):
        orders.append(_sell_order(sq, slip))
    if rest > 0:
        orders.append(_sell_order(rest, slip))
    return orders


def on_batch(s, batch):
    global _state, _run_max, _armed, _low, _entry_close, _tobuy, _fills, _entered
    for f in batch.get("fills") or []:
        if f.get("status") == "filled":
            _fills = _fills + 1
        elif f.get("status") == "rejected" and f.get("side") == "buy" and _state == "IN":
            _tobuy = _tobuy + 1
    seq = s.seq
    left = N - 1 - seq
    close = s.close(SYMBOL)
    if left <= 0 or close is None:
        return []
    has_bar = False
    for b in batch.get("bars") or []:
        if b.get("symbol") == SYMBOL:
            has_bar = True
            break
    if has_bar and close > _run_max:
        _run_max = close
    holding = s.positions.get(SYMBOL)
    qty = holding.qty if holding is not None else 0
    if _state == "WAIT" and has_bar:
        go = False
        if left >= ENTRY_UNTIL:
            if not _armed and close * 10000 <= _run_max * (10000 - D):
                _armed = True
                _low = close
            if _armed:
                if close < _low:
                    _low = close
                if close * 10000 >= _low * (10000 + CONF):
                    go = True
        elif not _entered and left <= FORCED_AT:
            go = True
        if go:
            _state = "IN"
            _entry_close = close
            _tobuy = NLOTS
            _armed = False
            _entered = True
    if _state == "IN":
        take = left <= END_EXIT or (qty > 0 and close * 10000 >= _entry_close * (10000 + TP))
        if take and qty > 0:
            _state = "OUT"
            _tobuy = 0
        elif _tobuy > 0:
            n = BUY_PER_BATCH
            if n > _tobuy:
                n = _tobuy
            afford = s.cash // LOT
            if n > afford:
                n = afford
            if n <= 0:
                return []
            _tobuy = _tobuy - n
            orders = []
            for _ in range(n):
                orders.append(_buy_order(100))
            return _with_ids(orders, seq)
        else:
            return []
    if _state == "OUT":
        if qty == 0:
            _state = "DONE"
            return []
        need = 20 - _fills
        if need < 1:
            need = 1
        value = s.value(SYMBOL, qty, close)
        nsl = _ceil_div(value, SLICE)
        denom = left - 1
        if denom < 1:
            denom = 1
        per = _ceil_div(nsl, denom)
        if per < SELL_PER_BATCH:
            per = SELL_PER_BATCH
        slip = 10000 if left <= 3 else 300
        if nsl <= per:
            orders = _final_sells(s, qty, close, need, per, slip)
        else:
            sq = _slice_qty(close)
            orders = []
            for _ in range(per):
                orders.append(_sell_order(sq, slip))
        return _with_ids(orders, seq)
    if _state == "DONE":
        if _fills >= 20:
            return []
        need = 20 - _fills
        if qty > 0:
            orders = _final_sells(s, qty, close, need, need, 10000)
            return _with_ids(orders, seq)
        if left >= 3:
            n = _ceil_div(need, 2)
            if n > 8:
                n = 8
            afford = s.cash // LOT
            if n > afford:
                n = afford
            if n <= 0:
                return []
            orders = []
            for _ in range(n):
                orders.append(_buy_order(10000))
            return _with_ids(orders, seq)
        return []
    return []


if __name__ == "__main__":
    makefun_bars.run(on_batch)
