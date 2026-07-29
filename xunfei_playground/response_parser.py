from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolCallState:
    tool_name: str = ""
    tool_code: str = ""
    args: Any = None
    response: Any = None
    status: str = "started"
    started_at: float | None = None
    finished_at: float | None = None

    def snapshot(self) -> dict[str, Any]:
        elapsed_ms = None
        if self.started_at is not None and self.finished_at is not None:
            elapsed_ms = round((self.finished_at - self.started_at) * 1000)
        return {
            "toolName": self.tool_name or None,
            "toolCode": self.tool_code or None,
            "args": self.args,
            "response": self.response,
            "status": self.status,
            "elapsedMs": elapsed_ms,
        }


@dataclass
class V35StreamState:
    started_at: float = field(default_factory=time.monotonic)
    answer: str = ""
    reasoning: str = ""
    event_count: int = 0
    current_event: str = ""
    chat_id: str = ""
    trace_id: str = ""
    uid: str = ""
    finish_reason: str | None = None
    completed: bool = False
    error: str | None = None
    first_output_at: float | None = None
    finished_at: float | None = None
    tools: list[ToolCallState] = field(default_factory=list)

    def consume(
        self,
        payload: Any,
        *,
        received_at: float | None = None,
    ) -> None:
        if not isinstance(payload, dict):
            return

        now = time.monotonic() if received_at is None else received_at
        self.event_count += 1
        self.chat_id = _first_string(payload, "chatId", "chat_id") or self.chat_id
        self.trace_id = _first_string(payload, "traceId", "trace_id") or self.trace_id
        self.uid = _first_string(payload, "uid", "userId") or self.uid

        event = payload.get("event")
        event = event if isinstance(event, dict) else {}
        event_type = _first_string(event, "type") or ""
        self.current_event = event_type or self.current_event

        for choice in _dict_items(payload.get("choices")):
            reason = choice.get("finishReason")
            if isinstance(reason, str) and reason:
                self.finish_reason = reason
            delta = choice.get("delta")
            if not isinstance(delta, dict):
                continue
            content = delta.get("content")
            reasoning = delta.get("reasoningContent")
            if isinstance(content, str) and content:
                self.answer += content
                self.first_output_at = self.first_output_at or now
            if isinstance(reasoning, str) and reasoning:
                self.reasoning += reasoning
                self.first_output_at = self.first_output_at or now

        if event_type.startswith("TOOL_CALL_"):
            self._consume_tools(event_type, payload, event, now)

        if event_type == "RUN_FINISHED":
            self.completed = True
            self.finished_at = now
        elif event_type in {"RUN_ERROR", "AGENT_RUN_ERROR"}:
            self.error = (
                _first_string(event, "message", "detail", "detal")
                or f"The upstream service returned {event_type}"
            )
            self.finished_at = now

    def snapshot(self, *, now: float | None = None) -> dict[str, Any]:
        current = time.monotonic() if now is None else now
        end = self.finished_at if self.finished_at is not None else current
        first_output_ms = (
            round((self.first_output_at - self.started_at) * 1000)
            if self.first_output_at is not None
            else None
        )
        return {
            "answer": self.answer,
            "reasoning": self.reasoning,
            "currentEvent": self.current_event or None,
            "eventCount": self.event_count,
            "chatId": self.chat_id or None,
            "traceId": self.trace_id or None,
            "uid": self.uid or None,
            "finishReason": self.finish_reason,
            "completed": self.completed,
            "error": self.error,
            "timing": {
                "firstOutputMs": first_output_ms,
                "totalMs": round((end - self.started_at) * 1000),
            },
            "tools": [tool.snapshot() for tool in self.tools],
        }

    def _consume_tools(
        self,
        event_type: str,
        payload: dict[str, Any],
        event: dict[str, Any],
        now: float,
    ) -> None:
        incoming = _dict_items(payload.get("tools"))
        if not incoming:
            nested = event.get("tools")
            incoming = _dict_items(nested)

        if event_type == "TOOL_CALL_START":
            if incoming:
                for item in incoming:
                    self.tools.append(_new_tool(item, now))
            else:
                self.tools.append(
                    ToolCallState(
                        tool_name=_first_string(event, "toolName", "pluginName") or "",
                        tool_code=_first_string(event, "toolCode", "pluginCode") or "",
                        started_at=now,
                    )
                )
            return

        targets = self._tool_targets(incoming, now)
        for target, item in targets:
            target.tool_name = _first_string(item, "toolName", "name") or target.tool_name
            target.tool_code = _first_string(item, "toolCode", "code") or target.tool_code
            if "args" in item:
                target.args = item["args"]
            elif "arguments" in item:
                target.args = item["arguments"]
            if "response" in item:
                target.response = item["response"]
            elif "result" in item:
                target.response = item["result"]

            if event_type == "TOOL_CALL_ARGS":
                target.status = "arguments"
            elif event_type == "TOOL_CALL_END":
                target.status = "ended"
                target.finished_at = now
            elif event_type == "TOOL_CALL_RESULT":
                target.status = "completed"
                target.finished_at = now

    def _tool_targets(
        self,
        incoming: list[dict[str, Any]],
        now: float,
    ) -> list[tuple[ToolCallState, dict[str, Any]]]:
        if not incoming:
            if not self.tools:
                self.tools.append(ToolCallState(started_at=now))
            return [(self.tools[-1], {})]

        targets: list[tuple[ToolCallState, dict[str, Any]]] = []
        for item in incoming:
            name = _first_string(item, "toolName", "name") or ""
            code = _first_string(item, "toolCode", "code") or ""
            target = next(
                (
                    tool
                    for tool in reversed(self.tools)
                    if tool.status not in {"completed"}
                    and (not name or tool.tool_name in {"", name})
                    and (not code or tool.tool_code in {"", code})
                ),
                None,
            )
            if target is None:
                target = _new_tool(item, now)
                self.tools.append(target)
            targets.append((target, item))
        return targets


def _dict_items(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _first_string(source: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = source.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _new_tool(item: dict[str, Any], now: float) -> ToolCallState:
    return ToolCallState(
        tool_name=_first_string(item, "toolName", "name") or "",
        tool_code=_first_string(item, "toolCode", "code") or "",
        args=item.get("args", item.get("arguments")),
        response=item.get("response", item.get("result")),
        started_at=now,
    )
