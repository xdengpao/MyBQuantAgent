#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
虚拟币多周期技术分析工具
使用多智能体系统对加密货币进行多周期技术分析

主要功能:
    - 从Binance API获取加密货币多个周期的历史数据
    - 生成多个周期的K线图和趋势图
    - 使用多智能体系统进行多周期技术分析
    - 支持多种时间周期组合分析

使用方法:
    python crypto_multi_analyzer.py                    # 使用默认参数（BTCUSDT，1d/4h/1h周期）
    python crypto_multi_analyzer.py --symbol ETHUSDT   # 指定交易对
    python crypto_multi_analyzer.py --symbol BTCUSDT --intervals 1d 4h 1h  # 指定三个周期
    python crypto_multi_analyzer.py --symbol ADAUSDT --data-only    # 仅获取数据和生成图表
"""

import os
import argparse
from datetime import datetime, timedelta
from pathlib import Path
import shutil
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
        "EOSUSDT": "EOS/USDT"
    }
    return crypto_map.get(symbol.upper(), symbol)


def get_data_points_for_interval(interval: str) -> int:
    """
    根据时间周期确定需要获取的数据条数
    """
    points_map = {
        "1m": 1000, "3m": 800, "5m": 600, "15m": 400, "30m": 300,
        "1h": 200, "2h": 150, "4h": 100, "6h": 80, "8h": 60, "12h": 50,
        "1d": 100, "3d": 80, "1w": 60, "1M": 50
    }
    return points_map.get(interval, 200)


def analyze_single_interval(symbol: str, interval: str, limit: int,
                            start_date: str, end_date: str, data_only: bool,
                            output_dir: Path, api: BinanceAPI):
    """
    分析单个时间周期

    Returns:
        dict: 包含分析结果和图表路径的字典
    """
    crypto_name = get_crypto_name(symbol)
    interval_name = format_timeframe(interval)

    print(f"\n{'=' * 60}")
    print(f"开始分析 {interval_name} 周期")
    print(f"{'=' * 60}")

    # 计算时间范围
    if start_date and end_date:
        try:
            start_datetime = datetime.strptime(start_date, "%Y%m%d")
            end_datetime = datetime.strptime(end_date, "%Y%m%d")

            if start_datetime >= end_datetime:
                print(f"错误: 起始日期 ({start_date}) 必须早于结束日期 ({end_date})")
                return None

            if end_datetime > datetime.now():
                end_datetime = datetime.now()

        except ValueError as e:
            print(f"错误: 日期格式错误 - {e}")
            return None
    else:
        end_datetime = datetime.now()
        start_datetime = None

    # 获取数据
    try:
        df = fetch_binance_data(symbol, interval, limit, start_datetime, end_datetime)

        if df.empty:
            print("错误: 未获取到数据")
            return None

        print(f"\n{interval_name}周期数据 ({len(df)} 条记录):")
        print("-" * 40)
        print(df[["Datetime", "Open", "High", "Low", "Close", "Volume"]].tail())
        print("-" * 40)

    except Exception as e:
        print(f"错误: 获取数据失败 - {e}")
        return None

    # 准备数据
    try:
        kline_data = prepare_data_for_analysis(df)
        print(f"已准备 {len(kline_data['Datetime'])} 根K线数据")
    except Exception as e:
        print(f"错误: 数据准备失败 - {e}")
        return None

    # 生成图表
    pattern_image_path = None
    trend_image_path = None
    try:
        pattern_image = static_util.generate_kline_image(kline_data)
        trend_image = static_util.generate_trend_image(kline_data)

        # 保存图片到周期特定目录
        interval_dir = output_dir / f"{interval}"
        interval_dir.mkdir(exist_ok=True)

        pattern_image_path = interval_dir / "kline_chart.png"
        trend_image_path = interval_dir / "trend_graph.png"

        if os.path.exists("kline_chart.png"):
            shutil.copy("kline_chart.png", pattern_image_path)
            print(f"K线图表已保存到: {pattern_image_path.absolute()}")
        if os.path.exists("trend_graph.png"):
            shutil.copy("trend_graph.png", trend_image_path)
            print(f"趋势图表已保存到: {trend_image_path.absolute()}")

        print("图表生成成功")

    except Exception as e:
        print(f"警告: 图表生成失败 - {e}")
        pattern_image = {"pattern_image": None}
        trend_image = {"trend_image": None}

    # 如果设置了data_only参数，不进行智能体分析
    if data_only:
        return {
            "interval": interval,
            "data": df,
            "kline_data": kline_data,
            "pattern_image_path": pattern_image_path,
            "trend_image_path": trend_image_path,
            "analysis": None
        }

    # 初始化TradingGraph并进行分析
    try:
        trading_graph = TradingGraph()

        display_timeframe = format_timeframe(interval)
        initial_state = {
            "kline_data": kline_data,
            "analysis_results": None,
            "messages": [],
            "time_frame": display_timeframe,
            "stock_name": f"{crypto_name} ({interval_name})",
            "pattern_image": pattern_image.get("pattern_image"),
            "trend_image": trend_image.get("trend_image"),
        }

        print("开始多智能体分析...")
        final_state = trading_graph.graph.invoke(initial_state)

        # 保存分析结果
        result_file = interval_dir / f"analysis_result_{interval}.txt"

        data_start_time = df['Datetime'].min()
        data_end_time = df['Datetime'].max()

        with open(result_file, "w", encoding="utf-8") as f:
            f.write(f"虚拟币分析结果 - {interval_name}周期\n")
            f.write(f"{'=' * 60}\n")
            f.write(f"交易对: {symbol} ({crypto_name})\n")
            f.write(f"时间周期: {interval_name}\n")
            f.write(f"分析时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(
                f"分析数据时间段: {data_start_time.strftime('%Y-%m-%d %H:%M:%S')} 至 {data_end_time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"{'=' * 60}\n\n")

            if "indicator_report" in final_state:
                f.write("【技术指标分析】\n")
                f.write(str(final_state["indicator_report"]))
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

        print(f"分析结果已保存到: {result_file.absolute()}")

        return {
            "interval": interval,
            "data": df,
            "kline_data": kline_data,
            "pattern_image_path": pattern_image_path,
            "trend_image_path": trend_image_path,
            "analysis": final_state
        }

    except Exception as e:
        print(f"错误: 分析过程失败 - {e}")
        return {
            "interval": interval,
            "data": df,
            "kline_data": kline_data,
            "pattern_image_path": pattern_image_path,
            "trend_image_path": trend_image_path,
            "analysis": None
        }


def generate_summary_report(results: list, symbol: str, output_dir: Path):
    """
    生成多周期分析汇总报告
    """
    crypto_name = get_crypto_name(symbol)

    summary_file = output_dir / "multi_interval_summary.txt"

    with open(summary_file, "w", encoding="utf-8") as f:
        f.write("虚拟币多周期技术分析汇总报告\n")
        f.write("=" * 80 + "\n")
        f.write(f"交易对: {symbol} ({crypto_name})\n")
        f.write(f"分析时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write("=" * 80 + "\n\n")

        for result in results:
            if result and result["analysis"]:
                interval_name = format_timeframe(result["interval"])
                f.write(f"{interval_name}周期分析结果:\n")
                f.write("-" * 40 + "\n")

                analysis = result["analysis"]

                if "final_trade_decision" in analysis:
                    f.write("交易决策: ")
                    f.write(str(analysis["final_trade_decision"]))
                    f.write("\n")

                if "trend_report" in analysis:
                    f.write("趋势分析摘要: ")
                    # 提取趋势分析的关键信息
                    trend_text = str(analysis["trend_report"])
                    # 取前200字符作为摘要
                    if len(trend_text) > 200:
                        trend_text = trend_text[:200] + "..."
                    f.write(trend_text)
                    f.write("\n")

                f.write(f"数据条数: {len(result['data'])}\n")
                f.write(
                    f"时间范围: {result['data']['Datetime'].min().strftime('%Y-%m-%d %H:%M')} 至 {result['data']['Datetime'].max().strftime('%Y-%m-%d %H:%M')}\n")
                f.write("\n")

        f.write("=" * 80 + "\n")
        f.write("各周期详细分析结果请查看对应的分析文件\n")

    print(f"汇总报告已保存到: {summary_file.absolute()}")


def analyze_crypto_multi_intervals(symbol: str = "BTCUSDT", intervals: list = None,
                                   limit: int = None, start_date: str = None,
                                   end_date: str = None, data_only: bool = False):
    """
    虚拟币多周期技术分析主函数

    Args:
        symbol: 交易对，如 "BTCUSDT"
        intervals: 时间周期列表，如 ["1d", "4h", "1h"]
        limit: 数据条数，如果为None则根据周期自动确定
        start_date: 起始日期，格式 yyyymmdd
        end_date: 结束日期，格式 yyyymmdd
        data_only: 如果为True，仅获取数据并生成图表后退出，不进行智能体分析
    """
    if intervals is None:
        intervals = ["1d", "4h", "1h"]

    print("=" * 80)
    print("虚拟币多周期技术分析")
    print("=" * 80)

    crypto_name = get_crypto_name(symbol)

    # 创建主输出目录
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    output_dir = Path(f"crypto_multi_analysis_{symbol}_{timestamp}")
    output_dir.mkdir(exist_ok=True)

    print(f"\n交易对: {symbol} ({crypto_name})")
    print(f"分析周期: {[format_timeframe(i) for i in intervals]}")
    print(f"输出目录: {output_dir.absolute()}")

    # 检查API配置
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key and not data_only:
        print("\n警告: 未设置 OPENAI_API_KEY 环境变量")
        print("请运行: export OPENAI_API_KEY='your_api_key_here'")

    # 测试Binance连接
    try:
        print("\n" + "-" * 80)
        print("步骤1: 测试Binance API连接")
        print("-" * 80)
        api = BinanceAPI()
        server_time = api.get_server_time()
        print(f"Binance服务器时间: {datetime.fromtimestamp(server_time['serverTime'] / 1000)}")
        print("API连接测试成功")
    except Exception as e:
        print(f"错误: Binance API连接失败 - {e}")
        return

    # 获取24小时价格变动信息
    try:
        ticker_24hr = api.get_ticker_24hr(symbol)
        if isinstance(ticker_24hr, dict):
            print(f"\n24小时价格变动:")
            print(f"  价格变化: {ticker_24hr.get('priceChange', 'N/A')}")
            print(f"  价格变化百分比: {ticker_24hr.get('priceChangePercent', 'N/A')}%")
            print(f"  最新价格: {ticker_24hr.get('lastPrice', 'N/A')}")
            print(f"  24小时成交量: {ticker_24hr.get('volume', 'N/A')}")
    except Exception as e:
        print(f"警告: 获取24小时价格变动失败 - {e}")

    # 分析每个周期
    results = []
    for i, interval in enumerate(intervals, 1):
        print(f"\n{'=' * 80}")
        print(f"周期 {i}/{len(intervals)}: {format_timeframe(interval)}")
        print(f"{'=' * 80}")

        # 自动确定数据条数
        interval_limit = limit if limit else get_data_points_for_interval(interval)

        result = analyze_single_interval(
            symbol=symbol,
            interval=interval,
            limit=interval_limit,
            start_date=start_date,
            end_date=end_date,
            data_only=data_only,
            output_dir=output_dir,
            api=api
        )

        results.append(result)

    # 生成汇总报告（仅当进行了分析时）
    if not data_only and any(r["analysis"] for r in results if r):
        print(f"\n{'=' * 80}")
        print("生成多周期汇总报告")
        print(f"{'=' * 80}")
        generate_summary_report(results, symbol, output_dir)

    print(f"\n{'=' * 80}")
    print("多周期分析完成")
    print(f"{'=' * 80}")
    print(f"所有文件保存在目录: {output_dir.absolute()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="虚拟币多周期技术分析工具 - 使用多智能体系统进行多周期技术分析",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python crypto_multi_analyzer.py                           # 使用默认参数(BTCUSDT, 1d/4h/1h)
  python crypto_multi_analyzer.py --symbol ETHUSDT          # 分析以太坊，默认三周期
  python crypto_multi_analyzer.py --intervals 1d 4h 1h      # 指定三个周期
  python crypto_multi_analyzer.py --intervals 1w 1d 4h      # 周线/日线/4小时线
  python crypto_multi_analyzer.py --symbol ADAUSDT --limit 500  # 指定数据条数
  python crypto_multi_analyzer.py --symbol DOTUSDT --data-only  # 仅获取数据和生成图表

支持的时间周期:
  1m, 3m, 5m, 15m, 30m, 1h, 2h, 4h, 6h, 8h, 12h, 1d, 3d, 1w, 1M

常用交易对:
  BTCUSDT, ETHUSDT, BNBUSDT, ADAUSDT, DOTUSDT, LINKUSDT, LTCUSDT, BCHUSDT, XRPUSDT

推荐周期组合:
  长线分析: 1w 1d 4h
  中线分析: 1d 4h 1h  
  短线分析: 4h 1h 15m
        """
    )
    parser.add_argument(
        "--symbol",
        type=str,
        default="BTCUSDT",
        help="交易对符号 (默认: BTCUSDT)"
    )
    parser.add_argument(
        "--intervals",
        type=str,
        nargs='+',  # 接受多个参数
        default=["1d", "4h", "1h"],
        help="时间周期列表，用空格分隔 (默认: 1d 4h 1h)"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="每个周期的数据条数 (默认: 根据周期自动确定)"
    )
    parser.add_argument(
        "--start-date",
        type=str,
        default=None,
        help="起始日期，格式: yyyymmdd (例如: 20230801)"
    )
    parser.add_argument(
        "--end-date",
        type=str,
        default=None,
        help="结束日期，格式: yyyymmdd (例如: 20231102)"
    )
    parser.add_argument(
        "--data-only",
        action="store_true",
        help="仅获取数据和生成图表，不进行智能体分析"
    )

    args = parser.parse_args()

    # 验证日期参数
    if (args.start_date is None) != (args.end_date is None):
        parser.error("--start-date 和 --end-date 必须同时指定或都不指定")

    # 验证周期参数
    valid_intervals = ["1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d", "3d", "1w", "1M"]
    for interval in args.intervals:
        if interval not in valid_intervals:
            parser.error(f"无效的时间周期: {interval}，有效值: {valid_intervals}")

    if len(args.intervals) > 5:
        parser.error("最多支持5个时间周期")

    analyze_crypto_multi_intervals(
        symbol=args.symbol,
        intervals=args.intervals,
        limit=args.limit,
        start_date=args.start_date,
        end_date=args.end_date,
        data_only=args.data_only
    )