"""일일 브리핑의 리워드 포인트 유료 열람(정책·가격·원장 차감) 테스트.

검증하는 것
- 새 브리핑은 `access_type="points"`·`point_cost`로 발행되고, `point_cost` 컬럼이
  없는 운영 DB에서도 발행이 깨지지 않는지
- 기존에 무료로 발행된 브리핑도 배포 즉시 잠기는지(카테고리 기준 정책)
- 잠긴 글은 제목·미리보기·30초 요약 맛보기만 노출되고 본문은 숨는지
- 포인트 차감이 `point_ledger` 원장 1건으로만 기록되고, 재열람은 무료인지
- 잔액 부족·비로그인·관리자/프리미엄 예외가 올바르게 처리되는지
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import json

import pytest

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "sb_publishable_test")
os.environ.setdefault("SUPABASE_SECRET_KEY", "sb_secret_test")
os.environ.setdefault("JWT_SECRET", "insight-now-test-secret")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.security import create_access_token  # noqa: E402
from app.routers import posts as posts_router  # noqa: E402
from app.services import points, post_access, report_generator  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

api = FastAPI()
api.include_router(posts_router.router, prefix="/api")
client = TestClient(api)

KST = ZoneInfo("Asia/Seoul")
NOW = datetime(2026, 12, 5, 8, 5, tzinfo=KST)

REPORT_BODY = "\n".join(
    [
        "## 30초 요약",
        "- 직전 거래일 코스피는 5,241.55(-5.01%)로 마감했습니다.",
        "- 오픈AI 성장정체 우려가 기술주 투자심리를 눌렀습니다.",
        "- 휴장일에는 미국 증시와 변동성 지표를 확인합니다.",
        "",
        "## 다음 거래일 체크포인트",
        "코스피 5,200선과 환율 1,322.7원을 함께 봅니다.",
    ]
)

_SEQ = {"n": 0}


FAKE_REPORT_BODY = "\n".join(
    [
        "## 30초 요약",
        "- 직전 거래일 국내 증시는 큰 폭의 하락으로 마감했습니다.",
        "- 미국 기술주 약세와 성장 정체 우려가 투자심리를 눌렀습니다.",
        "",
        "## 다음 거래일 체크포인트",
        "- 개장 전 미국 지수와 환율 흐름을 먼저 확인합니다.",
        "- 코스피 지지선과 코스닥 낙폭이 줄어드는지 함께 살봅니다.",
        "",
        "## 확인할 위험",
        "- 금리와 환율 변동성이 커지면 관망이 필요한 구간입니다.",
        "- 확인되지 않은 수급 수치는 이번 판단에 쓰지 않았습니다.",
        "",
        "## 마무리",
        "- 휴장일에는 뉴스 흐름만 점검하고 무리한 판단을 미룹니다.",
        "- 다음 거래일 개장 전까지 확인할 항목을 미리 정리해 두면 판단이 흔들리지 않습니다.",
    ]
)


class _FakeResponse:
    def __init__(self, text: str) -> None:
        self.text = text


class _FakeModels:
    def generate_content(self, model, contents, config=None):  # noqa: ANN001
        return _FakeResponse(
            json.dumps(
                {
                    "title": "코스피 급락 속 다음 거래일 점검",
                    "preview": "직전 거래일 국내 증시가 큰 폭으로 하락했습니다. 다음 거래일 확인 항목을 정리합니다.",
                    "content": FAKE_REPORT_BODY,
                },
                ensure_ascii=False,
            )
        )


class _FakeGemini:
    def __init__(self) -> None:
        self.models = _FakeModels()


def _fake_gemini():
    return _FakeGemini()


def make_user(nickname: str, *, role: str = "free") -> dict:
    _SEQ["n"] += 1
    user_id = f"acct-{_SEQ['n']}"
    email = f"acct{_SEQ['n']}@example.com"
    DB.add_user(user_id, email, nickname, role)
    token = create_access_token({"sub": user_id, "role": role})
    return {
        "id": user_id,
        "nickname": nickname,
        "headers": {"Authorization": f"Bearer {token}"},
        "account": points.Account(
            key=f"user:{user_id}", nickname=nickname, user_id=user_id, email=email, role=role
        ),
    }


def seed_points(account: dict, amount: int) -> None:
    DB.tables["point_ledger"].append(
        {
            "id": len(DB.tables["point_ledger"]) + 1,
            "account_key": account["account"].key,
            "nickname": account["nickname"],
            "delta": amount,
            "action": "seed",
            "reason": "테스트 지급",
            "status": "posted",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    )


def seed_briefing(
    *,
    post_id: str = "post-briefing",
    title: str = "[휴장일] 코스피 5,241.55로 뚝…다음 거래일 점검",
    access_type: str = "free",
    category: str = "레포트",
    point_cost: int | None = None,
    content: str = REPORT_BODY,
) -> dict:
    row = {
        "id": post_id,
        "title": title,
        "preview": "직전 거래일 코스피는 5,241.55(-5.01%)를 기록하며 하락 마감했습니다.",
        "content": content,
        "category": category,
        "access_type": access_type,
        "is_published": True,
        "view_count": 0,
        "published_at": "2026-12-04T23:15:01+00:00",
        "created_at": "2026-12-04T23:15:03+00:00",
    }
    if point_cost is not None:
        row["point_cost"] = point_cost
    DB.tables["analysis_posts"].append(row)
    return row


def unlock_rows(account: dict) -> list[dict]:
    return [
        row
        for row in DB.tables["point_ledger"]
        if row.get("account_key") == account["account"].key
        and row.get("action") == post_access.UNLOCK_ACTION
    ]


def balance_of(account: dict) -> int:
    return points.balance(account["account"])


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    reset()
    posts_router.supabase = DB
    post_access.supabase = DB
    post_access.reset_probe()
    monkeypatch.setenv("BRIEFING_POINT_COST", "10")


# --- 정책·발행 ---------------------------------------------------------------


def test_point_cost_defaults_to_ten_and_env_can_change_it(monkeypatch):
    monkeypatch.delenv("BRIEFING_POINT_COST", raising=False)
    assert post_access.point_cost() == 10

    monkeypatch.setenv("BRIEFING_POINT_COST", "5")
    assert post_access.point_cost() == 5

    # 잘못된 값은 기본값으로, 극단값은 허용 범위로 보정합니다.
    monkeypatch.setenv("BRIEFING_POINT_COST", "abc")
    assert post_access.point_cost() == 10
    monkeypatch.setenv("BRIEFING_POINT_COST", "0")
    assert post_access.point_cost() == post_access.MIN_POINT_COST
    monkeypatch.setenv("BRIEFING_POINT_COST", "99999")
    assert post_access.point_cost() == post_access.MAX_POINT_COST


def test_new_briefing_is_published_as_points_paid(monkeypatch):
    monkeypatch.setattr(report_generator, "_now_kst", lambda: NOW)
    monkeypatch.setattr(report_generator, "_gemini_client", _fake_gemini)
    monkeypatch.setattr(report_generator, "_supabase_client", lambda: DB)
    monkeypatch.setattr(report_generator, "_edition_report_exists", lambda *args: False)
    monkeypatch.setattr(report_generator, "_latest_quality_report", lambda c: None)
    monkeypatch.setattr(report_generator, "_market_snapshot", lambda: [])
    monkeypatch.setattr(report_generator, "_recent_korean_news", lambda c: [])
    monkeypatch.setattr(report_generator, "_hide_legacy_placeholder_reports", lambda c: 0)

    # 이미 무료로 남아 있는 지난 브리핑
    seed_briefing(post_id="old-free")

    result = report_generator.generate_and_upload_report(force=True, edition="pre_open")

    assert result["status"] == "published"
    published = [
        row
        for row in DB.tables["analysis_posts"]
        if row.get("id") != "old-free"
    ][0]
    assert published["access_type"] == post_access.STORED_POINTS_ACCESS
    assert published["point_cost"] == 10
    # 기존 무료 브리핑도 같은 정책으로 정리됩니다.
    assert result["briefing_policy"]["updated"] == 1
    old = next(row for row in DB.tables["analysis_posts"] if row["id"] == "old-free")
    assert old["access_type"] == post_access.STORED_POINTS_ACCESS
    assert old["point_cost"] == 10


def test_publish_survives_missing_point_cost_column(monkeypatch):
    DB.post_point_cost_column = False
    post_access.reset_probe()
    monkeypatch.setattr(report_generator, "_now_kst", lambda: NOW)
    monkeypatch.setattr(report_generator, "_gemini_client", _fake_gemini)
    monkeypatch.setattr(report_generator, "_supabase_client", lambda: DB)
    monkeypatch.setattr(report_generator, "_edition_report_exists", lambda *args: False)
    monkeypatch.setattr(report_generator, "_latest_quality_report", lambda c: None)
    monkeypatch.setattr(report_generator, "_market_snapshot", lambda: [])
    monkeypatch.setattr(report_generator, "_recent_korean_news", lambda c: [])
    monkeypatch.setattr(report_generator, "_hide_legacy_placeholder_reports", lambda c: 0)
    seed_briefing(post_id="old-free")

    result = report_generator.generate_and_upload_report(force=True, edition="pre_open")

    assert result["status"] == "published"
    assert result["briefing_policy"]["point_cost_column"] is False
    published = [row for row in DB.tables["analysis_posts"] if row.get("id") != "old-free"][0]
    assert published["access_type"] == post_access.STORED_POINTS_ACCESS
    assert "point_cost" not in published
    old = next(row for row in DB.tables["analysis_posts"] if row["id"] == "old-free")
    assert old["access_type"] == post_access.STORED_POINTS_ACCESS


def test_briefing_policy_does_not_touch_normal_posts():
    seed_briefing(post_id="b1")
    seed_briefing(post_id="free-note", category="공지", title="서비스 점검 안내", access_type="free")

    result = post_access.apply_paid_policy(DB)

    assert result["updated"] == 1
    note = next(row for row in DB.tables["analysis_posts"] if row["id"] == "free-note")
    assert note["access_type"] == "free"


# --- 잠금 화면 ---------------------------------------------------------------


def test_feed_marks_existing_free_briefing_as_locked_with_price():
    """배포 즉시 기존 무료 브리핑(최신 [휴장일])도 잠겨야 합니다."""
    seed_briefing()

    response = client.get("/api/posts/feed/latest")

    assert response.status_code == 200
    report = response.json()["reports"][0]
    assert report["access_type"] == post_access.ACCESS_POINTS
    assert report["point_cost"] == 10
    assert report["is_locked"] is True
    assert report["is_unlocked"] is False
    assert report["preview"]
    assert "content" not in report


def test_feed_marks_unlocked_briefing_for_owner():
    user = make_user("브리핑독자")
    seed_points(user, 30)
    seed_briefing()

    assert client.post("/api/posts/post-briefing/unlock", headers=user["headers"]).status_code == 200

    report = client.get("/api/posts/feed/latest", headers=user["headers"]).json()["reports"][0]
    assert report["is_locked"] is False
    assert report["is_unlocked"] is True

    # 다른 사용자에게는 여전히 잠겨 있습니다.
    other = client.get("/api/posts/feed/latest", headers=make_user("다른독자")["headers"])
    assert other.json()["reports"][0]["is_locked"] is True


def test_detail_hides_body_and_shows_summary_teaser():
    seed_briefing()

    response = client.get("/api/posts/post-briefing")

    assert response.status_code == 200
    body = response.json()
    assert body["is_locked"] is True
    assert body["access_type"] == post_access.ACCESS_POINTS
    assert body["point_cost"] == 10
    assert body["required_points"] == 10
    assert "content" not in body
    assert "코스피는 5,241.55(-5.01%)로 마감했습니다." in body["teaser"]
    assert body["teaser"].count("\n") == 0
    assert body["message"].endswith("브리핑입니다.")


def test_free_post_is_not_locked():
    seed_briefing(post_id="notice", category="공지", title="서비스 점검 안내", access_type="free")

    response = client.get("/api/posts/notice")

    assert response.status_code == 200
    assert response.json()["access_type"] == "free"
    assert response.json()["content"]


# --- 포인트 차감 -------------------------------------------------------------


def test_unlock_charges_ledger_once_and_reopens_free():
    user = make_user("포인트독자")
    seed_points(user, 30)
    seed_briefing()

    response = client.post("/api/posts/post-briefing/unlock", headers=user["headers"])

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "unlocked"
    assert body["charged"] == 10
    assert body["balance"] == 20
    assert body["post"]["is_unlocked"] is True
    assert body["post"]["content"].startswith("## 30초 요약")

    rows = unlock_rows(user)
    assert len(rows) == 1
    assert rows[0]["delta"] == -10
    assert rows[0]["dedupe_key"] == post_access.unlock_key(user["account"].key, "post-briefing")
    assert rows[0]["metadata"]["post_id"] == "post-briefing"

    # 재열람: 차감 없음, 원장 1건 그대로
    again = client.post("/api/posts/post-briefing/unlock", headers=user["headers"])
    assert again.status_code == 200
    assert again.json()["status"] == "already_unlocked"
    assert again.json()["charged"] == 0
    assert again.json()["balance"] == 20
    assert len(unlock_rows(user)) == 1

    # 상세 본문도 열람 가능
    detail = client.get("/api/posts/post-briefing", headers=user["headers"])
    assert detail.json()["is_unlocked"] is True
    assert "content" in detail.json()
    assert len(unlock_rows(user)) == 1


def test_ledger_dedupe_key_prevents_double_charge():
    user = make_user("동시요청")
    seed_points(user, 30)
    account = user["account"]
    key = post_access.unlock_key(account.key, "post-briefing")

    points.append_points(account, -10, post_access.UNLOCK_ACTION, min_balance=0, dedupe_key=key)
    with pytest.raises(points.DuplicateEntry):
        points.append_points(account, -10, post_access.UNLOCK_ACTION, min_balance=0, dedupe_key=key)

    assert balance_of(user) == 20


def test_unlock_returns_402_when_points_are_short():
    user = make_user("가난한독자")
    seed_points(user, 4)
    seed_briefing()

    response = client.post("/api/posts/post-briefing/unlock", headers=user["headers"])

    assert response.status_code == 402
    detail = response.json()["detail"]
    assert detail["code"] == "INSUFFICIENT_POINTS"
    assert detail["required_points"] == 10
    assert detail["balance"] == 4
    assert detail["shortage"] == 6
    assert balance_of(user) == 4
    assert unlock_rows(user) == []


def test_unlock_requires_login():
    seed_briefing()

    response = client.post("/api/posts/post-briefing/unlock")

    assert response.status_code == 401
    assert unlock_rows({"account": points.Account(key="user:none", nickname="x")}) == []


def test_admin_and_premium_read_for_free():
    seed_briefing()
    admin = make_user("관리자", role="admin")
    premium = make_user("구독자", role="premium")

    detail = client.get("/api/posts/post-briefing", headers=admin["headers"])
    assert detail.json()["is_unlocked"] is True
    assert detail.json()["unlocked_by"] == "premium"

    unlocked = client.post("/api/posts/post-briefing/unlock", headers=premium["headers"])
    assert unlocked.status_code == 200
    assert unlocked.json()["status"] == "premium"
    assert unlocked.json()["charged"] == 0
    assert unlock_rows(premium) == []


def test_stored_point_cost_wins_over_env(monkeypatch):
    monkeypatch.setenv("BRIEFING_POINT_COST", "10")
    seed_briefing(access_type="paid_single", point_cost=7)

    response = client.get("/api/posts/feed/latest")

    assert response.json()["reports"][0]["point_cost"] == 7


def test_listing_does_not_charge_and_reports_purchase_state():
    user = make_user("목록독자")
    seed_points(user, 30)
    seed_briefing()

    first = client.get("/api/posts/", headers=user["headers"]).json()["posts"][0]
    assert first["is_locked"] is True
    assert first["is_purchased"] is False
    assert balance_of(user) == 30

    client.post("/api/posts/post-briefing/unlock", headers=user["headers"])
    second = client.get("/api/posts/", headers=user["headers"]).json()["posts"][0]
    assert second["is_purchased"] is True


def test_unlock_never_leaks_toss_single_post_body():
    """단건 결제 글은 `/unlock`으로 우회해 본문을 받을 수 없어야 합니다."""
    user = make_user("우회시도")
    seed_points(user, 100)
    seed_briefing(
        post_id="paid-single",
        category="분석",
        title="단건 결제 리포트",
        access_type="paid_single",
    )
    DB.tables["analysis_posts"][0]["single_price"] = 3000

    response = client.post("/api/posts/paid-single/unlock", headers=user["headers"])

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "not_charged"
    assert body["charged"] == 0
    assert body["post"]["is_locked"] is True
    assert "content" not in body["post"]
    assert balance_of(user) == 100

    detail = client.get("/api/posts/paid-single")
    assert "content" not in detail.json()


def test_teaser_falls_back_to_first_paragraph():
    text = "## 코스피 마감\n\n코스피는 5,241.55로 마감했습니다. 다음 날 확인이 필요합니다."

    teaser = post_access.teaser(text)

    assert teaser.startswith("코스피는 5,241.55로 마감했습니다.")
    assert len(post_access.teaser("가" * 600)) <= post_access.TEASER_MAX_CHARS
