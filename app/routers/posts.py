from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel
from typing import Optional
from app.core.auth import get_active_account, get_optional_account
from app.core.security import decode_access_token
from app.database import supabase
from app.services import points, post_access
from app.services.points import Account
from datetime import datetime

router = APIRouter(prefix="/posts", tags=["유료 분석 글"])
AUTOMATED_PLACEHOLDER_PREFIX = "[일일 시장 브리핑]"

POST_LIST_FIELDS = (
    "id, title, preview, category, access_type, single_price, tags, "
    "thumbnail_url, view_count, published_at, point_cost"
)
POST_LIST_FIELDS_LEGACY = (
    "id, title, preview, category, access_type, single_price, tags, "
    "thumbnail_url, view_count, published_at"
)


class PostCreate(BaseModel):
    title: str
    preview: str
    content: str
    category: str
    access_type: str = "premium_only"
    single_price: Optional[int] = None
    point_cost: Optional[int] = None
    tags: Optional[list] = []
    thumbnail_url: Optional[str] = None


def get_current_user(authorization: str = Header(default=None)):
    """(레거시) JWT payload. 새 코드는 `get_optional_account`를 씁니다."""
    if not authorization:
        return None

    token = authorization.replace("Bearer ", "").strip()

    try:
        return decode_access_token(token)
    except Exception:
        return None


def _purchased_single(user_id: str, post_id: str) -> bool:
    try:
        purchase = (
            supabase.table("post_purchases")
            .select("id")
            .eq("user_id", user_id)
            .eq("post_id", post_id)
            .execute()
        )
        return bool(purchase.data)
    except Exception:
        return False


def _post_row(post_id: str) -> dict:
    result = (
        supabase.table("analysis_posts")
        .select("*")
        .eq("id", post_id)
        .eq("is_published", True)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="글을 찾을 수 없습니다.")
    return result.data[0]


@router.get("/")
def get_posts(authorization: Optional[str] = Header(default=None)):
    account = get_optional_account(authorization)
    unlocked = post_access.unlocked_post_ids(account)

    # 신규/레거시 데이터 모두 최신순으로 보이도록 생성일 우선 정렬합니다.
    # 오래된 테이블에 created_at이 없는 경우에는 기존 published_at 정렬로 안전하게 폴백합니다.
    try:
        result = supabase.table("analysis_posts")\
            .select(f"{POST_LIST_FIELDS}, created_at")\
            .eq("is_published", True)\
            .not_.ilike("title", f"{AUTOMATED_PLACEHOLDER_PREFIX}%")\
            .order("created_at", desc=True)\
            .execute()
    except Exception:
        # point_cost 컬럼이 아직 없는 운영 DB → 컬럼 없이 다시 읽습니다.
        try:
            result = supabase.table("analysis_posts")\
                .select(f"{POST_LIST_FIELDS_LEGACY}, created_at")\
                .eq("is_published", True)\
                .not_.ilike("title", f"{AUTOMATED_PLACEHOLDER_PREFIX}%")\
                .order("created_at", desc=True)\
                .execute()
        except Exception:
            result = supabase.table("analysis_posts")\
                .select(POST_LIST_FIELDS_LEGACY)\
                .eq("is_published", True)\
                .not_.ilike("title", f"{AUTOMATED_PLACEHOLDER_PREFIX}%")\
                .order("published_at", desc=True)\
                .execute()

    posts = result.data or []

    for post in posts:
        post.update(post_access.public_fields(post, account, unlocked))
        access = post.get("access_type")
        post["is_purchased"] = bool(post.get("is_unlocked")) or access == post_access.ACCESS_FREE
        if access == post_access.ACCESS_PREMIUM_ONLY:
            post["is_purchased"] = post_access.premium_allowed(account)
        elif access == post_access.ACCESS_SINGLE and account is not None:
            post["is_purchased"] = _purchased_single(account.user_id or "", str(post.get("id")))

    return {"posts": posts}


@router.get("/feed/latest")
def get_latest_report_feed(authorization: Optional[str] = Header(default=None)):
    """모바일 홈 전용의 가벼운 공개 일일 레포트 피드입니다.

    비로그인 사용자도 제목·미리보기·포인트 가격을 볼 수 있고,
    로그인 사용자에게는 `is_unlocked`(이미 연 글)를 함께 돌려줍니다.
    """
    account = get_optional_account(authorization)
    unlocked = post_access.unlocked_post_ids(account)
    fields = "id, title, preview, category, access_type, published_at"
    fields_with_cost = f"{fields}, point_cost"
    try:
        result = (
            supabase.table("analysis_posts")
            .select(f"{fields_with_cost}, created_at")
            .eq("is_published", True)
            .not_.ilike("title", f"{AUTOMATED_PLACEHOLDER_PREFIX}%")
            .order("created_at", desc=True)
            .limit(60)
            .execute()
        )
    except Exception:
        try:
            result = (
                supabase.table("analysis_posts")
                .select(f"{fields}, created_at")
                .eq("is_published", True)
                .not_.ilike("title", f"{AUTOMATED_PLACEHOLDER_PREFIX}%")
                .order("created_at", desc=True)
                .limit(60)
                .execute()
            )
        except Exception:
            result = (
                supabase.table("analysis_posts")
                .select(fields)
                .eq("is_published", True)
                .not_.ilike("title", f"{AUTOMATED_PLACEHOLDER_PREFIX}%")
                .order("published_at", desc=True)
                .limit(60)
                .execute()
            )

    reports = result.data or []
    for report in reports:
        report.update(post_access.public_fields(report, account, unlocked))
    return {"reports": reports}


@router.get("/{post_id}")
def get_post_detail(post_id: str, authorization: Optional[str] = Header(default=None)):
    account = get_optional_account(authorization)

    post = _post_row(post_id)

    try:
        supabase.table("analysis_posts")\
            .update({"view_count": (post.get("view_count") or 0) + 1})\
            .eq("id", post_id)\
            .execute()
    except Exception:
        pass

    if post_access.effective_access(post) == post_access.ACCESS_POINTS:
        return post_access.view_for(post, account)

    if post.get("access_type") == post_access.ACCESS_FREE:
        return post

    if account is None:
        return {
            "id": post["id"],
            "title": post["title"],
            "preview": post["preview"],
            "access_type": post["access_type"],
            "single_price": post.get("single_price"),
            "is_locked": True,
            "is_unlocked": False,
        }

    if post["access_type"] == post_access.ACCESS_PREMIUM_ONLY:
        if post_access.premium_allowed(account):
            return post
        return {
            "id": post["id"],
            "title": post["title"],
            "preview": post["preview"],
            "access_type": post["access_type"],
            "is_locked": True,
            "is_unlocked": False,
            "message": "구독자 전용 콘텐츠입니다."
        }

    if post["access_type"] == post_access.ACCESS_SINGLE:
        if account.role == "admin" or _purchased_single(account.user_id or "", post_id):
            return post
        return {
            "id": post["id"],
            "title": post["title"],
            "preview": post["preview"],
            "access_type": post["access_type"],
            "single_price": post.get("single_price"),
            "is_locked": True,
            "is_unlocked": False,
            "message": "단건 결제가 필요한 콘텐츠입니다."
        }

    return post


@router.post("/{post_id}/unlock")
def unlock_post(post_id: str, account: Account = Depends(get_active_account)):
    """리워드 포인트로 브리핑을 엽니다.

    - 차감은 `point_ledger` 원장 1건(음수 델타)으로만 기록하고, 같은 글은 다시
      열어도 차감하지 않습니다(원장 dedupe_key 유니크 인덱스).
    - 잔액이 모자라면 402와 함께 필요한 포인트·현재 잔액을 돌려줍니다.
    """
    post = _post_row(post_id)

    if not post_access.requires_point_unlock(post):
        # 무료 글이면 그대로, 프리미엄·단건 결제 글은 본문 없이 권한 안내만 돌려줍니다.
        return {
            "status": "not_charged",
            "charged": 0,
            "balance": points.balance(account),
            "post": post_access.view_for(post, account),
            "message": "포인트로 열 수 있는 글이 아닙니다.",
        }

    try:
        result = post_access.unlock(account, post)
    except points.InsufficientPoints:
        cost = post_access.cost_for(post)
        balance = points.balance(account)
        raise HTTPException(
            status_code=402,
            detail={
                "code": "INSUFFICIENT_POINTS",
                "message": f"포인트가 부족합니다. {cost}P가 필요하고 현재 {balance}P입니다.",
                "required_points": cost,
                "balance": balance,
                "shortage": max(0, cost - balance),
            },
        )
    except points.AccountBlocked:
        raise HTTPException(
            status_code=403,
            detail="포인트 이용이 제한된 계정입니다. 고객센터에 문의해 주세요.",
        )
    except points.DuplicateEntry:
        # 동시 요청에서 다른 요청이 먼저 차감·기록했습니다. 추가 차감 없이 통과합니다.
        result = {
            "status": "already_unlocked",
            "charged": 0,
            "balance": points.balance(account),
            "post": post_access.view_for(post, account),
        }

    return {
        **result,
        "required_points": post_access.cost_for(post),
    }


@router.post("/admin/create")
def create_post(post: PostCreate, authorization: Optional[str] = Header(default=None)):
    user = get_current_user(authorization)

    if not user or user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="관리자만 글을 작성할 수 있습니다.")

    payload = {
        "author_id": user.get("sub"),
        "title": post.title,
        "preview": post.preview,
        "content": post.content,
        "category": post.category,
        "access_type": post.access_type,
        "single_price": post.single_price,
        "tags": post.tags,
        "thumbnail_url": post.thumbnail_url,
        "is_published": True,
        "published_at": datetime.utcnow().isoformat(),
    }
    if post.point_cost is not None:
        payload["point_cost"] = post.point_cost

    try:
        result = supabase.table("analysis_posts").insert(payload).execute()
    except Exception:
        # point_cost 컬럼이 아직 없는 운영 DB 호환
        payload.pop("point_cost", None)
        result = supabase.table("analysis_posts").insert(payload).execute()

    return {"message": "글 발행 완료!", "post": result.data[0]}


@router.delete("/{post_id}")
def delete_post(post_id: str, authorization: Optional[str] = Header(default=None)):
    user = get_current_user(authorization)

    # 관리자 권한 확인
    if not user or user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="삭제 권한이 없습니다.")

    # Supabase에서 데이터 삭제
    result = supabase.table("analysis_posts")\
        .delete()\
        .eq("id", post_id)\
        .execute()

    # 결과 확인
    if not result.data:
        raise HTTPException(status_code=404, detail="삭제할 글을 찾을 수 없습니다.")

    return {"message": "글이 성공적으로 삭제되었습니다."}
