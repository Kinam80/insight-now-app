"""관리자 게임 칩 조정(`/api/admin/community/chips`·`/community/balances`) 테스트.

다루는 사고:
- 사용자가 관리자 콘솔에서 자기 명예 포인트를 99,990으로 올렸는데 폰의 **게임 칩**은
  그대로였음. 명예 포인트(`point_ledger`)와 게임 칩(`chip_ledger`)은 분리된 원장이라
  포인트 조정이 칩에 닿지 않고, 관리자용 칩 조정 기능도 없었음.
- 관리자 콘솔 `adjustPoints()` 토스트가 응답의 `profile` 키만 읽어 오류로 보이던 문제
  (이제 서버가 `nickname`·`adjusted`·`points`를 최상위에도 돌려줌).

핵심 계약
- 칩 조정은 `chip_ledger`에만 `admin_adjustment`로 기록되고 `point_ledger`는 그대로입니다.
- 차감은 현재 잔액을 넘지 않고, 잔액이 0이면 422(한국어 메시지)입니다.
- 관리자 인증(JWT + DB role=admin) 없이는 401/403입니다.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "sb_publishable_test")
os.environ.setdefault("SUPABASE_SECRET_KEY", "sb_secret_test")
os.environ.setdefault("JWT_SECRET", "insight-now-test-secret")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.security import create_access_token  # noqa: E402
from app.routers import admin as admin_router  # noqa: E402
from app.services import auth_service  # noqa: E402
from app.tests import fake_env  # noqa: E402,F401 - 환경변수·인메모리 Supabase 연결
from app.tests.fake_env import DB, reset  # noqa: E402

ADMIN_EMAIL = "hancum2@gmail.com"

app = FastAPI()
app.include_router(admin_router.router, prefix="/api")
client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    # fake_env.DB는 chips/points 모듈에 이미 연결돼 있어 원장 하나로 검증합니다.
    # chip_balances/point_balances 뷰는 fake_supabase가 원장에서 계산하므로
    # tables에 직접 넣지 않습니다(넣으면 잔액이 0으로 고정됩니다).
    reset()
    monkeypatch.setattr(admin_router, "supabase", DB)
    monkeypatch.setattr(auth_service, "supabase_admin", DB)
    return DB


def add_admin(user_id: str = "admin-1", email: str = ADMIN_EMAIL) -> dict:
    DB.tables["users"].append(
        {"id": user_id, "email": email, "nickname": "관리자", "role": "admin"}
    )
    token = create_access_token({"sub": user_id, "role": "admin", "email": email})
    return {"Authorization": f"Bearer {token}"}


def add_member(user_id: str = "m-1", nickname: str = "기남투자") -> dict:
    DB.tables["users"].append(
        {"id": user_id, "email": f"{user_id}@example.com", "nickname": nickname, "role": "free"}
    )
    return {"id": user_id, "nickname": nickname, "account_key": f"user:{user_id}"}


def member_headers(user_id: str = "m-1") -> dict:
    return {"Authorization": f"Bearer {create_access_token({'sub': user_id, 'role': 'free'})}"}


# --- 인증 ---------------------------------------------------------------


def test_chip_endpoints_require_admin_login():
    member = add_member()

    response = client.post(
        "/api/admin/community/chips",
        json={"nickname": member["nickname"], "delta": 100, "reason": "테스트"},
    )
    assert response.status_code == 401
    assert client.get(f"/api/admin/community/balances?nickname={member['nickname']}").status_code == 401


def test_non_admin_cannot_adjust_chips():
    member = add_member()

    response = client.post(
        "/api/admin/community/chips",
        json={"nickname": member["nickname"], "delta": 100, "reason": "테스트"},
        headers=member_headers(),
    )

    assert response.status_code == 403
    assert DB.chip_rows() == []
    assert client.get(
        f"/api/admin/community/balances?nickname={member['nickname']}", headers=member_headers()
    ).status_code == 403


# --- 칩 증가·차감 -------------------------------------------------------


def test_admin_adds_chips_and_reports_both_balances():
    member = add_member()
    headers = add_admin()

    first = client.get(
        f"/api/admin/community/balances?nickname={member['nickname']}", headers=headers
    )
    assert first.status_code == 200, first.text
    starter = first.json()
    assert starter["chip_balance"] == 500  # 시작 칩은 첫 조회에서 한 번만 지급
    assert starter["point_balance"] == 0

    response = client.post(
        "/api/admin/community/chips",
        json={"nickname": member["nickname"], "delta": 10000, "reason": "제보 보상 칩"},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["nickname"] == member["nickname"]
    assert body["adjusted"] == 10000
    assert body["chip_balance"] == 10500
    assert body["point_balance"] == 0
    assert body["level"] >= 1 and body["title"]

    rows = [row for row in DB.chip_rows(member["account_key"]) if row["action"] == "admin_adjustment"]
    assert len(rows) == 1
    assert rows[0]["delta"] == 10000
    assert rows[0]["reason"] == "관리자 조정: 제보 보상 칩"


def test_admin_deducts_chips():
    member = add_member()
    headers = add_admin()
    client.get(f"/api/admin/community/balances?nickname={member['nickname']}", headers=headers)

    response = client.post(
        "/api/admin/community/chips",
        json={"nickname": member["nickname"], "delta": -300, "reason": "오지급 회수"},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["adjusted"] == -300
    assert body["chip_balance"] == 200
    assert DB.chip_balance_of(member["account_key"]) == 200


def test_deduction_is_capped_at_current_balance():
    member = add_member()
    headers = add_admin()
    client.get(f"/api/admin/community/balances?nickname={member['nickname']}", headers=headers)

    response = client.post(
        "/api/admin/community/chips",
        json={"nickname": member["nickname"], "delta": -999999, "reason": "전액 회수"},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    assert response.json()["adjusted"] == -500
    assert response.json()["chip_balance"] == 0


def test_deduction_on_empty_balance_is_422():
    member = add_member()
    headers = add_admin()
    client.get(f"/api/admin/community/balances?nickname={member['nickname']}", headers=headers)
    client.post(
        "/api/admin/community/chips",
        json={"nickname": member["nickname"], "delta": -500, "reason": "전액 회수"},
        headers=headers,
    )

    response = client.post(
        "/api/admin/community/chips",
        json={"nickname": member["nickname"], "delta": -100, "reason": "추가 회수"},
        headers=headers,
    )

    assert response.status_code == 422
    assert "차감" in response.json()["detail"]
    assert DB.chip_balance_of(member["account_key"]) == 0


def test_zero_delta_is_rejected():
    member = add_member()
    headers = add_admin()

    response = client.post(
        "/api/admin/community/chips",
        json={"nickname": member["nickname"], "delta": 0, "reason": "실수"},
        headers=headers,
    )

    assert response.status_code == 422
    assert "게임 칩" in response.json()["detail"]


# --- 원장 분리 ---------------------------------------------------------


def test_chip_adjustment_does_not_touch_point_ledger():
    member = add_member()
    headers = add_admin()

    response = client.post(
        "/api/admin/community/chips",
        json={"nickname": member["nickname"], "delta": 777, "reason": "칩 지급"},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    # 잔액 조회는 레거시 이월(0P)만 남길 수 있고, 칩 원장이 포인트 원장에 쓰지는 않습니다.
    assert all(int(row.get("delta") or 0) == 0 for row in DB.ledger_rows(member["account_key"]))
    assert response.json()["point_balance"] == 0
    assert all(row["action"] != "admin_adjustment" for row in DB.ledger_rows())


def test_point_adjustment_does_not_touch_chip_ledger():
    member = add_member()
    headers = add_admin()
    client.get(f"/api/admin/community/balances?nickname={member['nickname']}", headers=headers)
    chip_rows_before = DB.chip_balance_of(member["account_key"])

    response = client.post(
        "/api/admin/community/points",
        json={"nickname": member["nickname"], "delta": 99990, "reason": "포인트 지급"},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    # 관리자 콘솔 토스트가 바로 읽는 최상위 필드(구 `d.profile.*` 경로 버그 수정)
    assert body["nickname"] == member["nickname"]
    assert body["adjusted"] == 99990
    assert body["points"] == 99990
    assert body["profile"]["nickname"] == member["nickname"]
    # 게임 칩은 그대로
    assert DB.chip_balance_of(member["account_key"]) == chip_rows_before
    balance = client.get(
        f"/api/admin/community/balances?nickname={member['nickname']}", headers=headers
    ).json()
    assert balance["point_balance"] == 99990
    assert balance["chip_balance"] == chip_rows_before


def test_balances_lookup_for_unknown_nickname_is_404():
    """없는 대상은 조회·조정 모두 404입니다(예전엔 legacy 별칭에 500 시작 칩을 만들었음)."""
    headers = add_admin()

    response = client.get("/api/admin/community/balances?nickname=없는사람", headers=headers)

    assert response.status_code == 404, response.text
    assert "실제 회원" in response.json()["detail"]
    # 가짜 레거시 계정에 칩 원장이 생기지 않습니다.
    assert DB.chip_rows() == []


def test_admin_endpoints_return_404_for_unknown_target():
    headers = add_admin()
    unknown_email = "nobody.at.all@example.com"
    unknown_uuid = "3f2a8c11-9b4d-4e57-8a1c-2d6f0e9b7c34"

    for target in ("없는사람", unknown_email, unknown_uuid):
        points_response = client.post(
            "/api/admin/community/points",
            json={"nickname": target, "delta": 10, "reason": "테스트"},
            headers=headers,
        )
        chips_response = client.post(
            "/api/admin/community/chips",
            json={"nickname": target, "delta": 10, "reason": "테스트"},
            headers=headers,
        )
        balances_response = client.get(
            f"/api/admin/community/balances?nickname={target}", headers=headers
        )
        assert points_response.status_code == 404, (target, points_response.text)
        assert chips_response.status_code == 404, (target, chips_response.text)
        assert balances_response.status_code == 404, (target, balances_response.text)
    assert DB.ledger_rows() == []
    assert DB.chip_rows() == []


LONG_EMAIL = "very.long.admin.target.member.2026@example.com"  # 44자
LONG_UUID = "8a1b2c3d-4e5f-4a6b-8c9d-0e1f2a3b4c5d"  # 36자


def add_member_with_id(user_id: str, email: str, nickname: str) -> dict:
    DB.add_user(user_id, email, nickname)
    return {"id": user_id, "nickname": nickname, "account_key": f"user:{user_id}"}


def test_admin_adjusts_by_long_email_and_uuid():
    """긴 이메일(40자 이상)·36자 UUID도 422 없이 그 회원에게 적용됩니다."""
    member = add_member_with_id("m-long", LONG_EMAIL, "긴메일개미")
    uuid_member = add_member_with_id(LONG_UUID, "uuid-target@example.com", "유아이디개미")
    headers = add_admin()

    balance = client.get(
        f"/api/admin/community/balances?nickname={LONG_EMAIL}", headers=headers
    )
    assert balance.status_code == 200, balance.text
    assert balance.json()["nickname"] == member["nickname"]

    points_response = client.post(
        "/api/admin/community/points",
        json={"nickname": LONG_EMAIL, "delta": 30, "reason": "긴 이메일 조정"},
        headers=headers,
    )
    assert points_response.status_code == 200, points_response.text
    assert points_response.json()["points"] == 30

    chips_response = client.post(
        "/api/admin/community/chips",
        json={"nickname": LONG_EMAIL, "delta": 250, "reason": "긴 이메일 칩"},
        headers=headers,
    )
    assert chips_response.status_code == 200, chips_response.text
    assert chips_response.json()["chip_balance"] == 750

    uuid_points = client.post(
        "/api/admin/community/points",
        json={"nickname": LONG_UUID, "delta": 40, "reason": "UUID 조정"},
        headers=headers,
    )
    assert uuid_points.status_code == 200, uuid_points.text
    assert uuid_points.json()["nickname"] == uuid_member["nickname"]
    uuid_balance = client.get(
        f"/api/admin/community/balances?nickname={LONG_UUID}", headers=headers
    )
    assert uuid_balance.status_code == 200, uuid_balance.text
    assert uuid_balance.json()["point_balance"] == 40


def test_admin_identifier_longer_than_120_is_422():
    headers = add_admin()
    too_long = "a" * 121

    response = client.post(
        "/api/admin/community/points",
        json={"nickname": too_long, "delta": 1, "reason": "테스트"},
        headers=headers,
    )

    assert response.status_code == 422
