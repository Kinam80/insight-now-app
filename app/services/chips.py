"""게임 칩(chip) 원장 — 리워드 포인트와 완전히 분리된 소셜 카지노 재화.

2단계의 핵심은 **재화 분리**입니다.

- `point_ledger`(리워드 포인트): 출석·게시글·광고 시청 같은 앱테크 활동으로만
  적립되고, 기프티콘 교환에만 사용합니다.
- `chip_ledger`(게임 칩): 아케이드·블랙잭에서만 쓰는 놀이용 재화입니다.
  **칩은 어떤 경로로도 리워드 포인트나 기프티콘으로 바꿀 수 없습니다.**

이 모듈은 칩 잔액·기록·무료 지급만 담당합니다. 리워드 포인트 쪽 함수는
`app/services/points.py`에 그대로 있고, 이 모듈은 그쪽에 쓰기를 하지 않습니다.

저장 방식
- `supabase_phase2.sql`을 실행한 환경: `chip_ledger` 테이블 + `chip_ledger_append`
  함수(계정별 advisory lock, 잔액 검증, dedupe)를 사용합니다.
- 아직 SQL을 실행하지 않은 환경: 프로세스 메모리에 같은 규칙으로 기록합니다.
  앱은 어느 쪽이든 동일하게 동작하며, `/community/chips/health`가 모드를 알려 줍니다.

무료 칩
- 첫 방문 1회 500칩(시작 자금) — 게임을 한 번도 못 해 보는 일이 없도록.
- 매일(KST) 1회 200칩 — `POST /community/chips/daily`.
- 수익 인증 글 작성 시 하루 3회까지 30칩 보너스.
- 매일(KST) 1회 출석 칩 10칩 — `POST /api/chat/community/checkin`
  (2026-12-11 기태님 지시: 출석 보상을 리워드 포인트 → 게임 칩으로 변경).
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable

from app.database import supabase_admin as supabase
from app.services.points import Account, account_status_value, ACCOUNT_BLOCKED

CHIP_TABLE = "chip_ledger"
CHIP_BALANCE_TABLE = "chip_balances"
CHIP_APPEND_FUNCTION = "chip_ledger_append"

MODE_LEDGER = "ledger"
MODE_MEMORY = "memory"

KST = timezone(timedelta(hours=9))

STARTER_CHIPS = 500
DAILY_CLAIM_CHIPS = 200
BRAG_BONUS_CHIPS = 30
BRAG_BONUS_DAILY_LIMIT = 3

#: 출석 체크 보상(칩). 2026-12-11 이전에는 같은 숫자의 리워드 포인트(10P)였습니다.
CHECKIN_CHIPS = 10
CHECKIN_ACTION = "checkin"
CHECKIN_DEDUPE_PREFIX = "chip_checkin"

STARTER_DEDUPE_PREFIX = "chip_starter:v1"
DAILY_DEDUPE_PREFIX = "chip_daily"

_PROBE_RETRY_SECONDS = 60.0


class InsufficientChips(Exception):
    """칩 잔액이 모자라 기록을 적용하지 못했습니다."""


class DuplicateChipEntry(Exception):
    """같은 dedupe_key로 이미 기록된 요청입니다(이중 지급·재굴림 차단)."""


class ChipConversionNotAllowed(Exception):
    """칩을 리워드 포인트로 바꾸려는 요청입니다. 정책상 항상 거절합니다."""


@dataclass
class ChipOutcome:
    balance: int
    applied: bool = True
    entry_id: int | None = None


@dataclass
class _MemoryAccount:
    balance: int = 0
    entries: int = 0
    dedupe: set[str] = field(default_factory=set)
    rows: list[dict[str, Any]] = field(default_factory=list)


_state_lock = threading.Lock()
_probe: dict[str, Any] = {
    "mode": "unknown",
    "checked_at": 0.0,
    "next_probe_at": 0.0,
    "detail": None,
}
_memory_lock = threading.RLock()
_memory: dict[str, _MemoryAccount] = {}


# ---------------------------------------------------------------------------
# 저장 모드 확인
# ---------------------------------------------------------------------------


def storage_mode(force: bool = False) -> str:
    """`chip_ledger` 테이블이 준비됐는지 확인합니다(실패 시 60초 뒤 재확인)."""
    now = time.monotonic()
    with _state_lock:
        mode = _probe["mode"]
        if force:
            mode = "unknown"
        if mode in (MODE_LEDGER, MODE_MEMORY) and now < float(_probe["next_probe_at"]):
            return str(mode)

    detected = MODE_LEDGER
    detail: str | None = None
    try:
        supabase.table(CHIP_TABLE).select("id").limit(1).execute()
    except Exception as exc:  # noqa: BLE001 - 어떤 클라이언트 오류든 메모리로 대체합니다.
        detected = MODE_MEMORY
        detail = f"{type(exc).__name__}: {exc}"[:200]

    with _state_lock:
        _probe["mode"] = detected
        _probe["checked_at"] = now
        _probe["next_probe_at"] = now + _PROBE_RETRY_SECONDS
        _probe["detail"] = detail
    return detected


def reset_runtime_state() -> None:
    """테스트·진단용: 저장 모드 캐시와 메모리 칩 상태를 비웁니다."""
    with _state_lock:
        _probe["mode"] = "unknown"
        _probe["next_probe_at"] = 0.0
        _probe["detail"] = None
    with _memory_lock:
        _memory.clear()


def storage_detail() -> dict[str, Any]:
    mode = storage_mode()
    with _state_lock:
        detail = _probe.get("detail")
    return {
        "mode": mode,
        "chip_table": CHIP_TABLE,
        "fallback_reason": detail,
        "starter_chips": STARTER_CHIPS,
        "daily_claim_chips": DAILY_CLAIM_CHIPS,
        "brag_bonus_chips": BRAG_BONUS_CHIPS,
        "brag_bonus_daily_limit": BRAG_BONUS_DAILY_LIMIT,
        "convertible_to_reward_points": False,
        "convertible_to_gift_cards": False,
    }


def _error_info(exc: Exception) -> tuple[str, str]:
    detail = exc.args[0] if exc.args else None
    if isinstance(detail, dict):
        return str(detail.get("code") or ""), str(detail.get("message") or "")
    return "", str(exc)


# ---------------------------------------------------------------------------
# 잔액
# ---------------------------------------------------------------------------


def _mem(account_key: str) -> _MemoryAccount:
    with _memory_lock:
        return _memory.setdefault(account_key, _MemoryAccount())


def _today_kst() -> date:
    return datetime.now(KST).date()


def _kst_day_start_utc(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time(), tzinfo=KST).astimezone(timezone.utc)


def _parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _ledger_rows(account_key: str, columns: str = "delta") -> list[dict[str, Any]]:
    response = supabase.table(CHIP_TABLE).select(columns).eq("account_key", account_key).execute()
    return list(response.data or [])


def _ledger_balance(account_key: str) -> int:
    try:
        response = (
            supabase.table(CHIP_BALANCE_TABLE)
            .select("balance")
            .eq("account_key", account_key)
            .limit(1)
            .execute()
        )
        rows = list(response.data or [])
        if rows:
            return int(rows[0].get("balance") or 0)
        return 0
    except Exception:  # noqa: BLE001 - 뷰가 없는(부분 마이그레이션) 환경
        return sum(int(row.get("delta") or 0) for row in _ledger_rows(account_key))


def _read_balance(account: Account) -> int:
    if storage_mode() == MODE_LEDGER:
        try:
            return _ledger_balance(account.key)
        except Exception:  # noqa: BLE001
            return _mem(account.key).balance
    return _mem(account.key).balance


def balance(account: Account) -> int:
    """칩 잔액. 첫 조회 때 시작 칩(500)을 한 번만 지급합니다."""
    ensure_starter(account)
    return _read_balance(account)


def ensure_starter(account: Account) -> bool:
    """시작 칩을 아직 받지 않았으면 지급합니다. 지급했으면 True."""
    if account_status_value(account) == ACCOUNT_BLOCKED:
        return False
    dedupe_key = f"{STARTER_DEDUPE_PREFIX}:{account.key}"
    if has_dedupe(account, dedupe_key):
        return False
    try:
        append(
            account,
            STARTER_CHIPS,
            "chip_starter",
            reason="게임 칩 시작 자금",
            dedupe_key=dedupe_key,
            metadata={"grant": "starter", "version": 1},
        )
        return True
    except DuplicateChipEntry:
        return False


def starter_granted(account: Account) -> bool:
    return has_dedupe(account, f"{STARTER_DEDUPE_PREFIX}:{account.key}")


# ---------------------------------------------------------------------------
# 조회 도우미
# ---------------------------------------------------------------------------


def has_dedupe(account: Account, dedupe_key: str) -> bool:
    """같은 dedupe_key 기록이 이미 있는지 확인합니다."""
    if not dedupe_key:
        return False
    if storage_mode() == MODE_LEDGER:
        try:
            rows = (
                supabase.table(CHIP_TABLE)
                .select("id")
                .eq("account_key", account.key)
                .eq("dedupe_key", dedupe_key)
                .limit(1)
                .execute()
                .data
                or []
            )
            if rows:
                return True
        except Exception:  # noqa: BLE001
            pass
    return dedupe_key in _mem(account.key).dedupe


def entry_by_dedupe(account: Account, dedupe_key: str) -> dict[str, Any] | None:
    """dedupe_key로 남긴 원장 기록 1건을 돌려줍니다(없으면 None).

    스테이지 승리 보상 2배처럼 "그때 얼마를 돌려받았는지"를 원장에서 다시 읽어야
    하는 요청에 씁니다. 원장은 서버가 재시작돼도 남으므로, 승리 기록이 메모리에만
    있던 경우에도 지급액을 정확히 복원할 수 있습니다.
    """
    key = str(dedupe_key or "")
    if not key:
        return None
    if storage_mode() == MODE_LEDGER:
        try:
            rows = (
                supabase.table(CHIP_TABLE)
                .select("id,delta,action,dedupe_key,metadata,session_id,stage,created_at")
                .eq("account_key", account.key)
                .eq("dedupe_key", key)
                .limit(1)
                .execute()
                .data
                or []
            )
            if rows:
                return dict(rows[0])
        except Exception:  # noqa: BLE001 - 일시 오류는 메모리 기록으로 보완
            pass
    for row in reversed(_mem(account.key).rows):
        if str(row.get("dedupe_key") or "") == key:
            return dict(row)
    return None


def wager_used_today(account: Account) -> int:
    """오늘(KST) 게임에 건 칩 합계입니다."""
    start = _kst_day_start_utc(_today_kst())
    total = 0
    if storage_mode() == MODE_LEDGER:
        try:
            rows = (
                supabase.table(CHIP_TABLE)
                .select("wager,created_at")
                .eq("account_key", account.key)
                .gte("created_at", start.isoformat())
                .execute()
                .data
                or []
            )
            for row in rows:
                total += max(0, int(row.get("wager") or 0))
            return total
        except Exception:  # noqa: BLE001
            pass
    for row in _mem(account.key).rows:
        created = _parse_time(row.get("created_at"))
        if created is None or created < start:
            continue
        total += max(0, int(row.get("wager") or 0))
    return total


def action_events(
    account: Account,
    actions: Iterable[str],
    *,
    since: datetime | None = None,
    limit: int = 400,
) -> list[dict[str, Any]]:
    """특정 action으로 남긴 칩 원장 기록을 최신순으로 돌려줍니다.

    아레나 도전권처럼 **칩 변동이 없는 표식(delta 0)** 도 이 원장에 남깁니다.
    잔액은 delta 합으로만 계산하므로 delta 0 기록은 칩 경제에 영향을 주지 않으면서
    서버 재시작 후에도 남는 감사 기록이 됩니다.
    """
    wanted = sorted({str(action) for action in actions if action})
    if not wanted:
        return []
    if storage_mode() == MODE_LEDGER:
        try:
            query = (
                supabase.table(CHIP_TABLE)
                .select("action,created_at,metadata,session_id")
                .eq("account_key", account.key)
                .in_("action", wanted)
            )
            if since is not None:
                query = query.gte("created_at", since.isoformat())
            rows = query.order("created_at", desc=True).limit(int(limit)).execute().data or []
            return [dict(row) for row in rows]
        except Exception as exc:  # noqa: BLE001 - 일시 오류는 메모리 기록으로 보완
            print(f"WARNING: chip action_events 조회 실패({','.join(wanted)}): {type(exc).__name__}: {exc}")
    rows = []
    for row in _mem(account.key).rows:
        if row.get("action") not in wanted:
            continue
        created = _parse_time(row.get("created_at"))
        if since is not None and (created is None or created < since):
            continue
        rows.append(dict(row))
    rows.sort(key=lambda row: str(row.get("created_at") or ""), reverse=True)
    return rows[: int(limit)]


def daily_status(account: Account) -> dict[str, Any]:
    dedupe_key = f"{DAILY_DEDUPE_PREFIX}:{account.key}:{_today_kst().isoformat()}"
    claimed = has_dedupe(account, dedupe_key)
    return {
        "date": _today_kst().isoformat(),
        "timezone": "Asia/Seoul",
        "amount": DAILY_CLAIM_CHIPS,
        "claimed": claimed,
        "available": not claimed,
    }


def claim_daily(account: Account) -> dict[str, Any]:
    """매일 1회 무료 칩을 받습니다(이미 받았으면 DuplicateChipEntry)."""
    ensure_starter(account)
    day = _today_kst()
    dedupe_key = f"{DAILY_DEDUPE_PREFIX}:{account.key}:{day.isoformat()}"
    outcome = append(
        account,
        DAILY_CLAIM_CHIPS,
        "chip_daily",
        reason="일일 무료 게임 칩",
        dedupe_key=dedupe_key,
        metadata={"claim_date": day.isoformat(), "timezone": "Asia/Seoul"},
    )
    return {
        "date": day.isoformat(),
        "timezone": "Asia/Seoul",
        "awarded": DAILY_CLAIM_CHIPS,
        "balance": outcome.balance,
        "claim": daily_status(account),
    }


def _kst_date(value: Any) -> date | None:
    parsed = _parse_time(value)
    return None if parsed is None else parsed.astimezone(KST).date()


def _checkin_rows(account: Account, target: date) -> list[dict[str, Any]]:
    if storage_mode() == MODE_LEDGER:
        try:
            rows = _ledger_rows(account.key, "id,delta,action,dedupe_key,created_at")
        except Exception:  # noqa: BLE001
            rows = []
    else:
        rows = list(_mem(account.key).rows)
    return [
        row
        for row in rows
        if str(row.get("action") or "") == CHECKIN_ACTION
        and _kst_date(row.get("created_at")) == target
    ]


def checkin_status(account: Account, day: date | None = None) -> dict[str, Any]:
    """해당 KST 날짜의 출석 상태를 돌려줍니다(칩 기준)."""
    target = day or _today_kst()
    rows = _checkin_rows(account, target)
    return {
        "date": target.isoformat(),
        "timezone": "Asia/Seoul",
        "currency": "chips",
        "chips_per_checkin": CHECKIN_CHIPS,
        "checked_in": bool(rows),
        "entries": len(rows),
        "chips": sum(int(row.get("delta") or 0) for row in rows),
    }


def checkin(account: Account, day: date | None = None) -> dict[str, Any]:
    """KST 하루 1회 출석 칩을 지급합니다(이미 받았으면 DuplicateChipEntry).

    리워드 포인트가 아니라 **게임 칩**을 줍니다. 칩 원장을 그대로 쓰므로
    DB 스키마를 바꾸지 않고, dedupe_key가 하루 두 번 지급을 막습니다.
    """
    ensure_starter(account)
    target = day or _today_kst()
    outcome = append(
        account,
        CHECKIN_CHIPS,
        CHECKIN_ACTION,
        reason="일일 출석 체크",
        dedupe_key=f"{CHECKIN_DEDUPE_PREFIX}:{account.key}:{target.isoformat()}",
        metadata={"checkin_date": target.isoformat(), "timezone": "Asia/Seoul"},
    )
    return {
        "date": target.isoformat(),
        "timezone": "Asia/Seoul",
        "currency": "chips",
        "awarded": CHECKIN_CHIPS,
        "balance": outcome.balance,
        "entry_id": outcome.entry_id,
        "held": False,
        "checkin": checkin_status(account, target),
    }


def brag_bonus(account: Account, post_id: str) -> int:
    """수익 인증 글 보너스 칩. 하루 3회까지, 글 id 기준 1회."""
    if not post_id:
        return 0
    start = _kst_day_start_utc(_today_kst())
    used = 0
    if storage_mode() == MODE_LEDGER:
        try:
            rows = (
                supabase.table(CHIP_TABLE)
                .select("action,created_at")
                .eq("account_key", account.key)
                .eq("action", "chip_brag_bonus")
                .gte("created_at", start.isoformat())
                .execute()
                .data
                or []
            )
            used = len(rows)
        except Exception:  # noqa: BLE001
            used = 0
    if not used:
        for row in _mem(account.key).rows:
            if row.get("action") != "chip_brag_bonus":
                continue
            created = _parse_time(row.get("created_at"))
            if created is not None and created >= start:
                used += 1
    if used >= BRAG_BONUS_DAILY_LIMIT:
        return 0
    try:
        append(
            account,
            BRAG_BONUS_CHIPS,
            "chip_brag_bonus",
            reason="수익 인증 글 보너스 칩",
            dedupe_key=f"brag:{post_id}",
            metadata={"post_id": post_id, "daily_limit": BRAG_BONUS_DAILY_LIMIT},
        )
    except DuplicateChipEntry:
        return 0
    return BRAG_BONUS_CHIPS


# ---------------------------------------------------------------------------
# 기록
# ---------------------------------------------------------------------------


def append(
    account: Account,
    delta: int,
    action: str,
    *,
    reason: str | None = None,
    game: str | None = None,
    wager: int | None = None,
    payout: int | None = None,
    session_id: str | None = None,
    stage: str | None = None,
    dedupe_key: str | None = None,
    min_balance: int | None = None,
    metadata: dict[str, Any] | None = None,
) -> ChipOutcome:
    """칩 변동 1건을 기록하고 기록 후 잔액을 돌려줍니다.

    `min_balance`를 주면 (현재 잔액 + delta)가 그 값보다 작을 때
    `InsufficientChips`, 같은 `dedupe_key`가 이미 있으면
    `DuplicateChipEntry`를 던집니다.
    """
    if storage_mode() == MODE_LEDGER:
        return _append_ledger(
            account,
            delta,
            action,
            reason=reason,
            game=game,
            wager=wager,
            payout=payout,
            session_id=session_id,
            stage=stage,
            dedupe_key=dedupe_key,
            min_balance=min_balance,
            metadata=metadata,
        )
    return _append_memory(
        account,
        delta,
        action,
        reason=reason,
        game=game,
        wager=wager,
        payout=payout,
        session_id=session_id,
        stage=stage,
        dedupe_key=dedupe_key,
        min_balance=min_balance,
        metadata=metadata,
    )


def _append_ledger(
    account: Account,
    delta: int,
    action: str,
    *,
    reason: str | None,
    game: str | None,
    wager: int | None,
    payout: int | None,
    session_id: str | None,
    stage: str | None,
    dedupe_key: str | None,
    min_balance: int | None,
    metadata: dict[str, Any] | None,
) -> ChipOutcome:
    params: dict[str, Any] = {
        "p_account_key": account.key,
        "p_nickname": account.nickname,
        "p_delta": int(delta),
        "p_action": action,
        "p_reason": reason,
        "p_game": game,
        "p_wager": None if wager is None else int(wager),
        "p_payout": None if payout is None else int(payout),
        "p_session_id": session_id,
        "p_stage": stage,
        "p_dedupe_key": dedupe_key,
        "p_min_balance": None if min_balance is None else int(min_balance),
        "p_metadata": metadata or {},
    }
    try:
        response = supabase.rpc(CHIP_APPEND_FUNCTION, params).execute()
        rows = list(response.data or [])
        row = rows[0] if rows else {}
        if not bool(row.get("applied", True)):
            raise DuplicateChipEntry(dedupe_key or action)
        return ChipOutcome(
            balance=int(row.get("balance") or 0),
            applied=True,
            entry_id=row.get("entry_id"),
        )
    except (DuplicateChipEntry, InsufficientChips):
        raise
    except Exception as exc:  # noqa: BLE001
        code, message = _error_info(exc)
        if "INSUFFICIENT_CHIPS" in message:
            raise InsufficientChips(message) from exc
        if code == "23505" or "duplicate key" in message.lower():
            raise DuplicateChipEntry(message) from exc
        # DDL만 적용되어 RPC 함수가 아직 없는 환경에서만 직접 insert로 대체합니다.
        # (네트워크·일시 장애를 메모리로 숨기면 원장이 둘로 쪼개질 수 있어, 그 외
        #  오류는 그대로 올려 보냅니다.)
        if code == "PGRST202" or "could not find the function" in message.lower():
            return _insert_direct(
                account,
                delta,
                action,
                reason=reason,
                game=game,
                wager=wager,
                payout=payout,
                session_id=session_id,
                stage=stage,
                dedupe_key=dedupe_key,
                min_balance=min_balance,
                metadata=metadata,
            )
        raise


def _insert_direct(
    account: Account,
    delta: int,
    action: str,
    *,
    reason: str | None,
    game: str | None,
    wager: int | None,
    payout: int | None,
    session_id: str | None,
    stage: str | None,
    dedupe_key: str | None,
    min_balance: int | None,
    metadata: dict[str, Any] | None,
) -> ChipOutcome:
    current = _ledger_balance(account.key)
    if min_balance is not None and current + int(delta) < int(min_balance):
        raise InsufficientChips("INSUFFICIENT_CHIPS")
    if dedupe_key:
        rows = (
            supabase.table(CHIP_TABLE)
            .select("id")
            .eq("account_key", account.key)
            .eq("dedupe_key", dedupe_key)
            .limit(1)
            .execute()
            .data
            or []
        )
        if rows:
            raise DuplicateChipEntry(dedupe_key)
    payload = {
        "account_key": account.key,
        "nickname": account.nickname,
        "delta": int(delta),
        "action": action,
        "reason": reason,
        "game": game,
        "wager": wager,
        "payout": payout,
        "session_id": session_id,
        "stage": stage,
        "dedupe_key": dedupe_key,
        "metadata": metadata or {},
    }
    try:
        response = supabase.table(CHIP_TABLE).insert(payload).execute()
    except Exception as exc:  # noqa: BLE001
        code, message = _error_info(exc)
        if code == "23505" or "duplicate key" in message.lower():
            raise DuplicateChipEntry(message) from exc
        raise
    rows = list(getattr(response, "data", None) or [])
    return ChipOutcome(
        balance=_ledger_balance(account.key),
        applied=True,
        entry_id=rows[0].get("id") if rows else None,
    )


def _append_memory(
    account: Account,
    delta: int,
    action: str,
    *,
    reason: str | None,
    game: str | None,
    wager: int | None,
    payout: int | None,
    session_id: str | None,
    stage: str | None,
    dedupe_key: str | None,
    min_balance: int | None,
    metadata: dict[str, Any] | None,
) -> ChipOutcome:
    with _memory_lock:
        entry = _memory.setdefault(account.key, _MemoryAccount())
        if dedupe_key and dedupe_key in entry.dedupe:
            raise DuplicateChipEntry(dedupe_key)
        if min_balance is not None and entry.balance + int(delta) < int(min_balance):
            raise InsufficientChips("INSUFFICIENT_CHIPS")
        entry.balance += int(delta)
        entry.entries += 1
        if dedupe_key:
            entry.dedupe.add(dedupe_key)
        entry.rows.append(
            {
                "id": entry.entries,
                "account_key": account.key,
                "nickname": account.nickname,
                "delta": int(delta),
                "action": action,
                "reason": reason,
                "game": game,
                "wager": wager,
                "payout": payout,
                "session_id": session_id,
                "stage": stage,
                "dedupe_key": dedupe_key,
                "metadata": metadata or {},
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        if len(entry.rows) > 500:
            entry.rows = entry.rows[-500:]
        return ChipOutcome(balance=entry.balance, applied=True, entry_id=entry.entries)


# ---------------------------------------------------------------------------
# 정책: 칩 → 리워드 포인트 전환 금지
# ---------------------------------------------------------------------------


def convert_to_reward_points(*_: Any, **__: Any) -> None:
    """칩을 리워드 포인트로 바꾸는 기능은 존재하지 않습니다(정책 고정).

    라우터·관리자 도구가 실수로 호출하더라도 항상 실패하도록 명시해 둡니다.
    """
    raise ChipConversionNotAllowed("게임 칩은 리워드 포인트로 환전할 수 없습니다.")
