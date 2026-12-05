"""`[Errno 11] Resource temporarily unavailable` 재현·복구 테스트.

아레나 도전 중 간헐적으로 뜨던 원시 Errno 11 오류에 대해
1) 일시적 오류 판별,
2) 백오프 재시도와 체인 재구성,
3) 그래도 실패할 때의 한국어 503 안내
를 검증합니다.
"""

from __future__ import annotations

import errno
import os
import sys

import httpx
import pytest

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "sb_publishable_test")
os.environ.setdefault("SUPABASE_SECRET_KEY", "sb_secret_test")
os.environ.setdefault("JWT_SECRET", "insight-now-test-secret")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import database  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.routers import chat  # noqa: E402
from app.services import arena, chips, points  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

app = FastAPI()
app.include_router(chat.router, prefix="/api")
client = TestClient(app)

_SEQ = {"n": 0}


def make_account(nickname: str = "아레나테스터") -> dict:
    _SEQ["n"] += 1
    user_id = f"errno11-{_SEQ['n']}"
    email = f"errno11-{_SEQ['n']}@example.com"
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


def errno11() -> BlockingIOError:
    return BlockingIOError(errno.EAGAIN, "Resource temporarily unavailable")


@pytest.fixture(autouse=True)
def _fresh():
    reset()
    database.reset_stats()
    yield
    database.reset_stats()


# ---------------------------------------------------------------------------
# 1) 판별 — 원시 Errno 11을 일시적 오류로 알아보는가
# ---------------------------------------------------------------------------


def test_blocking_io_error_is_transient():
    assert database.is_transient_error(errno11()) is True


def test_plain_oserror_with_errno_11_is_transient():
    assert database.is_transient_error(OSError(errno.EAGAIN, "Try again")) is True
    assert database.is_transient_error(OSError(errno.EWOULDBLOCK, "블록")) is True


def test_wrapped_httpcore_error_is_transient():
    """httpcore는 OSError를 감싸서 던집니다(__cause__/args)."""
    inner = errno11()
    try:
        try:
            raise inner
        except BlockingIOError as exc:
            raise RuntimeError("connection failed") from exc
    except RuntimeError as outer:
        assert database.is_transient_error(outer) is True

        assert database.is_transient_error(RuntimeError(inner)) is True


def test_httpx_transport_error_is_transient():
    request = httpx.Request("GET", "https://example.supabase.co/rest/v1/x")
    assert database.is_transient_error(httpx.ConnectError("boom", request=request)) is True
    assert database.is_transient_error(httpx.ReadTimeout("slow", request=request)) is True


def test_business_errors_are_not_transient():
    assert database.is_transient_error(arena.ArenaError("연습(easy) 중에서 골라 주세요.")) is False
    assert database.is_transient_error(chips.InsufficientChips("게임 칩이 부족합니다.")) is False
    assert database.is_transient_error(ValueError("검증 실패")) is False
    assert database.is_transient_error(None) is False


# ---------------------------------------------------------------------------
# 2) 재시도 — Errno 11 뒤에 바로 복구되는가
# ---------------------------------------------------------------------------


def test_call_with_retry_recovers_after_errno11():
    calls = {"n": 0}

    def action():
        calls["n"] += 1
        if calls["n"] < 3:
            raise errno11()
        return "ok"

    assert database.call_with_retry(action, attempts=3, base_delay=0) == "ok"
    assert calls["n"] == 3
    assert database.retry_stats()["retries"] == 2


def test_call_with_retry_reraises_after_last_attempt():
    calls = {"n": 0}

    def action():
        calls["n"] += 1
        raise errno11()

    with pytest.raises(BlockingIOError) as info:
        database.call_with_retry(action, attempts=3, base_delay=0)
    assert calls["n"] == 3
    assert info.value.errno == errno.EAGAIN


def test_call_with_retry_does_not_retry_business_errors():
    calls = {"n": 0}

    def action():
        calls["n"] += 1
        raise chips.InsufficientChips("게임 칩이 부족합니다.")

    with pytest.raises(chips.InsufficientChips):
        database.call_with_retry(action, attempts=3, base_delay=0)
    assert calls["n"] == 1


def test_retry_rebuilds_the_query_chain(monkeypatch):
    """재시도할 때 같은 체인(select/eq/limit)을 새로 세워 보내는지 확인합니다."""

    class StubBuilder:
        def __init__(self, log: list[tuple[str, tuple]], state: dict):
            self.log = log
            self.state = state

        def select(self, *args, **kwargs):
            self.log.append(("select", args))
            return self

        def eq(self, *args, **kwargs):
            self.log.append(("eq", args))
            return self

        def limit(self, *args, **kwargs):
            self.log.append(("limit", args))
            return self

        def execute(self):
            self.log.append(("execute", ()))
            if self.state["fails"] > 0:
                self.state["fails"] -= 1
                raise errno11()
            return "rows"

    state = {"log": [], "fails": 2}

    class StubClient:
        def table(self, name):
            state["log"].append(("table", (name,)))
            return StubBuilder(state["log"], state)

        def rpc(self, name, params=None):
            state["log"].append(("rpc", (name, params)))
            return StubBuilder(state["log"], state)

    monkeypatch.setattr(database, "_client", lambda name: StubClient())

    query = database.supabase.table("arena_characters").select("account_key").eq(
        "account_key", "user:1"
    )
    assert query.execute() == "rows"

    # 첫 시도 실패 후 두 번 더 시도해 성공 (최대 3회)
    assert state["log"].count(("table", ("arena_characters",))) == 3
    assert state["log"].count(("execute", ())) == 3
    stats = database.retry_stats()
    assert stats["retries"] >= 2
    assert stats["session_resets"] >= 1
    assert stats["http2"] is False


# ---------------------------------------------------------------------------
# 3) 화면 안내 — 원시 Errno 대신 한국어 503
# ---------------------------------------------------------------------------


def test_arena_error_maps_errno11_to_friendly_503():
    http_error = chat._arena_error(errno11())
    assert http_error.status_code == 503
    assert "다시 시도" in http_error.detail
    assert "Errno" not in http_error.detail


def test_arena_error_keeps_business_status_codes():
    assert chat._arena_error(chips.InsufficientChips("게임 칩이 부족합니다.")).status_code == 422
    assert chat._arena_error(arena.OpponentNotFound("상대 없음")).status_code == 404
    assert chat._arena_error(arena.DailyOpponentLimit("오늘 한도")).status_code == 409


def test_battle_endpoint_returns_friendly_503_on_errno11(monkeypatch):
    player = make_account()

    def boom(*_args, **_kwargs):
        raise errno11()

    monkeypatch.setattr(arena, "battle_ai", boom)

    response = client.post(
        "/api/chat/community/arena/battle/ai",
        json={"bot": "easy", "wager": 10},
        headers=player["headers"],
    )

    assert response.status_code == 503
    detail = response.json()["detail"]
    assert "다시 시도" in detail
    assert "Errno" not in detail


def test_battle_endpoint_still_reports_insufficient_chips(monkeypatch):
    player = make_account()

    def broke(*_args, **_kwargs):
        raise chips.InsufficientChips("게임 칩이 부족합니다. 현재 3칩입니다.")

    monkeypatch.setattr(arena, "battle_ai", broke)

    response = client.post(
        "/api/chat/community/arena/battle/ai",
        json={"bot": "easy", "wager": 10},
        headers=player["headers"],
    )

    assert response.status_code == 422
    assert "게임 칩이 부족" in response.json()["detail"]


def test_phase5_health_exposes_database_config():
    response = client.get("/api/chat/community/phase5/health")
    assert response.status_code == 200
    db = response.json()["database"]
    assert db["http2"] is False
    assert db["max_connections"] >= 1
    assert "retries" in db
