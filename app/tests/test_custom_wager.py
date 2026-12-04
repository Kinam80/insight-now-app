"""자유 베팅(custom wager) 검증 — 프리셋에 없는 금액도 서버가 그대로 받아 정산하는지 확인.

앱은 이제 1·5·10·20 같은 프리셋 외에 7·13·37칩처럼 직접 입력한 금액을 보냅니다.
서버는 게임별 최소·최대와 보유 칩만 검증하고, 정산·원장 기록은 보낸 금액 그대로
이루어져야 합니다.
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
from app.services import arcade_engine, arena, chips, points  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

app = FastAPI()
app.include_router(chat.router, prefix="/api")
client = TestClient(app)

_SEQ = {"n": 0}


def _reset_db() -> None:
    reset()
    _SEQ["n"] = 0


def make_account(nickname: str) -> dict:
    _SEQ["n"] += 1
    user_id = f"cw-{_SEQ['n']}"
    email = f"cw-{_SEQ['n']}@example.com"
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


def seed_chips(account: dict, amount: int = 1000) -> None:
    chips.ensure_starter(account["account"])
    if amount > chips.STARTER_CHIPS:
        chips.append(
            account["account"],
            amount - chips.STARTER_CHIPS,
            "seed",
            reason="테스트 칩",
            dedupe_key=f"cw-seed:{account['id']}",
        )


def chips_of(account: dict) -> int:
    return chips.balance(account["account"])


# ---------------------------------------------------------------------------
# 칩 게임 — 프리셋에 없는 금액(7·13칩)이 그대로 정산됩니다.
# ---------------------------------------------------------------------------

# (게임, 경로, 요청 본문, 서버 상한, 정산이 시작 시점에 끝나는지)
CHIP_GAME_CALLS = [
    ("slot777", "/api/chat/community/game/slot777",
     lambda w: {"wager": w}, arcade_engine.MAX_WAGER, True),
    ("dropball", "/api/chat/community/game/dropball",
     lambda w: {"wager": w}, arcade_engine.MAX_WAGER, True),
    ("oddeven", "/api/chat/community/game/oddeven/play",
     lambda w: {"wager": w, "pick": "odd", "mode": "d6"}, arcade_engine.ODDEVEN_MAX_WAGER, True),
    ("diceduel", "/api/chat/community/game/diceduel/play",
     lambda w: {"wager": w}, arcade_engine.DICEDUEL_MAX_WAGER, True),
    ("highlow", "/api/chat/community/game/highlow/start",
     lambda w: {"wager": w}, arcade_engine.HIGHLOW_MAX_WAGER, False),
    ("blackjack", "/api/chat/community/game/blackjack/start",
     lambda w: {"wager": w}, arcade_engine.BLACKJACK_MAX_WAGER, False),
]

TWO_STEP = {"highlow", "blackjack"}


@pytest.mark.parametrize("name,path,payload,max_wager,settles_at_once", CHIP_GAME_CALLS)
@pytest.mark.parametrize("wager", [7, 13])
def test_custom_wager_is_accepted(
    name: str, path: str, payload, max_wager: int, settles_at_once: bool, wager: int
) -> None:
    _reset_db()
    account = make_account("자유베팅")
    seed_chips(account, 1000)
    before = chips_of(account)

    body = payload(wager)
    body.setdefault("nickname", account["nickname"])
    response = client.post(path, json=body, headers=account["headers"])
    assert response.status_code == 200, response.text

    game = response.json()["game"]
    # 입력한 금액이 그대로 세션에 기록됩니다(프리셋으로 반올림되지 않음).
    assert game.get("wager", game.get("bet")) == wager
    if settles_at_once:
        # 한 판에 끝나는 게임: net = payout - wager
        assert game["net"] == game["payout"] - wager
        assert game["chips"]["balance"] == before + game["net"]
    else:
        # 카드 게임은 시작 시 베팅액만 먼저 차감됩니다.
        assert game["chips"]["balance"] == before - wager
    assert chips_of(account) == game["chips"]["balance"]

    rows = DB.chip_rows(f"user:{account['id']}")
    assert any(row["wager"] == wager for row in rows), f"{name} 원장에 {wager}칩 기록 없음"


@pytest.mark.parametrize("name,path,payload,max_wager,settles_at_once", CHIP_GAME_CALLS)
def test_custom_wager_rejects_out_of_range(
    name: str, path: str, payload, max_wager: int, settles_at_once: bool
) -> None:
    _reset_db()
    account = make_account("한도확인")
    seed_chips(account, 1000)

    for bad in (0, max_wager + 1):
        body = payload(bad)
        body.setdefault("nickname", account["nickname"])
        response = client.post(path, json=body, headers=account["headers"])
        assert response.status_code == 422, f"{name} {bad}칩이 통과했습니다: {response.text}"


def test_blackjack_custom_wager_up_to_50() -> None:
    _reset_db()
    account = make_account("블랙잭한도")
    seed_chips(account, 1000)

    ok = client.post(
        "/api/chat/community/game/blackjack/start",
        json={"wager": 37},
        headers=account["headers"],
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["game"]["bet"] == 37

    over = client.post(
        "/api/chat/community/game/blackjack/start",
        json={"wager": arcade_engine.BLACKJACK_MAX_WAGER + 1},
        headers=account["headers"],
    )
    assert over.status_code == 422


def test_runner_custom_wager_start() -> None:
    _reset_db()
    account = make_account("러너베팅")
    seed_chips(account, 1000)
    response = client.post(
        "/api/chat/community/game/runner/start",
        json={"nickname": account["nickname"], "wager": 13, "animal": "여우"},
        headers=account["headers"],
    )
    assert response.status_code == 200, response.text
    rows = DB.chip_rows(f"user:{account['id']}")
    assert any(row["wager"] == 13 for row in rows)


def test_custom_wager_cannot_exceed_balance() -> None:
    _reset_db()
    account = make_account("잔액한도")
    seed_chips(account, 1000)
    chips.append(
        account["account"],
        -(chips_of(account) - 6),
        "seed",
        reason="잔액 6칩으로 맞춤",
        dedupe_key=f"cw-drain:{account['id']}",
        min_balance=0,
    )
    assert chips_of(account) == 6
    response = client.post(
        "/api/chat/community/game/slot777",
        json={"nickname": account["nickname"], "wager": 7},
        headers=account["headers"],
    )
    assert response.status_code == 422
    assert "칩" in response.json()["detail"]


# ---------------------------------------------------------------------------
# 아레나 — 5칩부터 보유 칩 전액(올인)까지 대전에 걸 수 있습니다.
# ---------------------------------------------------------------------------


def test_arena_custom_wager_battle() -> None:
    _reset_db()
    account = make_account("아레나베팅")
    seed_chips(account, 1000)
    before = chips_of(account)

    response = client.post(
        "/api/chat/community/arena/battle/ai",
        json={"bot": "easy", "wager": 37},
        headers=account["headers"],
    )
    assert response.status_code == 200, response.text
    battle = response.json()
    assert battle["wager"] == 37
    assert battle["payout"] >= 0
    assert battle["chips"] == before - 37 + battle["payout"]


def test_arena_rejects_wager_outside_limits() -> None:
    _reset_db()
    account = make_account("아레나한도")
    seed_chips(account, 1000)
    for bad in (arena.ARENA_MIN_WAGER - 1, 4, arena.ARENA_MAX_WAGER + 1):
        response = client.post(
            "/api/chat/community/arena/battle/ai",
            json={"bot": "easy", "wager": bad},
            headers=account["headers"],
        )
        assert response.status_code == 422, f"{bad}칩이 통과했습니다"


def test_arena_bots_publish_wager_limits() -> None:
    """앱의 베팅 범위 표시는 서버가 공개한 값(최소 5칩 · 보유 칩 전액)과 같아야 합니다."""
    _reset_db()
    account = make_account("아레나규칙")
    payload = client.get(
        "/api/chat/community/arena/bots",
        headers=account["headers"],
    ).json()
    assert payload["wager"]["min"] == arena.ARENA_MIN_WAGER == 5
    assert payload["wager"]["max"] == arena.ARENA_MAX_WAGER == arcade_engine.TECHNICAL_MAX_WAGER
    assert payload["wager"]["max_by_balance"] is True
    assert payload["wager"]["all_in"] is True
