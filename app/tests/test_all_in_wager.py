"""올인(전액 베팅) 검증 — 보유 칩 전액까지 어떤 금액이든 걸 수 있어야 합니다.

기존에는 게임별로 20·50·100칩의 낮은 상한이 있어 큰 금액을 걸 수 없었습니다.
이제 1회 베팅 상한은 **요청 시점의 보유 칩 전액**이고, `TECHNICAL_MAX_WAGER`
(1,000,000칩)는 정수 오버플로·비정상 입력을 막는 기술적 안전 상한일 뿐입니다.

확인하는 것
- 500칩·2,500칩 같은 큰 금액이 그대로 접수·정산되고 원장에 기록됩니다.
- 보유 칩 전액(올인)을 걸면 잔액이 0이 되고, 그 판의 정산 결과만 남습니다.
- 보유 칩보다 1칩이라도 많이 걸면 422로 거절합니다.
- 기술 상한을 넘는 값은 422로 거절합니다.
- 블랙잭 올인 뒤 더블 다운은 칩이 없어 깨끗하게 거절됩니다.
- 공개 규칙(`/game/rules`·아레나 규칙·법적 고지)이 올인 정책을 알립니다.
- 게임 칩 정산은 리워드 포인트 원장(`point_ledger`)을 건드리지 않습니다.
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
from app.services import arcade_engine, arena, chips, legal, points  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

app = FastAPI()
app.include_router(chat.router, prefix="/api")
client = TestClient(app)

_SEQ = {"n": 0}


@pytest.fixture(autouse=True)
def _reset() -> None:
    reset()
    _SEQ["n"] = 0


def make_account(nickname: str) -> dict:
    _SEQ["n"] += 1
    user_id = f"allin-{_SEQ['n']}"
    email = f"allin-{_SEQ['n']}@example.com"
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


def seed_chips(account: dict, amount: int) -> None:
    """정확히 `amount`칩이 되도록 맞춥니다(시작 칩보다 적은 금액도 가능)."""
    chips.ensure_starter(account["account"])
    delta = int(amount) - chips_of(account)
    if delta:
        chips.append(
            account["account"],
            delta,
            "seed",
            reason="테스트 칩",
            dedupe_key=f"allin-seed:{account['id']}",
            min_balance=0,
        )


def chips_of(account: dict) -> int:
    return chips.balance(account["account"])


# ---------------------------------------------------------------------------
# 한 판에 끝나는 게임 / 세션으로 시작하는 카드 게임
# ---------------------------------------------------------------------------

# (게임, 경로, 본문 생성기, 정산이 시작 시점에 끝나는지)
GAME_CALLS = [
    ("slot777", "/api/chat/community/game/slot777", lambda w: {"wager": w}, True),
    ("dropball", "/api/chat/community/game/dropball", lambda w: {"wager": w}, True),
    ("oddeven", "/api/chat/community/game/oddeven/play",
     lambda w: {"wager": w, "pick": "odd", "mode": "d6"}, True),
    ("diceduel", "/api/chat/community/game/diceduel/play", lambda w: {"wager": w}, True),
    ("highlow", "/api/chat/community/game/highlow/start", lambda w: {"wager": w}, False),
    ("blackjack", "/api/chat/community/game/blackjack/start", lambda w: {"wager": w}, False),
]

SETTLES_AT_ONCE = {"slot777", "dropball", "oddeven", "diceduel"}


@pytest.mark.parametrize("name,path,payload,settles_at_once", GAME_CALLS)
@pytest.mark.parametrize("wager", [500, 2_500])
def test_large_wager_is_accepted_and_settled(
    name: str, path: str, payload, settles_at_once: bool, wager: int
) -> None:
    """500·2,500칩처럼 기존 상한(20/50칩)을 넘는 금액도 그대로 접수·정산됩니다."""
    account = make_account(f"큰베팅{wager}")
    seed_chips(account, 5_000)
    before = chips_of(account)

    body = payload(wager)
    body.setdefault("nickname", account["nickname"])
    response = client.post(path, json=body, headers=account["headers"])
    assert response.status_code == 200, response.text

    game = response.json()["game"]
    assert game.get("wager", game.get("bet")) == wager
    if settles_at_once:
        assert game["net"] == game["payout"] - wager
        assert game["chips"]["balance"] == before + game["net"]
    elif game.get("state") == "settled":
        # 내추럴 블랙잭·딜러 블랙잭처럼 시작하자마자 정산된 판.
        assert game["chips"]["balance"] == before - wager + game["payout"]
    else:
        # 카드 게임은 시작 시 베팅액만 먼저 차감합니다.
        assert game["chips"]["balance"] == before - wager
    assert chips_of(account) == game["chips"]["balance"]

    rows = DB.chip_rows(f"user:{account['id']}")
    assert any(row["wager"] == wager for row in rows), f"{name} 원장에 {wager}칩 기록 없음"
    # 게임 정산은 리워드 포인트를 적립하지 않습니다(추적용 delta 0 행만 남습니다).
    assert all(int(row.get("delta") or 0) == 0 for row in DB.ledger_rows(f"user:{account['id']}"))


@pytest.mark.parametrize("name,path,payload,settles_at_once", GAME_CALLS)
def test_exact_balance_all_in(
    name: str, path: str, payload, settles_at_once: bool
) -> None:
    """보유 칩 전액(예: 2,500칩)을 한 번에 걸 수 있고, 걸고 나면 잔액이 0입니다."""
    account = make_account(f"올인{name}")
    seed_chips(account, 2_500)
    assert chips_of(account) == 2_500

    body = payload(2_500)
    body.setdefault("nickname", account["nickname"])
    response = client.post(path, json=body, headers=account["headers"])
    assert response.status_code == 200, response.text

    game = response.json()["game"]
    assert game.get("wager", game.get("bet")) == 2_500
    if name in SETTLES_AT_ONCE:
        # 단판 게임은 이미 정산됐으므로 잔액 = 이번 판 환급액입니다.
        assert game["chips"]["balance"] == game["payout"]
    elif game.get("state") == "settled":
        # 내추럴 블랙잭·딜러 블랙잭은 시작하자마자 정산됩니다.
        assert game["chips"]["balance"] == 2_500 - 2_500 + game["payout"]
    else:
        assert game["chips"]["balance"] == 0
    assert chips_of(account) == game["chips"]["balance"]

    # 올인한 판의 베팅 행이 원장에 남아야 합니다(0으로 잘리지 않음).
    rows = DB.chip_rows(f"user:{account['id']}")
    assert any(row["wager"] == 2_500 for row in rows)


@pytest.mark.parametrize("name,path,payload,settles_at_once", GAME_CALLS)
def test_wager_over_balance_is_rejected(
    name: str, path: str, payload, settles_at_once: bool
) -> None:
    """보유 칩보다 1칩이라도 많이 걸면 422로 거절합니다(서버 측 최종 검증)."""
    account = make_account(f"잔액초과{name}")
    seed_chips(account, 1_000)

    body = payload(1_001)
    body.setdefault("nickname", account["nickname"])
    response = client.post(path, json=body, headers=account["headers"])
    assert response.status_code == 422, f"{name} 잔액 초과 베팅이 통과했습니다: {response.text}"
    assert "칩" in response.json()["detail"]
    assert chips_of(account) == 1_000, "거절된 베팅으로 잔액이 바뀌면 안 됩니다."


@pytest.mark.parametrize("name,path,payload,settles_at_once", GAME_CALLS)
def test_technical_ceiling_is_enforced(
    name: str, path: str, payload, settles_at_once: bool
) -> None:
    """기술 상한(1,000,000칩)을 넘는 값은 422로 거절합니다."""
    account = make_account(f"기술상한{name}")
    seed_chips(account, 2_000_000)

    body = payload(arcade_engine.TECHNICAL_MAX_WAGER + 1)
    body.setdefault("nickname", account["nickname"])
    response = client.post(path, json=body, headers=account["headers"])
    assert response.status_code == 422, f"{name} 기술 상한 초과가 통과했습니다"


def test_technical_ceiling_value_matches_balance_policy() -> None:
    assert arcade_engine.TECHNICAL_MAX_WAGER == 1_000_000
    for rule in arcade_engine.GAME_RULES.values():
        assert rule["max_wager"] == arcade_engine.TECHNICAL_MAX_WAGER
        assert rule["max_wager_by_balance"] is True
        assert rule["all_in"] is True


# ---------------------------------------------------------------------------
# 러너(세션으로 시작) · 아레나(대전) 올인
# ---------------------------------------------------------------------------


def test_runner_exact_balance_all_in() -> None:
    account = make_account("러너올인")
    seed_chips(account, 1_200)
    response = client.post(
        "/api/chat/community/game/runner/start",
        json={"nickname": account["nickname"], "wager": 1_200, "animal": "여우"},
        headers=account["headers"],
    )
    assert response.status_code == 200, response.text
    game = response.json()["game"]
    assert game["wager"] == 1_200
    assert game["chips"]["balance"] == 0
    rows = DB.chip_rows(f"user:{account['id']}")
    assert any(row["wager"] == 1_200 for row in rows)


def test_arena_exact_balance_all_in() -> None:
    account = make_account("아레나올인")
    seed_chips(account, 2_500)
    response = client.post(
        "/api/chat/community/arena/battle/ai",
        json={"bot": "easy", "wager": 2_500},
        headers=account["headers"],
    )
    assert response.status_code == 200, response.text
    battle = response.json()
    assert battle["wager"] == 2_500
    assert battle["chips"] == battle["payout"]
    assert chips_of(account) == battle["chips"]


def test_arena_wager_over_balance_is_rejected() -> None:
    account = make_account("아레나잔액초과")
    seed_chips(account, 300)
    response = client.post(
        "/api/chat/community/arena/battle/ai",
        json={"bot": "easy", "wager": 301},
        headers=account["headers"],
    )
    assert response.status_code == 422
    assert "칩" in response.json()["detail"]
    assert chips_of(account) == 300


# ---------------------------------------------------------------------------
# 블랙잭 올인 → 더블 다운 불가
# ---------------------------------------------------------------------------


def test_blackjack_all_in_disables_double_down_cleanly() -> None:
    """올인하면 잔액이 0이라 더블 다운은 422로 깨끗하게 거절되어야 합니다."""
    account = make_account("블랙잭올인")
    seed_chips(account, 2_500)

    started = client.post(
        "/api/chat/community/game/blackjack/start",
        json={"wager": 2_500},
        headers=account["headers"],
    )
    assert started.status_code == 200, started.text
    game = started.json()["game"]
    assert game["bet"] == 2_500
    if not game.get("can_double"):
        return  # 내추럴 블랙잭 등으로 즉시 정산된 경우 더블 자체가 없습니다.
    assert game["chips"]["balance"] == 0
    response = client.post(
        "/api/chat/community/game/blackjack/double",
        json={"session": game["session"]},
        headers=account["headers"],
    )
    assert response.status_code == 422
    assert "칩" in response.json()["detail"]
    assert chips_of(account) == 0, "더블 다운 거절 후 잔액이 마이너스가 되면 안 됩니다."


# ---------------------------------------------------------------------------
# 공개 규칙·고지
# ---------------------------------------------------------------------------


def test_game_rules_publish_all_in_policy() -> None:
    body = client.get("/api/chat/community/game/rules").json()
    assert body["all_in"] is True
    assert "전액" in body["wager_policy"]
    for game_id, rule in body["games"].items():
        assert rule["all_in"] is True, game_id
        assert rule["max_wager_by_balance"] is True, game_id
        assert rule["max_wager"] == arcade_engine.TECHNICAL_MAX_WAGER, game_id


def test_legal_probability_disclosure_publishes_all_in() -> None:
    body = legal.probability_disclosure()
    assert body["status"] == "success"
    for game in body["games"]:
        assert game["wager"]["all_in"] is True, game["id"]
        assert game["wager"]["max_by_balance"] is True, game["id"]
        assert game["wager"]["max"] == arcade_engine.TECHNICAL_MAX_WAGER, game["id"]
