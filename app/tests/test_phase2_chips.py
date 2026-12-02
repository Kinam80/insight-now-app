"""2단계: 재화 분리(리워드 포인트 / 게임 칩), 광고·기프티콘·명예 상점·수익 자랑.

핵심 계약
- 게임 칩은 게임과 명예 상점에서만 쓰이고, 리워드 포인트·기프티콘으로 바꿀 수 없습니다.
- 리워드 포인트는 출석·게시글·광고로만 쌓이고, 기프티콘 교환에만 씁니다.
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

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.security import create_access_token  # noqa: E402
from app.routers import chat  # noqa: E402
from app.services import chips, honor, points, rewards  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

app = FastAPI()
app.include_router(chat.router, prefix="/api")
client = TestClient(app)

_SEQ = {"n": 0}


def make_account(nickname: str) -> dict:
    _SEQ["n"] += 1
    user_id = f"p2-{_SEQ['n']}"
    email = f"p2-{_SEQ['n']}@example.com"
    DB.add_user(user_id, email, nickname)
    token = create_access_token({"sub": user_id, "role": "free"})
    return {
        "id": user_id,
        "nickname": nickname,
        "account": points.Account(
            key=f"user:{user_id}", nickname=nickname, user_id=user_id, email=email
        ),
        "headers": {"Authorization": f"Bearer {token}"},
    }


def points_of(account: dict) -> int:
    return points.profile(account["account"])["points"]


def chips_of(account: dict) -> int:
    return chips.balance(account["account"])


def seed_points(account: dict, amount: int, dedupe: str) -> None:
    # 테스트 시드는 이상 적립 상한(1,000P)을 넘을 수 있어 상한 검사를 끕니다.
    points.append_points(
        account["account"],
        amount,
        "seed",
        reason="테스트 지급",
        dedupe_key=dedupe,
        enforce_limits=False,
    )


def seed_chips(account: dict, amount: int, dedupe: str = "seed") -> None:
    chips.ensure_starter(account["account"])
    chips.append(
        account["account"],
        amount,
        "seed",
        reason="테스트 칩",
        dedupe_key=f"chip-seed:{account['id']}:{dedupe}",
    )


@pytest.fixture(autouse=True)
def _reset() -> None:
    reset()


# ---------------------------------------------------------------------------
# 재화 분리
# ---------------------------------------------------------------------------


def test_game_settles_in_chips_and_never_touches_reward_points() -> None:
    account = make_account("분리개미")
    seed_points(account, 200, "points-seed")
    before_points = points_of(account)
    before_chips = chips_of(account)
    assert before_chips == chips.STARTER_CHIPS

    response = client.post(
        "/api/chat/community/game/slot777",
        json={"wager": 5},
        headers=account["headers"],
    )
    assert response.status_code == 200, response.text
    game = response.json()["game"]
    assert game["chips"]["balance"] == before_chips + game["net"]
    assert points_of(account) == before_points
    assert game["profile"]["points"] == before_points

    # 리워드 포인트 원장에는 게임 행이 없고, 칩 원장에만 남습니다.
    assert not any(
        row["action"] == "slot_spin" for row in DB.ledger_rows(f"user:{account['id']}")
    )
    assert any(
        row["action"] == "slot_spin" for row in DB.chip_rows(f"user:{account['id']}")
    )


def test_chips_can_never_be_converted_back_to_reward_points() -> None:
    account = make_account("환전개미")
    seed_chips(account, 500)
    with pytest.raises(chips.ChipConversionNotAllowed):
        chips.convert_to_reward_points(account["account"], 500)

    # 그런 엔드포인트도 존재하지 않습니다.
    response = client.post(
        "/api/chat/community/chips/convert",
        json={"amount": 100},
        headers=account["headers"],
    )
    assert response.status_code == 404
    rules = client.get("/api/chat/community/game/rules").json()
    assert rules["currency"] == "game_chips"
    assert rules["reward_points_usable"] is False
    assert rules["games"]["blackjack"]["blackjack_payout"] == "3:2"


def test_starter_chips_are_granted_once() -> None:
    account = make_account("시작개미")
    assert chips_of(account) == 500
    again = client.post("/api/chat/community/chips/starter", headers=account["headers"])
    assert again.status_code == 200
    assert again.json()["granted"] is False
    assert chips_of(account) == 500
    health = client.get("/api/chat/community/chips/health").json()
    assert health["mode"] == "ledger"
    assert health["convertible_to_reward_points"] is False


def test_daily_free_chips_once_per_kst_day(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("일일개미")
    first = client.post("/api/chat/community/chips/daily", headers=account["headers"])
    assert first.status_code == 200, first.text
    assert first.json()["claim"]["awarded"] == chips.DAILY_CLAIM_CHIPS
    assert chips_of(account) == 500 + 200

    second = client.post("/api/chat/community/chips/daily", headers=account["headers"])
    assert second.status_code == 409

    # 날짜가 바뀌면 다시 받을 수 있습니다.
    from datetime import date

    monkeypatch.setattr(chips, "_today_kst", lambda: date(2099, 1, 1))
    third = client.post("/api/chat/community/chips/daily", headers=account["headers"])
    assert third.status_code == 200, third.text
    assert chips_of(account) == 500 + 400


# ---------------------------------------------------------------------------
# 보상형 광고
# ---------------------------------------------------------------------------


def _age_ad_rows(account: dict) -> None:
    """쿨다운 검증을 위해 방금 적립한 광고 행의 시간을 1분 전으로 돌립니다."""
    past = (datetime.now(timezone.utc) - timedelta(seconds=90)).isoformat()
    for row in DB.ledger_rows(f"user:{account['id']}"):
        if row["action"] == chat.ADS_ACTION:
            row["created_at"] = past


def test_rewarded_ad_cooldown_and_daily_cap() -> None:
    account = make_account("광고개미")
    first = client.post(
        "/api/chat/community/ads/reward",
        json={"ad_session": "ad-0001"},
        headers=account["headers"],
    )
    assert first.status_code == 200, first.text
    assert first.json()["awarded"] == 5
    assert points_of(account) == 5
    assert first.json()["daily_used"] == 5

    too_soon = client.post(
        "/api/chat/community/ads/reward",
        json={"ad_session": "ad-0002"},
        headers=account["headers"],
    )
    assert too_soon.status_code == 429
    assert points_of(account) == 5

    # 쿨다운이 지난 것으로 처리하고 하루 상한(25P)까지 채웁니다.
    for index in range(2, 6):
        _age_ad_rows(account)
        response = client.post(
            "/api/chat/community/ads/reward",
            json={"ad_session": f"ad-{index:04d}"},
            headers=account["headers"],
        )
        assert response.status_code == 200, response.text
        assert response.json()["awarded"] == 5
    assert points_of(account) == 25

    _age_ad_rows(account)
    capped = client.post(
        "/api/chat/community/ads/reward",
        json={"ad_session": "ad-0006"},
        headers=account["headers"],
    )
    assert capped.status_code == 200, capped.text
    body = capped.json()
    assert body["awarded"] == 0
    assert body["held"] is True
    assert body["daily_cap"] == 25
    assert points_of(account) == 25

    policy = client.get("/api/chat/community/ads/policy").json()
    assert policy["cooldown_seconds"] == 30
    assert policy["daily_limit"] == 5

    status = client.get("/api/chat/community/ads/status", headers=account["headers"])
    assert status.status_code == 200, status.text
    assert status.json()["daily_used"] == 25
    assert status.json()["remaining"] == 0
    assert status.json()["daily_limit"] == 5


def test_ads_status_reports_today_usage() -> None:
    account = make_account("광고첫개미")
    anonymous = client.get("/api/chat/community/ads/status")
    assert anonymous.status_code == 401

    status = client.get("/api/chat/community/ads/status", headers=account["headers"])
    assert status.status_code == 200, status.text
    body = status.json()
    assert body["daily_used"] == 0
    assert body["remaining"] == 25
    assert body["reward_points"] == 5
    assert body["daily_limit"] == 5

    assert client.post(
        "/api/chat/community/ads/reward",
        json={"ad_session": "status-ad-1"},
        headers=account["headers"],
    ).status_code == 200
    after = client.get("/api/chat/community/ads/status", headers=account["headers"]).json()
    assert after["daily_used"] == 5
    assert after["remaining"] == 20


def test_same_ad_session_is_not_rewarded_twice() -> None:
    account = make_account("중복광고개미")
    payload = {"ad_session": "same-ad-1"}
    assert client.post(
        "/api/chat/community/ads/reward", json=payload, headers=account["headers"]
    ).status_code == 200
    _age_ad_rows(account)
    duplicate = client.post(
        "/api/chat/community/ads/reward", json=payload, headers=account["headers"]
    )
    assert duplicate.status_code == 409
    assert points_of(account) == 5


# ---------------------------------------------------------------------------
# 기프티콘 교환 (리워드 포인트 전용)
# ---------------------------------------------------------------------------


def test_gift_card_redemption_uses_reward_points_only() -> None:
    account = make_account("교환개미")
    seed_chips(account, 1000)
    chips_before = chips_of(account)

    # 칩이 아무리 많아도 리워드 포인트가 없으면 교환할 수 없습니다.
    denied = client.post(
        "/api/chat/community/rewards/redeem",
        json={"reward_id": "gift_cvs_3000"},
        headers=account["headers"],
    )
    assert denied.status_code == 422
    assert "리워드 포인트가 부족" in denied.json()["detail"]

    seed_points(account, 3000, "redeem-seed")
    response = client.post(
        "/api/chat/community/rewards/redeem",
        json={"reward_id": "gift_cvs_3000", "note": "테스트 교환"},
        headers=account["headers"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["spent_points"] == 3000
    assert body["profile"]["points"] == 0
    assert body["request"]["status"] == "requested"
    assert chips_of(account) == chips_before, "칩은 교환에 쓰이지 않습니다."

    listed = client.get(
        "/api/chat/community/rewards/redemptions", headers=account["headers"]
    ).json()
    assert len(listed["redemptions"]) == 1
    assert listed["redemptions"][0]["reward_id"] == "gift_cvs_3000"

    catalog = client.get(
        "/api/chat/community/rewards/catalog", headers=account["headers"]
    ).json()
    assert catalog["currency"] == "reward_points"
    assert catalog["accepts_game_chips"] is False


# ---------------------------------------------------------------------------
# 명예 상점
# ---------------------------------------------------------------------------


def test_honor_shop_unlock_equip_and_prices() -> None:
    account = make_account("명예개미")
    overview = client.get(
        "/api/chat/community/honor/items", headers=account["headers"]
    ).json()
    assert overview["chips"] == 500
    assert len(overview["items"]) == len(honor.CATALOG)
    by_id = {item["id"]: item for item in overview["items"]}
    assert by_id["frame_gold"]["affordable"] is True
    assert by_id["title_arcade_king"]["owned"] is False

    unlocked = client.post(
        "/api/chat/community/honor/items/unlock",
        json={"item_id": "frame_gold"},
        headers=account["headers"],
    )
    assert unlocked.status_code == 200, unlocked.text
    assert unlocked.json()["spent_chips"] == 300
    assert unlocked.json()["chips"] == 200
    assert unlocked.json()["item"]["owned"] is True

    # 같은 영구 아이템 재구매는 거절됩니다.
    duplicate = client.post(
        "/api/chat/community/honor/items/unlock",
        json={"item_id": "frame_gold"},
        headers=account["headers"],
    )
    assert duplicate.status_code == 409

    # 칩이 모자라면 구매할 수 없습니다.
    broke = client.post(
        "/api/chat/community/honor/items/unlock",
        json={"item_id": "frame_diamond"},
        headers=account["headers"],
    )
    assert broke.status_code == 422
    assert "칩이 부족" in broke.json()["detail"]

    equipped = client.post(
        "/api/chat/community/honor/items/equip",
        json={"item_id": "frame_gold"},
        headers=account["headers"],
    )
    assert equipped.status_code == 200, equipped.text
    assert equipped.json()["equipped"]["frame"]["id"] == "frame_gold"

    not_owned = client.post(
        "/api/chat/community/honor/items/equip",
        json={"item_id": "frame_diamond"},
        headers=account["headers"],
    )
    assert not_owned.status_code == 422


def test_honor_items_post_alias_unlocks_item() -> None:
    account = make_account("별칭개미")
    response = client.post(
        "/api/chat/community/honor/items",
        json={"item_id": "boost_no_ads_1d"},
        headers=account["headers"],
    )
    assert response.status_code == 200, response.text
    assert response.json()["item"]["owned"] is True


def test_equipping_title_replaces_previous_title() -> None:
    account = make_account("칭호개미")
    seed_chips(account, 2000, "titles")
    for item_id in ("title_chip_baron", "title_profit_master"):
        response = client.post(
            "/api/chat/community/honor/items/unlock",
            json={"item_id": item_id},
            headers=account["headers"],
        )
        assert response.status_code == 200, response.text
    first = client.post(
        "/api/chat/community/honor/items/equip",
        json={"item_id": "title_chip_baron"},
        headers=account["headers"],
    ).json()
    assert first["equipped"]["title"]["id"] == "title_chip_baron"

    second = client.post(
        "/api/chat/community/honor/items/equip",
        json={"item_id": "title_profit_master"},
        headers=account["headers"],
    ).json()
    assert second["equipped"]["title"]["id"] == "title_profit_master"
    overview = client.get(
        "/api/chat/community/honor/items", headers=account["headers"]
    ).json()
    states = {item["id"]: item for item in overview["items"]}
    assert states["title_chip_baron"]["equipped"] is False

    me = client.get("/api/chat/community/me", headers=account["headers"]).json()
    assert me["honor"]["title"]["id"] == "title_profit_master"
    assert me["chips"]["balance"] == chips_of(account)


def test_ad_free_boost_is_a_timed_item() -> None:
    account = make_account("광고제거개미")
    response = client.post(
        "/api/chat/community/honor/items/unlock",
        json={"item_id": "boost_no_ads_1d"},
        headers=account["headers"],
    )
    assert response.status_code == 200, response.text
    item = response.json()["item"]
    assert item["owned"] is True
    assert item["expires_at"] is not None
    me = client.get("/api/chat/community/me", headers=account["headers"]).json()
    assert me["honor"]["ad_free"] is True


# ---------------------------------------------------------------------------
# 수익 자랑 피드
# ---------------------------------------------------------------------------


def test_stock_brag_post_gets_points_and_daily_chip_bonus() -> None:
    account = make_account("자랑개미")
    chips_before = chips_of(account)
    posts = []
    for index in range(4):
        response = client.post(
            "/api/chat/community/posts",
            json={
                "kind": "stock_brag",
                "body": f"{index + 1}번째 수익 인증입니다.",
                "ticker_or_label": "삼성전자",
                "return_pct": 12.5 + index,
                "verification_note": "체결 스크린샷 보관",
            },
            headers=account["headers"],
        )
        assert response.status_code == 200, response.text
        posts.append(response.json())

    assert posts[0]["post"]["category"] == "stock_brag"
    assert posts[0]["post"]["return_pct"] == 12.5
    assert posts[0]["post"]["ticker"] == "삼성전자"
    assert posts[0]["post"]["verification_note"] == "체결 스크린샷 보관"
    assert posts[0]["reward"]["awarded"] == 20
    assert posts[0]["chip_bonus"] == 30
    # 보너스 칩은 하루 3회까지입니다.
    assert [post["chip_bonus"] for post in posts] == [30, 30, 30, 0]
    assert chips_of(account) == chips_before + 90
    # 게시글 포인트는 일일 상한(60P)까지입니다.
    assert sum(post["reward"]["awarded"] for post in posts) == 60

    feed = client.get("/api/chat/community/feed").json()
    brag = next(item for item in feed["posts"] if item["id"] == posts[0]["post"]["id"])
    assert brag["category"] == "stock_brag"
    assert brag["return_pct"] == 12.5
    assert brag["verification_note"] == "체결 스크린샷 보관"


def test_normal_post_gets_no_chip_bonus() -> None:
    account = make_account("일반개미")
    response = client.post(
        "/api/chat/community/posts",
        json={"kind": "lounge", "body": "오늘 시장 어때요?"},
        headers=account["headers"],
    )
    assert response.status_code == 200
    assert response.json()["chip_bonus"] == 0
    assert client.get("/api/chat/community/me", headers=account["headers"]).json()[
        "chips"
    ]["balance"] == 500


def test_chip_writes_work_when_rpc_function_is_missing() -> None:
    """DDL만 적용되고 chip_ledger_append 함수가 없어도 직접 insert로 동작합니다."""
    account = make_account("함수없음개미")
    DB.rpc_enabled = False
    chip_health = client.get("/api/chat/community/chips/health").json()
    assert chip_health["mode"] == "ledger"

    response = client.post(
        "/api/chat/community/game/slot777",
        json={"wager": 5},
        headers=account["headers"],
    )
    assert response.status_code == 200, response.text
    game = response.json()["game"]
    assert chips_of(account) == 500 + game["net"]
    assert any(
        row["action"] == "slot_spin" for row in DB.chip_rows(f"user:{account['id']}")
    )


# ---------------------------------------------------------------------------
# SQL 미적용 환경 폴백
# ---------------------------------------------------------------------------


def test_phase2_works_before_phase2_sql_is_applied() -> None:
    reset()
    DB.chips_present = False
    DB.honor_present = False
    DB.redemptions_present = False
    chips.reset_runtime_state()
    honor.reset_runtime_state()
    rewards.reset_runtime_state()

    health = client.get("/api/chat/community/phase2/health").json()
    assert health["chips"]["mode"] == "memory"
    assert health["honor"]["mode"] == "memory"
    assert health["rewards"]["mode"] == "legacy"

    account = make_account("폴백개미")
    game = client.post(
        "/api/chat/community/game/slot777",
        json={"wager": 5},
        headers=account["headers"],
    )
    assert game.status_code == 200, game.text
    assert game.json()["game"]["chips"]["storage"] == "memory"
    after_game = chips_of(account)
    assert after_game == 500 + game.json()["game"]["net"]

    bought = client.post(
        "/api/chat/community/honor/items/unlock",
        json={"item_id": "frame_gold"},
        headers=account["headers"],
    )
    assert bought.status_code == 200, bought.text
    assert chips_of(account) == after_game - 300

    seed_points(account, 3000, "fallback-points")
    redeemed = client.post(
        "/api/chat/community/rewards/redeem",
        json={"reward_id": "gift_cvs_3000"},
        headers=account["headers"],
    )
    assert redeemed.status_code == 200, redeemed.text
    assert points_of(account) == 0
    listed = client.get(
        "/api/chat/community/rewards/redemptions", headers=account["headers"]
    ).json()
    assert len(listed["redemptions"]) == 1
