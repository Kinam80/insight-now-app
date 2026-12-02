"""사용자 이용권한(entitlement) 통합 조회.

앱·스토어 심사에서 "이 사용자가 지금 무엇을 쓸 수 있는가"를 한 번에 물어볼 수 있도록
Toss 구독 상태와 명예 상점의 광고 제거 부스트를 하나의 응답으로 합칩니다.

- 프리미엄(구독/관리자 부여): `users.role == premium|admin` 또는 `subscriptions`의 유효 행
- 광고 제거: 프리미엄이거나 명예 상점의 `boost_no_ads_1d`(1일권)가 살아 있을 때
- 결제 모드: Toss 키 접두사(test/live)로 판별 — 앱이 테스트 배너를 띄울 때 사용합니다.

`subscriptions` 테이블이 아직 없는 환경(SQL 미적용)에서도 동작해야 하므로,
테이블 조회 실패는 "구독 없음"으로 처리하고 role 기반 판정으로 넘어갑니다.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Mapping

from app.database import supabase_admin as supabase
from app.services import honor, legal
from app.services.points import Account

SUBSCRIPTIONS_TABLE = "subscriptions"
PREMIUM_ROLES = ("premium", "admin")
AD_FREE_BOOST_ID = "boost_no_ads_1d"
PAYMENT_PROVIDER = "toss"
PAYMENT_CONFIRM_ENDPOINT = "/api/payments/confirm"

MODE_TEST = "test"
MODE_LIVE = "live"


def _env(env: Mapping[str, str] | None = None) -> Mapping[str, str]:
    return env if env is not None else os.environ


def payment_mode(env: Mapping[str, str] | None = None) -> str:
    """Toss 키 종류로 결제 모드를 판별합니다.

    `test_sk_...` / `test_gck_...` → test, `live_sk_...` / `live_gck_...` → live.
    키가 없으면 아직 실결제가 연결되지 않은 상태이므로 test로 봅니다.
    """
    values = _env(env)
    for name in ("TOSS_SECRET_KEY", "TOSS_CLIENT_KEY", "TOSS_API_KEY"):
        raw = str(values.get(name) or "").strip().lower()
        if not raw:
            continue
        if "live" in raw:
            return MODE_LIVE
        if "test" in raw:
            return MODE_TEST
    return MODE_TEST


def payment_config(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    values = _env(env)
    secret = str(values.get("TOSS_SECRET_KEY") or "").strip()
    client = str(values.get("TOSS_CLIENT_KEY") or "").strip()
    mode = payment_mode(values)
    return {
        "provider": PAYMENT_PROVIDER,
        "mode": mode,
        "label": "테스트 결제" if mode == MODE_TEST else "실결제",
        "secret_key_configured": bool(secret),
        "client_key_configured": bool(client),
        "confirm_endpoint": PAYMENT_CONFIRM_ENDPOINT,
        "currency": "KRW",
        "warning": (
            "테스트 키로 동작 중입니다. 실제 결제가 승인되지 않습니다."
            if mode == MODE_TEST
            else None
        ),
    }


def _parse(value: Any) -> datetime | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _subscription_rows(user_id: str) -> tuple[list[dict[str, Any]], bool]:
    """(행 목록, 테이블 조회 성공 여부)를 돌려줍니다."""
    if not user_id:
        return [], False
    try:
        rows = (
            supabase.table(SUBSCRIPTIONS_TABLE)
            .select("*")
            .eq("user_id", user_id)
            .execute()
            .data
            or []
        )
    except Exception:  # noqa: BLE001 - SQL 미적용/네트워크 오류는 구독 없음으로 처리
        return [], False
    return [dict(row) for row in rows if isinstance(row, dict)], True


def subscription_summary(user_id: str) -> dict[str, Any]:
    """구독 테이블에서 유효한 구독을 찾아 요약합니다."""
    rows, available = _subscription_rows(user_id)
    now = datetime.now(timezone.utc)
    active: dict[str, Any] | None = None
    expired = False
    for row in rows:
        status = str(row.get("status") or "").strip().lower()
        if status not in ("active", "trialing", "past_due"):
            continue
        expires = _parse(row.get("expires_at"))
        if expires is not None and expires <= now:
            expired = True
            continue
        if active is None or (
            expires is not None
            and (_parse(active.get("expires_at")) is None or expires > _parse(active["expires_at"]))
        ):
            active = row
    return {
        "table_present": available,
        "count": len(rows),
        "active": active is not None,
        "expired": expired,
        "plan": (active or {}).get("plan"),
        "status": (active or {}).get("status"),
        "expires_at": (active or {}).get("expires_at"),
    }


def _ad_free_boost(account: Account) -> dict[str, Any] | None:
    try:
        summary = honor.equipped_summary(account)
    except Exception:  # noqa: BLE001 - 상점 조회 실패가 권한 조회를 막지 않습니다.
        return None
    boosts = summary.get("boosts") or []
    best: dict[str, Any] | None = None
    for boost in boosts:
        if boost.get("id") != AD_FREE_BOOST_ID:
            continue
        expires = _parse(boost.get("expires_at"))
        if expires is None or expires <= datetime.now(timezone.utc):
            continue
        if best is None or str(boost.get("expires_at") or "") > str(best.get("expires_at") or ""):
            best = boost
    return best


def entitlements(account: Account) -> dict[str, Any]:
    """앱이 한 번에 읽는 통합 권한 응답."""
    role = str(account.role or "free").strip().lower()
    role_premium = role in PREMIUM_ROLES
    subscription = subscription_summary(account.user_id or "")
    is_premium = role_premium or bool(subscription["active"])

    if subscription["active"]:
        premium_source = "subscription"
    elif role_premium:
        premium_source = "role"
    else:
        premium_source = None

    boost = _ad_free_boost(account)
    honor_ad_free_active = boost is not None
    if boost is not None:
        ad_free_source = "honor_boost"
        ad_free_until = boost.get("expires_at")
    elif is_premium:
        ad_free_source = "premium"
        ad_free_until = subscription.get("expires_at")
    else:
        ad_free_source = None
        ad_free_until = None

    ads_required = not (is_premium or honor_ad_free_active)
    return {
        "status": "success",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "user": {"nickname": account.nickname, "role": role},
        "is_premium": is_premium,
        "premium": {
            "active": is_premium,
            "source": premium_source,
            "plan": subscription.get("plan"),
            "status": subscription.get("status"),
            "expires_at": subscription.get("expires_at"),
            "role_granted": role_premium,
            "subscription_found": bool(subscription["active"]),
            "subscription_table_present": bool(subscription["table_present"]),
            "subscription_expired": bool(subscription["expired"]),
        },
        "ad_free": {
            "active": not ads_required,
            "until": ad_free_until,
            "source": ad_free_source,
            "honor_boost": honor_ad_free_active,
        },
        "ad_free_until": ad_free_until,
        "honor_ad_free_active": honor_ad_free_active,
        "payment_mode": payment_mode(),
        "payment": payment_config(),
        "features": {
            "premium_reports": is_premium,
            "ad_free": not ads_required,
            "ads_required": ads_required,
            "rew_pred_ad_reward": True,
            "arcade_games": True,
            "gift_card_redemption": True,
            "weekly_leaderboard": True,
        },
        "currency_policy": legal.CURRENCY_POLICY,
        "legal": {
            "version": legal.LEGAL_VERSION,
            "effective_date": legal.EFFECTIVE_DATE,
            "documents": legal.notice_count(),
            "notices_endpoint": legal.NOTICES_ENDPOINT,
            "probability_endpoint": legal.PROBABILITY_ENDPOINT,
            "game_rules_endpoint": legal.RULES_ENDPOINT,
            "investment_disclaimer": legal.INVESTMENT_DISCLAIMER,
        },
    }


def policy() -> dict[str, Any]:
    """4단계 상태 화면용 정책 요약(사용자 데이터 없음)."""
    return {
        "payment": payment_config(),
        "premium": {
            "roles": list(PREMIUM_ROLES),
            "subscription_table": SUBSCRIPTIONS_TABLE,
            "source": "users.role 또는 subscriptions 유효 행",
        },
        "ad_free": {
            "premium_included": True,
            "honor_boost_item": AD_FREE_BOOST_ID,
            "honor_boost_days": 1,
        },
        "features": [
            "premium_reports",
            "ad_free",
            "arcade_games",
            "gift_card_redemption",
            "weekly_leaderboard",
        ],
        "legal": {
            "version": legal.LEGAL_VERSION,
            "documents": legal.notice_count(),
        },
    }
