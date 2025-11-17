import os
from dataclasses import dataclass
from typing import Optional


@dataclass
class BinanceConfig:
    # API配置
    API_KEY: str = os.getenv('BINANCE_API_KEY', '')
    API_SECRET: str = os.getenv('BINANCE_API_SECRET', '')

    # 基础URL
    SPOT_BASE_URL: str = 'https://api.binance.com'
    FUTURES_BASE_URL: str = 'https://fapi.binance.com'
    TESTNET_BASE_URL: str = 'https://testnet.binance.vision'

    # WebSocket URL
    SPOT_WS_URL: str = 'wss://stream.binance.com:9443/ws'
    FUTURES_WS_URL: str = 'wss://fstream.binance.com/ws'

    # 是否使用测试网络
    USE_TESTNET: bool = False

    # 重试配置
    MAX_RETRIES: int = 3
    RETRY_DELAY: float = 1.0

    # 请求超时
    TIMEOUT: int = 10


config = BinanceConfig()