"""Tests for the lab replay engine (exact integer port of harness ledger.ts).

The anchor test ties the lab to the official grader: the house momentum baseline
graded by `grade-local --driver process` scores 620892344722 pBTC, final
787967223127 pBTC, 440 trades on the practice window. The lab must reproduce
those exact integers.
"""
import sys
sys.path.insert(0, "lab")
sys.path.insert(0, ".")
from lab import btc_quote, load_usd, run_strategy, Engine, PBTC, UNIVERSE


def momentum_baseline():
    held = {}

    def decide(k, cd, snap):
        a = cd["asset"]
        o, c = cd["o"], cd["c"]
        h = held.get(a, False)
        if c > o and not h:
            held[a] = True
            return {"action": "buy", "pct": 20}
        if c < o and h:
            held[a] = False
            return {"action": "sell", "pct": 100}
        return {"action": "hold"}

    return decide


def test_hold_keeps_one_btc():
    steps = btc_quote(load_usd())
    r = run_strategy(steps, lambda k, cd, snap: {"action": "hold"})
    assert r["final_btc"] == 1.0
    assert r["score_btc"] == 1.0
    assert r["trades"] == 0
    assert r["drawdown_ppm"] == 0


def test_momentum_baseline_matches_official_grader():
    steps = btc_quote(load_usd())
    r = run_strategy(steps, momentum_baseline())
    curve = r["curve"]
    assert r["trades"] == 440
    assert curve[-1] == 787967223127, curve[-1]
    # score = floor(F * e_w / peak_w); recompute from the curve exactly
    peak = curve[0]
    num, den = 1, 1
    for e in curve:
        if e > peak:
            peak = e
        if e * den < num * peak:
            num, den = e, peak
    assert (curve[-1] * num) // den == 620892344722


def test_score_drawdown_math():
    # curve: 1.0 -> 1.1 (peak) -> 0.99 -> 1.05 final. Worst keep = 0.99/1.1 = 0.9.
    eng = Engine.__new__(Engine)
    eng.curve = [10**12, 11 * 10**11, 99 * 10**10, 105 * 10**10]
    eng.trades = 2
    r = eng.score()
    assert r["final_btc"] == 1.05
    assert r["score_btc"] == 0.945, r
    assert r["drawdown_ppm"] == 100000  # 10%


def test_single_buy_and_hold_hand_computed():
    # Two steps, one asset moves: buy 100% of E=1 BTC at step 0 (fills at step 1's OPEN,
    # which is 1100 pBTC), then the closing sale at the end.
    # spend=1e12, fee 0.3% -> qty = floor(997e9 * 1e12 / 1100) = 906363636363636363636
    # (906,363,636 whole units). Closing sale at latest close 1100:
    # gross = floor(qty*1100/1e12) = 996,999,999,999 (the floor loses 1 pBTC);
    # after fee = 994,008,999,999.
    steps = [
        [{"asset": "ETH", "t": 0, "o": 1000, "h": 1000, "l": 1000, "c": 1000},
         {"asset": "SOL", "t": 0, "o": 1000, "h": 1000, "l": 1000, "c": 1000},
         {"asset": "RAY", "t": 0, "o": 1000, "h": 1000, "l": 1000, "c": 1000}],
        [{"asset": "ETH", "t": 900000, "o": 1100, "h": 1100, "l": 1100, "c": 1100},
         {"asset": "SOL", "t": 900000, "o": 1000, "h": 1000, "l": 1000, "c": 1000},
         {"asset": "RAY", "t": 900000, "o": 1000, "h": 1000, "l": 1000, "c": 1000}],
    ]

    def decide(k, cd, snap):
        if k == 0 and cd["asset"] == "ETH":
            return {"action": "buy", "pct": 100}
        return {"action": "hold"}

    r = run_strategy(steps, decide)
    assert r["trades"] == 1
    assert r["curve"][-1] == 994008999999, r["curve"][-1]
    # equity curve: 1e12, 1e12 (step 0, buy pending), 996999999999 (step 1, filled,
    # marked at close 1100), 994008999999 final. The worst keep is at the final
    # point itself (994008999999/1e12 < 996999999999/1e12), so the score is
    # floor(F^2 / 1e12).
    assert (994008999999 * 994008999999) // 10**12 == 988053892079
    assert r["score_btc"] == 988053892079 / 10**12
