import copy
import json
import time

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

# RateLimitError may come from OpenAI or compatible APIs
try:
    from openai import RateLimitError
except ImportError:
    # Fallback for compatible APIs
    RateLimitError = Exception


def invoke_tool_with_retry(tool_fn, tool_args, retries=3, wait_sec=4):
    """
    Invoke a tool function with retries if the result is missing an image.
    """
    for attempt in range(retries):
        result = tool_fn.invoke(tool_args)
        img_b64 = result.get("pattern_image")
        if img_b64:
            return result
        print(
            f"Tool returned no image, retrying in {wait_sec}s (attempt {attempt + 1}/{retries})..."
        )
        time.sleep(wait_sec)
    raise RuntimeError("Tool failed to generate image after multiple retries")


def create_pattern_agent(tool_llm, graph_llm, toolkit):
    """
    Create a pattern recognition agent node for multi-timeframe candlestick pattern analysis.
    """

    def pattern_agent_node(state):
        # 检查是否有多周期数据
        if "multi_timeframe_data" in state and state["multi_timeframe_data"]:
            return multi_timeframe_pattern_analysis(state, tool_llm, graph_llm, toolkit)
        else:
            return single_timeframe_pattern_analysis(state, tool_llm, graph_llm, toolkit)

    return pattern_agent_node


def multi_timeframe_pattern_analysis(state, tool_llm, graph_llm, toolkit):
    """多周期K线形态分析"""
    multi_timeframe_data = state["multi_timeframe_data"]
    time_frames = state["time_frames"]
    stock_name = state["stock_name"]

    tools = [toolkit.generate_kline_image]

    multi_timeframe_patterns = {}
    all_messages = state.get("messages", [])

    # 经典K线形态定义
    pattern_text = """
    请参考以下经典K线形态：

    1. 头肩底形态: 三个低点，中间的最低，对称结构，通常预示上涨趋势
    2. 双底形态: 两个相似的低点，中间有反弹，形成'W'形状
    3. 圆底形态: 价格逐渐下跌后逐渐上涨，形成'U'形状
    4. 潜伏底形态: 横向整理后突然向上突破
    5. 下降楔形: 价格向下收窄，通常向上突破
    6. 上升楔形: 价格缓慢上升但收敛，通常向下突破
    7. 上升三角形: 上升的支撑线和水平的阻力线，通常向上突破
    8. 下降三角形: 下降的阻力线和水平的支撑线，通常向下突破
    9. 看涨旗形: 急剧上涨后价格短暂向下整理，然后继续上涨
    10. 看跌旗形: 急剧下跌后价格短暂向上整理，然后继续下跌
    11. 矩形整理: 价格在水平支撑和阻力之间波动
    12. 岛形反转: 两个相反方向的跳空缺口形成孤立的价格岛
    13. V形反转: 急剧下跌后急剧恢复，或反之
    14. 圆弧顶/圆弧底: 逐渐见顶或见底，形成弧形形态
    15. 扩散三角形: 高点和低点越来越宽，表明波动加剧
    16. 对称三角形: 高点和低点向顶点收敛，通常随后突破
    17. 早晨之星: 下跌趋势中的看涨反转形态
    18. 黄昏之星: 上涨趋势中的看跌反转形态
    19. 看涨吞没: 阳线完全吞没前一根阴线
    20. 看跌吞没: 阴线完全吞没前一根阳线
    21. 锤头线: 下跌趋势中的看涨反转信号
    22. 上吊线: 上涨趋势中的看跌反转信号
    23. 乌云盖顶: 上涨趋势中的看跌反转形态
    24. 刺透形态: 下跌趋势中的看涨反转形态
    """

    print(f"\n开始多周期K线形态分析，共 {len(time_frames)} 个周期...")

    # --- Retry wrapper for LLM invocation ---
    def invoke_with_retry(call_fn, *args, retries=3, wait_sec=8):
        for attempt in range(retries):
            try:
                return call_fn(*args)
            except RateLimitError:
                print(
                    f"Rate limit hit, retrying in {wait_sec}s (attempt {attempt + 1}/{retries})..."
                )
                time.sleep(wait_sec)
            except Exception as e:
                print(
                    f"Other error: {e}, retrying in {wait_sec}s (attempt {attempt + 1}/{retries})..."
                )
                time.sleep(wait_sec)
        raise RuntimeError("Max retries exceeded")

    # 为每个时间周期分析形态
    for i, timeframe in enumerate(time_frames):
        if timeframe not in multi_timeframe_data:
            continue

        kline_data = multi_timeframe_data[timeframe]
        display_timeframe = format_timeframe(timeframe)

        print(f"[{i + 1}/{len(time_frames)}] 分析 {display_timeframe} 周期形态...")

        # 检查是否有预生成的图像
        pattern_image_b64 = None
        if "multi_timeframe_patterns" in state and timeframe in state["multi_timeframe_patterns"]:
            pattern_image_b64 = state["multi_timeframe_patterns"][timeframe].get("pattern_image")

        messages = all_messages.copy()

        # --- Retry wrapper for LLM invocation ---
        def invoke_with_retry(call_fn, *args, retries=3, wait_sec=8):
            for attempt in range(retries):
                try:
                    return call_fn(*args)
                except RateLimitError:
                    print(
                        f"Rate limit hit, retrying in {wait_sec}s (attempt {attempt + 1}/{retries})..."
                    )
                    time.sleep(wait_sec)
                except Exception as e:
                    print(
                        f"Other error: {e}, retrying in {wait_sec}s (attempt {attempt + 1}/{retries})..."
                    )
                    time.sleep(wait_sec)
            raise RuntimeError("Max retries exceeded")

        # --- 如果没有预生成图像，使用工具生成 ---
        if not pattern_image_b64:
            print(f"  生成 {display_timeframe} 周期K线图表...")

            # 系统提示词
            prompt = ChatPromptTemplate.from_messages([
                (
                    "system",
                    "您是一个交易形态识别助手，负责识别经典的高频交易形态。"
                    "您可以访问工具: generate_kline_image。"
                    "通过提供适当的参数如`kline_data`来使用它\n\n"
                    "图表生成后，将其与经典形态描述进行比较，确定是否存在任何已知形态。\n\n"
                    "**重要提示: 请用中文回答。所有形态分析和解释请使用中文。**\n"
                ),
                MessagesPlaceholder(variable_name="messages"),
            ]).partial(kline_data=json.dumps(kline_data, indent=2))

            chain = prompt | tool_llm.bind_tools(tools)

            # 第一步: 第一次LLM调用以决定工具使用
            ai_response = invoke_with_retry(chain.invoke, messages)
            messages.append(ai_response)

            # 第二步: 处理工具调用 (generate_kline_image)
            if hasattr(ai_response, "tool_calls"):
                for call in ai_response.tool_calls:
                    tool_name = call["name"]
                    tool_args = call["args"]
                    tool_args["kline_data"] = copy.deepcopy(kline_data)
                    tool_fn = next(t for t in tools if t.name == tool_name)
                    tool_result = invoke_tool_with_retry(tool_fn, tool_args)
                    pattern_image_b64 = tool_result.get("pattern_image")
                    messages.append(
                        ToolMessage(
                            tool_call_id=call["id"], content=json.dumps(tool_result)
                        )
                    )
                    print(f"  ✅ {display_timeframe}周期K线图表生成成功")
        else:
            print(f"  使用预生成的 {display_timeframe} 周期K线图表")

        # 第三步: 使用图像进行视觉分析
        if pattern_image_b64:
            image_prompt = [
                {
                    "type": "text",
                    "text": (
                        f"这是从近期OHLC市场数据生成的{display_timeframe}K线图表，交易对为{stock_name}。\n\n"
                        f"{pattern_text}\n\n"
                        "请仔细分析图表，确定是否匹配任何列出的形态。"
                        "请清晰命名匹配的形态，并根据以下要点详细解释您的推理：\n"
                        "1. 形态的结构特征和完整性\n"
                        "2. 趋势背景和位置关系\n"
                        "3. 成交量配合情况（如果可见）\n"
                        "4. 形态的可靠性和突破信号\n"
                        "5. 潜在的价格目标和风险\n\n"
                        "如果未发现明显形态，请说明当前的市场结构和可能的后续发展。\n\n"
                        "**请用中文回答。所有分析请使用中文。**"
                    ),
                },
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{pattern_image_b64}"},
                },
            ]

            final_response = invoke_with_retry(
                graph_llm.invoke,
                [
                    SystemMessage(
                        content="您是一个专业的交易形态识别助手，负责分析K线图表。"
                                "您需要准确识别各种经典K线形态，并提供详细的分析和推理。\n\n"
                                "**重要提示: 请用中文回答。所有形态分析和解释请使用中文。**"
                    ),
                    HumanMessage(content=image_prompt),
                ],
            )
            print(f"  ✅ {display_timeframe}周期形态分析完成")
        else:
            # 如果没有生成图像，回退到基于消息的推理
            print(f"  ⚠️ {display_timeframe}周期无图像，使用文本分析")
            final_response = invoke_with_retry(chain.invoke, messages)

        # 保存结果
        multi_timeframe_patterns[timeframe] = {
            "pattern_report": final_response.content,
            "pattern_image": pattern_image_b64,
            "pattern_image_filename": f"kline_chart_{timeframe}.png",
            "pattern_image_description": f"{display_timeframe}周期K线图表"
        }

        # 更新消息
        all_messages = messages + [final_response]

    # 生成多周期形态汇总报告
    print("\n生成多周期形态汇总报告...")

    summary_prompt = f"""
    请综合分析以下多个时间周期的K线形态识别报告，提供综合的多周期形态分析：

    {chr(10).join([f"【{format_timeframe(tf)}周期】:{chr(10)}{patterns['pattern_report']}{chr(10)}" for tf, patterns in multi_timeframe_patterns.items()])}

    请从多周期角度分析以下要点：

    1. **形态一致性分析**:
       - 各周期是否存在共同的形态主题？
       - 形态在不同周期中的确认程度如何？
       - 是否存在周期间的形态共振？

    2. **时间框架关系**:
       - 大周期形态对小周期的影响
       - 小周期形态对大周期的预示作用
       - 各周期形态的时间配合关系

    3. **交易信号强度**:
       - 多周期形态确认的交易信号强度
       - 形态突破的可靠性和时机
       - 风险收益比的评估

    4. **关键观察点**:
       - 需要重点关注的价格水平
       - 可能的突破或反转信号
       - 形态失败的风险提示

    5. **综合建议**:
       - 基于多周期形态分析的交易建议
       - 仓位管理和风险控制建议
       - 后续需要关注的形态发展

    **请用中文回答，提供专业、详细的多周期形态综合分析报告。**
    """

    summary_response = invoke_with_retry(graph_llm.invoke, [HumanMessage(content=summary_prompt)])
    print("✅ 多周期形态汇总报告生成完成")

    return {
        "messages": all_messages + [summary_response],
        "multi_timeframe_patterns": multi_timeframe_patterns,
        "pattern_report": summary_response.content,  # 保持向后兼容
        "pattern_image": multi_timeframe_patterns[time_frames[0]].get("pattern_image") if time_frames else None,
        # 主要周期的图像
        "pattern_image_filename": "kline_chart.png",  # 保持兼容性
        "pattern_image_description": "多周期K线形态分析图表"
    }


def single_timeframe_pattern_analysis(state, tool_llm, graph_llm, toolkit):
    """单周期K线形态分析（原有逻辑）"""
    # --- Tool and pattern definitions ---
    tools = [toolkit.generate_kline_image]
    time_frame = state["time_frame"]
    stock_name = state.get("stock_name", "加密货币")

    # 增强的形态定义文本
    pattern_text = """
    请参考以下经典K线形态：

    1. 头肩底形态: 三个低点，中间的最低，对称结构，通常预示上涨趋势
    2. 双底形态: 两个相似的低点，中间有反弹，形成'W'形状
    3. 圆底形态: 价格逐渐下跌后逐渐上涨，形成'U'形状
    4. 潜伏底形态: 横向整理后突然向上突破
    5. 下降楔形: 价格向下收窄，通常向上突破
    6. 上升楔形: 价格缓慢上升但收敛，通常向下突破
    7. 上升三角形: 上升的支撑线和水平的阻力线，通常向上突破
    8. 下降三角形: 下降的阻力线和水平的支撑线，通常向下突破
    9. 看涨旗形: 急剧上涨后价格短暂向下整理，然后继续上涨
    10. 看跌旗形: 急剧下跌后价格短暂向上整理，然后继续下跌
    11. 矩形整理: 价格在水平支撑和阻力之间波动
    12. 岛形反转: 两个相反方向的跳空缺口形成孤立的价格岛
    13. V形反转: 急剧下跌后急剧恢复，或反之
    14. 圆弧顶/圆弧底: 逐渐见顶或见底，形成弧形形态
    15. 扩散三角形: 高点和低点越来越宽，表明波动加剧
    16. 对称三角形: 高点和低点向顶点收敛，通常随后突破
    17. 早晨之星: 下跌趋势中的看涨反转形态
    18. 黄昏之星: 上涨趋势中的看跌反转形态
    19. 看涨吞没: 阳线完全吞没前一根阴线
    20. 看跌吞没: 阴线完全吞没前一根阳线
    21. 锤头线: 下跌趋势中的看涨反转信号
    22. 上吊线: 上涨趋势中的看跌反转信号
    23. 乌云盖顶: 上涨趋势中的看跌反转形态
    24. 刺透形态: 下跌趋势中的看涨反转形态
    """

    # --- Check for precomputed image in state ---
    pattern_image_b64 = state.get("pattern_image")

    # --- Retry wrapper for LLM invocation ---
    def invoke_with_retry(call_fn, *args, retries=3, wait_sec=8):
        for attempt in range(retries):
            try:
                return call_fn(*args)
            except RateLimitError:
                print(
                    f"Rate limit hit, retrying in {wait_sec}s (attempt {attempt + 1}/{retries})..."
                )
                time.sleep(wait_sec)
            except Exception as e:
                print(
                    f"Other error: {e}, retrying in {wait_sec}s (attempt {attempt + 1}/{retries})..."
                )
                time.sleep(wait_sec)
        raise RuntimeError("Max retries exceeded")

    messages = state.get("messages", [])

    # --- If no precomputed image, fall back to tool generation ---
    if not pattern_image_b64:
        print(
            "No precomputed pattern image found in state, generating with tool..."
        )

        # --- System prompt setup for tool generation ---
        prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "You are a trading pattern recognition assistant tasked with identifying classical high-frequency trading patterns. "
                    "You have access to tool: generate_kline_image. "
                    "Use it by providing appropriate arguments like `kline_data`\n\n"
                    "Once the chart is generated, compare it to classical pattern descriptions and determine if any known pattern is present.\n\n"
                    "**Important: Please respond in Chinese (中文). All pattern analysis and explanations should be written in Chinese.**\n",
                ),
                MessagesPlaceholder(variable_name="messages"),
            ]
        ).partial(kline_data=json.dumps(state["kline_data"], indent=2))

        chain = prompt | tool_llm.bind_tools(tools)

        # --- Step 1: First LLM call to determine tool usage ---
        ai_response = invoke_with_retry(chain.invoke, messages)
        messages.append(ai_response)

        # --- Step 2: Handle tool call (generate_kline_image) ---
        if hasattr(ai_response, "tool_calls"):
            for call in ai_response.tool_calls:
                tool_name = call["name"]
                tool_args = call["args"]
                # Always provide kline_data
                tool_args["kline_data"] = copy.deepcopy(state["kline_data"])
                tool_fn = next(t for t in tools if t.name == tool_name)
                tool_result = invoke_tool_with_retry(tool_fn, tool_args)
                pattern_image_b64 = tool_result.get("pattern_image")
                messages.append(
                    ToolMessage(
                        tool_call_id=call["id"], content=json.dumps(tool_result)
                    )
                )
    else:
        print("Using precomputed pattern image from state")

    # --- Step 3: Vision analysis with image (precomputed or generated) ---
    if pattern_image_b64:
        image_prompt = [
            {
                "type": "text",
                "text": (
                    f"这是从近期OHLC市场数据生成的{time_frame}K线图表，交易对为{stock_name}。\n\n"
                    f"{pattern_text}\n\n"
                    "请仔细分析图表，确定是否匹配任何列出的形态。"
                    "请清晰命名匹配的形态，并根据以下要点详细解释您的推理：\n"
                    "1. 形态的结构特征和完整性\n"
                    "2. 趋势背景和位置关系\n"
                    "3. 成交量配合情况（如果可见）\n"
                    "4. 形态的可靠性和突破信号\n"
                    "5. 潜在的价格目标和风险\n\n"
                    "如果未发现明显形态，请说明当前的市场结构和可能的后续发展。\n\n"
                    "**Please respond in Chinese (中文). All analysis should be written in Chinese.**"
                ),
            },
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/png;base64,{pattern_image_b64}"},
            },
        ]

        final_response = invoke_with_retry(
            graph_llm.invoke,
            [
                SystemMessage(
                    content="You are a professional trading pattern recognition assistant tasked with analyzing candlestick charts.\n\n**Important: Please respond in Chinese (中文). All pattern analysis and explanations should be written in Chinese.**"
                ),
                HumanMessage(content=image_prompt),
            ],
        )
    else:
        # If no image was generated, fall back to reasoning with messages
        final_response = invoke_with_retry(chain.invoke, messages)

    return {
        "messages": messages + [final_response],
        "pattern_report": final_response.content,
        "pattern_image": pattern_image_b64,
        "pattern_image_filename": "kline_chart.png",
        "pattern_image_description": "Candlestick chart for pattern analysis"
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


def analyze_pattern_consistency(multi_timeframe_patterns: dict) -> dict:
    """
    分析多周期形态一致性

    Args:
        multi_timeframe_patterns: 多周期形态分析结果

    Returns:
        一致性分析结果
    """
    if not multi_timeframe_patterns:
        return {
            "consistency_level": "UNKNOWN",
            "consistency_description": "无多周期形态数据",
            "bullish_patterns": 0,
            "bearish_patterns": 0,
            "neutral_patterns": 0
        }

    # 形态关键词分类
    bullish_patterns_keywords = [
        "头肩底", "双底", "圆底", "潜伏底", "下降楔形", "上升三角形",
        "看涨旗形", "早晨之星", "看涨吞没", "锤头线", "刺透形态"
    ]

    bearish_patterns_keywords = [
        "头肩顶", "双顶", "圆顶", "上升楔形", "下降三角形", "看跌旗形",
        "黄昏之星", "看跌吞没", "上吊线", "乌云盖顶"
    ]

    bullish_count = 0
    bearish_count = 0
    neutral_count = 0

    for timeframe, pattern_data in multi_timeframe_patterns.items():
        report_text = pattern_data.get("pattern_report", "").lower()

        # 检查看涨形态关键词
        bullish_found = any(keyword in report_text for keyword in bullish_patterns_keywords)
        # 检查看跌形态关键词
        bearish_found = any(keyword in report_text for keyword in bearish_patterns_keywords)

        if bullish_found and not bearish_found:
            bullish_count += 1
        elif bearish_found and not bullish_found:
            bearish_count += 1
        else:
            neutral_count += 1

    total_timeframes = len(multi_timeframe_patterns)

    # 计算一致性水平
    max_align = max(bullish_count, bearish_count, neutral_count)
    consistency_ratio = max_align / total_timeframes if total_timeframes > 0 else 0

    if consistency_ratio >= 0.7:
        consistency_level = "HIGH"
    elif consistency_ratio >= 0.5:
        consistency_level = "MEDIUM"
    else:
        consistency_level = "LOW"

    # 生成一致性描述
    if bullish_count == total_timeframes:
        consistency_description = "所有周期一致显示看涨形态"
    elif bearish_count == total_timeframes:
        consistency_description = "所有周期一致显示看跌形态"
    elif bullish_count > bearish_count and bullish_count > neutral_count:
        consistency_description = f"多数周期显示看涨形态 ({bullish_count}/{total_timeframes})"
    elif bearish_count > bullish_count and bearish_count > neutral_count:
        consistency_description = f"多数周期显示看跌形态 ({bearish_count}/{total_timeframes})"
    else:
        consistency_description = f"周期形态观点分化 (看涨{bullish_count}, 看跌{bearish_count}, 中性{neutral_count})"

    return {
        "consistency_level": consistency_level,
        "consistency_description": consistency_description,
        "bullish_patterns": bullish_count,
        "bearish_patterns": bearish_count,
        "neutral_patterns": neutral_count,
        "total_timeframes": total_timeframes,
        "consistency_ratio": consistency_ratio
    }


# 保持向后兼容的辅助函数
def create_pattern_agent_legacy(tool_llm, graph_llm, toolkit):
    """
    保持向后兼容的模式代理创建函数
    """
    return create_pattern_agent(tool_llm, graph_llm, toolkit)