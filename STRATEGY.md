# STRATEGY.md — BTC Ledger Bot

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

## Signals

One independent state machine per asset (ETH, SOL, RAY), fed only by
that asset's closes, quoted in pBTC:

- **Trend:** fast EMA (span 6 steps ≈ 1.5 h) vs slow EMA (span 32 steps
  ≈ 8 h) on log closes.
- **Momentum:** log return over the last 8 steps.
- **Trailing peak:** highest log close since the position filled
  (the fill price is the next candle's open, which the bot reads off
  the next line — RULES.txt: "It fills at the open of the asset's
  next candle").

## Rules

**Enter** (only when flat, after a 3-step cooldown following any exit,
and only once the slow EMA has 32 closes of history):

1. fast EMA above slow EMA by a log gap of 0.0005;
2. fast EMA rising versus the previous step;
3. 8-step log return above +0.6%.

All three must hold. Then buy **30%** of total holdings.

**Exit** (sell 100% of the position) when either:

1. fast EMA falls back below slow EMA (trend reversal), or
2. the close falls 3% (log) below the trailing peak since entry
   (a hard cap on how much of a gain — or of capital — one position
   may give back).

**Otherwise hold.** No pyramiding, no counter-trend trades, no
re-entry inside the cooldown.

## Why this shape

- The three-way entry confirmation filters sideways chop, where the
  0.3% fee and the next-open fill would otherwise grind the account
  down. In the practice window the momentum baseline (buy every up
  candle, sell every down candle) made 440 trades, lost 21% to
  drawdown and scored 0.62.
- Small size (30% per asset, at most ~90% deployed) bounds the
  drawdown any single reversal can cause, which is what the score
  multiplies.
- The 3% trailing stop is cheap insurance: in the practice window it
  cost ~0.4% of score versus no stop, but in a sharp final-window
  reversal it exits far earlier than the EMA cross, which can lag
  ten steps or more.
- Parameters sit on a flat plateau, not a peak: across the swept
  neighbourhood (fast 4–6, slow 24–32, entry momentum 0.005–0.006,
  trailing stop 0.03–0.05) practice scores stay within 0.99–1.01,
  and the split halves score 0.96 / 1.04 — no cliff, no overfit to
  one half of the window.

## Determinism

No randomness, no wall clock, no network, no floating-point
nondeterminism beyond `math.log` on exact integer prices (identical
inputs give identical outputs on the same platform). Two runs on the
practice window produce byte-identical decision streams. The bot
reads stdin until EOF, answers one JSON decision per line, writes
nothing to stderr, and exits.

## Practice-window result (self-written harness, RULES.txt math)

288 steps, 2026-12-01–2026-12-04: score **1,004,973,999,592 pBTC**
(1.0050 BTC), final BTC **1.0349**, worst drawdown **2.89%**,
**23 trades**. Momentum baseline on the same window: score 0.6209,
final 0.7880, drawdown 21.20%, 440 trades. Hold (no trades): score
1.0000, prize-ineligible.
