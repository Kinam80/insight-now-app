"""`/api/automation/status`가 프로세스 밖에서 발행된 브리핑도 반영하는지 검증합니다.

Render 메모리 상태는 재시작·GitHub Actions 발행을 알지 못해, 실제로는 발행이
끝났는데 화면에 `daily_reports.state: "not_started"`가 남았습니다
(2026-12-05 15:56Z 발행 · 2026-12-06 04:57 KST 확인).
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "sb_publishable_test")
os.environ.setdefault("SUPABASE_SECRET_KEY", "sb_secret_test")
os.environ.setdefault("JWT_SECRET", "insight-now-test-secret")

from app.services import automation_status  # noqa: E402
from app.tests.fake_supabase import FakeSupabase  # noqa: E402


def _db_with_report(published_at: str) -> FakeSupabase:
    db = FakeSupabase()
    db.tables["analysis_posts"].append(
        {
            "id": "1f96cb56",
            "title": "[휴장일·12/6] 코스피 5,241로 급락",
            "category": "레포트",
            "is_published": True,
            "published_at": published_at,
            "created_at": published_at,
        }
    )
    return db


def test_not_started_is_filled_from_latest_published_report():
    db = _db_with_report("2026-12-05T15:56:15+00:00")

    snapshot = automation_status.snapshot({"daily_reports": {"state": "not_started"}}, db)

    job = snapshot["daily_reports"]
    assert job["state"] == "success"
    assert job["source"] == "published_report"
    assert job["id"] == "1f96cb56"
    assert job["previous_state"] == "not_started"


def test_memory_status_newer_than_report_is_kept():
    db = _db_with_report("2026-12-05T15:56:15+00:00")
    updated = "2026-12-05T16:30:00+00:00"

    snapshot = automation_status.snapshot(
        {"daily_reports": {"state": "skipped", "reason": "edition_already_published", "updated_at": updated}},
        db,
    )

    assert snapshot["daily_reports"]["state"] == "skipped"
    assert snapshot["daily_reports"]["reason"] == "edition_already_published"


def test_memory_status_older_than_report_is_replaced():
    db = _db_with_report("2026-12-05T15:56:15+00:00")
    older = (datetime(2026, 12, 5, 15, 0, tzinfo=timezone.utc)).isoformat()

    snapshot = automation_status.snapshot(
        {"daily_reports": {"state": "failed", "error_type": "Timeout", "updated_at": older}}, db
    )

    assert snapshot["daily_reports"]["state"] == "success"
    assert snapshot["daily_reports"]["previous_state"] == "failed"


def test_without_any_report_state_stays_not_started():
    db = FakeSupabase()

    snapshot = automation_status.snapshot({"daily_reports": {"state": "not_started"}}, db)

    assert snapshot["daily_reports"] == {"state": "not_started"}


def test_other_jobs_are_passed_through():
    db = _db_with_report((datetime.now(timezone.utc) - timedelta(hours=1)).isoformat())

    snapshot = automation_status.snapshot(
        {"news": {"state": "success", "saved_count": 4}, "daily_reports": {"state": "not_started"}},
        db,
    )

    assert snapshot["news"] == {"state": "success", "saved_count": 4}
