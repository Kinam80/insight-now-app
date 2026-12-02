"""클래식 블랙잭 21 — 규칙·정산·재굴림/재정산 방지 테스트.

덱은 테스트에서 직접 정합니다(딜 순서: 내 카드 2장 → 딜러 카드 2장 → 이후 드로우).
"""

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
from app.services import arcade_engine, blackjack, chips, points  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

app = FastAPI()
app.include_router(chat.router, prefix="/api")
client = TestClient(app)

_SEQ = {"n": 0}


def make_account(nickname: str) -> dict:
    _SEQ["n"] += 1
    user_id = f"bj-{_SEQ['n']}"
    email = f"bj-{_SEQ['n']}@example.com"
    DB.add_user(user_id, email, nickname)
    token = create_access_token({"sub": user_id, "role": "free"})
    return {
        "id": user_id,
        "nickname": nickname,
        "account": points.Account(key=f"user:{user_id}", nickname=nickname, user_id=user_id),
        "headers": {"Authorization": f"Bearer {token}"},
    }


def chips_of(account: dict) -> int:
    return chips.balance(account["account"])


def set_deck(monkeypatch: pytest.MonkeyPatch, ranks: list[str]) -> None:
    """딜 순서대로 rank를 받도록 덱을 고정합니다."""
    cards = [arcade_engine.make_card(rank, "♠") for rank in ranks]
    monkeypatch.setattr(arcade_engine, "build_deck", lambda rng=None: list(reversed(cards)))


def start(account: dict, wager: int = 10):
    return client.post(
        "/api/chat/community/game/blackjack/start",
        json={"wager": wager},
        headers=account["headers"],
    )


def action(account: dict, name: str, session: str):
    return client.post(
        f"/api/chat/community/game/blackjack/{name}",
        json={"session": session},
        headers=account["headers"],
    )


@pytest.fixture(autouse=True)
def _reset() -> None:
    reset()


def test_blackjack_natural_pays_three_to_two(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("블랙잭개미")
    set_deck(monkeypatch, ["A", "K", "9", "7"])
    before = chips_of(account)

    response = start(account, 10)
    assert response.status_code == 200, response.text
    game = response.json()["game"]
    assert game["state"] == "settled"
    assert game["result"] == "blackjack"
    assert game["bet"] == 10
    # 3:2 → 원금 10 + 15 = 25 반환, 순이익 +15
    assert game["payout"] == 25
    assert game["net"] == 15
    assert chips_of(account) == before + 15
    assert game["player"]["blackjack"] is True


def test_dealer_blackjack_loses_bet(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("딜러블랙잭개미")
    set_deck(monkeypatch, ["10", "9", "A", "K"])
    before = chips_of(account)
    game = start(account, 10).json()["game"]
    assert game["result"] == "lose"
    assert game["net"] == -10
    assert chips_of(account) == before - 10


def test_both_blackjack_is_push(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("푸시개미")
    set_deck(monkeypatch, ["A", "K", "A", "Q"])
    before = chips_of(account)
    game = start(account, 10).json()["game"]
    assert game["result"] == "push"
    assert game["net"] == 0
    assert chips_of(account) == before


def test_dealer_hole_card_is_hidden_until_stand(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("힛개미")
    set_deck(monkeypatch, ["10", "9", "9", "7", "2"])
    game = start(account, 10).json()["game"]
    assert game["state"] == "player"
    assert game["dealer"]["cards"][1]["hidden"] is True
    assert game["dealer"]["total"] == 9, "보이는 카드만 합계에 넣습니다."
    assert game["player"]["total"] == 19
    assert game["can_hit"] is True

    settled = action(account, "stand", game["session"]).json()["game"]
    assert settled["state"] == "settled"
    assert settled["dealer"]["cards"][1]["hidden"] is False
    assert settled["dealer"]["total"] == 18
    assert settled["result"] == "win"


def test_hit_bust_loses(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("버스트개미")
    set_deck(monkeypatch, ["10", "6", "9", "7", "10"])
    before = chips_of(account)
    game = start(account, 10).json()["game"]
    busted = action(account, "hit", game["session"]).json()["game"]
    assert busted["result"] == "bust"
    assert busted["player"]["total"] == 26
    assert busted["state"] == "settled"
    assert busted["can_hit"] is False
    assert chips_of(account) == before - 10


def test_hit_to_21_stands_automatically(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("스물하나개미")
    set_deck(monkeypatch, ["10", "6", "9", "7", "5", "5"])
    game = start(account, 10).json()["game"]
    settled = action(account, "hit", game["session"]).json()["game"]
    assert settled["player"]["total"] == 21
    assert settled["state"] == "settled"
    # 딜러 16 → 5를 뽑아 21, 무승부
    assert settled["dealer"]["total"] == 21
    assert settled["result"] == "push"


def test_double_down_doubles_bet_and_draws_one_card(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("더블개미")
    set_deck(monkeypatch, ["5", "6", "9", "7", "10", "2"])
    before = chips_of(account)
    game = start(account, 10).json()["game"]
    assert game["bet"] == 10

    doubled = action(account, "double", game["session"]).json()["game"]
    assert doubled["doubled"] is True
    assert doubled["bet"] == 20
    assert len(doubled["player"]["cards"]) == 3
    assert doubled["player"]["total"] == 21
    assert doubled["state"] == "settled"
    assert doubled["result"] == "win"
    assert doubled["payout"] == 40
    assert doubled["net"] == 20
    # 시작 베팅 10 + 더블 10 차감, 정산 40 반환
    assert chips_of(account) == before - 10 - 10 + 40


def test_double_requires_first_two_cards(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("늦은더블개미")
    set_deck(monkeypatch, ["2", "3", "9", "7", "4", "5"])
    game = start(account, 10).json()["game"]
    after_hit = action(account, "hit", game["session"]).json()["game"]
    assert after_hit["state"] == "player"
    late = action(account, "double", game["session"])
    assert late.status_code == 422
    assert "첫 두 장" in late.json()["detail"]


def test_settled_session_cannot_be_replayed_for_extra_payout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account = make_account("재정산개미")
    set_deck(monkeypatch, ["10", "10", "9", "7", "2"])
    game = start(account, 10).json()["game"]
    first = action(account, "stand", game["session"])
    assert first.status_code == 200, first.text
    paid = chips_of(account)
    assert first.json()["game"]["result"] == "win"

    for _ in range(3):
        again = action(account, "stand", game["session"])
        assert again.status_code == 200
        assert again.json()["game"]["state"] == "settled"
        assert again.json()["game"]["result"] == "win"
        assert chips_of(account) == paid, "정산된 판은 다시 지급되지 않습니다."

    hit_after = action(account, "hit", game["session"]).json()["game"]
    assert hit_after["player"]["total"] == 20, "정산 후에는 새 카드를 받지 않습니다."
    assert chips_of(account) == paid


def test_other_user_cannot_play_my_session(monkeypatch: pytest.MonkeyPatch) -> None:
    owner = make_account("주인")
    thief = make_account("도둑")
    set_deck(monkeypatch, ["10", "9", "9", "7", "2"])
    game = start(owner, 10).json()["game"]
    stolen = action(thief, "stand", game["session"])
    assert stolen.status_code == 403
    assert "다른 사용자" in stolen.json()["detail"]


def test_unknown_session_is_rejected() -> None:
    account = make_account("유령개미")
    response = action(account, "hit", "0" * 32)
    assert response.status_code == 422


def test_wager_limits_and_chip_balance(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("한도개미")
    too_big = start(account, arcade_engine.BLACKJACK_MAX_WAGER + 1)
    assert too_big.status_code == 422
    assert start(account, 0).status_code == 422

    acc = account["account"]
    current = chips.balance(acc)
    chips.append(acc, -current, "drain", reason="테스트 소진")
    broke = start(account, 10)
    assert broke.status_code == 422
    assert "칩이 부족" in broke.json()["detail"]


def test_blackjack_never_writes_to_reward_points(monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account("포인트분리개미")
    points.append_points(account["account"], 100, "seed", reason="테스트")
    set_deck(monkeypatch, ["10", "9", "9", "7", "2"])
    game = start(account, 10).json()["game"]
    action(account, "stand", game["session"])
    assert points.profile(account["account"])["points"] == 100
    assert not any(
        row["action"] == "blackjack"
        for row in DB.ledger_rows(f"user:{account['id']}")
    )
    assert any(
        row["action"] == "blackjack" for row in DB.chip_rows(f"user:{account['id']}")
    )


def test_rules_are_public(monkeypatch: pytest.MonkeyPatch) -> None:
    rules = client.get("/api/chat/community/game/rules").json()["games"]["blackjack"]
    assert rules["dealer_stands_on"] == 17
    assert rules["blackjack_payout"] == "3:2"
    assert rules["max_wager"] == arcade_engine.BLACKJACK_MAX_WAGER
