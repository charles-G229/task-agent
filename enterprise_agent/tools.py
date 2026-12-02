"""将只读数据查询封装为 LangChain 工具。"""

from typing import Annotated

from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, ConfigDict, Field

from .contracts import DataSource, EventsResult, SummaryResult, TrendResult
from .data import describe_window


class ToolInputError(ValueError):
    """工具参数通过类型校验后违反业务约束。"""


class WindowInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    start_ms: Annotated[int, Field(ge=0)]
    end_ms: int


class ServiceInput(WindowInput):
    service: Annotated[str, Field(pattern=r"^[A-Za-z0-9._-]{1,128}$")]


class EventsInput(ServiceInput):
    limit: Annotated[int, Field(ge=1, le=10)]


def validate_window(start_ms: int, end_ms: int, as_of: int | None = None) -> None:
    """检查左闭右开窗口，防止无效查询和过大的扫描范围。"""
    if not 0 < end_ms - start_ms <= 7 * 86_400_000:
        #ToolInputError继承自ValueError，会被toolNode的handle_tool_errors捕获转换为message返回
        raise ToolInputError("窗口长度必须大于 0，且不超过 7 天")
    if as_of is not None and end_ms > as_of:
        raise ToolInputError(f"查询结束时间 {end_ms} 超过本次参考时间 {as_of}，请核对窗口参数")


def build_tools(
    source: DataSource, all_tools: bool = False, *, as_of: int | None = None
) -> list[BaseTool]:
    """绑定数据源并返回本次运行允许调用的工具。"""

    @tool(args_schema=WindowInput)
    def summarize_services(start_ms: int, end_ms: int) -> SummaryResult:
        """查询各服务请求数、5xx 数和错误率（%），时间为 Unix 毫秒，左闭右开。"""
        validate_window(start_ms, end_ms, as_of)
        window = describe_window(start_ms, end_ms)
        return dict(**source.summarize_services(start_ms, end_ms), window=window)

    @tool(args_schema=ServiceInput)
    def service_trend(start_ms: int, end_ms: int, service: str) -> TrendResult:
        """查询指定服务的请求与 5xx 时间趋势，时间为 Unix 毫秒，左闭右开。"""
        validate_window(start_ms, end_ms, as_of)
        window = describe_window(start_ms, end_ms)
        return dict(
            **source.service_trend(start_ms, end_ms, service), window=window, service=service
        )

    @tool(args_schema=EventsInput)
    def error_events(start_ms: int, end_ms: int, service: str, limit: int) -> EventsResult:
        """查询指定服务的 5xx 事件，最新优先，时间为 Unix 毫秒，左闭右开。"""
        validate_window(start_ms, end_ms, as_of)
        window = describe_window(start_ms, end_ms)
        return dict(
            **source.error_events(start_ms, end_ms, service, limit),
            window=window,
            service=service,
            limit=limit,
        )

    if all_tools:
        return [summarize_services, service_trend, error_events]
    return [summarize_services]
