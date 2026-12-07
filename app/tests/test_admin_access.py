"""관리자(hancum2) 로그인·권한 경로 테스트.

다루는 사고:
- 로그인은 되는데 관리자 콘솔이 403 “현재 관리자 권한이 없습니다.”로 막히던 문제
  (users.role 이 'admin' 으로 맞춰지지 않음 / 프로필 이메일·id 불일치 / 이전 토큰의
  role=free / 승격 쓰기 실패).
- 관리자 이메일 설정(ADMIN_EMAIL·ADMIN_EMAILS)에 도메인 오타(gmaim.com)가 들어간 경우.
"""

from __future__ import annotations

import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.tests import fake_env  # noqa: F401 - 환경변수·인메모리 Supabase 연결
from app.tests.fake_env import DB
from app.tests.fake_supabase import FakeSupabase
from app.core.security import create_access_token, decode_access_token, hash_password
from app.routers import admin as admin_router
from app.routers import auth as auth_router
from app.services import auth_service

ADMIN_EMAIL = "hancum2@gmail.com"
PASSWORD = "admin-correct-password"


class DuplicateGuardDB(FakeSupabase):
    """중복 기본키 INSERT 를 실제 Postgres 처럼 거부합니다."""

    def table(self, name):  # noqa: ANN001, ANN201
        query = super().table(name)
        execute = query.execute

        def guarded_execute():  # noqa: ANN202
            payload = query.insert_payload
            if query.table == "users" and payload is not None:
                user_id = payload.get("id")
                if user_id is not None and any(
                    row.get("id") == user_id for row in self.tables["users"]
                ):
                    raise Exception(
                        {"code": "23505", "message": "duplicate key value violates unique constraint"}
                    )
            return execute()

        query.execute = guarded_execute
        return query


TEST_DB = DuplicateGuardDB()

app = FastAPI()
app.include_router(auth_router.router, prefix="/api")
app.include_router(admin_router.router, prefix="/api")
client = TestClient(app)


@pytest.fixture(autouse=True)
def admin_env(monkeypatch):
    """각 테스트마다 깨끗한 인메모리 DB 와 관리자 설정으로 시작합니다."""
    TEST_DB.reset()
    monkeypatch.setattr(auth_service, "supabase_admin", TEST_DB)
    monkeypatch.setattr(admin_router, "supabase", TEST_DB)
    monkeypatch.delenv("ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("ADMIN_EMAILS", raising=False)
    monkeypatch.setattr(auth_service, "_supabase_auth_user", lambda email, password: None)
    return TEST_DB


def add_user(user_id: str, email: str, role: str = "free", password: str | None = PASSWORD) -> dict:
    row = {
        "id": user_id,
        "email": email,
        "nickname": email.split("@", 1)[0][:18],
        "role": role,
    }
    if password:
        row["password_hash"] = hash_password(password)
    TEST_DB.tables["users"].append(row)
    return row


def supabase_auth_user(user_id: str, email: str, password: str = PASSWORD):
    """Supabase Auth 로그인 성공을 흉내 냅니다."""

    class _User:
        id = user_id

        def __init__(self) -> None:
            self.email = email
            self.user_metadata = {"role": "admin"}  # 메타데이터 역할은 신뢰하면 안 됩니다.

    def fake(email_arg, password_arg):  # noqa: ANN001
        if password_arg != password or email_arg.lower() != email.lower():
            return None
        return _User()

    return fake


def admin_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# --- 로그인 -------------------------------------------------------------


def test_admin_login_promotes_profile_role_and_opens_console():
    add_user("u1", ADMIN_EMAIL, role="free")

    response = client.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": PASSWORD})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["user"]["role"] == "admin"
    assert TEST_DB.tables["users"][0]["role"] == "admin"
    assert client.get("/api/admin/", headers=admin_headers(body["access_token"])).status_code == 200


def test_admin_login_repairs_profile_whose_email_has_domain_typo(monkeypatch):
    """프로필 이메일이 gmaim 오타로 저장돼 있어도(같은 id) 관리자로 복구됩니다."""
    add_user("u1", "hancum2@gmaim.com", role="free", password="other-password")
    monkeypatch.setattr(auth_service, "_supabase_auth_user", supabase_auth_user("u1", ADMIN_EMAIL))

    response = client.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": PASSWORD})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["user"]["role"] == "admin"
    assert TEST_DB.tables["users"][0]["role"] == "admin"
    console = client.get("/api/admin/", headers=admin_headers(body["access_token"]))
    assert console.status_code == 200, console.text


def test_admin_login_creates_profile_when_only_supabase_auth_account_exists(monkeypatch):
    monkeypatch.setattr(auth_service, "_supabase_auth_user", supabase_auth_user("auth-9", ADMIN_EMAIL))

    response = client.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": PASSWORD})

    assert response.status_code == 200, response.text
    created = [row for row in TEST_DB.tables["users"] if row["id"] == "auth-9"]
    assert created and created[0]["role"] == "admin"


def test_token_carries_email_for_admin_recovery():
    add_user("u1", ADMIN_EMAIL, role="free")

    response = client.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": PASSWORD})

    payload = decode_access_token(response.json()["access_token"])
    assert payload["email"] == ADMIN_EMAIL
    assert payload["role"] == "admin"
    assert payload["sub"] == "u1"


def test_login_reports_server_configuration_error(monkeypatch):
    add_user("u1", ADMIN_EMAIL, role="admin")

    def explode(_data):  # noqa: ANN001
        raise ValueError("JWT_SECRET이 설정되지 않았습니다.")

    monkeypatch.setattr(auth_service, "create_access_token", explode)

    response = client.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": PASSWORD})

    assert response.status_code == 503
    assert "JWT_SECRET" in response.json()["detail"]


def test_wrong_password_is_rejected():
    add_user("u1", ADMIN_EMAIL, role="admin")

    response = client.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": "nope"})

    assert response.status_code == 401


# --- 관리자 권한 확인 ---------------------------------------------------


def test_old_token_with_free_role_works_when_db_role_is_admin():
    add_user("u1", ADMIN_EMAIL, role="admin")
    token = create_access_token({"sub": "u1", "role": "free"})

    assert client.get("/api/admin/", headers=admin_headers(token)).status_code == 200


def test_admin_email_token_heals_stale_db_role():
    add_user("u1", ADMIN_EMAIL, role="free")
    token = create_access_token({"sub": "u1", "role": "free", "email": ADMIN_EMAIL})

    response = client.get("/api/admin/", headers=admin_headers(token))

    assert response.status_code == 200, response.text
    assert TEST_DB.tables["users"][0]["role"] == "admin"


def test_admin_email_token_works_even_when_role_write_fails(monkeypatch):
    add_user("u1", ADMIN_EMAIL, role="free")
    token = create_access_token({"sub": "u1", "role": "admin", "email": ADMIN_EMAIL})

    class NoWriteDB(DuplicateGuardDB):
        def table(self, name):  # noqa: ANN001, ANN201
            query = super().table(name)
            execute = query.execute

            def blocked():  # noqa: ANN202
                if query.update_payload is not None:
                    raise Exception("write blocked")
                return execute()

            query.execute = blocked
            return query

    no_write = NoWriteDB()
    no_write.tables["users"].extend([dict(row) for row in TEST_DB.tables["users"]])
    monkeypatch.setattr(admin_router, "supabase", no_write)

    assert client.get("/api/admin/", headers=admin_headers(token)).status_code == 200


def test_non_admin_account_is_rejected_with_reason():
    add_user("u2", "someone@example.com", role="free")
    token = create_access_token({"sub": "u2", "role": "free", "email": "someone@example.com"})

    response = client.get("/api/admin/", headers=admin_headers(token))

    assert response.status_code == 403
    assert "free" in response.json()["detail"]


def test_revoked_admin_role_is_respected():
    add_user("u2", "someone@example.com", role="free")
    token = create_access_token({"sub": "u2", "role": "admin", "email": "someone@example.com"})

    assert client.get("/api/admin/", headers=admin_headers(token)).status_code == 403


def test_supabase_metadata_role_is_not_trusted(monkeypatch):
    add_user("u3", "someone@example.com", role="free")
    monkeypatch.setattr(
        admin_router,
        "resolve_identity",
        lambda authorization: {
            "sub": "u3",
            "email": "someone@example.com",
            "role": "admin",
            "source": "supabase",
        },
    )

    assert client.get("/api/admin/", headers=admin_headers("supabase-token")).status_code == 403


def test_missing_token_and_bad_token():
    assert client.get("/api/admin/").status_code == 401
    assert client.get("/api/admin/", headers=admin_headers("a.b.c")).status_code == 401


# --- 관리자 이메일 설정 -------------------------------------------------


def test_admin_email_env_with_domain_typo_still_points_to_gmail(monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "hancum2@gmaim.com")

    assert auth_service.is_admin_email("hancum2@gmail.com") is True
    assert auth_service.is_admin_email("hancum2@gmaim.com") is False


def test_admin_emails_list_accepts_several_addresses(monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", " other@example.com ; HANCUM2@gmail.com ")

    assert auth_service.is_admin_email("other@example.com") is True
    assert auth_service.is_admin_email(ADMIN_EMAIL) is True
    assert auth_service.is_admin_email("nobody@example.com") is False


def test_admin_default_email_is_always_allowed():
    assert auth_service.is_admin_email(ADMIN_EMAIL) is True
    assert "hancum2@gmail.com" in auth_service.admin_emails()


def test_default_admin_emails_include_hancum1_and_hancum3(monkeypatch):
    """환경변수를 비워도 기본 관리자 세 주소가 모두 관리자로 인정되어야 한다."""
    monkeypatch.delenv("ADMIN_EMAILS", raising=False)
    monkeypatch.delenv("ADMIN_EMAIL", raising=False)

    emails = auth_service.admin_emails()
    assert {"hancum1@gmail.com", "hancum2@gmail.com", "hancum3@gmail.com"} <= emails
    for email in ("hancum1@gmail.com", "HANCUM2@gmail.com", "hancum3@gmail.com"):
        assert auth_service.is_admin_email(email) is True
    assert auth_service.is_admin_email("hancum4@gmail.com") is False
    assert auth_service.is_admin_email("hancum1@gmail.com.evil.test") is False


def test_env_admin_emails_do_not_remove_default_admins(monkeypatch):
    """ADMIN_EMAILS에 다른 주소만 적어도 기본 관리자 권한은 유지된다."""
    monkeypatch.setenv("ADMIN_EMAILS", "other@example.com")

    assert auth_service.is_admin_email("other@example.com") is True
    assert auth_service.is_admin_email("hancum1@gmail.com") is True
    assert auth_service.is_admin_email("hancum3@gmail.com") is True


def test_default_admin_emails_constant_has_three_addresses():
    assert auth_service.DEFAULT_ADMIN_EMAILS == (
        "hancum1@gmail.com",
        "hancum2@gmail.com",
        "hancum3@gmail.com",
    )
    assert auth_service.DEFAULT_ADMIN_EMAIL in auth_service.DEFAULT_ADMIN_EMAILS
