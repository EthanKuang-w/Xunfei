import asyncio
import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from xunfei_playground.auth import TokenProvider
from xunfei_playground.config import Settings
from xunfei_playground.websocket_client import stream_frames


def settings() -> Settings:
    return Settings(
        base_url="https://api.example.com",
        app_id="app-123",
        secret="secret-456",
        http_timeout=20,
        ws_timeout=120,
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


class FakeWebSocket:
    def __init__(self):
        self.sent = []

    async def send(self, value):
        self.sent.append(value)

    async def recv(self):
        return json.dumps(
            {
                "header": {"code": 1, "message": "正常消息返回"},
                "data": {
                    "answers": [
                        {
                            "seq": 0,
                            "status": 2,
                            "text": "完成",
                        }
                    ]
                },
            },
            ensure_ascii=False,
        )


class FakeWebSocketContext:
    def __init__(self, websocket):
        self.websocket = websocket

    async def __aenter__(self):
        return self.websocket

    async def __aexit__(self, *_args):
        return None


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

    def test_websocket_automatically_uses_token_in_authorization_query(self):
        fake_socket = FakeWebSocket()

        async def collect():
            return [
                frame
                async for frame in stream_frames(
                    settings(),
                    "token value/+",
                    {
                        "header": {
                            "appId": "app-123",
                            "reqId": "request123456",
                        },
                        "payload": {"message": {"text": "测试"}},
                    },
                )
            ]

        with patch(
            "xunfei_playground.websocket_client.websockets.connect",
            return_value=FakeWebSocketContext(fake_socket),
        ) as connect:
            frames = asyncio.run(collect())

        websocket_url = connect.call_args.args[0]
        self.assertEqual(
            urlparse(websocket_url).path,
            "/api/chatDr-agent-socket/v3/chat",
        )
        self.assertEqual(
            parse_qs(urlparse(websocket_url).query)["Authorization"],
            ["token value/+"],
        )
        self.assertEqual(len(fake_socket.sent), 1)
        self.assertEqual(frames[0]["data"]["answers"][0]["status"], 2)


if __name__ == "__main__":
    unittest.main()
