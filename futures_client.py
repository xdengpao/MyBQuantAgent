from typing import Dict, Any, List, Optional
from base_client import BaseBinanceClient
from config import config


class FuturesClient(BaseBinanceClient):
    """Binance合约交易客户端"""

    def __init__(self, api_key: str = None, api_secret: str = None):
        base_url = config.FUTURES_BASE_URL
        if config.USE_TESTNET:
            base_url = 'https://testnet.binancefuture.com'
        super().__init__(base_url, api_key, api_secret)

    def get_account_info(self) -> Dict[str, Any]:
        """获取合约账户信息"""
        return self._request('GET', '/fapi/v2/account', signed=True)

    def get_balance(self) -> List[Dict[str, Any]]:
        """获取合约账户余额"""
        account_info = self.get_account_info()
        return account_info.get('assets', [])

    def get_position_info(self, symbol: str = None) -> List[Dict[str, Any]]:
        """获取持仓信息"""
        params = {}
        if symbol:
            params['symbol'] = symbol

        return self._request('GET', '/fapi/v2/positionRisk', params, signed=True)

    def get_ticker_price(self, symbol: str = None) -> Dict[str, Any]:
        """获取最新价格"""
        params = {}
        if symbol:
            params['symbol'] = symbol
        return self._request('GET', '/fapi/v1/ticker/price', params)

    def get_klines(self, symbol: str, interval: str, limit: int = 500) -> List[List[Any]]:
        """获取K线数据"""
        params = {
            'symbol': symbol,
            'interval': interval,
            'limit': limit
        }
        return self._request('GET', '/fapi/v1/klines', params)

    def create_order(self, symbol: str, side: str, order_type: str,
                     quantity: float, position_side: str = 'BOTH',
                     price: float = None, stop_price: float = None,
                     time_in_force: str = 'GTC', reduce_only: bool = False) -> Dict[str, Any]:
        """创建合约订单"""
        params = {
            'symbol': symbol,
            'side': side.upper(),
            'type': order_type.upper(),
            'quantity': quantity,
            'positionSide': position_side,
            'reduceOnly': 'true' if reduce_only else 'false'
        }

        if price:
            params['price'] = price
        if stop_price:
            params['stopPrice'] = stop_price
        if time_in_force:
            params['timeInForce'] = time_in_force

        return self._request('POST', '/fapi/v1/order', params, signed=True)

    def create_market_order(self, symbol: str, side: str, quantity: float) -> Dict[str, Any]:
        """创建市价单"""
        return self.create_order(symbol, side, 'MARKET', quantity)

    def create_limit_order(self, symbol: str, side: str, quantity: float, price: float) -> Dict[str, Any]:
        """创建限价单"""
        return self.create_order(symbol, side, 'LIMIT', quantity, price=price)

    def create_stop_market_order(self, symbol: str, side: str, quantity: float, stop_price: float) -> Dict[str, Any]:
        """创建止损市价单"""
        return self.create_order(symbol, side, 'STOP_MARKET', quantity, stop_price=stop_price)

    def create_take_profit_market_order(self, symbol: str, side: str, quantity: float, stop_price: float) -> Dict[
        str, Any]:
        """创建止盈市价单"""
        return self.create_order(symbol, side, 'TAKE_PROFIT_MARKET', quantity, stop_price=stop_price)

    def cancel_order(self, symbol: str, order_id: int = None, orig_client_order_id: str = None) -> Dict[str, Any]:
        """取消订单"""
        params = {'symbol': symbol}
        if order_id:
            params['orderId'] = order_id
        if orig_client_order_id:
            params['origClientOrderId'] = orig_client_order_id

        return self._request('DELETE', '/fapi/v1/order', params, signed=True)

    def cancel_all_orders(self, symbol: str) -> Dict[str, Any]:
        """取消所有订单"""
        params = {'symbol': symbol}
        return self._request('DELETE', '/fapi/v1/allOpenOrders', params, signed=True)

    def get_open_orders(self, symbol: str = None) -> List[Dict[str, Any]]:
        """获取当前挂单"""
        params = {}
        if symbol:
            params['symbol'] = symbol

        return self._request('GET', '/fapi/v1/openOrders', params, signed=True)