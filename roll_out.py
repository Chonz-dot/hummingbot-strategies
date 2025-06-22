from hummingbot.strategy.script_strategy_base import Decimal, OrderType, ScriptStrategyBase
from typing import Dict
from hummingbot.core.event.events import OrderFilledEvent, OrderType, TradeType
from hummingbot.core.data_type import common
from hummingbot.strategy.script_strategy_base import ScriptStrategyBase
from hummingbot.core.utils.async_utils import safe_ensure_future

# 策略设计
# 用户需要哪些变量来运行脚本：

# 交易所
# 交易对
# 开仓方向
# 杠杆倍数
# 止盈比例

# #流程图：

# 一些言论及心得：

# 滚仓策略可以全手动或半自动交易，很难做到全自动量化交易
# 滚仓策略一种胜率极低赔率极高的策略
# 滚仓策略犹如买彩票，一直小亏，追求一波大胜
# 如果你对行情预测足够准确，回调比例判断得足够精准，那么滚仓策略可能是利润最大化的策略，没有之一

# 我们可以有一个这种类型的策略防身，等待下一个黑天鹅事件 


class RollOut(ScriptStrategyBase):

    config: Dict = {
        "connector_name": "gate_io_perpetual",
        "trading_pair": {"BCH-USDT"},
        "threshold": Decimal("0.01"),
        "targe_value": Decimal("500"),
        "buy_interval": 60

    }
    last_ordered_ts = 0.
    markets = {config["connector_name"]: config["trading_pair"]}
    trading_pair = ["BCH-USDT"]
    price = {}
    asset_value = {}
    status = ""
    targe_value = 0
    balance = 0
    lever = 10
    init_balance = 1
    stop_loss = 5

    side = "Long"

    take_profit_multiple = 10

    def on_tick(self):
        # 检查是否到了买入时间，
        if self.last_ordered_ts < (self.current_timestamp - self.config["buy_interval"]):
            if self.status == "":
                self.init_rebalance()
            elif self.status == "ACTIVATE":
                self.cancel_all_order()
                self.get_balance()
                self.create_order()
            elif self.status == "FINISHED":
                pass
            self.last_ordered_ts = self.current_timestamp

    #初始化
    def init_rebalance(self):
        self.status = "ACTIVATE"
        balance = self.get_balance_df()
        #获取初始资金
        self.init_balance = Decimal(float(balance.loc[balance['Asset'] == "USDT", 'Total Balance']))

    #取消所有订单
    def cancel_all_order(self):
         for exchange in self.connectors.values():
             safe_ensure_future(exchange.cancel_all(timeout_seconds=6))

    #获取当前持仓状况
    def get_balance(self):
        positions = self.connectors[self.config["connector_name"]].account_positions
        balance = self.get_balance_df()
        self.balance = Decimal(float(balance.loc[balance['Asset'] == "USDT", 'Total Balance']))
        for tp in self.trading_pair:
            if tp in positions :
                amount = Decimal(positions[tp].amount)
                unrealized_pnl = Decimal(positions[tp].unrealized_pnl)
            else:
                amount = 0
            price = Decimal(self.connectors[self.config["connector_name"]].get_mid_price(tp))
            self.price[tp] = price
            self.asset_value[tp] = amount * price
            new_target_value = (self.balance + unrealized_pnl) * self.lever
            if self.targe_value < new_target_value:
                self.targe_value = new_target_value

            #止盈
            if self.asset_value[tp] > self.init_balance * self.take_profit:
                self.targe_value = 0



    #下订单
    def create_order(self):
        for tp in self.asset_value:
            price  = Decimal(self.connectors[self.config["connector_name"]].get_price(tp, False))
            if self.asset_value[tp] <= self.targe_value*0.9:
                amount = (self.targe_value - self.asset_value[tp])/price
                self.buy(self.config["connector_name"], tp, amount, OrderType.LIMIT_MAKER, price, common.PositionAction.OPEN)

            elif self.targe_value == 0:
                self.sell(self.config["connector_name"], tp, amount, OrderType.MARKET, price, common.PositionAction.CLOSE)
                self.status = "FINISHED"