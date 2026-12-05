"""뉴스 조회 계층이 같은 기사를 두 번 보여주지 않는지 검증합니다.

수집 단계에서 걸러지지 못한 과거 중복 행이나, 제목 앞뒤에 붙은 꼬리표 때문에
카드에 같은 기사가 두 번 뜨던 문제(2026-12-05 확인)를 방어합니다.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "sb_publishable_test")
os.environ.setdefault("SUPABASE_SECRET_KEY", "sb_secret_test")
os.environ.setdefault("JWT_SECRET", "insight-now-test-secret")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from app.routers import news as news_router  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

NOW = datetime.now(timezone.utc)


@pytest.fixture(autouse=True)
def _isolated():
    reset()
    DB.tables["ai_news"].clear()
    original = news_router.supabase
    news_router.supabase = DB
    yield
    news_router.supabase = original


def _row(news_id: int, title: str, url: str, minutes_ago: int, category: str = "kr_market") -> dict:
    return {
        "id": news_id,
        "title": title,
        "summary": "요약",
        "source_url": url,
        "source_name": "연합뉴스",
        "category": category,
        "importance": 3,
        "created_at": (NOW - timedelta(minutes=minutes_ago)).isoformat(),
    }


def test_latest_news_hides_same_story_with_different_ids():
    DB.tables["ai_news"].extend(
        [
            _row(1, "코스피 5% 급락 마감", "https://news.google.com/rss/articles/AAA?oc=5", 5),
            _row(2, "코스피 5% 급락 마감", "https://news.google.com/rss/articles/BBB", 40),
            _row(3, "코스닥도 5%대 하락", "https://news.google.com/rss/articles/CCC", 60),
        ]
    )

    payload = news_router.get_latest_news()

    titles = [item["title"] for item in payload["kr_market"]]
    assert titles.count("[흐름] 코스피 5% 급락 마감") == 1
    # 최신 기사가 남습니다.
    assert payload["kr_market"][0]["id"] == 1


def test_latest_news_keeps_bracket_in_original_headline():
    """기사 제목 안의 `[월가 업&다운]` 같은 꼬리표 때문에 제목이 비지 않아야 합니다."""
    DB.tables["ai_news"].append(
        _row(
            1,
            "엔비디아 8% 급락…AI 수익성 우려에 뉴욕증시 급락 [월가 업&다운]",
            "https://news.google.com/rss/articles/AAA",
            5,
            category="us_market",
        )
    )

    payload = news_router.get_latest_news()

    title = payload["us_market"][0]["title"]
    assert title == "[매크로·뉴욕증시] 엔비디아 8% 급락…AI 수익성 우려에 뉴욕증시 급락 [월가 업&다운]"


def test_news_list_dedupes_repeated_titles():
    DB.tables["ai_news"].extend(
        [
            _row(1, "코스피 5% 급락 마감", "https://news.google.com/rss/articles/AAA", 5),
            _row(2, "코스피 5% 급락 마감 |", "https://news.google.com/rss/articles/BBB", 30),
        ]
    )

    payload = news_router.get_news(category="kr_market", limit=10, page=1)

    assert payload["count"] == 1


def test_latest_news_strips_trailing_separator():
    DB.tables["ai_news"].append(
        _row(
            1,
            "달러-원, 뉴욕장서 1,320원 초반대 거래 |",
            "https://news.google.com/rss/articles/AAA",
            5,
            category="fx_rate",
        )
    )

    payload = news_router.get_latest_news()

    assert payload["fx_rate"][0]["title"] == "[동향] 달러-원, 뉴욕장서 1,320원 초반대 거래"


# --- 2026-12-06 페이지 경계 중복(a0980fe4…) ----------------------------------
def _bulk_rows(count: int, *, category: str = "kr_market") -> list[dict]:
    """1분 간격으로 내려가는 기사 목록. 중복 제거가 페이지 앞에서 일어나도록 만듭니다."""
    return [
        _row(
            1000 + index,
            f"시장 기사 {index:03d}",
            f"https://news.google.com/rss/articles/BULK{index}",
            index,
            category=category,
        )
        for index in range(count)
    ]


def test_news_pages_do_not_overlap_when_duplicates_are_dropped():
    """중복 기사가 페이지 경계 앞에서 제거돼도 다음 페이지가 같은 기사를 다시 보여주지 않습니다.

    실제 사고: `GET /api/news/?limit=50&page=3`의 50번째와 `page=4`의 1번째가
    같은 ID(`a0980fe4…`)였습니다. 페이지마다 offset부터 넉넉히 읽고 그 안에서만
    중복을 지워, 제거된 건수만큼 페이지가 밀린 것이 원인이었습니다.
    """
    rows = _bulk_rows(260)
    # 페이지 3의 창(100~) 안에서 중복 제거가 일어나도록 110번과 같은 기사가 115번 자리에 있습니다.
    rows[115]["title"] = rows[110]["title"]
    rows[115]["source_url"] = rows[110]["source_url"] + "?oc=5"
    # 품질 제외어 기사도 페이지 경계 앞에서 걸러집니다.
    rows[130]["title"] = "지역 사회 행사 안내"
    DB.tables["ai_news"].extend(rows)

    seen: list = []
    for page in range(1, 7):
        payload = news_router.get_news(category="kr_market", limit=50, page=page)
        ids = [item["id"] for item in payload["news"]]
        assert len(ids) == payload["count"]
        seen.extend(ids)

    assert len(seen) == len(set(seen)), "페이지 사이에 같은 기사가 다시 나왔습니다"
    # 260건 - 품질 제외 1건 (중복은 화면에서 한 번만 남습니다)
    assert len(seen) == 258
    assert seen[0] == 1000


def test_news_rows_with_same_timestamp_keep_a_stable_order():
    """같은 시각에 수집된 기사도 페이지마다 같은 순서를 유지해야 합니다."""
    same_time = NOW - timedelta(minutes=10)
    for news_id in (11, 12, 13):
        row = _row(news_id, f"동시 수집 기사 {news_id}", f"https://news.google.com/rss/articles/S{news_id}", 10)
        row["created_at"] = same_time.isoformat()
        DB.tables["ai_news"].append(row)

    first = news_router.get_news(category="kr_market", limit=2, page=1)["news"]
    second = news_router.get_news(category="kr_market", limit=2, page=2)["news"]
    again = news_router.get_news(category="kr_market", limit=2, page=1)["news"]

    assert [item["id"] for item in first] == [item["id"] for item in again]
    assert not {item["id"] for item in first} & {item["id"] for item in second}
