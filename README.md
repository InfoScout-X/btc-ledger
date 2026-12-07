[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/InfoScout-X/btc-ledger/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/InfoScout-X/btc-ledger/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

# BTC Ledger — Patient Momentum

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A trading bot for the make.fun **BTC Ledger** bounty: it starts with 1 BTC of
paper money and trades ETH, SOL and RAY against BTC on 15-minute candles,
paying a 0.3% fee, scored on the BTC it finishes with times (1 − worst
drawdown).

Strategy in one line: only trade a strong, slow move, and cut the whole book
fast when the equity curve turns. Buy 40% when an asset is up more than 1.5%
over the last 8 candles (2 hours); sell everything when it is down more than
1.5% over the same span, or when equity falls under 98% of its peak. A late
fallback (from step 192, +0.5% over 8 candles, 20%) guarantees at least one
filled trade even in a flat window. See [STRATEGY.md](STRATEGY.md).

## Practice result (kit's own grader, `grade-local`)

| | |
|---|---|
| Score | **1.0326 BTC** (1,032,596,685,236 pBTC) |
| Final BTC | 1.0519 BTC |
| Worst drawdown | 1.83% |
| Trades | 10, 0 rejected |

## Run the tests

```sh
python3 run_tests.py   # 10 tests, stdlib only, no pytest needed
```

## Files

- `main.py` — the bot (Python 3.13, stdlib only)
- `STRATEGY.md` — how it decides, and the honest backtest table
- `tests/` — replay-engine tests and black-box bot tests
- `LICENSE` — MIT
