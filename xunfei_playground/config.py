from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    base_url: str
    app_id: str
    secret: str
    http_timeout: float
    sse_timeout: float
    auth_scheme: str
    ws_timeout: float
    host: str
    port: int

    @property
    def token_url(self) -> str:
        return f"{self.base_url}/api/chatDr-agent/v3/oauth/getAccessToken"

    @property
    def websocket_base_url(self) -> str:
        if self.base_url.startswith("https://"):
            origin = "wss://" + self.base_url.removeprefix("https://")
        elif self.base_url.startswith("http://"):
            origin = "ws://" + self.base_url.removeprefix("http://")
        else:
            origin = self.base_url
        return f"{origin}/api/chatDr-agent-socket/v3/chat"

    @property
    def sse_chat_url(self) -> str:
        return f"{self.base_url}/api/chatDr-agent/v1/sse/dial/general"

    def authorization_value(self, access_token: str) -> str:
        scheme = self.auth_scheme.strip()
        return f"{scheme} {access_token}".strip()

    def missing_api_fields(self) -> list[str]:
        missing = []
        if not self.base_url:
            missing.append("XUNFEI_BASE_URL")
        if not self.app_id:
            missing.append("XUNFEI_APP_ID")
        if not self.secret:
            missing.append("XUNFEI_SECRET")
        return missing


def load_settings() -> Settings:
    load_dotenv(override=True)
    base_url = os.getenv("XUNFEI_BASE_URL", "").strip().rstrip("/")
    return Settings(
        base_url=base_url,
        app_id=os.getenv("XUNFEI_APP_ID", "").strip(),
        secret=os.getenv("XUNFEI_SECRET", "").strip(),
        http_timeout=float(os.getenv("XUNFEI_HTTP_TIMEOUT", "20")),
        sse_timeout=float(os.getenv("XUNFEI_SSE_TIMEOUT", "300")),
        auth_scheme=os.getenv("XUNFEI_AUTH_SCHEME", "Bearer").strip(),
        ws_timeout=float(os.getenv("XUNFEI_WS_TIMEOUT", "120")),
        host=os.getenv("PLAYGROUND_HOST", "127.0.0.1"),
        port=int(os.getenv("PLAYGROUND_PORT", "7860")),
    )
