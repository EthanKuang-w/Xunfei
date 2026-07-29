import unittest

from xunfei_playground.errors import PlaygroundError
from xunfei_playground.request_builder import build_request


BASE = {
    "app_id": "app-123",
    "instruction_label": "症状自查（zzzc）",
    "message": "我最近头疼两天，还有点恶心",
    "uid": "user-123456",
    "req_id": "req-123456",
    "deep_thinking": True,
}


class RequestBuilderTests(unittest.TestCase):
    def test_builds_symptom_request(self):
        request = build_request(**BASE)
        self.assertEqual(
            request["header"],
            {
                "appId": "app-123",
                "uid": "user-123456",
                "reqId": "req-123456",
            },
        )
        self.assertEqual(
            request["parameter"], {"domain": "x1", "instructCode": "zzzc"}
        )
        self.assertTrue(
            request["payload"]["message"]["text"].startswith("我最近头疼")
        )

    def test_omits_empty_optional_objects(self):
        request = build_request(
            **{
                **BASE,
                "instruction_label": "普通对话（不传指令）",
                "uid": "",
                "deep_thinking": False,
            }
        )
        self.assertNotIn("uid", request["header"])
        self.assertNotIn("parameter", request)

    def test_rejects_empty_message_and_files(self):
        with self.assertRaisesRegex(PlaygroundError, "不能同时为空"):
            build_request(**{**BASE, "message": ""})

    def test_pf_requires_one_image(self):
        with self.assertRaisesRegex(PlaygroundError, "必须且只能"):
            build_request(
                **{
                    **BASE,
                    "instruction_label": "拍皮肤（pf）",
                    "file_urls": "",
                }
            )

    def test_pf_forces_image_type(self):
        request = build_request(
            **{
                **BASE,
                "instruction_label": "拍皮肤（pf）",
                "message": "",
                "file_urls": "https://example.com/skin.jpg",
            }
        )
        self.assertEqual(
            request["payload"]["message"]["file"],
            [{"fileUrl": "https://example.com/skin.jpg", "fileType": "image"}],
        )

    def test_supports_per_file_types_from_frontend(self):
        request = build_request(
            **{
                **BASE,
                "files": [
                    {"url": "https://example.com/report.pdf", "type": "pdf"},
                    {"url": "https://example.com/photo.jpg", "type": "image"},
                ],
            }
        )
        self.assertEqual(
            request["payload"]["message"]["file"],
            [
                {
                    "fileUrl": "https://example.com/report.pdf",
                    "fileType": "pdf",
                },
                {
                    "fileUrl": "https://example.com/photo.jpg",
                    "fileType": "image",
                },
            ],
        )

    def test_incomplete_preview_is_allowed_explicitly(self):
        request = build_request(
            **{
                **BASE,
                "message": "",
                "allow_incomplete": True,
            }
        )
        self.assertEqual(request["payload"]["message"], {})


if __name__ == "__main__":
    unittest.main()
