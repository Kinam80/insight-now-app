"""이미 발행된 중복 휴장일 브리핑 정리(제목에 날짜 붙이기)를 검증합니다.

원칙: 삭제·비공개 전환 없이 제목만 바꾸고, 포인트 열람 권한은 그대로 둡니다.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "sb_publishable_test")
os.environ.setdefault("SUPABASE_SECRET_KEY", "sb_secret_test")
os.environ.setdefault("JWT_SECRET", "insight-now-test-secret")

from app.services.briefing_repair import repair_duplicate_closed_day_titles  # noqa: E402
from app.tests.fake_supabase import FakeSupabase  # noqa: E402

KST = ZoneInfo("Asia/Seoul")
TITLE = "[휴장일] 코스피 5,241로 급락, 오픈AI 충격…개장 전 점검할 3가지"


def _post(post_id: str, published_at: str, title: str = TITLE) -> dict:
    return {
        "id": post_id,
        "title": title,
        "preview": "요약",
        "content": "본문",
        "category": "레포트",
        "access_type": "paid_single",
        "is_published": True,
        "published_at": published_at,
        "created_at": published_at,
    }


def _db(*posts: dict) -> FakeSupabase:
    db = FakeSupabase()
    db.tables["analysis_posts"].extend(posts)
    return db


def test_newest_duplicate_gets_its_publish_date_in_the_title():
    db = _db(
        _post("newer", "2026-12-05T15:56:15+00:00"),
        _post("older", "2026-12-05T01:37:20+00:00"),
    )

    result = repair_duplicate_closed_day_titles(
        db, now=datetime(2026, 12, 6, 5, 0, tzinfo=KST)
    )

    assert result["updated"] == 1
    newer = next(row for row in db.tables["analysis_posts"] if row["id"] == "newer")
    older = next(row for row in db.tables["analysis_posts"] if row["id"] == "older")
    # 2026-12-05T15:56Z = 2026-12-06 00:56 KST → 제목에 12/6
    assert newer["title"] == TITLE.replace("[휴장일]", "[휴장일·12/6]")
    # 더 오래된 글과 나머지 필드는 손대지 않습니다.
    assert older["title"] == TITLE
    assert newer["content"] == "본문"
    assert newer["access_type"] == "paid_single"
    assert newer["is_published"] is True
    assert newer["published_at"] == "2026-12-05T15:56:15+00:00"


def test_repair_is_idempotent():
    db = _db(
        _post("newer", "2026-12-05T15:56:15+00:00"),
        _post("older", "2026-12-05T01:37:20+00:00"),
    )
    now = datetime(2026, 12, 6, 5, 0, tzinfo=KST)

    first = repair_duplicate_closed_day_titles(db, now=now)
    second = repair_duplicate_closed_day_titles(db, now=now)

    assert first["updated"] == 1
    assert second["updated"] == 0
    assert second["reason"] == "already_dated"


def test_different_titles_are_left_alone():
    db = _db(
        _post("newer", "2026-12-05T15:56:15+00:00", "[휴장일] 코스닥 711선까지 밀려"),
        _post("older", "2026-12-05T01:37:20+00:00"),
    )

    result = repair_duplicate_closed_day_titles(
        db, now=datetime(2026, 12, 6, 5, 0, tzinfo=KST)
    )

    assert result["updated"] == 0
    assert all(row["title"].startswith("[휴장일] ") for row in db.tables["analysis_posts"])


def test_duplicate_far_apart_is_not_touched():
    db = _db(
        _post("newer", "2026-12-05T15:56:15+00:00"),
        _post("older", "2026-12-01T01:37:20+00:00"),
    )

    result = repair_duplicate_closed_day_titles(
        db, now=datetime(2026, 12, 6, 5, 0, tzinfo=KST)
    )

    assert result["updated"] == 0
    assert result["reason"] == "no_duplicate_in_window"


def test_single_closed_day_post_is_untouched():
    db = _db(_post("only", "2026-12-05T15:56:15+00:00"))

    result = repair_duplicate_closed_day_titles(
        db, now=datetime(2026, 12, 6, 5, 0, tzinfo=KST)
    )

    assert result["updated"] == 0
    assert result["reason"] == "no_duplicate"


def test_old_posts_without_published_at_do_not_hide_the_duplicate():
    """운영 DB에는 `published_at`이 비어 있는 옛 레포트가 114건 있습니다.

    PostgREST는 `DESC` 정렬에서 NULL을 먼저 돌려주므로, 정렬만 믿으면 최근 브리핑이
    조회 창 밖으로 밀려 정리 작업이 아무것도 못 합니다. NULL은 뒤로 보내야 합니다.
    """
    db = FakeSupabase()
    for index in range(30):
        db.tables["analysis_posts"].append(
            {
                "id": f"legacy-{index}",
                "title": f"월가 야간 브리핑 {index}",
                "category": "레포트",
                "is_published": True,
                "published_at": None,
                "created_at": "2026-07-13T07:32:01+00:00",
            }
        )
    db.tables["analysis_posts"].extend(
        [
            _post("newer", "2026-12-05T15:56:15+00:00"),
            _post("older", "2026-12-05T01:37:20+00:00"),
        ]
    )

    result = repair_duplicate_closed_day_titles(
        db, now=datetime(2026, 12, 6, 5, 0, tzinfo=KST)
    )

    assert result["updated"] == 1
    assert result["id"] == "newer"
    assert result["after"] == TITLE.replace("[휴장일]", "[휴장일·12/6]")
