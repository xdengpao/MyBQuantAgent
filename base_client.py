import hmac
import hashlib
import time
import requests
import json
from typing import Dict, Any, Optional, List
from urllib.parse import urlencode
from config import config


class BaseBinanceClient:
    """Binance API基础客户端"""

    def __init__(self, base_url: str, api_key: str = None, api_secret: str = None):
        self.base_url = base_url
        self.api_key = api_key or config.API_KEY
        self.api_secret = api_secret or config.API_SECRET
        self.session = requests.Session()
        self.session.headers.update({
            'X-MBX-APIKEY': self.api_key,
            'Content-Type': 'application/json'
        })

    def _generate_signature(self, params: Dict[str, Any]) -> str:
        """生成HMAC SHA256签名"""
        query_string = urlencode(params)
        return hmac.new(
            self.api_secret.encode('utf-8'),
            query_string.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()

    def _add_signature(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """添加签名和时间戳"""
        params['timestamp'] = int(time.time() * 1000)
        params['signature'] = self._generate_signature(params)
        return params

    def _request(self, method: str, endpoint: str, params: Dict[str, Any] = None,
                 signed: bool = False) -> Dict[str, Any]:
        """发送HTTP请求"""
        url = f"{self.base_url}{endpoint}"

        if params is None:
            params = {}

        if signed:
            params = self._add_signature(params)

        try:
            if method.upper() == 'GET':
                response = self.session.get(url, params=params, timeout=config.TIMEOUT)
            elif method.upper() == 'POST':
                response = self.session.post(url, params=params, timeout=config.TIMEOUT)
            elif method.upper() == 'PUT':
                response = self.session.put(url, params=params, timeout=config.TIMEOUT)
            elif method.upper() == 'DELETE':
                response = self.session.delete(url, params=params, timeout=config.TIMEOUT)
            else:
                raise ValueError(f"不支持的HTTP方法: {method}")

            response.raise_for_status()
            return response.json()

        except requests.exceptions.RequestException as e:
            print(f"API请求错误: {e}")
            raise

    def get_server_time(self) -> Dict[str, Any]:
        """获取服务器时间"""
        return self._request('GET', '/api/v3/time')

    def get_exchange_info(self, symbol: str = None) -> Dict[str, Any]:
        """获取交易对信息"""
        params = {}
        if symbol:
            params['symbol'] = symbol
        return self._request('GET', '/api/v3/exchangeInfo', params)