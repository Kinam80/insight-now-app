"""리워드 포인트 → 기프티콘 교환 요청.

2단계 재화 분리에서 **기프티콘은 리워드 포인트로만** 교환합니다.
게임 칩(`chip_ledger`)은 여기서 전혀 쓰이지 않으며, 교환 함수는 칩 잔액을
읽지도 않습니다. 이 파일이 그 경계를 지키는 유일한 통로입니다.

저장
- `supabase_phase2.sql`의 `reward_redemptions` 테이블.
- SQL을 아직 실행하지 않았으면 `chat_messages`에 교환 요청 JSON을 남깁니다
  (기존 커뮤니티 저장소와 같은 방식, 앱은 동일하게 조회).

처리 상태
- requested: 접수됨(관리자가 확인 후 발송)
- fulfilled / rejected: 관리자 처리 결과(테이블에서만 갱신)
"""

from __future__ import annotations

import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from app.database import supabase_admin as supabase
from app.services import giftcard_provider, points
from app.services.points import Account

REDEMPTION_TABLE = "reward_redemptions"

MODE_TABLE = "table"
MODE_LEGACY = "legacy"
_PROBE_RETRY_SECONDS = 60.0

STATUS_REQUESTED = "requested"
STATUS_FULFILLED = "fulfilled"
STATUS_CANCELLED = "cancelled"
STATUS_REJECTED = "rejected"  # 2단계 이전 레거시 상태(취소로 취급)
STATUS_LABELS = {
    STATUS_REQUESTED: "신청 중",
    STATUS_FULFILLED: "발송 완료",
    STATUS_CANCELLED: "취소/환불",
}
ACTION_REFUND = "reward_refund"
# 3단계에서 추가된 컬럼(발송 코드·처리 시각). SQL 미적용 환경에서는 None으로 둡니다.
VOUCHER_COLUMNS = (
    "voucher_code",
    "admin_note",
    "fulfilled_at",
    "cancelled_at",
    "refunded_points",
)


class UnknownReward(Exception):
    """카탈로그에 없는 기프티콘입니다."""


class RedemptionNotFound(Exception):
    """교환 요청을 찾을 수 없습니다."""


class RedemptionStateError(Exception):
    """지금 상태에서는 처리할 수 없는 요청입니다."""


class StorageUnavailable(Exception):
    """3단계 SQL이 적용되지 않아 관리자 처리를 할 수 없습니다."""


class RefundFailed(Exception):
    """포인트 환불에 실패했습니다."""


CATALOG: tuple[dict[str, Any], ...] = (
    {
        "id": "gift_cvs_3000",
        "name": "편의점 3,000원 상품권",
        "emoji": "🏪",
        "cost_points": 3000,
        "description": "전국 편의점에서 쓰는 모바일 상품권입니다.",
    },
    {
        "id": "gift_cafe_4500",
        "name": "카페 4,500원 상품권",
        "emoji": "☕",
        "cost_points": 4500,
        "description": "커피 한 잔으로 바꾸는 리워드입니다.",
    },
    {
        "id": "gift_culture_5000",
        "name": "문화상품권 5,000원",
        "emoji": "🎫",
        "cost_points": 5000,
        "description": "온라인 문화상품권으로 교환합니다.",
    },
)

_CATALOG_BY_ID = {item["id"]: item for item in CATALOG}

_state_lock = threading.Lock()
_probe: dict[str, Any] = {"mode": "unknown", "checked_at": 0.0, "next_probe_at": 0.0}
_columns: dict[str, Any] = {"ready": None, "checked_at": 0.0}


def storage_mode(force: bool = False) -> str:
    now = time.monotonic()
    with _state_lock:
        mode = _probe["mode"]
        if force:
            mode = "unknown"
        if mode in (MODE_TABLE, MODE_LEGACY) and now < float(_probe["next_probe_at"]):
            return str(mode)
    detected = MODE_TABLE
    try:
        supabase.table(REDEMPTION_TABLE).select("request_id").limit(1).execute()
    except Exception:  # noqa: BLE001 - SQL 미적용 환경
        detected = MODE_LEGACY
    with _state_lock:
        _probe["mode"] = detected
        _probe["checked_at"] = now
        _probe["next_probe_at"] = now + _PROBE_RETRY_SECONDS
    return detected


def reset_runtime_state() -> None:
    with _state_lock:
        _probe["mode"] = "unknown"
        _probe["next_probe_at"] = 0.0
        _columns["ready"] = None
        _columns["checked_at"] = 0.0


def voucher_columns_ready(force: bool = False) -> bool:
    """3단계 컬럼(voucher_code 등)이 DB에 있는지 확인합니다."""
    now = time.monotonic()
    with _state_lock:
        ready = _columns["ready"]
        if ready is not None and not force and now - float(_columns["checked_at"]) < _PROBE_RETRY_SECONDS:
            return bool(ready)
    if storage_mode() != MODE_TABLE:
        detected = False
    else:
        try:
            supabase.table(REDEMPTION_TABLE).select("voucher_code").limit(1).execute()
            detected = True
        except Exception:  # noqa: BLE001 - SQL 미적용 환경
            detected = False
    with _state_lock:
        _columns["ready"] = detected
        _columns["checked_at"] = now
    return detected


def storage_detail() -> dict[str, Any]:
    return {
        "mode": storage_mode(),
        "table": REDEMPTION_TABLE,
        "items": len(CATALOG),
        "currency": "reward_points",
        "accepts_game_chips": False,
        "voucher_fields": voucher_columns_ready(),
        "statuses": list(STATUS_LABELS.keys()),
        "fulfillment": giftcard_provider.provider_status(),
    }


def catalog(account: Account | None = None) -> dict[str, Any]:
    current = max(0, points.balance(account)) if account is not None else None
    items = [
        {
            **item,
            "affordable": current is not None and current >= int(item["cost_points"]),
        }
        for item in CATALOG
    ]
    return {
        "points": current,
        "storage": storage_mode(),
        "items": items,
        "currency": "reward_points",
        "accepts_game_chips": False,
        "fulfillment": giftcard_provider.provider_status(),
        "notice": "리워드 포인트 전용 교환입니다. 게임 칩으로는 교환할 수 없습니다.",
    }


def _reward(reward_id: str) -> dict[str, Any]:
    item = _CATALOG_BY_ID.get(str(reward_id or "").strip())
    if item is None:
        raise UnknownReward(reward_id)
    return item


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _insert(account: Account, row: dict[str, Any]) -> None:
    if storage_mode() == MODE_TABLE:
        supabase.table(REDEMPTION_TABLE).insert(row).execute()
        return
    supabase.table("chat_messages").insert(
        {
            "user_email": account.nickname,
            "content": points.encode_payload(
                {
                    "type": "redemption",
                    "nickname": account.nickname,
                    "request_id": row["request_id"],
                    "reward_id": row["reward_id"],
                    "reward_name": row["reward_name"],
                    "cost_points": row["cost_points"],
                    "status": row["status"],
                    "note": row.get("note"),
                    "created_at": row["created_at"],
                }
            ),
        }
    ).execute()


def request_redemption(account: Account, reward_id: str, note: str | None = None) -> dict[str, Any]:
    """리워드 포인트로 기프티콘 교환을 요청합니다.

    포인트가 부족하면 `points.InsufficientPoints`, 차단 계정이면
    `points.AccountBlocked`를 그대로 던집니다.
    """
    item = _reward(reward_id)
    cost = int(item["cost_points"])
    current = max(0, points.balance(account))
    if current < cost:
        raise points.InsufficientPoints(
            f"리워드 포인트가 부족합니다. 필요 {cost}P · 현재 {current}P"
        )

    request_id = uuid.uuid4().hex
    try:
        outcome = points.append_points(
            account,
            -cost,
            "reward_redemption",
            reason=f"기프티콘 교환 요청 · {item['name']}",
            dedupe_key=f"redeem:{request_id}",
            min_balance=0,
            metadata={"reward_id": item["id"], "reward_name": item["name"]},
        )
    except points.InsufficientPoints:
        raise
    row = {
        "request_id": request_id,
        "account_key": account.key,
        "nickname": account.nickname,
        "reward_id": item["id"],
        "reward_name": item["name"],
        "cost_points": cost,
        "status": STATUS_REQUESTED,
        "note": (note or "").strip()[:200] or None,
        "created_at": _now_iso(),
    }
    try:
        _insert(account, row)
    except Exception:  # noqa: BLE001 - 기록 실패 시 포인트를 되돌립니다.
        points.append_points(
            account,
            cost,
            "reward_redemption_refund",
            reason="교환 요청 저장 실패 환불",
            dedupe_key=f"redeem-refund:{request_id}",
            enforce_limits=False,
        )
        raise

    fulfillment = _auto_fulfill(row)
    request_view = {key: row[key] for key in row if key != "account_key"}
    if fulfillment["request"] is not None:
        request_view = fulfillment["request"]
    auto_done = fulfillment["attempt"]["status"] == giftcard_provider.STATUS_FULFILLED
    return {
        "request": request_view,
        "spent_points": cost,
        "profile": points.profile(account, outcome.balance),
        "fulfillment": fulfillment["attempt"],
        "auto_fulfilled": auto_done,
        "notice": (
            "기프티콘이 자동 발송되었습니다. 보관함에서 상품권 번호를 확인하세요."
            if auto_done
            else "접수되었습니다. 관리자 확인 후 상품권을 전달해 드립니다."
        ),
    }


def _auto_fulfill(row: dict[str, Any]) -> dict[str, Any]:
    """교환 접수 직후 설정된 발송 어댑터로 자동 발송을 시도합니다.

    반환값의 `request`가 None이 아니면 자동 발송이 완료되어 상태가 갱신된 요청입니다.
    어떤 실패도 교환 접수 자체를 되돌리지 않습니다(포인트는 이미 차감·기록됨).
    """
    provider = giftcard_provider.active_provider()
    if not provider.automatic:
        return {
            "attempt": provider.request_fulfillment(row).as_dict(),
            "request": None,
        }
    if storage_mode() != MODE_TABLE or not voucher_columns_ready():
        # 상품권 번호를 저장할 컬럼이 없으면 자동 발송을 미루고 수동 처리로 남깁니다.
        return {
            "attempt": {
                "status": giftcard_provider.STATUS_MANUAL_PENDING,
                "provider": provider.name,
                "auto": True,
                "voucher_code": None,
                "message": "상품권 번호 저장소가 준비되지 않아 관리자가 직접 발송합니다.",
                "detail": {"request_id": row.get("request_id"), "reason": "voucher_columns_missing"},
            },
            "request": None,
        }

    attempt = giftcard_provider.attempt(row)
    if not attempt.fulfilled:
        return {"attempt": attempt.as_dict(), "request": None}
    try:
        updated = fulfill(
            str(row["request_id"]),
            str(attempt.voucher_code),
            (attempt.message or "자동 발송")[:200],
            actor=provider.name,
        )
    except Exception as exc:  # noqa: BLE001 - 자동 등록 실패는 요청을 pending으로 남깁니다.
        return {
            "attempt": {
                **attempt.as_dict(),
                "status": giftcard_provider.STATUS_FAILED,
                "message": f"자동 발송 등록 실패: {type(exc).__name__}",
            },
            "request": None,
        }
    return {"attempt": attempt.as_dict(), "request": updated}


def _status_of(row: dict[str, Any]) -> str:
    status = str(row.get("status") or STATUS_REQUESTED).strip().lower()
    if status == STATUS_REJECTED:
        return STATUS_CANCELLED
    if status not in STATUS_LABELS:
        return STATUS_REQUESTED
    return status


def normalize_redemption(row: dict[str, Any]) -> dict[str, Any]:
    """앱·관리자 화면이 같은 모양으로 읽도록 교환 요청 한 건을 정리합니다."""
    status = _status_of(row)
    return {
        "request_id": row.get("request_id"),
        "nickname": row.get("nickname"),
        "reward_id": row.get("reward_id"),
        "reward_name": row.get("reward_name"),
        "cost_points": int(row.get("cost_points") or 0),
        "status": status,
        "status_label": STATUS_LABELS[status],
        "note": row.get("note"),
        "admin_note": row.get("admin_note"),
        "voucher_code": row.get("voucher_code"),
        "created_at": row.get("created_at"),
        "fulfilled_at": row.get("fulfilled_at"),
        "cancelled_at": row.get("cancelled_at"),
        "refunded_points": int(row.get("refunded_points") or 0),
    }


def _legacy_rows() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for raw in points.read_rows(points.MAX_POSTS):
        row = points.decode_row(raw)
        if row.get("type") != "redemption":
            continue
        items.append(
            {
                "request_id": row.get("request_id"),
                "account_key": f"legacy:{str(row.get('nickname') or '').lower()}",
                "nickname": row.get("nickname"),
                "reward_id": row.get("reward_id"),
                "reward_name": row.get("reward_name"),
                "cost_points": int(row.get("cost_points") or 0),
                "status": _status_of(row),
                "note": row.get("note"),
                "created_at": row.get("created_at"),
            }
        )
    return items


def list_redemptions(account: Account, limit: int = 20) -> list[dict[str, Any]]:
    capped = min(max(int(limit), 1), 50)
    if storage_mode() == MODE_TABLE:
        try:
            rows = (
                supabase.table(REDEMPTION_TABLE)
                .select("*")
                .eq("account_key", account.key)
                .limit(capped)
                .execute()
                .data
                or []
            )
            return [normalize_redemption(row) for row in rows]
        except Exception:  # noqa: BLE001
            pass
    items = [
        normalize_redemption(row)
        for row in _legacy_rows()
        if str(row.get("nickname") or "").lower() == account.nickname.lower()
    ]
    return items[:capped]


def wallet(account: Account, limit: int = 20) -> dict[str, Any]:
    """내 기프티콘 보관함 — 상태별 묶음과 요약을 함께 돌려줍니다."""
    items = list_redemptions(account, limit)
    grouped = {status: [] for status in STATUS_LABELS}
    for item in items:
        grouped.setdefault(item["status"], []).append(item)
    return {
        "storage": storage_mode(),
        "voucher_fields": voucher_columns_ready(),
        "items": items,
        "groups": grouped,
        "counts": {
            "total": len(items),
            "requested": len(grouped.get(STATUS_REQUESTED, [])),
            "fulfilled": len(grouped.get(STATUS_FULFILLED, [])),
            "cancelled": len(grouped.get(STATUS_CANCELLED, [])),
        },
        "points": max(0, points.balance(account)),
        "notice": (
            "발송 완료된 기프티콘은 바코드/핀 번호를 복사해 사용할 수 있습니다. "
            "게임 칩으로는 교환할 수 없습니다."
        ),
    }


def list_all(status: str | None = None, limit: int = 100) -> dict[str, Any]:
    """관리자용: 모든 교환 요청을 최신순으로 봅니다(status 필터)."""
    capped = min(max(int(limit), 1), 500)
    wanted = str(status or "pending").strip().lower()
    if wanted in ("", "all"):
        wanted = ""
    if wanted in ("pending", "requested", "waiting"):
        wanted = STATUS_REQUESTED
    if wanted in ("cancel", "cancelled", "rejected", "refunded"):
        wanted = STATUS_CANCELLED
    if wanted and wanted not in STATUS_LABELS:
        raise ValueError("status는 pending, fulfilled, cancelled 중 하나여야 합니다.")

    mode = storage_mode()
    items: list[dict[str, Any]] = []
    if mode == MODE_TABLE:
        try:
            rows = (
                supabase.table(REDEMPTION_TABLE)
                .select("*")
                .limit(capped if not wanted else min(500, capped * 5))
                .execute()
                .data
                or []
            )
        except Exception:  # noqa: BLE001
            rows = []
        for row in rows:
            item = normalize_redemption(row)
            item["account_key"] = row.get("account_key")
            item["nickname"] = row.get("nickname")
            items.append(item)
    else:
        for row in _legacy_rows():
            item = normalize_redemption(row)
            item["account_key"] = row.get("account_key")
            item["nickname"] = row.get("nickname")
            items.append(item)

    items.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
    counts: dict[str, int] = {status: 0 for status in STATUS_LABELS}
    for item in items:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    if wanted:
        items = [item for item in items if item["status"] == wanted]
    return {
        "storage": mode,
        "voucher_fields": voucher_columns_ready(),
        "filter": wanted or "all",
        "items": items[:capped],
        "counts": counts,
    }


def _fetch(request_id: str) -> dict[str, Any]:
    if storage_mode() != MODE_TABLE:
        raise StorageUnavailable(
            "기프티콘 발송 처리는 supabase_phase2.sql 실행 후 사용할 수 있습니다."
        )
    rows = (
        supabase.table(REDEMPTION_TABLE)
        .select("*")
        .eq("request_id", str(request_id))
        .limit(1)
        .execute()
        .data
        or []
    )
    if not rows:
        raise RedemptionNotFound("교환 요청을 찾을 수 없습니다.")
    return dict(rows[0])


def fulfill(
    request_id: str,
    voucher_code: str,
    note: str | None = None,
    *,
    actor: str | None = None,
) -> dict[str, Any]:
    """상품권 핀/바코드 번호를 등록하고 발송 완료로 바꿉니다."""
    code = str(voucher_code or "").strip()
    if len(code) < 4:
        raise ValueError("상품권 번호는 4자 이상이어야 합니다.")
    if storage_mode() == MODE_TABLE and not voucher_columns_ready():
        raise StorageUnavailable(
            "상품권 번호를 저장하려면 supabase_phase3.sql을 먼저 실행해 주세요."
        )
    row = _fetch(request_id)
    status = _status_of(row)
    if status == STATUS_FULFILLED:
        raise RedemptionStateError("이미 발송 완료된 요청입니다.")
    if status == STATUS_CANCELLED:
        raise RedemptionStateError("취소/환불된 요청은 발송할 수 없습니다.")

    payload = {
        "status": STATUS_FULFILLED,
        "voucher_code": code,
        "admin_note": (note or "").strip()[:200] or None,
        "fulfilled_at": _now_iso(),
        "reviewed_at": _now_iso(),
        "reviewed_by": actor,
    }
    updated = (
        supabase.table(REDEMPTION_TABLE)
        .update(payload)
        .eq("request_id", str(request_id))
        .execute()
        .data
        or []
    )
    return normalize_redemption({**row, **payload, **(updated[0] if updated else {})})


def cancel(
    request_id: str,
    reason: str,
    *,
    actor: str | None = None,
) -> dict[str, Any]:
    """교환 요청을 취소하고 차감했던 리워드 포인트를 환불합니다."""
    row = _fetch(request_id)
    status = _status_of(row)
    if status == STATUS_CANCELLED:
        return {**normalize_redemption(row), "refunded": int(row.get("refunded_points") or 0), "already": True}
    if status == STATUS_FULFILLED:
        raise RedemptionStateError(
            "이미 발송 완료된 요청은 취소할 수 없습니다. 포인트 환불이 필요하면 관리자 조정을 사용해 주세요."
        )

    cost = int(row.get("cost_points") or 0)
    account = Account(
        key=str(row.get("account_key") or ""),
        nickname=str(row.get("nickname") or row.get("account_key") or ""),
    )
    refunded = 0
    if cost > 0:
        try:
            points.append_points(
                account,
                cost,
                ACTION_REFUND,
                reason=f"기프티콘 교환 취소 환불 · {row.get('reward_name') or row.get('reward_id')}",
                stage="refund",
                dedupe_key=f"reward-cancel:{request_id}",
                enforce_limits=False,
                metadata={"request_id": request_id, "reward_id": row.get("reward_id")},
            )
            refunded = cost
        except points.DuplicateEntry:
            # 앞선 시도에서 이미 환불된 요청입니다(재시도 안전).
            refunded = cost
        except Exception as exc:  # noqa: BLE001
            raise RefundFailed(f"포인트 환불에 실패했습니다: {exc}") from exc

    payload: dict[str, Any] = {
        "status": STATUS_CANCELLED,
        "admin_note": (reason or "").strip()[:200] or None,
        "cancelled_at": _now_iso(),
        "reviewed_at": _now_iso(),
        "reviewed_by": actor,
        "refunded_points": refunded,
    }
    if storage_mode() == MODE_TABLE and voucher_columns_ready():
        (
            supabase.table(REDEMPTION_TABLE)
            .update(payload)
            .eq("request_id", str(request_id))
            .execute()
        )
    elif storage_mode() == MODE_TABLE:
        # 3단계 SQL 이전이라도 상태만은 바꿀 수 있게 합니다.
        (
            supabase.table(REDEMPTION_TABLE)
            .update({"status": STATUS_CANCELLED, "note": payload["admin_note"]})
            .eq("request_id", str(request_id))
            .execute()
        )
    return {
        **normalize_redemption({**row, **payload}),
        "refunded": refunded,
        "already": False,
        "profile": points.profile(account),
    }
