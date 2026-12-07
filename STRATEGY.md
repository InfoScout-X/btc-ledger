# STRATEGY.md — Patient Momentum (BTC Ledger)

Bot: `main.py`, Python 3.13, standard library only, deterministic (no
randomness, no clock, no network). One JSON decision per input line, read
until EOF, then exit.

## What the bot watches

Three assets — ETH, SOL, RAY — each priced in BTC on 15-minute candles. For
every asset the bot keeps the last nine closes and works out the eight-candle
return R8 = close / close-eight-candles-ago − 1, roughly two hours of price
action. A move only counts if it is both large and slow: one hot candle is
noise, eight candles pointing the same way is a trend.

The bot also keeps its own copy of the books — cash balance, quantities held,
orders waiting to fill, latest closes — replaying the exchange's exact integer
arithmetic, fee included. That means at any line it knows its true equity and
its true running peak, instead of guessing them from prices alone. Every
comparison that touches money is integer cross-multiplication; no float ever
sees a balance.

| Rule | Detail |
|---|---|
| Enter | Flat, no order pending, not cooling, R8 > **+1.5%** → buy **40%** of total holdings. If 40% is more than the uncommitted BTC, buy **20%** instead; if that does not fit either, hold. |
| Exit | Holding, R8 < **−1.5%** → sell **100%** of the position. |
| Equity stop | Equity < **98%** of the running peak → sell 100% of every position held. An asset sold this way stays in cooldown (no re-entry) until its R8 turns non-positive, so a stop cannot churn into repeated buy-sell cycles. |
| Late fallback | From step **192** onward, if the bot has never bought anything and an asset's R8 > **+0.5%** → buy **20%** of it. |
| Fills | An order fills at the open of the asset's next candle. The bot settles a pending order when the asset's next line arrives exactly one step (15 min) later; a later line means the order was rejected (no candle at the next step) and nothing changed. |

## Why it is shaped this way

The score is `final BTC × (1 − worst drawdown)`, so a trade has to earn more
than the drawdown it causes. On 15-minute candles the 0.3% fee (0.6% per
round trip) and the whipsaw dominate fast rules: the house momentum baseline
(buy 20% on any up candle, sell everything on any down candle) scores
**0.6209** on the practice window while making **440 trades**. Waiting for a
strong, slow move (+1.5% over two hours) and sizing 40% cuts the trade count
to 10 and the worst drawdown to 1.83%.

The late fallback is there because an entry with zero filled trades ranks
below every entry that traded at all and takes no prize, however good its
paper score looks. In a flat final window the bot would otherwise never
trade; the fallback spends one small trade — worst case about one round-trip
fee on 20% of holdings — to buy prize eligibility.

## Backtest (honest numbers, practice window 2026-12-01 → 2026-12-04)

The replay is an exact integer port of the harness (`sim/btc-ledger/
ledger.ts`), checked against the kit's own grader: it reproduces the house
momentum baseline's official score to the pBTC (620,892,344,722 pBTC, final
787,967,223,127 pBTC, 440 trades). The numbers for this bot below come from
the kit's grader itself (`grade-local --driver process`).

| Window | Final BTC | Score | Worst DD | Trades |
|---|---|---|---|---|
| Practice, full (Dec 1–4) — official grader | 1.0519 | **1.0326** | 1.83% | 10 |
| Practice, first half | 0.9998 | 0.9905 | 0.94% | 3 |
| Practice, second half | 1.0509 | 1.0316 | 1.83% | 6 |
| Log-mirrored practice (down-trending stress) | 0.9703 | 0.9398 | 3.14% | 12 |
| Flat sideways (±0.8% sine, no trend) | 0.9991 | 0.9957 | 0.34% | 1 (fallback) |
| House momentum baseline, practice full | 0.7880 | 0.6209 | 21.20% | 440 |
| Buy-and-hold 33/33/33, practice full | 1.0809 | 1.0544 | 2.45% | 3 |
| Buy-and-hold 33/33/33, mirrored-down | 0.9144 | 0.8231 | 9.98% | 3 |
| Hold (no trades), any window | 1.0000 | 1.0000 | 0% | 0 |

How to read this: the practice window rose ~7–10% for all three alts
against BTC, so buy-and-hold wins it — but it has no way out, and on the
mirrored (falling) window it scores 0.8231. This bot gives up some of the
practice upside to keep the worst case at 0.9398. The final window (Dec 11–
14) has not been recorded yet; nothing here promises a future return. The
parameters were picked for few trades and shallow drawdowns across all four
scenarios, not for the best single practice number (a +2.5% threshold scores
1.0307 on practice but trades only 3 times and risks zero trades in a quiet
final window).

## Tests

`python3 run_tests.py` (no pytest in the sandbox): 10 tests, all passing.
- `tests/test_replay.py`: the replay engine against the official grader
  (exact pBTC match on the momentum baseline), the drawdown math, and a
  hand-computed single buy-and-hold.
- `tests/test_bot.py`: black-box subprocess tests on `main.py` — one valid
  answer per line, malformed lines answered with hold, byte-identical
  determinism across two runs, uptrend buys / downtrend sells, the late
  fallback firing on a flat-then-rising stream, and no trade on a purely
  flat stream.
