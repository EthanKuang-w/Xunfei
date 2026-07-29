from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlencode

import websockets
from websockets.exceptions import WebSocketException

from .config import Settings
from .errors import PlaygroundError


async def stream_frames(
    settings: Settings,
    access_token: str,
    request: dict[str, Any],
) -> AsyncIterator[dict[str, Any]]:
    query = urlencode({"Authorization": access_token})
    url = f"{settings.websocket_base_url}?{query}"
    try:
        async with websockets.connect(
            url,
            open_timeout=settings.http_timeout,
            close_timeout=5,
            max_size=8 * 1024 * 1024,
        ) as websocket:
            await websocket.send(json.dumps(request, ensure_ascii=False))
            while True:
                raw = await asyncio.wait_for(
                    websocket.recv(), timeout=settings.ws_timeout
                )
                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8")
                try:
                    frame = json.loads(raw)
                except json.JSONDecodeError:
                    frame = {"raw": raw}
                if not isinstance(frame, dict):
                    frame = {"raw": frame}
                yield frame
                answers = (
                    frame.get("data", {}).get("answers", [])
                    if isinstance(frame.get("data"), dict)
                    else []
                )
                if any(
                    isinstance(answer, dict) and answer.get("status") == 2
                    for answer in answers
                ):
                    break
    except TimeoutError as exc:
        raise PlaygroundError(
            f"WebSocket 等待响应超过 {settings.ws_timeout:g} 秒。"
        ) from exc
    except (OSError, WebSocketException) as exc:
        raise PlaygroundError(f"WebSocket 连接失败：{exc}") from exc

