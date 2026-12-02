import argparse
import json
import sys
from pathlib import Path

from langgraph.errors import GraphRecursionError

from .baseline import baseline
from .config import create_model
from .contracts import DataSource
from .data import DEFAULT_FIXTURE, Fixture, QueryAPI, timestamp
from .graph import build_graph, initial_state
from .runner import run_graph
from .tools import build_tools

DEFAULT_QUESTION = "最近半小时，哪个服务的错误率比前半小时升高了？"


def positive_integer(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("必须为正整数")
    return number


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="使用 LangGraph 和 DeepSeek 排查服务异常")
    result.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE, help="固定数据 JSON")
    result.add_argument("--api", help="数据平台查询接口的基础 URL")
    result.add_argument("--as-of", help="参考时间，须包含时区；API 模式必填")
    commands = result.add_subparsers(dest="command", required=True)
    commands.add_parser("baseline", help="执行固定的双窗口汇总比较")
    run = commands.add_parser("run", help="通过真实模型运行排查图")
    run.add_argument("question", nargs="?", default=DEFAULT_QUESTION)
    run.add_argument("--all-tools", action="store_true", help="同时开放趋势与事件工具")
    run.add_argument("--recursion-limit", type=positive_integer, default=16)
    run.add_argument("--trace-dir", type=Path, default=Path("runs"))
    return result


def main() -> int:
    cli = parser()
    args = cli.parse_args()
    if args.api and not args.as_of:
        cli.error("--api 模式需要 --as-of，例如 2026-11-25T10:00:00+08:00")
    try:
        source: DataSource
        if args.api:
            source = QueryAPI(args.api)
            as_of = timestamp(args.as_of)
        else:
            fixture = Fixture(args.fixture)
            source = fixture
            as_of = timestamp(args.as_of) if args.as_of else fixture.as_of
        if args.command == "baseline":
            print(json.dumps(baseline(source, as_of), ensure_ascii=False, indent=2))
            return 0
        model = create_model()
        graph = build_graph(model, build_tools(source, all_tools=args.all_tools, as_of=as_of))
        run_graph(
            graph,
            initial_state(args.question, as_of),
            args.trace_dir,
            args.recursion_limit,
            model.model_name,
        )
        return 0
    except KeyboardInterrupt:
        print("用户中断运行", file=sys.stderr)
        return 130
    except GraphRecursionError:
        print("已达到图执行步数上限，请检查工具调用记录", file=sys.stderr)
        return 2
    except Exception as exc:
        # CLI 边界只显示错误类型，避免第三方异常文本泄露请求或认证信息。
        print(f"运行失败（{type(exc).__name__}）", file=sys.stderr)
        if isinstance(exc, (ValueError, FileNotFoundError)):
            print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
