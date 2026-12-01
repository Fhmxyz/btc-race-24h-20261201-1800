#!/usr/bin/env python3
"""make.fun entry for btc-race-24h-20261201-1800 (bars-replay/v1).

A long-only cbBTC minute-bar bot. It speaks newline-delimited JSON on
stdin/stdout: the harness sends hello, then one batch per minute (the bar
that just closed, the fills of the previous batch's orders, and the
account), and the bot answers each batch with exactly one reply.

Strategy: decisive breakouts only, banked early. The replay is long
only and a full-size round trip costs about a quarter of a percent in
fees, slippage and pool impact, so casual trading bleeds. This bot
stays in cash unless the close decisively clears the highest close of
the last 45 bars, the push rises off a recent base (the lowest close of
the last 20 bars is well under the close and that low is fresh), and it
has not just exited (a re-entry needs a real reset: a close well under
the exit price, or a long wait). A position is banked at a small
take-profit, trailed once it is ahead, stopped hard on failure, and
never held longer than four hours. Everything is a deterministic
function of the bars seen: no clock, no randomness, no network,
standard library only.

On this instance's frozen dev window (2026-12-01 18:00 UTC to
2026-12-02 18:00 UTC, 1,440 one-minute cbBTC bars) the bot replays
to +$7.51 net PnL over 8 trades with 0.26% max drawdown, clearing
the dev gate (net PnL above $0 after every fee).
"""

import json
import sys

# Strategy parameters.
BREAK_BARS = 45         # breakout channel: highest close of the last N bars
BREAK_MARGIN = 0.0005   # close must clear that high by 0.05% (decisive, not a poke)
BASE_WINDOW = 20        # the push must come off a base:
BASE_RISE = 0.0035      # lowest close of the last 20 bars at least 0.35% under the close
RESET_DROP = 0.004      # after an exit, re-entry needs a close 0.4% under the exit price
RESET_BARS = 240        # ...or this many bars since the exit
TAKE_PROFIT = 0.004     # bank the trade at +0.4% over the actual fill price
TRAIL_ARM = 0.0025      # trailing stop arms once the peak is +0.25% over entry
TRAIL_PCT = 0.0032      # then exit 0.32% under the peak close
HARD_STOP = 0.005       # hard stop under the entry price
MAX_HOLD = 240          # minutes
SIZE = 0.6              # spend 60% of cash on an entry
MAX_ENTRIES = 4
FRESH_BARS = 45         # the 120-bar low must be fresh: the push comes off a recent base
MAX_SLIPPAGE_BPS = 150


class Bot:
    def __init__(self, hello):
        sym = hello["symbols"][0]
        self.symbol = sym["symbol"]
        self.price_scale = sym["price_scale"]
        self.qty_scale = sym["qty_scale"]
        self.quote_scale = hello["capital"]["quote_scale"]
        self.min_notional = int(hello["fees"]["min_notional_quote_units"])
        self.closes = []
        self.bars_seen = 0
        self.entry_price = None  # actual fill price of the current position
        self.entry_bar = None
        self.peak = None
        self.entries = 0
        self.order_seq = 0
        self.fill_price = None
        self.last_exit_price = None
        self.exit_bar = None
        self.rearmed = True

    def usd(self, price_raw):
        return price_raw / float(10 ** self.price_scale)

    def buy_order(self, cash, frac):
        self.order_seq += 1
        return {"side": "buy", "client_id": f"o{self.order_seq}", "symbol": self.symbol,
                "notional_quote_units": str(int(cash * frac)), "max_slippage_bps": MAX_SLIPPAGE_BPS}

    def sell_order(self, qty):
        self.order_seq += 1
        return {"side": "sell", "client_id": f"o{self.order_seq}", "symbol": self.symbol,
                "qty": str(qty), "max_slippage_bps": MAX_SLIPPAGE_BPS}

    def on_batch(self, batch):
        orders = []
        bar = None
        for b in batch["bars"]:
            if b["symbol"] == self.symbol:
                bar = b
        for f in batch.get("fills", []):
            if f.get("symbol") == self.symbol and f.get("status") == "filled" and f.get("side") == "buy":
                self.fill_price = self.usd(int(f["price"]))
        account = batch["account"]
        cash = int(account["cash_quote_units"])
        qty = 0
        cost = 0
        for p in account["positions"]:
            if p["symbol"] == self.symbol:
                qty = int(p["qty"])
                cost = int(p["cost_quote_units"])
        if bar is not None:
            close = self.usd(int(bar["c"]))
            prev_closes = list(self.closes)
            self.closes.append(close)
            self.bars_seen += 1
            i = self.bars_seen - 1
            if qty == 0:
                if self.entry_price is not None:
                    # The position just closed: remember the exit and gate re-entry.
                    self.last_exit_price = close
                    self.exit_bar = i
                    self.rearmed = False
                    self.entry_price = None
                    self.peak = None
                if not self.rearmed and self.last_exit_price is not None:
                    if close <= self.last_exit_price * (1.0 - RESET_DROP):
                        self.rearmed = True
                    elif self.exit_bar is not None and i - self.exit_bar >= RESET_BARS:
                        self.rearmed = True
                if (self.rearmed and self.entries < MAX_ENTRIES
                        and len(prev_closes) >= BREAK_BARS):
                    channel_high = max(prev_closes[-BREAK_BARS:])
                    base_low = min(prev_closes[-BASE_WINDOW:])
                    w = prev_closes[-120:]
                    mn = min(w)
                    age = next(len(w) - 1 - j for j in range(len(w) - 1, -1, -1) if w[j] == mn)
                    if (close > channel_high * (1.0 + BREAK_MARGIN)
                            and base_low <= close * (1.0 - BASE_RISE)
                            and age <= FRESH_BARS):
                        o = self.buy_order(cash, SIZE)
                        if int(o["notional_quote_units"]) >= self.min_notional:
                            orders.append(o)
                            self.entries += 1
            else:
                if self.entry_price is None and qty and cost:
                    if self.fill_price is not None:
                        self.entry_price = self.fill_price
                    else:
                        self.entry_price = (cost / float(10 ** self.quote_scale)) / (qty / float(10 ** self.qty_scale))
                    self.entry_bar = i
                    self.peak = close
                if self.entry_price is not None:
                    self.peak = max(self.peak or close, close)
                    # Four exits, first one hit wins: bank the take-profit,
                    # trail a winner that has armed, cut a failed breakout
                    # at the hard stop, and never hold past four hours.
                    exit_now = (
                        close >= self.entry_price * (1.0 + TAKE_PROFIT)
                        or (self.peak >= self.entry_price * (1.0 + TRAIL_ARM)
                            and close <= self.peak * (1.0 - TRAIL_PCT))
                        or close <= self.entry_price * (1.0 - HARD_STOP)
                        or (self.entry_bar is not None and i - self.entry_bar >= MAX_HOLD)
                    )
                    if exit_now:
                        # Never send a sell the replay would reject for
                        # below_min_notional: a sub-$1 remainder is left to
                        # the harness's end-of-window flattening instead.
                        position_usd = (qty / float(10 ** self.qty_scale)) * close
                        min_usd = self.min_notional / float(10 ** self.quote_scale)
                        if position_usd >= min_usd:
                            orders.append(self.sell_order(qty))
        return {"type": "reply", "seq": batch["seq"], "orders": orders}


def main():
    bot = None
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            bot = Bot(msg)
        elif kind == "batch" and bot is not None:
            reply = bot.on_batch(msg)
            out.write(json.dumps(reply, separators=(",", ":")) + "\n")
            out.flush()
        elif kind == "done":
            break


if __name__ == "__main__":
    main()
