"""8단계: 보스 드롭 · 등급 수량 상한 · 강화 파괴 · PvP 약탈 · 전투력 랭킹.

확인하는 것
- 10층 보스 10종이 각각 레어/영웅/신화 장비를 확률로 떨어뜨리는지
- 신화는 종류별 서버 3개, 영웅 8개, 레어 25개 상한이 지켜지고, 강화 파괴로
  수량이 줄면 다시 드롭 풀이 열리는지
- 보스전 승리 결과에 드롭 정보(이름·등급·능력치·남은 서버 수량)가 실리는지
- 강화 +0~+3은 안전하고, +4 이상 실패 시 확률로 장비가 파괴되어 파편(칩)만 남는지
- PvP에서 진 쪽 장비 1개가 25% 확률로 이긴 쪽 인벤토리로 이동하는지
- 전투력(Power) 계산·전투력 랭킹·신화 오라 배지·착용 장비 구경이 동작하는지
- 랭킹/프로필/장비 조회 응답에 이메일·계정 키·잔액·관리자 여부가 없는지
"""

from __future__ import annotations

import json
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
    user_id = f"p8l-{_SEQ['n']}"
    email = f"p8l-{_SEQ['n']}@example.com"
    DB.add_user(user_id, email, nickname)
    token = create_access_token({"sub": user_id, "role": "free"})
    return {
        "id": user_id,
        "nickname": nickname,
        "email": email,
        "account": points.Account(
            key=f"user:{user_id}", nickname=nickname, user_id=user_id, email=email
        ),
        "headers": {"Authorization": f"Bearer {token}"},
    }


def seed_chips(account: dict, amount: int = 6000) -> None:
    chips.ensure_starter(account["account"])
    if amount > chips.STARTER_CHIPS:
        chips.append(
            account["account"],
            amount - chips.STARTER_CHIPS,
            "seed",
            reason="테스트 칩",
            dedupe_key=f"p8l-seed:{account['id']}",
        )


@pytest.fixture(autouse=True)
def _reset() -> None:
    reset()


class ScriptedRandom(random.Random):
    """random()/choice()를 미리 정한 값으로 돌려주는 난수 대역."""

    def __init__(self, *values: float) -> None:
        super().__init__(0)
        self._values = list(values) or [0.0]
        self._index = 0

    def random(self) -> float:  # noqa: D401 - 테스트 대역
        value = self._values[min(self._index, len(self._values) - 1)]
        self._index += 1
        return float(value)

    def choice(self, seq):  # noqa: ANN001, ANN201 - 테스트 대역
        return seq[0]


def fixed_battle(result: str = "win") -> dict:
    return {
        "result": result,
        "turns": 3,
        "player_hp": 80 if result != "lose" else 0,
        "opponent_hp": 0 if result == "win" else 20,
        "player_max_hp": 120,
        "opponent_max_hp": 120,
        "log": [],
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


def unlock_stages(account: dict, highest: int) -> None:
    """스테이지 진행도를 서버와 같은 방식(칩 원장 delta 0 표식)으로 채웁니다."""
    for stage in range(1, highest + 1):
        chips.append(
            account["account"],
            0,
            arena.STAGE_CLEAR_ACTION,
            reason=f"테스트 {stage}층 클리어",
            game="arena",
            stage="clear",
            dedupe_key=f"arena:{account['account'].key}:stageclear:{stage}",
            metadata={"stage": stage},
        )


def give_loot(account: dict, item_id: str, level: int = 0, equipped: bool = True) -> None:
    arena._save_item(
        account["account"],
        {"item_id": item_id, "enhance_level": level, "equipped": equipped},
    )


def inventory_ids(account: dict) -> set[str]:
    return {row["item_id"] for row in arena._inventory_rows(account["account"])}


# ---------------------------------------------------------------------------
# 1) 카탈로그 — 10보스 × 보스 전용 장비 · 등급 · 상한
# ---------------------------------------------------------------------------


def test_ten_bosses_each_drop_one_rarity_item() -> None:
    assert len(arena.BOSS_DROPS) == 10
    stages = sorted(item["boss_stage"] for item in arena.BOSS_DROPS)
    assert stages == [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]

    ids = [item["id"] for item in arena.BOSS_DROPS]
    assert len(set(ids)) == 10

    rarities = {item["rarity"] for item in arena.BOSS_DROPS}
    assert rarities == {"rare", "heroic", "mythic"}

    for item in arena.BOSS_DROPS:
        assert item["shop_available"] is False
        assert item["tier"] >= 3
        # 보스 이름이 실제 스테이지 카탈로그의 그 층 보스와 같아야 합니다.
        assert item["boss_name"] == stage_catalog.stage_info(item["boss_stage"])["name"]
        assert 0 < item["drop_chance"] < 1


def test_rarity_caps_are_mythic_three_heroic_eight_rare_twentyfive() -> None:
    assert arena.RARITY_SUPPLY_CAP["mythic"] == 3
    assert arena.RARITY_SUPPLY_CAP["heroic"] == 8
    assert arena.RARITY_SUPPLY_CAP["rare"] == 25
    assert arena.RARITY_SUPPLY_CAP["common"] is None

    mythic = [item for item in arena.BOSS_DROPS if item["rarity"] == "mythic"]
    assert len(mythic) == 4
    for item in mythic:
        status = arena.item_supply_status(item)
        assert status == {"cap": 3, "owned": 0, "remaining": 3, "open": True, "limited": True}


def test_mythic_items_are_stronger_than_shop_gear() -> None:
    shop_weapon = next(item for item in arena.EQUIPMENT_CATALOG if item["id"] == "weapon_meteor")
    mythic_weapon = next(item for item in arena.BOSS_DROPS if item["id"] == "loot_blackswan_sword")
    assert mythic_weapon["stats"]["attack"] > shop_weapon["stats"]["attack"]
    assert mythic_weapon["enhance_per_level"]["attack"] > shop_weapon["enhance_per_level"]["attack"]


# ---------------------------------------------------------------------------
# 2) 보스 드롭 — 승리 시 지급 · 상한 · 파괴 후 재개방
# ---------------------------------------------------------------------------


def test_boss_win_drops_item_with_supply_info(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("보스드롭")
    seed_chips(account)
    unlock_stages(account, 9)
    patch_matchup(monkeypatch)
    monkeypatch.setattr(arena, "simulate_battle", lambda p, o, rng=None: fixed_battle("win"))

    before = chips.balance(account["account"])
    body = arena.battle_stage(
        account["account"],
        10,
        10,
        request_id="drop-stage-10",
        loot_rng=ScriptedRandom(0.0),
    )
    drop = body["drop"]
    assert drop["dropped"] is True
    assert drop["reason"] == "dropped"
    assert drop["item"]["id"] == "loot_slime_bulwark"
    assert drop["item"]["rarity"] == "rare"
    assert drop["supply"]["cap"] == 25
    assert drop["supply"]["owned"] == 1
    assert drop["supply"]["remaining"] == 24
    # 방어구 슬롯이 비어 있었으므로 바로 장착됩니다.
    assert drop["auto_equipped"] is True
    assert drop["item"]["equipped"] is True
    assert "물타기 갑주" in drop["message"]

    owned = arena._owned(account["account"], "loot_slime_bulwark")
    assert owned is not None and owned["equipped"] is True
    # 드롭은 아이템일 뿐 칩을 더 주지 않습니다(참가비/정산만 변동).
    assert chips.balance(account["account"]) == before - 10 + body["payout"]
    rows = [row for row in DB.chip_rows(account["account"].key) if row["action"] == "arena_boss_drop"]
    assert len(rows) == 1 and int(rows[0]["delta"]) == 0


def test_boss_drop_misses_without_dropping(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("보스꽝")
    seed_chips(account)
    unlock_stages(account, 9)
    patch_matchup(monkeypatch)
    monkeypatch.setattr(arena, "simulate_battle", lambda p, o, rng=None: fixed_battle("win"))

    body = arena.battle_stage(
        account["account"], 10, 10, request_id="drop-miss", loot_rng=ScriptedRandom(0.99)
    )
    assert body["drop"]["dropped"] is False
    assert body["drop"]["reason"] == "miss"
    assert body["drop"]["item"] is None
    assert inventory_ids(account) == set()


def test_stage_loss_has_no_drop(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("보스패배")
    seed_chips(account)
    unlock_stages(account, 9)
    patch_matchup(monkeypatch)
    monkeypatch.setattr(arena, "simulate_battle", lambda p, o, rng=None: fixed_battle("lose"))

    body = arena.battle_stage(
        account["account"], 10, 10, request_id="drop-lose", loot_rng=ScriptedRandom(0.0)
    )
    assert body["drop"] is None
    assert inventory_ids(account) == set()


def test_mythic_cap_closes_pool_and_destruction_reopens_it(monkeypatch: pytest.MonkeyPatch) -> None:
    owners = [make_account(f"신화소유{n}") for n in range(3)]
    for owner in owners:
        seed_chips(owner)
        drop = arena._roll_boss_drop(
            owner["account"], 70, f"mythic-{owner['id']}", rng=ScriptedRandom(0.0)
        )
        assert drop["dropped"] is True

    challenger = make_account("신화도전")
    seed_chips(challenger)
    blocked = arena._roll_boss_drop(
        challenger["account"], 70, "mythic-blocked", rng=ScriptedRandom(0.0)
    )
    assert blocked["dropped"] is False
    assert blocked["reason"] == "supply_cap"
    assert blocked["supply"]["owned"] == 3 and blocked["supply"]["remaining"] == 0

    # 소유자 한 명이 +4 강화에 실패해 신화 장비가 파괴됩니다.
    victim = owners[0]
    give_loot(victim, "loot_leviathan_heart", level=3)
    broke = arena.enhance(
        victim["account"],
        "loot_leviathan_heart",
        request_id="mythic-break",
        rng=ScriptedRandom(0.99, 0.0),
    )
    assert broke["broke"] is True
    assert broke["fragments"] > 0
    assert "loot_leviathan_heart" not in inventory_ids(victim)

    reopened = arena._roll_boss_drop(
        challenger["account"], 70, "mythic-reopen", rng=ScriptedRandom(0.0)
    )
    assert reopened["dropped"] is True
    assert reopened["supply"]["owned"] == 3  # 2 + 새 소유자 1


def test_boss_drop_skips_when_already_owned() -> None:
    account = make_account("이미보유")
    give_loot(account, "loot_slime_bulwark", level=0, equipped=True)
    again = arena._roll_boss_drop(
        account["account"], 10, "owned-check", rng=ScriptedRandom(0.0)
    )
    assert again["dropped"] is False
    assert again["reason"] == "owned"


def test_boss_drop_only_items_cannot_be_bought() -> None:
    account = make_account("드롭전용구매")
    seed_chips(account)
    response = client.post(
        "/api/chat/community/arena/shop/buy",
        json={"item_id": "loot_leviathan_heart"},
        headers=account["headers"],
    )
    assert response.status_code == 422
    assert "보스 드롭" in response.json()["detail"]
    assert inventory_ids(account) == set()


def test_shop_lists_drop_items_with_cap_but_no_price() -> None:
    account = make_account("상점드롭목록")
    seed_chips(account, 500)
    body = client.get("/api/chat/community/arena/shop", headers=account["headers"]).json()
    mythic = next(item for item in body["items"] if item["id"] == "loot_leviathan_heart")
    assert mythic["drop_only"] is True
    assert mythic["shop_available"] is False
    assert mythic["affordable"] is False
    assert mythic["price_chips"] == 0
    assert mythic["supply"]["cap"] == 3
    assert mythic["rarity_label"] == "신화"
    assert body["shop_items"] == len(arena.EQUIPMENT_CATALOG)
    assert body["drop_items"] == len(arena.BOSS_DROPS)


# ---------------------------------------------------------------------------
# 3) 강화 파괴 — +3 이하 안전, +4부터 위험
# ---------------------------------------------------------------------------


def test_enhance_safe_zone_never_destroys(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("안전강화")
    seed_chips(account)
    give_loot(account, "weapon_steel", level=2)
    before = chips.balance(account["account"])

    result = arena.enhance(
        account["account"], "weapon_steel", request_id="safe-fail", rng=ScriptedRandom(0.99)
    )
    assert result["success"] is False
    assert result["broke"] is False
    assert result["break_rate"] == 0.0
    assert result["item"]["owned"] is True
    assert result["item"]["enhance_level"] == 2
    assert chips.balance(account["account"]) == before - result["spent_chips"]


def test_plus_four_failure_can_destroy_and_pays_fragments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account = make_account("파괴강화")
    seed_chips(account)
    give_loot(account, "weapon_steel", level=3, equipped=True)
    before = chips.balance(account["account"])
    expected_cost = arena.enhance_cost("weapon_steel", 3)
    expected_fragments = arena.fragment_reward(
        arena._item("weapon_steel"), 3
    )

    result = arena.enhance(
        account["account"], "weapon_steel", request_id="break-1", rng=ScriptedRandom(0.99, 0.0)
    )
    assert result["success"] is False
    assert result["broke"] is True
    assert result["fragments"] == expected_fragments > 0
    assert result["item"]["owned"] is False
    assert result["break_rate"] > 0
    assert "파괴" in result["message"]
    assert chips.balance(account["account"]) == before - expected_cost + expected_fragments
    assert inventory_ids(account) == set()
    assert DB.tables["arena_inventory"] == []


def test_plus_four_failure_without_break_keeps_item() -> None:
    account = make_account("위험유지")
    seed_chips(account)
    give_loot(account, "weapon_steel", level=3, equipped=True)

    result = arena.enhance(
        account["account"], "weapon_steel", request_id="risk-keep", rng=ScriptedRandom(0.99, 0.99)
    )
    assert result["broke"] is False
    assert result["success"] is False
    assert result["item"]["owned"] is True
    assert result["item"]["enhance_level"] == 3
    assert result["break_rate_on_fail"] > 0
    assert result["fragments"] == 0


def test_enhance_risk_is_exposed_to_the_app() -> None:
    account = make_account("위험표시")
    seed_chips(account, 500)
    give_loot(account, "weapon_steel", level=3)

    shop = client.get("/api/chat/community/arena/shop", headers=account["headers"]).json()
    steel = next(item for item in shop["items"] if item["id"] == "weapon_steel")
    assert steel["enhance_safe"] is False
    assert steel["break_rate"] == pytest.approx(arena.enhance_break_absolute_rate(3))
    assert steel["break_rate_on_fail"] == arena.ENHANCE_BREAK_ON_FAIL[4]
    assert steel["fragment_reward"] > 0

    branch = next(item for item in shop["items"] if item["id"] == "weapon_branch")
    assert branch["enhance_safe"] is True
    assert branch["break_rate"] == 0.0

    table = arena.enhancement_table()
    assert [row["target_level"] for row in table] == list(range(1, 11))
    assert table[2]["safe"] is True and table[3]["safe"] is False
    assert table[3]["break_rate"] == pytest.approx(arena.enhance_break_absolute_rate(3))


# ---------------------------------------------------------------------------
# 4) PvP 약탈 — 25% 확률로 장비 1개 이동
# ---------------------------------------------------------------------------


def _pvp_pair(attacker_item: str | None = None, defender_item: str | None = "armor_leather"):
    attacker = make_account(f"약탈자{_SEQ['n'] + 1}")
    defender = make_account(f"수비자{_SEQ['n'] + 1}")
    for account in (attacker, defender):
        seed_chips(account, 5000)
    # PvP 상대로 찾으려면 두 캐릭터 모두 아레나에 있어야 합니다.
    arena.overview(attacker["account"])
    arena.overview(defender["account"])
    if attacker_item:
        give_loot(attacker, attacker_item, level=0, equipped=True)
    if defender_item:
        give_loot(defender, defender_item, level=0, equipped=True)
    return attacker, defender


def test_pvp_winner_steals_loser_item(monkeypatch: pytest.MonkeyPatch) -> None:
    attacker, defender = _pvp_pair()
    patch_matchup(monkeypatch)
    monkeypatch.setattr(arena, "simulate_battle", lambda p, o, rng=None: fixed_battle("win"))

    result = arena.battle_pvp(
        attacker["account"],
        defender["account"].key,
        10,
        request_id="loot-win",
        loot_rng=ScriptedRandom(0.0),
    )
    assert result["result"] == "win"
    loot = result["loot"]
    assert loot["occurred"] is True
    assert loot["direction"] == "steal"
    assert loot["item"]["name"] == "가죽 조끼"
    assert "약탈했습니다" in loot["message"]
    assert "armor_leather" in inventory_ids(attacker)
    assert "armor_leather" not in inventory_ids(defender)

    # 당한 쪽 전적에도 "빼앗겼습니다"가 남습니다.
    history = arena.battle_history(defender["account"], limit=5)
    assert history and history[0]["loot"]["occurred"] is True
    assert "빼앗겼습니다" in history[0]["loot"]["message"]


def test_pvp_loser_gives_item_to_winner(monkeypatch: pytest.MonkeyPatch) -> None:
    attacker, defender = _pvp_pair(attacker_item="accessory_luck", defender_item=None)
    patch_matchup(monkeypatch)
    monkeypatch.setattr(arena, "simulate_battle", lambda p, o, rng=None: fixed_battle("lose"))

    result = arena.battle_pvp(
        attacker["account"],
        defender["account"].key,
        10,
        request_id="loot-lose",
        loot_rng=ScriptedRandom(0.0),
    )
    assert result["result"] == "lose"
    loot = result["loot"]
    assert loot["occurred"] is True
    assert loot["direction"] == "lost"
    assert "빼앗겼습니다" in loot["message"]
    assert "accessory_luck" not in inventory_ids(attacker)
    assert "accessory_luck" in inventory_ids(defender)


def test_pvp_no_loot_without_equipment_or_when_roll_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attacker, defender = _pvp_pair(defender_item=None)
    patch_matchup(monkeypatch)
    monkeypatch.setattr(arena, "simulate_battle", lambda p, o, rng=None: fixed_battle("win"))

    no_items = arena.battle_pvp(
        attacker["account"],
        defender["account"].key,
        10,
        request_id="loot-empty",
        loot_rng=ScriptedRandom(0.0),
    )
    assert no_items["loot"]["occurred"] is False
    assert no_items["loot"]["reason"] == "no_equipment"

    unlucky_attacker, unlucky_defender = _pvp_pair()
    unlucky = arena.battle_pvp(
        unlucky_attacker["account"],
        unlucky_defender["account"].key,
        10,
        request_id="loot-miss",
        loot_rng=ScriptedRandom(0.99),
    )
    assert unlucky["loot"]["occurred"] is False
    assert unlucky["loot"]["reason"] == "miss"
    assert "armor_leather" in inventory_ids(unlucky_defender)


def test_mythic_transfer_keeps_server_supply(monkeypatch: pytest.MonkeyPatch) -> None:
    attacker, defender = _pvp_pair(defender_item="loot_margincall_scythe")
    item = arena._item("loot_margincall_scythe")
    before = arena.item_supply_status(item)["owned"]
    patch_matchup(monkeypatch)
    monkeypatch.setattr(arena, "simulate_battle", lambda p, o, rng=None: fixed_battle("win"))

    result = arena.battle_pvp(
        attacker["account"],
        defender["account"].key,
        10,
        request_id="loot-mythic",
        loot_rng=ScriptedRandom(0.0),
    )
    assert result["loot"]["item"]["rarity"] == "mythic"
    assert arena.item_supply_status(item)["owned"] == before


# ---------------------------------------------------------------------------
# 5) 전투력 · 랭킹 · 신화 오라 · 장비 구경
# ---------------------------------------------------------------------------


def test_combat_power_is_consistent_across_screens() -> None:
    account = make_account("전투력일관")
    seed_chips(account, 500)
    give_loot(account, "loot_margincall_scythe", level=2, equipped=True)

    overview = arena.overview(account["account"])
    me = arena.me(account["account"])
    expected = arena.combat_power(overview["character"]["stats"])
    assert overview["character"]["combat_power"] == expected
    assert me["character"]["combat_power"] == expected
    # 신화 무기(+36 공격, +6 치명)에 +2 강화(공격 +22, 치명 +4)가 더해집니다.
    assert overview["character"]["stats"]["attack"] == arena.BASE_STATS["attack"] + 36 + 22
    assert overview["character"]["aura"]["id"] == "mythic"
    assert overview["character"]["aura"]["item_name"] == "마진콜 사신의 낫"


def test_power_leaderboard_sorts_by_combat_power() -> None:
    weak = make_account("약한검객")
    strong = make_account("강한검객")
    for account in (weak, strong):
        seed_chips(account, 500)
        arena.overview(account["account"])
    give_loot(strong, "loot_blackswan_sword", level=0, equipped=True)

    power = client.get(
        "/api/chat/community/arena/leaderboard", params={"sort": "power"}
    ).json()
    assert power["sort"] == "power"
    assert [row["nickname"] for row in power["standings"]] == ["강한검객", "약한검객"]
    top = power["standings"][0]
    assert top["combat_power"] > power["standings"][1]["combat_power"]
    assert top["aura"]["id"] == "mythic"
    assert [row["rank"] for row in power["standings"]] == [1, 2]

    rating = client.get(
        "/api/chat/community/arena/leaderboard", params={"sort": "rating"}
    ).json()
    assert rating["sort"] == "rating"
    assert all("combat_power" in row for row in rating["standings"])


def test_inspect_shows_equipped_gear_without_pii() -> None:
    viewer = make_account("구경꾼")
    seed_chips(viewer, 500)
    target = make_account("신화장착자")
    seed_chips(target, 500)
    give_loot(target, "loot_sidecar_exosuit", level=4, equipped=True)
    give_loot(target, "weapon_steel", level=2, equipped=True)
    arena.overview(target["account"])

    response = client.get(
        f"/api/chat/community/arena/inspect/{target['nickname']}",
        headers=viewer["headers"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    profile = body["profile"]
    assert profile["nickname"] == target["nickname"]
    assert profile["aura"]["id"] == "mythic"
    assert profile["combat_power"] > 0
    equipped = {entry["slot"]: entry for entry in profile["equipped"]}
    assert set(equipped) == {"weapon", "armor"}
    assert equipped["armor"]["name"] == "타이탄의 외골격"
    assert equipped["armor"]["enhance_level"] == 4
    assert equipped["armor"]["rarity"] == "mythic"

    text = json.dumps(body, ensure_ascii=False)
    for forbidden in (target["email"], target["account"].key, target["id"], "user:"):
        assert forbidden not in text, forbidden
    for key in ("email", "account_key", "account_id", "chips", "points", "is_admin", "role"):
        assert key not in profile, key
    assert body["privacy"] == {
        "email": False,
        "account_id": False,
        "balances": False,
        "admin": False,
    }


def test_inspect_requires_login_and_unknown_user_is_404() -> None:
    anonymous = client.get("/api/chat/community/arena/inspect/누구")
    assert anonymous.status_code == 401

    viewer = make_account("구경꾼2")
    seed_chips(viewer, 500)
    missing = client.get(
        "/api/chat/community/arena/inspect/없는사람", headers=viewer["headers"]
    )
    assert missing.status_code == 404


def test_leaderboard_and_opponents_hide_account_keys() -> None:
    me = make_account("나")
    rival = make_account("상대")
    for account in (me, rival):
        seed_chips(account, 3000)
        arena.overview(account["account"])
    arena.buy(me["account"], "weapon_branch")
    give_loot(rival, "loot_sidecar_exosuit", level=1, equipped=True)

    standings = client.get("/api/chat/community/arena/leaderboard").json()["standings"]
    opponents = client.get(
        "/api/chat/community/arena/opponents", headers=me["headers"]
    ).json()["opponents"]
    for row in standings + opponents:
        assert row["key"] == row["handle"]
        assert len(row["key"]) == 12 and row["key"].startswith("a")
        assert not row["key"].startswith("user:")
        assert "combat_power" in row
    text = json.dumps({"standings": standings, "opponents": opponents}, ensure_ascii=False)
    assert me["account"].key not in text
    assert rival["account"].key not in text
    assert me["email"] not in text and rival["email"] not in text

    opponent = next(row for row in opponents if row["nickname"] == "상대")
    assert opponent["aura"]["id"] == "mythic"
    assert opponent["combat_power"] > arena.combat_power(arena.BASE_STATS)
