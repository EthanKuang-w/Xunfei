from __future__ import annotations

import threading
from typing import Optional

_registry: dict[str, str] = {}
_lock = threading.Lock()


def claim_chat_id(uid: str, chat_id: str) -> bool:
    """Claim ownership of a chatId for a given uid.

    If the chatId is unclaimed, it is bound to the uid. If the chatId is
    already bound to the same uid, the request is allowed. If the chatId is
    already bound to a different uid, the claim is rejected.
    """
    if not uid or not chat_id:
        return True
    with _lock:
        owner = _registry.get(chat_id)
        if owner is None:
            _registry[chat_id] = uid
            return True
        return owner == uid


def get_chat_owner(chat_id: str) -> Optional[str]:
    with _lock:
        return _registry.get(chat_id)


def reset_registry() -> None:
    with _lock:
        _registry.clear()
