import os

from fastapi import HTTPException
from supabase import create_client

from app.core.security import create_access_token, hash_password, verify_password
from app.database import (
    SUPABASE_ANON_KEY,
    SUPABASE_KEY,
    SUPABASE_URL,
    supabase,
    supabase_admin,
)


def register_user(email, password, nickname):
    """Supabase Auth와 public.users 프로필을 함께 생성합니다.

    프로필 행은 반드시 **서버 전용 키(supabase_admin)** 로 저장합니다.
    공개(anon) 키는 `users` 테이블 INSERT가 RLS에 막혀(42501) 가입이 500으로
    실패했습니다. 인증 계정 생성 실패는 400으로, 프로필 저장 실패는 503으로
    구분해 돌려주고, 프로필을 남기지 못한 인증 계정은 지워 재시도할 수 있게 합니다.
    """
    normalized_email = normalize_email(email)
    try:
        auth_response = supabase.auth.sign_up(
            {"email": normalized_email, "password": password}
        )
        if auth_response.user is None:
            raise HTTPException(status_code=400, detail="인증 계정 생성 실패")
        user_id = str(auth_response.user.id)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"가입 실패: {str(exc)}") from exc

    payload = {
        "id": user_id,
        "email": normalized_email,
        "password_hash": hash_password(password),
        "nickname": nickname,
        # 기본 관리자 주소는 가입 즉시 관리자 역할로 시작합니다(로그인에서도 다시 맞춤).
        "role": "admin" if is_admin_email(normalized_email) else "free",
    }

    try:
        inserted = supabase_admin.table("users").insert(payload).execute()
    except Exception as exc:
        existing = _profile_for_email(normalized_email)
        if existing is not None and str(existing.get("id") or "") == user_id:
            return existing
        if existing is None:
            _delete_auth_user_quietly(user_id)
        raise HTTPException(
            status_code=503,
            detail="프로필 저장에 실패했습니다. 잠시 뒤 다시 시도해 주세요.",
        ) from exc

    rows = getattr(inserted, "data", None) or []
    if rows:
        return rows[0]
    existing = _profile_for_email(normalized_email)
    if existing is not None:
        return existing
    _delete_auth_user_quietly(user_id)
    raise HTTPException(
        status_code=503,
        detail="프로필 저장에 실패했습니다. 잠시 뒤 다시 시도해 주세요.",
    )


def _profile_for_email(email: str) -> dict | None:
    """이메일로 프로필 행 한 건을 찾습니다(없거나 조회 실패면 None)."""
    try:
        result = (
            supabase_admin.table("users")
            .select("*")
            .eq("email", normalize_email(email))
            .limit(1)
            .execute()
        )
        rows = getattr(result, "data", None) or []
        return rows[0] if rows else None
    except Exception:
        return None


def _delete_auth_user_quietly(user_id: str) -> None:
    """프로필을 남기지 못한 인증 계정을 지웁니다(실패해도 가입 응답에는 영향 없음)."""
    if not user_id:
        return
    try:
        supabase_admin.auth.admin.delete_user(user_id)
    except Exception:
        pass


def request_password_reset(email: str) -> None:
    """계정 존재 여부를 노출하지 않고 Supabase의 비밀번호 재설정 메일을 요청합니다."""
    try:
        auth_client = create_client(SUPABASE_URL, SUPABASE_KEY)
        auth_client.auth.reset_password_for_email(email)
    except Exception:
        # 계정 존재 여부, 메일 전송 설정, 공급자 오류를 외부에 노출하지 않습니다.
        pass


# 운영자 계정 기본값. Render 환경변수(ADMIN_EMAILS/ADMIN_EMAIL)로 추가할 수 있습니다.
DEFAULT_ADMIN_EMAIL = "hancum2@gmail.com"

# 기본 관리자 계정 목록(hancum1·hancum2·hancum3).
# 환경변수를 설정하지 않아도 이 세 주소는 항상 관리자로 인정됩니다.
# DEFAULT_ADMIN_EMAIL은 기존 import 경로를 위해 그대로 남겨 둡니다.
DEFAULT_ADMIN_EMAILS = (
    "hancum1@gmail.com",
    "hancum2@gmail.com",
    "hancum3@gmail.com",
)

# 환경변수에 흔히 섞여 들어가는 도메인 오타를 바로잡습니다.
# (이 저장소 커밋 이메일에 gmaim.com 오타가 많아, Render 환경변수에도 같은 오타가
#  들어가 있으면 관리자 계정이 조용히 관리자 권한을 잃습니다.)
# 주의: 이 표는 "환경변수 값"을 읽을 때만 사용합니다. 로그인한 계정의 이메일을
#       오타 도메인에서 gmail.com으로 바꿔 주지 않습니다(타인이 오타 주소로 가입해
#       관리자가 되는 것을 막기 위해서입니다).
_ADMIN_EMAIL_DOMAIN_FIXES = {
    "gmaim.com": "gmail.com",
    "gmial.com": "gmail.com",
    "gamil.com": "gmail.com",
    "gmai.com": "gmail.com",
    "gmail.co": "gmail.com",
    "gmail.comm": "gmail.com",
}


def normalize_email(value: str | None) -> str:
    return str(value or "").strip().lower()


def _admin_config_email(value: str | None) -> str:
    """환경변수에 적힌 관리자 이메일을 정규화합니다(도메인 오타 교정 포함)."""
    email = normalize_email(value)
    if "@" not in email:
        return ""
    local, _, domain = email.partition("@")
    return f"{local}@{_ADMIN_EMAIL_DOMAIN_FIXES.get(domain, domain)}"


def admin_emails() -> set[str]:
    """관리자로 인정할 이메일 목록 (ADMIN_EMAILS 쉼표 목록 + ADMIN_EMAIL + 기본값)."""
    raw = [
        os.getenv("ADMIN_EMAILS", ""),
        os.getenv("ADMIN_EMAIL", ""),
        DEFAULT_ADMIN_EMAIL,
        *DEFAULT_ADMIN_EMAILS,
    ]
    emails: set[str] = set()
    for item in raw:
        for part in str(item or "").replace(";", ",").split(","):
            email = _admin_config_email(part)
            if email:
                emails.add(email)
    return emails


def is_admin_email(email: str | None) -> bool:
    """설정된 관리자 이메일과 정확히 일치하는지 확인합니다."""
    return normalize_email(email) in admin_emails()


def _persist_admin_role(user: dict, email: str) -> dict:
    """관리자 계정의 DB 역할(users.role)을 'admin'으로 맞춥니다.

    로그인은 비밀번호 검증만 통과하면 토큰을 발급하므로, DB 역할이 뒤처져 있으면
    관리자 콘솔이 403으로 막혔습니다. 쓰기가 실패해도 토큰 발급은 계속합니다.
    """
    user_id = str(user.get("id") or "")
    if user_id:
        try:
            updated = (
                supabase_admin.table("users")
                .update({"role": "admin"})
                .eq("id", user_id)
                .execute()
            )
            rows = getattr(updated, "data", None) or []
            if rows:
                return {**user, **rows[0], "role": "admin"}
        except Exception:
            pass
    # 프로필 id가 인증 계정과 어긋난 경우를 대비해 같은 이메일 행도 맞춰 둡니다.
    try:
        updated = (
            supabase_admin.table("users")
            .update({"role": "admin"})
            .eq("email", email)
            .execute()
        )
        rows = getattr(updated, "data", None) or []
        if rows:
            return {**user, **rows[0], "role": "admin"}
    except Exception:
        pass
    return {**user, "role": "admin"}


def _supabase_auth_user(email: str, password: str):
    """운영 환경에서 유효한 Supabase Auth 키로 비밀번호를 확인합니다."""
    for auth_key in dict.fromkeys(
        key for key in (SUPABASE_ANON_KEY, SUPABASE_KEY) if key
    ):
        try:
            auth_client = create_client(SUPABASE_URL, auth_key)
            response = auth_client.auth.sign_in_with_password(
                {"email": email, "password": password}
            )
            if response.user is not None:
                return response.user
        except Exception:
            continue
    return None


def authenticate_user(email, password):
    """Validate the profile password or Supabase Auth and issue an API token."""
    normalized_email = str(email).strip().lower()
    admin_account = is_admin_email(normalized_email)
    user = None
    try:
        result = (
            supabase_admin.table("users")
            .select("*")
            .eq("email", normalized_email)
            .limit(1)
            .execute()
        )
        user = (result.data or [None])[0]
    except Exception:
        # A stale service-role key must not prevent Supabase Auth login.
        user = None

    profile_password_valid = bool(
        user
        and user.get("password_hash")
        and verify_password(password, user["password_hash"])
    )
    auth_user = None if profile_password_valid else _supabase_auth_user(
        normalized_email, password
    )
    if not profile_password_valid and auth_user is None:
        raise HTTPException(status_code=401, detail="이메일 또는 비밀번호가 잘못되었습니다.")

    if user is None:
        user = {
            "id": str(auth_user.id) if auth_user is not None else "",
            "email": normalized_email,
            "nickname": normalized_email.split("@", 1)[0][:18],
            "role": "admin" if admin_account else "free",
        }
        try:
            inserted = supabase_admin.table("users").insert(
                {**user, "password_hash": hash_password(password)}
            ).execute()
            user = (inserted.data or [user])[0]
        except Exception:
            # Token issuance remains valid even when profile persistence is unavailable.
            pass

    if admin_account:
        # 관리자 계정은 로그인할 때마다 DB 역할을 'admin'으로 맞춰 둡니다.
        user = _persist_admin_role(user, normalized_email)

    token = create_access_token(
        {
            "sub": str(user["id"]),
            "role": user.get("role", "free"),
            "email": user.get("email") or normalized_email,
        }
    )
    return token, user
