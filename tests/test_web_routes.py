import asyncio
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import app
from app import server
from xunfei_playground.errors import PlaygroundError
from xunfei_playground.conversation_store import get_history, reset_conversations
from xunfei_playground.sse_client import SSEEvent

V35_REQUEST = {
    "appId": "app-123",
    "uid": "user-123456",
    "chatId": "chat-123456",
    "traceId": "trace-123456",
    "deviceType": "ios",
    "stream": True,
    "parameters": {
        "inputScene": "common",
        "interactionMode": "text",
        "interactionStyle": "health_coach",
        "lang": "zh",
        "thinking": "disabled",
        "userInput": {"content": "你好"},
    },
}


class WebRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client_context = TestClient(server)
        cls.client = cls.client_context.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client_context.__exit__(None, None, None)

    def setUp(self):
        self.temp_directory = tempfile.TemporaryDirectory()
        os.environ["XUNFEI_CONVERSATION_DB"] = os.path.join(
            self.temp_directory.name,
            "conversations.sqlite3",
        )

    def tearDown(self):
        app.session_registry.reset_registry()
        reset_conversations()
        os.environ.pop("XUNFEI_CONVERSATION_DB", None)
        self.temp_directory.cleanup()

    def test_frontend_is_served(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Xunfei Xiaoyi API Playground", response.text)
        self.assertIn("/static/app.js", response.text)
        self.assertIn('id="anonymousToggle" type="checkbox" checked', response.text)

    def test_chat_id_is_fixed_for_the_active_conversation(self):
        page = self.client.get("/")
        script = self.client.get("/static/app.js")

        self.assertEqual(page.status_code, 200)
        self.assertEqual(script.status_code, 200)
        self.assertIn('id="chatIdInput" autocomplete="off" readonly', page.text)
        self.assertIn("chat_id: state.chatId", script.text)
        self.assertIn("function regenerateRequestOnly()", script.text)
        self.assertIn("state.traceId = makeUuid();", script.text)

    def test_legacy_websocket_route_is_not_registered(self):
        self.assertNotIn("/ws/chat", {route.path for route in server.routes})

    def test_config_status_does_not_expose_secret(self):
        response = self.client.get("/api/config/status")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIn("configured", body)
        self.assertNotIn("secret", body)
        self.assertNotIn("accessToken", body)

    def test_specialty_triage_prompt_template_is_available(self):
        response = self.client.get("/api/prompt/template")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["name"], "specialty_triage")
        self.assertIn("{{用户输入的症状文本}}", body["template"])
        self.assertIn("【曉醫共用規則】", body["template"])
        self.assertIn("【目前模組：專科建議】", body["template"])

    def test_app_prompt_presets_expose_four_services(self):
        response = self.client.get("/api/prompt/presets")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIn("【目前模式：一般健康諮詢】", body["generalPrompt"])
        presets = body["presets"]
        self.assertEqual(
            [item["id"] for item in presets],
            ["symptom", "report", "medication", "specialty"],
        )
        configured = {
            item["id"]: item["promptConfigured"]
            for item in presets
        }
        self.assertEqual(
            configured,
            {
                "symptom": True,
                "report": True,
                "medication": True,
                "specialty": True,
            },
        )
        for preset in presets:
            self.assertIn("【曉醫共用規則】", preset["generalPrompt"])
            self.assertIn("【目前模組：", preset["modulePrompt"])
            self.assertEqual(
                preset["promptTemplate"],
                f'{preset["generalPrompt"].strip()}\n\n{preset["modulePrompt"].strip()}',
            )
        self.assertEqual(
            {item["inputScene"] for item in presets},
            {"common", "healthExaminationReportExplain"},
        )
        self.assertEqual(
            next(item for item in presets if item["id"] == "report")["inputScene"],
            "healthExaminationReportExplain",
        )

    def test_runtime_configuration_gets_token_without_exposing_it(self):
        with (
            patch.object(
                app.token_provider,
                "get",
                new=AsyncMock(return_value="private-access-token"),
            ) as get_token,
            patch.object(app, "save_api_settings") as save_settings,
        ):
            response = self.client.post(
                "/api/configure",
                json={
                    "base_url": "https://api.example.com",
                    "app_id": "test-app-id",
                    "secret": "test-secret",
                },
            )
        try:
            self.assertEqual(response.status_code, 200)
            body = response.json()
            self.assertTrue(body["ok"])
            self.assertNotIn("secret", body)
            self.assertNotIn("accessToken", body)
            configured_settings = get_token.await_args.args[0]
            self.assertEqual(
                configured_settings.token_url,
                "https://api.example.com/api/chatDr-agent/v3/oauth/getAccessToken",
            )
            self.assertEqual(configured_settings.app_id, "test-app-id")
            self.assertEqual(configured_settings.secret, "test-secret")
            save_settings.assert_called_once_with(
                "https://api.example.com",
                "test-app-id",
                "test-secret",
            )
        finally:
            app.runtime_settings = None
            app.token_provider.clear()

    def test_runtime_configuration_reuses_saved_secret(self):
        app.runtime_settings = app.Settings(
            base_url="https://api.example.com",
            app_id="saved-app-id",
            secret="saved-secret",
            http_timeout=20,
            sse_timeout=300,
            auth_scheme="Bearer",
            host="127.0.0.1",
            port=7860,
        )
        with (
            patch.object(
                app.token_provider,
                "get",
                new=AsyncMock(return_value="private-access-token"),
            ),
            patch.object(app, "save_api_settings") as save_settings,
        ):
            response = self.client.post(
                "/api/configure",
                json={
                    "base_url": "https://api.example.com",
                    "app_id": "saved-app-id",
                    "secret": "",
                },
            )
        try:
            self.assertTrue(response.json()["ok"])
            save_settings.assert_called_once_with(
                "https://api.example.com",
                "saved-app-id",
                "saved-secret",
            )
            self.assertNotIn("saved-secret", response.text)
        finally:
            app.runtime_settings = None
            app.token_provider.clear()

    def test_runtime_configuration_requires_secret_for_changed_app_id(self):
        app.runtime_settings = app.Settings(
            base_url="https://api.example.com",
            app_id="saved-app-id",
            secret="saved-secret",
            http_timeout=20,
            sse_timeout=300,
            auth_scheme="Bearer",
            host="127.0.0.1",
            port=7860,
        )
        with patch.object(
            app.token_provider,
            "get",
            new=AsyncMock(return_value="should-not-be-used"),
        ) as get_token:
            response = self.client.post(
                "/api/configure",
                json={
                    "base_url": "https://api.example.com",
                    "app_id": "new-app-id",
                    "secret": "",
                },
            )
        try:
            self.assertFalse(response.json()["ok"])
            self.assertIn("changing the appId", response.json()["error"])
            get_token.assert_not_awaited()
        finally:
            app.runtime_settings = None
            app.token_provider.clear()

    def test_runtime_configuration_rejects_invalid_domain(self):
        response = self.client.post(
            "/api/configure",
            json={
                "base_url": "not-a-url",
                "app_id": "test-app-id",
                "secret": "test-secret",
            },
        )
        self.assertFalse(response.json()["ok"])

    def test_preview_uses_documented_file_fields(self):
        response = self.client.post(
            "/api/request/preview",
            json={
                "input_scene": "healthExaminationReportExplain",
                "message": "请解读报告",
                "uid": "user123456",
                "chat_id": "chat-123456",
                "trace_id": "trace-123456",
                "thinking": "enabled",
                "files": [
                    {
                        "input_media_id": "media-report-1",
                        "type": "pdf",
                        "file_source": "history",
                    }
                ],
                "history": [],
                "background": [],
            },
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["ok"])
        request = body["request"]
        self.assertEqual(
            request["parameters"]["inputScene"],
            "healthExaminationReportExplain",
        )
        self.assertEqual(request["parameters"]["thinking"], "enabled")
        self.assertTrue(request["stream"])
        self.assertEqual(
            request["parameters"]["userInput"]["files"],
            [
                {
                    "inputMediaId": "media-report-1",
                    "type": "pdf",
                    "fileSource": "history",
                }
            ],
        )
        self.assertEqual(request["history"], [])
        self.assertEqual(request["background"], [])

    def test_preview_supports_empty_draft(self):
        response = self.client.post(
            "/api/request/preview",
            json={
                "input_scene": "common",
                "message": "",
                "uid": "user123456",
                "chat_id": "chat-123456",
                "trace_id": "trace-123456",
                "files": [],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        request = response.json()["request"]
        self.assertEqual(request["parameters"]["inputScene"], "common")
        self.assertEqual(request["parameters"]["userInput"]["content"], "")

    def test_preview_applies_specialty_triage_prompt(self):
        response = self.client.post(
            "/api/request/preview",
            json={
                "input_scene": "zzzc",
                "message": "我头疼两天，还有点恶心",
                "uid": "",
                "chat_id": "chat-123456",
                "trace_id": "trace-123456",
                "prompt_enabled": True,
                "prompt_template": (
                    "Role: triage assistant\n"
                    "User symptoms: {{用户输入的症状文本}}"
                ),
            },
        )
        self.assertEqual(response.status_code, 200)
        content = response.json()["request"]["parameters"]["userInput"]["content"]
        self.assertEqual(
            content,
            (
                "【本次用戶輸入】\n我头疼两天，还有点恶心\n\n"
                "Role: triage assistant\nUser symptoms: 我头疼两天，还有点恶心"
            ),
        )

    def test_image_url_route_returns_media_id_without_exposing_token(self):
        with (
            patch.object(
                app.token_provider,
                "get",
                new=AsyncMock(return_value="private-token"),
            ),
            patch.object(
                app,
                "resolve_file_url",
                new=AsyncMock(
                    return_value={
                        "inputMediaId": "media-123",
                        "fileMediaType": "picture",
                        "fileType": "skinPictures",
                        "ocrSubType": "humanSkinPhoto",
                        "ocrObject": {"generalOcrText": "visible OCR"},
                        "ocrData": {
                            "inputMediaId": "media-123",
                            "ocrObject": {"generalOcrText": "visible OCR"},
                        },
                    }
                ),
            ) as resolve,
        ):
            response = self.client.post(
                "/api/media/resolve-url",
                json={
                    "file_url": "https://cdn.example.com/image.png",
                    "file_type": "image",
                    "uid": "",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.assertEqual(response.json()["inputMediaId"], "media-123")
        self.assertEqual(
            response.json()["ocrData"]["ocrObject"]["generalOcrText"],
            "visible OCR",
        )
        self.assertNotIn("private-token", response.text)
        resolve.assert_awaited_once()

    def test_preview_omits_history_when_disabled_and_accepts_url_files(self):
        response = self.client.post(
            "/api/request/preview",
            json={
                "input_scene": "common",
                "message": "请分析这个报告",
                "uid": "user123456",
                "chat_id": "chat-123456",
                "trace_id": "trace-123456",
                "history_enabled": False,
                "history": [{"role": "user", "content": "上文"}],
                "files": [
                    {
                        "url": "https://example.com/report.pdf",
                        "type": "pdf",
                        "file_source": "current",
                    }
                ],
            },
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["ok"])
        request = body["request"]
        self.assertNotIn("history", request)
        self.assertEqual(
            request["parameters"]["userInput"]["files"][0]["inputMediaId"],
            "https://example.com/report.pdf",
        )

    def test_v35_chat_route_streams_local_sse_events(self):
        async def fake_events(*_args, **_kwargs):
            yield SSEEvent(
                raw='data: {"event":{"type":"RUN_STARTED"}}',
                data='{"event":{"code":0,"message":"Success","type":"RUN_STARTED"}}',
            )
            yield SSEEvent(
                raw='data: {"event":{"type":"TEXT_MESSAGE_CONTENT"}}',
                data=(
                    '{"event":{"code":0,"message":"Success",'
                    '"type":"TEXT_MESSAGE_CONTENT"},'
                    '"choices":[{"delta":{"content":"你好"}}]}'
                ),
            )
            yield SSEEvent(
                raw='data: {"event":{"type":"RUN_FINISHED"}}',
                data=(
                    '{"event":{"code":0,"message":"Success",'
                    '"type":"RUN_FINISHED"},'
                    '"choices":[{"finishReason":"stop","delta":{}}]}'
                ),
            )

        with (
            patch.object(
                app.token_provider,
                "get",
                new=AsyncMock(return_value="private-token"),
            ),
            patch.object(app, "stream_sse_events", new=fake_events),
        ):
            response = self.client.post(
                "/api/chat/stream",
                json={"request": V35_REQUEST},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.headers["content-type"],
            "text/event-stream; charset=utf-8",
        )
        self.assertIn('"state": "authenticating"', response.text)
        self.assertIn('"state": "requesting"', response.text)
        self.assertIn('"businessType": "RUN_STARTED"', response.text)
        self.assertIn('"type": "update"', response.text)
        self.assertIn('"answer": "你好"', response.text)
        self.assertIn('"finishReason": "stop"', response.text)
        self.assertIn('"completed": true', response.text)
        self.assertIn('"transport": "sse"', response.text)
        self.assertNotIn("private-token", response.text)

    def test_completed_chat_is_saved_and_added_to_next_preview_history(self):
        async def fake_events(*_args, **_kwargs):
            yield SSEEvent(
                raw='data: {"event":{"type":"TEXT_MESSAGE_CONTENT"}}',
                data=(
                    '{"event":{"type":"TEXT_MESSAGE_CONTENT"},'
                    '"choices":[{"delta":{"content":"assistant reply"}}]}'
                ),
            )
            yield SSEEvent(
                raw='data: {"event":{"type":"RUN_FINISHED"}}',
                data='{"event":{"type":"RUN_FINISHED"}}',
            )

        request = {**V35_REQUEST, "uid": "history-user", "chatId": "history-chat"}
        with (
            patch.object(app.token_provider, "get", new=AsyncMock(return_value="private-token")),
            patch.object(app, "stream_sse_events", new=fake_events),
        ):
            response = self.client.post(
                "/api/chat/stream",
                json={
                    "request": request,
                    "message": "raw user question",
                    "history_enabled": True,
                },
            )

        self.assertIn('"type": "complete"', response.text)
        self.assertEqual(
            get_history("history-user", "history-chat"),
            [
                {"role": "user", "content": "raw user question", "contentType": "text"},
                {"role": "assistant", "content": "assistant reply", "contentType": "text"},
            ],
        )

        preview = self.client.post(
            "/api/request/preview",
            json={
                "message": "follow-up",
                "uid": "history-user",
                "chat_id": "history-chat",
                "history_enabled": True,
                "history": [],
            },
        ).json()["request"]
        self.assertEqual(preview["history"], get_history("history-user", "history-chat"))

    def test_clear_conversation_removes_only_matching_uid_and_chat(self):
        app.append_exchange("user-a", "chat-a", "question", "answer")
        app.append_exchange("user-b", "chat-b", "other", "reply")

        response = self.client.post(
            "/api/conversation/clear",
            json={"uid": "user-a", "chat_id": "chat-a"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["removedMessages"], 2)
        self.assertEqual(get_history("user-a", "chat-a"), [])
        self.assertEqual(len(get_history("user-b", "chat-b")), 2)

    def test_conversation_list_and_detail_routes_restore_messages(self):
        app.append_exchange("restore-user", "restore-chat", "original question", "saved answer")

        listing = self.client.get("/api/conversations", params={"uid": "restore-user"})
        detail = self.client.get(
            "/api/conversations/restore-chat",
            params={"uid": "restore-user"},
        )

        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json()["conversations"][0]["chatId"], "restore-chat")
        self.assertEqual(
            [item["content"] for item in detail.json()["messages"]],
            ["original question", "saved answer"],
        )

    def test_v35_chat_route_requires_run_finished_before_success(self):
        async def fake_events(*_args, **_kwargs):
            yield SSEEvent(
                raw='data: {"event":{"type":"RUN_STARTED"}}',
                data='{"event":{"type":"RUN_STARTED"}}',
            )

        with (
            patch.object(
                app.token_provider,
                "get",
                new=AsyncMock(return_value="private-token"),
            ),
            patch.object(app, "stream_sse_events", new=fake_events),
        ):
            response = self.client.post(
                "/api/chat/stream",
                json={"request": V35_REQUEST},
            )

        self.assertIn('"type": "error"', response.text)
        self.assertIn("without a RUN_FINISHED", response.text)
        self.assertNotIn('"type": "complete"', response.text)

    def test_v35_chat_route_rejects_conflicting_chat_ownership_before_upstream(self):
        async def fake_events(*_args, **_kwargs):
            yield SSEEvent(
                raw='data: {"event":{"type":"RUN_STARTED"}}',
                data='{"event":{"type":"RUN_STARTED"}}',
            )
            yield SSEEvent(
                raw='data: {"event":{"type":"RUN_FINISHED"}}',
                data='{"event":{"type":"RUN_FINISHED"}}',
            )

        first_request = {**V35_REQUEST, "uid": "user-A", "chatId": "chat-own-1"}
        second_request = {**V35_REQUEST, "uid": "user-B", "chatId": "chat-own-1"}

        with (
            patch.object(
                app.token_provider,
                "get",
                new=AsyncMock(return_value="private-token"),
            ) as get_token,
            patch.object(app, "stream_sse_events", new=fake_events),
        ):
            response = self.client.post(
                "/api/chat/stream",
                json={"request": first_request},
            )
            self.assertEqual(response.status_code, 200)
            self.assertIn('"type": "complete"', response.text)

            conflict = self.client.post(
                "/api/chat/stream",
                json={"request": second_request},
            )

        self.assertEqual(conflict.status_code, 403)
        self.assertIn("CHAT_OWNERSHIP_MISMATCH", conflict.text)
        self.assertEqual(get_token.await_count, 1)

    def test_v35_chat_route_converts_run_error_to_local_error(self):
        async def fake_events(*_args, **_kwargs):
            yield SSEEvent(
                raw='data: {"event":{"type":"RUN_ERROR"}}',
                data=(
                    '{"event":{"type":"RUN_ERROR","code":500,'
                    '"detal":"模型服务异常"}}'
                ),
            )

        with (
            patch.object(
                app.token_provider,
                "get",
                new=AsyncMock(return_value="private-token"),
            ),
            patch.object(app, "stream_sse_events", new=fake_events),
        ):
            response = self.client.post(
                "/api/chat/stream",
                json={"request": V35_REQUEST},
            )

        self.assertIn('"type": "update"', response.text)
        self.assertIn('"type": "error"', response.text)
        self.assertIn("模型服务异常", response.text)
        self.assertNotIn('"type": "complete"', response.text)
        self.assertNotIn("private-token", response.text)

    def test_v35_chat_route_includes_safe_upstream_diagnostics(self):
        async def fake_events(*_args, **_kwargs):
            if False:
                yield
            raise PlaygroundError(
                "晓医 SSE 请求失败：HTTP 500，响应体为空",
                diagnostics={
                    "method": "POST",
                    "url": "https://api.example.com/sse",
                    "httpStatus": 500,
                    "responseHeaders": {"x-request-id": "request-123"},
                    "responseBody": "",
                    "responseBodyEmpty": True,
                },
            )

        with (
            patch.object(
                app.token_provider,
                "get",
                new=AsyncMock(return_value="private-token"),
            ),
            patch.object(app, "stream_sse_events", new=fake_events),
        ):
            response = self.client.post(
                "/api/chat/stream",
                json={"request": V35_REQUEST},
            )

        self.assertIn('"httpStatus": 500', response.text)
        self.assertIn('"responseBodyEmpty": true', response.text)
        self.assertIn("request-123", response.text)
        self.assertNotIn("private-token", response.text)

    def test_browser_disconnect_closes_upstream_stream(self):
        closed = False

        async def fake_events(*_args, **_kwargs):
            nonlocal closed
            try:
                yield SSEEvent(
                    raw='data: {"event":{"type":"RUN_STARTED"}}',
                    data='{"event":{"type":"RUN_STARTED"}}',
                )
                yield SSEEvent(
                    raw='data: {"event":{"type":"RUN_FINISHED"}}',
                    data='{"event":{"type":"RUN_FINISHED"}}',
                )
            finally:
                closed = True

        class DisconnectedRequest:
            async def is_disconnected(self):
                return True

        async def run():
            with (
                patch.object(
                    app.token_provider,
                    "get",
                    new=AsyncMock(return_value="private-token"),
                ),
                patch.object(app, "stream_sse_events", new=fake_events),
            ):
                response = await app.chat_stream(
                    app.ChatStreamInput(request=V35_REQUEST),
                    DisconnectedRequest(),
                )
                chunks = [chunk async for chunk in response.body_iterator]
                return "".join(chunks)

        response_text = asyncio.run(run())
        self.assertTrue(closed)
        self.assertIn('"state": "authenticating"', response_text)
        self.assertIn('"state": "requesting"', response_text)
        self.assertNotIn('"businessType"', response_text)
        self.assertNotIn('"type": "complete"', response_text)

    def test_v35_chat_route_reports_token_error_in_stream(self):
        with patch.object(
            app.token_provider,
            "get",
            new=AsyncMock(side_effect=PlaygroundError("缺少 API 配置")),
        ):
            response = self.client.post(
                "/api/chat/stream",
                json={"request": V35_REQUEST},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn('"type": "error"', response.text)
        self.assertIn('"stage": "authentication"', response.text)
        self.assertIn("缺少 API 配置", response.text)

    def test_v35_chat_route_rejects_chat_id_change_within_active_conversation(self):
        with patch.object(app.token_provider, "get", new=AsyncMock()) as get_token:
            response = self.client.post(
                "/api/chat/stream",
                json={
                    "request": V35_REQUEST,
                    "active_chat_id": "different-active-chat",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn('"type": "error"', response.text)
        self.assertIn("does not match the active conversation", response.text)
        get_token.assert_not_awaited()

    def test_v35_chat_route_rejects_invalid_request_before_authentication(self):
        with patch.object(
            app.token_provider,
            "get",
            new=AsyncMock(return_value="should-not-be-used"),
        ) as get_token:
            response = self.client.post(
                "/api/chat/stream",
                json={"request": {"appId": "app-123"}},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn('"stage": "validation"', response.text)
        self.assertIn("parameters", response.text)
        get_token.assert_not_awaited()

    def test_v35_chat_route_rejects_unresolved_file_url(self):
        request = {
            **V35_REQUEST,
            "parameters": {
                **V35_REQUEST["parameters"],
                "userInput": {
                    "content": "Explain this image",
                    "files": [
                        {
                            "inputMediaId": "https://cdn.example.com/image.png",
                            "type": "image",
                            "fileSource": "current",
                        }
                    ],
                },
            },
        }
        with patch.object(
            app.token_provider,
            "get",
            new=AsyncMock(return_value="should-not-be-used"),
        ) as get_token:
            response = self.client.post(
                "/api/chat/stream",
                json={"request": request},
            )

        self.assertIn('"stage": "validation"', response.text)
        self.assertIn("Get media ID", response.text)
        get_token.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
