from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv, set_key

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = PROJECT_ROOT / ".env"


@dataclass(frozen=True)
class Settings:
    base_url: str
    app_id: str
    secret: str
    http_timeout: float
    sse_timeout: float
    auth_scheme: str
    host: str
    port: int

    @property
    def token_url(self) -> str:
        return f"{self.base_url}/api/chatDr-agent/v3/oauth/getAccessToken"

    @property
    def sse_chat_url(self) -> str:
        return f"{self.base_url}/api/chatDr-agent/v1/sse/dial/general"

    @property
    def file_ocr_url(self) -> str:
        return f"{self.base_url}/api/chatDr-agent/v4/fileOcrByUrl"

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
    load_dotenv(ENV_PATH, override=True)
    base_url = os.getenv("XUNFEI_BASE_URL", "").strip().rstrip("/")
    return Settings(
        base_url=base_url,
        app_id=os.getenv("XUNFEI_APP_ID", "").strip(),
        secret=os.getenv("XUNFEI_SECRET", "").strip(),
        http_timeout=float(os.getenv("XUNFEI_HTTP_TIMEOUT", "20")),
        sse_timeout=float(os.getenv("XUNFEI_SSE_TIMEOUT", "300")),
        auth_scheme=os.getenv("XUNFEI_AUTH_SCHEME", "Bearer").strip(),
        host=os.getenv("PLAYGROUND_HOST", "127.0.0.1"),
        port=int(os.getenv("PLAYGROUND_PORT", "7860")),
    )


def save_api_settings(
    base_url: str,
    app_id: str,
    secret: str,
    *,
    env_path: Path | None = None,
) -> Path:
    target = env_path or ENV_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    set_key(str(target), "XUNFEI_BASE_URL", base_url, quote_mode="always")
    set_key(str(target), "XUNFEI_APP_ID", app_id, quote_mode="always")
    set_key(str(target), "XUNFEI_SECRET", secret, quote_mode="always")
    return target


def has_persistent_api_settings(*, env_path: Path | None = None) -> bool:
    target = env_path or ENV_PATH
    if not target.is_file():
        return False
    values: dict[str, str] = {}
    for line in target.read_text(encoding="utf-8").splitlines():
        key, separator, value = line.partition("=")
        if separator and key in {
            "XUNFEI_BASE_URL",
            "XUNFEI_APP_ID",
            "XUNFEI_SECRET",
        }:
            values[key] = value.strip().strip("'\"")
    return all(
        values.get(key)
        for key in ("XUNFEI_BASE_URL", "XUNFEI_APP_ID", "XUNFEI_SECRET")
    )
