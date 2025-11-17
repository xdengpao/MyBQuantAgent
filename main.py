import os
import time
import json
import logging
import threading
from typing import Dict, Any, List, Optional
from dataclasses import dataclass
from spot_client import SpotClient
from futures_client import FuturesClient
from trading_manager import AdvancedTradingManager
from config import config

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('trading_bot.log', encoding='utf-8')
    ]
)
logger = logging.getLogger(__name__)


@dataclass
class TradingConfig:
    """交易配置"""
    symbols: List[str] = None
    market_type: str = "spot"  # spot or futures
    enable_stop_loss: bool = True
    enable_take_profit: bool = True
    stop_loss_percent: float = 2.0  # 2% 止损
    take_profit_percent: float = 5.0  # 5% 止盈
    check_interval: int = 60  # 检查间隔(秒)


class BinanceTradingApp:
    """Binance交易应用主类"""

    def __init__(self, trading_config: TradingConfig = None):
        self.trading_config = trading_config or TradingConfig()

        # 初始化客户端
        self.spot_client = SpotClient()
        self.futures_client = FuturesClient()

        # 初始化交易管理器
        self.trading_manager = AdvancedTradingManager(self.spot_client, self.futures_client)

        # 用户数据流监听
        self.listen_key = None
        self.keep_alive_thread = None
        self.is_running = False

        # 交易状态
        self.active_orders = {}
        self.portfolio_value = 0.0

        # 设置用户数据回调
        self._setup_user_data_handlers()

    def _setup_user_data_handlers(self):
        """设置用户数据处理"""

        def handle_order_update(data):
            """处理订单更新"""
            event_type = data.get('e')
            if event_type == 'executionReport':
                self._handle_execution_report(data)
            elif event_type == 'listStatus':
                self._handle_list_status(data)

        def handle_balance_update(data):
            """处理余额更新"""
            event_type = data.get('e')
            if event_type == 'outboundAccountPosition':
                self._handle_account_position(data)
            elif event_type == 'balanceUpdate':
                self._handle_balance_change(data)

        self.user_data_handlers = {
            'order': handle_order_update,
            'balance': handle_balance_update
        }

    def _handle_execution_report(self, data: Dict[str, Any]):
        """处理订单执行报告"""
        symbol = data.get('s')
        order_id = data.get('i')
        client_order_id = data.get('c')
        status = data.get('X')
        executed_qty = data.get('l')
        cummulative_quote_qty = data.get('Z')

        logger.info(f"订单更新: {symbol} - 订单ID: {order_id} - 状态: {status}")

        if status in ['FILLED', 'PARTIALLY_FILLED']:
            logger.info(f"订单成交: {symbol} - 数量: {executed_qty} - 金额: {cummulative_quote_qty}")

        # 更新活跃订单状态
        if status in ['FILLED', 'CANCELED', 'EXPIRED', 'REJECTED']:
            self._remove_completed_order(order_id)

    def _handle_list_status(self, data: Dict[str, Any]):
        """处理订单列表状态"""
        list_status_type = data.get('l')
        list_order_status = data.get('L')
        logger.info(f"订单列表状态: {list_status_type} - {list_order_status}")

    def _handle_account_position(self, data: Dict[str, Any]):
        """处理账户持仓"""
        balances = data.get('B', [])
        total_value = 0.0

        for balance in balances:
            asset = balance.get('a')
            free = float(balance.get('f', 0))
            locked = float(balance.get('l', 0))
            total = free + locked

            if total > 0:
                # 获取资产价格（这里需要根据实际情况实现）
                asset_price = self._get_asset_price(asset)
                asset_value = total * asset_price
                total_value += asset_value

                logger.info(f"资产: {asset} - 可用: {free} - 锁定: {locked} - 价值: {asset_value:.2f} USDT")

        self.portfolio_value = total_value
        logger.info(f"投资组合总价值: {total_value:.2f} USDT")

    def _handle_balance_change(self, data: Dict[str, Any]):
        """处理余额变动"""
        asset = data.get('a')
        balance_delta = data.get('d')
        clear_time = data.get('T')

        logger.info(f"余额变动: {asset} - 变动量: {balance_delta} - 时间: {clear_time}")

    def _get_asset_price(self, asset: str) -> float:
        """获取资产价格（简化实现）"""
        # 这里可以实现更复杂的逻辑来获取各种资产的价格
        price_map = {
            'BTC': 50000,  # 示例价格
            'ETH': 3000,  # 示例价格
            'BNB': 400,  # 示例价格
            'USDT': 1,  # 稳定币
            'BUSD': 1,  # 稳定币
        }
        return price_map.get(asset, 0)

    def _remove_completed_order(self, order_id: str):
        """移除已完成的订单"""
        if order_id in self.active_orders:
            del self.active_orders[order_id]
            logger.info(f"移除已完成订单: {order_id}")

    def _start_listen_key_keep_alive(self):
        """启动listenKey保活线程"""

        def keep_alive():
            while self.is_running and self.listen_key:
                try:
                    time.sleep(1800)  # 每30分钟刷新一次
                    if self.is_running and self.listen_key:
                        self.spot_client.keep_alive_listen_key(self.listen_key)
                        logger.info("listenKey已刷新")
                except Exception as e:
                    logger.error(f"刷新listenKey失败: {e}")
                    # 如果刷新失败，尝试重新获取listenKey
                    try:
                        self._get_listen_key()
                    except Exception as ex:
                        logger.error(f"重新获取listenKey失败: {ex}")

        self.keep_alive_thread = threading.Thread(target=keep_alive, daemon=True)
        self.keep_alive_thread.start()

    def _get_listen_key(self):
        """获取listenKey"""
        try:
            response = self.spot_client.get_listen_key()
            self.listen_key = response.get('listenKey')
            if self.listen_key:
                logger.info(f"获取listenKey成功: {self.listen_key}")
            else:
                logger.error("获取listenKey失败")
        except Exception as e:
            logger.error(f"获取listenKey时出错: {e}")
            raise

    def initialize(self):
        """初始化应用"""
        logger.info("正在初始化交易应用...")

        try:
            # 测试API连接
            server_time = self.spot_client.get_server_time()
            logger.info(f"服务器时间: {server_time.get('serverTime')}")

            # 获取账户信息
            account_info = self.spot_client.get_account_info()
            logger.info("账户信息获取成功")

            # 获取listenKey用于用户数据流
            self._get_listen_key()

            # 启动listenKey保活
            self._start_listen_key_keep_alive()

            logger.info("交易应用初始化完成")
            return True

        except Exception as e:
            logger.error(f"初始化失败: {e}")
            return False

    def start(self):
        """启动应用"""
        if not self.initialize():
            logger.error("初始化失败，无法启动应用")
            return False

        self.is_running = True

        try:
            # 启动市场监控
            self.trading_manager.start_monitoring()
            logger.info("市场监控已启动")

            # 订阅用户数据流
            if self.listen_key:
                # 注册所有用户数据处理器
                for handler in self.user_data_handlers.values():
                    self.trading_manager.subscribe_user_data(self.listen_key, handler)
                logger.info("用户数据流订阅已启动")

            # 根据配置订阅交易对
            if self.trading_config.symbols:
                for symbol in self.trading_config.symbols:
                    self.trading_manager.spot_ws.subscribe_ticker(symbol)
                    self.trading_manager.spot_ws.subscribe_kline(symbol, "1m")
                logger.info(f"已订阅 {len(self.trading_config.symbols)} 个交易对")

            logger.info("Binance交易应用已成功启动")
            return True

        except Exception as e:
            logger.error(f"启动应用失败: {e}")
            self.stop()
            return False

    def stop(self):
        """停止应用"""
        self.is_running = False
        logger.info("正在停止交易应用...")

        try:
            # 停止交易管理器
            self.trading_manager.stop_monitoring()

            # 关闭listenKey
            if self.listen_key:
                self.spot_client.close_listen_key(self.listen_key)
                logger.info("listenKey已关闭")

            # 等待保活线程结束
            if self.keep_alive_thread and self.keep_alive_thread.is_alive():
                self.keep_alive_thread.join(timeout=5)

            logger.info("交易应用已安全停止")

        except Exception as e:
            logger.error(f"停止应用时出错: {e}")

    def get_account_balance(self, market_type: str = 'spot') -> Dict[str, Any]:
        """获取账户余额"""
        try:
            if market_type == 'spot':
                return self.spot_client.get_balance()
            else:
                return self.futures_client.get_balance()
        except Exception as e:
            logger.error(f"获取余额失败: {e}")
            return {}

    def get_current_price(self, symbol: str, market_type: str = 'spot') -> float:
        """获取当前价格"""
        try:
            return self.trading_manager.get_current_price(symbol, market_type)
        except Exception as e:
            logger.error(f"获取价格失败: {e}")
            return 0.0

    def place_spot_order(self, symbol: str, side: str, order_type: str,
                         quantity: float, price: float = None) -> Dict[str, Any]:
        """下现货订单"""
        try:
            if order_type.upper() == 'MARKET':
                order = self.spot_client.create_market_order(symbol, side, quantity)
            elif order_type.upper() == 'LIMIT':
                order = self.spot_client.create_limit_order(symbol, side, quantity, price)
            else:
                raise ValueError(f"不支持的订单类型: {order_type}")

            # 记录活跃订单
            if 'orderId' in order:
                self.active_orders[order['orderId']] = order

            logger.info(f"现货订单已提交: {symbol} {side} {order_type}")
            return order

        except Exception as e:
            logger.error(f"下单失败: {e}")
            return {}

    def place_futures_order(self, symbol: str, side: str, order_type: str,
                            quantity: float, price: float = None) -> Dict[str, Any]:
        """下合约订单"""
        try:
            if order_type.upper() == 'MARKET':
                order = self.futures_client.create_market_order(symbol, side, quantity)
            elif order_type.upper() == 'LIMIT':
                order = self.futures_client.create_limit_order(symbol, side, quantity, price)
            else:
                raise ValueError(f"不支持的订单类型: {order_type}")

            # 记录活跃订单
            if 'orderId' in order:
                self.active_orders[order['orderId']] = order

            logger.info(f"合约订单已提交: {symbol} {side} {order_type}")
            return order

        except Exception as e:
            logger.error(f"下单失败: {e}")
            return {}

    def add_stop_loss(self, symbol: str, side: str, quantity: float,
                      stop_price: float = None, stop_percent: float = None,
                      market_type: str = 'spot') -> str:
        """添加止损单"""
        try:
            if stop_percent and not stop_price:
                current_price = self.get_current_price(symbol, market_type)
                if current_price > 0:
                    if side.upper() == 'BUY':
                        stop_price = current_price * (1 + stop_percent / 100)
                    else:
                        stop_price = current_price * (1 - stop_percent / 100)

            order_id = self.trading_manager.add_stop_loss_order(
                symbol, side, quantity, stop_price, market_type=market_type
            )

            logger.info(f"止损单已添加: {symbol} {side} {quantity} @ {stop_price}")
            return order_id

        except Exception as e:
            logger.error(f"添加止损单失败: {e}")
            return ""

    def add_take_profit(self, symbol: str, side: str, quantity: float,
                        take_profit_price: float = None, take_profit_percent: float = None,
                        market_type: str = 'spot') -> str:
        """添加止盈单"""
        try:
            if take_profit_percent and not take_profit_price:
                current_price = self.get_current_price(symbol, market_type)
                if current_price > 0:
                    if side.upper() == 'BUY':
                        take_profit_price = current_price * (1 - take_profit_percent / 100)
                    else:
                        take_profit_price = current_price * (1 + take_profit_percent / 100)

            order_id = self.trading_manager.add_take_profit_order(
                symbol, side, quantity, take_profit_price, market_type=market_type
            )

            logger.info(f"止盈单已添加: {symbol} {side} {quantity} @ {take_profit_price}")
            return order_id

        except Exception as e:
            logger.error(f"添加止盈单失败: {e}")
            return ""

    def get_open_orders(self, symbol: str = None, market_type: str = 'spot') -> List[Dict[str, Any]]:
        """获取当前挂单"""
        try:
            if market_type == 'spot':
                return self.spot_client.get_open_orders(symbol)
            else:
                return self.futures_client.get_open_orders(symbol)
        except Exception as e:
            logger.error(f"获取挂单失败: {e}")
            return []

    def cancel_order(self, symbol: str, order_id: str, market_type: str = 'spot') -> bool:
        """取消订单"""
        try:
            if market_type == 'spot':
                result = self.spot_client.cancel_order(symbol, order_id=order_id)
            else:
                result = self.futures_client.cancel_order(symbol, order_id=order_id)

            success = 'orderId' in result
            if success:
                logger.info(f"订单已取消: {symbol} - {order_id}")
            else:
                logger.warning(f"取消订单失败: {symbol} - {order_id}")

            return success

        except Exception as e:
            logger.error(f"取消订单失败: {e}")
            return False

    def get_portfolio_status(self) -> Dict[str, Any]:
        """获取投资组合状态"""
        return {
            "portfolio_value": self.portfolio_value,
            "active_orders_count": len(self.active_orders),
            "stop_loss_orders_count": len(self.trading_manager.stop_loss_orders),
            "take_profit_orders_count": len(self.trading_manager.take_profit_orders),
            "subscribed_symbols": self.trading_manager.get_subscribed_symbols()
        }

    def run_strategy_example(self):
        """运行示例策略"""
        if not self.trading_config.symbols:
            logger.warning("未配置交易对，无法运行策略")
            return

        logger.info("开始运行示例策略...")

        for symbol in self.trading_config.symbols:
            try:
                current_price = self.get_current_price(symbol, self.trading_config.market_type)
                logger.info(f"{symbol} 当前价格: {current_price}")

                # 示例：为每个交易对添加止损止盈
                if self.trading_config.enable_stop_loss:
                    stop_loss_id = self.add_stop_loss(
                        symbol=symbol,
                        side="SELL",
                        quantity=0.001,  # 示例数量
                        stop_percent=self.trading_config.stop_loss_percent,
                        market_type=self.trading_config.market_type
                    )

                if self.trading_config.enable_take_profit:
                    take_profit_id = self.add_take_profit(
                        symbol=symbol,
                        side="SELL",
                        quantity=0.001,  # 示例数量
                        take_profit_percent=self.trading_config.take_profit_percent,
                        market_type=self.trading_config.market_type
                    )

            except Exception as e:
                logger.error(f"为 {symbol} 设置策略失败: {e}")


# 使用示例
def main():
    """主函数"""
    # 配置交易参数
    trading_config = TradingConfig(
        symbols=["BTCUSDT", "ETHUSDT", "BNBUSDT"],
        market_type="spot",
        enable_stop_loss=True,
        enable_take_profit=True,
        stop_loss_percent=2.0,
        take_profit_percent=5.0,
        check_interval=60
    )

    # 创建交易应用
    app = BinanceTradingApp(trading_config)

    try:
        # 启动应用
        if app.start():
            logger.info("交易应用启动成功，开始运行...")

            # 运行示例策略
            app.run_strategy_example()

            # 主循环
            while app.is_running:
                try:
                    # 定期检查投资组合状态
                    status = app.get_portfolio_status()
                    logger.info(f"投资组合状态: {status}")

                    # 等待检查间隔
                    time.sleep(trading_config.check_interval)

                except KeyboardInterrupt:
                    logger.info("收到停止信号...")
                    break
                except Exception as e:
                    logger.error(f"主循环出错: {e}")
                    time.sleep(10)  # 出错后等待10秒再继续

    except Exception as e:
        logger.error(f"应用运行出错: {e}")
    finally:
        # 确保应用正确停止
        app.stop()
        logger.info("交易应用已退出")


if __name__ == "__main__":
    # 设置环境变量或直接配置API密钥
    # os.environ['BINANCE_API_KEY'] = 'your_api_key_here'
    # os.environ['BINANCE_API_SECRET'] = 'your_api_secret_here'

    # 或者直接在config.py中配置
    # config.API_KEY = 'your_api_key_here'
    # config.API_SECRET = 'your_api_secret_here'

    print("=== Binance交易应用 ===")
    print("注意：请确保已正确配置API密钥")
    print("正在启动...")

    main()