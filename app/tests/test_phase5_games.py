"""5단계(1): 홀짝 주사위 · 주사위 대전 — 확률·배당·환수율·칩 전용 정산."""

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
from app.services import arcade_engine, chips, points  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

app = FastAPI()
app.include_router(chat.router, prefix="/api")
client = TestClient(app)

_SEQ = {"n": 0}


def make_account(nickname: str) -> dict:
    _SEQ["n"] += 1
    user_id = f"p5g-{_SEQ['n']}"
    email = f"p5g-{_SEQ['n']}@example.com"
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
            dedupe_key=f"p5g-seed:{account['id']}",
        )


def chips_of(account: dict) -> int:
    return chips.balance(account["account"])


@pytest.fixture(autouse=True)
def _reset() -> None:
    reset()


class FixedInt:
    """randint가 항상 같은 값을 돌려주는 결정적 난수 대역."""

    def __init__(self, value: int) -> None:
        self.value = value
        self.calls = 0

    def randint(self, low: int, high: int) -> int:
        self.calls += 1
        assert low <= self.value <= high
        return self.value


class SequenceInt:
    """randint 호출 순서대로 정해진 값을 돌려줍니다."""

    def __init__(self, values: list[int]) -> None:
        self.values = list(values)
        self.calls = 0

    def randint(self, low: int, high: int) -> int:
        value = self.values[self.calls]
        self.calls += 1
        assert low <= value <= high
        return value


# ---------------------------------------------------------------------------
# 홀짝 주사위
# ---------------------------------------------------------------------------


def test_odd_even_rtp_is_94_percent() -> None:
    assert arcade_engine.oddeven_rtp() == 0.94
    assert arcade_engine.ODDEVEN_PAYOUT == 1.88
    rules = arcade_engine.GAME_RULES["oddeven"]
    assert rules["rtp"] == 0.94
    assert rules["probabilities"] == {"홀": 50, "짝": 50}
    assert rules["max_wager"] == arcade_engine.ODDEVEN_MAX_WAGER


def test_odd_even_win_and_lose_payouts() -> None:
    win = arcade_engine.roll_oddeven(10, "odd", "d6", rng=FixedInt(5))
    assert win["number"] == 5
    assert win["parity"] == "odd"
    assert win["result"] == "win"
    assert win["payout"] == 19  # 10 × 1.88 = 18.8 → 반올림
    assert win["net"] == 9

    lose = arcade_engine.roll_oddeven(10, "odd", "d6", rng=FixedInt(4))
    assert lose["result"] == "lose"
    assert lose["payout"] == 0
    assert lose["net"] == -10


def test_odd_even_hundred_mode_uses_1_to_100() -> None:
    rng = FixedInt(100)
    result = arcade_engine.roll_oddeven(5, "even", "hundred", rng=rng)
    assert result["mode"] == "hundred"
    assert result["sides"] == 100
    assert result["number"] == 100
    assert result["parity"] == "even"
    assert result["result"] == "win"
    assert result["payout"] == 9  # 5 × 1.88 = 9.4 → 9


def test_odd_even_rejects_unknown_pick_and_mode() -> None:
    with pytest.raises(ValueError):
        arcade_engine.roll_oddeven(5, "red", "d6", rng=FixedInt(1))
    with pytest.raises(ValueError):
        arcade_engine.roll_oddeven(5, "odd", "d20", rng=FixedInt(1))


def test_odd_even_endpoint_settles_in_chips_only() -> None:
    account = make_account("홀짝개미")
    seed_chips(account, 500)
    points_before = points.balance(account["account"])

    response = client.post(
        "/api/chat/community/game/oddeven/play",
        json={"wager": 10, "pick": "odd", "mode": "d6"},
        headers=account["headers"],
    )
    assert response.status_code == 200, response.text
    game = response.json()["game"]
    assert game["number"] in range(1, 7)
    assert game["parity"] == ("odd" if game["number"] % 2 else "even")
    expected_payout = 19 if game["parity"] == "odd" else 0
    assert game["payout"] == expected_payout
    assert game["chips"]["balance"] == 500 - 10 + expected_payout
    assert chips_of(account) == game["chips"]["balance"]

    # 리워드 포인트 원장은 그대로입니다.
    assert points.balance(account["account"]) == points_before
    assert not any(
        row["action"] == "oddeven" for row in DB.ledger_rows(f"user:{account['id']}")
    )
    rows = DB.chip_rows(f"user:{account['id']}")
    assert any(row["action"] == "oddeven" for row in rows)


def test_odd_even_endpoint_validates_wager_and_balance() -> None:
    account = make_account("홀짝한도")
    seed_chips(account, 500)
    too_much = client.post(
        "/api/chat/community/game/oddeven/play",
        json={"wager": arcade_engine.ODDEVEN_MAX_WAGER + 1, "pick": "odd"},
        headers=account["headers"],
    )
    assert too_much.status_code == 422

    chips.append(
        account["account"],
        -500,
        "seed",
        reason="테스트 칩 소진",
        dedupe_key=f"p5g-drain:{account['id']}",
        min_balance=0,
    )
    broke = client.post(
        "/api/chat/community/game/oddeven/play",
        json={"wager": 5, "pick": "odd"},
        headers=account["headers"],
    )
    assert broke.status_code == 422
    assert "게임 칩이 부족" in broke.json()["detail"]


# ---------------------------------------------------------------------------
# 주사위 대전
# ---------------------------------------------------------------------------


def test_dice_duel_probabilities_and_rtp() -> None:
    chances = arcade_engine.diceduel_probabilities()
    assert chances["win"] == pytest.approx(0.4437, abs=1e-4)
    assert chances["draw"] == pytest.approx(0.1127, abs=1e-4)
    assert chances["lose"] == pytest.approx(0.4437, abs=1e-4)
    assert sum(chances.values()) == pytest.approx(1.0, abs=1e-3)
    assert arcade_engine.diceduel_rtp() == pytest.approx(0.9468, abs=1e-3)
    rules = arcade_engine.GAME_RULES["diceduel"]
    assert rules["win_payout"] == 1.88
    assert rules["draw_payout"] == 1.0
    assert rules["probabilities"]["무승부"] == 11.27


def test_dice_duel_win_draw_lose() -> None:
    # 내 3+3=6, 딜러 2+2=4 → 승리
    win = arcade_engine.roll_diceduel(10, rng=SequenceInt([3, 3, 2, 2]))
    assert (win["player_total"], win["dealer_total"]) == (6, 4)
    assert win["result"] == "win"
    assert win["payout"] == 19
    assert win["net"] == 9

    # 내 2+2=4, 딜러 5+5=10 → 패배
    lose = arcade_engine.roll_diceduel(10, rng=SequenceInt([2, 2, 5, 5]))
    assert lose["result"] == "lose"
    assert lose["payout"] == 0

    # 4+4 vs 3+5 → 무승부(8 대 8) → 원금 환급
    draw = arcade_engine.roll_diceduel(10, rng=SequenceInt([4, 4, 3, 5]))
    assert draw["result"] == "draw"
    assert draw["payout"] == 10
    assert draw["net"] == 0


def test_dice_duel_endpoint_matches_returned_totals() -> None:
    account = make_account("주사위개미")
    seed_chips(account, 500)
    points_before = points.balance(account["account"])
    response = client.post(
        "/api/chat/community/game/diceduel/play",
        json={"wager": 10},
        headers=account["headers"],
    )
    assert response.status_code == 200, response.text
    game = response.json()["game"]
    assert game["player_total"] == sum(game["player_dice"])
    assert game["dealer_total"] == sum(game["dealer_dice"])
    expected = (
        "win"
        if game["player_total"] > game["dealer_total"]
        else "draw"
        if game["player_total"] == game["dealer_total"]
        else "lose"
    )
    assert game["result"] == expected
    expected_payout = {"win": 19, "draw": 10, "lose": 0}[expected]
    assert game["payout"] == expected_payout
    assert game["chips"]["balance"] == 500 - 10 + expected_payout
    assert points.balance(account["account"]) == points_before


def test_dice_duel_rejects_bad_wager() -> None:
    account = make_account("주사위한도")
    seed_chips(account, 500)
    response = client.post(
        "/api/chat/community/game/diceduel/play",
        json={"wager": arcade_engine.DICEDUEL_MAX_WAGER + 1},
        headers=account["headers"],
    )
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# 공시 · 규칙 노출
# ---------------------------------------------------------------------------


def test_game_count_is_seven_with_rtp_disclosure() -> None:
    body = client.get("/api/chat/community/game/rules").json()
    assert set(body["games"]) >= {"oddeven", "diceduel"}
    assert len(body["games"]) == 7
    disclosure = client.get("/api/chat/community/legal/probability").json()
    ids = [game["id"] for game in disclosure["games"]]
    assert "oddeven" in ids and "diceduel" in ids
    entry = next(game for game in disclosure["games"] if game["id"] == "oddeven")
    assert entry["rtp_percent"] == 94.0
    assert entry["rtp_label"] == "환수율 94.0%"
    entry = next(game for game in disclosure["games"] if game["id"] == "diceduel")
    assert entry["rtp_percent"] == 94.7
    assert entry["rules"]["win_payout"] == 1.88
    assert entry["rules"]["draw_payout"] == 1.0
