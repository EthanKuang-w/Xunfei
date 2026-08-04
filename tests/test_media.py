import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from xunfei_playground.config import Settings
from xunfei_playground.errors import PlaygroundError
from xunfei_playground.media import resolve_file_url, validate_public_file_url


SETTINGS = Settings(
    base_url="https://api.example.com",
    app_id="app-id",
    secret="secret",
    http_timeout=20,
    sse_timeout=300,
    auth_scheme="Bearer",
    host="127.0.0.1",
    port=7860,
)


class MediaTests(unittest.TestCase):
    def test_rejects_local_and_private_image_urls(self):
        for url in (
            "http://localhost/image.png",
            "http://127.0.0.1/image.png",
            "http://192.168.1.2/image.png",
            "file:///tmp/image.png",
        ):
            with self.subTest(url=url), self.assertRaises(PlaygroundError):
                validate_public_file_url(url)

    def test_resolves_public_image_url_to_media_id(self):
        response = MagicMock()
        response.raise_for_status.return_value = None
        response.content = (
            b'{"code":1,"data":{"inputMediaId":"media-123",'
            b'"fileMediaType":"picture","fileType":"skinPictures",'
            b'"ocrSubType":"humanSkinPhoto"}}'
        )
        client = AsyncMock()
        client.post.return_value = response
        context = AsyncMock()
        context.__aenter__.return_value = client

        with patch(
            "xunfei_playground.media.httpx.AsyncClient",
            return_value=context,
        ):
            result = asyncio.run(
                resolve_file_url(
                    SETTINGS,
                    "private-token",
                    "https://cdn.example.com/image.png",
                    uid="user-123",
                )
            )

        self.assertEqual(result["inputMediaId"], "media-123")
        client.post.assert_awaited_once_with(
            "https://api.example.com/api/chatDr-agent/v4/fileOcrByUrl",
            json={
                "fileUrl": "https://cdn.example.com/image.png",
                "fileType": "image",
                "uid": "user-123",
            },
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Authorization": "Bearer private-token",
            },
        )

    def test_resolves_public_pdf_url_to_media_id_and_returns_ocr_data(self):
        response = MagicMock()
        response.raise_for_status.return_value = None
        response.content = (
            b'{"code":1,"data":{"inputMediaId":"pdf-media-1",'
            b'"fileMediaType":"pdf","ocrObject":{"generalOcrText":"report"}}}'
        )
        client = AsyncMock()
        client.post.return_value = response
        context = AsyncMock()
        context.__aenter__.return_value = client

        with patch("xunfei_playground.media.httpx.AsyncClient", return_value=context):
            result = asyncio.run(
                resolve_file_url(
                    SETTINGS,
                    "private-token",
                    "https://cdn.example.com/report.pdf",
                    file_type="pdf",
                    uid="user-123",
                )
            )

        self.assertEqual(result["inputMediaId"], "pdf-media-1")
        self.assertEqual(result["ocrObject"]["generalOcrText"], "report")
        self.assertEqual(result["ocrData"]["fileMediaType"], "pdf")
        client.post.assert_awaited_once_with(
            "https://api.example.com/api/chatDr-agent/v4/fileOcrByUrl",
            json={
                "fileUrl": "https://cdn.example.com/report.pdf",
                "fileType": "pdf",
                "uid": "user-123",
            },
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Authorization": "Bearer private-token",
            },
        )

    def test_rejects_success_response_without_media_id(self):
        response = MagicMock()
        response.raise_for_status.return_value = None
        response.content = b'{"code":1,"data":{}}'
        client = AsyncMock()
        client.post.return_value = response
        context = AsyncMock()
        context.__aenter__.return_value = client

        with (
            patch(
                "xunfei_playground.media.httpx.AsyncClient",
                return_value=context,
            ),
            self.assertRaisesRegex(PlaygroundError, "inputMediaId"),
        ):
            asyncio.run(
                resolve_file_url(
                    SETTINGS,
                    "private-token",
                    "https://cdn.example.com/image.png",
                )
            )

    def test_rejects_unsupported_ocr_file_type_before_network_call(self):
        with self.assertRaisesRegex(PlaygroundError, "image or pdf"):
            asyncio.run(
                resolve_file_url(
                    SETTINGS,
                    "private-token",
                    "https://cdn.example.com/audio.mp3",
                    file_type="voice",
                )
            )


if __name__ == "__main__":
    unittest.main()
