"""4단계: 기프티콘 자동 발송 어댑터 — 수동/웹훅 전환과 실패 격리."""

from __future__ import annotations

import json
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
from app.routers import chat  # noqa: E402
from app.services import giftcard_provider, points, rewards  # noqa: E402
from app.services.giftcard_provider import (  # noqa: E402
    ManualProvider,
    WebhookGiftcardProvider,
)
from app.tests.fake_env import DB, reset  # noqa: E402

app = FastAPI()
app.include_router(chat.router, prefix="/api")
client = TestClient(app)

_SEQ = {"n": 0}
WEBHOOK = "https://giftcard.example.com/v1/issue"


def make_account(nickname: str) -> dict:
    _SEQ["n"] += 1
    user_id = f"gc-{_SEQ['n']}"
    email = f"gc-{_SEQ['n']}@example.com"
    DB.add_user(user_id, email, nickname, "free")
    token = create_access_token({"sub": user_id, "role": "free"})
    return {
        "id": user_id,
        "nickname": nickname,
        "account": points.Account(
            key=f"user:{user_id}", nickname=nickname, user_id=user_id, email=email
        ),
        "headers": {"Authorization": f"Bearer {token}"},
    }


def seed_points(account: dict, amount: int) -> None:
    points.append_points(
        account["account"],
        amount,
        "seed",
        reason="테스트 지급",
        dedupe_key=f"seed:{account['id']}",
        enforce_limits=False,
    )


def redeem(account: dict) -> dict:
    response = client.post(
        "/api/chat/community/rewards/redeem",
        json={"reward_id": "gift_cvs_3000", "note": "테스트 교환"},
        headers=account["headers"],
    )
    assert response.status_code == 200, response.text
    return response.json()


def wallet(account: dict) -> dict:
    response = client.get(
        "/api/chat/community/rewards/my-redemptions", headers=account["headers"]
    )
    assert response.status_code == 200, response.text
    return response.json()


def fake_post(monkeypatch: pytest.MonkeyPatch, *, status_code: int = 200, body: dict | str = "") -> dict:
    calls: dict = {"count": 0, "url": None, "payload": None, "headers": None}

    def _post(url, payload, headers, timeout):  # noqa: ANN001
        calls["count"] += 1
        calls["url"] = url
        calls["payload"] = payload
        calls["headers"] = headers
        return status_code, body if isinstance(body, str) else json.dumps(body)

    monkeypatch.setattr(giftcard_provider, "_post_json", _post)
    return calls


@pytest.fixture(autouse=True)
def _reset(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("GIFTCARD_WEBHOOK_URL", "GIFTCARD_API_KEY", "GIFTCARD_PROVIDER", "GIFTCARD_TIMEOUT_SECONDS"):
        monkeypatch.delenv(name, raising=False)
    reset()


# ---------------------------------------------------------------------------
# 어댑터 선택 (.env만 바꿔 전환)
# ---------------------------------------------------------------------------


def test_default_provider_is_manual() -> None:
    provider = giftcard_provider.active_provider()
    assert isinstance(provider, ManualProvider)
    assert provider.automatic is False
    assert provider.configured is True

    result = provider.request_fulfillment({"request_id": "r1", "reward_id": "gift_cvs_3000"})
    assert result.status == giftcard_provider.STATUS_MANUAL_PENDING
    assert result.auto is False
    assert result.voucher_code is None


def test_webhook_url_activates_webhook_provider() -> None:
    provider = giftcard_provider.provider_from_env(
        {"GIFTCARD_WEBHOOK_URL": WEBHOOK, "GIFTCARD_API_KEY": "secret-key"}
    )
    assert isinstance(provider, WebhookGiftcardProvider)
    assert provider.automatic is True
    assert provider.configured is True
    assert provider.host == "giftcard.example.com"


def test_manual_can_be_forced_even_with_webhook_url() -> None:
    provider = giftcard_provider.provider_from_env(
        {"GIFTCARD_WEBHOOK_URL": WEBHOOK, "GIFTCARD_PROVIDER": "manual"}
    )
    assert isinstance(provider, ManualProvider)


def test_provider_status_never_exposes_secret_or_full_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIFTCARD_WEBHOOK_URL", WEBHOOK + "?token=abc123")
    monkeypatch.setenv("GIFTCARD_API_KEY", "super-secret")
    giftcard_provider.reset_cache()

    status = giftcard_provider.provider_status()
    text = json.dumps(status, ensure_ascii=False)
    assert status["name"] == "webhook"
    assert status["automatic"] is True
    assert status["webhook_host"] == "giftcard.example.com"
    assert "super-secret" not in text
    assert "token=abc123" not in text


# ---------------------------------------------------------------------------
# 웹훅 응답 해석
# ---------------------------------------------------------------------------


def test_webhook_success_returns_voucher_code(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = fake_post(
        monkeypatch,
        body={"code": "1234-5678-9012", "message": "발송 완료"},
    )
    provider = WebhookGiftcardProvider(WEBHOOK, "secret-key")
    result = provider.request_fulfillment(
        {
            "request_id": "req-1",
            "reward_id": "gift_cvs_3000",
            "reward_name": "편의점 3,000원 상품권",
            "cost_points": 3000,
            "nickname": "발송개미",
            "created_at": "2026-12-02T00:00:00+00:00",
        }
    )

    assert result.status == giftcard_provider.STATUS_FULFILLED
    assert result.fulfilled is True
    assert result.voucher_code == "1234-5678-9012"
    assert calls["url"] == WEBHOOK
    assert calls["headers"]["Authorization"] == "Bearer secret-key"
    assert calls["payload"]["request_id"] == "req-1"
    assert calls["payload"]["reward"]["cost_points"] == 3000
    assert calls["payload"]["currency"] == "reward_points"


def test_webhook_accepts_voucher_code_key(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_post(monkeypatch, body={"voucher_code": " PIN-9999 "})
    provider = WebhookGiftcardProvider(WEBHOOK)
    result = provider.request_fulfillment({"request_id": "req-2"})
    assert result.voucher_code == "PIN-9999"


def test_webhook_2xx_without_code_stays_pending(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_post(monkeypatch, body={"message": "발송 대기"})
    provider = WebhookGiftcardProvider(WEBHOOK)
    result = provider.request_fulfillment({"request_id": "req-3"})
    assert result.status == giftcard_provider.STATUS_MANUAL_PENDING
    assert result.voucher_code is None


def test_webhook_error_status_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_post(monkeypatch, status_code=502, body={"message": "잔액 부족"})
    provider = WebhookGiftcardProvider(WEBHOOK)
    result = provider.request_fulfillment({"request_id": "req-4"})
    assert result.status == giftcard_provider.STATUS_FAILED
    assert result.message == "잔액 부족"


def test_webhook_network_error_is_caught(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(url, payload, headers, timeout):  # noqa: ANN001
        raise ConnectionError("no route")

    monkeypatch.setattr(giftcard_provider, "_post_json", _boom)
    provider = WebhookGiftcardProvider(WEBHOOK)
    result = provider.request_fulfillment({"request_id": "req-5"})
    assert result.status == giftcard_provider.STATUS_FAILED
    assert "ConnectionError" in (result.message or "")


# ---------------------------------------------------------------------------
# 교환 API와 연결된 동작
# ---------------------------------------------------------------------------


def test_manual_redemption_reports_pending_fulfillment() -> None:
    account = make_account("수동발송개미")
    seed_points(account, 3000)

    body = redeem(account)
    assert body["request"]["status"] == "requested"
    assert body["auto_fulfilled"] is False
    assert body["fulfillment"]["provider"] == "manual"
    assert body["fulfillment"]["status"] == "manual_pending"
    assert "관리자" in body["notice"]
    assert points.balance(account["account"]) == 0


def test_webhook_redemption_is_fulfilled_automatically(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIFTCARD_WEBHOOK_URL", WEBHOOK)
    monkeypatch.setenv("GIFTCARD_API_KEY", "secret-key")
    calls = fake_post(monkeypatch, body={"voucher_code": "AUTO-1111-2222"})
    account = make_account("자동발송개미")
    seed_points(account, 3000)

    body = redeem(account)
    assert body["auto_fulfilled"] is True
    assert body["fulfillment"]["status"] == "fulfilled"
    assert body["fulfillment"]["provider"] == "webhook"
    assert body["request"]["status"] == "fulfilled"
    assert body["request"]["voucher_code"] == "AUTO-1111-2222"
    assert calls["count"] == 1
    assert points.balance(account["account"]) == 0

    stored = wallet(account)
    assert stored["counts"]["fulfilled"] == 1
    assert stored["items"][0]["voucher_code"] == "AUTO-1111-2222"


def test_webhook_failure_keeps_request_pending_and_points_spent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIFTCARD_WEBHOOK_URL", WEBHOOK)
    fake_post(monkeypatch, status_code=500, body={"message": "일시 오류"})
    account = make_account("실패발송개미")
    seed_points(account, 3000)

    body = redeem(account)
    assert body["auto_fulfilled"] is False
    assert body["fulfillment"]["status"] == "failed"
    assert body["request"]["status"] == "requested"
    assert points.balance(account["account"]) == 0

    stored = wallet(account)
    assert stored["counts"]["requested"] == 1
    assert stored["items"][0]["voucher_code"] is None


def test_webhook_is_skipped_when_voucher_columns_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIFTCARD_WEBHOOK_URL", WEBHOOK)
    DB.redemption_voucher_column = False
    rewards.reset_runtime_state()

    def _fail(*args, **kwargs):  # noqa: ANN001, ANN002, ANN003
        raise AssertionError("상품권 저장소가 없으면 외부 API를 호출하면 안 됩니다.")

    monkeypatch.setattr(giftcard_provider, "_post_json", _fail)
    account = make_account("구형저장소개미")
    seed_points(account, 3000)

    body = redeem(account)
    assert body["auto_fulfilled"] is False
    assert body["fulfillment"]["status"] == "manual_pending"
    assert body["fulfillment"]["detail"]["reason"] == "voucher_columns_missing"
    assert body["request"]["status"] == "requested"


def test_catalog_reports_fulfillment_provider() -> None:
    account = make_account("카탈로그개미")
    response = client.get("/api/chat/community/rewards/catalog", headers=account["headers"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["fulfillment"]["name"] == "manual"
    assert body["accepts_game_chips"] is False


def test_admin_manual_fulfillment_still_works_with_webhook_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 자동 발송이 실패해도 관리자가 번호를 넣어 마무리할 수 있어야 합니다.
    monkeypatch.setenv("GIFTCARD_WEBHOOK_URL", WEBHOOK)
    fake_post(monkeypatch, status_code=500)
    account = make_account("관리자마무리개미")
    seed_points(account, 3000)
    request = redeem(account)["request"]

    result = rewards.fulfill(request["request_id"], "MANUAL-3333", "관리자 수동 발송")
    assert result["status"] == "fulfilled"
    assert result["voucher_code"] == "MANUAL-3333"
