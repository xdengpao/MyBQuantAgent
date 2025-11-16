#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
虚拟币技术分析工具
使用多智能体系统对加密货币进行多周期技术指标、形态和趋势分析

主要功能:
    - 从Binance API获取加密货币多周期历史数据
    - 生成多周期K线图和趋势图
    - 使用多智能体系统进行多周期技术分析（指标、形态、趋势、决策）
    - 支持多种时间周期（1分钟到1月）同时分析
    - 支持指定日期范围或数据条数

使用方法:
    python crypto_analyzer.py                               # 使用默认参数（BTCUSDT，1d周期）
    python crypto_analyzer.py --symbol ETHUSDT              # 指定交易对
    python crypto_analyzer.py --timeframes 1h,4h,1d         # 多周期分析
    python crypto_analyzer.py --symbol ETHUSDT --timeframes 15m,1h,4h,1d  # 指定交易对和多周期
    python crypto_analyzer.py --symbol ADAUSDT --data-only  # 仅获取数据和生成图表
"""

import os
import argparse
from datetime import datetime, timedelta
from pathlib import Path
import shutil
from typing import List, Dict
import pandas as pd
import requests
from trading_graph import TradingGraph
import static_util


class BinanceAPI:
    """Binance API客户端"""

    BASE_URLS = [
        "https://api.binance.com",
        "https://api1.binance.com",
        "https://api2.binance.com",
        "https://api3.binance.com",
        "https://api4.binance.com"
    ]

    def __init__(self, base_url_index=0):
        self.base_url = self.BASE_URLS[base_url_index]

    def _make_request(self, endpoint, params=None):
        """发送API请求"""
        url = f"{self.base_url}{endpoint}"
        try:
            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            # 尝试备用URL
            for url in self.BASE_URLS[1:]:
                try:
                    new_url = f"{url}{endpoint}"
                    response = requests.get(new_url, params=params, timeout=10)
                    response.raise_for_status()
                    return response.json()
                except:
                    continue
            raise Exception(f"API请求失败: {e}")

    def get_klines(self, symbol, interval, start_time=None, end_time=None, limit=500):
        """
        获取K线数据

        Args:
            symbol: 交易对，如 "BTCUSDT"
            interval: 时间间隔，如 "1h", "4h", "1d", "15m"
            start_time: 开始时间（毫秒时间戳）
            end_time: 结束时间（毫秒时间戳）
            limit: 返回数据条数，默认500，最大1000
        """
        params = {
            "symbol": symbol.upper(),
            "interval": interval,
            "limit": min(limit, 1000)  # Binance限制最大1000条
        }

        if start_time:
            params["startTime"] = start_time
        if end_time:
            params["endTime"] = end_time

        return self._make_request("/api/v3/klines", params)

    def get_exchange_info(self, symbol=None):
        """获取交易对信息"""
        params = {}
        if symbol:
            params["symbol"] = symbol.upper()
        return self._make_request("/api/v3/exchangeInfo", params)

    def get_ticker_24hr(self, symbol=None):
        """获取24小时价格变动"""
        params = {}
        if symbol:
            params["symbol"] = symbol.upper()
        return self._make_request("/api/v3/ticker/24hr", params)

    def ping(self):
        """测试连接"""
        return self._make_request("/api/v3/ping")

    def get_server_time(self):
        """获取服务器时间"""
        return self._make_request("/api/v3/time")


def fetch_binance_data(symbol: str, interval: str, limit: int = 500,
                       start_datetime: datetime = None, end_datetime: datetime = None) -> pd.DataFrame:
    """
    从Binance获取加密货币OHLCV数据

    Args:
        symbol: 交易对，如 "BTCUSDT"
        interval: 时间间隔，如 "1h", "4h", "1d", "15m"
        limit: 数据条数，默认500，最大1000
        start_datetime: 开始时间
        end_datetime: 结束时间

    Returns:
        DataFrame包含Datetime, Open, High, Low, Close, Volume列
    """
    # 初始化API客户端
    api = BinanceAPI()

    # 验证交易对
    try:
        exchange_info = api.get_exchange_info(symbol)
        if "symbols" not in exchange_info or not exchange_info["symbols"]:
            raise ValueError(f"无效的交易对: {symbol}")
        print(f"交易对验证成功: {symbol}")
    except Exception as e:
        raise ValueError(f"交易对验证失败: {symbol} - {e}")

    # 转换时间参数为毫秒时间戳
    params = {}
    if start_datetime:
        params["start_time"] = int(start_datetime.timestamp() * 1000)
    if end_datetime:
        params["end_time"] = int(end_datetime.timestamp() * 1000)

    print(f"正在获取数据: {symbol}, 周期: {interval}, 条数: {limit}")

    # 获取K线数据
    klines = api.get_klines(symbol, interval, limit=limit, **params)

    if not klines:
        raise ValueError(f"无法获取数据: {symbol}")

    # 解析K线数据
    data = []
    for kline in klines:
        data.append({
            "Datetime": datetime.fromtimestamp(kline[0] / 1000),
            "Open": float(kline[1]),
            "High": float(kline[2]),
            "Low": float(kline[3]),
            "Close": float(kline[4]),
            "Volume": float(kline[5]),
            "QuoteVolume": float(kline[7]),  # 成交额
            "TradeCount": kline[8]  # 成交笔数
        })

    df = pd.DataFrame(data)
    df = df.sort_values("Datetime").reset_index(drop=True)

    print(f"成功获取 {len(df)} 条数据")
    print(f"日期范围: {df['Datetime'].min()} 至 {df['Datetime'].max()}")

    return df


def prepare_data_for_analysis(df: pd.DataFrame) -> dict:
    """
    准备数据用于分析
    将DataFrame转换为TradingGraph需要的字典格式

    Args:
        df: 包含OHLCV数据的DataFrame

    Returns:
        字典格式的K线数据
    """
    # 使用所有数据，不裁剪
    df_slice = df.copy()

    required_columns = ["Datetime", "Open", "High", "Low", "Close", "Volume"]
    df_slice = df_slice[required_columns].reset_index(drop=True)

    # 转换为字典格式
    df_slice_dict = {}
    for col in required_columns:
        if col == "Datetime":
            # 将datetime对象转换为字符串以便JSON序列化
            df_slice_dict[col] = df_slice[col].dt.strftime("%Y-%m-%d %H:%M:%S").tolist()
        else:
            df_slice_dict[col] = df_slice[col].tolist()

    return df_slice_dict


def format_timeframe(timeframe: str) -> str:
    """
    格式化时间框架用于显示
    """
    timeframe_map = {
        "1m": "1分钟", "3m": "3分钟", "5m": "5分钟", "15m": "15分钟", "30m": "30分钟",
        "1h": "1小时", "2h": "2小时", "4h": "4小时", "6h": "6小时", "8h": "8小时", "12h": "12小时",
        "1d": "1天", "3d": "3天", "1w": "1周", "1M": "1月"
    }
    return timeframe_map.get(timeframe, timeframe)


def get_crypto_name(symbol: str) -> str:
    """
    获取加密货币名称
    """
    crypto_map = {
        "BTCUSDT": "比特币/USDT",
        "ETHUSDT": "以太坊/USDT",
        "BNBUSDT": "币安币/USDT",
        "ADAUSDT": "卡尔达诺/USDT",
        "DOTUSDT": "波卡/USDT",
        "LINKUSDT": "Chainlink/USDT",
        "LTCUSDT": "莱特币/USDT",
        "BCHUSDT": "比特币现金/USDT",
        "XRPUSDT": "瑞波币/USDT",
        "EOSUSDT": "EOS/USDT",
        "SOLUSDT": "Solana/USDT",
        "MATICUSDT": "Polygon/USDT",
        "AVAXUSDT": "Avalanche/USDT",
        "DOGEUSDT": "狗狗币/USDT",
        "TRXUSDT": "波场/USDT"
    }
    return crypto_map.get(symbol.upper(), symbol)


def analyze_crypto(symbol: str = "BTCUSDT", timeframes: List[str] = None, limit: int = 500,
                   start_date: str = None, end_date: str = None, data_only: bool = False):
    """
    虚拟币技术分析主函数 - 支持多周期分析

    Args:
        symbol: 交易对，如 "BTCUSDT"
        timeframes: 时间周期列表，如 ["1h", "4h", "1d"]
        limit: 数据条数，默认500，最大1000
        start_date: 起始日期，格式 yyyymmdd (如 "20230801")
        end_date: 结束日期，格式 yyyymmdd (如 "20231102")
        data_only: 如果为True，仅获取数据和生成图表后退出，不进行智能体分析
    """
    if timeframes is None:
        timeframes = ["1d"]  # 默认使用日线

    print("=" * 60)
    print("虚拟币多周期技术分析")
    print("=" * 60)

    crypto_name = get_crypto_name(symbol)

    # 创建输出目录（带时间戳）
    timeframe_str = "_".join(timeframes)
    output_dir = Path(f"crypto_analysis_{symbol}_{timeframe_str}_{datetime.now().strftime('%Y%m%d_%H%M%S')}")
    output_dir.mkdir(exist_ok=True)

    # 获取多周期数据
    multi_timeframe_data = {}
    primary_data = None
    primary_timeframe = timeframes[0] if timeframes else "1d"

    print(f"\n开始获取 {len(timeframes)} 个周期的数据...")

    for i, timeframe in enumerate(timeframes):
        print(f"\n[{i + 1}/{len(timeframes)}] 获取 {timeframe} 周期数据...")

        # 计算时间范围
        if start_date and end_date:
            try:
                start_datetime = datetime.strptime(start_date, "%Y%m%d")
                end_datetime = datetime.strptime(end_date, "%Y%m%d")

                # 验证日期顺序
                if start_datetime >= end_datetime:
                    print(f"错误: 起始日期 ({start_date}) 必须早于结束日期 ({end_date})")
                    continue

                # 结束日期不能是未来
                if end_datetime > datetime.now():
                    print(f"警告: 结束日期 ({end_date}) 是未来日期，将使用当前时间")
                    end_datetime = datetime.now()

                print(f"时间范围: {start_datetime.strftime('%Y-%m-%d')} 至 {end_datetime.strftime('%Y-%m-%d')}")

            except ValueError as e:
                print(f"错误: 日期格式错误 - {e}")
                print("日期格式应为: yyyymmdd (例如: 20230801)")
                continue
        else:
            # 使用limit参数，不指定具体日期范围
            end_datetime = datetime.now()
            start_datetime = None  # 让API自动计算开始时间

            print(f"数据条数: {limit}")

        # 获取数据
        try:
            df = fetch_binance_data(symbol, timeframe, limit, start_datetime, end_datetime)

            if df.empty:
                print(f"警告: 未获取到 {timeframe} 周期数据")
                continue

            # 准备数据
            kline_data = prepare_data_for_analysis(df)
            multi_timeframe_data[timeframe] = kline_data

            # 设置主要时间周期数据（第一个）
            if i == 0:
                primary_data = kline_data
                primary_timeframe = timeframe

            print(f"✅ 成功获取 {timeframe} 周期数据: {len(df)} 条记录")
            print(f"   日期范围: {df['Datetime'].min()} 至 {df['Datetime'].max()}")

        except Exception as e:
            print(f"❌ 错误: 获取 {timeframe} 周期数据失败 - {e}")
            continue

    if not multi_timeframe_data:
        print("错误: 未能获取任何周期的数据")
        return

    print(f"\n✅ 成功获取 {len(multi_timeframe_data)} 个周期的数据")

    # 生成图表
    pattern_images = {}
    trend_images = {}

    print(f"\n开始生成 {len(multi_timeframe_data)} 个周期的图表...")

    for i, (timeframe, kline_data) in enumerate(multi_timeframe_data.items()):
        print(f"[{i + 1}/{len(multi_timeframe_data)}] 生成 {timeframe} 周期图表...")

        try:
            pattern_image = static_util.generate_kline_image(kline_data)
            trend_image = static_util.generate_trend_image(kline_data)

            pattern_images[timeframe] = pattern_image.get("pattern_image")
            trend_images[timeframe] = trend_image.get("trend_image")

            # 复制图片到输出目录
            pattern_path = output_dir / f"kline_chart_{timeframe}.png"
            trend_path = output_dir / f"trend_graph_{timeframe}.png"

            if os.path.exists("kline_chart.png"):
                shutil.copy("kline_chart.png", pattern_path)
                print(f"   ✅ K线图表已保存: {pattern_path.name}")
            if os.path.exists("trend_graph.png"):
                shutil.copy("trend_graph.png", trend_path)
                print(f"   ✅ 趋势图表已保存: {trend_path.name}")

        except Exception as e:
            print(f"   ❌ 警告: {timeframe}周期图表生成失败 - {e}")
            pattern_images[timeframe] = None
            trend_images[timeframe] = None

    # 如果设置了data_only参数，只获取数据和生成图表后退出
    if data_only:
        print("\n" + "=" * 60)
        print("多周期数据获取和图表生成完成")
        print(f"所有文件保存在目录: {output_dir.absolute()}")
        print("=" * 60)
        return

    # 检查API密钥和LLM配置
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        print("\n警告: 未设置 OPENAI_API_KEY 环境变量")
        print("请运行: export OPENAI_API_KEY='your_api_key_here'")
        print("注意: 如果使用DashScope，请将DashScope API Key设置为OPENAI_API_KEY")

    # 检查当前使用的LLM配置
    try:
        from default_config import DEFAULT_CONFIG
        base_url = DEFAULT_CONFIG.get("base_url")
        agent_model = DEFAULT_CONFIG.get("agent_llm_model", "gpt-4o-mini")
        graph_model = DEFAULT_CONFIG.get("graph_llm_model", "gpt-4o")
        api_key = DEFAULT_CONFIG.get("api_key")

        print(f"\nLLM配置信息:")
        if base_url:
            print(f"  LLM提供商: DashScope (Tongyi Qianwen)")
        else:
            print(f"  LLM提供商: OpenAI")
        print(f"  智能体模型: {agent_model}")
        print(f"  图表模型: {graph_model}")

        if api_key and api_key != "your-openai-api-key-here":
            print(f"  API密钥: {api_key[:10]}... (已设置)")
        else:
            print(f"  API密钥: 未设置或为默认值")

    except ImportError:
        print("\n警告: 无法导入默认配置")
        api_key = os.getenv("OPENAI_API_KEY")
        if api_key:
            print(f"  API密钥: {api_key[:10]}... (从环境变量获取)")
        else:
            print("  API密钥: 未设置")

    # 测试Binance连接
    try:
        print("\n" + "-" * 60)
        print("步骤1: 测试Binance API连接")
        print("-" * 60)
        api = BinanceAPI()
        server_time = api.get_server_time()
        print(f"Binance服务器时间: {datetime.fromtimestamp(server_time['serverTime'] / 1000)}")
        print("✅ API连接测试成功")
    except Exception as e:
        print(f"❌ 错误: Binance API连接失败 - {e}")
        return

    # 初始化TradingGraph
    try:
        print("\n" + "-" * 60)
        print("步骤2: 初始化交易分析图")
        print("-" * 60)

        trading_graph = TradingGraph()
        print("✅ TradingGraph 初始化成功")

    except Exception as e:
        print(f"❌ 错误: TradingGraph初始化失败 - {e}")
        import traceback
        traceback.print_exc()
        return

    # 创建初始状态 - 多周期版本
    initial_state = {
        "multi_timeframe_data": multi_timeframe_data,
        "time_frames": list(multi_timeframe_data.keys()),
        "stock_name": crypto_name,
        # 保持向后兼容性
        "kline_data": primary_data,
        "time_frame": format_timeframe(primary_timeframe),
        # 多周期图表数据
        "multi_timeframe_patterns": {
            timeframe: {"pattern_image": pattern_images.get(timeframe)}
            for timeframe in multi_timeframe_data.keys()
        },
        "multi_timeframe_trends": {
            timeframe: {"trend_image": trend_images.get(timeframe)}
            for timeframe in multi_timeframe_data.keys()
        }
    }

    # 运行分析
    try:
        print("\n" + "-" * 60)
        print("步骤3: 运行多周期多智能体分析")
        print("-" * 60)
        print(f"分析周期: {', '.join([format_timeframe(tf) for tf in multi_timeframe_data.keys()])}")
        print("这可能需要几分钟时间，请耐心等待...")

        final_state = trading_graph.graph.invoke(initial_state)

        print("\n" + "=" * 60)
        print("多周期分析完成！")
        print("=" * 60)

        # 输出结果
        print("\n" + "-" * 60)
        print("多周期分析结果")
        print("-" * 60)
        print(f"分析时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"交易对: {symbol} ({crypto_name})")
        print(f"分析周期: {', '.join([format_timeframe(tf) for tf in multi_timeframe_data.keys()])}")

        # 多周期汇总报告
        if "multi_timeframe_summary" in final_state:
            print("\n【多周期综合分析】")
            print(final_state["multi_timeframe_summary"])

        # 各周期详细报告
        if "multi_timeframe_reports" in final_state:
            for timeframe, report in final_state["multi_timeframe_reports"].items():
                print(f"\n【{format_timeframe(timeframe)}周期技术指标】")
                print(report)

        # 形态分析报告
        if "pattern_report" in final_state:
            print("\n【K线形态识别】")
            print(final_state["pattern_report"])

        # 趋势分析报告
        if "trend_report" in final_state:
            print("\n【趋势分析】")
            print(final_state["trend_report"])

        # 最终交易决策
        if "final_trade_decision" in final_state:
            print("\n【最终交易决策】")
            print(final_state["final_trade_decision"])

        # 保存完整结果到文件
        result_file = output_dir / f"multi_timeframe_analysis_{symbol}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"

        with open(result_file, "w", encoding="utf-8") as f:
            f.write(f"虚拟币多周期分析结果\n")
            f.write(f"{'=' * 60}\n")
            f.write(f"交易对: {symbol} ({crypto_name})\n")
            f.write(f"分析周期: {', '.join([format_timeframe(tf) for tf in multi_timeframe_data.keys()])}\n")
            f.write(f"分析时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"{'=' * 60}\n\n")

            if "multi_timeframe_summary" in final_state:
                f.write("【多周期综合分析】\n")
                f.write(str(final_state["multi_timeframe_summary"]))
                f.write("\n\n")

            if "multi_timeframe_reports" in final_state:
                for timeframe, report in final_state["multi_timeframe_reports"].items():
                    f.write(f"【{format_timeframe(timeframe)}周期技术指标】\n")
                    f.write(str(report))
                    f.write("\n\n")

            if "pattern_report" in final_state:
                f.write("【K线形态识别】\n")
                f.write(str(final_state["pattern_report"]))
                f.write("\n\n")

            if "trend_report" in final_state:
                f.write("【趋势分析】\n")
                f.write(str(final_state["trend_report"]))
                f.write("\n\n")

            if "final_trade_decision" in final_state:
                f.write("【最终交易决策】\n")
                f.write(str(final_state["final_trade_decision"]))
                f.write("\n\n")

            # 记录生成的文件
            f.write(f"{'=' * 60}\n")
            f.write("生成的文件:\n")
            f.write(f"分析结果文件: {result_file.name}\n")
            for timeframe in multi_timeframe_data.keys():
                pattern_path = output_dir / f"kline_chart_{timeframe}.png"
                trend_path = output_dir / f"trend_graph_{timeframe}.png"
                if pattern_path.exists():
                    f.write(f"{format_timeframe(timeframe)}周期K线图表: {pattern_path.name}\n")
                if trend_path.exists():
                    f.write(f"{format_timeframe(timeframe)}周期趋势图表: {trend_path.name}\n")
            f.write(f"所有文件保存在目录: {output_dir.absolute()}\n")

        print(f"\n✅ 完整结果已保存到: {result_file.absolute()}")

        # 打印图片保存位置
        print(f"\n生成的文件:")
        for timeframe in multi_timeframe_data.keys():
            pattern_path = output_dir / f"kline_chart_{timeframe}.png"
            trend_path = output_dir / f"trend_graph_{timeframe}.png"
            if pattern_path.exists():
                print(f"  📊 {format_timeframe(timeframe)}周期K线图表: {pattern_path.name}")
            if trend_path.exists():
                print(f"  📈 {format_timeframe(timeframe)}周期趋势图表: {trend_path.name}")

    except Exception as e:
        print(f"\n❌ 错误: 分析过程失败 - {e}")
        import traceback
        traceback.print_exc()
        return

    print("\n" + "=" * 60)
    print("多周期分析完成")
    print(f"所有文件保存在: {output_dir.absolute()}")
    print("=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="虚拟币多周期技术分析工具 - 使用多智能体系统进行技术分析",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python crypto_analyzer.py                                     # 使用默认参数(BTCUSDT, 1d)
  python crypto_analyzer.py --symbol ETHUSDT                    # 分析以太坊
  python crypto_analyzer.py --timeframes 1h,4h,1d               # 多周期分析
  python crypto_analyzer.py --symbol BTCUSDT --timeframes 15m,1h,4h,1d  # 比特币多周期分析
  python crypto_analyzer.py --symbol ADAUSDT --limit 1000       # 指定数据条数
  python crypto_analyzer.py --symbol DOTUSDT --data-only        # 仅获取数据和生成图表

支持的时间周期:
  1m, 3m, 5m, 15m, 30m, 1h, 2h, 4h, 6h, 8h, 12h, 1d, 3d, 1w, 1M

常用交易对:
  BTCUSDT, ETHUSDT, BNBUSDT, ADAUSDT, DOTUSDT, LINKUSDT, LTCUSDT, 
  BCHUSDT, XRPUSDT, SOLUSDT, MATICUSDT, AVAXUSDT, DOGEUSDT

多周期分析建议:
  短期交易: --timeframes 15m,1h,4h
  中期交易: --timeframes 1h,4h,1d  
  长期投资: --timeframes 4h,1d,1w
        """
    )
    parser.add_argument(
        "--symbol",
        type=str,
        default="BTCUSDT",
        help="交易对符号 (默认: BTCUSDT)"
    )
    parser.add_argument(
        "--timeframes",
        type=str,
        default="1d",
        help="时间周期列表，用逗号分隔 (默认: 1d, 示例: 15m,1h,4h,1d)"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=500,
        help="数据条数 (默认: 500, 最大: 1000)"
    )
    parser.add_argument(
        "--start-date",
        type=str,
        default=None,
        help="起始日期，格式: yyyymmdd (例如: 20230801)。如果指定此参数和--end-date，--limit参数不生效"
    )
    parser.add_argument(
        "--end-date",
        type=str,
        default=None,
        help="结束日期，格式: yyyymmdd (例如: 20231102)。如果指定此参数和--start-date，--limit参数不生效"
    )
    parser.add_argument(
        "--data-only",
        action="store_true",
        help="仅获取数据和生成图表，不进行智能体分析"
    )

    args = parser.parse_args()

    # 解析时间周期
    timeframes = [tf.strip() for tf in args.timeframes.split(",")]

    # 验证时间周期
    valid_timeframes = ["1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d", "3d", "1w", "1M"]
    invalid_timeframes = [tf for tf in timeframes if tf not in valid_timeframes]
    if invalid_timeframes:
        print(f"错误: 无效的时间周期: {', '.join(invalid_timeframes)}")
        print(f"支持的时间周期: {', '.join(valid_timeframes)}")
        exit(1)

    # 验证日期参数：要么都指定，要么都不指定
    if (args.start_date is None) != (args.end_date is None):
        parser.error("--start-date 和 --end-date 必须同时指定或都不指定")

    # 验证多周期参数
    if len(timeframes) > 5:
        print("警告: 时间周期数量超过5个，可能会影响分析性能")
        response = input("是否继续? (y/N): ")
        if response.lower() not in ['y', 'yes']:
            print("分析已取消")
            exit(0)

    analyze_crypto(
        symbol=args.symbol,
        timeframes=timeframes,
        limit=args.limit,
        start_date=args.start_date,
        end_date=args.end_date,
        data_only=args.data_only
    )