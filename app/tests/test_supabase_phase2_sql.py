"""SQL 마이그레이션 정적 검증 — 문법(pglast) + 멱등성/보안 규칙.

pglast가 설치되지 않은 환경(운영 런타임)에서는 자동으로 skip됩니다.
로컬·CI에서는 `pip install pglast` 후 실행하세요.
"""

from __future__ import annotations

import os
import re

import pytest

pglast = pytest.importorskip("pglast")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def read(name: str) -> str:
    with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
        return handle.read()


def normalized(name: str) -> str:
    return re.sub(r"\s+", " ", read(name).lower())


def test_phase2_sql_parses() -> None:
    statements = pglast.parse_sql(read("supabase_phase2.sql"))
    assert len(statements) >= 20


def test_point_ledger_sql_still_parses() -> None:
    statements = pglast.parse_sql(read("supabase_point_ledger.sql"))
    assert len(statements) >= 10


def test_phase2_creates_required_objects() -> None:
    sql = normalized("supabase_phase2.sql")
    for table in ("chip_ledger", "user_honor_items", "reward_redemptions"):
        assert f"create table if not exists public.{table}" in sql, table
    assert "create or replace view public.chip_balances" in sql
    assert "create or replace function public.chip_ledger_append" in sql
    assert "on conflict (dedupe_key) do nothing" in sql
    assert "insufficient_chips" in sql
    assert "pg_advisory_xact_lock" in sql


def test_phase2_is_idempotent() -> None:
    sql = normalized("supabase_phase2.sql")
    # 모든 create table은 if not exists
    create_tables = re.findall(r"create table (if not exists )?public\.", sql)
    assert create_tables and all(flag for flag in create_tables)
    # 함수는 같은 시그니처 재실행을 위해 먼저 drop 합니다.
    assert "drop function if exists public.chip_ledger_append" in sql
    assert "create or replace function" in sql
    # 인덱스도 모두 if not exists
    create_indexes = re.findall(r"create (?:unique )?index (if not exists )?[\w.]+ on public\.", sql)
    assert create_indexes and all(flag for flag in create_indexes)


def test_phase2_protects_tables_from_public_roles() -> None:
    sql = normalized("supabase_phase2.sql")
    for table in ("chip_ledger", "user_honor_items", "reward_redemptions"):
        assert f"alter table public.{table} enable row level security" in sql
        assert f"revoke all on public.{table} from anon, authenticated" in sql
        assert f"grant select, insert, update, delete on public.{table} to service_role" in sql
    assert "grant execute on function public.chip_ledger_append" in sql


def test_phase2_has_no_destructive_statements() -> None:
    sql = normalized("supabase_phase2.sql")
    for forbidden in ("drop table", "truncate", "delete from"):
        assert forbidden not in sql, forbidden
