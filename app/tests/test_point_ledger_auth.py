"""1단계 기초 공사 테스트: 포인트 원장·인증·재굴림 방지."""

from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from types import SimpleNamespace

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
from app.services import chips, points  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

app = FastAPI()
app.include_router(chat.router, prefix="/api")
client = TestClient(app)

_SEQ = {"n": 0}


def make_account(nickname: str, *, role: str = "free") -> dict:
    _SEQ["n"] += 1
    user_id = f"acct-{_SEQ['n']}"
    email = f"acct{_SEQ['n']}@example.com"
    DB.add_user(user_id, email, nickname, role)
    token = create_access_token({"sub": user_id, "role": role})
    return {
        "id": user_id,
        "nickname": nickname,
        "email": email,
        "headers": {"Authorization": f"Bearer {token}"},
        "account": points.Account(key=f"user:{user_id}", nickname=nickname, user_id=user_id, email=email),
    }


def seed_ledger(account: dict, amount: int, nickname: str | None = None) -> None:
    DB.tables["point_ledger"].append(
        {
            "id": len(DB.tables["point_ledger"]) + 1,
            "account_key": f"user:{account['id']}",
            "nickname": nickname or account["nickname"],
            "delta": amount,
            "action": "seed",
            "reason": "테스트 지급",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    )


def seed_legacy_reward(nickname: str, amount: int, **extra) -> None:
    DB.tables["chat_messages"].append(
        {
            "id": str(len(DB.tables["chat_messages"]) + 1),
            "user_email": nickname,
            "content": points.encode_payload(
                {"type": "reward", "nickname": nickname, "points": amount, "reason": "테스트 지급", **extra}
            ),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    )


def balance_of(account: dict) -> int:
    return points.profile(account["account"])["points"]


def seed_chips(account: dict, amount: int) -> None:
    acc = account["account"]
    chips.ensure_starter(acc)
    chips.append(
        acc,
        amount,
        "seed",
        reason="테스트 칩 지급",
        dedupe_key=f"chip-seed:{account['id']}:{amount}",
    )


def chips_of(account: dict) -> int:
    return chips.balance(account["account"])


@pytest.fixture(autouse=True)
def _reset() -> None:
    reset()


def test_game_endpoint_requires_login() -> None:
    response = client.post("/api/chat/community/game/slot777", json={"nickname": "몰래개미", "wager": 1})
    assert response.status_code == 401, response.text
    assert "로그인" in response.json()["detail"]

    profile = client.get("/api/chat/community/game/profile/몰래개미")
    assert profile.status_code == 401


def test_forged_nickname_does_not_move_chips() -> None:
    victim = make_account("피해자개미")
    attacker = make_account("공격자개미")
    seed_ledger(victim, 500)
    seed_ledger(attacker, 100)
    seed_chips(attacker, 100)
    attacker_chips_before = chips_of(attacker)
    victim_chips_before = chips_of(victim)

    response = client.post(
        "/api/chat/community/game/slot777",
        json={"nickname": victim["nickname"], "wager": 20},
        headers=attacker["headers"],
    )
    assert response.status_code == 200, response.text
    game = response.json()["game"]
    assert game["profile"]["nickname"] == attacker["nickname"]

    # 요청 본문의 닉네임은 무시되고, 토큰 주인(공격자)의 칩만 움직입니다.
    assert chips_of(victim) == victim_chips_before
    assert chips_of(attacker) == attacker_chips_before + game["net"]
    # 리워드 포인트는 게임으로 움직이지 않습니다.
    assert balance_of(victim) == 500
    assert balance_of(attacker) == 100
    assert any(row["action"] == "slot_spin" for row in DB.chip_rows(f"user:{attacker['id']}"))
    assert not any(row["action"] == "slot_spin" for row in DB.chip_rows(f"user:{victim['id']}"))
    assert not any(
        row["action"] == "slot_spin" for row in DB.ledger_rows(f"user:{attacker['id']}")
    )


def test_points_survive_beyond_recent_240_messages() -> None:
    account = make_account("장기개미")
    # 원장 도입 전 기록(레거시)만 있고 원장에는 아무것도 없는 상태.
    seed_legacy_reward(account["nickname"], 100, action="community_post")

    # 첫 조회에서 기존 포인트가 원장으로 한 번 이월됩니다.
    assert balance_of(account) == 100

    # 최근 240개 창을 넘기도록 게시글을 쌓습니다.
    for index in range(260):
        DB.tables["chat_messages"].append(
            {
                "id": f"post-{index}",
                "user_email": "다른개미",
                "content": points.encode_payload(
                    {"type": "post", "kind": "lounge", "nickname": "다른개미", "body": f"글 {index}"}
                ),
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        )

    # 이월 이후에는 최근 240개와 무관하게 잔액이 그대로 유지됩니다.
    assert balance_of(account) == 100
    imported = [row for row in DB.ledger_rows(f"user:{account['id']}") if row["action"] == "legacy_import"]
    assert len(imported) == 1


def test_legacy_import_happens_only_once() -> None:
    account = make_account("이월개미")
    seed_legacy_reward(account["nickname"], 40)
    assert balance_of(account) == 40
    assert balance_of(account) == 40
    imported = [row for row in DB.ledger_rows(f"user:{account['id']}") if row["action"] == "legacy_import"]
    assert len(imported) == 1


def test_falls_back_to_legacy_storage_when_table_missing() -> None:
    DB.ledger_present = False
    account = make_account("구버전개미")
    seed_legacy_reward(account["nickname"], 100)

    health = client.get("/api/chat/community/points/health").json()
    assert health["mode"] == "legacy"

    response = client.post(
        "/api/chat/community/game/slot777",
        json={"nickname": account["nickname"], "wager": 5},
        headers=account["headers"],
    )
    assert response.status_code == 200, response.text
    game = response.json()["game"]
    # 게임은 칩으로 정산되고(시작 칩 500 + 결과), 리워드 포인트는 그대로입니다.
    assert game["chips"]["balance"] == 500 + game["net"]
    assert game["profile"]["points"] == 100
    assert len(DB.tables["point_ledger"]) == 0
    rewards = [
        row
        for row in DB.tables["chat_messages"]
        if '"type": "reward"' in row["content"] and '"action": "slot_spin"' in row["content"]
    ]
    assert not rewards, "게임 결과는 리워드 포인트 저장소에 남지 않습니다."
    assert any(
        row["action"] == "slot_spin" for row in DB.tables["chip_ledger"]
    )


def test_ledger_mode_reports_health() -> None:
    health = client.get("/api/chat/community/points/health").json()
    assert health["mode"] == "ledger"


def test_runner_open_cannot_be_rerolled() -> None:
    account = make_account("재굴림개미")
    seed_ledger(account, 100)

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
        original_token = start["session"]
        first = client.post(
            "/api/chat/community/game/runner/open",
            json={"nickname": account["nickname"], "session": original_token},
            headers=account["headers"],
        )
        assert first.status_code == 200, first.text
        # 같은 토큰(같은 상태)으로 다시 열어 결과를 다시 굴리려는 시도는 거절됩니다.
        replay = client.post(
            "/api/chat/community/game/runner/open",
            json={"nickname": account["nickname"], "session": original_token},
            headers=account["headers"],
        )
        assert replay.status_code == 422, replay.text
        assert "이미 연 상자" in replay.json()["detail"]
    finally:
        chat.arcade_engine.open_runner_box = original_open


def test_runner_bust_is_settled_once_in_ledger() -> None:
    account = make_account("폭탄개미")
    seed_chips(account, 100)
    before = chips_of(account)

    original_open = chat.arcade_engine.open_runner_box

    class _AlwaysBust:
        def random(self) -> float:
            return 0.0

    chat.arcade_engine.open_runner_box = lambda token, secret, **kwargs: original_open(
        token, secret, rng=_AlwaysBust(), **{k: v for k, v in kwargs.items() if k != "rng"}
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
        assert step["result"] == "bust"
        assert chips_of(account) == before - 10
        settled = [row for row in DB.chip_rows(f"user:{account['id']}") if row.get("stage") == "bust"]
        assert len(settled) == 1
        again = client.post(
            "/api/chat/community/game/runner/open",
            json={"nickname": account["nickname"], "session": start["session"]},
            headers=account["headers"],
        )
        assert again.status_code == 422
        assert chips_of(account) == before - 10
    finally:
        chat.arcade_engine.open_runner_box = original_open


def test_supabase_access_token_is_accepted() -> None:
    DB.tables["users"].append(
        {
            "id": "sb-user-1",
            "email": "sb@example.com",
            "nickname": "수파개미",
            "role": "free",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    DB.supabase_users["sb-access-token"] = SimpleNamespace(
        user=SimpleNamespace(id="sb-user-1", email="sb@example.com", user_metadata={})
    )
    response = client.get(
        "/api/chat/community/me", headers={"Authorization": "Bearer sb-access-token"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["nickname"] == "수파개미"
    assert body["storage"] == "ledger"


def test_community_post_uses_token_nickname_and_awards_points() -> None:
    account = make_account("글쟁이개미")
    response = client.post(
        "/api/chat/community/posts",
        json={"nickname": "남의닉네임", "kind": "lounge", "body": "오늘 코스피 어때요?"},
        headers=account["headers"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["post"]["nickname"] == account["nickname"]
    assert body["reward"]["awarded"] == 20
    assert body["reward"]["points"] == 20


def test_daily_point_cap_applies_to_community_actions() -> None:
    account = make_account("상한개미")
    for index in range(4):
        client.post(
            "/api/chat/community/posts",
            json={"kind": "lounge", "body": f"글 {index}"},
            headers=account["headers"],
        )
    # 20 + 20 + 20 = 60 에서 상한 도달, 네 번째는 0P.
    body = client.post(
        "/api/chat/community/posts",
        json={"kind": "lounge", "body": "다섯 번째 글"},
        headers=account["headers"],
    ).json()
    assert body["reward"]["awarded"] == 0
    assert body["reward"]["points"] == 60


def test_admin_adjustment_targets_nickname_account() -> None:
    account = make_account("조정개미")
    seed_ledger(account, 10)
    result = chat.admin_adjust_points(account["nickname"], 25, "테스트 조정")
    assert result["adjusted"] == 25
    assert result["points"] == 35
    assert balance_of(account) == 35
    # 차감은 잔액까지만 적용되고 잔액이 음수가 되지 않습니다.
    chat.admin_adjust_points(account["nickname"], -1000, "과다 차감")
    assert balance_of(account) == 0


def test_leaderboard_reads_ledger() -> None:
    first = make_account("일등개미")
    second = make_account("이등개미")
    seed_ledger(first, 300)
    seed_ledger(second, 120)
    board = chat._community_leaderboard(10)
    assert board[0]["nickname"] == "일등개미"
    assert board[0]["points"] == 300
    assert [row["nickname"] for row in board][:2] == ["일등개미", "이등개미"]


def test_viewing_another_profile_does_not_write_ledger() -> None:
    owner = make_account("관찰개미")
    viewer = make_account("구경개미")
    seed_legacy_reward(owner["nickname"], 30)
    before = len(DB.tables["point_ledger"])

    body = client.get(
        f"/api/chat/community/profile/{owner['nickname']}", headers=viewer["headers"]
    ).json()
    # 아직 원장으로 이월하지 않은 상대 계정도 기존 기록 기준 금액을 보여 줍니다.
    assert body["profile"]["points"] == 30
    assert len(DB.tables["point_ledger"]) == before, "공개 조회가 원장에 행을 만들면 안 됩니다."


def test_my_profile_imports_legacy_points() -> None:
    account = make_account("본인개미")
    seed_legacy_reward(account["nickname"], 45)
    body = client.get("/api/chat/community/me", headers=account["headers"]).json()
    assert body["profile"]["points"] == 45
    assert body["storage"] == "ledger"


# --- 공개 프로필 보안 (P1-2/P1-3) ---------------------------------------
# 로그인 없이 부를 수 있는 프로필 경로가 이메일·UUID를 해석하면 외부인이
# 가입 여부·닉네임·포인트를 열람할 수 있고, 미스마다 users 500행을 훑게 됩니다.
# 공개 경로는 표시 이름이 정확히 일치하는 계정만 찾아야 합니다.

def test_public_profile_does_not_reveal_member_by_email() -> None:
    owner = make_account("관리자")
    seed_ledger(owner, 99999)

    response = client.get(
        f"/api/chat/community/profile/{owner['email']}"
    )

    assert response.status_code == 200, response.text
    profile = response.json()["profile"]
    assert profile["nickname"] != owner["nickname"]
    assert profile["points"] == 0
    assert "99999" not in response.text
    assert owner["nickname"] not in response.text


def test_public_profile_does_not_reveal_member_by_user_uuid() -> None:
    user_id = "8a1b2c3d-4e5f-4a6b-8c9d-0e1f2a3b4c5d"  # 36자 UUID
    DB.add_user(user_id, "uuid.profile@example.com", "유아이디개미")
    DB.tables["point_ledger"].append(
        {
            "id": len(DB.tables["point_ledger"]) + 1,
            "account_key": f"user:{user_id}",
            "nickname": "유아이디개미",
            "delta": 777,
            "action": "seed",
            "reason": "테스트 지급",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    )

    response = client.get(f"/api/chat/community/profile/{user_id}")

    assert response.status_code == 200, response.text
    profile = response.json()["profile"]
    assert profile["nickname"] != "유아이디개미"
    assert profile["points"] == 0
    assert "유아이디개미" not in response.text


def test_public_profile_still_works_by_exact_nickname() -> None:
    owner = make_account("닉네임개미")
    seed_ledger(owner, 120)

    body = client.get(f"/api/chat/community/profile/{owner['nickname']}").json()

    assert body["profile"]["nickname"] == owner["nickname"]
    assert body["profile"]["points"] == 120
