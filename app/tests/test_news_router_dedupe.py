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
