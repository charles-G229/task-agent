"""PostgreSQL checkpoint 连接生命周期与跨进程会话互斥。"""

import hashlib
import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import psycopg
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg.rows import dict_row


class PersistenceError(ValueError):
    """可向用户展示的数据库配置或会话占用错误。"""


@dataclass(frozen=True)
class SessionInfo:
    thread_id: str
    title: str
    created_at: datetime
    updated_at: datetime


def session_title(values: Mapping[str, Any]) -> str:
    """首条用户输入作为标题，兼容 START 尚未合并的输入 checkpoint。"""
    messages = values.get("messages", [])
    if not messages:
        messages = (values.get("__start__") or {}).get("messages", [])
    for message in messages:
        if isinstance(message, HumanMessage):
            return " ".join(message.text.split())[:60] or "未命名会话"
    return "未完成的会话"


def lock_key(name: str) -> int:
    digest = hashlib.blake2b(name.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, byteorder="big", signed=True)


@dataclass
class PostgresPersistence:
    connection: psycopg.Connection[dict[str, Any]]
    saver: PostgresSaver

    def list_sessions(
        self, workspace_root: Path, limit: int = 20, offset: int = 0
    ) -> list[SessionInfo]:
        """按 checkpoint 发现会话，并按需刷新目录，覆盖旧会话与进程中断。"""
        if limit < 1 or offset < 0:
            raise ValueError("会话分页参数无效")
        try:
            return self._list_sessions(str(workspace_root.resolve()), limit, offset)
        except psycopg.Error:
            raise PersistenceError("读取历史会话失败，请检查数据库连接后重试") from None

    def _list_sessions(self, workspace_root: str, limit: int, offset: int) -> list[SessionInfo]:
        # 此查询依赖锁定版本 PostgresSaver 的表结构，只在本模块读取框架表。
        # 从已保存的 checkpoint 分页，目录缺失或过期不会隐藏可恢复的会话。
        rows = self.connection.execute(
            """
            WITH latest AS (
                SELECT DISTINCT ON (thread_id)
                    thread_id, checkpoint_id,
                    (checkpoint->>'ts')::timestamptz AS updated_at,
                    min((checkpoint->>'ts')::timestamptz)
                        OVER (PARTITION BY thread_id) AS created_at
                FROM checkpoints
                WHERE checkpoint_ns = '' AND metadata->>'workspace_root' = %s
                ORDER BY thread_id, checkpoint_id DESC
            )
            SELECT latest.*, catalog.title, catalog.checkpoint_id AS indexed_checkpoint_id
            FROM latest LEFT JOIN agent_sessions AS catalog USING (thread_id)
            ORDER BY latest.updated_at DESC, latest.thread_id
            LIMIT %s OFFSET %s
            """,
            (workspace_root, limit, offset),
        ).fetchall()
        sessions: list[SessionInfo] = []
        for row in rows:
            title = row["title"]
            if row["indexed_checkpoint_id"] != row["checkpoint_id"]:
                saved = self.saver.get_tuple(
                    {
                        "configurable": {
                            "thread_id": row["thread_id"],
                            "checkpoint_ns": "",
                            "checkpoint_id": row["checkpoint_id"],
                        }
                    }
                )
                if saved is None:
                    continue
                title = session_title(saved.checkpoint["channel_values"])
                self.connection.execute(
                    """
                    INSERT INTO agent_sessions
                        (thread_id, workspace_root, title, created_at, updated_at, checkpoint_id)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (thread_id) DO UPDATE SET
                        title = EXCLUDED.title,
                        updated_at = EXCLUDED.updated_at,
                        checkpoint_id = EXCLUDED.checkpoint_id
                    WHERE agent_sessions.checkpoint_id < EXCLUDED.checkpoint_id
                    """,
                    (
                        row["thread_id"],
                        workspace_root,
                        title,
                        row["created_at"],
                        row["updated_at"],
                        row["checkpoint_id"],
                    ),
                )
            sessions.append(
                SessionInfo(
                    thread_id=row["thread_id"],
                    title=title,
                    created_at=row["created_at"],
                    updated_at=row["updated_at"],
                )
            )
        return sessions

    @contextmanager
    def lock(self, thread_id: str) -> Iterator[None]:
        """从读取状态到一轮持久化结束，保证同一会话只有一个执行者。"""
        # 延用已有数据库的锁命名，使改名前后客户端共享互斥锁。
        key = lock_key(f"enterprise-agent:thread:{thread_id}")
        row = self.connection.execute(
            "SELECT pg_try_advisory_lock(%s) AS acquired", (key,)
        ).fetchone()
        if row is None or not row["acquired"]:
            raise PersistenceError("该会话正在运行，请等待完成后再试，或使用另一会话 ID")
        try:
            yield
        finally:
            if not self.connection.closed:
                self.connection.execute("SELECT pg_advisory_unlock(%s)", (key,))


@contextmanager
def open_postgres() -> Iterator[PostgresPersistence]:
    """一个同步 CLI 使用一个连接，退出时关闭并释放 advisory locks。"""
    database_url = os.environ.get("AGENT_DATABASE_URL", "").strip()
    if not database_url:
        raise PersistenceError("请设置 AGENT_DATABASE_URL，数据库启动与配置方式见 README")
    try:
        connection = psycopg.connect(
            database_url,
            autocommit=True,
            row_factory=dict_row,
            prepare_threshold=0,
            connect_timeout=5,
            application_name="task-agent",
        )
    except (psycopg.Error, ValueError):
        raise PersistenceError(
            "无法连接会话数据库，请检查 AGENT_DATABASE_URL 和 PostgreSQL 状态"
        ) from None
    with connection:
        saver = PostgresSaver(connection, serde=JsonPlusSerializer(allowed_msgpack_modules=[]))
        # 与已部署客户端共享初始化锁。
        migration_key = lock_key("enterprise-agent:checkpoint-setup")
        try:
            connection.execute("SET lock_timeout = '10s'")
            connection.execute("SELECT pg_advisory_lock(%s)", (migration_key,))
            try:
                saver.setup()
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS agent_sessions (
                        thread_id TEXT PRIMARY KEY,
                        workspace_root TEXT NOT NULL,
                        title TEXT NOT NULL,
                        created_at TIMESTAMPTZ NOT NULL,
                        updated_at TIMESTAMPTZ NOT NULL,
                        checkpoint_id TEXT NOT NULL
                    )
                    """
                )
            finally:
                connection.execute("SELECT pg_advisory_unlock(%s)", (migration_key,))
        except psycopg.Error:
            raise PersistenceError("会话数据库初始化失败，请检查数据库权限和连接状态") from None
        yield PostgresPersistence(connection, saver)
