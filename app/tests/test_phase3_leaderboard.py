"""3단계: 주간 칩 랭킹전 — 게임 칩 획득 집계·내 순위·주간 왕 시상."""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone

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
from app.routers import admin as admin_router  # noqa: E402
from app.routers import chat  # noqa: E402
from app.services import chips, honor, leaderboard, points  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

app = FastAPI()
app.include_router(chat.router, prefix="/api")
app.include_router(admin_router.router, prefix="/api")
client = TestClient(app)

_SEQ = {"n": 0}


def make_account(nickname: str, role: str = "free") -> dict:
    _SEQ["n"] += 1
    user_id = f"rank-{_SEQ['n']}"
    email = f"rank-{_SEQ['n']}@example.com"
    DB.add_user(user_id, email, nickname, role)
    token = create_access_token({"sub": user_id, "role": role})
    return {
        "id": user_id,
        "nickname": nickname,
        "account": points.Account(
            key=f"user:{user_id}", nickname=nickname, user_id=user_id, email=email
        ),
        "headers": {"Authorization": f"Bearer {token}"},
    }


def add_row(
    account: dict,
    delta: int,
    *,
    action: str = "slot_spin",
    when: datetime,
) -> None:
    DB.tables["chip_ledger"].append(
        {
            "id": DB.next_id("chip_ledger"),
            "account_key": account["account"].key,
            "nickname": account["nickname"],
            "delta": delta,
            "action": action,
            "game": action,
            "created_at": when.isoformat(),
            "metadata": {},
        }
    )


def weekly(headers: dict | None = None) -> dict:
    response = client.get("/api/chat/community/leaderboard/weekly", headers=headers or {})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture(autouse=True)
def _reset() -> None:
    reset()


def test_week_window_is_kst_monday_to_sunday() -> None:
    # 2026-12-02(수) 14:30 UTC = 2026-12-02 23:30 KST → 2026-W49 (월 11-30 KST)
    window = leaderboard.week_window(
        datetime(2026, 12, 2, 14, 30, tzinfo=timezone.utc)
    )
    assert window["key"] == "2026-W49"
    assert window["start_date"] == "2026-11-30"
    assert window["end_date"] == "2026-12-06"
    assert window["start"] == datetime(2026, 11, 29, 15, 0, tzinfo=timezone.utc)
    assert window["end"] == datetime(2026, 12, 6, 15, 0, tzinfo=timezone.utc)
    assert "월" in window["label"] and "일" in window["label"]


def test_weekly_rank_counts_only_game_wins_in_this_week() -> None:
    this_week = leaderboard.week_window()
    last_week = leaderboard.previous_week()
    inside = this_week["start"] + timedelta(hours=3)
    before = last_week["start"] + timedelta(hours=3)
    after = this_week["end"] + timedelta(hours=3)

    alpha = make_account("알파개미")
    beta = make_account("베타개미")
    gamma = make_account("감마개미")

    add_row(beta, 200, action="highlow", when=inside)
    add_row(alpha, 100, action="slot_spin", when=inside)
    add_row(alpha, 50, action="blackjack", when=inside + timedelta(hours=1))
    # 순위와 무관한 지급·차감·기간 밖 기록
    add_row(gamma, 1000, action="chip_daily", when=inside)
    add_row(gamma, 1400, action="chip_starter", when=inside)
    add_row(gamma, 30, action="honor_refund", when=inside)
    add_row(gamma, -50, action="dropball", when=inside)
    add_row(gamma, 900, action="slot_spin", when=before)
    add_row(alpha, 700, action="slot_spin", when=after)

    body = weekly(alpha["headers"])
    assert body["storage"] == "ledger"
    assert [entry["nickname"] for entry in body["entries"]] == ["베타개미", "알파개미"]
    assert [entry["chips_won"] for entry in body["entries"]] == [200, 150]
    assert [entry["total_chips_won"] for entry in body["entries"]] == [200, 150]
    assert [entry["rank"] for entry in body["entries"]] == [1, 2]
    assert body["total_players"] == 2
    assert body["me"]["chips_won"] == 150
    assert body["me"]["total_chips_won"] == 150
    assert body["me"]["rank"] == 2
    assert "account_key" not in body["entries"][0], "공개 응답에 계정 키를 노출하지 않습니다."
    assert body["week"]["key"] == this_week["key"]
    assert body["unit"] == "chips_won"


def test_weekly_award_grants_title_to_last_week_winner() -> None:
    last_week = leaderboard.previous_week()
    inside = last_week["start"] + timedelta(hours=5)

    winner = make_account("지난주왕")
    runner = make_account("준우승")
    add_row(winner, 300, action="runner", when=inside)
    add_row(winner, 120, action="dropball", when=inside)
    add_row(runner, 350, action="slot_spin", when=inside)
    add_row(runner, 100, action="blackjack", when=inside)
    # 이번 주 기록은 지난주 시상에 영향을 주지 않습니다.
    add_row(runner, 9999, action="highlow", when=leaderboard.week_window()["start"])

    first = weekly(winner["headers"])
    award = first["weekly_award"]
    assert award["status"] == "awarded", award
    assert award["winner"]["nickname"] == "준우승"
    assert award["winner"]["chips_won"] == 450
    assert award["week"]["key"] == last_week["key"]

    rows = [
        row
        for row in DB.tables["user_honor_items"]
        if row["account_key"] == runner["account"].key
    ]
    assert len(rows) == 1
    assert rows[0]["item_id"] == "title_arcade_king"
    assert rows[0]["equipped"] is True
    expires = datetime.fromisoformat(rows[0]["expires_at"].replace("Z", "+00:00"))
    assert timedelta(days=6) < expires - datetime.now(timezone.utc) <= timedelta(days=7)
    assert DB.tables["weekly_leaderboard_awards"][0]["week_key"] == last_week["key"]

    # 장착 칭호가 명예 요약과 랭킹 응답에 함께 보입니다.
    summary = honor.equipped_summary(runner["account"])
    assert summary["title"]["id"] == "title_arcade_king"
    second = weekly(winner["headers"])
    assert second["weekly_award"]["status"] == "already_awarded"
    assert second["last_week_king"]["nickname"] == "준우승"
    assert len(DB.tables["weekly_leaderboard_awards"]) == 1


def test_weekly_award_skips_when_last_week_has_no_winner() -> None:
    first = weekly()
    assert first["weekly_award"]["status"] == "no_winner"
    assert first["last_week_king"] is None
    # 5분 안에는 지난주 순위를 다시 집계하지 않습니다.
    second = weekly()
    assert second["weekly_award"]["status"] == "not_due"


def test_admin_can_force_weekly_award() -> None:
    last_week = leaderboard.previous_week()
    inside = last_week["start"] + timedelta(hours=2)
    winner = make_account("강제시상")
    add_row(winner, 480, action="highlow", when=inside)
    admin = make_account("랭킹관리자", role="admin")

    response = client.post(
        f"/api/admin/leaderboard/weekly/award?week={last_week['key']}&force=true",
        headers=admin["headers"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "awarded"
    assert body["winner"]["nickname"] == "강제시상"

    # 같은 주차를 다시 강제 시상하면 칭호 기간이 이어 붙습니다.
    again = client.post(
        f"/api/admin/leaderboard/weekly/award?week={last_week['key']}&force=true",
        headers=admin["headers"],
    )
    assert again.status_code == 200, again.text
    row = DB.tables["user_honor_items"][0]
    expires = datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00"))
    assert expires - datetime.now(timezone.utc) > timedelta(days=13)


def test_admin_weekly_leaderboard_reports_accounts() -> None:
    inside = leaderboard.week_window()["start"] + timedelta(hours=1)
    account = make_account("관리자조회")
    add_row(account, 77, action="slot_spin", when=inside)
    admin = make_account("조회관리자", role="admin")

    body = client.get(
        "/api/admin/leaderboard/weekly", headers=admin["headers"]
    ).json()
    assert body["entries"][0]["account_key"] == account["account"].key
    assert body["entries"][0]["chips_won"] == 77

    assert client.get("/api/admin/leaderboard/weekly").status_code == 401
    assert (
        client.get(
            "/api/admin/leaderboard/weekly", headers=account["headers"]
        ).status_code
        == 403
    )
    bad = client.get(
        "/api/admin/leaderboard/weekly?week=2026-99", headers=admin["headers"]
    )
    assert bad.status_code == 422


def test_leaderboard_without_chip_ledger_is_safe() -> None:
    DB.chips_present = False
    chips.reset_runtime_state()
    leaderboard.reset_runtime_state()

    body = weekly()
    assert body["storage"] == "memory"
    assert body["entries"] == []
    assert body["weekly_award"]["status"] == "skipped"
    assert body["last_week_king"] is None
    health = client.get("/api/chat/community/phase3/health").json()
    assert health["leaderboard"]["chips"] == "memory"
