import os
import time
import json
import logging
import threading
import requests
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlencode, quote
import hmac
import hashlib
import websockets
import asyncio
import numpy as np

# 导入配置文件
import config

# 配置日志（增加调试日志，方便排查签名问题）
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('trading_bot.log', encoding='utf-8')
    ]
)
logger = logging.getLogger(__name__)

# ==================== 策略常量（可在config.py中配置）====================
RSI_PERIOD = 14
RSI_OVERSOLD_THRESHOLD = 30
RSI_OVERBOUGHT_THRESHOLD = 70
POSITION_SIZE_RATIO = 0.1
STOP_LOSS_PERCENT = 2.0
TAKE_PROFIT_PERCENT = 5.0
KLINE_INTERVAL = '15m'
KLINE_LIMIT = 20
TIME_SYNC_RETRY = 3  # 时间同步重试次数
TIME_MAX_OFFSET = 5.0  # 最大允许时间偏移量（秒），超过则报错


# 基础客户端类（修复签名逻辑和时间同步）
class BinanceBaseClient:
    def __init__(self, is_futures: bool = False):
        self.api_key = config.API_KEY.strip()  # 去除空格（避免复制错误）
        self.api_secret = config.API_SECRET.strip()
        self.testnet = config.TESTNET
        self.is_futures = is_futures
        self.time_offset = 0.0
        self.session = requests.Session()
        self.session.headers.update({
            'X-MBX-APIKEY': self.api_key,
            'Content-Type': 'application/json'
        })

        # 检查密钥是否为空
        if not self.api_key or not self.api_secret:
            raise ValueError("API_KEY 或 API_SECRET 未配置！请在 config.py 中填写")

        # 设置基础URL
        self._set_base_url()

        # 强制同步时间（失败则退出）
        self.sync_time(retry=TIME_SYNC_RETRY)

        # 验证时间偏移量是否在允许范围内
        if abs(self.time_offset) > TIME_MAX_OFFSET:
            raise RuntimeError(f"时间偏移量过大（{self.time_offset:.2f}秒），请检查本地时间是否准确")

    def _set_base_url(self):
        """设置API基础URL（确保测试网/主网匹配）"""
        if self.is_futures:
            if self.testnet:
                self.base_url = config.TESTNET_FUTURES_API_BASE_URL
                logger.info("使用合约测试网 API")
            else:
                self.base_url = config.FUTURES_API_BASE_URL
                logger.info("使用合约主网 API")
        else:
            if self.testnet:
                self.base_url = config.TESTNET_SPOT_API_BASE_URL
                logger.info("使用现货测试网 API")
            else:
                self.base_url = config.SPOT_API_BASE_URL
                logger.info("使用现货主网 API")
        logger.debug(f"API基础URL: {self.base_url}")

    def sync_time(self, retry: int = 1) -> None:
        """修复时间同步：根据是否合约动态选择接口路径"""
        # 现货和合约的时间同步接口路径不同
        time_path = '/fapi/v1/time' if self.is_futures else '/api/v3/time'
        full_url = f"{self.base_url}{time_path}"

        for i in range(retry):
            try:
                logger.info(f"正在同步{'合约' if self.is_futures else '现货'}服务器时间（第{i + 1}/{retry}次）...")
                # 合约时间接口不需要API密钥，移除请求头避免403
                headers = {} if self.is_futures else self.session.headers
                response = self.session.get(full_url, timeout=10, headers=headers)
                response.raise_for_status()

                server_time = response.json()['serverTime'] / 1000  # 转换为秒
                local_time = time.time()
                self.time_offset = server_time - local_time

                logger.info(f"时间同步成功 - 偏移量: {self.time_offset:.2f}秒")
                logger.info(f"本地时间: {datetime.fromtimestamp(local_time)}")
                logger.info(f"服务器时间: {datetime.fromtimestamp(server_time)}")
                return  # 同步成功则退出重试
            except Exception as e:
                logger.error(f"第{i + 1}次时间同步失败: {e}")
                logger.debug(f"同步URL: {full_url}")
                if i < retry - 1:
                    time.sleep(2)  # 重试间隔2秒
        raise RuntimeError(f"{'合约' if self.is_futures else '现货'}时间同步失败，请检查网络连接或API URL是否正确")

    def get_timestamp(self) -> int:
        """获取带偏移量的时间戳（毫秒，确保整数）"""
        return int((time.time() + self.time_offset) * 1000)

    def sign_request(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """修复签名生成逻辑（严格遵循Binance要求）"""
        # 1. 添加时间戳（必须是最后一个添加的参数？不，排序后不影响）
        params['timestamp'] = self.get_timestamp()

        # 2. 按参数名ASCII升序排序（Binance强制要求）
        sorted_params = sorted(params.items(), key=lambda x: x[0])

        # 3. URL编码（使用RFC 3986标准，处理特殊字符）
        query_string = '&'.join([f"{quote(k, safe='')}={quote(str(v), safe='')}" for k, v in sorted_params])

        # 4. 生成HMAC-SHA256签名
        signature = hmac.new(
            self.api_secret.encode('utf-8'),
            query_string.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()

        # 5. 打印调试日志（方便排查签名问题）
        logger.debug(f"签名前的query_string: {query_string}")
        logger.debug(f"生成的签名: {signature[:10]}...")  # 只打印前10位，避免泄露

        params['signature'] = signature
        return params

    def handle_response(self, response: requests.Response, url: str = "") -> Dict[str, Any]:
        """增强响应处理，打印详细错误信息"""
        try:
            response.raise_for_status()
            return response.json()
        except requests.exceptions.HTTPError as e:
            error_msg = f"HTTP错误 {response.status_code}（URL: {url}）: "
            try:
                error_data = response.json()
                error_msg += f"代码: {error_data.get('code')}, 描述: {error_data.get('msg')}"

                # 针对-1022错误添加排查提示
                if error_data.get('code') == -1022:
                    error_msg += "\n排查建议："
                    error_msg += "\n1. 检查API_KEY和API_SECRET是否正确（无空格、无多余字符）"
                    error_msg += "\n2. 确认测试网/主网与密钥匹配（测试网密钥不能用于主网）"
                    error_msg += "\n3. 检查本地时间是否准确（时间偏差>5秒会导致签名失效）"
                    error_msg += "\n4. 确认密钥未被禁用或过期"
            except:
                error_msg += response.text
            logger.error(error_msg)
            raise Exception(error_msg) from e
        except Exception as e:
            logger.error(f"响应处理失败（URL: {url}）: {e}")
            raise


# 现货客户端（修复获取余额、挂单的参数问题）
class SpotClient(BinanceBaseClient):
    def __init__(self):
        super().__init__(is_futures=False)

    def get_server_time(self) -> Dict[str, Any]:
        response = self.session.get(f"{self.base_url}/api/v3/time", timeout=10)
        return self.handle_response(response, f"{self.base_url}/api/v3/time")

    def get_account_info(self) -> Dict[str, Any]:
        """获取账户信息（需要签名）"""
        params = self.sign_request({})
        response = self.session.get(
            f"{self.base_url}/api/v3/account",
            params=params,
            timeout=10
        )
        return self.handle_response(response, f"{self.base_url}/api/v3/account")

    def get_balance(self) -> Dict[str, Any]:
        """修复获取余额逻辑（确保签名正确）"""
        try:
            params = self.sign_request({})
            response = self.session.get(
                f"{self.base_url}/api/v3/account",
                params=params,
                timeout=10
            )
            data = self.handle_response(response, f"{self.base_url}/api/v3/account")
            return {'balances': data.get('balances', [])}
        except Exception as e:
            logger.error(f"获取余额失败: {e}")
            return {'balances': []}  # 返回空列表，避免程序崩溃

    def get_listen_key(self) -> Dict[str, Any]:
        logger.info("正在获取listenKey...")
        try:
            response = self.session.post(f"{self.base_url}/api/v3/userDataStream", timeout=10)
            return self.handle_response(response, f"{self.base_url}/api/v3/userDataStream")
        except Exception as e:
            logger.error(f"获取listenKey失败: {e}")
            raise

    def keep_alive_listen_key(self, listen_key: str) -> Dict[str, Any]:
        response = self.session.put(
            f"{self.base_url}/api/v3/userDataStream",
            params={'listenKey': listen_key},
            timeout=10
        )
        return self.handle_response(response, f"{self.base_url}/api/v3/userDataStream")

    def close_listen_key(self, listen_key: str) -> Dict[str, Any]:
        response = self.session.delete(
            f"{self.base_url}/api/v3/userDataStream",
            params={'listenKey': listen_key},
            timeout=10
        )
        return self.handle_response(response, f"{self.base_url}/api/v3/userDataStream")

    def create_market_order(self, symbol: str, side: str, quantity: float) -> Dict[str, Any]:
        params = self.sign_request({
            'symbol': symbol.upper(),
            'side': side.upper(),
            'type': 'MARKET',
            'quantity': round(quantity, 8)  # 限制小数位数，避免格式错误
        })
        response = self.session.post(
            f"{self.base_url}/api/v3/order",
            params=params,
            timeout=10
        )
        return self.handle_response(response, f"{self.base_url}/api/v3/order")

    def create_limit_order(self, symbol: str, side: str, quantity: float, price: float) -> Dict[str, Any]:
        params = self.sign_request({
            'symbol': symbol.upper(),
            'side': side.upper(),
            'type': 'LIMIT',
            'timeInForce': 'GTC',
            'quantity': round(quantity, 8),
            'price': round(price, 8)
        })
        response = self.session.post(
            f"{self.base_url}/api/v3/order",
            params=params,
            timeout=10
        )
        return self.handle_response(response, f"{self.base_url}/api/v3/order")

    # SpotClient 类中的 get_open_orders 方法
    def get_open_orders(self, symbol: str = None) -> List[Dict[str, Any]]:
        """修复获取挂单逻辑（参数正确传递）"""
        try:
            # 1. 先构建参数字典
            params = {}
            if symbol:
                params['symbol'] = symbol.upper()

            # 2. 再对完整的参数字典进行签名
            signed_params = self.sign_request(params)

            response = self.session.get(
                f"{self.base_url}/api/v3/openOrders",
                params=signed_params,  # <--- 使用签名后的参数
                timeout=10
            )
            return self.handle_response(response, f"{self.base_url}/api/v3/openOrders")
        except Exception as e:
            logger.error(f"获取挂单失败: {e}")
            return []

    def cancel_order(self, symbol: str, order_id: str = None, client_order_id: str = None) -> Dict[str, Any]:
        params = self.sign_request({'symbol': symbol.upper()})
        if order_id:
            params['orderId'] = order_id
        if client_order_id:
            params['origClientOrderId'] = client_order_id
        response = self.session.delete(
            f"{self.base_url}/api/v3/order",
            params=params,
            timeout=10
        )
        return self.handle_response(response, f"{self.base_url}/api/v3/order")

    def get_recent_price(self, symbol: str) -> float:
        try:
            response = self.session.get(
                f"{self.base_url}/api/v3/ticker/price",
                params={'symbol': symbol.upper()},
                timeout=10
            )
            data = self.handle_response(response, f"{self.base_url}/api/v3/ticker/price")
            return float(data.get('price', 0.0))
        except Exception as e:
            logger.error(f"REST API获取{symbol}价格失败: {e}")
            return 0.0

    def get_klines(self, symbol: str, interval: str = KLINE_INTERVAL, limit: int = KLINE_LIMIT) -> List[List[Any]]:
        try:
            params = {
                'symbol': symbol.upper(),
                'interval': interval,
                'limit': limit
            }
            response = self.session.get(
                f"{self.base_url}/api/v3/klines",
                params=params,
                timeout=10
            )
            klines = self.handle_response(response, f"{self.base_url}/api/v3/klines")
            # 转换价格为float类型
            for kline in klines:
                kline[1] = float(kline[1])  # 开盘价
                kline[2] = float(kline[2])  # 最高价
                kline[3] = float(kline[3])  # 最低价
                kline[4] = float(kline[4])  # 收盘价
            return klines
        except Exception as e:
            logger.error(f"获取{symbol} {interval} K线失败: {e}")
            return []

    def get_exchange_info(self) -> Dict[str, Any]:
        """新增：获取交易对信息（用于验证最小交易单位）"""
        try:
            response = self.session.get(f"{self.base_url}/api/v3/exchangeInfo", timeout=10)
            return self.handle_response(response, f"{self.base_url}/api/v3/exchangeInfo")
        except Exception as e:
            logger.error(f"获取交易对信息失败: {e}")
            return {}


# 合约客户端（保持不变，按需使用）
class FuturesClient(BinanceBaseClient):
    def __init__(self):
        super().__init__(is_futures=True)

    def get_balance(self) -> Dict[str, Any]:
        params = self.sign_request({})
        response = self.session.get(f"{self.base_url}/fapi/v1/balance", params=params, timeout=10)
        return self.handle_response(response, f"{self.base_url}/fapi/v1/balance")

    def create_market_order(self, symbol: str, side: str, quantity: float) -> Dict[str, Any]:
        params = self.sign_request({
            'symbol': symbol.upper(),
            'side': side.upper(),
            'type': 'MARKET',
            'quantity': round(quantity, 8)
        })
        response = self.session.post(f"{self.base_url}/fapi/v1/order", params=params, timeout=10)
        return self.handle_response(response, f"{self.base_url}/fapi/v1/order")

    def create_limit_order(self, symbol: str, side: str, quantity: float, price: float) -> Dict[str, Any]:
        params = self.sign_request({
            'symbol': symbol.upper(),
            'side': side.upper(),
            'type': 'LIMIT',
            'timeInForce': 'GTC',
            'quantity': round(quantity, 8),
            'price': round(price, 8)
        })
        response = self.session.post(f"{self.base_url}/fapi/v1/order", params=params, timeout=10)
        return self.handle_response(response, f"{self.base_url}/fapi/v1/order")

    def get_open_orders(self, symbol: str = None) -> List[Dict[str, Any]]:
        params = self.sign_request({})
        if symbol:
            params['symbol'] = symbol.upper()
        response = self.session.get(f"{self.base_url}/fapi/v1/openOrders", params=params, timeout=10)
        return self.handle_response(response, f"{self.base_url}/fapi/v1/openOrders")

    def cancel_order(self, symbol: str, order_id: str = None, client_order_id: str = None) -> Dict[str, Any]:
        params = self.sign_request({'symbol': symbol.upper()})
        if order_id:
            params['orderId'] = order_id
        if client_order_id:
            params['origClientOrderId'] = client_order_id
        response = self.session.delete(f"{self.base_url}/fapi/v1/order", params=params, timeout=10)
        return self.handle_response(response, f"{self.base_url}/fapi/v1/order")

    def get_recent_price(self, symbol: str) -> float:
        try:
            response = self.session.get(f"{self.base_url}/fapi/v1/ticker/price", params={'symbol': symbol.upper()},
                                        timeout=10)
            data = self.handle_response(response, f"{self.base_url}/fapi/v1/ticker/price")
            return float(data.get('price', 0.0))
        except Exception as e:
            logger.error(f"REST API获取{symbol}合约价格失败: {e}")
            return 0.0


# WebSocket价格订阅管理器（保持不变）
class PriceWebSocketManager:
    def __init__(self, spot_client: SpotClient, futures_client: FuturesClient):
        self.spot_client = spot_client
        self.futures_client = futures_client
        self.testnet = config.TESTNET

        self.spot_ws_url = config.TESTNET_SPOT_WS_URL if self.testnet else config.SPOT_WS_URL
        self.futures_ws_url = config.TESTNET_FUTURES_WS_URL if self.testnet else config.FUTURES_WS_URL

        self.spot_price_cache: Dict[str, Dict[str, Any]] = {}
        self.futures_price_cache: Dict[str, Dict[str, Any]] = {}
        self.cache_lock = threading.Lock()

        self.subscribed_spot_symbols = set()
        self.subscribed_futures_symbols = set()

        self.is_running = False
        self.loop = None
        self.thread = None

    def start(self):
        if not self.is_running:
            self.is_running = True
            self.thread = threading.Thread(target=self._run_event_loop, daemon=True)
            self.thread.start()
            logger.info("价格WebSocket管理器已启动")

    def stop(self):
        self.is_running = False
        if self.loop and self.loop.is_running():
            self.loop.call_soon_threadsafe(self.loop.stop)
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=10)
        logger.info("价格WebSocket管理器已停止")

    def _run_event_loop(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)

        tasks = [
            self._spot_ws_connection(),
            self._futures_ws_connection()
        ]

        try:
            self.loop.run_until_complete(asyncio.gather(*tasks))
        except Exception as e:
            logger.error(f"WebSocket事件循环异常: {e}")
        finally:
            self.loop.close()

    async def _spot_ws_connection(self):
        while self.is_running:
            websocket = None
            try:
                websocket = await websockets.connect(
                    self.spot_ws_url,
                    ping_interval=config.WEBSOCKET_PING_INTERVAL,
                    ping_timeout=config.WEBSOCKET_PING_TIMEOUT
                )
                logger.info(f"现货WebSocket已连接: {self.spot_ws_url}")

                if self.subscribed_spot_symbols:
                    await self._subscribe_symbols(websocket, self.subscribed_spot_symbols, 'spot')

                async for message in websocket:
                    if not self.is_running:
                        break
                    self._handle_ws_message(message, 'spot')

            except websockets.exceptions.ConnectionClosedError as e:
                logger.warning(f"现货WebSocket连接关闭: {e}")
            except websockets.exceptions.ConnectionFailed as e:
                logger.error(f"现货WebSocket连接失败: {e}")
            except Exception as e:
                logger.error(f"现货WebSocket异常: {e}", exc_info=True)
            finally:
                if websocket:
                    await websocket.close()
                    logger.info("现货WebSocket已断开")

                if self.is_running:
                    logger.info(f"{config.WEBSOCKET_RECONNECT_INTERVAL}秒后尝试重连现货WebSocket...")
                    await asyncio.sleep(config.WEBSOCKET_RECONNECT_INTERVAL)

    async def _futures_ws_connection(self):
        while self.is_running:
            websocket = None
            try:
                websocket = await websockets.connect(
                    self.futures_ws_url,
                    ping_interval=config.WEBSOCKET_PING_INTERVAL,
                    ping_timeout=config.WEBSOCKET_PING_TIMEOUT
                )
                logger.info(f"合约WebSocket已连接: {self.futures_ws_url}")

                if self.subscribed_futures_symbols:
                    await self._subscribe_symbols(websocket, self.subscribed_futures_symbols, 'futures')

                async for message in websocket:
                    if not self.is_running:
                        break
                    self._handle_ws_message(message, 'futures')

            except websockets.exceptions.ConnectionClosedError as e:
                logger.warning(f"合约WebSocket连接关闭: {e}")
            except websockets.exceptions.ConnectionFailed as e:
                logger.error(f"合约WebSocket连接失败: {e}")
            except Exception as e:
                logger.error(f"合约WebSocket异常: {e}", exc_info=True)
            finally:
                if websocket:
                    await websocket.close()
                    logger.info("合约WebSocket已断开")

                if self.is_running:
                    logger.info(f"{config.WEBSOCKET_RECONNECT_INTERVAL}秒后尝试重连合约WebSocket...")
                    await asyncio.sleep(config.WEBSOCKET_RECONNECT_INTERVAL)

    async def _subscribe_symbols(self, websocket, symbols: set, market_type: str):
        streams = [f"{symbol.lower()}@ticker" for symbol in symbols]
        subscribe_msg = {
            "method": "SUBSCRIBE",
            "params": streams,
            "id": int(time.time())
        }
        await websocket.send(json.dumps(subscribe_msg))
        logger.info(f"{market_type} WebSocket已订阅: {', '.join(symbols)}")

    def _handle_ws_message(self, message: str, market_type: str):
        try:
            data = json.loads(message)
            event_type = data.get('e')

            if event_type == '24hrTicker':
                symbol = data.get('s')
                current_price = float(data.get('c', 0.0))
                timestamp = int(time.time())

                if symbol and current_price > 0:
                    with self.cache_lock:
                        if market_type == 'spot':
                            self.spot_price_cache[symbol] = {
                                'price': current_price,
                                'timestamp': timestamp
                            }
                        else:
                            self.futures_price_cache[symbol] = {
                                'price': current_price,
                                'timestamp': timestamp
                            }
        except json.JSONDecodeError:
            logger.error(f"WebSocket消息解析失败: {message}")
        except Exception as e:
            logger.error(f"处理WebSocket消息异常: {e}", exc_info=True)

    def subscribe_symbol(self, symbol: str, market_type: str = 'spot'):
        symbol = symbol.upper()
        with self.cache_lock:
            if market_type == 'spot':
                self.subscribed_spot_symbols.add(symbol)
            else:
                self.subscribed_futures_symbols.add(symbol)

        if self.loop and self.loop.is_running():
            if market_type == 'spot':
                self.loop.call_soon_threadsafe(self._re_subscribe_spot)
            else:
                self.loop.call_soon_threadsafe(self._re_subscribe_futures)

        logger.info(f"已订阅{market_type}价格: {symbol}")

    async def _re_subscribe_spot(self):
        pass

    async def _re_subscribe_futures(self):
        pass

    def get_cached_price(self, symbol: str, market_type: str = 'spot') -> Optional[float]:
        symbol = symbol.upper()
        current_time = int(time.time())

        with self.cache_lock:
            if market_type == 'spot':
                cache_data = self.spot_price_cache.get(symbol)
            else:
                cache_data = self.futures_price_cache.get(symbol)

            if cache_data:
                if current_time - cache_data['timestamp'] < config.PRICE_CACHE_EXPIRE:
                    return cache_data['price']
                else:
                    logger.warning(f"{market_type}价格缓存过期: {symbol}（{current_time - cache_data['timestamp']}秒）")

        return None


# 用户数据流WebSocket管理器（处理订单、余额更新事件）
class UserDataWebSocketManager:
    def __init__(self, spot_client: SpotClient):
        self.spot_client = spot_client
        self.testnet = config.TESTNET
        self.listen_key = None

        # 主网/测试网用户数据流URL
        if self.testnet:
            self.ws_url = config.TESTNET_USER_DATA_WS_URL
        else:
            self.ws_url = config.USER_DATA_WS_URL

        self.is_running = False
        self.loop = None
        self.thread = None
        self.handlers = []  # 注册的用户数据处理器

    def start(self, listen_key: str):
        if not self.is_running:
            self.listen_key = listen_key
            self.is_running = True
            self.thread = threading.Thread(target=self._run_event_loop, daemon=True)
            self.thread.start()
            logger.info(f"用户数据流WebSocket管理器已启动，URL: {self.ws_url}/{self.listen_key[:10]}...")

    def stop(self):
        self.is_running = False
        if self.loop and self.loop.is_running():
            self.loop.call_soon_threadsafe(self.loop.stop)
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=10)
        logger.info("用户数据流WebSocket管理器已停止")

    def register_handler(self, handler):
        """注册用户数据处理器（处理订单、余额更新）"""
        if handler not in self.handlers:
            self.handlers.append(handler)
            logger.info("已注册用户数据处理器")

    def _run_event_loop(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self.loop.run_until_complete(self._user_data_ws_connection())

    async def _user_data_ws_connection(self):
        while self.is_running and self.listen_key:
            websocket = None
            try:
                # 连接用户数据流WebSocket（URL格式：wss://.../ws/{listen_key}）
                full_url = f"{self.ws_url}/{self.listen_key}"
                websocket = await websockets.connect(
                    full_url,
                    ping_interval=config.WEBSOCKET_PING_INTERVAL,
                    ping_timeout=config.WEBSOCKET_PING_TIMEOUT
                )
                logger.info(f"用户数据流WebSocket已连接: {full_url[:-20]}...")  # 隐藏部分listen_key

                async for message in websocket:
                    if not self.is_running:
                        break
                    self._handle_ws_message(message)

            except websockets.exceptions.ConnectionClosedError as e:
                logger.warning(f"用户数据流WebSocket连接关闭: {e}")
            except websockets.exceptions.ConnectionFailed as e:
                logger.error(f"用户数据流WebSocket连接失败: {e}")
            except Exception as e:
                logger.error(f"用户数据流WebSocket异常: {e}", exc_info=True)
            finally:
                if websocket:
                    await websocket.close()
                    logger.info("用户数据流WebSocket已断开")

                if self.is_running:
                    logger.info(f"{config.WEBSOCKET_RECONNECT_INTERVAL}秒后尝试重连用户数据流WebSocket...")
                    await asyncio.sleep(config.WEBSOCKET_RECONNECT_INTERVAL)

    def _handle_ws_message(self, message: str):
        """解析用户数据流消息，分发给注册的处理器"""
        try:
            data = json.loads(message)
            logger.debug(f"收到用户数据流消息: {json.dumps(data, indent=2)}")  # 调试用

            # 遍历所有处理器，分发消息
            for handler in self.handlers:
                handler(data)
        except json.JSONDecodeError:
            logger.error(f"用户数据流消息解析失败: {message}")
        except Exception as e:
            logger.error(f"处理用户数据流消息异常: {e}", exc_info=True)

# 交易管理器（保持不变）
class AdvancedTradingManager:
    def __init__(self, spot_client: SpotClient, futures_client: FuturesClient):
        self.spot_client = spot_client
        self.futures_client = futures_client
        self.is_monitoring = False
        self.stop_loss_orders = {}
        self.take_profit_orders = {}
        self.subscribed_symbols = set()
        self.user_data_handlers = []
        self.price_ws_manager = PriceWebSocketManager(spot_client, futures_client)
        # 新增：用户数据流WebSocket管理器
        self.user_data_ws_manager = UserDataWebSocketManager(spot_client)

    def start_monitoring(self):
        self.is_monitoring = True
        self.price_ws_manager.start()
        logger.info("市场监控已启动")

    def stop_monitoring(self):
        self.is_monitoring = False
        self.price_ws_manager.stop()
        self.user_data_ws_manager.stop()  # 停止用户数据流
        logger.info("停止监控市场行情")

    def subscribe_user_data(self, listen_key: str, handler):
        self.user_data_handlers.append(handler)
        self.user_data_ws_manager.register_handler(handler)  # 注册到用户数据流管理器
        self.user_data_ws_manager.start(listen_key)  # 启动用户数据流WebSocket
        logger.info("已注册用户数据处理器")

    def get_current_price(self, symbol: str, market_type: str = 'spot') -> float:
        symbol = symbol.upper()
        logger.debug(f"获取{market_type}价格: {symbol}")

        try:
            cached_price = self.price_ws_manager.get_cached_price(symbol, market_type)
            if cached_price:
                return cached_price

            self.price_ws_manager.subscribe_symbol(symbol, market_type)
            logger.info(f"首次获取{symbol}价格，已自动订阅WebSocket")

            if market_type == 'spot':
                rest_price = self.spot_client.get_recent_price(symbol)
            else:
                rest_price = self.futures_client.get_recent_price(symbol)

            if rest_price > 0:
                logger.info(f"REST API获取{market_type}价格: {symbol} = {rest_price:.2f} USDT")
                return rest_price
            else:
                logger.error(f"WebSocket和REST API均无法获取{symbol}价格")
                return 0.0

        except Exception as e:
            logger.error(f"获取{market_type}价格失败: {symbol} - {e}", exc_info=True)
            return 0.0

    def add_stop_loss_order(self, symbol: str, side: str, quantity: float,
                            stop_price: float, market_type: str = 'spot') -> str:
        order_id = f"SL-{symbol}-{int(time.time())}"
        self.stop_loss_orders[order_id] = {
            'symbol': symbol,
            'side': side,
            'quantity': quantity,
            'stop_price': stop_price,
            'market_type': market_type,
            'created_at': time.time()
        }
        return order_id

    def add_take_profit_order(self, symbol: str, side: str, quantity: float,
                              take_profit_price: float, market_type: str = 'spot') -> str:
        order_id = f"TP-{symbol}-{int(time.time())}"
        self.take_profit_orders[order_id] = {
            'symbol': symbol,
            'side': side,
            'quantity': quantity,
            'take_profit_price': take_profit_price,
            'market_type': market_type,
            'created_at': time.time()
        }
        return order_id

    def get_subscribed_symbols(self) -> List[str]:
        return list(self.subscribed_symbols)


@dataclass
class TradingConfig:
    symbols: List[str] = None
    market_type: str = config.DEFAULT_MARKET_TYPE
    enable_stop_loss: bool = config.DEFAULT_ENABLE_STOP_LOSS
    enable_take_profit: bool = config.DEFAULT_ENABLE_TAKE_PROFIT
    stop_loss_percent: float = config.DEFAULT_STOP_LOSS_PERCENT
    take_profit_percent: float = config.DEFAULT_TAKE_PROFIT_PERCENT
    check_interval: int = config.DEFAULT_CHECK_INTERVAL


class BinanceTradingApp:
    """交易应用主类（修复余额获取和持仓加载）"""

    def __init__(self, trading_config: TradingConfig = None):
        self.trading_config = trading_config or TradingConfig(
            symbols=config.DEFAULT_SYMBOLS,
            market_type=config.DEFAULT_MARKET_TYPE,
            enable_stop_loss=config.DEFAULT_ENABLE_STOP_LOSS,
            enable_take_profit=config.DEFAULT_ENABLE_TAKE_PROFIT,
            stop_loss_percent=config.DEFAULT_STOP_LOSS_PERCENT,
            take_profit_percent=config.DEFAULT_TAKE_PROFIT_PERCENT,
            check_interval=config.DEFAULT_CHECK_INTERVAL
        )

        # 初始化前先检查配置
        self._pre_check_config()

        # 初始化客户端（会自动检查密钥和时间同步）
        try:
            self.spot_client = SpotClient()
            # 优化：如果市场类型是现货，不需要初始化合约客户端（避免不必要的时间同步）
            self.futures_client = FuturesClient() if self.trading_config.market_type == 'futures' else None
        except Exception as e:
            logger.error(f"客户端初始化失败: {e}")
            raise

        self.trading_manager = AdvancedTradingManager(self.spot_client, self.futures_client)

        self.listen_key = None
        self.keep_alive_thread = None
        self.is_running = False

        self.active_orders = {}
        self.portfolio_value = 0.0

        # 策略状态管理
        self.positions: Dict[str, Dict[str, Any]] = {}
        self.position_lock = threading.Lock()
        self.last_strategy_check_time = 0

        self._setup_user_data_handlers()

    def _pre_check_config(self):
        """初始化前检查配置"""
        if not self.trading_config.symbols or len(self.trading_config.symbols) == 0:
            raise ValueError("交易对列表不能为空，请在config.py中配置DEFAULT_SYMBOLS")

        if self.trading_config.market_type not in ['spot', 'futures']:
            raise ValueError("市场类型只能是'spot'或'futures'")

    def _check_api_config(self):
        """兼容旧逻辑，实际检查在BinanceBaseClient中"""
        pass

    def _setup_user_data_handlers(self):
        def handle_order_update(data):
            event_type = data.get('e')
            if event_type == 'executionReport':
                self._handle_execution_report(data)
            elif event_type == 'listStatus':
                self._handle_list_status(data)

        def handle_balance_update(data):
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
        symbol = data.get('s')
        order_id = data.get('i')
        client_order_id = data.get('c')
        status = data.get('X')
        side = data.get('S')
        executed_qty = float(data.get('l', 0))
        cummulative_quote_qty = float(data.get('Z', 0))

        logger.info(f"订单更新: {symbol} - 方向: {side} - 订单ID: {order_id} - 状态: {status}")

        if status == 'FILLED':
            logger.info(
                f"订单完全成交: {symbol} - 方向: {side} - 数量: {executed_qty} - 金额: {cummulative_quote_qty:.2f} USDT")

            with self.position_lock:
                if side == 'BUY':
                    buy_price = cummulative_quote_qty / executed_qty if executed_qty > 0 else 0.0
                    self.positions[symbol] = {
                        'buy_price': buy_price,
                        'quantity': executed_qty,
                        'buy_time': int(time.time()),
                        'status': 'holding'
                    }
                    logger.info(f"持仓更新: {symbol} - 买入价: {buy_price:.2f} USDT - 数量: {executed_qty}")
                elif side == 'SELL' and symbol in self.positions:
                    sell_price = cummulative_quote_qty / executed_qty if executed_qty > 0 else 0.0
                    buy_price = self.positions[symbol]['buy_price']
                    profit = (sell_price - buy_price) * executed_qty
                    profit_rate = (sell_price - buy_price) / buy_price * 100 if buy_price > 0 else 0.0
                    logger.info(
                        f"交易盈利: {symbol} - 买入价: {buy_price:.2f} - 卖出价: {sell_price:.2f} - 盈利: {profit:.2f} USDT ({profit_rate:.2f}%)")
                    del self.positions[symbol]

        elif status == 'PARTIALLY_FILLED':
            logger.info(
                f"订单部分成交: {symbol} - 已成交数量: {executed_qty} - 剩余数量: {float(data.get('q', 0)) - executed_qty}")

        if status in ['FILLED', 'CANCELED', 'EXPIRED', 'REJECTED']:
            self._remove_completed_order(order_id)

    def _handle_list_status(self, data: Dict[str, Any]):
        list_status_type = data.get('l')
        list_order_status = data.get('L')
        logger.info(f"订单列表状态: {list_status_type} - {list_order_status}")

    def _handle_account_position(self, data: Dict[str, Any]):
        """修复投资组合价值计算：确保价格获取成功"""
        balances = data.get('B', [])
        logger.debug(f"WebSocket收到持仓更新: {json.dumps(balances, indent=2)}")
        total_value = 0.0

        for balance in balances:
            asset = balance.get('a')
            free = float(balance.get('f', 0))
            locked = float(balance.get('l', 0))
            total = free + locked

            if total > 1e-8:
                if asset in ['USDT', 'BUSD', 'USDC']:
                    asset_price = 1.0
                    asset_value = total * asset_price
                    logger.info(f"资产 {asset} - 数量: {total:.2f} - 价值: {asset_value:.2f} USDT")
                else:
                    symbol = f"{asset}USDT"
                    # 优先从价格缓存获取，避免重复请求API
                    asset_price = self.trading_manager.price_ws_manager.get_cached_price(symbol, 'spot')
                    if not asset_price:
                        asset_price = self.trading_manager.get_current_price(symbol, 'spot')  # 兜底用REST API
                    asset_value = total * asset_price if asset_price > 0 else 0.0
                    logger.info(
                        f"资产 {asset}({symbol}) - 数量: {total:.6f} - 当前价: {asset_price:.2f} USDT - 价值: {asset_value:.2f} USDT")

                total_value += asset_value

        self.portfolio_value = round(total_value, 2)
        logger.info(f"投资组合总价值（WebSocket更新）: {self.portfolio_value:.2f} USDT")

    def _handle_balance_change(self, data: Dict[str, Any]):
        asset = data.get('a')
        balance_delta = data.get('d')
        clear_time = datetime.fromtimestamp(data.get('T') / 1000)
        logger.info(f"余额变动: {asset} - 变动量: {balance_delta} - 时间: {clear_time}")

    def _get_asset_price(self, asset: str) -> float:
        if asset in ['USDT', 'BUSD', 'USDC']:
            return 1.0
        symbol = f"{asset}USDT"
        return self.trading_manager.get_current_price(symbol, 'spot') or 0.0

    def _remove_completed_order(self, order_id: str):
        if order_id in self.active_orders:
            del self.active_orders[order_id]
            logger.info(f"移除已完成订单: {order_id}")

    def _start_listen_key_keep_alive(self):
        def keep_alive():
            while self.is_running and self.listen_key:
                try:
                    time.sleep(1500)
                    if self.is_running and self.listen_key:
                        self.spot_client.keep_alive_listen_key(self.listen_key)
                        logger.info("listenKey已刷新")
                except Exception as e:
                    logger.error(f"刷新listenKey失败: {e}")
                    try:
                        self._get_listen_key()
                    except Exception as ex:
                        logger.error(f"重新获取listenKey失败: {ex}")

        self.keep_alive_thread = threading.Thread(target=keep_alive, daemon=True)
        self.keep_alive_thread.start()

    def _get_listen_key(self):
        try:
            response = self.spot_client.get_listen_key()
            self.listen_key = response.get('listenKey')
            if self.listen_key:
                logger.info(f"获取listenKey成功: {self.listen_key[:10]}...")  # 隐藏部分字符
            else:
                logger.error("获取listenKey失败: 响应中没有listenKey")
        except Exception as e:
            logger.error(f"获取listenKey时出错: {e}")
            raise

    def initialize(self):
        logger.info("=" * 50)
        logger.info("正在初始化交易应用...")
        logger.info(f"市场类型: {self.trading_config.market_type}")
        logger.info(f"交易对: {self.trading_config.symbols}")
        logger.info(f"止损: {'开启' if self.trading_config.enable_stop_loss else '关闭'} "
                    f"({self.trading_config.stop_loss_percent}%)")
        logger.info(f"止盈: {'开启' if self.trading_config.enable_take_profit else '关闭'} "
                    f"({self.trading_config.take_profit_percent}%)")
        logger.info(f"检查间隔: {self.trading_config.check_interval}秒")
        logger.info("=" * 50)

        try:
            # 测试API连接（获取服务器时间）
            server_time = self.spot_client.get_server_time()
            logger.info(f"服务器时间: {datetime.fromtimestamp(server_time['serverTime'] / 1000)}")

            # 获取账户信息
            account_info = self.spot_client.get_account_info()
            logger.info("账户信息获取成功")
            logger.info(f"账户状态: {'正常' if account_info.get('canTrade', True) else '限制交易'}")

            # 获取listenKey
            self._get_listen_key()

            # 启动listenKey保活
            self._start_listen_key_keep_alive()

            # 加载当前持仓
            self._load_current_positions()

            # 打印初始USDT余额
            usdt_balance = self.get_usdt_balance()
            logger.info(f"初始USDT可用余额: {usdt_balance:.2f}")

            logger.info("交易应用初始化完成")
            return True

        except Exception as e:
            logger.error(f"初始化失败: {e}")
            return False

    def _load_current_positions(self):
        """修复持仓加载逻辑：使用REST API完整字段名"""
        try:
            logger.info("正在加载当前持仓...")
            balance_data = self.spot_client.get_balance()
            balances = balance_data.get('balances', [])
            logger.debug(f"REST API返回的所有资产余额: {json.dumps(balances, indent=2)}")  # 调试用

            with self.position_lock:
                for balance in balances:
                    # 修复：使用REST API的完整字段名（asset/free/locked）
                    asset = balance.get('asset')
                    free = float(balance.get('free', 0))
                    locked = float(balance.get('locked', 0))
                    total = free + locked

                    # 排除稳定币，只处理其他资产
                    if asset not in ['USDT', 'BUSD', 'USDC'] and total > 1e-8:
                        symbol = f"{asset}USDT"  # 构造交易对（如AVAX→AVAXUSDT）
                        current_price = self.trading_manager.get_current_price(symbol, 'spot')

                        if current_price > 0:
                            self.positions[symbol] = {
                                'buy_price': current_price,
                                'quantity': total,
                                'buy_time': int(time.time()),
                                'status': 'holding'
                            }
                            logger.info(
                                f"加载持仓: {symbol} - 可用: {free:.6f} - 锁定: {locked:.6f} - 总数量: {total:.6f} - 当前价: {current_price:.2f} USDT")
                        else:
                            logger.warning(f"无法获取 {symbol} 的当前价格，跳过该持仓")

                logger.info(f"当前总持仓数: {len(self.positions)}")
        except Exception as e:
            logger.error(f"加载持仓失败: {e}", exc_info=True)

    def start(self):
        if not self.initialize():
            logger.error("初始化失败，无法启动应用")
            return False

        self.is_running = True

        try:
            self.trading_manager.start_monitoring()
            logger.info("市场监控已启动")

            if self.listen_key:
                for handler in self.user_data_handlers.values():
                    self.trading_manager.subscribe_user_data(self.listen_key, handler)
                logger.info("用户数据流订阅已启动")

            if self.trading_config.symbols:
                for symbol in self.trading_config.symbols:
                    self.trading_manager.subscribed_symbols.add(symbol)
                    self.trading_manager.price_ws_manager.subscribe_symbol(symbol, self.trading_config.market_type)
                    logger.info(f"已订阅{self.trading_config.market_type}价格: {symbol}")
                logger.info(f"共订阅 {len(self.trading_config.symbols)} 个交易对")

            logger.info("Binance交易应用已成功启动")
            return True

        except Exception as e:
            logger.error(f"启动应用失败: {e}")
            self.stop()
            return False

    def stop(self):
        self.is_running = False
        logger.info("正在停止交易应用...")

        try:
            self.trading_manager.stop_monitoring()

            if self.listen_key:
                try:
                    self.spot_client.close_listen_key(self.listen_key)
                    logger.info("listenKey已关闭")
                except Exception as e:
                    logger.warning(f"关闭listenKey失败: {e}")

            if self.keep_alive_thread and self.keep_alive_thread.is_alive():
                self.keep_alive_thread.join(timeout=5)

            logger.info("交易应用已安全停止")

        except Exception as e:
            logger.error(f"停止应用时出错: {e}")

    def get_account_balance(self, market_type: str = 'spot') -> Dict[str, Any]:
        try:
            if market_type == 'spot':
                return self.spot_client.get_balance()
            else:
                return self.futures_client.get_balance() if self.futures_client else {}
        except Exception as e:
            logger.error(f"获取余额失败: {e}")
            return {}

    def get_usdt_balance(self) -> float:
        """修复USDT余额获取：使用REST API完整字段名"""
        try:
            balance_data = self.spot_client.get_balance()
            balances = balance_data.get('balances', [])
            logger.debug(f"REST API返回的所有资产余额: {json.dumps(balances, indent=2)}")  # 调试用

            for balance in balances:
                # 修复：使用REST API的完整字段名（asset/free/locked）
                asset = balance.get('asset')
                if asset == 'USDT':
                    free_balance = float(balance.get('free', 0))
                    locked_balance = float(balance.get('locked', 0))
                    logger.info(f"USDT余额 - 可用: {free_balance:.2f} USDT, 锁定: {locked_balance:.2f} USDT")
                    return free_balance  # 返回可用余额（用于交易）

            logger.warning("未在REST API返回的余额中找到USDT资产")
            return 0.0
        except Exception as e:
            logger.error(f"获取USDT余额失败: {e}", exc_info=True)
            return 0.0

    def place_spot_order(self, symbol: str, side: str, order_type: str,
                         quantity: float, price: float = None) -> Dict[str, Any]:
        try:
            if side.upper() == 'BUY':
                usdt_balance = self.get_usdt_balance()
                current_price = self.trading_manager.get_current_price(symbol, 'spot')
                required_usdt = quantity * current_price * 1.001  # 1.001包含手续费缓冲
                if required_usdt > usdt_balance:
                    raise ValueError(f"USDT余额不足: 可用 {usdt_balance:.2f} - 需要 {required_usdt:.2f}（含手续费）")

            if order_type.upper() == 'MARKET':
                order = self.spot_client.create_market_order(symbol, side, quantity)
            elif order_type.upper() == 'LIMIT':
                if not price:
                    raise ValueError("限价订单必须指定价格")
                order = self.spot_client.create_limit_order(symbol, side, quantity, price)
            else:
                raise ValueError(f"不支持的订单类型: {order_type}")

            if 'orderId' in order:
                self.active_orders[order['orderId']] = order

            logger.info(f"现货订单已提交: {symbol} {side} {order_type} - 订单ID: {order.get('orderId')}")
            return order

        except Exception as e:
            logger.error(f"下单失败: {e}")
            return {}

    def place_futures_order(self, symbol: str, side: str, order_type: str,
                            quantity: float, price: float = None) -> Dict[str, Any]:
        try:
            if not self.futures_client:
                raise RuntimeError("未初始化合约客户端，请将市场类型设置为'futures'")

            if order_type.upper() == 'MARKET':
                order = self.futures_client.create_market_order(symbol, side, quantity)
            elif order_type.upper() == 'LIMIT':
                if not price:
                    raise ValueError("限价订单必须指定价格")
                order = self.futures_client.create_limit_order(symbol, side, quantity, price)
            else:
                raise ValueError(f"不支持的订单类型: {order_type}")

            if 'orderId' in order:
                self.active_orders[order['orderId']] = order

            logger.info(f"合约订单已提交: {symbol} {side} {order_type} - 订单ID: {order.get('orderId')}")
            return order

        except Exception as e:
            logger.error(f"下单失败: {e}")
            return {}

    def add_stop_loss(self, symbol: str, side: str, quantity: float,
                      stop_price: float = None, stop_percent: float = None,
                      market_type: str = 'spot') -> str:
        try:
            if stop_percent and not stop_price:
                current_price = self.trading_manager.get_current_price(symbol, market_type)
                if current_price <= 0:
                    raise ValueError(f"无法获取 {symbol} 的当前价格")

                if side.upper() == 'BUY':
                    stop_price = current_price * (1 + stop_percent / 100)
                else:
                    stop_price = current_price * (1 - stop_percent / 100)

            if not stop_price:
                raise ValueError("必须指定止损价格或止损百分比")

            order_id = self.trading_manager.add_stop_loss_order(
                symbol, side, quantity, stop_price, market_type=market_type
            )

            logger.info(f"止损单已添加: {symbol} {side} {quantity} @ {stop_price:.2f}")
            return order_id

        except Exception as e:
            logger.error(f"添加止损单失败: {e}")
            return ""

    def add_take_profit(self, symbol: str, side: str, quantity: float,
                        take_profit_price: float = None, take_profit_percent: float = None,
                        market_type: str = 'spot') -> str:
        try:
            if take_profit_percent and not take_profit_price:
                current_price = self.trading_manager.get_current_price(symbol, market_type)
                if current_price <= 0:
                    raise ValueError(f"无法获取 {symbol} 的当前价格")

                if side.upper() == 'BUY':
                    take_profit_price = current_price * (1 - take_profit_percent / 100)
                else:
                    take_profit_price = current_price * (1 + take_profit_percent / 100)

            if not take_profit_price:
                raise ValueError("必须指定止盈价格或止盈百分比")

            order_id = self.trading_manager.add_take_profit_order(
                symbol, side, quantity, take_profit_price, market_type=market_type
            )

            logger.info(f"止盈单已添加: {symbol} {side} {quantity} @ {take_profit_price:.2f}")
            return order_id

        except Exception as e:
            logger.error(f"添加止盈单失败: {e}")
            return ""

    def get_open_orders(self, symbol: str = None, market_type: str = 'spot') -> List[Dict[str, Any]]:
        try:
            if market_type == 'spot':
                return self.spot_client.get_open_orders(symbol)
            else:
                return self.futures_client.get_open_orders(symbol) if self.futures_client else []
        except Exception as e:
            logger.error(f"获取挂单失败: {e}")
            return []

    def cancel_order(self, symbol: str, order_id: str, market_type: str = 'spot') -> bool:
        try:
            if market_type == 'spot':
                result = self.spot_client.cancel_order(symbol, order_id=order_id)
            else:
                if not self.futures_client:
                    raise RuntimeError("未初始化合约客户端")
                result = self.futures_client.cancel_order(symbol, order_id=order_id)

            success = 'orderId' in result
            if success:
                logger.info(f"订单已取消: {symbol} - {order_id}")
                self._remove_completed_order(order_id)
            else:
                logger.warning(f"取消订单失败: {symbol} - {order_id}")

            return success

        except Exception as e:
            logger.error(f"取消订单失败: {e}")
            return False

    def get_portfolio_status(self) -> Dict[str, Any]:
        return {
            "portfolio_value": round(self.portfolio_value, 2),
            "active_orders_count": len(self.active_orders),
            "stop_loss_orders_count": len(self.trading_manager.stop_loss_orders),
            "take_profit_orders_count": len(self.trading_manager.take_profit_orders),
            "subscribed_symbols": list(self.trading_manager.subscribed_symbols),
            "current_positions": list(self.positions.keys()),
            "usdt_balance": round(self.get_usdt_balance(), 2),
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

    # ==================== 策略核心方法（保持不变）====================
    def calculate_rsi(self, symbol: str) -> Optional[float]:
        try:
            klines = self.spot_client.get_klines(symbol, KLINE_INTERVAL, KLINE_LIMIT)
            if len(klines) < RSI_PERIOD + 1:
                logger.warning(f"{symbol} K线数据不足，无法计算RSI（需要{RSI_PERIOD + 1}根，当前{len(klines)}根）")
                return None

            close_prices = [kline[4] for kline in klines]
            deltas = np.diff(close_prices)

            gains = deltas.copy()
            losses = deltas.copy()
            gains[gains < 0] = 0
            losses[losses > 0] = 0
            losses = -losses

            avg_gain = np.mean(gains[-RSI_PERIOD:])
            avg_loss = np.mean(losses[-RSI_PERIOD:])

            if avg_loss == 0:
                return 100.0
            if avg_gain == 0:
                return 0.0

            rs = avg_gain / avg_loss
            rsi = 100 - (100 / (1 + rs))
            return round(rsi, 2)
        except Exception as e:
            logger.error(f"计算{symbol} RSI失败: {e}")
            return None

    def calculate_position_size(self, symbol: str) -> Optional[float]:
        try:
            usdt_balance = self.get_usdt_balance()
            if usdt_balance < 10:
                logger.warning(f"USDT余额不足（{usdt_balance:.2f}），无法下单（最小交易金额≥10USDT）")
                return None

            trade_usdt = usdt_balance * POSITION_SIZE_RATIO
            logger.debug(f"{symbol} 交易资金: {trade_usdt:.2f} USDT（可用余额: {usdt_balance:.2f}）")

            current_price = self.trading_manager.get_current_price(symbol, 'spot')
            if current_price <= 0:
                logger.error(f"{symbol} 当前价格无效: {current_price}")
                return None

            quantity = trade_usdt / current_price
            min_qty = self.get_min_trade_quantity(symbol)
            if min_qty:
                quantity = self.round_down(quantity, min_qty)

            if quantity <= 0:
                logger.warning(f"{symbol} 计算出的下单数量为0")
                return None

            return round(quantity, 8)
        except Exception as e:
            logger.error(f"计算{symbol} 仓位大小失败: {e}")
            return None

    def get_min_trade_quantity(self, symbol: str) -> Optional[float]:
        try:
            exchange_info = self.spot_client.get_exchange_info()
            for symbol_info in exchange_info.get('symbols', []):
                if symbol_info.get('symbol') == symbol.upper():
                    for filter in symbol_info.get('filters', []):
                        if filter.get('filterType') == 'LOT_SIZE':
                            min_qty = float(filter.get('minQty', 0.0001))
                            logger.debug(f"{symbol} 最小交易单位: {min_qty}")
                            return min_qty
            logger.warning(f"未找到{symbol}的最小交易单位，使用默认值0.0001")
            return 0.0001
        except Exception as e:
            logger.error(f"获取{symbol} 最小交易单位失败: {e}")
            return 0.0001

    @staticmethod
    def round_down(value: float, min_step: float) -> float:
        if min_step == 0:
            return value
        decimal_places = len(str(min_step).split('.')[-1]) if '.' in str(min_step) else 0
        return round(value - (value % min_step), decimal_places)

    def check_stop_loss_take_profit(self):
        try:
            with self.position_lock:
                for symbol, position in list(self.positions.items()):
                    buy_price = position['buy_price']
                    quantity = position['quantity']
                    current_price = self.trading_manager.get_current_price(symbol, 'spot')

                    if current_price <= 0:
                        logger.error(f"{symbol} 价格无效，跳过止损止盈检查")
                        continue

                    price_change = (current_price - buy_price) / buy_price * 100
                    logger.debug(
                        f"{symbol} 持仓检查: 买入价{buy_price:.2f} - 当前价{current_price:.2f} - 变动{price_change:.2f}%")

                    if price_change <= -STOP_LOSS_PERCENT:
                        logger.info(f"{symbol} 触发止损: 下跌{abs(price_change):.2f}%（阈值: {STOP_LOSS_PERCENT}%）")
                        self.place_spot_order(symbol, 'SELL', 'MARKET', quantity)

                    elif price_change >= TAKE_PROFIT_PERCENT:
                        logger.info(f"{symbol} 触发止盈: 上涨{price_change:.2f}%（阈值: {TAKE_PROFIT_PERCENT}%）")
                        self.place_spot_order(symbol, 'SELL', 'MARKET', quantity)
        except Exception as e:
            logger.error(f"止损止盈检查失败: {e}")

    def run_strategy(self):
        logger.info("=" * 60)
        logger.info(f"开始执行交易策略 - 时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info(f"当前持仓: {list(self.positions.keys())}")
        logger.info(f"当前USDT可用余额: {self.get_usdt_balance():.2f}")
        logger.info("=" * 60)

        try:
            self.check_stop_loss_take_profit()

            for symbol in self.trading_config.symbols:
                try:
                    with self.position_lock:
                        if symbol in self.positions:
                            logger.info(f"{symbol} 已有持仓，跳过买入检查")
                            continue

                    open_orders = self.get_open_orders(symbol, 'spot')
                    if open_orders:
                        logger.info(f"{symbol} 存在未成交订单（{len(open_orders)}个），跳过买入检查")
                        continue

                    rsi = self.calculate_rsi(symbol)
                    if rsi is None:
                        logger.warning(f"{symbol} RSI计算失败，跳过")
                        continue
                    logger.info(
                        f"{symbol} RSI({RSI_PERIOD}): {rsi}（超卖<{RSI_OVERSOLD_THRESHOLD}，超买>{RSI_OVERBOUGHT_THRESHOLD}）")

                    if rsi < RSI_OVERSOLD_THRESHOLD:
                        logger.info(f"{symbol} 满足买入条件: RSI={rsi} < {RSI_OVERSOLD_THRESHOLD}")

                        quantity = self.calculate_position_size(symbol)
                        if quantity is None:
                            logger.error(f"{symbol} 无法计算下单数量，跳过买入")
                            continue
                        logger.info(f"{symbol} 计划买入数量: {quantity}")

                        order_result = self.place_spot_order(symbol, 'BUY', 'MARKET', quantity)
                        if not order_result:
                            logger.error(f"{symbol} 买入订单提交失败")
                        else:
                            logger.info(f"{symbol} 买入订单提交成功: 订单ID={order_result.get('orderId')}")
                    else:
                        logger.info(f"{symbol} 不满足买入条件: RSI={rsi}")

                except Exception as e:
                    logger.error(f"{symbol} 策略执行失败: {e}", exc_info=True)
                    continue

        except Exception as e:
            logger.error(f"交易策略执行失败: {e}", exc_info=True)
        finally:
            logger.info("=" * 60)
            logger.info(f"策略执行完成 - 剩余持仓: {list(self.positions.keys())}")
            logger.info("=" * 60)

    def run_strategy_loop(self):
        while self.is_running:
            try:
                current_time = time.time()
                if current_time - self.last_strategy_check_time >= self.trading_config.check_interval:
                    self.run_strategy()
                    self.last_strategy_check_time = current_time
                time.sleep(1)
            except KeyboardInterrupt:
                logger.info("收到停止信号，退出策略循环")
                break
            except Exception as e:
                logger.error(f"策略循环异常: {e}", exc_info=True)
                time.sleep(10)


# 使用示例（保持不变）
def main():
    app = BinanceTradingApp()

    try:
        if app.start():
            logger.info("=" * 50)
            logger.info("交易应用启动成功，开始运行策略...")
            logger.info(f"策略检查间隔: {app.trading_config.check_interval}秒")
            logger.info("按 Ctrl+C 停止应用")
            logger.info("=" * 50)

            strategy_thread = threading.Thread(target=app.run_strategy_loop, daemon=True)
            strategy_thread.start()

            while app.is_running:
                try:
                    status = app.get_portfolio_status()
                    logger.info(f"\n【投资组合状态】{status['timestamp']}")
                    logger.info(f"总价值: {status['portfolio_value']:.2f} USDT")
                    logger.info(f"USDT余额: {status['usdt_balance']:.2f}")
                    logger.info(f"当前持仓: {status['current_positions']}")
                    logger.info(f"活跃订单数: {status['active_orders_count']}")

                    time.sleep(60)

                except KeyboardInterrupt:
                    logger.info("\n收到停止信号...")
                    break
                except Exception as e:
                    logger.error(f"主循环出错: {e}")
                    time.sleep(10)

    except Exception as e:
        logger.error(f"应用运行出错: {e}")
    finally:
        app.stop()
        logger.info("交易应用已退出")


if __name__ == "__main__":
    print("=== Binance RSI交易策略（修复版）===")
    print("=" * 30)
    print("环境检查:")
    print(f"API_KEY配置: {'是' if config.API_KEY.strip() else '否'}")
    print(f"API_SECRET配置: {'是' if config.API_SECRET.strip() else '否'}")
    print(f"测试网络: {'开启' if config.TESTNET else '关闭'}")
    print(f"默认市场类型: {config.DEFAULT_MARKET_TYPE}")
    print(f"默认交易对: {config.DEFAULT_SYMBOLS}")
    print(f"策略参数: RSI({RSI_PERIOD}) 超卖<{RSI_OVERSOLD_THRESHOLD} 超买>{RSI_OVERBOUGHT_THRESHOLD}")
    print(f"仓位比例: {POSITION_SIZE_RATIO * 100}% 止损:{STOP_LOSS_PERCENT}% 止盈:{TAKE_PROFIT_PERCENT}%")
    print("=" * 30)
    print("关键注意事项:")
    print("1. 确保API_KEY和API_SECRET无空格、无多余字符（复制时直接复制完整）")
    print("2. 测试网和主网的密钥是独立的！测试网密钥需在Binance测试网页面生成")
    print("3. 测试网地址: https://testnet.binance.vision/")
    print("4. 首次使用请先给测试网账户充值USDT（测试网免费领取）")
    print("5. 投资有风险，交易需谨慎！")
    print("=" * 30)
    print("正在启动...\n")

    # 安装依赖提示
    try:
        import numpy
    except ImportError:
        print("缺少依赖包numpy，正在安装...")
        os.system("pip install numpy")
        import numpy

    main()