from __future__ import annotations

from typing import Any


class PlaygroundError(Exception):
    """An error that is safe to display to playground users."""

    def __init__(
        self,
        message: str,
        *,
        diagnostics: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.diagnostics = diagnostics
