from unittest import TestCase
from unittest.mock import patch

from pydantic import ValidationError

from enterprise_agent.baseline import baseline, windows
from enterprise_agent.data import DEFAULT_FIXTURE, Fixture, QueryAPI, describe_window
from enterprise_agent.tools import ToolInputError, build_tools


class FixtureTests(TestCase):
    def setUp(self) -> None:
        self.source = Fixture()
        self.period = windows(self.source.as_of)[1]

    def test_reference_cases(self) -> None:
        expected = {
            "window_case": (4, 1, 2, 1, 25),
            "stable": (1, 0, 1, 0, 0),
            "no_baseline": (0, 0, 1, 1, None),
        }
        for name, values in expected.items():
            with self.subTest(case=name):
                source = Fixture(DEFAULT_FIXTURE.with_name(name + ".json"))
                checkout, inventory = baseline(source, source.as_of)["comparisons"]
                before, after = checkout["previous"], checkout["recent"]
                self.assertEqual(
                    (
                        before["requests"],
                        before["errors"],
                        after["requests"],
                        after["errors"],
                        checkout["delta_pp"],
                    ),
                    values,
                )
                self.assertIsNone(inventory["delta_pp"])
                self.assertIsNone(inventory["recent"]["error_percent"])

    def test_window_edges_and_evidence(self) -> None:
        rows = self.source.error_events(**self.period, service="checkout", limit=1)
        self.assertEqual([row["event_id"] for row in rows["items"]], ["req-5"])
        trend = self.source.service_trend(**self.period, service="checkout")
        self.assertEqual([row["errors"] for row in trend["items"]], [1, 0])
        self.assertEqual(trend["items"][0]["time_ms"], self.period["start_ms"])

    def test_http_adapter(self) -> None:
        source = QueryAPI("http://localhost:8000/")
        with patch.object(source, "get", return_value={"items": [], "has_more": False}) as get:
            source.error_events(**self.period, service="checkout", limit=4)
            get.assert_called_once_with("events", **self.period, service="checkout", limit=4)


class ToolTests(TestCase):
    def setUp(self) -> None:
        self.source = Fixture()
        self.period = windows(self.source.as_of)[1]
        self.tools = {
            item.name: item
            for item in build_tools(self.source, all_tools=True, as_of=self.source.as_of)
        }

    def test_default_tool_scope(self) -> None:
        self.assertEqual([item.name for item in build_tools(self.source)], ["summarize_services"])

    def test_tool_results_match_source(self) -> None:
        self.assertEqual(
            self.tools["summarize_services"].invoke(dict(self.period)),
            dict(
                **self.source.summarize_services(**self.period),
                window=describe_window(**self.period),
            ),
        )
        self.assertEqual(
            self.tools["service_trend"].invoke(dict(self.period, service="checkout")),
            dict(
                **self.source.service_trend(**self.period, service="checkout"),
                window=describe_window(**self.period),
                service="checkout",
            ),
        )
        self.assertEqual(
            self.tools["error_events"].invoke(dict(self.period, service="checkout", limit=1)),
            dict(
                **self.source.error_events(**self.period, service="checkout", limit=1),
                window=describe_window(**self.period),
                service="checkout",
                limit=1,
            ),
        )

    def test_schema_rejects_bad_arguments(self) -> None:
        cases: list[tuple[str, dict[str, object]]] = [
            ("summarize_services", dict(self.period, start_ms=False)),
            ("summarize_services", dict(self.period, start_ms=str(self.period["start_ms"]))),
            ("summarize_services", dict(self.period, start_ms=float(self.period["start_ms"]))),
            ("summarize_services", dict(self.period, end_ms=True)),
            ("summarize_services", dict(self.period, start_ms=-1)),
            ("summarize_services", dict(self.period, extra=1)),
            ("service_trend", dict(self.period)),
            ("service_trend", dict(self.period, service="bad service")),
            ("error_events", dict(self.period, service="checkout", limit=11)),
            ("error_events", dict(self.period, service="checkout", limit=0)),
            ("error_events", dict(self.period, service="checkout", limit=True)),
        ]
        for name, arguments in cases:
            with self.subTest(name=name, arguments=arguments), self.assertRaises(ValidationError):
                self.tools[name].invoke(arguments)

    def test_invalid_window_does_not_query_source(self) -> None:
        start = self.period["start_ms"]
        for end in (start, start - 1, start + 7 * 86_400_000 + 1):
            with self.subTest(end=end), patch.object(self.source, "summarize_services") as query:
                with self.assertRaises(ToolInputError):
                    self.tools["summarize_services"].invoke({"start_ms": start, "end_ms": end})
                query.assert_not_called()

    def test_query_error_propagates_to_graph_boundary(self) -> None:
        with patch.object(self.source, "summarize_services", side_effect=TimeoutError("查询超时")):
            with self.assertRaises(TimeoutError):
                self.tools["summarize_services"].invoke(dict(self.period))
