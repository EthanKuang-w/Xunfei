from __future__ import annotations

import ipaddress
import json
from typing import Any
from urllib.parse import urlparse

import httpx

from .config import Settings
from .errors import PlaygroundError

VALID_OCR_FILE_TYPES = {"image", "pdf"}


def validate_public_file_url(file_url: str) -> str:
    value = file_url.strip()
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise PlaygroundError(
            "File URL must be a complete public HTTP or HTTPS URL."
        )
    hostname = parsed.hostname.lower()
    if hostname == "localhost" or hostname.endswith(".localhost"):
        raise PlaygroundError("The Xiaoyi service cannot read a localhost file URL.")
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        address = None
    if address and (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_unspecified
    ):
        raise PlaygroundError(
            "The Xiaoyi service cannot read a private-network file URL."
        )
    return value


async def resolve_file_url(
    settings: Settings,
    access_token: str,
    file_url: str,
    *,
    file_type: str = "image",
    uid: str = "",
) -> dict[str, Any]:
    url = validate_public_file_url(file_url)
    normalised_type = file_type.strip().lower()
    if normalised_type not in VALID_OCR_FILE_TYPES:
        raise PlaygroundError("OCR file type must be image or pdf.")
    payload: dict[str, str] = {"fileUrl": url, "fileType": normalised_type}
    if uid.strip():
        payload["uid"] = uid.strip()

    try:
        async with httpx.AsyncClient(timeout=settings.http_timeout) as client:
            response = await client.post(
                settings.file_ocr_url,
                json=payload,
                headers={
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                    "Authorization": settings.authorization_value(access_token),
                },
            )
            response.raise_for_status()
            body = json.loads(response.content.decode("utf-8"))
    except httpx.TimeoutException as exc:
        raise PlaygroundError(
            "Timed out while Xiaoyi downloaded and processed the file URL."
        ) from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise PlaygroundError(f"Xiaoyi file OCR request failed: {exc}") from exc

    if not isinstance(body, dict) or body.get("code") != 1:
        message = body.get("msg") if isinstance(body, dict) else None
        raise PlaygroundError(
            f"Xiaoyi file OCR request failed: {message or 'unexpected response'}"
        )
    data = body.get("data")
    if not isinstance(data, dict) or not data.get("inputMediaId"):
        raise PlaygroundError(
            "Xiaoyi file OCR response does not contain data.inputMediaId."
        )

    return {
        "inputMediaId": str(data["inputMediaId"]),
        "fileMediaType": data.get("fileMediaType"),
        "fileType": data.get("fileType"),
        "ocrSubType": data.get("ocrSubType"),
        "ocrObject": data.get("ocrObject"),
        "ocrData": data,
    }
