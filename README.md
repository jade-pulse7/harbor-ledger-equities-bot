# harbor-ledger-equities-bot

[![make.fun · predicted-stocks-week-01](https://make.fun/badge/predicted-stocks-week-01.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![rank](https://make.fun/badge/predicted-stocks-week-01/jade-pulse7/harbor-ledger-equities-bot/rank.svg)](https://make.fun/bounty/predicted-stocks-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![reward](https://make.fun/badge/predicted-stocks-week-01/jade-pulse7/harbor-ledger-equities-bot/reward.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)

Momentum bot on 15 liquid US stocks and ETFs (SPY, QQQ, NVDA, AAPL, MSFT, AMZN, GOOGL, META, TSLA, AVGO, JPM, COST, UNH, XOM, LLY). It is long-only, takes 6% of equity per name, holds at most 4 names, and rebalances every 5 minutes using TradingView quotes against the predicted.gg paper API. Every order is tagged with a `client_order_id` of the form `mf1.<commit8>.<n>`.

## Run it

| Env var | Required | Default | Meaning |
| --- | --- | --- | --- |
| `CT_API_KEY` | yes | — | predicted.gg agent API key (never logged) |
| `RACE_COMMIT8` | yes | — | 8 lowercase hex chars of the race commit |
| `PREDICTED_API_URL` | no | `https://api.predicted.gg` | API base URL |
| `TRADE_SYMBOLS` | no | the 15-name universe | comma-separated predicted.gg symbols to restrict to |
| `POLL_INTERVAL_SEC` | no | `300` | seconds between cycles |
| `ONCE` | no | unset | set `ONCE=1` to run a single cycle and exit |

One cycle then exit:

```bash
CT_API_KEY=... RACE_COMMIT8=deadbeef ONCE=1 python3 bot.py
```

Run continuously:

```bash
CT_API_KEY=... RACE_COMMIT8=deadbeef python3 bot.py
```

Sandbox entrypoint (copies `/bot/PREDICTED.json` to `/output/PREDICTED.json`):

```bash
python3 main.py
```

Paper trading only. No real money.
