from __future__ import annotations

import time
from dataclasses import dataclass

import httpx

from .config import Settings
from .errors import PlaygroundError


@dataclass
class CachedToken:
    value: str
    expires_at: float

    def is_valid(self) -> bool:
        return bool(self.value) and time.time() < self.expires_at


class TokenProvider:
    def __init__(self) -> None:
        self._cache: CachedToken | None = None

    async def get(self, settings: Settings) -> str:
        if self._cache and self._cache.is_valid():
            return self._cache.value
        missing = settings.missing_api_fields()
        if missing:
            raise PlaygroundError(
                "Configure the following values in .env first: "
                + ", ".join(missing)
            )
        try:
            async with httpx.AsyncClient(timeout=settings.http_timeout) as client:
                response = await client.post(
                    settings.token_url,
                    json={"appId": settings.app_id, "secret": settings.secret},
                    headers={"Content-Type": "application/json"},
                )
                response.raise_for_status()
                body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise PlaygroundError(f"Failed to obtain the accessToken: {exc}") from exc

        if body.get("code") != 1:
            raise PlaygroundError(
                f"Failed to obtain the accessToken: {body.get('msg') or body}"
            )
        data = body.get("data") if isinstance(body.get("data"), dict) else {}
        token = data.get("accessToken")
        if not token:
            raise PlaygroundError(
                "The authentication response does not contain data.accessToken."
            )
        expires_in = max(int(data.get("expiresIn", 7200)), 1)
        self._cache = CachedToken(
            value=str(token),
            expires_at=time.time() + max(expires_in - 60, 1),
        )
        return self._cache.value

    def clear(self) -> None:
        self._cache = None

    @property
    def has_valid_token(self) -> bool:
        return bool(self._cache and self._cache.is_valid())
