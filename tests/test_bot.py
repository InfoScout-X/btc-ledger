"""Black-box tests for repo/main.py: run it as a subprocess over synthetic line
streams and check the protocol contract and the strategy's behaviour."""
import json
import subprocess
import sys
from pathlib import Path

MAIN = Path(__file__).resolve().parent.parent / "main.py"
STEP_MS = 15 * 60_000


def run_bot(lines):
    """Feed lines (list of str) to main.py, return list of output dicts."""
    inp = "\n".join(lines) + "\n"
    p = subprocess.run([sys.executable, "-P", "-s", str(MAIN)], input=inp,
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, f"exit {p.returncode}: {p.stderr[:500]}"
    assert p.stderr == "", f"stderr not empty: {p.stderr[:500]}"
    out = [json.loads(x) for x in p.stdout.splitlines() if x.strip()]
    assert len(out) == len(lines), f"{len(out)} answers for {len(lines)} lines"
    return out


def candle(asset, step, close, open_=None):
    if open_ is None:
        open_ = close
    return json.dumps({"asset": asset, "t": step * STEP_MS, "open": str(open_),
                       "high": str(max(open_, close)), "low": str(min(open_, close)),
                       "close": str(close), "volume": "0"}, separators=(",", ":"))


def trend_lines(steps, per_step_return_bps, assets=("ETH", "SOL", "RAY"), start=10**9):
    """Each asset's close compounds by per_step_return_bps every step; open = prev close."""
    lines = []
    price = {a: start for a in assets}
    for k in range(steps):
        for a in assets:
            prev = price[a]
            new = prev * (10000 + per_step_return_bps) // 10000
            lines.append(candle(a, k, new, prev))
            price[a] = new
    return lines


def test_one_answer_per_line_and_valid_shape():
    lines = trend_lines(12, 0)
    out = run_bot(lines)
    for d in out:
        assert d["action"] in ("hold", "buy", "sell")
        if d["action"] != "hold":
            assert set(d) == {"action", "pct"}
            assert isinstance(d["pct"], int) and 20 <= d["pct"] <= 100


def test_malformed_lines_are_holds_in_lockstep():
    lines = ["not json", '{"asset": 1}', "", "[]",
             json.dumps({"asset": "ETH", "t": 0, "open": "5", "close": "5"})]
    out = run_bot(lines)
    assert out == [{"action": "hold"}] * 5


def test_deterministic_two_runs_identical():
    lines = trend_lines(60, 30)  # +0.3%/step: strong uptrend, triggers entries/exits
    assert run_bot(lines) == run_bot(lines)


def test_uptrend_buys_then_downtrend_sells():
    up = trend_lines(40, 40)  # +0.4%/step -> 8-candle return ~+3.2% > 1.5%
    # continue the same price path downward: rebuild lines with falling closes
    lines = list(up)
    # last closes per asset: recompute from `up` is fiddly; instead append falling candles
    # starting from the last close of each asset in `up`
    last = {}
    for x in up:
        d = json.loads(x)
        last[d["asset"]] = int(d["close"])
    for k in range(40, 70):
        for a in ("ETH", "SOL", "RAY"):
            prev = last[a]
            new = prev * 9960 // 10000  # -0.4%/step
            lines.append(candle(a, k, new, prev))
            last[a] = new
    out = run_bot(lines)
    buys = [d for d in out if d["action"] == "buy"]
    sells = [d for d in out if d["action"] == "sell"]
    assert buys, "uptrend must produce at least one buy"
    assert sells, "downtrend after holding must produce at least one sell"


def test_flat_market_trades_at_least_once_via_late_fallback():
    # Dead flat for 200 steps, then a gentle +0.1%/step rise: the late fallback
    # (step >= 192, 8-candle return > +0.5%) must buy at least once.
    lines = trend_lines(200, 0)
    last = {a: 10**9 for a in ("ETH", "SOL", "RAY")}
    for k in range(200, 260):
        for a in ("ETH", "SOL", "RAY"):
            prev = last[a]
            new = prev * 10010 // 10000  # +0.1%/step -> 8-candle ~+0.8%
            lines.append(candle(a, k, new, prev))
            last[a] = new
    out = run_bot(lines)
    assert any(d["action"] == "buy" for d in out), "fallback must trade at least once"


def test_never_buys_on_pure_flat():
    # Fully flat input: no signal at all. Bot may still buy via fallback only if a
    # return appears; here there is none, so it must never trade (documents the
    # no-trade edge; the fallback needs a real, if small, up-move).
    lines = trend_lines(288, 0)
    out = run_bot(lines)
    assert all(d["action"] == "hold" for d in out)
