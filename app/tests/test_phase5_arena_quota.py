"""5단계(3): 아레나 일일 도전 횟수 · 광고 충전 · 기대 환수율(하우스 유리) 검증.

제보 내용
- "장비 구매를 눌러도 아무 반응이 없다" → 구매·장착·강화 응답/저장 회귀 테스트
- "허수아비를 무한정 싸워 칩을 캘 수 있다" → 하루 10회 제한 + 광고 보고 +5회 충전
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import timedelta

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
from app.services import arena, chips, points  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

app = FastAPI()
app.include_router(chat.router, prefix="/api")
client = TestClient(app)

_SEQ = {"n": 0}


def make_account(nickname: str) -> dict:
    _SEQ["n"] += 1
    user_id = f"p5q-{_SEQ['n']}"
    email = f"p5q-{_SEQ['n']}@example.com"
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


def seed_chips(account: dict, amount: int = 5000) -> None:
    chips.ensure_starter(account["account"])
    if amount > chips.STARTER_CHIPS:
        chips.append(
            account["account"],
            amount - chips.STARTER_CHIPS,
            "seed",
            reason="테스트 칩",
            dedupe_key=f"p5q-seed:{account['id']}",
        )


@pytest.fixture(autouse=True)
def _reset() -> None:
    reset()


def fixed_battle(result: str = "win") -> dict:
    return {
        "result": result,
        "turns": 3,
        "player_hp": 80,
        "opponent_hp": 0,
        "player_max_hp": 120,
        "opponent_max_hp": 120,
        "log": [],
    }


def play_ai(account: dict, times: int = 1, wager: int = 10) -> list:
    responses = []
    for _ in range(times):
        responses.append(
            client.post(
                "/api/chat/community/arena/battle/ai",
                json={"bot": "easy", "wager": wager, "request_id": f"b-{uuid.uuid4().hex}"},
                headers=account["headers"],
            )
        )
    return responses


# ---------------------------------------------------------------------------
# 1) 장비 구매 → 장착 → 강화 (무반응 회귀)
# ---------------------------------------------------------------------------


def test_buy_returns_visible_feedback_and_auto_equips_empty_slot() -> None:
    account = make_account("구매테스트")
    seed_chips(account, 2000)

    response = client.post(
        "/api/chat/community/arena/shop/buy",
        json={"item_id": "weapon_branch", "request_id": "buy-1"},
        headers=account["headers"],
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "created"
    assert body["auto_equipped"] is True
    assert body["item"]["owned"] is True
    assert body["item"]["equipped"] is True
    assert "구매 완료" in body["message"]
    assert body["spent_chips"] == 250

    # 캐릭터 응답에도 장착 상태와 스탯 상승이 바로 반영됩니다.
    character = client.get(
        "/api/chat/community/arena/character", headers=account["headers"]
    ).json()
    assert character["equipped_ids"]["weapon"] == "weapon_branch"
    assert character["character"]["stats"]["attack"] > character["character"]["base_stats"]["attack"]


def test_buy_second_item_same_slot_reports_equip_needed() -> None:
    account = make_account("구매테스트2")
    seed_chips(account, 3000)
    client.post(
        "/api/chat/community/arena/shop/buy",
        json={"item_id": "weapon_branch"},
        headers=account["headers"],
    )
    response = client.post(
        "/api/chat/community/arena/shop/buy",
        json={"item_id": "weapon_steel"},
        headers=account["headers"],
    )
    assert response.status_code == 200
    body = response.json()
    assert body["auto_equipped"] is False
    assert body["item"]["owned"] is True
    assert body["item"]["equipped"] is False
    assert "장착" in body["message"]

    equipped = client.post(
        "/api/chat/community/arena/equipment/equip",
        json={"item_id": "weapon_steel", "equipped": True},
        headers=account["headers"],
    )
    assert equipped.status_code == 200
    assert equipped.json()["equipped_ids"]["weapon"] == "weapon_steel"
    assert "장착 완료" in equipped.json()["message"]


def test_buy_twice_is_rejected_with_item_name() -> None:
    account = make_account("중복구매")
    seed_chips(account, 2000)
    client.post(
        "/api/chat/community/arena/shop/buy",
        json={"item_id": "armor_leather"},
        headers=account["headers"],
    )
    response = client.post(
        "/api/chat/community/arena/shop/buy",
        json={"item_id": "armor_leather"},
        headers=account["headers"],
    )
    assert response.status_code == 409
    # 예전에는 'armor_leather' 같은 내부 id가 그대로 노출됐습니다.
    assert response.json()["detail"] == "가죽 조끼"


def test_character_row_is_persisted_with_created_at() -> None:
    account = make_account("저장테스트")
    client.get("/api/chat/community/arena/character", headers=account["headers"])

    rows = [row for row in DB.tables["arena_characters"] if row["account_key"] == account["account"].key]
    assert len(rows) == 1
    # created_at: null을 보내면 not null default 컬럼에서 insert가 실패합니다(과거 버그).
    assert rows[0]["created_at"]


# ---------------------------------------------------------------------------
# 2) 일일 도전 횟수 + 광고 충전
# ---------------------------------------------------------------------------


def test_daily_status_defaults_to_ten_free_battles() -> None:
    account = make_account("횟수기본")
    seed_chips(account, 1000)

    body = client.get("/api/chat/community/arena/me", headers=account["headers"]).json()
    daily = body["daily"]
    assert daily["free_battles_per_day"] == 10
    assert daily["daily_battles_used"] == 0
    assert daily["daily_battles_limit"] == 10
    assert daily["daily_battles_remaining"] == 10
    assert daily["ad_refill_amount"] == 5
    assert daily["ad_refills_today"] == 0
    assert daily["ad_refill_daily_max"] >= 5
    assert daily["ad_refill_available"] is True


def test_battle_uses_one_ticket_and_blocks_after_daily_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("횟수소진")
    seed_chips(account, 5000)
    monkeypatch.setattr(arena, "simulate_battle", lambda *a, **k: fixed_battle("win"))

    responses = play_ai(account, times=arena.DAILY_FREE_BATTLES)
    assert all(r.status_code == 200 for r in responses)
    assert responses[-1].json()["daily"]["daily_battles_remaining"] == 0

    blocked = play_ai(account, times=1)[0]
    assert blocked.status_code == 429
    detail = blocked.json()["detail"]
    assert "도전 횟수를 모두 사용" in detail
    assert "광고" in detail

    # 막힌 시도는 칩을 건드리지 않습니다.
    balance = client.get("/api/chat/community/chips", headers=account["headers"]).json()["chips"]["balance"]
    assert balance == chips.balance(account["account"])


def test_ad_refill_adds_five_battles_and_is_deduplicated() -> None:
    account = make_account("광고충전")
    seed_chips(account, 5000)

    first = client.post(
        "/api/chat/community/arena/refill-ad",
        json={"ad_session": "ad-test-1", "ad_unit": "test-unit"},
        headers=account["headers"],
    )
    assert first.status_code == 200
    body = first.json()
    assert body["awarded"] == 5
    assert body["daily"]["daily_battles_limit"] == 15
    assert body["daily"]["daily_battles_remaining"] == 15
    assert body["daily"]["ad_refills_today"] == 1

    # 같은 광고 시청(session)은 다시 충전되지 않습니다.
    duplicate = client.post(
        "/api/chat/community/arena/refill-ad",
        json={"ad_session": "ad-test-1"},
        headers=account["headers"],
    )
    assert duplicate.status_code == 409

    # 다른 광고라도 15초 쿨다운 안에서는 막힙니다.
    too_fast = client.post(
        "/api/chat/community/arena/refill-ad",
        json={"ad_session": "ad-test-2"},
        headers=account["headers"],
    )
    assert too_fast.status_code == 429
    assert "초 간격" in too_fast.json()["detail"]


def test_ad_refill_daily_max(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("광고상한")
    seed_chips(account, 5000)

    # 쿨다운을 건너뛰기 위해 방금 남긴 기록의 시각을 과거로 옮깁니다.
    def past_refills() -> None:
        # 오늘 안에서 쿨다운(15초)만 지난 시각으로 옮깁니다(일일 상한은 그대로).
        stamp = (arena._now() - timedelta(seconds=60)).isoformat()
        for row in DB.tables["chip_ledger"]:
            if row.get("action") == arena.QUOTA_REFILL_ACTION:
                row["created_at"] = stamp

    for index in range(arena.AD_REFILL_DAILY_MAX):
        response = client.post(
            "/api/chat/community/arena/refill-ad",
            json={"ad_session": f"ad-max-{index}"},
            headers=account["headers"],
        )
        assert response.status_code == 200, response.text
        past_refills()

    overflow = client.post(
        "/api/chat/community/arena/refill-ad",
        json={"ad_session": "ad-max-over"},
        headers=account["headers"],
    )
    assert overflow.status_code == 429
    assert f"{arena.AD_REFILL_DAILY_MAX}회" in overflow.json()["detail"]


def test_refill_lets_player_battle_again(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("충전후대전")
    seed_chips(account, 5000)
    monkeypatch.setattr(arena, "simulate_battle", lambda *a, **k: fixed_battle("lose"))

    assert all(r.status_code == 200 for r in play_ai(account, times=arena.DAILY_FREE_BATTLES))
    assert play_ai(account, times=1)[0].status_code == 429

    refill = client.post(
        "/api/chat/community/arena/refill-ad",
        json={"ad_session": "ad-after-limit"},
        headers=account["headers"],
    )
    assert refill.status_code == 200
    assert refill.json()["daily"]["daily_battles_remaining"] == 5
    assert play_ai(account, times=1)[0].status_code == 200


def test_battle_ticket_survives_process_restart() -> None:
    """도전권 기록은 칩 원장(Supabase)에 남아 재시작(메모리 초기화) 후에도 유지됩니다."""
    account = make_account("재시작유지")
    seed_chips(account, 5000)

    tickets_before = len([r for r in DB.tables["chip_ledger"] if r.get("action") == arena.QUOTA_BATTLE_ACTION])
    assert tickets_before == 0

    arena._consume_battle_ticket(account["account"], "battle-restart-1", "ai", opponent="bot:easy")
    stored = [r for r in DB.tables["chip_ledger"] if r.get("action") == arena.QUOTA_BATTLE_ACTION]
    assert len(stored) == 1
    assert stored[0]["delta"] == 0
    assert "created_at" in stored[0] and stored[0]["created_at"]

    arena.reset_runtime_state()
    status = arena.daily_status(account["account"])
    assert status["daily_battles_used"] == 1
    assert status["daily_battles_remaining"] == arena.DAILY_FREE_BATTLES - 1


def test_pvp_battle_also_uses_a_ticket(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("PvP횟수")
    rival = make_account("PvP상대")
    seed_chips(account, 5000)
    seed_chips(rival, 5000)
    monkeypatch.setattr(arena, "simulate_battle", lambda *a, **k: fixed_battle("win"))

    # 상대 캐릭터가 아레나에 있어야 PvP 상대로 찾을 수 있습니다.
    client.get("/api/chat/community/arena/character", headers=rival["headers"])
    before = client.get("/api/chat/community/arena/me", headers=account["headers"]).json()["daily"]
    response = client.post(
        "/api/chat/community/arena/battle/pvp",
        json={"opponent": rival["account"].key, "wager": 10},
        headers=account["headers"],
    )
    assert response.status_code == 200
    after = response.json()["daily"]
    assert after["daily_battles_used"] == before["daily_battles_used"] + 1


# ---------------------------------------------------------------------------
# 3) 기대 환수율은 항상 100% 미만(하우스 유리)
# ---------------------------------------------------------------------------


def _maxed_player() -> dict:
    stats = dict(arena.BASE_STATS)
    for item in arena.EQUIPMENT_CATALOG:
        for stat, value in arena._item_stats(item, arena.ENHANCE_MAX_LEVEL).items():
            stats[stat] = stats.get(stat, 0) + int(value)
    return {**stats, "name": "최강"}


def test_expected_return_is_always_below_one() -> None:
    player = _maxed_player()
    for difficulty, bot in arena.AI_BOTS.items():
        matchup = arena.estimate_matchup(player, {**bot["stats"], "name": bot["name"]})
        assert 0 < matchup["expected_return"] < 1.0, (difficulty, matchup)
        # 목표 환수율(94%)에서 크게 벗어나지 않습니다(최대 배율 상한에 걸리는 경우만 낮아짐).
        assert matchup["expected_return"] <= arena.REWARD_TARGET_RTP + 0.001, (difficulty, matchup)


def test_strong_character_vs_dummy_pays_under_stake() -> None:
    """강한 캐릭터가 약한 허수아비를 이겨도 환수율은 94%로 고정됩니다(채굴 방지)."""
    matchup = arena.estimate_matchup(
        _maxed_player(), {**arena.AI_BOTS["easy"]["stats"], "name": "연습용 허수아비"}
    )
    assert matchup["win_chance"] > 0.9
    assert matchup["win_payout_multiplier"] < 1.0
    assert abs(matchup["expected_return"] - arena.REWARD_TARGET_RTP) < 0.01


def test_bots_endpoint_exposes_daily_quota() -> None:
    account = make_account("봇목록")
    body = client.get("/api/chat/community/arena/bots", headers=account["headers"]).json()
    assert body["daily"]["daily_battles_limit"] >= 10
    for bot in body["bots"]:
        assert 0 < bot["expected_return"] < 1.0
