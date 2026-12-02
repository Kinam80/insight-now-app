"""포인트 원장(point ledger)과 잔액 계산.

기존 구현은 `chat_messages`의 최근 240개 메시지에서 보상(reward) 행을 다시
더해 잔액을 계산했습니다. 그래서 오래된 적립이 화면에서 사라지고, 게임 정산
기록도 같은 방식으로만 남았습니다.

새 구현은 `point_ledger` 테이블에 변동 내역을 한 줄씩 쌓고, 잔액은 그 합계로
계산합니다. 운영 중인 Render 배포가 깨지지 않도록 테이블이 아직 없는 환경
(마이그레이션 전)에서는 기존 `chat_messages` 방식으로 자동 대체합니다.

정산 중복·재굴림 방지
- `dedupe_key` 유니크 인덱스로 같은 정산/같은 상자 열기를 두 번 기록하지 않습니다.
- 계정별 advisory lock으로 잔액 검증과 기록을 한 트랜잭션에서 처리합니다.
  (`supabase_point_ledger.sql`의 `point_ledger_append` 함수)
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable

from app.database import supabase_admin as supabase

MAX_POSTS = 240
DAILY_POINT_CAP = 60

POINT_RULES: dict[str, tuple[int, str]] = {
    "community_post": (20, "투자 기록 작성"),
    "community_comment": (5, "건설적 대화 참여"),
    "live_message": (2, "실시간 라운지 참여"),
}

# 게임 정산 내역은 일일 적립 상한(커뮤니티 활동)과 분리해 계산합니다.
GAME_ACTIONS: frozenset[str] = frozenset({"slot_spin", "dropball", "runner"})

LEVELS: tuple[tuple[int, str, str], ...] = (
    (0, "새싹 개미", "🌱"),
    (60, "시장 관찰자", "🔎"),
    (180, "인사이트 메이커", "💡"),
    (420, "수익 인증러", "📈"),
    (900, "머니톡 마스터", "🏆"),
)

LEDGER_TABLE = "point_ledger"
LEDGER_BALANCE_TABLE = "point_balances"
LEDGER_APPEND_FUNCTION = "point_ledger_append"
LEDGER_LEADERBOARD_FUNCTION = "point_leaderboard"

MODE_LEDGER = "ledger"
MODE_LEGACY = "legacy"

_PROBE_RETRY_SECONDS = 60.0

_state_lock = threading.Lock()
_state: dict[str, Any] = {"mode": "unknown", "checked_at": 0.0, "next_probe_at": 0.0, "detail": None}


class InsufficientPoints(Exception):
    """잔액이 모자라 기록을 적용하지 못했습니다."""


class DuplicateEntry(Exception):
    """같은 dedupe_key로 이미 기록된 요청입니다."""


@dataclass(frozen=True)
class Account:
    """포인트 주인. 인증 계정은 `user:<uuid>`, 미인증 레거시는 `legacy:<nickname>`."""

    key: str
    nickname: str
    user_id: str | None = None
    email: str | None = None
    role: str = "free"

    @property
    def authenticated(self) -> bool:
        return bool(self.user_id) and self.key.startswith("user:")


@dataclass
class AppendOutcome:
    balance: int
    applied: bool = True
    extra: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# 공통 유틸 — 레거시 저장 형식(chat_messages JSON)
# ---------------------------------------------------------------------------


def level_for(points_value: int) -> dict[str, Any]:
    value = max(0, int(points_value))
    level_index = 0
    for index, (minimum, _, _) in enumerate(LEVELS):
        if value >= minimum:
            level_index = index
    minimum, title, badge = LEVELS[level_index]
    next_minimum = LEVELS[level_index + 1][0] if level_index + 1 < len(LEVELS) else None
    return {
        "level": level_index + 1,
        "title": title,
        "badge": badge,
        "points": value,
        "current_level_min": minimum,
        "next_level_points": next_minimum,
    }


def encode_payload(payload: dict[str, Any]) -> str:
    return json.dumps({"source": "insight_now_community", "v": 1, **payload}, ensure_ascii=False)


def decode_row(row: dict[str, Any]) -> dict[str, Any]:
    raw_content = str(row.get("content") or "")
    try:
        payload = json.loads(raw_content)
        if isinstance(payload, dict) and payload.get("source") == "insight_now_community":
            return {**payload, "id": str(row.get("id") or ""), "created_at": row.get("created_at")}
    except (TypeError, ValueError):
        pass
    return {
        "id": str(row.get("id") or ""),
        "type": "post",
        "kind": "lounge",
        "nickname": str(row.get("user_email") or "익명 개미"),
        "body": raw_content,
        "ticker": None,
        "performance": None,
        "created_at": row.get("created_at"),
    }


def read_rows(limit: int = MAX_POSTS) -> list[dict[str, Any]]:
    """최근 커뮤니티 저장 행(레거시 저장소)을 읽습니다."""
    response = (
        supabase.table("chat_messages")
        .select("id,user_email,content,created_at")
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return list(response.data or [])


def _parse_created_at(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _legacy_rewards(nickname: str) -> list[dict[str, Any]]:
    wanted = nickname.strip().lower()
    rows: list[dict[str, Any]] = []
    for item in read_rows(MAX_POSTS):
        row = decode_row(item)
        if row.get("type") != "reward":
            continue
        if str(row.get("nickname") or "").strip().lower() != wanted:
            continue
        rows.append(row)
    return rows


def legacy_balance(nickname: str) -> int:
    return sum(int(row.get("points") or 0) for row in _legacy_rewards(nickname))


def _legacy_earned_today(nickname: str, actions: Iterable[str] | None = None) -> int:
    today = datetime.now(timezone.utc).date()
    allowed = set(actions) if actions is not None else None
    total = 0
    for row in _legacy_rewards(nickname):
        if allowed is not None and str(row.get("action") or "") not in allowed:
            continue
        created = _parse_created_at(row.get("created_at"))
        if created is None or created.date() != today:
            continue
        total += max(0, int(row.get("points") or 0))
    return total


def _legacy_wager_used_today(nickname: str) -> int:
    today = datetime.now(timezone.utc).date()
    used = 0
    for row in _legacy_rewards(nickname):
        if str(row.get("action") or "") not in GAME_ACTIONS:
            continue
        created = _parse_created_at(row.get("created_at"))
        if created is None or created.date() != today:
            continue
        used += max(0, int(row.get("wager") or 0))
    return used


def _legacy_insert(account: Account, delta: int, action: str, **fields: Any) -> None:
    supabase.table("chat_messages").insert(
        {
            "user_email": account.nickname,
            "content": encode_payload(
                {"type": "reward", "nickname": account.nickname, "points": int(delta), "action": action, **fields}
            ),
        }
    ).execute()


# ---------------------------------------------------------------------------
# 저장 모드 확인
# ---------------------------------------------------------------------------


def storage_mode(force: bool = False) -> str:
    """`point_ledger` 테이블이 준비됐는지 확인합니다(실패 시 60초 뒤 재확인)."""
    now = time.monotonic()
    with _state_lock:
        mode = _state["mode"]
        if force:
            mode = "unknown"
        if mode in (MODE_LEDGER, MODE_LEGACY) and now < float(_state["next_probe_at"]):
            return mode

    detected = MODE_LEDGER
    detail: str | None = None
    try:
        supabase.table(LEDGER_TABLE).select("id").limit(1).execute()
    except Exception as exc:  # noqa: BLE001 - 어떤 클라이언트 오류든 레거시로 대체합니다.
        detected = MODE_LEGACY
        detail = f"{type(exc).__name__}: {exc}"[:200]

    with _state_lock:
        _state["mode"] = detected
        _state["checked_at"] = now
        _state["next_probe_at"] = now + _PROBE_RETRY_SECONDS
        _state["detail"] = detail
    return detected


def reset_storage_probe() -> None:
    """테스트·진단용: 저장 모드 캐시를 비웁니다."""
    with _state_lock:
        _state["mode"] = "unknown"
        _state["next_probe_at"] = 0.0


def storage_detail() -> dict[str, Any]:
    mode = storage_mode()
    with _state_lock:
        detail = _state.get("detail")
    return {"mode": mode, "ledger_table": LEDGER_TABLE, "fallback_reason": detail}


# ---------------------------------------------------------------------------
# 원장 조회
# ---------------------------------------------------------------------------


def _error_info(exc: Exception) -> tuple[str, str]:
    detail = exc.args[0] if exc.args else None
    if isinstance(detail, dict):
        return str(detail.get("code") or ""), str(detail.get("message") or "")
    return "", str(exc)


def _ledger_rows(account_key: str, columns: str = "delta") -> list[dict[str, Any]]:
    response = supabase.table(LEDGER_TABLE).select(columns).eq("account_key", account_key).execute()
    return list(response.data or [])


def _ledger_balance(account_key: str) -> int:
    try:
        response = (
            supabase.table(LEDGER_BALANCE_TABLE)
            .select("balance")
            .eq("account_key", account_key)
            .limit(1)
            .execute()
        )
        rows = list(response.data or [])
        if rows:
            return int(rows[0].get("balance") or 0)
        return 0
    except Exception:
        # 뷰가 아직 없는(부분 마이그레이션) 환경에서는 행 합계로 계산합니다.
        return sum(int(row.get("delta") or 0) for row in _ledger_rows(account_key))


def _has_ledger_entry(account: Account) -> bool:
    response = (
        supabase.table(LEDGER_TABLE).select("id").eq("account_key", account.key).limit(1).execute()
    )
    return bool(response.data)


def _import_legacy_balance(account: Account) -> None:
    """원장 도입 전에 쌓인 포인트를 한 번만 이월합니다."""
    dedupe_key = f"legacy_import:{account.user_id or account.nickname.lower()}"
    try:
        existing = (
            supabase.table(LEDGER_TABLE).select("id").eq("dedupe_key", dedupe_key).limit(1).execute()
        )
        if existing.data:
            return
        carried = legacy_balance(account.nickname)
        _ledger_append_raw(
            account,
            carried,
            "legacy_import",
            reason="원장 도입 전 포인트 이월",
            dedupe_key=dedupe_key,
            metadata={"legacy_balance": carried},
        )
    except Exception:  # noqa: BLE001 - 이월 실패가 잔액 조회를 막지 않도록 합니다.
        return


def balance(account: Account, *, allow_import: bool = True) -> int:
    """계정 잔액. 원장 도입 전 포인트는 첫 조회 때 한 번만 이월합니다.

    `allow_import=False`는 남의 프로필을 조회하는 공개 읽기에서 씁니다
    (읽기만으로 상대 계정에 원장 행을 쓰지 않도록).
    """
    if storage_mode() != MODE_LEDGER:
        return legacy_balance(account.nickname)
    try:
        total = _ledger_balance(account.key)
        if total:
            return total
        if _has_ledger_entry(account):
            # 원장에 기록이 있는데 합계가 0인 경우(적립 후 사용 등)입니다.
            return 0
        if allow_import and account.authenticated:
            _import_legacy_balance(account)
            return _ledger_balance(account.key)
        return legacy_balance(account.nickname)
    except Exception:  # noqa: BLE001
        return legacy_balance(account.nickname)


def profile(
    account: Account, current_balance: int | None = None, *, allow_import: bool = True
) -> dict[str, Any]:
    value = balance(account, allow_import=allow_import) if current_balance is None else int(current_balance)
    return {"nickname": account.nickname, **level_for(value)}


def earned_today(account: Account, actions: Iterable[str] | None = None) -> int:
    allowed = set(actions) if actions is not None else set(POINT_RULES)
    if storage_mode() == MODE_LEDGER:
        start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        try:
            rows = (
                supabase.table(LEDGER_TABLE)
                .select("delta,action,created_at")
                .eq("account_key", account.key)
                .gte("created_at", start.isoformat())
                .execute()
                .data
                or []
            )
            total = 0
            for row in rows:
                if str(row.get("action") or "") not in allowed:
                    continue
                delta = int(row.get("delta") or 0)
                if delta > 0:
                    total += delta
            return total
        except Exception:  # noqa: BLE001
            return _legacy_earned_today(account.nickname, allowed)
    return _legacy_earned_today(account.nickname, allowed)


def wager_used_today(account: Account) -> int:
    if storage_mode() == MODE_LEDGER:
        start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        try:
            rows = (
                supabase.table(LEDGER_TABLE)
                .select("wager,action,created_at")
                .eq("account_key", account.key)
                .gte("created_at", start.isoformat())
                .execute()
                .data
                or []
            )
            total = 0
            for row in rows:
                if str(row.get("action") or "") not in GAME_ACTIONS:
                    continue
                total += max(0, int(row.get("wager") or 0))
            return total
        except Exception:  # noqa: BLE001
            return _legacy_wager_used_today(account.nickname)
    return _legacy_wager_used_today(account.nickname)


def has_settlement(account: Account, session_id: str) -> bool:
    """러닝 배틀 세션이 이미 정산(폭탄/정산)됐는지 확인합니다."""
    if not session_id:
        return False
    dedupe_key = f"runner:{session_id}:settle"
    if storage_mode() == MODE_LEDGER:
        try:
            rows = (
                supabase.table(LEDGER_TABLE)
                .select("id")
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
    for row in _legacy_rewards(account.nickname):
        if row.get("session_id") == session_id and row.get("stage") in {"cashout", "bust"}:
            return True
    return False


def has_open_attempt(account: Account, session_id: str, box_index: int) -> bool:
    """같은 세션에서 같은 순번의 상자를 이미 열었는지 확인합니다(재굴림 차단)."""
    if not session_id:
        return False
    if storage_mode() == MODE_LEDGER:
        try:
            rows = (
                supabase.table(LEDGER_TABLE)
                .select("id")
                .eq("dedupe_key", f"runner:{session_id}:open:{box_index}")
                .limit(1)
                .execute()
                .data
                or []
            )
            if rows:
                return True
        except Exception:  # noqa: BLE001
            pass
    for row in _legacy_rewards(account.nickname):
        if row.get("session_id") != session_id or row.get("stage") != "open":
            continue
        if int(row.get("opened") or 0) == int(box_index):
            return True
    return False


# ---------------------------------------------------------------------------
# 원장 기록
# ---------------------------------------------------------------------------


def _ledger_append_raw(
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
) -> AppendOutcome:
    """RPC(원자적) 우선, 없으면 테이블 직접 insert로 기록합니다."""
    params = {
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
        response = supabase.rpc(LEDGER_APPEND_FUNCTION, params).execute()
        rows = list(response.data or [])
        row = rows[0] if rows else {}
        return AppendOutcome(
            balance=int(row.get("balance") or 0),
            applied=bool(row.get("applied", True)),
            extra={k: v for k, v in row.items() if k not in {"balance", "applied"}},
        )
    except Exception as exc:  # noqa: BLE001
        code, message = _error_info(exc)
        if "INSUFFICIENT_POINTS" in message:
            raise InsufficientPoints(message) from exc
        if code == "23505" or "duplicate key" in message.lower():
            raise DuplicateEntry(message) from exc
        # 함수가 아직 없는 환경(DDL만 적용)에서는 직접 insert로 대체합니다.
        return _ledger_insert_direct(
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


def _ledger_insert_direct(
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
) -> AppendOutcome:
    current = _ledger_balance(account.key)
    if min_balance is not None and current + int(delta) < int(min_balance):
        raise InsufficientPoints("INSUFFICIENT_POINTS")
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
        supabase.table(LEDGER_TABLE).insert(payload).execute()
    except Exception as exc:  # noqa: BLE001
        code, message = _error_info(exc)
        if code == "23505" or "duplicate key" in message.lower():
            raise DuplicateEntry(message) from exc
        raise
    return AppendOutcome(balance=_ledger_balance(account.key), applied=True)


def append_points(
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
) -> AppendOutcome:
    """포인트 변동 1건을 기록하고 기록 후 잔액을 돌려줍니다.

    `min_balance`를 주면 (현재 잔액 + delta)가 그 값보다 작을 때
    `InsufficientPoints`를 던집니다. `dedupe_key`가 이미 있으면
    `DuplicateEntry`를 던집니다(원장이 없는 환경에서는 False applied).
    """
    if storage_mode() == MODE_LEDGER:
        try:
            outcome = _ledger_append_raw(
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
        except (InsufficientPoints, DuplicateEntry):
            raise
        if not outcome.applied:
            # 이미 같은 dedupe_key로 기록된 요청입니다(재굴림·이중 정산 차단).
            raise DuplicateEntry(dedupe_key or action)
        return outcome

    # 레거시 대체 경로: 기존처럼 chat_messages에 보상 행을 남깁니다.
    if min_balance is not None and legacy_balance(account.nickname) + int(delta) < int(min_balance):
        raise InsufficientPoints("INSUFFICIENT_POINTS")
    if dedupe_key:
        if has_duplicate_legacy(account, dedupe_key):
            raise DuplicateEntry(dedupe_key)
    fields: dict[str, Any] = {}
    for name, value in (
        ("reason", reason),
        ("game", game),
        ("wager", wager),
        ("payout", payout),
        ("session_id", session_id),
        ("stage", stage),
        ("dedupe_key", dedupe_key),
    ):
        if value is not None:
            fields[name] = value
    if metadata:
        fields.update(metadata)
    _legacy_insert(account, delta, action, **fields)
    return AppendOutcome(balance=legacy_balance(account.nickname), applied=True)


def has_duplicate_legacy(account: Account, dedupe_key: str) -> bool:
    for row in _legacy_rewards(account.nickname):
        if row.get("dedupe_key") == dedupe_key:
            return True
    return False


def award_points(account: Account, action: str) -> dict[str, Any]:
    """커뮤니티 활동 보상을 일일 상한 안에서 지급합니다."""
    requested, reason = POINT_RULES[action]
    already = earned_today(account, POINT_RULES.keys())
    awarded = max(0, min(requested, DAILY_POINT_CAP - already))
    current = None
    if awarded:
        try:
            outcome = append_points(account, awarded, action, reason=reason)
            current = outcome.balance
        except (InsufficientPoints, DuplicateEntry):
            awarded = 0
    if current is None:
        current = balance(account)
    return {**profile(account, current), "awarded": awarded, "reason": reason}


def account_for_nickname(nickname: str) -> Account | None:
    """닉네임으로 인증 계정을 찾습니다(관리자 조정·프로필 조회용)."""
    clean = nickname.strip()
    if not clean:
        return None
    try:
        response = (
            supabase.table("users")
            .select("id,email,nickname,role")
            .eq("nickname", clean)
            .limit(1)
            .execute()
        )
        row = (response.data or [None])[0]
    except Exception:  # noqa: BLE001
        return None
    if not row or not row.get("id"):
        return None
    return Account(
        key=f"user:{row['id']}",
        nickname=str(row.get("nickname") or clean),
        user_id=str(row["id"]),
        email=row.get("email"),
        role=str(row.get("role") or "free"),
    )


def resolve_account(nickname: str) -> Account:
    """닉네임에 해당하는 계정이 있으면 그 계정, 없으면 레거시 별칭 계정."""
    clean = nickname.strip()
    found = account_for_nickname(clean)
    if found is not None:
        return found
    return Account(key=f"legacy:{clean.lower()}", nickname=clean)


def leaderboard(limit: int = 20) -> list[dict[str, Any]]:
    capped = min(max(int(limit), 1), 50)
    if storage_mode() == MODE_LEDGER:
        try:
            rows = supabase.rpc(LEDGER_LEADERBOARD_FUNCTION, {"p_limit": capped}).execute().data or []
            result = [
                {"nickname": str(row.get("nickname") or "익명 개미"), **level_for(max(0, int(row.get("points") or 0)))}
                for row in rows
            ]
            if result:
                return result
        except Exception:  # noqa: BLE001
            pass
    totals: dict[str, int] = {}
    for row in (decode_row(item) for item in read_rows(MAX_POSTS)):
        if row.get("type") != "reward":
            continue
        nickname = str(row.get("nickname") or "").strip()
        if not nickname:
            continue
        totals[nickname] = totals.get(nickname, 0) + int(row.get("points") or 0)
    board = [{"nickname": nickname, **level_for(points_value)} for nickname, points_value in totals.items()]
    board.sort(key=lambda item: int(item["points"]), reverse=True)
    return board[:capped]
