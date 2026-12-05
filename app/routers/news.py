from datetime import datetime

from dateutil import parser
from fastapi import APIRouter, HTTPException, Query

from app.database import supabase_admin as supabase
from app.services.news_dedup import clean_display_title, dedupe_newest_first

router = APIRouter(prefix="/news", tags=["뉴스"])

CATEGORY_LABELS = {
    "us_market": "🇺🇸 글로벌 매크로·뉴욕증시",
    "kr_market": "🇰🇷 국내 핵심 마켓 흐름",
    "fx_rate": "💱 외환·매크로 동향",
    "bond_rate": "📊 채권·금리 시장 인사이트",
}
# 과거 Yahoo 검색 결과에 섞인 생활·홍보성 기사도 새 수집 품질 기준이 누적될 때까지 공개 화면에서 제외합니다.
NON_MARKET_TITLE_TERMS = (
    "월식",
    "블러드문",
    "팔레스타인",
    "표창",
    "양식 8.",
    "양식-8.",
    "form 8.",
    "form-8.",
    "지역 사회",
    "community impact",
    "congratulates",
)
# 페이지를 만들 때 첫 행부터 다시 읽는 양. 한 페이지에 필요한 만큼만 읽습니다.
NEWS_PAGE_SCAN_BATCH = 200
NEWS_PAGE_SCAN_LIMIT = 1200


def _is_displayable_market_news(item: dict) -> bool:
    title = str(item.get("title") or "").lower()
    return bool(title) and not any(term.lower() in title for term in NON_MARKET_TITLE_TERMS)


def format_time_ago(iso_string: str) -> str:
    """Supabase 날짜를 사용자 화면의 상대 시각으로 변환합니다."""
    if not iso_string:
        return "실시간 브리핑"
    try:
        dt = parser.parse(iso_string)
        if dt.tzinfo is not None:
            dt = dt.replace(tzinfo=None)
        diff = datetime.now() - dt
        if diff.days > 0:
            return f"{diff.days}일 전"
        hours = diff.seconds // 3600
        if hours > 0:
            return f"{hours}시간 전"
        minutes = (diff.seconds % 3600) // 60
        if minutes > 0:
            return f"{minutes}분 전"
        return "방금 전"
    except Exception:
        return "방금 전"


def enhance_news_data(item: dict) -> dict:
    """원본 출처가 확인되는 한국어 금융 뉴스를 화면용 형태로 정리합니다."""
    category = item.get("category", "")
    # 저장된 제목 앞에 이미 `[카테고리]`가 붙어 있어도 한 번만 제거하고,
    # 끝에 남은 ` |` 같은 구분자도 정리합니다.
    # (기사 원제목에 들어 있는 `[월가 업&다운]` 같은 꼬리표는 남깁니다.)
    title = clean_display_title(str(item.get("title") or ""))
    source_name = str(item.get("source_name") or "Yahoo Finance").strip()
    category_display = CATEGORY_LABELS.get(category, "🎯 금융 시장 인사이트")
    category_short = category_display.split(" ")[-1]

    return {
        "id": item.get("id"),
        "category_raw": category,
        "category_display": category_display,
        "title": f"[{category_short}] {title}".strip(),        "summary": item.get("summary", "한국어 요약을 준비하고 있습니다."),
        "content": item.get("content", ""),
        "published_at": item.get("created_at"),
        "time_ago": format_time_ago(item.get("created_at", "")),
        "source_url": item.get("source_url"),
        "premium_metrics": {
            "badge": source_name[:40],
            "insight_score": "원문 제공",
        },
    }


def _visible_news_rows(category: str | None, need: int) -> list[dict]:
    """공개 화면에 보이는 뉴스만 최신순으로 돌려줍니다(페이지 경계 중복 방지).

    예전에는 페이지마다 `offset`부터 `limit * 4`개만 읽고 그 안에서 중복 제거를
    했습니다. 그 창 안에서 중복이 몇 건 제거되면 페이지마다 첫 글이 밀려
    `page=3`의 마지막 기사와 `page=4`의 첫 기사가 같은 기사가 됐습니다
    (2026-12-06 확인). 그래서 페이지를 만들 때도 **항상 첫 행부터** 읽어
    같은 중복 제거 규칙을 적ú하고, 그 결과의 `offset:offset+limit`을 잘라냅니다.
    정렬은 `created_at` 뒤에 `id`를 붙여 같은 시각 행의 순서도 고정합니다.
    """
    scanned: list[dict] = []
    start = 0
    while len(scanned) < NEWS_PAGE_SCAN_LIMIT:
        size = min(NEWS_PAGE_SCAN_BATCH, NEWS_PAGE_SCAN_LIMIT - len(scanned))
        query = (
            supabase.table("ai_news")
            .select("*")
            .order("created_at", desc=True)
            .order("id", desc=True)
        )
        if category:
            query = query.eq("category", category)
        rows = query.range(start, start + size - 1).execute().data or []
        scanned.extend(rows)
        start += size
        if len(rows) < size:
            break
        visible = _dedupe_visible_news(scanned)
        if len(visible) >= need:
            return visible
    return _dedupe_visible_news(scanned)


def _dedupe_visible_news(items: list[dict]) -> list[dict]:
    """품질 제외어와 과거 중복 기사를 덜어낸 공개 목록(최신 1건만 유지)."""
    filtered = [item for item in items if _is_displayable_market_news(item)]
    return dedupe_newest_first(
        filtered,
        title_of=lambda item: str(item.get("title") or ""),
        url_of=lambda item: str(item.get("source_url") or ""),
        timestamp_of=lambda item: str(item.get("created_at") or item.get("published_at") or ""),
    )


@router.get("/")
def get_news(
    category: str | None = Query(default=None, description="카테고리 필터"),
    limit: int = Query(default=20, ge=1, le=50, description="가져올 뉴스 수"),
    page: int = Query(default=1, ge=1, description="페이지 번호"),
):
    try:
        offset = (page - 1) * limit
        visible_items = _visible_news_rows(category, offset + limit)
        enhanced_list = [
            enhance_news_data(item) for item in visible_items[offset : offset + limit]
        ]
        return {
            "status": "success",
            "page": page,
            "limit": limit,
            "count": len(enhanced_list),
            "news": enhanced_list,
        }
    except Exception as exc:
        print(f"뉴스 조회 오류: {type(exc).__name__}")
        raise HTTPException(status_code=500, detail="뉴스 데이터를 불러오지 못했습니다.") from exc


@router.get("/latest")
def get_latest_news():
    try:
        categories = ["us_market", "kr_market", "fx_rate", "bond_rate"]
        result = {}
        for category in categories:
            data = (
                supabase.table("ai_news")
                .select("*")
                .eq("category", category)
                .order("created_at", desc=True)
                .limit(18)
                .execute()
            )
            visible = [
                item for item in (data.data or []) if _is_displayable_market_news(item)
            ]
            # 동일 제목·동일 기사가 남아 있어도 카드에는 최신 1건만 노출합니다.
            visible = dedupe_newest_first(
                visible,
                title_of=lambda item: str(item.get("title") or ""),
                url_of=lambda item: str(item.get("source_url") or ""),
                timestamp_of=lambda item: str(item.get("created_at") or ""),
            )
            result[category] = [enhance_news_data(item) for item in visible[:3]]
        return result
    except Exception as exc:
        print(f"최신 뉴스 조회 오류: {type(exc).__name__}")
        raise HTTPException(status_code=500, detail="최신 뉴스 정보를 불러오지 못했습니다.") from exc


@router.get("/{news_id}")
def get_news_detail(news_id: str):
    try:
        result = supabase.table("ai_news").select("*").eq("id", news_id).execute()
        if not result.data:
            raise HTTPException(status_code=404, detail="해당 뉴스를 찾을 수 없습니다.")
        item = result.data[0]
        if not _is_displayable_market_news(item):
            raise HTTPException(status_code=404, detail="현재 표시하지 않는 뉴스입니다.")
        return enhance_news_data(item)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail="뉴스 상세 정보를 불러오지 못했습니다.") from exc
