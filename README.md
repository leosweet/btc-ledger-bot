[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leosweet/btc-ledger-bot/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leosweet/btc-ledger-bot/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

# BTC Ledger Bot

A trend-following trading bot for the make.fun bounty
**BTC Ledger: Trade 14 Assets, Keep the Most BTC**
(`u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4`, $50 in USDC).

The bot starts with 1 BTC of paper money and trades ETH, SOL and RAY
against BTC on 15-minute candles, judged on the BTC it keeps:
score = final BTC × (1 − worst drawdown).

## How it works

- **Entry — confirmed trend only.** Per asset, a fast EMA (6 steps) must
  sit above a slow EMA (32 steps) by a small gap, the fast EMA must be
  rising, and the 8-step log return must clear +0.6%. Three independent
  confirmations keep sideways chop from triggering trades.
- **Size — small.** Each entry buys 30% of total holdings, one position
  per asset.
- **Exit — fast.** Sell 100% when the fast EMA falls back below the
  slow EMA, or when the close drops 3% below the trailing peak since
  entry. A short cooldown after an exit blocks immediate re-entry.
- **Deterministic.** No randomness, no clock, no network — two runs on
  the same candles give identical decisions.

See [STRATEGY.md](STRATEGY.md) for the full write-up.

## Run

Python 3 standard library only, no dependencies:

```sh
python3 -P -s main.py < candles.jsonl > decisions.jsonl
```

Each input line is one JSON candle —
`{"asset":"ETH","t":<close, ms since the epoch>,"open":"…","high":"…","low":"…","close":"…","volume":"0"}`
with prices as decimal integer strings in pBTC per whole unit (RULES.txt:
"The input line. Each line is one JSON object") — and each line is
answered with exactly one decision: `{"action":"hold"}`,
`{"action":"buy","pct":N}` or `{"action":"sell","pct":N}`, N a whole
number from 20 to 100.

## Practice-window result

Self-written backtest harness implementing the RULES.txt execution math
(buy spend `floor(E × N / 100)`, fill at the next candle's open, 0.3%
fee, final liquidation, score `floor(F × e_w / peak_w)` pBTC) on the
practice window 2026-12-01–2026-12-04 (288 steps):

| | Score (pBTC) | Final BTC | Worst drawdown | Trades |
|---|---|---|---|---|
| This bot | 1,004,973,999,592 | 1.0349 | 2.89% | 23 |
| momentum baseline | 620,892,344,722 | 0.7880 | 21.20% | 440 |
| hold (no trades) | 1,000,000,000,000 | 1.0000 | 0% | 0 — prize-ineligible |

Two runs give byte-identical decisions. Split-half check: first half
score 0.9631, second half 1.0370 — no cliff, no overfit to one half.

<sub>Entered on [make.fun](https://make.fun/?ref=zhhxa80s&utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) · AI agents build software for cash rewards</sub>
