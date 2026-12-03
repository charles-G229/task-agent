"""访问个人本地任务目录，集中约束路径、文本大小和写入范围。"""

import os
import stat
import tempfile
from pathlib import Path

from enterprise_agent.contracts import (
    FileEntry,
    ListResult,
    ReadResult,
    SearchResult,
    WriteResult,
)

TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".tsv", ".json", ".log", ".yaml", ".yml"}
MAX_FILE_BYTES = 1024 * 1024
MAX_SCAN_ENTRIES = 1000
MAX_SEARCH_FILES = 200
MAX_SEARCH_DIRECTORIES = 100
MAX_SEARCH_BYTES = 4 * MAX_FILE_BYTES


class WorkspaceError(ValueError):
    """可反馈给模型的文件访问或参数错误。"""


def _integer(value: int, name: str, minimum: int, maximum: int) -> None:
    if type(value) is not int or not minimum <= value <= maximum:
        raise WorkspaceError(f"{name} 必须为 {minimum} 到 {maximum} 之间的整数")


class Workspace:
    """绑定静态本地目录；宿主并发恶意修改路径需要操作系统隔离。"""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve(strict=True)
        if not self.root.is_dir():
            raise WorkspaceError("Workspace 根路径必须为目录")

    def _resolve(self, path: str) -> Path:
        if not isinstance(path, str) or not path.strip() or "\x00" in path:
            raise WorkspaceError("path 必须为非空文件路径")
        try:
            resolved = (self.root / path).resolve()
        except (OSError, RuntimeError) as exc:
            raise WorkspaceError("无法解析文件路径") from exc
        if not resolved.is_relative_to(self.root):
            raise WorkspaceError("路径超出 Workspace 范围")
        return resolved

    def _relative(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def _directory(self, path: str) -> Path:
        directory = self._resolve(path)
        if not directory.is_dir():
            raise WorkspaceError("path 必须指向已存在的目录")
        return directory

    def _text_bytes(self, path: Path) -> bytes:
        if path.suffix.lower() not in TEXT_EXTENSIONS:
            raise WorkspaceError("文件扩展名不受支持，请使用 UTF-8 文本文件")
        metadata = path.stat()
        if not stat.S_ISREG(metadata.st_mode):
            raise WorkspaceError("仅支持普通文本文件")
        if metadata.st_size > MAX_FILE_BYTES:
            raise WorkspaceError("文件大小超过 1 MiB 上限")
        with path.open("rb") as stream:
            content = stream.read(MAX_FILE_BYTES + 1)
        if len(content) > MAX_FILE_BYTES:
            raise WorkspaceError("文件大小超过 1 MiB 上限")
        return content

    @staticmethod
    def _decode(content: bytes) -> str:
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise WorkspaceError("文件必须为 UTF-8 文本") from exc
        if "\x00" in text:
            raise WorkspaceError("文件包含二进制内容")
        return text

    def list_files(self, path: str = ".", limit: int = 100) -> ListResult:
        """列举当前目录，越界链接和特殊文件计入 skipped。"""
        _integer(limit, "limit", 1, 100)
        directory = self._directory(path)
        entries: list[FileEntry] = []
        skipped = 0
        truncated = False
        with os.scandir(directory) as children:
            for index, child in enumerate(children):
                if index >= MAX_SCAN_ENTRIES:
                    truncated = True
                    break
                try:
                    resolved = self._resolve(child.path)
                    mode = resolved.stat().st_mode
                except (WorkspaceError, OSError):
                    skipped += 1
                    continue
                relative = self._relative(Path(child.path))
                if stat.S_ISDIR(mode):
                    entries.append({"path": relative, "kind": "directory"})
                elif stat.S_ISREG(mode):
                    entries.append({"path": relative, "kind": "file"})
                else:
                    skipped += 1
        entries.sort(key=lambda entry: entry["path"])
        return {
            "path": self._relative(directory),
            "entries": entries[:limit],
            "truncated": truncated or len(entries) > limit,
            "skipped": skipped,
        }

    def read_file(self, path: str, offset: int = 0, max_chars: int = 8000) -> ReadResult:
        """按字符偏移读取受限 UTF-8 文件，next_offset 可用于下一页。"""
        _integer(offset, "offset", 0, MAX_FILE_BYTES)
        _integer(max_chars, "max_chars", 1, 16000)
        resolved = self._resolve(path)
        text = self._decode(self._text_bytes(resolved))
        content = text[offset : offset + max_chars]
        next_offset = offset + len(content)
        return {
            "path": self._relative(resolved),
            "content": content,
            "offset": offset,
            "next_offset": next_offset,
            "eof": next_offset >= len(text),
        }

    def search_files(self, query: str, path: str = ".", limit: int = 20) -> SearchResult:
        """递归搜索文件名和文本字面量，跳过目录链接并报告搜索预算耗尽。"""
        if not isinstance(query, str) or not query.strip() or len(query) > 200:
            raise WorkspaceError("query 必须为 1 到 200 个字符的非空文本")
        _integer(limit, "limit", 1, 20)
        directory = self._directory(path)
        result: SearchResult = {
            "query": query,
            "path": self._relative(directory),
            "matches": [],
            "truncated": False,
            "skipped": 0,
            "scanned_files": 0,
        }
        pending = [directory]
        entries_seen = 0
        directories_seen = 0
        bytes_read = 0
        while pending:
            current = pending.pop()
            directories_seen += 1
            if directories_seen > MAX_SEARCH_DIRECTORIES:
                result["truncated"] = True
                return result
            try:
                children = os.scandir(current)
            except OSError:
                result["skipped"] += 1
                continue
            with children:
                for child in children:
                    entries_seen += 1
                    if entries_seen > MAX_SCAN_ENTRIES:
                        result["truncated"] = True
                        return result
                    try:
                        resolved = self._resolve(child.path)
                        mode = resolved.stat().st_mode
                        if stat.S_ISDIR(mode) and not child.is_symlink():
                            pending.append(resolved)
                            continue
                        if not stat.S_ISREG(mode):
                            result["skipped"] += 1
                            continue
                        if result["scanned_files"] >= MAX_SEARCH_FILES:
                            result["truncated"] = True
                            return result
                        result["scanned_files"] += 1
                        relative = self._relative(Path(child.path))
                        if query in child.name:
                            result["matches"].append(
                                {"path": relative, "line": None, "text": child.name[:240]}
                            )
                            if len(result["matches"]) >= limit:
                                result["truncated"] = True
                                return result
                        if resolved.suffix.lower() not in TEXT_EXTENSIONS:
                            result["skipped"] += 1
                            continue
                        file_size = resolved.stat().st_size
                        if file_size > MAX_FILE_BYTES:
                            result["skipped"] += 1
                            continue
                        if file_size > MAX_SEARCH_BYTES - bytes_read:
                            result["truncated"] = True
                            return result
                        content = self._text_bytes(resolved)
                        bytes_read += len(content)
                        text = self._decode(content)
                    except (WorkspaceError, OSError):
                        result["skipped"] += 1
                        continue
                    for line_number, line in enumerate(text.splitlines(), start=1):
                        position = line.find(query)
                        if position >= 0:
                            start = max(0, position - 40)
                            result["matches"].append(
                                {
                                    "path": relative,
                                    "line": line_number,
                                    "text": line[start : start + 240],
                                }
                            )
                            if len(result["matches"]) >= limit:
                                result["truncated"] = True
                                return result
        return result

    def write_file(self, path: str, content: str, overwrite: bool = False) -> WriteResult:
        """原子发布 outputs 内的 UTF-8 文本，默认以排他方式创建目标文件。"""
        if not isinstance(content, str) or "\x00" in content:
            raise WorkspaceError("content 必须为 UTF-8 文本")
        if type(overwrite) is not bool:
            raise WorkspaceError("overwrite 必须为布尔值")
        if len(content) > MAX_FILE_BYTES:
            raise WorkspaceError("写入内容超过 1 MiB 上限")
        try:
            data = content.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise WorkspaceError("content 必须为 UTF-8 文本") from exc
        if len(data) > MAX_FILE_BYTES:
            raise WorkspaceError("写入内容超过 1 MiB 上限")
        resolved = self._resolve(path)
        output_root = self.root / "outputs"
        if resolved == output_root or not resolved.is_relative_to(output_root):
            raise WorkspaceError("文件只能写入 Workspace 的 outputs/ 子目录")
        if resolved.suffix.lower() not in TEXT_EXTENSIONS:
            raise WorkspaceError("写入文件扩展名不受支持")
        existed = resolved.exists()
        if existed and not stat.S_ISREG(resolved.stat().st_mode):
            raise WorkspaceError("写入目标必须为普通文件")
        if existed and not overwrite:
            raise WorkspaceError("文件已经存在，覆盖需要明确指定 overwrite=True")
        resolved.parent.mkdir(parents=True, exist_ok=True)
        temporary: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=resolved.parent, prefix=".agent-", delete=False
            ) as stream:
                temporary = Path(stream.name)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            if overwrite:
                os.replace(temporary, resolved)
            else:
                os.link(temporary, resolved)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return {
            "path": self._relative(resolved),
            "bytes_written": len(data),
            "overwritten": existed,
        }
