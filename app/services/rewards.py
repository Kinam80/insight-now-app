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
from app.services import points
from app.services.points import Account

REDEMPTION_TABLE = "reward_redemptions"

MODE_TABLE = "table"
MODE_LEGACY = "legacy"
_PROBE_RETRY_SECONDS = 60.0

STATUS_REQUESTED = "requested"
STATUS_FULFILLED = "fulfilled"
STATUS_REJECTED = "rejected"


class UnknownReward(Exception):
    """카탈로그에 없는 기프티콘입니다."""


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


def storage_detail() -> dict[str, Any]:
    return {
        "mode": storage_mode(),
        "table": REDEMPTION_TABLE,
        "items": len(CATALOG),
        "currency": "reward_points",
        "accepts_game_chips": False,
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

    return {
        "request": {key: row[key] for key in row if key != "account_key"},
        "spent_points": cost,
        "profile": points.profile(account, outcome.balance),
        "notice": "접수되었습니다. 관리자 확인 후 상품권을 전달해 드립니다.",
    }


def list_redemptions(account: Account, limit: int = 20) -> list[dict[str, Any]]:
    capped = min(max(int(limit), 1), 50)
    if storage_mode() == MODE_TABLE:
        try:
            rows = (
                supabase.table(REDEMPTION_TABLE)
                .select("request_id,reward_id,reward_name,cost_points,status,note,created_at")
                .eq("account_key", account.key)
                .limit(capped)
                .execute()
                .data
                or []
            )
            return [dict(row) for row in rows]
        except Exception:  # noqa: BLE001
            pass
    items: list[dict[str, Any]] = []
    for raw in points.read_rows(points.MAX_POSTS):
        row = points.decode_row(raw)
        if row.get("type") != "redemption":
            continue
        if str(row.get("nickname") or "").lower() != account.nickname.lower():
            continue
        items.append(
            {
                "request_id": row.get("request_id"),
                "reward_id": row.get("reward_id"),
                "reward_name": row.get("reward_name"),
                "cost_points": int(row.get("cost_points") or 0),
                "status": row.get("status") or STATUS_REQUESTED,
                "note": row.get("note"),
                "created_at": row.get("created_at"),
            }
        )
    return items[:capped]
