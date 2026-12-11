"""Gemini 호출 — 키 형식에 맞는 주소를 골라 REST(v1beta)로 부릅니다.

2026-12-08 실측(정시 브리핑 실패)에서 드러난 두 가지를 이 모듈이 맡습니다.

1. **키 형식과 주소**
   구글이 발급하는 키는 두 종류이고 받아 주는 주소가 다릅니다.

   - `AIza…`  : AI Studio 키 → `generativelanguage.googleapis.com`
   - `AQ.…`   : Vertex Express 키 → `aiplatform.googleapis.com` (프로젝트 ID 불필요)

   `google-genai` SDK는 `Client(api_key=…)` 하나로 AI Studio만 부르고, SDK 버전에
   따라 부르는 API 판(v1·v1beta)도 달라집니다. 2026-12-08 08:05 KST Render 장전
   브리핑은 새로 넣은 `AQ.A…` 키로 `gemini-2.5-flash` → 400, `gemini-2.5-flash-lite`
   ·`gemini-2.0-flash` → 404를 받고 비었습니다(같은 키로 사무실 서버
   `office-server-v2`의 `mbti_providers.py`는 v1beta REST 호출로 정상 동작 중이었습니다).
   그래서 SDK 대신, 그쪽에서 이미 실측으로 검증한 방식 — **v1beta REST + 키 형식별
   주소 + 첫 주소가 실패하면 다른 주소도 시도** — 을 그대로 씁니다.

2. **없어진 모델 건너뛰기**
   구글은 모델을 자주 내립니다. 404(모델 없음)를 받은 `(주소, 모델)` 조합은 그
   프로세스에서 다시 부르지 않습니다. 400·401·403처럼 재시도해도 결과가 같은
   오류는 재시도하지 않고 다음 주소·모델로 넘어갑니다.

비밀값은 어디에도 남기지 않습니다. 진단에는 상태코드와 구글 오류 코드
(`INVALID_ARGUMENT`·`API_KEY_INVALID` 등)만 담습니다.
"""

from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.request
from typing import Any

log = logging.getLogger("insight-now.gemini")

AI_STUDIO = "ai_studio"
VERTEX = "vertex"

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
VERTEX_URL = "https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent"
TEMPLATES: dict[str, str] = {AI_STUDIO: GEMINI_URL, VERTEX: VERTEX_URL}

KEY_ENV_NAMES = ("GEMINI_API_KEY", "GOOGLE_API_KEY")

# 요청 본문 크기·응답 길이. 브리핑 본문은 길고, 2.5 계열은 사고(thinking) 토큰도
# 같은 한도에서 나가므로 넉넉히 잡습니다. 모델 자체 한도가 작은 모델은 따로 적습니다.
DEFAULT_MAX_OUTPUT_TOKENS = 32768
MODEL_OUTPUT_LIMITS = {
    "gemini-2.0-flash": 8192,
    "gemini-2.0-flash-001": 8192,
    "gemini-2.0-flash-lite": 8192,
}


def output_budget(model: str) -> int:
    """모델이 받아 주는 최대 출력 토큰(넘기면 400이 납니다)."""
    return MODEL_OUTPUT_LIMITS.get(model, DEFAULT_MAX_OUTPUT_TOKENS)

# 프로세스 안에서만 쓰는 학습값.
_DISABLED: set[tuple[str, str]] = set()
LAST: list[dict[str, Any]] = []
_RECORD_LIMIT = 12


class GeminiError(RuntimeError):
    """Gemini REST 호출 실패. `code`는 HTTP 상태코드(int)입니다."""

    def __init__(self, status: int | None, note: str, message: str = "") -> None:
        super().__init__(message or note)
        self.code = status
        self.note = note


def api_key() -> tuple[str | None, str | None]:
    """(환경변수 이름, 키) — 없으면 (None, None). 값 앞뒤 공백은 잘라 냅니다."""
    for name in KEY_ENV_NAMES:
        value = (os.getenv(name) or "").strip()
        if value:
            return name, value
    return None, None


def key_kind(api_key: str | None) -> str:
    """키 종류. `AQ.`로 시작하면 Vertex Express, `AIza`면 AI Studio입니다."""
    if not api_key:
        return ""
    if api_key.startswith("AQ."):
        return "vertex_express"
    if api_key.startswith("AIza"):
        return "ai_studio"
    return "unknown"


def endpoint_plan(api_key: str | None) -> list[str]:
    """시도할 주소 순서.

    `AQ.A…` 키는 사무실 서버 실측에서 AI Studio(v1beta)가 정상 동작했으므로 그쪽을
    먼저 보고, 실패하면 Vertex Express 주소를 시도합니다. `AIza…` 키는 반대입니다.
    어느 쪽이든 두 주소를 다 시도하므로, 키를 어느 콘솔에서 만들었는지 몰라도 됩니다.
    """
    override = (os.getenv("GEMINI_ENDPOINT_ORDER") or "").strip()
    if override:
        plan = [item.strip() for item in override.split(",") if item.strip() in TEMPLATES]
        if plan:
            return plan
    # 두 키 종류 모두 AI Studio(v1beta)를 먼저 봅니다. 2026-12-08 사무실 서버
    # 실측에서 `AQ.A…`(Vertex Express) 키도 AI Studio 주소로 정상 응답했습니다.
    return [AI_STUDIO, VERTEX]


def endpoint_label(endpoint: str) -> str:
    return "Vertex Express" if endpoint == VERTEX else "AI Studio"


def model_disabled(endpoint: str, model: str) -> bool:
    return (endpoint, model) in _DISABLED


def disable_model(endpoint: str, model: str) -> None:
    _DISABLED.add((endpoint, model))


def clear_cache() -> None:
    """프로세스 학습값을 비웁니다(테스트·수동 재점검용)."""
    _DISABLED.clear()
    LAST.clear()


def failure_summary() -> list[dict[str, Any]]:
    return list(LAST)


def _record(endpoint: str, model: str, outcome: str) -> None:
    LAST.append({"endpoint": endpoint, "model": model, "outcome": str(outcome)[:120]})
    del LAST[:-_RECORD_LIMIT]


def error_note(exc: urllib.error.HTTPError) -> str:
    """HTTP 오류에서 상태코드 + 구글 오류 코드/사유만 뽑습니다(원문·키는 남기지 않음)."""
    note = f"http_{exc.code}"
    try:
        raw = exc.read().decode("utf-8", "replace")[:4000]
        data = json.loads(raw)
    except (ValueError, OSError):
        return note
    error = data.get("error") if isinstance(data, dict) else None
    if not isinstance(error, dict):
        return note
    for key in ("status", "code", "type"):
        value = error.get(key)
        if isinstance(value, str) and value:
            note += ":" + re.sub(r"[^A-Za-z0-9_]", "", value)[:40]
            break
    details = error.get("details")
    if isinstance(details, list):
        for detail in details:
            reason = detail.get("reason") if isinstance(detail, dict) else None
            if isinstance(reason, str) and reason:
                note += ":" + re.sub(r"[^A-Za-z0-9_]", "", reason)[:40]
                break
    # 구글은 `FAILED_PRECONDITION` 같은 코드만으로는 무엇을 해야 하는지 알 수 없어
    # "API를 켜라"·"지역이 지원되지 않는다" 같은 안내 문장을 함께 줍니다. 그 문장이
    # 있어야 키 소유자가 콘솔에서 한 번에 고칠 수 있으므로 짧게 보관합니다.
    message = error.get("message")
    if isinstance(message, str) and message.strip():
        note += "|" + _redact(" ".join(message.split()))[:200]
    return note


def _redact(text: str) -> str:
    """진단 문장에 키로 보이는 문자열이 섞여 있어도 그대로 남기지 않습니다."""
    return re.sub(r"(AQ\.[A-Za-z0-9_\-]{8,}|AIza[0-9A-Za-z_\-]{8,})", "<redacted>", text)


def post_json(
    url: str,
    payload: dict[str, Any],
    api_key: str,
    timeout: float,
) -> dict[str, Any]:
    """고정 주소로 JSON POST. 실패는 `GeminiError`로 올립니다."""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "User-Agent": "insight-now-report-generator/2.0",
            "x-goog-api-key": api_key,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - 고정 주소
            raw = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raise GeminiError(exc.code, error_note(exc), f"HTTP {exc.code}") from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        # 연결·시간 초과는 잠시 뒤 다시 부르면 될 수 있으므로 503(재시도 대상)으로 올립니다.
        raise GeminiError(503, type(exc).__name__, str(exc)) from exc
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise GeminiError(502, "invalid_json", raw[:120]) from exc
    return data if isinstance(data, dict) else {}


def text_of(data: dict[str, Any]) -> str:
    """응답 본문에서 텍스트만 이어 붙입니다."""
    candidates = data.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        return ""
    content = candidates[0].get("content") if isinstance(candidates[0], dict) else None
    parts = (content or {}).get("parts")
    if not isinstance(parts, list):
        return ""
    # 2.5 계열은 '사고(thought)' 조각을 같은 parts 에 섞어 보냅니다. 그것까지 이어
    # 붙이면 JSON 앞에 사고 문장이 붙어 파싱이 깨지므로 본문만 모읍니다.
    chunks: list[str] = []
    for part in parts:
        if not isinstance(part, dict) or part.get("thought"):
            continue
        chunks.append(str(part.get("text") or ""))
    return "".join(chunks)


def blocking_reason(data: dict[str, Any]) -> str:
    """본문이 비었을 때 이유(안전필터·토큰초과 등)를 한 줄로 알려 줍니다."""
    feedback = data.get("promptFeedback")
    if isinstance(feedback, dict) and feedback.get("blockReason"):
        return f"blocked:{feedback['blockReason']}"
    candidates = data.get("candidates")
    if isinstance(candidates, list) and candidates and isinstance(candidates[0], dict):
        finish = candidates[0].get("finishReason")
        if finish and finish != "STOP":
            return f"finish:{finish}"
    return "empty"


def generate_text(
    prompt: str,
    *,
    api_key: str,
    model: str,
    endpoint: str,
    timeout: float,
    temperature: float = 0.25,
    max_output_tokens: int | None = None,
    response_mime_type: str | None = "application/json",
) -> str:
    """한 번 호출하고 텍스트를 돌려줍니다. 실패는 `GeminiError`로 올립니다.

    사무실 서버에서 실측으로 통과한 요청 모양(systemInstruction/contents/
    generationConfig)을 그대로 씁니다. 실험적인 필드(thinkingConfig 등)는 넣지
    않습니다 — 키·모델에 따라 400 INVALID_ARGUMENT를 만들 수 있습니다.
    """
    generation: dict[str, Any] = {
        "temperature": temperature,
        "maxOutputTokens": max_output_tokens or output_budget(model),
    }
    if response_mime_type:
        generation["responseMimeType"] = response_mime_type
    payload: dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": generation,
    }
    url = TEMPLATES[endpoint].format(model=model)
    try:
        data = post_json(url, payload, api_key, timeout=timeout)
    except GeminiError as exc:
        # 진단(`/api/automation/status`)에 마지막 시도 결과가 남도록 실패도 기록합니다.
        _record(endpoint, model, exc.note)
        raise
    text = text_of(data)
    if text.strip():
        _record(endpoint, model, "ok")
        return text
    reason = blocking_reason(data)
    _record(endpoint, model, reason)
    raise GeminiError(400, reason, reason)


def generate_with_image(
    prompt: str,
    *,
    image_base64: str,
    mime_type: str,
    api_key: str,
    model: str,
    endpoint: str,
    timeout: float,
    temperature: float = 0.0,
    max_output_tokens: int | None = None,
    response_mime_type: str | None = "application/json",
) -> str:
    """이미지 1장 + 프롬프트로 한 번 호출합니다(멀티모달 · 비전).

    `generate_text` 와 같은 주소·모델 선택 규칙을 쓰되, `inline_data` 파트를
    하나 더 넣습니다. 구글 REST(v1beta) 예제와 같은 snake_case 필드를 씁니다.
    이미지 본문은 base64 문자열로만 받고, 어떤 로그에도 남기지 않습니다.
    """
    generation: dict[str, Any] = {
        "temperature": temperature,
        "maxOutputTokens": max_output_tokens or output_budget(model),
    }
    if response_mime_type:
        generation["responseMimeType"] = response_mime_type
    payload: dict[str, Any] = {
        "contents": [{
            "role": "user",
            "parts": [
                {"inline_data": {"mime_type": mime_type, "data": image_base64}},
                {"text": prompt},
            ],
        }],
        "generationConfig": generation,
    }
    url = TEMPLATES[endpoint].format(model=model)
    try:
        data = post_json(url, payload, api_key, timeout=timeout)
    except GeminiError as exc:
        _record(endpoint, model, exc.note)
        raise
    text = text_of(data)
    if text.strip():
        _record(endpoint, model, "ok")
        return text
    reason = blocking_reason(data)
    _record(endpoint, model, reason)
    raise GeminiError(400, reason, reason)
