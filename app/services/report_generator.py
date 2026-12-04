"""이전 분석의 연속성을 유지하는 한국어 일일 레포트 발행 서비스.

GitHub 예약 실행과 FastAPI 서버 스케줄러가 공통으로 호출합니다. 분석이 정상
생성·검증된 경우에만 공개 발행하며, 모든 생성 경로가 실패하면 공개 피드에는
임시 문구를 올리지 않고 운영 상태를 `deferred`로 남깁니다.

무료 티어에서도 리포트가 비지 않도록 다음 순서의 무료 폴백 체인을 씁니다.
  1) Gemini 일시 오류(ServerError·429·503 등)는 짧은 백오프로 재시도
  2) 같은 프롬프트로 Gemini 모델을 순차 폴백(기본 설정 모델 → gemini-2.5-flash
     → gemini-2.5-flash-lite → gemini-2.0-flash, 중복 제거)
  3) Gemini가 모두 실패하면 Groq(`GROQ_API_KEY`)로 폴백. 키가 없거나 만료(401)면
     건너뛰되 Gemini 오류를 덮지 않고 결과에 함께 남깁니다.
모든 경로는 동일한 JSON(title/preview/content) 구조를 돌려주므로 연속성 서식이
그대로 유지됩니다.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from supabase import Client, create_client

KST = ZoneInfo("Asia/Seoul")
DEFAULT_AUTHOR_ID = "8d8aed4f-97da-4cbb-b552-dd07215dbc62"
REPORT_CATEGORY = "레포트"
PLACEHOLDER_TITLE_PREFIX = "[일일 시장 브리핑]"
REPORT_EDITIONS = {
    "pre_open": {
        "label": "장시작 전 브리핑",
        "title_prefix": "[장시작 전]",
        "instruction": "국내 장 시작 전 확인할 글로벌 야간 흐름, 핵심 일정·리스크, 개장 직후 관찰할 조건을 정리하세요. 장중 수익률이나 마감 결과를 단정하지 마세요.",
    },
    "intraday": {
        "label": "장중 브리핑",
        "title_prefix": "[장중]",
        "instruction": "국내 장중 시점에서 오전 흐름과 직전 장시작 전 브리핑을 비교하세요. 제공된 지표로 확인되지 않는 실시간 체결·수급·장중 변동은 만들지 말고, 오후 확인 조건을 제시하세요.",
    },
    "closing_next_day": {
        "label": "장마감·내일장 대비 브리핑",
        "title_prefix": "[장마감]",
        "instruction": "장 마감 시점의 확인 가능한 흐름을 정리하고, 다음 거래일 전에 점검할 해외 시장·금리·환율·주요 일정과 리스크를 제시하세요. 제공되지 않은 종가·수급은 사실처럼 단정하지 마세요.",
    },
}

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv(dotenv_path=os.path.join(BASE_DIR, ".env"))

# --- 레포트 생성 폴백 체인 설정 -------------------------------------------------
# Gemini 응답은 느리거나 무료 쿼터에서 자주 막히므로, 한 모델에 매달리지 않고
# 모델을 바꿔가며 재시도한 뒤 마지막으로 Groq를 시도합니다.
GEMINI_DEFAULT_FALLBACK_MODELS = (
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
)
GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_DEFAULT_MODEL = "llama-3.3-70b-versatile"
GROQ_AUTH_ERROR_CODES = {401, 403}
TRANSIENT_STATUS_CODES = {408, 425, 429, 500, 502, 503, 504}
TRANSIENT_ERROR_NAMES = {
    "ServerError",
    "ServiceUnavailable",
    "InternalServerError",
    "BadGateway",
    "GatewayTimeout",
    "DeadlineExceeded",
    "DeadlineExceededError",
    "ResourceExhausted",
    "TooManyRequests",
    "RateLimitError",
    "APIConnectionError",
    "APITimeoutError",
    "ConnectError",
    "ConnectionError",
    "ReadTimeout",
    "Timeout",
    "TimeoutError",
    "URLError",
}
TRANSIENT_MESSAGE_HINTS = (
    "429",
    "500",
    "502",
    "503",
    "504",
    "overloaded",
    "rate limit",
    "rate-limit",
    "quota",
    "temporarily",
    "timeout",
    "timed out",
    "deadline",
    "unavailable",
    "internal error",
    "connection reset",
)


def _supabase_client() -> Client:
    url = os.getenv("SUPABASE_URL")
    key = (
        os.getenv("SUPABASE_SECRET_KEY")
        or os.getenv("SUPABASE_ANON_KEY")
        or os.getenv("SUPABASE_KEY")
    )
    if not url or not key:
        raise RuntimeError("SUPABASE_URL 및 Supabase 서버 키가 필요합니다.")
    return create_client(url, key)


def _gemini_client() -> Any | None:
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        return None
    try:
        from google import genai

        return genai.Client(api_key=api_key)
    except Exception:
        return None


def _log(message: str) -> None:
    """예약 실행 로그에서 어느 제공자·모델이 왜 실패했는지 바로 보이게 남깁니다."""
    print(f"[일일 레포트] {message}", flush=True)


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, "") or default))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return max(0.0, float(os.getenv(name, "") or default))
    except (TypeError, ValueError):
        return default


def _sleep(seconds: float) -> None:
    """백오프 대기. 테스트에서는 이 함수를 패치해 실제로 기다리지 않습니다."""
    if seconds > 0:
        time.sleep(seconds)


def _gemini_model_chain() -> list[str]:
    """설정된 주 모델을 맨 앞에 두고 기본 폴백 모델을 중복 없이 이어 붙입니다."""
    primary = (os.getenv("GEMINI_REPORT_MODEL") or "").strip()
    primary = primary or GEMINI_DEFAULT_FALLBACK_MODELS[0]
    configured = (os.getenv("GEMINI_REPORT_FALLBACK_MODELS") or "").strip()
    extras = (
        [name.strip() for name in configured.split(",") if name.strip()]
        if configured
        else list(GEMINI_DEFAULT_FALLBACK_MODELS)
    )
    chain: list[str] = []
    for name in [primary, *extras]:
        if name and name not in chain:
            chain.append(name)
    return chain


def _exception_status(exc: BaseException) -> int | None:
    """SDK마다 다른 오류 상태 표현(code·status_code·status)을 int로 통일합니다."""
    for attr in ("code", "status_code", "status", "http_status"):
        value = getattr(exc, attr, None)
        if isinstance(value, bool):
            continue
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.isdigit():
            return int(value)
    return None


def _is_transient(exc: BaseException) -> bool:
    """ServerError·429·503처럼 잠시 뒤 재시도할 가치가 있는 오류인지 판단합니다.

    잘못된 API 키(400/401)·없는 모델(404)처럼 재시도해도 결과가 같은 오류는
    다음 모델·다음 제공자로 넘어가는 편이 빠릅니다.
    """
    status = _exception_status(exc)
    if status in TRANSIENT_STATUS_CODES:
        return True
    if status is not None:
        return False
    if type(exc).__name__ in TRANSIENT_ERROR_NAMES:
        return True
    text = str(exc).lower()
    return any(hint in text for hint in TRANSIENT_MESSAGE_HINTS)


def _generate_with_gemini(prompt: str, diagnostics: dict[str, Any]) -> dict[str, str] | None:
    """Gemini 모델 체인을 돌며 transient 오류는 백오프 재시도합니다."""
    client = _gemini_client()
    models = _gemini_model_chain()
    diagnostics["gemini_models"] = models
    if client is None:
        diagnostics["errors"]["gemini"] = "client_unavailable"
        _log("Gemini 클라이언트 없음(GEMINI_API_KEY 미설정 또는 SDK 오류) — Groq 폴백으로 넘어갑니다.")
        return None

    attempts_per_model = _env_int("GEMINI_REPORT_ATTEMPTS_PER_MODEL", 3)
    base_delay = _env_float("REPORT_RETRY_BASE_SECONDS", 2.0)

    for model in models:
        for attempt in range(1, attempts_per_model + 1):
            error_name = "invalid_response"
            status: int | None = None
            retryable = True
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config={"response_mime_type": "application/json", "temperature": 0.25},
                )
                parsed = _clean_json(getattr(response, "text", "") or "")
                if parsed is not None:
                    parsed["provider"] = f"gemini:{model}"
                    parsed["model"] = model
                    diagnostics["attempts"].append(
                        {"provider": "gemini", "model": model, "attempt": attempt, "ok": True}
                    )
                    _log(f"Gemini 성공: {model} (시도 {attempt}/{attempts_per_model})")
                    return parsed
            except Exception as exc:  # noqa: BLE001 - 제공자 오류를 모두 폴백으로 흡수합니다.
                error_name = type(exc).__name__
                status = _exception_status(exc)
                retryable = _is_transient(exc)

            diagnostics["attempts"].append(
                {
                    "provider": "gemini",
                    "model": model,
                    "attempt": attempt,
                    "ok": False,
                    "error": error_name,
                    "status": status,
                    "retryable": retryable,
                }
            )
            detail = f"{error_name}({status})" if status else error_name
            diagnostics["errors"]["gemini"] = f"{model}:{detail}"
            next_step = (
                "재시도" if retryable and attempt < attempts_per_model else "다음 모델로 이동"
            )
            _log(
                f"Gemini {model} 실패(시도 {attempt}/{attempts_per_model}): {detail} — {next_step}"
            )
            if not retryable:
                break
            if attempt < attempts_per_model:
                _sleep(base_delay * attempt)
    return None


def _groq_post_json(payload: dict[str, Any], api_key: str, timeout: float = 90.0) -> dict[str, Any]:
    """Groq OpenAI 호환 엔드포인트를 표준 라이브러리만으로 호출합니다.

    GitHub Actions 워크플로는 `google-genai supabase python-dotenv yfinance`만
    설치하므로 `groq` 패키지 없이도 폴백이 동작해야 합니다.
    """
    request = urllib.request.Request(
        GROQ_CHAT_COMPLETIONS_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "insight-now-report-generator/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _groq_content(body: dict[str, Any]) -> str:
    try:
        return str(body["choices"][0]["message"]["content"] or "")
    except (KeyError, IndexError, TypeError):
        return ""


def _generate_with_groq(prompt: str, diagnostics: dict[str, Any]) -> dict[str, str] | None:
    """Gemini가 전부 실패했을 때 Groq로 같은 프롬프트를 한 번 더 시도합니다.

    키가 없거나 만료(401/403)면 조용히 건너뛰고, 그 사실을 진단정보에 남깁니다.
    """
    api_key = (os.getenv("GROQ_API_KEY") or "").strip()
    if not api_key:
        diagnostics["groq_status"] = "missing_key"
        _log("Groq 폴백 건너뜀: GROQ_API_KEY 미설정 — Gemini 오류만 보고합니다.")
        return None

    model = (os.getenv("GROQ_REPORT_MODEL") or "").strip() or GROQ_DEFAULT_MODEL
    attempts = _env_int("GROQ_REPORT_ATTEMPTS", 2)
    base_delay = _env_float("REPORT_RETRY_BASE_SECONDS", 2.0)
    messages = [
        {
            "role": "system",
            "content": "너는 한국어 금융 편집자다. 설명·마크다운 코드블록 없이 요청된 JSON 객체 하나만 반환한다.",
        },
        {"role": "user", "content": prompt},
    ]

    for attempt in range(1, attempts + 1):
        error_name = "invalid_response"
        status: int | None = None
        retryable = True
        try:
            body = _groq_post_json(
                {
                    "model": model,
                    "messages": messages,
                    "temperature": 0.25,
                    "response_format": {"type": "json_object"},
                },
                api_key,
            )
            parsed = _clean_json(_groq_content(body))
            if parsed is not None:
                parsed["provider"] = f"groq:{model}"
                parsed["model"] = model
                diagnostics["groq_status"] = "success"
                diagnostics["attempts"].append(
                    {"provider": "groq", "model": model, "attempt": attempt, "ok": True}
                )
                _log(f"Groq 폴백 성공: {model} (시도 {attempt}/{attempts})")
                return parsed
        except Exception as exc:  # noqa: BLE001 - 만료 키·네트워크 오류를 모두 흡수합니다.
            error_name = type(exc).__name__
            status = _exception_status(exc)
            retryable = _is_transient(exc)
            if status in GROQ_AUTH_ERROR_CODES or error_name in {
                "AuthenticationError",
                "PermissionDeniedError",
            }:
                detail = f"{error_name}({status})" if status else error_name
                diagnostics["groq_status"] = "auth_error"
                diagnostics["errors"]["groq"] = detail
                diagnostics["attempts"].append(
                    {
                        "provider": "groq",
                        "model": model,
                        "attempt": attempt,
                        "ok": False,
                        "error": error_name,
                        "status": status,
                        "retryable": False,
                    }
                )
                _log(
                    f"Groq 폴백 건너뜀: GROQ_API_KEY 미설정 또는 만료({status or error_name})"
                    " — Gemini 오류는 위 로그에 그대로 남아 있습니다."
                )
                return None

        detail = f"{error_name}({status})" if status else error_name
        diagnostics["groq_status"] = "failed"
        diagnostics["errors"]["groq"] = detail
        diagnostics["attempts"].append(
            {
                "provider": "groq",
                "model": model,
                "attempt": attempt,
                "ok": False,
                "error": error_name,
                "status": status,
                "retryable": retryable,
            }
        )
        _log(f"Groq {model} 실패(시도 {attempt}/{attempts}): {detail}")
        if not retryable:
            break
        if attempt < attempts:
            _sleep(base_delay * attempt)
    return None


def _market_snapshot() -> list[dict[str, Any]]:
    """Yahoo Finance에서 레포트의 검증 가능한 주요 지수 변동을 수집합니다."""
    try:
        import yfinance as yf
    except Exception:
        return []

    targets = [
        ("코스피", "^KS11"),
        ("코스닥", "^KQ11"),
        ("S&P 500", "^GSPC"),
        ("나스닥", "^IXIC"),
        ("미 10년물 국채", "^TNX"),
    ]
    snapshot: list[dict[str, Any]] = []
    for name, ticker in targets:
        try:
            history = yf.Ticker(ticker).history(period="5d", auto_adjust=False)
            if history.empty or len(history) < 2:
                continue
            current = float(history["Close"].iloc[-1])
            previous = float(history["Close"].iloc[-2])
            if previous == 0:
                continue
            snapshot.append(
                {
                    "name": name,
                    "value": round(current, 2),
                    "change_pct": round(((current - previous) / previous) * 100, 2),
                }
            )
        except Exception:
            continue
    return snapshot


def _report_candidates(client: Client) -> list[dict[str, Any]]:
    fields = "id,title,preview,content,created_at,published_at"
    try:
        response = (
            client.table("analysis_posts")
            .select(fields)
            .eq("is_published", True)
            .eq("category", REPORT_CATEGORY)
            .order("created_at", desc=True)
            .limit(8)
            .execute()
        )
    except Exception:
        response = (
            client.table("analysis_posts")
            .select("id,title,preview,content,published_at")
            .eq("is_published", True)
            .eq("category", REPORT_CATEGORY)
            .order("published_at", desc=True)
            .limit(8)
            .execute()
        )
    return response.data or []


def _latest_quality_report(client: Client) -> dict[str, Any] | None:
    """공개 테스트성 자동 브리핑을 제외한 가장 최근의 분석 레포트를 가져옵니다."""
    for report in _report_candidates(client):
        if not str(report.get("title", "")).startswith(PLACEHOLDER_TITLE_PREFIX):
            return report
    return None


def _edition_report_exists(
    client: Client, edition_info: dict[str, str], now: datetime
) -> bool:
    """같은 한국 날짜·회차 레포트가 이미 공개됐는지 확인해 백업 실행의 중복 발행을 막습니다."""
    try:
        response = (
            client.table("analysis_posts")
            .select("title,created_at,published_at")
            .eq("is_published", True)
            .eq("category", REPORT_CATEGORY)
            .ilike("title", f"{edition_info['title_prefix']}%")
            .order("published_at", desc=True)
            .limit(8)
            .execute()
        )
    except Exception:
        return False
    for item in response.data or []:
        published = _to_datetime(item.get("published_at") or item.get("created_at"))
        if published and published.astimezone(KST).date() == now.date():
            return True
    return False


def _to_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except (TypeError, ValueError):
        return None


def _recent_korean_news(client: Client, limit: int = 8) -> list[dict[str, str]]:
    """이미 한국어화된 앱 뉴스만 레포트의 사실 입력으로 사용합니다."""
    try:
        response = (
            client.table("ai_news")
            .select("title,summary,created_at,source_url")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
    except Exception:
        return []

    items: list[dict[str, str]] = []
    for raw in response.data or []:
        title = str(raw.get("title") or "").strip()
        summary = str(raw.get("summary") or "").strip()
        if title:
            items.append(
                {
                    "title": title[:240],
                    "summary": summary[:520],
                    "created_at": str(raw.get("created_at") or ""),
                }
            )
    return items


def _resolve_report_edition(edition: str | None, now: datetime) -> dict[str, str]:
    """정시 회차 또는 수동 실행 시각에 맞는 분석 목적을 선택합니다."""
    if edition in REPORT_EDITIONS:
        return REPORT_EDITIONS[edition]
    if now.hour < 11:
        return REPORT_EDITIONS["pre_open"]
    if now.hour < 14:
        return REPORT_EDITIONS["intraday"]
    return REPORT_EDITIONS["closing_next_day"]


def _clean_json(raw: str) -> dict[str, str] | None:
    raw = raw.strip().replace("```json", "").replace("```", "").strip()
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        return None
    try:
        value = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None

    required = ("title", "preview", "content")
    if not isinstance(value, dict) or not all(str(value.get(key, "")).strip() for key in required):
        return None
    title = str(value["title"]).strip()[:120]
    preview = str(value["preview"]).strip()[:600]
    content = str(value["content"]).strip()
    if len(content) < 300:
        return None
    return {"title": title, "preview": preview, "content": content}


def _ai_report(
    previous: dict[str, Any] | None,
    now: datetime,
    market: list[dict[str, Any]],
    recent_news: list[dict[str, str]],
    edition: str | None = None,
) -> tuple[dict[str, str] | None, dict[str, Any]]:
    """Gemini 재시도·모델 폴백 후 Groq까지 시도해 기존 흐름을 이어받는 분석을 만듭니다.

    반환값은 (레포트, 진단정보)입니다. 모든 경로가 실패하면 레포트는 None이고,
    진단정보에는 모델별 시도 내역과 마지막 오류가 담겨 발행/보류 결과에 실립니다.
    """
    diagnostics: dict[str, Any] = {
        "provider": None,
        "attempts": [],
        "gemini_models": [],
        "groq_status": "not_attempted",
        "errors": {},
    }

    previous_content = str((previous or {}).get("content") or "이전 분석 레포트가 없습니다.")
    previous_title = str((previous or {}).get("title") or "이전 레포트 없음")
    # 전후 맥락은 유지하되 API 입력을 지나치게 키우지 않습니다.
    previous_context = previous_content[-9000:]
    market_text = "\n".join(
        f"- {item['name']}: {item['value']:,.2f} ({item['change_pct']:+.2f}% · 직전 거래일 대비)"
        for item in market
    ) or "- 주요 지수 수집 지연: 수치가 없는 항목은 단정하지 말 것"
    news_text = "\n".join(
        f"- [{index + 1}] {item['title']}\n  요약: {item['summary']}\n  수집시각: {item['created_at']}"
        for index, item in enumerate(recent_news)
    ) or "- 최신 뉴스 입력이 부족하므로 확인되지 않은 사건·수치·발언을 만들지 말 것"
    edition_info = _resolve_report_edition(edition, now)
    time_slot_instruction = edition_info["instruction"]

    prompt = f"""
너는 Insight Now의 20년 경력 글로벌 시장 전략가이자 한국어 금융 편집자다.
오늘 작성 시간은 {now.strftime('%Y-%m-%d %H:%M')} (KST)이다.
이번 정시 회차는 **{edition_info['label']}**이다. 제목은 반드시 `{edition_info['title_prefix']}`로 시작한다.

[이전 분석 레포트]
제목: {previous_title}
본문:
{previous_context}

[검증된 주요 시장 수치]
{market_text}

[앱이 수집·한국어화한 최신 금융 뉴스]
{news_text}

[필수 편집 원칙]
1. 반드시 JSON 한 개만 반환한다. 마크다운 표는 금지하고 본문은 제목·문단·불릿만 사용한다.
2. 이전 분석과 비교하여 추세가 **지속**인지 **반전**인지 명확히 판정하되, 근거가 부족하면 관찰 단계라고 표현한다.
3. {time_slot_instruction}
4. 제공된 뉴스와 시장 수치에 없는 사건, 정책 발언, 실적 수치, 장중 움직임은 사실처럼 작성하지 않는다.
5. **시장 영향도 우선 원칙:** 금리·환율·물가·고용·지수·주요 업종·대형주 실적처럼 시장 방향과 직접 연결되는 입력을 먼저 분석한다. 개별 기업의 자금조달·시설투자·제품 발표가 시장 전반의 파급 근거를 갖지 않으면 ‘오늘의 메가 이벤트’나 핵심 테마로 과장하지 말고, 필요할 때만 ‘개별 이슈’로 짧게 구분한다.
6. 뉴스 입력이 시장 전체를 설명하기에 부족하면 거창한 원인을 만들지 말고 ‘확인 가능한 시장 전반 이슈가 제한적’이라고 명시하며, 제공된 지수·금리 수치와 이전 레포트의 변화만으로 신중하게 해석한다.
7. 독자가 확인할 시장 맥락과 리스크 요인을 설명하되 특정 종목의 매수·매도·손절·익절·목표가를 지시하거나 수익을 보장하지 않는다.
8. 모든 문장은 자연스러운 한국어로 작성하고 불필요한 영어 제목을 사용하지 않는다.

[반환 형식]
{{
  "title": "한글 제목",
  "preview": "핵심 요약 2~3문장",
  "content": "마크다운 본문"
}}

[본문 필수 구조]
1. ## 작성 시점 및 시장 컨디션: 작성 시각과 전반적 온도
2. ## 오늘의 메가 이벤트: 제공된 뉴스 중 시장 전반에 파급 가능한 이슈만 다루고, 해당 입력이 없으면 ‘확인된 메가 이벤트 제한적’이라고 명시
3. ## 연결성 분석: 이전 레포트 대비 지속·반전 판단과 근거
4. ## 핵심 테마 TOP 3: 각 테마의 관찰 포인트와 리스크
5. ## 주요 섹터·자산군 브리핑: 제공된 입력에서 확인되는 범위로만 정리하고, 시장 전체와 직접 관련 없는 개별 기업 뉴스는 별도 소항목으로 제한
6. ## 다음 확인 항목: 후속 뉴스·지표·공시에서 확인할 조건
7. ## 안내: 정보 제공 목적이며 특정 종목의 매수·매도·수익을 보장하지 않는다는 문장
"""
    report = _generate_with_gemini(prompt, diagnostics)
    if report is None:
        report = _generate_with_groq(prompt, diagnostics)
    if report is not None:
        diagnostics["provider"] = report.get("provider")
    else:
        _log(
            "모든 레포트 생성 경로가 실패했습니다"
            f" — gemini={diagnostics['errors'].get('gemini')}"
            f", groq={diagnostics['groq_status']}"
            f"{('(' + str(diagnostics['errors']['groq']) + ')') if diagnostics['errors'].get('groq') else ''}"
        )
    return report, diagnostics


def _hide_legacy_placeholder_reports(client: Client) -> int:
    """정교한 레포트가 생성된 뒤에만 과거 테스트성 공개 항목을 피드에서 숨깁니다."""
    try:
        result = (
            client.table("analysis_posts")
            .select("id,title")
            .eq("is_published", True)
            .ilike("title", f"{PLACEHOLDER_TITLE_PREFIX}%")
            .limit(20)
            .execute()
        )
        hidden = 0
        for item in result.data or []:
            client.table("analysis_posts").update({"is_published": False}).eq(
                "id", item["id"]
            ).execute()
            hidden += 1
        return hidden
    except Exception:
        return 0


def generate_and_upload_report(
    force: bool = False,
    min_interval_hours: int = 3,
    edition: str | None = None,
) -> dict[str, Any]:
    """재시도·모델 폴백·Groq 폴백으로 레포트를 생성·검증한 뒤 공개 발행합니다.

    `force=True`는 정해진 3회 발행이나 장애 복구에서 중복 시간 제한을 넘겨
    현재 회차를 생성할 때 사용합니다. 모델 실패는 공개 임시 콘텐츠가 아닌
    `deferred` 상태로 반환됩니다.
    """
    now = datetime.now(KST)
    try:
        client = _supabase_client()
        edition_info = _resolve_report_edition(edition, now)
        if _edition_report_exists(client, edition_info, now):
            return {
                "status": "skipped",
                "reason": "edition_already_published",
                "edition": edition_info["label"],
            }
        previous = _latest_quality_report(client)
        previous_time = _to_datetime(
            (previous or {}).get("created_at") or (previous or {}).get("published_at")
        )
        if (
            not force
            and previous_time
            and now - previous_time.astimezone(KST) < timedelta(hours=min_interval_hours)
        ):
            return {
                "status": "skipped",
                "reason": "recent_quality_report_exists",
                "latest_at": previous_time.isoformat(),
            }

        market = _market_snapshot()
        recent_news = _recent_korean_news(client)
        report, provider_diagnostics = _ai_report(
            previous, now, market, recent_news, edition=edition
        )
        if report is None:
            return {
                "status": "deferred",
                "reason": "all_report_providers_unavailable",
                "market_items": len(market),
                "news_items": len(recent_news),
                "gemini_models": provider_diagnostics.get("gemini_models", []),
                "gemini_error": provider_diagnostics.get("errors", {}).get("gemini"),
                "groq_status": provider_diagnostics.get("groq_status"),
                "groq_error": provider_diagnostics.get("errors", {}).get("groq"),
                "attempts": provider_diagnostics.get("attempts", [])[-12:],
            }
        title_prefix = edition_info["title_prefix"]
        if not report["title"].startswith(title_prefix):
            report["title"] = f"{title_prefix} {report['title']}"[:120]

        data = {
            "title": report["title"],
            "preview": report["preview"],
            "content": report["content"],
            "category": REPORT_CATEGORY,
            "is_published": True,
            "access_type": "free",
            "author_id": os.getenv("SYSTEM_AUTHOR_ID", DEFAULT_AUTHOR_ID),
            "published_at": datetime.now(timezone.utc).isoformat(),
        }
        inserted = client.table("analysis_posts").insert(data).execute()
        created = (inserted.data or [data])[0]
        hidden_placeholders = _hide_legacy_placeholder_reports(client)
        provider = str(report.get("provider") or "gemini")
        provider_family = provider.split(":", 1)[0]
        return {
            "status": "published",
            "id": created.get("id"),
            "title": data["title"],
            "quality": f"{provider_family}_continuity",
            "provider": provider,
            "model": report.get("model"),
            "edition": edition_info["label"],
            "market_items": len(market),
            "news_items": len(recent_news),
            "hidden_placeholder_reports": hidden_placeholders,
        }
    except Exception as exc:
        return {"status": "failed", "error_type": type(exc).__name__}


if __name__ == "__main__":
    force_from_env = os.getenv("FORCE_REPORT", "").strip().lower() in {"1", "true", "yes"}
    result = generate_and_upload_report(
        force=force_from_env,
        edition=os.getenv("REPORT_EDITION") or None,
    )
    print(json.dumps(result, ensure_ascii=False))
    if result.get("status") in {"failed", "deferred"}:
        raise SystemExit(1)
