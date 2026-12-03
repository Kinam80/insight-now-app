"""4단계: 통합 이용권한 — 프리미엄 구독·광고 제거·결제 모드."""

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

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.security import create_access_token  # noqa: E402
from app.routers import chat  # noqa: E402
from app.routers import payments as payments_router  # noqa: E402
from app.services import arcade_engine, chips, entitlements, honor, points  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

app = FastAPI()
app.include_router(payments_router.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
client = TestClient(app)

_SEQ = {"n": 0}


def make_account(nickname: str, role: str = "free") -> dict:
    _SEQ["n"] += 1
    user_id = f"ent-{_SEQ['n']}"
    email = f"ent-{_SEQ['n']}@example.com"
    DB.add_user(user_id, email, nickname, role)
    token = create_access_token({"sub": user_id, "role": role})
    return {
        "id": user_id,
        "nickname": nickname,
        "email": email,
        "role": role,
        "account": points.Account(
            key=f"user:{user_id}", nickname=nickname, user_id=user_id, email=email
        ),
        "headers": {"Authorization": f"Bearer {token}"},
    }


def get_entitlements(account: dict) -> dict:
    response = client.get("/api/payments/entitlements", headers=account["headers"])
    assert response.status_code == 200, response.text
    return response.json()


def add_subscription(account: dict, *, days: int = 20, status: str = "active", plan: str = "monthly") -> None:
    DB.tables.setdefault("subscriptions", []).append(
        {
            "user_id": account["id"],
            "plan": plan,
            "status": status,
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=days)).isoformat(),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    )


@pytest.fixture(autouse=True)
def _reset(monkeypatch: pytest.MonkeyPatch) -> None:
    # 테스트 기본값은 "결제 키 없음"입니다(로컬 .env 값이 결과를 흔들지 않도록).
    monkeypatch.delenv("TOSS_SECRET_KEY", raising=False)
    monkeypatch.delenv("TOSS_CLIENT_KEY", raising=False)
    monkeypatch.delenv("TOSS_API_KEY", raising=False)
    reset()


# ---------------------------------------------------------------------------
# 기본 응답
# ---------------------------------------------------------------------------


def test_entitlements_require_login() -> None:
    response = client.get("/api/payments/entitlements")
    assert response.status_code == 401


def test_free_account_has_no_premium_and_no_ad_free() -> None:
    account = make_account("무료개미")
    body = get_entitlements(account)

    assert body["status"] == "success"
    assert body["user"] == {"nickname": "무료개미", "role": "free"}
    assert body["is_premium"] is False
    assert body["premium"]["active"] is False
    assert body["premium"]["source"] is None
    assert body["honor_ad_free_active"] is False
    assert body["ad_free"]["active"] is False
    assert body["ad_free_until"] is None
    assert body["payment_mode"] == "test"
    assert body["features"]["premium_reports"] is False
    assert body["features"]["ads_required"] is True
    assert body["features"]["gift_card_redemption"] is True


def test_entitlements_include_legal_and_currency_policy() -> None:
    account = make_account("고지확인개미")
    body = get_entitlements(account)

    assert body["legal"]["version"]
    assert body["legal"]["documents"] >= 4
    assert "투자 권유가 아니며" in body["legal"]["investment_disclaimer"]
    assert body["currency_policy"]["game_chips"]["convertible_to_gift_cards"] is False
    assert body["currency_policy"]["game_chips"]["cash_value"] is False


# ---------------------------------------------------------------------------
# 프리미엄 판정
# ---------------------------------------------------------------------------


def test_premium_role_grants_premium_and_ad_free() -> None:
    account = make_account("프리미엄개미", role="premium")
    body = get_entitlements(account)

    assert body["is_premium"] is True
    assert body["premium"]["source"] == "role"
    assert body["premium"]["role_granted"] is True
    assert body["features"]["premium_reports"] is True
    assert body["ad_free"]["active"] is True
    assert body["ad_free"]["source"] == "premium"
    assert body["features"]["ads_required"] is False


def test_active_subscription_grants_premium_with_expiry() -> None:
    account = make_account("구독개미")
    add_subscription(account, days=20)

    body = get_entitlements(account)
    assert body["is_premium"] is True
    assert body["premium"]["source"] == "subscription"
    assert body["premium"]["plan"] == "monthly"
    assert body["premium"]["expires_at"] is not None
    assert body["premium"]["subscription_expired"] is False
    assert body["ad_free_until"] == body["premium"]["expires_at"]


def test_expired_subscription_does_not_grant_premium() -> None:
    account = make_account("만료개미")
    add_subscription(account, days=-3)

    body = get_entitlements(account)
    assert body["is_premium"] is False
    assert body["premium"]["source"] is None
    assert body["premium"]["subscription_expired"] is True
    assert body["ad_free_until"] is None


def test_missing_subscription_table_falls_back_to_role() -> None:
    # subscriptions 테이블이 없는 환경(SQL 미적용)에서도 500이 나면 안 됩니다.
    account = make_account("구형환경개미")
    DB.tables.pop("subscriptions", None)

    body = get_entitlements(account)
    assert body["is_premium"] is False
    assert body["premium"]["subscription_table_present"] is False


def test_cancelled_subscription_is_ignored() -> None:
    account = make_account("해지개미")
    add_subscription(account, days=20, status="cancelled")

    body = get_entitlements(account)
    assert body["is_premium"] is False


# ---------------------------------------------------------------------------
# 명예 상점 광고 제거권
# ---------------------------------------------------------------------------


def test_honor_ad_free_pass_sets_ad_free_until() -> None:
    account = make_account("광고제거개미")
    chips.ensure_starter(account["account"])

    response = client.post(
        "/api/chat/community/honor/items/unlock",
        json={"item_id": "boost_no_ads_1d"},
        headers=account["headers"],
    )
    assert response.status_code == 200, response.text
    item = response.json()["item"]
    assert item["owned"] is True

    body = get_entitlements(account)
    assert body["honor_ad_free_active"] is True
    assert body["ad_free"]["source"] == "honor_boost"
    assert body["ad_free_until"] == item["expires_at"]
    assert body["features"]["ad_free"] is True
    assert body["features"]["ads_required"] is False
    # 광고 제거권은 프리미엄과 별개입니다.
    assert body["is_premium"] is False


def test_expired_honor_boost_is_not_active() -> None:
    account = make_account("만료부스트개미")
    chips.ensure_starter(account["account"])
    honor.unlock(account["account"], "boost_no_ads_1d")
    # 기간을 과거로 되돌려 만료 상태를 만듭니다.
    for row in DB.tables["user_honor_items"]:
        if row.get("item_id") == "boost_no_ads_1d":
            row["expires_at"] = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()

    body = get_entitlements(account)
    assert body["honor_ad_free_active"] is False
    assert body["ad_free_until"] is None


# ---------------------------------------------------------------------------
# 결제 모드
# ---------------------------------------------------------------------------


def test_payment_mode_defaults_to_test_without_keys() -> None:
    assert entitlements.payment_mode({}) == "test"
    assert entitlements.payment_mode({"TOSS_SECRET_KEY": ""}) == "test"
    assert entitlements.payment_mode({"TOSS_SECRET_KEY": "test_sk_abc"}) == "test"


def test_payment_mode_detects_live_key() -> None:
    assert entitlements.payment_mode({"TOSS_SECRET_KEY": "live_sk_abc"}) == "live"
    assert entitlements.payment_mode({"TOSS_CLIENT_KEY": "live_gck_abc"}) == "live"


def test_payment_config_endpoint_is_public_and_warns_in_test_mode() -> None:
    response = client.get("/api/payments/config")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["provider"] == "toss"
    assert body["mode"] == "test"
    assert body["warning"] is not None
    assert body["confirm_endpoint"] == "/api/payments/confirm"
    # 비밀키 값은 응답에 없어야 합니다.
    assert "secret" not in body.get("secret_key_value", "")
    assert "TOSS" not in response.text


def test_entitlements_report_live_mode_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TOSS_SECRET_KEY", "live_sk_example")
    account = make_account("실결제개미")

    body = get_entitlements(account)
    assert body["payment_mode"] == "live"
    assert body["payment"]["warning"] is None


# ---------------------------------------------------------------------------
# 4단계 상태 엔드포인트
# ---------------------------------------------------------------------------


def test_phase4_health_reports_legal_and_provider() -> None:
    response = client.get("/api/chat/community/phase4/health")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["phase"] == 4
    assert body["legal"]["documents"] == ["terms", "privacy", "investment_disclaimer", "arcade_policy"]
    assert body["probability"]["games"] == len(arcade_engine.GAME_RULES)
    assert body["probability"]["games"] >= 7
    assert body["gift_cards"]["fulfillment"]["name"] == "manual"
    assert body["endpoints"]["entitlements"] == "/api/payments/entitlements"
    assert body["payments"]["payment"]["mode"] == "test"
