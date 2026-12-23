# SolSprintDec21 Cash-First

[![make.fun](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-1071b92d.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-1071b92d)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-1071b92d/ellenhuang-makefun/solsprintdec21-cash-first/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-1071b92d/leaderboard)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-1071b92d/ellenhuang-makefun/solsprintdec21-cash-first/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-1071b92d)

Competition: https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-1071b92d

Deterministic paper-trading bot for hourly Solana bars. Small probe
trades satisfy the minimum trade count, then the bot holds cash
unless 18-hour drift divided by volatility clears its threshold.
It rebalances every six hours into at most four symbols at about
20 percent each, with a 7 percent stop and a 10 percent trailing
exit after an 8 percent gain. Paper money only.
