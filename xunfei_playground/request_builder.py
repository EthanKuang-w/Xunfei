from __future__ import annotations

import uuid
from typing import Any

from .errors import PlaygroundError

SCENE_OPTIONS = {
    "General Consultation (common)": "common",
    "AI Clinic / Symptom Checker (zzzc)": "zzzc",
    "Health Examination Report Explanation": "healthExaminationReportExplain",
    "Multi-type Report Explanation V2": "multipleReportsExplainV2",
    "Single-image Active Consultation": "imageActiveConsultation",
    "Multimodal Model": "multimodal",
    "Continue Consultation": "continueDial",
    "Health Consultation (documentation example)": "healthConsult",
    "Medication Advice (yyjy · Legacy)": "yyjy",
    "Report Explanation (bgjd · Legacy)": "bgjd",
    "Hospital Recommendation (yytj · Legacy)": "yytj",
    "Department Recommendation (kstj · Legacy)": "kstj",
    "Skin Analysis (pf · Legacy)": "pf",
}

VALID_SCENES = set(SCENE_OPTIONS.values())
VALID_THINKING = {"disabled", "enabled", "auto"}
VALID_LANGUAGES = {"zh", "en"}
VALID_DEVICE_TYPES = {"android", "ios", "wechat", "web"}
VALID_FILE_TYPES = {"pdf", "image", "voice"}
VALID_FILE_SOURCES = {"current", "history"}
VALID_HISTORY_ROLES = {"user", "assistant"}
VALID_BACKGROUND_TYPES = {"address", "personas"}


def new_id() -> str:
    return str(uuid.uuid4())


def _required_string(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PlaygroundError(f"{field} must be a non-empty string.")
    result = value.strip()
    if len(result) > 128:
        raise PlaygroundError(f"{field} cannot exceed 128 characters.")
    return result


def _optional_string(value: Any, field: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise PlaygroundError(f"{field} must be a string.")
    result = value.strip()
    if len(result) > 128:
        raise PlaygroundError(f"{field} cannot exceed 128 characters.")
    return result


def _validate_choice(value: str, field: str, choices: set[str]) -> str:
    if value not in choices:
        raise PlaygroundError(
            f"{field} does not support {value!r}. Allowed values: "
            f"{', '.join(sorted(choices))}."
        )
    return value


def _normalise_files(files: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    normalised: list[dict[str, str]] = []
    for index, item in enumerate(files or []):
        if not isinstance(item, dict):
            raise PlaygroundError(f"files[{index}] must be an object.")
        media_id = _required_string(
            item.get("inputMediaId") or item.get("input_media_id"),
            f"files[{index}].inputMediaId",
        )
        file_type = str(item.get("type") or "").strip()
        _validate_choice(file_type, f"files[{index}].type", VALID_FILE_TYPES)
        source = str(
            item.get("fileSource") or item.get("file_source") or "current"
        ).strip()
        _validate_choice(
            source,
            f"files[{index}].fileSource",
            VALID_FILE_SOURCES,
        )
        normalised.append(
            {
                "inputMediaId": media_id,
                "type": file_type,
                "fileSource": source,
            }
        )
    return normalised


def _normalise_history(
    history: list[dict[str, Any]] | None,
) -> list[dict[str, Any]] | None:
    if history is None:
        return None
    result: list[dict[str, Any]] = []
    for index, item in enumerate(history):
        if not isinstance(item, dict):
            raise PlaygroundError(f"history[{index}] must be an object.")
        role = str(item.get("role") or "").strip()
        _validate_choice(role, f"history[{index}].role", VALID_HISTORY_ROLES)
        content = item.get("content")
        if not isinstance(content, str):
            raise PlaygroundError(f"history[{index}].content must be a string.")
        history_item: dict[str, Any] = {
            "role": role,
            "content": content,
        }
        content_type = item.get("contentType")
        if content_type is not None:
            history_item["contentType"] = _required_string(
                content_type,
                f"history[{index}].contentType",
            )
        result.append(history_item)
    return result


def _normalise_background(
    background: list[dict[str, Any]] | None,
) -> list[dict[str, str]] | None:
    if background is None:
        return None
    result: list[dict[str, str]] = []
    for index, item in enumerate(background):
        if not isinstance(item, dict):
            raise PlaygroundError(f"background[{index}] must be an object.")
        background_type = str(item.get("type") or "").strip()
        _validate_choice(
            background_type,
            f"background[{index}].type",
            VALID_BACKGROUND_TYPES,
        )
        result.append(
            {
                "type": background_type,
                "data": _required_string(
                    item.get("data"),
                    f"background[{index}].data",
                ),
            }
        )
    return result


def _normalise_dial_status(
    dial_status: dict[str, Any] | None,
) -> dict[str, list[str]] | None:
    if dial_status is None:
        return None
    if not isinstance(dial_status, dict):
        raise PlaygroundError("dialStatus must be an object.")
    result: dict[str, list[str]] = {}
    for field in ("skip", "exec"):
        value = dial_status.get(field)
        if value is None:
            continue
        if not isinstance(value, list) or not all(
            isinstance(item, str) and item.strip() for item in value
        ):
            raise PlaygroundError(
                f"dialStatus.{field} must be an array of strings."
            )
        result[field] = [item.strip() for item in value]
    return result


def build_v35_request(
    *,
    app_id: str,
    content: str,
    uid: str = "",
    chat_id: str = "",
    trace_id: str = "",
    input_scene: str = "common",
    thinking: str = "disabled",
    interaction_mode: str = "text",
    interaction_style: str = "health_coach",
    lang: str = "zh",
    device_type: str = "ios",
    files: list[dict[str, Any]] | None = None,
    history: list[dict[str, Any]] | None = None,
    background: list[dict[str, Any]] | None = None,
    dial_status: dict[str, Any] | None = None,
    ext_params: dict[str, Any] | None = None,
    allow_incomplete: bool = False,
) -> dict[str, Any]:
    app_id = _required_string(app_id, "appId")
    uid = _optional_string(uid, "uid")
    chat_id = _required_string(chat_id or new_id(), "chatId")
    trace_id = _required_string(trace_id or new_id(), "traceId")
    input_scene = SCENE_OPTIONS.get(input_scene, input_scene)
    _validate_choice(input_scene, "parameters.inputScene", VALID_SCENES)
    _validate_choice(thinking, "parameters.thinking", VALID_THINKING)
    _validate_choice(lang, "parameters.lang", VALID_LANGUAGES)
    _validate_choice(device_type, "deviceType", VALID_DEVICE_TYPES)
    interaction_mode = _required_string(
        interaction_mode,
        "parameters.interactionMode",
    )
    interaction_style = _required_string(
        interaction_style,
        "parameters.interactionStyle",
    )
    if not isinstance(content, str):
        raise PlaygroundError("parameters.userInput.content must be a string.")
    content = content.strip()

    normalised_files = _normalise_files(files)
    if not allow_incomplete and not content and not normalised_files:
        raise PlaygroundError(
            "The message and file list cannot both be empty."
        )

    user_input: dict[str, Any] = {"content": content}
    if normalised_files:
        user_input["files"] = normalised_files

    parameters: dict[str, Any] = {
        "inputScene": input_scene,
        "interactionMode": interaction_mode,
        "interactionStyle": interaction_style,
        "lang": lang,
        "thinking": thinking,
        "userInput": user_input,
    }
    normalised_dial_status = _normalise_dial_status(dial_status)
    if normalised_dial_status is not None:
        parameters["dialStatus"] = normalised_dial_status

    request: dict[str, Any] = {
        "appId": app_id,
        "chatId": chat_id,
        "traceId": trace_id,
        "deviceType": device_type,
        "stream": True,
        "parameters": parameters,
    }
    if uid:
        request["uid"] = uid

    normalised_history = _normalise_history(history)
    if normalised_history is not None:
        request["history"] = normalised_history
    normalised_background = _normalise_background(background)
    if normalised_background is not None:
        request["background"] = normalised_background
    if ext_params is not None:
        if not isinstance(ext_params, dict):
            raise PlaygroundError("extParams must be an object.")
        request["extParams"] = ext_params
    return request


def validate_v35_request(
    request: dict[str, Any],
    *,
    allow_incomplete: bool = False,
) -> dict[str, Any]:
    if not isinstance(request, dict):
        raise PlaygroundError("The top level of the request JSON must be an object.")
    parameters = request.get("parameters")
    if not isinstance(parameters, dict):
        raise PlaygroundError("The request JSON is missing the parameters object.")
    user_input = parameters.get("userInput")
    if not isinstance(user_input, dict):
        raise PlaygroundError(
            "The request JSON is missing the parameters.userInput object."
        )
    if request.get("stream") is not True:
        raise PlaygroundError("stream must be true for a V3.5 streaming request.")

    build_v35_request(
        app_id=request.get("appId"),
        uid=request.get("uid") or "",
        chat_id=request.get("chatId"),
        trace_id=request.get("traceId"),
        device_type=request.get("deviceType"),
        input_scene=parameters.get("inputScene"),
        thinking=parameters.get("thinking"),
        interaction_mode=parameters.get("interactionMode"),
        interaction_style=parameters.get("interactionStyle"),
        lang=parameters.get("lang"),
        content=user_input.get("content", ""),
        files=user_input.get("files"),
        history=request.get("history"),
        background=request.get("background"),
        dial_status=parameters.get("dialStatus"),
        ext_params=request.get("extParams"),
        allow_incomplete=allow_incomplete,
    )
    return request
