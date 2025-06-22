import logging
import pandas as pd # type: ignore
import numpy as np
import time
from hummingbot.core.event.events import (
    BuyOrderCompletedEvent,
    BuyOrderCreatedEvent,
    MarketOrderFailureEvent,
    OrderCancelledEvent,
    OrderFilledEvent,
    SellOrderCompletedEvent,
    SellOrderCreatedEvent,
)
from hummingbot.strategy.script_strategy_base import Decimal, OrderType, ScriptStrategyBase
from typing import Dict
from hummingbot.core.data_type.common import OrderType, PositionMode

from hummingbot.connector.utils import split_hb_trading_pair
from hummingbot.connector.derivative.position import Position
from hummingbot.connector.derivative_base import DerivativeBase


from hummingbot.core.data_type.order_candidate import OrderCandidate
from hummingbot.core.event.events import OrderFilledEvent, OrderType, TradeType
from hummingbot.core.data_type import common
from hummingbot.core.rate_oracle.rate_oracle import RateOracle
from hummingbot.strategy.script_strategy_base import ScriptStrategyBase

from hummingbot.core.utils.async_utils import safe_ensure_future

from hummingbot.connector.exchange_base import ExchangeBase
from hummingbot.connector.connector_base import ConnectorBase

# 1
from typing import Any, List

# 描述：
# 平衡策略几乎不用配置参数，特别适合震荡及震荡向上的市场。但平衡策略也存在一些缺陷，例如资金利用率不高，市场不活跃时几乎没有收益，市场单边下行时则会不断积累库存。

# 所以这个改进版策略里加入了两个要素：多币种和合约。

# 多币种：
# 优势：可以使收益曲线更加平滑，把鸡蛋放到多个篮子里。
# 劣势：需要关注这些币种的信息，避免出现暴雷事件。
# 合约：
# 优势：增加资金使用率。
# 劣势：高杠杆的情况下有爆仓风险。

# 因为永续合约里很难用保证金余额来计算总资金，所以我们用持有币种的价值来作为平衡资产的依据。

# 策略设计：
# 输入参数：

# trading_pairs ：币种

# target_balue：持有币种价值

# threshold：平衡阈值

# interval：平衡间隔 



class Rebalance_perptual(ScriptStrategyBase):

    connector_name = "binance_perpetual"
    last_ordered_ts = 0.
    #设定变量
    trading_pair = [
        "TON-USDT", "XRP-USDT"
    ]
    rb: Dict = {
        "connector_name": connector_name,
        "trading_pair": trading_pair,
        "is_buy": True,
        "threshold": Decimal("0.01"),
        "targe_value": Decimal("100"),
        "status": ""
    }
    markets = {rb["connector_name"]:trading_pair}
        #: 判断买入间隔
    buy_interval = 60
    price = {}
    activate_order_id = {}
    asset_value = {}

    position_mode: PositionMode = PositionMode.HEDGE
    set_leverage_flag = False

    leverage = 20

    max_leverage = 4
    min_leverage = 2

    #最小下单数量
    min_amount = {
                  "DOGE-USDT": Decimal("12"),
                  "LOOM-USDT": Decimal("10"),
                  "GALA-USDT": Decimal("10") ,
                  "1000PEPE-USDT":Decimal("309"),
                  "MEME-USDT":Decimal("1"),
                  "OP-USDT":Decimal("1.3"),
                  "INJ-USDT":Decimal("0.3"),
                  "ADA-USDT":Decimal("10"),
                  "ORDI-USDT":Decimal("0.1"),
                  "MATIC-USDT":Decimal("10"),
                  "NEAR-USDT":Decimal("1"),
                  "FIL-USDT":Decimal("1"),
                  "SEI-USDT":Decimal("10"),
                  "ICP-USDT":Decimal("0.1"),
                  "WLD-USDT":Decimal("3"),
                  "BSV-USDT":Decimal("0.01"),
                  "BNB-USDT":Decimal("0.01"),
                  "AVAX-USDT":Decimal("1"),
                  "ETH-USDT": Decimal("0.01"),
                  "ALGO-USDT": Decimal("10"),
                  "TIA-USDT": Decimal("1"),
                  "BTC-USDT":Decimal("0.001"),
                  "SOL-USDT": Decimal("1"),
                  "TON-USDT": Decimal("1"),
                  "SUN-USDT": Decimal("130"),
                  "BOND-USDT": Decimal("2.6"),
                  "ALPACA-USDT": Decimal("23"),
                  "REEF-USDT": Decimal("5189"),
                  "RARE-USDT": Decimal("21"),
                  "REZ-USDT": Decimal("97"),
                  "DOGS-USDT": Decimal("3976"),
                  "TRX-USDT": Decimal("32"),
                  "XRP-USDT": Decimal("9.4"),
                  "ADA-USDT": Decimal("15"),
                  "UNI-USDT": Decimal("1"),
                  "PNUT-USDT": Decimal("4"),
                  "SUI-USDT": Decimal("1.4"),
    }
   

    @property
    def connector(self) -> ExchangeBase:
        return self.connectors[self.connector_name]

    def __init__(self, connectors: Dict[str, ConnectorBase]):
        # Is necessary to start the Candles Feed.
        super().__init__(connectors)
        self.check_and_set_leverage()

    def check_and_set_leverage(self):
        if not self.set_leverage_flag:
            perp_connector = self.connector
            perp_connector.set_position_mode(PositionMode.HEDGE)
            for trading_pair in self.trading_pair:
                perp_connector.set_leverage(
                    trading_pair=trading_pair, leverage=self.leverage
                )
            self.logger().info(
                f"Setting leverage to {self.leverage}x for {perp_connector} on {self.trading_pair}"
            )
            self.set_leverage_flag = True

    def on_tick(self):
        # Check if it is time to buy
        # 检查是否到了买入时间，

        if self.last_ordered_ts < (self.current_timestamp - self.buy_interval):

            if self.rb.get("status") == "":
                self.init_rebalance()
            elif self.rb["status"] == "ACTIVATE":
                print("进入循环")
                # if self.activate_order_id > 0:
                #     self.cancel("kucoin_paper_trade", "BTC-USDT" ,self.activate_order_id)
                try:
                    self.cancel_all_order()
                    time.sleep(1)
                    self.get_balance()
                    time.sleep(1)
                    self.create_order()
                except Exception as e:
                    self.logger().error(f"Error in on_tick: {str(e)}")


            self.last_ordered_ts = self.current_timestamp


    #取消所有订单
    def cancel_all_order(self):
         for exchange in self.connectors.values():
             safe_ensure_future(exchange.cancel_all(timeout_seconds=6))

    #初始化
    def init_rebalance(self):
        #rb = self.rb.copy()
        print("开始初始化")
        self.rb["status"] = "ACTIVATE"

        self.market = self.rb["connector_name"]



    #获取当前持仓状况
    def get_balance(self):
        print("获取订单量")
        balance = self.get_balance_df()
        self.balance = Decimal(float(balance.loc[balance['Asset'] == "USDT", 'Total Balance']))
        df1 = self.connectors[self.rb["connector_name"]].account_positions
        totol_unrealized_pnl = 0
        totol_asset_value = 0
        for tp in self.trading_pair:
            position_pair = tp + "LONG"
            unrealized_pnl = 0
            if position_pair in df1 :
                amount = Decimal(df1[position_pair].amount)
                unrealized_pnl = Decimal(df1[position_pair].unrealized_pnl)
            else:
                amount = 0
            price = Decimal(self.connectors[self.rb["connector_name"]].get_mid_price(tp))
            self.price[tp] = price
            self.asset_value[tp] = amount * price
            total_asset_value = self.asset_value[tp]
            totol_unrealized_pnl = unrealized_pnl + totol_unrealized_pnl



    def create_order(self):
        rb = self.rb.copy()
        for tp in self.asset_value:
            # print(tp)
            # print(self.connectors[self.rb["connector_name"]].get_order_size_quantum(tp, None))
            if self.asset_value[tp] >= rb["targe_value"]* (1 + rb["threshold"]):
                self.sell(self.rb["connector_name"], tp, max(Decimal(rb["targe_value"] * rb["threshold"])/self.price[tp],self.min_amount[tp]), OrderType.LIMIT_MAKER, self.price[tp] * Decimal("1.001"),common.PositionAction.CLOSE)
            elif self.asset_value[tp] < rb["targe_value"]* (1 - rb["threshold"]):
                self.buy(self.rb["connector_name"], tp, max(Decimal(rb["targe_value"] * rb["threshold"])/self.price[tp],self.min_amount[tp]), OrderType.LIMIT_MAKER, self.price[tp] * Decimal("0.999"),common.PositionAction.OPEN)
            else:
                self.sell(self.rb["connector_name"], tp, max(Decimal(rb["targe_value"] * rb["threshold"]) / self.price[tp],self.min_amount[tp]),OrderType.LIMIT_MAKER, self.price[tp] * Decimal("1.005"), common.PositionAction.CLOSE)
                self.buy(self.rb["connector_name"], tp, max(Decimal(rb["targe_value"] * rb["threshold"]) / self.price[tp],self.min_amount[tp]),OrderType.LIMIT_MAKER, self.price[tp] * Decimal("0.995"), common.PositionAction.OPEN)




    # 格式化状态输出
    def format_status(self) -> str:
        """
        Returns status of the current strategy on user balances and current active orders. This function is called
        when status command is issued. Override this function to create custom status display output.
        """
        if not self.ready_to_trade:
            return "Market connectors are not ready."
        lines = []
        try:
            warning_lines = []
            warning_lines.extend(self.network_warning(self.get_market_trading_pair_tuples()))
            positions_df = self.get_positions_df()
            lines.extend(["", "  Positions:"] + ["    " + line for line in positions_df.to_string(index=False).split("\n")])
            orders_df = self.active_orders_df()
            lines.extend(["", "  Active Orders:"] + ["    " + line for line in orders_df.to_string(index=False).split("\n")])
            warning_lines.extend(self.balance_warning(self.get_market_trading_pair_tuples()))
        except ValueError:
            lines.extend(["", "  No active maker orders."])

        if len(warning_lines) > 0:
            lines.extend(["", "*** WARNINGS ***"] + warning_lines)
        return "\n".join(lines)

    # 获取持仓数据框
    def get_positions_df(self) -> pd.DataFrame:
        """
        Returns a data frame for all asset balances for displaying purpose.
        """
        columns: List[str] = ["Exchange", "Trading Pair", "Amount", "Entry Price" , "Unrealized pnl", "Percentage"]
        data: List[Any] = []
        dc_position = self.connectors[self.connector_name].account_positions
        for trading_pair in dc_position:
            # if "SHORT" in trading_pair:
            #     tp = trading_pair.replace("SHORT","")
                # if tp in self.trading_pair:
            amount = Decimal(dc_position[trading_pair].amount)
            entry_price = Decimal(dc_position[trading_pair].entry_price)
            unrealized_pnl = Decimal(dc_position[trading_pair].unrealized_pnl)
            percentage = round(unrealized_pnl/(abs(amount)*entry_price),4)
            tp = trading_pair.replace("LONG","")
            tp = tp.replace("SHORT","")
            data.append([self.connector_name,
                                trading_pair,
                                amount,
                                entry_price,
                                unrealized_pnl,percentage])
    

        df = pd.DataFrame(data=data, columns=columns)
        df.sort_values(by=["Exchange", "Trading Pair"], inplace=True)
        return df