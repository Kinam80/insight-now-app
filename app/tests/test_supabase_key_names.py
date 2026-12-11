"""배포 환경별 Supabase 서버 전용 키 이름 해석 테스트.

2026-12-12 사고: RLS 전면 잠금(`supabase_rls_lockdown.sql`) 뒤 사무실 서버(1순위,
`office-server-v2`)는 `/api/posts`·`/api/etf/list`·`/api/gov-stats` 가 500 이었습니다.
사무실 서버 키 보관함은 서버 전용 키를 `SUPABASE_SERVICE_ROLE_KEY` 라는 이름으로
넣는데, `app/database.py` 가 `SUPABASE_SECRET_KEY`·`SUPABASE_KEY` 만 읽어 anon 키로
폴백했고 RLS 가 42501(`permission denied for table …`)로 막은 것이었습니다.

여기서 고정하는 것:
1. Render처럼 `SUPABASE_SECRET_KEY` 를 쓰면 그 값이 서버 작업 키가 된다(기존 동작 유지).
2. `SUPABASE_SERVICE_ROLE_KEY` 만 있어도 그 값이 서버 작업 키가 된다(사고 재발 방지).
3. 공개 키(anon) 밖에 없으면 폴백하되, 그 사실을 역할 이름으로 알 수 있다(진단).
4. `key_role()` 이 키 값 없이 역할 이름만 돌려준다.
"""

from __future__ import annotations

import importlib.util
import itertools
import os
import sys
from pathlib import Path
from types import ModuleType

import pytest

# 공용 `app.database` 를 import 할 때(키 역할 판별 테스트) 필요한 최소 환경값입니다.
os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "sb_publishable_test")
os.environ.setdefault("SUPABASE_SECRET_KEY", "sb_secret_test")

DATABASE_PATH = Path(__file__).resolve().parents[1] / "database.py"
SUPABASE_ENV_NAMES = (
    "SUPABASE_URL",
    "SUPABASE_KEY",
    "SUPABASE_ANON_KEY",
    "SUPABASE_SECRET_KEY",
    "SUPABASE_SERVICE_ROLE_KEY",
)

#: 구 형식 JWT(role 클레임) 모양의 가짜 키 — 서명은 검증하지 않습니다.
_JWT_SERVICE = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
    ".eyJyb2xlIjoic2VydmljZV9yb2xlIiwiaXNzIjoic3VwYWJhc2UifQ"
    ".signature"
)
_JWT_ANON = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
    ".eyJyb2xlIjoiYW5vbiIsImlzcyI6InN1cGFiYXNlIn0"
    ".signature"
)

_sequence = itertools.count(1)


def load_database(monkeypatch: pytest.MonkeyPatch, **env: str) -> ModuleType:
    """주어진 환경변수로 `app/database.py` 를 새 모듈로 한 번 더 읽습니다.

    pytest 는 여러 테스트를 한 프로세스에서 도는데, 다른 테스트가 이미 import 한
    `app.database` 를 reload 하면 그 모듈을 참조하는 곳들까지 흔들립니다.
    그래서 별도 이름의 모듈로 읽어 격리합니다(클라이언트는 만들지 않음).
    """
    for name in SUPABASE_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    module_name = f"app._database_probe_{next(_sequence)}"
    spec = importlib.util.spec_from_file_location(module_name, DATABASE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(module_name, None)
    return module


def test_render_secret_key_is_admin_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Render·GitHub Actions 설정(SUPABASE_SECRET_KEY)은 그대로 서버 작업 키."""
    module = load_database(
        monkeypatch,
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_ANON_KEY="sb_publishable_anon",
        SUPABASE_SECRET_KEY="sb_secret_render",
    )
    assert module.SUPABASE_ADMIN_KEY == "sb_secret_render"
    assert module.SUPABASE_ADMIN_KEY_ENV == "SUPABASE_SECRET_KEY"
    assert module.SUPABASE_ADMIN_KEY_ROLE == "service_role"
    # 공개 클라이언트(auth)는 anon 키를 그대로 씁니다.
    assert module.SUPABASE_KEY == "sb_publishable_anon"


def test_office_service_role_key_is_admin_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """사무실 서버 키 보관함(SUPABASE_SERVICE_ROLE_KEY)만 있어도 서버 작업 키가 된다."""
    module = load_database(
        monkeypatch,
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_KEY="sb_publishable_office",
        SUPABASE_SERVICE_ROLE_KEY="sb_secret_office",
    )
    assert module.SUPABASE_ADMIN_KEY == "sb_secret_office"
    assert module.SUPABASE_ADMIN_KEY_ENV == "SUPABASE_SERVICE_ROLE_KEY"
    assert module.SUPABASE_ADMIN_KEY_ROLE == "service_role"


def test_service_role_key_beats_public_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """공개 키와 서버 전용 키가 둘 다 있어도 서버 작업은 서버 전용 키로."""
    module = load_database(
        monkeypatch,
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_ANON_KEY="sb_publishable_anon",
        SUPABASE_SERVICE_ROLE_KEY="sb_secret_office",
    )
    assert module.SUPABASE_ADMIN_KEY == "sb_secret_office"
    assert module.SUPABASE_ADMIN_KEY_ROLE == "service_role"
    # auth fallback 용 공개 키는 anon 그대로.
    assert module.SUPABASE_ANON_KEY == "sb_publishable_anon"


def test_public_key_only_falls_back_and_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """서버 전용 키가 없으면 폴백하되, anon 으로 동작 중임을 상태로 확인할 수 있다."""
    module = load_database(
        monkeypatch,
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_ANON_KEY=_JWT_ANON,
    )
    assert module.SUPABASE_ADMIN_KEY == _JWT_ANON
    assert module.SUPABASE_ADMIN_KEY_ENV == "SUPABASE_ANON_KEY"
    assert module.SUPABASE_ADMIN_KEY_ROLE == "anon"
    stats = module.retry_stats()
    assert stats["admin_key_env"] == "SUPABASE_ANON_KEY"
    assert stats["admin_key_role"] == "anon"


def test_whitespace_in_key_is_trimmed(monkeypatch: pytest.MonkeyPatch) -> None:
    """키 보관함·대시보드에 붙여넣은 값의 앞뒤 공백은 잘라 냅니다."""
    module = load_database(
        monkeypatch,
        SUPABASE_URL=" https://example.supabase.co ",
        SUPABASE_ANON_KEY="sb_publishable_anon",
        SUPABASE_SERVICE_ROLE_KEY="  sb_secret_office\n",
    )
    assert module.SUPABASE_URL == "https://example.supabase.co"
    assert module.SUPABASE_ADMIN_KEY == "sb_secret_office"


@pytest.mark.parametrize(
    "key, expected",
    [
        ("", "none"),
        ("sb_secret_abc", "service_role"),
        ("sb_publishable_abc", "anon"),
        (_JWT_SERVICE, "service_role"),
        (_JWT_ANON, "anon"),
        ("not-a-key", "unknown"),
    ],
)
def test_key_role(key: str, expected: str) -> None:
    """키 역할은 값 노출 없이 이름으로만 판별합니다."""
    from app.database import key_role

    assert key_role(key) == expected


def test_missing_url_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """SUPABASE_URL 이 없으면 예전처럼 import 단계에서 멈춥니다."""
    with pytest.raises(RuntimeError):
        load_database(monkeypatch, SUPABASE_ANON_KEY="sb_publishable_anon")
