from typing import Dict, Any, List, Optional, Callable
from dataclasses import dataclass
import time
import logging
from spot_client import SpotClient
from futures_client import FuturesClient
from websocket_monitor import SpotWebSocketManager, FuturesWebSocketManager, UserDataWebSocketManager

logger = logging.getLogger(__name__)


@dataclass
class StopLossOrder:
    symbol: str
    side: str  # BUY or SELL
    quantity: float
    stop_price: float
    trailing_delta: Optional[int] = None
    order_id: str = None
    is_triggered: bool = False
    market_type: str = "spot"  # spot or futures


@dataclass
class TakeProfitOrder:
    symbol: str
    side: str  # BUY or SELL
    quantity: float
    take_profit_price: float
    trailing_delta: Optional[int] = None
    order_id: str = None
    is_triggered: bool = False
    market_type: str = "spot"  # spot or futures


class AdvancedTradingManager:
    """高级交易策略管理器"""

    def __init__(self, spot_client: SpotClient, futures_client: FuturesClient):
        self.spot_client = spot_client
        self.futures_client = futures_client

        # WebSocket管理器
        self.spot_ws = SpotWebSocketManager()
        self.futures_ws = FuturesWebSocketManager()
        self.user_data_ws = None

        # 止损止盈订单管理
        self.stop_loss_orders: Dict[str, StopLossOrder] = {}
        self.take_profit_orders: Dict[str, TakeProfitOrder] = {}

        # 价格缓存
        self.price_cache: Dict[str, float] = {}

        # 设置回调
        self._setup_callbacks()

    def _setup_callbacks(self):
        """设置WebSocket回调"""
        # 现货ticker回调
        self.spot_ws.add_callback("24hrTicker", self._on_price_update)
        # 合约ticker回调
        self.futures_ws.add_callback("24hrTicker", self._on_price_update)

        # K线数据回调（用于更复杂的策略）
        self.spot_ws.add_callback("kline", self._on_kline_update)
        self.futures_ws.add_callback("kline", self._on_kline_update)

    def _on_price_update(self, data: Dict[str, Any]):
        """处理价格更新"""
        if "e" in data and data["e"] == "24hrTicker":
            symbol = data["s"]
            current_price = float(data["c"])

            # 更新价格缓存
            self.price_cache[symbol] = current_price

            # 检查止损单
            self._check_stop_loss_orders(symbol, current_price)
            # 检查止盈单
            self._check_take_profit_orders(symbol, current_price)

            logger.debug(f"价格更新: {symbol} = {current_price}")

    def _on_kline_update(self, data: Dict[str, Any]):
        """处理K线更新（用于更复杂的策略）"""
        if "e" in data and data["e"] == "kline":
            kline_data = data["k"]
            symbol = kline_data["s"]
            close_price = float(kline_data["c"])
            is_closed = kline_data["x"]  # K线是否完结

            if is_closed:
                # 可以在这里实现基于K线完结的策略
                logger.debug(f"K线完结: {symbol} 收盘价={close_price}")

    def _check_stop_loss_orders(self, symbol: str, current_price: float):
        """检查止损单是否触发"""
        for order_id, stop_loss in list(self.stop_loss_orders.items()):
            if stop_loss.symbol == symbol and not stop_loss.is_triggered:
                should_trigger = False

                # 检查固定止损价格
                if stop_loss.stop_price:
                    if (stop_loss.side == 'SELL' and current_price <= stop_loss.stop_price) or \
                            (stop_loss.side == 'BUY' and current_price >= stop_loss.stop_price):
                        should_trigger = True

                # 检查追踪止损
                if stop_loss.trailing_delta and symbol in self.price_cache:
                    # 这里可以实现追踪止损逻辑
                    pass

                if should_trigger:
                    logger.info(f"止损单触发: {symbol} at {current_price}")
                    self._execute_stop_loss(stop_loss)

    def _check_take_profit_orders(self, symbol: str, current_price: float):
        """检查止盈单是否触发"""
        for order_id, take_profit in list(self.take_profit_orders.items()):
            if take_profit.symbol == symbol and not take_profit.is_triggered:
                should_trigger = False

                # 检查固定止盈价格
                if take_profit.take_profit_price:
                    if (take_profit.side == 'SELL' and current_price >= take_profit.take_profit_price) or \
                            (take_profit.side == 'BUY' and current_price <= take_profit.take_profit_price):
                        should_trigger = True

                # 检查追踪止盈
                if take_profit.trailing_delta and symbol in self.price_cache:
                    # 这里可以实现追踪止盈逻辑
                    pass

                if should_trigger:
                    logger.info(f"止盈单触发: {symbol} at {current_price}")
                    self._execute_take_profit(take_profit)

    def _execute_stop_loss(self, stop_loss: StopLossOrder):
        """执行止损"""
        try:
            if stop_loss.market_type == "spot":
                order = self.spot_client.create_market_order(
                    stop_loss.symbol,
                    stop_loss.side,
                    stop_loss.quantity
                )
            else:
                order = self.futures_client.create_market_order(
                    stop_loss.symbol,
                    stop_loss.side,
                    stop_loss.quantity
                )

            stop_loss.is_triggered = True
            stop_loss.order_id = order.get('orderId')
            logger.info(f"止损单已执行: {order}")

        except Exception as e:
            logger.error(f"执行止损单失败: {e}")

    def _execute_take_profit(self, take_profit: TakeProfitOrder):
        """执行止盈"""
        try:
            if take_profit.market_type == "spot":
                order = self.spot_client.create_market_order(
                    take_profit.symbol,
                    take_profit.side,
                    take_profit.quantity
                )
            else:
                order = self.futures_client.create_market_order(
                    take_profit.symbol,
                    take_profit.side,
                    take_profit.quantity
                )

            take_profit.is_triggered = True
            take_profit.order_id = order.get('orderId')
            logger.info(f"止盈单已执行: {order}")

        except Exception as e:
            logger.error(f"执行止盈单失败: {e}")

    def add_stop_loss_order(self, symbol: str, side: str, quantity: float,
                            stop_price: float = None, trailing_delta: int = None,
                            market_type: str = 'spot') -> str:
        """添加止损单"""
        stop_loss = StopLossOrder(symbol, side, quantity, stop_price,
                                  trailing_delta, market_type=market_type)
        order_id = f"stop_loss_{int(time.time() * 1000)}"
        self.stop_loss_orders[order_id] = stop_loss

        # 订阅该symbol的价格更新
        if market_type == 'spot':
            self.spot_ws.subscribe_ticker(symbol)
        else:
            self.futures_ws.subscribe_ticker(symbol)

        logger.info(f"添加止损单: {symbol} {side} {quantity}")
        return order_id

    def add_take_profit_order(self, symbol: str, side: str, quantity: float,
                              take_profit_price: float = None, trailing_delta: int = None,
                              market_type: str = 'spot') -> str:
        """添加止盈单"""
        take_profit = TakeProfitOrder(symbol, side, quantity, take_profit_price,
                                      trailing_delta, market_type=market_type)
        order_id = f"take_profit_{int(time.time() * 1000)}"
        self.take_profit_orders[order_id] = take_profit

        # 订阅该symbol的价格更新
        if market_type == 'spot':
            self.spot_ws.subscribe_ticker(symbol)
        else:
            self.futures_ws.subscribe_ticker(symbol)

        logger.info(f"添加止盈单: {symbol} {side} {quantity}")
        return order_id

    def remove_stop_loss_order(self, order_id: str):
        """移除止损单"""
        if order_id in self.stop_loss_orders:
            del self.stop_loss_orders[order_id]
            logger.info(f"移除止损单: {order_id}")

    def remove_take_profit_order(self, order_id: str):
        """移除止盈单"""
        if order_id in self.take_profit_orders:
            del self.take_profit_orders[order_id]
            logger.info(f"移除止盈单: {order_id}")

    def get_current_price(self, symbol: str, market_type: str = 'spot') -> float:
        """获取当前价格"""
        return self.price_cache.get(symbol, 0.0)

    def subscribe_user_data(self, listen_key: str, callback: Callable = None):
        """订阅用户数据流"""
        if not self.user_data_ws:
            self.user_data_ws = UserDataWebSocketManager(
                api_key=self.spot_client.api_key,
                listen_key=listen_key
            )

        if callback:
            self.user_data_ws.add_callback("executionReport", callback)
            self.user_data_ws.add_callback("outboundAccountPosition", callback)
            self.user_data_ws.add_callback("balanceUpdate", callback)
            self.user_data_ws.add_callback("listStatus", callback)

        self.user_data_ws.connect()
        logger.info(f"用户数据流订阅已启动: {listen_key}")

    def unsubscribe_user_data(self):
        """取消订阅用户数据流"""
        if self.user_data_ws:
            self.user_data_ws.disconnect()
            self.user_data_ws = None
            logger.info("用户数据流订阅已停止")

    def get_active_orders(self) -> Dict[str, Any]:
        """获取活跃的止损止盈订单"""
        return {
            "stop_loss_orders": self.stop_loss_orders,
            "take_profit_orders": self.take_profit_orders
        }

    def get_subscribed_symbols(self) -> List[str]:
        """获取已订阅的交易对"""
        spot_symbols = [stream.split('@')[0] for stream in self.spot_ws.subscriptions if '@' in stream]
        futures_symbols = [stream.split('@')[0] for stream in self.futures_ws.subscriptions if '@' in stream]
        return list(set(spot_symbols + futures_symbols))

    def start_monitoring(self):
        """开始监控"""
        self.spot_ws.connect()
        self.futures_ws.connect()
        logger.info("开始监控市场行情...")

    def stop_monitoring(self):
        """停止监控"""
        self.spot_ws.disconnect()
        self.futures_ws.disconnect()
        if self.user_data_ws:
            self.user_data_ws.disconnect()
        logger.info("停止监控市场行情")