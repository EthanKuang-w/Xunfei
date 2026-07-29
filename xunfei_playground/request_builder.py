from __future__ import annotations

import json
import re
import uuid
from typing import Any
from urllib.parse import urlparse

from .errors import PlaygroundError

INSTRUCTION_OPTIONS = {
    "普通对话（不传指令）": "",
    "症状自查（zzzc）": "zzzc",
    "用药建议（yyjy）": "yyjy",
    "报告解读（bgjd）": "bgjd",
    "拍皮肤（pf）": "pf",
}

VALID_INSTRUCTIONS = set(INSTRUCTION_OPTIONS.values())


def new_id() -> str:
    return uuid.uuid4().hex


def _validate_id(value: str, field: str, *, optional: bool = False) -> None:
    if optional and not value:
        return
    if not 6 <= len(value) <= 36:
        raise PlaygroundError(f"{field} 长度必须在 6 到 36 个字符之间。")


def _parse_file_urls(raw: str) -> list[str]:
    urls = [item.strip() for item in re.split(r"[\n,]+", raw or "") if item.strip()]
    if len(urls) > 5:
        raise PlaygroundError("单次请求最多只能包含 5 个文件 URL。")
    for url in urls:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise PlaygroundError(f"文件必须是晓医可访问的公网 URL：{url}")
    return urls


def _normalise_files(
    *,
    file_urls: str,
    file_type: str,
    files: list[dict[str, str]] | None,
) -> list[dict[str, str]]:
    if files is None:
        urls = _parse_file_urls(file_urls)
        shared_type = {
            "图片 image": "image",
            "PDF pdf": "pdf",
        }.get(file_type, "")
        return [
            {"url": url, "type": shared_type}
            for url in urls
        ]

    if len(files) > 5:
        raise PlaygroundError("单次请求最多只能包含 5 个文件 URL。")
    normalised = []
    type_map = {
        "auto": "",
        "自动识别": "",
        "image": "image",
        "图片 image": "image",
        "pdf": "pdf",
        "PDF pdf": "pdf",
    }
    for item in files:
        url = str(item.get("url") or "").strip()
        if not url:
            continue
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise PlaygroundError(f"文件必须是晓医可访问的公网 URL：{url}")
        raw_type = str(item.get("type") or "auto")
        if raw_type not in type_map:
            raise PlaygroundError(f"未知文件类型：{raw_type}")
        normalised.append({"url": url, "type": type_map[raw_type]})
    return normalised


def build_request(
    *,
    app_id: str,
    instruction_label: str,
    message: str,
    uid: str,
    req_id: str,
    deep_thinking: bool,
    file_urls: str = "",
    file_type: str = "自动识别",
    files: list[dict[str, str]] | None = None,
    allow_incomplete: bool = False,
) -> dict[str, Any]:
    instruction = INSTRUCTION_OPTIONS.get(instruction_label, instruction_label)
    if instruction not in VALID_INSTRUCTIONS:
        raise PlaygroundError(f"未知 instructCode：{instruction}")

    message = (message or "").strip()
    uid = (uid or "").strip()
    req_id = (req_id or "").strip() or new_id()
    _validate_id(uid, "uid", optional=True)
    _validate_id(req_id, "reqId")

    normalised_files = _normalise_files(
        file_urls=file_urls,
        file_type=file_type,
        files=files,
    )
    if not allow_incomplete and not message and not normalised_files:
        raise PlaygroundError("对话文本和文件 URL 不能同时为空。")
    if instruction == "pf" and not allow_incomplete:
        if len(normalised_files) != 1:
            raise PlaygroundError("拍皮肤（pf）必须且只能传入一个图片 URL。")
        if normalised_files[0]["type"] not in {"", "image"}:
            raise PlaygroundError("拍皮肤（pf）的 fileType 只能是 image。")

    header: dict[str, Any] = {"appId": app_id, "reqId": req_id}
    if uid:
        header["uid"] = uid

    payload_message: dict[str, Any] = {}
    if message:
        payload_message["text"] = message
    if normalised_files:
        files = []
        for source in normalised_files:
            item = {"fileUrl": source["url"]}
            if instruction == "pf":
                item["fileType"] = "image"
            elif source["type"]:
                item["fileType"] = source["type"]
            files.append(item)
        payload_message["file"] = files

    request: dict[str, Any] = {
        "header": header,
        "payload": {"message": payload_message},
    }
    parameter: dict[str, str] = {}
    if deep_thinking:
        parameter["domain"] = "x1"
    if instruction:
        parameter["instructCode"] = instruction
    if parameter:
        request["parameter"] = parameter
    return request


def parse_request_json(raw: str) -> dict[str, Any]:
    try:
        request = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise PlaygroundError(
            f"请求 JSON 无效：第 {exc.lineno} 行，第 {exc.colno} 列，{exc.msg}"
        ) from exc
    if not isinstance(request, dict):
        raise PlaygroundError("请求 JSON 顶层必须是对象。")
    if not isinstance(request.get("header"), dict):
        raise PlaygroundError("请求 JSON 缺少 header 对象。")
    if not isinstance(request.get("payload"), dict):
        raise PlaygroundError("请求 JSON 缺少 payload 对象。")
    return request


def pretty_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)
