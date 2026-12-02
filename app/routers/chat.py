from __future__ import annotations

import asyncio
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
from app.database import supabase_admin as supabase
from app.services import arcade_engine, points
from app.services.points import Account

router = APIRouter(prefix="/chat", tags=["투자 커뮤니티"])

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
POINT_RULES = points.POINT_RULES
LEVELS = points.LEVELS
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
    kind: Literal["proof", "lounge", "prediction"]
    body: str = Field(min_length=1, max_length=700)
    ticker: str | None = Field(default=None, max_length=16)
    performance: float | None = Field(default=None, ge=-100.0, le=10000.0)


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
    """닉네임 기준 프로필(관리자·구버전 호환)."""
    return points.profile(points.resolve_account(_clean_text(nickname, 18)))


def _account_profile(account: Account, current_balance: int | None = None) -> dict[str, Any]:
    return points.profile(account, current_balance)


def admin_adjust_points(nickname: str, delta: int, reason: str) -> dict[str, Any]:
    """관리자 전용의 비현금성 명예 포인트 수동 조정입니다.

    관리자 조정은 이상 상한·차단 검사·쿨타임을 적용하지 않습니다(정정 목적).
    """
    safe_nickname = _clean_text(nickname, 18)
    safe_reason = _clean_text(reason, 80)
    if not delta:
        raise HTTPException(status_code=422, detail="조정할 포인트를 입력해 주세요.")
    account = points.resolve_account(safe_nickname)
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
    """로그인한 계정의 커뮤니티 프로필(닉네임·잔액·레벨)입니다."""
    return {
        "status": "success",
        "nickname": account.nickname,
        "email": account.email,
        "role": account.role,
        "profile": _account_profile(account),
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
    """닉네임의 공개 포인트 프로필입니다. 로그인한 본인 닉네임이면 계정 프로필을 씁니다."""
    safe_nickname = _clean_text(nickname, 18)
    is_self = account is not None and account.nickname.lower() == safe_nickname.lower()
    target = account if (account is not None and is_self) else points.resolve_account(safe_nickname)
    # 남의 프로필을 보는 것만으로 상대 계정에 원장 행을 쓰지 않습니다.
    return {"status": "success", "profile": points.profile(target, allow_import=is_self)}


def _validate_game_wager(account: Account, wager: int) -> tuple[int, int]:
    if wager < 1 or wager > GAME_MAX_WAGER:
        raise HTTPException(status_code=422, detail=f"한 번에 {GAME_MAX_WAGER}P까지 사용할 수 있습니다.")
    current = max(0, points.balance(account))
    if current < wager:
        raise HTTPException(status_code=422, detail=f"포인트가 부족합니다. 현재 잔액은 {current}P입니다.")
    return current, points.wager_used_today(account)


def _game_response(account: Account, result: dict[str, Any], wager: int, reason: str, used_before: int, game: str) -> dict[str, Any]:
    """게임 1회 결과를 원장에 기록하고 앱이 쓰는 형태로 돌려줍니다."""
    net = int(result["net"])
    payout = int(result.get("payout") or 0)
    try:
        outcome = points.append_points(
            account,
            net,
            game,
            reason=reason,
            game=game,
            wager=wager,
            payout=max(0, payout),
            min_balance=0,
        )
    except points.InsufficientPoints as exc:
        current = max(0, points.balance(account))
        raise HTTPException(
            status_code=422, detail=f"포인트가 부족합니다. 현재 잔액은 {current}P입니다."
        ) from exc
    except points.AccountBlocked as exc:
        raise HTTPException(status_code=403, detail="포인트 이용이 제한된 계정입니다.") from exc
    held = outcome.held
    return {
        **result,
        "wager": wager,
        "net": net,
        "daily_wager_used": points.wager_used_today(account),
        "daily_wager_cap": None,
        "daily_wager_used_before": used_before,
        "entry_status": outcome.status,
        "held": held,
        "hold_reason": outcome.status_reason,
        "hold_message": points.hold_reason_text(outcome.status_reason) if held else None,
        "profile": _account_profile(account, outcome.balance),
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
        # 참가 시점에 베팅 포인트를 차감해, 중간에 앱을 닫아도 정산이 어긋나지 않게 합니다.
        outcome = points.append_points(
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
    except points.InsufficientPoints as exc:
        current = max(0, points.balance(account))
        raise HTTPException(
            status_code=422, detail=f"포인트가 부족합니다. 현재 잔액은 {current}P입니다."
        ) from exc
    except points.DuplicateEntry as exc:
        raise HTTPException(status_code=409, detail="이미 참가한 게임입니다.") from exc
    except points.AccountBlocked as exc:
        raise HTTPException(status_code=403, detail="포인트 이용이 제한된 계정입니다.") from exc
    return {
        **session,
        "rules": GAME_RULES["runner"],
        "daily_wager_used": points.wager_used_today(account),
        "daily_wager_used_before": used_today,
        "profile": _account_profile(account, outcome.balance),
    }


def open_runner(account: Account, session_token: str) -> dict[str, Any]:
    secret = _runner_secret()
    try:
        state = arcade_engine.read_runner_session(session_token, secret)
        if not _runner_owns(state, account):
            raise ValueError("다른 사용자의 게임 세션입니다.")
        session_id = str(state.get("j"))
        if points.has_settlement(account, session_id):
            raise ValueError("이미 정산이 끝난 게임입니다.")
        box_index = int(state.get("s") or 0) + 1
        # 상자를 열기 전에 "이 순번은 이미 썼다"를 원자적으로 기록합니다.
        # 같은 세션 토큰으로 결과가 나올 때까지 다시 굴리는 것을 막습니다.
        try:
            points.append_points(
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
        except points.DuplicateEntry as exc:
            raise ValueError("이미 연 상자입니다. 화면을 새로 고친 뒤 이어서 진행해 주세요.") from exc
        except points.AccountBlocked as exc:
            raise HTTPException(status_code=403, detail="포인트 이용이 제한된 계정입니다.") from exc
        result = arcade_engine.open_runner_box(session_token, secret)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if result["result"] == "bust":
        try:
            points.append_points(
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
        except points.AccountBlocked as exc:
            raise HTTPException(status_code=403, detail="포인트 이용이 제한된 계정입니다.") from exc
    elif result.get("auto_cashout"):
        try:
            points.append_points(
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
        except points.AccountBlocked as exc:
            raise HTTPException(status_code=403, detail="포인트 이용이 제한된 계정입니다.") from exc
    return {
        **result,
        "rules": GAME_RULES["runner"],
        "profile": _account_profile(account),
    }


def cashout_runner(account: Account, session_token: str) -> dict[str, Any]:
    secret = _runner_secret()
    try:
        state = arcade_engine.read_runner_session(session_token, secret)
        if not _runner_owns(state, account):
            raise ValueError("다른 사용자의 게임 세션입니다.")
        session_id = str(state.get("j"))
        if points.has_settlement(account, session_id):
            raise ValueError("이미 정산이 끝난 게임입니다.")
        result = arcade_engine.cashout_runner(session_token, secret)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    try:
        points.append_points(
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
    except points.DuplicateEntry as exc:
        raise HTTPException(status_code=422, detail="이미 정산이 끝난 게임입니다.") from exc
    except points.AccountBlocked as exc:
        raise HTTPException(status_code=403, detail="포인트 이용이 제한된 계정입니다.") from exc
    return {
        **result,
        "rules": GAME_RULES["runner"],
        "profile": _account_profile(account),
    }


@router.get("/community/game/profile/{nickname}")
def get_game_profile(nickname: str, account: Account = Depends(get_current_account)):
    """아케이드 잔액은 로그인한 계정 기준으로만 돌려줍니다(닉네임 위조 방지)."""
    return {"status": "success", "profile": _account_profile(account), "rules": list(GAME_RULES.values())}


@router.get("/community/game/rules")
def get_game_rules():
    return {"status": "success", "games": GAME_RULES, "notice": "현금화·환전·양도 불가 포인트 전용 게임이며, 1회 베팅 상한과 잔액 범위 안에서 이용합니다."}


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
    payload = {
        "type": "post",
        "kind": data.kind,
        "nickname": account.nickname,
        "body": body,
        "ticker": ticker,
        "performance": data.performance if data.kind == "proof" else None,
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
    return {
        "status": "created",
        "post": post,
        "reward": reward,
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
