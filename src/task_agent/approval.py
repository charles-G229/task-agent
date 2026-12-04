"""Small batch binding for TUI write approval; no external authorization service."""

import hashlib
import json
from typing import Any, TypedDict

from langchain_core.messages.tool import ToolCall
from langgraph.types import StateSnapshot

MAX_APPROVAL_BYTES = 256_000


class ApprovalError(ValueError):
    """Safe, user-visible approval validation error."""


class ApprovalDecision(TypedDict):
    thread_id: str
    interrupt_id: str
    batch_id: str
    approved: bool


def batch_request(calls: list[ToolCall], thread_id: str) -> dict[str, Any]:
    if not calls or any(not call.get("id") for call in calls):
        raise ApprovalError("工具调用缺少标识，无法确认")
    if len({call["id"] for call in calls}) != len(calls):
        raise ApprovalError("工具调用标识重复，无法确认")
    binding = {
        "thread_id": thread_id,
        "calls": [{"id": call["id"], "name": call["name"], "args": call["args"]} for call in calls],
    }
    encoded = json.dumps(
        binding, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode()
    if len(encoded) > MAX_APPROVAL_BYTES:
        raise ApprovalError("待确认操作超过展示大小限制，请减少单次写入内容后重新提出任务")
    return {**binding, "batch_id": hashlib.sha256(encoded).hexdigest()}


def pending_approval(snapshot: StateSnapshot) -> dict[str, Any] | None:
    pending = [item for task in snapshot.tasks for item in task.interrupts]
    if not pending:
        return None
    if len(pending) != 1 or not isinstance(pending[0].value, dict):
        raise ApprovalError("当前中断不是可处理的整批工具确认")
    return {**pending[0].value, "interrupt_id": pending[0].id}


def validate_response(answer: object, request: dict[str, Any]) -> bool:
    if not isinstance(answer, dict) or type(answer.get("approved")) is not bool:
        raise ApprovalError("确认结果必须为批准或拒绝")
    if (
        answer.get("thread_id") != request["thread_id"]
        or answer.get("batch_id") != request["batch_id"]
    ):
        raise ApprovalError("确认已过期或不属于当前操作，请重新查看待确认内容")
    return bool(answer["approved"])
