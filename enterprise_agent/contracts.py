"""查询数据与固定流程的业务契约。"""

from typing import Protocol, TypedDict


class Window(TypedDict):
    start_ms: int
    end_ms: int


class QueryWindow(Window):
    start_iso: str
    end_iso: str


class Event(TypedDict):
    event_id: str
    event_time_ms: int
    service: str
    status_code: int


class FixtureCase(TypedDict):
    as_of: str
    services: list[str]
    events: list[Event]


class Metrics(TypedDict):
    requests: int
    errors: int
    error_percent: float | None


class ServiceMetrics(Metrics):
    service: str


class Summary(TypedDict):
    items: list[ServiceMetrics]
    truncated: bool


class TrendBucket(Metrics):
    time_ms: int


class Trend(TypedDict):
    bucket_seconds: int
    items: list[TrendBucket]


class Events(TypedDict):
    items: list[Event]
    has_more: bool


class SummaryResult(Summary):
    window: QueryWindow


class TrendResult(Trend):
    window: QueryWindow
    service: str


class EventsResult(Events):
    window: QueryWindow
    service: str
    limit: int


class Comparison(TypedDict):
    service: str
    previous: Metrics
    recent: Metrics
    delta_pp: float | None


class BaselineResult(TypedDict):
    windows: list[Window]
    comparisons: list[Comparison]


class DataSource(Protocol):
    def summarize_services(self, start_ms: int, end_ms: int) -> Summary: ...

    def service_trend(self, start_ms: int, end_ms: int, service: str) -> Trend: ...

    def error_events(self, start_ms: int, end_ms: int, service: str, limit: int) -> Events: ...
