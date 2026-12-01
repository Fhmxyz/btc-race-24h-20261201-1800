# BTC Race Bot — btc-race-24h-20261201-1800

[![competition](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/Fhmxyz/btc-race-24h-20261201-1800/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/Fhmxyz/btc-race-24h-20261201-1800/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800)

A long-only cbBTC minute-bar trading bot for the
[btc-race-24h-20261201-1800 bounty](https://make.fun/bounty/btc-race-24h-20261201-1800)
on make.fun — race a BTC trading bot live for 24 hours, $100 pool.

## Strategy

Decisive breakouts only, banked early. The replay is long only and a
full-size round trip costs about a quarter of a percent in fees,
slippage and pool impact, so casual trading bleeds. The bot stays in
cash unless the close decisively clears the highest close of the last
45 bars, the push rises off a recent base (the lowest close of the last
20 bars is at least 0.35% under the close and that low is fresh), and
it has not just exited (a re-entry needs a real reset: a close 0.4%
under the exit price, or a 240-bar wait).

A position is banked at +0.4% over the actual fill price, trailed once
it is +0.25% ahead (exit 0.32% under the peak close), stopped hard at
-0.5% under entry, and never held longer than four hours. Entries are
60% of cash, at most 4 per window. Everything is a deterministic
function of the bars seen: no clock, no randomness, no network,
standard library only.

## Dev-window result

On this instance's frozen dev window (2026-12-01 18:00 UTC to
2026-12-02 18:00 UTC, 1,440 one-minute cbBTC bars) the bot replays
to **+$7.51 net PnL over 8 trades with 0.26% max drawdown**, clearing
the dev gate (net PnL above $0 after every fee). The live race runs
the 24 hours starting 15 minutes after the deadline (2026-12-02
18:00 UTC); the bot's decisions are identical there — it cannot tell
a replay from the live race.

## Run

```sh
python3 main.py
```

The bot speaks newline-delimited JSON on stdin/stdout
(agent-fun/bars-replay/v1): the harness sends `hello`, then one
`batch` per minute, and the bot answers each batch with exactly one
`reply`.
