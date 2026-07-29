import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from xunfei_playground.auth import TokenProvider
from xunfei_playground.config import (
    Settings,
    has_persistent_api_settings,
    save_api_settings,
)


def settings() -> Settings:
    return Settings(
        base_url="https://api.example.com",
        app_id="app-123",
        secret="secret-456",
        http_timeout=20,
        sse_timeout=300,
        auth_scheme="Bearer",
        host="127.0.0.1",
        port=7860,
    )


class FakeResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {
            "code": 1,
            "data": {"accessToken": "token-value", "expiresIn": 7200},
            "msg": "操作成功",
        }


class FakeHttpClient:
    def __init__(self):
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return FakeResponse()


class AuthFlowTests(unittest.TestCase):
    def test_token_provider_posts_app_id_and_secret_then_caches_token(self):
        provider = TokenProvider()
        client = FakeHttpClient()
        with patch(
            "xunfei_playground.auth.httpx.AsyncClient",
            return_value=client,
        ):
            first = asyncio.run(provider.get(settings()))
            second = asyncio.run(provider.get(settings()))

        self.assertEqual(first, "token-value")
        self.assertEqual(second, "token-value")
        self.assertEqual(len(client.calls), 1)
        url, kwargs = client.calls[0]
        self.assertEqual(
            url,
            "https://api.example.com/api/chatDr-agent/v3/oauth/getAccessToken",
        )
        self.assertEqual(
            kwargs["json"],
            {"appId": "app-123", "secret": "secret-456"},
        )

    def test_saves_api_credentials_to_gitignored_env_format(self):
        with tempfile.TemporaryDirectory() as directory:
            env_path = Path(directory) / ".env"
            saved_path = save_api_settings(
                "https://api.example.com",
                "app-123",
                "secret-456",
                env_path=env_path,
            )

            self.assertEqual(saved_path, env_path)
            self.assertTrue(has_persistent_api_settings(env_path=env_path))
            content = env_path.read_text(encoding="utf-8")
            self.assertIn("XUNFEI_BASE_URL='https://api.example.com'", content)
            self.assertIn("XUNFEI_APP_ID='app-123'", content)
            self.assertIn("XUNFEI_SECRET='secret-456'", content)


if __name__ == "__main__":
    unittest.main()
