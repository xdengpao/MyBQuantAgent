import websocket
import json
import threading
import time
import logging
from typing import Dict, Any, Callable, List, Optional, Set
from dataclasses import dataclass
from enum import Enum
from config import config

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class StreamType(Enum):
    """WebSocket流类型"""
    AGG_TRADE = "aggTrade"
    TRADE = "trade"
    KLINE = "kline"
    MINI_TICKER = "miniTicker"
    TICKER = "ticker"
    BOOK_TICKER = "bookTicker"
    DEPTH = "depth"
    DEPTH_LEVELS = "depth{}"
    AVG_PRICE = "avgPrice"
    TICKER_WINDOW = "ticker_{}"


class BinanceWebSocketManager:
    """Binance WebSocket管理器"""

    def __init__(self, base_url: str = None, time_unit: str = "millisecond"):
        self.base_url = base_url or "wss://stream.binance.com:9443"
        self.time_unit = time_unit
        self.ws = None
        self.is_connected = False
        self.is_authenticated = False
        self.subscriptions = set()
        self.callbacks = {}
        self.message_count = 0
        self.last_message_time = 0
        self.rate_limit_reset_time = 0

        # 连接配置
        self.reconnect_delay = 1
        self.max_reconnect_delay = 60
        self.heartbeat_interval = 20  # 20秒发送一次心跳

        # 线程控制
        self._thread = None
        self._stop_event = threading.Event()
        self._ping_thread = None

    def _get_url(self, combined: bool = False, streams: List[str] = None) -> str:
        """获取WebSocket URL"""
        if combined and streams:
            stream_param = "/".join(streams)
            url = f"{self.base_url}/stream?streams={stream_param}"
        else:
            url = f"{self.base_url}/ws"

        # 添加时间单位参数
        if self.time_unit.lower() == "microsecond":
            url += f"?timeUnit=MICROSECOND"

        return url

    def _on_message(self, ws, message):
        """处理接收到的消息"""
        try:
            current_time = time.time()

            # 速率限制检查
            if current_time - self.last_message_time < 0.2:  # 每秒最多5条消息
                self.message_count += 1
                if self.message_count > 5:
                    logger.warning("接近WebSocket消息速率限制")
            else:
                self.message_count = 1
                self.last_message_time = current_time

            data = json.loads(message)

            # 处理组合流消息
            if "stream" in data and "data" in data:
                stream_name = data["stream"]
                event_data = data["data"]
                self._handle_event(stream_name, event_data)
            # 处理单个流消息
            else:
                event_type = data.get("e")
                stream_name = self._get_stream_name_from_data(data)
                self._handle_event(stream_name, data)

        except json.JSONDecodeError as e:
            logger.error(f"JSON解析错误: {e}, 原始消息: {message}")
        except Exception as e:
            logger.error(f"处理消息时出错: {e}")

    def _handle_event(self, stream_name: str, data: Dict[str, Any]):
        """处理事件数据"""
        # 根据流名称调用相应的回调
        if stream_name in self.callbacks:
            for callback in self.callbacks[stream_name]:
                try:
                    callback(data)
                except Exception as e:
                    logger.error(f"回调函数执行错误: {e}")

        # 根据事件类型调用相应的回调
        event_type = data.get("e")
        if event_type and event_type in self.callbacks:
            for callback in self.callbacks[event_type]:
                try:
                    callback(data)
                except Exception as e:
                    logger.error(f"事件回调函数执行错误: {e}")

    def _get_stream_name_from_data(self, data: Dict[str, Any]) -> str:
        """从数据中提取流名称"""
        event_type = data.get("e")
        symbol = data.get("s", "").lower()

        if event_type == "aggTrade":
            return f"{symbol}@aggTrade"
        elif event_type == "trade":
            return f"{symbol}@trade"
        elif event_type == "kline":
            interval = data.get("k", {}).get("i")
            return f"{symbol}@kline_{interval}"
        elif event_type == "24hrMiniTicker":
            return f"{symbol}@miniTicker"
        elif event_type == "24hrTicker":
            return f"{symbol}@ticker"
        elif "u" in data and "b" in data and "a" in data:  # bookTicker
            return f"{symbol}@bookTicker"
        elif event_type == "depthUpdate":
            return f"{symbol}@depth"

        return "unknown"

    def _on_error(self, ws, error):
        """处理错误"""
        logger.error(f"WebSocket错误: {error}")

        # 如果是速率限制错误，增加重连延迟
        if "429" in str(error) or "418" in str(error):
            self.reconnect_delay = min(self.reconnect_delay * 2, self.max_reconnect_delay)
            logger.warning(f"触发速率限制，增加重连延迟到 {self.reconnect_delay}秒")

    def _on_close(self, ws, close_status_code, close_msg):
        """处理连接关闭"""
        self.is_connected = False
        logger.info(f"WebSocket连接已关闭: {close_status_code} - {close_msg}")

        # 如果不是主动停止，尝试重连
        if not self._stop_event.is_set():
            self._reconnect()

    def _on_open(self, ws):
        """处理连接打开"""
        self.is_connected = True
        self.reconnect_delay = 1  # 重置重连延迟
        logger.info("WebSocket连接已建立")

        # 重新订阅之前的流
        if self.subscriptions:
            self._resubscribe()

        # 启动心跳线程
        self._start_heartbeat()

    def _start_heartbeat(self):
        """启动心跳线程"""

        def heartbeat():
            while self.is_connected and not self._stop_event.is_set():
                try:
                    # 发送PING消息
                    if self.ws and self.is_connected:
                        ping_msg = json.dumps({"method": "PING"})
                        self.ws.send(ping_msg)
                        logger.debug("发送PING消息")
                except Exception as e:
                    logger.error(f"发送PING消息失败: {e}")

                # 等待心跳间隔
                time.sleep(self.heartbeat_interval)

        self._ping_thread = threading.Thread(target=heartbeat, daemon=True)
        self._ping_thread.start()

    def _reconnect(self):
        """重新连接"""
        if self._stop_event.is_set():
            return

        logger.info(f"{self.reconnect_delay}秒后尝试重新连接...")
        time.sleep(self.reconnect_delay)

        try:
            self.connect()
        except Exception as e:
            logger.error(f"重新连接失败: {e}")
            self._reconnect()

    def _resubscribe(self):
        """重新订阅所有流"""
        if not self.subscriptions:
            return

        streams = list(self.subscriptions)

        # 如果订阅数量多，使用组合流
        if len(streams) > 1:
            self._subscribe_combined(streams)
        else:
            for stream in streams:
                self._subscribe_single(stream)

    def _subscribe_single(self, stream: str):
        """订阅单个流"""
        subscribe_msg = {
            "method": "SUBSCRIBE",
            "params": [stream],
            "id": int(time.time() * 1000)
        }

        try:
            self.ws.send(json.dumps(subscribe_msg))
            logger.info(f"订阅流: {stream}")
        except Exception as e:
            logger.error(f"订阅流失败 {stream}: {e}")

    def _subscribe_combined(self, streams: List[str]):
        """订阅组合流"""
        subscribe_msg = {
            "method": "SUBSCRIBE",
            "params": streams,
            "id": int(time.time() * 1000)
        }

        try:
            self.ws.send(json.dumps(subscribe_msg))
            logger.info(f"订阅组合流: {len(streams)}个流")
        except Exception as e:
            logger.error(f"订阅组合流失败: {e}")

    def _unsubscribe_single(self, stream: str):
        """取消订阅单个流"""
        unsubscribe_msg = {
            "method": "UNSUBSCRIBE",
            "params": [stream],
            "id": int(time.time() * 1000)
        }

        try:
            self.ws.send(json.dumps(unsubscribe_msg))
            logger.info(f"取消订阅流: {stream}")
        except Exception as e:
            logger.error(f"取消订阅流失败 {stream}: {e}")

    def connect(self):
        """建立WebSocket连接"""
        if self.is_connected:
            return

        # 使用组合流URL（如果有多个订阅）
        if len(self.subscriptions) > 1:
            url = self._get_url(combined=True, streams=list(self.subscriptions))
        else:
            url = self._get_url()

        try:
            self.ws = websocket.WebSocketApp(
                url,
                on_message=self._on_message,
                on_error=self._on_error,
                on_close=self._on_close,
                on_open=self._on_open
            )

            # 在后台线程中运行WebSocket
            self._thread = threading.Thread(target=self.ws.run_forever, daemon=True)
            self._thread.start()

            # 等待连接建立
            for _ in range(50):  # 最多等待5秒
                if self.is_connected:
                    break
                time.sleep(0.1)

            if not self.is_connected:
                raise Exception("WebSocket连接建立超时")

        except Exception as e:
            logger.error(f"WebSocket连接失败: {e}")
            raise

    def subscribe(self, streams: List[str], callback: Callable = None):
        """订阅数据流"""
        if not self.is_connected:
            self.connect()

        # 等待连接建立
        while not self.is_connected:
            time.sleep(0.1)

        for stream in streams:
            if stream not in self.subscriptions:
                self.subscriptions.add(stream)

                # 添加回调
                if callback:
                    if stream not in self.callbacks:
                        self.callbacks[stream] = []
                    self.callbacks[stream].append(callback)

        # 如果已经连接，发送订阅消息
        if self.is_connected:
            if len(streams) == 1:
                self._subscribe_single(streams[0])
            else:
                # 重新连接以使用组合流
                self.disconnect()
                self.connect()

    def unsubscribe(self, streams: List[str], callback: Callable = None):
        """取消订阅数据流"""
        for stream in streams:
            if stream in self.subscriptions:
                self.subscriptions.remove(stream)

                # 移除回调
                if callback and stream in self.callbacks:
                    self.callbacks[stream].remove(callback)
                    if not self.callbacks[stream]:
                        del self.callbacks[stream]

            # 发送取消订阅消息
            if self.is_connected:
                self._unsubscribe_single(stream)

    def add_callback(self, stream: str, callback: Callable):
        """添加回调函数"""
        if stream not in self.callbacks:
            self.callbacks[stream] = []
        self.callbacks[stream].append(callback)

    def remove_callback(self, stream: str, callback: Callable):
        """移除回调函数"""
        if stream in self.callbacks and callback in self.callbacks[stream]:
            self.callbacks[stream].remove(callback)
            if not self.callbacks[stream]:
                del self.callbacks[stream]

    def list_subscriptions(self):
        """列出当前订阅"""
        if not self.is_connected:
            return list(self.subscriptions)

        list_msg = {
            "method": "LIST_SUBSCRIPTIONS",
            "id": int(time.time() * 1000)
        }

        try:
            self.ws.send(json.dumps(list_msg))
        except Exception as e:
            logger.error(f"获取订阅列表失败: {e}")

        return list(self.subscriptions)

    def disconnect(self):
        """断开连接"""
        self._stop_event.set()

        if self.ws:
            self.ws.close()
            self.is_connected = False

        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5)

        logger.info("WebSocket连接已断开")


class SpotWebSocketManager(BinanceWebSocketManager):
    """现货WebSocket管理器"""

    def __init__(self, time_unit: str = "millisecond"):
        base_url = "wss://stream.binance.com:9443"
        if config.USE_TESTNET:
            base_url = "wss://testnet.binance.vision"
        super().__init__(base_url, time_unit)

    def subscribe_agg_trade(self, symbol: str, callback: Callable = None):
        """订阅归集交易"""
        stream = f"{symbol.lower()}@aggTrade"
        self.subscribe([stream], callback)

    def subscribe_trade(self, symbol: str, callback: Callable = None):
        """订阅逐笔交易"""
        stream = f"{symbol.lower()}@trade"
        self.subscribe([stream], callback)

    def subscribe_kline(self, symbol: str, interval: str = "1m", callback: Callable = None):
        """订阅K线数据"""
        stream = f"{symbol.lower()}@kline_{interval}"
        self.subscribe([stream], callback)

    def subscribe_mini_ticker(self, symbol: str = None, callback: Callable = None):
        """订阅精简Ticker"""
        if symbol:
            stream = f"{symbol.lower()}@miniTicker"
        else:
            stream = "!miniTicker@arr"  # 全市场
        self.subscribe([stream], callback)

    def subscribe_ticker(self, symbol: str = None, callback: Callable = None):
        """订阅完整Ticker"""
        if symbol:
            stream = f"{symbol.lower()}@ticker"
        else:
            stream = "!ticker@arr"  # 全市场
        self.subscribe([stream], callback)

    def subscribe_book_ticker(self, symbol: str = None, callback: Callable = None):
        """订阅最优挂单信息"""
        if symbol:
            stream = f"{symbol.lower()}@bookTicker"
        else:
            stream = "!bookTicker"  # 全市场
        self.subscribe([stream], callback)

    def subscribe_depth(self, symbol: str, levels: int = None, callback: Callable = None):
        """订阅深度信息"""
        if levels:
            stream = f"{symbol.lower()}@depth{levels}"
        else:
            stream = f"{symbol.lower()}@depth"
        self.subscribe([stream], callback)

    def subscribe_avg_price(self, symbol: str, callback: Callable = None):
        """订阅平均价格"""
        stream = f"{symbol.lower()}@avgPrice"
        self.subscribe([stream], callback)

    def subscribe_ticker_window(self, symbol: str, window_size: str = "1h", callback: Callable = None):
        """订阅滚动窗口统计"""
        stream = f"{symbol.lower()}@ticker_{window_size}"
        self.subscribe([stream], callback)


class FuturesWebSocketManager(BinanceWebSocketManager):
    """合约WebSocket管理器"""

    def __init__(self, time_unit: str = "millisecond"):
        base_url = "wss://fstream.binance.com"
        if config.USE_TESTNET:
            base_url = "wss://stream.binancefuture.com"
        super().__init__(base_url, time_unit)

    # 合约特有的订阅方法
    def subscribe_mark_price(self, symbol: str = None, callback: Callable = None):
        """订阅标记价格"""
        if symbol:
            stream = f"{symbol.lower()}@markPrice"
        else:
            stream = "!markPrice@arr"  # 全市场
        self.subscribe([stream], callback)

    def subscribe_force_order(self, symbol: str = None, callback: Callable = None):
        """订阅强平订单"""
        if symbol:
            stream = f"{symbol.lower()}@forceOrder"
        else:
            stream = "!forceOrder@arr"  # 全市场
        self.subscribe([stream], callback)

    # 继承并重写父类方法
    def subscribe_agg_trade(self, symbol: str, callback: Callable = None):
        stream = f"{symbol.lower()}@aggTrade"
        self.subscribe([stream], callback)

    def subscribe_kline(self, symbol: str, interval: str = "1m", callback: Callable = None):
        stream = f"{symbol.lower()}@kline_{interval}"
        self.subscribe([stream], callback)


class UserDataWebSocketManager(BinanceWebSocketManager):
    """用户数据WebSocket管理器"""

    def __init__(self, api_key: str, listen_key: str, time_unit: str = "millisecond"):
        base_url = "wss://stream.binance.com:9443"
        if config.USE_TESTNET:
            base_url = "wss://testnet.binance.vision"
        super().__init__(base_url, time_unit)
        self.api_key = api_key
        self.listen_key = listen_key

    def connect(self):
        """建立用户数据流连接"""
        url = f"{self.base_url}/ws/{self.listen_key}"

        if self.time_unit.lower() == "microsecond":
            url += f"?timeUnit=MICROSECOND"

        try:
            self.ws = websocket.WebSocketApp(
                url,
                on_message=self._on_message,
                on_error=self._on_error,
                on_close=self._on_close,
                on_open=self._on_open,
                header={"X-MBX-APIKEY": self.api_key}
            )

            self._thread = threading.Thread(target=self.ws.run_forever, daemon=True)
            self._thread.start()

            # 等待连接建立
            for _ in range(50):
                if self.is_connected:
                    break
                time.sleep(0.1)

            if not self.is_connected:
                raise Exception("用户数据流连接建立超时")

        except Exception as e:
            logger.error(f"用户数据流连接失败: {e}")
            raise


# 使用示例和测试代码
if __name__ == "__main__":
    def print_ticker(data):
        """打印ticker数据的示例回调"""
        if "e" in data and data["e"] == "24hrTicker":
            symbol = data.get("s", "Unknown")
            price = data.get("c", "Unknown")
            change = data.get("p", "Unknown")
            change_percent = data.get("P", "Unknown")
            print(f"{symbol}: 价格={price}, 变化={change} ({change_percent}%)")


    def print_trade(data):
        """打印交易数据的示例回调"""
        if "e" in data and data["e"] == "trade":
            symbol = data.get("s", "Unknown")
            price = data.get("p", "Unknown")
            quantity = data.get("q", "Unknown")
            is_buyer_maker = data.get("m", False)
            side = "卖出" if is_buyer_maker else "买入"
            print(f"{symbol} {side}: {quantity} @ {price}")


    # 测试现货WebSocket
    spot_ws = SpotWebSocketManager()

    try:
        # 订阅BTCUSDT的ticker和交易数据
        spot_ws.subscribe_ticker("BTCUSDT", print_ticker)
        spot_ws.subscribe_trade("BTCUSDT", print_trade)

        # 保持运行
        print("WebSocket监控运行中，按Ctrl+C停止...")
        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        print("\n停止监控...")
    finally:
        spot_ws.disconnect()