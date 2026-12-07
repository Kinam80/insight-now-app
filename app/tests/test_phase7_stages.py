"""7단계: 아레나 100단계 스테이지 · 101층 무한 도전 · 승리 보상 2배 광고 검증.

확인하는 것
- 10구역 × 10층 100단계 구성과 10층마다 보스(이름·능력치)가 맞는지
- 101층부터 같은 규칙으로 계속 강해지는지(무한 도전)
- 아직 열리지 않은 층을 막는지(도전권·칩을 낭비하지 않는지)
- 승리 시 진행도가 서버에 남고, 같은 층은 한 번만 클리어로 기록되는지
- 승리 보상 2배가 광고 1편당 **한 번만**, 그 승리의 정산액만큼만 지급되는지
- 스테이지도 기존 하루 도전권 10회·광고 충전 규칙을 그대로 쓰는지
- 기대 환수율이 어떤 층에서도 94%를 넘지 않는지, 리워드 포인트를 건드리지 않는지
"""

from __future__ import annotations

import os
import random
import sys
import uuid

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
from app.services import arena, chips, points, stage_catalog  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

app = FastAPI()
app.include_router(chat.router, prefix="/api")
client = TestClient(app)

_SEQ = {"n": 0}


def make_account(nickname: str) -> dict:
    _SEQ["n"] += 1
    user_id = f"p7s-{_SEQ['n']}"
    email = f"p7s-{_SEQ['n']}@example.com"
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
            dedupe_key=f"p7s-seed:{account['id']}",
        )


@pytest.fixture(autouse=True)
def _reset() -> None:
    reset()


def force_battle(monkeypatch, result: str = "win") -> None:
    """전투 결과를 고정합니다(승패에 따라 보상·진행도를 정확히 확인하려고)."""
    real = arena.simulate_battle

    def fake(player, opponent, *, rng=None):
        battle = dict(real(player, opponent, rng=rng))
        battle["result"] = result
        if result == "win":
            battle["opponent_hp"] = 0
            battle["player_hp"] = max(1, int(player["hp"]) // 2)
        elif result == "lose":
            battle["player_hp"] = 0
            battle["opponent_hp"] = max(1, int(opponent["hp"]) // 2)
        else:
            battle["player_hp"] = max(1, int(player["hp"]) // 3)
            battle["opponent_hp"] = max(1, int(opponent["hp"]) // 3)
        return battle

    monkeypatch.setattr(arena, "simulate_battle", fake)


def stages(account: dict, **params) -> dict:
    response = client.get(
        "/api/chat/community/arena/stages", params=params, headers=account["headers"]
    )
    assert response.status_code == 200, response.text
    return response.json()


def battle(account: dict, stage: int, wager: int = 10):
    return client.post(
        "/api/chat/community/arena/stages/battle",
        json={"stage": stage, "wager": wager, "request_id": f"s-{uuid.uuid4().hex}"},
        headers=account["headers"],
    )


def clear_stage(account: dict, stage: int, wager: int = 10) -> dict:
    response = battle(account, stage, wager)
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------------------
# 1) 카탈로그 — 10구역 × 10층, 10층 보스, 101층 무한 도전
# ---------------------------------------------------------------------------

def test_one_hundred_stages_are_ten_zones_of_ten_floors() -> None:
    zones = stage_catalog.zone_list()
    assert len(zones) == 10
    assert [zone["from_stage"] for zone in zones] == [1, 11, 21, 31, 41, 51, 61, 71, 81, 91]
    assert [zone["to_stage"] for zone in zones] == [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]

    expected_bosses = {
        10: "물타기 대왕 슬라임",
        20: "작전세력 두목",
        30: "무차입 공매도 기사",
        40: "매파 연준 골렘",
        50: "어닝쇼크 히드라",
        60: "재고폭탄 메카",
        70: "킹달러 레비아탄",
        80: "마진콜 사신",
        90: "사이드카 타이탄",
        100: "블랙스완 드래곤",
    }
    for stage, boss_name in expected_bosses.items():
        info = stage_catalog.stage_info(stage)
        assert info["is_boss"] is True
        assert info["name"] == boss_name
        assert info["stage"] == stage

    # 보스가 아닌 층은 일반 적입니다.
    for stage in (1, 9, 11, 47, 99):
        assert stage_catalog.stage_info(stage)["is_boss"] is False

    zone_names = [zone["name"] for zone in zones]
    assert zone_names[0] == "동학개미 입문"
    assert zone_names[-1] == "월스트리트 정상"


def test_stage_stats_grow_and_bosses_are_stronger_than_normal_floors() -> None:
    previous = stage_catalog.stage_stats(1)
    for stage in range(2, 101):
        if stage_catalog.is_boss_stage(stage):
            # 10층 보스는 바로 앞 일반 층보다 확실히 강합니다(구역의 관문).
            boss = stage_catalog.stage_stats(stage)
            assert boss["hp"] > previous["hp"] * 1.3
            assert boss["attack"] > previous["attack"]
            assert boss["defense"] > previous["defense"]
            continue
        current = stage_catalog.stage_stats(stage)
        assert current["hp"] >= previous["hp"]
        assert current["attack"] >= previous["attack"]
        previous = current


def test_infinite_stages_beyond_100_keep_scaling() -> None:
    info = stage_catalog.stage_info(101)
    assert info["infinite"] is True
    assert "무한 도전" in info["zone_name"]
    assert stage_catalog.stage_stats(101)["hp"] > stage_catalog.stage_stats(99)["hp"]

    boss = stage_catalog.stage_info(110)
    assert boss["is_boss"] is True
    assert boss["name"].startswith("무한의 ")
    assert stage_catalog.stage_stats(110)["hp"] > stage_catalog.stage_stats(100)["hp"]


# ---------------------------------------------------------------------------
# 2) 진행도 · 잠긴 층
# ---------------------------------------------------------------------------

def test_dashboard_starts_at_stage_one_with_ten_zones() -> None:
    account = make_account("스테이지시작")
    seed_chips(account, 1000)

    body = stages(account, wager=10)
    assert body["status"] == "success"
    assert body["highest_cleared_stage"] == 0
    assert body["next_stage"] == 1
    assert body["current"]["stage"] == 1
    assert body["current"]["playable"] is True
    assert body["current"]["cleared"] is False
    assert body["current"]["expected_win_chips"] >= 0
    assert body["current"]["expected_double_chips"] == body["current"]["expected_win_chips"] * 2
    assert len(body["zones"]) == 10
    assert body["next_boss"]["stage"] == 10
    assert body["next_boss"]["is_boss"] is True
    # 기존 하루 도전권 규칙이 그대로 내려옵니다(스테이지도 같은 도전권을 씁니다).
    assert body["daily"]["free_battles_per_day"] == 10
    assert body["daily"]["daily_battles_remaining"] == 10
    assert body["currency"] == "game_chips"
    assert body["reward_rules"]["target_rtp"] == 0.94


def test_locked_stage_is_rejected_without_burning_chips_or_tickets() -> None:
    account = make_account("잠긴층")
    seed_chips(account, 1000)
    before = chips.balance(account["account"])

    response = battle(account, 3)
    assert response.status_code == 409
    assert "1층부터" in response.json()["detail"]
    assert response.headers.get("X-Arena-Stage-Highest") == "0"

    assert chips.balance(account["account"]) == before
    assert stages(account)["daily"]["daily_battles_used"] == 0


def test_stage_win_advances_highest_cleared_stage_and_persists(monkeypatch) -> None:
    account = make_account("클리어진행")
    seed_chips(account, 2000)
    force_battle(monkeypatch, "win")

    body = clear_stage(account, 1, wager=10)
    assert body["result"] == "win"
    assert body["kind"] == "stage"
    assert body["stage"] == 1
    assert body["is_boss"] is False
    assert body["first_clear"] is True
    assert body["highest_cleared_stage"] == 1
    assert body["next_stage"] == 2
    assert body["reward_token"] == body["battle_id"]
    assert body["double_available"] is True
    assert body["double_bonus_chips"] == body["payout"] > 0

    # 진행도는 칩 원장(delta 0 표식)에 남아 서버가 재시작돼도 유지됩니다.
    markers = [
        row
        for row in DB.tables["chip_ledger"]
        if row.get("action") == arena.STAGE_CLEAR_ACTION
        and row.get("account_key") == account["account"].key
    ]
    assert len(markers) == 1
    assert markers[0]["delta"] == 0
    assert markers[0]["metadata"]["stage"] == 1

    # 앱이 다시 읽어도 최고 기록이 그대로입니다.
    after = stages(account)
    assert after["highest_cleared_stage"] == 1
    assert after["next_stage"] == 2
    assert after["current"]["stage"] == 2
    assert after["next_boss"]["stage"] == 10

    # 다음 층도 이제 도전할 수 있습니다.
    second = clear_stage(account, 2)
    assert second["highest_cleared_stage"] == 2


def test_losing_stage_does_not_advance_progress(monkeypatch) -> None:
    account = make_account("클리어실패")
    seed_chips(account, 2000)
    force_battle(monkeypatch, "lose")

    body = clear_stage(account, 1)
    assert body["result"] == "lose"
    assert body["first_clear"] is False
    assert body["highest_cleared_stage"] == 0
    assert body["double_available"] is False
    assert body["reward_token"] is None
    assert body["payout"] == 0

    assert stages(account)["highest_cleared_stage"] == 0


def test_replaying_cleared_stage_does_not_add_second_clear_marker(monkeypatch) -> None:
    account = make_account("재도전")
    seed_chips(account, 3000)
    force_battle(monkeypatch, "win")

    clear_stage(account, 1)
    again = clear_stage(account, 1)
    assert again["first_clear"] is False
    assert again["highest_cleared_stage"] == 1

    markers = [
        row
        for row in DB.tables["chip_ledger"]
        if row.get("action") == arena.STAGE_CLEAR_ACTION
        and row.get("account_key") == account["account"].key
    ]
    assert len(markers) == 1


def test_boss_stage_clears_open_next_zone(monkeypatch) -> None:
    account = make_account("보스돌파")
    seed_chips(account, 5000)
    force_battle(monkeypatch, "win")

    for stage in range(1, 11):
        body = clear_stage(account, stage)
        assert body["stage"] == stage
    assert body["is_boss"] is True
    assert body["stage_info"]["name"] == "물타기 대왕 슬라임"
    assert body["highest_cleared_stage"] == 10

    after = stages(account)
    assert after["current"]["stage"] == 11
    assert after["current"]["zone_name"] == "테마주 광풍"
    assert after["next_boss"]["stage"] == 20


# ---------------------------------------------------------------------------
# 3) 하루 도전권 공유
# ---------------------------------------------------------------------------

def test_stage_battles_share_the_daily_ticket_quota(monkeypatch) -> None:
    account = make_account("도전권공유")
    seed_chips(account, 5000)
    force_battle(monkeypatch, "win")

    for _ in range(10):
        assert battle(account, 1).status_code == 200

    blocked = battle(account, 1)
    assert blocked.status_code == 429
    assert "도전권" in blocked.json()["detail"] or "도전" in blocked.json()["detail"]
    assert stages(account)["daily"]["daily_battles_remaining"] == 0

    refill = client.post(
        "/api/chat/community/arena/refill-ad",
        json={"ad_session": "ad-session-stage-1"},
        headers=account["headers"],
    )
    assert refill.status_code == 200
    assert refill.json()["awarded"] == 5
    assert battle(account, 1).status_code == 200


# ---------------------------------------------------------------------------
# 4) 승리 보상 2배 광고
# ---------------------------------------------------------------------------

def test_stage_win_reward_doubles_once_per_win(monkeypatch) -> None:
    account = make_account("보상2배")
    seed_chips(account, 2000)
    force_battle(monkeypatch, "win")

    won = clear_stage(account, 1, wager=10)
    payout = won["payout"]
    assert payout > 0
    balance_after_battle = chips.balance(account["account"])

    claim = client.post(
        "/api/chat/community/arena/stages/reward-ad",
        json={"battle_id": won["battle_id"], "ad_session": "ad-double-session-1"},
        headers=account["headers"],
    )
    assert claim.status_code == 200, claim.text
    body = claim.json()
    assert body["doubled"] is True
    assert body["awarded"] == payout
    assert body["reward_total"] == payout * 2
    assert body["chips"] == balance_after_battle + payout
    assert "2배" in body["message"] or "한 번 더" in body["message"]

    # 같은 전투로 다시 호출하면 한 푼도 더 나가지 않습니다.
    again = client.post(
        "/api/chat/community/arena/stages/reward-ad",
        json={"battle_id": won["battle_id"], "ad_session": "ad-double-session-2"},
        headers=account["headers"],
    )
    assert again.status_code == 409
    assert chips.balance(account["account"]) == balance_after_battle + payout

    status = client.get(
        "/api/chat/community/arena/stages/reward",
        params={"battle_id": won["battle_id"]},
        headers=account["headers"],
    ).json()
    assert status["doubled"] is True
    assert status["available"] is False

    doubles = [
        row
        for row in DB.tables["chip_ledger"]
        if row.get("action") == arena.STAGE_DOUBLE_ACTION
        and row.get("account_key") == account["account"].key
    ]
    assert len(doubles) == 1
    assert doubles[0]["delta"] == payout


def test_one_ad_session_cannot_double_two_different_wins(monkeypatch) -> None:
    account = make_account("광고재사용")
    seed_chips(account, 3000)
    force_battle(monkeypatch, "win")

    first = clear_stage(account, 1)
    second = clear_stage(account, 2)

    ok = client.post(
        "/api/chat/community/arena/stages/reward-ad",
        json={"battle_id": first["battle_id"], "ad_session": "ad-session-shared"},
        headers=account["headers"],
    )
    assert ok.status_code == 200

    reused = client.post(
        "/api/chat/community/arena/stages/reward-ad",
        json={"battle_id": second["battle_id"], "ad_session": "ad-session-shared"},
        headers=account["headers"],
    )
    assert reused.status_code == 409
    assert "광고" in reused.json()["detail"]


def test_double_reward_requires_a_stage_win(monkeypatch) -> None:
    account = make_account("승리만2배")
    seed_chips(account, 3000)
    force_battle(monkeypatch, "lose")
    lost = clear_stage(account, 1)

    response = client.post(
        "/api/chat/community/arena/stages/reward-ad",
        json={"battle_id": lost["battle_id"], "ad_session": "ad-session-lose"},
        headers=account["headers"],
    )
    assert response.status_code == 422

    unknown = client.post(
        "/api/chat/community/arena/stages/reward-ad",
        json={"battle_id": "not-a-real-battle", "ad_session": "ad-session-unknown"},
        headers=account["headers"],
    )
    assert unknown.status_code == 422

    # AI 대전 승리는 스테이지 승리가 아니므로 2배 대상이 아닙니다.
    force_battle(monkeypatch, "win")
    ai = client.post(
        "/api/chat/community/arena/battle/ai",
        json={"bot": "easy", "wager": 10, "request_id": f"ai-{uuid.uuid4().hex}"},
        headers=account["headers"],
    )
    assert ai.status_code == 200
    ai_double = client.post(
        "/api/chat/community/arena/stages/reward-ad",
        json={"battle_id": ai.json()["battle_id"], "ad_session": "ad-session-ai"},
        headers=account["headers"],
    )
    assert ai_double.status_code == 422


def test_double_reward_rejects_bad_ad_session(monkeypatch) -> None:
    account = make_account("광고형식")
    seed_chips(account, 2000)
    force_battle(monkeypatch, "win")
    won = clear_stage(account, 1)

    response = client.post(
        "/api/chat/community/arena/stages/reward-ad",
        json={"battle_id": won["battle_id"], "ad_session": "abc"},
        headers=account["headers"],
    )
    # ad_session 최소 길이(4)는 pydantic이 먼저 막습니다.
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# 5) 재화 원칙 · 기대 환수율
# ---------------------------------------------------------------------------

def test_stage_rewards_never_use_reward_points(monkeypatch) -> None:
    account = make_account("재화분리")
    seed_chips(account, 3000)
    force_battle(monkeypatch, "win")
    won = clear_stage(account, 1)
    client.post(
        "/api/chat/community/arena/stages/reward-ad",
        json={"battle_id": won["battle_id"], "ad_session": "ad-session-points"},
        headers=account["headers"],
    )
    assert DB.tables["point_ledger"] == []
    assert chips.balance(account["account"]) > 0


@pytest.mark.parametrize(
    "stage",
    [1, 5, 10, 20, 35, 50, 65, 80, 90, 100, 120],
)
def test_stage_expected_return_stays_under_target(stage: int) -> None:
    player = {"attack": 81, "defense": 59, "hp": 500, "crit": 39, "name": "최강"}
    info = stage_catalog.stage_info(stage)
    matchup = arena.estimate_matchup(player, {**info["stats"], "name": info["name"]})
    assert matchup["expected_return"] <= 0.9401
    assert matchup["win_payout_multiplier"] <= arena.REWARD_MAX_MULTIPLIER


def test_stage_battle_records_are_tagged_with_stage(monkeypatch) -> None:
    account = make_account("전투기록")
    seed_chips(account, 2000)
    force_battle(monkeypatch, "win")
    clear_stage(account, 1)

    rows = client.get(
        "/api/chat/community/arena/battles", headers=account["headers"]
    ).json()["battles"]
    stage_rows = [row for row in rows if row.get("kind") == "stage"]
    assert stage_rows
    assert stage_rows[0]["stage"] == 1
    assert stage_rows[0]["opponent_key"] == "stage:1"


def test_progress_survives_memory_fallback(monkeypatch) -> None:
    """칩 원장 테이블이 없는 환경(메모리 폴백)에서도 진행도·2배가 동작합니다."""
    account = make_account("메모리폴백")
    seed_chips(account, 2000)
    DB.chips_present = False
    chips.storage_mode(force=True)
    arena.storage_mode(force=True)
    force_battle(monkeypatch, "win")

    try:
        body = clear_stage(account, 1)
        assert body["highest_cleared_stage"] == 1
        assert stages(account)["highest_cleared_stage"] == 1

        claim = client.post(
            "/api/chat/community/arena/stages/reward-ad",
            json={"battle_id": body["battle_id"], "ad_session": "ad-session-memory"},
            headers=account["headers"],
        )
        assert claim.status_code == 200
        assert claim.json()["awarded"] == body["payout"]
    finally:
        DB.chips_present = True
        chips.storage_mode(force=True)
        arena.storage_mode(force=True)


def test_stage_health_endpoint_reports_stage_system() -> None:
    body = client.get("/api/chat/community/phase5/health").json()
    assert body["stages"]["max_designed_stage"] == 100
    assert body["stages"]["zones"] == 10
    assert body["stages"]["double_limit_per_win"] == 1
    assert body["stages"]["boss_every"] == 10
