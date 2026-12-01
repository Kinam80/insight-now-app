"""게임 API 통합 테스트 — Supabase 대신 메모리 저장소를 사용합니다.

실행: `python3 app/tests/test_game_endpoints.py`
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "sb_publishable_test")
os.environ.setdefault("SUPABASE_SECRET_KEY", "sb_secret_test")
os.environ.setdefault("JWT_SECRET", "insight-now-test-secret")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.routers import chat  # noqa: E402

STORE: list[dict] = []


class _FakeQuery:
    def __init__(self, store: list[dict]) -> None:
        self.store = store
        self._payload = None

    def insert(self, payload):  # noqa: ANN001
        self._payload = payload
        return self

    def execute(self):  # noqa: ANN201
        if self._payload is not None:
            self.store.append(
                {
                    "id": str(len(self.store) + 1),
                    "user_email": self._payload["user_email"],
                    "content": self._payload["content"],
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
            )
            self._payload = None
        return type("_R", (), {"data": []})()


class _FakeSupabase:
    def __init__(self, store: list[dict]) -> None:
        self.store = store

    def table(self, name: str):  # noqa: ANN201
        assert name == "chat_messages"
        return _FakeQuery(self.store)


def _read_rows(limit: int = 240) -> list[dict]:
    rows = sorted(STORE, key=lambda row: row["created_at"], reverse=True)
    return rows[:limit]


chat.supabase = _FakeSupabase(STORE)
chat._read_rows = _read_rows

app = FastAPI()
app.include_router(chat.router, prefix="/api")
client = TestClient(app)


def _points(nickname: str) -> int:
    return chat._reward_profile(nickname)["points"]


def test_rules_are_public() -> None:
    body = client.get("/api/chat/community/game/rules").json()
    games = body["games"]
    assert games["slot777"]["rtp"] == 0.96
    assert games["dropball"]["rtp"] == 0.953
    assert 0.95 <= games["runner"]["rtp"] <= 0.98
    assert games["slot777"]["paytable"]["7️⃣"] == 12
    assert games["dropball"]["buckets"] == [12, 4, 1, 0, 0, 1, 4, 12]


def test_slot_spin_records_ledger_and_board() -> None:
    nickname = "테스트개미"
    STORE.clear()
    # 잔액 100P 만들기
    chat._record_runner_row(nickname, 100, "테스트 지급", stage="seed")
    before = _points(nickname)
    body = client.post("/api/chat/community/game/slot777", json={"nickname": nickname, "wager": 5}).json()
    game = body["game"]
    assert len(game["board"]) == 9
    assert game["net"] == game["payout"] - 5
    assert game["profile"]["points"] == before + game["net"]
    if game["winning_line"]:
        symbols = {game["board"][index] for index in game["winning_line"]}
        assert len(symbols) == 1
        assert game["payout"] == 5 * game["multiplier"]
    else:
        assert game["payout"] == 0


def test_dropball_endpoint_path_matches_bucket() -> None:
    nickname = "드랍개미"
    STORE.clear()
    chat._record_runner_row(nickname, 100, "테스트 지급", stage="seed")
    game = client.post("/api/chat/community/game/dropball", json={"nickname": nickname, "wager": 5}).json()["game"]
    assert abs(game["path"][-1]["x"] - (6.25 + game["bucket_index"] * 12.5)) < 0.01
    assert game["multiplier"] == [12, 4, 1, 0, 0, 1, 4, 12][game["bucket_index"]]
    assert game["net"] == game["payout"] - 5


def test_wager_cannot_exceed_balance_or_cap() -> None:
    nickname = "가난개미"
    STORE.clear()
    assert client.post("/api/chat/community/game/slot777", json={"nickname": nickname, "wager": 5}).status_code == 422
    assert client.post("/api/chat/community/game/slot777", json={"nickname": nickname, "wager": 50}).status_code == 422


def test_runner_decision_flow_settles_once() -> None:
    nickname = "러너개미"
    STORE.clear()
    chat._record_runner_row(nickname, 100, "테스트 지급", stage="seed")

    start = client.post(
        "/api/chat/community/game/runner/start",
        json={"nickname": nickname, "wager": 10, "animal": "여우"},
    ).json()["game"]
    assert start["opened"] == 0
    assert _points(nickname) == 90, "참가 시점에 베팅이 차감되어야 합니다."

    session = start["session"]
    opened = 0
    for _ in range(chat.arcade_engine.RUNNER_BOXES):
        step = client.post(
            "/api/chat/community/game/runner/open",
            json={"nickname": nickname, "session": session},
        ).json()["game"]
        if step["result"] == "bust":
            assert step["net"] == -10
            assert _points(nickname) == 90
            return
        opened = step["opened"]
        assert step["multiplier"] == chat.arcade_engine.RUNNER_MULTIPLIERS[opened - 1]
        if step["auto_cashout"]:
            assert _points(nickname) == 90 + step["payout"]
            return
        session = step["session"]

    cash = client.post(
        "/api/chat/community/game/runner/cashout",
        json={"nickname": nickname, "session": session},
    ).json()["game"]
    assert cash["payout"] == chat.arcade_engine.runner_payout(10, cash["opened"])
    assert _points(nickname) == 90 + cash["payout"]


def test_runner_double_cashout_is_rejected() -> None:
    nickname = "정산개미"
    STORE.clear()
    chat._record_runner_row(nickname, 100, "테스트 지급", stage="seed")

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
            json={"nickname": nickname, "wager": 10, "animal": "고양이"},
        ).json()["game"]
        step = client.post(
            "/api/chat/community/game/runner/open",
            json={"nickname": nickname, "session": start["session"]},
        ).json()["game"]
        assert step["result"] == "safe"
        first = client.post(
            "/api/chat/community/game/runner/cashout",
            json={"nickname": nickname, "session": step["session"]},
        )
        assert first.status_code == 200, first.text
        paid = _points(nickname)
        second = client.post(
            "/api/chat/community/game/runner/cashout",
            json={"nickname": nickname, "session": step["session"]},
        )
        assert second.status_code == 422, "같은 세션으로 두 번 정산되면 안 됩니다."
        assert _points(nickname) == paid
    finally:
        chat.arcade_engine.open_runner_box = original_open


def test_runner_auto_cashout_on_last_box() -> None:
    nickname = "완주개미"
    STORE.clear()
    chat._record_runner_row(nickname, 100, "테스트 지급", stage="seed")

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
            json={"nickname": nickname, "wager": 10, "animal": "토끼"},
        ).json()["game"]["session"]
        for expected in range(1, chat.arcade_engine.RUNNER_BOXES + 1):
            step = client.post(
                "/api/chat/community/game/runner/open",
                json={"nickname": nickname, "session": session},
            ).json()["game"]
            assert step["opened"] == expected
            session = step.get("session") or session
        assert step["auto_cashout"] is True
        assert step["payout"] == chat.arcade_engine.runner_payout(10, chat.arcade_engine.RUNNER_BOXES)
        assert _points(nickname) == 90 + step["payout"]
        again = client.post(
            "/api/chat/community/game/runner/open",
            json={"nickname": nickname, "session": session},
        )
        assert again.status_code == 422
    finally:
        chat.arcade_engine.open_runner_box = original_open


def test_runner_rejects_other_users_session() -> None:
    STORE.clear()
    chat._record_runner_row("주인개미", 100, "테스트 지급", stage="seed")
    start = client.post(
        "/api/chat/community/game/runner/start",
        json={"nickname": "주인개미", "wager": 5, "animal": "고양이"},
    ).json()["game"]
    stolen = client.post(
        "/api/chat/community/game/runner/cashout",
        json={"nickname": "다른개미", "session": start["session"]},
    )
    assert stolen.status_code == 422


def test_runner_session_tampering_rejected() -> None:
    STORE.clear()
    chat._record_runner_row("해커개미", 100, "테스트 지급", stage="seed")
    start = client.post(
        "/api/chat/community/game/runner/start",
        json={"nickname": "해커개미", "wager": 5, "animal": "고양이"},
    ).json()["game"]
    body, signature = start["session"].split(".", 1)
    forged = f"{body}.{signature[:-2]}00"
    response = client.post(
        "/api/chat/community/game/runner/open",
        json={"nickname": "해커개미", "session": forged},
    )
    assert response.status_code == 422


def test_legacy_runner_endpoint_still_works() -> None:
    nickname = "구버전개미"
    STORE.clear()
    chat._record_runner_row(nickname, 100, "테스트 지급", stage="seed")
    game = client.post(
        "/api/chat/community/game/runner",
        json={"nickname": nickname, "wager": 5, "animal": "토끼"},
    ).json()["game"]
    assert game["legacy_compat"] is True
    assert isinstance(game["events"], list)
    assert game["net"] == game["payout"] - 5


if __name__ == "__main__":
    failures = 0
    for name, func in sorted(globals().items()):
        if name.startswith("test_") and callable(func):
            try:
                func()
                print(f"PASS {name}")
            except AssertionError as exc:
                failures += 1
                print(f"FAIL {name}: {exc}")
            except Exception as exc:  # noqa: BLE001
                failures += 1
                print(f"ERROR {name}: {type(exc).__name__}: {exc}")
    print("실패:", failures)
    sys.exit(1 if failures else 0)
