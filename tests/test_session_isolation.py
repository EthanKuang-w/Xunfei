import unittest
from unittest.mock import AsyncMock, patch

import app
from fastapi.testclient import TestClient
from xunfei_playground.session_registry import claim_chat_id, reset_registry
from xunfei_playground.sse_client import SSEEvent


class SessionIsolationTests(unittest.TestCase):
    def setUp(self):
        reset_registry()
        self.client_context = TestClient(app.server)
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        reset_registry()

    def test_claim_chat_id_binds_first_owner(self):
        self.assertTrue(claim_chat_id("user-A", "chat-1"))
        self.assertFalse(claim_chat_id("user-B", "chat-1"))
        self.assertTrue(claim_chat_id("user-A", "chat-1"))

    def test_same_user_reuses_chat_id(self):
        self.assertTrue(claim_chat_id("user-A", "chat-2"))
        self.assertTrue(claim_chat_id("user-A", "chat-2"))

    def test_different_user_conflict_rejects(self):
        self.assertTrue(claim_chat_id("user-A", "chat-3"))
        self.assertFalse(claim_chat_id("user-B", "chat-3"))

    def test_chat_stream_route_rejects_conflicting_chat_ownership(self):
        async def fake_events(*_args, **_kwargs):
            yield SSEEvent(
                raw='data: {"event":{"type":"RUN_STARTED"}}',
                data='{"event":{"type":"RUN_STARTED"}}',
            )
            yield SSEEvent(
                raw='data: {"event":{"type":"RUN_FINISHED"}}',
                data='{"event":{"type":"RUN_FINISHED"}}',
            )

        first_request = {
            "appId": "app-123",
            "uid": "user-A",
            "chatId": "chat-own-1",
            "traceId": "trace-123456",
            "deviceType": "ios",
            "stream": True,
            "parameters": {
                "inputScene": "common",
                "interactionMode": "text",
                "interactionStyle": "health_coach",
                "lang": "zh",
                "thinking": "disabled",
                "userInput": {"content": "hello"},
            },
        }
        second_request = {**first_request, "uid": "user-B"}

        with patch.object(
            app.token_provider,
            "get",
            new=AsyncMock(return_value="private-token"),
        ) as get_token:
            with patch.object(app, "stream_sse_events", new=fake_events):
                response = self.client.post(
                    "/api/chat/stream",
                    json={"request": first_request},
                )
                self.assertEqual(response.status_code, 200)
                self.assertIn("RUN_FINISHED", response.text)

                conflict = self.client.post(
                    "/api/chat/stream",
                    json={"request": second_request},
                )

        self.assertEqual(conflict.status_code, 403)
        self.assertIn("CHAT_OWNERSHIP_MISMATCH", conflict.text)
        self.assertEqual(get_token.await_count, 1)
