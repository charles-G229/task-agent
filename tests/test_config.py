import os
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx

from task_agent.config import create_model

PROXY_ENV = {
    name: "socks://127.0.0.1:12000"
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")
}


class ModelConfigTests(IsolatedAsyncioTestCase):
    async def test_model_ignores_proxy_environment(self) -> None:
        environment = {**PROXY_ENV, "DEEPSEEK_API_KEY": "test-placeholder"}
        with (
            patch.dict(os.environ, environment, clear=True),
            patch("task_agent.config.httpx.HTTPTransport", wraps=httpx.HTTPTransport) as transport,
            patch(
                "task_agent.config.httpx.AsyncHTTPTransport", wraps=httpx.AsyncHTTPTransport
            ) as async_transport,
        ):
            model = create_model()
            sync_client = model.http_client
            async_client = model.http_async_client
            assert isinstance(sync_client, httpx.Client)
            assert isinstance(async_client, httpx.AsyncClient)
            try:
                transport.assert_called_once_with(local_address="0.0.0.0", trust_env=False)
                async_transport.assert_called_once_with(local_address="0.0.0.0", trust_env=False)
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
