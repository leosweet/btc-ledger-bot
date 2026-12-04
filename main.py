#!/usr/bin/env python3
"""BTC Ledger bot v2 — dip-buy with a hard stop, regime filter, exact ledger.

Written from scratch for competition
u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4
($50, BTC Ledger: Trade 14 Assets, Keep the Most BTC).

Protocol (RULES.txt, agent-fun/btc-ledger/v1): stdin carries one JSON
object per line,
  {"asset":"ETH","t":<close, ms since the epoch>,"open":"...","high":"...",
   "low":"...","close":"...","volume":"0"}
with prices as decimal integer strings in pBTC (10^-12 BTC) per whole
unit. Each line is answered with exactly one decision for that line's
asset: {"action":"hold"} | {"action":"buy","pct":N} |
{"action":"sell","pct":N}, N a whole number from 20 to 100.
Any other answer counts as a hold.

Execution (RULES.txt): "Buy N. The spend is floor(E x N / 100)" and
"It fills at the open of the asset's next candle", with the 0.3% fee
(factor 9970/10000). A sell fills the same way at the next open.
"An order decided on the last step does not fill." A buy is rejected
when its spend is more than the BTC balance less the spend of other
buys still waiting to fill.

Scoring (RULES.txt): "score = floor(F x e_w / peak_w) pBTC, where w is
the step at which e_t / peak_t is smallest. That is the final BTC times
(1 - D)", D the worst drawdown of the equity curve. And: "An entry
needs at least one filled trade of its own" or it takes no prize.

What v1 got wrong (diagnosed on the practice window with a self-written
harness, RULES.txt math): v1 chased 8-step momentum (EMA 6/32, enter on
+0.6% momentum, 3% trailing stop, 30% size). Momentum at 15-minute
scale mean-reverts here: 9 of its 10 round trips lost money
(-0.26% to -0.53% of holdings each), the first half lost money
(0.9631), and the 3% trailing stop let drawdown reach 2.89%.
Score 1.0050, dev rank 1307/1457. Momentum entries were tested again
for v2 and rejected by the same data: after an up close the next
open-to-open move averages about zero, while after a down close the
bounce is real (drops under -1% bounce +0.35% to +1.0% next step).

v2 strategy (see STRATEGY.md for the full write-up):
  * Buy the dip, not the breakout. Per asset, on log closes, enter
    when the close sits DIP below its 12-step EMA — a short-term
    overshoot that has bounced back 8 times out of 9 in the practice
    window — and only when the asset is NOT in a sharp decline
    (24-step log return above -0.5%, the regime filter: no catching
    a falling knife).
  * One size: 33% of total holdings per asset, so all three assets
    can be held at once (99% deployed) and no buy can be rejected
    for insufficient balance.
  * No take-profit and no trailing stop: both were swept and both
    cost score, because they exit in the middle of the rally that
    carries the window (RAY fell 1.7% mid-rally, then made new
    highs). The only exit is a hard stop: sell everything when the
    close falls STOP_LOSS below the (spend-weighted) average fill
    price — 1.5% per position, the drawdown control v1 lacked
    (v1's was 3%).
  * Exact ledger: the bot replays its own fills (balance, positions,
    pending orders, total holdings) from the lines it has seen, using
    the same integer math as the rules, so it only ever issues a buy
    it can afford. v1 tracked "held" from its decisions alone, which
    desyncs when a buy is rejected (spend over balance); the v2
    ledger cannot desync, because every order it issues is
    affordable by construction and every fill is observed on the
    next line's open.

No randomness, no clock, no network, no state beyond the lines seen:
two runs on the same candles give identical decisions.

Standard library only. Run as: python3 -P -s main.py
"""

import json
import math
import sys

STEP_MS = 15 * 60_000
SCALE = 10 ** 12
START_BALANCE = 10 ** 12          # 1 BTC in pBTC
FEE_NUM, FEE_DEN = 9970, 10000    # 0.3% fee on every fill

# --- Strategy parameters (chosen on a flat neighbourhood, not a peak) ---
MID_SPAN = 12       # EMA span for the dip reference, in 15-minute steps
SLOW_SPAN = 32      # warmup: entries need this many closes of history
DIP = 0.006         # enter when log(EMA12) - log(close) clears this
TREND_LOOKBACK = 24  # steps for the regime filter
TREND_FLOOR = -0.005  # skip the entry when the 24-step log return is below this
STOP_LOSS = 0.015   # sell all when close falls this far (log) below avg fill
BUY_PCT = 33        # percent of total holdings per entry
COOLDOWN = 2        # steps to wait after an exit before re-entering

HOLD = {"action": "hold"}
ASSETS = ("ETH", "SOL", "RAY")


def value(qty, price):
    """value(q, p) = floor(q x p / 10^12), per RULES.txt."""
    return qty * price // SCALE


class Ledger:
    """The bot's own replay of its fills: balance, positions, pending
    orders and latest closes, in the exact integer math of RULES.txt.
    A buy is only issued when spend <= balance less pending buys, so
    no order it issues can be rejected and the ledger cannot desync
    from the replay."""

    def __init__(self):
        self.balance = START_BALANCE
        self.pos = {a: 0 for a in ASSETS}
        self.latest = {a: None for a in ASSETS}
        self.pending = {a: [] for a in ASSETS}  # (side, amount, t)

    def pending_buy_spend(self):
        return sum(amt for a in ASSETS for (s, amt, _t) in self.pending[a]
                   if s == "buy")

    def total_holdings(self):
        e = self.balance
        for a in ASSETS:
            if self.pos[a] and self.latest[a]:
                e += value(self.pos[a], self.latest[a])
        return e

    def resolve(self, asset, t, open_price):
        """Fill this asset's pending orders at this candle's open.
        An order fills only at the very next step; a pending order
        whose next step never came (no candle) is dropped, unfilled."""
        kept = []
        for (side, amt, pt) in self.pending[asset]:
            if t == pt + STEP_MS:
                if side == "buy":
                    qty = (amt * FEE_NUM // FEE_DEN) * SCALE // open_price
                    if qty:
                        self.balance -= amt
                        self.pos[asset] += qty
                        yield ("buy", qty, open_price, amt)
                else:
                    proceeds = value(amt, open_price) * FEE_NUM // FEE_DEN
                    self.balance += proceeds
                    self.pos[asset] -= amt
                    if self.pos[asset] <= 0:
                        self.pos[asset] = 0
                        yield ("sell", amt, open_price, amt)
            elif t > pt + STEP_MS:
                pass  # stale: never filled, drop silently
            else:
                kept.append((side, amt, pt))
        self.pending[asset] = kept


class AssetState:
    """Per-asset view: EMA, close history, entry lots, peak, cooldown."""

    def __init__(self):
        self.n = 0
        self.ema_mid = None
        self.closes = []           # log closes
        self.lots = []             # (log fill price, spend) of open lots
        self.peak_log = None       # highest log close since first lot
        self.cooldown_until = -1

    def avg_entry_log(self):
        """Spend-weighted mean of the log fill prices."""
        wsum = sum(w for _x, w in self.lots)
        return sum(x * w for x, w in self.lots) / wsum

    def update(self, log_close):
        a_mid = 2.0 / (MID_SPAN + 1)
        if self.ema_mid is None:
            self.ema_mid = log_close
        else:
            self.ema_mid += a_mid * (log_close - self.ema_mid)
        self.closes.append(log_close)
        self.n += 1

    def trend_return(self):
        """Log return over the last TREND_LOOKBACK steps, or None."""
        if len(self.closes) <= TREND_LOOKBACK:
            return None
        return self.closes[-1] - self.closes[-1 - TREND_LOOKBACK]


ledger = Ledger()
states = {a: AssetState() for a in ASSETS}


def decide(line):
    """The decision for one candle line."""
    try:
        c = json.loads(line)
    except (ValueError, RecursionError):
        return HOLD
    if not isinstance(c, dict):
        return HOLD
    asset, t = c.get("asset"), c.get("t")
    open_, close = c.get("open"), c.get("close")
    if not isinstance(asset, str) or type(t) is not int:
        return HOLD
    if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
            and isinstance(close, str) and close.isascii() and close.isdigit()):
        return HOLD
    if len(open_) > 20 or len(close) > 20:
        return HOLD
    o, k = int(open_), int(close)
    if o <= 0 or k <= 0:
        return HOLD
    if asset not in states:
        # Unknown asset: hold, but still track its latest close so the
        # ledger's total holdings stay right if it ever trades.
        ledger.latest[asset] = k
        return HOLD

    st = states[asset]
    log_open = math.log(o)
    log_close = math.log(k)
    ledger.latest[asset] = k

    # Resolve this asset's pending fills at this candle's open.
    for (side, _qty, _px, spend) in ledger.resolve(asset, t, o):
        if side == "buy":
            st.lots.append((log_open, spend))
            if st.peak_log is None:
                st.peak_log = log_open
        else:
            st.lots = []
            st.peak_log = None
    st.update(log_close)

    held = ledger.pos[asset] > 0
    if held and st.lots:
        if st.peak_log is None or log_close > st.peak_log:
            st.peak_log = log_close
        # The only exit: a hard stop below the average fill price.
        if log_close < st.avg_entry_log() - STOP_LOSS:
            e = ledger.total_holdings()
            amt = min(ledger.pos[asset],
                      (e * 100 // 100) * SCALE // k)
            ledger.pending[asset].append(("sell", amt, t))
            st.cooldown_until = st.n + COOLDOWN
            return {"action": "sell", "pct": 100}
        return HOLD

    # Flat: buy the dip, unless in a sharp decline or on cooldown.
    if st.n < SLOW_SPAN or st.n <= st.cooldown_until:
        return HOLD
    trend = st.trend_return()
    if trend is not None and trend < TREND_FLOOR:
        return HOLD
    if st.ema_mid - log_close >= DIP:
        e = ledger.total_holdings()
        spend = e * BUY_PCT // 100
        if spend <= ledger.balance - ledger.pending_buy_spend():
            ledger.pending[asset].append(("buy", spend, t))
            return {"action": "buy", "pct": BUY_PCT}
    return HOLD


def main():
    """Answer every line on stdin with one decision line on stdout,
    flushed at once, until end of input, then exit."""
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(decide(line), separators=(",", ":")) + "\n")
        out.flush()


main()
