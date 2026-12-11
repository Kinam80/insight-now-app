from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel
from typing import Optional
from app.core.auth import get_active_account, get_current_account
from app.database import supabase_admin as supabase
from app.core.security import decode_access_token
from app.services import entitlements as entitlements_service
from app.services import point_pass, points
from app.services.points import Account
import httpx
import os
import base64
from dotenv import load_dotenv

load_dotenv()

router = APIRouter(prefix="/payments", tags=["결제"])

TOSS_SECRET_KEY = os.getenv("TOSS_SECRET_KEY")
TOSS_API_URL = "https://api.tosspayments.com/v1/payments/confirm"

def get_current_user(authorization: str = None):
    if not authorization:
        return None
    try:
        auth_str = authorization.strip()
        if auth_str.lower().startswith("bearer "):
            token = auth_str[7:]
        else:
            token = auth_str
        return decode_access_token(token.strip())
    except:
        return None

class PaymentConfirm(BaseModel):
    payment_key: str
    order_id: str
    amount: int
    post_id: Optional[str] = None
    payment_type: str = "single_post"  # single_post or subscription

class SubscriptionCreate(BaseModel):
    plan: str  # monthly or yearly


@router.get("/config")
def get_payment_config():
    """앱이 결제 화면 상단에 테스트/실결제 배지를 표시할 때 쓰는 공개 설정입니다."""
    return {"status": "success", **entitlements_service.payment_config()}


@router.get("/entitlements")
def get_entitlements(account: Account = Depends(get_current_account)):
    """통합 이용권한 — 프리미엄 구독·광고 제거·결제 모드를 한 번에 돌려줍니다.

    스토어 심사와 앱 화면이 같은 기준을 보도록 Toss 구독 상태와 명예 상점의
    광고 제거 부스트를 서버에서 하나로 합칩니다.
    """
    return entitlements_service.entitlements(account)

@router.post("/confirm")
async def confirm_payment(
    body: PaymentConfirm,
    authorization: Optional[str] = Header(default=None)
):
    # 원래대로 정상적인 로그인 토큰 검증 로직으로 복구했습니다.
    user = get_current_user(authorization)
    if not user:
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")

    # 토스페이먼츠 결제 승인 요청
    secret_key = TOSS_SECRET_KEY + ":"
    encoded_key = base64.b64encode(secret_key.encode()).decode()

    async with httpx.AsyncClient() as client:
        response = await client.post(
            TOSS_API_URL,
            headers={
                "Authorization": f"Basic {encoded_key}",
                "Content-Type": "application/json"
            },
            json={
                "paymentKey": body.payment_key,
                "orderId": body.order_id,
                "amount": body.amount
            }
        )

    if response.status_code != 200:
        raise HTTPException(status_code=400, detail=f"결제 승인 실패: {response.text}")

    toss_data = response.json()

    # 결제 이력 DB 저장
    payment_record = supabase.table("payments").insert({
        "user_id": user.get("sub"),
        "type": body.payment_type,
        "status": "success",
        "amount": body.amount,
        "currency": "KRW",
        "pg_provider": "toss",
        "pg_transaction_id": body.payment_key,
        "post_id": body.post_id
    }).execute()

    payment_id = payment_record.data[0]["id"]

    # 단건 구매인 경우 post_purchases 에 저장
    if body.payment_type == "single_post" and body.post_id:
        supabase.table("post_purchases").insert({
            "user_id": user.get("sub"),
            "post_id": body.post_id,
            "payment_id": payment_id
        }).execute()

    # 구독 결제인 경우 subscriptions 에 저장
    if body.payment_type == "subscription":
        from datetime import datetime, timedelta
        expires_at = datetime.utcnow() + timedelta(days=30)
        supabase.table("subscriptions").insert({
            "user_id": user.get("sub"),
            "plan": "monthly",
            "status": "active",
            "expires_at": expires_at.isoformat()
        }).execute()
        # 유저 role을 premium으로 업데이트
        supabase.table("users").update({"role": "premium"}).eq(
            "id", user.get("sub")
        ).execute()

    return {
        "message": "결제 완료!",
        "payment_id": payment_id,
        "toss_data": toss_data
    }

@router.get("/my")
def get_my_payments(authorization: Optional[str] = Header(default=None)):
    # 원래대로 정상적인 로그인 토큰 검증 로직으로 복구했습니다.
    user = get_current_user(authorization)
    if not user:
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")

    result = supabase.table("payments")\
        .select("*")\
        .eq("user_id", user.get("sub"))\
        .order("created_at", desc=True)\
        .execute()

    return {"payments": result.data}

# ---------------------------------------------------------------------------
# 포인트 월 패스 (인앱 포인트로 30일 일일 레포트 열람 — 현금 결제 아님)
# ---------------------------------------------------------------------------


@router.get("/point-pass")
def get_point_pass(account: Account = Depends(get_active_account)):
    """내 월 패스 상태(활성 여부·만료일·가격·잔액·구매 가능 여부).

    앱 화면은 이 응답 하나로 "패스 사용 중(12/31까지)" 배지와
    "500P로 30일 열기" 버튼을 함께 그립니다.
    """
    state = point_pass.status(account)
    return {"status": "success", **state}


@router.post("/point-pass")
def buy_point_pass(account: Account = Depends(get_active_account)):
    """포인트를 차감해 30일 패스를 삽니다(잔액 부족 402, 이미 산 요청은 추가 차감 없음).

    - 차감은 `point_ledger` 1건(`action="report_month_pass"`, 음수 델타)으로 기록됩니다.
    - 패스가 살아 있는 동안 사면 **현재 만료일부터** 연장됩니다.
    """
    try:
        result = point_pass.purchase(account)
    except points.InsufficientPoints:
        state = point_pass.status(account)
        cost = int(state.get("cost") or 0)
        balance = int(state.get("balance") or 0)
        raise HTTPException(
            status_code=402,
            detail={
                "code": "INSUFFICIENT_POINTS",
                "message": f"포인트가 부족합니다. {cost}P가 필요하고 현재 {balance}P입니다.",
                "required_points": cost,
                "balance": balance,
                "shortage": max(0, cost - balance),
                "earn_hint": "출석 체크(하루 10P)와 보상형 광고(회당 5P)로 모을 수 있습니다.",
            },
        )
    except points.AccountBlocked:
        raise HTTPException(
            status_code=403,
            detail="포인트 이용이 제한된 계정입니다. 고객센터에 문의해 주세요.",
        )
    return {"status": "success", **result}
