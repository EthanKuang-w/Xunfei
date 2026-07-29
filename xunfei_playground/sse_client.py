from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx

from .config import Settings
from .errors import PlaygroundError

EVENT_SEPARATOR = re.compile(r"\r?\n\r?\n")
DIAGNOSTIC_RESPONSE_HEADERS = {
    "content-type",
    "content-length",
    "date",
    "server",
    "x-request-id",
    "x-trace-id",
    "trace-id",
}


@dataclass(frozen=True)
class SSEEvent:
    raw: str
    data: str
    event: str | None = None
    event_id: str | None = None

    def json_data(self) -> Any:
        try:
            return json.loads(self.data)
        except (TypeError, json.JSONDecodeError):
            return self.data


class SSEParser:
    """Incrementally parse SSE events without assuming network chunk boundaries."""

    def __init__(self) -> None:
        self._buffer = ""

    def feed(self, chunk: str) -> list[SSEEvent]:
        self._buffer += chunk
        events: list[SSEEvent] = []
        while match := EVENT_SEPARATOR.search(self._buffer):
            block = self._buffer[: match.start()]
            self._buffer = self._buffer[match.end() :]
            event = self._parse_block(block)
            if event is not None:
                events.append(event)
        return events

    def flush(self) -> list[SSEEvent]:
        block = self._buffer
        self._buffer = ""
        event = self._parse_block(block)
        return [event] if event is not None else []

    @staticmethod
    def _parse_block(block: str) -> SSEEvent | None:
        if not block.strip():
            return None

        data_lines: list[str] = []
        event_name: str | None = None
        event_id: str | None = None
        for line in block.splitlines():
            if not line or line.startswith(":"):
                continue
            field, separator, value = line.partition(":")
            if not separator:
                value = ""
            elif value.startswith(" "):
                value = value[1:]
            if field == "data":
                data_lines.append(value)
            elif field == "event":
                event_name = value or None
            elif field == "id":
                event_id = value or None

        if not data_lines:
            return None
        return SSEEvent(
            raw=block,
            data="\n".join(data_lines),
            event=event_name,
            event_id=event_id,
        )


async def stream_sse_events(
    settings: Settings,
    access_token: str,
    request_body: dict[str, Any],
) -> AsyncIterator[SSEEvent]:
    timeout = httpx.Timeout(
        timeout=settings.sse_timeout,
        connect=settings.http_timeout,
    )
    headers = {
        "Accept": "text/event-stream",
        "Content-Type": "application/json",
        "Authorization": settings.authorization_value(access_token),
    }
    parser = SSEParser()

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream(
                "POST",
                settings.sse_chat_url,
                headers=headers,
                json=request_body,
            ) as response:
                if response.is_error:
                    body = (await response.aread()).decode(
                        response.encoding or "utf-8",
                        errors="replace",
                    )
                    body_excerpt = body[:4000]
                    detail = body_excerpt.strip() or "the response body is empty"
                    response_headers = {
                        key: value
                        for key, value in response.headers.items()
                        if key.lower() in DIAGNOSTIC_RESPONSE_HEADERS
                    }
                    raise PlaygroundError(
                        f"Xiaoyi SSE request failed: HTTP {response.status_code}, {detail}",
                        diagnostics={
                            "method": "POST",
                            "url": settings.sse_chat_url,
                            "httpStatus": response.status_code,
                            "reason": response.reason_phrase,
                            "responseHeaders": response_headers,
                            "responseBody": body_excerpt,
                            "responseBodyEmpty": not bool(body),
                        },
                    )

                content_type = response.headers.get("content-type", "")
                if "text/event-stream" not in content_type.lower():
                    body = (await response.aread()).decode(
                        response.encoding or "utf-8",
                        errors="replace",
                    )
                    body_excerpt = body[:4000]
                    detail = body_excerpt.strip() or "the response body is empty"
                    try:
                        payload = json.loads(body)
                    except json.JSONDecodeError:
                        payload = None
                    if isinstance(payload, dict):
                        business_code = payload.get("code")
                        business_message = payload.get("msg") or payload.get("message")
                        if business_code is not None:
                            detail = f"business code {business_code}"
                            if business_message:
                                detail += f", {business_message}"
                    response_headers = {
                        key: value
                        for key, value in response.headers.items()
                        if key.lower() in DIAGNOSTIC_RESPONSE_HEADERS
                    }
                    raise PlaygroundError(
                        f"Xiaoyi did not return an SSE stream: "
                        f"HTTP {response.status_code}, {detail}",
                        diagnostics={
                            "method": "POST",
                            "url": settings.sse_chat_url,
                            "httpStatus": response.status_code,
                            "reason": response.reason_phrase,
                            "responseHeaders": response_headers,
                            "responseBody": body_excerpt,
                            "responseBodyEmpty": not bool(body),
                            "businessResponse": payload,
                        },
                    )

                async for chunk in response.aiter_text():
                    for event in parser.feed(chunk):
                        yield event

                for event in parser.flush():
                    yield event
    except PlaygroundError:
        raise
    except httpx.TimeoutException as exc:
        raise PlaygroundError(
            f"Timed out after waiting {settings.sse_timeout:g} seconds "
            "for the Xiaoyi SSE response."
        ) from exc
    except httpx.HTTPError as exc:
        raise PlaygroundError(f"Xiaoyi SSE connection failed: {exc}") from exc
