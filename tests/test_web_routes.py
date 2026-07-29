import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import app
from app import server


class WebRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server)

    def test_frontend_is_served(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("讯飞晓医 API Playground", response.text)
        self.assertIn("/static/app.js", response.text)

    def test_config_status_does_not_expose_secret(self):
        response = self.client.get("/api/config/status")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIn("configured", body)
        self.assertNotIn("secret", body)
        self.assertNotIn("accessToken", body)

    def test_runtime_configuration_gets_token_without_exposing_it(self):
        with patch.object(
            app.token_provider,
            "get",
            new=AsyncMock(return_value="private-access-token"),
        ) as get_token:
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
                "instruction": "报告解读（bgjd）",
                "message": "请解读报告",
                "uid": "user123456",
                "req_id": "request123456",
                "deep_thinking": True,
                "files": [
                    {
                        "url": "https://example.com/report.pdf",
                        "type": "pdf",
                    }
                ],
            },
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["ok"])
        request = body["request"]
        self.assertEqual(
            request["parameter"],
            {"domain": "x1", "instructCode": "bgjd"},
        )
        self.assertEqual(
            request["payload"]["message"]["file"],
            [
                {
                    "fileUrl": "https://example.com/report.pdf",
                    "fileType": "pdf",
                }
            ],
        )

    def test_preview_supports_empty_draft(self):
        response = self.client.post(
            "/api/request/preview",
            json={
                "instruction": "普通对话（不传指令）",
                "message": "",
                "uid": "user123456",
                "req_id": "request123456",
                "files": [],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])

    def test_websocket_reports_missing_configuration(self):
        with self.client.websocket_connect("/ws/chat") as websocket:
            websocket.send_json(
                {
                    "type": "start",
                    "request": {
                        "header": {
                            "appId": "test-app",
                            "reqId": "request123456",
                        },
                        "payload": {"message": {"text": "测试问题"}},
                    },
                }
            )
            status = websocket.receive_json()
            error = websocket.receive_json()
        self.assertEqual(status, {"type": "status", "state": "authenticating"})
        self.assertEqual(error["type"], "error")
        self.assertIn("XUNFEI_BASE_URL", error["message"])


if __name__ == "__main__":
    unittest.main()
