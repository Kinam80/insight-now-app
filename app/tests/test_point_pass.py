"""포인트 월 패스(인앱 포인트로 30일 레포트 열람) 테스트.

검증하는 것
- 가격·기간이 환경변수로 조정되고 극단값이 보정되는지
- 구매가 `point_ledger` 1건(음수 델타)으로만 기록되고 잔액이 줄어드는지
- 같은 요청을 두 번 보내도 **두 번 차감되지 않는지**(더블 클릭)
- 패스가 살아 있을 때 사면 만료일부터 연장되는지
- 만료되면 권한이 자동으로 사라지는지(role 플래그처럼 되돌리는 코드가 없어도)
- 잔액 부족 → 402, 비로그인 → 401, 패스 보유자는 포인트 차감 없이 브리핑 열람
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
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.security import create_access_token  # noqa: E402
from app.routers import payments as payments_router  # noqa: E402
from app.routers import posts as posts_router  # noqa: E402
from app.services import point_pass, points, post_access  # noqa: E402
from app.services.points import Account  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

api = FastAPI()
api.include_router(payments_router.router, prefix="/api")
api.include_router(posts_router.router, prefix="/api")
client = TestClient(api)

_SEQ = {"n": 0}
BRIEFING = {
    "id": "brief-1",
    "title": "[장중] 코스피 5,241.55 …오후 관전 포인트",
    "preview": "오전 하락 뒤 반등 여부를 봅니다.",
    "content": "## 30초 요약\n- 지수가 5,241.55까지 밀렸습니다.\n\n## 다음 회차 체크리스트\n- 환율 1,322.7원",
    "category": "레포트",
    "access_type": post_access.STORED_POINTS_ACCESS,
    "point_cost": 10,
}


def make_account(nickname: str, *, role: str = "free", balance: int = 0) -> dict:
    _SEQ["n"] += 1
    user_id = f"pass-{_SEQ['n']}"
    email = f"pass{_SEQ['n']}@example.com"
    DB.add_user(user_id, email, nickname, role)
    if balance:
        seed_points(user_id, nickname, balance)
    token = create_access_token({"sub": user_id, "role": role})
    return {
        "id": user_id,
        "nickname": nickname,
        "headers": {"Authorization": f"Bearer {token}"},
        "account": Account(
            key=f"user:{user_id}", nickname=nickname, user_id=user_id, email=email, role=role
        ),
    }


def seed_points(user_id: str, nickname: str, amount: int, *, when: datetime | None = None) -> None:
    DB.tables["point_ledger"].append(
        {
            "id": len(DB.tables["point_ledger"]) + 1,
            "account_key": f"user:{user_id}",
            "nickname": nickname,
            "delta": amount,
            "action": "seed",
            "reason": "테스트 지급",
            "status": "posted",
            "created_at": (when or datetime.now(timezone.utc)).isoformat(),
        }
    )


def pass_rows(account: Account) -> list[dict]:
    return [
        row
        for row in DB.tables["point_ledger"]
        if row.get("account_key") == account.key and row.get("action") == point_pass.PASS_ACTION
    ]


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    reset()
    point_pass.supabase = DB
    post_access.supabase = DB
    posts_router.supabase = DB
    post_access.reset_probe()
    monkeypatch.setenv("REPORT_PASS_POINT_COST", "1000")
    monkeypatch.setenv("REPORT_PASS_DAYS", "30")


# --- 가격·기간 ---------------------------------------------------------------


def test_env_overrides_price_and_period(monkeypatch):
    monkeypatch.delenv("REPORT_PASS_POINT_COST", raising=False)
    monkeypatch.delenv("REPORT_PASS_DAYS", raising=False)
    assert point_pass.pass_cost() == point_pass.DEFAULT_COST == 1000
    assert point_pass.pass_days() == point_pass.DEFAULT_DAYS == 30

    monkeypatch.setenv("REPORT_PASS_POINT_COST", "300")
    monkeypatch.setenv("REPORT_PASS_DAYS", "14")
    assert point_pass.pass_cost() == 300
    assert point_pass.pass_days() == 14

    monkeypatch.setenv("REPORT_PASS_POINT_COST", "abc")
    monkeypatch.setenv("REPORT_PASS_DAYS", "0")
    assert point_pass.pass_cost() == point_pass.DEFAULT_COST
    assert point_pass.pass_days() == point_pass.MIN_DAYS


# --- 구매 -------------------------------------------------------------------


def test_purchase_deducts_points_and_activates_pass():
    user = make_account("패스구매자", balance=2000)

    result = point_pass.purchase(user["account"])

    assert result["status"] == "purchased"
    assert result["charged"] == 1000
    assert points.balance(user["account"]) == 1000
    assert result["pass"]["active"] is True
    assert result["pass"]["days_left"] == 30
    rows = pass_rows(user["account"])
    assert len(rows) == 1
    assert rows[0]["delta"] == -1000
    assert rows[0]["metadata"]["days"] == 30

    state = point_pass.status(user["account"])
    expires = datetime.fromisoformat(state["expires_at"])
    assert timedelta(days=29, hours=23) < expires - datetime.now(timezone.utc) <= timedelta(days=30)


def test_double_click_is_charged_once():
    user = make_account("연타구매자", balance=2000)

    first = point_pass.purchase(user["account"])
    second = point_pass.purchase(user["account"])

    assert first["charged"] == 1000
    assert second["charged"] == 0
    assert second["status"] == "already_active"
    assert points.balance(user["account"]) == 1000
    assert len(pass_rows(user["account"])) == 1


def test_buying_again_while_active_extends_from_expiry(monkeypatch):
    monkeypatch.setattr(point_pass, "PURCHASE_COOLDOWN_SECONDS", 0)
    user = make_account("연장구매자", balance=4000)
    now = datetime.now(timezone.utc)

    point_pass.purchase(user["account"], now)
    later = now + timedelta(days=10)
    point_pass.purchase(user["account"], later)

    state = point_pass.status(user["account"], later)
    expires = datetime.fromisoformat(state["expires_at"])
    # 첫 구매 만료일(now+30일)부터 30일 더 = now+60일
    assert abs((expires - (now + timedelta(days=60))).total_seconds()) < 5
    assert state["days_left"] == 50
    assert len(pass_rows(user["account"])) == 2


def test_insufficient_balance_raises():
    user = make_account("부족한구매자", balance=100)

    with pytest.raises(points.InsufficientPoints):
        point_pass.purchase(user["account"])
    assert pass_rows(user["account"]) == []


def test_expired_pass_is_inactive():
    user = make_account("만료자", balance=600)
    old = datetime.now(timezone.utc) - timedelta(days=40)
    DB.tables["point_ledger"].append(
        {
            "id": len(DB.tables["point_ledger"]) + 1,
            "account_key": user["account"].key,
            "nickname": user["nickname"],
            "delta": -1000,
            "action": point_pass.PASS_ACTION,
            "reason": "지난달 패스",
            "status": "posted",
            "dedupe_key": "old-pass",
            "created_at": old.isoformat(),
        }
    )

    state = point_pass.status(user["account"])

    assert state["active"] is False
    assert state["days_left"] == 0
    assert state["purchase_count"] == 1


def test_reversed_purchase_does_not_grant_pass():
    user = make_account("취소자", balance=600)
    DB.tables["point_ledger"].append(
        {
            "id": len(DB.tables["point_ledger"]) + 1,
            "account_key": user["account"].key,
            "nickname": user["nickname"],
            "delta": -1000,
            "action": point_pass.PASS_ACTION,
            "status": "reversed",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    )

    assert point_pass.is_active(user["account"]) is False


# --- 브리핑 열람 권한 연결 ------------------------------------------------------


def test_pass_holder_reads_briefing_without_charging():
    user = make_account("패스독자", balance=1000)
    point_pass.purchase(user["account"])

    view = post_access.view_for(dict(BRIEFING), user["account"])
    result = post_access.unlock(user["account"], dict(BRIEFING))

    assert view["is_unlocked"] is True
    assert view["unlocked_by"] == "point_pass"
    assert result["charged"] == 0
    assert result["status"] == "point_pass"
    assert post_access.unlocked_post_ids(user["account"]) == set()


def test_without_pass_briefing_is_locked_and_charged():
    user = make_account("일반독자", balance=1000)

    view = post_access.view_for(dict(BRIEFING), user["account"])
    result = post_access.unlock(user["account"], dict(BRIEFING))

    assert view["is_locked"] is True
    assert result["charged"] == 10
    assert points.balance(user["account"]) == 990


def test_expired_pass_locks_briefing_again():
    user = make_account("만료독자", balance=1000)
    DB.tables["point_ledger"].append(
        {
            "id": len(DB.tables["point_ledger"]) + 1,
            "account_key": user["account"].key,
            "nickname": user["nickname"],
            "delta": -1000,
            "action": point_pass.PASS_ACTION,
            "status": "posted",
            "dedupe_key": "expired-pass",
            "created_at": (datetime.now(timezone.utc) - timedelta(days=31)).isoformat(),
        }
    )

    view = post_access.view_for(dict(BRIEFING), user["account"])

    assert view["is_locked"] is True


# --- API -------------------------------------------------------------------


def test_api_reports_status_and_purchases():
    user = make_account("API구매자", balance=1300)

    status_response = client.get("/api/payments/point-pass", headers=user["headers"])
    assert status_response.status_code == 200
    body = status_response.json()
    assert body["active"] is False
    assert body["cost"] == 1000
    assert body["days"] == 30
    assert body["can_purchase"] is True

    buy = client.post("/api/payments/point-pass", headers=user["headers"])
    assert buy.status_code == 200
    purchased = buy.json()
    assert purchased["status"] == "purchased"
    assert purchased["charged"] == 1000
    assert purchased["pass"]["active"] is True

    after = client.get("/api/payments/point-pass", headers=user["headers"]).json()
    assert after["active"] is True
    assert after["expires_at"] is not None
    assert after["balance"] == 300


def test_api_returns_402_when_points_are_short():
    user = make_account("API부족", balance=100)

    response = client.post("/api/payments/point-pass", headers=user["headers"])

    assert response.status_code == 402
    detail = response.json()["detail"]
    assert detail["code"] == "INSUFFICIENT_POINTS"
    assert detail["required_points"] == 1000
    assert detail["balance"] == 100
    assert detail["shortage"] == 900


def test_api_requires_login():
    response = client.post("/api/payments/point-pass")
    assert response.status_code == 401


def test_feed_shows_pass_state_and_unlocked_by():
    """홈 피드가 패스 상태와 '패스로 열람' 표시를 함께 돌려주는지(2단계 UI 연결점)."""
    DB.tables["analysis_posts"].append(
        {
            "id": "feed-1",
            "title": "[장중] 코스피 5,241.55 …오후 관전 포인트",
            "preview": "오전 하락 뒤 반등 여부를 봅니다.",
            "content": BRIEFING["content"],
            "category": "레포트",
            "access_type": post_access.STORED_POINTS_ACCESS,
            "point_cost": 10,
            "is_published": True,
            "view_count": 0,
            "published_at": "2026-12-11T03:00:00+00:00",
            "created_at": "2026-12-11T03:00:01+00:00",
        }
    )
    user = make_account("피드독자", balance=1800)

    before = client.get("/api/posts/feed/latest", headers=user["headers"]).json()
    assert before["reports"][0]["is_locked"] is True
    assert before["point_pass"]["active"] is False

    client.post("/api/payments/point-pass", headers=user["headers"])
    after = client.get("/api/posts/feed/latest", headers=user["headers"]).json()

    assert after["reports"][0]["is_unlocked"] is True
    assert after["reports"][0]["unlocked_by"] == "point_pass"
    assert after["point_pass"]["active"] is True
    assert after["point_pass"]["days_left"] == 30

    anonymous = client.get("/api/posts/feed/latest").json()
    assert anonymous["point_pass"] is None
    assert anonymous["reports"][0]["is_locked"] is True
