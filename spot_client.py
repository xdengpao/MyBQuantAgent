from typing import Dict, Any, List, Optional
from base_client import BaseBinanceClient
from config import config


class SpotClient(BaseBinanceClient):
    """Binance现货交易客户端"""

    def __init__(self, api_key: str = None, api_secret: str = None):
        base_url = config.TESTNET_BASE_URL if config.USE_TESTNET else config.SPOT_BASE_URL
        super().__init__(base_url, api_key, api_secret)

    def get_account_info(self) -> Dict[str, Any]:
        """获取账户信息"""
        return self._request('GET', '/api/v3/account', signed=True)

    def get_balance(self, asset: str = None) -> List[Dict[str, Any]]:
        """获取账户余额"""
        account_info = self.get_account_info()
        balances = account_info.get('balances', [])

        if asset:
            return [balance for balance in balances if balance['asset'] == asset]

        return balances

    def get_ticker_price(self, symbol: str = None) -> Dict[str, Any]:
        """获取最新价格"""
        params = {}
        if symbol:
            params['symbol'] = symbol
        return self._request('GET', '/api/v3/ticker/price', params)

    def get_order_book(self, symbol: str, limit: int = 100) -> Dict[str, Any]:
        """获取深度信息"""
        params = {'symbol': symbol, 'limit': limit}
        return self._request('GET', '/api/v3/depth', params)

    def get_klines(self, symbol: str, interval: str, limit: int = 500,
                   start_time: int = None, end_time: int = None) -> List[List[Any]]:
        """获取K线数据"""
        params = {
            'symbol': symbol,
            'interval': interval,
            'limit': limit
        }
        if start_time:
            params['startTime'] = start_time
        if end_time:
            params['endTime'] = end_time

        return self._request('GET', '/api/v3/klines', params)

    def create_order(self, symbol: str, side: str, order_type: str,
                     quantity: float, price: float = None,
                     stop_price: float = None, time_in_force: str = 'GTC',
                     new_client_order_id: str = None) -> Dict[str, Any]:
        """创建订单"""
        params = {
            'symbol': symbol,
            'side': side.upper(),
            'type': order_type.upper(),
            'quantity': quantity
        }

        if price:
            params['price'] = price
        if stop_price:
            params['stopPrice'] = stop_price
        if time_in_force:
            params['timeInForce'] = time_in_force
        if new_client_order_id:
            params['newClientOrderId'] = new_client_order_id

        return self._request('POST', '/api/v3/order', params, signed=True)

    def create_market_order(self, symbol: str, side: str, quantity: float) -> Dict[str, Any]:
        """创建市价单"""
        return self.create_order(symbol, side, 'MARKET', quantity)

    def create_limit_order(self, symbol: str, side: str, quantity: float, price: float) -> Dict[str, Any]:
        """创建限价单"""
        return self.create_order(symbol, side, 'LIMIT', quantity, price)

    def create_stop_loss_order(self, symbol: str, side: str, quantity: float, stop_price: float) -> Dict[str, Any]:
        """创建止损单"""
        return self.create_order(symbol, side, 'STOP_LOSS', quantity, stop_price=stop_price)

    def create_take_profit_order(self, symbol: str, side: str, quantity: float, stop_price: float) -> Dict[str, Any]:
        """创建止盈单"""
        return self.create_order(symbol, side, 'TAKE_PROFIT', quantity, stop_price=stop_price)

    def cancel_order(self, symbol: str, order_id: int = None, orig_client_order_id: str = None) -> Dict[str, Any]:
        """取消订单"""
        params = {'symbol': symbol}
        if order_id:
            params['orderId'] = order_id
        if orig_client_order_id:
            params['origClientOrderId'] = orig_client_order_id

        return self._request('DELETE', '/api/v3/order', params, signed=True)

    def get_order(self, symbol: str, order_id: int = None, orig_client_order_id: str = None) -> Dict[str, Any]:
        """查询订单"""
        params = {'symbol': symbol}
        if order_id:
            params['orderId'] = order_id
        if orig_client_order_id:
            params['origClientOrderId'] = orig_client_order_id

        return self._request('GET', '/api/v3/order', params, signed=True)

    def get_open_orders(self, symbol: str = None) -> List[Dict[str, Any]]:
        """获取当前挂单"""
        params = {}
        if symbol:
            params['symbol'] = symbol

        return self._request('GET', '/api/v3/openOrders', params, signed=True)

    def get_my_trades(self, symbol: str, limit: int = 500) -> List[Dict[str, Any]]:
        """获取账户成交历史"""
        params = {'symbol': symbol, 'limit': limit}
        return self._request('GET', '/api/v3/myTrades', params, signed=True)

    # 在 spot_client.py 的 SpotClient 类中添加以下方法

    def get_listen_key(self) -> Dict[str, Any]:
        """获取用户数据流的listenKey"""
        return self._request('POST', '/api/v3/userDataStream', signed=True)

    def keep_alive_listen_key(self, listen_key: str) -> Dict[str, Any]:
        """延长listenKey有效期"""
        params = {'listenKey': listen_key}
        return self._request('PUT', '/api/v3/userDataStream', params, signed=True)

    def close_listen_key(self, listen_key: str) -> Dict[str, Any]:
        """关闭listenKey"""
        params = {'listenKey': listen_key}
        return self._request('DELETE', '/api/v3/userDataStream', params, signed=True)