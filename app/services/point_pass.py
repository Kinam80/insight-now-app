"""일일 레포트 **포인트 월 패스** — 인앱 포인트로 30일 열람권을 삽니다.

무엇인가 (현금 결제 아님)
------------------------
사용자가 출석·광고로 모은 **리워드 포인트**를 차감해, 30일 동안 일일 레포트(장전·
장중·장마감·휴장일 브리핑)를 포인트 차감 없이 여는 이용권입니다. 현금·카드 결제는
없습니다(약관 제4조 3항: "리워드 포인트는 유료로 판매하지 않습니다" — 포인트를
파는 것이 아니라 포인트로 기간을 사는 구조).

가격과 근거
-----------
- 기본 **1,000P / 30일** (`REPORT_PASS_POINT_COST`, `REPORT_PASS_DAYS`로 조정).
- 일일 레포트는 10P이고 하루 3회(장전·장중·장마감)이므로 한 달 30일이면 900P입니다.
  1,000P는 그보다 조금 높게 잡아 "매일 한 건씩 열어 보는 것보다 한 달을 통째로"
  사 두는 쪽이 단순하다는 인상을 줍니다(2026-12-11 기태님 지시로 500P → 1,000P).
  하루 최대 적립은 출석 10 + 광고 25 + 커뮤니티 60 + 라운지 40 ≈ 135P입니다.

저장 방식 (새 테이블·컬럼 없이 동작)
-----------------------------------
패스 구매는 `point_ledger`에 **음수 델타 1건**으로 기록합니다.
- `action = "report_month_pass"`, `dedupe_key = report_month_pass:<account>:<시작시각>`
- 만료일은 저장하지 않고 **구매 시각 + 30일**을 계산합니다(연장 구매는 이전 만료일부터
  이어 붙임). 그래서 DB 마이그레이션 없이 지금 운영 DB에서 바로 동작합니다.
- 같은 시작 시각으로 두 번 요청(더블 클릭)은 `dedupe_key` 유니크 인덱스가 막습니다.
- 취소(reversed)된 구매는 기간 계산에서 뺍니다.

권한 판정 연결
--------------
`app/services/post_access.py`가 `is_active()`를 보고 브리핑을 열어 줍니다
(`unlocked_by = "point_pass"`). 패스가 만료되면 아무것도 하지 않아도 그때부터 다시
포인트 차감 대상이 됩니다(role 플래그처럼 되돌리는 코드가 필요 없음).
"""

from __future__ import annotations

import math
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping

from app.database import supabase_admin as supabase
from app.services import points
from app.services.points import Account

PASS_ACTION = "report_month_pass"
PASS_REASON = "일일 레포트 월 패스"
PASS_PLAN = "report_month_pass"

COST_ENV = "REPORT_PASS_POINT_COST"
DAYS_ENV = "REPORT_PASS_DAYS"
DEFAULT_COST = 1000
DEFAULT_DAYS = 30
MIN_COST = 1
MAX_COST = 100_000
MIN_DAYS = 1
MAX_DAYS = 90

#: 더블 클릭·연타로 두 달치가 결제되지 않도록 두는 최소 간격(초).
PURCHASE_COOLDOWN_SECONDS = 60


def _positive_int(raw: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, value))


def pass_cost(env: Mapping[str, str] | None = None) -> int:
    values = os.environ if env is None else env
    return _positive_int(values.get(COST_ENV), DEFAULT_COST, MIN_COST, MAX_COST)


def pass_days(env: Mapping[str, str] | None = None) -> int:
    values = os.environ if env is None else env
    return _positive_int(values.get(DAYS_ENV), DEFAULT_DAYS, MIN_DAYS, MAX_DAYS)


def _now(now: datetime | None = None) -> datetime:
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current


def _parse(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _purchase_instants(account: Account) -> list[datetime]:
    """패스 구매 시각 목록(취소 제외, 오래된 순)."""
    instants: list[datetime] = []
    if points.storage_mode() == points.MODE_LEDGER:
        columns = (
            "created_at,delta,status"
            if points.ledger_features()["entry_status"]
            else "created_at,delta"
        )
        try:
            rows = (
                supabase.table(points.LEDGER_TABLE)
                .select(columns)
                .eq("account_key", account.key)
                .eq("action", PASS_ACTION)
                .execute()
                .data
                or []
            )
        except Exception:  # noqa: BLE001 - 원장 미적용·일시 오류 → 패스 없음으로 봅니다.
            return []
        for row in rows:
            status = str(row.get("status") or points.ENTRY_POSTED)
            if status != points.ENTRY_POSTED:
                continue
            created = _parse(row.get("created_at"))
            if created is not None:
                instants.append(created)
    else:
        try:
            for row in points._legacy_rewards(account.nickname):  # noqa: SLF001 - 레거시 폴백
                if str(row.get("action") or "") != PASS_ACTION:
                    continue
                if str(row.get("status") or points.ENTRY_POSTED) != points.ENTRY_POSTED:
                    continue
                created = _parse(row.get("created_at"))
                if created is not None:
                    instants.append(created)
        except Exception:  # noqa: BLE001
            return []
    return sorted(instants)


def expiry_from(instants: list[datetime], days: int) -> datetime | None:
    """구매 시각들을 차례로 이어 붙여 최종 만료 시각을 계산합니다.

    패스가 살아 있는 동안 사면 **현재 만료일부터** 연장합니다(겹쳐서 손해 보지 않음).
    """
    expiry: datetime | None = None
    for created in sorted(instants):
        base = created if expiry is None or created > expiry else expiry
        expiry = base + timedelta(days=days)
    return expiry


def status(account: Account, now: datetime | None = None) -> dict[str, Any]:
    """패스 상태(앱 화면·구매 응답이 함께 쓰는 단일 형식)."""
    current = _now(now)
    days = pass_days()
    cost = pass_cost()
    instants = _purchase_instants(account) if account is not None else []
    expiry = expiry_from(instants, days)
    active = expiry is not None and expiry > current
    seconds_left = int((expiry - current).total_seconds()) if active and expiry else 0
    balance = points.balance(account) if account is not None else 0
    return {
        "plan": PASS_PLAN,
        "active": bool(active),
        "cost": cost,
        "days": days,
        "purchased_at": instants[0].isoformat() if instants else None,
        "last_purchased_at": instants[-1].isoformat() if instants else None,
        "expires_at": expiry.isoformat() if expiry else None,
        "days_left": math.ceil(seconds_left / 86_400) if active else 0,
        "hours_left": math.ceil(seconds_left / 3_600) if active else 0,
        "purchase_count": len(instants),
        "balance": balance,
        "can_purchase": account is not None and balance >= cost,
        "shortage": max(0, cost - balance),
        "covers": "일일 레포트 전체(장전·장중·장마감·휴장일)",
        "payment": "in_app_points",
    }


def is_active(account: Account | None, now: datetime | None = None) -> bool:
    """지금 이 계정에 유효한 패스가 있는지(열람 권한 판정용)."""
    if account is None:
        return False
    return bool(status(account, now)["active"])


def purchase(account: Account, now: datetime | None = None) -> dict[str, Any]:
    """포인트로 30일 패스를 삽니다(이미 산 요청이면 추가 차감 없이 현재 상태를 돌려줌).

    반환: `{"status": "purchased"|"already_active", "charged": int, "pass": {...}}`
    잔액 부족은 `points.InsufficientPoints`, 차단 계정은 `points.AccountBlocked`를
    그대로 올려 라우터가 402/403으로 바꿉니다.
    """
    current_time = _now(now)
    days = pass_days()
    cost = pass_cost()
    before = status(account, current_time)

    # 같은 시점(만료일)에서 두 번 사는 요청은 하나로 봅니다.
    start = (
        _parse(before["expires_at"]) if before["expires_at"] else None
    )
    base = max(current_time, start) if start and start > current_time else current_time
    dedupe_key = f"{PASS_ACTION}:{account.key}:{base.replace(microsecond=0).isoformat()}"

    try:
        outcome = points.append_points(
            account,
            -cost,
            PASS_ACTION,
            reason=f"{PASS_REASON} {days}일",
            dedupe_key=dedupe_key,
            min_balance=0,
            cooldown_seconds=PURCHASE_COOLDOWN_SECONDS,
            metadata={
                "plan": PASS_PLAN,
                "days": days,
                "starts_at": base.isoformat(),
                "expires_at": (base + timedelta(days=days)).isoformat(),
            },
        )
    except points.DuplicateEntry:
        return {
            "status": "already_active",
            "charged": 0,
            "pass": status(account, current_time),
            "message": "이미 같은 시점에 구매가 접수되었습니다. 추가 차감은 없습니다.",
        }
    except points.CooldownActive:
        return {
            "status": "already_active",
            "charged": 0,
            "pass": status(account, current_time),
            "message": "방금 구매한 패스가 있습니다. 잠시 뒤 다시 시도해 주세요.",
        }

    after = status(account, current_time)
    return {
        "status": "purchased",
        "charged": cost,
        "balance": outcome.balance,
        "entry_status": outcome.status,
        "pass": after,
        "message": f"{days}일 일일 레포트 이용권을 열었습니다.",
    }


def covers_post(account: Account | None, post: Mapping[str, Any] | None = None) -> bool:
    """이 글(없으면 전체)을 패스로 볼 수 있는지 — 열람 권한 판정 편의 함수."""
    return is_active(account)
