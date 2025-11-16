from typing import Annotated, List, TypedDict, Dict, Any

from langchain_core.messages import BaseMessage


class IndicatorAgentState(TypedDict):
    """State type for the Indicator Agent including multiple timeframe analysis."""

    # Multi-timeframe data
    multi_timeframe_data: Annotated[
        Dict[str, dict], "OHLCV dictionary for multiple timeframes"
    ]
    time_frames: Annotated[
        List[str], "list of time periods for multi-timeframe analysis"
    ]
    stock_name: Annotated[str, "stock name for prompt"]

    # Single timeframe data (for backward compatibility)
    kline_data: Annotated[dict, "OHLCV dictionary for primary timeframe"]
    time_frame: Annotated[str, "primary time period"]

    # Multi-timeframe Indicator Agent Tools output values
    multi_timeframe_indicators: Annotated[
        Dict[str, Dict[str, List[float]]],
        "Technical indicators for each timeframe"
    ]
    multi_timeframe_reports: Annotated[
        Dict[str, str],
        "Indicator analysis reports for each timeframe"
    ]

    # Single timeframe indicators (for backward compatibility)
    rsi: Annotated[List[float], "Relative Strength Index values"]
    macd: Annotated[List[float], "MACD line values"]
    macd_signal: Annotated[List[float], "MACD signal line values"]
    macd_hist: Annotated[List[float], "MACD histogram values"]
    stoch_k: Annotated[List[float], "Stochastic Oscillator %K values"]
    stoch_d: Annotated[List[float], "Stochastic Oscillator %D values"]
    roc: Annotated[List[float], "Rate of Change values"]
    willr: Annotated[List[float], "Williams %R values"]
    indicator_report: Annotated[
        str, "Final indicator agent summary report"
    ]

    # Multi-timeframe Pattern Agent
    multi_timeframe_patterns: Annotated[
        Dict[str, Dict[str, str]],
        "Pattern analysis for each timeframe"
    ]

    # Single timeframe patterns (for backward compatibility)
    pattern_image: Annotated[str, "Base64-encoded K-line chart"]
    pattern_image_filename: Annotated[str, "Local file path to saved K-line chart image"]
    pattern_image_description: Annotated[str, "Brief description of the generated K-line image"]
    pattern_report: Annotated[str, "Final pattern agent summary report"]

    # Multi-timeframe Trend Agent
    multi_timeframe_trends: Annotated[
        Dict[str, Dict[str, Any]],
        "Trend analysis for each timeframe"
    ]

    # Single timeframe trends (for backward compatibility)
    trend_image: Annotated[str, "Base64-encoded trend-annotated candlestick chart"]
    trend_image_filename: Annotated[str, "Local file path to saved trendline-enhanced chart"]
    trend_image_description: Annotated[str, "Brief description of the chart"]
    trend_report: Annotated[str, "Final trend analysis summary"]

    # Final analysis and messaging context
    analysis_results: Annotated[str, "Computed result of the analysis or decision"]
    messages: Annotated[List[BaseMessage], "List of chat messages"]
    decision_prompt: Annotated[str, "decision prompt for reflection"]
    final_trade_decision: Annotated[str, "Final BUY or SELL decision"]
    multi_timeframe_summary: Annotated[
        str, "Comprehensive analysis summary across all timeframes"
    ]