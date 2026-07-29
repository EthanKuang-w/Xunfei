from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

STATUS_MESSAGES = {
    1: "正常消息返回",
    2001: "参数校验未通过",
    2002: "appId 无效",
    2003: "套餐权限不足",
    3001: "超出最大并发数",
    3002: "AI 处理中",
    3003: "AI 排队中",
    3004: "大模型连接数已满",
    3005: "大模型通道数已满",
    3011: "插件结果",
    3031: "输入内容审核不通过",
    3032: "输出内容审核不通过（部分）",
    3033: "输出内容审核不通过（全部）",
    3034: "文本审核未通过（涉政）",
    3095: "输出内容审核不通过（最后一帧）",
    3096: "输出内容审核服务调用异常",
    3097: "平台服务异常",
    3098: "内容审核服务异常",
    3099: "平台引擎异常",
    5003: "图片处理或 OCR 识别失败",
}


@dataclass
class StreamState:
    answer: str = ""
    reasoning: str = ""
    frames: list[dict[str, Any]] = field(default_factory=list)
    status_code: int | None = None
    status_message: str = "等待响应"
    question_id: str = ""
    user_id: str = ""
    completed: bool = False

    def consume(self, frame: dict[str, Any]) -> None:
        self.frames.append(frame)
        header = frame.get("header") if isinstance(frame.get("header"), dict) else {}
        self.status_code = header.get("code")
        self.status_message = (
            header.get("message")
            or STATUS_MESSAGES.get(self.status_code)
            or f"未知状态：{self.status_code}"
        )
        self.question_id = str(frame.get("questionId") or self.question_id)
        self.user_id = str(frame.get("userId") or self.user_id)

        data = frame.get("data") if isinstance(frame.get("data"), dict) else {}
        answers = data.get("answers") if isinstance(data.get("answers"), list) else []
        for answer in answers:
            if not isinstance(answer, dict):
                continue
            cumulative = answer.get("text")
            incremental = answer.get("originalText")
            if isinstance(cumulative, str):
                self.answer = cumulative
            elif isinstance(incremental, str):
                self.answer += incremental
            reasoning = answer.get("reasoningText")
            if isinstance(reasoning, str):
                self.reasoning = reasoning
            if answer.get("status") == 2:
                self.completed = True

    @property
    def status_label(self) -> str:
        prefix = "已完成" if self.completed else "接收中"
        code = "" if self.status_code is None else f" · code={self.status_code}"
        return f"{prefix}{code} · {self.status_message}"

