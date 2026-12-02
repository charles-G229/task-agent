import json
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.prebuilt.tool_node import ToolInvocationError

from .baseline import windows

AgentGraph = CompiledStateGraph[MessagesState, None, MessagesState, MessagesState]


class ModelUpdate(TypedDict):
    messages: list[AIMessage]


class ModelResponseError(ValueError):
    def __init__(self, message: str, response: AIMessage) -> None:
        super().__init__(message)
        self.response = response


def initial_state(question: str, as_of: int) -> MessagesState:
    instant = datetime.fromtimestamp(as_of / 1000, timezone(timedelta(hours=8)))
    previous, recent = windows(as_of)
    periods = json.dumps({"前半小时": previous, "最近半小时": recent}, ensure_ascii=False)
    instruction = (
        "你是服务排查助手。用工具查证数字。时间参数为 Unix 毫秒，窗口左闭右开。"
        "报告时间范围、请求数、5xx 错误率和可用事件。无请求时错误率和变化不可计算。"
        "分别报告观测到的数值变化和小样本推断限制。证据不足时说明缺口，勿推断根因。"
        "服务列表截断时说明覆盖限制。回答中的时间与数字须对应同一工具结果的 window 和 items。"
        f"当前参考时间 {instant.isoformat()}，Unix 毫秒 {as_of}。"
        f"问题涉及最近半小时与前半小时比较时，使用程序计算的窗口 {periods}。"
    )
    return {"messages": [SystemMessage(content=instruction), HumanMessage(content=question)]}


def build_graph(model: BaseChatModel, tools: Sequence[BaseTool]) -> AgentGraph:
    bound_model = model.bind_tools(list(tools))

    def call_model(state: MessagesState, config: RunnableConfig) -> ModelUpdate:
        response = bound_model.invoke(state["messages"], config=config)
        if not isinstance(response, AIMessage):
            raise ValueError("模型没有返回 AIMessage")
        if response.invalid_tool_calls:
            raise ModelResponseError("模型返回了无法解析的工具调用，请查看执行记录", response)
        reason = response.response_metadata.get("finish_reason")
        if reason in {"length", "content_filter"}:
            raise ModelResponseError(f"模型响应未完整结束，finish_reason={reason}", response)
        if not response.tool_calls and not str(response.text).strip():
            raise ModelResponseError("模型返回了空答案", response)
        return {"messages": [response]}

    builder = StateGraph(MessagesState)
    builder.add_node("model", call_model)
    builder.add_node(
        "tools",
        ToolNode(list(tools), handle_tool_errors=(ToolInvocationError, ValueError, OSError)),
    )
    builder.add_edge(START, "model")
    builder.add_conditional_edges("model", tools_condition)
    builder.add_edge("tools", "model")
    return builder.compile()
