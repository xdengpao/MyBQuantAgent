"""
Agent for making final trade decisions in high-frequency trading (HFT) context.
Supports both single timeframe and multi-timeframe analysis.
Combines indicator, pattern, and trend reports to issue a LONG or SHORT order.
"""

import json
import re


def create_final_trade_decider(llm):
    """
    Create a trade decision agent node for multi-timeframe analysis.
    The agent uses LLM to synthesize multiple timeframe reports and outputs a final trade decision.
    """

    def trade_decision_node(state) -> dict:
        # 检查是否有多周期数据
        if "multi_timeframe_reports" in state and state["multi_timeframe_reports"]:
            return multi_timeframe_decision(state, llm)
        else:
            return single_timeframe_decision(state, llm)

    return trade_decision_node


def multi_timeframe_decision(state, llm):
    """多周期综合分析交易决策"""
    # 获取多周期报告
    multi_timeframe_reports = state.get("multi_timeframe_reports", {})
    multi_timeframe_patterns = state.get("multi_timeframe_patterns", {})
    multi_timeframe_trends = state.get("multi_timeframe_trends", {})

    time_frames = state.get("time_frames", [])
    stock_name = state.get("stock_name", "加密货币")

    # 获取单周期报告（保持兼容性）
    indicator_report = state.get("indicator_report", "")
    pattern_report = state.get("pattern_report", "")
    trend_report = state.get("trend_report", "")

    # 构建多周期报告字符串
    reports_text = ""

    # 技术指标报告
    if multi_timeframe_reports:
        reports_text += "【多周期技术指标分析】\n"
        for timeframe in time_frames:
            if timeframe in multi_timeframe_reports:
                display_tf = format_timeframe(timeframe)
                reports_text += f"\n{display_tf}周期:\n{multi_timeframe_reports[timeframe]}\n"
    elif indicator_report:
        reports_text += f"【技术指标分析】\n{indicator_report}\n\n"

    # 形态分析报告
    if multi_timeframe_patterns:
        reports_text += "\n【多周期K线形态识别】\n"
        for timeframe in time_frames:
            if timeframe in multi_timeframe_patterns:
                display_tf = format_timeframe(timeframe)
                pattern_data = multi_timeframe_patterns[timeframe]
                if "pattern_report" in pattern_data:
                    reports_text += f"\n{display_tf}周期:\n{pattern_data['pattern_report']}\n"
    elif pattern_report:
        reports_text += f"【K线形态识别】\n{pattern_report}\n\n"

    # 趋势分析报告
    if multi_timeframe_trends:
        reports_text += "\n【多周期趋势分析】\n"
        for timeframe in time_frames:
            if timeframe in multi_timeframe_trends:
                display_tf = format_timeframe(timeframe)
                trend_data = multi_timeframe_trends[timeframe]
                if "trend_report" in trend_data:
                    reports_text += f"\n{display_tf}周期:\n{trend_data['trend_report']}\n"
    elif trend_report:
        reports_text += f"【趋势分析】\n{trend_report}\n\n"

    # 多周期综合分析提示词
    prompt = f"""
    您是一个高频量化交易分析师，需要对{stock_name}进行多周期综合分析并做出立即执行指令：**LONG** 或 **SHORT**。⚠️ 由于HFT限制，禁止HOLD。

    **重要提示: 请用中文回答。所有分析、决策和解释请使用中文。**

    您需要综合分析以下多个时间周期的技术报告：

    {reports_text}

    ### 🎯 多周期决策策略

    1. **周期一致性原则**: 
       - 当多个周期信号一致时，信号强度最高
       - 大周期趋势决定主要方向，小周期提供精确入场时机
       - 三个以上周期一致：强烈信号
       - 两个周期一致：中等信号
       - 周期冲突：谨慎操作

    2. **时间框架优先级**: 
       - 大周期（1d, 1w）决定主要趋势方向
       - 中周期（4h, 1h）提供交易时机确认
       - 小周期（15m, 5m）提供精确入场点

    3. **信号强度评估**:
       - 技术指标一致性（RSI, MACD, 随机指标等）
       - 形态突破的有效性
       - 趋势线的支撑/阻力有效性
       - 成交量配合情况

    4. **风险控制**:
       - 根据多周期波动率调整仓位
       - 设置基于多周期支撑阻力的止损位
       - 考虑不同周期的波动特性

    5. **周期冲突处理**:
       - 大周期向上，小周期向下：等待小周期回调后做多
       - 大周期向下，小周期向上：等待小周期反弹后做空
       - 所有周期方向不明：保持观望或轻仓操作

    ### 📊 多周期分析要点

    - **趋势一致性**: 评估各周期趋势方向是否一致
    - **指标共振**: 检查各周期技术指标是否产生共振
    - **形态确认**: 重要形态是否在多个周期得到确认
    - **关键价位**: 识别多周期共同的关键支撑阻力位
    - **时间配合**: 各周期信号的时间配合关系

    ### 🚨 风险提示

    - 避免在周期信号冲突时重仓操作
    - 注意大周期趋势的持续性
    - 关注小周期的假突破风险
    - 考虑市场整体情绪和基本面

    ### 📈 输出格式 (JSON格式，用于系统解析):
    **注意: 所有文本字段请使用中文**

    {{
        "analysis_summary": "多周期综合分析总结",
        "timeframe_alignment": {{
            "alignment_level": "<HIGH/MEDIUM/LOW>",
            "alignment_description": "各周期一致性描述"
        }},
        "primary_trend": "<UPWARD/DOWNWARD/SIDEWAYS>",
        "decision": "<LONG/SHORT/HOLD>",
        "confidence_level": "<HIGH/MEDIUM/LOW>",
        "entry_timing": "<IMMEDIATE/WAIT_FOR_CONFIRMATION>",
        "justification": "基于多周期分析的详细推理",
        "key_support_levels": ["主要支撑位1", "主要支撑位2"],
        "key_resistance_levels": ["主要阻力位1", "主要阻力位2"],
        "suggested_stop_loss": "建议止损位",
        "take_profit_targets": ["目标位1", "目标位2"],
        "risk_reward_ratio": "<1.2到2.0之间的浮点数>",
        "position_sizing": "<HEAVY/MODERATE/LIGHT>",
        "timeframe_recommendation": "推荐重点关注的时间周期"
    }}

    请确保您的决策基于以上多周期分析，并提供详细的推理过程。
    """

    # LLM调用决策
    response = llm.invoke(prompt)

    # 尝试解析JSON响应
    decision_data = parse_decision_response(response.content)

    return {
        "final_trade_decision": response.content,
        "decision_data": decision_data,  # 解析后的结构化数据
        "messages": [response],
        "decision_prompt": prompt,
    }


def single_timeframe_decision(state, llm):
    """单周期交易决策（原有逻辑增强版）"""
    indicator_report = state.get("indicator_report", "")
    pattern_report = state.get("pattern_report", "")
    trend_report = state.get("trend_report", "")
    time_frame = state.get("time_frame", "")
    stock_name = state.get("stock_name", "加密货币")

    # 增强的单周期决策提示词
    prompt = f"""
    您是一个高频量化交易分析师，需要对当前{time_frame}K线图的{stock_name}进行分析并做出立即执行指令：**LONG** 或 **SHORT**。⚠️ HOLD仅在极端情况下允许。

    **重要提示: 请用中文回答。所有分析、决策和解释请使用中文。**

    您的决策应该基于以下三个报告的综合分析：

    ---

    ### 1. 技术指标报告:
    {indicator_report}

    ---

    ### 2. 形态识别报告:
    {pattern_report}

    ---

    ### 3. 趋势分析报告:
    {trend_report}

    ---

    ### ✅ 决策策略

    1. 只对**确认**的信号采取行动——避免新兴的、推测性的或冲突的信号。
    2. 优先考虑**所有三个报告**（指标、形态和趋势）**方向一致**的决策。
    3. 给予更高权重给：
        - 近期强劲的动量（如MACD金叉死叉、RSI突破）
        - 决定性的价格行为（如突破K线、拒绝上影线、支撑反弹）
    4. 如果报告不一致：
        - 选择**确认更强且更新近**的方向
        - 优先选择**有动量支持的信号**而非弱振荡器提示。
    5. ⚖️ 如果市场处于整理或报告混合：
        - 默认选择**主要趋势线斜率**方向（如下降通道中做空）。
        - 不要猜测方向——选择**更具防御性**的一侧。
    6. 基于当前波动性和趋势强度，建议合理的**风险回报比**在**1.2到2.0**之间。

    ### 📊 输出格式 (JSON格式，用于系统解析):
    **注意: 所有文本字段请使用中文**

    {{
        "analysis_summary": "单周期分析总结",
        "primary_trend": "<UPWARD/DOWNWARD/SIDEWAYS>",
        "decision": "<LONG/SHORT/HOLD>",
        "confidence_level": "<HIGH/MEDIUM/LOW>",
        "justification": "基于报告分析的简洁推理",
        "key_levels": {{
            "support": ["支撑位1", "支撑位2"],
            "resistance": ["阻力位1", "阻力位2"]
        }},
        "risk_management": {{
            "stop_loss": "建议止损位",
            "take_profit": ["目标位1", "目标位2"],
            "risk_reward_ratio": "<1.2到2.0之间的浮点数>"
        }},
        "trade_notes": "交易备注和注意事项"
    }}
    """

    # LLM调用决策
    response = llm.invoke(prompt)

    # 尝试解析JSON响应
    decision_data = parse_decision_response(response.content)

    return {
        "final_trade_decision": response.content,
        "decision_data": decision_data,  # 解析后的结构化数据
        "messages": [response],
        "decision_prompt": prompt,
    }


def parse_decision_response(response_content: str) -> dict:
    """
    解析决策响应，提取JSON格式数据

    Args:
        response_content: LLM的响应内容

    Returns:
        解析后的决策数据字典
    """
    try:
        # 尝试直接解析JSON
        if response_content.strip().startswith('{') and response_content.strip().endswith('}'):
            return json.loads(response_content)

        # 尝试从代码块中提取JSON
        json_match = re.search(r'```(?:json)?\s*(.*?)\s*```', response_content, re.DOTALL)
        if json_match:
            json_str = json_match.group(1)
            return json.loads(json_str)

        # 尝试查找JSON对象
        json_pattern = r'\{[\s\S]*?\}'
        json_matches = re.findall(json_pattern, response_content)
        if json_matches:
            # 选择最长的匹配项（最可能是完整的JSON）
            longest_match = max(json_matches, key=len)
            return json.loads(longest_match)

    except (json.JSONDecodeError, ValueError) as e:
        print(f"JSON解析错误: {e}")
        # 如果解析失败，返回原始内容
        return {"raw_response": response_content}

    # 如果所有方法都失败，返回原始内容
    return {"raw_response": response_content}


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


def analyze_timeframe_alignment(multi_timeframe_reports: dict) -> dict:
    """
    分析多周期一致性

    Args:
        multi_timeframe_reports: 多周期报告字典

    Returns:
        一致性分析结果
    """
    if not multi_timeframe_reports:
        return {
            "alignment_level": "UNKNOWN",
            "alignment_description": "无多周期数据",
            "bullish_count": 0,
            "bearish_count": 0,
            "neutral_count": 0
        }

    # 简单的趋势计数（实际应用中可以使用更复杂的NLP分析）
    bullish_keywords = ["上涨", "看涨", "买入", "做多", "突破", "支撑", "反弹", "金叉"]
    bearish_keywords = ["下跌", "看跌", "卖出", "做空", "跌破", "阻力", "回调", "死叉"]

    bullish_count = 0
    bearish_count = 0
    neutral_count = 0

    for timeframe, report in multi_timeframe_reports.items():
        report_text = report.lower() if isinstance(report, str) else str(report).lower()

        bullish_score = sum(1 for keyword in bullish_keywords if keyword in report_text)
        bearish_score = sum(1 for keyword in bearish_keywords if keyword in report_text)

        if bullish_score > bearish_score:
            bullish_count += 1
        elif bearish_score > bullish_score:
            bearish_count += 1
        else:
            neutral_count += 1

    total_timeframes = len(multi_timeframe_reports)

    # 计算一致性水平
    max_align = max(bullish_count, bearish_count, neutral_count)
    alignment_ratio = max_align / total_timeframes if total_timeframes > 0 else 0

    if alignment_ratio >= 0.7:
        alignment_level = "HIGH"
    elif alignment_ratio >= 0.5:
        alignment_level = "MEDIUM"
    else:
        alignment_level = "LOW"

    # 生成一致性描述
    if bullish_count == total_timeframes:
        alignment_description = "所有周期一致看涨"
    elif bearish_count == total_timeframes:
        alignment_description = "所有周期一致看跌"
    elif bullish_count > bearish_count and bullish_count > neutral_count:
        alignment_description = f"多数周期看涨 ({bullish_count}/{total_timeframes})"
    elif bearish_count > bullish_count and bearish_count > neutral_count:
        alignment_description = f"多数周期看跌 ({bearish_count}/{total_timeframes})"
    else:
        alignment_description = f"周期观点分化 (看涨{bullish_count}, 看跌{bearish_count}, 中性{neutral_count})"

    return {
        "alignment_level": alignment_level,
        "alignment_description": alignment_description,
        "bullish_count": bullish_count,
        "bearish_count": bearish_count,
        "neutral_count": neutral_count,
        "total_timeframes": total_timeframes,
        "alignment_ratio": alignment_ratio
    }


# 保持向后兼容的辅助函数
def create_final_trade_decider_legacy(llm):
    """
    保持向后兼容的决策函数创建器
    """
    return create_final_trade_decider(llm)