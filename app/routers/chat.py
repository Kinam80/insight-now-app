from __future__ import annotations

import asyncio
import logging
import re
import time
import random
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from app.core.auth import (
    account_from_token,
    get_active_account,
    get_current_account,
    get_optional_account,
)
from app.core.security import JWT_SECRET
from app import database
from app.database import (
    FRIENDLY_TRANSIENT_MESSAGE,
    is_transient_error,
)
from app.database import supabase_admin as supabase
from app.services import (
    arcade_engine,
    arena,
    blackjack,
    chips,
    entitlements as entitlements_service,
    giftcard_provider,
    highlow,
    honor,
    leaderboard,
    legal,
    points,
    rewards,
)
from app.services.points import Account

router = APIRouter(prefix="/chat", tags=["투자 커뮤니티"])

logger = logging.getLogger(__name__)

MAX_POSTS = points.MAX_POSTS
REACTION_EMOJIS = {"🔥", "👏", "📌", "🚀"}
BLOCKED_TERMS = ("자살", "죽어", "죽여", "한강 가", "혐오")
LIVE_MESSAGE_COOLDOWN_SECONDS = 12
DAILY_POINT_CAP = points.DAILY_POINT_CAP
GAME_MAX_WAGER = arcade_engine.MAX_WAGER
# 일일 게임 사용 제한은 운영 정책에서 제거했습니다.
# 1회 베팅 상한과 잔액 검증은 유지합니다.
GAME_DAILY_WAGER_CAP: int | None = None
SLOT_MAX_WAGER = GAME_MAX_WAGER
SLOT_DAILY_WAGER_CAP = GAME_DAILY_WAGER_CAP
# 확률표·배율표·궤적 계산은 app/services/arcade_engine.py 한 곳에서 관리합니다.
GAME_RULES = arcade_engine.GAME_RULES
GAME_ARENA_BOTS = tuple(arena.AI_BOTS.values())
POINT_RULES = points.POINT_RULES
LEVELS = points.LEVELS

# 보상형 광고 정책 — 1회 5P, 30초 쿨다운, 하루 5회(25P) 상한.
ADS_ACTION = "rewarded_ad"
ADS_REWARD_POINTS = 5
ADS_COOLDOWN_SECONDS = 30
ADS_DAILY_CAP = points.DAILY_EARN_CAPS[ADS_ACTION]
ADS_DAILY_LIMIT = ADS_DAILY_CAP // ADS_REWARD_POINTS
_recent_live_messages: dict[str, float] = {}


class LiveConnectionManager:
    """단일 웹 인스턴스의 실시간 라운지 연결을 관리합니다.

    메시지는 Supabase에도 즉시 저장하므로 연결이 끊겨도 HTTP 기록 피드로 복구됩니다.
    """

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()

    @property
    def online_count(self) -> int:
        return len(self._connections)

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections.discard(websocket)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        stale: list[WebSocket] = []
        for connection in tuple(self._connections):
            try:
                await connection.send_json(payload)
            except Exception:
                stale.append(connection)
        for connection in stale:
            self.disconnect(connection)


live_connections = LiveConnectionManager()


class MessageRequest(BaseModel):
    email: str = Field(min_length=1, max_length=40)
    content: str = Field(min_length=1, max_length=700)


class NicknameUpdateRequest(BaseModel):
    nickname: str = Field(min_length=2, max_length=18)


class CommunityPostRequest(BaseModel):
    # nickname은 구버전 앱 호환용입니다. 실제 작성자는 Authorization 토큰으로 확인합니다.
    nickname: str | None = Field(default=None, min_length=2, max_length=18)
    kind: Literal["proof", "lounge", "prediction", "stock_brag"]
    body: str = Field(min_length=1, max_length=700)
    ticker: str | None = Field(default=None, max_length=16)
    performance: float | None = Field(default=None, ge=-100.0, le=10000.0)
    # 수익 자랑 글의 구조화 필드(구앱은 performance만 보냅니다).
    return_pct: float | None = Field(default=None, ge=-100.0, le=10000.0)
    ticker_or_label: str | None = Field(default=None, max_length=24)
    verification_note: str | None = Field(default=None, max_length=200)


class CommunityReactionRequest(BaseModel):
    nickname: str | None = Field(default=None, min_length=2, max_length=18)
    post_id: str = Field(min_length=1, max_length=64)
    reaction: str = Field(min_length=1, max_length=2)


class CommunityCommentRequest(BaseModel):
    nickname: str | None = Field(default=None, min_length=2, max_length=18)
    post_id: str = Field(min_length=1, max_length=64)
    body: str = Field(min_length=1, max_length=400)


class LiveMessageRequest(BaseModel):
    nickname: str | None = Field(default=None, min_length=2, max_length=18)
    body: str = Field(min_length=1, max_length=300)


class SlotSpinRequest(BaseModel):
    nickname: str | None = Field(default=None, min_length=2, max_length=18)
    wager: int = Field(ge=1, le=GAME_MAX_WAGER)


class DropballRequest(BaseModel):
    nickname: str | None = Field(default=None, min_length=2, max_length=18)
    wager: int = Field(ge=1, le=GAME_MAX_WAGER)


class RunnerRequest(BaseModel):
    nickname: str | None = Field(default=None, min_length=2, max_length=18)
    wager: int = Field(ge=1, le=GAME_MAX_WAGER)
    animal: Literal["고양이", "강아지", "여우", "토끼"] = "고양이"


class RunnerSessionRequest(BaseModel):
    nickname: str | None = Field(default=None, min_length=2, max_length=18)
    session: str = Field(min_length=8, max_length=2048)


class BlackjackStartRequest(BaseModel):
    nickname: str | None = Field(default=None, min_length=2, max_length=18)
    wager: int = Field(ge=arcade_engine.BLACKJACK_MIN_WAGER, le=arcade_engine.BLACKJACK_MAX_WAGER)


class BlackjackSessionRequest(BaseModel):
    nickname: str | None = Field(default=None, min_length=2, max_length=18)
    session: str = Field(min_length=8, max_length=64)


class HighLowStartRequest(BaseModel):
    nickname: str | None = Field(default=None, min_length=2, max_length=18)
    wager: int = Field(
        ge=arcade_engine.HIGHLOW_MIN_WAGER, le=arcade_engine.HIGHLOW_MAX_WAGER
    )


class HighLowGuessRequest(BaseModel):
    nickname: str | None = Field(default=None, min_length=2, max_length=18)
    session: str = Field(min_length=8, max_length=64)
    pick: Literal["high", "low", "seven"] = "high"


class OddEvenRequest(BaseModel):
    nickname: str | None = Field(default=None, min_length=2, max_length=18)
    wager: int = Field(
        ge=arcade_engine.ODDEVEN_MIN_WAGER, le=arcade_engine.ODDEVEN_MAX_WAGER
    )
    pick: Literal["odd", "even"] = "odd"
    mode: Literal["d6", "hundred"] = "d6"


class DiceDuelRequest(BaseModel):
    nickname: str | None = Field(default=None, min_length=2, max_length=18)
    wager: int = Field(
        ge=arcade_engine.DICEDUEL_MIN_WAGER, le=arcade_engine.DICEDUEL_MAX_WAGER
    )


class ArenaBuyRequest(BaseModel):
    item_id: str = Field(min_length=1, max_length=40)
    request_id: str | None = Field(default=None, max_length=64)


class ArenaEquipRequest(BaseModel):
    item_id: str = Field(min_length=1, max_length=40)
    equipped: bool = True


class ArenaEnhanceRequest(BaseModel):
    item_id: str = Field(min_length=1, max_length=40)
    request_id: str | None = Field(default=None, max_length=64)


class ArenaRenameRequest(BaseModel):
    name: str = Field(min_length=2, max_length=12)


class ArenaBattleRequest(BaseModel):
    nickname: str | None = Field(default=None, min_length=2, max_length=18)
    wager: int = Field(ge=arena.ARENA_MIN_WAGER, le=arena.ARENA_MAX_WAGER)
    bot: Literal["easy", "normal", "hard"] = "normal"
    request_id: str | None = Field(default=None, max_length=64)


class ArenaPvpRequest(BaseModel):
    nickname: str | None = Field(default=None, min_length=2, max_length=18)
    wager: int = Field(ge=arena.ARENA_MIN_WAGER, le=arena.ARENA_MAX_WAGER)
    opponent: str = Field(min_length=1, max_length=64)
    request_id: str | None = Field(default=None, max_length=64)


class AdRewardRequest(BaseModel):
    # 광고 SDK가 발급한 1회용 식별자. 같은 값으로는 한 번만 적립됩니다.
    ad_session: str = Field(min_length=4, max_length=64)
    ad_unit: str | None = Field(default=None, max_length=40)


class ArenaStageBattleRequest(BaseModel):
    stage: int = Field(ge=1, le=10000)
    wager: int = Field(ge=arena.ARENA_MIN_WAGER, le=arena.ARENA_MAX_WAGER)
    request_id: str | None = Field(default=None, max_length=64)


class ArenaStageRewardRequest(BaseModel):
    # 승리 응답의 reward_token(= battle_id)과, 보상형 광고 시청 1회용 식별자.
    battle_id: str = Field(min_length=4, max_length=64)
    ad_session: str = Field(min_length=4, max_length=64)
    ad_unit: str | None = Field(default=None, max_length=40)


class RedemptionRequest(BaseModel):
    reward_id: str = Field(min_length=1, max_length=40)
    note: str | None = Field(default=None, max_length=200)


class HonorUnlockRequest(BaseModel):
    item_id: str = Field(min_length=1, max_length=40)
    request_id: str | None = Field(default=None, max_length=64)


class HonorEquipRequest(BaseModel):
    item_id: str = Field(min_length=1, max_length=40)
    equipped: bool = True


def _clean_text(value: str, limit: int) -> str:
    clean = re.sub(r"[\x00-\x1f\x7f]", " ", value or "")
    clean = re.sub(r"\s+", " ", clean).strip()
    if not clean:
        raise HTTPException(status_code=422, detail="내용을 입력해 주세요.")
    if any(term in clean.lower() for term in BLOCKED_TERMS):
        raise HTTPException(
            status_code=422,
            detail="안전한 투자 커뮤니티를 위해 공격적·위험 표현은 게시할 수 없습니다.",
        )
    return clean[:limit]


# 관리자 식별자(닉네임·이메일·사용자 UUID) 최대 길이.
# 닉네임은 18자로 제한하지만 이메일과 36자 UUID가 들어올 수 있어 여유를 둡니다.
ADMIN_IDENTIFIER_MAX_LENGTH = 120


def _clean_admin_identifier(value: str) -> str:
    """관리자 전용 대상 식별자(표시 이름·이메일·사용자 UUID)를 정리합니다.

    공개 텍스트용 `_clean_text`를 쓰면 18자로 잘리고 금칙어 필터에 걸려 긴
    이메일·UUID가 422로 막힙니다. 관리자 입력은 제어문자·앞뒤 공백만 정리해
    최대 120자까지 그대로 해석하고, 잘라서 다른 회원을 가리키지 않게 합니다.
    """
    clean = re.sub(r"[\x00-\x1f\x7f]", " ", str(value or ""))
    clean = " ".join(clean.split()).strip()
    if len(clean) < 2:
        raise HTTPException(status_code=422, detail="표시 이름·이메일 또는 사용자 ID를 2자 이상 입력해 주세요.")
    if len(clean) > ADMIN_IDENTIFIER_MAX_LENGTH:
        raise HTTPException(
            status_code=422, detail=f"대상 식별자는 {ADMIN_IDENTIFIER_MAX_LENGTH}자 이하로 입력해 주세요."
        )
    return clean


def _read_rows(limit: int = MAX_POSTS) -> list[dict[str, Any]]:
    try:
        return points.read_rows(limit)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=503,
            detail="커뮤니티 저장소를 준비 중입니다. 잠시 후 다시 시도해 주세요.",
        ) from exc


def _decode_row(row: dict[str, Any]) -> dict[str, Any]:
    return points.decode_row(row)


def _encode_payload(payload: dict[str, Any]) -> str:
    return points.encode_payload(payload)


def _level_for(point_value: int) -> dict[str, Any]:
    return points.level_for(point_value)


def _reward_profile(nickname: str) -> dict[str, Any]:
    """닉네임 기준 프로필(구버전 호환). 인증 없이 부르므로 닉네임만 해석합니다."""
    return points.profile(points.resolve_account(_clean_text(nickname, 18)))


def _account_profile(account: Account, current_balance: int | None = None) -> dict[str, Any]:
    return points.profile(account, current_balance)


def admin_adjust_points(nickname: str, delta: int, reason: str) -> dict[str, Any]:
    """관리자 전용의 비현금성 명예 포인트 수동 조정입니다.

    관리자 조정은 이상 상한·차단 검사·쿨타임을 적용하지 않습니다(정정 목적).
    """
    safe_nickname = _clean_admin_identifier(nickname)
    safe_reason = _clean_text(reason, 80)
    if not delta:
        raise HTTPException(status_code=422, detail="조정할 포인트를 입력해 주세요.")
    account = points.account_for_identifier(safe_nickname)
    if account is None or not account.authenticated:
        raise HTTPException(
            status_code=404,
            detail="실제 회원의 표시 이름·이메일·사용자 ID를 입력해 주세요. 레거시 별칭에는 조정할 수 없습니다.",
        )
    current = max(0, points.balance(account))
    # 차감은 현재 잔액을 넘지 않도록 음수 방향으로 제한합니다.
    applied_delta = max(-current, delta) if delta < 0 else delta
    if not applied_delta:
        raise HTTPException(status_code=422, detail="현재 포인트보다 더 많이 차감할 수 없습니다.")
    try:
        outcome = points.append_points(
            account,
            applied_delta,
            "admin_adjustment",
            reason=f"관리자 조정: {safe_reason}",
            min_balance=0,
            enforce_limits=False,
            enforce_account_status=False,
            force_status=points.ENTRY_POSTED,
        )
        balance_after = outcome.balance
    except points.InsufficientPoints as exc:
        raise HTTPException(status_code=422, detail="현재 포인트보다 더 많이 차감할 수 없습니다.") from exc
    return {
        "nickname": account.nickname,
        "adjusted": applied_delta,
        "reason": safe_reason,
        **_account_profile(account, balance_after),
    }


def _community_leaderboard(limit: int = 20) -> list[dict[str, Any]]:
    """명예 포인트 순위를 돌려줍니다(원장 합계 기준)."""
    return points.leaderboard(limit)


def _live_message_from_payload(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(payload.get("id") or ""),
        "nickname": str(payload.get("nickname") or "익명 개미"),
        "body": str(payload.get("body") or ""),
        "created_at": payload.get("created_at"),
        "profile": payload.get("profile") or _level_for(0),
    }


def _create_live_message(account: Account, body: str) -> dict[str, Any]:
    safe_body = _clean_text(body, 300)
    now_monotonic = time.monotonic()
    last_sent = _recent_live_messages.get(account.key, 0.0)
    if now_monotonic - last_sent < LIVE_MESSAGE_COOLDOWN_SECONDS:
        raise HTTPException(
            status_code=429,
            detail=f"라운지 메시지는 {LIVE_MESSAGE_COOLDOWN_SECONDS}초 간격으로 보낼 수 있습니다.",
        )
    _recent_live_messages[account.key] = now_monotonic
    try:
        reward = points.award_points(account, "live_message")
    except points.AccountBlocked as exc:
        raise HTTPException(status_code=403, detail="포인트 이용이 제한된 계정입니다.") from exc
    response = supabase.table("chat_messages").insert(
        {
            "user_email": account.nickname,
            "content": _encode_payload(
                {
                    "type": "live_chat",
                    "nickname": account.nickname,
                    "body": safe_body,
                    "profile": _level_for(int(reward["points"])),
                }
            ),
        }
    ).execute()
    message = _live_message_from_payload(_decode_row((response.data or [{}])[0]))
    message["reward"] = reward
    return message


def _live_history(limit: int = 50) -> list[dict[str, Any]]:
    messages = [
        _live_message_from_payload(row)
        for row in (_decode_row(item) for item in _read_rows(MAX_POSTS))
        if row.get("type") == "live_chat"
    ]
    messages.sort(key=lambda item: str(item.get("created_at") or ""))
    return messages[-min(max(limit, 1), 80) :]


def _community_snapshot(limit: int = 40) -> dict[str, Any]:
    rows = [_decode_row(row) for row in _read_rows()]
    posts = [row for row in rows if row.get("type") == "post"]
    reactions = [row for row in rows if row.get("type") == "reaction"]
    comments = [row for row in rows if row.get("type") == "comment"]

    reaction_map: dict[str, dict[str, int]] = {}
    comment_count: dict[str, int] = {}
    comment_map: dict[str, list[dict[str, Any]]] = {}
    for reaction in reactions:
        post_id = str(reaction.get("post_id") or "")
        emoji = str(reaction.get("reaction") or "")
        if not post_id or emoji not in REACTION_EMOJIS:
            continue
        bucket = reaction_map.setdefault(post_id, {item: 0 for item in REACTION_EMOJIS})
        bucket[emoji] = bucket.get(emoji, 0) + 1
    for comment in comments:
        post_id = str(comment.get("post_id") or "")
        if post_id:
            comment_count[post_id] = comment_count.get(post_id, 0) + 1
            comment_map.setdefault(post_id, []).append(
                {
                    "id": str(comment.get("id") or ""),
                    "nickname": str(comment.get("nickname") or "익명 개미"),
                    "body": str(comment.get("body") or ""),
                    "created_at": comment.get("created_at"),
                }
            )

    now = datetime.now(timezone.utc)
    feed: list[dict[str, Any]] = []
    for post in posts:
        post_id = str(post.get("id") or "")
        created_at_raw = str(post.get("created_at") or "")
        try:
            created_at = datetime.fromisoformat(created_at_raw.replace("Z", "+00:00"))
        except ValueError:
            created_at = now
        counts = reaction_map.get(post_id, {item: 0 for item in REACTION_EMOJIS})
        reaction_total = sum(counts.values())
        age_hours = max((now - created_at).total_seconds() / 3600, 1)
        score = round((reaction_total * 3 + comment_count.get(post_id, 0) * 2 + 1) / (age_hours**0.35), 2)
        feed.append(
            {
                "id": post_id,
                "kind": post.get("kind", "lounge"),
                "nickname": post.get("nickname", "익명 개미"),
                "body": post.get("body", ""),
                "ticker": post.get("ticker"),
                "performance": post.get("performance"),
                "category": post.get("category"),
                "return_pct": post.get("return_pct"),
                "verification_note": post.get("verification_note"),
                "created_at": post.get("created_at"),
                "reactions": counts,
                "reaction_total": reaction_total,
                "comment_count": comment_count.get(post_id, 0),
                "comments": list(reversed(comment_map.get(post_id, [])))[:30],
                "trending_score": score,
            }
        )

    feed.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
    hall_of_fame = sorted(
        feed,
        key=lambda item: (item["trending_score"], item["reaction_total"]),
        reverse=True,
    )[:3]
    return {"posts": feed[:limit], "hall_of_fame": hall_of_fame}


@router.post("/messages")
def send_message(data: MessageRequest):
    """이전 채팅 클라이언트와의 호환용 메시지 전송 API입니다."""
    return supabase.table("chat_messages").insert(
        {"user_email": _clean_text(data.email, 40), "content": _clean_text(data.content, 700)}
    ).execute().data


@router.get("/messages")
def get_messages():
    """이전 채팅 클라이언트와의 호환용 메시지 목록 API입니다."""
    return list(reversed(_read_rows(120)))


@router.get("/community/feed")
def get_community_feed(limit: int = 40):
    snapshot = _community_snapshot(min(max(limit, 1), 60))
    return {"status": "success", **snapshot, "updated_at": datetime.now(timezone.utc).isoformat()}


@router.get("/community/points/health")
def get_points_storage_health(refresh: bool = False):
    """포인트 저장소 모드와 이상 징후 규칙(쿨타임·상한·차단) 설정을 알려줍니다.

    SQL 마이그레이션 직후라면 `?refresh=true`로 60초 캐시를 건너뛸 수 있습니다.
    """
    if refresh:
        points.storage_mode(force=True)
        points.ledger_features(force=True)
    return {"status": "success", **points.storage_detail()}


@router.get("/community/points/status")
def get_my_points_status(account: Account = Depends(get_current_account)):
    """내 포인트 계정 상태(active/flagged/blocked)와 오늘 출석 상태입니다."""
    return {
        "status": "success",
        "storage": points.storage_mode(),
        "account": points.account_status(account),
        "checkin": points.checkin_status(account),
    }


@router.get("/community/checkin")
def get_my_checkin(account: Account = Depends(get_current_account)):
    """오늘(KST) 출석 여부입니다."""
    return {
        "status": "success",
        "checkin": points.checkin_status(account),
        "account_status": points.account_status(account)["status"],
    }


@router.post("/community/checkin")
def post_my_checkin(account: Account = Depends(get_active_account)):
    """일일 출석 포인트(10P, KST 하루 1회)를 받습니다."""
    try:
        result = points.checkin(account)
    except points.AlreadyCheckedIn as exc:
        raise HTTPException(status_code=409, detail="오늘은 이미 출석했습니다. 내일 다시 만나요!") from exc
    except points.AccountBlocked as exc:
        raise HTTPException(status_code=403, detail="포인트 이용이 제한된 계정입니다.") from exc
    return {"status": "created", "checkin": result}


@router.get("/community/me")
def get_my_community_profile(account: Account = Depends(get_current_account)):
    """로그인한 계정의 커뮤니티 프로필(닉네임·리워드 포인트·게임 칩·명예 아이템)입니다."""
    return {
        "status": "success",
        "nickname": account.nickname,
        "email": account.email,
        "role": account.role,
        "profile": _account_profile(account),
        "chips": {
            "balance": chips.balance(account),
            "storage": chips.storage_mode(),
            "daily": chips.daily_status(account),
        },
        "honor": honor.equipped_summary(account),
        "storage": points.storage_mode(),
    }


@router.patch("/community/me")
def update_my_community_profile(
    data: NicknameUpdateRequest, account: Account = Depends(get_current_account)
):
    """커뮤니티 표시 닉네임을 계정에 저장합니다(포인트·레벨은 계정에 그대로 남습니다)."""
    new_nickname = _clean_text(data.nickname, 18)
    if len(new_nickname) < 2:
        raise HTTPException(status_code=422, detail="닉네임은 2자 이상이어야 합니다.")
    if not account.user_id:
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")
    try:
        response = (
            supabase.table("users")
            .update({"nickname": new_nickname})
            .eq("id", account.user_id)
            .execute()
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail="닉네임을 변경하지 못했습니다.") from exc
    if not response.data:
        raise HTTPException(status_code=404, detail="계정을 찾을 수 없습니다.")
    updated = Account(
        key=account.key,
        nickname=new_nickname,
        user_id=account.user_id,
        email=account.email,
        role=account.role,
    )
    return {"status": "updated", "nickname": updated.nickname, "profile": _account_profile(updated)}


@router.get("/community/profile/{nickname}")
def get_community_profile(nickname: str, account: Account | None = Depends(get_optional_account)):
    """닉네임의 공개 포인트 프로필입니다. 로그인한 본인 닉네임이면 계정 프로필을 씁니다.

    로그인 없이 부를 수 있는 경로라 **표시 이름이 정확히 일치하는 계정만**
    찾습니다(`account_for_nickname`). 이메일·UUID를 해석하는
    `account_for_identifier`는 관리자 전용이라 여기서 타지 않으므로,
    외부인이 이메일로 가입 여부·닉네임·포인트를 열람할 수 없습니다.
    """
    safe_nickname = _clean_text(nickname, 18)
    is_self = account is not None and account.nickname.lower() == safe_nickname.lower()
    if is_self:
        target = account
    else:
        target = points.account_for_nickname(safe_nickname)
        if target is None:
            # 가입 계정이 없는 옛 별명은 레거시 별칭으로만 잔액을 보여 줍니다.
            target = Account(key=f"legacy:{safe_nickname.lower()}", nickname=safe_nickname)
    # 남의 프로필을 보는 것만으로 상대 계정에 원장 행을 쓰지 않습니다.
    return {"status": "success", "profile": points.profile(target, allow_import=is_self)}


def _validate_game_wager(account: Account, wager: int, max_wager: int = GAME_MAX_WAGER) -> tuple[int, int]:
    """게임 베팅은 리워드 포인트가 아니라 게임 칩으로 검증합니다.

    실제 상한은 `보유 칩 전액(올인)`입니다. `max_wager`는 정수 오버플로·비정상
    입력을 막는 기술적 안전 상한일 뿐이고, 잔액 검증(`current < wager`)이
    언제나 최종 판단입니다.
    """
    if wager < 1 or wager > max_wager:
        raise HTTPException(
            status_code=422,
            detail=(
                f"보유 칩 전액까지 베팅할 수 있습니다. "
                f"(1회 기술 상한 {max_wager:,}칩)"
            ),
        )
    try:
        points.require_active(account)
    except points.AccountBlocked as exc:
        raise HTTPException(status_code=403, detail="포인트 이용이 제한된 계정입니다.") from exc
    current = max(0, chips.balance(account))
    if current < wager:
        raise HTTPException(
            status_code=422,
            detail=(
                f"게임 칩이 부족합니다. 현재 {current}칩입니다. "
                "매일 무료 칩을 받으면 계속 즐길 수 있습니다."
            ),
        )
    return current, chips.wager_used_today(account)


def _game_response(account: Account, result: dict[str, Any], wager: int, reason: str, used_before: int, game: str) -> dict[str, Any]:
    """게임 1회 결과를 칩 원장에 기록하고 앱이 쓰는 형태로 돌려줍니다.

    리워드 포인트(`point_ledger`)에는 어떤 행도 쓰지 않습니다. 응답의
    `profile`은 리워드 포인트 프로필(변동 없음)이고, 게임 잔액은 `chips`입니다.
    """
    net = int(result["net"])
    payout = int(result.get("payout") or 0)
    try:
        outcome = chips.append(
            account,
            net,
            game,
            reason=reason,
            game=game,
            wager=wager,
            payout=max(0, payout),
            min_balance=0,
        )
    except chips.InsufficientChips as exc:
        current = max(0, chips.balance(account))
        raise HTTPException(
            status_code=422, detail=f"게임 칩이 부족합니다. 현재 {current}칩입니다."
        ) from exc
    chip_balance = outcome.balance
    return {
        **result,
        "wager": wager,
        "net": net,
        "chips": {"balance": chip_balance, "storage": chips.storage_mode()},
        "chip_balance": chip_balance,
        "daily_wager_used": chips.wager_used_today(account),
        "daily_wager_cap": None,
        "daily_wager_used_before": used_before,
        "entry_status": points.ENTRY_POSTED,
        "held": False,
        "hold_reason": None,
        "hold_message": None,
        "profile": _account_profile(account),
    }


def play_slot777(account: Account, wager: int) -> dict[str, Any]:
    _, used_today = _validate_game_wager(account, wager)
    result = arcade_engine.spin_slot(wager)
    reason = f"9칸 777 · {result['multiplier']}배" if result["hit"] else "9칸 777 · 꽝"
    return _game_response(
        account, {**result, "reason": reason, "rules": GAME_RULES["slot777"]}, wager, reason, used_today, "slot_spin"
    )


def play_dropball(account: Account, wager: int) -> dict[str, Any]:
    _, used_today = _validate_game_wager(account, wager)
    result = arcade_engine.drop_ball(wager)
    reason = f"드랍볼 · {result['bucket_label']}"
    return _game_response(
        account, {**result, "reason": reason, "rules": GAME_RULES["dropball"]}, wager, reason, used_today, "dropball"
    )


def play_runner(account: Account, wager: int, animal: str) -> dict[str, Any]:
    """이전 앱 버전 호환용 한 번에 끝내기 실행.

    새 앱은 /community/game/runner/start → /open → /cashout으로 한 상자씩
    도전/멈춤을 선택합니다. 이 엔드포인트는 세션을 만들고 3번 상자까지만
    도전한 뒤 자동 정산하는 것과 같은 결과를 돌려줍니다.
    """
    _, used_today = _validate_game_wager(account, wager)
    rng = random.SystemRandom()
    events: list[dict[str, Any]] = []
    bomb = False
    opened = 0
    for step in range(1, arcade_engine.RUNNER_BOXES + 1):
        if rng.random() < arcade_engine.RUNNER_BUST_RATE:
            events.append({"step": step, "kind": "bomb", "label": "폭탄 상자"})
            bomb = True
            break
        opened = step
        events.append({"step": step, "kind": "safe", "label": "보상 상자", "multiplier": arcade_engine.RUNNER_MULTIPLIERS[step - 1]})
        if step >= 3:
            break
    payout = 0 if bomb else arcade_engine.runner_payout(wager, opened)
    net = payout - wager
    reason = "러닝 배틀 · 폭탄 상자" if bomb else f"러닝 배틀 · {opened}개 통과 정산"
    return _game_response(
        account,
        {
            "animal": animal,
            "events": events,
            "game_over": bomb,
            "opened": opened,
            "multiplier": 0 if bomb else arcade_engine.RUNNER_MULTIPLIERS[opened - 1],
            "payout": payout,
            "net": net,
            "reason": reason,
            "rules": GAME_RULES["runner"],
            "legacy_compat": True,
        },
        wager,
        reason,
        used_today,
        "runner",
    )


RUNNER_SECRET = JWT_SECRET or ""


def _runner_secret() -> str:
    if not RUNNER_SECRET:
        raise HTTPException(status_code=503, detail="게임 세션 키가 설정되지 않았습니다. 관리자에게 문의해 주세요.")
    return RUNNER_SECRET


def _runner_owns(state: dict[str, Any], account: Account) -> bool:
    owner_key = state.get("u")
    if owner_key:
        return str(owner_key) == account.key
    return str(state.get("n") or "") == account.nickname


def _record_runner_row(nickname: str, point_value: int, reason: str, **extra: Any) -> None:
    """구버전 호환용 레거시 저장(테스트·복구 스크립트에서 사용)."""
    supabase.table("chat_messages").insert(
        {
            "user_email": nickname,
            "content": _encode_payload(
                {
                    "type": "reward",
                    "nickname": nickname,
                    "points": point_value,
                    "reason": reason,
                    "action": "runner",
                    "game": "runner",
                    **extra,
                }
            ),
        }
    ).execute()


def start_runner(account: Account, wager: int, animal: str) -> dict[str, Any]:
    _, used_today = _validate_game_wager(account, wager)
    session = arcade_engine.create_runner_session(
        account.nickname, wager, animal, _runner_secret(), account_key=account.key
    )
    state = arcade_engine.read_runner_session(session["session"], _runner_secret())
    session_id = str(state["j"])
    try:
        # 참가 시점에 베팅 칩을 차감해, 중간에 앱을 닫아도 정산이 어긋나지 않게 합니다.
        outcome = chips.append(
            account,
            -wager,
            "runner",
            reason="러닝 배틀 · 참가",
            game="runner",
            wager=wager,
            session_id=session_id,
            stage="start",
            dedupe_key=f"runner:{session_id}:bet",
            min_balance=0,
        )
    except chips.InsufficientChips as exc:
        current = max(0, chips.balance(account))
        raise HTTPException(
            status_code=422, detail=f"게임 칩이 부족합니다. 현재 {current}칩입니다."
        ) from exc
    except chips.DuplicateChipEntry as exc:
        raise HTTPException(status_code=409, detail="이미 참가한 게임입니다.") from exc
    return {
        **session,
        "rules": GAME_RULES["runner"],
        "chips": {"balance": outcome.balance, "storage": chips.storage_mode()},
        "chip_balance": outcome.balance,
        "daily_wager_used": chips.wager_used_today(account),
        "daily_wager_used_before": used_today,
        "profile": _account_profile(account),
    }


def open_runner(account: Account, session_token: str) -> dict[str, Any]:
    secret = _runner_secret()
    try:
        state = arcade_engine.read_runner_session(session_token, secret)
        if not _runner_owns(state, account):
            raise ValueError("다른 사용자의 게임 세션입니다.")
        session_id = str(state.get("j"))
        if chips.has_dedupe(account, f"runner:{session_id}:settle"):
            raise ValueError("이미 정산이 끝난 게임입니다.")
        box_index = int(state.get("s") or 0) + 1
        # 상자를 열기 전에 "이 순번은 이미 썼다"를 원자적으로 기록합니다.
        # 같은 세션 토큰으로 결과가 나올 때까지 다시 굴리는 것을 막습니다.
        try:
            chips.append(
                account,
                0,
                "runner",
                reason=f"러닝 배틀 · {box_index}번째 상자 도전",
                game="runner",
                session_id=session_id,
                stage="open",
                dedupe_key=f"runner:{session_id}:open:{box_index}",
                metadata={"opened": box_index},
            )
        except chips.DuplicateChipEntry as exc:
            raise ValueError("이미 연 상자입니다. 화면을 새로 고친 뒤 이어서 진행해 주세요.") from exc
        result = arcade_engine.open_runner_box(session_token, secret)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if result["result"] == "bust":
        chips.append(
            account,
            0,
            "runner",
            reason=f"러닝 배틀 · {result['opened']}번째 상자 폭탄",
            game="runner",
            session_id=session_id,
            stage="bust",
            dedupe_key=f"runner:{session_id}:settle",
            metadata={"opened": result["opened"]},
        )
    elif result.get("auto_cashout"):
        chips.append(
            account,
            int(result.get("payout") or 0),
            "runner",
            reason=f"러닝 배틀 · {result['opened']}개 통과 자동 정산",
            game="runner",
            payout=int(result.get("payout") or 0),
            session_id=session_id,
            stage="cashout",
            dedupe_key=f"runner:{session_id}:settle",
            metadata={"opened": result["opened"], "multiplier": result["multiplier"]},
        )
    chip_balance = chips.balance(account)
    return {
        **result,
        "rules": GAME_RULES["runner"],
        "chips": {"balance": chip_balance, "storage": chips.storage_mode()},
        "chip_balance": chip_balance,
        "profile": _account_profile(account),
    }


def cashout_runner(account: Account, session_token: str) -> dict[str, Any]:
    secret = _runner_secret()
    try:
        state = arcade_engine.read_runner_session(session_token, secret)
        if not _runner_owns(state, account):
            raise ValueError("다른 사용자의 게임 세션입니다.")
        session_id = str(state.get("j"))
        if chips.has_dedupe(account, f"runner:{session_id}:settle"):
            raise ValueError("이미 정산이 끝난 게임입니다.")
        result = arcade_engine.cashout_runner(session_token, secret)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    try:
        chips.append(
            account,
            int(result["payout"]),
            "runner",
            reason=f"러닝 배틀 · {result['opened']}개 통과 정산",
            game="runner",
            payout=int(result["payout"]),
            session_id=session_id,
            stage="cashout",
            dedupe_key=f"runner:{session_id}:settle",
            metadata={"opened": result["opened"], "multiplier": result["multiplier"]},
        )
    except chips.DuplicateChipEntry as exc:
        raise HTTPException(status_code=422, detail="이미 정산이 끝난 게임입니다.") from exc
    chip_balance = chips.balance(account)
    return {
        **result,
        "rules": GAME_RULES["runner"],
        "chips": {"balance": chip_balance, "storage": chips.storage_mode()},
        "chip_balance": chip_balance,
        "profile": _account_profile(account),
    }


@router.get("/community/game/profile/{nickname}")
def get_game_profile(nickname: str, account: Account = Depends(get_current_account)):
    """아케이드 이용 상태를 로그인한 계정 기준으로만 돌려줍니다(닉네임 위조 방지)."""
    return {
        "status": "success",
        "profile": _account_profile(account),
        "chips": {
            "balance": chips.balance(account),
            "storage": chips.storage_mode(),
            "daily": chips.daily_status(account),
            "wager_used_today": chips.wager_used_today(account),
        },
        "rules": list(GAME_RULES.values()),
    }


@router.get("/community/game/rules")
def get_game_rules():
    return {
        "status": "success",
        "games": GAME_RULES,
        "currency": "game_chips",
        "reward_points_usable": False,
        "wager_policy": arcade_engine.WAGER_POLICY,
        "all_in": True,
        "notice": (
            "게임은 리워드 포인트와 분리된 게임 칩으로만 이용합니다. "
            "칩은 현금·리워드 포인트·기프티콘으로 바꿀 수 없습니다."
        ),
    }


@router.post("/community/game/slot")
def spin_money_slot(data: SlotSpinRequest, account: Account = Depends(get_active_account)):
    # 기존 3칸 API 경로는 새 9칸 게임으로 연결합니다.
    return {"status": "created", "game": play_slot777(account, data.wager)}


@router.post("/community/game/slot777")
def spin_slot777(data: SlotSpinRequest, account: Account = Depends(get_active_account)):
    return {"status": "created", "game": play_slot777(account, data.wager)}


@router.post("/community/game/dropball")
def spin_dropball(data: DropballRequest, account: Account = Depends(get_active_account)):
    return {"status": "created", "game": play_dropball(account, data.wager)}


@router.post("/community/game/runner")
def run_runner(data: RunnerRequest, account: Account = Depends(get_active_account)):
    return {"status": "created", "game": play_runner(account, data.wager, data.animal)}


@router.post("/community/game/runner/start")
def runner_start(data: RunnerRequest, account: Account = Depends(get_active_account)):
    return {"status": "created", "game": start_runner(account, data.wager, data.animal)}


@router.post("/community/game/runner/open")
def runner_open(data: RunnerSessionRequest, account: Account = Depends(get_active_account)):
    return {"status": "created", "game": open_runner(account, data.session)}


@router.post("/community/game/runner/cashout")
def runner_cashout(data: RunnerSessionRequest, account: Account = Depends(get_active_account)):
    return {"status": "created", "game": cashout_runner(account, data.session)}


def _blackjack_error(exc: Exception) -> HTTPException:
    if isinstance(exc, blackjack.NotSessionOwner):
        return HTTPException(status_code=403, detail=str(exc))
    return HTTPException(status_code=422, detail=str(exc))


def _blackjack_response(account: Account, view: dict[str, Any], used_before: int | None = None) -> dict[str, Any]:
    """블랙잭 세션 상태를 앱 형태로 돌려주고, 정산된 판은 칩으로 지급합니다.

    지급은 세션 id 기반 dedupe 키로 한 번만 기록되므로, 응답이 유실되어 같은
    요청이 다시 와도 칩이 중복 지급되지 않습니다.
    """
    if view["state"] == "settled" and int(view.get("payout") or 0) > 0:
        try:
            chips.append(
                account,
                int(view["payout"]),
                "blackjack",
                reason=f"블랙잭 · {view.get('result')}",
                game="blackjack",
                wager=int(view["wager"]),
                payout=int(view["payout"]),
                session_id=view["session"],
                stage="settle",
                dedupe_key=f"blackjack:{view['session']}:settle",
                metadata={"result": view.get("result"), "bet": int(view["bet"])},
            )
        except chips.DuplicateChipEntry:
            pass
    chip_balance = chips.balance(account)
    response = {
        **view,
        "chips": {"balance": chip_balance, "storage": chips.storage_mode()},
        "chip_balance": chip_balance,
        "profile": _account_profile(account),
    }
    if used_before is not None:
        response["daily_wager_used"] = chips.wager_used_today(account)
        response["daily_wager_used_before"] = used_before
    return response


def _start_blackjack(account: Account, wager: int) -> dict[str, Any]:
    _, used_before = _validate_game_wager(account, wager, arcade_engine.BLACKJACK_MAX_WAGER)
    try:
        view = blackjack.start(account.key, wager)
    except blackjack.InvalidAction as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        chips.append(
            account,
            -wager,
            "blackjack",
            reason="블랙잭 · 베팅",
            game="blackjack",
            wager=wager,
            session_id=view["session"],
            stage="bet",
            dedupe_key=f"blackjack:{view['session']}:bet",
            min_balance=0,
        )
    except chips.InsufficientChips as exc:
        blackjack.drop(view["session"])
        current = max(0, chips.balance(account))
        raise HTTPException(
            status_code=422, detail=f"게임 칩이 부족합니다. 현재 {current}칩입니다."
        ) from exc
    return {"status": "created", "game": _blackjack_response(account, view, used_before)}


@router.post("/community/game/blackjack/start")
def blackjack_start(data: BlackjackStartRequest, account: Account = Depends(get_active_account)):
    return _start_blackjack(account, data.wager)


@router.post("/community/game/blackjack/hit")
def blackjack_hit(data: BlackjackSessionRequest, account: Account = Depends(get_active_account)):
    try:
        view = blackjack.hit(account.key, data.session)
    except (blackjack.SessionNotFound, blackjack.NotSessionOwner, blackjack.InvalidAction) as exc:
        raise _blackjack_error(exc) from exc
    return {"status": "created", "game": _blackjack_response(account, view)}


@router.post("/community/game/blackjack/stand")
def blackjack_stand(data: BlackjackSessionRequest, account: Account = Depends(get_active_account)):
    try:
        view = blackjack.stand(account.key, data.session)
    except (blackjack.SessionNotFound, blackjack.NotSessionOwner, blackjack.InvalidAction) as exc:
        raise _blackjack_error(exc) from exc
    return {"status": "created", "game": _blackjack_response(account, view)}


@router.post("/community/game/blackjack/double")
def blackjack_double(data: BlackjackSessionRequest, account: Account = Depends(get_active_account)):
    """베팅 2배 + 카드 한 장. 추가 베팅 칩은 이 시점에 차감합니다."""
    session_id = data.session
    try:
        current = blackjack.peek(account.key, session_id)
    except (blackjack.SessionNotFound, blackjack.NotSessionOwner, blackjack.InvalidAction) as exc:
        raise _blackjack_error(exc) from exc
    if not current["can_double"]:
        raise HTTPException(status_code=422, detail="더블 다운은 첫 두 장에서만 할 수 있습니다.")
    extra_bet = int(current["bet"])
    try:
        chips.append(
            account,
            -extra_bet,
            "blackjack",
            reason="블랙잭 · 더블 다운",
            game="blackjack",
            wager=extra_bet,
            session_id=session_id,
            stage="double",
            dedupe_key=f"blackjack:{session_id}:double",
            min_balance=0,
        )
    except chips.DuplicateChipEntry as exc:
        raise HTTPException(status_code=409, detail="이미 더블 다운한 게임입니다.") from exc
    except chips.InsufficientChips as exc:
        balance_now = max(0, chips.balance(account))
        raise HTTPException(
            status_code=422, detail=f"더블 다운에 필요한 칩이 부족합니다. 현재 {balance_now}칩입니다."
        ) from exc
    try:
        view = blackjack.double(account.key, session_id)
    except (blackjack.SessionNotFound, blackjack.NotSessionOwner, blackjack.InvalidAction) as exc:
        # 세션이 그사이 끝났다면 추가 베팅을 돌려줍니다.
        chips.append(
            account,
            extra_bet,
            "blackjack",
            reason="블랙잭 · 더블 다운 취소",
            dedupe_key=f"blackjack:{session_id}:double-refund",
        )
        raise _blackjack_error(exc) from exc
    if not view.get("doubled"):
        chips.append(
            account,
            extra_bet,
            "blackjack",
            reason="블랙잭 · 더블 다운 취소",
            dedupe_key=f"blackjack:{session_id}:double-refund",
        )
    return {"status": "created", "game": _blackjack_response(account, view)}


def _highlow_error(exc: Exception) -> HTTPException:
    if isinstance(exc, highlow.NotSessionOwner):
        return HTTPException(status_code=403, detail=str(exc))
    return HTTPException(status_code=422, detail=str(exc))


def _highlow_response(
    account: Account, view: dict[str, Any], used_before: int | None = None
) -> dict[str, Any]:
    """하이로우 정산을 칩으로 지급하고 앱이 쓰는 형태로 돌려줍니다.

    지급은 `highlow:<session>:settle` dedupe 키로 한 번만 기록되므로,
    응답이 유실되어 같은 요청이 다시 와도 칩이 중복 지급되지 않습니다.
    """
    if view["state"] == "settled" and int(view.get("payout") or 0) > 0:
        try:
            chips.append(
                account,
                int(view["payout"]),
                "highlow",
                reason=f"하이로우 세븐 · {view.get('result')}",
                game="highlow",
                wager=int(view["wager"]),
                payout=int(view["payout"]),
                session_id=view["session"],
                stage="settle",
                dedupe_key=f"highlow:{view['session']}:settle",
                metadata={
                    "pick": view.get("pick"),
                    "result": view.get("result"),
                    "base": (view.get("base_card") or {}).get("label"),
                    "next": (view.get("next_card") or {}).get("label"),
                },
            )
        except chips.DuplicateChipEntry:
            pass
    chip_balance = chips.balance(account)
    response = {
        **view,
        "chips": {"balance": chip_balance, "storage": chips.storage_mode()},
        "chip_balance": chip_balance,
        "profile": _account_profile(account),
    }
    if used_before is not None:
        response["daily_wager_used"] = chips.wager_used_today(account)
        response["daily_wager_used_before"] = used_before
    return response


def _start_highlow(account: Account, wager: int) -> dict[str, Any]:
    _, used_before = _validate_game_wager(
        account, wager, arcade_engine.HIGHLOW_MAX_WAGER
    )
    try:
        view = highlow.start(account.key, wager)
    except highlow.InvalidAction as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        chips.append(
            account,
            -wager,
            "highlow",
            reason="하이로우 세븐 · 베팅",
            game="highlow",
            wager=wager,
            session_id=view["session"],
            stage="bet",
            dedupe_key=f"highlow:{view['session']}:bet",
            min_balance=0,
        )
    except chips.InsufficientChips as exc:
        highlow.drop(view["session"])
        current = max(0, chips.balance(account))
        raise HTTPException(
            status_code=422, detail=f"게임 칩이 부족합니다. 현재 {current}칩입니다."
        ) from exc
    return _highlow_response(account, view, used_before)


@router.post("/community/game/highlow/start")
def highlow_start(
    data: HighLowStartRequest, account: Account = Depends(get_active_account)
):
    """하이로우 세븐 — 기준 카드를 펼치고 베팅 칩을 차감합니다."""
    return {"status": "created", "game": _start_highlow(account, data.wager)}


@router.post("/community/game/highlow/guess")
def highlow_pick(
    data: HighLowGuessRequest, account: Account = Depends(get_active_account)
):
    """하이로우 세븐 — 하이/로우/럭키 7을 고르고 다음 카드로 정산합니다."""
    try:
        view = highlow.guess(account.key, data.session, data.pick)
    except (highlow.SessionNotFound, highlow.NotSessionOwner, highlow.InvalidAction) as exc:
        raise _highlow_error(exc) from exc
    return {"status": "created", "game": _highlow_response(account, view)}


# ---------------------------------------------------------------------------
# 5단계: 홀짝 주사위 · 주사위 대전 (칩 전용 단판 게임)
# ---------------------------------------------------------------------------


@router.post("/community/game/oddeven/play")
def play_oddeven(data: OddEvenRequest, account: Account = Depends(get_active_account)):
    """홀짝 주사위 — 1d6 또는 1~100에서 홀/짝을 맞히면 1.88배로 정산합니다."""
    _, used_today = _validate_game_wager(
        account, data.wager, arcade_engine.ODDEVEN_MAX_WAGER
    )
    try:
        result = arcade_engine.roll_oddeven(data.wager, data.pick, data.mode)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    reason = (
        f"홀짝 주사위 · {result['landed_label']} {result['number']} "
        f"({'적중' if result['result'] == 'win' else '빗나감'})"
    )
    return {
        "status": "created",
        "game": _game_response(
            account,
            {**result, "reason": reason, "rules": GAME_RULES["oddeven"]},
            data.wager,
            reason,
            used_today,
            "oddeven",
        ),
    }


@router.post("/community/game/diceduel/play")
def play_diceduel(data: DiceDuelRequest, account: Account = Depends(get_active_account)):
    """주사위 대전 — 내 2d6과 딜러 2d6을 비교해 승리 1.88배 · 무승부 원금 환급."""
    wager = data.wager
    _, used_today = _validate_game_wager(
        account, wager, arcade_engine.DICEDUEL_MAX_WAGER
    )
    result = arcade_engine.roll_diceduel(wager)
    labels = {"win": "승리", "draw": "무승부", "lose": "패배"}
    reason = (
        f"주사위 대전 · {result['player_total']} vs {result['dealer_total']} "
        f"{labels[result['result']]}"
    )
    return {
        "status": "created",
        "game": _game_response(
            account,
            {**result, "reason": reason, "rules": GAME_RULES["diceduel"]},
            wager,
            reason,
            used_today,
            "diceduel",
        ),
    }


# ---------------------------------------------------------------------------
# 5단계: 캐릭터 · 장비 · 강화 · 아레나 대전 (게임 칩 전용)
# ---------------------------------------------------------------------------


def _arena_error(exc: Exception) -> HTTPException:
    if isinstance(exc, (arena.UnknownEquipment, arena.OpponentNotFound)):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, arena.DailyBattleLimit):
        # 오늘 도전 횟수를 다 쓴 경우: 앱이 광고 충전 안내로 바로 넘어갈 수 있게 429.
        return HTTPException(
            status_code=429,
            detail=str(exc),
            headers={"X-Arena-Battle-Remaining": "0"},
        )
    if isinstance(exc, arena.AdRefillLimit):
        return HTTPException(status_code=429, detail=str(exc))
    if isinstance(exc, arena.AdRefillCooldown):
        return HTTPException(
            status_code=429,
            detail=str(exc),
            headers={"Retry-After": str(getattr(exc, "retry_after", 15))},
        )
    if isinstance(exc, arena.DuplicateAdRefill):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, arena.StageLocked):
        # 아직 열리지 않은 층: 앱이 "다음 층부터" 안내를 바로 보여 줄 수 있게 409.
        return HTTPException(
            status_code=409,
            detail=str(exc),
            headers={"X-Arena-Stage-Highest": str(getattr(exc, "highest", 0))},
        )
    if isinstance(exc, arena.DuplicateStageReward):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, arena.StageProgressMissing):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, (arena.AlreadyOwned, arena.MaxEnhanceLevel, arena.DailyOpponentLimit)):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, chips.DuplicateChipEntry):
        return HTTPException(status_code=409, detail="이미 처리된 요청입니다. 새로 시도해 주세요.")
    if isinstance(exc, chips.InsufficientChips):
        return HTTPException(
            status_code=422, detail=str(exc) if str(exc) != "INSUFFICIENT_CHIPS" else "게임 칩이 부족합니다."
        )
    if isinstance(exc, points.AccountBlocked):
        return HTTPException(status_code=403, detail="포인트 이용이 제한된 계정입니다.")
    if isinstance(exc, arena.ArenaError):
        return HTTPException(status_code=422, detail=str(exc))
    # 여기까지 오면 저장소(Supabase)·네트워크 쪽 문제입니다. 일시적인 혼잡이면
    # 재시도로 대부분 복구되지만, 그래도 실패한 경우 원시 [Errno 11] 문구 대신
    # 한국어 안내와 503(잠시 후 다시 시도)을 내보냅니다.
    if is_transient_error(exc):
        logger.warning(
            "아레나 요청이 일시적 오류로 실패했습니다: %s: %s", type(exc).__name__, exc
        )
    else:
        logger.error(
            "아레나 요청을 처리하지 못했습니다: %s: %s", type(exc).__name__, exc
        )
    return HTTPException(status_code=503, detail=FRIENDLY_TRANSIENT_MESSAGE)


@router.get("/community/arena/character")
def get_arena_character(account: Account = Depends(get_current_account)):
    """내 아레나 캐릭터·스탯·장비·전적입니다(없으면 자동 생성)."""
    return {"status": "success", **arena.overview(account)}


@router.patch("/community/arena/character")
def patch_arena_character(
    data: ArenaRenameRequest, account: Account = Depends(get_active_account)
):
    """캐릭터 이름을 바꿉니다(2~12자)."""
    try:
        result = arena.rename(account, data.name)
    except arena.ArenaError as exc:
        raise _arena_error(exc) from exc
    return {"status": "updated", **result}


@router.get("/community/arena/me")
def get_arena_me(account: Account = Depends(get_current_account)):
    """대전 탭 상단 배지용 상태 — 캐릭터 요약 + 오늘 남은 도전 횟수·광고 충전 정보."""
    return {"status": "success", **arena.me(account)}


@router.post("/community/arena/refill-ad")
def post_arena_refill_ad(
    data: AdRewardRequest, account: Account = Depends(get_active_account)
):
    """보상형 광고 시청 완료 → 아레나 도전권 +5회 충전(하루 최대 5회, 15초 쿨다운)."""
    try:
        result = arena.refill_with_ad(account, data.ad_session, data.ad_unit)
    except Exception as exc:  # noqa: BLE001 - 아레나 예외를 HTTP로 변환
        raise _arena_error(exc) from exc
    return {"status": "created", **result}


@router.get("/community/arena/shop")
def get_arena_shop(account: Account = Depends(get_current_account)):
    """장비 상점 목록과 내 보유·장착 상태입니다(게임 칩 전용)."""
    return {"status": "success", **arena.shop(account)}


@router.post("/community/arena/shop/buy")
def post_arena_buy(
    data: ArenaBuyRequest, account: Account = Depends(get_active_account)
):
    """게임 칩으로 장비를 삽니다. 리워드 포인트는 쓰지 않습니다."""
    try:
        result = arena.buy(account, data.item_id, data.request_id)
    except Exception as exc:  # noqa: BLE001 - 아레나 예외를 HTTP로 변환
        raise _arena_error(exc) from exc
    return {"status": "created", **result}


@router.post("/community/arena/equipment/equip")
def post_arena_equip(
    data: ArenaEquipRequest, account: Account = Depends(get_active_account)
):
    """보유 장비를 장착하거나 해제합니다(슬롯당 1개)."""
    try:
        result = arena.equip(account, data.item_id, data.equipped)
    except Exception as exc:  # noqa: BLE001
        raise _arena_error(exc) from exc
    return {"status": "updated", **result}


@router.post("/community/arena/enhance")
def post_arena_enhance(
    data: ArenaEnhanceRequest, account: Account = Depends(get_active_account)
):
    """장비를 +1 강화합니다. 실패해도 레벨은 유지되고 칩만 소모됩니다."""
    try:
        result = arena.enhance(account, data.item_id, data.request_id)
    except Exception as exc:  # noqa: BLE001
        raise _arena_error(exc) from exc
    return {"status": "success", **result}


@router.get("/community/arena/bots")
def get_arena_bots(account: Account = Depends(get_current_account)):
    """AI 봇 3종과 내 캐릭터 기준 예상 승률·승리 배율입니다."""
    return {"status": "success", **arena.bots(account)}


@router.post("/community/arena/battle/ai")
def post_arena_battle_ai(
    data: ArenaBattleRequest, account: Account = Depends(get_active_account)
):
    """AI 봇과 1회 대전하고 턴별 전투 기록을 돌려줍니다."""
    try:
        result = arena.battle_ai(
            account, data.bot, data.wager, request_id=data.request_id
        )
    except Exception as exc:  # noqa: BLE001
        raise _arena_error(exc) from exc
    return {"status": "created", **result}


@router.get("/community/arena/opponents")
def get_arena_opponents(
    account: Account = Depends(get_current_account), limit: int = 5
):
    """레이팅이 비슷한 다른 유저 캐릭터(PvP 상대) 목록입니다."""
    return {
        "status": "success",
        **arena.opponents(account, limit=max(1, min(10, int(limit)))),
    }


@router.post("/community/arena/battle/pvp")
def post_arena_battle_pvp(
    data: ArenaPvpRequest, account: Account = Depends(get_active_account)
):
    """다른 유저의 장착 캐릭터 스냅샷과 비동기 1회 대전합니다."""
    try:
        result = arena.battle_pvp(
            account, data.opponent, data.wager, request_id=data.request_id
        )
    except Exception as exc:  # noqa: BLE001
        raise _arena_error(exc) from exc
    return {"status": "created", **result}


@router.get("/community/arena/leaderboard")
def get_arena_leaderboard(limit: int = 20, sort: str = "rating"):
    """아레나 리더보드 — `sort=rating`(기본) 또는 `sort=power`(전투력 순).

    닉네임·전투력·레이팅·오라 배지만 나가고 계정 키·이메일·잔액은 내보내지 않습니다.
    """
    return {
        "status": "success",
        **arena.leaderboard(limit=max(1, min(50, int(limit))), sort=sort),
    }


@router.get("/community/arena/inspect/{nickname}")
def get_arena_inspect(
    nickname: str, account: Account = Depends(get_current_account)
):
    """다른 유저의 전투력·신화 오라·착용 장비(무기/방어구/장신구 +강화)를 구경합니다."""
    try:
        result = arena.inspect(account, nickname)
    except Exception as exc:  # noqa: BLE001
        raise _arena_error(exc) from exc
    return {"status": "success", **result}


@router.get("/community/arena/battles")
def get_arena_battles(
    account: Account = Depends(get_current_account), limit: int = 20
):
    """내 최근 아레나 대전 기록입니다(방어전 포함)."""
    rows = arena.battle_history(account, limit=max(1, min(50, int(limit))))
    return {"status": "success", "storage": arena.storage_mode(), "battles": rows}


# ---------------------------------------------------------------------------
# 스테이지 — 100단계 사다리 · 101층 무한 도전 · 승리 보상 2배 광고
# ---------------------------------------------------------------------------


@router.get("/community/arena/stages")
def get_arena_stages(
    account: Account = Depends(get_current_account),
    wager: int = arena.ARENA_MIN_WAGER,
    stage: int | None = None,
):
    """현재 도전 가능한 층·구역· 보스·예상 보상과 내 최고 기록입니다."""
    return {
        "status": "success",
        **arena.stage_dashboard(account, wager=wager, stage=stage),
    }


@router.post("/community/arena/stages/battle")
def post_arena_stage_battle(
    data: ArenaStageBattleRequest, account: Account = Depends(get_active_account)
):
    """스테이지 1회 도전 — 승리 시 보상 2배 토큰을 함께 돌려줍니다."""
    try:
        result = arena.battle_stage(
            account, data.stage, data.wager, request_id=data.request_id
        )
    except Exception as exc:  # noqa: BLE001
        raise _arena_error(exc) from exc
    return {"status": "created", **result}


@router.post("/community/arena/stages/reward-ad")
def post_arena_stage_reward_ad(
    data: ArenaStageRewardRequest, account: Account = Depends(get_active_account)
):
    """스테이지 승리 후 광고를 본 만큼 보상을 한 번만 2배로 지급합니다."""
    try:
        result = arena.claim_stage_double(
            account, data.battle_id, data.ad_session, data.ad_unit
        )
    except Exception as exc:  # noqa: BLE001
        raise _arena_error(exc) from exc
    return {"status": "created", **result}


@router.get("/community/arena/stages/reward")
def get_arena_stage_reward(
    battle_id: str, account: Account = Depends(get_current_account)
):
    """해당 전투의 보상 2배 수령 여부(결과 시트를 다시 열 때 상태 확인용)."""
    return {
        "status": "success",
        **arena.stage_double_status(account, battle_id),
    }


@router.get("/community/chips")
def get_my_chips(account: Account = Depends(get_current_account)):
    """내 게임 칩 잔액과 오늘 무료 칩 수령 여부입니다."""
    return {
        "status": "success",
        "chips": {
            "balance": chips.balance(account),
            "storage": chips.storage_mode(),
            "starter_granted": chips.starter_granted(account),
            "daily": chips.daily_status(account),
            "wager_used_today": chips.wager_used_today(account),
            # 재화 분리 정책을 앱·운영 화면이 그대로 표시할 수 있게 함께 내려 줍니다.
            "convertible_to_points": False,
            "convertible_to_gift_cards": False,
        },
    }


@router.get("/community/chips/health")
def get_chips_health(refresh: bool = False):
    """칩 저장 모드(SQL 적용 여부)와 무료 지급 정책입니다."""
    if refresh:
        chips.storage_mode(force=True)
    return {"status": "success", "current_mode": chips.storage_mode(), **chips.storage_detail()}


@router.post("/community/chips/starter")
def post_chips_starter(account: Account = Depends(get_active_account)):
    """시작 칩(500)을 한 번만 지급합니다(이미 받았으면 already_granted)."""
    granted = chips.ensure_starter(account)
    return {
        "status": "created" if granted else "already_granted",
        "granted": granted,
        "amount": chips.STARTER_CHIPS if granted else 0,
        "chips": {"balance": chips.balance(account), "storage": chips.storage_mode()},
    }


@router.post("/community/chips/daily")
def post_chips_daily(account: Account = Depends(get_active_account)):
    """매일(KST) 1회 무료 게임 칩 200개를 받습니다."""
    try:
        result = chips.claim_daily(account)
    except chips.DuplicateChipEntry as exc:
        raise HTTPException(status_code=409, detail="오늘의 무료 칩은 이미 받았습니다. 내일 다시 만나요!") from exc
    return {"status": "created", "claim": result}


@router.get("/community/ads/policy")
def get_ads_policy():
    return {
        "status": "success",
        "action": ADS_ACTION,
        "reward_points": ADS_REWARD_POINTS,
        "cooldown_seconds": ADS_COOLDOWN_SECONDS,
        "daily_cap_points": ADS_DAILY_CAP,
        "daily_limit": ADS_DAILY_LIMIT,
        "currency": "reward_points",
        "notice": "보상형 광고는 리워드 포인트로만 적립됩니다(게임 칩 아님).",
    }


@router.get("/community/ads/status")
def get_ads_status(account: Account = Depends(get_active_account)):
    """오늘 보상형 광고로 받은 포인트와 남은 한도입니다(앱이 남은 횟수를 미리 보여 줄 때 씁니다)."""
    used_today = points.earned_today(account, [ADS_ACTION])
    return {
        "status": "success",
        "action": ADS_ACTION,
        "reward_points": ADS_REWARD_POINTS,
        "cooldown_seconds": ADS_COOLDOWN_SECONDS,
        "daily_used": used_today,
        "daily_cap": ADS_DAILY_CAP,
        "daily_limit": ADS_DAILY_LIMIT,
        "remaining": max(0, ADS_DAILY_CAP - used_today),
        "currency": "reward_points",
    }


@router.post("/community/ads/reward")
def post_ad_reward(data: AdRewardRequest, account: Account = Depends(get_active_account)):
    """보상형 광고 시청 완료 적립 — 30초 쿨다운, 하루 5회(25P) 상한."""
    ad_session = _clean_text(data.ad_session, 64)
    dedupe_key = f"ad:{account.key}:{ad_session}"
    try:
        outcome = points.append_points(
            account,
            ADS_REWARD_POINTS,
            ADS_ACTION,
            reason="보상형 광고 시청",
            dedupe_key=dedupe_key,
            cooldown_seconds=ADS_COOLDOWN_SECONDS,
            max_daily_earn=ADS_DAILY_CAP,
            max_single_award=ADS_REWARD_POINTS,
            metadata={"ad_unit": data.ad_unit, "ad_session": ad_session},
        )
    except points.CooldownActive as exc:
        raise HTTPException(
            status_code=429,
            detail=f"광고 적립은 {ADS_COOLDOWN_SECONDS}초 간격으로 가능합니다.",
            headers={"Retry-After": str(ADS_COOLDOWN_SECONDS)},
        ) from exc
    except points.DuplicateEntry as exc:
        raise HTTPException(status_code=409, detail="이미 적립된 광고입니다.") from exc
    except points.AccountBlocked as exc:
        raise HTTPException(status_code=403, detail="포인트 이용이 제한된 계정입니다.") from exc

    awarded = 0 if outcome.held else ADS_REWARD_POINTS
    used_today = points.earned_today(account, [ADS_ACTION])
    return {
        "status": "created",
        "awarded": awarded,
        "entry_status": outcome.status,
        "held": outcome.held,
        "hold_reason": outcome.status_reason,
        "hold_message": points.hold_reason_text(outcome.status_reason) if outcome.held else None,
        "daily_used": used_today,
        "daily_cap": ADS_DAILY_CAP,
        "daily_limit": ADS_DAILY_LIMIT,
        "remaining": max(0, ADS_DAILY_CAP - used_today),
        "cooldown_seconds": ADS_COOLDOWN_SECONDS,
        "profile": _account_profile(account, outcome.balance),
    }


@router.get("/community/rewards/catalog")
def get_rewards_catalog(account: Account = Depends(get_current_account)):
    """리워드 포인트로 교환할 수 있는 기프티콘 목록입니다."""
    return {"status": "success", **rewards.catalog(account)}


@router.post("/community/rewards/redeem")
def post_reward_redemption(data: RedemptionRequest, account: Account = Depends(get_active_account)):
    """리워드 포인트로 기프티콘 교환을 요청합니다(게임 칩 사용 불가)."""
    note = _clean_text(data.note, 200) if data.note else None
    try:
        result = rewards.request_redemption(account, data.reward_id, note)
    except rewards.UnknownReward as exc:
        raise HTTPException(status_code=404, detail="없는 기프티콘입니다.") from exc
    except points.InsufficientPoints as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except points.AccountBlocked as exc:
        raise HTTPException(status_code=403, detail="포인트 이용이 제한된 계정입니다.") from exc
    return {"status": "created", **result}


@router.get("/community/rewards/redemptions")
def get_my_redemptions(account: Account = Depends(get_current_account), limit: int = 20):
    return {
        "status": "success",
        "storage": rewards.storage_mode(),
        "redemptions": rewards.list_redemptions(account, limit),
    }


@router.get("/community/rewards/my-redemptions")
def get_my_gift_card_wallet(
    account: Account = Depends(get_current_account), limit: int = 20
):
    """내 기프티콘 보관함 — 신청 중·발송 완료·취소/환불과 상품권 번호."""
    return {"status": "success", **rewards.wallet(account, limit)}


@router.get("/community/leaderboard/weekly")
def get_weekly_leaderboard(
    limit: int = 10, account: Account | None = Depends(get_optional_account)
):
    """주간 칩 랭킹전 — 이번 주 게임 칩 획득 순위와 내 순위."""
    try:
        award = leaderboard.ensure_weekly_award()
    except Exception as exc:  # noqa: BLE001 - 시상 실패가 순위 조회를 막지 않습니다.
        award = {"status": "error", "reason": str(exc)}
    return {
        "status": "success",
        **leaderboard.weekly_view(account, limit),
        "weekly_award": award,
    }


@router.get("/community/honor/items")
def get_honor_items(account: Account = Depends(get_current_account)):
    """명예 상점 아이템과 내 보유·장착 상태입니다(게임 칩 전용)."""
    return {"status": "success", **honor.overview(account)}


@router.post("/community/honor/items")
def post_honor_item_alias(data: HonorUnlockRequest, account: Account = Depends(get_active_account)):
    """(호환) POST /honor/items 로도 아이템을 구매할 수 있게 합니다."""
    return post_honor_unlock(data, account)


@router.post("/community/honor/items/unlock")
def post_honor_unlock(data: HonorUnlockRequest, account: Account = Depends(get_active_account)):
    """게임 칩으로 칭호·프레임·부스트를 삽니다."""
    try:
        result = honor.unlock(account, data.item_id, data.request_id)
    except honor.UnknownItem as exc:
        raise HTTPException(status_code=404, detail="없는 상점 아이템입니다.") from exc
    except honor.AlreadyOwned as exc:
        raise HTTPException(status_code=409, detail="이미 보유한 아이템입니다.") from exc
    except chips.InsufficientChips as exc:
        balance_now = max(0, chips.balance(account))
        raise HTTPException(
            status_code=422, detail=f"게임 칩이 부족합니다. 현재 {balance_now}칩입니다."
        ) from exc
    except points.AccountBlocked as exc:
        raise HTTPException(status_code=403, detail="포인트 이용이 제한된 계정입니다.") from exc
    return {"status": "created", **result}


@router.post("/community/honor/items/equip")
def post_honor_equip(data: HonorEquipRequest, account: Account = Depends(get_active_account)):
    """칭호·프로필 프레임을 장착하거나 해제합니다."""
    try:
        result = honor.equip(account, data.item_id, data.equipped)
    except honor.UnknownItem as exc:
        raise HTTPException(status_code=404, detail="없는 상점 아이템입니다.") from exc
    except honor.NotOwned as exc:
        raise HTTPException(status_code=422, detail="보유하지 않은 아이템은 장착할 수 없습니다.") from exc
    return {"status": "updated", **result}


@router.get("/community/phase2/health")
def get_phase2_health(refresh: bool = False):
    """2단계(재화 분리·블랙잭·자랑/보상) 저장소와 정책 상태입니다."""
    if refresh:
        points.storage_mode(force=True)
        points.ledger_features(force=True)
        chips.storage_mode(force=True)
        honor.storage_mode(force=True)
        rewards.storage_mode(force=True)
    return {
        "status": "success",
        "phase": 2,
        "name": "자랑 + 게임 + 앱테크 구조",
        "points": points.storage_detail(),
        "chips": chips.storage_detail(),
        "honor": honor.storage_detail(),
        "rewards": rewards.storage_detail(),
        "ads": {
            "reward_points": ADS_REWARD_POINTS,
            "cooldown_seconds": ADS_COOLDOWN_SECONDS,
            "daily_cap_points": ADS_DAILY_CAP,
            "daily_limit": ADS_DAILY_LIMIT,
        },
        "blackjack": {
            "max_wager": arcade_engine.BLACKJACK_MAX_WAGER,
            "dealer_stands_on": arcade_engine.BLACKJACK_DEALER_STANDS_ON,
            "payout": "3:2",
            "session_seconds": arcade_engine.BLACKJACK_SESSION_SECONDS,
        },
        "currency_policy": {
            "reward_points": ["checkin", "community_post", "rewarded_ad"],
            "reward_points_use": ["gift_card_redemption"],
            "game_chips": ["slot777", "dropball", "runner", "blackjack", "highlow"],
            "game_chips_use": ["arcade_games", "honor_shop"],
            "chips_to_points": False,
            "chips_to_gift_cards": False,
        },
    }


@router.get("/community/phase3/health")
def get_phase3_health(refresh: bool = False):
    """3단계(기프티콘 발송 파이프라인·주간 랭킹전·하이로우 세븐) 상태입니다."""
    if refresh:
        rewards.storage_mode(force=True)
        rewards.voucher_columns_ready(force=True)
        leaderboard.award_storage_mode(force=True)
    return {
        "status": "success",
        "phase": 3,
        "name": "첫 수익화 & 운영 파이프라인 + 게임 라인업 확장",
        "gift_cards": rewards.storage_detail(),
        "leaderboard": {
            **leaderboard.storage_detail(),
            "current_week": leaderboard.week_window()["key"],
            "week_label": leaderboard.week_window()["label"],
            "last_week_king": leaderboard.last_week_king(),
        },
        "highlow": {
            "max_wager": arcade_engine.HIGHLOW_MAX_WAGER,
            "min_wager": arcade_engine.HIGHLOW_MIN_WAGER,
            "tie_push": arcade_engine.HIGHLOW_TIE_PUSH,
            "seven_payout": arcade_engine.HIGHLOW_SEVEN_MULTIPLIER,
            "base_7_paytable": arcade_engine.highlow_paytable(7),
            "rtp": arcade_engine.highlow_rtp(7),
            "streak_bonus": {
                "step": arcade_engine.HIGHLOW_STREAK_STEP,
                "cap": arcade_engine.HIGHLOW_STREAK_CAP,
            },
            "session_seconds": arcade_engine.HIGHLOW_SESSION_SECONDS,
        },
        "currency_policy": {
            "gift_cards": "reward_points_only",
            "weekly_rank": "game_chips_only",
            "highlow": "game_chips_only",
            "chips_to_points": False,
            "chips_to_gift_cards": False,
        },
    }


@router.get("/community/legal/notices")
def get_legal_notices():
    """이용약관·개인정보처리방침·금융투자 면책·아케이드 정책 고지(마크다운)."""
    return legal.notices()


@router.get("/community/legal/notices/{doc_id}")
def get_legal_document(doc_id: str):
    document = legal.document(doc_id)
    if document is None:
        raise HTTPException(status_code=404, detail="존재하지 않는 고지 문서입니다.")
    return {
        "status": "success",
        "version": legal.LEGAL_VERSION,
        "effective_date": legal.EFFECTIVE_DATE,
        "document": document,
    }


@router.get("/community/legal/probability")
def get_probability_disclosure():
    """게임 7종의 배당·확률·환수율 공시(스토어 심사 제출용)."""
    return legal.probability_disclosure()


@router.get("/community/phase4/health")
def get_phase4_health(refresh: bool = False):
    """4단계(스토어 필수 고지·이용권한·기프티콘 자동 발송 어댑터) 상태입니다."""
    if refresh:
        rewards.storage_mode(force=True)
        rewards.voucher_columns_ready(force=True)
        giftcard_provider.reset_cache()
    disclosure = legal.probability_disclosure()
    return {
        "status": "success",
        "phase": 4,
        "name": "정식 확장 · 스토어 필수 고지 · 원스톱 설치/테스트",
        "legal": legal.summary(),
        "probability": {
            "version": disclosure["version"],
            "games": len(disclosure["games"]),
            "source": disclosure["source"],
            "endpoint": legal.PROBABILITY_ENDPOINT,
            "notice": disclosure["play_notice"],
        },
        "payments": entitlements_service.policy(),
        "gift_cards": {
            "storage": rewards.storage_mode(),
            "voucher_fields": rewards.voucher_columns_ready(),
            "fulfillment": giftcard_provider.provider_status(),
        },
        "endpoints": {
            "entitlements": "/api/payments/entitlements",
            "payment_config": "/api/payments/config",
            "notices": legal.NOTICES_ENDPOINT,
            "probability": legal.PROBABILITY_ENDPOINT,
            "game_rules": legal.RULES_ENDPOINT,
        },
    }


@router.get("/community/phase5/health")
def get_phase5_health(refresh: bool = False):
    """5단계(홀짝·주사위 대전·캐릭터 성장·강화·아레나 대전) 상태입니다."""
    if refresh:
        arena.storage_mode(force=True)
        chips.storage_mode(force=True)
    disclosure = legal.probability_disclosure()
    return {
        "status": "success",
        "phase": 5,
        "name": "아케이드 확장 · 캐릭터 성장 · 강화 · 아레나 대전",
        "arena": arena.storage_detail(),
        # Supabase 연결 설정(HTTP/2 끔)과 재시도 누적치 — Errno 11 대응 상태 확인용입니다.
        "database": database.retry_stats(),
        "games": {
            "oddeven": {
                "rtp": arcade_engine.oddeven_rtp(),
                "payout": arcade_engine.ODDEVEN_PAYOUT,
                "modes": dict(arcade_engine.ODDEVEN_MODES),
                "min_wager": arcade_engine.ODDEVEN_MIN_WAGER,
                "max_wager": arcade_engine.ODDEVEN_MAX_WAGER,
            },
            "diceduel": {
                "rtp": arcade_engine.diceduel_rtp(),
                "win_payout": arcade_engine.DICEDUEL_WIN_PAYOUT,
                "draw_payout": arcade_engine.DICEDUEL_DRAW_PAYOUT,
                "probabilities": arcade_engine.diceduel_probabilities(),
                "min_wager": arcade_engine.DICEDUEL_MIN_WAGER,
                "max_wager": arcade_engine.DICEDUEL_MAX_WAGER,
            },
        },
        "probability": {
            "version": disclosure["version"],
            "games": len(disclosure["games"]),
            "source": disclosure["source"],
            "endpoint": legal.PROBABILITY_ENDPOINT,
        },
        "enhancement": arena.enhancement_table(),
        "stages": arena.stage_health(),
        "loot": arena.loot_health(),
        "bots": [
            {
                "id": bot["id"],
                "name": bot["name"],
                "stats": dict(bot["stats"]),
                "rating_win": bot["rating_win"],
                "rating_loss": bot["rating_loss"],
            }
            for bot in GAME_ARENA_BOTS
        ],
        "equipment_items": len(arena.EQUIPMENT_CATALOG),
        "endpoints": {
            "character": "/api/chat/community/arena/character",
            "me": "/api/chat/community/arena/me",
            "shop": "/api/chat/community/arena/shop",
            "enhance": "/api/chat/community/arena/enhance",
            "refill_ad": "/api/chat/community/arena/refill-ad",
            "leaderboard": "/api/chat/community/arena/leaderboard",
            "oddeven": "/api/chat/community/game/oddeven/play",
            "diceduel": "/api/chat/community/game/diceduel/play",
        },
        "currency_policy": {
            "arena": "game_chips_only",
            "enhancement": "game_chips_only",
            "chips_to_points": False,
            "chips_to_gift_cards": False,
        },
    }


@router.get("/community/live/messages")
def get_live_messages(limit: int = 50):
    return {
        "status": "success",
        "messages": _live_history(limit),
        "online_count": live_connections.online_count,
    }


@router.post("/community/live/messages")
async def send_live_message(data: LiveMessageRequest, account: Account = Depends(get_active_account)):
    message = await asyncio.to_thread(_create_live_message, account, data.body)
    await live_connections.broadcast(
        {"type": "live_message", "message": message, "online_count": live_connections.online_count}
    )
    return {"status": "created", "message": message}


@router.websocket("/community/live")
async def live_lounge_socket(websocket: WebSocket):
    token = websocket.query_params.get("token") or ""
    if not token:
        header = websocket.headers.get("authorization") or ""
        if header.lower().startswith("bearer "):
            token = header.split(" ", 1)[1].strip()
    account = await asyncio.to_thread(account_from_token, token)
    if account is None:
        # 인증이 없으면 라운지 입장을 거절합니다(포인트 적립·대화 위조 방지).
        await websocket.accept()
        await websocket.send_json({"type": "error", "message": "로그인이 필요합니다."})
        await websocket.close(code=4401)
        return

    try:
        status = await asyncio.to_thread(points.account_status_value, account)
    except Exception:  # noqa: BLE001 - 상태 조회 실패는 입장을 막지 않습니다.
        status = points.ACCOUNT_ACTIVE
    if status == points.ACCOUNT_BLOCKED:
        await websocket.accept()
        await websocket.send_json({"type": "error", "message": "포인트 이용이 제한된 계정입니다."})
        await websocket.close(code=4403)
        return

    await live_connections.connect(websocket)
    try:
        history = await asyncio.to_thread(_live_history, 50)
        await websocket.send_json(
            {
                "type": "connected",
                "messages": history,
                "online_count": live_connections.online_count,
                "heartbeat_seconds": 25,
                "nickname": account.nickname,
            }
        )
        await live_connections.broadcast(
            {"type": "presence", "online_count": live_connections.online_count}
        )
        while True:
            incoming = await websocket.receive_json()
            event_type = str(incoming.get("type") or "")
            if event_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue
            if event_type != "send":
                await websocket.send_json({"type": "error", "message": "지원하지 않는 라운지 요청입니다."})
                continue
            try:
                message = await asyncio.to_thread(
                    _create_live_message,
                    account,
                    str(incoming.get("body") or ""),
                )
                await live_connections.broadcast(
                    {"type": "live_message", "message": message, "online_count": live_connections.online_count}
                )
            except HTTPException as exc:
                await websocket.send_json({"type": "error", "message": str(exc.detail)})
    except WebSocketDisconnect:
        pass
    finally:
        live_connections.disconnect(websocket)
        await live_connections.broadcast(
            {"type": "presence", "online_count": live_connections.online_count}
        )


@router.post("/community/posts")
def create_community_post(data: CommunityPostRequest, account: Account = Depends(get_active_account)):
    body = _clean_text(data.body, 700)
    ticker = re.sub(r"[^A-Za-z0-9.^=-]", "", data.ticker or "").upper()[:16] or None
    if ticker is None and data.ticker_or_label:
        # 종목 코드 대신 "삼성전자" 같은 한글 라벨도 자랑 글에 쓸 수 있게 합니다.
        label = re.sub(r"[\x00-\x1f\x7f]", " ", data.ticker_or_label)
        ticker = re.sub(r"\s+", " ", label).strip()[:24] or None
    return_pct = data.return_pct if data.return_pct is not None else data.performance
    is_brag = data.kind == "stock_brag"
    verification_note = None
    if data.verification_note:
        verification_note = re.sub(
            r"[\x00-\x1f\x7f]", " ", data.verification_note
        )
        verification_note = re.sub(r"\s+", " ", verification_note).strip()[:200] or None
    payload = {
        "type": "post",
        "kind": data.kind,
        "category": "stock_brag" if is_brag else ("proof" if data.kind == "proof" else None),
        "nickname": account.nickname,
        "body": body,
        "ticker": ticker,
        "performance": return_pct if data.kind in ("proof", "stock_brag") else None,
        "return_pct": return_pct if is_brag else None,
        "verification_note": verification_note if is_brag else None,
    }
    response = supabase.table("chat_messages").insert(
        {"user_email": account.nickname, "content": _encode_payload(payload)}
    ).execute()
    post = _decode_row((response.data or [{}])[0])
    # 같은 게시글에 대한 이중 지급을 막기 위해 글 id를 dedupe_key로 씁니다.
    reward = points.award_points(
        account,
        "community_post",
        dedupe_key=f"post:{post['id']}:reward" if post.get("id") else None,
    )
    chip_bonus = 0
    if is_brag and post.get("id"):
        # 수익 자랑 글은 하루 3회까지 보너스 칩을 함께 지급합니다(칩 저장소 오류가
        # 글 작성을 막지 않도록 조용히 0으로 처리).
        try:
            chip_bonus = chips.brag_bonus(account, str(post["id"]))
        except Exception:  # noqa: BLE001
            chip_bonus = 0
    return {
        "status": "created",
        "post": post,
        "reward": reward,
        "chip_bonus": chip_bonus,
        "chips": {"balance": chips.balance(account), "storage": chips.storage_mode()},
    }


@router.post("/community/reactions")
def add_community_reaction(data: CommunityReactionRequest, account: Account = Depends(get_active_account)):
    if data.reaction not in REACTION_EMOJIS:
        raise HTTPException(status_code=422, detail="지원하지 않는 반응입니다.")
    snapshot = _community_snapshot(60)
    if not any(post["id"] == data.post_id for post in snapshot["posts"]):
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")

    # 최근 저장분 안에서 같은 사람이 같은 글에 중복 반응하는 것을 막습니다.
    for row in [_decode_row(row) for row in _read_rows()]:
        if (
            row.get("type") == "reaction"
            and row.get("post_id") == data.post_id
            and str(row.get("nickname") or "").lower() == account.nickname.lower()
        ):
            return {"status": "already_reacted", "feed": _community_snapshot(40)}

    supabase.table("chat_messages").insert(
        {
            "user_email": account.nickname,
            "content": _encode_payload(
                {
                    "type": "reaction",
                    "post_id": data.post_id,
                    "nickname": account.nickname,
                    "reaction": data.reaction,
                }
            ),
        }
    ).execute()
    return {"status": "created", "feed": _community_snapshot(40)}


@router.post("/community/comments")
def add_community_comment(data: CommunityCommentRequest, account: Account = Depends(get_active_account)):
    body = _clean_text(data.body, 400)
    snapshot = _community_snapshot(60)
    if not any(post["id"] == data.post_id for post in snapshot["posts"]):
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없습니다.")
    inserted = supabase.table("chat_messages").insert(
        {
            "user_email": account.nickname,
            "content": _encode_payload(
                {
                    "type": "comment",
                    "post_id": data.post_id,
                    "nickname": account.nickname,
                    "body": body,
                }
            ),
        }
    ).execute()
    comment_id = str((inserted.data or [{}])[0].get("id") or "")
    reward = points.award_points(
        account,
        "community_comment",
        dedupe_key=f"comment:{comment_id}:reward" if comment_id else None,
    )
    return {"status": "created", "feed": _community_snapshot(40), "reward": reward}
