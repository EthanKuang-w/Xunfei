from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import gradio as gr
from fastapi import Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from xunfei_playground.auth import TokenProvider
from xunfei_playground.config import Settings, load_settings
from xunfei_playground.errors import PlaygroundError
from xunfei_playground.request_builder import (
    build_request,
    new_id,
    parse_request_json,
)
from xunfei_playground.response_parser import StreamState
from xunfei_playground.sse_client import stream_sse_events
from xunfei_playground.websocket_client import stream_frames

ROOT = Path(__file__).resolve().parent
FRONTEND_DIR = ROOT / "frontend"

token_provider = TokenProvider()
runtime_settings: Settings | None = None
server = gr.Server(
    title="讯飞晓医 API Playground",
    description="讯飞晓医 B 端 API V3.5 内部调试工具",
)
server.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


class FileInput(BaseModel):
    url: str = ""
    type: str = "auto"


class PreviewInput(BaseModel):
    instruction: str = "普通对话（不传指令）"
    message: str = ""
    uid: str = ""
    req_id: str = Field(default_factory=new_id)
    deep_thinking: bool = False
    files: list[FileInput] = Field(default_factory=list)


class ConfigureInput(BaseModel):
    base_url: str
    app_id: str
    secret: str


class ChatStreamInput(BaseModel):
    request: dict[str, Any]


def _active_settings() -> Settings:
    return runtime_settings or load_settings()


def _configuration_payload() -> dict[str, Any]:
    settings = _active_settings()
    missing = settings.missing_api_fields()
    return {
        "configured": not missing,
        "baseUrl": settings.base_url or None,
        "source": "runtime" if runtime_settings else "env",
        "appIdConfigured": bool(settings.app_id),
        "appIdMasked": (
            f"{settings.app_id[:3]}…{settings.app_id[-3:]}"
            if len(settings.app_id) > 7
            else ("已填写" if settings.app_id else None)
        ),
        "secretConfigured": bool(settings.secret),
        "missing": missing,
        "token": "valid" if token_provider.has_valid_token else "not_fetched",
        "requestStatus": "idle",
    }


def _build_preview(payload: PreviewInput) -> dict[str, Any]:
    settings = _active_settings()
    return build_request(
        app_id=settings.app_id or "<请在 .env 配置 XUNFEI_APP_ID>",
        instruction_label=payload.instruction,
        message=payload.message,
        uid=payload.uid,
        req_id=payload.req_id or new_id(),
        deep_thinking=payload.deep_thinking,
        files=[item.model_dump() for item in payload.files],
        allow_incomplete=True,
    )


@server.get("/", include_in_schema=False)
async def index() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")


@server.get("/api/config/status")
async def config_status() -> dict[str, Any]:
    return _configuration_payload()


@server.post("/api/configure")
async def configure_api(payload: ConfigureInput) -> dict[str, Any]:
    global runtime_settings

    base_url = payload.base_url.strip().rstrip("/")
    app_id = payload.app_id.strip()
    secret = payload.secret.strip()
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return {"ok": False, "error": "API 域名必须是完整的 http(s) URL。"}
    if not app_id:
        return {"ok": False, "error": "请填写 appId。"}
    if not secret:
        return {"ok": False, "error": "请填写 secret。"}

    runtime_settings = replace(
        load_settings(),
        base_url=base_url,
        app_id=app_id,
        secret=secret,
    )
    token_provider.clear()
    try:
        await token_provider.get(runtime_settings)
    except PlaygroundError as exc:
        return {
            "ok": False,
            "error": str(exc),
            "configured": True,
            "token": "invalid",
        }
    return {
        "ok": True,
        "configured": True,
        "token": "valid",
        "baseUrl": runtime_settings.base_url,
        "appIdMasked": _configuration_payload()["appIdMasked"],
    }


@server.post("/api/request/preview")
async def request_preview(payload: PreviewInput) -> dict[str, Any]:
    try:
        request = _build_preview(payload)
        return {"ok": True, "request": request}
    except PlaygroundError as exc:
        return {"ok": False, "error": str(exc)}


@server.post("/api/token/refresh")
async def refresh_token() -> dict[str, Any]:
    token_provider.clear()
    settings = _active_settings()
    try:
        await token_provider.get(settings)
        return {"ok": True, "status": "valid"}
    except PlaygroundError as exc:
        return {"ok": False, "error": str(exc)}


def _local_sse(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@server.post("/api/chat/stream")
async def chat_stream(
    payload: ChatStreamInput,
    browser_request: Request,
) -> StreamingResponse:
    async def event_stream():
        event_count = 0
        try:
            settings = _active_settings()
            yield _local_sse({"type": "status", "state": "authenticating"})
            access_token = await token_provider.get(settings)
            yield _local_sse({"type": "status", "state": "requesting"})

            async for event in stream_sse_events(
                settings,
                access_token,
                payload.request,
            ):
                if await browser_request.is_disconnected():
                    return
                event_count += 1
                parsed = event.json_data()
                event_payload = (
                    parsed.get("event")
                    if isinstance(parsed, dict)
                    and isinstance(parsed.get("event"), dict)
                    else {}
                )
                yield _local_sse(
                    {
                        "type": "event",
                        "seq": event_count,
                        "event": event.event,
                        "eventId": event.event_id,
                        "businessType": event_payload.get("type"),
                        "statusCode": event_payload.get("code"),
                        "statusMessage": event_payload.get("message"),
                        "data": parsed,
                        "raw": event.raw,
                    }
                )

            yield _local_sse(
                {
                    "type": "complete",
                    "metadata": {
                        "eventCount": event_count,
                        "transport": "sse",
                    },
                }
            )
        except asyncio.CancelledError:
            raise
        except PlaygroundError as exc:
            yield _local_sse({"type": "error", "message": str(exc)})
        except Exception as exc:
            yield _local_sse(
                {
                    "type": "error",
                    "message": f"{type(exc).__name__}: {exc}",
                }
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


async def _send(websocket: WebSocket, event_type: str, **payload: Any) -> None:
    await websocket.send_json({"type": event_type, **payload})


# Legacy V3.1 transport. The V3.5 frontend no longer calls this route.
@server.websocket("/ws/chat")
async def chat_socket(websocket: WebSocket) -> None:
    await websocket.accept()
    state = StreamState()
    try:
        incoming = await websocket.receive_json()
        if incoming.get("type") != "start":
            await _send(websocket, "error", message="首条消息必须是 start。")
            return

        raw_request = incoming.get("request")
        if isinstance(raw_request, str):
            request = parse_request_json(raw_request)
        elif isinstance(raw_request, dict):
            request = parse_request_json(
                json.dumps(raw_request, ensure_ascii=False)
            )
        else:
            raise PlaygroundError("请求内容必须是 JSON 对象。")

        settings = _active_settings()
        await _send(websocket, "status", state="authenticating")
        access_token = await token_provider.get(settings)
        await _send(websocket, "status", state="connecting")
        await _send(websocket, "status", state="streaming")

        async for frame in stream_frames(settings, access_token, request):
            state.consume(frame)
            await _send(
                websocket,
                "frame",
                seq=len(state.frames),
                frame=frame,
                statusCode=state.status_code,
                statusMessage=state.status_message,
            )
            await _send(
                websocket,
                "update",
                answer=state.answer,
                reasoning=state.reasoning,
                completed=state.completed,
                questionId=state.question_id,
                userId=state.user_id,
                frameCount=len(state.frames),
            )

        await _send(
            websocket,
            "complete",
            answer=state.answer,
            reasoning=state.reasoning,
            metadata={
                "frameCount": len(state.frames),
                "questionId": state.question_id,
                "userId": state.user_id,
                "finalCode": state.status_code,
                "normalEnd": state.completed,
                "websocket": "closed",
            },
        )
    except WebSocketDisconnect:
        return
    except PlaygroundError as exc:
        try:
            await _send(websocket, "error", message=str(exc))
        except (RuntimeError, WebSocketDisconnect):
            pass
    except Exception as exc:
        try:
            await _send(
                websocket,
                "error",
                message=f"{type(exc).__name__}: {exc}",
            )
        except (RuntimeError, WebSocketDisconnect):
            pass
    finally:
        try:
            await websocket.close()
        except RuntimeError:
            pass


if __name__ == "__main__":
    settings = load_settings()
    server.launch(
        server_name=settings.host,
        server_port=settings.port,
        show_error=True,
        quiet=False,
    )
