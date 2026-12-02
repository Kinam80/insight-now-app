"""3단계: 기프티콘 발송 파이프라인 — 보관함·관리자 발송/취소·포인트 환불."""

from __future__ import annotations

import importlib.util
import os
import sys

import pytest

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "sb_publishable_test")
os.environ.setdefault("SUPABASE_SECRET_KEY", "sb_secret_test")
os.environ.setdefault("JWT_SECRET", "insight-now-test-secret")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.security import create_access_token  # noqa: E402
from app.routers import admin as admin_router  # noqa: E402
from app.routers import chat  # noqa: E402
from app.services import chips, points, rewards  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

app = FastAPI()
app.include_router(chat.router, prefix="/api")
app.include_router(admin_router.router, prefix="/api")
client = TestClient(app)

_SEQ = {"n": 0}


def make_account(nickname: str, role: str = "free") -> dict:
    _SEQ["n"] += 1
    user_id = f"gift-{_SEQ['n']}"
    email = f"gift-{_SEQ['n']}@example.com"
    DB.add_user(user_id, email, nickname, role)
    token = create_access_token({"sub": user_id, "role": role})
    return {
        "id": user_id,
        "nickname": nickname,
        "email": email,
        "account": points.Account(
            key=f"user:{user_id}", nickname=nickname, user_id=user_id, email=email
        ),
        "headers": {"Authorization": f"Bearer {token}"},
    }


def admin_headers() -> dict:
    admin = make_account("관리자개미", role="admin")
    return admin["headers"]


def seed_points(account: dict, amount: int, dedupe: str = "seed") -> None:
    points.append_points(
        account["account"],
        amount,
        "seed",
        reason="테스트 지급",
        dedupe_key=f"{dedupe}:{account['id']}",
        enforce_limits=False,
    )


def points_of(account: dict) -> int:
    return points.balance(account["account"])


def redeem(account: dict, reward_id: str = "gift_cvs_3000") -> dict:
    response = client.post(
        "/api/chat/community/rewards/redeem",
        json={"reward_id": reward_id},
        headers=account["headers"],
    )
    assert response.status_code == 200, response.text
    return response.json()["request"]


def wallet(account: dict) -> dict:
    response = client.get(
        "/api/chat/community/rewards/my-redemptions", headers=account["headers"]
    )
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture(autouse=True)
def _reset() -> None:
    reset()


# ---------------------------------------------------------------------------
# 사용자 보관함
# ---------------------------------------------------------------------------


def test_wallet_starts_empty_and_reports_points() -> None:
    account = make_account("빈보관함개미")
    body = wallet(account)
    assert body["items"] == []
    assert body["counts"] == {"total": 0, "requested": 0, "fulfilled": 0, "cancelled": 0}
    assert body["groups"]["requested"] == []
    assert body["currency"] if "currency" in body else True
    assert "게임 칩으로는 교환할 수 없습니다" in body["notice"]


def test_pending_request_shows_in_wallet_as_requested() -> None:
    account = make_account("신청개미")
    seed_points(account, 3000)
    request = redeem(account)

    body = wallet(account)
    assert body["counts"]["requested"] == 1
    item = body["items"][0]
    assert item["request_id"] == request["request_id"]
    assert item["status"] == "requested"
    assert item["status_label"] == "신청 중"
    assert item["voucher_code"] is None
    assert item["cost_points"] == 3000


# ---------------------------------------------------------------------------
# 관리자 발송
# ---------------------------------------------------------------------------


def test_admin_fulfills_request_and_user_sees_voucher_code() -> None:
    account = make_account("발송개미")
    seed_points(account, 3000)
    request = redeem(account)
    headers = admin_headers()

    listed = client.get(
        "/api/admin/rewards/redemptions?status=pending", headers=headers
    )
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["filter"] == "requested"
    assert body["counts"]["requested"] == 1
    assert body["items"][0]["nickname"] == "발송개미"

    fulfilled = client.post(
        f"/api/admin/rewards/redemptions/{request['request_id']}/fulfill",
        json={"voucher_code": "1234-5678-9012-3456", "note": "카톡으로 발송"},
        headers=headers,
    )
    assert fulfilled.status_code == 200, fulfilled.text
    row = fulfilled.json()["redemption"]
    assert row["status"] == "fulfilled"
    assert row["status_label"] == "발송 완료"
    assert row["voucher_code"] == "1234-5678-9012-3456"
    assert row["admin_note"] == "카톡으로 발송"
    assert row["fulfilled_at"]

    mine = wallet(account)
    assert mine["counts"]["fulfilled"] == 1
    assert mine["groups"]["fulfilled"][0]["voucher_code"] == "1234-5678-9012-3456"
    # 포인트는 이미 차감된 상태 그대로입니다(발송은 환불이 아닙니다).
    assert points_of(account) == 0

    # 같은 요청을 다시 발송하거나 취소할 수 없습니다.
    assert (
        client.post(
            f"/api/admin/rewards/redemptions/{request['request_id']}/fulfill",
            json={"voucher_code": "9999-0000-1111-2222"},
            headers=headers,
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/admin/rewards/redemptions/{request['request_id']}/cancel",
            json={"reason": "중복 요청"},
            headers=headers,
        ).status_code
        == 409
    )

    fulfilled_list = client.get(
        "/api/admin/rewards/redemptions?status=fulfilled", headers=headers
    ).json()
    assert fulfilled_list["filter"] == "fulfilled"
    assert [item["request_id"] for item in fulfilled_list["items"]] == [
        request["request_id"]
    ]


def test_admin_cancel_refunds_reward_points_once() -> None:
    account = make_account("환불개미")
    seed_points(account, 4500)
    request = redeem(account, "gift_cafe_4500")
    assert points_of(account) == 0
    chip_balance = chips.balance(account["account"])

    headers = admin_headers()
    cancelled = client.post(
        f"/api/admin/rewards/redemptions/{request['request_id']}/cancel",
        json={"reason": "재고 소진"},
        headers=headers,
    )
    assert cancelled.status_code == 200, cancelled.text
    body = cancelled.json()
    assert body["status"] == "cancelled"
    assert body["refunded_points"] == 4500
    assert body["already"] is False
    assert points_of(account) == 4500
    assert chips.balance(account["account"]) == chip_balance, "칩은 환불 대상이 아닙니다."

    refunds = [
        row
        for row in DB.ledger_rows(f"user:{account['id']}")
        if row["action"] == "reward_refund"
    ]
    assert len(refunds) == 1
    assert refunds[0]["delta"] == 4500

    mine = wallet(account)
    item = mine["items"][0]
    assert item["status"] == "cancelled"
    assert item["status_label"] == "취소/환불"
    assert item["refunded_points"] == 4500
    assert item["admin_note"] == "재고 소진"

    # 재시도해도 두 번 환불되지 않습니다.
    again = client.post(
        f"/api/admin/rewards/redemptions/{request['request_id']}/cancel",
        json={"reason": "재고 소진"},
        headers=headers,
    )
    assert again.status_code == 200
    assert again.json()["already"] is True
    assert points_of(account) == 4500
    assert (
        len(
            [
                row
                for row in DB.ledger_rows(f"user:{account['id']}")
                if row["action"] == "reward_refund"
            ]
        )
        == 1
    )


def test_admin_list_filters_and_counts() -> None:
    first = make_account("필터개미1")
    second = make_account("필터개미2")
    seed_points(first, 3000)
    seed_points(second, 3000)
    pending = redeem(first)
    fulfilled = redeem(second)
    headers = admin_headers()
    client.post(
        f"/api/admin/rewards/redemptions/{fulfilled['request_id']}/fulfill",
        json={"voucher_code": "5555-6666-7777-8888"},
        headers=headers,
    )

    pending_list = client.get(
        "/api/admin/rewards/redemptions?status=pending", headers=headers
    ).json()
    assert pending_list["counts"] == {"requested": 1, "fulfilled": 1, "cancelled": 0}
    assert [item["request_id"] for item in pending_list["items"]] == [
        pending["request_id"]
    ]

    all_list = client.get(
        "/api/admin/rewards/redemptions?status=all", headers=headers
    ).json()
    assert len(all_list["items"]) == 2

    bad = client.get(
        "/api/admin/rewards/redemptions?status=unknown", headers=headers
    )
    assert bad.status_code == 422


def test_admin_endpoints_require_admin() -> None:
    user = make_account("일반개미")
    anonymous = client.get("/api/admin/rewards/redemptions")
    assert anonymous.status_code == 401
    assert (
        client.get("/api/admin/rewards/redemptions", headers=user["headers"]).status_code
        == 403
    )
    assert (
        client.post(
            "/api/admin/rewards/redemptions/anything/fulfill",
            json={"voucher_code": "1234-5678"},
            headers=user["headers"],
        ).status_code
        == 403
    )


def test_unknown_request_returns_404() -> None:
    headers = admin_headers()
    missing = client.post(
        "/api/admin/rewards/redemptions/does-not-exist/fulfill",
        json={"voucher_code": "1234-5678"},
        headers=headers,
    )
    assert missing.status_code == 404
    assert (
        client.post(
            "/api/admin/rewards/redemptions/does-not-exist/cancel",
            json={"reason": "없는 요청"},
            headers=headers,
        ).status_code
        == 404
    )


# ---------------------------------------------------------------------------
# SQL 미적용 환경 폴백
# ---------------------------------------------------------------------------


def test_legacy_storage_lists_requests_but_blocks_admin_actions() -> None:
    DB.redemptions_present = False
    rewards.reset_runtime_state()
    account = make_account("레거시개미")
    seed_points(account, 3000)
    request = redeem(account)

    mine = wallet(account)
    assert mine["storage"] == "legacy"
    assert mine["items"][0]["request_id"] == request["request_id"]

    headers = admin_headers()
    listed = client.get("/api/admin/rewards/redemptions", headers=headers)
    assert listed.status_code == 200, listed.text
    assert listed.json()["storage"] == "legacy"
    assert listed.json()["items"][0]["nickname"] == "레거시개미"

    blocked = client.post(
        f"/api/admin/rewards/redemptions/{request['request_id']}/fulfill",
        json={"voucher_code": "1234-5678"},
        headers=headers,
    )
    assert blocked.status_code == 503
    assert "supabase_phase2.sql" in blocked.json()["detail"]


def test_missing_phase3_columns_cancel_refunds_and_warns_on_fulfill() -> None:
    DB.redemption_voucher_column = False
    rewards.reset_runtime_state()
    account = make_account("컬럼없는개미")
    seed_points(account, 3000)
    request = redeem(account)
    headers = admin_headers()

    assert client.get("/api/chat/community/phase3/health").json()["gift_cards"][
        "voucher_fields"
    ] is False
    blocked = client.post(
        f"/api/admin/rewards/redemptions/{request['request_id']}/fulfill",
        json={"voucher_code": "1234-5678"},
        headers=headers,
    )
    assert blocked.status_code == 503
    assert "supabase_phase3.sql" in blocked.json()["detail"]

    cancelled = client.post(
        f"/api/admin/rewards/redemptions/{request['request_id']}/cancel",
        json={"reason": "SQL 이전 취소"},
        headers=headers,
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["refunded_points"] == 3000
    assert points_of(account) == 3000
    assert wallet(account)["items"][0]["status"] == "cancelled"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _load_cli():
    path = os.path.join(ROOT, "scripts", "manage_giftcards.py")
    spec = importlib.util.spec_from_file_location("manage_giftcards", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_cli_lists_and_fulfills(capsys: pytest.CaptureFixture[str]) -> None:
    cli = _load_cli()
    account = make_account("CLI개미")
    seed_points(account, 3000)
    request = redeem(account)

    assert cli.main(["--list"]) == 0
    listed = capsys.readouterr().out
    assert request["request_id"] in listed
    assert "신청 중" in listed

    assert cli.main(["--fulfill", request["request_id"], "--code", "9999-8888-7777"]) == 0
    done = capsys.readouterr().out
    assert "발송 완료" in done
    assert "9999-8888-7777" in done
    assert wallet(account)["items"][0]["status"] == "fulfilled"

    # 없는 요청은 종료 코드 1.
    assert cli.main(["--cancel", "nope", "--reason", "테스트"]) == 1
    assert "찾을 수 없습니다" in capsys.readouterr().err
