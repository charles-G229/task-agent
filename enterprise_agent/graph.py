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

AgentGraph = CompiledStateGraph[MessagesState, None, MessagesState, MessagesState]


class ModelUpdate(TypedDict):
    messages: list[AIMessage]


class ModelResponseError(ValueError):
    def __init__(self, message: str, response: AIMessage) -> None:
        super().__init__(message)
        self.response = response


def initial_state(question: str, as_of: int) -> MessagesState:
    instant = datetime.fromtimestamp(as_of / 1000, timezone(timedelta(hours=8)))
    instruction = (
        "你是服务排查助手。用工具查证数字。时间参数为 Unix 毫秒，窗口左闭右开。"
        "报告时间范围、请求数、5xx 错误率和可用事件。无请求时错误率和变化不可计算。"
        "说明小样本限制，证据不足时说明缺口，勿推断根因。服务列表截断时说明覆盖限制。"
        f"当前参考时间 {instant.isoformat()}，Unix 毫秒 {as_of}。"
    )
    return {"messages": [SystemMessage(content=instruction), HumanMessage(content=question)]}


def build_graph(model: BaseChatModel, tools: Sequence[BaseTool]) -> AgentGraph:
    bound_model = model.bind_tools(list(tools))

    def agent(state: MessagesState, config: RunnableConfig) -> ModelUpdate:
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
    builder.add_node("agent", agent)
    builder.add_node("tools", ToolNode(list(tools), handle_tool_errors=(ValueError, OSError)))
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", tools_condition)
    builder.add_edge("tools", "agent")
    return builder.compile()
