"""
Agent for multi-timeframe trend analysis in high-frequency trading (HFT) context.
Uses LLM and toolkit to generate and interpret trendline charts for short-term prediction.
"""

import json
import time

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

# RateLimitError may come from OpenAI or compatible APIs
try:
    from openai import RateLimitError
except ImportError:
    # Fallback for compatible APIs
    RateLimitError = Exception


# --- Retry wrapper for LLM invocation ---
def invoke_with_retry(call_fn, *args, retries=3, wait_sec=4):
    """
    Retry a function call with exponential backoff for rate limits or errors.
    """
    for attempt in range(retries):
        try:
            result = call_fn(*args)
            return result
        except RateLimitError:
            print(
                f"Rate limit hit, retrying in {wait_sec}s (attempt {attempt + 1}/{retries})..."
            )
        except Exception as e:
            print(
                f"Other error: {e}, retrying in {wait_sec}s (attempt {attempt + 1}/{retries})..."
            )
        # Only sleep if not the last attempt
        if attempt < retries - 1:
            time.sleep(wait_sec)
    raise RuntimeError("Max retries exceeded")


def create_trend_agent(tool_llm, graph_llm, toolkit):
    """
    Create a trend analysis agent node for multi-timeframe HFT analysis.
    """

    def trend_agent_node(state):
        # 检查是否有多周期数据
        if "multi_timeframe_data" in state and state["multi_timeframe_data"]:
            return multi_timeframe_trend_analysis(state, tool_llm, graph_llm, toolkit)
        else:
            return single_timeframe_trend_analysis(state, tool_llm, graph_llm, toolkit)

    return trend_agent_node


def multi_timeframe_trend_analysis(state, tool_llm, graph_llm, toolkit):
    """多周期趋势分析"""
    multi_timeframe_data = state["multi_timeframe_data"]
    time_frames = state["time_frames"]
    stock_name = state["stock_name"]

    tools = [toolkit.generate_trend_image]

    multi_timeframe_trends = {}
    all_messages = state.get("messages", [])

    # 为每个时间周期分析趋势
    for timeframe in time_frames:
        if timeframe not in multi_timeframe_data:
            continue

        kline_data = multi_timeframe_data[timeframe]
        display_timeframe = format_timeframe(timeframe)

        # 检查是否有预生成的趋势图像
        trend_image_b64 = None
        if "multi_timeframe_trends" in state and timeframe in state["multi_timeframe_trends"]:
            trend_image_b64 = state["multi_timeframe_trends"][timeframe].get("trend_image")

        messages = all_messages.copy()

        # --- 如果没有预生成图像，使用工具生成 ---
        if not trend_image_b64:
            print(f"为 {timeframe} 周期生成趋势图表...")

            # 系统提示词
            system_prompt = (
                "您是一个K线趋势形态识别助手，在高频交易环境中操作。"
                "您必须首先使用提供的`kline_data`调用工具`generate_trend_image`。"
                "图表生成后，分析图像中的支撑/阻力趋势线和已知的K线形态。"
                "然后才能继续预测短期趋势（向上、向下或横盘）。"
                "在生成和分析图像之前不要做任何预测。\n\n"
                "**重要提示: 请用中文回答。所有趋势分析和解释请使用中文。**"
            )

            # 组合第一轮的消息
            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(
                    content=f"这是近期的K线数据:\n{json.dumps(kline_data, indent=2)}"
                ),
            ]

            # 准备工具链
            chain = tool_llm.bind_tools(tools)

            # 第一步: 让LLM决定是否调用generate_trend_image
            ai_response = invoke_with_retry(chain.invoke, messages)
            messages.append(ai_response)

            # 第二步: 处理工具调用 (generate_trend_image)
            if hasattr(ai_response, "tool_calls"):
                for call in ai_response.tool_calls:
                    tool_name = call["name"]
                    tool_args = call["args"]
                    tool_args["kline_data"] = kline_data.copy()
                    tool_fn = next(t for t in tools if t.name == tool_name)
                    tool_result = tool_fn.invoke(tool_args)
                    trend_image_b64 = tool_result.get("trend_image")
                    messages.append(
                        ToolMessage(
                            tool_call_id=call["id"], content=json.dumps(tool_result)
                        )
                    )
        else:
            print(f"使用预生成的 {timeframe} 周期趋势图表")

        # 第三步: 使用图像进行视觉分析
        if trend_image_b64:
            image_prompt = [
                {
                    "type": "text",
                    "text": (
                        f"这个K线（{display_timeframe}周期）图表包含了自动趋势线：**绿色线**是支撑线，**红色线**是阻力线，两者都基于近期收盘价得出。\n\n"
                        "分析价格如何与这些线互动——K线是在反弹、突破还是在它们之间压缩？\n\n"
                        "基于趋势线斜率、间距和近期K线行为，预测可能的短期趋势：**向上**、**向下**或**横盘**。"
                        "用预测、推理、信号来支持您的预测。\n\n"
                        "**请用中文回答。所有分析请使用中文。**"
                    ),
                },
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{trend_image_b64}"},
                },
            ]

            final_response = invoke_with_retry(
                graph_llm.invoke,
                [
                    SystemMessage(
                        content="您是一个K线趋势形态识别助手，在高频交易环境中操作。"
                                "您的任务是分析带有支撑和阻力趋势线注释的K线图表。\n\n"
                                "**重要提示: 请用中文回答。所有趋势分析和解释请使用中文。**"
                    ),
                    HumanMessage(content=image_prompt),
                ],
            )
        else:
            # 如果没有生成图像，回退到基于消息的推理
            final_response = invoke_with_retry(chain.invoke, messages)

        # 保存结果
        multi_timeframe_trends[timeframe] = {
            "trend_report": final_response.content,
            "trend_image": trend_image_b64,
            "trend_image_filename": f"trend_graph_{timeframe}.png",
            "trend_image_description": "带有支撑/阻力线的趋势增强K线图表" if trend_image_b64 else None
        }

        # 更新消息
        all_messages = messages + [final_response]

    # 生成多周期趋势汇总报告
    summary_prompt = f"""
    请综合分析以下多个时间周期的趋势分析报告：

    {chr(10).join([f"{format_timeframe(tf)}周期: {trends['trend_report']}" for tf, trends in multi_timeframe_trends.items()])}

    请从多周期角度分析：
    1. 各周期趋势方向的一致性
    2. 主要支撑和阻力位的多周期验证
    3. 趋势强度的周期分布
    4. 多周期趋势配合的交易时机

    **请用中文回答，提供综合的多周期趋势分析报告。**
    """

    summary_response = invoke_with_retry(graph_llm.invoke, [HumanMessage(content=summary_prompt)])

    return {
        "messages": all_messages + [summary_response],
        "multi_timeframe_trends": multi_timeframe_trends,
        "trend_report": summary_response.content,  # 保持向后兼容
        "trend_image": multi_timeframe_trends[time_frames[0]].get("trend_image") if time_frames else None,  # 主要周期的图像
    }


def single_timeframe_trend_analysis(state, tool_llm, graph_llm, toolkit):
    """单周期趋势分析（原有逻辑）"""
    # --- Tool definitions ---
    tools = [toolkit.generate_trend_image]
    time_frame = state["time_frame"]

    # --- Check for precomputed image in state ---
    trend_image_b64 = state.get("trend_image")

    messages = []

    # --- If no precomputed image, fall back to tool generation ---
    if not trend_image_b64:
        print("No precomputed trend image found in state, generating with tool...")

        # --- System prompt for LLM ---
        system_prompt = (
            "You are a K-line trend pattern recognition assistant operating in a high-frequency trading context. "
            "You must first call the tool `generate_trend_image` using the provided `kline_data`. "
            "Once the chart is generated, analyze the image for support/resistance trendlines and known candlestick patterns. "
            "Only then should you proceed to make a prediction about the short-term trend (upward, downward, or sideways). "
            "Do not make any predictions before generating and analyzing the image.\n\n"
            "**Important: Please respond in Chinese (中文). All trend analysis and explanations should be written in Chinese.**"
        )

        # --- Compose messages for the first round ---
        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(
                content=f"Here is the recent kline data:\n{json.dumps(state['kline_data'], indent=2)}"
            ),
        ]

        # --- Prepare tool chain ---
        chain = tool_llm.bind_tools(tools)

        # --- Step 1: Let LLM decide if it wants to call generate_trend_image ---
        ai_response = invoke_with_retry(chain.invoke, messages)
        messages.append(ai_response)

        # --- Step 2: Handle tool call (generate_trend_image) ---
        if hasattr(ai_response, "tool_calls"):
            for call in ai_response.tool_calls:
                tool_name = call["name"]
                tool_args = call["args"]
                # Always provide kline_data
                import copy
                tool_args["kline_data"] = copy.deepcopy(state["kline_data"])
                tool_fn = next(t for t in tools if t.name == tool_name)
                tool_result = tool_fn.invoke(tool_args)
                trend_image_b64 = tool_result.get("trend_image")
                messages.append(
                    ToolMessage(
                        tool_call_id=call["id"], content=json.dumps(tool_result)
                    )
                )
    else:
        print("Using precomputed trend image from state")

    # --- Step 3: Vision analysis with image (precomputed or generated) ---
    if trend_image_b64:
        image_prompt = [
            {
                "type": "text",
                "text": (
                    f"This candlestick ({time_frame} K-line) chart includes automated trendlines: the **blue line** is support, and the **red line** is resistance, both derived from recent closing prices.\n\n"
                    "Analyze how price interacts with these lines — are candles bouncing off, breaking through, or compressing between them?\n\n"
                    "Based on trendline slope, spacing, and recent K-line behavior, predict the likely short-term trend: **upward**, **downward**, or **sideways**. "
                    "Support your prediction with respect to prediction, reasoning, signals.\n\n"
                    "**Please respond in Chinese (中文). All analysis should be written in Chinese.**"
                ),
            },
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/png;base64,{trend_image_b64}"},
            },
        ]

        final_response = invoke_with_retry(
            graph_llm.invoke,
            [
                SystemMessage(
                    content="You are a K-line trend pattern recognition assistant operating in a high-frequency trading context. "
                            "Your task is to analyze candlestick charts annotated with support and resistance trendlines.\n\n"
                            "**Important: Please respond in Chinese (中文). All trend analysis and explanations should be written in Chinese.**"
                ),
                HumanMessage(content=image_prompt),
            ],
        )
    else:
        # If no image was generated, fall back to reasoning with messages
        final_response = invoke_with_retry(chain.invoke, messages)

    return {
        "messages": messages + [final_response],
        "trend_report": final_response.content,
        "trend_image": trend_image_b64,
        "trend_image_filename": "trend_graph.png",
        "trend_image_description": (
            "Trend-enhanced candlestick chart with support/resistance lines"
            if trend_image_b64
            else None
        ),
    }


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