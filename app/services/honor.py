"""명예/자랑 상점(honor shop) — 게임 칩으로 칭호·프로필 프레임·부스트를 삽니다.

칩은 이 상점에서만 소비되며, 산 아이템은 리워드 포인트나 현금 가치가 없습니다.
(계정 표시용 장식 + 광고 제거 같은 편의 기능뿐입니다.)

저장
- `supabase_phase2.sql`의 `user_honor_items` 테이블.
- SQL을 아직 실행하지 않았으면 프로세스 메모리에 같은 형태로 보관합니다.

아이템 종류
- title: 프로필에 표시하는 칭호(한 번에 하나만 장착)
- frame: 프로필 테두리 장식(한 번에 하나만 장착)
- boost: 기간형 편의 기능(광고 제거 1일권) — 장착 개념 없이 구매 즉시 적용
"""

from __future__ import annotations

import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.database import supabase_admin as supabase
from app.services import chips
from app.services.points import Account

HONOR_TABLE = "user_honor_items"

MODE_TABLE = "table"
MODE_MEMORY = "memory"
_PROBE_RETRY_SECONDS = 60.0

ITEM_TITLE = "title"
ITEM_FRAME = "frame"
ITEM_BOOST = "boost"
EQUIPPABLE_TYPES = (ITEM_TITLE, ITEM_FRAME)


class UnknownItem(Exception):
    """상점에 없는 아이템입니다."""


class AlreadyOwned(Exception):
    """이미 보유한(또는 사용 기간이 남은) 아이템입니다."""


class NotOwned(Exception):
    """보유하지 않은 아이템은 장착할 수 없습니다."""


CATALOG: tuple[dict[str, Any], ...] = (
    {
        "id": "title_arcade_king",
        "name": "주간 아케이드 왕",
        "emoji": "👑",
        "type": ITEM_TITLE,
        "price_chips": 800,
        "duration_days": 7,
        "description": "일주일 동안 프로필에 아케이드 왕 칭호를 답니다.",
    },
    {
        "id": "title_profit_master",
        "name": "수익 인증 마스터",
        "emoji": "📈",
        "type": ITEM_TITLE,
        "price_chips": 600,
        "duration_days": None,
        "description": "수익 인증 피드에서 가장 눈에 띄는 칭호입니다.",
    },
    {
        "id": "title_chip_baron",
        "name": "칩 백작",
        "emoji": "🎩",
        "type": ITEM_TITLE,
        "price_chips": 450,
        "duration_days": None,
        "description": "꾸준히 아케이드를 즐긴 사람만 살 수 있는 칭호입니다.",
    },
    {
        "id": "frame_diamond",
        "name": "다이아 손",
        "emoji": "💎",
        "type": ITEM_FRAME,
        "price_chips": 500,
        "duration_days": None,
        "description": "프로필 테두리를 다이아몬드 색으로 꾸밉니다.",
    },
    {
        "id": "frame_gold",
        "name": "골드 링",
        "emoji": "🏅",
        "type": ITEM_FRAME,
        "price_chips": 300,
        "duration_days": None,
        "description": "금색 프로필 테두리로 눈에 띄게 보여 줍니다.",
    },
    {
        "id": "boost_no_ads_1d",
        "name": "광고 제거 1일권",
        "emoji": "🛡️",
        "type": ITEM_BOOST,
        "price_chips": 150,
        "duration_days": 1,
        "description": "24시간 동안 앱의 배너·전면 광고를 표시하지 않습니다.",
    },
)

_CATALOG_BY_ID = {item["id"]: item for item in CATALOG}

_state_lock = threading.Lock()
_probe: dict[str, Any] = {"mode": "unknown", "checked_at": 0.0, "next_probe_at": 0.0}
_memory_lock = threading.RLock()
_memory: dict[tuple[str, str], dict[str, Any]] = {}


# ---------------------------------------------------------------------------
# 저장 모드
# ---------------------------------------------------------------------------


def storage_mode(force: bool = False) -> str:
    now = time.monotonic()
    with _state_lock:
        mode = _probe["mode"]
        if force:
            mode = "unknown"
        if mode in (MODE_TABLE, MODE_MEMORY) and now < float(_probe["next_probe_at"]):
            return str(mode)
    detected = MODE_TABLE
    try:
        supabase.table(HONOR_TABLE).select("item_id").limit(1).execute()
    except Exception:  # noqa: BLE001 - SQL 미적용 환경
        detected = MODE_MEMORY
    with _state_lock:
        _probe["mode"] = detected
        _probe["checked_at"] = now
        _probe["next_probe_at"] = now + _PROBE_RETRY_SECONDS
    return detected


def reset_runtime_state() -> None:
    with _state_lock:
        _probe["mode"] = "unknown"
        _probe["next_probe_at"] = 0.0
    with _memory_lock:
        _memory.clear()


def storage_detail() -> dict[str, Any]:
    return {
        "mode": storage_mode(),
        "table": HONOR_TABLE,
        "items": len(CATALOG),
        "equippable_types": list(EQUIPPABLE_TYPES),
    }


# ---------------------------------------------------------------------------
# 공통
# ---------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _item(item_id: str) -> dict[str, Any]:
    item = _CATALOG_BY_ID.get(str(item_id or "").strip())
    if item is None:
        raise UnknownItem(item_id)
    return item


def _is_active(row: dict[str, Any]) -> bool:
    expires_at = _parse(row.get("expires_at"))
    return expires_at is None or expires_at > _now()


def _normalize(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "account_key": str(row.get("account_key") or ""),
        "item_id": str(row.get("item_id") or ""),
        "equipped": bool(row.get("equipped")),
        "price_paid": int(row.get("price_paid") or 0),
        "purchase_key": row.get("purchase_key"),
        "unlocked_at": row.get("unlocked_at"),
        "expires_at": row.get("expires_at"),
    }


def _rows(account: Account) -> list[dict[str, Any]]:
    if storage_mode() == MODE_TABLE:
        try:
            rows = (
                supabase.table(HONOR_TABLE)
                .select("account_key,item_id,equipped,price_paid,purchase_key,unlocked_at,expires_at")
                .eq("account_key", account.key)
                .execute()
                .data
                or []
            )
            return [_normalize(row) for row in rows]
        except Exception:  # noqa: BLE001 - 테이블이 사라진 경우 메모리로
            pass
    with _memory_lock:
        return [
            dict(row)
            for (key, _), row in _memory.items()
            if key == account.key
        ]


def _save(account: Account, row: dict[str, Any]) -> None:
    if storage_mode() == MODE_TABLE:
        try:
            payload = {**row, "account_key": account.key}
            existing = (
                supabase.table(HONOR_TABLE)
                .select("item_id")
                .eq("account_key", account.key)
                .eq("item_id", row["item_id"])
                .limit(1)
                .execute()
                .data
                or []
            )
            if existing:
                supabase.table(HONOR_TABLE).update(payload).eq("account_key", account.key).eq(
                    "item_id", row["item_id"]
                ).execute()
            else:
                supabase.table(HONOR_TABLE).insert(payload).execute()
            return
        except Exception:  # noqa: BLE001 - SQL 미적용/일시 오류는 메모리로
            pass
    with _memory_lock:
        _memory[(account.key, row["item_id"])] = {**row, "account_key": account.key}


# ---------------------------------------------------------------------------
# 조회 / 구매 / 장착
# ---------------------------------------------------------------------------


def overview(account: Account) -> dict[str, Any]:
    """상점 목록과 내 보유·장착 상태를 돌려줍니다."""
    chip_balance = chips.balance(account)
    rows = _rows(account)
    by_item = {row["item_id"]: row for row in rows}
    items: list[dict[str, Any]] = []
    for item in CATALOG:
        row = by_item.get(item["id"])
        active = bool(row) and _is_active(row or {})
        items.append(
            {
                **item,
                "owned": active,
                "equipped": bool(row and row.get("equipped") and active),
                "expires_at": row.get("expires_at") if active else None,
                "affordable": chip_balance >= int(item["price_chips"]),
            }
        )
    return {
        "chips": chip_balance,
        "storage": {"chips": chips.storage_mode(), "honor": storage_mode()},
        "items": items,
        "equipped": equipped_summary(account),
    }


def equipped_summary(account: Account) -> dict[str, Any]:
    """프로필에 표시할 장착 칭호·프레임과 활성 부스트 요약."""
    rows = _rows(account)
    equipped: dict[str, Any] = {ITEM_TITLE: None, ITEM_FRAME: None}
    boosts: list[dict[str, Any]] = []
    for row in rows:
        item = _CATALOG_BY_ID.get(row["item_id"])
        if item is None or not _is_active(row):
            continue
        if item["type"] == ITEM_BOOST:
            boosts.append(
                {
                    "id": item["id"],
                    "name": item["name"],
                    "emoji": item["emoji"],
                    "expires_at": row.get("expires_at"),
                }
            )
        elif row.get("equipped") and item["type"] in equipped:
            equipped[item["type"]] = {
                "id": item["id"],
                "name": item["name"],
                "emoji": item["emoji"],
                "expires_at": row.get("expires_at"),
            }
    return {
        "title": equipped[ITEM_TITLE],
        "frame": equipped[ITEM_FRAME],
        "boosts": boosts,
        "ad_free": any(boost["id"] == "boost_no_ads_1d" for boost in boosts),
    }


def unlock(account: Account, item_id: str, request_id: str | None = None) -> dict[str, Any]:
    """칩으로 아이템을 삽니다. 부족하면 `chips.InsufficientChips`."""
    item = _item(item_id)
    # 시작 칩을 아직 받지 않은 계정도 상점을 바로 쓸 수 있게 합니다.
    chips.ensure_starter(account)
    existing = next((row for row in _rows(account) if row["item_id"] == item["id"]), None)
    if existing and _is_active(existing) and item["duration_days"] is None:
        raise AlreadyOwned(item["id"])

    price = int(item["price_chips"])
    purchase_key = f"honor:{account.key}:{item['id']}:{request_id or uuid.uuid4().hex}"
    try:
        outcome = chips.append(
            account,
            -price,
            "honor_purchase",
            reason=f"명예 상점 · {item['name']}",
            min_balance=0,
            dedupe_key=purchase_key,
            metadata={"item_id": item["id"], "item_type": item["type"]},
        )
    except chips.DuplicateChipEntry as exc:
        raise AlreadyOwned(item["id"]) from exc

    now = _now()
    expires_at = (
        now + timedelta(days=int(item["duration_days"]))
        if item["duration_days"] is not None
        else None
    )
    # 기간형 아이템을 다시 사면 남은 기간에 이어 붙입니다.
    if existing and item["duration_days"] is not None and _is_active(existing):
        base = _parse(existing.get("expires_at")) or now
        expires_at = base + timedelta(days=int(item["duration_days"]))
    row = {
        "item_id": item["id"],
        "equipped": bool(existing and existing.get("equipped")) if item["type"] in EQUIPPABLE_TYPES else False,
        "price_paid": price,
        "purchase_key": purchase_key,
        "unlocked_at": now.isoformat(),
        "expires_at": expires_at.isoformat() if expires_at else None,
    }
    try:
        _save(account, row)
    except Exception:  # noqa: BLE001 - 저장 실패 시 칩을 돌려줍니다.
        chips.append(
            account,
            price,
            "honor_refund",
            reason="명예 상점 저장 실패 환불",
            dedupe_key=f"{purchase_key}:refund",
            metadata={"item_id": item["id"]},
        )
        raise

    summary = overview(account)
    return {
        "item": next(entry for entry in summary["items"] if entry["id"] == item["id"]),
        "spent_chips": price,
        "chips": outcome.balance,
        "equipped": summary["equipped"],
    }


def grant(
    account: Account,
    item_id: str,
    *,
    days: int | None = None,
    source: str = "grant",
    equipped: bool = True,
) -> dict[str, Any]:
    """칩을 받지 않고 아이템을 선물합니다(주간 랭킹 우승 칭호 등).

    기간형 아이템이 이미 남아 있으면 남은 기간에 이어 붙입니다.
    """
    item = _item(item_id)
    now = _now()
    duration = days if days is not None else item["duration_days"]
    expires_at = (
        now + timedelta(days=int(duration)) if duration is not None else None
    )
    rows = _rows(account)
    existing = next((row for row in rows if row["item_id"] == item["id"]), None)
    if existing and duration is not None and _is_active(existing):
        base = _parse(existing.get("expires_at")) or now
        expires_at = base + timedelta(days=int(duration))

    if equipped and item["type"] in EQUIPPABLE_TYPES:
        for other in rows:
            other_item = _CATALOG_BY_ID.get(other["item_id"])
            if (
                other["item_id"] != item["id"]
                and other.get("equipped")
                and other_item
                and other_item["type"] == item["type"]
            ):
                _save(account, {**other, "equipped": False})

    row = {
        "item_id": item["id"],
        "equipped": bool(equipped and item["type"] in EQUIPPABLE_TYPES),
        "price_paid": 0,
        "purchase_key": f"{source}:{account.key}:{item['id']}:{now.strftime('%Y%m%d%H%M')}",
        "unlocked_at": now.isoformat(),
        "expires_at": expires_at.isoformat() if expires_at else None,
    }
    _save(account, row)
    summary = overview(account)
    return {
        "item": next(entry for entry in summary["items"] if entry["id"] == item["id"]),
        "equipped": summary["equipped"],
        "chips": summary["chips"],
        "granted": True,
        "source": source,
    }


def equip(account: Account, item_id: str, equipped: bool = True) -> dict[str, Any]:
    """칭호/프레임을 장착하거나 해제합니다. 같은 종류는 하나만 장착됩니다."""
    item = _item(item_id)
    if item["type"] not in EQUIPPABLE_TYPES:
        raise UnknownItem(item["id"])
    row = next((entry for entry in _rows(account) if entry["item_id"] == item["id"]), None)
    if row is None or not _is_active(row):
        raise NotOwned(item["id"])

    if equipped:
        for other in _rows(account):
            if other["item_id"] == item["id"] or not other.get("equipped"):
                continue
            other_item = _CATALOG_BY_ID.get(other["item_id"])
            if other_item and other_item["type"] == item["type"]:
                _save(account, {**other, "equipped": False})
    _save(account, {**row, "equipped": bool(equipped)})

    summary = overview(account)
    return {
        "item": next(entry for entry in summary["items"] if entry["id"] == item["id"]),
        "equipped": summary["equipped"],
    }
