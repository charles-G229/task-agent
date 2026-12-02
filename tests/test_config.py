import os
from io import BytesIO
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch
from urllib.request import ProxyHandler

import httpx

from enterprise_agent.config import create_model
from enterprise_agent.data import QueryAPI

PROXY_ENV = {
    name: "socks://127.0.0.1:12000"
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")
}


class ModelConfigTests(IsolatedAsyncioTestCase):
    async def test_model_ignores_proxy_environment(self) -> None:
        environment = {**PROXY_ENV, "DEEPSEEK_API_KEY": "test-placeholder"}
        with patch.dict(os.environ, environment, clear=True):
            model = create_model()
            sync_client = model.http_client
            async_client = model.http_async_client
            assert isinstance(sync_client, httpx.Client)
            assert isinstance(async_client, httpx.AsyncClient)
            try:
                self.assertFalse(sync_client.trust_env)
                self.assertFalse(async_client.trust_env)
                self.assertEqual(sync_client.timeout.read, 45)
                self.assertEqual(async_client.timeout.read, 45)
                self.assertEqual(model.model_name, "deepseek-flash")
                self.assertEqual(model.api_base, "https://api.deepseek.com")
                self.assertEqual(dict(os.environ), environment)
            finally:
                sync_client.close()
                await async_client.aclose()


class QueryConfigTests(TestCase):
    def test_query_api_ignores_proxy_environment(self) -> None:
        with patch.dict(os.environ, PROXY_ENV, clear=True):
            with patch("enterprise_agent.data.ProxyHandler", wraps=ProxyHandler) as proxy:
                source = QueryAPI("http://platform.example")
                proxy.assert_called_once_with({})
            with patch.object(
                source.opener, "open", return_value=BytesIO(b'{"items": []}')
            ) as request:
                self.assertEqual(source.get("services", start_ms=0, end_ms=1), {"items": []})
                request.assert_called_once_with(
                    "http://platform.example/api/v1/services?start_ms=0&end_ms=1", timeout=12
                )
            self.assertEqual(dict(os.environ), PROXY_ENV)
