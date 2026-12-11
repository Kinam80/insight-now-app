"""포인트 원장 검증·모니터링 테스트 (v2).

다룹니다:
- 일일 출석(KST) 1회 지급과 중복 거절
- 이벤트 쿨타임
- 일일/한 건/게임 지급 상한 초과 시 지급 보류(flagged)
- 이상 적립 시 계정 차단(blocked)과 403 거절
- 관리자 검토(승인·차단 해제)와 감사 API
- 일일 출석 수 vs 지급 총합 대조(mismatch 탐지)
- 원장 v2가 아직 없는 운영 환경(v1/legacy)에서의 안전한 동작
"""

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
from app.services import arcade_engine, chips, ledger_audit, points  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

app = FastAPI()
app.include_router(chat.router, prefix="/api")
app.include_router(admin_router.router, prefix="/api")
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


def account_of(entry: dict) -> points.Account:
    return entry["account"]


def balance_of(entry: dict) -> int:
    return points.balance(account_of(entry))


def seed(entry: dict, amount: int, action: str = "seed") -> None:
    points.append_points(account_of(entry), amount, action, reason="테스트 지급")


@pytest.fixture(autouse=True)
def _reset() -> None:
    reset()


# ---------------------------------------------------------------------------
# 1. 일일 출석 · 쿨타임
# ---------------------------------------------------------------------------


def test_checkin_awards_once_per_day() -> None:
    """출석 보상은 포인트가 아니라 게임 칩 10칩(2026-12-11 변경)."""
    account = make_account("출석개미")

    first = client.post("/api/chat/community/checkin", headers=account["headers"])
    assert first.status_code == 200, first.text
    body = first.json()["checkin"]
    assert body["awarded"] == chips.CHECKIN_CHIPS
    assert body["currency"] == "chips"
    # 리워드 포인트는 그대로 0 — 출석은 칩만 줍니다.
    assert body["profile"]["points"] == 0
    assert body["held"] is False

    second = client.post("/api/chat/community/checkin", headers=account["headers"])
    assert second.status_code == 409, second.text
    assert "이미 출석" in second.json()["detail"]
    assert balance_of(account) == 0
    # 시작 칩 500 + 출석 10 = 510
    assert chips.balance(account["account"]) == chips.STARTER_CHIPS + chips.CHECKIN_CHIPS

    rows = [row for row in DB.chip_rows(account["account"].key) if row["action"] == "checkin"]
    assert len(rows) == 1
    assert rows[0]["dedupe_key"].startswith(f"chip_checkin:{account['account'].key}:")
    assert rows[0]["delta"] == chips.CHECKIN_CHIPS

    status = client.get("/api/chat/community/checkin", headers=account["headers"]).json()["checkin"]
    assert status["checked_in"] is True
    assert status["chips"] == chips.CHECKIN_CHIPS
    assert status["chips_per_checkin"] == chips.CHECKIN_CHIPS


def test_event_cooldown_expires(monkeypatch: pytest.MonkeyPatch) -> None:
    """쿨타임(기본 12초)이 지나면 같은 이벤트를 다시 지급할 수 있습니다."""
    account = make_account("자정개미")
    points.append_points(account_of(account), 2, "live_message", reason="첫 메시지")

    # 기록 시각을 60초 전으로 옮기면 쿨타임이 끝난 것과 같습니다.
    old = (datetime.now(timezone.utc) - timedelta(seconds=60)).isoformat()
    for row in DB.ledger_rows(account["account"].key):
        row["created_at"] = old

    again = points.append_points(account_of(account), 2, "live_message", reason="두 번째 메시지")
    assert again.applied is True
    assert balance_of(account) == 4


def test_event_cooldown_rejects_rapid_repeats() -> None:
    account = make_account("도배개미")
    points.append_points(account_of(account), 2, "live_message", reason="첫 메시지")
    with pytest.raises(points.CooldownActive):
        points.append_points(account_of(account), 2, "live_message", reason="연속 메시지")

    # award_points는 쿨타임을 예외 대신 awarded=0으로 처리합니다.
    reward = points.award_points(account_of(account), "live_message")
    assert reward["awarded"] == 0
    assert balance_of(account) == 2


def test_same_post_reward_is_paid_once() -> None:
    account = make_account("중복개미")
    first = points.award_points(account_of(account), "community_post", dedupe_key="post:42:reward")
    second = points.award_points(account_of(account), "community_post", dedupe_key="post:42:reward")
    assert first["awarded"] == points.POINT_RULES["community_post"][0]
    assert second["awarded"] == 0
    assert balance_of(account) == points.POINT_RULES["community_post"][0]


# ---------------------------------------------------------------------------
# 2. 상한 초과 → 지급 보류(flagged) / 계정 차단(blocked)
# ---------------------------------------------------------------------------


def test_daily_earn_cap_holds_entry_and_excludes_balance() -> None:
    account = make_account("상한개미")
    cap = points.DAILY_EARN_CAPS["community_comment"]
    seed(account, cap, "community_comment")

    outcome = points.append_points(account_of(account), 5, "community_comment", reason="상한 초과")
    assert outcome.status == points.ENTRY_FLAGGED
    assert outcome.status_reason == "daily_earn_limit"
    assert outcome.held is True
    assert balance_of(account) == cap, "보류 금액은 잔액에 들어가면 안 됩니다."

    assert points.account_status_value(account_of(account)) == points.ACCOUNT_FLAGGED

    flagged = ledger_audit.flagged_entries()
    assert len(flagged) == 1
    assert flagged[0]["reason"] == "daily_earn_limit"

    reviewed = ledger_audit.review_entry(flagged[0]["entry_id"], "approve", actor="admin-test")
    assert reviewed["entry_status"] == points.ENTRY_POSTED
    assert balance_of(account) == cap + 5

    # 이미 승인된 항목은 다시 검토할 수 없습니다.
    with pytest.raises(ledger_audit.ReviewError):
        ledger_audit.review_entry(flagged[0]["entry_id"], "reject")

    # 검토 중(flagged) 계정의 새 적립은 보류되고, 취소하면 잔액에 영향이 없습니다.
    second = points.append_points(account_of(account), 5, "community_comment", reason="검토 중 적립")
    assert second.status == points.ENTRY_FLAGGED
    assert second.status_reason == "account_flagged"
    assert balance_of(account) == cap + 5
    rejected = ledger_audit.review_entry(second.entry_id, "reject")
    assert rejected["entry_status"] == points.ENTRY_REVERSED
    assert balance_of(account) == cap + 5


def test_game_payout_over_limit_is_held() -> None:
    account = make_account("게임개미")
    seed(account, 100)
    held = points.append_points(
        account_of(account),
        240,
        "slot_spin",
        game="slot_spin",
        wager=20,
        payout=999,
        reason="forged payout",
    )
    assert held.status == points.ENTRY_FLAGGED
    assert held.status_reason == "payout_limit"
    assert balance_of(account) == 100

    hard = points.append_points(
        account_of(make_account("하드개미")),
        points.HARD_ANOMALY_AWARD + 1,
        "slot_spin",
        game="slot_spin",
        wager=20,
        payout=20,
        reason="forged payout",
    )
    assert hard.status == points.ENTRY_FLAGGED
    assert hard.status_reason == "hard_award_limit"


def test_game_payout_limits_match_engine_maximums() -> None:
    """리워드 포인트 원장의 레거시 게임 지급 상한은 기준 베팅액 × 최대 배율 이상이어야 합니다.

    실제 게임 정산은 게임 칩 원장(`chips.py`)이 처리하고 보유 칩 전액(올인)까지
    허용되므로, 이 상한은 포인트 원장에 남은 옛 게임 적립 경로의 보호 장치입니다.
    """
    wager = points.LEGACY_GAME_REFERENCE_WAGER
    assert points.GAME_MAX_PAYOUTS["slot_spin"] >= wager * max(arcade_engine.SLOT_PAYTABLE.values())
    assert points.GAME_MAX_PAYOUTS["dropball"] >= wager * max(arcade_engine.DROPBALL_BUCKETS)
    assert points.GAME_MAX_PAYOUTS["runner"] >= wager * max(arcade_engine.RUNNER_MULTIPLIERS)
    # 게임 칩 베팅 상한은 보유 칩 전액을 기준으로 하고, 기술 상한만 둡니다.
    assert arcade_engine.MAX_WAGER == arcade_engine.TECHNICAL_MAX_WAGER == 1_000_000


def test_hard_anomaly_blocks_account_and_returns_403() -> None:
    account = make_account("차단개미")
    outcome = points.append_points(account_of(account), points.HARD_ANOMALY_AWARD + 1, "community_post")
    assert outcome.status == points.ENTRY_FLAGGED
    assert outcome.status_reason == "hard_award_limit"
    assert points.account_status_value(account_of(account)) == points.ACCOUNT_BLOCKED
    assert balance_of(account) == 0

    status = client.get("/api/chat/community/points/status", headers=account["headers"])
    assert status.status_code == 200
    assert status.json()["account"]["status"] == "blocked"

    with pytest.raises(points.AccountBlocked):
        points.append_points(account_of(account), 10, "community_comment")

    for path, payload in (
        ("/api/chat/community/checkin", None),
        ("/api/chat/community/posts", {"kind": "lounge", "body": "차단된 계정 글"}),
        ("/api/chat/community/game/slot777", {"wager": 1}),
        ("/api/chat/community/live/messages", {"body": "차단된 계정 메시지"}),
    ):
        response = client.post(path, json=payload, headers=account["headers"])
        assert response.status_code == 403, (path, response.text)
        assert "제한된 계정" in response.json()["detail"]


def test_blocked_account_cannot_spend_points() -> None:
    account = make_account("차단지갑개미")
    seed(account, 100)
    points.set_account_status(account_of(account), points.ACCOUNT_BLOCKED, "테스트 차단")

    response = client.post(
        "/api/chat/community/game/slot777",
        json={"wager": 10},
        headers=account["headers"],
    )
    assert response.status_code == 403
    assert balance_of(account) == 100


def test_admin_adjustment_works_on_blocked_account() -> None:
    account = make_account("보정개미")
    points.set_account_status(account_of(account), points.ACCOUNT_BLOCKED, "테스트 차단")
    result = chat.admin_adjust_points(account["nickname"], 30, "차단 계정 보정")
    assert result["adjusted"] == 30
    assert result["points"] == 30
    assert points.account_status_value(account_of(account)) == points.ACCOUNT_BLOCKED


# ---------------------------------------------------------------------------
# 3. 관리자 감사 API
# ---------------------------------------------------------------------------


def admin_headers() -> dict:
    DB.add_user("admin-1", "admin@example.com", "관리자개미", "admin")
    token = create_access_token({"sub": "admin-1", "role": "admin"})
    return {"Authorization": f"Bearer {token}"}


def test_admin_audit_endpoints_require_admin() -> None:
    account = make_account("일반개비")
    for path in (
        "/api/admin/community/ledger/audit",
        "/api/admin/community/ledger/flagged",
        "/api/admin/community/ledger/accounts",
    ):
        assert client.get(path, headers=account["headers"]).status_code == 403
    assert (
        client.post(
            "/api/admin/community/ledger/accounts/user:x/status",
            json={"status": "blocked"},
            headers=account["headers"],
        ).status_code
        == 403
    )


def test_admin_can_review_hold_and_unblock_account() -> None:
    headers = admin_headers()
    account = make_account("검토개미")
    seed(account, points.DAILY_EARN_CAPS["community_comment"], "community_comment")
    held = points.append_points(account_of(account), 5, "community_comment")

    listed = client.get("/api/admin/community/ledger/flagged", headers=headers)
    assert listed.status_code == 200, listed.text
    entries = listed.json()["entries"]
    assert len(entries) == 1
    assert entries[0]["entry_id"] == held.entry_id

    reviewed = client.post(
        f"/api/admin/community/ledger/entries/{held.entry_id}/review",
        json={"decision": "approve"},
        headers=headers,
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["entry_status"] == "posted"
    assert balance_of(account) == points.DAILY_EARN_CAPS["community_comment"] + 5

    accounts = client.get(
        "/api/admin/community/ledger/accounts?status=flagged", headers=headers
    ).json()["accounts"]
    assert accounts and accounts[0]["account_key"] == account["account"].key

    unblocked = client.post(
        f"/api/admin/community/ledger/accounts/{account['account'].key}/status",
        json={"status": "active", "reason": "검토 완료"},
        headers=headers,
    )
    assert unblocked.status_code == 200, unblocked.text
    assert unblocked.json()["account"]["status"] == "active"

    # 다시 정상 적립이 됩니다(커뮤니티 일일 상한은 이미 소진되어 출석으로 확인).
    reward = client.post("/api/chat/community/checkin", headers=account["headers"]).json()["checkin"]
    assert reward["awarded"] == chips.CHECKIN_CHIPS


def test_admin_audit_report_shape() -> None:
    headers = admin_headers()
    body = client.get("/api/admin/community/ledger/audit?days=3", headers=headers).json()
    assert body["status"] == "success"
    assert len(body["daily"]) == 3
    assert body["ok"] is True
    assert body["mode"] == "ledger"


def test_review_rejects_non_flagged_entry() -> None:
    account = make_account("검토오류개미")
    posted = points.append_points(account_of(account), 10, "community_comment")
    with pytest.raises(ledger_audit.ReviewError):
        ledger_audit.review_entry(posted.entry_id, "approve")


# ---------------------------------------------------------------------------
# 4. 일일 출석 대조
# ---------------------------------------------------------------------------


def _ledger_row(account_key: str, delta: int, *, action: str, status: str = "posted", created_at=None) -> None:
    DB.tables["point_ledger"].append(
        {
            "id": len(DB.tables["point_ledger"]) + 1,
            "account_key": account_key,
            "nickname": account_key.split(":")[-1],
            "delta": delta,
            "action": action,
            "status": status,
            "created_at": (created_at or datetime.now(timezone.utc)).isoformat(),
        }
    )


def test_reconciliation_matches_clean_day() -> None:
    _ledger_row("user:a", 10, action="checkin")
    _ledger_row("user:b", 10, action="checkin")
    report = ledger_audit.reconcile_checkin(points.today_kst())
    assert report["attendance_count"] == 2
    assert report["distinct_accounts"] == 2
    assert report["points_recorded"] == 20
    assert report["expected_points"] == 20
    assert report["mismatch"] is False


def test_reconciliation_detects_wrong_points_and_duplicates() -> None:
    _ledger_row("user:a", 10, action="checkin")
    _ledger_row("user:a", 10, action="checkin")  # 같은 계정 중복 출석
    _ledger_row("user:b", 15, action="checkin")  # 10P가 아닌 지급
    report = ledger_audit.reconcile_checkin(points.today_kst())
    assert report["attendance_count"] == 3
    assert report["distinct_accounts"] == 2
    assert report["duplicate_entries"] == 1
    assert report["wrong_amount_entries"] == 1
    assert report["points_recorded"] == 35
    assert report["expected_points"] == 20
    assert report["mismatch"] is True
    assert any("중복" in problem for problem in report["problems"])
    assert any("지급 총합" in problem for problem in report["problems"])


def test_reconciliation_ignores_reversed_entries() -> None:
    _ledger_row("user:a", 10, action="checkin")
    _ledger_row("user:b", 10, action="checkin", status="reversed")
    report = ledger_audit.reconcile_checkin(points.today_kst())
    assert report["attendance_count"] == 1
    assert report["mismatch"] is False


def test_audit_report_flags_mismatch_day() -> None:
    _ledger_row("user:a", 10, action="checkin")
    _ledger_row("user:b", 12, action="checkin")
    report = ledger_audit.audit_report(days=2)
    assert report["ok"] is False
    assert report["mismatch_days"] == 1
    assert report["daily"][0]["mismatch"] is True


# ---------------------------------------------------------------------------
# 5. 저장 스키마 호환성(배포 순서 안전장치)
# ---------------------------------------------------------------------------


def test_legacy_mode_supports_checkin_and_blocking() -> None:
    DB.ledger_present = False
    account = make_account("레거시출석개미")

    health = client.get("/api/chat/community/points/health").json()
    assert health["mode"] == "legacy"
    assert health["enforcement"] == "memory"
    assert health["anomaly_rules"] is False

    first = client.post("/api/chat/community/checkin", headers=account["headers"])
    assert first.status_code == 200, first.text
    assert first.json()["checkin"]["awarded"] == chips.CHECKIN_CHIPS
    assert client.post("/api/chat/community/checkin", headers=account["headers"]).status_code == 409
    assert balance_of(account) == 0
    assert chips.balance(account["account"]) == chips.STARTER_CHIPS + chips.CHECKIN_CHIPS

    points.set_account_status(account_of(account), points.ACCOUNT_BLOCKED, "레거시 차단")
    blocked = client.post("/api/chat/community/checkin", headers=account["headers"])
    assert blocked.status_code == 403
    assert points.account_status(account_of(account))["storage"] == "memory"


def test_v1_ledger_schema_degrades_safely() -> None:
    """새 SQL을 아직 실행하지 않은 v1 원장에서도 앱이 깨지지 않아야 합니다."""
    DB.ledger_status_column = False
    DB.status_table_present = False
    account = make_account("구스키마개미")

    health = client.get("/api/chat/community/points/health").json()
    assert health["mode"] == "ledger"
    assert health["ledger_schema"] == "v1"
    assert health["anomaly_rules"] is False

    first = client.post("/api/chat/community/checkin", headers=account["headers"])
    assert first.status_code == 200, first.text
    assert client.post("/api/chat/community/checkin", headers=account["headers"]).status_code == 409
    assert chips.balance(account["account"]) == chips.STARTER_CHIPS + chips.CHECKIN_CHIPS

    game = client.post(
        "/api/chat/community/game/slot777", json={"wager": 1}, headers=account["headers"]
    )
    assert game.status_code == 200, game.text


def test_health_reports_v2_policy() -> None:
    body = client.get("/api/chat/community/points/health").json()
    assert body["ledger_schema"] == "v2"
    assert body["anomaly_rules"] is True
    assert body["account_status"] is True
    assert body["enforcement"] == "ledger"
    assert body["checkin"]["chips"] == chips.CHECKIN_CHIPS
    assert body["checkin"]["currency"] == "chips"
    assert body["checkin"]["cooldown"] == "until_kst_midnight"
    assert body["game_max_payouts"]["runner"] == points.GAME_MAX_PAYOUTS["runner"]


# ---------------------------------------------------------------------------
# 6. 감사 CLI(scripts/audit_point_ledger.py)
# ---------------------------------------------------------------------------

import importlib.util  # noqa: E402
import json  # noqa: E402

_CLI_SPEC = importlib.util.spec_from_file_location(
    "audit_point_ledger_cli", os.path.join(ROOT, "scripts", "audit_point_ledger.py")
)
assert _CLI_SPEC and _CLI_SPEC.loader
cli = importlib.util.module_from_spec(_CLI_SPEC)
_CLI_SPEC.loader.exec_module(cli)


def test_cli_reports_mismatch_with_exit_code(capsys: pytest.CaptureFixture[str]) -> None:
    _ledger_row("user:a", 10, action="checkin")
    _ledger_row("user:b", 12, action="checkin")
    code = cli.main(["--json", "--days", "1"])
    assert code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["report"]["mismatch_days"] == 1


def test_cli_approves_flagged_entry(capsys: pytest.CaptureFixture[str]) -> None:
    account = make_account("CLI개미")
    seed(account, points.DAILY_EARN_CAPS["community_comment"], "community_comment")
    held = points.append_points(account_of(account), 5, "community_comment")

    code = cli.main(["--approve", str(held.entry_id), "--json"])
    assert code == 0, capsys.readouterr().err
    payload = json.loads(capsys.readouterr().out)
    assert payload["reviewed"]["entry_status"] == "posted"
    assert balance_of(account) == points.DAILY_EARN_CAPS["community_comment"] + 5


def test_cli_blocks_and_unblocks_account(capsys: pytest.CaptureFixture[str]) -> None:
    account = make_account("CLI차단개미")
    key = account["account"].key
    assert cli.main(["--block", key, "--reason", "CLI 테스트", "--json"]) == 0
    assert points.account_status_value(account_of(account)) == points.ACCOUNT_BLOCKED
    assert cli.main(["--unblock", key, "--json"]) == 0
    assert points.account_status_value(account_of(account)) == points.ACCOUNT_ACTIVE
