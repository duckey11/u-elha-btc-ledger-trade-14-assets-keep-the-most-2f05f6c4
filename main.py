#!/usr/bin/env python3
"""BTC Ledger bot: EMA 12/48 crossover with momentum, trailing stop and
drawdown guard.

Protocol: reads one JSON candle per line on stdin, answers exactly one JSON
decision per line on stdout, flushes each answer, exits on EOF.

Python standard library only. No network, no file access, no randomness,
no clock. Fully deterministic: the same input always yields the same
answers byte for byte.

Ledger model (mirrors the market rules):
  * Start 1 BTC = 1_000_000_000_000 pBTC.
  * Total holdings E = BTC balance + sum of positions valued at latest close.
  * A buy of N% spends floor(E*N/100) pBTC, filled at the asset's next
    candle open: qty = floor(floor(spend*9970/10000) * 10**12 / open),
    0.3% fee; the BTC balance falls by the spend only at the fill.
  * A sell of N% sells floor(floor(E*N/100) * 10**12 / latest close)
    units, or the whole position when that is as much or more, filled at
    the next open: proceeds = floor(value(qty, open) * 9970 / 10000).
  * Orders decided on the last step never fill.
"""

import json
import sys

START_BTC = 1_000_000_000_000  # pBTC
SCALE = 10 ** 12
FEE_NUM = 9970
FEE_DEN = 10000
ASSETS = ("ETH", "SOL", "RAY")

FAST_SPAN = 12
SLOW_SPAN = 48
ALPHA_FAST = 2.0 / (FAST_SPAN + 1)   # 2/13
ALPHA_SLOW = 2.0 / (SLOW_SPAN + 1)   # 2/49

BUY_PCT = 25
SELL_PCT = 100
STOP_NUM = 97            # trailing stop: sell below 97% of peak since entry
MOMENTUM_NUM = 1010     # 12-close return must exceed +1.0%
MOMENTUM_DEN = 1000
MAX_TOTAL_POS_PCT = 60   # never hold more than 60% of E in positions
DD_BUY_MAX_NUM = 3       # no new buys while drawdown >= 3%
DD_SELL_NUM = 95         # emergency exit while E < 95% of peak
LAST_BUY_LINE = 860      # 288 steps x 3 assets = 864 lines; no buys in
                         # the final ~4 steps (an order there never fills)


class AssetState:
    __slots__ = ("closes", "ema_fast", "ema_slow", "qty", "entry",
                 "peak", "last_close", "pending_buy", "pending_sell")

    def __init__(self):
        self.closes = []
        self.ema_fast = None
        self.ema_slow = None
        self.qty = 0                 # units of 10**-12 asset
        self.entry = 0               # fill open price (pBTC) of the position
        self.peak = 0                # highest close since entry (pBTC)
        self.last_close = 0          # latest close (pBTC)
        self.pending_buy = None      # spend in pBTC, or None
        self.pending_sell = None     # qty in 10**-12 units, or None


def value_pbtc(qty, price):
    return qty * price // SCALE


def main():
    states = {a: AssetState() for a in ASSETS}
    btc = START_BTC
    peak_e = START_BTC
    lines_seen = 0
    out = sys.stdout

    for raw in sys.stdin:
        lines_seen += 1
        try:
            msg = json.loads(raw)
            asset = msg["asset"]
            open_p = int(msg["open"])
            close_p = int(msg["close"])
        except Exception:
            out.write('{"action":"hold"}\n')
            out.flush()
            continue

        st = states.get(asset)
        if st is None:
            st = AssetState()
            states[asset] = st

        # 1. Settle this asset's pending order at this candle's open.
        if st.pending_buy is not None:
            spend = st.pending_buy
            st.pending_buy = None
            if open_p > 0 and spend > 0:
                qty = (spend * FEE_NUM // FEE_DEN) * SCALE // open_p
                if qty > 0:
                    if st.qty == 0:
                        st.entry = open_p
                        st.peak = open_p
                    st.qty += qty
                    btc -= spend
        if st.pending_sell is not None:
            qty = st.pending_sell
            st.pending_sell = None
            if open_p > 0 and qty > 0 and st.qty > 0:
                if qty > st.qty:
                    qty = st.qty
                proceeds = value_pbtc(qty, open_p) * FEE_NUM // FEE_DEN
                st.qty -= qty
                btc += proceeds
                if st.qty == 0:
                    st.entry = 0
                    st.peak = 0

        # 2. Update closes and EMAs; update the position peak.
        st.closes.append(close_p)
        st.last_close = close_p
        if st.ema_fast is None:
            st.ema_fast = float(close_p)
            st.ema_slow = float(close_p)
        else:
            st.ema_fast = ALPHA_FAST * close_p + (1.0 - ALPHA_FAST) * st.ema_fast
            st.ema_slow = ALPHA_SLOW * close_p + (1.0 - ALPHA_SLOW) * st.ema_slow
        if st.qty > 0 and close_p > st.peak:
            st.peak = close_p

        # 3. Total holdings and drawdown.
        pos_value = 0
        for a in ASSETS:
            s = states[a]
            if s.qty > 0 and s.last_close > 0:
                pos_value += value_pbtc(s.qty, s.last_close)
        total = btc + pos_value
        if total > peak_e:
            peak_e = total

        action = {"action": "hold"}

        # Warmup: the slow EMA does not exist before 48 closes.
        if len(st.closes) >= SLOW_SPAN:
            if st.qty > 0:
                # Exit the whole position on a 3% trailing stop, a
                # bearish EMA crossover, or a 5% equity drawdown.
                stop_hit = close_p * 100 < st.peak * STOP_NUM
                cross_down = st.ema_fast < st.ema_slow
                dd_hard = total * 100 < peak_e * DD_SELL_NUM
                if stop_hit or cross_down or dd_hard:
                    amount = total * SELL_PCT // 100 * SCALE // close_p \
                        if close_p > 0 else 0
                    if amount > st.qty:
                        amount = st.qty
                    if amount > 0:
                        st.pending_sell = amount
                        action = {"action": "sell", "pct": SELL_PCT}
            else:
                # Enter with 25% of holdings only when every gate passes.
                closes = st.closes
                ret_ok = close_p * MOMENTUM_DEN > \
                    closes[-13] * MOMENTUM_NUM
                dd_ok = (peak_e - total) * 100 < peak_e * DD_BUY_MAX_NUM
                cap_ok = pos_value * 100 < total * MAX_TOTAL_POS_PCT
                late_ok = lines_seen < LAST_BUY_LINE
                trend_ok = st.ema_fast > st.ema_slow and \
                    close_p > st.ema_slow
                if trend_ok and ret_ok and dd_ok and cap_ok and late_ok:
                    spend = total * BUY_PCT // 100
                    pending_spend = 0
                    for a in ASSETS:
                        pb = states[a].pending_buy
                        if pb is not None:
                            pending_spend += pb
                    if 0 < spend <= btc - pending_spend:
                        st.pending_buy = spend
                        action = {"action": "buy", "pct": BUY_PCT}

        out.write(json.dumps(action, separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
