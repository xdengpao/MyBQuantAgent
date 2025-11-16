"""
Agent for technical indicator analysis in high-frequency trading (HFT) context.
Supports both single timeframe and multi-timeframe analysis.
Uses LLM and toolkit to compute and interpret indicators like MACD, RSI, ROC, Stochastic, and Williams %R.
"""

import copy
import json
import time

from langchain_core.messages import ToolMessage, HumanMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

# RateLimitError and connection errors may come from OpenAI or compatible APIs
try:
    from openai import RateLimitError, APIConnectionError
except ImportError:
    # Fallback for compatible APIs
    RateLimitError = Exception
    APIConnectionError = Exception


def create_indicator_agent(llm, toolkit):
    """
    Create an indicator analysis agent node for HFT. The agent uses LLM and indicator tools to analyze OHLCV data.
    Supports both single timeframe and multi-timeframe analysis.
    """

    def indicator_agent_node(state):
        # 检查是否有多周期数据
        if "multi_timeframe_data" in state and state["multi_timeframe_data"]:
            return multi_timeframe_indicator_analysis(state, llm, toolkit)
        else:
            return single_timeframe_indicator_analysis(state, llm, toolkit)

    return indicator_agent_node


def multi_timeframe_indicator_analysis(state, llm, toolkit):
    """多周期技术指标分析"""
    multi_timeframe_data = state["multi_timeframe_data"]
    time_frames = state["time_frames"]
    stock_name = state["stock_name"]

    tools = [
        toolkit.compute_macd,
        toolkit.compute_rsi,
        toolkit.compute_roc,
        toolkit.compute_stoch,
        toolkit.compute_willr,
    ]

    multi_timeframe_indicators = {}
    multi_timeframe_reports = {}
    all_messages = state.get("messages", [])

    # 为每个时间周期计算指标
    for timeframe in time_frames:
        if timeframe not in multi_timeframe_data:
            continue

        kline_data = multi_timeframe_data[timeframe]
        display_timeframe = format_timeframe(timeframe)

        # 系统提示词
        prompt = ChatPromptTemplate.from_messages([
            (
                "system",
                "您是一个高频交易分析师，负责分析{timeframe}周期的技术指标。\n\n"
                "您可以访问以下工具: compute_rsi, compute_macd, compute_roc, compute_stoch, compute_willr。\n\n"
                "**重要提示: 调用这些工具时，不需要提供`kline_data`参数 - 系统会自动注入。**\n\n"
                "请分析以下OHLC数据的技术指标，并给出详细的分析报告:\n{kline_data}\n\n"
                "**请用中文回答。所有分析和解释请使用中文。**"
            ),
            MessagesPlaceholder(variable_name="messages"),
        ]).partial(
            timeframe=display_timeframe,
            kline_data=json.dumps(kline_data, indent=2)
        )

        chain = prompt | llm.bind_tools(tools)
        messages = all_messages.copy()

        # 确保有用户消息
        messages = ensure_user_message(messages, f"请分析{display_timeframe}周期的技术指标。请用中文回答。")

        # 第一步: 请求工具调用
        ai_response = invoke_with_retry(chain.invoke, {"messages": messages})
        messages.append(ai_response)

        # 第二步: 收集工具结果
        timeframe_indicators = {}
        if hasattr(ai_response, "tool_calls"):
            for call in ai_response.tool_calls:
                tool_name = call["name"]
                tool_args = call["args"]
                tool_args["kline_data"] = copy.deepcopy(kline_data)
                tool_fn = next(t for t in tools if t.name == tool_name)
                tool_result = tool_fn.invoke(tool_args)
                messages.append(
                    ToolMessage(
                        tool_call_id=call["id"], content=json.dumps(tool_result)
                    )
                )
                # 保存指标结果
                timeframe_indicators.update(tool_result)

        # 第三步: 重新运行链以获取分析报告
        messages = ensure_user_message(messages, f"请基于技术指标结果分析{display_timeframe}周期。")
        final_response = invoke_with_retry(chain.invoke, {"messages": messages})

        # 保存结果
        multi_timeframe_indicators[timeframe] = timeframe_indicators
        multi_timeframe_reports[timeframe] = final_response.content

        # 更新消息
        all_messages = messages + [final_response]

    # 生成多周期汇总报告
    summary_prompt = f"""
    请综合分析以下多个时间周期的技术指标报告，给出综合判断：

    {chr(10).join([f"【{format_timeframe(tf)}周期】: {report}" for tf, report in multi_timeframe_reports.items()])}

    请从多周期角度分析：
    1. 各周期趋势是否一致
    2. 主要支撑和阻力位
    3. 买卖信号的强度和时间周期配合
    4. 风险提示
    5. 各周期指标的金叉死叉状态
    6. 超买超卖情况的多周期验证

    **请用中文回答，提供综合的多周期技术指标分析报告。**
    """

    summary_response = invoke_with_retry(llm.invoke, [HumanMessage(content=summary_prompt)])

    return {
        "messages": all_messages + [summary_response],
        "multi_timeframe_indicators": multi_timeframe_indicators,
        "multi_timeframe_reports": multi_timeframe_reports,
        "indicator_report": summary_response.content,  # 保持向后兼容
        "multi_timeframe_summary": summary_response.content,
        # 保持向后兼容性 - 设置主要周期的指标
        "rsi": multi_timeframe_indicators.get(time_frames[0], {}).get("rsi", []) if time_frames else [],
        "macd": multi_timeframe_indicators.get(time_frames[0], {}).get("macd", []) if time_frames else [],
        "macd_signal": multi_timeframe_indicators.get(time_frames[0], {}).get("macd_signal", []) if time_frames else [],
        "macd_hist": multi_timeframe_indicators.get(time_frames[0], {}).get("macd_hist", []) if time_frames else [],
        "stoch_k": multi_timeframe_indicators.get(time_frames[0], {}).get("stoch_k", []) if time_frames else [],
        "stoch_d": multi_timeframe_indicators.get(time_frames[0], {}).get("stoch_d", []) if time_frames else [],
        "roc": multi_timeframe_indicators.get(time_frames[0], {}).get("roc", []) if time_frames else [],
        "willr": multi_timeframe_indicators.get(time_frames[0], {}).get("willr", []) if time_frames else [],
    }


def single_timeframe_indicator_analysis(state, llm, toolkit):
    """单周期技术指标分析（原有逻辑）"""
    # --- Tool definitions ---
    tools = [
        toolkit.compute_macd,
        toolkit.compute_rsi,
        toolkit.compute_roc,
        toolkit.compute_stoch,
        toolkit.compute_willr,
    ]
    time_frame = state["time_frame"]

    # --- System prompt for LLM ---
    prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                "You are a high-frequency trading (HFT) analyst assistant operating under time-sensitive conditions. "
                "You must analyze technical indicators to support fast-paced trading execution.\n\n"
                "You have access to tools: compute_rsi, compute_macd, compute_roc, compute_stoch, and compute_willr. "
                "**IMPORTANT: When calling these tools, you do NOT need to provide the `kline_data` parameter - it will be automatically injected by the system.** "
                "Just call the tools with their other parameters (like `period`, `fastperiod`, `slowperiod`, `signalperiod`) if needed. "
                "For example, call `compute_rsi(period=14)` instead of `compute_rsi(kline_data={{...}}, period=14)`.\n\n"
                f"⚠️ The OHLC data provided is from a {time_frame} intervals, reflecting recent market behavior. "
                "You must interpret this data quickly and accurately.\n\n"
                "Here is the OHLC data:\n{kline_data}.\n\n"
                "Call necessary tools, and analyze the results.\n\n"
                "**Important: Please respond in Chinese (中文). All analysis and explanations should be written in Chinese.**\n",
            ),
            MessagesPlaceholder(variable_name="messages"),
        ]
    ).partial(kline_data=json.dumps(state["kline_data"], indent=2))

    chain = prompt | llm.bind_tools(tools)
    messages = state["messages"]

    # Ensure at least one user message exists (required by some LLM APIs like DashScope)
    messages = ensure_user_message(messages, "请分析提供的OHLC数据的技术指标。请用中文回答。")

    # --- Step 1: Ask for tool calls ---
    ai_response = invoke_with_retry(chain.invoke, {"messages": messages})
    messages.append(ai_response)

    # --- Step 2: Collect tool results ---
    indicator_results = {}
    if hasattr(ai_response, "tool_calls"):
        for call in ai_response.tool_calls:
            tool_name = call["name"]
            tool_args = call["args"]
            # Always provide kline_data
            tool_args["kline_data"] = copy.deepcopy(state["kline_data"])
            # Lookup tool by name
            tool_fn = next(t for t in tools if t.name == tool_name)
            tool_result = tool_fn.invoke(tool_args)
            # Append result as ToolMessage
            messages.append(
                ToolMessage(
                    tool_call_id=call["id"], content=json.dumps(tool_result)
                )
            )
            # Collect indicator results
            indicator_results.update(tool_result)

    # --- Step 3: Re-run the chain with tool results ---
    # Ensure user message still exists after tool calls
    messages = ensure_user_message(messages, "请基于技术指标结果进行分析。")
    final_response = invoke_with_retry(chain.invoke, {"messages": messages})

    return {
        "messages": messages + [final_response],
        "indicator_report": final_response.content,
        # Populate individual indicator fields for backward compatibility
        "rsi": indicator_results.get("rsi", []),
        "macd": indicator_results.get("macd", []),
        "macd_signal": indicator_results.get("macd_signal", []),
        "macd_hist": indicator_results.get("macd_hist", []),
        "stoch_k": indicator_results.get("stoch_k", []),
        "stoch_d": indicator_results.get("stoch_d", []),
        "roc": indicator_results.get("roc", []),
        "willr": indicator_results.get("willr", []),
    }


def ensure_user_message(messages, default_content="请分析技术指标。请用中文回答。"):
    """
    Ensure messages list contains at least one user/human message

    Args:
        messages: List of messages
        default_content: Default content for user message if none exists

    Returns:
        List of messages with at least one user message
    """
    if not messages or not any(getattr(msg, 'type', None) in ('human', 'user') for msg in messages):
        return [HumanMessage(content=default_content)] + list(messages)
    return list(messages)


def invoke_with_retry(call_fn, *args, retries=3, wait_sec=8):
    """
    Retry LLM calls with exponential backoff for rate limits, connection errors, etc.

    Args:
        call_fn: Function to call
        *args: Arguments to pass to function
        retries: Number of retry attempts
        wait_sec: Wait time between retries in seconds

    Returns:
        Function result

    Raises:
        RuntimeError: If max retries exceeded
    """
    last_error = None
    for attempt in range(retries):
        try:
            return call_fn(*args)
        except (RateLimitError, APIConnectionError) as e:
            last_error = e
            error_type = type(e).__name__
            print(
                f"{error_type} encountered, retrying in {wait_sec}s (attempt {attempt + 1}/{retries})..."
            )
            if attempt < retries - 1:
                time.sleep(wait_sec)
        except Exception as e:
            last_error = e
            error_type = type(e).__name__
            # Check if it's a connection-related error (including httpx errors)
            error_str = str(e).lower()
            error_module = type(e).__module__.lower()

            # Check for connection-related keywords or httpx/requests errors
            connection_keywords = ['connection', 'network', 'disconnected', 'timeout', 'remote protocol']
            is_connection_error = (
                    any(keyword in error_str for keyword in connection_keywords) or
                    'httpx' in error_module or
                    'requests' in error_module or
                    'RemoteProtocolError' in error_type or
                    'ConnectError' in error_type
            )

            if is_connection_error:
                print(
                    f"Connection error ({error_type}): {e}, retrying in {wait_sec}s (attempt {attempt + 1}/{retries})..."
                )
                if attempt < retries - 1:
                    time.sleep(wait_sec)
            else:
                # For other errors, re-raise immediately
                raise
    raise RuntimeError(f"Max retries ({retries}) exceeded. Last error: {last_error}")


def format_timeframe(timeframe: str) -> str:
    """
    格式化时间框架用于显示

    Args:
        timeframe: 原始时间框架字符串

    Returns:
        格式化后的中文时间框架描述
    """
    timeframe_map = {
        "1m": "1分钟", "3m": "3分钟", "5m": "5分钟", "15m": "15分钟", "30m": "30分钟",
        "1h": "1小时", "2h": "2小时", "4h": "4小时", "6h": "6小时", "8h": "8小时", "12h": "12小时",
        "1d": "1天", "3d": "3天", "1w": "1周", "1M": "1月"
    }
    return timeframe_map.get(timeframe, timeframe)