import logging
from decimal import Decimal
from typing import Dict

import numpy as np
from pydantic import Field
from scipy.optimize import curve_fit

from hummingbot.client.config.config_data_types import BaseClientModel, ClientFieldData
from hummingbot.connector.connector_base import ConnectorBase
from hummingbot.connector.exchange_py_base import ExchangePyBase
from hummingbot.core.data_type.common import OrderType, PriceType, TradeType
from hummingbot.core.data_type.order_book import OrderBook
from hummingbot.core.data_type.order_book_query_result import OrderBookQueryResult
from hummingbot.core.data_type.order_candidate import OrderCandidate
from hummingbot.core.event.events import OrderFilledEvent
from hummingbot.strategy.__utils__.trailing_indicators.instant_volatility import InstantVolatilityIndicator
from hummingbot.strategy.order_book_asset_price_delegate import OrderBookAssetPriceDelegate
from hummingbot.strategy.script_strategy_base import ScriptStrategyBase

# 策略的目的是什么？
# Avellaneda-Stoikov做市策略的主要目的是通过在限价订单簿中提供流动性来实现市场制造。具体而言，该策略旨在最大化交易者的预期收益，同时控制库存风险。通过调整买卖订单的报价，策略能够在市场波动中捕捉利润，并确保在交易结束时尽量减少持仓风险。
# 假设

# 有哪些假设可以证明该策略的逻辑是合理的?
# 市场效率假设：市场价格反映所有可用信息，因此交易者不能长期获得超额收益。
# 库存风险厌恶：交易者对持有资产的风险有一定的厌恶程度，表现为通过参数（gamma风险因子）来控制其库存风险。
# 流动性与波动性关系：订单簿的流动性和资产价格的波动性是动态变化的，策略能够实时调整以应对这些变化。
# 时间框架灵活性：该策略可以在无限时间框架内运行，适应加密货币市场的特点，而不仅限于传统证券市场的固定交易时间。
# 描述

# 策略具体做什么？实现哪些功能
# 策略具体实现了以下功能：
# 动态定价：根据当前市场中间价、库存水平和目标配置，实时计算买卖订单的最佳报价（通过保留价格和最优价差）。
# 流动性估计：自动计算订单簿流动性参数，通过即时波动性和交易强度指标来评估市场状况。
# 库存管理：根据用户设定的目标库存比例，动态调整买卖订单的位置，以减少持仓风险。


class NewTradingIntensityIndicator:
    def __init__(
        self, logger, exchange: ExchangePyBase, trading_pair: str, sampling_length: int = 100, debug: bool = False
    ):
        self.logger = logger
        self.debug = debug
        self.exchange = exchange
        self.trading_pair = trading_pair
        self.sampling_length = sampling_length + 1
        self._alpha = Decimal("0")
        self._kappa = Decimal("0")
        self._prices = []
        self._volumes = []
        self._price_levels = []

    @property
    def order_book(self) -> OrderBook:
        return self.exchange.get_order_book(self.trading_pair)

    @property
    def alpha_and_kappa(self):
        self.calculate_alpha_kappa()
        return self._alpha, self._kappa

    def update_price(self, price):
        self._prices.append(price)
        if len(self._prices) > self.sampling_length:
            # fmt: off
            self._prices = self._prices[-self.sampling_length:]
            # fmt: on

    def update_volume(self, volume):
        self._volumes.append(volume)
        if len(self._volumes) > self.sampling_length:
            # fmt: off
            self._volumes = self._volumes[-self.sampling_length:]
            # fmt: on

    def update_price_levels(self, price):
        mid_price = self.exchange.get_price_by_type(self.trading_pair, PriceType.MidPrice)
        self._price_levels.append(price - mid_price)
        if len(self._price_levels) > self.sampling_length:
            # fmt: off
            self._price_levels = self._price_levels[-self.sampling_length:]
            # fmt: on

    def is_ready(self):
        if len(self._price_levels) >= self.sampling_length:
            return True
        else:
            return False

    def update(self):
        latest_price = self.exchange.get_price_by_type(self.trading_pair, PriceType.LastTrade)
        if len(self._prices) > 0:
            last_price = self._prices[-1]
            is_buy = latest_price > last_price
            res: OrderBookQueryResult = self.order_book.get_volume_for_price(is_buy, float(latest_price))
            res_volume = res.result_volume
        else:
            res_volume = 0

        self.update_price(latest_price)
        self.update_volume(res_volume)
        self.update_price_levels(latest_price)

    def calculate_alpha_kappa(self):
        # 拟合指数衰减函数 λ(p) = α * exp(-κ * p)
        if len(self._price_levels) >= 2:

            def exp_func(x, a, b):
                return a * np.exp(-b * x)

            combined = list(zip(self._price_levels, self._volumes))
            sorted_combined = sorted(combined, key=lambda x: x[0], reverse=True)
            sorted_price_levels, sorted_volumes = zip(*sorted_combined)

            price_level_list = np.array(list(sorted_price_levels), dtype=np.float64)
            volume_list = np.array(list(sorted_volumes), dtype=np.float64)

            if self.debug:
                self.logger.info(f"{price_level_list.tolist() = }")
                self.logger.info(f"{volume_list.tolist() = }")

            try:
                popt, _ = curve_fit(
                    exp_func,
                    price_level_list,
                    volume_list,
                    p0=(self._alpha, self._kappa),
                    method="dogbox",
                    bounds=([0, 0], [np.inf, np.inf]),
                )
                self._alpha = Decimal(str(popt[0]))
                self._kappa = Decimal(str(popt[1]))
                if self.debug:
                    self.logger.info(f"alpha: {self._alpha}, kappa: {self._kappa}")
            except RuntimeError:
                self.logger.warning("fitting Kappa failed, reset to 0")
                # 拟合失败，重置参数
                self._alpha = Decimal("0")
                self._kappa = Decimal("0")
        else:
            self._alpha = Decimal("0")
            self._kappa = Decimal("0")


class AvellanedaMarketMakingSpotConfig(BaseClientModel):
    exchange: str = Field("bybit", client_data=ClientFieldData(prompt=lambda x: "交易所名称"))
    trading_pair: str = Field("ETH-USDT", client_data=ClientFieldData(prompt=lambda x: "交易对"))
    order_amount: Decimal = Field(0.05, client_data=ClientFieldData(prompt=lambda x: "订单数量"))
    order_refresh_time: int = Field(60, client_data=ClientFieldData(prompt=lambda x: "订单刷新时间(秒)"))
    min_spread: Decimal = Field(0, client_data=ClientFieldData(prompt=lambda x: "最小价差"))
    risk_factor: Decimal = Field(1, client_data=ClientFieldData(prompt=lambda x: "风险因子(γ)"))
    inventory_target_base_pct: Decimal = Field(50, client_data=ClientFieldData(prompt=lambda x: "目标库存百分比"))
    eta: Decimal = Field(1, ge=0, le=1, client_data=ClientFieldData(prompt=lambda x: "订单尺寸调整系数"))
    volatility_buffer_size: int = Field(
        100, ge=1, le=10000, client_data=ClientFieldData(prompt=lambda x: "波动率缓冲区大小")
    )
    trading_intensity_buffer_size: int = Field(
        100, ge=1, le=10000, client_data=ClientFieldData(prompt=lambda x: "交易强度缓冲区大小")
    )


class AvellanedaMarketMakingSpot(ScriptStrategyBase):
    """
    尝试在原来Avellaneda-Stoikov现货做市策略的基础上进行复现(无限时间跨度版本)
    """

    @classmethod
    def init_markets(cls, config: AvellanedaMarketMakingSpotConfig):
        cls.markets = {config.exchange: {config.trading_pair}}

    def __init__(self, connectors: Dict[str, ConnectorBase], config: AvellanedaMarketMakingSpotConfig):
        super().__init__(connectors)
        self.config = config
        self.create_timestamp = 0

        self.avg_vol = InstantVolatilityIndicator(sampling_length=self.config.volatility_buffer_size)
        self.price_delegate = OrderBookAssetPriceDelegate(self.current_market, self.config.trading_pair)
        self.trading_intensity: NewTradingIntensityIndicator = NewTradingIntensityIndicator(
            self.logger(),
            exchange=self.current_market,
            trading_pair=self.config.trading_pair,
            sampling_length=self.config.trading_intensity_buffer_size,
            debug=True,
        )
        self.reservation_price = Decimal("0")
        self.optimal_spread = Decimal("0")
        self.optimal_ask = Decimal("0")
        self.optimal_bid = Decimal("0")
        self._alpha = Decimal("0")
        self._kappa = Decimal("0")
        self._q = 0

    @property
    def current_market(self) -> ExchangePyBase:
        return self.connectors[self.config.exchange]

    @property
    def volatility(self):
        return Decimal(str(self.avg_vol.current_value))

    @property
    def current_mid_price(self) -> Decimal:
        return self.current_market.get_price_by_type(self.config.trading_pair, PriceType.MidPrice)

    def on_tick(self):
        if not self.current_market.ready:
            self.logger().warning("交易所未准备好")
            return
        self.update_avg_vol()
        self.trading_intensity.update()
        if self.is_avg_vol_ready() and self.is_trading_intensity_ready():
            if self.create_timestamp <= self.current_timestamp:
                self.cancel_all_orders()
                self._alpha, self._kappa = self.trading_intensity.alpha_and_kappa
                self.calculate_reservation_price_and_optimal_spread()
                proposal = self.create_proposal()
                proposal_adjusted = self.adjust_proposal_to_budget(proposal)
                self.place_orders(proposal_adjusted)
                self.create_timestamp = self.current_timestamp + self.config.order_refresh_time
        else:
            self.logger().warning(f"波动率指标：{self.is_avg_vol_ready()}")
            self.logger().warning(f"交易强度指标：{len(self.trading_intensity._price_levels) = }")

    def is_avg_vol_ready(self) -> bool:
        return self.avg_vol.is_sampling_buffer_full

    def update_avg_vol(self):
        self.avg_vol.add_sample(self.current_mid_price)

    def is_trading_intensity_ready(self) -> bool:
        return self.trading_intensity.is_ready()

    def calculate_reservation_price_and_optimal_spread(self):
        mid_price = self.current_mid_price

        # 计算库存偏差
        base_balance = self.current_market.get_available_balance(self.config.trading_pair.split("-")[0])
        quote_balance = self.current_market.get_available_balance(self.config.trading_pair.split("-")[1])
        total_inventory_in_base = base_balance + quote_balance / mid_price
        inventory_target = total_inventory_in_base * (self.config.inventory_target_base_pct / Decimal("100"))
        self._q = (base_balance - inventory_target) / total_inventory_in_base

        # 计算波动率
        vol = self.volatility

        # 计算预留价格和最优价差
        self.reservation_price = mid_price - self._q * self.config.risk_factor * vol
        self.optimal_spread = self.config.risk_factor * vol
        if self._kappa > 0:
            self.optimal_spread += 2 * Decimal(1 + self.config.risk_factor / self._kappa).ln() / self.config.risk_factor

        self.optimal_ask = self.reservation_price + self.optimal_spread / Decimal("2")
        self.optimal_bid = self.reservation_price - self.optimal_spread / Decimal("2")
        min_spread = mid_price / 100 * self.config.min_spread
        max_limit_bid = mid_price - min_spread / Decimal("2")
        min_limit_ask = mid_price + min_spread / Decimal("2")

        self.optimal_ask = max(self.optimal_ask, min_limit_ask)
        self.optimal_bid = min(self.optimal_bid, max_limit_bid)

    def create_proposal(self) -> list[OrderCandidate]:
        buy_order = OrderCandidate(
            trading_pair=self.config.trading_pair,
            is_maker=True,
            order_type=OrderType.LIMIT,
            order_side=TradeType.BUY,
            amount=self.config.order_amount * Decimal.exp(-self.config.eta * self._q),
            price=self.optimal_bid,
        )
        sell_order = OrderCandidate(
            trading_pair=self.config.trading_pair,
            is_maker=True,
            order_type=OrderType.LIMIT,
            order_side=TradeType.SELL,
            amount=self.config.order_amount * Decimal.exp(self.config.eta * self._q),
            price=self.optimal_ask,
        )
        return [buy_order, sell_order]

    def adjust_proposal_to_budget(self, proposal: list[OrderCandidate]) -> list[OrderCandidate]:
        return self.current_market.budget_checker.adjust_candidates(proposal, all_or_none=True)

    def place_orders(self, proposal: list[OrderCandidate]) -> None:
        for order in proposal:
            self.place_order(self.config.exchange, order)

    def place_order(self, connector_name: str, order: OrderCandidate):
        if order.order_side == TradeType.SELL:
            self.sell(
                connector_name=connector_name,
                trading_pair=order.trading_pair,
                amount=order.amount * Decimal.exp(self.config.eta * self._q),
                order_type=order.order_type,
                price=order.price,
            )
        elif order.order_side == TradeType.BUY:
            self.buy(
                connector_name=connector_name,
                trading_pair=order.trading_pair,
                amount=order.amount * Decimal.exp(-self.config.eta * self._q),
                order_type=order.order_type,
                price=order.price,
            )

    def cancel_all_orders(self):
        for order in self.get_active_orders(connector_name=self.config.exchange):
            self.cancel(self.config.exchange, order.trading_pair, order.client_order_id)

    def did_fill_order(self, event: OrderFilledEvent):
        msg = (
            f"{event.trade_type.name} {round(event.amount, 2)} {event.trading_pair} "
            f"{self.config.exchange} at {round(event.price, 2)}"
        )
        self.log_with_clock(logging.INFO, msg)
        self.notify_hb_app_with_timestamp(msg)