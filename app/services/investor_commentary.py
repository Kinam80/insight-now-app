"""정부 보고서의 **투자자 관점 주석** 생성 (Groq 1순위).

무엇을 만드나
-------------
KDI 같은 기관 보고서를 한국어로 정리한 브리핑(`app/services/gov_report_service.py`)에
아래 주석을 덧붙입니다. 독자가 "그래서 주식시장에서 무엇을 보면 되는가"를 바로
얻어 가도록 하는 것이 목적입니다.

- 핵심 판단 1줄
- 주식시장 대응 전략 3개 (조건 → 확인할 것)
- 리스크 관리 3개 (지표·임계값)
- 주목 업종·자산 (근거가 있는 것만)

왜 Gemini·120B를 쓰지 않나
--------------------------
주석은 **새 보고서가 나올 때만**(사실상 월 1회) 도는 작업입니다. 그래서 토큰 단가가
높은 Gemini·`gpt-oss-120b`를 쓰지 않고, 남는 용량이 많은 Groq **70B를 1순위**로
씁니다. 70B가 404로 내려간 환경에서도 브리핑이 비지 않도록
`gpt-oss-20b` → `qwen/qwen3.8-27b` 순으로 안전하게 폴백합니다.

원칙
----
- 키는 `GROQ_API_KEY` 하나만 씁니다(서버 환경변수에 이미 설정되어 있음).
  키 값은 로그·응답 어디에도 남기지 않습니다.
- 모델 이름은 코드에 굳히지 않고 환경변수로 덮어쓸 수 있습니다.
  `GROQ_GOV_MODEL`(1순위), `GROQ_GOV_MODELS`(쉼표 구분 후보 전체).
- 401/403(키 문제)이면 다음 모델을 부르지 않고 즉시 멈춥니다.
  404(모델 없음)·400(모델 인자 거부)은 다음 모델로 넘어갑니다.
- 주석 생성이 실패해도 보고서 저장은 계속합니다(주석 없이 발행, 상태만 남김).
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any, Mapping

GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"

DEFAULT_MODEL = "llama-3.3-70b-versatile"
DEFAULT_FALLBACK_MODELS = (
    "openai/gpt-oss-20b",
    "qwen/qwen3.8-27b",
)
MODEL_ENV = "GROQ_GOV_MODEL"
MODELS_ENV = "GROQ_GOV_MODELS"
TIMEOUT_ENV = "GROQ_GOV_TIMEOUT_SECONDS"
DEFAULT_TIMEOUT_SECONDS = 60.0
ATTEMPTS_ENV = "GROQ_GOV_ATTEMPTS"
DEFAULT_ATTEMPTS = 2

AUTH_ERROR_CODES = {401, 403}
MODEL_MISSING_CODES = {400, 404, 422}

ANNOTATION_HEADING = "## 투자자 관점 주석"
ANNOTATION_MIN_CHARS = 200
ANNOTATION_MAX_CHARS = 1_800

SYSTEM_PROMPT = (
    "너는 한국 주식시장을 20년 다룬 매크로 전략가다. 기관 보고서를 읽고 "
    "개인 투자자가 오늘 무엇을 확인하고 무엇을 조심해야 하는지 한국어로 정리한다. "
    "설명·인사말·코드블록 없이 요청된 본문만 쓴다."
)


def api_key(env: Mapping[str, str] | None = None) -> str:
    values = os.environ if env is None else env
    return (values.get("GROQ_API_KEY") or "").strip()


def model_chain(env: Mapping[str, str] | None = None) -> list[str]:
    """1순위(70B) → 20B → qwen 순서의 후보 목록(환경변수로 덮어쓰기 가능)."""
    values = os.environ if env is None else env
    primary = (values.get(MODEL_ENV) or "").strip()
    configured = (values.get(MODELS_ENV) or "").strip()
    extras = (
        [name.strip() for name in configured.split(",") if name.strip()]
        if configured
        else list(DEFAULT_FALLBACK_MODELS)
    )
    chain: list[str] = []
    for name in [primary or DEFAULT_MODEL, *extras]:
        if name and name not in chain:
            chain.append(name)
    return chain


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name) or default)
    except (TypeError, ValueError):
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name) or default)
    except (TypeError, ValueError):
        return default


def build_prompt(title: str, published_date: str, brief: str) -> str:
    """보고서 요약을 넣어 주석 프롬프트를 만듭니다(입력 밖 사실 금지)."""
    return f"""
다음은 기관(한국개발연구원 등)이 발표한 경제 보고서를 한국어로 정리한 브리핑이다.
이 내용만 근거로, **개인 투자자 관점의 주석**을 작성한다.

[보고서]
제목: {title}
발행: {published_date}
본문 요약:
{brief}

[작성 규칙]
1. 위 본문에 있는 사실·수치만 쓴다. 없는 수치·통계·발언·정책 이름을 만들지 않는다.
2. 특정 종목의 매수·매도·목표가·손절가를 지시하지 않는다. "…이 확인되면 …을 본다"처럼 조건문으로 쓴다.
3. 수익을 보장하거나 확정적 예측을 하지 않는다.
4. 표·코드블록·이모지를 쓰지 않는다. 불릿은 `- `로 시작하고 한 줄에 한 항목, 2줄을 넘기지 않는다.
5. 같은 말을 반복해 분량을 채우지 않는다.
6. 전체 700~1,200자.

[형식] (제목과 순서를 그대로 사용)
## 투자자 관점 주석
**핵심 판단** — 한 문장. 이 보고서가 주식시장에 갖는 의미.

**주식시장 대응 전략**
- 조건(수치·이벤트) → 그때 확인할 것
- 조건 → 확인할 것
- 조건 → 확인할 것

**리스크 관리**
- 위험 신호 → 확인 지표(임계값)
- 위험 신호 → 확인 지표
- 위험 신호 → 확인 지표

**주목할 업종·자산**
- 업종/자산 — 근거 1문장(본문에 근거가 있는 것만, 없으면 "본문 근거 제한적")

**확인 필요**
- 이 주석으로 판단할 수 없는 것 1~2개
""".strip()


def _post_json(payload: dict[str, Any], key: str, timeout: float) -> dict[str, Any]:
    request = urllib.request.Request(
        GROQ_CHAT_COMPLETIONS_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": "insight-now-gov-commentary/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - 고정 주소
        return json.loads(response.read().decode("utf-8"))


def _content(body: dict[str, Any]) -> str:
    try:
        return str(body["choices"][0]["message"]["content"] or "").strip()
    except (KeyError, IndexError, TypeError):
        return ""


def _payload(model: str, prompt: str) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
    }
    # 추론 모델(gpt-oss·qwen)은 토큰 필드 이름이 다릅니다.
    if model.startswith(("openai/gpt-oss", "qwen/")):
        payload["max_completion_tokens"] = 2048
        payload["reasoning_effort"] = "low"
    else:
        payload["max_tokens"] = 2048
    return payload


def _clean(text: str) -> str:
    """모델이 붙인 코드펜스·앞머리 인사말을 정리하고 길이를 제한합니다."""
    cleaned = text.replace("```markdown", "").replace("```", "").strip()
    if cleaned and not cleaned.startswith("##"):
        # 첫 제목이 없으면 제목을 붙여 앱 카드에서 섹션으로 보이게 합니다.
        cleaned = f"{ANNOTATION_HEADING}\n{cleaned}"
    if len(cleaned) > ANNOTATION_MAX_CHARS:
        cleaned = cleaned[:ANNOTATION_MAX_CHARS].rstrip() + "\n…"
    return cleaned


def annotate(
    title: str,
    published_date: str,
    brief: str,
    *,
    key: str | None = None,
) -> dict[str, Any]:
    """투자자 관점 주석을 만듭니다.

    반환: `{"ok": bool, "text": str, "model": str|None, "status": str,
           "attempts": [{"model", "ok", "status", "reason"}], "chars": int}`
    `text`가 비어 있으면 주석 없이 보고서를 저장하면 됩니다(예외를 던지지 않음).
    """
    token = api_key() if key is None else key.strip()
    diagnostics: list[dict[str, Any]] = []
    result: dict[str, Any] = {
        "ok": False,
        "text": "",
        "model": None,
        "status": "skipped",
        "attempts": diagnostics,
        "chars": 0,
    }
    if not token:
        result["status"] = "missing_key"
        return result

    prompt = build_prompt(title, published_date, brief)
    timeout = _env_float(TIMEOUT_ENV, DEFAULT_TIMEOUT_SECONDS)
    attempts_limit = max(1, _env_int(ATTEMPTS_ENV, DEFAULT_ATTEMPTS))

    stop = False
    for model in model_chain():
        if stop:
            break
        for attempt in range(1, attempts_limit + 1):
            try:
                body = _post_json(_payload(model, prompt), token, timeout)
            except urllib.error.HTTPError as exc:
                note = f"http_{exc.code}"
                try:
                    payload = json.loads(exc.read().decode("utf-8", "replace")[:2000])
                    error = payload.get("error") if isinstance(payload, dict) else None
                    code = (error or {}).get("code") or (error or {}).get("type")
                    if isinstance(code, str) and code:
                        note += ":" + code[:40]
                except (ValueError, OSError):
                    pass
                diagnostics.append(
                    {"model": model, "ok": False, "status": exc.code, "reason": note}
                )
                if exc.code in AUTH_ERROR_CODES:
                    result["status"] = "auth_error"
                    stop = True
                    break
                if exc.code in MODEL_MISSING_CODES:
                    break  # 이 모델은 이 환경에서 쓸 수 없음 → 다음 모델
                if attempt >= attempts_limit:
                    break
                continue
            except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
                diagnostics.append(
                    {
                        "model": model,
                        "ok": False,
                        "status": None,
                        "reason": type(exc).__name__,
                    }
                )
                if attempt >= attempts_limit:
                    break
                continue

            text = _clean(_content(body))
            if len(text) < ANNOTATION_MIN_CHARS:
                diagnostics.append(
                    {
                        "model": model,
                        "ok": False,
                        "status": 200,
                        "reason": "too_short",
                    }
                )
                break
            diagnostics.append({"model": model, "ok": True, "status": 200, "reason": "ok"})
            result.update(
                {
                    "ok": True,
                    "text": text,
                    "model": model,
                    "status": "success",
                    "chars": len(text),
                }
            )
            return result

    if result["status"] == "skipped":
        # 모든 모델이 응답하지 못했지만 키 문제는 아니었습니다.
        result["status"] = "unavailable"
    return result


def summary(diagnostics: Mapping[str, Any]) -> dict[str, Any]:
    """`/api/automation/status`에 실을 비밀값 없는 요약."""
    return {
        "provider": "groq",
        "models": model_chain(),
        "key_present": bool(api_key()),
        "status": diagnostics.get("status"),
        "model": diagnostics.get("model"),
        "chars": diagnostics.get("chars", 0),
        "attempts": diagnostics.get("attempts", []),
    }
