import os
from pathlib import Path

import httpx
from langchain_deepseek import ChatDeepSeek
from pydantic import SecretStr

DEFAULT_KEY_FILE = Path(__file__).resolve().parent.parent / "api_key"


def create_model(key_file: Path = DEFAULT_KEY_FILE) -> ChatDeepSeek:
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not key and key_file.is_file():
        key = key_file.read_text(encoding="utf-8").strip()
    if not key:
        raise ValueError("请设置 DEEPSEEK_API_KEY，或在项目根目录的 api_key 文件中填写密钥")
    return ChatDeepSeek(
        model="deepseek-flash",
        api_key=SecretStr(key),
        base_url="https://api.deepseek.com",
        # 项目使用直连，同步与异步客户端均忽略环境中的代理配置。
        http_client=httpx.Client(trust_env=False, timeout=45),
        http_async_client=httpx.AsyncClient(trust_env=False, timeout=45),
        timeout=45,
        max_retries=2,
        max_tokens=2048,
        extra_body={"thinking": {"type": "disabled"}},
    )
