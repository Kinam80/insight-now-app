"""회원가입(`POST /api/auth/register`)이 프로필 행을 서버 전용 키로 저장하는지 확인합니다.

다루는 사고:
- Render 환경의 공개(anon) 키는 `users` 테이블 INSERT가 RLS에 막혀(42501)
  가입이 500 "Internal Server Error"로 실패했습니다. 인증 계정은 만들어졌지만
  프로필 행이 없어 로그인도 되지 않았습니다.
- 그래서 프로필 저장은 `supabase_admin`(서버 전용 키)으로 하고, 실패하면
  남은 인증 계정을 지워 다시 시도할 수 있게 했습니다.
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.tests import fake_env  # noqa: F401 - 환경변수 설정
from app.services import auth_service


class _AuthUser:
    def __init__(self, user_id: str) -> None:
        self.id = user_id


class _SignUpResult:
    def __init__(self, user_id: str) -> None:
        self.user = _AuthUser(user_id)


class _AuthStub:
    """`supabase.auth.sign_up`/`admin.delete_user`만 흉내 냅니다."""

    def __init__(self, user_id: str = "auth-user-1") -> None:
        self.user_id = user_id
        self.sign_up_calls: list[dict] = []
        self.deleted: list[str] = []
        auth = self

        class _Admin:
            def delete_user(self, uid: str) -> None:  # noqa: N802 - supabase SDK 이름
                auth.deleted.append(uid)

        class _AuthApi:
            def sign_up(self, payload: dict) -> _SignUpResult:
                auth.sign_up_calls.append(payload)
                return _SignUpResult(auth.user_id)

            admin = _Admin()

        self.auth = _AuthApi()


class _Result:
    def __init__(self, data):
        self.data = data


class _Query:
    def __init__(self, client, table: str) -> None:
        self.client = client
        self.table = table
        self.payload = None
        self.filters: dict[str, str] = {}

    def insert(self, payload: dict):
        self.payload = payload
        return self

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, column: str, value: str):
        self.filters[column] = value
        return self

    def limit(self, _value: int):
        return self

    def execute(self):
        self.client.calls.append((self.table, self.payload, dict(self.filters)))
        if self.payload is not None and self.client.fail_insert:
            raise RuntimeError(
                'new row violates row-level security policy for table "users"'
            )
        if self.payload is not None:
            self.client.rows.append(self.payload)
            return _Result([self.payload])
        return _Result(list(self.client.rows))


class _ClientStub:
    def __init__(self, fail_insert: bool = False, auth=None) -> None:
        self.fail_insert = fail_insert
        # 서버 전용 클라이언트는 auth.admin.delete_user도 제공합니다.
        self.auth = auth
        self.calls: list[tuple] = []
        self.rows: list[dict] = []

    def table(self, name: str) -> _Query:
        return _Query(self, name)


@pytest.fixture()
def stubs(monkeypatch):
    auth = _AuthStub()
    public = _ClientStub()
    admin = _ClientStub(auth=auth.auth)
    # anon 클라이언트 역할: auth는 스텁, table은 공개 클라이언트 스텁.
    monkeypatch.setattr(auth_service, "supabase", _CombinedClient(auth, public))
    monkeypatch.setattr(auth_service, "supabase_admin", admin)
    return auth, public, admin


class _CombinedClient:
    """anon 클라이언트 역할: auth는 스텁, table은 공개 클라이언트 스텁."""

    def __init__(self, auth: _AuthStub, public: _ClientStub) -> None:
        self.auth = auth.auth
        self._public = public

    def table(self, name: str) -> _Query:
        return self._public.table(name)


def test_register_saves_profile_with_server_key(stubs):
    auth, public, admin = stubs

    profile = auth_service.register_user("new-user@example.com", "pw-1234", "새유저")

    assert profile["email"] == "new-user@example.com"
    assert profile["nickname"] == "새유저"
    assert profile["role"] == "free"
    assert profile["id"] == "auth-user-1"
    # 프로필 INSERT는 서버 전용(admin) 클라이언트로만 나가야 합니다.
    assert [call[0] for call in admin.calls] == ["users"]
    assert public.calls == []


def test_register_marks_default_admin_email_as_admin(stubs):
    _auth, _public, _admin = stubs

    profile = auth_service.register_user("hancum1@gmail.com", "pw-1234", "hancum1")

    assert profile["role"] == "admin"


def test_register_removes_auth_user_when_profile_save_fails(stubs, monkeypatch):
    auth, _public, admin = stubs
    admin.fail_insert = True

    with pytest.raises(HTTPException) as error:
        auth_service.register_user("new-user@example.com", "pw-1234", "새유저")

    assert error.value.status_code == 503
    # 프로필을 남기지 못했으므로 인증 계정도 지워 다시 가입할 수 있게 합니다.
    assert auth.deleted == ["auth-user-1"]


def test_register_returns_existing_profile_when_row_already_exists(stubs):
    _auth, _public, admin = stubs
    admin.rows.append(
        {
            "id": "auth-user-1",
            "email": "new-user@example.com",
            "nickname": "새유저",
            "role": "free",
        }
    )
    admin.fail_insert = True

    profile = auth_service.register_user("new-user@example.com", "pw-1234", "새유저")

    assert profile["id"] == "auth-user-1"


def test_register_rejects_when_authentication_fails(monkeypatch):
    class _BrokenAuth:
        class auth:
            @staticmethod
            def sign_up(_payload):
                raise RuntimeError("email rate limit exceeded")

    monkeypatch.setattr(auth_service, "supabase", _BrokenAuth())

    with pytest.raises(HTTPException) as error:
        auth_service.register_user("new-user@example.com", "pw-1234", "새유저")

    assert error.value.status_code == 400
    assert "email rate limit exceeded" in str(error.value.detail)
