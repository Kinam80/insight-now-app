"""정부·공공기관 경제 보고서 수집·정리·주석·포인트 열람(3P).

한 줄 요약
----------
KDI 월간 경제동향에서 **새 보고서 1건**을 받아 한국어 브리핑 + **투자자 관점 주석**을
붙여 `gov_stats`에 저장하고, 새 보고서는 **3P로 여는 글**로 발행합니다.

2026-12-11에 고친 실수 (자세한 기록: `docs/MISTAKES.md` 5-1)
------------------------------------------------------------
1. **중복 판정**: 예전에는 영문 원제목의 **마지막 토큰**을 한글 제목에서 찾았습니다
   (`KDI Monthly Economic Trends 2026. 12` → `12`). KDI 페이지 파싱이 흔들려 제목이
   `KDI Monthly Economic Trends`로 떨어지면 토큰이 `Trends`가 되어 **매번 새 행**이
   쌓였고(실측 50건), Render와 사무실 PC가 24시간마다 돌아 중복이 배로 늘었습니다.
   → 이제는 **발행 연·월(정규화 키)** 로 판정하고, DB에 `report_key` 컬럼이 있으면
   유니크 인덱스로 한 번 더 막습니다.
2. **본문 자기중첩**: 기존 카드 본문을 "원문 발췌"로 다시 넣어 브리핑을 재생성해
   출력이 자기 안에 반복됐습니다. → **과거 카드는 절대 다시 쓰지 않습니다.** 새 보고서만
   새 파이프라인으로 만듭니다(지시: "지금까지 것은 할 필요 없어. 새로 받을 것부터").
3. **모델 경로 불일치**: 이 파일만 옛 `google-genai` SDK를 썼습니다. → 브리핑은
   `app.services.gemini_api`(v1beta REST)로 통일하고, 주석은 Groq
   (`app.services.investor_commentary`, 70B 1순위)가 맡습니다.

포인트(3P)와 안전한 폴백
------------------------
- 가격은 `GOV_REPORT_POINT_COST`(기본 3P)입니다. 근거: 일일 브리핑 10P·하루 3회와
  비교해 정부 보고서는 **월 1회·정적 문서**이고 원문(KDI)이 무료 공개이므로,
  1P는 잠금 UX 비용보다 싸고 5P는 일일 브리핑의 절반이라 과합니다.
- 새 파이프라인으로 만든 보고서에만 `NEW_PIPELINE_MARKER`가 붙습니다. 과거 카드는
  표시가 없어 **계속 무료**입니다(과거 데이터 무손상).
- `gov_stats`에 `annotation`·`point_cost`·`report_key`·`published_date`·`source_url`
  컬럼이 아직 없어도(PGRST204) 500이 나지 않습니다. 컬럼 지원 여부를 확인해
  있는 것만 쓰고, 없으면 본문에 주석을 넣고 마커로 판정합니다.
  (`supabase_phase9_gov_reports.sql`을 실행하면 컬럼·유니크 인덱스가 켜집니다.)
"""

from __future__ import annotations

import html
import os
import re
import threading
import time
from datetime import datetime
from typing import Any, Iterable, Mapping

import requests
from bs4 import BeautifulSoup

from app.database import supabase_admin as supabase
from app.services import gemini_api, investor_commentary, points
from app.services.points import Account

KDI_MONTHLY_TRENDS_URL = "https://www.kdi.re.kr/eng/research/monTrends"
MYMEMORY_TRANSLATE_URL = "https://api.mymemory.translated.net/get"
GOOGLE_WEB_TRANSLATE_URL = "https://translate.google.com/m"
REQUEST_HEADERS = {
    "User-Agent": "InsightNow/1.0 (+https://insight-now-app.onrender.com)",
    "Accept-Language": "en-US,en;q=0.9",
}

GOV_TABLE = "gov_stats"
#: 새 파이프라인으로 만든 보고서 표식(마크다운에서는 보이지 않음).
#: 이 표식이 있는 보고서만 포인트(3P) 대상입니다 → 과거 카드는 계속 무료.
NEW_PIPELINE_MARKER = "<!-- insight-gov-brief:v2 -->"

POINT_COST_ENV = "GOV_REPORT_POINT_COST"
DEFAULT_POINT_COST = 3
MIN_POINT_COST = 0
MAX_POINT_COST = 100

UNLOCK_ACTION = "gov_report_unlock"
UNLOCK_REASON = "정부 보고서 열람"

TEASER_MAX_CHARS = 220

PREMIUM_ROLES = ("premium", "admin")

#: `gov_stats`의 선택 컬럼. 없으면 조용히 건너뜁니다(부분 마이그레이션 대비).
OPTIONAL_COLUMNS = ("annotation", "point_cost", "report_key", "published_date", "source_url")
_PROBE_TTL_SECONDS = 600.0
_probe_lock = threading.Lock()
_probe_state: dict[str, Any] = {"columns": None, "checked_at": 0.0}


# ---------------------------------------------------------------------------
# 공통 유틸
# ---------------------------------------------------------------------------


def _has_korean(text: str) -> bool:
    return bool(re.search(r"[가-힣]", text or ""))


def _translate_with_mymemory(text: str) -> str:
    """키가 없는 환경을 위한 짧은 문장 번역 보조 경로입니다."""
    try:
        response = requests.get(
            MYMEMORY_TRANSLATE_URL,
            params={"q": text, "langpair": "en|ko"},
            headers={"User-Agent": "InsightNow/1.0"},
            timeout=12,
        )
        payload = response.json()
        translated = html.unescape(
            str((payload.get("responseData") or {}).get("translatedText") or "")
        ).strip()
        return translated if response.status_code == 200 and _has_korean(translated) else ""
    except (requests.RequestException, ValueError, TypeError):
        return ""


def _translate_with_google_web(text: str) -> str:
    """MyMemory가 일시 제한될 경우 사용할 Google 모바일 번역 보조 경로입니다."""
    try:
        response = requests.get(
            GOOGLE_WEB_TRANSLATE_URL,
            params={"sl": "en", "tl": "ko", "q": text},
            headers={
                "User-Agent": "Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 Chrome/124.0 Mobile Safari/537.36",
                "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.7",
            },
            timeout=12,
        )
        node = BeautifulSoup(response.text, "html.parser").select_one(
            "div.result-container"
        )
        translated = node.get_text(" ", strip=True) if node else ""
        return translated if response.status_code == 200 and _has_korean(translated) else ""
    except requests.RequestException:
        return ""


def _chunks(text: str, limit: int = 1400) -> list[str]:
    """무료 번역 보조 경로의 URL 길이를 넘지 않도록 문장 단위로 나눕니다."""
    normalized = re.sub(r"\s+", " ", text).strip()
    if len(normalized) <= limit:
        return [normalized] if normalized else []

    pieces = re.split(r"(?<=[.!?])\s+", normalized)
    result: list[str] = []
    current = ""
    for piece in pieces:
        if len(piece) > limit:
            if current:
                result.append(current)
                current = ""
            result.extend(piece[i : i + limit] for i in range(0, len(piece), limit))
        elif len(current) + len(piece) + 1 <= limit:
            current = f"{current} {piece}".strip()
        else:
            if current:
                result.append(current)
            current = piece
    if current:
        result.append(current)
    return result


# ---------------------------------------------------------------------------
# 발행 연·월 정규화 키 (중복 판정의 단일 기준)
# ---------------------------------------------------------------------------

_EN_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}


def issue_key(title: str, published_date: str = "") -> str | None:
    """보고서의 발행 연·월을 `YYYY-MM`으로 돌려줍니다(중복 판정 키).

    파싱 결과의 특정 토큰에 의존하지 않으므로, KDI 페이지 구조가 바뀌어 제목 형식이
    흔들려도 같은 호(號)는 같은 키가 됩니다.

    >>> issue_key("KDI Monthly Economic Trends 2026. 12")
    '2026-12'
    >>> issue_key("[KDI 경제 정밀분석] KDI 월간 경제동향 2026년 12월")
    '2026-12'
    >>> issue_key("KDI Monthly Economic Trends", "December 12, 2026")
    '2026-12'
    """
    text = f"{title or ''} {published_date or ''}"
    for pattern in (r"(\d{4})\s*\.\s*(\d{1,2})", r"(\d{4})\s*년\s*(\d{1,2})\s*월"):
        match = re.search(pattern, text)
        if match:
            year, month = int(match.group(1)), int(match.group(2))
            if 1 <= month <= 12:
                return f"{year}-{month:02d}"
    month_match = re.search(
        r"(January|February|March|April|May|June|July|August|September|October|November|December)"
        r"\s+\d{1,2},?\s+(\d{4})",
        text,
        flags=re.IGNORECASE,
    )
    if month_match:
        month = _EN_MONTHS[month_match.group(1).lower()]
        return f"{int(month_match.group(2))}-{month:02d}"
    return None


def _normalize_title(text: str) -> str:
    return re.sub(r"[^0-9a-z가-힣]", "", (text or "").lower())


def _korean_display_title(report: Mapping[str, str]) -> str:
    key = issue_key(report.get("title", ""), report.get("published_date", ""))
    if key:
        year, month = key.split("-")
        return f"[KDI 경제 정밀분석] KDI 월간 경제동향 {year}년 {int(month)}월"
    return "[KDI 경제 정밀분석] KDI 월간 경제동향"


# ---------------------------------------------------------------------------
# 컬럼 지원 여부 (부분 마이그레이션 방어)
# ---------------------------------------------------------------------------


def reset_column_probe() -> None:
    """컬럼 지원 여부 캐시를 버립니다(테스트·SQL 적용 직후)."""
    with _probe_lock:
        _probe_state["columns"] = None
        _probe_state["checked_at"] = 0.0


def supported_columns(client: Any = None, *, force: bool = False) -> set[str]:
    """`gov_stats`에 실제로 있는 선택 컬럼 집합(10분 캐시)."""
    now = time.monotonic()
    with _probe_lock:
        cached = _probe_state["columns"]
        checked_at = float(_probe_state["checked_at"] or 0.0)
        if not force and cached is not None and now - checked_at < _PROBE_TTL_SECONDS:
            return set(cached)

    table = client or supabase
    found: set[str] = set()
    for column in OPTIONAL_COLUMNS:
        try:
            table.table(GOV_TABLE).select(column).limit(1).execute()
            found.add(column)
        except Exception:  # noqa: BLE001 - 컬럼 없음(PGRST204)·일시 오류 모두 "없음"으로 봅니다.
            continue

    with _probe_lock:
        _probe_state["columns"] = set(found)
        _probe_state["checked_at"] = now
    return found


# ---------------------------------------------------------------------------
# 본문 생성
# ---------------------------------------------------------------------------


def _fallback_korean_brief(title: str, published_date: str, summary: str) -> str:
    """LLM 키가 없어도 원문 범위 안에서 한국어 핵심 브리핑을 제공합니다."""
    translated_parts: list[str] = []
    for chunk in _chunks(summary)[:3]:
        translated = _translate_with_mymemory(chunk) or _translate_with_google_web(chunk)
        translated_parts.append(translated or chunk)

    translated_summary = "\n\n".join(translated_parts).strip()
    return f"""### 한 줄 핵심 진단
KDI 월간 경제동향의 최신 공식 진단을 한국어로 정리했습니다.

### 공식 보고서 핵심 내용
{translated_summary}

### 유의할 점
이 브리핑은 KDI 공식 보고서 발췌문을 번역·정리한 정보이며, 특정 투자 판단이나 매매를 권유하지 않습니다."""


def _gemini_korean_brief(title: str, published_date: str, summary: str) -> str:
    """브리핑 본문 — 일일 레포트와 같은 `gemini_api`(v1beta REST) 경로를 씁니다.

    예전에는 이 파일만 `google-genai` SDK를 썼습니다. 2026-12-08에 SDK 호출이
    Render에서 400을 내 v1beta REST로 바꿨는데 정부 보고서만 옛 경로에 남아,
    실패하면 MyMemory 번역 폴백으로 품질이 들쭉날쭉했습니다(docs/report-briefing.md).
    """
    env_name, api_key = gemini_api.api_key()
    if not api_key:
        return _fallback_korean_brief(title, published_date, summary)

    prompt = f"""
다음은 한국개발연구원(KDI)의 공식 월간 경제동향 보고서 발췌문입니다.
발췌문 밖의 사실을 추가하지 말고, 한국어로 읽기 쉬운 경제 정밀분석 브리핑을 작성하세요.
투자 권유는 하지 마세요. 표·코드블록·이모지는 쓰지 마세요.

보고서: {title}
발행일: {published_date}
발췌문: {summary}

마크다운 형식으로 다음만 작성하세요.
### 한 줄 핵심 진단
### 주요 실물경제·수출·소비·물가·금융 포인트 3~5개
### 불확실성 또는 유의할 위험 요인
""".strip()

    model = os.getenv("GEMINI_GOV_MODEL", "gemini-flash-latest")
    for endpoint in gemini_api.endpoint_plan(api_key):
        try:
            text = gemini_api.generate_text(
                prompt,
                api_key=api_key,
                model=model,
                endpoint=endpoint,
                timeout=float(os.getenv("GEMINI_GOV_TIMEOUT_SECONDS") or 60.0),
                temperature=0.2,
                # 본문은 JSON이 아니라 마크다운 텍스트입니다.
                response_mime_type=None,
            )
        except gemini_api.GeminiError as exc:
            print(f"⚠️ 정부 보고서 Gemini 실패({endpoint}, {env_name}): {exc.note}")
            continue
        except Exception as exc:  # noqa: BLE001 - 브리핑은 다른 경로로 계속합니다.
            print(f"⚠️ 정부 보고서 Gemini 실패: {type(exc).__name__}")
            continue
        if _has_korean(text):
            return text.strip()
    return _fallback_korean_brief(title, published_date, summary)


def _build_content(
    report: Mapping[str, str], brief: str, annotation: str = ""
) -> str:
    """보고서 카드 본문. 새 파이프라인 표식은 맨 끝에 둡니다(화면에 안 보임)."""
    annotation_block = ""
    if annotation.strip():
        section = annotation.strip()
        if not section.startswith("##"):
            section = f"{investor_commentary.ANNOTATION_HEADING}\n{section}"
        annotation_block = f"\n{section}\n"
    return f"""# KDI 월간 경제동향

**발행일:** {report['published_date']}

## 핵심 경제 브리핑

{brief}
{annotation_block}
---

원문: [KDI Monthly Economic Trends]({KDI_MONTHLY_TRENDS_URL})

{NEW_PIPELINE_MARKER}
"""


def fetch_latest_kdi_report() -> dict[str, str]:
    """KDI 공식 월간 경제동향 페이지에서 최신 제목·발행일·요약을 추출합니다."""
    response = requests.get(KDI_MONTHLY_TRENDS_URL, headers=REQUEST_HEADERS, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    text = soup.get_text("\n", strip=True)

    title_match = re.search(r"KDI Monthly Economic Trends\s+\d{4}\.\s*\d{1,2}", text)
    title = title_match.group(0) if title_match else "KDI Monthly Economic Trends"

    date_match = re.search(
        r"(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}",
        text,
    )
    published_date = date_match.group(0) if date_match else datetime.now().strftime("%Y-%m-%d")

    summary_match = re.search(r"Summary\s+open\s+(.*?)\s+Contents\s+open", text, flags=re.DOTALL)
    raw_summary = summary_match.group(1) if summary_match else text[:2500]
    summary = re.sub(r"\s+", " ", raw_summary).strip()[:3000]
    if not summary:
        raise ValueError("KDI 보고서 요약을 추출하지 못했습니다.")

    return {"title": title, "published_date": published_date, "summary": summary}


# ---------------------------------------------------------------------------
# 중복 판정
# ---------------------------------------------------------------------------


def _row_issue_key(row: Mapping[str, Any]) -> str | None:
    stored = str(row.get("report_key") or "").strip()
    if stored:
        return stored
    return issue_key(str(row.get("title") or ""), str(row.get("published_date") or ""))


def _is_same_report(row: Mapping[str, Any], report: Mapping[str, str], key: str | None) -> bool:
    """이미 저장된 카드가 같은 호(號)인지 판정합니다.

    1순위: 발행 연·월 키(`report_key` 컬럼 또는 제목에서 계산)
    2순위: 정규화 제목 포함 관계(제목에 연·월이 없어 키를 못 만든 경우의 보조 판정)
    """
    if key:
        row_key = _row_issue_key(row)
        if row_key:
            return row_key == key
    existing = _normalize_title(str(row.get("title") or ""))
    incoming = _normalize_title(str(report.get("title") or ""))
    if not existing or not incoming:
        return False
    return incoming.endswith(existing) or existing.endswith(incoming)


def _find_existing(report: Mapping[str, str], key: str | None) -> dict[str, Any] | None:
    """같은 호의 기존 카드를 찾습니다(최근 60건만 확인).

    본문(content)까지 읽으면 60KB가 넘으므로 판정에 쓰는 컬럼만 조회합니다.
    선택 컬럼이 아직 없는 DB에서는 그 컬럼 없이 한 번 더 시도합니다.
    """
    fields = "id,title,created_at,report_key,published_date"
    try:
        response = (
            supabase.table(GOV_TABLE)
            .select(fields)
            .order("created_at", desc=True)
            .limit(60)
            .execute()
        )
    except Exception:  # noqa: BLE001 - 선택 컬럼·created_at 미적용(구 스키마)
        response = (
            supabase.table(GOV_TABLE)
            .select("id,title,created_at")
            .order("created_at", desc=True)
            .limit(60)
            .execute()
        )
    for row in response.data or []:
        if _is_same_report(row, report, key):
            return row
    return None


# ---------------------------------------------------------------------------
# 수집·발행
# ---------------------------------------------------------------------------


def point_cost(env: Mapping[str, str] | None = None) -> int:
    """정부 보고서 1건을 여는 포인트(기본 3P, 환경변수로 조정)."""
    values = os.environ if env is None else env
    raw = str(values.get(POINT_COST_ENV) or "").strip()
    if not raw:
        return DEFAULT_POINT_COST
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_POINT_COST
    return max(MIN_POINT_COST, min(MAX_POINT_COST, value))


def refresh_government_reports() -> dict[str, Any]:
    """최신 보고서 1건을 중복 없이 저장합니다(과거 카드는 건드리지 않음).

    `status` 값
    - `created`: 새 보고서를 저장했습니다.
    - `up_to_date`: 같은 호가 이미 있어 아무것도 하지 않았습니다.
    """
    report = fetch_latest_kdi_report()
    key = issue_key(report.get("title", ""), report.get("published_date", ""))
    display_title = _korean_display_title(report)

    existing = _find_existing(report, key)
    if existing is not None:
        return {
            "status": "up_to_date",
            "title": str(existing.get("title") or display_title),
            "report_key": key,
            "existing_id": existing.get("id"),
            "changed_past": False,
        }

    brief = _gemini_korean_brief(
        report["title"], report["published_date"], report["summary"]
    )
    annotation = investor_commentary.annotate(
        display_title, report["published_date"], brief
    )
    content = _build_content(report, brief, str(annotation.get("text") or ""))

    payload: dict[str, Any] = {"title": display_title, "content": content}
    columns = supported_columns()
    if "annotation" in columns and annotation.get("text"):
        payload["annotation"] = annotation.get("text")
    if "point_cost" in columns:
        payload["point_cost"] = point_cost()
    if "report_key" in columns and key:
        payload["report_key"] = key
    if "published_date" in columns:
        payload["published_date"] = report["published_date"]
    if "source_url" in columns:
        payload["source_url"] = KDI_MONTHLY_TRENDS_URL

    try:
        response = supabase.table(GOV_TABLE).insert(payload).execute()
    except Exception as exc:  # noqa: BLE001
        message = str(exc).lower()
        if "23505" in message or "duplicate key" in message:
            # report_key 유니크 인덱스가 두 서버의 동시 저장을 막았습니다(정상 동작).
            return {
                "status": "up_to_date",
                "title": display_title,
                "report_key": key,
                "skipped_reason": "duplicate_key",
                "changed_past": False,
            }
        raise

    return {
        "status": "created",
        "title": display_title,
        "report_key": key,
        "point_cost": report_point_cost(payload),
        "annotation": investor_commentary.summary(annotation),
        "columns": sorted(columns),
        "data": getattr(response, "data", None),
    }


def refresh_existing_korean_gov_reports(limit: int = 10) -> int:
    """(폐지) 과거 카드 재번역 경로 — 이제 아무것도 하지 않습니다.

    이 함수는 기존 카드 본문을 "원문 발췌"로 다시 넣어 브리핑을 재생성했고,
    그 결과 출력이 자기 안에 반복되는 깨진 카드가 생겼습니다(2026-12-11 확인).
    기태님 지시에 따라 **과거 데이터는 손대지 않고**, 새 보고서만 새 파이프라인으로
    만듭니다. 호출부(main.py)도 이 함수를 더 이상 부르지 않습니다.
    """
    return 0


# ---------------------------------------------------------------------------
# 포인트 열람(3P)
# ---------------------------------------------------------------------------


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def report_point_cost(row: Mapping[str, Any] | None) -> int:
    """이 보고서를 여는 데 필요한 포인트(0이면 무료)."""
    if not row:
        return 0
    raw = row.get("point_cost")
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = -1
    if value >= 0:
        return min(MAX_POINT_COST, value)
    return point_cost() if is_paid_report(row) else 0


def is_paid_report(row: Mapping[str, Any] | None) -> bool:
    """새 파이프라인으로 만든 보고서인지(= 포인트 열람 대상인지)."""
    if not row:
        return False
    raw = row.get("point_cost")
    try:
        if int(raw) >= 0:
            return int(raw) > 0
    except (TypeError, ValueError):
        pass
    if _text(row.get("annotation")):
        return True
    return NEW_PIPELINE_MARKER in str(row.get("content") or "")


def _is_premium(account: Account | None) -> bool:
    if account is None:
        return False
    return _text(getattr(account, "role", "")).lower() in PREMIUM_ROLES


def unlock_key(account_key: str, report_id: str) -> str:
    return f"{UNLOCK_ACTION}:{account_key}:{report_id}"


def unlocked_report_ids(account: Account | None) -> set[str]:
    """이 계정이 포인트로 연 정부 보고서 id 집합(원장 1회 조회)."""
    if account is None:
        return set()
    prefix = f"{UNLOCK_ACTION}:{account.key}:"
    keys: Iterable[str]
    if points.storage_mode() == points.MODE_LEDGER:
        columns = (
            "dedupe_key,status" if points.ledger_features()["entry_status"] else "dedupe_key"
        )
        try:
            rows = (
                supabase.table(points.LEDGER_TABLE)
                .select(columns)
                .eq("account_key", account.key)
                .eq("action", UNLOCK_ACTION)
                .execute()
                .data
                or []
            )
            keys = {
                _text(row.get("dedupe_key"))
                for row in rows
                if _text(row.get("status") or points.ENTRY_POSTED) == points.ENTRY_POSTED
            }
        except Exception:  # noqa: BLE001 - 원장 미적용·일시 오류는 "미열람"으로 봅니다.
            keys = set()
    else:
        keys = set()
        try:
            for row in points._legacy_rewards(account.nickname):  # noqa: SLF001
                key = _text(row.get("dedupe_key"))
                if key.startswith(prefix):
                    keys.add(key)
        except Exception:  # noqa: BLE001
            keys = set()

    result: set[str] = set()
    for key in keys:
        if key.startswith(prefix):
            report_id = key[len(prefix) :]
            if report_id:
                result.add(report_id)
    return result


_SUMMARY_HEADINGS = (
    "## 핵심 경제 브리핑",
    "### 공식 보고서 핵심 내용",
    "### 한 줄 핵심 진단",
)


def teaser(row: Mapping[str, Any] | None) -> str:
    """잠긴 카드에서 보여 줄 맛보기(핵심 요약 첫 줄들)."""
    content = str((row or {}).get("content") or "")
    if not content:
        return ""
    lines = content.splitlines()
    picked: list[str] = []
    started = False
    for line in lines:
        stripped = line.strip()
        if not started:
            if any(stripped.startswith(heading) for heading in _SUMMARY_HEADINGS):
                started = True
            continue
        if not stripped:
            if picked:
                break
            continue
        if stripped.startswith("#"):
            break
        picked.append(re.sub(r"^[-*•]\s*", "", stripped))
        if len(picked) >= 3:
            break
    text = " ".join(picked).strip() or re.sub(r"\s+", " ", content).strip()[:TEASER_MAX_CHARS]
    if len(text) > TEASER_MAX_CHARS:
        text = text[: TEASER_MAX_CHARS - 1].rstrip() + "…"
    return text


def public_report(
    row: Mapping[str, Any],
    account: Account | None = None,
    unlocked: set[str] | None = None,
) -> dict[str, Any]:
    """목록·상세 공통 응답. 잠긴 보고서는 본문을 내보내지 않습니다."""
    report_id = _text(row.get("id"))
    paid = is_paid_report(row)
    cost = report_point_cost(row) if paid else 0
    is_unlocked = True
    unlocked_by: str | None = "free"
    if paid:
        if _is_premium(account):
            unlocked_by = "premium"
        elif account is not None:
            ids = unlocked if unlocked is not None else unlocked_report_ids(account)
            if report_id in ids:
                unlocked_by = "points"
            else:
                is_unlocked, unlocked_by = False, None
        else:
            is_unlocked, unlocked_by = False, None

    payload: dict[str, Any] = {
        "id": row.get("id"),
        "title": row.get("title"),
        "created_at": row.get("created_at"),
        "published_date": row.get("published_date") or None,
        "source_url": row.get("source_url") or KDI_MONTHLY_TRENDS_URL,
        "access_type": "points" if paid else "free",
        "point_cost": cost,
        "is_locked": not is_unlocked,
        "is_unlocked": is_unlocked,
        "unlocked_by": unlocked_by,
        "has_annotation": bool(_text(row.get("annotation"))) or investor_commentary.ANNOTATION_HEADING in str(row.get("content") or ""),
    }
    if is_unlocked:
        payload["content"] = row.get("content")
    else:
        payload["teaser"] = teaser(row)
        payload["message"] = f"리워드 {cost}P로 열람할 수 있는 보고서입니다."
    return payload


def list_reports(limit: int = 20, account: Account | None = None) -> dict[str, Any]:
    """정부 보고서 목록(최신순). 열람 권한을 함께 계산합니다."""
    bounded = min(max(int(limit), 1), 50)
    response = (
        supabase.table(GOV_TABLE)
        .select("*")
        .order("created_at", desc=True)
        .limit(bounded)
        .execute()
    )
    rows = list(response.data or [])
    unlocked = unlocked_report_ids(account)
    return {
        "status": "success",
        "reports": [public_report(row, account, unlocked) for row in rows],
        "point_cost": point_cost(),
    }


def _load_report(report_id: str) -> dict[str, Any]:
    response = supabase.table(GOV_TABLE).select("*").eq("id", report_id).limit(1).execute()
    rows = list(response.data or [])
    if not rows:
        raise LookupError("report_not_found")
    return rows[0]


def unlock_report(account: Account, report_id: str) -> dict[str, Any]:
    """포인트로 정부 보고서를 엽니다(이미 열었으면 차감 없이 통과).

    반환: `{"status", "charged", "balance", "report"}`
    잔액 부족은 `points.InsufficientPoints`를 그대로 올려 라우터가 402로 바꿉니다.
    """
    row = _load_report(report_id)
    paid = is_paid_report(row)
    cost = report_point_cost(row) if paid else 0

    if not paid or cost <= 0:
        return {
            "status": "free",
            "charged": 0,
            "balance": points.balance(account),
            "report": public_report(row, account, set()),
        }

    if _is_premium(account):
        return {
            "status": "premium",
            "charged": 0,
            "balance": points.balance(account),
            "report": public_report(row, account, set()),
        }

    if report_id in unlocked_report_ids(account):
        return {
            "status": "already_unlocked",
            "charged": 0,
            "balance": points.balance(account),
            "report": public_report(row, account, {report_id}),
        }

    outcome = points.append_points(
        account,
        -cost,
        UNLOCK_ACTION,
        reason=f"{UNLOCK_REASON}: {_text(row.get('title'))[:40]}",
        dedupe_key=unlock_key(account.key, report_id),
        min_balance=0,
        metadata={"report_id": report_id, "point_cost": cost},
    )
    return {
        "status": "unlocked",
        "charged": cost,
        "balance": outcome.balance,
        "report": public_report(row, account, {report_id}),
    }


def paywall_summary() -> dict[str, Any]:
    """`/api/automation/status`에 실을 포인트 정책 요약(비밀값 없음)."""
    return {
        "point_cost": point_cost(),
        "paid_marker": NEW_PIPELINE_MARKER,
        "columns": sorted(supported_columns()),
        "annotation": {
            "provider": "groq",
            "models": investor_commentary.model_chain(),
            "key_present": bool(investor_commentary.api_key()),
        },
    }
