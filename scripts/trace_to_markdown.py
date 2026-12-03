"""将已有 JSONL 执行记录转换为便于阅读的 Markdown。"""

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage, messages_from_dict
from pydantic import BaseModel, ConfigDict, Field

DISPLAY_TIMEZONE = timezone(timedelta(hours=8))


class TraceRecord(BaseModel):
    model_config = ConfigDict(extra="allow")

    event: str
    time: str
    model: str | None = None
    recursion_limit: int | None = None
    thread_id: str | None = None
    resuming: bool = False
    checkpoint_id: str | None = None
    workspace_root: str | None = None
    node: str | None = None
    status: str | None = None
    error_type: str | None = None
    reason: str | None = None
    messages: list[dict[str, object]] = Field(default_factory=list)
    message: dict[str, object] | None = None


def json_block(value: object) -> str:
    return "```json\n" + json.dumps(value, ensure_ascii=False, indent=2) + "\n```"


def time_parameters(arguments: dict[str, object]) -> list[str]:
    lines: list[str] = []
    for name in ("start_ms", "end_ms"):
        value = arguments.get(name)
        if type(value) is int:
            try:
                instant = datetime.fromtimestamp(value / 1000, DISPLAY_TIMEZONE)
            except (OverflowError, OSError, ValueError):
                continue
            lines.append(f"- `{name}` 对应 {instant.isoformat()}")
    return lines


def render_message(message: BaseMessage) -> list[str]:
    labels = {"system": "系统提示", "human": "用户问题", "ai": "模型回复", "tool": "工具结果"}
    lines = [f"### {labels.get(message.type, message.type)}", ""]
    if isinstance(message, ToolMessage):
        lines.extend(
            [
                f"工具 `{message.name}` · 状态 `{message.status}`",
                "",
                f"调用 ID `{message.tool_call_id}`",
                "",
            ]
        )
        try:
            result = json.loads(str(message.content))
        except (ValueError, TypeError):
            lines.append(str(message.content))
        else:
            lines.append(json_block(result))
    elif message.content:
        # 引用块保留模型原文中的 Markdown，和阅读器自身的标题区分开。
        lines.extend("> " + line for line in str(message.text).splitlines())

    if isinstance(message, AIMessage):
        for call in message.tool_calls:
            lines.extend(
                [
                    "",
                    f"#### 调用 `{call['name']}`",
                    "",
                    f"调用 ID `{call['id']}`",
                    "",
                    json_block(call["args"]),
                    "",
                    *time_parameters(call["args"]),
                ]
            )
        if message.invalid_tool_calls:
            lines.extend(
                ["", "#### 无法解析的工具调用", "", json_block(message.invalid_tool_calls)]
            )
        usage = message.usage_metadata
        if usage:
            lines.extend(
                [
                    "",
                    f"Token 用量 · 输入 {usage['input_tokens']} · 输出 {usage['output_tokens']}"
                    f" · 合计 {usage['total_tokens']}",
                ]
            )
        reason = message.response_metadata.get("finish_reason")
        if reason:
            lines.extend(["", f"模型结束原因 `{reason}`"])
    lines.append("")
    return lines


def render_trace(path: Path) -> str:
    lines = ["# Agent 执行记录", "", f"源文件 `{path.name}`", ""]
    model_calls = 0
    has_end = False
    records = 0
    with path.open(encoding="utf-8") as stream:
        for number, raw in enumerate(stream, start=1):
            if not raw.strip():
                continue
            try:
                record = TraceRecord.model_validate_json(raw)
                encoded = record.messages + ([record.message] if record.message else [])
                messages = messages_from_dict(encoded)
            except (ValueError, TypeError, KeyError) as exc:
                raise ValueError(f"{path.name} 第 {number} 行记录格式无效") from exc
            records += 1
            if record.event == "start":
                lines.extend(
                    [
                        "## 开始",
                        "",
                        f"记录时间 `{record.time}`",
                        "",
                        f"模型 `{record.model}` · 图步数上限 {record.recursion_limit}",
                        "",
                    ]
                )
                if record.thread_id is not None:
                    lines.extend(
                        [
                            f"会话 `{record.thread_id}` · 接续未完成执行 `{record.resuming}`",
                            "",
                            f"Workspace `{record.workspace_root}`",
                            "",
                            f"起始 checkpoint `{record.checkpoint_id or '首次输入'}`",
                            "",
                            "以下为本次调用前的历史与输入消息。",
                            "",
                        ]
                    )
            elif record.event == "node":
                if record.node in {"model", "agent"}:
                    model_calls += 1
                    title = f"第 {model_calls} 次模型调用"
                else:
                    title = f"工具执行结果 · {record.node}"
                lines.extend([f"## {title}", "", f"记录时间 `{record.time}`", ""])
            elif record.event == "end":
                has_end = True
                lines.extend(
                    [
                        "## 运行结束",
                        "",
                        f"状态 `{record.status}`",
                        "",
                        f"记录时间 `{record.time}`",
                        "",
                    ]
                )
                for detail in (record.error_type, record.reason):
                    if detail:
                        lines.extend([detail, ""])
            else:
                lines.extend([f"## 事件 `{record.event}`", "", json_block(record.model_dump()), ""])
            for message in messages:
                lines.extend(render_message(message))
    if not records:
        raise ValueError(f"{path.name} 中没有执行记录")
    if not has_end:
        lines.extend(["## 记录状态", "", "记录中尚无结束事件，运行可能仍在进行或曾中断。", ""])
    return "\n".join(lines)


def convert_trace(path: Path, output: Path | None = None) -> Path:
    destination = output if output is not None else path.with_suffix(".md")
    if destination.resolve() == path.resolve():
        raise ValueError("导出文件路径与源记录相同，请使用 .md 文件路径")
    document = render_trace(path)
    with destination.open("w", encoding="utf-8") as stream:
        destination.chmod(0o600)
        stream.write(document)
    return destination


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="将指定 JSONL 执行记录转换为 Markdown")
    parser.add_argument("path", type=Path, help="要分析的 JSONL 文件路径")
    parser.add_argument("--output", "-o", type=Path, help="输出路径，默认在原文件旁生成同名 .md")
    args = parser.parse_args(argv)
    try:
        destination = convert_trace(args.path, args.output)
    except (OSError, ValueError) as exc:
        print(f"转换失败（{exc}）", file=sys.stderr)
        return 1
    print(f"阅读文件 {destination.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
