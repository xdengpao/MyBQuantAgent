
# config.py
import os

# ==================== API 配置 ====================

# 从环境变量读取API密钥（优先），或直接在下方填写
API_KEY = 'HXqvbl2Hq2krQs4CGrdygA5sl1oFAHhiOK0Flfkj4TAqyxon918Hk8s04gLmoeQ40'
API_SECRET = 'GmiVh99ekKavPECx5sX8syDmYWCX93vEH2l9m6nTisfy191Irgvxly5pmWm9od1Ox0'

# 是否使用测试网络（True/False）
TESTNET = os.environ.get('BINANCE_TESTNET', 'False').lower() == 'False'

# ==================== 网络配置 ====================
# 时间同步偏移量（自动同步，无需手动修改）
TIME_OFFSET = 0

# WebSocket重连间隔（秒）
WEBSOCKET_RECONNECT_INTERVAL = 5

# WebSocket ping间隔（秒）- 保持连接活跃
WEBSOCKET_PING_INTERVAL = 30

# WebSocket ping超时（秒）
WEBSOCKET_PING_TIMEOUT = 60

# ==================== 缓存配置 ====================
# 价格缓存过期时间（秒）- 防止使用过期价格
PRICE_CACHE_EXPIRE = 30

# ==================== 交易默认配置 ====================
# 默认市场类型（spot/futures）
DEFAULT_MARKET_TYPE = "spot"

# 默认交易对列表
DEFAULT_SYMBOLS = ["AVAXUSDT", "ETHUSDT", "BNBUSDT"]

# 默认止损配置（开启/关闭，百分比）
DEFAULT_ENABLE_STOP_LOSS = True
DEFAULT_STOP_LOSS_PERCENT = 2.0

# 默认止盈配置（开启/关闭，百分比）
DEFAULT_ENABLE_TAKE_PROFIT = True
DEFAULT_TAKE_PROFIT_PERCENT = 5.0

# 市场监控检查间隔（秒）
DEFAULT_CHECK_INTERVAL = 20

# ==================== WebSocket URL配置（无需修改） ====================
# 现货WebSocket URL
SPOT_WS_URL = "wss://stream.binance.com:9443/ws"
TESTNET_SPOT_WS_URL = "wss://testnet.binance.vision/ws"

# 合约WebSocket URL
FUTURES_WS_URL = "wss://fstream.binance.com/ws"
TESTNET_FUTURES_WS_URL = "wss://testnet.binancefuture.com/ws"


# 主网用户数据流WebSocket URL
USER_DATA_WS_URL = "wss://stream.binance.com:9443/ws"
# 测试网用户数据流WebSocket URL（现货）
TESTNET_USER_DATA_WS_URL = "wss://testnet.binance.vision/ws"

# ==================== API基础URL（无需修改） ====================
# 现货API基础URL
SPOT_API_BASE_URL = "https://api.binance.com"
TESTNET_SPOT_API_BASE_URL = "https://testnet.binance.vision"

# 合约API基础URL
FUTURES_API_BASE_URL = "https://fapi.binance.com"
TESTNET_FUTURES_API_BASE_URL = "https://testnet.binancefuture.com"

