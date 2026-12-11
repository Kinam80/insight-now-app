"""일일 브핑(레포트)의 리워드 포인트 유료 열람 정책.

배경
- 일일 브리핑(장시작 전·장중·장마감·휴장일)은 지금까지 `access_type="free"`로
  발행되어 누구나 본문을 읽을 수 있었습니다.
- 이 모듈은 브리핑을 **리워드 포인트로 여는 유료 글**로 바꾸는 기준을 한곳에 모읍니다.

가격
- 기본 10P, 환경변수 `BRIEFING_POINT_COST`로 조정합니다.
- 앱의 보상 구조(보상형 광고 1회 5P·하루 25P, 출석 10P, 글 20P)에서 하루 3회
  브리핑(장전·장중·장마감)을 모두 열어도 30P로, 하루 적립 한도 안에서 감당됩니다.

차감과 열람권
- 열람은 `point_ledger` 원장에 **음수 델타 1건**으로만 기록합니다(게임 칩 아님).
  - `action="post_unlock"`, `dedupe_key="post_unlock:<account_key>:<post_id>"`.
  - `dedupe_key` 유니크 인덱스가 동시 요청에서도 이중 차감을 막습니다.
  - 그 행이 곧 열람권이므로 별도 테이블 없이도 운영 DB에서 바로 동작합니다.
- 한 번 연 글은 다시 열어도 차감하지 않습니다.

정책 판정
- 잠금 여부는 저장된 `access_type` 값이 아니라 **레포트 카테고리(또는 회차 접두사)**로
  판정합니다. 그래서 배포 즉시 기존에 무료로 발행된 브리핑(최신 [휴장일] 포함)도
  잠기고, 새 발행분은 `access_type="points"`·`point_cost`로 저장됩니다.
- 관리자와 프리미엄(구독·부여) 계정은 `premium_reports` 권한으로 무료 열람합니다.

`analysis_posts.point_cost` 컬럼이 아직 없는 운영 DB에서도 동작해야 하므로,
읽기·쓰기 모두 컬럼 누락(PGRST204) 시 환경변수 기본값으로 대체합니다.
"""

from __future__ import annotations

import os
import re
import threading
import time
from typing import Any, Iterable, Mapping

from app.database import supabase_admin as supabase
from app.services import point_pass, points
from app.services.points import Account

ACCESS_FREE = "free"
ACCESS_PREMIUM_ONLY = "premium_only"
ACCESS_SINGLE = "paid_single"  # 토스 단건 결제
ACCESS_POINTS = "points"  # API가 돌려주는 논리적 접근 유형(포인트 차감 열람)

# 운영 DB의 `analysis_posts.access_type`은 postgres enum `post_access`이며
# 값이 free/premium_only/paid_single 세 개뿐입니다(2026-12-05 확인).
# enum에 `points`를 추가하려면 DDL이 필요하므로, 브리핑은 **저장할 때는**
# 기존 값인 `paid_single`을 쓰고 **읽을 때**는 카테고리 기준으로 `points`를 돌려줍니다.
STORED_POINTS_ACCESS = ACCESS_SINGLE

BRIEFING_CATEGORY = "레포트"
BRIEFING_TITLE_PREFIXES: tuple[str, ...] = (
    "[장시작 전]",
    "[장중]",
    "[장마감]",
    "[휴장일]",
    # 발행 날짜를 붙인 휴장일 브리핑(`[휴장일·12/6] …`)도 같은 정책을 받습니다.
    "[휴장일·",
)

DEFAULT_POINT_COST = 10
POINT_COST_ENV = "BRIEFING_POINT_COST"
MIN_POINT_COST = 1
MAX_POINT_COST = 1_000

UNLOCK_ACTION = "post_unlock"
UNLOCK_REASON = "일일 브리핑 열람"
POINT_COST_COLUMN = "point_cost"
TEASER_MAX_CHARS = 280
TEASER_MAX_LINES = 3

PREMIUM_ROLES = ("premium", "admin")

# `analysis_posts.point_cost` 컬럼 적용 여부는 한 번만 확인해 캐시합니다.
# (컬럼이 없는 운영 DB에서 발행·목록 조회가 매번 실패하지 않도록)
_PROBE_TTL_SECONDS = 600.0
_probe_lock = threading.Lock()
_probe_state: dict[str, Any] = {"supported": None, "checked_at": 0.0}


def reset_probe() -> None:
    """컬럼 지원 여부 캐시를 버립니다(테스트·SQL 적용 직후)."""
    with _probe_lock:
        _probe_state["supported"] = None
        _probe_state["checked_at"] = 0.0


def supports_point_cost(client: Any = None, *, force: bool = False) -> bool:
    """`analysis_posts.point_cost` 컬럼이 있는 DB인지 확인합니다(캐시)."""
    now = time.monotonic()
    with _probe_lock:
        checked_at = float(_probe_state["checked_at"] or 0.0)
        supported = _probe_state["supported"]
        if not force and supported is not None and now - checked_at < _PROBE_TTL_SECONDS:
            return bool(supported)

    table = client or supabase
    try:
        table.table("analysis_posts").select(POINT_COST_COLUMN).limit(1).execute()
        result = True
    except Exception:  # noqa: BLE001 - 컬럼 미적용·일시 오류 모두 "미지원"으로 봅니다.
        result = False

    with _probe_lock:
        _probe_state["supported"] = result
        _probe_state["checked_at"] = now
    return result


def point_cost(env: Mapping[str, str] | None = None) -> int:
    """브리핑 1건을 여는 포인트 가격(환경변수로 조정)."""
    values = os.environ if env is None else env
    raw = str(values.get(POINT_COST_ENV) or "").strip()
    if not raw:
        return DEFAULT_POINT_COST
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_POINT_COST
    return max(MIN_POINT_COST, min(MAX_POINT_COST, value))


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def is_briefing(post: Mapping[str, Any] | None) -> bool:
    """일일 브리핑(자동 발행 레포트)인지 판정합니다."""
    if not post:
        return False
    if _text(post.get("category")) == BRIEFING_CATEGORY:
        return True
    title = _text(post.get("title"))
    return any(title.startswith(prefix) for prefix in BRIEFING_TITLE_PREFIXES)


def effective_access(post: Mapping[str, Any] | None) -> str:
    """화면·API가 따라야 하는 실제 접근 유형."""
    if is_briefing(post):
        return ACCESS_POINTS
    return _text((post or {}).get("access_type")) or ACCESS_FREE


def cost_for(post: Mapping[str, Any] | None) -> int:
    """글에 저장된 포인트 가격(없으면 환경변수 기본값)."""
    raw = (post or {}).get(POINT_COST_COLUMN)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return point_cost()
    if value <= 0:
        return point_cost()
    return min(MAX_POINT_COST, value)


def requires_point_unlock(post: Mapping[str, Any] | None) -> bool:
    return effective_access(post) == ACCESS_POINTS


def premium_allowed(account: Account | None) -> bool:
    """프리미엄 구독·관리자 계정은 브리핑을 무료로 봅니다."""
    if account is None:
        return False
    return _text(getattr(account, "role", "")).lower() in PREMIUM_ROLES


def pass_allowed(account: Account | None, pass_active: bool | None = None) -> bool:
    """포인트로 산 **월 패스**가 살아 있는지 봅니다.

    목록처럼 여러 글을 한 번에 계산하는 곳에서는 `pass_active`를 미리 구해 넘겨
    원장 조회를 한 번으로 줄입니다(`app/services/point_pass.py`).
    """
    if account is None:
        return False
    if pass_active is not None:
        return bool(pass_active)
    try:
        return point_pass.is_active(account)
    except Exception:  # noqa: BLE001 - 패스 조회 실패가 열람 판정을 막지 않도록 합니다.
        return False


def unlock_key(account_key: str, post_id: str) -> str:
    return f"{UNLOCK_ACTION}:{account_key}:{post_id}"


def _legacy_unlock_keys(account: Account) -> set[str]:
    try:
        rows = points._legacy_rewards(account.nickname)  # noqa: SLF001 - 레거시 폴백
    except Exception:  # noqa: BLE001
        return set()
    keys: set[str] = set()
    for row in rows:
        key = _text(row.get("dedupe_key"))
        if key.startswith(f"{UNLOCK_ACTION}:"):
            keys.add(key)
    return keys


def unlocked_post_ids(account: Account | None) -> set[str]:
    """해당 계정이 포인트로 연 글 id 집합을 한 번의 조회로 가져옵니다.

    목록 화면에서 글마다 원장을 조회하지 않도록(PostgREST 왕복 최소화)
    `post_unlock` 기록 전체의 dedupe_key를 읽어 id만 뽑습니다.
    """
    if account is None:
        return set()
    keys: Iterable[str]
    if points.storage_mode() == points.MODE_LEDGER:
        keys = set()
        try:
            rows = (
                supabase.table(points.LEDGER_TABLE)
                .select("dedupe_key,status")
                .eq("account_key", account.key)
                .eq("action", UNLOCK_ACTION)
                .execute()
                .data
                or []
            )
            keys = {
                _text(row.get("dedupe_key"))
                for row in rows
                if _text(row.get("status") or "posted") == points.ENTRY_POSTED
            }
        except Exception:  # noqa: BLE001
            # status 컬럼이 없는 초기 원장이면 컬럼 없이 한 번 더 시도합니다.
            try:
                rows = (
                    supabase.table(points.LEDGER_TABLE)
                    .select("dedupe_key")
                    .eq("account_key", account.key)
                    .eq("action", UNLOCK_ACTION)
                    .execute()
                    .data
                    or []
                )
                keys = {_text(row.get("dedupe_key")) for row in rows}
            except Exception:  # noqa: BLE001
                keys = set()
    else:
        keys = _legacy_unlock_keys(account)

    prefix = f"{UNLOCK_ACTION}:{account.key}:"
    result: set[str] = set()
    for key in keys:
        if key.startswith(prefix):
            post_id = key[len(prefix):]
            if post_id:
                result.add(post_id)
    return result


def has_unlocked(account: Account | None, post_id: str) -> bool:
    if account is None or not post_id:
        return False
    return post_id in unlocked_post_ids(account)


_SUMMARY_HEADING = re.compile(r"^#{1,6}\s*(30초 요약|요약)")
_BULLET = re.compile(r"^\s*[-*•]\s*")


def teaser(content: Any, *, max_chars: int = TEASER_MAX_CHARS, max_lines: int = TEASER_MAX_LINES) -> str:
    """잠긴 화면에서 '포인트를 써서라도 보고 싶게' 보여 줄 맛보기 문장.

    본문의 `## 30초 요약` 첫 2~3줄을 쓰고, 그런 절이 없으면 첫 문단을 씁니다.
    """
    text = _text(content)
    if not text:
        return ""

    lines = text.splitlines()
    picked: list[str] = []
    in_summary = False
    for line in lines:
        stripped = line.strip()
        if _SUMMARY_HEADING.match(stripped):
            in_summary = True
            continue
        if not in_summary:
            continue
        if stripped.startswith("#"):
            break
        if not stripped:
            if picked:
                break
            continue
        picked.append(_BULLET.sub("", stripped))
        if len(picked) >= max_lines:
            break

    if not picked:
        for line in lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith(">"):
                continue
            picked.append(_BULLET.sub("", stripped))
            break

    joined = " ".join(picked).strip()
    if len(joined) > max_chars:
        joined = joined[: max_chars - 1].rstrip() + "…"
    return joined


def public_fields(
    post: Mapping[str, Any],
    account: Account | None = None,
    unlocked: set[str] | None = None,
    pass_active: bool | None = None,
) -> dict[str, Any]:
    """목록·피드용 접근 정보(가격·잠금·열람 여부).

    목록에서는 `unlocked_post_ids()`와 `point_pass.is_active()`를 한 번만 구해
    `unlocked`·`pass_active`로 넘기세요.
    """
    access = effective_access(post)
    payload: dict[str, Any] = {"access_type": access}
    if access == ACCESS_POINTS:
        unlocked_by: str | None = None
        if premium_allowed(account):
            is_unlocked, unlocked_by = True, "premium"
        elif pass_allowed(account, pass_active):
            is_unlocked, unlocked_by = True, "point_pass"
        else:
            ids = unlocked if unlocked is not None else unlocked_post_ids(account)
            is_unlocked = _text(post.get("id")) in ids
            unlocked_by = "points" if is_unlocked else None
        payload.update(
            {
                POINT_COST_COLUMN: cost_for(post),
                "is_locked": not is_unlocked,
                "is_unlocked": bool(is_unlocked),
                "unlocked_by": unlocked_by,
                "pass_covered": bool(
                    is_unlocked and unlocked_by in ("point_pass", "premium")
                ),
            }
        )
    return payload


def view_for(
    post: dict[str, Any],
    account: Account | None = None,
    pass_active: bool | None = None,
) -> dict[str, Any]:
    """상세 응답용: 접근 권한을 계산해 본문 노출 여부를 정합니다."""
    access = effective_access(post)
    base = dict(post)
    base["access_type"] = access

    if access == ACCESS_FREE:
        return base

    if access == ACCESS_PREMIUM_ONLY:
        if premium_allowed(account):
            return {**base, "is_locked": False, "is_unlocked": True}
        return {
            "id": post.get("id"),
            "title": post.get("title"),
            "preview": post.get("preview"),
            "category": post.get("category"),
            "published_at": post.get("published_at"),
            "access_type": access,
            "is_locked": True,
            "is_unlocked": False,
            "message": "구독자 전용 콘텐츠입니다.",
        }

    if access == ACCESS_SINGLE:
        # 단건 결제(Toss) 글은 구매 확인을 라우터에서 먼저 합니다. 여기서는
        # 본문을 돌려주지 않아 `/unlock` 같은 다른 경로로 우회할 수 없게 합니다.
        return {
            "id": post.get("id"),
            "title": post.get("title"),
            "preview": post.get("preview"),
            "category": post.get("category"),
            "published_at": post.get("published_at"),
            "access_type": access,
            "single_price": post.get("single_price"),
            "is_locked": True,
            "is_unlocked": False,
            "message": "단건 결제가 필요한 콘텐츠입니다.",
        }

    cost = cost_for(post)
    if premium_allowed(account):
        return {
            **base,
            POINT_COST_COLUMN: cost,
            "is_locked": False,
            "is_unlocked": True,
            "unlocked_by": "premium",
        }
    if pass_allowed(account, pass_active):
        return {
            **base,
            POINT_COST_COLUMN: cost,
            "is_locked": False,
            "is_unlocked": True,
            "unlocked_by": "point_pass",
        }
    if account is not None and post.get("id") in unlocked_post_ids(account):
        return {
            **base,
            POINT_COST_COLUMN: cost,
            "is_locked": False,
            "is_unlocked": True,
            "unlocked_by": "points",
        }

    return {
        "id": post.get("id"),
        "title": post.get("title"),
        "preview": post.get("preview"),
        "category": post.get("category"),
        "published_at": post.get("published_at"),
        "access_type": access,
        POINT_COST_COLUMN: cost,
        "is_locked": True,
        "is_unlocked": False,
        "teaser": teaser(post.get("content")),
        "message": f"리워드 {cost}P로 열람할 수 있는 브리핑입니다.",
        "required_points": cost,
    }


def unlock(
    account: Account, post: dict[str, Any], pass_active: bool | None = None
) -> dict[str, Any]:
    """포인트로 브리핑을 엽니다(이미 열었으면 차감 없이 통과).

    반환: `{"charged": int, "balance": int, "post": {...}, "status": str}`
    잔액 부족은 `points.InsufficientPoints`, 동시 요청 중복은 흡수합니다.
    월 패스가 살아 있으면 차감 없이 `status="point_pass"`로 통과합니다.
    """
    post_id = _text(post.get("id"))
    cost = cost_for(post)

    if premium_allowed(account):
        return {
            "status": "premium",
            "charged": 0,
            "balance": points.balance(account),
            "post": view_for(post, account),
        }

    if pass_allowed(account, pass_active):
        return {
            "status": "point_pass",
            "charged": 0,
            "balance": points.balance(account),
            "post": view_for(post, account, pass_active=True),
        }

    if post_id and post_id in unlocked_post_ids(account):
        return {
            "status": "already_unlocked",
            "charged": 0,
            "balance": points.balance(account),
            "post": view_for(post, account),
        }

    if post_id == "":
        raise ValueError("post_id_missing")

    outcome = points.append_points(
        account,
        -cost,
        UNLOCK_ACTION,
        reason=f"{UNLOCK_REASON}: {_text(post.get('title'))[:40]}",
        dedupe_key=unlock_key(account.key, post_id),
        min_balance=0,
        metadata={
            "post_id": post_id,
            "title": _text(post.get("title"))[:120],
            "point_cost": cost,
        },
    )
    return {
        "status": "unlocked",
        "charged": cost,
        "balance": outcome.balance,
        "post": view_for(post, account),
    }


def apply_paid_policy(client: Any = None, *, access_type: str = STORED_POINTS_ACCESS) -> dict[str, Any]:
    """이미 무료로 발행된 브리핑을 유료 정책으로 정리합니다(멱등).

    `point_cost` 컬럼이 없는 DB에서는 접근 유형만 바꾸고, 가격은 환경변수
    기본값을 씁니다. 실패해도 발행 자체를 막지 않도록 호출부에서 감싸 씁니다.
    """
    table = client or supabase
    cost = point_cost()
    payload: dict[str, Any] = {"access_type": access_type}
    if supports_point_cost(table):
        payload[POINT_COST_COLUMN] = cost
    updated = (
        table.table("analysis_posts")
        .update(payload)
        .eq("category", BRIEFING_CATEGORY)
        .eq("access_type", ACCESS_FREE)
        .execute()
    )
    rows = list(getattr(updated, "data", None) or [])
    return {
        "updated": len(rows),
        "point_cost": cost,
        "point_cost_column": POINT_COST_COLUMN in payload,
    }
