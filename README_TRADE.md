
安装必要的依赖
pip install python-binance websocket-client requests

环境设置
在Binance创建API密钥

设置环境变量或在config.py中直接配置：

python
config.API_KEY = 'your_api_key'
config.API_SECRET = 'your_api_secret'
主要功能
账户查询

python
app = BinanceTradingApp()
balance = app.get_account_balance('spot')
行情监控

python
price = app.get_current_price('BTCUSDT', 'spot')
现货交易

python
# 市价单
order = app.place_spot_order('BTCUSDT', 'BUY', 'MARKET', 0.001)

# 限价单
order = app.place_spot_order('BTCUSDT', 'BUY', 'LIMIT', 0.001, 50000)
合约交易

python
order = app.place_futures_order('BTCUSDT', 'BUY', 'MARKET', 0.01)
止损止盈

python
# 添加止损
stop_loss_id = app.add_stop_loss('BTCUSDT', 'SELL', 0.001, 45000, 'spot')

# 添加止盈
take_profit_id = app.add_take_profit('BTCUSDT', 'SELL', 0.001, 55000, 'spot')
这个完整的交易服务提供了：

✅ 账户资金和可用余额实时查询

✅ 行情数据的实时监控

✅ 现货交易和合约交易

✅ 止损和止盈订单的下单及修改

✅ WebSocket实时数据推送

✅ 错误处理和重试机制

主要优化点
1. 完整的WebSocket API支持
支持所有类型的流：归集交易、逐笔交易、K线、深度信息等

支持组合流，减少连接数

支持微秒级时间精度

2. 健壮的连接管理
自动重连机制

心跳保持连接

速率限制处理

错误处理和日志记录

3. 高级交易策略
支持固定止损止盈

支持追踪止损止盈

基于K线的复杂策略

用户数据流监控

4. 性能优化
价格缓存减少API调用

组合流减少连接数

异步回调处理

内存管理优化

5. 使用示例
python
# 创建交易管理器
trading_mgr = AdvancedTradingManager(spot_client, futures_client)

# 开始监控
trading_mgr.start_monitoring()

# 添加止损单
stop_loss_id = trading_mgr.add_stop_loss_order(
    symbol="BTCUSDT",
    side="SELL", 
    quantity=0.01,
    stop_price=45000,
    market_type="spot"
)

# 添加止盈单
take_profit_id = trading_mgr.add_take_profit_order(
    symbol="BTCUSDT", 
    side="SELL",
    quantity=0.01,
    take_profit_price=55000,
    market_type="spot"
)

# 订阅用户数据流
def handle_user_data(data):
    print(f"用户数据更新: {data}")

trading_mgr.subscribe_user_data("your_listen_key", handle_user_data)
这个优化版本提供了完整的WebSocket API支持，包括所有类型的市场数据流和用户数据流，具有更好的稳定性、性能和功能完整性。

主要优化点
1. 完整的应用生命周期管理
清晰的初始化、启动、停止流程

异常处理和资源清理

自动重连和错误恢复

2. 用户数据流集成
自动获取和管理listenKey

保活线程自动刷新listenKey

完整的用户事件处理（订单、余额等）

3. 策略管理
可配置的交易参数

示例策略实现

灵活的策略扩展接口

4. 状态监控
实时投资组合状态

活跃订单跟踪

系统健康检查

5. 健壮的日志系统
结构化日志记录

文件和控制台双重输出

详细的错误信息

6. 配置驱动
通过TradingConfig类管理所有参数

支持多种市场类型（现货、合约）

灵活的交易对配置

使用说明
1. 基本配置
python
# 配置交易参数
trading_config = TradingConfig(
    symbols=["BTCUSDT", "ETHUSDT"],
    market_type="spot",
    enable_stop_loss=True,
    stop_loss_percent=2.0,
    take_profit_percent=5.0
)

# 创建应用
app = BinanceTradingApp(trading_config)
2. 启动应用
python
if app.start():
    # 运行自定义策略
    app.run_strategy_example()
    
    # 主循环
    while app.is_running:
        time.sleep(60)
3. 交易操作
python
# 下单
order = app.place_spot_order("BTCUSDT", "BUY", "MARKET", 0.001)

# 添加止损
stop_loss_id = app.add_stop_loss("BTCUSDT", "SELL", 0.001, stop_percent=2.0)

# 获取状态
status = app.get_portfolio_status()
4. 环境配置
确保在环境变量或config.py中设置正确的API密钥：

python
# config.py
config.API_KEY = 'your_actual_api_key'
config.API_SECRET = 'your_actual_api_secret'
config.USE_TESTNET = True  # 测试环境
这个优化版本提供了生产级别的交易应用框架，具有完整的监控、策略执行和风险管理功能。

