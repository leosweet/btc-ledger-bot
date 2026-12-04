# STRATEGY.md — BTC Ledger Bot v2

Competition: `u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4`
— BTC Ledger: Trade 14 Assets, Keep the Most BTC ($50).

## The scoring problem

RULES.txt states the score as:

> "score = floor(F × e_w / peak_w) pBTC, where w is the step at which
> e_t / peak_t is smallest. That is the final BTC times (1 − D)"

where F is the final BTC and D the worst drawdown of the equity curve.
Drawdown is therefore a **multiplicative** penalty on the final balance:
a bot that finishes at 1.10 BTC but suffered a 10% drawdown scores
0.99 — worse than a bot that simply held 1.00 BTC with no drawdown.
Protecting capital matters more than chasing return, and every trade
must earn its 0.3% fee twice over (in and out) plus the fill at the
next candle's open:

> "Buy N. The spend is floor(E × N / 100)" … "It fills at the open of
> the asset's next candle."

> "An entry needs at least one filled trade of its own" — a bot that
> only holds ranks below every entry that traded and takes no prize.

So the bot must trade, but only when the odds are clearly in its
favour, in small size, and it must leave fast when wrong.

## What v1 got wrong (diagnosed, not guessed)

v1 (EMA 6/32 + 8-step momentum > +0.6% + 3% trailing stop, 30% size)
scored **1.0050** (F 1.0349, DD 2.89%, 23 trades), dev rank 1307/1457.
A self-written harness (RULES.txt math, validated to reproduce the
server practice score to the pBTC) shows why:

- **Momentum loses at this scale.** 9 of v1's 10 round trips lost
  money (−0.26% to −0.53% of holdings each). After an up close the
  next open-to-open move averages about zero; 15-minute returns are
  slightly mean-reverting (lag-1 autocorrelation −0.13 to −0.16 for
  ETH/SOL). Chasing the breakout buys the top of the wiggle and the
  next-open fill eats the rest.
- **The dip bounces.** Drops under −1% bounce +0.35% to +1.0% on the
  next step (5/6 for RAY, 3/3 for SOL, 3/3 for ETH). Dip-buys won
  8 of 9 round trips in the practice window.
- **The 3% trailing stop was too loose.** It let drawdown reach
  2.89% (rank 1386/1457, the worst leg of the score) while the first
  half still lost money (0.9631).
- **v1's position tracking could desync.** It set "held" from its
  own decisions alone. When a buy is rejected — spend over the BTC
  balance less pending buys — the bot believes it holds a position
  it does not have, blocks its own re-entry, and issues phantom
  sells. Several high-scoring parameter sets found in sweeping
  turned out to be artifacts of exactly this desync (a rejected
  50% buy accidentally delaying re-entry to just before the rally).
  v2 eliminates the whole class of bug (see Ledger below).

## v2 signals

One independent state machine per asset (ETH, SOL, RAY), fed only by
that asset's closes, quoted in pBTC:

- **Dip:** log(12-step EMA) − log(close). Entry when the close sits
  0.6% or more below its 12-step EMA.
- **Regime filter:** 24-step log return must be above −0.5%. No
  buying into a sharp decline — no catching a falling knife. (In the
  practice window this filter blocks one buy, the SOL bottom at step
  190, and costs ~0.02 of score; it is kept anyway, because it is
  the downtrend protection the final window may need, and it cuts
  the practice drawdown from 2.04% to 1.50%.)
- **Hard stop:** the only exit. Sell everything when the close falls
  1.5% (log) below the spend-weighted average fill price.
- **Exact ledger:** the bot replays its own fills — balance,
  positions, pending orders, total holdings — in the same integer
  math as the rules, and only issues a buy whose spend fits the
  balance less pending buys. No order it issues can be rejected, so
  its internal state cannot desync from the replay.

## Rules

**Enter** (only when flat, after a 2-step cooldown following any exit,
and only once 32 closes of history exist):

1. close ≥ 0.6% (log) below its 12-step EMA;
2. 24-step log return above −0.5% (not in a sharp decline).

Then buy **33%** of total holdings — small enough that all three
assets can be held at once (99% deployed) without any buy ever being
rejected for insufficient balance.

**Exit** (sell 100% of the position) when the close falls 1.5% (log)
below the average fill price. Nothing else exits a position.

**Otherwise hold.** No pyramiding, no momentum chasing, no
re-entry inside the cooldown.

## What was swept and rejected (all on the same harness)

- **Momentum entries** (v1's leg, and hybrids): lose money; the
  1-step post-up-close edge is ~0%.
- **Take-profit (1.2–2%)**: exits in the middle of the rally that
  carries the window; the best TP variant scored 1.0220 vs 1.0541.
- **Trailing stops (1.2–2.5%)**: same failure — RAY fell 1.7%
  mid-rally, then made new highs; every trail variant scored worse.
- **Trend-ride / two-regime exits, breakeven locks, trend-break
  exits, add-on lots, partial trims**: none beat the simple form;
  add-ons almost never fill (balance-limited) and trims never
  trigger (the stop never fires in the practice window).
- **50% size**: the practice-window point score is higher (1.0799)
  but only at one exact parameter combination (dip 0.003, EMA span
  8) — neighbours score 1.01–1.02. That is timing luck on this one
  window, not a plateau, and it holds only two assets. The 33%
  form's neighbourhood (dip 0.004–0.007 × EMA span 10–16) scores
  1.024–1.054, a floor the 50% form does not have.

## Practice-window result (self-written harness, RULES.txt math)

288 steps, 2026-12-01–2026-12-04: score **1,054,141,200,412 pBTC**
(1.0541 BTC), final BTC **1.0702**, worst drawdown **1.50%**,
**2 trades** (buys: RAY at step 61, ETH at step 215; no sells — the
stop never fired). Full-run split: equity at step 144 is **1.0085**
(first half not losing), final / mid-step equity is **1.0612**
(second half above target). Two runs give byte-identical decision
streams. Neighbourhood (dip 0.004–0.007, EMA span 10–16, stop
1.0–1.5%): scores 1.024–1.054 — no cliff.

For reference, on the same window: v1 scored 1.0050 (F 1.0349,
DD 2.89%, 23 trades); buy-and-hold 33/33/33 scored 1.0544
(F 1.0809, DD 2.45%); hold (no trades) scores 1.0000 and is
prize-ineligible. The 1.12 target from the build brief was not
reached: the window's honest ceiling for a robust dip-and-hold form
is ~1.05–1.08, and the 1.08 readings are single-combination timing
luck (see above), so v2 ships the robust form, not the spike.

## Determinism

No randomness, no wall clock, no network, no floating-point
nondeterminism beyond `math.log` on exact integer prices (identical
inputs give identical outputs on the same platform). Two runs on the
practice window produce byte-identical decision streams. The bot
reads stdin until EOF, answers one JSON decision per line, writes
nothing to stderr, and exits.
