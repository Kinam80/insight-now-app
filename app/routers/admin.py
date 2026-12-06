from __future__ import annotations

import os
from datetime import date as date_type, datetime, timezone
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query
from pydantic import BaseModel, EmailStr, Field

from app.core.auth import resolve_identity
from app.core.security import hash_password
from app.database import supabase_admin as supabase
from app.routers.chat import (
    ADMIN_IDENTIFIER_MAX_LENGTH,
    _clean_admin_identifier,
    _community_leaderboard,
    _community_snapshot,
    _live_history,
    admin_adjust_points,
)
from app.services import chips, ledger_audit, leaderboard, points, rewards
from app.services.auth_service import is_admin_email, normalize_email

router = APIRouter(prefix="/admin", tags=["관리자 콘솔"])


class UserUpdateRequest(BaseModel):
    email: EmailStr | None = None
    role: Literal["free", "premium", "admin"] | None = None
    nickname: str | None = Field(default=None, min_length=2, max_length=18)


class PasswordResetRequest(BaseModel):
    new_password: str = Field(min_length=8, max_length=128)


class PointAdjustmentRequest(BaseModel):
    # 대상은 표시 이름·이메일·사용자 UUID 모두 가능합니다(120자까지).
    nickname: str = Field(min_length=2, max_length=ADMIN_IDENTIFIER_MAX_LENGTH)
    delta: int = Field(ge=-1000000, le=1000000)
    reason: str = Field(min_length=2, max_length=80)


class ChipAdjustmentRequest(BaseModel):
    """게임 칩(chip_ledger) 수동 조정 요청 — 명예 포인트와는 별도 원장입니다."""

    nickname: str = Field(min_length=2, max_length=ADMIN_IDENTIFIER_MAX_LENGTH)
    delta: int = Field(ge=-1000000, le=1000000)
    reason: str = Field(min_length=2, max_length=80)


class LedgerReviewRequest(BaseModel):
    decision: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=120)


class AccountStatusRequest(BaseModel):
    status: Literal["active", "flagged", "blocked"]
    reason: str | None = Field(default=None, max_length=120)


class FulfillRedemptionRequest(BaseModel):
    voucher_code: str = Field(min_length=4, max_length=120)
    note: str | None = Field(default=None, max_length=200)


class CancelRedemptionRequest(BaseModel):
    reason: str = Field(min_length=2, max_length=200)


def _user_row(**filters: str) -> dict | None:
    """users 테이블에서 조건에 맞는 행 하나를 읽습니다."""
    query = supabase.table("users").select("id, email, role")
    for column, value in filters.items():
        query = query.eq(column, value)
    return (query.limit(1).execute().data or [None])[0]


def _mark_admin(user_id: str) -> None:
    """설정된 관리자 계정의 DB 역할이 뒤처졌을 때 고쳐 줍니다(실패해도 무시)."""
    if not user_id:
        return
    try:
        supabase.table("users").update({"role": "admin"}).eq("id", user_id).execute()
    except Exception:
        pass


def require_admin(authorization: str | None = Header(default=None)) -> dict:
    """관리자 권한을 검증합니다.

    서버가 발급한 JWT(비밀번호 검증 통과) 또는 Supabase Auth 토큰을 받아
    ① users.role == 'admin' 이면 통과,
    ② 설정된 관리자 이메일(ADMIN_EMAILS/ADMIN_EMAIL, 기본 hancum2@gmail.com)이면
       DB 역할이 뒤처져 있어도 통과시키고 역할을 고칩니다.
    ③ 둘 다 아니면 403. (Supabase 토큰의 user_metadata 역할은 신뢰하지 않습니다.)
    """
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="관리자 로그인이 필요합니다.")
    identity = resolve_identity(authorization)
    if not identity or not identity.get("sub"):
        raise HTTPException(status_code=401, detail="관리자 로그인이 필요합니다.")
    user_id = str(identity["sub"])
    email = normalize_email(identity.get("email"))
    try:
        account = _user_row(id=user_id)
        if account is None and email:
            account = _user_row(email=email)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="관리자 권한을 확인할 수 없습니다.") from exc
    if account:
        user_id = str(account.get("id") or user_id)
        email = normalize_email(account.get("email")) or email
    role = str((account or {}).get("role") or "")
    configured_admin = bool(email) and is_admin_email(email)
    signed_admin = identity.get("source") == "local" and identity.get("role") == "admin"
    if role == "admin" or configured_admin or (account is None and signed_admin):
        if configured_admin and role != "admin":
            _mark_admin(user_id)
        return {**identity, "sub": user_id, "role": "admin", "email": email or None}
    raise HTTPException(
        status_code=403,
        detail=f"관리자 권한이 없습니다. (계정 역할: {role or '확인 불가'})",
    )


def _user_rows(limit: int = 200) -> list[dict]:
    try:
        result = (
            supabase.table("users")
            .select("id, email, nickname, role, created_at")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return list(result.data or [])
    except Exception as exc:
        raise HTTPException(status_code=503, detail="회원 정보를 불러올 수 없습니다.") from exc


@router.get("/stats")
def get_admin_stats(_: dict = Depends(require_admin)):
    users = _user_rows()
    try:
        published_posts = (
            supabase.table("analysis_posts")
            .select("id", count="exact")
            .eq("is_published", True)
            .limit(1)
            .execute()
        )
        post_count = int(published_posts.count or 0)
    except Exception:
        post_count = 0
    try:
        payment_rows = supabase.table("payments").select("amount, status").limit(500).execute().data or []
        completed = [row for row in payment_rows if str(row.get("status", "")).lower() in {"done", "paid", "success"}]
        revenue = sum(int(row.get("amount") or 0) for row in completed)
    except Exception:
        revenue = 0
    snapshot = _community_snapshot(60)
    live_messages = _live_history(80)
    return {
        "status": "success",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_users": len(users),
        "free_users": sum(1 for user in users if user.get("role") == "free"),
        "premium_users": sum(1 for user in users if user.get("role") == "premium"),
        "admin_users": sum(1 for user in users if user.get("role") == "admin"),
        "total_revenue": revenue,
        "total_posts": post_count,
        "community_posts": len(snapshot["posts"]),
        "recent_live_messages": len(live_messages),
    }


@router.get("/users")
def get_users(limit: int = 200, _: dict = Depends(require_admin)):
    return {"status": "success", "users": _user_rows(min(max(limit, 1), 500))}


@router.patch("/users/{user_id}")
def update_user(user_id: str, data: UserUpdateRequest, _: dict = Depends(require_admin)):
    changes = data.model_dump(exclude_none=True)
    if not changes:
        raise HTTPException(status_code=422, detail="변경할 회원 정보가 없습니다.")
    try:
        if "email" in changes:
            supabase.auth.admin.update_user_by_id(
                user_id, {"email": str(changes["email"]), "email_confirm": True}
            )
        result = supabase.table("users").update(changes).eq("id", user_id).execute()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="회원 정보를 변경하지 못했습니다.") from exc
    if not result.data:
        raise HTTPException(status_code=404, detail="회원을 찾을 수 없습니다.")
    return {"status": "updated", "user": result.data[0]}


@router.post("/users/{user_id}/reset-password")
def reset_user_password(user_id: str, data: PasswordResetRequest, _: dict = Depends(require_admin)):
    """관리자가 회원의 로그인 비밀번호를 재설정합니다. 비밀번호 원문은 저장·반환하지 않습니다."""
    try:
        supabase.auth.admin.update_user_by_id(user_id, {"password": data.new_password})
        result = (
            supabase.table("users")
            .update({"password_hash": hash_password(data.new_password)})
            .eq("id", user_id)
            .execute()
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail="비밀번호를 재설정하지 못했습니다.") from exc
    if not result.data:
        raise HTTPException(status_code=404, detail="회원을 찾을 수 없습니다.")
    return {"status": "updated", "message": "비밀번호가 재설정되었습니다."}


@router.delete("/users/{user_id}")
def delete_user_account(user_id: str, admin: dict = Depends(require_admin)):
    """회원 탈퇴를 수행합니다. 현재 로그인한 관리자는 자기 계정을 삭제할 수 없습니다."""
    if user_id == admin.get("sub"):
        raise HTTPException(status_code=409, detail="현재 로그인한 관리자 계정은 여기서 삭제할 수 없습니다.")
    try:
        existing = supabase.table("users").select("id").eq("id", user_id).limit(1).execute()
        if not existing.data:
            raise HTTPException(status_code=404, detail="회원을 찾을 수 없습니다.")
        supabase.auth.admin.delete_user(user_id)
        supabase.table("users").delete().eq("id", user_id).execute()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="회원 탈퇴를 처리하지 못했습니다.") from exc
    return {"status": "deleted", "message": "회원 계정이 삭제되었습니다."}


@router.get("/community/leaderboard")
def get_community_leaderboard(limit: int = 20, _: dict = Depends(require_admin)):
    return {
        "status": "success",
        "leaderboard": _community_leaderboard(limit),
        "notice": "머니 포인트는 현금화·양도·거래가 불가능한 명예·배지용 포인트입니다.",
    }


@router.post("/community/points")
def adjust_community_points(data: PointAdjustmentRequest, _: dict = Depends(require_admin)):
    profile = admin_adjust_points(data.nickname, data.delta, data.reason)
    # 관리자 콘솔이 바로 읽을 수 있도록 닉네임·적용값·현재 포인트를 최상위에도 둡니다.
    return {"status": "updated", "profile": profile, **profile}


def _clean_admin_nickname(value: str) -> str:
    """관리자 조정 입력(표시 이름·이메일·사용자 UUID)을 정리합니다.

    18자로 자르면 긴 이메일·36자 UUID가 잘려 다른 회원을 가리키거나 422가 나고,
    커뮤니티 금칙어 필터가 관리자 식별자를 막을 수도 있어 전용 정제를 씁니다.
    """
    return _clean_admin_identifier(value)


def _admin_target_account(nickname: str) -> points.Account:
    """관리자 조정 대상은 반드시 실제 로그인 계정이어야 합니다.

    미등록 닉네임을 legacy 계정으로 조용히 기록하면 모바일의 user UUID
    원장과 분리되어 관리자 화면에서는 성공하지만 휴대폰에는 반영되지 않습니다.
    """
    account = points.account_for_identifier(nickname)
    if account is None or not account.authenticated:
        raise HTTPException(
            status_code=404,
            detail="실제 회원의 표시 이름·이메일·사용자 ID를 입력해 주세요. 레거시 별칭에는 조정할 수 없습니다.",
        )
    return account


def _chip_and_point_balances(account: points.Account) -> dict:
    """한 계정의 게임 칩 잔액과 명예 포인트 잔액을 함께 읽습니다.

    두 재화는 서로 다른 원장(`chip_ledger` / `point_ledger`)이라 읽기만 하며,
    어느 쪽도 다른 쪽으로 옮기지 않습니다.
    """
    try:
        chip_balance = chips.balance(account)
    except Exception as exc:  # noqa: BLE001 - 저장소 장애는 503으로 알립니다.
        raise HTTPException(status_code=503, detail="게임 칩 잔액을 확인할 수 없습니다.") from exc
    try:
        point_balance = max(0, points.balance(account))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail="명예 포인트 잔액을 확인할 수 없습니다.") from exc
    return {
        "nickname": account.nickname,
        "chip_balance": chip_balance,
        "point_balance": point_balance,
        **points.profile(account, point_balance),
    }


@router.get("/community/balances")
def get_community_balances(
    nickname: str = Query(
        min_length=2,
        max_length=ADMIN_IDENTIFIER_MAX_LENGTH,
        description="표시 이름·이메일 또는 사용자 ID",
    ),
    _: dict = Depends(require_admin),
):
    """대상 회원의 명예 포인트 잔액과 게임 칩 잔액을 함께 돌려줍니다(조정 전후 확인용).

    조정 API와 같이 **실제 회원만** 대상입니다. 없는 닉네임을 레거시 별칭으로
    읽으면 첫 조회에 500 시작 칩이 생기고 관리자 화면에만 보이는 가짜 잔액이
    나타나므로, 실회원이 아니면 404로 동일하게 알립니다.
    """
    clean_nickname = _clean_admin_nickname(nickname)
    account = _admin_target_account(clean_nickname)
    return {
        "status": "success",
        **_chip_and_point_balances(account),
        "chip_storage": chips.storage_mode(),
        "notice": "게임 칩은 명예 포인트·기프티콘과 환전되지 않는 별도 원장입니다.",
    }


@router.post("/community/chips")
def adjust_community_chips(data: ChipAdjustmentRequest, admin: dict = Depends(require_admin)):
    """관리자 전용 게임 칩 수동 조정.

    명예 포인트 조정(`/community/points`)과 달리 `chip_ledger`에만 기록합니다.
    차감은 현재 잔액을 넘지 않도록 제한하고, 실제 적용값과 두 잔액을 함께 돌려줍니다.
    """
    nickname = _clean_admin_nickname(data.nickname)
    reason = " ".join(str(data.reason or "").split())[:80]
    if not data.delta:
        raise HTTPException(status_code=422, detail="조정할 게임 칩을 입력해 주세요.")
    account = _admin_target_account(nickname)
    try:
        current = max(0, chips.balance(account))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail="게임 칩 잔액을 확인할 수 없습니다.") from exc
    applied_delta = max(-current, data.delta) if data.delta < 0 else data.delta
    if not applied_delta:
        raise HTTPException(
            status_code=422, detail="현재 게임 칩보다 더 많이 차감할 수 없습니다."
        )
    try:
        outcome = chips.append(
            account,
            applied_delta,
            "admin_adjustment",
            reason=f"관리자 조정: {reason}",
            min_balance=0,
            metadata={"actor": str(admin.get("sub") or admin.get("email") or "admin")},
        )
    except chips.InsufficientChips as exc:
        raise HTTPException(
            status_code=422, detail="현재 게임 칩보다 더 많이 차감할 수 없습니다."
        ) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail="게임 칩을 조정하지 못했습니다.") from exc
    try:
        point_balance = max(0, points.balance(account))
    except Exception:  # noqa: BLE001 - 칩 조정은 이미 끝났으므로 포인트 잔액만 비웁니다.
        point_balance = None
    balances = {
        "nickname": account.nickname,
        "adjusted": applied_delta,
        "reason": reason,
        "chip_balance": outcome.balance,
        "point_balance": point_balance,
    }
    if point_balance is not None:
        balances.update(points.profile(account, point_balance))
    return {
        "status": "updated",
        **balances,
        "notice": "게임 칩은 명예 포인트·기프티콘과 환전되지 않는 별도 원장입니다.",
    }


@router.get("/rewards/redemptions")
def get_reward_redemptions(
    status: str | None = Query(default="pending", description="pending|fulfilled|cancelled|all"),
    limit: int = 100,
    _: dict = Depends(require_admin),
):
    """기프티콘 교환 요청 목록(상태 필터) — 관리자 발송 처리용."""
    try:
        data = rewards.list_all(status, limit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "status": "success",
        **data,
        "notice": "리워드 포인트로만 교환된 요청입니다. 게임 칩은 관여하지 않습니다.",
    }


@router.post("/rewards/redemptions/{request_id}/fulfill")
def fulfill_reward_redemption(
    request_id: str,
    data: FulfillRedemptionRequest,
    admin: dict = Depends(require_admin),
):
    """상품권 번호(핀/바코드)를 등록하고 발송 완료로 바꿉니다."""
    actor = str(admin.get("sub") or admin.get("email") or "admin")
    try:
        row = rewards.fulfill(request_id, data.voucher_code, data.note, actor=actor)
    except rewards.RedemptionNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except rewards.RedemptionStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except rewards.StorageUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"status": "fulfilled", "redemption": row}


@router.post("/rewards/redemptions/{request_id}/cancel")
def cancel_reward_redemption(
    request_id: str,
    data: CancelRedemptionRequest,
    admin: dict = Depends(require_admin),
):
    """교환 요청을 취소하고 차감한 리워드 포인트를 돌려줍니다."""
    actor = str(admin.get("sub") or admin.get("email") or "admin")
    try:
        row = rewards.cancel(request_id, data.reason, actor=actor)
    except rewards.RedemptionNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except rewards.RedemptionStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except rewards.StorageUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except rewards.RefundFailed as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {
        "status": "cancelled",
        "redemption": row,
        "refunded_points": row.get("refunded", 0),
        "already": row.get("already", False),
    }


@router.post("/leaderboard/weekly/award")
def award_weekly_leaderboard(
    week: str | None = Query(default=None, description="2026-W48 (기본: 지난주)"),
    force: bool = False,
    _: dict = Depends(require_admin),
):
    """지난주(또는 지정한 주) 1위에게 아케이드 왕 칭호를 지급합니다."""
    try:
        result = leaderboard.ensure_weekly_award(week_key=week, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"status": "success", **result}


@router.get("/leaderboard/weekly")
def get_weekly_leaderboard_admin(
    limit: int = 20, week: str | None = Query(default=None), _: dict = Depends(require_admin)
):
    """주간 칩 랭킹(관리자 확인용, 계정 키 포함)."""
    try:
        window = leaderboard.window_for_key(week) if week else leaderboard.week_window()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    board = leaderboard.standings(window, limit)
    return {
        "status": "success",
        "week": {"key": window["key"], "label": window["label"]},
        "storage": board["storage"],
        "total_players": board["total_players"],
        "entries": board["entries"],
    }


@router.get("/community/ledger/audit")
def get_ledger_audit(
    date: str | None = Query(default=None, description="YYYY-MM-DD (KST), 기본 오늘"),
    days: int = 7,
    _: dict = Depends(require_admin),
):
    """일일 출석 대조 + 보류/차단 현황을 돌려줍니다."""
    target: date_type | None = None
    if date:
        try:
            target = date_type.fromisoformat(date)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="date는 YYYY-MM-DD 형식이어야 합니다.") from exc
    return {"status": "success", **ledger_audit.audit_report(days=days, end_day=target)}


@router.get("/community/ledger/flagged")
def get_ledger_flagged(limit: int = 100, _: dict = Depends(require_admin)):
    """검토가 필요한 지급 보류(flagged) 항목입니다."""
    return {
        "status": "success",
        "entries": ledger_audit.flagged_entries(limit),
        "enforcement": points.enforcement_mode(),
    }


@router.get("/community/ledger/accounts")
def get_ledger_accounts(status: str | None = None, _: dict = Depends(require_admin)):
    """검토 중(flagged)·차단(blocked) 계정 목록입니다."""
    return {
        "status": "success",
        "accounts": ledger_audit.account_statuses(status),
        "enforcement": points.enforcement_mode(),
    }


@router.post("/community/ledger/entries/{entry_id}/review")
def review_ledger_entry(
    entry_id: str, data: LedgerReviewRequest, admin: dict = Depends(require_admin)
):
    """보류 항목을 승인(posted)하거나 취소(reversed)합니다."""
    try:
        result = ledger_audit.review_entry(entry_id, data.decision, actor=str(admin.get("sub") or "admin"))
    except ledger_audit.ReviewError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"status": "updated", **result, "note": data.note}


@router.post("/community/ledger/accounts/{account_key}/status")
def update_ledger_account_status(
    account_key: str, data: AccountStatusRequest, admin: dict = Depends(require_admin)
):
    """계정 상태를 active/flagged/blocked로 바꿉니다(차단 해제 포함)."""
    try:
        account = points.account_from_key(account_key)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    result = points.set_account_status(
        account, data.status, data.reason, actor=str(admin.get("sub") or "admin")
    )
    return {"status": "updated", "account": result}


@router.get("/automation/status")
def get_automation_status(_: dict = Depends(require_admin)):
    from app.main import automation_status
    from app.services import automation_status as automation_status_service

    return {
        "status": "success",
        "jobs": automation_status_service.snapshot(automation_status, supabase),
        "gemini": {
            "configured": bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")),
            "mode": "Gemini 전용 · 이전 레포트 연속성 분석",
            "notice": "API 키 원문은 서버 또는 화면에서 조회·표시되지 않습니다.",
        },
    }


@router.post("/automation/{job_name}/run")
async def run_automation_job(
    job_name: Literal["news", "daily_reports", "etfs", "government_reports"],
    background_tasks: BackgroundTasks,
    _: dict = Depends(require_admin),
):
    from app.main import (
        refresh_daily_reports_in_background,
        refresh_etfs_in_background,
        refresh_gov_reports_in_background,
        refresh_news_in_background,
    )

    task_map = {
        "news": refresh_news_in_background,
        "daily_reports": refresh_daily_reports_in_background,
        "etfs": refresh_etfs_in_background,
        "government_reports": refresh_gov_reports_in_background,
    }
    background_tasks.add_task(task_map[job_name])
    return {"status": "queued", "job": job_name, "message": "자동화 작업을 시작했습니다."}


@router.get("/")
def read_admin(_: dict = Depends(require_admin)):
    return {"status": "success", "message": "관리자 콘솔 권한이 확인되었습니다."}


@router.post("/posts/briefing-paid-policy")
def apply_briefing_paid_policy(_: dict = Depends(require_admin)):
    """이미 무료로 발행된 일일 브리핑을 포인트 유료 정책으로 정리합니다(멱등)."""
    from app.services import post_access

    result = post_access.apply_paid_policy(supabase)
    return {
        "status": "success",
        "message": "무료로 남아 있던 브리핑을 포인트 유료로 전환했습니다.",
        **result,
    }
