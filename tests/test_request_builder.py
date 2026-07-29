import unittest
import uuid

from xunfei_playground.errors import PlaygroundError
from xunfei_playground.request_builder import (
    build_v35_request,
    validate_v35_request,
)


BASE = {
    "app_id": "app-123",
    "content": "我最近头疼两天，还有点恶心",
    "uid": "user-123456",
    "chat_id": "chat-123456",
    "trace_id": "trace-123456",
    "input_scene": "zzzc",
    "thinking": "enabled",
}


class RequestBuilderTests(unittest.TestCase):
    def test_builds_v35_symptom_request(self):
        request = build_v35_request(**BASE)

        self.assertEqual(
            request,
            {
                "appId": "app-123",
                "uid": "user-123456",
                "chatId": "chat-123456",
                "traceId": "trace-123456",
                "deviceType": "ios",
                "stream": True,
                "parameters": {
                    "inputScene": "zzzc",
                    "interactionMode": "text",
                    "interactionStyle": "health_coach",
                    "lang": "zh",
                    "thinking": "enabled",
                    "userInput": {
                        "content": "我最近头疼两天，还有点恶心",
                    },
                },
            },
        )

    def test_generates_uuid_ids_when_missing(self):
        request = build_v35_request(
            app_id="app-123",
            content="你好",
        )

        uuid.UUID(request["chatId"])
        uuid.UUID(request["traceId"])

    def test_rejects_empty_message_and_files(self):
        with self.assertRaisesRegex(
            PlaygroundError,
            "message and file list cannot both be empty",
        ):
            build_v35_request(**{**BASE, "content": ""})

    def test_allows_empty_draft_explicitly(self):
        request = build_v35_request(
            **{**BASE, "content": "", "allow_incomplete": True}
        )

        self.assertEqual(request["parameters"]["userInput"], {"content": ""})

    def test_builds_documented_file_fields(self):
        request = build_v35_request(
            **{
                **BASE,
                "content": "",
                "files": [
                    {
                        "input_media_id": "media-pdf-1",
                        "type": "pdf",
                        "file_source": "history",
                    },
                    {
                        "inputMediaId": "https://example.com/voice.mp3",
                        "type": "voice",
                        "fileSource": "current",
                    },
                ],
            }
        )

        self.assertEqual(
            request["parameters"]["userInput"]["files"],
            [
                {
                    "inputMediaId": "media-pdf-1",
                    "type": "pdf",
                    "fileSource": "history",
                },
                {
                    "inputMediaId": "https://example.com/voice.mp3",
                    "type": "voice",
                    "fileSource": "current",
                },
            ],
        )

    def test_preserves_empty_history_and_background_arrays(self):
        request = build_v35_request(
            **{
                **BASE,
                "history": [],
                "background": [],
            }
        )

        self.assertEqual(request["history"], [])
        self.assertEqual(request["background"], [])

    def test_builds_history_background_and_dial_status(self):
        request = build_v35_request(
            **{
                **BASE,
                "input_scene": "continueDial",
                "history": [
                    {
                        "role": "user",
                        "contentType": "text",
                        "content": "你好",
                    }
                ],
                "background": [
                    {
                        "type": "address",
                        "data": "eyJwcm92aW5jZSI6IuS6keWNl-ecciJ9",
                    }
                ],
                "dial_status": {
                    "skip": ["consultConfirm"],
                    "exec": ["sceneCard", "continueDial"],
                },
                "ext_params": {"grayStrategy": ["memory_2026_4_9"]},
            }
        )

        self.assertEqual(request["history"][0]["role"], "user")
        self.assertEqual(request["background"][0]["type"], "address")
        self.assertEqual(
            request["parameters"]["dialStatus"]["exec"],
            ["sceneCard", "continueDial"],
        )
        self.assertEqual(
            request["extParams"]["grayStrategy"],
            ["memory_2026_4_9"],
        )

    def test_rejects_invalid_enums_and_history(self):
        with self.assertRaisesRegex(PlaygroundError, "deviceType"):
            build_v35_request(**{**BASE, "device_type": "desktop"})
        with self.assertRaisesRegex(PlaygroundError, "history\\[0\\].role"):
            build_v35_request(
                **{
                    **BASE,
                    "history": [{"role": "system", "content": "test"}],
                }
            )

    def test_validates_manual_v35_request_without_dropping_extensions(self):
        request = build_v35_request(**BASE)
        request["vendorExtension"] = {"enabled": True}

        validated = validate_v35_request(request)

        self.assertIs(validated, request)
        self.assertEqual(validated["vendorExtension"], {"enabled": True})

    def test_manual_request_requires_stream_true(self):
        request = build_v35_request(**BASE)
        request["stream"] = False

        with self.assertRaisesRegex(
            PlaygroundError,
            "stream must be true",
        ):
            validate_v35_request(request)


if __name__ == "__main__":
    unittest.main()
