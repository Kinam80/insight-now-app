import html
import json
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import feedparser
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

from app.database import supabase_admin as supabase
from app.services import gemini_api
from app.services.news_dedup import (
    StoryIndex,
    canonical_url,
    normalize_title,
    title_key as build_title_key,
)

load_dotenv()

MYMEMORY_TRANSLATE_URL = "https://api.mymemory.translated.net/get"
GOOGLE_WEB_TRANSLATE_URL = "https://translate.google.com/m"

YAHOO_SEARCH_URLS = (
    "https://query1.finance.yahoo.com/v1/finance/search",
    "https://query2.finance.yahoo.com/v1/finance/search",
)
# 구글 뉴스 RSS(무료·키 불필요)를 1차 수집원으로 사용합니다. 한국어 독자를 위해
# 국내외 금융 기사를 한국어 질의로 받아오고, 결과가 부족할 때만 Yahoo 검색을 보강합니다.
GOOGLE_NEWS_RSS_URL = "https://news.google.com/rss/search"
GOOGLE_NEWS_LOCALE = {"hl": "ko", "gl": "KR", "ceid": "KR:ko"}
# Yahoo 검색 API는 자유 문장 질의를 해석하지 못하고 티커·지수 이름만 뉴스로 연결합니다.
# 그래서 Yahoo 보강 질의는 반드시 종목·지수 기호를 사용합니다.
CATEGORY_SOURCES: dict[str, dict[str, Any]] = {
    "us_market": {
        "google_news_query": "미국 증시",
        "yahoo_queries": ("^GSPC",),
    },
    "bond_rate": {
        "google_news_query": "미국 국채 금리",
        "yahoo_queries": ("^TNX",),
    },
    "fx_rate": {
        "google_news_query": "원달러 환율",
        "yahoo_queries": ("USD/KRW", "DX-Y.NYB"),
    },
    "kr_market": {
        "google_news_query": "코스피",
        "yahoo_queries": ("^KS11",),
    },
}
GOOGLE_NEWS_RECENCY = "when:2d"
MAX_ITEMS_PER_QUERY = 8
# 한 번의 수집에서 카테고리별로 저장할 최대 기사 수(번역 비용·실행 시간을 제한합니다).
MAX_ITEMS_PER_CATEGORY = 6
MAX_ARTICLE_AGE_DAYS = 3
# 화면·레포트에 쓰이지 않는 오래된 기사는 저장소에 계속 쌓이므로 30일이 지나면 정리합니다.
NEWS_RETENTION_DAYS = 30
# 시장 전반·상장기업·핵심 산업에 직접 관련되지 않은 Yahoo 제휴 보도자료는 앱에 저장하지 않습니다.
MARKET_RELEVANCE_KEYWORDS = (
    "stock", "stocks", "shares", "equity", "earnings", "revenue", "profit", "guidance",
    "dividend", "buyback", "merger", "acquisition", "ipo", "rating", "price target",
    "market", "index", "nasdaq", "s&p", "dow", "fed", "federal reserve", "interest rate",
    "treasury", "bond", "yield", "inflation", "employment", "payroll", "gdp", "cpi",
    "currency", "dollar", "won", "forex", "exchange rate", "oil", "gold", "etf",
    "semiconductor", "chip", "banking", "finance", "tariff", "trade", "korea", "kospi",
)
# 한국어 제목에는 영어 키워드가 없으므로 별도 목록으로 시장 맥락을 판별합니다.
KOREAN_MARKET_RELEVANCE_KEYWORDS = (
    "증시", "주가", "코스피", "코스닥", "지수", "환율", "원달러", "원·달러", "달러",
    "원화", "금리", "국채", "채권", "연준", "인플레이션", "물가", "고용", "실적",
    "배당", "반도체", "수출", "증권", "공매도", "외국인", "매수", "매도", "자산",
    "금융", "은행", "관세", "투자자",
)
SPECULATIVE_OR_IRRELEVANT_PATTERNS = (
    "lunar eclipse", "blood moon", "community impact", "congratulates", "form 8.3",
    "form-8.3", "form 8.5", "form-8.5", "appointment of", "appointed as",
    "체감 효과", "무료 상담", "신청하세요",
)
PRESS_RELEASE_PUBLISHERS = ("globenewswire", "pr newswire", "business wire")
REQUEST_HEADERS = {
    # Yahoo의 공개 검색 API는 서버성 커스텀 UA를 간헐적으로 차단하므로 표준 브라우저 형식을 사용합니다.
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}


# 기사 요약은 짧습니다. 브리핑과 같은 REST 경로를 쓰되 응답 길이·시간만 줄입니다.
NEWS_GEMINI_MODELS = ("gemini-2.5-flash", "gemini-flash-latest", "gemini-2.5-flash-lite")
NEWS_GEMINI_TIMEOUT_SEC = 20.0


def _gemini_news_brief(prompt: str) -> str:
    """Gemini로 한국어 요약을 만듭니다. 실패하면 빈 문자열(호출자가 폴백).

    예전에는 `google-genai` SDK를 썼는데, 2026-12-08 Render에서 새 키(AQ.A…)로
    브리핑 호출이 400·404가 나며 뉴스 한국어화도 같이 멈췄습니다. 브리핑과 같은
    `gemini_api`(v1beta REST·키 형식별 주소·404 모델 건너뛰기)를 씁니다.
    """
    _, api_key = gemini_api.api_key()
    if not api_key:
        return ""
    preferred = (os.getenv("GEMINI_NEWS_MODEL") or "").strip()
    models = [name for name in [preferred, *NEWS_GEMINI_MODELS] if name]
    seen: list[str] = []
    for model in models:
        if model in seen:
            continue
        seen.append(model)
        for endpoint in gemini_api.endpoint_plan(api_key):
            if gemini_api.model_disabled(endpoint, model):
                continue
            try:
                return gemini_api.generate_text(
                    prompt,
                    api_key=api_key,
                    model=model,
                    endpoint=endpoint,
                    timeout=NEWS_GEMINI_TIMEOUT_SEC,
                    temperature=0.2,
                    max_output_tokens=512,
                )
            except gemini_api.GeminiError as exc:
                if exc.code == 404:
                    gemini_api.disable_model(endpoint, model)
            except Exception:  # noqa: BLE001 - 요약 실패가 수집을 막지 않습니다.
                continue
    return ""


def _is_market_relevant_news(entry: dict[str, Any]) -> bool:
    """수집 결과 중 투자·시장 맥락이 약한 홍보성·생활성 기사를 자동 제외합니다."""
    title = str(entry.get("title") or "").strip().lower()
    publisher = str(entry.get("publisher") or "").strip().lower()
    related_tickers = [ticker for ticker in entry.get("relatedTickers", []) if ticker]
    if not title or any(pattern in title for pattern in SPECULATIVE_OR_IRRELEVANT_PATTERNS):
        return False
    has_market_keyword = any(
        keyword in title
        for keyword in (*MARKET_RELEVANCE_KEYWORDS, *KOREAN_MARKET_RELEVANCE_KEYWORDS)
    )
    has_listed_market_signal = bool(related_tickers) and any(
        keyword in title
        for keyword in ("earnings", "revenue", "profit", "dividend", "shares", "stock", "rating", "target", "merger", "acquisition", "guidance", "price")
    )
    # 보도자료 배포사는 시장 신호가 명확한 경우에만 수용해 무관한 홍보 기사를 막습니다.
    if any(source in publisher for source in PRESS_RELEASE_PUBLISHERS):
        return has_market_keyword or has_listed_market_signal
    return has_market_keyword or has_listed_market_signal


def _with_subject_particle(name: str) -> str:
    """매체명 뒤에 받침에 맞는 주격 조사를 붙입니다(예: 연합뉴스가, 글로벌이코노믹이)."""
    cleaned = name.strip()
    if not cleaned:
        return cleaned
    last = cleaned[-1]
    if "가" <= last <= "힣":
        has_final_consonant = (ord(last) - ord("가")) % 28 != 0
        return f"{cleaned}{'이' if has_final_consonant else '가'}"
    return f"{cleaned}가"


def _fallback_summary(title: str, publisher: str, tickers: list[str]) -> dict[str, Any]:
    ticker_text = f" 관련 종목: {', '.join(tickers[:4])}." if tickers else ""
    return {
        "headline": title,
        "summary": f"{_with_subject_particle(publisher)} 전한 금융 뉴스입니다. {title}{ticker_text}",
        "importance": 3,
    }


def _mymemory_korean_brief(
    title: str, publisher: str, tickers: list[str], fallback: dict[str, Any]
) -> dict[str, Any]:
    """별도 키가 없는 환경을 위한 제목 번역 보조 경로입니다.

    원문에 없는 정보를 덧붙이지 않고, 제목을 한국어로 옮긴 뒤 출처·관련 티커만 안내합니다.
    """
    if re.search(r"[가-힣]", title):
        return fallback
    try:
        response = requests.get(
            MYMEMORY_TRANSLATE_URL,
            params={"q": title, "langpair": "en|ko"},
            headers={"User-Agent": "InsightNow/1.0"},
            timeout=12,
        )
        payload = response.json()
        translated = html.unescape(
            str((payload.get("responseData") or {}).get("translatedText") or "")
        ).strip()
        if response.status_code != 200 or not translated or not re.search(r"[가-힣]", translated):
            return fallback
        ticker_text = f" 관련 종목: {', '.join(tickers[:4])}." if tickers else ""
        return {
            "headline": translated[:120],
            "summary": f"{_with_subject_particle(publisher)} 전한 금융 뉴스입니다. 원문 제목을 한국어로 옮겼습니다.{ticker_text}",
            "importance": 3,
        }
    except (requests.RequestException, ValueError, TypeError):
        return fallback


def _google_web_korean_brief(
    title: str, publisher: str, tickers: list[str], fallback: dict[str, Any]
) -> dict[str, Any]:
    """Google 모바일 번역 페이지를 사용하는 최종 보조 번역 경로입니다."""
    try:
        response = requests.get(
            GOOGLE_WEB_TRANSLATE_URL,
            params={"sl": "en", "tl": "ko", "q": title},
            headers={
                "User-Agent": "Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 Chrome/124.0 Mobile Safari/537.36",
                "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.7",
            },
            timeout=12,
        )
        soup = BeautifulSoup(response.text, "html.parser")
        result_node = soup.select_one("div.result-container")
        translated = result_node.get_text(" ", strip=True) if result_node else ""
        if response.status_code != 200 or not translated or not re.search(r"[가-힣]", translated):
            return fallback
        ticker_text = f" 관련 종목: {', '.join(tickers[:4])}." if tickers else ""
        return {
            "headline": translated[:120],
            "summary": f"{_with_subject_particle(publisher)} 전한 금융 뉴스입니다. 원문 제목을 한국어로 옮겼습니다.{ticker_text}",
            "importance": 3,
        }
    except (requests.RequestException, TypeError):
        return fallback


def _parse_korean_brief(raw_text: str, fallback: dict[str, Any]) -> dict[str, Any]:
    try:
        data = json.loads(raw_text.strip().replace("```json", "").replace("```", "").strip())
        headline = str(data.get("headline", "")).strip()
        summary = str(data.get("summary", "")).strip()
        importance = int(data.get("importance", 3))
        if not headline or not summary:
            return fallback
        return {
            "headline": headline[:120],
            "summary": summary[:600],
            "importance": max(1, min(5, importance)),
        }
    except (TypeError, ValueError, json.JSONDecodeError):
        return fallback


def summarize_news(title: str, publisher: str, tickers: list[str]) -> dict[str, Any]:
    """Yahoo 금융 뉴스 메타데이터를 Gemini 우선으로 한국어 브리핑합니다."""
    fallback = _fallback_summary(title, publisher, tickers)
    related_tickers = ", ".join(tickers[:6]) if tickers else "없음"
    prompt = f"""
당신은 한국어 금융 뉴스 편집자입니다. 아래 Yahoo Finance 뉴스 메타데이터만 근거로
한국 독자가 읽기 쉬운 금융 헤드라인과 요약을 작성하세요.
기사에 없는 사실, 숫자, 전망을 만들지 말고 투자 매수·매도 권유도 하지 마세요.

원문 제목: {title}
매체: {publisher}
관련 티커: {related_tickers}

다음 JSON만 반환하세요.
{{
  "headline": "원문 의미를 유지한 45자 이내의 자연스러운 한국어 금융 헤드라인",
  "summary": "한국어 2문장 이내의 읽기 쉬운 요약. 제목의 핵심과 시장에서 주목할 맥락을 사실 범위에서 설명",
  "importance": 1에서 5 사이의 정수
}}
""".strip()

    try:
        brief_text = _gemini_news_brief(prompt)
        if brief_text:
            result = _parse_korean_brief(brief_text, fallback)
            if result != fallback:
                return result
    except Exception as exc:  # noqa: BLE001 - 요약 실패는 아래 무료 번역 폴백으로 넘깁니다.
        print(f"⚠️ Gemini 뉴스 요약 실패: {type(exc).__name__}")

    translated_fallback = _mymemory_korean_brief(title, publisher, tickers, fallback)
    if translated_fallback != fallback:
        return translated_fallback

    translated_fallback = _google_web_korean_brief(title, publisher, tickers, fallback)
    if translated_fallback != fallback:
        return translated_fallback

    print("⚠️ 한국어 요약 서비스를 사용할 수 없어 원문 제목 기반으로 저장합니다.")
    return fallback


def _fetch_yahoo_news(query: str) -> list[dict[str, Any]]:
    request_params = {
        "q": query,
        "newsCount": MAX_ITEMS_PER_QUERY,
        "region": "US",
        "lang": "en-US",
    }
    last_error: requests.RequestException | None = None

    for endpoint in YAHOO_SEARCH_URLS:
        try:
            response = requests.get(
                endpoint,
                params=request_params,
                headers=REQUEST_HEADERS,
                timeout=20,
            )
            response.raise_for_status()
            payload = response.json()
            news_items = payload.get("news", []) if isinstance(payload, dict) else []
            if news_items:
                return news_items
        except requests.RequestException as exc:
            last_error = exc
            continue

    if last_error:
        raise last_error
    return []


def _entry_published_at(entry: dict[str, Any]) -> datetime | None:
    """수집원마다 다른 발행 시각 형식을 UTC naive datetime으로 통일합니다."""
    published_struct = entry.get("published_parsed")
    if published_struct:
        try:
            return datetime(*published_struct[:6])
        except (TypeError, ValueError):
            return None
    timestamp = entry.get("providerPublishTime")
    if timestamp:
        try:
            return datetime.fromtimestamp(int(timestamp), tz=timezone.utc).replace(tzinfo=None)
        except (TypeError, ValueError, OSError, OverflowError):
            return None
    return None


def _is_recent_article(published_at: datetime | None) -> bool:
    if published_at is None:
        return True
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return now - published_at <= timedelta(days=MAX_ARTICLE_AGE_DAYS)


def _strip_publisher_suffix(title: str, publisher: str) -> str:
    """구글 뉴스 제목 끝에 붙는 ' - 매체명' 꼬리표와 수식어를 제거합니다."""
    return normalize_title(title, publisher)


def _title_key(title: str) -> str:
    """출처가 달라도 같은 기사를 한 번만 저장하도록 제목 지문을 만듭니다."""
    return build_title_key(title)


def _normalize_entry(entry: dict[str, Any], default_publisher: str) -> dict[str, Any] | None:
    """수집원별 응답을 공통 기사 형태로 맞춥니다."""
    title = str(entry.get("title") or "").strip()
    link = str(entry.get("link") or "").strip()
    if not title or not link:
        return None
    publisher = str(entry.get("publisher") or "").strip() or default_publisher
    published_at = _entry_published_at(entry)
    if not _is_recent_article(published_at):
        return None
    return {
        "title": _strip_publisher_suffix(title, publisher),
        "link": link,
        "publisher": publisher,
        "relatedTickers": [str(ticker) for ticker in entry.get("relatedTickers", []) if ticker],
        "published_at": published_at,
    }


def _google_news_publisher(item: dict[str, Any]) -> str:
    """구글 뉴스 RSS의 <source> 태그에서 매체명을 꺼냅니다."""
    source = item.get("source")
    if isinstance(source, dict):
        publisher = str(source.get("title") or "").strip()
        if publisher:
            return publisher
    return "Google News"


def _fetch_google_news(category: str) -> list[dict[str, Any]]:
    """구글 뉴스 RSS에서 카테고리별 최신 한국어 금융 기사를 가져옵니다."""
    config = CATEGORY_SOURCES[category]
    response = requests.get(
        GOOGLE_NEWS_RSS_URL,
        params={
            "q": f"{config['google_news_query']} {GOOGLE_NEWS_RECENCY}",
            **GOOGLE_NEWS_LOCALE,
        },
        headers=REQUEST_HEADERS,
        timeout=20,
    )
    response.raise_for_status()
    feed = feedparser.parse(response.content)
    entries: list[dict[str, Any]] = []
    for item in feed.entries[:MAX_ITEMS_PER_QUERY]:
        payload = dict(item)
        payload["publisher"] = _google_news_publisher(item)
        normalized = _normalize_entry(payload, "Google News")
        if normalized:
            entries.append(normalized)
    return entries


def _fetch_yahoo_category_news(category: str) -> list[dict[str, Any]]:
    """Yahoo 검색으로 부족한 기사를 보강합니다(지수·종목 기호 질의만 동작)."""
    entries: list[dict[str, Any]] = []
    last_error: Exception | None = None
    for query in CATEGORY_SOURCES[category]["yahoo_queries"]:
        try:
            raw_entries = _fetch_yahoo_news(query)
        except Exception as exc:  # 수집원 하나가 설패해도 다른 경로로 계속합니다.
            last_error = exc
            continue
        for entry in raw_entries:
            normalized = _normalize_entry(entry, "Yahoo Finance")
            if normalized:
                entries.append(normalized)
        if entries:
            break
    if not entries and last_error is not None:
        raise last_error
    return entries


def _fetch_category_news(category: str) -> tuple[list[dict[str, Any]], int]:
    """한 카테고리의 기사를 구글 뉴스 우선, Yahoo 보강 순서로 모아 줍니다."""
    entries: list[dict[str, Any]] = []
    failure_count = 0
    try:
        entries.extend(_fetch_google_news(category))
    except Exception as exc:
        failure_count += 1
        print(f"⚠️ Google News 수집 실패 ({category}): {type(exc).__name__}")
    if len(entries) < MAX_ITEMS_PER_CATEGORY:
        try:
            entries.extend(_fetch_yahoo_category_news(category))
        except Exception as exc:
            failure_count += 1
            print(f"⚠️ Yahoo Finance 수집 실패 ({category}): {type(exc).__name__}")
    return entries, failure_count


def _is_duplicate(source_url: str) -> bool:
    """같은 URL(추적 파라미터 제외)이 이미 저장돼 있는지 확인합니다."""
    canonical = canonical_url(source_url)
    if not canonical:
        return True
    result = (
        supabase.table("ai_news")
        .select("id,source_url")
        .eq("source_url", source_url)
        .limit(1)
        .execute()
    )
    if result.data:
        return True
    result = (
        supabase.table("ai_news")
        .select("id,source_url")
        .order("created_at", desc=True)
        .limit(500)
        .execute()
    )
    return any(
        canonical_url(str(item.get("source_url") or "")) == canonical
        for item in (result.data or [])
    )


def _recent_article_index(limit: int = 600) -> StoryIndex:
    """최근 저장된 기사의 URL·제목 지문을 한 번에 읽어 중복 판정에 사용합니다.

    기존 구현은 `source_url` 완전 일치만 확인했습니다. 구글 뉴스 리다이렉트 URL은
    같은 기사라도 ID가 다르고, 저장 제목은 Gemini가 다시 쓴 헤드라인이라
    URL·제목을 정규화한 지문으로 함께 비교해야 중복을 막을 수 있습니다.
    """
    index = StoryIndex()
    try:
        response = (
            supabase.table("ai_news")
            .select("id,title,source_url,created_at")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
    except Exception as exc:
        print(f"⚠️ 기존 뉴스 중복 지문 조회 실패: {type(exc).__name__}")
        return index
    for item in response.data or []:
        index.add(
            url=str(item.get("source_url") or ""),
            key=_title_key(str(item.get("title") or "")),
        )
    return index


def prune_duplicate_news(limit: int = 800) -> int:
    """이미 저장된 중복 기사를 정리하고 삭제 건수를 돌려줍니다.

    같은 기사가 두 번 들어간 경우(동시 수집 경쟁, 리다이렉트 URL 차이, 헤드라인
    재작성으로 제목이 같아진 경우) **최신 1건만 남기고** 오래된 행을 삭제합니다.
    정리는 수집을 보조하는 작업이므로 실패해도 예외를 올리지 않습니다.
    """
    try:
        response = (
            supabase.table("ai_news")
            .select("id,title,source_url,created_at")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
    except Exception as exc:
        print(f"⚠️ 중복 뉴스 조회 실패: {type(exc).__name__}")
        return 0

    rows = response.data or []
    if len(rows) < 2:
        return 0

    duplicate_ids: list[Any] = []
    index = StoryIndex()
    for row in rows:  # 최신순이므로 처음 만난 행이 남길 행입니다.
        source_url = str(row.get("source_url") or "")
        key = _title_key(str(row.get("title") or ""))
        # 삭제는 되돌릴 수 없으므로 수집 때(0.92)보다 엄격한 0.97로 판정합니다.
        if index.is_duplicate(url=source_url, key=key, threshold=0.97):
            if row.get("id") is not None:
                duplicate_ids.append(row["id"])
            continue
        index.add(url=source_url, key=key)

    if not duplicate_ids:
        return 0

    deleted = 0
    for start in range(0, len(duplicate_ids), 100):
        chunk = duplicate_ids[start : start + 100]
        try:
            result = (
                supabase.table("ai_news")
                .delete(count="exact", returning="minimal")
                .in_("id", chunk)
                .execute()
            )
        except Exception as exc:
            print(f"⚠️ 중복 뉴스 삭제 실패: {type(exc).__name__}")
            continue
        count = getattr(result, "count", None)
        deleted += int(count if count is not None else len(chunk))
    print(f"🧹 중복 뉴스 {deleted}건 정리 완료")
    return deleted


def _needs_korean_refresh(title: str) -> bool:
    """카테고리 접두사를 제외한 실제 제목에 한글이 없으면 재번역 대상으로 판단합니다."""
    clean_title = re.sub(r"^\[[^\]]+\]\s*", "", title).strip()
    return bool(clean_title) and not bool(re.search(r"[가-힣]", clean_title))


def _refresh_existing_korean_news(limit: int = 20) -> int:
    """기존 영문 제목의 최근 뉴스도 한국어 편집본으로 안전하게 갱신합니다."""
    try:
        response = (
            supabase.table("ai_news")
            .select("id,title,source_name")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
    except Exception as exc:
        print(f"⚠️ 기존 뉴스 번역 대상 조회 실패: {type(exc).__name__}")
        return 0

    updated_count = 0
    for item in response.data or []:
        original_title = str(item.get("title", "")).strip()
        if not _needs_korean_refresh(original_title):
            continue
        source_title = re.sub(r"^\[[^\]]+\]\s*", "", original_title).strip()
        summary_data = summarize_news(
            source_title,
            str(item.get("source_name") or "Yahoo Finance"),
            [],
        )
        if summary_data["headline"] == source_title:
            continue
        try:
            (
                supabase.table("ai_news")
                .update(
                    {
                        "title": summary_data["headline"],
                        "summary": summary_data["summary"],
                        "importance": summary_data["importance"],
                    }
                )
                .eq("id", item["id"])
                .execute()
            )
            updated_count += 1
        except Exception as exc:
            print(f"⚠️ 기존 뉴스 한국어 갱신 실패: {type(exc).__name__}")
    return updated_count


def prune_old_news(days: int = NEWS_RETENTION_DAYS) -> int:
    """보관 기간(days)이 지난 ai_news 행을 삭제하고 삭제 건수를 돌려줍니다.

    정리는 수집을 보조하는 작업이므로 실패해도 예외를 올리지 않습니다.
    뉴스 수집이 실패하거나 새 기사가 없어도 호출되어 저장소가 무한히 커지지 않게 합니다.
    """
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    try:
        response = (
            supabase.table("ai_news")
            .delete(count="exact", returning="minimal")
            .lt("created_at", cutoff)
            .execute()
        )
    except Exception as exc:
        print(f"⚠️ 오래된 뉴스 정리 실패: {type(exc).__name__}")
        return 0
    deleted = getattr(response, "count", None)
    if deleted is None:
        deleted = len(getattr(response, "data", None) or [])
    deleted_count = int(deleted or 0)
    print(f"🧹 {days}일이 지난 뉴스 {deleted_count}건 정리 완료")
    return deleted_count


def fetch_and_save_news() -> dict[str, int]:
    """최신 금융 뉴스를 수집·저장한 뒤 중복 기사와 보관 기간이 지난 기사를 정리합니다."""
    result = _ingest_news()
    # 동시 실행(Render 기동·2시간 주기·GitHub Actions)으로 같은 기사가 두 번
    # 들어간 경우에도 다음 수집 때 스스로 정리되도록 매번 실행합니다.
    result["duplicates_removed"] = prune_duplicate_news()
    result["pruned_count"] = prune_old_news()
    return result


def _ingest_news() -> dict[str, int]:
    """구글 뉴스·Yahoo Finance 최신 금융 뉴스를 수집하고 Gemini 한국어 요약을 저장합니다.

    중복 확인과 저장을 배치화하여 서버 시작 직후의 일시적인 DB 연결 오류가
    개별 기사마다 증폭되지 않도록 합니다.
    """
    print(f"\n🔍 금융 뉴스 수집 시작: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    translated_count = _refresh_existing_korean_news()
    raw_candidates: list[dict[str, Any]] = []
    # 이미 DB에 있는 기사(URL 정규형 + 제목 지문)를 먼저 읽어 둡니다.
    existing_index = _recent_article_index()
    # 이번 수집 배치 안에서의 중복 판정용 지수입니다.
    batch_index = StoryIndex()
    fetch_failure_count = 0
    filtered_count = 0

    for category in CATEGORY_SOURCES:
        entries, failures = _fetch_category_news(category)
        fetch_failure_count += failures
        print(f"📡 {category}: {len(entries)}개 항목 확인")

        for entry in entries:
            title = str(entry.get("title", "")).strip()
            source_url = str(entry.get("link", "")).strip()
            title_key = _title_key(title)
            if not title or not source_url:
                continue
            # 추적 파라미터만 다른 URL, 매체명·수식어·문장부호만 다른 제목,
            # 사실상 같은 문장(유사도 0.92 이상)까지 한 번에 걸러냅니다.
            if batch_index.is_duplicate(url=source_url, key=title_key):
                continue
            if existing_index.is_duplicate(url=source_url, key=title_key):
                continue
            if not _is_market_relevant_news(entry):
                filtered_count += 1
                continue
            batch_index.add(url=source_url, key=title_key)
            raw_candidates.append({"entry": entry, "category": category})

    if not raw_candidates:
        return {
            "saved_count": 0,
            "candidate_count": 0,
            "fetch_failure_count": fetch_failure_count,
            "save_failure_count": 0,
            "translated_count": translated_count,
            "filtered_count": filtered_count,
        }

    # 저장되는 제목은 Gemini가 다시 쓴 헤드라인이라, 서로 다른 원문이 같은
    # 헤드라인으로 수렴할 수 있습니다. 기존 DB 제목과 같은 헤드라인이 나오면
    # 저장하지 않도록 별도 지수를 사용합니다.
    headline_index = StoryIndex()
    for known in existing_index.titles():
        headline_index.add(key=known)

    records: list[dict[str, Any]] = []
    prepared_counts: dict[str, int] = {category: 0 for category in CATEGORY_SOURCES}
    for candidate in raw_candidates:
        entry = candidate["entry"]
        category = candidate["category"]
        source_url = str(entry["link"])
        # 이미 저장된 기사를 걸러낸 뒤에 카테고리별 저장 상한을 적용합니다.
        if prepared_counts[category] >= MAX_ITEMS_PER_CATEGORY:
            continue
        title = str(entry["title"]).strip()
        publisher = str(entry.get("publisher", "Yahoo Finance")).strip() or "Yahoo Finance"
        tickers = [str(ticker) for ticker in entry.get("relatedTickers", []) if ticker]
        summary_data = summarize_news(title, publisher, tickers)
        headline_key = _title_key(summary_data["headline"])
        if headline_index.has_title(headline_key):
            print(f"⏭️ 중복 헤드라인 건너뜀: {summary_data['headline'][:40]}")
            continue
        headline_index.add(url=source_url, key=headline_key)
        prepared_counts[category] += 1
        records.append({
            "title": summary_data["headline"],
            "summary": summary_data["summary"],
            "source_url": source_url,
            "source_name": publisher,
            "category": category,
            "importance": summary_data["importance"],
        })

    if not records:
        return {
            "saved_count": 0,
            "candidate_count": len(raw_candidates),
            "fetch_failure_count": fetch_failure_count,
            "save_failure_count": 0,
            "translated_count": translated_count,
            "filtered_count": filtered_count,
        }

    saved_count = 0
    save_failure_count = 0
    saved_by_category = {category: 0 for category in CATEGORY_SOURCES}
    try:
        supabase.table("ai_news").insert(records).execute()
        saved_count = len(records)
        for record in records:
            saved_by_category[record["category"]] += 1
    except Exception as exc:
        print(f"⚠️ 뉴스 일괄 저장 실패, 개별 저장으로 재시도합니다: {type(exc).__name__}")
        for record in records:
            try:
                supabase.table("ai_news").insert(record).execute()
                saved_count += 1
                saved_by_category[record["category"]] += 1
            except Exception as item_exc:
                save_failure_count += 1
                print(f"⚠️ 뉴스 저장 실패: {type(item_exc).__name__}")

    category_report = " · ".join(f"{name} {count}건" for name, count in saved_by_category.items())
    print(f"📰 금융 뉴스 총 {saved_count}개 저장 완료 ({category_report})")
    return {
        "saved_count": saved_count,
        "candidate_count": len(raw_candidates),
        "fetch_failure_count": fetch_failure_count,
        "save_failure_count": save_failure_count,
        "translated_count": translated_count,
        "filtered_count": filtered_count,
    }


if __name__ == "__main__":
    fetch_and_save_news()
