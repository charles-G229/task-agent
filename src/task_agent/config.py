import os
from pathlib import Path

import httpx
from langchain_deepseek import ChatDeepSeek
from pydantic import SecretStr

from .paths import checkout_root


def create_model(key_file: Path | None = None) -> ChatDeepSeek:
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not key and key_file is None:
        root = checkout_root()
        if root is not None:
            key_file = root / "api_key"
    if not key and key_file is not None and key_file.is_file():
        key = key_file.read_text(encoding="utf-8").strip()
    if not key:
        raise ValueError("请设置 DEEPSEEK_API_KEY，或在项目根目录的 api_key 文件中填写密钥")
    return ChatDeepSeek(
        model="deepseek-flash",
        api_key=SecretStr(key),
        base_url="https://api.deepseek.com",
        # 本机到 DeepSeek 的 IPv6 连接超时，绑定 IPv4 避免逐地址等待。
        # 客户端和传输层均使用直连配置。
        http_client=httpx.Client(
            transport=httpx.HTTPTransport(local_address="0.0.0.0", trust_env=False),
            trust_env=False,
            timeout=45,
        ),
        http_async_client=httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(local_address="0.0.0.0", trust_env=False),
            trust_env=False,
            timeout=45,
        ),
        timeout=45,
        max_retries=2,
        max_tokens=2048,
        extra_body={"thinking": {"type": "disabled"}},
    )
