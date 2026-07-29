import asyncio
import unittest
from unittest.mock import patch

from xunfei_playground.config import Settings
from xunfei_playground.errors import PlaygroundError
from xunfei_playground.sse_client import SSEParser, stream_sse_events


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


class FakeStreamResponse:
    is_error = False
    encoding = "utf-8"
    reason_phrase = "OK"
    status_code = 200
    headers = {"content-type": "text/event-stream; charset=utf-8"}

    def __init__(self, chunks, *, block_after_chunks=False):
        self.chunks = chunks
        self.block_after_chunks = block_after_chunks
        self.exited = False
        self.cancelled = False
        self.chunk_sent = asyncio.Event() if block_after_chunks else None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        self.exited = True

    async def aiter_text(self):
        try:
            for chunk in self.chunks:
                yield chunk
                if self.chunk_sent is not None:
                    self.chunk_sent.set()
            if self.block_after_chunks:
                await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise


class FakeSSEClient:
    def __init__(self, response):
        self.response = response
        self.calls = []
        self.exited = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        self.exited = True

    def stream(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return self.response


class FakeErrorResponse(FakeStreamResponse):
    is_error = True
    status_code = 500
    reason_phrase = "Internal Server Error"
    headers = {
        "content-type": "application/json",
        "x-request-id": "request-123",
        "set-cookie": "must-not-be-logged",
    }

    async def aread(self):
        return b""


class FakeJsonResponse(FakeStreamResponse):
    headers = {"content-type": "application/json; charset=utf-8"}

    async def aread(self):
        return '{"code":4002,"msg":"当前Token没有权限"}'.encode()


class SSEParserTests(unittest.TestCase):
    def test_parses_json_split_across_network_chunks(self):
        parser = SSEParser()

        self.assertEqual(parser.feed('data: {"event":{"type":"TEXT_'), [])
        events = parser.feed('MESSAGE_CONTENT"},"value":"你好"}\n\n')

        self.assertEqual(len(events), 1)
        self.assertEqual(
            events[0].json_data()["event"]["type"],
            "TEXT_MESSAGE_CONTENT",
        )

    def test_parses_multiple_events_and_crlf(self):
        parser = SSEParser()

        events = parser.feed(
            "event: message\r\n"
            "id: 7\r\n"
            'data: {"value":1}\r\n\r\n'
            'data: {"value":2}\r\n\r\n'
        )

        self.assertEqual([event.json_data()["value"] for event in events], [1, 2])
        self.assertEqual(events[0].event, "message")
        self.assertEqual(events[0].event_id, "7")

    def test_joins_multiline_data_and_preserves_non_json(self):
        parser = SSEParser()

        events = parser.feed("data: first\ndata: second\n\n")

        self.assertEqual(events[0].data, "first\nsecond")
        self.assertEqual(events[0].json_data(), "first\nsecond")

    def test_settings_build_v35_url_and_authorization_header(self):
        current = settings()

        self.assertEqual(
            current.sse_chat_url,
            "https://api.example.com/api/chatDr-agent/v1/sse/dial/general",
        )
        self.assertEqual(
            current.authorization_value("token-value"),
            "Bearer token-value",
        )

    def test_settings_supports_raw_access_token_authorization(self):
        current = settings()
        raw_settings = Settings(
            base_url=current.base_url,
            app_id=current.app_id,
            secret=current.secret,
            http_timeout=current.http_timeout,
            sse_timeout=current.sse_timeout,
            auth_scheme="",
            host=current.host,
            port=current.port,
        )

        self.assertEqual(
            raw_settings.authorization_value("token-value"),
            "token-value",
        )

    def test_posts_v35_request_with_bearer_token(self):
        response = FakeStreamResponse(
            ['data: {"event":{"type":"RUN_FINISHED"}}\n\n']
        )
        client = FakeSSEClient(response)
        request = {"appId": "app-123", "stream": True, "parameters": {}}

        async def collect():
            return [
                event
                async for event in stream_sse_events(
                    settings(),
                    "private-token",
                    request,
                )
            ]

        with patch(
            "xunfei_playground.sse_client.httpx.AsyncClient",
            return_value=client,
        ):
            events = asyncio.run(collect())

        method, url, kwargs = client.calls[0]
        self.assertEqual(method, "POST")
        self.assertEqual(
            url,
            "https://api.example.com/api/chatDr-agent/v1/sse/dial/general",
        )
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer private-token")
        self.assertEqual(kwargs["json"], request)
        self.assertEqual(
            events[0].json_data()["event"]["type"],
            "RUN_FINISHED",
        )
        self.assertTrue(response.exited)
        self.assertTrue(client.exited)

    def test_http_error_exposes_safe_structured_diagnostics(self):
        response = FakeErrorResponse([])
        client = FakeSSEClient(response)

        async def collect():
            return [
                event
                async for event in stream_sse_events(
                    settings(),
                    "private-token",
                    {"appId": "app-123"},
                )
            ]

        with patch(
            "xunfei_playground.sse_client.httpx.AsyncClient",
            return_value=client,
        ):
            with self.assertRaises(PlaygroundError) as raised:
                asyncio.run(collect())

        self.assertIn("HTTP 500", str(raised.exception))
        self.assertIn("response body is empty", str(raised.exception))
        diagnostics = raised.exception.diagnostics
        self.assertEqual(diagnostics["httpStatus"], 500)
        self.assertTrue(diagnostics["responseBodyEmpty"])
        self.assertEqual(
            diagnostics["responseHeaders"]["x-request-id"],
            "request-123",
        )
        self.assertNotIn("set-cookie", diagnostics["responseHeaders"])
        self.assertNotIn("private-token", str(diagnostics))

    def test_http_200_json_business_error_is_not_treated_as_sse(self):
        response = FakeJsonResponse([])
        client = FakeSSEClient(response)

        async def collect():
            return [
                event
                async for event in stream_sse_events(
                    settings(),
                    "private-token",
                    {"appId": "app-123"},
                )
            ]

        with patch(
            "xunfei_playground.sse_client.httpx.AsyncClient",
            return_value=client,
        ):
            with self.assertRaises(PlaygroundError) as raised:
                asyncio.run(collect())

        self.assertIn("business code 4002", str(raised.exception))
        diagnostics = raised.exception.diagnostics
        self.assertEqual(diagnostics["httpStatus"], 200)
        self.assertEqual(diagnostics["businessResponse"]["code"], 4002)
        self.assertNotIn("private-token", str(diagnostics))

    def test_cancellation_closes_upstream_sse_context(self):
        async def run():
            response = FakeStreamResponse(
                ['data: {"event":{"type":"RUN_STARTED"}}\n\n'],
                block_after_chunks=True,
            )
            client = FakeSSEClient(response)

            async def consume():
                async for _event in stream_sse_events(
                    settings(),
                    "private-token",
                    {"appId": "app-123"},
                ):
                    pass

            with patch(
                "xunfei_playground.sse_client.httpx.AsyncClient",
                return_value=client,
            ):
                task = asyncio.create_task(consume())
                self.assertIsNotNone(response.chunk_sent)
                await response.chunk_sent.wait()
                await asyncio.sleep(0)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task

            self.assertTrue(response.cancelled)
            self.assertTrue(response.exited)
            self.assertTrue(client.exited)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
