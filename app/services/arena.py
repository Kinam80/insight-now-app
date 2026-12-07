"""캐릭터 · 장비 · 강화 · 아레나 대전 — 게임 칩만 쓰는 성장형 배틀 콘텐츠.

5단계의 목적
- 아케이드에서 딴 게임 칩을 **캐릭터 성장**으로 소비하는 두 번째 칩 싱크를 만듭니다.
- 장비 구매 → 장착 → 강화(+1~+10) → AI/PvP 대전 → 레이팅·리더보드로 이어지는
  반복 루프를 제공합니다.

재화 원칙
- 모든 비용과 보상은 게임 칩(`app/services/chips.py`)으로만 처리합니다.
  리워드 포인트 원장(`point_ledger`)에는 어떤 행도 쓰지 않습니다.
- 칩은 여전히 현금·상품권·리워드 포인트로 환전할 수 없습니다.

저장
- `supabase_phase5.sql`을 실행한 환경: `arena_characters` · `arena_inventory` ·
  `arena_battles` 테이블을 사용합니다.
- 아직 SQL을 실행하지 않은 환경: 프로세스 메모리에 같은 형태로 보관합니다.
  앱은 어느 쪽이든 동일하게 동작하며 `/api/chat/community/phase5/health`가 모드를 알려 줍니다.

서버 권위
- 캐릭터 스탯은 저장값이 아니라 **기본값 + 장착 장비 + 강화 레벨**로 매번 계산합니다.
  (장비를 바꾸면 다음 대전부터 즉시 반영되고, 저장값이 어긋날 여지가 없습니다.)
- 대전 결과·데미지·크리티컬은 모두 서버 난수로만 정해집니다. 앱은 기록을 그립니다.
- 칩 차감/지급은 dedupe 키로 한 번만 기록되므로 응답이 유실되어 같은 요청이
  다시 와도 칩이 두 번 오가지 않습니다.
"""

from __future__ import annotations

import math
import random
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.database import supabase_admin as supabase
from app.services import arcade_engine, chips, stage_catalog
from app.services.points import Account

CHARACTER_TABLE = "arena_characters"
INVENTORY_TABLE = "arena_inventory"
BATTLE_TABLE = "arena_battles"

MODE_TABLE = "table"
MODE_MEMORY = "memory"
_PROBE_RETRY_SECONDS = 60.0
KST = timezone(timedelta(hours=9))

# ---------------------------------------------------------------------------
# 캐릭터 · 장비 정의
# ---------------------------------------------------------------------------

SLOT_WEAPON = "weapon"
SLOT_ARMOR = "armor"
SLOT_ACCESSORY = "accessory"
EQUIP_SLOTS: tuple[str, ...] = (SLOT_WEAPON, SLOT_ARMOR, SLOT_ACCESSORY)
SLOT_LABELS: dict[str, str] = {
    SLOT_WEAPON: "무기",
    SLOT_ARMOR: "방어구",
    SLOT_ACCESSORY: "장신구",
}

BASE_STATS: dict[str, int] = {"attack": 14, "defense": 6, "hp": 120, "crit": 10}
STAT_LABELS: dict[str, str] = {
    "attack": "공격력",
    "defense": "방어력",
    "hp": "체력",
    "crit": "치명타",
}
CRIT_CAP = 60
START_RATING = 1000

EQUIPMENT_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "id": "weapon_branch",
        "name": "튼튼한 나뭇가지",
        "emoji": "🪵",
        "slot": SLOT_WEAPON,
        "tier": 1,
        "price_chips": 250,
        "stats": {"attack": 4},
        "enhance_per_level": {"attack": 2},
        "description": "처음 아레나에 나선 초보에게 어울리는 무기입니다.",
    },
    {
        "id": "weapon_steel",
        "name": "강철 장검",
        "emoji": "⚔️",
        "slot": SLOT_WEAPON,
        "tier": 2,
        "price_chips": 900,
        "stats": {"attack": 9},
        "enhance_per_level": {"attack": 3},
        "description": "균형 잡힌 중급 무기. 강화 효율이 좋습니다.",
    },
    {
        "id": "weapon_meteor",
        "name": "유성 대검",
        "emoji": "🌠",
        "slot": SLOT_WEAPON,
        "tier": 3,
        "price_chips": 2400,
        "stats": {"attack": 17},
        "enhance_per_level": {"attack": 5},
        "description": "아레나 상위권의 상징. 한 방이 무겁습니다.",
    },
    {
        "id": "armor_leather",
        "name": "가죽 조끼",
        "emoji": "🥋",
        "slot": SLOT_ARMOR,
        "tier": 1,
        "price_chips": 250,
        "stats": {"defense": 3, "hp": 10},
        "enhance_per_level": {"defense": 1, "hp": 5},
        "description": "가볍지만 든든한 기본 방어구입니다.",
    },
    {
        "id": "armor_chain",
        "name": "사슬 갑옷",
        "emoji": "🛡️",
        "slot": SLOT_ARMOR,
        "tier": 2,
        "price_chips": 900,
        "stats": {"defense": 7, "hp": 30},
        "enhance_per_level": {"defense": 2, "hp": 10},
        "description": "긴 싸움에 강한 중급 방어구입니다.",
    },
    {
        "id": "armor_dragon",
        "name": "용비늘 판금",
        "emoji": "🐉",
        "slot": SLOT_ARMOR,
        "tier": 3,
        "price_chips": 2400,
        "stats": {"defense": 13, "hp": 60},
        "enhance_per_level": {"defense": 4, "hp": 20},
        "description": "용의 비늘로 만든 최상급 판금입니다.",
    },
    {
        "id": "accessory_luck",
        "name": "행운의 반지",
        "emoji": "💍",
        "slot": SLOT_ACCESSORY,
        "tier": 1,
        "price_chips": 350,
        "stats": {"crit": 4},
        "enhance_per_level": {"crit": 1},
        "description": "치명타 확률을 올려 주는 기본 장신구입니다.",
    },
    {
        "id": "accessory_storm",
        "name": "번개의 목걸이",
        "emoji": "📿",
        "slot": SLOT_ACCESSORY,
        "tier": 2,
        "price_chips": 1000,
        "stats": {"crit": 6, "attack": 2},
        "enhance_per_level": {"crit": 2, "attack": 1},
        "description": "공격과 치명타를 함께 올려 줍니다.",
    },
    {
        "id": "accessory_abyss",
        "name": "심연의 부적",
        "emoji": "🔮",
        "slot": SLOT_ACCESSORY,
        "tier": 3,
        "price_chips": 2600,
        "stats": {"crit": 9, "hp": 20},
        "enhance_per_level": {"crit": 2, "hp": 10},
        "description": "치명타에 모든 것을 건 상위 장신구입니다.",
    },
)
_CATALOG_BY_ID = {item["id"]: item for item in EQUIPMENT_CATALOG}

# ---------------------------------------------------------------------------
# 강화
# ---------------------------------------------------------------------------

ENHANCE_MAX_LEVEL = 10
# +1 ~ +10 도전 성공 확률(레벨이 오를수록 급격히 어려워집니다).
ENHANCE_SUCCESS_RATES: tuple[float, ...] = (
    0.95,
    0.90,
    0.85,
    0.78,
    0.70,
    0.60,
    0.50,
    0.38,
    0.26,
    0.15,
)
# +1 ~ +10 도전 비용의 기준값(1티어). 티어가 높을수록 비쌉니다.
ENHANCE_COST_TABLE: tuple[int, ...] = (40, 70, 120, 200, 320, 480, 700, 1000, 1400, 1900)
TIER_COST_FACTOR: dict[int, float] = {1: 1.0, 2: 1.8, 3: 2.8}
# 실패해도 레벨이 내려가지 않습니다(재화만 소모). 대신 확률이 크게 낮아집니다.
ENHANCE_DOWNGRADE_ON_FAIL = False

# ---------------------------------------------------------------------------
# 대전
# ---------------------------------------------------------------------------

ARENA_MIN_WAGER = 5
# 실제 상한은 참가자의 보유 칩 전액입니다. 값은 아케이드와 같은 기술적 안전 상한입니다.
ARENA_MAX_WAGER = arcade_engine.TECHNICAL_MAX_WAGER
BATTLE_MAX_TURNS = 40
CRIT_DAMAGE_MULTIPLIER = 1.6
# 공격 1회가 실제로 들어가는지(빗나감 10%)와 피해 편차(±25%)가 승패를 만듭니다.
MISS_RATE = 0.10
DAMAGE_SCALE = 1.9
DAMAGE_VARIANCE = 0.25
# 승리 보상 배율은 상대가 강할수록 커지도록 매 대전마다 계산합니다.
#   배율 = (기대 환수율 목표 - 무승부 확률) / 예상 승률
# 무승부는 원금을 돌려주므로 그만큼 승리 배율에서 빼야 기대값이 정확히 94%가 됩니다.
# 상대가 아주 약해 예상 승률이 94%를 넘으면 배율이 1.0 아래(예: 0.95배)로 내려갑니다.
# "이기면 무조건 이득"으로 두면 강한 캐릭터가 약한 봇을 상대로 칩을 계속 늘릴 수 있어,
# 어떤 장비 조합에서도 기대 환수율이 94%(100% 미만, 하우스 유리)를 넘지 않게 고정합니다.
REWARD_TARGET_RTP = 0.94
REWARD_MAX_MULTIPLIER = 4.0
# 배율 하한(안전장치). 0.94/예상승률은 승률이 1에 가까워도 0.50 아래로 내려가지 않습니다.
REWARD_MIN_MULTIPLIER = 0.5
ESTIMATION_SIMS = 240
PVP_DRAW_PAYOUT = 1.0
PVP_DAILY_PER_OPPONENT = 5

# ---------------------------------------------------------------------------
# 일일 도전 횟수(서버 기준 · KST 자정 초기화)
# ---------------------------------------------------------------------------
# 허수아비·AI·PvP 대전을 무제한으로 반복하면 기대 환수율이 100% 미만이어도
# 시간만 들이면 칩을 계속 늘릴 수 있습니다(채굴). 그래서 대전 자체에 하루 한도를 둡니다.
#   · 기본 무료 10회 + 광고 시청 1회당 +5회(하루 최대 5회 광고 = 최대 10+25회)
#   · 사용/충전 기록은 칩 원장(`chip_ledger`)에 delta 0 표식으로 남깁니다.
#     → 별도 테이블·마이그레이션 없이 서버 재시작에도 유지되고, dedupe 키로 중복이 막힙니다.
#     → 잔액 합계(delta 합)에는 영향이 없어 칩 경제는 그대로입니다.
DAILY_FREE_BATTLES = 10
AD_REFILL_BATTLES = 5
AD_REFILL_DAILY_MAX = 5
AD_REFILL_COOLDOWN_SECONDS = 15
QUOTA_BATTLE_ACTION = "arena_battle_entry"
QUOTA_REFILL_ACTION = "arena_ad_refill"
QUOTA_TIMEZONE = "Asia/Seoul"
RATING_K = 24
RATING_START = START_RATING

AI_BOTS: dict[str, dict[str, Any]] = {
    "easy": {
        "id": "easy",
        "name": "연습용 허수아비",
        "emoji": "🎯",
        "description": "느리고 약합니다. 기본 장비만으로도 이길 수 있습니다.",
        "stats": {"attack": 12, "defense": 5, "hp": 125, "crit": 8},
        "rating_win": 8,
        "rating_loss": -4,
        "rating_draw": 0,
    },
    "normal": {
        "id": "normal",
        "name": "아마추어 검객",
        "emoji": "🗡️",
        "description": "기본기를 갖춘 상대. 장비 한두 개가 필요합니다.",
        "stats": {"attack": 15, "defense": 8, "hp": 140, "crit": 10},
        "rating_win": 14,
        "rating_loss": -8,
        "rating_draw": 0,
    },
    "hard": {
        "id": "hard",
        "name": "아레나 챔피언",
        "emoji": "👑",
        "description": "중급 이상 장비와 강화가 없으면 이기기 어렵습니다.",
        "stats": {"attack": 24, "defense": 16, "hp": 220, "crit": 16},
        "rating_win": 22,
        "rating_loss": -14,
        "rating_draw": 0,
    },
}

# ---------------------------------------------------------------------------
# 예외
# ---------------------------------------------------------------------------


class ArenaError(Exception):
    """아레나 요청을 처리할 수 없습니다."""


class UnknownEquipment(ArenaError):
    """상점에 없는 장비입니다."""


class AlreadyOwned(ArenaError):
    """이미 보유한 장비입니다."""


class NotOwned(ArenaError):
    """보유하지 않은 장비입니다."""


class MaxEnhanceLevel(ArenaError):
    """이미 +10까지 강화했습니다."""


class OpponentNotFound(ArenaError):
    """대전 상대를 찾을 수 없습니다."""


class SelfBattle(ArenaError):
    """자기 자신과는 대전할 수 없습니다."""


class DailyOpponentLimit(ArenaError):
    """같은 상대와의 하루 대전 횟수를 넘었습니다."""


class DailyBattleLimit(ArenaError):
    """오늘 아레나 도전 횟수를 모두 썼습니다(광고 충전 필요)."""

    def __init__(self, status: dict[str, Any] | None = None) -> None:
        self.status = status or {}
        super().__init__(
            "오늘 무료 도전 횟수를 모두 사용했어요. "
            f"광고를 보고 도전권 +{AD_REFILL_BATTLES}회를 받아 보세요!"
        )


class AdRefillLimit(ArenaError):
    """오늘 광고로 받을 수 있는 도전권 충전 횟수를 모두 썼습니다."""

    def __init__(self, status: dict[str, Any] | None = None) -> None:
        self.status = status or {}
        super().__init__(
            f"오늘 광고 충전은 {AD_REFILL_DAILY_MAX}회까지 가능합니다. "
            "내일(KST 자정)에 다시 충전할 수 있어요."
        )


class AdRefillCooldown(ArenaError):
    """광고 충전 요청이 너무 잦습니다."""

    def __init__(self, retry_after: int, status: dict[str, Any] | None = None) -> None:
        self.retry_after = max(1, int(retry_after))
        self.status = status or {}
        super().__init__(
            f"광고 충전은 {AD_REFILL_COOLDOWN_SECONDS}초 간격으로 가능합니다. "
            f"{self.retry_after}초 후에 다시 시도해 주세요."
        )


class DuplicateAdRefill(ArenaError):
    """이미 도전권으로 바뀐 광고입니다."""


# ---------------------------------------------------------------------------
# 저장 상태
# ---------------------------------------------------------------------------

_state_lock = threading.Lock()
_probe: dict[str, Any] = {"mode": "unknown", "checked_at": 0.0, "next_probe_at": 0.0, "detail": None}
_memory_lock = threading.RLock()
_characters: dict[str, dict[str, Any]] = {}
_inventory: dict[tuple[str, str], dict[str, Any]] = {}
_battles: dict[str, dict[str, Any]] = {}


def storage_mode(force: bool = False) -> str:
    now = time.monotonic()
    with _state_lock:
        mode = _probe["mode"]
        if force:
            mode = "unknown"
        if mode in (MODE_TABLE, MODE_MEMORY) and now < float(_probe["next_probe_at"]):
            return str(mode)
    detected = MODE_TABLE
    detail: str | None = None
    try:
        supabase.table(CHARACTER_TABLE).select("account_key").limit(1).execute()
    except Exception as exc:  # noqa: BLE001 - SQL 미적용 환경
        detected = MODE_MEMORY
        detail = f"{type(exc).__name__}: {exc}"[:200]
    with _state_lock:
        _probe["mode"] = detected
        _probe["checked_at"] = now
        _probe["next_probe_at"] = now + _PROBE_RETRY_SECONDS
        _probe["detail"] = detail
    return detected


def reset_runtime_state() -> None:
    """테스트·진단용: 저장 모드 캐시와 메모리 상태를 비웁니다."""
    with _state_lock:
        _probe["mode"] = "unknown"
        _probe["next_probe_at"] = 0.0
        _probe["detail"] = None
    with _memory_lock:
        _characters.clear()
        _inventory.clear()
        _battles.clear()


def storage_detail() -> dict[str, Any]:
    mode = storage_mode()
    with _state_lock:
        detail = _probe.get("detail")
    return {
        "mode": mode,
        "tables": [CHARACTER_TABLE, INVENTORY_TABLE, BATTLE_TABLE],
        "fallback_reason": detail,
        "equipment_items": len(EQUIPMENT_CATALOG),
        "ai_bots": list(AI_BOTS),
        "enhance_max_level": ENHANCE_MAX_LEVEL,
        "daily_battles": {
            "free_per_day": DAILY_FREE_BATTLES,
            "ad_refill_amount": AD_REFILL_BATTLES,
            "ad_refill_daily_max": AD_REFILL_DAILY_MAX,
            "ad_refill_cooldown_seconds": AD_REFILL_COOLDOWN_SECONDS,
            "timezone": QUOTA_TIMEZONE,
            "storage": "chip_ledger_delta0",
        },
        "currency": "game_chips",
        "reward_points_used": False,
    }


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
        raise UnknownEquipment(item_id)
    return item


# ---------------------------------------------------------------------------
# 일일 도전 횟수 · 광고 충전
# ---------------------------------------------------------------------------


def _kst_day_start_utc() -> datetime:
    day = datetime.now(KST).date()
    return datetime.combine(day, datetime.min.time(), tzinfo=KST).astimezone(timezone.utc)


def _quota_rows(account: Account) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """오늘(KST) 사용한 도전권 기록과 광고 충전 기록을 최신순으로 돌려줍니다."""
    since = _kst_day_start_utc()
    battles = chips.action_events(account, [QUOTA_BATTLE_ACTION], since=since)
    refills = chips.action_events(account, [QUOTA_REFILL_ACTION], since=since)
    return battles, refills


def daily_status(account: Account) -> dict[str, Any]:
    """오늘 남은 아레나 도전 횟수와 광고 충전 상태입니다."""
    battles, refills = _quota_rows(account)
    used = len(battles)
    refills_today = len(refills)
    limit = DAILY_FREE_BATTLES + AD_REFILL_BATTLES * refills_today
    remaining = max(0, limit - used)
    cooldown = 0
    if refills:
        last = _parse(refills[0].get("created_at"))
        if last is not None:
            elapsed = (_now() - last).total_seconds()
            cooldown = max(0, int(math.ceil(AD_REFILL_COOLDOWN_SECONDS - elapsed)))
    refills_left = max(0, AD_REFILL_DAILY_MAX - refills_today)
    return {
        "date": datetime.now(KST).date().isoformat(),
        "timezone": QUOTA_TIMEZONE,
        "free_battles_per_day": DAILY_FREE_BATTLES,
        "daily_battles_used": used,
        "daily_battles_limit": limit,
        "daily_battles_remaining": remaining,
        "ad_refill_amount": AD_REFILL_BATTLES,
        "ad_refills_today": refills_today,
        "ad_refill_daily_max": AD_REFILL_DAILY_MAX,
        "ad_refill_remaining": refills_left,
        "ad_refill_cooldown_seconds": cooldown,
        "ad_refill_available": refills_left > 0 and cooldown == 0,
        "battle_limit_reached": remaining <= 0,
    }


def _consume_battle_ticket(
    account: Account, battle_id: str, kind: str, *, opponent: str
) -> dict[str, Any]:
    """대전 1회분 도전권을 소모하고, 소모 후 상태를 돌려줍니다.

    칩 원장에 delta 0 표식을 남기는 방식이라 별도 테이블 없이도 서버 재시작 뒤에도
    횟수가 유지되고, 같은 battle_id(앱의 request_id)로는 한 번만 차감됩니다.
    """
    status = daily_status(account)
    if status["daily_battles_remaining"] <= 0:
        raise DailyBattleLimit(status)
    try:
        chips.append(
            account,
            0,
            QUOTA_BATTLE_ACTION,
            reason="아레나 도전권 사용",
            game="arena",
            session_id=battle_id,
            stage="ticket",
            dedupe_key=f"arena:{account.key}:ticket:{battle_id}",
            metadata={"kind": kind, "opponent": opponent, "date": status["date"]},
        )
    except chips.DuplicateChipEntry:
        raise ArenaError("이미 처리된 대전 요청입니다. 새로 도전해 주세요.") from None
    return daily_status(account)


def refill_with_ad(
    account: Account, ad_session: str, ad_unit: str | None = None
) -> dict[str, Any]:
    """보상형 광고를 끝까지 본 뒤 도전권을 +5회 총전합니다.

    · 같은 광고 시청(ad_session)으로는 한 번만 총전됩니다.
    · 하루 최대 5회(최대 +25회), 연속 요청은 15초 쿨다운으로 막습니다.
    """
    session = " ".join(str(ad_session or "").split())
    if len(session) < 4:
        raise ArenaError("광고 시청 정보가 올바르지 않습니다. 광고를 다시 봐 주세요.")
    dedupe_key = f"arena:{account.key}:adrefill:{session}"
    # 같은 광고로 다시 요청한 경우가 쿨다운/상한보다 먼저 명확히 안내되게 합니다.
    if chips.has_dedupe(account, dedupe_key):
        raise DuplicateAdRefill("이미 도전권으로 바뀐 광고입니다. 새 광고를 보고 도전해 주세요.")
    status = daily_status(account)
    if status["ad_refills_today"] >= AD_REFILL_DAILY_MAX:
        raise AdRefillLimit(status)
    if status["ad_refill_cooldown_seconds"] > 0:
        raise AdRefillCooldown(status["ad_refill_cooldown_seconds"], status)
    try:
        outcome = chips.append(
            account,
            0,
            QUOTA_REFILL_ACTION,
            reason="아레나 도전권 광고 총전",
            game="arena",
            stage="refill",
            dedupe_key=dedupe_key,
            metadata={
                "ad_session": session,
                "ad_unit": ad_unit,
                "amount": AD_REFILL_BATTLES,
                "date": status["date"],
            },
        )
    except chips.DuplicateChipEntry:
        raise DuplicateAdRefill("이미 도전권으로 바뀐 광고입니다. 새 광고를 보고 도전해 주세요.") from None
    updated = daily_status(account)
    return {
        "awarded": AD_REFILL_BATTLES,
        "daily": updated,
        "chips": outcome.balance,
        "message": (
            f"광고 시청 완료! 도전권 +{AD_REFILL_BATTLES}회 총전 — "
            f"오늘 남은 도전 {updated['daily_battles_remaining']}회"
        ),
    }


def me(account: Account) -> dict[str, Any]:
    """앱 대전 탭이 쓰는 내 아레나 상태(캐릭터 요약 + 일일 도전권)."""
    character = _character_row(account)
    stats_view = effective_stats(account)
    return {
        "character": {
            **character,
            "stats": stats_view["stats"],
            "base_stats": stats_view["base"],
            "equipment_bonus": stats_view["equipment"],
        },
        "equipped_ids": stats_view["equipped_ids"],
        "daily": daily_status(account),
        "chips": chips.balance(account),
        "storage": {"arena": storage_mode(), "chips": chips.storage_mode()},
        "currency": "game_chips",
    }


# ---------------------------------------------------------------------------
# 캐릭터
# ---------------------------------------------------------------------------


def _character_row(account: Account) -> dict[str, Any]:
    """캐릭터 행을 읽고, 없으면 기본 캐릭터를 만들어 저장합니다."""
    if storage_mode() == MODE_TABLE:
        try:
            rows = (
                supabase.table(CHARACTER_TABLE)
                .select(
                    "account_key,nickname,name,rating,wins,losses,draws,chips_won,chips_lost,created_at,updated_at"
                )
                .eq("account_key", account.key)
                .limit(1)
                .execute()
                .data
                or []
            )
            if rows:
                return _normalize_character(rows[0])
        except Exception:  # noqa: BLE001 - 테이블이 사라진 경우 메모리로
            pass
    with _memory_lock:
        row = _characters.get(account.key)
        if row is not None:
            return dict(row)
    created = _normalize_character(
        {
            "account_key": account.key,
            "nickname": account.nickname,
            "name": account.nickname,
            "rating": START_RATING,
        }
    )
    _save_character(account, created)
    return created


def _normalize_character(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "account_key": str(row.get("account_key") or ""),
        "nickname": str(row.get("nickname") or ""),
        "name": str(row.get("name") or row.get("nickname") or "이름 없는 검객"),
        "rating": int(row.get("rating") or START_RATING),
        "wins": int(row.get("wins") or 0),
        "losses": int(row.get("losses") or 0),
        "draws": int(row.get("draws") or 0),
        "chips_won": int(row.get("chips_won") or 0),
        "chips_lost": int(row.get("chips_lost") or 0),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }


def _row_payload(payload: dict[str, Any], allowed: tuple[str, ...]) -> dict[str, Any]:
    """DB에 보낼 컬럼만 골라내고 None 값을 버립니다.

    PostgREST에 `created_at: null`을 그대로 보내면 `not null default now()` 컬럼에
    NULL이 들어가 insert 전체가 실패합니다(quiet fallback으로 원인이 가려졌습니다).
    값이 없는 컬럼은 아예 빼서 DB 기본값을 쓰게 합니다.
    """
    return {key: value for key, value in payload.items() if key in allowed and value is not None}


_CHARACTER_COLUMNS = (
    "account_key",
    "nickname",
    "name",
    "rating",
    "wins",
    "losses",
    "draws",
    "chips_won",
    "chips_lost",
    "created_at",
    "updated_at",
)
_ITEM_COLUMNS = (
    "account_key",
    "item_id",
    "enhance_level",
    "equipped",
    "acquired_at",
    "updated_at",
)


def _save_character(account: Account, row: dict[str, Any]) -> None:
    full = {**row, "account_key": account.key, "updated_at": _now().isoformat()}
    payload = _row_payload(full, _CHARACTER_COLUMNS)
    if storage_mode() == MODE_TABLE:
        try:
            existing = (
                supabase.table(CHARACTER_TABLE)
                .select("account_key")
                .eq("account_key", account.key)
                .limit(1)
                .execute()
                .data
                or []
            )
            if existing:
                supabase.table(CHARACTER_TABLE).update(payload).eq(
                    "account_key", account.key
                ).execute()
            else:
                supabase.table(CHARACTER_TABLE).insert(payload).execute()
            with _memory_lock:
                _characters[account.key] = dict(full)
            return
        except Exception as exc:  # noqa: BLE001 - 일시 오류는 메모리로 계속 진행
            print(f"WARNING: arena_character 저장 실패(메모리 유지): {type(exc).__name__}: {exc}")
    with _memory_lock:
        _characters[account.key] = dict(full)


# ---------------------------------------------------------------------------
# 인벤토리
# ---------------------------------------------------------------------------


def _inventory_rows(account: Account) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    if storage_mode() == MODE_TABLE:
        try:
            rows = (
                supabase.table(INVENTORY_TABLE)
                .select("account_key,item_id,enhance_level,equipped,acquired_at,updated_at")
                .eq("account_key", account.key)
                .execute()
                .data
                or []
            )
            for row in rows:
                item = _normalize_item(row)
                merged[item["item_id"]] = item
        except Exception:  # noqa: BLE001 - 테이블 손상/일시 오류는 메모리로 보완
            pass
    # 같은 요청 안에서 방금 저장한(또는 저장에 실패한) 항목도 빠지지 않게 메모리를 덧붙입니다.
    with _memory_lock:
        for (key, item_id), row in _inventory.items():
            if key != account.key or item_id in merged:
                continue
            merged[item_id] = dict(row)
    return list(merged.values())


def _normalize_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "account_key": str(row.get("account_key") or ""),
        "item_id": str(row.get("item_id") or ""),
        "enhance_level": max(0, min(ENHANCE_MAX_LEVEL, int(row.get("enhance_level") or 0))),
        "equipped": bool(row.get("equipped")),
        "acquired_at": row.get("acquired_at"),
        "updated_at": row.get("updated_at"),
    }


def _save_item(
    account: Account, row: dict[str, Any], *, strict: bool = False
) -> None:
    payload = _row_payload(
        {**row, "account_key": account.key, "updated_at": _now().isoformat()},
        _ITEM_COLUMNS,
    )
    if storage_mode() == MODE_TABLE:
        try:
            existing = (
                supabase.table(INVENTORY_TABLE)
                .select("item_id")
                .eq("account_key", account.key)
                .eq("item_id", row["item_id"])
                .limit(1)
                .execute()
                .data
                or []
            )
            if existing:
                supabase.table(INVENTORY_TABLE).update(payload).eq(
                    "account_key", account.key
                ).eq("item_id", row["item_id"]).execute()
            else:
                supabase.table(INVENTORY_TABLE).insert(payload).execute()
            with _memory_lock:
                _inventory[(account.key, row["item_id"])] = dict(payload)
            return
        except Exception as exc:  # noqa: BLE001
            print(f"WARNING: arena_inventory 저장 실패: {type(exc).__name__}: {exc}")
            # 구매처럼 침이 이미 빠져나간 작업은 조용히 심되하지 않고 실패로 돌려줍니다.
            if strict:
                raise
    with _memory_lock:
        _inventory[(account.key, row["item_id"])] = dict(payload)


def _owned(account: Account, item_id: str) -> dict[str, Any] | None:
    for row in _inventory_rows(account):
        if row["item_id"] == item_id:
            return row
    return None


def _item_stats(item: dict[str, Any], level: int) -> dict[str, int]:
    stats: dict[str, int] = {}
    for key, value in item.get("stats", {}).items():
        stats[key] = int(value)
    per_level = item.get("enhance_per_level", {})
    for key, value in per_level.items():
        stats[key] = stats.get(key, 0) + int(value) * int(level)
    return stats


def effective_stats(account: Account) -> dict[str, Any]:
    """기본 스탯 + 장착 장비(강화 포함)를 합산한 실제 전투 스탯."""
    stats = dict(BASE_STATS)
    breakdown: list[dict[str, Any]] = []
    equipped_ids: dict[str, str | None] = {slot: None for slot in EQUIP_SLOTS}
    for row in _inventory_rows(account):
        item = _CATALOG_BY_ID.get(row["item_id"])
        if item is None:
            continue
        if row["equipped"]:
            equipped_ids[item["slot"]] = item["id"]
        if not row["equipped"]:
            continue
        bonus = _item_stats(item, int(row["enhance_level"]))
        for key, value in bonus.items():
            stats[key] = stats.get(key, 0) + int(value)
        breakdown.append(
            {
                "item_id": item["id"],
                "name": item["name"],
                "slot": item["slot"],
                "enhance_level": int(row["enhance_level"]),
                "bonus": bonus,
            }
        )
    stats["crit"] = min(CRIT_CAP, max(0, int(stats.get("crit", 0))))
    stats["hp"] = max(1, int(stats.get("hp", 1)))
    stats["attack"] = max(1, int(stats.get("attack", 1)))
    stats["defense"] = max(0, int(stats.get("defense", 0)))
    return {
        "stats": stats,
        "base": dict(BASE_STATS),
        "equipment": breakdown,
        "equipped_ids": equipped_ids,
    }


def _equipment_view(account: Account) -> list[dict[str, Any]]:
    rows = {row["item_id"]: row for row in _inventory_rows(account)}
    view: list[dict[str, Any]] = []
    for item in EQUIPMENT_CATALOG:
        row = rows.get(item["id"])
        level = int(row["enhance_level"]) if row else 0
        view.append(
            {
                **{key: item[key] for key in ("id", "name", "emoji", "slot", "tier", "price_chips", "description")},
                "slot_label": SLOT_LABELS.get(item["slot"], item["slot"]),
                "stats": dict(item["stats"]),
                "enhance_per_level": dict(item["enhance_per_level"]),
                "owned": bool(row),
                "equipped": bool(row and row["equipped"]),
                "enhance_level": level,
                "total_stats": _item_stats(item, level),
                "enhance_cost": enhance_cost(item["id"], level),
                "enhance_rate": enhance_rate(level),
            }
        )
    return view


def overview(account: Account) -> dict[str, Any]:
    """앱 캐릭터 탭이 쓰는 전체 상태(캐릭터 · 스탯 · 장비 · 전적 · 칩)."""
    character = _character_row(account)
    stats_view = effective_stats(account)
    equipment = _equipment_view(account)
    battles = character["wins"] + character["losses"] + character["draws"]
    return {
        "character": {
            **character,
            "battles": battles,
            "win_rate": round(character["wins"] / battles * 100, 1) if battles else 0.0,
            "stats": stats_view["stats"],
            "base_stats": stats_view["base"],
            "equipment_bonus": stats_view["equipment"],
        },
        "equipped_ids": stats_view["equipped_ids"],
        "equipment": equipment,
        "slot_labels": SLOT_LABELS,
        "stat_labels": STAT_LABELS,
        "daily": daily_status(account),
        "chips": chips.balance(account),
        "storage": {"arena": storage_mode(), "chips": chips.storage_mode()},
        "currency": "game_chips",
    }


def rename(account: Account, name: str) -> dict[str, Any]:
    """캐릭터 이름을 바꿉니다(2~12자)."""
    clean = " ".join(str(name or "").split())
    if not (2 <= len(clean) <= 12):
        raise ArenaError("캐릭터 이름은 2~12자로 입력해 주세요.")
    character = _character_row(account)
    character["name"] = clean
    _save_character(account, character)
    return overview(account)


# ---------------------------------------------------------------------------
# 상점 · 장착
# ---------------------------------------------------------------------------


def shop(account: Account) -> dict[str, Any]:
    chip_balance = chips.balance(account)
    items = []
    for entry in _equipment_view(account):
        items.append({**entry, "affordable": chip_balance >= int(entry["price_chips"])})
    return {
        "chips": chip_balance,
        "storage": storage_mode(),
        "slots": [
            {"id": slot, "label": SLOT_LABELS[slot]} for slot in EQUIP_SLOTS
        ],
        "items": items,
    }


def buy(account: Account, item_id: str, request_id: str | None = None) -> dict[str, Any]:
    """게임 칩으로 장비를 삽니다(같은 장비는 1개만 보유).

    빈 슬롯이면 바로 장착해 산 장비가 다음 대전부터 반영되고, 같은 슬롯에 이미
    장착 중인 장비가 있으면 보유만 하고 auto_equipped=False로 알려 줍니다.
    """
    item = _item(item_id)
    chips.ensure_starter(account)
    if _owned(account, item["id"]):
        raise AlreadyOwned(item["name"])
    price = int(item["price_chips"])
    purchase_key = f"arena:{account.key}:buy:{item['id']}:{request_id or uuid.uuid4().hex}"
    try:
        outcome = chips.append(
            account,
            -price,
            "arena_purchase",
            reason=f"아레나 상점 · {item['name']}",
            min_balance=0,
            dedupe_key=purchase_key,
            metadata={"item_id": item["id"], "slot": item["slot"], "tier": item["tier"]},
        )
    except chips.DuplicateChipEntry:
        raise AlreadyOwned(item["name"]) from None

    auto_equip = not any(
        entry["equipped"] and entry["slot"] == item["slot"]
        for entry in _equipment_view(account)
    )
    row = {"item_id": item["id"], "enhance_level": 0, "equipped": auto_equip}
    try:
        _save_item(account, row, strict=True)
    except Exception as exc:  # noqa: BLE001 - 저장 실패 시 칩을 돌려줍니다.
        try:
            chips.append(
                account,
                price,
                "arena_refund",
                reason="아레나 상점 저장 실패 환불",
                dedupe_key=f"{purchase_key}:refund",
                metadata={"item_id": item["id"]},
            )
        except Exception:  # noqa: BLE001 - 환불까지 실패하면 기록만 남깁니다.
            print(f"ERROR: 아레나 구매 환불 실패: {item['id']} / {type(exc).__name__}: {exc}")
        raise
    result = overview(account)
    bought = next(entry for entry in result["equipment"] if entry["id"] == item["id"])
    return {
        "item": bought,
        "auto_equipped": bool(auto_equip),
        "spent_chips": price,
        "chips": outcome.balance,
        "character": result["character"],
        "daily": result["daily"],
        "message": (
            f"{item['name']} 구매 완료! 바로 장착했어요. 다음 대전부터 스탯이 올라갑니다."
            if auto_equip
            else f"{item['name']} 구매 완료! 지금 슬롯에는 다른 장비가 있어요. "
            "[장착] 버튼을 누르면 바꿔 신습니다."
        ),
    }


def equip(account: Account, item_id: str, equipped: bool = True) -> dict[str, Any]:
    """장비를 장착/해제합니다. 같은 슬롯은 하나만 장착됩니다."""
    item = _item(item_id)
    row = _owned(account, item["id"])
    if row is None:
        raise NotOwned(item["id"])
    if equipped:
        for other in _inventory_rows(account):
            if other["item_id"] == item["id"] or not other["equipped"]:
                continue
            other_item = _CATALOG_BY_ID.get(other["item_id"])
            if other_item and other_item["slot"] == item["slot"]:
                _save_item(account, {**other, "equipped": False})
    _save_item(account, {**row, "equipped": bool(equipped)})
    result = overview(account)
    return {
        "item": next(entry for entry in result["equipment"] if entry["id"] == item["id"]),
        "character": result["character"],
        "equipped_ids": result["equipped_ids"],
        "daily": result["daily"],
        "message": (
            f"{item['name']} 장착 완료! 다음 대전부터 스탯이 반영됩니다."
            if equipped
            else f"{item['name']}을(를) 해제했습니다."
        ),
    }


# ---------------------------------------------------------------------------
# 강화
# ---------------------------------------------------------------------------


def enhance_cost(item_id: str, current_level: int) -> int | None:
    """다음 레벨 도전 비용(칩). +10이면 None."""
    item = _item(item_id)
    level = int(current_level)
    if level >= ENHANCE_MAX_LEVEL:
        return None
    base = ENHANCE_COST_TABLE[level]
    factor = TIER_COST_FACTOR.get(int(item["tier"]), 1.0)
    return int(round(base * factor))


def enhance_rate(current_level: int) -> float | None:
    level = int(current_level)
    if level >= ENHANCE_MAX_LEVEL:
        return None
    return ENHANCE_SUCCESS_RATES[level]


def enhancement_table() -> list[dict[str, Any]]:
    return [
        {
            "target_level": level + 1,
            "success_rate": ENHANCE_SUCCESS_RATES[level],
            "cost_tier1": ENHANCE_COST_TABLE[level],
            "stat_gain_per_level": "장비별 강화 보너스 × 1",
        }
        for level in range(ENHANCE_MAX_LEVEL)
    ]


def enhance(
    account: Account,
    item_id: str,
    request_id: str | None = None,
    *,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """장비를 한 단계 강화합니다.

    칩은 도전할 때마다 소모되고, 실패해도 레벨은 내려가지 않습니다.
    """
    item = _item(item_id)
    row = _owned(account, item["id"])
    if row is None:
        raise NotOwned(item["id"])
    level = int(row["enhance_level"])
    if level >= ENHANCE_MAX_LEVEL:
        raise MaxEnhanceLevel(item["id"])

    cost = enhance_cost(item["id"], level) or 0
    rate = enhance_rate(level) or 0.0
    attempt_key = (
        f"arena:{account.key}:enhance:{item['id']}:{level + 1}:"
        f"{request_id or uuid.uuid4().hex}"
    )
    try:
        outcome = chips.append(
            account,
            -cost,
            "arena_enhance",
            reason=f"아레나 강화 · {item['name']} +{level + 1} 도전",
            min_balance=0,
            dedupe_key=attempt_key,
            metadata={"item_id": item["id"], "from_level": level, "to_level": level + 1},
        )
    except chips.DuplicateChipEntry:
        # 이미 처리된 요청: 다시 굴리지 않고 현재 상태만 돌려줍니다.
        return {
            "duplicate": True,
            "success": False,
            "item": next(entry for entry in _equipment_view(account) if entry["id"] == item["id"]),
            "chips": chips.balance(account),
            "character": overview(account)["character"],
        }

    generator = rng or random.SystemRandom()
    success = generator.random() < rate
    new_level = level + 1 if success else level
    if success:
        _save_item(account, {**row, "enhance_level": new_level})
    result = overview(account)
    return {
        "duplicate": False,
        "success": success,
        "item_id": item["id"],
        "item_name": item["name"],
        "from_level": level,
        "to_level": new_level,
        "success_rate": rate,
        "spent_chips": cost,
        "chips": outcome.balance,
        "item": next(entry for entry in result["equipment"] if entry["id"] == item["id"]),
        "character": result["character"],
        "message": (
            f"{item['name']} 강화 성공! +{new_level}"
            if success
            else f"{item['name']} 강화 실패… +{level} 유지"
        ),
    }


# ---------------------------------------------------------------------------
# 전투 시뮬레이션
# ---------------------------------------------------------------------------


def _damage(attacker: dict[str, Any], defender: dict[str, Any], rng: random.Random) -> tuple[int, bool]:
    """방어력은 피해를 비율로 줄이고, 10%는 빗나갑니다. 치명타는 1.6배입니다."""
    if rng.random() < MISS_RATE:
        return 0, False
    raw = (
        float(attacker["attack"])
        * DAMAGE_SCALE
        * rng.uniform(1 - DAMAGE_VARIANCE, 1 + DAMAGE_VARIANCE)
        * 100.0
        / (100.0 + float(defender["defense"]))
    )
    damage = max(1, int(round(raw)))
    crit = rng.random() < float(attacker.get("crit", 0)) / 100.0
    if crit:
        damage = max(1, int(round(damage * CRIT_DAMAGE_MULTIPLIER)))
    return damage, crit


def simulate_battle(
    player: dict[str, Any],
    opponent: dict[str, Any],
    *,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """플레이어가 먼저 공격하는 턴제 전투를 끝까지 시뮬레이션합니다."""
    generator = rng or random.SystemRandom()
    player_hp = int(player["hp"])
    opponent_hp = int(opponent["hp"])
    log: list[dict[str, Any]] = []
    turn = 0

    while player_hp > 0 and opponent_hp > 0 and turn < BATTLE_MAX_TURNS:
        turn += 1
        damage, crit = _damage(player, opponent, generator)
        opponent_hp = max(0, opponent_hp - damage)
        log.append(
            {
                "turn": turn,
                "actor": "player",
                "damage": damage,
                "crit": crit,
                "player_hp": player_hp,
                "opponent_hp": opponent_hp,
                "text": f"{player.get('name', '나')}의 공격! {damage} 피해"
                + (" (치명타!)" if crit else ""),
            }
        )
        if opponent_hp <= 0:
            break

        damage, crit = _damage(opponent, player, generator)
        player_hp = max(0, player_hp - damage)
        log.append(
            {
                "turn": turn,
                "actor": "opponent",
                "damage": damage,
                "crit": crit,
                "player_hp": player_hp,
                "opponent_hp": opponent_hp,
                "text": f"{opponent.get('name', '상대')}의 공격! {damage} 피해"
                + (" (치명타!)" if crit else ""),
            }
        )

    if opponent_hp <= 0 and player_hp > 0:
        result = "win"
    elif player_hp <= 0 and opponent_hp > 0:
        result = "lose"
    elif player_hp <= 0 and opponent_hp <= 0:
        result = "draw"
    else:
        # BATTLE_MAX_TURNS 동안 결판나지 않으면 무승부(원금 환급)입니다.
        result = "draw"
    return {
        "result": result,
        "turns": turn,
        "player_hp": player_hp,
        "opponent_hp": opponent_hp,
        "player_max_hp": int(player["hp"]),
        "opponent_max_hp": int(opponent["hp"]),
        "log": log,
    }


def _battle_row(account: Account, payload: dict[str, Any]) -> dict[str, Any]:
    row = {**payload, "account_key": account.key}
    return row


def _stats_seed(stats: dict[str, Any]) -> int:
    """같은 스탯 조합이면 같은 예상 승률이 나오도록 고정 시드를 만듭니다."""
    import zlib

    key = ":".join(
        str(int(stats.get(name) or 0)) for name in ("attack", "defense", "hp", "crit")
    )
    return zlib.crc32(key.encode("utf-8"))


def estimate_matchup(
    player: dict[str, Any],
    opponent: dict[str, Any],
    *,
    simulations: int = ESTIMATION_SIMS,
) -> dict[str, Any]:
    """같은 전투 엔진으로 미리 굴려 예상 승/무/패 확률과 보상 배율을 구합니다.

    배율은 `max(1.0, 0.94 / 예상 승률)`이라, 어떤 장비 조합에서도
    기대 환수율이 100%를 넘지 않습니다(칩 파우셋 방지).
    """
    seed = (
        _stats_seed(player) * 1_000_003 + _stats_seed(opponent) * 97 + int(simulations)
    ) % (2**32)
    rng = random.Random(seed)
    wins = draws = 0
    for _ in range(int(simulations)):
        result = simulate_battle(player, opponent, rng=rng)["result"]
        if result == "win":
            wins += 1
        elif result == "draw":
            draws += 1
    total = float(simulations)
    # 라플라스 보정: 240회 중 0승이어도 확률을 0으로 보지 않아 배율이 폭주하지 않습니다.
    win_chance = max((wins + 1) / (total + 2), 0.0001)
    draw_chance = draws / total
    # 무승부는 원금 환급(1.0배)이므로 그만큼 승리 배율에서 빼야 기대값이 목표 환수율과 맞습니다.
    #   기대값 = 승률 × 배율 + 무승부율 × 1.0  →  배율 = (목표 - 무승부율) / 승률
    multiplier = (REWARD_TARGET_RTP - draw_chance) / win_chance
    multiplier = max(REWARD_MIN_MULTIPLIER, min(REWARD_MAX_MULTIPLIER, multiplier))
    expected = win_chance * multiplier + draw_chance * PVP_DRAW_PAYOUT
    return {
        "win_chance": round(win_chance, 4),
        "draw_chance": round(draw_chance, 4),
        "lose_chance": round(max(0.0, 1 - win_chance - draw_chance), 4),
        # 1.0 미만이면 "이겨도 원금보다 적게 받는" 구간입니다(상대가 아주 약할 때).
        "win_payout_multiplier": round(multiplier, 2),
        "win_profit_multiplier": round(multiplier - 1.0, 2),
        "expected_return": round(expected, 4),
        "target_rtp": REWARD_TARGET_RTP,
    }


def _save_battle(account: Account, row: dict[str, Any]) -> None:
    payload = {**_battle_row(account, row), "created_at": _now().isoformat()}
    if storage_mode() == MODE_TABLE:
        try:
            supabase.table(BATTLE_TABLE).insert(payload).execute()
            return
        except Exception:  # noqa: BLE001
            pass
    with _memory_lock:
        _battles[str(payload.get("battle_id")) + ":" + account.key] = dict(payload)


def battle_history(account: Account, limit: int = 20) -> list[dict[str, Any]]:
    if storage_mode() == MODE_TABLE:
        try:
            rows = (
                supabase.table(BATTLE_TABLE)
                .select("*")
                .eq("account_key", account.key)
                .order("created_at", desc=True)
                .limit(int(limit))
                .execute()
                .data
                or []
            )
            return [dict(row) for row in rows]
        except Exception:  # noqa: BLE001
            pass
    with _memory_lock:
        rows = [dict(row) for key, row in _battles.items() if row.get("account_key") == account.key]
    rows.sort(key=lambda row: str(row.get("created_at") or ""), reverse=True)
    return rows[: int(limit)]


def _pvp_battles_today(account: Account, opponent_key: str) -> int:
    start = datetime.combine(
        datetime.now(KST).date(), datetime.min.time(), tzinfo=KST
    ).astimezone(timezone.utc)
    count = 0
    for row in battle_history(account, limit=200):
        if row.get("kind") != "pvp" or str(row.get("opponent_key")) != str(opponent_key):
            continue
        created = _parse(row.get("created_at"))
        if created is not None and created >= start:
            count += 1
    return count


def _rating_delta(my_rating: int, opponent_rating: int, score: float) -> int:
    expected = 1 / (1 + 10 ** ((opponent_rating - my_rating) / 400))
    delta = int(round(RATING_K * (score - expected)))
    if score == 1.0 and delta < 1:
        return 1
    if score == 0.0 and delta > -1:
        return -1
    return delta


def _apply_record(
    account: Account,
    character: dict[str, Any],
    result: str,
    rating_delta: int,
    payout: int,
    wager: int,
) -> dict[str, Any]:
    updated = dict(character)
    if result == "win":
        updated["wins"] = int(updated["wins"]) + 1
    elif result == "lose":
        updated["losses"] = int(updated["losses"]) + 1
    else:
        updated["draws"] = int(updated["draws"]) + 1
    updated["rating"] = max(0, int(updated["rating"]) + int(rating_delta))
    if payout > wager:
        updated["chips_won"] = int(updated["chips_won"]) + (payout - wager)
    elif payout < wager:
        updated["chips_lost"] = int(updated["chips_lost"]) + (wager - payout)
    _save_character(account, updated)
    return updated


def _validate_wager(account: Account, wager: int) -> int:
    """베팅 금액만 검증합니다(칩 차감 전에 도전권을 아끼기 위한 사전 점검)."""
    chips.ensure_starter(account)
    amount = int(wager)
    if amount < ARENA_MIN_WAGER or amount > ARENA_MAX_WAGER:
        raise ArenaError(
            f"아레나 대전은 최소 {ARENA_MIN_WAGER}칩부터 보유 칩 전액까지 베팅할 수 있습니다."
        )
    if chips.balance(account) < amount:
        raise chips.InsufficientChips(
            f"게임 칩이 부족합니다. 현재 {chips.balance(account)}칩입니다."
        )
    return amount


def _charge_wager(account: Account, wager: int, battle_id: str, kind: str) -> int:
    chips.ensure_starter(account)
    amount = int(wager)
    if amount < ARENA_MIN_WAGER or amount > ARENA_MAX_WAGER:
        raise ArenaError(
            f"아레나 대전은 최소 {ARENA_MIN_WAGER}칩부터 보유 칩 전액까지 베팅할 수 있습니다."
        )
    if chips.balance(account) < amount:
        raise chips.InsufficientChips(
            f"게임 칩이 부족합니다. 현재 {chips.balance(account)}칩입니다."
        )
    chips.append(
        account,
        -amount,
        "arena_battle",
        reason=f"아레나 대전 · {kind} 참가",
        game="arena",
        wager=amount,
        session_id=battle_id,
        stage="bet",
        dedupe_key=f"arena:{battle_id}:bet",
        min_balance=0,
    )
    return amount


def _pay_out(
    account: Account,
    battle_id: str,
    payout: int,
    wager: int,
    reason: str,
    *,
    metadata: dict[str, Any] | None = None,
) -> None:
    if payout <= 0:
        return
    try:
        chips.append(
            account,
            int(payout),
            "arena_battle",
            reason=reason,
            game="arena",
            wager=wager,
            payout=int(payout),
            session_id=battle_id,
            stage="settle",
            dedupe_key=f"arena:{battle_id}:settle",
            metadata=metadata,
        )
    except chips.DuplicateChipEntry:
        pass


def _battle_response(
    account: Account,
    character: dict[str, Any],
    battle: dict[str, Any],
    *,
    opponent: dict[str, Any],
    kind: str,
) -> dict[str, Any]:
    result = overview(account)
    return {
        "kind": kind,
        "battle_id": battle["battle_id"],
        "opponent": opponent,
        "result": battle["result"],
        "turns": battle["turns"],
        "player_hp": battle["player_hp"],
        "opponent_hp": battle["opponent_hp"],
        "player_max_hp": battle["player_max_hp"],
        "opponent_max_hp": battle["opponent_max_hp"],
        "log": battle["log"],
        "wager": battle["wager"],
        "payout": battle["payout"],
        "net": int(battle["payout"]) - int(battle["wager"]),
        "rating_before": battle["rating_before"],
        "rating_after": battle["rating_after"],
        "rating_delta": battle["rating_after"] - battle["rating_before"],
        "chips": chips.balance(account),
        "character": result["character"],
        "daily": result["daily"],
        "currency": "game_chips",
    }


def battle_ai(
    account: Account,
    bot_key: str,
    wager: int,
    *,
    rng: random.Random | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """AI 봇과 1회 대전합니다. 승리 시 예상 승률에 맞춰 계산된 배율만큼 돌려받습니다."""
    bot = AI_BOTS.get(str(bot_key or "").strip().lower())
    if bot is None:
        raise ArenaError("연습(easy) · 보통(normal) · 챔피언(hard) 중에서 골라 주세요.")
    character = _character_row(account)
    battle_id = request_id or uuid.uuid4().hex
    # 보유 칩·베팅 범위를 먼저 확인한 뒤 도전권을 소모합니다(실패가 도전권을 먹지 않게).
    _validate_wager(account, wager)
    _consume_battle_ticket(account, battle_id, "ai", opponent=f"bot:{bot['id']}")
    wager = _charge_wager(account, wager, battle_id, f"AI {bot['name']}")
    stats_view = effective_stats(account)
    player = {**stats_view["stats"], "name": character["name"]}
    opponent = {**bot["stats"], "name": bot["name"]}
    matchup = estimate_matchup(player, opponent)
    battle = simulate_battle(player, opponent, rng=rng)

    if battle["result"] == "win":
        payout = int(round(wager * float(matchup["win_payout_multiplier"])))
        rating_delta = int(bot["rating_win"])
    elif battle["result"] == "draw":
        payout = wager
        rating_delta = int(bot["rating_draw"])
    else:
        payout = 0
        rating_delta = int(bot["rating_loss"])

    _pay_out(account, battle_id, payout, wager, f"아레나 AI 대전 · {bot['name']} {battle['result']}")
    updated = _apply_record(account, character, battle["result"], rating_delta, payout, wager)
    battle.update(
        {
            "battle_id": battle_id,
            "wager": wager,
            "payout": payout,
            "rating_before": int(character["rating"]),
            "rating_after": int(updated["rating"]),
        }
    )
    _save_battle(
        account,
        {
            "battle_id": battle_id,
            "opponent_key": f"bot:{bot['id']}",
            "opponent_name": bot["name"],
            "kind": "ai",
            "difficulty": bot["id"],
            "result": battle["result"],
            "wager": wager,
            "payout": payout,
            "rating_before": battle["rating_before"],
            "rating_after": battle["rating_after"],
            "turns": battle["turns"],
            "log": battle["log"],
        },
    )
    return _battle_response(
        account,
        updated,
        battle,
        opponent={
            "key": f"bot:{bot['id']}",
            "name": bot["name"],
            "emoji": bot["emoji"],
            "stats": dict(bot["stats"]),
            "difficulty": bot["id"],
            "reward_multiplier": matchup["win_payout_multiplier"],
            "win_chance": matchup["win_chance"],
        },
        kind="ai",
    )


def _find_opponent(account: Account, target: str) -> dict[str, Any]:
    key = str(target or "").strip()
    wanted_nickname = key.lstrip("@")
    candidates: list[dict[str, Any]] = []
    if storage_mode() == MODE_TABLE:
        try:
            rows = (
                supabase.table(CHARACTER_TABLE)
                .select(
                    "account_key,nickname,name,rating,wins,losses,draws,chips_won,chips_lost,created_at,updated_at"
                )
                .execute()
                .data
                or []
            )
            candidates = [_normalize_character(row) for row in rows]
        except Exception:  # noqa: BLE001
            candidates = []
    else:
        with _memory_lock:
            candidates = [dict(row) for row in _characters.values()]

    for row in candidates:
        if key == row["account_key"] or wanted_nickname in (row["nickname"], row["name"]):
            return row
    raise OpponentNotFound(
        f"대전 상대를 찾을 수 없습니다({key}). 상대가 아직 아레나에 들어오지 않았을 수 있습니다."
    )


def _opponent_stats(opponent: dict[str, Any]) -> dict[str, Any]:
    """상대 캐릭터의 장착 장비를 읽어 실제 전투 스탯을 재현합니다."""
    stats = dict(BASE_STATS)
    if storage_mode() == MODE_TABLE:
        try:
            rows = (
                supabase.table(INVENTORY_TABLE)
                .select("account_key,item_id,enhance_level,equipped,acquired_at,updated_at")
                .eq("account_key", opponent["account_key"])
                .eq("equipped", True)
                .execute()
                .data
                or []
            )
        except Exception:  # noqa: BLE001
            rows = []
    else:
        with _memory_lock:
            rows = [
                dict(row)
                for (key, _), row in _inventory.items()
                if key == opponent["account_key"] and row.get("equipped")
            ]
    for row in rows:
        item = _CATALOG_BY_ID.get(row.get("item_id"))
        if item is None:
            continue
        for stat, value in _item_stats(item, int(row.get("enhance_level") or 0)).items():
            stats[stat] = stats.get(stat, 0) + int(value)
    stats["crit"] = min(CRIT_CAP, max(0, int(stats.get("crit", 0))))
    return stats


def opponents(account: Account, limit: int = 5) -> dict[str, Any]:
    """레이팅이 비슷한 다른 유저 캐릭터를 추천합니다(자기 자신 제외)."""
    me = _character_row(account)
    if storage_mode() == MODE_TABLE:
        try:
            rows = (
                supabase.table(CHARACTER_TABLE)
                .select(
                    "account_key,nickname,name,rating,wins,losses,draws,chips_won,chips_lost,created_at,updated_at"
                )
                .execute()
                .data
                or []
            )
            candidates = [_normalize_character(row) for row in rows]
        except Exception:  # noqa: BLE001
            candidates = []
    else:
        with _memory_lock:
            candidates = [dict(row) for row in _characters.values()]
    candidates = [row for row in candidates if row["account_key"] != account.key]
    candidates.sort(key=lambda row: abs(int(row["rating"]) - int(me["rating"])))
    my_stats = effective_stats(account)["stats"]
    player = {**my_stats, "name": me["name"]}
    result = []
    for row in candidates[: int(limit)]:
        battles = row["wins"] + row["losses"] + row["draws"]
        snapshot = _opponent_stats(row)
        matchup = estimate_matchup(player, {**snapshot, "name": row["name"]})
        result.append(
            {
                "key": row["account_key"],
                "nickname": row["nickname"],
                "name": row["name"],
                "rating": row["rating"],
                "wins": row["wins"],
                "losses": row["losses"],
                "draws": row["draws"],
                "win_rate": round(row["wins"] / battles * 100, 1) if battles else 0.0,
                "stats": snapshot,
                "battles_today": _pvp_battles_today(account, row["account_key"]),
                "daily_limit": PVP_DAILY_PER_OPPONENT,
                **matchup,
            }
        )
    return {"chips": chips.balance(account), "opponents": result, "my_rating": me["rating"]}


def battle_pvp(
    account: Account,
    target: str,
    wager: int,
    *,
    rng: random.Random | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """다른 유저의 장착 캐릭터 스냅샷과 비동기 1회 대전합니다."""
    opponent = _find_opponent(account, target)
    if opponent["account_key"] == account.key:
        raise SelfBattle("자기 자신과는 대전할 수 없습니다.")
    if _pvp_battles_today(account, opponent["account_key"]) >= PVP_DAILY_PER_OPPONENT:
        raise DailyOpponentLimit(
            f"같은 상대와는 하루 {PVP_DAILY_PER_OPPONENT}회까지 대전할 수 있습니다. "
            "다른 상대를 골라 주세요."
        )

    character = _character_row(account)
    battle_id = request_id or uuid.uuid4().hex
    _validate_wager(account, wager)
    _consume_battle_ticket(
        account, battle_id, "pvp", opponent=opponent["account_key"]
    )
    wager = _charge_wager(account, wager, battle_id, f"PvP {opponent['name']}")
    my_stats = effective_stats(account)["stats"]
    player = {**my_stats, "name": character["name"]}
    snapshot = _opponent_stats(opponent)
    rival = {**snapshot, "name": opponent["name"]}
    matchup = estimate_matchup(player, rival)
    battle = simulate_battle(player, rival, rng=rng)

    score = 1.0 if battle["result"] == "win" else (0.5 if battle["result"] == "draw" else 0.0)
    rating_delta = _rating_delta(int(character["rating"]), int(opponent["rating"]), score)
    if battle["result"] == "win":
        payout = int(round(wager * float(matchup["win_payout_multiplier"])))
    elif battle["result"] == "draw":
        payout = int(round(wager * PVP_DRAW_PAYOUT))
    else:
        payout = 0

    _pay_out(account, battle_id, payout, wager, f"아레나 PvP · {opponent['name']} {battle['result']}")
    updated = _apply_record(account, character, battle["result"], rating_delta, payout, wager)
    battle.update(
        {
            "battle_id": battle_id,
            "wager": wager,
            "payout": payout,
            "rating_before": int(character["rating"]),
            "rating_after": int(updated["rating"]),
        }
    )

    # 상대(수비 측)의 레이팅도 기록합니다. 상대가 접속하면 전적에 남습니다.
    rival_character = dict(opponent)
    rival_delta = _rating_delta(
        int(opponent["rating"]), int(character["rating"]), 1.0 - score
    )
    rival_updated = _apply_record(
        Account(
            key=opponent["account_key"],
            nickname=opponent["nickname"],
            user_id=opponent["account_key"].removeprefix("user:") or None,
        ),
        rival_character,
        {"win": "lose", "lose": "win", "draw": "draw"}[battle["result"]],
        rival_delta,
        0,
        0,
    )

    _save_battle(
        account,
        {
            "battle_id": battle_id,
            "opponent_key": opponent["account_key"],
            "opponent_name": opponent["name"],
            "kind": "pvp",
            "difficulty": None,
            "result": battle["result"],
            "wager": wager,
            "payout": payout,
            "rating_before": battle["rating_before"],
            "rating_after": battle["rating_after"],
            "turns": battle["turns"],
            "log": battle["log"],
        },
    )
    _save_battle(
        Account(
            key=opponent["account_key"],
            nickname=opponent["nickname"],
            user_id=opponent["account_key"].removeprefix("user:") or None,
        ),
        {
            "battle_id": battle_id,
            "opponent_key": account.key,
            "opponent_name": character["name"],
            "kind": "pvp",
            "difficulty": None,
            "result": {"win": "lose", "lose": "win", "draw": "draw"}[battle["result"]],
            "wager": 0,
            "payout": 0,
            "rating_before": int(opponent["rating"]),
            "rating_after": int(rival_updated["rating"]),
            "turns": battle["turns"],
            "log": battle["log"],
            "defended": True,
        },
    )
    return _battle_response(
        account,
        updated,
        battle,
        opponent={
            "key": opponent["account_key"],
            "nickname": opponent["nickname"],
            "name": opponent["name"],
            "rating": opponent["rating"],
            "stats": snapshot,
            "win_chance": matchup["win_chance"],
            "reward_multiplier": matchup["win_payout_multiplier"],
        },
        kind="pvp",
    )


def bots(account: Account) -> dict[str, Any]:
    """AI 봇 목록과 내 캐릭터 기준 예상 승률·보상 배율입니다."""
    character = _character_row(account)
    stats = effective_stats(account)["stats"]
    player = {**stats, "name": character["name"]}
    entries = []
    for bot in AI_BOTS.values():
        opponent = {**bot["stats"], "name": bot["name"]}
        matchup = estimate_matchup(player, opponent)
        entries.append(
            {
                "id": bot["id"],
                "name": bot["name"],
                "emoji": bot["emoji"],
                "description": bot["description"],
                "stats": dict(bot["stats"]),
                "rating_win": bot["rating_win"],
                "rating_loss": bot["rating_loss"],
                **matchup,
            }
        )
    return {
        "bots": entries,
        "wager": {
            "min": ARENA_MIN_WAGER,
            "max": ARENA_MAX_WAGER,
            "max_by_balance": True,
            "all_in": True,
        },
        "rating": character["rating"],
        "daily": daily_status(account),
        "reward_note": (
            "승리 보상은 상대가 강할수록 커집니다(최대 4.00배). "
            "상대가 아주 약하면 승리 배율이 1.00배보다 작아질 수 있으며, "
            "어떤 경우에도 기대 환수율은 94%(하우스 유리)로 고정됩니다."
        ),
    }


def leaderboard(limit: int = 20) -> dict[str, Any]:
    """레이팅 순 아레나 리더보드(전적 포함)."""
    if storage_mode() == MODE_TABLE:
        try:
            rows = (
                supabase.table(CHARACTER_TABLE)
                .select(
                    "account_key,nickname,name,rating,wins,losses,draws,chips_won,chips_lost"
                )
                .order("rating", desc=True)
                .limit(int(limit))
                .execute()
                .data
                or []
            )
            characters = [_normalize_character(row) for row in rows]
        except Exception:  # noqa: BLE001
            characters = []
    else:
        with _memory_lock:
            characters = [dict(row) for row in _characters.values()]
    # DB 정렬 결과에 의존하지 않고 레이팅·승수로 다시 정렬합니다.
    characters.sort(key=lambda row: (-int(row["rating"]), -int(row["wins"])))
    characters = characters[: int(limit)]
    standings = []
    for index, row in enumerate(characters, start=1):
        battles = row["wins"] + row["losses"] + row["draws"]
        standings.append(
            {
                "rank": index,
                "key": row["account_key"],
                "nickname": row["nickname"],
                "name": row["name"],
                "rating": row["rating"],
                "wins": row["wins"],
                "losses": row["losses"],
                "draws": row["draws"],
                "battles": battles,
                "win_rate": round(row["wins"] / battles * 100, 1) if battles else 0.0,
            }
        )
    return {"storage": storage_mode(), "standings": standings}


# ---------------------------------------------------------------------------
# 스테이지 — 100단계 주식 테마 사다리 + 101층 무한 도전 + 승리 보상 2배 광고
# ---------------------------------------------------------------------------
# 저장
#   · 진행도는 새 테이블 없이 칩 원장(chip_ledger)의 **delta 0 표식**으로 남깁니다.
#     `arena:{account}:stageclear:{stage}` dedupe 키 → 같은 층은 한 번만 남습니다.
#     잔액 합(delta 합)에는 영향이 없고, 서버가 재시작돼도 유지되며, SQL 미적용
#     환경(메모리 폴백)에서는 메모리에 같은 형태로 남습니다.
#   · 전투 기록은 기존 `arena_battles`에 kind='stage'로 남깁니다.
#     (phase7 SQL을 실행하지 않은 DB에서는 제약조건 때문에 저장이 실패해 메모리에만
#     남을 수 있어, 보상 2배 검증은 전투 기록이 아니라 **칩 원장**을 근거로 합니다.)
# 재화
#   · 참가비(베팅)와 승리 보상은 기존 AI 대전과 같은 엔진(`estimate_matchup`)을 쓰므로
#     기대 환수율은 어떤 층에서도 94%를 넘지 않습니다.
#   · 보상 2배는 승리 보상(정산액)을 **딱 한 번** 더 지급합니다(dedupe로 재호출 차단).

STAGE_CLEAR_ACTION = "arena_stage_clear"
STAGE_DOUBLE_ACTION = "arena_stage_double"
STAGE_AD_ACTION = "arena_stage_ad"
STAGE_MAX_WAGER = ARENA_MAX_WAGER


class StageLocked(ArenaError):
    """아직 열리지 않은 층입니다(최고 기록 +1층까지만 도전할 수 있습니다)."""

    def __init__(self, highest: int) -> None:
        self.highest = int(highest)
        super().__init__(
            f"{int(highest) + 1}층부터 도전할 수 있습니다. "
            f"현재 최고 기록은 {int(highest)}층입니다."
        )


class StageProgressMissing(ArenaError):
    """승리 기록이 없어 보상 2배를 지급할 수 없습니다."""


class DuplicateStageReward(ArenaError):
    """이미 보상 2배를 받았거나 이미 쓴 광고입니다."""


def _stage_clear_key(account: Account, stage: int) -> str:
    return f"arena:{account.key}:stageclear:{int(stage)}"


def stage_progress(account: Account) -> dict[str, Any]:
    """내 최고 클리어 층과 다음 도전 층(칩 원장 delta 0 표식 기준)."""
    rows = chips.action_events(account, [STAGE_CLEAR_ACTION], limit=2000)
    highest = 0
    clears = 0
    last_at: str | None = None
    for row in rows:
        meta = row.get("metadata")
        stage_value = 0
        if isinstance(meta, dict):
            try:
                stage_value = int(meta.get("stage") or 0)
            except (TypeError, ValueError):
                stage_value = 0
        if stage_value <= 0:
            continue
        clears += 1
        highest = max(highest, stage_value)
        if last_at is None:
            last_at = row.get("created_at")
    return {
        "highest_cleared_stage": highest,
        "next_stage": highest + 1,
        "clears": clears,
        "last_cleared_at": last_at,
        "max_designed_stage": stage_catalog.MAX_DESIGNED_STAGE,
        "infinite": True,
    }


def _record_stage_clear(account: Account, stage: int, battle_id: str) -> bool:
    """층 클리어를 원장에 한 번만 남깁니다(이미 있으면 False)."""
    try:
        chips.append(
            account,
            0,
            STAGE_CLEAR_ACTION,
            reason=f"아레나 스테이지 {int(stage)}층 클리어",
            game="arena",
            session_id=battle_id,
            stage="clear",
            dedupe_key=_stage_clear_key(account, stage),
            metadata={"stage": int(stage), "battle_id": battle_id},
        )
    except chips.DuplicateChipEntry:
        return False
    return True


def _stage_detail(
    account: Account, stage: int, *, wager: int, highest: int, player: dict[str, Any]
) -> dict[str, Any]:
    """층 하나의 표시용 상세(능력치 + 예상 승률·보상)."""
    info = stage_catalog.stage_info(stage)
    matchup = estimate_matchup(player, {**info["stats"], "name": info["name"]})
    multiplier = float(matchup["win_payout_multiplier"])
    expected = int(round(int(wager) * multiplier))
    return {
        **info,
        **matchup,
        "cleared": int(stage) <= int(highest),
        "playable": int(stage) <= int(highest) + 1,
        "first_clear": int(stage) == int(highest) + 1,
        "expected_win_chips": expected,
        "expected_double_chips": expected * 2,
        "wager": int(wager),
    }


def stage_dashboard(account: Account, wager: int = ARENA_MIN_WAGER, stage: int | None = None) -> dict[str, Any]:
    """앱 스테이지 탭이 쓰는 상태 — 현재 층·구역·다음 보스·예상 보상·진행도."""
    amount = int(wager)
    if amount < ARENA_MIN_WAGER or amount > STAGE_MAX_WAGER:
        amount = ARENA_MIN_WAGER
    progress = stage_progress(account)
    highest = int(progress["highest_cleared_stage"])
    next_stage = highest + 1
    character = _character_row(account)
    stats = effective_stats(account)["stats"]
    player = {**stats, "name": character["name"]}
    boss_stage = ((next_stage - 1) // 10 + 1) * 10
    if stage is not None:
        try:
            wanted = int(stage)
        except (TypeError, ValueError):
            wanted = next_stage
        current_stage = max(1, min(stage_catalog.MAX_STAGE_INDEX, wanted))
        if current_stage > highest + 1:
            current_stage = next_stage
    else:
        current_stage = next_stage
    return {
        "progress": progress,
        "highest_cleared_stage": highest,
        "next_stage": next_stage,
        "current": _stage_detail(
            account, current_stage, wager=amount, highest=highest, player=player
        ),
        "next_boss": _stage_detail(
            account, boss_stage, wager=amount, highest=highest, player=player
        ),
        "zones": stage_catalog.zone_list(),
        "max_designed_stage": stage_catalog.MAX_DESIGNED_STAGE,
        "infinite_after": stage_catalog.MAX_DESIGNED_STAGE,
        "reward_rules": {
            "engine": "arena_matchup_v1",
            "target_rtp": REWARD_TARGET_RTP,
            "max_multiplier": REWARD_MAX_MULTIPLIER,
            "double_by_ad": True,
            "double_limit_per_win": 1,
        },
        "wager": {"min": ARENA_MIN_WAGER, "max": STAGE_MAX_WAGER, "max_by_balance": True},
        "daily": daily_status(account),
        "chips": chips.balance(account),
        "storage": {"arena": storage_mode(), "chips": chips.storage_mode()},
        "currency": "game_chips",
    }


def battle_stage(
    account: Account,
    stage: int,
    wager: int,
    *,
    rng: random.Random | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """스테이지 1회 도전 — 기존 AI 대전과 같은 전투 엔진·도전권·정산 규칙을 씁니다."""
    try:
        stage_no = int(stage)
    except (TypeError, ValueError):
        raise ArenaError("스테이지 번호가 올바르지 않습니다.") from None
    if stage_no < 1 or stage_no > stage_catalog.MAX_STAGE_INDEX:
        raise ArenaError(
            f"스테이지는 1층부터 {stage_catalog.MAX_STAGE_INDEX}층까지 도전할 수 있습니다."
        )
    progress = stage_progress(account)
    highest = int(progress["highest_cleared_stage"])
    if stage_no > highest + 1:
        raise StageLocked(highest)

    character = _character_row(account)
    battle_id = request_id or uuid.uuid4().hex
    # 보유 칩·베팅 범위를 먼저 확인한 뒤 도전권을 소모합니다(실패가 도전권을 먹지 않게).
    _validate_wager(account, wager)
    info = stage_catalog.stage_info(stage_no)
    _consume_battle_ticket(account, battle_id, "stage", opponent=f"stage:{stage_no}")
    wager = _charge_wager(account, wager, battle_id, f"스테이지 {stage_no}층")
    stats_view = effective_stats(account)
    player = {**stats_view["stats"], "name": character["name"]}
    opponent = {**info["stats"], "name": info["name"]}
    matchup = estimate_matchup(player, opponent)
    battle = simulate_battle(player, opponent, rng=rng)

    if battle["result"] == "win":
        payout = int(round(wager * float(matchup["win_payout_multiplier"])))
    elif battle["result"] == "draw":
        payout = wager
    else:
        payout = 0

    _pay_out(
        account,
        battle_id,
        payout,
        wager,
        f"아레나 스테이지 {stage_no}층 · {info['name']} {battle['result']}",
        metadata={
            "kind": "stage",
            "stage": stage_no,
            "result": battle["result"],
            "is_boss": bool(info["is_boss"]),
        },
    )
    first_clear = False
    if battle["result"] == "win":
        first_clear = _record_stage_clear(account, stage_no, battle_id)

    rating = int(character["rating"])
    battle.update(
        {
            "battle_id": battle_id,
            "wager": wager,
            "payout": payout,
            "rating_before": rating,
            "rating_after": rating,
        }
    )
    _save_battle(
        account,
        {
            "battle_id": battle_id,
            "opponent_key": f"stage:{stage_no}",
            "opponent_name": info["name"],
            "kind": "stage",
            "difficulty": None,
            "result": battle["result"],
            "wager": wager,
            "payout": payout,
            "rating_before": rating,
            "rating_after": rating,
            "turns": battle["turns"],
            "log": battle["log"],
            "stage": stage_no,
            "is_boss": bool(info["is_boss"]),
            "zone": info["zone_name"],
        },
    )
    response = _battle_response(
        account,
        character,
        battle,
        opponent={
            "key": f"stage:{stage_no}",
            "name": info["name"],
            "emoji": info["emoji"],
            "stats": dict(info["stats"]),
            "stage": stage_no,
            "is_boss": bool(info["is_boss"]),
            "zone_name": info["zone_name"],
            "difficulty": "boss" if info["is_boss"] else "stage",
            "reward_multiplier": matchup["win_payout_multiplier"],
            "win_chance": matchup["win_chance"],
        },
        kind="stage",
    )
    after = stage_progress(account)
    doubled_ready = bool(battle["result"] == "win" and payout > 0)
    response.update(
        {
            "stage": stage_no,
            "stage_info": info,
            "is_boss": bool(info["is_boss"]),
            "zone_name": info["zone_name"],
            "zone_emoji": info["zone_emoji"],
            "first_clear": first_clear,
            "highest_cleared_stage": int(after["highest_cleared_stage"]),
            "next_stage": int(after["next_stage"]),
            "progress": after,
            "reward_token": battle_id if doubled_ready else None,
            "double_available": doubled_ready,
            "double_bonus_chips": payout if doubled_ready else 0,
        }
    )
    return response


def claim_stage_double(
    account: Account, battle_id: str, ad_session: str, ad_unit: str | None = None
) -> dict[str, Any]:
    """스테이지 승리 보상을 광고 시청 후 한 번만 2배로 지급합니다."""
    token = " ".join(str(battle_id or "").split())
    session = " ".join(str(ad_session or "").split())
    if len(token) < 4:
        raise StageProgressMissing("보상 2배를 받을 전투 기록이 올바르지 않습니다.")
    if len(session) < 4:
        raise ArenaError("광고 시청 정보가 올바르지 않습니다. 광고를 다시 봐 주세요.")
    settle = chips.entry_by_dedupe(account, f"arena:{token}:settle")
    meta = settle.get("metadata") if settle else None
    meta = dict(meta) if isinstance(meta, dict) else {}
    if not settle or str(meta.get("kind") or "") != "stage":
        raise StageProgressMissing(
            "스테이지 승리 기록을 찾을 수 없습니다. 새로 도전해 주세요."
        )
    if str(meta.get("result") or "") != "win":
        raise StageProgressMissing("스테이지에서 이긴 전투만 보상을 2배로 받을 수 있습니다.")
    try:
        payout = int(settle.get("delta") or 0)
    except (TypeError, ValueError):
        payout = 0
    if payout <= 0:
        raise StageProgressMissing("이 전투에는 2배로 받을 보상이 없습니다.")

    double_key = f"arena:{account.key}:stage_double:{token}"
    ad_key = f"arena:{account.key}:stage_ad:{session}"
    if chips.has_dedupe(account, double_key):
        raise DuplicateStageReward("이미 보상 2배를 받은 전투입니다. 새 승리에서 다시 받아 보세요.")
    if chips.has_dedupe(account, ad_key):
        raise DuplicateStageReward("이미 사용된 광고입니다. 새 광고를 보고 신청해 주세요.")
    try:
        outcome = chips.append(
            account,
            payout,
            STAGE_DOUBLE_ACTION,
            reason=f"스테이지 {int(meta.get('stage') or 0)}층 승리 보상 2배",
            game="arena",
            session_id=token,
            stage="double",
            dedupe_key=double_key,
            metadata={
                "battle_id": token,
                "stage": int(meta.get("stage") or 0),
                "ad_session": session,
                "bonus": payout,
            },
        )
    except chips.DuplicateChipEntry:
        raise DuplicateStageReward(
            "이미 보상 2배를 받은 전투입니다. 새 승리에서 다시 받아 보세요."
        ) from None
    try:
        chips.append(
            account,
            0,
            STAGE_AD_ACTION,
            reason="스테이지 보상 2배 광고 시청",
            game="arena",
            session_id=token,
            stage="double",
            dedupe_key=ad_key,
            metadata={
                "battle_id": token,
                "ad_unit": (str(ad_unit or "")[:40] or None),
            },
        )
    except chips.DuplicateChipEntry:
        pass
    total = payout * 2
    return {
        "battle_id": token,
        "stage": int(meta.get("stage") or 0),
        "awarded": payout,
        "reward_total": total,
        "doubled": True,
        "chips": outcome.balance,
        "message": (
            f"🎬 광고 시청 완료! 승리 보상 +{payout}칩을 한 번 더 받아 "
            f"이번 승리 총 보상 {total}칩"
        ),
    }


def stage_double_status(account: Account, battle_id: str) -> dict[str, Any]:
    """해당 전투의 2배 수령 여부(결과 시트를 다시 열어도 상태를 맞춥니다)."""
    token = " ".join(str(battle_id or "").split())
    if len(token) < 4:
        return {"battle_id": token, "doubled": False, "available": False}
    settle = chips.entry_by_dedupe(account, f"arena:{token}:settle")
    meta = settle.get("metadata") if settle else None
    meta = dict(meta) if isinstance(meta, dict) else {}
    is_stage_win = bool(
        settle and str(meta.get("kind") or "") == "stage" and str(meta.get("result") or "") == "win"
    )
    doubled = chips.has_dedupe(account, f"arena:{account.key}:stage_double:{token}")
    return {
        "battle_id": token,
        "doubled": doubled,
        "available": bool(is_stage_win and not doubled),
    }


def stage_health() -> dict[str, Any]:
    """스테이지 시스템 요약(진단·운영 화면용)."""
    return {
        "max_designed_stage": stage_catalog.MAX_DESIGNED_STAGE,
        "infinite": True,
        "zones": len(stage_catalog.ZONES),
        "boss_every": 10,
        "progress_storage": "chip_ledger_delta0",
        "clear_action": STAGE_CLEAR_ACTION,
        "double_action": STAGE_DOUBLE_ACTION,
        "double_limit_per_win": 1,
        "reward_engine": "arena_matchup_v1",
        "target_rtp": REWARD_TARGET_RTP,
        "currency": "game_chips",
        "reward_points_used": False,
    }
