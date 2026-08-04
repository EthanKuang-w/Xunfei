from __future__ import annotations

import os
import sqlite3
import threading
from pathlib import Path


MAX_HISTORY_MESSAGES = 20
DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / ".data" / "conversations.sqlite3"
_lock = threading.RLock()


def _db_path() -> Path:
    return Path(os.getenv("XUNFEI_CONVERSATION_DB", str(DEFAULT_DB_PATH)))


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS conversation_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid TEXT NOT NULL,
            chat_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            content_type TEXT NOT NULL DEFAULT 'text',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_conversation_lookup "
        "ON conversation_messages(uid, chat_id, id)"
    )
    return connection


def _uid(uid: str) -> str:
    return uid or "__anonymous__"


def get_history(uid: str, chat_id: str, limit: int = MAX_HISTORY_MESSAGES) -> list[dict[str, str]]:
    if not chat_id or limit <= 0:
        return []
    with _lock, _connect() as connection:
        rows = connection.execute(
            """
            SELECT role, content, content_type
            FROM conversation_messages
            WHERE uid = ? AND chat_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (_uid(uid), chat_id, limit),
        ).fetchall()
    return [
        {"role": row["role"], "content": row["content"], "contentType": row["content_type"]}
        for row in reversed(rows)
    ]


def append_exchange(uid: str, chat_id: str, user_content: str, assistant_content: str) -> None:
    if not chat_id or not user_content.strip() or not assistant_content.strip():
        return
    rows = [
        (_uid(uid), chat_id, "user", user_content.strip(), "text"),
        (_uid(uid), chat_id, "assistant", assistant_content.strip(), "text"),
    ]
    with _lock, _connect() as connection:
        connection.executemany(
            """
            INSERT INTO conversation_messages(uid, chat_id, role, content, content_type)
            VALUES (?, ?, ?, ?, ?)
            """,
            rows,
        )


def list_conversations(uid: str) -> list[dict[str, object]]:
    with _lock, _connect() as connection:
        rows = connection.execute(
            """
            SELECT
                chat_id,
                COUNT(*) AS message_count,
                MAX(id) AS latest_id,
                MAX(created_at) AS updated_at,
                COALESCE(
                    (SELECT content FROM conversation_messages first_message
                     WHERE first_message.uid = messages.uid
                       AND first_message.chat_id = messages.chat_id
                       AND first_message.role = 'user'
                     ORDER BY first_message.id ASC LIMIT 1),
                    'New conversation'
                ) AS title
            FROM conversation_messages messages
            WHERE uid = ?
            GROUP BY chat_id
            ORDER BY latest_id DESC
            """,
            (_uid(uid),),
        ).fetchall()
    return [
        {
            "chatId": row["chat_id"],
            "title": row["title"][:60],
            "messageCount": row["message_count"],
            "updatedAt": row["updated_at"],
        }
        for row in rows
    ]


def clear_conversation(uid: str, chat_id: str) -> int:
    if not chat_id:
        return 0
    with _lock, _connect() as connection:
        cursor = connection.execute(
            "DELETE FROM conversation_messages WHERE uid = ? AND chat_id = ?",
            (_uid(uid), chat_id),
        )
        return cursor.rowcount


def reset_conversations() -> None:
    with _lock, _connect() as connection:
        connection.execute("DELETE FROM conversation_messages")
