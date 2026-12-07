# BTC Ledger bot: patient momentum (make.fun, btc-ledger/v1).
#
# The whole idea in one sentence: wait for a real move, size it once, and
# dump the entire book the moment the equity curve says we were wrong.
#
# What the bot does, per asset (ETH, SOL, RAY, all quoted in BTC):
#   * It remembers the last nine closes. The signal is the eight-candle
#     return R8 = close / close-eight-candles-ago - 1, about two hours of
#     15-minute candles. A move has to be big and slow to count.
#   * R8 above +1.5% while flat and free: buy 40% of everything the bot is
#     worth. If 40% is more BTC than is actually uncommitted, buy 20%
#     instead; if even that does not fit, do nothing.
#   * R8 below -1.5% while holding: sell the whole position.
#   * The bot replays the exchange's own arithmetic on its own books --
#     balance, quantities, fills, the 0.3% fee -- so it always knows its
#     exact equity and its running peak. If equity drops under 98% of the
#     peak it sells 100% of every position it holds, and the asset it sold
#     is then off limits until its R8 stops being positive, so one bad
#     afternoon cannot make the bot buy-sell-buy-sell itself to death.
#   * Insurance for a dead market: from step 192 onward, if the bot has
#     never bought anything and some asset is up more than +0.5% over eight
#     candles, buy 20% of it. An entry with zero filled trades ranks below
#     every entry that traded at all, so this one small trade buys prize
#     eligibility for roughly a single round-trip fee on 20%.
#
# Every comparison that touches money is exact integer cross-multiplication;
# floats never appear. No randomness, no clock, no network, stdlib only.
#
# Why these numbers: replayed on the kit practice window (2026-12-01 to
# 2026-12-04, 288 steps) with an exact integer port of the harness, and
# stress-checked on each half of the window, on the log-mirrored
# (down-trending) window and on a flat sideways window. The kit grader
# confirms the practice numbers: score 1.0326 BTC, final 1.0519 BTC, worst
# drawdown 1.83%, 10 trades, 0 rejected. The house momentum baseline (buy
# 20% on any up candle, sell all on any down candle) scores 0.6209 on the
# same window with 440 trades -- the fee and the whipsaw eat it. The full
# table is in STRATEGY.md.
#
# Wire protocol (agent-fun/btc-ledger/v1): one JSON object per line in,
# exactly one decision per line out, nothing else on either stream, read
# until EOF, then exit.
#   In:  {"asset":"ETH","t":<close ms>,"open":"...","high":"...","low":"...","close":"...","volume":"0"}
#   Out: {"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}, N whole, 20..100.
# An order placed on a line fills at the open of that asset's next candle, so
# the bot settles a pending order when the asset's next line arrives exactly
# one step (15 minutes) later; a line arriving later means the order never
# filled (no candle at the next step) and nothing changed.
#
# The grader runs `python3 -P -s /bot/main.py` with this directory at /bot.

import json
import sys

# --- Exchange constants (from RULES; do not tune) ---------------------------
STEP_MS = 15 * 60_000          # one candle
PBTC_PER_BTC = 10 ** 12        # the ledger counts pico-BTC
QTY_PER_UNIT = 10 ** 12        # one whole coin = 10^12 quantity units
START_PBTC = PBTC_PER_BTC      # the book starts with exactly 1 BTC
FEE_KEEP_NUM = 9970            # 0.3% fee: a fill keeps 9970 of every 10000
FEE_KEEP_DEN = 10000

# --- Strategy constants (tuned on the practice window; see STRATEGY.md) -----
ASSETS = ("ETH", "SOL", "RAY")
WINDOW = 8                     # R8 looks back 8 candles (2 hours)
ENTRY_BPS = 150                # enter above +1.5% over the window
EXIT_BPS = 150                 # exit below -1.5% over the window
FALLBACK_BPS = 50              # late fallback needs only +0.5%
FALLBACK_STEP = 192            # fallback only in the last third of the window
FULL_BUY_PCT = 40              # normal entry size, % of total holdings
REDUCED_BUY_PCT = 20           # smaller size when the full one does not fit
STOP_KEEP_PCT = 98             # equity stop: sell all under 98% of the peak

HOLD = {"action": "hold"}


def net_after_fee(amount):
    """What survives the 0.3% fee on a gross amount of pBTC."""
    return (amount * FEE_KEEP_NUM) // FEE_KEEP_DEN


def position_value(qty, price):
    """pBTC value of `qty` quantity units marked at `price` pBTC per unit."""
    return (qty * price) // QTY_PER_UNIT


class Order:
    """A decision waiting for its fill at the next candle's open.

    kind is "buy" (amount = pBTC to spend) or "sell" (amount = quantity
    units to sell); placed_t is the close time of the candle it was
    decided on.
    """

    __slots__ = ("kind", "amount", "placed_t")

    def __init__(self, kind, amount, placed_t):
        self.kind = kind
        self.amount = amount
        self.placed_t = placed_t


class AssetBook:
    """Everything the bot remembers about one asset."""

    __slots__ = ("closes", "qty", "order", "cooling", "steps")

    def __init__(self):
        self.closes = []       # closes, oldest first, at most WINDOW + 1
        self.qty = 0           # quantity units held (10^-12 of a coin)
        self.order = None      # an Order, or None
        self.cooling = False   # set by the equity stop; cleared when R8 <= 0
        self.steps = 0         # lines seen for this asset (= step index)

    def record_close(self, close):
        self.closes.append(close)
        if len(self.closes) > WINDOW + 1:
            self.closes.pop(0)
        self.steps += 1

    def holding(self):
        return self.qty > 0

    def move8(self):
        """Eight-candle return as (numerator, denominator), or None if the
        history is still too short to span the window."""
        if len(self.closes) <= WINDOW:
            return None
        old = self.closes[-WINDOW - 1]
        return (self.closes[-1] - old, old)


def parse_candle(line):
    """Pull (asset, t, open, close) out of one input line, or None if the
    line is not a well-formed candle for an asset we trade. A bad line is
    never fatal: the caller answers it with a hold."""
    try:
        candle = json.loads(line)
    except (ValueError, RecursionError):
        return None
    if not isinstance(candle, dict):
        return None
    asset = candle.get("asset")
    t = candle.get("t")
    open_s = candle.get("open")
    close_s = candle.get("close")
    if asset not in ASSETS or type(t) is not int:
        return None
    for s in (open_s, close_s):
        if not (isinstance(s, str) and s.isascii() and s.isdigit()
                and len(s) <= 20):
            return None
    return asset, t, int(open_s), int(close_s)


class Ledger:
    """The whole book: cash, one AssetBook per asset, latest marks, peak.

    The Ledger shadows the exchange exactly -- same integer arithmetic, same
    fee, same fill prices -- so `net_worth` and `peak` are the true equity
    and true running peak at every line, not estimates.
    """

    def __init__(self):
        self.books = {a: AssetBook() for a in ASSETS}
        self.cash = START_PBTC
        self.marks = {}        # asset -> latest close (pBTC per unit)
        self.peak = START_PBTC
        self.ever_bought = False

    # -- bookkeeping ------------------------------------------------------

    def net_worth(self):
        total = self.cash
        for asset in ASSETS:
            qty = self.books[asset].qty
            if qty > 0:
                total += position_value(qty, self.marks[asset])
        return total

    def uncommitted_cash(self):
        """Cash minus the spend of buys still waiting to fill."""
        free = self.cash
        for asset in ASSETS:
            order = self.books[asset].order
            if order is not None and order.kind == "buy":
                free -= order.amount
        return free

    def settle_order(self, asset, t, open_price):
        """Fill the asset's pending order if this line is its very next
        step; otherwise the order was rejected and simply evaporates."""
        book = self.books[asset]
        order = book.order
        if order is None:
            return
        book.order = None
        if t != order.placed_t + STEP_MS:
            return  # no candle at the next step: nothing changed
        if order.kind == "buy":
            qty = (net_after_fee(order.amount) * QTY_PER_UNIT) // open_price
            if qty == 0:
                return  # fill rejected: zero quantity, keeps its BTC
            self.cash -= order.amount
            book.qty += qty
        else:
            self.cash += net_after_fee(position_value(order.amount, open_price))
            book.qty -= order.amount

    # -- orders -----------------------------------------------------------

    def place_buy(self, asset, t, pct):
        """Buy pct% of total holdings if it fits the uncommitted cash.
        A full-size buy that does not fit falls back to 20%; anything else
        that does not fit is a hold. Returns the decision, or None."""
        worth = self.net_worth()
        spend = (worth * pct) // 100
        if spend > self.uncommitted_cash():
            if pct != FULL_BUY_PCT:
                return None
            pct = REDUCED_BUY_PCT
            spend = (worth * pct) // 100
            if spend > self.uncommitted_cash():
                return None
        if spend <= 0:
            return None
        self.books[asset].order = Order("buy", spend, t)
        self.ever_bought = True
        return {"action": "buy", "pct": pct}

    def place_sell_all(self, asset, t):
        self.books[asset].order = Order("sell", self.books[asset].qty, t)
        return {"action": "sell", "pct": 100}

    # -- decisions --------------------------------------------------------

    def equity_stop(self, asset, t, worth):
        """Under 98% of the peak: liquidate this asset and cool it down.
        Returns the sell decision, or None when the stop does not fire."""
        book = self.books[asset]
        if not book.holding() or book.order is not None:
            return None
        if worth * 100 >= self.peak * STOP_KEEP_PCT:
            return None
        book.cooling = True
        return self.place_sell_all(asset, t)

    def momentum_exit(self, asset, t, move):
        """R8 below -1.5% while holding: sell everything. Returns the
        decision, or None."""
        book = self.books[asset]
        num, den = move
        if not (num * FEE_KEEP_DEN < -den * EXIT_BPS):
            return None
        if not book.holding() or book.order is not None:
            return None
        return self.place_sell_all(asset, t)

    def momentum_entry(self, asset, t, move):
        """R8 above +1.5% while flat, free and not cooling: buy 40% (or
        20% if that is all that fits). Returns the decision, or None."""
        book = self.books[asset]
        num, den = move
        if not (num * FEE_KEEP_DEN > den * ENTRY_BPS):
            return None
        if book.holding() or book.order is not None or book.cooling:
            return None
        return self.place_buy(asset, t, FULL_BUY_PCT)

    def late_fallback(self, asset, t, move):
        """Never traded, last third of the window, a small real up-move:
        buy 20% so the entry is not left with zero filled trades. Returns
        the decision, or None."""
        book = self.books[asset]
        num, den = move
        if self.ever_bought or book.steps - 1 < FALLBACK_STEP:
            return None
        if book.holding() or book.order is not None:
            return None
        if not (num * FEE_KEEP_DEN > den * FALLBACK_BPS):
            return None
        return self.place_buy(asset, t, REDUCED_BUY_PCT)

    def decide(self, line):
        parsed = parse_candle(line)
        if parsed is None:
            return HOLD
        asset, t, open_price, close = parsed
        book = self.books[asset]

        self.settle_order(asset, t, open_price)
        self.marks[asset] = close
        book.record_close(close)

        # Equity and peak first: every rule below reads them.
        worth = self.net_worth()
        if worth > self.peak:
            self.peak = worth

        stopped = self.equity_stop(asset, t, worth)
        if stopped is not None:
            return stopped

        move = book.move8()
        if move is None:
            return HOLD
        num, _den = move
        # A cooled-down asset is tradable again once its move is no longer up.
        if book.cooling and num <= 0:
            book.cooling = False

        for rule in (self.momentum_exit, self.momentum_entry,
                     self.late_fallback):
            decision = rule(asset, t, move)
            if decision is not None:
                return decision
        return HOLD


def serve():
    """Answer every line on stdin with one decision line on stdout, flushed
    at once, until end of input."""
    ledger = Ledger()
    source = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = source.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(ledger.decide(line), separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    serve()
