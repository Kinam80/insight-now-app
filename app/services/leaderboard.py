"""주간 칩 랭킹전 & 명예의 전당.

무엇을 세는가
- 이번 주(KST 월요일 00:00 ~ 일요일 24:00)에 **게임에서 딴 칩**(양의 순변동)만
  합산합니다. 출석·게시글 보너스·무료 칩 같은 지급은 순위에서 제외합니다.
- 정산은 `chip_ledger`의 게임 액션(`slot_spin`, `dropball`, `runner`,
  `blackjack`, `highlow`) 중 `delta > 0`인 행의 합입니다.

주간 왕
- 지난주 1위에게 `👑 주간 아케이드 왕` 칭호(`title_arcade_king`)를 7일 동안
  칩 결제 없이 지급하고 자동 장착합니다.
- 별도 크론이 없어도 `GET /api/chat/community/leaderboard/weekly`가 호출될 때
  아직 지난주 시상이 없으면 한 번만 지급합니다(주차별 1회, `weekly_leaderboard_awards`).
- SQL(`supabase_phase3.sql`)을 실행하지 않은 환경에서는 시상 기록을 프로세스
  메모리에 남기고, 칭호는 명예 상점의 저장 모드(메모리 포함)를 그대로 따릅니다.
"""

from __future__ import annotations

import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.database import supabase_admin as supabase
from app.services import chips, honor
from app.services.points import Account

KST = timezone(timedelta(hours=9))

AWARD_TABLE = "weekly_leaderboard_awards"
AWARD_TITLE_ITEM = "title_arcade_king"
AWARD_TITLE_DAYS = 7
AWARD_SOURCE = "weekly_leaderboard"

GAME_ACTIONS = (
    "slot_spin",
    "dropball",
    "runner",
    "blackjack",
    "highlow",
)
# 무료 지급·상점 환불 등 순위와 무관한 칩 변동.
IGNORED_ACTIONS = (
    "chip_starter",
    "chip_daily",
    "chip_brag_bonus",
    "honor_purchase",
    "honor_refund",
    "seed",
)

_WEEKDAY_LABELS = ("월", "화", "수", "목", "금", "토", "일")

_lock = threading.RLock()
_memory_awards: dict[str, dict[str, Any]] = {}
_award_mode: dict[str, Any] = {"mode": "unknown"}
_award_attempt: dict[str, Any] = {"at": 0.0}
_AWARD_RETRY_SECONDS = 300.0


class AwardError(Exception):
    """주간 시상을 저장하지 못했습니다."""


def reset_runtime_state() -> None:
    with _lock:
        _memory_awards.clear()
        _award_mode["mode"] = "unknown"
        _award_mode["checked_at"] = 0.0
        _award_attempt["at"] = 0.0


# ---------------------------------------------------------------------------
# 주차 계산 (KST 기준)
# ---------------------------------------------------------------------------


def _as_kst(value: datetime | None = None) -> datetime:
    current = value or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current.astimezone(KST)


def week_window(now: datetime | None = None) -> dict[str, Any]:
    """이번 주(KST 월~일)의 시작·끝과 표시용 라벨."""
    local = _as_kst(now)
    monday = datetime(local.year, local.month, local.day, tzinfo=KST) - timedelta(
        days=local.weekday()
    )
    return _window_from_monday(monday)


def _window_from_monday(monday: datetime) -> dict[str, Any]:
    sunday = monday + timedelta(days=6)
    end = monday + timedelta(days=7)
    year, week, _ = monday.isocalendar()
    return {
        "key": f"{year}-W{week:02d}",
        "start": monday.astimezone(timezone.utc),
        "end": end.astimezone(timezone.utc),
        "start_iso": monday.astimezone(timezone.utc).isoformat(),
        "end_iso": end.astimezone(timezone.utc).isoformat(),
        "start_date": monday.date().isoformat(),
        "end_date": sunday.date().isoformat(),
        "label": (
            f"{monday.month}월 {monday.day}일({_WEEKDAY_LABELS[monday.weekday()]}) "
            f"~ {sunday.month}월 {sunday.day}일({_WEEKDAY_LABELS[sunday.weekday()]})"
        ),
    }


def previous_week(now: datetime | None = None) -> dict[str, Any]:
    local = _as_kst(now)
    monday = datetime(local.year, local.month, local.day, tzinfo=KST) - timedelta(
        days=local.weekday() + 7
    )
    return _window_from_monday(monday)


def window_for_key(week_key: str) -> dict[str, Any]:
    """'2026-W48' 형식의 주차를 그 주의 월요일 00:00(KST)로 풀어 줍니다."""
    try:
        year_text, week_text = str(week_key or "").upper().split("-W")
        monday_date = date.fromisocalendar(int(year_text), int(week_text), 1)
    except (ValueError, TypeError) as exc:
        raise ValueError("week는 2026-W48 형식이어야 합니다.") from exc
    return _window_from_monday(
        datetime(monday_date.year, monday_date.month, monday_date.day, tzinfo=KST)
    )


# ---------------------------------------------------------------------------
# 집계
# ---------------------------------------------------------------------------


def _parse_dt(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _account_for(account_key: str, nickname: str | None) -> Account:
    key = str(account_key or "")
    user_id = key.split(":", 1)[1] if key.startswith("user:") else None
    return Account(
        key=key,
        nickname=str(nickname or (user_id or key)),
        user_id=user_id,
    )


def storage_detail() -> dict[str, Any]:
    return {
        "table": AWARD_TABLE,
        "mode": award_storage_mode(),
        "chips": chips.storage_mode(),
        "unit": "chips_won",
        "title_item": AWARD_TITLE_ITEM,
        "title_days": AWARD_TITLE_DAYS,
        "actions": list(GAME_ACTIONS),
    }


def award_storage_mode(force: bool = False) -> str:
    now = time.monotonic()
    with _lock:
        mode = _award_mode["mode"]
        checked = float(_award_mode.get("checked_at") or 0.0)
    # SQL을 나중에 적용해도 1분 안에 자동으로 테이블 모드로 바뀝니다.
    if mode == "table" and not force:
        return "table"
    if mode == "memory" and not force and now - checked < _AWARD_RETRY_SECONDS:
        return "memory"
    detected = "table"
    try:
        supabase.table(AWARD_TABLE).select("week_key").limit(1).execute()
    except Exception:  # noqa: BLE001 - SQL 미적용 환경
        detected = "memory"
    with _lock:
        _award_mode["mode"] = detected
        _award_mode["checked_at"] = now
    return detected


def _week_rows(window: dict[str, Any]) -> list[dict[str, Any]]:
    try:
        rows = (
            supabase.table(chips.CHIP_TABLE)
            .select("account_key,nickname,delta,action,created_at")
            .gte("created_at", window["start_iso"])
            .limit(5000)
            .execute()
            .data
            or []
        )
    except Exception:  # noqa: BLE001 - 원장 미적용
        return []
    start = window["start"]
    end = window["end"]
    selected: list[dict[str, Any]] = []
    for row in rows:
        action = str(row.get("action") or "")
        if action not in GAME_ACTIONS:
            continue
        if int(row.get("delta") or 0) <= 0:
            continue
        created = _parse_dt(row.get("created_at"))
        if created is None or created < start or created >= end:
            continue
        selected.append(row)
    return selected


def standings(
    window: dict[str, Any] | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """주차별 칩 획득 순위(내부용: account_key 포함)."""
    target = window or week_window()
    capped = min(max(int(limit), 1), 50)
    mode = chips.storage_mode()
    totals: dict[str, int] = {}
    nicknames: dict[str, str] = {}
    latest: dict[str, datetime] = {}
    if mode == chips.MODE_LEDGER:
        for row in _week_rows(target):
            key = str(row.get("account_key") or "")
            if not key:
                continue
            totals[key] = totals.get(key, 0) + int(row.get("delta") or 0)
            created = _parse_dt(row.get("created_at")) or target["start"]
            nickname = str(row.get("nickname") or "").strip()
            if nickname and (key not in latest or created >= latest[key]):
                nicknames[key] = nickname
                latest[key] = created

    ordered = sorted(
        totals.items(),
        key=lambda item: (-item[1], (nicknames.get(item[0]) or item[0]).lower()),
    )
    entries: list[dict[str, Any]] = []
    for index, (key, won) in enumerate(ordered[:capped], start=1):
        nickname = nicknames.get(key) or key
        equipped: dict[str, Any] = {"title": None, "frame": None}
        try:
            summary = honor.equipped_summary(_account_for(key, nickname))
            equipped = {"title": summary.get("title"), "frame": summary.get("frame")}
        except Exception:  # noqa: BLE001 - 장식 조회 실패는 순위에 영향 없음
            pass
        entries.append(
            {
                "rank": index,
                "account_key": key,
                "nickname": nickname,
                "chips_won": won,
                "total_chips_won": won,
                "equipped_title": equipped.get("title"),
                "equipped_frame": equipped.get("frame"),
            }
        )
    return {
        "week": target,
        "storage": mode,
        "total_players": len(totals),
        "entries": entries,
        "all_totals": totals,
        "all_nicknames": nicknames,
    }


def my_standing(
    account: Account,
    table: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    if account is None:
        return None
    board = table or standings()
    totals: dict[str, int] = board.get("all_totals") or {}
    won = int(totals.get(account.key, 0))
    rank = 1 + sum(1 for value in totals.values() if value > won)
    return {
        "nickname": account.nickname,
        "chips_won": won,
        "total_chips_won": won,
        "rank": rank if won > 0 else None,
        "entries": len(totals),
    }


def weekly_view(account: Account | None = None, limit: int = 10) -> dict[str, Any]:
    """앱이 쓰는 주간 랭킹 응답(계정 키는 노출하지 않습니다)."""
    window = week_window()
    board = standings(window, limit)
    public_entries = [
        {
            "rank": entry["rank"],
            "nickname": entry["nickname"],
            "chips_won": entry["chips_won"],
            "total_chips_won": entry["chips_won"],
            "equipped_title": entry["equipped_title"],
            "equipped_frame": entry["equipped_frame"],
        }
        for entry in board["entries"]
    ]
    return {
        "week": {
            "key": window["key"],
            "label": window["label"],
            "start": window["start_date"],
            "end": window["end_date"],
        },
        "storage": board["storage"],
        "unit": "chips_won",
        "entries": public_entries,
        "total_players": board["total_players"],
        "me": my_standing(account, board) if account is not None else None,
        "last_week_king": last_week_king(),
        "notice": (
            "게임에서 딴 칩(양의 순변동)만 집계합니다. 출석·무료 칩은 순위에 들어가지 않습니다."
        ),
    }


# ---------------------------------------------------------------------------
# 지난주 왕 시상
# ---------------------------------------------------------------------------


def _award_row(week_key: str) -> dict[str, Any] | None:
    key = str(week_key or "")
    with _lock:
        cached = _memory_awards.get(key)
    if cached is not None:
        return dict(cached)
    if award_storage_mode() != "table":
        return None
    try:
        rows = (
            supabase.table(AWARD_TABLE)
            .select("*")
            .eq("week_key", key)
            .limit(1)
            .execute()
            .data
            or []
        )
    except Exception:  # noqa: BLE001
        return None
    return dict(rows[0]) if rows else None


def _save_award(record: dict[str, Any]) -> dict[str, Any]:
    key = str(record["week_key"])
    with _lock:
        _memory_awards[key] = dict(record)
    if award_storage_mode() != "table":
        return dict(record)
    try:
        supabase.table(AWARD_TABLE).insert(dict(record)).execute()
    except Exception as exc:  # noqa: BLE001 - 중복/미적용 모두 메모리 기록으로 버팁니다.
        message = str(exc).lower()
        if "23505" in message or "duplicate" in message:
            existing = _award_row(key)
            return existing or dict(record)
        # SQL 미적용 환경: 테이블이 없으므로 메모리 기록만 유지합니다.
    return dict(record)


def last_week_king() -> dict[str, Any] | None:
    record = _award_row(previous_week()["key"])
    if not record:
        return None
    return {
        "week": record.get("week_key"),
        "nickname": record.get("nickname"),
        "chips_won": int(record.get("chips_won") or 0),
        "awarded_at": record.get("awarded_at"),
        "title": record.get("title_item") or AWARD_TITLE_ITEM,
    }


def ensure_weekly_award(
    now: datetime | None = None,
    *,
    week_key: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """지난주 1위에게 왕 칭호를 7일 지급합니다(주차별 1회).

    `force=True`면 이미 시상했어도 칭호 기간을 다시 7일 연장합니다.
    """
    window = window_for_key(week_key) if week_key else previous_week(now)
    existing = _award_row(window["key"])
    if existing and not force:
        return {"status": "already_awarded", "week": window, "award": existing}

    # 공개 GET이 매번 지난주 순위를 다시 집계하지 않도록 5분에 한 번만 시도합니다.
    now_ts = time.monotonic()
    if not week_key and not force:
        with _lock:
            if now_ts - float(_award_attempt["at"]) < _AWARD_RETRY_SECONDS:
                return {
                    "status": "not_due",
                    "week": window,
                    "reason": "지난주 시상 확인은 5분에 한 번만 시도합니다.",
                }
            _award_attempt["at"] = now_ts

    if chips.storage_mode() != chips.MODE_LEDGER:
        return {
            "status": "skipped",
            "week": window,
            "reason": "chip_ledger가 없어 주간 순위를 계산할 수 없습니다.",
        }

    board = standings(window, limit=1)
    if not board["entries"]:
        return {"status": "no_winner", "week": window, "reason": "지난주에 기록된 게임 칩 획득이 없습니다."}

    winner = board["entries"][0]
    account = _account_for(winner["account_key"], winner["nickname"])
    try:
        granted = honor.grant(
            account,
            AWARD_TITLE_ITEM,
            days=AWARD_TITLE_DAYS,
            source=AWARD_SOURCE,
        )
    except Exception as exc:  # noqa: BLE001 - 상점 저장 실패 시 다음 호출에서 재시도
        return {
            "status": "failed",
            "week": window,
            "winner": {k: winner[k] for k in ("nickname", "chips_won", "rank")},
            "reason": f"칭호 지급에 실패했습니다: {exc}",
        }

    record = {
        "week_key": window["key"],
        "week_start": window["start_date"],
        "week_end": window["end_date"],
        "account_key": winner["account_key"],
        "nickname": winner["nickname"],
        "chips_won": int(winner["chips_won"]),
        "title_item": AWARD_TITLE_ITEM,
        "awarded_at": datetime.now(timezone.utc).isoformat(),
        "awarded_by": "weekly_auto",
    }
    saved = _save_award(record)
    return {
        "status": "awarded",
        "week": window,
        "winner": {
            "nickname": winner["nickname"],
            "chips_won": int(winner["chips_won"]),
            "rank": 1,
        },
        "title": granted["item"],
        "expires_at": granted["item"].get("expires_at"),
        "award": saved,
    }
