#!/usr/bin/env python3
"""BTC Ledger bot — trend-following with confirmation, small size, fast exit.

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
"An order decided on the last step does not fill."

Scoring (RULES.txt): "score = floor(F x e_w / peak_w) pBTC, where w is
the step at which e_t / peak_t is smallest. That is the final BTC times
(1 - D)", D the worst drawdown of the equity curve. And: "An entry
needs at least one filled trade of its own" or it takes no prize.

Strategy (see STRATEGY.md for the full write-up):
  score = final BTC x (1 - worst drawdown), so drawdown is a
  multiplicative penalty — protecting capital matters more than chasing
  return. The bot therefore only rides a confirmed uptrend, in small
  size, and leaves fast when the trend turns or the position gives
  back its gains.
  Per asset, on log closes:
    * fast EMA (span FAST_SPAN) vs slow EMA (span SLOW_SPAN);
    * entry only when fast is above slow by a gap, fast is rising,
      and the 8-step log return clears ENTRY_MOM — three independent
      confirmations, so sideways chop does not trigger a trade;
    * buy BUY_PCT of total holdings (one position per asset);
    * exit in full when fast falls back below slow, or when the
      close drops TRAIL_STOP below the trailing peak since entry
      (a 1% give-back cap on every position);
    * a short cooldown after an exit, so one whipsaw does not
      immediately re-enter.
  No randomness, no clock, no network, no state beyond the closes
  seen: two runs on the same candles give identical decisions.

Standard library only. Run as: python3 -P -s main.py
"""

import json
import math
import sys

STEP_MS = 15 * 60_000

# --- Strategy parameters (chosen for robustness, not fitted to one window) ---
FAST_SPAN = 6        # fast EMA span, in 15-minute steps (~1.5 h)
SLOW_SPAN = 32       # slow EMA span, in 15-minute steps (~8 h)
ENTRY_GAP = 0.0005   # fast EMA must clear slow EMA by this log gap
ENTRY_MOM = 0.006    # 8-step log return must clear this to enter
MOM_LOOKBACK = 8     # steps for the entry momentum confirmation
TRAIL_STOP = 0.030   # sell when close falls this far (log) below trailing peak
BUY_PCT = 30         # percent of total holdings per entry
COOLDOWN = 3         # steps to wait after an exit before re-entering

HOLD = {"action": "hold"}


class AssetState:
    """Per-asset view: EMA pair, momentum history, position, pending order."""

    def __init__(self):
        self.n = 0                 # lines seen for this asset
        self.ema_fast = None
        self.ema_slow = None
        self.prev_fast = None
        self.closes = []           # log closes, for the momentum lookback
        self.held = False
        self.pending = None        # (side, t) of the order decided last line
        self.entry_log = None      # log price at which the position filled
        self.peak_log = None       # highest log close since entry
        self.cooldown_until = -1   # step index before which no re-entry

    def resolve_pending(self, t, open_log):
        """An order decided on this asset's previous line filled at this
        candle's open only when this is the very next step (RULES.txt:
        "It fills at the open of the asset's next candle")."""
        if self.pending is not None and t == self.pending[1] + STEP_MS:
            side = self.pending[0]
            self.held = side == "buy"
            if self.held:
                self.entry_log = open_log
                self.peak_log = open_log
            else:
                self.entry_log = None
                self.peak_log = None
        self.pending = None

    def update(self, log_close):
        """Update the EMA pair and the momentum history with this close."""
        a_fast = 2.0 / (FAST_SPAN + 1)
        a_slow = 2.0 / (SLOW_SPAN + 1)
        self.prev_fast = self.ema_fast
        if self.ema_fast is None:
            self.ema_fast = log_close
            self.ema_slow = log_close
        else:
            self.ema_fast += a_fast * (log_close - self.ema_fast)
            self.ema_slow += a_slow * (log_close - self.ema_slow)
        self.closes.append(log_close)
        self.n += 1

    def momentum(self):
        """Log return over the last MOM_LOOKBACK steps, or None if too few."""
        if len(self.closes) <= MOM_LOOKBACK:
            return None
        return self.closes[-1] - self.closes[-1 - MOM_LOOKBACK]


states = {}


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

    st = states.setdefault(asset, AssetState())
    log_open = math.log(o)
    log_close = math.log(k)
    st.resolve_pending(t, log_open)
    st.update(log_close)

    if st.held:
        # Track the trailing peak from the close, and exit in full on
        # either a trend reversal or a give-back past the trailing stop.
        if st.peak_log is None or log_close > st.peak_log:
            st.peak_log = log_close
        if st.ema_fast < st.ema_slow or log_close < st.peak_log - TRAIL_STOP:
            st.pending = ("sell", t)
            st.cooldown_until = st.n + COOLDOWN
            return {"action": "sell", "pct": 100}
        return HOLD

    # Not holding: enter only on three confirmations — EMA gap, rising
    # fast EMA, and momentum over the lookback — and outside cooldown.
    if st.n <= COOLDOWN or st.n < SLOW_SPAN:
        return HOLD
    if st.n <= st.cooldown_until:
        return HOLD
    mom = st.momentum()
    if mom is None:
        return HOLD
    if (st.ema_fast > st.ema_slow + ENTRY_GAP
            and st.prev_fast is not None and st.ema_fast > st.prev_fast
            and mom > ENTRY_MOM):
        st.pending = ("buy", t)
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
