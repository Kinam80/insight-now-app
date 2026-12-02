"""API 인증 의존성.

커뮤니티·게임·포인트 API는 요청 본문의 `nickname` 문자열을 믿지 않고
`Authorization: Bearer <JWT>`로 신원을 확인합니다.

지원하는 토큰
1. 이 서버가 `/api/auth/login`에서 발급한 JWT (JWT_SECRET, HS256)
2. Supabase Auth가 발급한 access token (앱이 Supabase 로그인으로 대체 로그인한 경우)

두 경우 모두 `users` 테이블에서 프로필(닉네임·역할)을 읽어 계정을 구성합니다.
"""

from __future__ import annotations

import hashlib
import threading
import time
from typing import Any

from fastapi import Header, HTTPException

from app.core.security import try_decode_access_token
from app.database import supabase_admin as supabase
from app.services import points
from app.services.points import Account

_SUPABASE_TOKEN_TTL_SECONDS = 300.0
_token_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_cache_lock = threading.Lock()


def _cache_get(token: str) -> dict[str, Any] | None:
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = time.monotonic()
    with _cache_lock:
        entry = _token_cache.get(digest)
        if not entry:
            return None
        expires_at, identity = entry
        if expires_at < now:
            _token_cache.pop(digest, None)
            return None
        return identity


def _cache_put(token: str, identity: dict[str, Any]) -> None:
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with _cache_lock:
        if len(_token_cache) > 2048:
            _token_cache.clear()
        _token_cache[digest] = (time.monotonic() + _SUPABASE_TOKEN_TTL_SECONDS, identity)


def reset_token_cache() -> None:
    with _cache_lock:
        _token_cache.clear()


def _supabase_identity(token: str) -> dict[str, Any] | None:
    """Supabase Auth 토큰을 검증합니다(서버에서 Supabase에 확인)."""
    try:
        response = supabase.auth.get_user(token)
    except Exception:  # noqa: BLE001 - 만료·위조 토큰은 모두 인증 실패입니다.
        return None
    user = getattr(response, "user", None)
    if user is None or not getattr(user, "id", None):
        return None
    metadata = getattr(user, "user_metadata", None) or {}
    identity = {
        "sub": str(user.id),
        "email": getattr(user, "email", None),
        "role": str(metadata.get("role") or "free"),
        "source": "supabase",
    }
    _cache_put(token, identity)
    return identity


def _bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() != "bearer":
        return None
    token = value.strip()
    return token or None


def resolve_identity(authorization: str | None) -> dict[str, Any] | None:
    token = _bearer_token(authorization)
    if not token:
        return None
    payload = try_decode_access_token(token)
    if payload and payload.get("sub"):
        return {
            "sub": str(payload["sub"]),
            "email": payload.get("email"),
            "role": str(payload.get("role") or "free"),
            "source": "local",
        }
    cached = _cache_get(token)
    if cached is not None:
        return cached
    return _supabase_identity(token)


def _clean_nickname(value: str | None) -> str:
    text = " ".join(str(value or "").split())
    text = text.replace("\x00", "").strip()
    if len(text) < 2:
        return "익명 개미"
    return text[:18]


def account_from_identity(identity: dict[str, Any]) -> Account:
    """신원 정보로 `users` 프로필을 읽어 포인트 계정을 만듭니다."""
    user_id = str(identity.get("sub") or "").strip()
    if not user_id:
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")
    email = identity.get("email")
    row: dict[str, Any] | None = None
    try:
        response = (
            supabase.table("users")
            .select("id,email,nickname,role")
            .eq("id", user_id)
            .limit(1)
            .execute()
        )
        row = (response.data or [None])[0]
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=503, detail="계정 정보를 확인할 수 없습니다. 잠시 후 다시 시도해 주세요."
        ) from exc

    if row and row.get("id"):
        return Account(
            key=f"user:{user_id}",
            nickname=_clean_nickname(row.get("nickname")),
            user_id=user_id,
            email=row.get("email") or email,
            role=str(row.get("role") or identity.get("role") or "free"),
        )

    # Supabase Auth 계정만 있고 프로필 행이 아직 없을 수 있습니다.
    fallback_nickname = _clean_nickname((email or "").split("@", 1)[0] or None)
    return Account(
        key=f"user:{user_id}",
        nickname=fallback_nickname,
        user_id=user_id,
        email=email,
        role=str(identity.get("role") or "free"),
    )


def account_from_token(token: str | None) -> Account | None:
    """WebSocket처럼 Authorization 헤더를 쓸 수 없는 곳에서 토큰 문자열로 인증합니다."""
    if not token:
        return None
    identity = resolve_identity(f"Bearer {token}")
    if identity is None:
        return None
    try:
        return account_from_identity(identity)
    except HTTPException:
        return None


def get_current_account(authorization: str | None = Header(default=None)) -> Account:
    """인증이 필요한 엔드포인트의 의존성."""
    identity = resolve_identity(authorization)
    if identity is None:
        raise HTTPException(
            status_code=401,
            detail="로그인이 필요합니다. 다시 로그인해 주세요.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return account_from_identity(identity)


def get_optional_account(authorization: str | None = Header(default=None)) -> Account | None:
    """인증이 있으면 쓰고, 없으면 None을 돌려주는 의존성(공개 조회용)."""
    identity = resolve_identity(authorization)
    if identity is None:
        return None
    try:
        return account_from_identity(identity)
    except HTTPException:
        return None


def get_active_account(authorization: str | None = Header(default=None)) -> Account:
    """로그인 + 포인트 계정 차단 여부까지 확인하는 의존성입니다.

    차단(blocked)된 계정은 적립·게임·사용 API에서 403으로 거절합니다.
    """
    account = get_current_account(authorization)
    try:
        points.require_active(account)
    except points.AccountBlocked as exc:
        raise HTTPException(
            status_code=403,
            detail="포인트 이용이 제한된 계정입니다. 고객센터에 문의해 주세요.",
        ) from exc
    return account
