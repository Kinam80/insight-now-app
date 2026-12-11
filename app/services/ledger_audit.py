"""포인트 원장 감사·대조(ledger audit).

운영자가 다음을 한 곳에서 확인할 수 있게 합니다.

1. 일일 출석 수 vs 출석 포인트 지급 총합 대조
   KST 날짜별로 `checkin` 원장 행을 모아
   - 출석 인원(distinct account)
   - 기록 건수
   - 실제 지급 합계
   를 비교하고, 하루 1회·1회 10P 규칙과 다르면 mismatch로 표시합니다.
   (`supabase_point_ledger.sql`의 `point_ledger_checkin_reconciliation` 뷰와 같은 기준)

2. 지급 보류(flagged) / 차단(blocked) 계정 점검
   - 검토가 필요한 보류 항목 목록
   - 차단·검토 중 계정 목록

3. 관리자 조치
   - 보류 항목 승인(approve → posted) / 취소(reject → reversed)
   - 계정 상태 변경(active / flagged / blocked)

원장이 없는 legacy 환경에서도 chat_messages 보상 행을 읽어 같은 대조를 수행하며,
계정 상태는 프로세스 메모리에만 보관됩니다(health의 `enforcement` 값으로 확인).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable

from app.services import points

# 한 번에 읽는 원장/저장 행 수. 감사 스크립트는 날짜 범위를 좁혀 호출합니다.
DEFAULT_SCAN_LIMIT = 5_000

_LEDGER_COLUMNS = (
    "id,account_key,nickname,delta,action,status,flag_reason,created_at,"
    "payout,wager,game,reason,metadata"
)
_LEDGER_COLUMNS_V1 = (
    "id,account_key,nickname,delta,action,created_at,payout,wager,game,reason,metadata"
)


class ReviewError(ValueError):
    """검토 대상이 아니거나 찾을 수 없는 항목입니다."""


def _kst_date(value: Any) -> date | None:
    return points._to_kst_date(value)


def _ledger_entries(limit: int = DEFAULT_SCAN_LIMIT) -> list[dict[str, Any]]:
    columns = _LEDGER_COLUMNS if points.ledger_features()["entry_status"] else _LEDGER_COLUMNS_V1
    response = (
        points.supabase.table(points.LEDGER_TABLE)
        .select(columns)
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    rows: list[dict[str, Any]] = []
    for row in list(response.data or []):
        item = dict(row)
        item.setdefault("status", points.ENTRY_POSTED)
        if not item.get("status"):
            item["status"] = points.ENTRY_POSTED
        rows.append(item)
    return rows


def _legacy_entries(limit: int = points.MAX_POSTS) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for raw in points.read_rows(limit):
        row = points.decode_row(raw)
        if row.get("type") != "reward":
            continue
        item = dict(row)
        item["delta"] = int(item.get("points") or 0)
        item.setdefault("status", points.ENTRY_POSTED)
        if not item.get("status"):
            item["status"] = points.ENTRY_POSTED
        nickname = str(item.get("nickname") or "").strip().lower()
        item.setdefault("account_key", f"legacy:{nickname}")
        rows.append(item)
    return rows


def entries(limit: int = DEFAULT_SCAN_LIMIT) -> list[dict[str, Any]]:
    """원장(또는 레거시 보상) 행을 최신순으로 돌려줍니다."""
    if points.storage_mode() == points.MODE_LEDGER:
        try:
            return _ledger_entries(limit)
        except Exception:  # noqa: BLE001 - 부분 마이그레이션 시 레거시로 대체
            return _legacy_entries(min(limit, points.MAX_POSTS))
    return _legacy_entries(min(limit, points.MAX_POSTS))


def _within(rows: Iterable[dict[str, Any]], start: date, end: date, action: str | None = None) -> list[dict[str, Any]]:
    selected = []
    for row in rows:
        if action is not None and str(row.get("action") or "") != action:
            continue
        day = _kst_date(row.get("created_at"))
        if day is None or day < start or day > end:
            continue
        selected.append(row)
    return selected


#: 출석 포인트 원장이 쓰이던 시절(2026-12-11 이전)의 1건당 지급액.
#: 지금은 출석 보상이 게임 칩(`app/services/chips.py`)으로 옮겨 갔지만, 그 전에
#: 쌓인 원장 기록을 계속 같은 기준으로 대조하기 위해 값을 고정해 둡니다.
LEGACY_CHECKIN_POINTS = 10


def reconcile_checkin(day: date | None = None, rows: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """하루(KST)의 출석 수와 출석 포인트 지급 총합을 대조합니다(옛 포인트 원장 기준)."""
    target = day or points.today_kst()
    source = rows if rows is not None else entries()
    selected = [
        row
        for row in _within(source, target, target, points.CHECKIN_ACTION)
        if str(row.get("status") or points.ENTRY_POSTED) != points.ENTRY_REVERSED
    ]
    attendance_count = len(selected)
    accounts = {str(row.get("account_key") or f"legacy:{row.get('nickname')}") for row in selected}
    posted = [row for row in selected if str(row.get("status") or points.ENTRY_POSTED) == points.ENTRY_POSTED]
    held = [row for row in selected if str(row.get("status") or "") == points.ENTRY_FLAGGED]
    points_recorded = sum(max(0, int(row.get("delta") or 0)) for row in selected)
    points_credited = sum(max(0, int(row.get("delta") or 0)) for row in posted)
    expected = len(accounts) * LEGACY_CHECKIN_POINTS

    problems: list[str] = []
    duplicate_entries = attendance_count - len(accounts)
    if duplicate_entries > 0:
        problems.append(f"같은 계정의 출석 기록이 {duplicate_entries}건 중복되었습니다.")
    wrong_amounts = [row for row in selected if int(row.get("delta") or 0) != LEGACY_CHECKIN_POINTS]
    if wrong_amounts:
        problems.append(f"출석 1건당 {LEGACY_CHECKIN_POINTS}P가 아닌 기록이 {len(wrong_amounts)}건 있습니다.")
    if points_recorded != expected:
        problems.append(
            f"지급 총합 {points_recorded}P가 출석 인원 {len(accounts)}명 × "
            f"{LEGACY_CHECKIN_POINTS}P = {expected}P와 다릅니다."
        )
    if points_credited != expected and not held:
        problems.append(f"잔액 반영분 {points_credited}P가 기대값 {expected}P와 다릅니다.")

    return {
        "date": target.isoformat(),
        "timezone": "Asia/Seoul",
        "attendance_count": attendance_count,
        "distinct_accounts": len(accounts),
        "duplicate_entries": duplicate_entries,
        "points_recorded": points_recorded,
        "points_credited": points_credited,
        "points_held": sum(max(0, int(row.get("delta") or 0)) for row in held),
        "expected_points": expected,
        "flagged_entries": len(held),
        "wrong_amount_entries": len(wrong_amounts),
        "mismatch": bool(problems),
        "problems": problems,
    }


def audit_report(days: int = 7, end_day: date | None = None) -> dict[str, Any]:
    """최근 N일(KST) 출석 대조와 보류/차단 현황을 묶어 돌려줍니다."""
    end = end_day or points.today_kst()
    span = max(1, min(int(days), 90))
    source = entries()
    daily = [reconcile_checkin(end - timedelta(days=offset), rows=source) for offset in range(span)]
    mismatch_days = [row for row in daily if row["mismatch"]]
    return {
        "mode": points.storage_mode(),
        "enforcement": points.enforcement_mode(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "days": span,
        "daily": daily,
        "mismatch_days": len(mismatch_days),
        "mismatches": mismatch_days,
        "flagged_entries": len(flagged_entries(limit=200)),
        "blocked_accounts": len(account_statuses(status=points.ACCOUNT_BLOCKED)),
        "flagged_accounts": len(account_statuses(status=points.ACCOUNT_FLAGGED)),
        "ok": not mismatch_days,
    }


def _legacy_raw_row(entry_id: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    for raw in points.read_rows(points.MAX_POSTS):
        if str(raw.get("id")) != str(entry_id):
            continue
        payload = points.decode_row(raw)
        if payload.get("type") != "reward":
            return None
        return raw, payload
    return None


def review_entry(entry_id: int | str, decision: str, actor: str | None = None) -> dict[str, Any]:
    """보류(flagged) 항목을 승인(posted)하거나 취소(reversed)합니다."""
    normalized = str(decision or "").strip().lower()
    target_status = {
        "approve": points.ENTRY_POSTED,
        "approved": points.ENTRY_POSTED,
        "release": points.ENTRY_POSTED,
        "reject": points.ENTRY_REVERSED,
        "rejected": points.ENTRY_REVERSED,
        "reverse": points.ENTRY_REVERSED,
    }.get(normalized)
    if target_status is None:
        raise ReviewError("decision은 approve 또는 reject여야 합니다.")

    if points.storage_mode() == points.MODE_LEDGER:
        lookup_id: Any = int(entry_id) if str(entry_id).strip().isdigit() else entry_id
        try:
            found = (
                points.supabase.table(points.LEDGER_TABLE)
                .select("id,account_key,delta,status")
                .eq("id", lookup_id)
                .limit(1)
                .execute()
                .data
                or []
            )
        except Exception:  # noqa: BLE001
            found = []
        if not found:
            raise ReviewError("원장 항목을 찾을 수 없습니다.")
        row = found[0]
        if str(row.get("status") or "") != points.ENTRY_FLAGGED:
            raise ReviewError("보류(flagged) 상태인 항목만 검토할 수 있습니다.")
        update: dict[str, Any] = {"status": target_status}
        if points.ledger_features()["entry_status"]:
            update["reviewed_at"] = datetime.now(timezone.utc).isoformat()
            update["reviewed_by"] = actor or "admin"
        updated = (
            points.supabase.table(points.LEDGER_TABLE)
            .update(update)
            .eq("id", lookup_id)
            .eq("status", points.ENTRY_FLAGGED)
            .execute()
            .data
            or []
        )
        if not updated:
            raise ReviewError("이미 다른 관리자가 검토한 항목입니다.")
        account = points.account_from_key(str(row.get("account_key") or ""))
        return {
            "entry_id": entry_id,
            "entry_status": target_status,
            "account_key": account.key,
            "delta": int(row.get("delta") or 0),
            "balance": points.balance(account),
            "storage": "ledger",
        }

    located = _legacy_raw_row(str(entry_id))
    if located is None:
        raise ReviewError("레거시 보상 항목을 찾을 수 없습니다.")
    raw, payload = located
    if str(payload.get("status") or points.ENTRY_POSTED) != points.ENTRY_FLAGGED:
        raise ReviewError("보류(flagged) 상태인 항목만 검토할 수 있습니다.")
    payload["status"] = target_status
    if actor:
        payload["reviewed_by"] = actor
    payload["reviewed_at"] = datetime.now(timezone.utc).isoformat()
    content = points.encode_payload(
        {key: value for key, value in payload.items() if key not in {"id", "created_at", "source", "v"}}
    )
    updated = (
        points.supabase.table("chat_messages").update({"content": content}).eq("id", raw.get("id")).execute().data
        or []
    )
    if not updated:
        raise ReviewError("레거시 항목을 갱신하지 못했습니다.")
    nickname = str(payload.get("nickname") or "")
    account = points.resolve_account(nickname) if nickname else points.account_from_key("")
    return {
        "entry_id": entry_id,
        "entry_status": target_status,
        "account_key": account.key,
        "delta": int(payload.get("points") or 0),
        "balance": points.balance(account),
        "storage": "legacy",
    }


def flagged_entries(limit: int = 100) -> list[dict[str, Any]]:
    """검토가 필요한 지급 보류 항목."""
    bounded = max(1, min(int(limit), 500))
    return [
        {
            "entry_id": row.get("id"),
            "account_key": row.get("account_key"),
            "nickname": row.get("nickname"),
            "delta": int(row.get("delta") or 0),
            "action": row.get("action"),
            "game": row.get("game"),
            "wager": row.get("wager"),
            "payout": row.get("payout"),
            "reason": row.get("flag_reason") or row.get("reason"),
            "created_at": row.get("created_at"),
        }
        for row in entries()
        if str(row.get("status") or "") == points.ENTRY_FLAGGED
    ][:bounded]


def account_statuses(status: str | None = None) -> list[dict[str, Any]]:
    """계정 상태 목록(flag_count 포함). status로 필터할 수 있습니다."""
    wanted = str(status).strip() if status else None
    rows: list[dict[str, Any]] = []
    if points.storage_mode() == points.MODE_LEDGER and points.ledger_features()["account_status"]:
        try:
            response = (
                points.supabase.table(points.STATUS_TABLE)
                .select("account_key,status,flag_count,reason,updated_at")
                .order("updated_at", desc=True)
                .limit(500)
                .execute()
            )
            rows = [dict(row) for row in list(response.data or [])]
        except Exception:  # noqa: BLE001
            rows = []
    if not rows:
        rows = points.legacy_account_statuses()
    if wanted:
        rows = [row for row in rows if str(row.get("status") or "") == wanted]
    return rows


def set_account_status(
    account_key: str,
    status: str,
    reason: str | None = None,
    actor: str | None = None,
) -> dict[str, Any]:
    """계정 상태를 바꿉니다(차단 해제 포함)."""
    account = points.account_from_key(account_key)
    return points.set_account_status(account, status, reason, actor=actor)


__all__ = [
    "ReviewError",
    "account_statuses",
    "audit_report",
    "entries",
    "flagged_entries",
    "reconcile_checkin",
    "review_entry",
    "set_account_status",
]
