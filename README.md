# hummingbot-strategies

Classic crypto trading strategies implemented as [Hummingbot](https://hummingbot.org/) scripts, each with design notes in Chinese at the top of the file. Written while learning Hummingbot's scripting framework. **Educational only: not backtested, not maintained, and not investment advice.**

---

## 这是什么

用 Hummingbot 脚本实现的一组经典加密策略，外加一个独立的选币脚本。每个文件开头都有一段中文设计笔记，写了策略目标、假设、参数和流程。先读笔记，比直接读代码更快理解策略思路。

这些脚本是学习 Hummingbot 时写的，没有做过系统回测，也不再维护。Hummingbot 的 API 后来有过变化，部分脚本可能要调整后才能在新版本上运行。

## 策略列表

| 文件 | 类型 | 说明 |
|---|---|---|
| `arbitrage_scout.py` | 监控 | 扫描两个交易所的全部交易对，价差超过阈值时推送提醒；不下单 |
| `funds_rate_arb.py` | 套利 | 现货与永续合约之间的资金费率套利 |
| `mm.py` | 选币（独立脚本） | 用 eff60、trc50 两个指标从币安合约里筛选适合做市的品种；不依赖 Hummingbot |
| `imbalance.py` | 做市 | 按一定深度的成交量计算调整后的中间价，围绕它挂单 |
| `pmm_mining.py` | 做市 | 流动性挖矿用的纯做市：价格上下限、成交后延迟补单、按盘口档位定价和定量、亏损止损开关 |
| `my_as_spot_v1.py` | 做市 | Avellaneda-Stoikov 现货做市：按库存风险和成交强度动态调整报价 |
| `bot_battle_1.py` | 做市（合约） | 永续合约做市，带 RSI / NATR 过滤和止盈 |
| `bot_battle_2.py` | 网格（合约） | 永续合约多空双向分批加仓、分批止盈 |
| `leeks_reaper.py` | 高频 | "韭菜收割机"策略的 Hummingbot 移植：盯盘口和成交量的短时爆发 |
| `martingale.py` | 马丁格尔 | 开仓后上下挂止盈单和补仓单，亏到止损金额就平仓，开始下一轮 |
| `moving_average.py` | 趋势 | 快、中、慢三条均线判断趋势方向 |
| `rebalance_perpetual.py` | 再平衡 | 多币种、合约版的平衡策略，按持仓价值再平衡 |
| `roll_out.py` | 滚仓 | 盈利加仓的滚仓策略；胜率低、赔率高，笔记里写了适用场景 |
| `controllers/generic/liquidations_sniper.py` | 接针（V2 Controller） | 监控币安爆仓清算，累计金额超过阈值时开仓接针，用 DCA 分批建仓 |

马丁格尔、滚仓和高杠杆合约策略风险很高，放在这里只是为了理解策略结构。

## 使用

1. 安装 Hummingbot，参考[官方文档](https://hummingbot.org/installation/)。
2. 把脚本复制到 Hummingbot 的 `scripts/` 目录。
3. 先改文件里的交易所、交易对和金额参数。很多脚本默认使用 `*_paper_trade`（模拟盘）连接器，建议先在模拟盘上跑。
4. 在 Hummingbot 中执行 `start --script <文件名>.py`。

`liquidations_sniper.py` 是 V2 Controller，要放进 `controllers/generic/`，再通过 Hummingbot 的 controller 加载脚本和配置文件运行。`mm.py` 是独立的 Python 脚本，直接用 `python mm.py` 运行。

## 致谢

- 部分策略思路和设计笔记改编自社区公开文章，原出处未能一一核实。如果你是原作者，欢迎提 Issue，我会补上署名。
- `leeks_reaper.py` 移植自 [richox/okcoin-leeks-reaper](https://github.com/richox/okcoin-leeks-reaper)。
- 部分代码参考了 Hummingbot 官方示例脚本和策略（Apache-2.0）。
