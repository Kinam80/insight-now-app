"""뉴스 수집이 카테고리별로 실제 기사를 저장하는지 검증합니다.

2026-12-03 점검에서 Yahoo 검색 API가 "Korea stock market" 같은 자유 문장 질의에
뉴스를 전혀 돌려주지 않아 kr_market·fx_rate·bond_rate 가 0건으로 저장되던 문제를
재현·방지하기 위한 회귀 테스트입니다.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "sb_publishable_test")
os.environ.setdefault("SUPABASE_SECRET_KEY", "sb_secret_test")
os.environ.setdefault("JWT_SECRET", "insight-now-test-secret")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from app import news_service  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

NOW = datetime.now(timezone.utc)
# 시한폭탄 방지: 고정 날짜를 쓰면 3일(MAX_ARTICLE_AGE_DAYS)이 지나는 순간 테스트가 깨집니다.
# 실행 시점 기준 1시간 전 기사를 넣어 언제 돌려도 "최근 기사"가 되게 합니다.
PUBLISHED = format_datetime(datetime.now(timezone.utc) - timedelta(hours=1))

CATEGORY_TITLES = {
    "us_market": "미국 증시, 기술주 강세에 상승 마감",
    "bond_rate": "미국 국채 금리 10년물 5% 돌파",
    "fx_rate": "원달러 환율 1,320원대 보합",
    "kr_market": "코스피, 외국인 매수에 5거래일 연속 상승",
}


class _Response:
    def __init__(self, content: bytes, status_code: int = 200) -> None:
        self.content = content
        self.text = content.decode("utf-8")
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise news_service.requests.HTTPError(f"status {self.status_code}")


def _rss(items: list[tuple[str, str, str, str]]) -> bytes:
    entries = "".join(
        f"<item><title>{title}</title><link>{link}</link>"
        f"<pubDate>{published}</pubDate>"
        f'<source url="https://example.com">{publisher}</source></item>'
        for title, link, publisher, published in items
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<rss version=\"2.0\"><channel><title>test</title>{entries}</channel></rss>"
    ).encode("utf-8")


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    reset()
    DB.tables.setdefault("ai_news", []).clear()
    monkeypatch.setattr(news_service, "supabase", DB)
    monkeypatch.setattr(news_service, "_refresh_existing_korean_news", lambda limit=20: 0)
    monkeypatch.setattr(
        news_service,
        "summarize_news",
        lambda title, publisher, tickers: {
            "headline": title,
            "summary": f"{publisher}가 전한 금융 뉴스입니다.",
            "importance": 3,
        },
    )
    yield
    assert news_service.supabase is DB


def test_google_news_entry_is_parsed_with_publisher_and_clean_title(monkeypatch):
    requested: dict[str, object] = {}

    def fake_get(url, params=None, headers=None, timeout=None):
        requested["url"] = url
        requested["params"] = params
        return _Response(
            _rss([("코스피 5,400선 회복 - 연합뉴스", "https://news.google.com/rss/articles/AAA", "연합뉴스", PUBLISHED)])
        )

    monkeypatch.setattr(news_service.requests, "get", fake_get)
    entries = news_service._fetch_google_news("kr_market")

    assert requested["url"] == news_service.GOOGLE_NEWS_RSS_URL
    params = requested["params"]
    assert params["ceid"] == "KR:ko"
    assert params["q"].endswith(news_service.GOOGLE_NEWS_RECENCY)
    assert len(entries) == 1
    assert entries[0]["title"] == "코스피 5,400선 회복"
    assert entries[0]["publisher"] == "연합뉴스"
    assert entries[0]["published_at"] is not None


def test_every_category_requests_its_own_korean_google_news_query(monkeypatch):
    queries: list[str] = []

    def fake_get(url, params=None, headers=None, timeout=None):
        queries.append(str(params["q"]))
        return _Response(_rss([]))

    monkeypatch.setattr(news_service.requests, "get", fake_get)
    monkeypatch.setattr(news_service, "_fetch_yahoo_news", lambda query: [])

    for category in news_service.CATEGORY_SOURCES:
        news_service._fetch_category_news(category)

    assert len(queries) == len(news_service.CATEGORY_SOURCES)
    assert any("코스피" in query for query in queries)
    assert any("환율" in query for query in queries)
    assert any("국채" in query for query in queries)
    assert any("증시" in query for query in queries)


def test_category_falls_back_to_yahoo_when_google_news_fails(monkeypatch):
    def failing_get(url, **kwargs):
        raise news_service.requests.RequestException("blocked")

    monkeypatch.setattr(news_service.requests, "get", failing_get)
    monkeypatch.setattr(
        news_service,
        "_fetch_yahoo_news",
        lambda query: [
            {
                "title": "KOSPI rebounds as chip stocks rally",
                "link": "https://finance.yahoo.com/news/kospi",
                "publisher": "Reuters",
                "relatedTickers": ["^KS11"],
                "providerPublishTime": int(NOW.timestamp()),
            }
        ],
    )

    entries, failures = news_service._fetch_category_news("kr_market")

    assert failures == 1
    assert [entry["title"] for entry in entries] == ["KOSPI rebounds as chip stocks rally"]
    assert entries[0]["publisher"] == "Reuters"


def test_fetch_and_save_news_stores_items_for_all_four_categories(monkeypatch):
    def fake_google(category):
        return [
            {
                "title": CATEGORY_TITLES[category],
                "link": f"https://news.google.com/rss/articles/{category}",
                "publisher": "연합뉴스",
                "relatedTickers": [],
                "published_at": NOW.replace(tzinfo=None),
            }
        ]

    monkeypatch.setattr(news_service, "_fetch_google_news", fake_google)
    monkeypatch.setattr(news_service, "_fetch_yahoo_category_news", lambda category: [])

    result = news_service.fetch_and_save_news()

    saved_categories = {row["category"] for row in DB.tables["ai_news"]}
    assert result["saved_count"] == len(news_service.CATEGORY_SOURCES)
    assert saved_categories == set(news_service.CATEGORY_SOURCES)


def test_fetch_and_save_news_caps_items_per_category(monkeypatch):
    many = [
        {
            "title": f"코스피 상승 마감 {index}",
            "link": f"https://news.example.com/kr/{index}",
            "publisher": "연합뉴스",
            "relatedTickers": [],
            "published_at": None,
        }
        for index in range(10)
    ]

    monkeypatch.setattr(
        news_service,
        "_fetch_category_news",
        lambda category: (list(many) if category == "kr_market" else [], 0),
    )

    result = news_service.fetch_and_save_news()

    assert result["saved_count"] == news_service.MAX_ITEMS_PER_CATEGORY
    assert len(DB.tables["ai_news"]) == news_service.MAX_ITEMS_PER_CATEGORY


def test_duplicate_article_title_from_another_source_is_skipped(monkeypatch):
    entries = [
        {
            "title": "코스피, 사상 최고치 경신",
            "link": "https://news.google.com/rss/articles/one",
            "publisher": "연합뉴스",
            "relatedTickers": [],
            "published_at": None,
        },
        {
            "title": "코스피, 사상 최고치 경신",
            "link": "https://finance.yahoo.com/news/two",
            "publisher": "Reuters",
            "relatedTickers": ["^KS11"],
            "published_at": None,
        },
    ]

    monkeypatch.setattr(
        news_service,
        "_fetch_category_news",
        lambda category: (list(entries) if category == "kr_market" else [], 0),
    )

    result = news_service.fetch_and_save_news()

    assert result["saved_count"] == 1
    assert len(DB.tables["ai_news"]) == 1


def test_already_saved_source_url_is_not_stored_again(monkeypatch):
    DB.tables["ai_news"].append({"id": 1, "source_url": "https://news.google.com/rss/articles/one"})
    monkeypatch.setattr(
        news_service,
        "_fetch_category_news",
        lambda category: (
            [
                {
                    "title": CATEGORY_TITLES["kr_market"],
                    "link": "https://news.google.com/rss/articles/one",
                    "publisher": "연합뉴스",
                    "relatedTickers": [],
                    "published_at": None,
                }
            ]
            if category == "kr_market"
            else [],
            0,
        ),
    )

    result = news_service.fetch_and_save_news()

    assert result["saved_count"] == 0
    assert len(DB.tables["ai_news"]) == 1


def test_korean_titles_pass_the_market_relevance_filter():
    assert news_service._is_market_relevant_news({"title": CATEGORY_TITLES["kr_market"]})
    assert news_service._is_market_relevant_news({"title": CATEGORY_TITLES["fx_rate"]})
    assert not news_service._is_market_relevant_news({"title": "오늘의 날씨와 미세먼지 안내"})


def test_old_articles_are_dropped():
    stale = {
        "title": "코스피 급등 마감",
        "link": "https://news.example.com/old",
        "publisher": "연합뉴스",
        "published_parsed": (NOW - timedelta(days=10)).timetuple(),
    }

    assert news_service._normalize_entry(stale, "Google News") is None


def test_yahoo_fallback_queries_are_symbol_based():
    """Yahoo 검색은 자유 문장 질의에 뉴스를 돌려주지 않으므로 기호 질의만 허용합니다."""
    for config in news_service.CATEGORY_SOURCES.values():
        assert config["yahoo_queries"]
        assert all(" " not in query for query in config["yahoo_queries"])


def test_publisher_particle_matches_final_consonant():
    assert news_service._with_subject_particle("연합뉴스") == "연합뉴스가"
    assert news_service._with_subject_particle("글로벌이코노믹") == "글로벌이코노믹이"
    assert news_service._with_subject_particle("초이스경제") == "초이스경제가"
    assert news_service._with_subject_particle("Reuters") == "Reuters가"
    assert news_service._with_subject_particle("") == ""


def test_fallback_summary_uses_natural_korean_particle():
    summary = news_service._fallback_summary("코스피 상승", "글로벌이코노믹", [])
    assert summary["summary"].startswith("글로벌이코노믹이 전한 금융 뉴스입니다.")


def _news_row(news_id: int, created_at: datetime, category: str = "kr_market") -> dict:
    return {
        "id": news_id,
        "title": f"코스피 관련 기사 {news_id}",
        "summary": "요약",
        "source_url": f"https://news.example.com/{news_id}",
        "source_name": "연합뉴스",
        "category": category,
        "importance": 3,
        "created_at": created_at.isoformat(),
    }


def test_prune_old_news_deletes_rows_older_than_retention():
    DB.tables["ai_news"].extend(
        [
            _news_row(1, NOW - timedelta(days=31)),
            _news_row(2, NOW - timedelta(days=45)),
            _news_row(3, NOW - timedelta(days=120)),
        ]
    )

    deleted = news_service.prune_old_news(days=30)

    assert deleted == 3
    assert DB.tables["ai_news"] == []


def test_prune_old_news_keeps_recent_rows():
    DB.tables["ai_news"].extend(
        [
            _news_row(1, NOW - timedelta(days=90)),
            _news_row(2, NOW - timedelta(days=29)),
            _news_row(3, NOW - timedelta(days=1)),
            _news_row(4, NOW),
        ]
    )

    deleted = news_service.prune_old_news(days=30)

    assert deleted == 1
    assert sorted(row["id"] for row in DB.tables["ai_news"]) == [2, 3, 4]


def test_prune_old_news_compares_kst_timestamps_by_instant():
    """save_news가 KST(+09:00)로 저장한 행도 UTC 기준 30일 보관 기간으로 판단해야 합니다."""
    kst = timezone(timedelta(hours=9))
    DB.tables["ai_news"].extend(
        [
            _news_row(1, (NOW - timedelta(days=31)).astimezone(kst)),
            _news_row(2, (NOW - timedelta(days=3)).astimezone(kst)),
        ]
    )

    deleted = news_service.prune_old_news(days=30)

    assert deleted == 1
    assert [row["id"] for row in DB.tables["ai_news"]] == [2]


def test_prune_old_news_is_a_noop_when_nothing_is_old():
    DB.tables["ai_news"].append(_news_row(1, NOW - timedelta(days=2)))

    assert news_service.prune_old_news(days=30) == 0
    assert len(DB.tables["ai_news"]) == 1


def test_fetch_and_save_news_prunes_old_rows_after_saving(monkeypatch):
    DB.tables["ai_news"].extend(
        [
            _news_row(1, NOW - timedelta(days=80)),
            _news_row(2, NOW - timedelta(days=40)),
            _news_row(3, NOW - timedelta(days=5)),
        ]
    )
    monkeypatch.setattr(
        news_service,
        "_fetch_category_news",
        lambda category: (
            [
                {
                    "title": CATEGORY_TITLES[category],
                    "link": f"https://news.google.com/rss/articles/{category}",
                    "publisher": "연합뉴스",
                    "relatedTickers": [],
                    "published_at": None,
                }
            ]
            if category == "kr_market"
            else [],
            0,
        ),
    )

    result = news_service.fetch_and_save_news()

    assert result["saved_count"] == 1
    assert result["pruned_count"] == 2
    remaining_dates = sorted(datetime.fromisoformat(row["created_at"]) for row in DB.tables["ai_news"])
    assert len(remaining_dates) == 2
    assert all(NOW - date < timedelta(days=30) for date in remaining_dates)


def test_prune_failure_does_not_break_news_ingestion(monkeypatch):
    original_table = DB.table

    def table_with_failing_delete(name):
        query = original_table(name)
        if name == "ai_news":

            def _raise(**kwargs):
                raise RuntimeError("delete is not allowed")

            query.delete = _raise
        return query

    monkeypatch.setattr(DB, "table", table_with_failing_delete)
    monkeypatch.setattr(
        news_service,
        "_fetch_category_news",
        lambda category: (
            [
                {
                    "title": CATEGORY_TITLES[category],
                    "link": f"https://news.google.com/rss/articles/{category}",
                    "publisher": "연합뉴스",
                    "relatedTickers": [],
                    "published_at": None,
                }
            ]
            if category == "kr_market"
            else [],
            0,
        ),
    )

    result = news_service.fetch_and_save_news()

    assert result["saved_count"] == 1
    assert result["pruned_count"] == 0
    assert len(DB.tables["ai_news"]) == 1


# --- 2026-12-05 중복 기사 재발 방지 -------------------------------------------
def _entry(title: str, link: str, publisher: str = "연합뉴스") -> dict:
    return {
        "title": title,
        "link": link,
        "publisher": publisher,
        "relatedTickers": [],
        "published_at": None,
    }


def test_google_news_tracking_parameter_is_ignored_when_comparing_urls():
    assert (
        news_service.canonical_url("https://news.google.com/rss/articles/AAA?oc=5&hl=ko")
        == "https://news.google.com/rss/articles/AAA"
    )
    assert (
        news_service.canonical_url("https://News.Google.com/rss/articles/AAA/")
        == "https://news.google.com/rss/articles/AAA"
    )


def test_same_story_already_saved_with_other_redirect_url_is_skipped(monkeypatch):
    """같은 기사가 다른 구글 뉴스 ID·매체명 꼬리표로 다시 들어와도 저장하지 않습니다."""
    DB.tables["ai_news"].append(
        {
            "id": 1,
            "title": "달러-원, 뉴욕장서 1,320원 초반대 거래",
            "source_url": "https://news.google.com/rss/articles/AAA?oc=5",
            "category": "fx_rate",
            "created_at": NOW.isoformat(),
        }
    )
    monkeypatch.setattr(
        news_service,
        "_fetch_category_news",
        lambda category: (
            [
                _entry(
                    "달러-원, 뉴욕장서 1,320원 초반대 거래 |",
                    "https://news.google.com/rss/articles/BBB",
                )
            ]
            if category == "fx_rate"
            else [],
            0,
        ),
    )

    result = news_service.fetch_and_save_news()

    assert result["saved_count"] == 0
    assert len(DB.tables["ai_news"]) == 1


def test_two_articles_with_same_generated_headline_are_saved_once(monkeypatch):
    """원문 제목이 달라도 Gemini 헤드라인이 같아지면 한 건만 저장합니다."""
    monkeypatch.setattr(
        news_service,
        "summarize_news",
        lambda title, publisher, tickers: {
            "headline": "코스피 5% 급락 마감",
            "summary": f"{publisher}가 전한 금융 뉴스입니다.",
            "importance": 4,
        },
    )
    monkeypatch.setattr(
        news_service,
        "_fetch_category_news",
        lambda category: (
            [
                _entry("코스피 급락, 오픈AI 쇼크", "https://news.example.com/one"),
                _entry("코스피 5%대 하락 마감", "https://news.example.com/two", "뉴스핌"),
            ]
            if category == "kr_market"
            else [],
            0,
        ),
    )

    result = news_service.fetch_and_save_news()

    assert result["saved_count"] == 1
    assert [row["title"] for row in DB.tables["ai_news"]] == ["코스피 5% 급락 마감"]


def test_prune_duplicate_news_keeps_only_the_newest_copy():
    DB.tables["ai_news"].extend(
        [
            {
                "id": 1,
                "title": "코스피 급락 마감",
                "source_url": "https://news.google.com/rss/articles/OLD",
                "created_at": (NOW - timedelta(hours=3)).isoformat(),
            },
            {
                "id": 2,
                "title": "코스피 급락 마감 |",
                "source_url": "https://news.google.com/rss/articles/NEW",
                "created_at": NOW.isoformat(),
            },
            {
                "id": 3,
                "title": "환율 1,320원",
                "source_url": "https://news.google.com/rss/articles/SAME",
                "created_at": (NOW - timedelta(minutes=5)).isoformat(),
            },
            {
                "id": 4,
                "title": "환율 1,320원대 마감",
                "source_url": "https://news.google.com/rss/articles/SAME?oc=5",
                "created_at": NOW.isoformat(),
            },
        ]
    )

    deleted = news_service.prune_duplicate_news()

    assert deleted == 2
    assert sorted(row["id"] for row in DB.tables["ai_news"]) == [2, 4]


def test_fetch_and_save_news_cleans_up_existing_duplicates(monkeypatch):
    """동시 수집으로 이미 들어간 중복 행도 다음 수집에서 스스로 정리됩니다."""
    DB.tables["ai_news"].extend(
        [
            {
                "id": 1,
                "title": "코스피 급락 마감",
                "source_url": "https://news.google.com/rss/articles/AAA",
                "created_at": (NOW - timedelta(hours=2)).isoformat(),
            },
            {
                "id": 2,
                "title": "코스피 급락 마감",
                "source_url": "https://news.google.com/rss/articles/AAA",
                "created_at": (NOW - timedelta(hours=1)).isoformat(),
            },
        ]
    )
    monkeypatch.setattr(news_service, "_fetch_category_news", lambda category: ([], 0))

    result = news_service.fetch_and_save_news()

    assert result["duplicates_removed"] == 1
    assert [row["id"] for row in DB.tables["ai_news"]] == [2]
