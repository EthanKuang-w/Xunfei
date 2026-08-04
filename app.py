from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from pathlib import Path
from typing import Any, AsyncGenerator
from urllib.parse import urlparse

import gradio as gr
from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from xunfei_playground.auth import TokenProvider
from xunfei_playground.config import (
    Settings,
    has_persistent_api_settings,
    load_settings,
    save_api_settings,
)
from xunfei_playground.errors import PlaygroundError
from xunfei_playground.conversation_store import (
    append_exchange,
    clear_conversation,
    get_history,
    list_conversations,
)
from xunfei_playground.media import resolve_file_url
from xunfei_playground.prompts import (
    APP_PROMPT_PRESETS,
    GENERAL_ONLY_PROMPT,
    SPECIALTY_TRIAGE_PROMPT,
    render_prompt_template,
)
from xunfei_playground.request_builder import (
    build_v35_request,
    new_id,
    validate_v35_request,
)
from xunfei_playground.response_parser import V35StreamState
from xunfei_playground.sse_client import stream_sse_events
from xunfei_playground import session_registry
from xunfei_playground.session_registry import claim_chat_id, get_chat_owner

ROOT = Path(__file__).resolve().parent
FRONTEND_DIR = ROOT / "frontend"

token_provider = TokenProvider()
runtime_settings: Settings | None = None
server = gr.Server(
    title="Xunfei Xiaoyi API Playground",
    description="Internal playground for the Xunfei Xiaoyi B2B API V3.5",
)
server.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


class FileInput(BaseModel):
    input_media_id: str = ""
    url: str = ""
    type: str = "image"
    file_source: str = "current"


class PreviewInput(BaseModel):
    message: str = ""
    uid: str = ""
    chat_id: str = Field(default_factory=new_id)
    trace_id: str = Field(default_factory=new_id)
    input_scene: str = "common"
    thinking: str = "disabled"
    interaction_mode: str = "text"
    interaction_style: str = "health_coach"
    lang: str = "zh"
    device_type: str = "ios"
    files: list[FileInput] = Field(default_factory=list)
    history_enabled: bool = True
    history: list[dict[str, Any]] | None = None
    background: list[dict[str, Any]] | None = None
    dial_status: dict[str, Any] | None = None
    ext_params: dict[str, Any] | None = None
    prompt_enabled: bool = False
    prompt_template: str = GENERAL_ONLY_PROMPT
    report_ocr_content: str = ""
    user_health_profile: str = ""


class ConfigureInput(BaseModel):
    base_url: str = ""
    app_id: str = ""
    secret: str = ""


class ChatStreamInput(BaseModel):
    request: dict[str, Any]
    message: str = ""
    history_enabled: bool = True
    active_chat_id: str = ""


class ClearConversationInput(BaseModel):
    uid: str = ""
    chat_id: str


class ResolveFileInput(BaseModel):
    file_url: str
    file_type: str = "image"
    uid: str = ""


def _active_settings() -> Settings:
    return runtime_settings or load_settings()


def _configuration_payload() -> dict[str, Any]:
    settings = _active_settings()
    missing = settings.missing_api_fields()
    return {
        "configured": not missing,
        "baseUrl": settings.base_url or None,
        "appId": settings.app_id or None,
        "source": "runtime" if runtime_settings else "env",
        "persisted": has_persistent_api_settings(),
        "appIdConfigured": bool(settings.app_id),
        "appIdMasked": (
            f"{settings.app_id[:3]}…{settings.app_id[-3:]}"
            if len(settings.app_id) > 7
            else ("Configured" if settings.app_id else None)
        ),
        "secretConfigured": bool(settings.secret),
        "missing": missing,
        "token": "valid" if token_provider.has_valid_token else "not_fetched",
        "requestStatus": "idle",
    }


def _build_preview(payload: PreviewInput) -> dict[str, Any]:
    settings = _active_settings()
    content = (
        render_prompt_template(
            payload.prompt_template,
            payload.message,
            report_ocr_content=payload.report_ocr_content,
            user_health_profile=payload.user_health_profile,
        )
        if payload.prompt_enabled
        else payload.message
    )
    files = [
        {
            "inputMediaId": item.input_media_id or item.url,
            "type": item.type,
            "fileSource": item.file_source,
        }
        for item in payload.files
        if item.input_media_id.strip() or item.url.strip()
    ]
    history = payload.history if payload.history_enabled else None
    if payload.history_enabled:
        automatic_history = get_history(payload.uid, payload.chat_id)
        history = [*automatic_history, *(history or [])]

    return build_v35_request(
        app_id=settings.app_id or "<Configure XUNFEI_APP_ID>",
        content=content,
        uid=payload.uid,
        chat_id=payload.chat_id,
        trace_id=payload.trace_id,
        input_scene=payload.input_scene,
        thinking=payload.thinking,
        interaction_mode=payload.interaction_mode,
        interaction_style=payload.interaction_style,
        lang=payload.lang,
        device_type=payload.device_type,
        files=files,
        history=history,
        background=payload.background,
        dial_status=payload.dial_status,
        ext_params=payload.ext_params,
        allow_incomplete=True,
    )


@server.get("/", include_in_schema=False)
async def index() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")


@server.get("/api/config/status")
async def config_status() -> dict[str, Any]:
    return _configuration_payload()


@server.get("/api/prompt/template")
async def prompt_template() -> dict[str, str]:
    return {
        "name": "specialty_triage",
        "template": SPECIALTY_TRIAGE_PROMPT,
        "placeholder": "{{用户输入的症状文本}}",
    }


@server.get("/api/prompt/presets")
async def prompt_presets() -> dict[str, Any]:
    return {
        "generalPrompt": GENERAL_ONLY_PROMPT,
        "presets": [
            {
                **preset,
                "promptConfigured": bool(preset["promptTemplate"]),
            }
            for preset in APP_PROMPT_PRESETS
        ]
    }


@server.post("/api/configure")
async def configure_api(payload: ConfigureInput) -> dict[str, Any]:
    global runtime_settings

    current = _active_settings()
    base_url = (payload.base_url.strip() or current.base_url).rstrip("/")
    app_id = payload.app_id.strip() or current.app_id
    supplied_secret = payload.secret.strip()
    if app_id != current.app_id and not supplied_secret:
        return {
            "ok": False,
            "error": "A matching secret is required when changing the appId.",
        }
    secret = supplied_secret or current.secret
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return {"ok": False, "error": "The API Base URL must be a complete HTTP or HTTPS URL."}
    if not app_id:
        return {"ok": False, "error": "Enter an appId."}
    if not secret:
        return {"ok": False, "error": "Enter a secret."}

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
    try:
        save_api_settings(base_url, app_id, secret)
    except OSError as exc:
        return {
            "ok": False,
            "error": f"The Token was obtained, but the local .env file could not be saved: {exc}",
            "configured": True,
            "token": "valid",
            "persisted": False,
        }
    return {
        "ok": True,
        "configured": True,
        "token": "valid",
        "persisted": True,
        "baseUrl": runtime_settings.base_url,
        "appId": runtime_settings.app_id,
        "appIdMasked": _configuration_payload()["appIdMasked"],
    }


@server.post("/api/request/preview")
async def request_preview(payload: PreviewInput) -> dict[str, Any]:
    try:
        request = _build_preview(payload)
        return {"ok": True, "request": request}
    except PlaygroundError as exc:
        return {"ok": False, "error": str(exc)}


@server.post("/api/conversation/clear")
async def clear_current_conversation(payload: ClearConversationInput) -> dict[str, Any]:
    removed = clear_conversation(payload.uid, payload.chat_id)
    return {"ok": True, "removedMessages": removed}


@server.get("/api/conversations")
async def conversations(uid: str = "") -> dict[str, Any]:
    return {"ok": True, "conversations": list_conversations(uid)}


@server.get("/api/conversations/{chat_id}")
async def conversation_detail(chat_id: str, uid: str = "") -> dict[str, Any]:
    return {"ok": True, "chatId": chat_id, "messages": get_history(uid, chat_id, limit=1000)}


@server.post("/api/token/refresh")
async def refresh_token() -> dict[str, Any]:
    token_provider.clear()
    settings = _active_settings()
    try:
        await token_provider.get(settings)
        return {"ok": True, "status": "valid"}
    except PlaygroundError as exc:
        return {"ok": False, "error": str(exc)}


@server.post("/api/media/resolve-url")
async def resolve_file(payload: ResolveFileInput) -> dict[str, Any]:
    try:
        settings = _active_settings()
        access_token = await token_provider.get(settings)
        result = await resolve_file_url(
            settings,
            access_token,
            payload.file_url,
            file_type=payload.file_type,
            uid=payload.uid,
        )
        return {"ok": True, **result}
    except PlaygroundError as exc:
        response: dict[str, Any] = {"ok": False, "error": str(exc)}
        if exc.diagnostics:
            response["diagnostics"] = exc.diagnostics
        return response


def _local_sse(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _reject_unresolved_file_urls(request: dict[str, Any]) -> None:
    parameters = request.get("parameters")
    user_input = parameters.get("userInput") if isinstance(parameters, dict) else None
    files = user_input.get("files") if isinstance(user_input, dict) else None
    for index, item in enumerate(files if isinstance(files, list) else []):
        media_id = item.get("inputMediaId") if isinstance(item, dict) else None
        if isinstance(media_id, str) and media_id.lower().startswith(("http://", "https://")):
            raise PlaygroundError(
                f"files[{index}].inputMediaId is still an image URL. "
                "Use Get media ID before sending the chat request."
            )


def _validation_error_stream(message: str) -> AsyncGenerator[str, None]:
    async def generator() -> AsyncGenerator[str, None]:
        yield _local_sse(
            {
                "type": "error",
                "stage": "validation",
                "message": message,
                "summary": None,
            }
        )
    return generator()


@server.post("/api/chat/stream")
async def chat_stream(
    payload: ChatStreamInput,
    browser_request: Request,
):
    try:
        _reject_unresolved_file_urls(payload.request)
        validate_v35_request(payload.request)
        request_chat_id = str(payload.request.get("chatId") or "")
        if payload.active_chat_id and request_chat_id != payload.active_chat_id:
            raise PlaygroundError(
                "The request chatId does not match the active conversation. "
                "Start a new chat before using a different chatId."
            )
    except PlaygroundError as exc:
        return StreamingResponse(
            _validation_error_stream(str(exc)),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    chat_id = str(payload.request.get("chatId") or "")
    uid = str(payload.request.get("uid") or "")
    if not claim_chat_id(uid, chat_id):
        return JSONResponse(
            status_code=403,
            content={
                "ok": False,
                "error": "CHAT_OWNERSHIP_MISMATCH: The chatId belongs to a different user.",
                "code": "CHAT_OWNERSHIP_MISMATCH",
            },
        )

    async def event_stream():
        event_count = 0
        stage = "validation"
        stream_state: V35StreamState | None = None
        try:
            stream_state = V35StreamState(
                chat_id=chat_id,
                trace_id=str(payload.request.get("traceId") or ""),
                uid=uid,
            )
            settings = _active_settings()
            stage = "authentication"
            yield _local_sse({"type": "status", "state": "authenticating"})
            access_token = await token_provider.get(settings)
            stage = "upstream"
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
                stream_state.consume(parsed)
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
                summary = stream_state.snapshot()
                yield _local_sse({"type": "update", "summary": summary})
                if stream_state.error:
                    yield _local_sse(
                        {
                            "type": "error",
                            "stage": "upstream",
                            "message": stream_state.error,
                            "summary": summary,
                        }
                    )
                    return

            summary = stream_state.snapshot()
            if not stream_state.completed:
                yield _local_sse(
                    {
                        "type": "error",
                        "stage": "upstream",
                        "message": "The SSE stream ended without a RUN_FINISHED lifecycle event.",
                        "summary": summary,
                    }
                )
                return
            if payload.history_enabled:
                append_exchange(uid, chat_id, payload.message, summary.get("answer") or "")
            yield _local_sse(
                {
                    "type": "complete",
                    "summary": summary,
                    "metadata": {"transport": "sse", **summary},
                }
            )
        except asyncio.CancelledError:
            raise
        except PlaygroundError as exc:
            error_payload = {
                "type": "error",
                "stage": stage,
                "message": str(exc),
                "summary": stream_state.snapshot() if stream_state else None,
            }
            if exc.diagnostics:
                error_payload["diagnostics"] = exc.diagnostics
            yield _local_sse(error_payload)
        except Exception as exc:
            yield _local_sse(
                {
                    "type": "error",
                    "stage": stage,
                    "message": f"{type(exc).__name__}: {exc}",
                    "summary": stream_state.snapshot() if stream_state else None,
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


if __name__ == "__main__":
    settings = load_settings()
    server.launch(
        server_name=settings.host,
        server_port=settings.port,
        show_error=True,
        quiet=False,
    )
