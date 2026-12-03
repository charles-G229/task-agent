"""Workspace 文件工具的返回契约。"""

from typing import Literal, TypedDict


class FileEntry(TypedDict):
    path: str
    kind: Literal["file", "directory"]


class ListResult(TypedDict):
    path: str
    entries: list[FileEntry]
    truncated: bool
    skipped: int


class ReadResult(TypedDict):
    path: str
    content: str
    offset: int
    next_offset: int
    eof: bool


class SearchMatch(TypedDict):
    path: str
    line: int | None
    text: str


class SearchResult(TypedDict):
    query: str
    path: str
    matches: list[SearchMatch]
    truncated: bool
    skipped: int
    scanned_files: int


class WriteResult(TypedDict):
    path: str
    bytes_written: int
    overwritten: bool
