"""将当前任务 Workspace 绑定为模型可调用的文件工具。"""

from typing import Annotated

from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, ConfigDict, Field

from .contracts import ListResult, ReadResult, SearchResult, WriteResult
from .workspace import Workspace

FilePath = Annotated[str, Field(min_length=1, max_length=4096)]


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ListInput(ToolInput):
    path: FilePath = "."
    limit: Annotated[int, Field(ge=1, le=100)] = 100


class ReadInput(ToolInput):
    path: FilePath
    offset: Annotated[int, Field(ge=0, le=1_048_576)] = 0
    max_chars: Annotated[int, Field(ge=1, le=16_000)] = 8000


class SearchInput(ToolInput):
    query: Annotated[str, Field(min_length=1, max_length=200)]
    path: FilePath = "."
    limit: Annotated[int, Field(ge=1, le=20)] = 20


class WriteInput(ToolInput):
    path: FilePath
    content: Annotated[str, Field(max_length=1_048_576)]
    overwrite: bool = False


def build_tools(workspace: Workspace) -> list[BaseTool]:
    """将工具绑定到程序选定的 Workspace，模型参数只描述文件操作。"""

    # WorkspaceError 继承 ValueError，ToolNode 将其转换成错误 ToolMessage。
    @tool(args_schema=ListInput)
    def list_files(path: str = ".", limit: int = 100) -> ListResult:
        """列出 Workspace 指定目录的直接子项。path 可用相对路径，结果含截断与跳过数。"""
        return workspace.list_files(path, limit)

    @tool(args_schema=ReadInput)
    def read_file(path: str, offset: int = 0, max_chars: int = 8000) -> ReadResult:
        """读取 UTF-8 文本/CSV，文件上限 1MiB。offset 为字符偏移，按 next_offset 翻页至 eof。"""
        return workspace.read_file(path, offset, max_chars)

    @tool(args_schema=SearchInput)
    def search_files(query: str, path: str = ".", limit: int = 20) -> SearchResult:
        """递归按字面量搜索文件名和支持的文本内容。检查 truncated 和 skipped 判断覆盖范围。"""
        return workspace.search_files(query, path, limit)

    @tool(args_schema=WriteInput)
    def write_file(path: str, content: str, overwrite: bool = False) -> WriteResult:
        """将 UTF-8 文本写到 outputs/ 下，上限 1MiB。默认拒绝覆盖，成功返回实际产物路径。"""
        return workspace.write_file(path, content, overwrite)

    return [list_files, read_file, search_files, write_file]
