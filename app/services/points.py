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

v2(검증·모니터링)에서 추가된 것
- 이벤트별 쿨타임(`EVENT_COOLDOWNS`): 같은 이벤트의 연속 지급을 거절합니다.
- 일일 출석(`checkin`): KST 기준 하루 1회, 10P. 출석 수와 지급 총합은
  `app/services/ledger_audit.py`가 대조합니다.
- 이상 적립 상한: 일일/한 건/게임 지급 상한을 넘으면 `flagged`(지급 보류)로
  기록하고 잔액에서 제외합니다. 극단값은 계정을 `blocked`로 차단합니다.
- `blocked` 계정은 적립·사용이 모두 거절됩니다(`AccountBlocked` → HTTP 403).

원장이 아직 없는(레거시) 환경에서도 위 기능은 메모리 상태와 chat_messages
보상 행으로 최소한 동작하며, 앱은 예전과 같이 깨지지 않습니다.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import date, datetime, time as dt_time, timedelta, timezone
from typing import Any, Iterable

from app.database import supabase_admin as supabase

logger = logging.getLogger(__name__)

MAX_POSTS = 240
DAILY_POINT_CAP = 60

POINT_RULES: dict[str, tuple[int, str]] = {
    "community_post": (20, "투자 기록 작성"),
    "community_comment": (5, "건설적 대화 참여"),
    "live_message": (2, "실시간 라운지 참여"),
}

# 게임 정산 내역은 일일 적립 상한(커뮤니티 활동)과 분리해 계산합니다.
GAME_ACTIONS: frozenset[str] = frozenset({"slot_spin", "dropball", "runner"})

# ---------------------------------------------------------------------------
# v2 보안·이상 징후 정책
# ---------------------------------------------------------------------------
CHECKIN_ACTION = "checkin"
CHECKIN_POINTS = 10
KST = timezone(timedelta(hours=9))

ENTRY_POSTED = "posted"
ENTRY_FLAGGED = "flagged"
ENTRY_REVERSED = "reversed"
ENTRY_STATUSES = frozenset({ENTRY_POSTED, ENTRY_FLAGGED, ENTRY_REVERSED})

ACCOUNT_ACTIVE = "active"
ACCOUNT_FLAGGED = "flagged"
ACCOUNT_BLOCKED = "blocked"
ACCOUNT_STATUSES = frozenset({ACCOUNT_ACTIVE, ACCOUNT_FLAGGED, ACCOUNT_BLOCKED})

# 이벤트별 쿨타임(초). 등록되지 않은 이벤트는 쿨타임 없음.
# - live_message: 라우터의 12초 제한과 같은 값(여러 인스턴스에서도 적용)
# - checkin: KST 자정까지 동적으로 계산합니다(아래 _seconds_until_kst_midnight).
#   고정 86400초를 쓰면 출석 시간이 매일 24시간씩 밀려나므로 날짜 경계를 씁니다.
# - 게임/게시글은 베팅·일일 상한으로 관리하므로 기본 쿨타임을 두지 않습니다.
EVENT_COOLDOWNS: dict[str, int] = {
    "live_message": 12,
    # 보상형 광고: 광고 1편 시청 후 최소 30초를 두어 연타 적립을 막습니다.
    # (광고 SDK 콜백은 네트워크 지연으로 여러 번 올 수 있습니다.)
    "rewarded_ad": 30,
}

# 이벤트별 일일 적립 상한(KST, posted 행만 합산).
DAILY_EARN_CAPS: dict[str, int] = {
    CHECKIN_ACTION: CHECKIN_POINTS,
    "community_post": DAILY_POINT_CAP,
    "community_comment": DAILY_POINT_CAP,
    "live_message": 40,
    # 보상형 광고: 5P × 하루 5회 = 25P 상한
    "rewarded_ad": 25,
}

# 한 건 적립 상한. 넘으면 지급 보류(flagged).
MAX_SINGLE_AWARD = 1_000
# 이 금액을 넘는 적립은 이상 계정으로 보고 즉시 차단(blocked).
HARD_ANOMALY_AWARD = 10_000

# 레거시(포인트 게임 시절) 지급 상한의 기준 베팅액.
#
# 현재 게임 정산은 게임 칩 원장(`app/services/chips.py`)이 맡고 있어 게임 칩에는
# 지급 상한이 없습니다(보유 칩 전액·올인 정산 포함). 이 값은 리워드 포인트 원장에
# 남아 있는 옛 게임 적립 경로의 이상 적립 탐지용 기준일 뿐입니다.
# 상한 = 기준 베팅액 × 최대 배율이며, `test_ledger_security.py`가 arcade_engine의
# 실제 배율과 일치하는지 검증합니다.
LEGACY_GAME_REFERENCE_WAGER = 20
GAME_MAX_PAYOUTS: dict[str, int] = {
    "slot_spin": LEGACY_GAME_REFERENCE_WAGER * 12,   # 20P × 12배
    "dropball": LEGACY_GAME_REFERENCE_WAGER * 12,    # 20P × 12배
    "runner": int(LEGACY_GAME_REFERENCE_WAGER * 5.8),  # 20P × 5.8배
}

# 이상 적립으로 판정되어 지급을 보류하는 사유 코드(사람이 읽는 설명은 router/CLI).
HOLD_REASONS: dict[str, str] = {
    "account_flagged": "검토 중인 계정의 적립이라 보류했습니다.",
    "daily_earn_limit": "일일 적립 상한을 넘어 보류했습니다.",
    "single_award_limit": "한 건 적립 상한을 넘어 보류했습니다.",
    "payout_limit": "게임 지급 상한을 넘어 보류했습니다.",
    "hard_award_limit": "비정상적으로 큰 적립이라 계정을 차단했습니다.",
}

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
LEDGER_REVIEW_FUNCTION = "point_ledger_review"
STATUS_TABLE = "user_point_status"

MODE_LEDGER = "ledger"
MODE_LEGACY = "legacy"

_PROBE_RETRY_SECONDS = 60.0

_state_lock = threading.Lock()
_state: dict[str, Any] = {"mode": "unknown", "checked_at": 0.0, "next_probe_at": 0.0, "detail": None}


class InsufficientPoints(Exception):
    """잔액이 모자라 기록을 적용하지 못했습니다."""


class DuplicateEntry(Exception):
    """같은 dedupe_key로 이미 기록된 요청입니다."""


class CooldownActive(Exception):
    """같은 이벤트를 쿨타임 안에 다시 요청했습니다."""


class AccountBlocked(Exception):
    """차단(blocked)된 계정이라 적립·사용을 진행할 수 없습니다."""


class AlreadyCheckedIn(Exception):
    """오늘(KST) 이미 출석했습니다."""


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
    status: str = ENTRY_POSTED
    status_reason: str | None = None
    entry_id: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def held(self) -> bool:
        """보류(flagged)되어 잔액에 반영되지 않은 기록인지."""
        return self.status == ENTRY_FLAGGED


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


def _legacy_row_counts(row: dict[str, Any]) -> bool:
    """보류(flagged)·취소(reversed) 표시가 없는 레거시 보상 행인지."""
    return str(row.get("status") or ENTRY_POSTED) == ENTRY_POSTED


def legacy_balance(nickname: str) -> int:
    return sum(
        int(row.get("points") or 0) for row in _legacy_rewards(nickname) if _legacy_row_counts(row)
    )


def _legacy_earned_today(nickname: str, actions: Iterable[str] | None = None) -> int:
    today = _kst_today()
    allowed = set(actions) if actions is not None else None
    total = 0
    for row in _legacy_rewards(nickname):
        if not _legacy_row_counts(row):
            continue
        if allowed is not None and str(row.get("action") or "") not in allowed:
            continue
        if _to_kst_date(row.get("created_at")) != today:
            continue
        total += max(0, int(row.get("points") or 0))
    return total


def _legacy_wager_used_today(nickname: str) -> int:
    today = datetime.now(timezone.utc).date()
    used = 0
    for row in _legacy_rewards(nickname):
        if not _legacy_row_counts(row):
            continue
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
    """테스트·진단용: 저장 모드·스키마 캐시를 비웁니다."""
    with _state_lock:
        _state["mode"] = "unknown"
        _state["next_probe_at"] = 0.0
    with _FEATURES_LOCK:
        _features_state["value"] = None
        _features_state["checked_at"] = 0.0


def reset_runtime_state() -> None:
    """테스트·진단용: 저장 모드 캐시와 레거시 메모리 상태를 모두 비웁니다."""
    reset_storage_probe()
    with _LEGACY_STATUS_LOCK:
        _legacy_status.clear()


def storage_detail() -> dict[str, Any]:
    mode = storage_mode()
    with _state_lock:
        detail = _state.get("detail")
    return {
        "mode": mode,
        "ledger_table": LEDGER_TABLE,
        "fallback_reason": detail,
        **security_overview(),
    }


# ---------------------------------------------------------------------------
# 원장 스키마 v2(status·user_point_status) 지원 여부
# ---------------------------------------------------------------------------
_FEATURES_LOCK = threading.Lock()
_features_state: dict[str, Any] = {"checked_at": 0.0, "value": None}
_LEGACY_STATUS_LOCK = threading.Lock()
_legacy_status: dict[str, dict[str, Any]] = {}


def ledger_features(force: bool = False) -> dict[str, bool]:
    """v2 컬럼/테이블이 준비됐는지 확인합니다.

    v1 SQL만 적용된 운영 환경에서는 False가 되고, 앱은 예전처럼 동작합니다
    (새 SQL을 실행하면 자동으로 켜집니다 — 재배포 불필요).
    """
    if storage_mode() != MODE_LEDGER:
        return {"entry_status": False, "account_status": False, "review": False}
    now = time.monotonic()
    with _FEATURES_LOCK:
        cached = _features_state.get("value")
        if cached is not None and not force and now < float(_features_state["checked_at"]) + _PROBE_RETRY_SECONDS:
            return dict(cached)

    value = {"entry_status": False, "account_status": False, "review": False}
    try:
        supabase.table(LEDGER_TABLE).select("status").limit(1).execute()
        value["entry_status"] = True
    except Exception:  # noqa: BLE001 - v1 스키마(컬럼 없음)
        pass
    try:
        supabase.table(STATUS_TABLE).select("account_key").limit(1).execute()
        value["account_status"] = True
    except Exception:  # noqa: BLE001 - v1 스키마(테이블 없음)
        pass
    value["review"] = value["entry_status"]

    with _FEATURES_LOCK:
        _features_state["value"] = dict(value)
        _features_state["checked_at"] = now
    return value


def enforcement_mode() -> str:
    """이상 징후 규칙이 어디에 저장되는지 알려줍니다(health/감사용)."""
    if storage_mode() != MODE_LEDGER:
        return "memory"
    return "ledger" if ledger_features()["entry_status"] else "disabled"


def security_overview() -> dict[str, Any]:
    features = ledger_features()
    return {
        "ledger_schema": "v2" if features["entry_status"] else ("v1" if storage_mode() == MODE_LEDGER else None),
        "anomaly_rules": bool(features["entry_status"]),
        "account_status": bool(features["account_status"]),
        "enforcement": enforcement_mode(),
        "checkin": {
            "action": CHECKIN_ACTION,
            "points": CHECKIN_POINTS,
            "cooldown": "until_kst_midnight",
            "timezone": "Asia/Seoul",
        },
        "event_cooldowns": dict(EVENT_COOLDOWNS),
        "daily_earn_caps": dict(DAILY_EARN_CAPS),
        "max_single_award": MAX_SINGLE_AWARD,
        "hard_anomaly_award": HARD_ANOMALY_AWARD,
        "game_max_payouts": dict(GAME_MAX_PAYOUTS),
    }


# ---------------------------------------------------------------------------
# 계정 상태(active / flagged / blocked)
# ---------------------------------------------------------------------------


def _kst_now() -> datetime:
    return datetime.now(KST)


def _kst_today() -> date:
    return _kst_now().date()


def today_kst() -> date:
    """오늘의 KST 날짜(외부 감사·CLI용 공개 함수)."""
    return _kst_today()


def legacy_account_statuses() -> list[dict[str, Any]]:
    """레거시(메모리) 모드에서 기억 중인 계정 상태 목록."""
    with _LEGACY_STATUS_LOCK:
        return [dict(entry) for entry in _legacy_status.values()]


def _to_kst_date(value: Any) -> date | None:
    parsed = _parse_created_at(value)
    return parsed.astimezone(KST).date() if parsed is not None else None


def _kst_day_start_utc(day: date) -> datetime:
    return datetime.combine(day, dt_time.min, tzinfo=KST).astimezone(timezone.utc)


def _seconds_until_kst_midnight() -> int:
    """다음 KST 자정까지 남은 초(최소 1). 출석 쿨타임으로 사용합니다."""
    next_day = _kst_today() + timedelta(days=1)
    remaining = (_kst_day_start_utc(next_day) - datetime.now(timezone.utc)).total_seconds()
    return max(1, int(remaining))


def _status_row(account: Account) -> dict[str, Any] | None:
    if storage_mode() == MODE_LEDGER and ledger_features()["account_status"]:
        try:
            rows = (
                supabase.table(STATUS_TABLE)
                .select("account_key,status,flag_count,reason,updated_at")
                .eq("account_key", account.key)
                .limit(1)
                .execute()
                .data
                or []
            )
            return dict(rows[0]) if rows else None
        except Exception:  # noqa: BLE001 - 스키마 미적용 시 메모리 상태로 대체
            pass
    with _LEGACY_STATUS_LOCK:
        entry = _legacy_status.get(account.key)
        return dict(entry) if entry else None


def account_status(account: Account) -> dict[str, Any]:
    """계정의 포인트 상태. 기록이 없으면 active입니다."""
    row = _status_row(account) or {}
    status = str(row.get("status") or ACCOUNT_ACTIVE)
    if status not in ACCOUNT_STATUSES:
        status = ACCOUNT_ACTIVE
    storage = "ledger" if (storage_mode() == MODE_LEDGER and ledger_features()["account_status"]) else "memory"
    return {
        "account_key": account.key,
        "status": status,
        "flag_count": int(row.get("flag_count") or 0),
        "reason": row.get("reason"),
        "updated_at": row.get("updated_at"),
        "storage": storage,
    }


def account_status_value(account: Account) -> str:
    return str(account_status(account)["status"])


def account_from_key(account_key: str) -> Account:
    """`user:<uuid>` / `legacy:<nickname>` 키로 상태 조작용 계정을 만듭니다."""
    clean = str(account_key or "").strip()
    if not clean:
        raise ValueError("account_key가 필요합니다.")
    prefix, _, rest = clean.partition(":")
    if prefix == "user" and rest:
        return Account(key=clean, nickname=rest, user_id=rest)
    if prefix == "legacy" and rest:
        return Account(key=clean, nickname=rest)
    return Account(key=clean, nickname=clean)


def require_active(account: Account) -> None:
    """차단된 계정이면 AccountBlocked를 던집니다(라우터에서 403)."""
    current = account_status(account)
    if current["status"] == ACCOUNT_BLOCKED:
        raise AccountBlocked(str(current.get("reason") or "이용이 제한된 계정입니다."))


def set_account_status(
    account: Account,
    status: str,
    reason: str | None = None,
    *,
    actor: str | None = None,
    flag_count: int | None = None,
) -> dict[str, Any]:
    """계정 상태를 저장합니다(관리자 검토·자동 플래그)."""
    if status not in ACCOUNT_STATUSES:
        raise ValueError(f"알 수 없는 계정 상태입니다: {status}")
    previous = account_status(account)
    count = int(flag_count if flag_count is not None else previous.get("flag_count") or 0)
    if status == ACCOUNT_ACTIVE:
        count = 0
    row = {
        "account_key": account.key,
        "status": status,
        "flag_count": max(0, int(count)),
        "reason": reason,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    saved = False
    if storage_mode() == MODE_LEDGER and ledger_features()["account_status"]:
        try:
            existing = (
                supabase.table(STATUS_TABLE).select("account_key").eq("account_key", account.key).limit(1).execute()
            )
            if existing.data:
                supabase.table(STATUS_TABLE).update(row).eq("account_key", account.key).execute()
            else:
                supabase.table(STATUS_TABLE).insert({**row, "created_at": row["updated_at"]}).execute()
            saved = True
        except Exception:  # noqa: BLE001
            saved = False
    if not saved:
        with _LEGACY_STATUS_LOCK:
            _legacy_status[account.key] = dict(row)
    return account_status(account)


def _register_flag(account: Account, reason: str | None, delta: int) -> dict[str, Any]:
    """보류(flagged) 기록 1건을 계정 상태에 반영합니다(원장 경로가 없을 때)."""
    current = account_status(account)
    count = int(current.get("flag_count") or 0) + 1
    status = ACCOUNT_BLOCKED if int(delta) > HARD_ANOMALY_AWARD else ACCOUNT_FLAGGED
    return set_account_status(account, status, reason=reason or "flagged", flag_count=count)


def hold_reason_text(reason: str | None) -> str:
    return HOLD_REASONS.get(str(reason or ""), "이상 적립으로 판단되어 지급을 보류했습니다.")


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


def _posted_ledger_rows(account_key: str) -> list[dict[str, Any]]:
    """원장 행 중 잔액에 반영되는(posted) 행만 읽습니다."""
    columns = "delta,status" if ledger_features()["entry_status"] else "delta"
    rows = _ledger_rows(account_key, columns)
    return [row for row in rows if str(row.get("status") or ENTRY_POSTED) == ENTRY_POSTED]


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
        # 뷰가 아직 없는(부분 마이그레이션) 환경에서는 posted 행 합계로 계산합니다.
        return sum(int(row.get("delta") or 0) for row in _posted_ledger_rows(account_key))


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
            enforce_limits=False,
            enforce_account_status=False,
            force_status=ENTRY_POSTED,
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
    """KST 기준 오늘 적립한 포인트(posted만). 일일 상한과 같은 날짜 경계를 씁니다."""
    allowed = set(actions) if actions is not None else set(POINT_RULES)
    if storage_mode() == MODE_LEDGER:
        start = _kst_day_start_utc(_kst_today())
        try:
            columns = (
                "delta,action,created_at,status" if ledger_features()["entry_status"] else "delta,action,created_at"
            )
            rows = (
                supabase.table(LEDGER_TABLE)
                .select(columns)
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
                if str(row.get("status") or ENTRY_POSTED) != ENTRY_POSTED:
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
        start = _kst_day_start_utc(_kst_today())
        try:
            columns = (
                "wager,action,created_at,status" if ledger_features()["entry_status"] else "wager,action,created_at"
            )
            rows = (
                supabase.table(LEDGER_TABLE)
                .select(columns)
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
                if str(row.get("status") or ENTRY_POSTED) != ENTRY_POSTED:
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


def _limit_params(
    delta: int,
    action: str,
    game: str | None,
    *,
    cooldown_seconds: int | None,
    max_daily_earn: int | None,
    max_single_award: int | None,
    max_payout: int | None,
    enforce_limits: bool,
) -> dict[str, int | None]:
    """SQL/RPC에 넘길 상한 값을 정합니다(정책 dict가 단일 출처)."""
    if not enforce_limits:
        return {
            "cooldown_seconds": None,
            "max_daily_earn": None,
            "max_single_award": None,
            "max_payout": None,
        }
    cooldown = EVENT_COOLDOWNS.get(action, 0) if cooldown_seconds is None else int(cooldown_seconds)
    daily_cap = DAILY_EARN_CAPS.get(action) if max_daily_earn is None else int(max_daily_earn)
    single = max_single_award if max_single_award is not None else (MAX_SINGLE_AWARD if int(delta) > 0 else None)
    payout_limit = max_payout if max_payout is not None else GAME_MAX_PAYOUTS.get(game or action)
    return {
        "cooldown_seconds": int(cooldown) if cooldown and int(cooldown) > 0 else None,
        "max_daily_earn": daily_cap,
        "max_single_award": None if single is None else int(single),
        "max_payout": None if payout_limit is None else int(payout_limit),
    }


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
    cooldown_seconds: int | None = None,
    max_daily_earn: int | None = None,
    max_single_award: int | None = None,
    max_payout: int | None = None,
    force_status: str | None = None,
    enforce_limits: bool = True,
    enforce_account_status: bool = True,
) -> AppendOutcome:
    """RPC(원자적) 우선, 없으면 테이블 직접 insert로 기록합니다."""
    features = ledger_features()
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
    if features["entry_status"]:
        limits = _limit_params(
            delta,
            action,
            game,
            cooldown_seconds=cooldown_seconds,
            max_daily_earn=max_daily_earn,
            max_single_award=max_single_award,
            max_payout=max_payout,
            enforce_limits=enforce_limits,
        )
        params.update(
            {
                "p_cooldown_seconds": limits["cooldown_seconds"],
                "p_max_daily_earn": limits["max_daily_earn"],
                "p_max_single_award": limits["max_single_award"],
                "p_max_payout": limits["max_payout"],
                "p_hard_award_limit": HARD_ANOMALY_AWARD if enforce_limits else None,
                "p_force_status": force_status,
                "p_enforce_limits": bool(enforce_limits),
                "p_enforce_account_status": bool(enforce_account_status),
            }
        )

    try:
        response = supabase.rpc(LEDGER_APPEND_FUNCTION, params).execute()
        rows = list(response.data or [])
        row = rows[0] if rows else {}
        status_value = str(row.get("entry_status") or ENTRY_POSTED)
        return AppendOutcome(
            balance=int(row.get("balance") or 0),
            applied=bool(row.get("applied", True)),
            status=status_value if status_value in ENTRY_STATUSES else ENTRY_POSTED,
            status_reason=row.get("status_reason"),
            entry_id=row.get("entry_id"),
            extra={k: v for k, v in row.items() if k not in {"balance", "applied", "entry_status", "status_reason", "entry_id"}},
        )
    except Exception as exc:  # noqa: BLE001
        code, message = _error_info(exc)
        if "ACCOUNT_BLOCKED" in message:
            raise AccountBlocked(message) from exc
        if "EVENT_COOLDOWN" in message:
            raise CooldownActive(message) from exc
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
            cooldown_seconds=cooldown_seconds,
            max_daily_earn=max_daily_earn,
            max_single_award=max_single_award,
            max_payout=max_payout,
            force_status=force_status,
            enforce_limits=enforce_limits,
            enforce_account_status=enforce_account_status,
        )


def _posted_earned_on(account: Account, action: str, day: date) -> int:
    """해당 KST 날짜에 같은 이벤트로 실제 반영(posted)된 적립 합계."""
    if storage_mode() == MODE_LEDGER:
        try:
            columns = (
                "delta,action,created_at,status" if ledger_features()["entry_status"] else "delta,action,created_at"
            )
            rows = _ledger_rows(account.key, columns)
        except Exception:  # noqa: BLE001
            rows = []
        total = 0
        for row in rows:
            if str(row.get("action") or "") != action:
                continue
            if str(row.get("status") or ENTRY_POSTED) != ENTRY_POSTED:
                continue
            if _to_kst_date(row.get("created_at")) != day:
                continue
            delta = int(row.get("delta") or 0)
            if delta > 0:
                total += delta
        return total

    total = 0
    for row in _legacy_rewards(account.nickname):
        if str(row.get("action") or "") != action or not _legacy_row_counts(row):
            continue
        if _to_kst_date(row.get("created_at")) != day:
            continue
        total += max(0, int(row.get("points") or 0))
    return total


def _cooldown_active(account: Account, action: str, cooldown_seconds: int | None) -> bool:
    """같은 이벤트의 마지막 기록(취소 제외)이 쿨타임 안에 있는지 확인합니다."""
    if not cooldown_seconds or int(cooldown_seconds) <= 0:
        return False
    now = datetime.now(timezone.utc)
    latest: datetime | None = None
    if storage_mode() == MODE_LEDGER:
        try:
            columns = (
                "action,created_at,status" if ledger_features()["entry_status"] else "action,created_at"
            )
            rows = _ledger_rows(account.key, columns)
        except Exception:  # noqa: BLE001
            rows = []
        for row in rows:
            if str(row.get("action") or "") != action:
                continue
            if str(row.get("status") or ENTRY_POSTED) == ENTRY_REVERSED:
                continue
            created = _parse_created_at(row.get("created_at"))
            if created is not None and (latest is None or created > latest):
                latest = created
    else:
        for row in _legacy_rewards(account.nickname):
            if str(row.get("action") or "") != action:
                continue
            if str(row.get("status") or ENTRY_POSTED) == ENTRY_REVERSED:
                continue
            created = _parse_created_at(row.get("created_at"))
            if created is not None and (latest is None or created > latest):
                latest = created
    return latest is not None and (now - latest).total_seconds() < int(cooldown_seconds)


def _decide_status(
    account: Account,
    delta: int,
    action: str,
    game: str | None,
    payout: int | None,
    *,
    enforce_limits: bool,
) -> tuple[str, str | None]:
    """원장 RPC가 없을 때(직접 insert·레거시) 적용할 이상 상한 판정.

    Supabase point_ledger_append 함수의 판정 순서와 같게 유지합니다.
    """
    if not enforce_limits or int(delta) <= 0:
        return ENTRY_POSTED, None
    if account_status_value(account) == ACCOUNT_FLAGGED:
        return ENTRY_FLAGGED, "account_flagged"
    if int(delta) > HARD_ANOMALY_AWARD:
        return ENTRY_FLAGGED, "hard_award_limit"
    if int(delta) > MAX_SINGLE_AWARD:
        return ENTRY_FLAGGED, "single_award_limit"
    payout_limit = GAME_MAX_PAYOUTS.get(game or action)
    if payout_limit is not None and payout is not None and int(payout) > payout_limit:
        return ENTRY_FLAGGED, "payout_limit"
    daily_cap = DAILY_EARN_CAPS.get(action)
    if daily_cap is not None and _posted_earned_on(account, action, _kst_today()) + int(delta) > daily_cap:
        return ENTRY_FLAGGED, "daily_earn_limit"
    return ENTRY_POSTED, None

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
    cooldown_seconds: int | None = None,
    max_daily_earn: int | None = None,
    max_single_award: int | None = None,
    max_payout: int | None = None,
    force_status: str | None = None,
    enforce_limits: bool = True,
    enforce_account_status: bool = True,
) -> AppendOutcome:
    features = ledger_features()
    if enforce_account_status:
        require_active(account)

    current = _ledger_balance(account.key)
    if min_balance is not None and current + int(delta) < int(min_balance):
        raise InsufficientPoints("INSUFFICIENT_POINTS")

    limits = _limit_params(
        delta,
        action,
        game,
        cooldown_seconds=cooldown_seconds,
        max_daily_earn=max_daily_earn,
        max_single_award=max_single_award,
        max_payout=max_payout,
        enforce_limits=enforce_limits,
    )
    if _cooldown_active(account, action, limits["cooldown_seconds"]):
        raise CooldownActive(action)

    if force_status:
        status_value, status_reason = force_status, "forced"
    else:
        status_value, status_reason = _decide_status(
            account, delta, action, game, payout, enforce_limits=enforce_limits
        )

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
    if features["entry_status"]:
        payload["status"] = status_value
        payload["flag_reason"] = status_reason
    try:
        response = supabase.table(LEDGER_TABLE).insert(payload).execute()
    except Exception as exc:  # noqa: BLE001
        code, message = _error_info(exc)
        if code == "23505" or "duplicate key" in message.lower():
            raise DuplicateEntry(message) from exc
        raise

    if features["entry_status"] and status_value == ENTRY_FLAGGED:
        _register_flag(account, status_reason, delta)

    rows = list(getattr(response, "data", None) or [])
    entry_id = rows[0].get("id") if rows else None
    return AppendOutcome(
        balance=_ledger_balance(account.key),
        applied=True,
        status=status_value if features["entry_status"] else ENTRY_POSTED,
        status_reason=status_reason if features["entry_status"] else None,
        entry_id=entry_id,
    )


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
    cooldown_seconds: int | None = None,
    max_daily_earn: int | None = None,
    max_single_award: int | None = None,
    max_payout: int | None = None,
    force_status: str | None = None,
    enforce_limits: bool = True,
    enforce_account_status: bool = True,
) -> AppendOutcome:
    """포인트 변동 1건을 기록하고 기록 후 잔액을 돌려줍니다.

    `min_balance`를 주면 (현재 잔액 + delta)가 그 값보다 작을 때
    `InsufficientPoints`를 던집니다. `dedupe_key`가 이미 있으면
    `DuplicateEntry`, 쿨타임 안이면 `CooldownActive`, 차단 계정이면
    `AccountBlocked`를 던집니다.

    상한을 넘는 적립은 예외 대신 `AppendOutcome.status = 'flagged'`(지급 보류)로
    돌아옵니다. `enforce_limits=False`는 관리자 조정·레거시 이월 전용입니다.
    """
    if storage_mode() == MODE_LEDGER:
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
            cooldown_seconds=cooldown_seconds,
            max_daily_earn=max_daily_earn,
            max_single_award=max_single_award,
            max_payout=max_payout,
            force_status=force_status,
            enforce_limits=enforce_limits,
            enforce_account_status=enforce_account_status,
        )
        if not outcome.applied:
            # 이미 같은 dedupe_key로 기록된 요청입니다(재굴림·이중 정산 차단).
            raise DuplicateEntry(dedupe_key or action)
        return outcome

    # 레거시 대체 경로: 기존처럼 chat_messages에 보상 행을 남깁니다.
    if enforce_account_status:
        require_active(account)
    if min_balance is not None and legacy_balance(account.nickname) + int(delta) < int(min_balance):
        raise InsufficientPoints("INSUFFICIENT_POINTS")
    if dedupe_key:
        if has_duplicate_legacy(account, dedupe_key):
            raise DuplicateEntry(dedupe_key)

    limits = _limit_params(
        delta,
        action,
        game,
        cooldown_seconds=cooldown_seconds,
        max_daily_earn=max_daily_earn,
        max_single_award=max_single_award,
        max_payout=max_payout,
        enforce_limits=enforce_limits,
    )
    if _cooldown_active(account, action, limits["cooldown_seconds"]):
        raise CooldownActive(action)

    if force_status:
        status_value, status_reason = force_status, "forced"
    else:
        status_value, status_reason = _decide_status(
            account, delta, action, game, payout, enforce_limits=enforce_limits
        )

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
    if status_value != ENTRY_POSTED:
        fields["status"] = status_value
        fields["flag_reason"] = status_reason
    _legacy_insert(account, delta, action, **fields)
    if status_value == ENTRY_FLAGGED:
        _register_flag(account, status_reason, delta)
    return AppendOutcome(
        balance=legacy_balance(account.nickname),
        applied=True,
        status=status_value,
        status_reason=status_reason,
    )


def has_duplicate_legacy(account: Account, dedupe_key: str) -> bool:
    for row in _legacy_rewards(account.nickname):
        if row.get("dedupe_key") == dedupe_key:
            return True
    return False


def award_points(account: Account, action: str, dedupe_key: str | None = None) -> dict[str, Any]:
    """커뮤니티 활동 보상을 일일 상한 안에서 지급합니다.

    `dedupe_key`를 주면 같은 글·댓글에 대한 이중 지급을 막습니다.
    보류(flagged)된 지급은 `awarded=0`, `held=True`로 알려 줍니다.
    """
    requested, reason = POINT_RULES[action]
    already = earned_today(account, POINT_RULES.keys())
    awarded = max(0, min(requested, DAILY_POINT_CAP - already))
    current = None
    status_value = ENTRY_POSTED
    status_reason: str | None = None
    entry_id = None
    if awarded:
        try:
            outcome = append_points(account, awarded, action, reason=reason, dedupe_key=dedupe_key)
            status_value = outcome.status
            status_reason = outcome.status_reason
            entry_id = outcome.entry_id
            current = outcome.balance
            if outcome.held:
                awarded = 0
        except AccountBlocked:
            raise
        except (InsufficientPoints, DuplicateEntry, CooldownActive):
            awarded = 0
    if current is None:
        current = balance(account)
    result: dict[str, Any] = {
        **profile(account, current),
        "awarded": awarded,
        "reason": reason,
        "entry_status": status_value,
        "held": status_value == ENTRY_FLAGGED,
        "entry_id": entry_id,
    }
    if status_reason:
        result["hold_reason"] = status_reason
        result["hold_message"] = hold_reason_text(status_reason)
    return result


# ---------------------------------------------------------------------------
# 일일 출석(checkin)
# ---------------------------------------------------------------------------


def checkin_status(account: Account, day: date | None = None) -> dict[str, Any]:
    """해당 KST 날짜의 출석 상태를 돌려줍니다."""
    target = day or _kst_today()
    entries: list[dict[str, Any]] = []
    if storage_mode() == MODE_LEDGER:
        columns = (
            "id,delta,action,created_at,status"
            if ledger_features()["entry_status"]
            else "id,delta,action,created_at"
        )
        try:
            rows = _ledger_rows(account.key, columns)
        except Exception:  # noqa: BLE001
            rows = []
        for row in rows:
            if str(row.get("action") or "") != CHECKIN_ACTION:
                continue
            if _to_kst_date(row.get("created_at")) != target:
                continue
            if str(row.get("status") or ENTRY_POSTED) == ENTRY_REVERSED:
                continue
            entries.append(row)
        amount = sum(max(0, int(row.get("delta") or 0)) for row in entries)
    else:
        for row in _legacy_rewards(account.nickname):
            if str(row.get("action") or "") != CHECKIN_ACTION:
                continue
            if str(row.get("status") or ENTRY_POSTED) == ENTRY_REVERSED:
                continue
            if _to_kst_date(row.get("created_at")) != target:
                continue
            entries.append(row)
        amount = sum(max(0, int(row.get("points") or 0)) for row in entries)

    statuses = [str(row.get("status") or ENTRY_POSTED) for row in entries]
    held = any(status == ENTRY_FLAGGED for status in statuses)
    return {
        "date": target.isoformat(),
        "timezone": "Asia/Seoul",
        "points_per_checkin": CHECKIN_POINTS,
        "checked_in": bool(entries),
        "entries": len(entries),
        "points": amount,
        "held": held,
        "status": ENTRY_FLAGGED if held else ENTRY_POSTED,
    }


def checkin(account: Account) -> dict[str, Any]:
    """KST 하루 1회 출석 포인트를 지급합니다.

    같은 날 두 번째 요청은 `AlreadyCheckedIn`, 차단 계정은 `AccountBlocked`를
    던집니다. 쿨타임은 다음 KST 자정까지라 날짜가 바뀌면 자연히 열립니다.
    """
    require_active(account)
    day = _kst_today()
    dedupe_key = f"checkin:{account.key}:{day.isoformat()}"
    try:
        outcome = append_points(
            account,
            CHECKIN_POINTS,
            CHECKIN_ACTION,
            reason="일일 출석 체크",
            dedupe_key=dedupe_key,
            metadata={"checkin_date": day.isoformat(), "timezone": "Asia/Seoul"},
            cooldown_seconds=_seconds_until_kst_midnight(),
            max_daily_earn=CHECKIN_POINTS,
            max_single_award=CHECKIN_POINTS,
        )
    except (DuplicateEntry, CooldownActive) as exc:
        raise AlreadyCheckedIn(day.isoformat()) from exc

    held = outcome.held
    return {
        "date": day.isoformat(),
        "timezone": "Asia/Seoul",
        "awarded": 0 if held else CHECKIN_POINTS,
        "held": held,
        "entry_status": outcome.status,
        "entry_id": outcome.entry_id,
        "hold_reason": outcome.status_reason,
        "hold_message": hold_reason_text(outcome.status_reason) if held else None,
        "profile": profile(account, outcome.balance),
    }


def account_for_nickname(nickname: str) -> Account | None:
    """표시 이름(닉네임)이 정확히 일치하는 인증 계정을 찾습니다.

    공개 프로필처럼 인증 없이 호출되는 경로는 이 함수만 씁니다. 이메일·UUID를
    받아 주는 `account_for_identifier()`는 관리자 전용입니다.
    """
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
    except Exception as exc:  # noqa: BLE001 - 조회 실패는 미가입과 같이 다룹니다.
        logger.warning("닉네임 계정 조회 실패(%s): %s", clean, exc)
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


def account_for_identifier(identifier: str) -> Account | None:
    """관리자 입력값을 실제 인증 계정으로 해석합니다(관리자 전용).

    표시 이름 변경·대소문자·공백 차이로 조회가 빗나가면 기존 구현이
    legacy 원장에 기록해 로그인한 모바일 계정에서 보이지 않을 수 있습니다.
    정확한 닉네임 조회 후 이메일, UUID, 정규화한 닉네임을 확인합니다.

    이 함수는 `users` 테이블을 훑으며 이메일·UUID로 회원을 찾아내므로
    인증 없는 공개 엔드포인트에서는 절대 쓰지 않습니다(이메일 가입 여부·
    닉네임·포인트 열거 방지). 공개 조회는 `account_for_nickname()`만 씁니다.
    """
    clean = " ".join(str(identifier or "").split()).strip()
    if not clean:
        return None
    found = account_for_nickname(clean)
    if found is not None:
        return found
    try:
        response = (
            supabase.table("users")
            .select("id,email,nickname,role")
            .limit(500)
            .execute()
        )
        wanted = clean.casefold()
        for row in response.data or []:
            values = {
                str(row.get("nickname") or "").strip().casefold(),
                str(row.get("email") or "").strip().casefold(),
                str(row.get("id") or "").strip().casefold(),
            }
            if wanted not in values or not row.get("id"):
                continue
            return Account(
                key=f"user:{row['id']}",
                nickname=str(row.get("nickname") or clean),
                user_id=str(row["id"]),
                email=row.get("email"),
                role=str(row.get("role") or "free"),
            )
    except Exception as exc:  # noqa: BLE001 - 레거시 환경에서는 별칭으로 호환
        logger.warning("관리자 식별자 조회 실패(%s): %s", clean, exc)
        return None
    return None


def resolve_account(nickname: str) -> Account:
    """닉네임이 정확히 일치하는 계정, 없으면 레거시 별칭 계정.

    이메일·UUID 해석(=`account_for_identifier`)은 관리자 전용이라 여기서는
    쓰지 않습니다. 호출하는 쪽이 공개 경로여도 회원 정보가 새지 않습니다.
    """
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
        if str(row.get("status") or ENTRY_POSTED) != ENTRY_POSTED:
            continue
        nickname = str(row.get("nickname") or "").strip()
        if not nickname:
            continue
        totals[nickname] = totals.get(nickname, 0) + int(row.get("points") or 0)
    board = [{"nickname": nickname, **level_for(points_value)} for nickname, points_value in totals.items()]
    board.sort(key=lambda item: int(item["points"]), reverse=True)
    return board[:capped]
