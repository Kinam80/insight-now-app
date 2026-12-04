"""3단계: 하이로우 세븐 — 카드 비교·자동 배당·재굴림 차단·칩 전용 정산."""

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
from app.services import arcade_engine, chips, highlow, points  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

app = FastAPI()
app.include_router(chat.router, prefix="/api")
client = TestClient(app)

_SEQ = {"n": 0}
_SUITS = ("♠", "♥", "♦", "♣")


def make_account(nickname: str) -> dict:
    _SEQ["n"] += 1
    user_id = f"p3-{_SEQ['n']}"
    email = f"p3-{_SEQ['n']}@example.com"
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


def chips_of(account: dict) -> int:
    return chips.balance(account["account"])


def seed_chips(account: dict, amount: int = 500) -> None:
    chips.ensure_starter(account["account"])
    if amount > chips.STARTER_CHIPS:
        chips.append(
            account["account"],
            amount - chips.STARTER_CHIPS,
            "seed",
            reason="테스트 칩",
            dedupe_key=f"highlow-seed:{account['id']}",
        )


def card(value: int, suit: str = "♠") -> dict:
    return {
        "rank": arcade_engine.highlow_rank_label(value),
        "label": arcade_engine.highlow_rank_label(value),
        "suit": suit,
        "value": value,
        "color": "red" if suit in ("♥", "♦") else "black",
    }


def deck_with(base: int, following: int | None) -> list[dict]:
    """기준 카드는 덱의 마지막, 다음 카드는 그 앞에서 뽑힙니다."""
    filler = card(2, "♣")
    if following is None:
        return [filler, card(base)]
    return [filler, card(following, "♦"), card(base)]


@pytest.fixture(autouse=True)
def _reset() -> None:
    reset()


def fixed_deck(monkeypatch: pytest.MonkeyPatch, base: int, following: int | None) -> None:
    monkeypatch.setattr(
        highlow, "build_deck", lambda rng=None: list(deck_with(base, following))
    )


def start_round(account: dict, wager: int = 10, monkeypatch=None):
    response = client.post(
        "/api/chat/community/game/highlow/start",
        json={"wager": wager},
        headers=account["headers"],
    )
    return response


def guess(account: dict, session: str, pick: str):
    return client.post(
        "/api/chat/community/game/highlow/guess",
        json={"session": session, "pick": pick},
        headers=account["headers"],
    )


# ---------------------------------------------------------------------------
# 기본 정산
# ---------------------------------------------------------------------------


def test_start_shows_base_card_and_auto_paytable(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("하이로우샘")
    seed_chips(account, 500)
    fixed_deck(monkeypatch, base=7, following=9)

    response = start_round(account, 10)
    assert response.status_code == 200, response.text
    game = response.json()["game"]
    assert game["state"] == "guessing"
    assert game["base_card"]["rank"] == "7"
    assert game["base_value"] == 7
    assert game["paytable"]["high"] == 1.9
    assert game["paytable"]["low"] == 1.9
    assert game["paytable"]["seven"] == 10.0
    assert game["paytable"]["tie_push"] == 0.5
    assert game["can_guess"] is True
    assert game["next_card"] is None
    assert game["chips"]["balance"] == 490  # 베팅 10칩이 먼저 차감됩니다.


def test_high_win_pays_auto_odds(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("하이개미")
    seed_chips(account, 500)
    fixed_deck(monkeypatch, base=5, following=9)
    start = start_round(account, 10).json()["game"]

    response = guess(account, start["session"], "high")
    assert response.status_code == 200, response.text
    game = response.json()["game"]
    expected_multiplier = arcade_engine.highlow_paytable(5)["high"]
    expected_payout = arcade_engine.highlow_payout(10, expected_multiplier)
    assert game["result"] == "win"
    assert game["multiplier"] == expected_multiplier
    assert game["payout"] == expected_payout
    assert game["next_card"]["value"] == 9
    assert game["net"] == expected_payout - 10
    assert chips_of(account) == 500 - 10 + expected_payout


def test_low_win_pays_auto_odds(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("로우개미")
    seed_chips(account, 500)
    fixed_deck(monkeypatch, base=10, following=3)
    start = start_round(account, 10).json()["game"]
    assert start["paytable"]["low"] == arcade_engine.highlow_paytable(10)["low"]

    game = guess(account, start["session"], "low").json()["game"]
    assert game["result"] == "win"
    assert game["multiplier"] == arcade_engine.highlow_paytable(10)["low"]
    assert chips_of(account) == 500 - 10 + game["payout"]


def test_same_card_returns_half_push(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("무승부개미")
    seed_chips(account, 500)
    # 기준 7♠, 다음 7♦ → 같은 숫자.
    monkeypatch.setattr(
        highlow, "build_deck", lambda rng=None: [card(2, "♣"), card(7, "♦"), card(7, "♠")]
    )
    start = start_round(account, 10).json()["game"]
    game = guess(account, start["session"], "high").json()["game"]
    assert game["result"] == "tie"
    assert game["payout"] == 5
    assert game["multiplier"] == 0.5
    assert chips_of(account) == 495  # 10칩 베팅 후 5칩 환급


def test_lucky_seven_pays_ten_times(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("럭키개미")
    seed_chips(account, 500)
    fixed_deck(monkeypatch, base=3, following=7)
    start = start_round(account, 10).json()["game"]
    game = guess(account, start["session"], "seven").json()["game"]
    assert game["result"] == "win"
    assert game["multiplier"] == 10.0
    assert game["payout"] == 100
    assert chips_of(account) == 500 - 10 + 100


def test_lucky_seven_misses(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("빗나간개미")
    seed_chips(account, 500)
    fixed_deck(monkeypatch, base=3, following=8)
    start = start_round(account, 10).json()["game"]
    game = guess(account, start["session"], "seven").json()["game"]
    assert game["result"] == "lose"
    assert game["payout"] == 0
    assert chips_of(account) == 490


def test_impossible_side_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("불가능개미")
    seed_chips(account, 500)
    fixed_deck(monkeypatch, base=1, following=9)  # A보다 낮은 카드는 없습니다.
    start = start_round(account, 10).json()["game"]
    assert start["paytable"]["low"] is None
    response = guess(account, start["session"], "low")
    assert response.status_code == 422
    # 실패한 추측은 세션을 소모하지 않습니다.
    assert chips_of(account) == 490
    retry = guess(account, start["session"], "high")
    assert retry.status_code == 200, retry.text


# ---------------------------------------------------------------------------
# 재굴림 차단 · 세션 소유권
# ---------------------------------------------------------------------------


def test_settled_round_cannot_be_replayed(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("재굴림개미")
    seed_chips(account, 500)
    fixed_deck(monkeypatch, base=5, following=9)
    start = start_round(account, 10).json()["game"]
    first = guess(account, start["session"], "high").json()["game"]
    balance_after = chips_of(account)

    for pick in ("high", "low", "seven"):
        again = guess(account, start["session"], pick)
        assert again.status_code == 200, again.text
        game = again.json()["game"]
        assert game["state"] == "settled"
        assert game["result"] == first["result"]
        assert game["payout"] == first["payout"]
        assert game["next_card"] == first["next_card"]
        assert chips_of(account) == balance_after, "정산된 판은 다시 지급되지 않습니다."


def test_other_user_cannot_guess_my_session(monkeypatch: pytest.MonkeyPatch) -> None:
    owner = make_account("주인개미")
    other = make_account("남의개미")
    seed_chips(owner, 500)
    seed_chips(other, 500)
    fixed_deck(monkeypatch, base=5, following=9)
    start = start_round(owner, 10).json()["game"]

    response = guess(other, start["session"], "high")
    assert response.status_code == 403
    assert chips_of(other) == 500


def test_unknown_session_is_rejected() -> None:
    account = make_account("없는세션개미")
    seed_chips(account, 500)
    assert guess(account, "0" * 32, "high").status_code == 422


# ---------------------------------------------------------------------------
# 재화 분리 · 베팅 검증
# ---------------------------------------------------------------------------


def test_highlow_settles_in_chips_only(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("칩전용개미")
    seed_chips(account, 500)
    points_before = points.balance(account["account"])
    fixed_deck(monkeypatch, base=5, following=9)
    start = start_round(account, 10).json()["game"]
    guess(account, start["session"], "high")

    assert points.balance(account["account"]) == points_before
    assert not any(
        row["action"] == "highlow" for row in DB.ledger_rows(f"user:{account['id']}")
    )
    rows = DB.chip_rows(f"user:{account['id']}")
    assert any(row["action"] == "highlow" and row["stage"] == "bet" for row in rows)
    assert any(row["action"] == "highlow" and row["stage"] == "settle" for row in rows)


def test_insufficient_chips_blocks_start() -> None:
    account = make_account("무일푼개미")
    seed_chips(account, 500)
    chips.append(
        account["account"],
        -500,
        "seed",
        reason="테스트 칩 소진",
        dedupe_key=f"highlow-drain:{account['id']}",
        min_balance=0,
    )
    response = start_round(account, 5)
    assert response.status_code == 422
    assert "게임 칩이 부족" in response.json()["detail"]


def test_wager_limits() -> None:
    account = make_account("한도개미")
    seed_chips(account, 500)
    too_much = start_round(account, arcade_engine.HIGHLOW_MAX_WAGER + 1)
    assert too_much.status_code == 422


# ---------------------------------------------------------------------------
# 연승 보너스 · 규칙 공개
# ---------------------------------------------------------------------------


def test_win_streak_adds_bonus_multiplier(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("연승개미")
    seed_chips(account, 500)
    fixed_deck(monkeypatch, base=5, following=9)
    first = start_round(account, 10).json()["game"]
    first_game = guess(account, first["session"], "high").json()["game"]
    assert first_game["streak"] == 0

    second = start_round(account, 10).json()["game"]
    assert second["streak"] == 1
    assert second["paytable"]["high_with_bonus"] == round(
        arcade_engine.highlow_paytable(5)["high"] + 0.05, 2
    )
    second_game = guess(account, second["session"], "high").json()["game"]
    assert second_game["multiplier"] == second["paytable"]["high_with_bonus"]
    assert second_game["next_streak"] == 2

    # 패배하면 연승이 끊깁니다.
    fixed_deck(monkeypatch, base=5, following=2)
    third = start_round(account, 10).json()["game"]
    third_game = guess(account, third["session"], "high").json()["game"]
    assert third_game["result"] == "lose"
    assert third_game["next_streak"] == 0
    assert highlow.streak_of(account["account"].key) == 0


def test_paytable_keeps_rtp_below_full_return() -> None:
    """기준 카드·연승 어느 조합에서도 환수율이 100%를 넘지 않습니다."""
    for value in range(1, 14):
        for streak in range(0, 9):
            assert arcade_engine.highlow_rtp(value, streak) < 1.0, (value, streak)
    assert arcade_engine.highlow_streak_bonus(9) == arcade_engine.HIGHLOW_STREAK_CAP
    assert arcade_engine.GAME_RULES["highlow"]["rtp"] < 1.0
    assert arcade_engine.highlow_seven_rtp() < 1.0


def test_game_rules_expose_highlow_table() -> None:
    body = client.get("/api/chat/community/game/rules").json()
    rules = body["games"]["highlow"]
    assert rules["max_wager"] == arcade_engine.HIGHLOW_MAX_WAGER
    assert rules["all_in"] is True
    assert rules["seven_payout"] == 10.0
    assert rules["tie_push"] == 0.5
    assert rules["paytable_by_base"]["7"] == {"high": 1.9, "low": 1.9}
    assert body["currency"] == "game_chips"
    assert body["reward_points_usable"] is False


def test_phase3_health_reports_highlow() -> None:
    body = client.get("/api/chat/community/phase3/health").json()
    assert body["phase"] == 3
    assert body["highlow"]["max_wager"] == arcade_engine.HIGHLOW_MAX_WAGER
    assert body["highlow"]["base_7_paytable"] == {"high": 1.9, "low": 1.9}
    assert body["gift_cards"]["currency"] == "reward_points"
    assert body["currency_policy"]["highlow"] == "game_chips_only"
