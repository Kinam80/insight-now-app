"""5단계(2): 캐릭터 · 장비 · 강화 · 아레나 대전 — 칩 싱크와 전투 정산."""

from __future__ import annotations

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
from app.services import arena, chips, points  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

app = FastAPI()
app.include_router(chat.router, prefix="/api")
client = TestClient(app)

_SEQ = {"n": 0}


def make_account(nickname: str) -> dict:
    _SEQ["n"] += 1
    user_id = f"p5a-{_SEQ['n']}"
    email = f"p5a-{_SEQ['n']}@example.com"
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


def seed_chips(account: dict, amount: int = 500) -> None:
    chips.ensure_starter(account["account"])
    if amount > chips.STARTER_CHIPS:
        chips.append(
            account["account"],
            amount - chips.STARTER_CHIPS,
            "seed",
            reason="테스트 칩",
            dedupe_key=f"p5a-seed:{account['id']}",
        )


def chips_of(account: dict) -> int:
    return chips.balance(account["account"])


@pytest.fixture(autouse=True)
def _reset() -> None:
    reset()


def fixed_battle(result: str = "win") -> dict:
    """결정적 전투 결과(시뮬레이션 대역)."""
    return {
        "result": result,
        "turns": 3,
        "player_hp": 80 if result != "lose" else 0,
        "opponent_hp": 0 if result == "win" else 20,
        "player_max_hp": 120,
        "opponent_max_hp": 120,
        "log": [
            {"turn": 1, "actor": "player", "damage": 30, "crit": False, "player_hp": 120, "opponent_hp": 90, "text": "공격"},
            {"turn": 1, "actor": "opponent", "damage": 20, "crit": False, "player_hp": 100, "opponent_hp": 90, "text": "반격"},
        ],
    }


def patch_matchup(monkeypatch: pytest.MonkeyPatch, multiplier: float = 1.88) -> None:
    monkeypatch.setattr(
        arena,
        "estimate_matchup",
        lambda player, opponent, simulations=0: {
            "win_chance": 0.5,
            "draw_chance": 0.0,
            "lose_chance": 0.5,
            "win_payout_multiplier": multiplier,
            "expected_return": round(0.5 * multiplier, 4),
        },
    )


# ---------------------------------------------------------------------------
# 캐릭터 · 스탯
# ---------------------------------------------------------------------------


def test_character_is_created_once_with_base_stats() -> None:
    account = make_account("첫검객")
    first = client.get("/api/chat/community/arena/character", headers=account["headers"])
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["character"]["rating"] == arena.START_RATING
    assert body["character"]["stats"] == arena.BASE_STATS
    assert body["character"]["battles"] == 0
    assert body["character"]["name"] == "첫검객"
    assert body["chip_balance"] if "chip_balance" in body else True

    second = client.get("/api/chat/community/arena/character", headers=account["headers"])
    assert second.json()["character"]["account_key"] == body["character"]["account_key"]
    assert len(DB.tables["arena_characters"]) == 1


def test_buy_equipment_spends_chips_and_equips_it() -> None:
    account = make_account("장비개미")
    seed_chips(account, 1000)
    points_before = points.balance(account["account"])

    shop = client.get("/api/chat/community/arena/shop", headers=account["headers"]).json()
    weapon = next(item for item in shop["items"] if item["id"] == "weapon_branch")
    assert weapon["price_chips"] == 250
    assert weapon["owned"] is False
    assert weapon["affordable"] is True

    response = client.post(
        "/api/chat/community/arena/shop/buy",
        json={"item_id": "weapon_branch", "request_id": "buy-1"},
        headers=account["headers"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["item"]["owned"] is True
    assert body["item"]["equipped"] is True
    assert body["chips"] == 750
    assert chips_of(account) == 750
    # 공격력 = 기본 14 + 나뭇가지 4
    assert body["character"]["stats"]["attack"] == arena.BASE_STATS["attack"] + 4
    # 리워드 포인트는 그대로입니다.
    assert points.balance(account["account"]) == points_before
    assert not any(
        row["action"].startswith("arena") for row in DB.ledger_rows(f"user:{account['id']}")
    )


def test_cannot_buy_same_equipment_twice() -> None:
    account = make_account("중복개미")
    seed_chips(account, 1000)
    first = client.post(
        "/api/chat/community/arena/shop/buy",
        json={"item_id": "weapon_branch"},
        headers=account["headers"],
    )
    assert first.status_code == 200
    second = client.post(
        "/api/chat/community/arena/shop/buy",
        json={"item_id": "weapon_branch"},
        headers=account["headers"],
    )
    assert second.status_code == 409
    assert chips_of(account) == 750


def test_buy_without_chips_is_rejected_and_nothing_is_saved() -> None:
    account = make_account("무일푼검객")
    seed_chips(account, 500)
    response = client.post(
        "/api/chat/community/arena/shop/buy",
        json={"item_id": "weapon_meteor"},
        headers=account["headers"],
    )
    assert response.status_code == 422
    assert chips_of(account) == 500
    assert DB.tables["arena_inventory"] == []


def test_unknown_equipment_is_404() -> None:
    account = make_account("없는장비")
    seed_chips(account, 500)
    response = client.post(
        "/api/chat/community/arena/shop/buy",
        json={"item_id": "weapon_legend"},
        headers=account["headers"],
    )
    assert response.status_code == 404


def test_one_item_equipped_per_slot() -> None:
    account = make_account("슬롯개미")
    seed_chips(account, 3000)
    for item_id in ("weapon_branch", "weapon_steel"):
        response = client.post(
            "/api/chat/community/arena/shop/buy",
            json={"item_id": item_id},
            headers=account["headers"],
        )
        assert response.status_code == 200, response.text

    # 두 번째 무기는 빈 슬롯이 아니므로 자동 장착되지 않습니다.
    shop = client.get("/api/chat/community/arena/shop", headers=account["headers"]).json()
    steel = next(item for item in shop["items"] if item["id"] == "weapon_steel")
    branch = next(item for item in shop["items"] if item["id"] == "weapon_branch")
    assert branch["equipped"] is True
    assert steel["equipped"] is False

    swap = client.post(
        "/api/chat/community/arena/equipment/equip",
        json={"item_id": "weapon_steel", "equipped": True},
        headers=account["headers"],
    )
    assert swap.status_code == 200, swap.text
    assert swap.json()["equipped_ids"]["weapon"] == "weapon_steel"
    assert swap.json()["character"]["stats"]["attack"] == arena.BASE_STATS["attack"] + 9

    shop = client.get("/api/chat/community/arena/shop", headers=account["headers"]).json()
    branch = next(item for item in shop["items"] if item["id"] == "weapon_branch")
    assert branch["equipped"] is False


def test_equip_unowned_item_is_rejected() -> None:
    account = make_account("미보유개미")
    seed_chips(account, 500)
    response = client.post(
        "/api/chat/community/arena/equipment/equip",
        json={"item_id": "armor_leather"},
        headers=account["headers"],
    )
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# 강화
# ---------------------------------------------------------------------------


def test_enhance_cost_and_rate_tables() -> None:
    assert arena.enhance_cost("weapon_branch", 0) == 40
    assert arena.enhance_cost("weapon_steel", 0) == int(round(40 * 1.8))  # 72
    assert arena.enhance_cost("weapon_meteor", 0) == int(round(40 * 2.8))  # 112
    assert arena.enhance_cost("weapon_branch", arena.ENHANCE_MAX_LEVEL) is None
    assert arena.enhance_rate(0) == 0.95
    assert arena.enhance_rate(9) == 0.15
    assert arena.enhance_rate(arena.ENHANCE_MAX_LEVEL) is None
    # 레벨이 오를수록 비용은 오르고 확률은 내려갑니다.
    costs = [arena.enhance_cost("weapon_branch", level) for level in range(10)]
    assert costs == sorted(costs) and costs[0] < costs[-1]
    rates = [arena.enhance_rate(level) for level in range(10)]
    assert rates == sorted(rates, reverse=True)
    assert all(0 < rate < 1 for rate in rates)


def test_enhance_success_raises_level_and_spends_chips() -> None:
    account = make_account("강화성공")
    seed_chips(account, 600)
    client.post(
        "/api/chat/community/arena/shop/buy",
        json={"item_id": "weapon_branch"},
        headers=account["headers"],
    )
    balance_before = chips_of(account)

    result = arena.enhance(account["account"], "weapon_branch", rng=_ZeroRandom())
    assert result["success"] is True
    assert result["from_level"] == 0
    assert result["to_level"] == 1
    assert result["spent_chips"] == 40
    assert chips_of(account) == balance_before - 40
    assert result["item"]["enhance_level"] == 1
    # 나뭇가지 강화 +1 → 공격력 14 + 4 + 2
    assert result["character"]["stats"]["attack"] == arena.BASE_STATS["attack"] + 6


def test_enhance_failure_keeps_level_but_spends_chips() -> None:
    account = make_account("강화실패")
    seed_chips(account, 600)
    client.post(
        "/api/chat/community/arena/shop/buy",
        json={"item_id": "weapon_branch"},
        headers=account["headers"],
    )
    balance_before = chips_of(account)

    result = arena.enhance(account["account"], "weapon_branch", rng=_OneRandom())
    assert result["success"] is False
    assert result["to_level"] == 0
    assert result["spent_chips"] == 40
    assert chips_of(account) == balance_before - 40
    assert result["item"]["enhance_level"] == 0
    assert "실패" in result["message"]


def test_enhance_is_capped_at_plus_ten() -> None:
    account = make_account("만렙개미")
    seed_chips(account, 8000)
    client.post(
        "/api/chat/community/arena/shop/buy",
        json={"item_id": "weapon_branch"},
        headers=account["headers"],
    )
    for _ in range(arena.ENHANCE_MAX_LEVEL):
        arena.enhance(account["account"], "weapon_branch", rng=_ZeroRandom())

    response = client.post(
        "/api/chat/community/arena/enhance",
        json={"item_id": "weapon_branch"},
        headers=account["headers"],
    )
    assert response.status_code == 409
    shop = client.get("/api/chat/community/arena/shop", headers=account["headers"]).json()
    branch = next(item for item in shop["items"] if item["id"] == "weapon_branch")
    assert branch["enhance_level"] == arena.ENHANCE_MAX_LEVEL
    assert branch["enhance_cost"] is None


def test_enhance_requires_ownership() -> None:
    account = make_account("미보유강화")
    seed_chips(account, 500)
    response = client.post(
        "/api/chat/community/arena/enhance",
        json={"item_id": "weapon_branch"},
        headers=account["headers"],
    )
    assert response.status_code == 422
    assert chips_of(account) == 500


# ---------------------------------------------------------------------------
# AI 대전
# ---------------------------------------------------------------------------


def test_ai_win_pays_multiplier_and_moves_rating(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("AI승리")
    seed_chips(account, 500)
    patch_matchup(monkeypatch, 1.88)
    monkeypatch.setattr(arena, "simulate_battle", lambda p, o, rng=None: fixed_battle("win"))

    response = client.post(
        "/api/chat/community/arena/battle/ai",
        json={"bot": "normal", "wager": 20, "request_id": "ai-win-1"},
        headers=account["headers"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["result"] == "win"
    assert body["payout"] == 38  # 20 × 1.88
    assert body["net"] == 18
    assert body["chips"] == 500 - 20 + 38
    assert body["rating_after"] == arena.START_RATING + arena.AI_BOTS["normal"]["rating_win"]
    assert body["character"]["wins"] == 1
    assert body["log"]

    rows = DB.tables["arena_battles"]
    assert len(rows) == 1 and rows[0]["kind"] == "ai" and rows[0]["result"] == "win"


def test_ai_loss_costs_wager_and_rating(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("AI패배")
    seed_chips(account, 500)
    patch_matchup(monkeypatch)
    monkeypatch.setattr(arena, "simulate_battle", lambda p, o, rng=None: fixed_battle("lose"))

    body = client.post(
        "/api/chat/community/arena/battle/ai",
        json={"bot": "hard", "wager": 20},
        headers=account["headers"],
    ).json()
    assert body["result"] == "lose"
    assert body["payout"] == 0
    assert body["chips"] == 480
    assert body["rating_after"] == arena.START_RATING + arena.AI_BOTS["hard"]["rating_loss"]
    assert body["character"]["losses"] == 1


def test_ai_draw_refunds_wager(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("AI무승부")
    seed_chips(account, 500)
    patch_matchup(monkeypatch)
    monkeypatch.setattr(arena, "simulate_battle", lambda p, o, rng=None: fixed_battle("draw"))

    body = client.post(
        "/api/chat/community/arena/battle/ai",
        json={"bot": "easy", "wager": 30},
        headers=account["headers"],
    ).json()
    assert body["result"] == "draw"
    assert body["payout"] == 30
    assert body["net"] == 0
    assert body["chips"] == 500
    assert body["character"]["draws"] == 1


def test_ai_battle_validates_bot_and_wager() -> None:
    account = make_account("AI검증")
    seed_chips(account, 500)
    bad_bot = client.post(
        "/api/chat/community/arena/battle/ai",
        json={"bot": "nightmare", "wager": 20},
        headers=account["headers"],
    )
    assert bad_bot.status_code == 422
    too_small = client.post(
        "/api/chat/community/arena/battle/ai",
        json={"bot": "easy", "wager": arena.ARENA_MIN_WAGER - 1},
        headers=account["headers"],
    )
    assert too_small.status_code == 422
    too_big = client.post(
        "/api/chat/community/arena/battle/ai",
        json={"bot": "easy", "wager": arena.ARENA_MAX_WAGER + 1},
        headers=account["headers"],
    )
    assert too_big.status_code == 422


def test_ai_battle_without_chips_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("AI무일푼")
    seed_chips(account, 500)
    chips.append(
        account["account"],
        -500,
        "seed",
        reason="테스트 칩 소진",
        dedupe_key=f"p5a-drain:{account['id']}",
        min_balance=0,
    )
    response = client.post(
        "/api/chat/community/arena/battle/ai",
        json={"bot": "easy", "wager": 10},
        headers=account["headers"],
    )
    assert response.status_code == 422
    assert "게임 칩이 부족" in response.json()["detail"]


# ---------------------------------------------------------------------------
# PvP
# ---------------------------------------------------------------------------


def _create_opponent(nickname: str, item_id: str = "armor_leather") -> dict:
    opponent = make_account(nickname)
    seed_chips(opponent, 3000)
    client.get("/api/chat/community/arena/character", headers=opponent["headers"])
    if item_id:
        client.post(
            "/api/chat/community/arena/shop/buy",
            json={"item_id": item_id},
            headers=opponent["headers"],
        )
    return opponent


def test_pvp_battle_records_both_sides_and_rating(monkeypatch: pytest.MonkeyPatch) -> None:
    me = make_account("도전자")
    seed_chips(me, 1000)
    rival = _create_opponent("수비자")
    patch_matchup(monkeypatch, 1.85)
    monkeypatch.setattr(arena, "simulate_battle", lambda p, o, rng=None: fixed_battle("win"))

    response = client.post(
        "/api/chat/community/arena/battle/pvp",
        json={"opponent": rival["account"].key, "wager": 20, "request_id": "pvp-1"},
        headers=me["headers"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["result"] == "win"
    assert body["payout"] == 37
    assert body["rating_after"] > arena.START_RATING
    assert body["rating_delta"] >= 1

    # 상대(수비자)에게도 패배 기록과 레이팅 하락이 남습니다.
    rival_character = arena.overview(rival["account"])["character"]
    assert rival_character["losses"] == 1
    assert rival_character["rating"] < arena.START_RATING
    rows = [row for row in DB.tables["arena_battles"] if row["account_key"] == rival["account"].key]
    assert len(rows) == 1 and rows[0]["result"] == "lose"

    # 레이팅 총합은 보존됩니다(0섬 게임).
    my_rating = arena.overview(me["account"])["character"]["rating"]
    assert my_rating + rival_character["rating"] == arena.START_RATING * 2


def test_pvp_uses_opponent_equipment_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    me = make_account("스냅샷도전자")
    seed_chips(me, 1000)
    rival = _create_opponent("장비수비자", item_id="armor_dragon")
    captured: dict = {}

    def fake_battle(player, opponent, rng=None):
        captured["player"] = dict(player)
        captured["opponent"] = dict(opponent)
        return fixed_battle("win")

    patch_matchup(monkeypatch)
    monkeypatch.setattr(arena, "simulate_battle", fake_battle)

    client.post(
        "/api/chat/community/arena/battle/pvp",
        json={"opponent": rival["account"].key, "wager": 10},
        headers=me["headers"],
    )
    # 용비늘 판금(방어 +13, 체력 +60)이 상대 스냅샷에 반영됩니다.
    assert captured["opponent"]["defense"] == arena.BASE_STATS["defense"] + 13
    assert captured["opponent"]["hp"] == arena.BASE_STATS["hp"] + 60


def test_pvp_daily_limit_per_opponent(monkeypatch: pytest.MonkeyPatch) -> None:
    me = make_account("연속도전")
    seed_chips(me, 3000)
    rival = _create_opponent("단골상대", item_id=None)
    patch_matchup(monkeypatch)
    monkeypatch.setattr(arena, "simulate_battle", lambda p, o, rng=None: fixed_battle("win"))

    for index in range(arena.PVP_DAILY_PER_OPPONENT):
        response = client.post(
            "/api/chat/community/arena/battle/pvp",
            json={"opponent": rival["account"].key, "wager": 10, "request_id": f"lim-{index}"},
            headers=me["headers"],
        )
        assert response.status_code == 200, response.text

    blocked = client.post(
        "/api/chat/community/arena/battle/pvp",
        json={"opponent": rival["account"].key, "wager": 10},
        headers=me["headers"],
    )
    assert blocked.status_code == 409
    assert "하루" in blocked.json()["detail"]


def test_pvp_cannot_battle_self_or_unknown() -> None:
    me = make_account("자기대전")
    seed_chips(me, 500)
    client.get("/api/chat/community/arena/character", headers=me["headers"])
    itself = client.post(
        "/api/chat/community/arena/battle/pvp",
        json={"opponent": me["account"].key, "wager": 10},
        headers=me["headers"],
    )
    assert itself.status_code == 422
    assert "자기 자신" in itself.json()["detail"]

    ghost = client.post(
        "/api/chat/community/arena/battle/pvp",
        json={"opponent": "user:does-not-exist", "wager": 10},
        headers=me["headers"],
    )
    assert ghost.status_code == 404


def test_opponents_list_only_other_characters() -> None:
    me = make_account("목록나")
    seed_chips(me, 500)
    client.get("/api/chat/community/arena/character", headers=me["headers"])
    _create_opponent("목록상대1", item_id=None)
    _create_opponent("목록상대2", item_id=None)

    body = client.get("/api/chat/community/arena/opponents", headers=me["headers"]).json()
    keys = [row["key"] for row in body["opponents"]]
    assert me["account"].key not in keys
    assert len(keys) == 2
    assert all(row["daily_limit"] == arena.PVP_DAILY_PER_OPPONENT for row in body["opponents"])


# ---------------------------------------------------------------------------
# 랭킹 · 기록 · 규칙 공개
# ---------------------------------------------------------------------------


def test_leaderboard_orders_by_rating(monkeypatch: pytest.MonkeyPatch) -> None:
    low = make_account("하위랭커")
    high = make_account("상위랭커")
    for account in (low, high):
        seed_chips(account, 500)
        client.get("/api/chat/community/arena/character", headers=account["headers"])

    patch_matchup(monkeypatch)
    monkeypatch.setattr(arena, "simulate_battle", lambda p, o, rng=None: fixed_battle("win"))
    for index in range(2):
        client.post(
            "/api/chat/community/arena/battle/ai",
            json={"bot": "normal", "wager": 10, "request_id": f"lb-{index}"},
            headers=high["headers"],
        )

    body = client.get("/api/chat/community/arena/leaderboard").json()
    standings = body["standings"]
    assert standings[0]["nickname"] == "상위랭커"
    assert standings[0]["rating"] > standings[1]["rating"]
    assert [row["rank"] for row in standings] == [1, 2]


def test_battle_history_lists_my_battles(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("기록개미")
    seed_chips(account, 500)
    patch_matchup(monkeypatch)
    monkeypatch.setattr(arena, "simulate_battle", lambda p, o, rng=None: fixed_battle("win"))
    client.post(
        "/api/chat/community/arena/battle/ai",
        json={"bot": "easy", "wager": 10},
        headers=account["headers"],
    )
    body = client.get("/api/chat/community/arena/battles", headers=account["headers"]).json()
    assert len(body["battles"]) == 1
    assert body["battles"][0]["kind"] == "ai"
    assert body["battles"][0]["result"] == "win"


def test_bots_expose_win_chance_and_safe_multiplier() -> None:
    account = make_account("봇정보")
    seed_chips(account, 500)
    body = client.get("/api/chat/community/arena/bots", headers=account["headers"]).json()
    assert [bot["id"] for bot in body["bots"]] == ["easy", "normal", "hard"]
    for bot in body["bots"]:
        assert 0 <= bot["win_chance"] <= 1
        assert 1.0 <= bot["win_payout_multiplier"] <= 4.0
        # 기대 환수율은 100%를 넘지 않습니다(칩 파우셋 방지).
        assert bot["expected_return"] <= 1.0 + 1e-9


def test_reward_multiplier_never_exceeds_full_return() -> None:
    """예상 승률이 어떤 값이어도 기대 환수율이 100%를 넘지 않습니다."""
    for chance in (0.01, 0.1, 0.3, 0.5, 0.8, 0.94, 0.99):
        multiplier = max(1.0, min(arena.REWARD_MAX_MULTIPLIER, arena.REWARD_TARGET_RTP / chance))
        assert chance * multiplier <= max(arena.REWARD_TARGET_RTP, chance) + 1e-9


def test_phase5_health_reports_arena_and_games() -> None:
    body = client.get("/api/chat/community/phase5/health").json()
    assert body["phase"] == 5
    assert body["arena"]["mode"] in ("table", "memory")
    assert body["arena"]["equipment_items"] == len(arena.EQUIPMENT_CATALOG)
    assert body["games"]["oddeven"]["rtp"] == 0.94
    assert body["games"]["diceduel"]["win_payout"] == 1.88
    assert body["probability"]["games"] == 7
    assert len(body["enhancement"]) == arena.ENHANCE_MAX_LEVEL
    assert body["currency_policy"]["chips_to_points"] is False


# ----------------------------------------------------------------- ----------
# 메모리 폴백 (SQL 미적용 환경)
# ---------------------------------------------------------------------------


def test_arena_falls_back_to_memory_without_tables(monkeypatch: pytest.MonkeyPatch) -> None:
    DB.arena_present = False
    arena.storage_mode(force=True)
    account = make_account("폴백개미")
    seed_chips(account, 1000)

    character = client.get("/api/chat/community/arena/character", headers=account["headers"])
    assert character.status_code == 200, character.text
    assert arena.storage_mode() == "memory"

    buy = client.post(
        "/api/chat/community/arena/shop/buy",
        json={"item_id": "weapon_branch"},
        headers=account["headers"],
    )
    assert buy.status_code == 200, buy.text
    assert buy.json()["character"]["stats"]["attack"] == arena.BASE_STATS["attack"] + 4

    patch_matchup(monkeypatch)
    monkeypatch.setattr(arena, "simulate_battle", lambda p, o, rng=None: fixed_battle("win"))
    battle = client.post(
        "/api/chat/community/arena/battle/ai",
        json={"bot": "easy", "wager": 10},
        headers=account["headers"],
    )
    assert battle.status_code == 200, battle.text

    health = client.get("/api/chat/community/phase5/health").json()
    assert health["arena"]["mode"] == "memory"


class _ZeroRandom:
    """항상 성공(0.0)을 굴리는 난수 대역."""

    def random(self) -> float:
        return 0.0


class _OneRandom:
    """항상 실패(1.0에 가까운 값)를 굴리는 난수 대역."""

    def random(self) -> float:
        return 1.0
