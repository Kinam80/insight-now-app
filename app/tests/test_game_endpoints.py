"""게임 API 통합 테스트 — Supabase 대신 메모리 저장소를 사용합니다.

실행: `python3 -m pytest app/tests -q`
"""

from __future__ import annotations

import os
import sys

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
from app.services import chips, points  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

app = FastAPI()
app.include_router(chat.router, prefix="/api")
client = TestClient(app)

_USER_SEQ = {"n": 0}


def make_account(nickname: str, *, role: str = "free") -> dict:
    """테스트 계정을 만들고 인증 헤더를 돌려줍니다."""
    _USER_SEQ["n"] += 1
    user_id = f"user-{_USER_SEQ['n']}"
    email = f"user{_USER_SEQ['n']}@example.com"
    DB.add_user(user_id, email, nickname, role)
    token = create_access_token({"sub": user_id, "role": role})
    return {
        "id": user_id,
        "nickname": nickname,
        "email": email,
        "headers": {"Authorization": f"Bearer {token}"},
    }


def account_of(account: dict) -> points.Account:
    return points.Account(
        key=f"user:{account['id']}", nickname=account["nickname"], user_id=account["id"]
    )


def seed_chips(account: dict, amount: int) -> None:
    """게임 칩을 넣습니다(시작 칩 500은 자동 지급되므로 그 위에 더합니다)."""
    acc = account_of(account)
    chips.ensure_starter(acc)
    chips.append(
        acc,
        amount,
        "seed",
        reason="테스트 칩 지급",
        dedupe_key=f"chip-seed:{account['id']}:{amount}",
    )


def drain_chips(account: dict) -> None:
    acc = account_of(account)
    current = chips.balance(acc)
    if current:
        chips.append(acc, -current, "seed_drain", reason="테스트 칩 소진")


def balance_of(account: dict) -> int:
    """리워드 포인트 잔액."""
    return points.profile(account_of(account))["points"]


def chips_of(account: dict) -> int:
    return chips.balance(account_of(account))


def _reset_db() -> None:
    reset()


def test_rules_are_public() -> None:
    _reset_db()
    body = client.get("/api/chat/community/game/rules").json()
    games = body["games"]
    assert games["slot777"]["rtp"] == 0.96
    assert games["dropball"]["rtp"] == 0.953
    assert 0.95 <= games["runner"]["rtp"] <= 0.98
    assert games["slot777"]["paytable"]["7️⃣"] == 12
    assert games["dropball"]["buckets"] == [12, 4, 1, 0, 0, 1, 4, 12]


def test_slot_spin_records_ledger_and_board() -> None:
    _reset_db()
    account = make_account("테스트개미")
    seed_chips(account, 100)
    before = chips_of(account)
    points_before = balance_of(account)
    response = client.post(
        "/api/chat/community/game/slot777",
        json={"nickname": account["nickname"], "wager": 5},
        headers=account["headers"],
    )
    assert response.status_code == 200, response.text
    game = response.json()["game"]
    assert len(game["board"]) == 9
    assert game["net"] == game["payout"] - 5
    # 게임은 칩으로만 정산되고, 리워드 포인트는 그대로입니다.
    assert game["chips"]["balance"] == before + game["net"]
    assert game["chip_balance"] == before + game["net"]
    assert game["profile"]["points"] == points_before
    assert balance_of(account) == points_before
    assert game["profile"]["nickname"] == account["nickname"]
    if game["winning_line"]:
        symbols = {game["board"][index] for index in game["winning_line"]}
        assert len(symbols) == 1
        assert game["payout"] == 5 * game["multiplier"]
    else:
        assert game["payout"] == 0
    ledger = DB.chip_rows(f"user:{account['id']}")
    assert any(row["action"] == "slot_spin" and row["wager"] == 5 for row in ledger)
    assert not any(row["action"] == "slot_spin" for row in DB.ledger_rows(f"user:{account['id']}"))


def test_dropball_endpoint_path_matches_bucket() -> None:
    _reset_db()
    account = make_account("드랍개미")
    seed_chips(account, 100)
    game = client.post(
        "/api/chat/community/game/dropball",
        json={"nickname": account["nickname"], "wager": 5},
        headers=account["headers"],
    ).json()["game"]
    assert abs(game["path"][-1]["x"] - (6.25 + game["bucket_index"] * 12.5)) < 0.01
    assert game["multiplier"] == [12, 4, 1, 0, 0, 1, 4, 12][game["bucket_index"]]
    assert game["net"] == game["payout"] - 5


def test_wager_cannot_exceed_balance_or_cap() -> None:
    _reset_db()
    account = make_account("가난개미")
    drain_chips(account)
    response = client.post(
        "/api/chat/community/game/slot777",
        json={"nickname": account["nickname"], "wager": 5},
        headers=account["headers"],
    )
    assert response.status_code == 422, response.text
    assert "칩이 부족" in response.json()["detail"]
    over = client.post(
        "/api/chat/community/game/slot777",
        json={"nickname": account["nickname"], "wager": 50},
        headers=account["headers"],
    )
    assert over.status_code == 422


def test_runner_decision_flow_settles_once() -> None:
    _reset_db()
    account = make_account("러너개미")
    seed_chips(account, 100)
    before = chips_of(account)

    start = client.post(
        "/api/chat/community/game/runner/start",
        json={"nickname": account["nickname"], "wager": 10, "animal": "여우"},
        headers=account["headers"],
    ).json()["game"]
    assert start["opened"] == 0
    assert chips_of(account) == before - 10, "참가 시점에 베팅 칩이 차감되어야 합니다."

    session = start["session"]
    for _ in range(chat.arcade_engine.RUNNER_BOXES):
        step = client.post(
            "/api/chat/community/game/runner/open",
            json={"nickname": account["nickname"], "session": session},
            headers=account["headers"],
        ).json()["game"]
        if step["result"] == "bust":
            assert step["net"] == -10
            assert chips_of(account) == before - 10
            return
        opened = step["opened"]
        assert step["multiplier"] == chat.arcade_engine.RUNNER_MULTIPLIERS[opened - 1]
        if step["auto_cashout"]:
            assert chips_of(account) == before - 10 + step["payout"]
            return
        session = step["session"]

    cash = client.post(
        "/api/chat/community/game/runner/cashout",
        json={"nickname": account["nickname"], "session": session},
        headers=account["headers"],
    ).json()["game"]
    assert cash["payout"] == chat.arcade_engine.runner_payout(10, cash["opened"])
    assert chips_of(account) == before - 10 + cash["payout"]


def test_runner_double_cashout_is_rejected() -> None:
    _reset_db()
    account = make_account("정산개미")
    seed_chips(account, 100)

    original_open = chat.arcade_engine.open_runner_box

    class _NeverBust:
        def random(self) -> float:
            return 0.99

    chat.arcade_engine.open_runner_box = lambda token, secret, **kwargs: original_open(
        token, secret, rng=_NeverBust(), **{k: v for k, v in kwargs.items() if k != "rng"}
    )
    try:
        start = client.post(
            "/api/chat/community/game/runner/start",
            json={"nickname": account["nickname"], "wager": 10, "animal": "고양이"},
            headers=account["headers"],
        ).json()["game"]
        step = client.post(
            "/api/chat/community/game/runner/open",
            json={"nickname": account["nickname"], "session": start["session"]},
            headers=account["headers"],
        ).json()["game"]
        assert step["result"] == "safe"
        first = client.post(
            "/api/chat/community/game/runner/cashout",
            json={"nickname": account["nickname"], "session": step["session"]},
            headers=account["headers"],
        )
        assert first.status_code == 200, first.text
        paid = chips_of(account)
        second = client.post(
            "/api/chat/community/game/runner/cashout",
            json={"nickname": account["nickname"], "session": step["session"]},
            headers=account["headers"],
        )
        assert second.status_code == 422, "같은 세션으로 두 번 정산되면 안 됩니다."
        assert chips_of(account) == paid
    finally:
        chat.arcade_engine.open_runner_box = original_open


def test_runner_auto_cashout_on_last_box() -> None:
    _reset_db()
    account = make_account("완주개미")
    seed_chips(account, 100)
    before = chips_of(account)

    original_open = chat.arcade_engine.open_runner_box

    class _NeverBust:
        def random(self) -> float:
            return 0.99

    chat.arcade_engine.open_runner_box = lambda token, secret, **kwargs: original_open(
        token, secret, rng=_NeverBust(), **{k: v for k, v in kwargs.items() if k != "rng"}
    )
    try:
        session = client.post(
            "/api/chat/community/game/runner/start",
            json={"nickname": account["nickname"], "wager": 10, "animal": "토끼"},
            headers=account["headers"],
        ).json()["game"]["session"]
        for expected in range(1, chat.arcade_engine.RUNNER_BOXES + 1):
            step = client.post(
                "/api/chat/community/game/runner/open",
                json={"nickname": account["nickname"], "session": session},
                headers=account["headers"],
            ).json()["game"]
            assert step["opened"] == expected
            session = step.get("session") or session
        assert step["auto_cashout"] is True
        assert step["payout"] == chat.arcade_engine.runner_payout(10, chat.arcade_engine.RUNNER_BOXES)
        assert chips_of(account) == before - 10 + step["payout"]
        again = client.post(
            "/api/chat/community/game/runner/open",
            json={"nickname": account["nickname"], "session": session},
            headers=account["headers"],
        )
        assert again.status_code == 422
    finally:
        chat.arcade_engine.open_runner_box = original_open


def test_runner_rejects_other_users_session() -> None:
    _reset_db()
    owner = make_account("주인개미")
    thief = make_account("다른개미")
    seed_chips(owner, 100)
    start = client.post(
        "/api/chat/community/game/runner/start",
        json={"nickname": owner["nickname"], "wager": 5, "animal": "고양이"},
        headers=owner["headers"],
    ).json()["game"]
    stolen = client.post(
        "/api/chat/community/game/runner/cashout",
        json={"nickname": owner["nickname"], "session": start["session"]},
        headers=thief["headers"],
    )
    assert stolen.status_code == 422


def test_runner_session_tampering_rejected() -> None:
    _reset_db()
    account = make_account("해커개미")
    seed_chips(account, 100)
    start = client.post(
        "/api/chat/community/game/runner/start",
        json={"nickname": account["nickname"], "wager": 5, "animal": "고양이"},
        headers=account["headers"],
    ).json()["game"]
    body, signature = start["session"].split(".", 1)
    forged = f"{body}.{signature[:-2]}00"
    response = client.post(
        "/api/chat/community/game/runner/open",
        json={"nickname": account["nickname"], "session": forged},
        headers=account["headers"],
    )
    assert response.status_code == 422


def test_legacy_runner_endpoint_still_works() -> None:
    _reset_db()
    account = make_account("구버전개미")
    seed_chips(account, 100)
    game = client.post(
        "/api/chat/community/game/runner",
        json={"nickname": account["nickname"], "wager": 5, "animal": "토끼"},
        headers=account["headers"],
    ).json()["game"]
    assert game["legacy_compat"] is True
    assert isinstance(game["events"], list)
    assert game["net"] == game["payout"] - 5
