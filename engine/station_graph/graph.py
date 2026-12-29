# -*- coding: utf-8 -*-
"""
驿站风云 · LangGraph 状态图编排
流程：START → 数学计算(math) → [快递商/学生/后勤 三Agent并行] → AI教练 → AI裁判 → END
跨期变量（期数/累计投诉/满意度）由调用方保存并在下一轮作为初始状态传入。
"""
from langgraph.graph import StateGraph, START, END

from station_graph.state import StationState
from station_graph.math_core import run_period
from station_graph.agents import (
    agent_panel_node,
    coach_node,
    judge_node,
)


def build_graph():
    """构建并编译 LangGraph 状态图。"""
    builder = StateGraph(StationState)

    # 节点注册
    builder.add_node("math_node", run_period)
    builder.add_node("agent_panel", agent_panel_node)
    builder.add_node("coach_node", coach_node)
    builder.add_node("judge_node", judge_node)

    # 连线：数学计算 → [三方反馈面板 ‖ 教练复盘 ‖ 裁判评分] 三路并发 → 结束
    # 三个下游节点都只依赖数学结果、互不依赖，因此同时发出去，等待最慢一路即可
    builder.add_edge(START, "math_node")
    builder.add_edge("math_node", "agent_panel")
    builder.add_edge("math_node", "coach_node")
    builder.add_edge("math_node", "judge_node")
    builder.add_edge("agent_panel", END)
    builder.add_edge("coach_node", END)
    builder.add_edge("judge_node", END)

    return builder.compile()


# 模块级单例，避免每次调用重复编译
GRAPH = build_graph()
#（注：内容由AI生成）
