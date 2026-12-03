"""5단계 SQL 마이그레이션 정적 검증 — 문법(pglast) + 멱등성/보안 규칙.

pglast가 설치되지 않은 환경에서는 자동으로 skip됩니다.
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
    text = re.sub(r"--[^\n]*", " ", read(name))
    return re.sub(r"\s+", " ", text.lower())


def test_phase5_sql_parses() -> None:
    statements = pglast.parse_sql(read("supabase_phase5.sql"))
    assert len(statements) >= 15


def test_phase5_creates_arena_tables_idempotently() -> None:
    sql = normalized("supabase_phase5.sql")
    for table in ("arena_characters", "arena_inventory", "arena_battles"):
        assert f"create table if not exists public.{table}" in sql, table
    # 캐릭터는 계정당 1행, 장비는 계정·아이템당 1행입니다.
    assert "account_key text primary key" in sql
    assert "unique (account_key, item_id)" in sql
    assert "unique (battle_id, account_key)" in sql


def test_phase5_constraints_match_service_rules() -> None:
    sql = normalized("supabase_phase5.sql")
    # 강화는 0~10, 대전 종류는 ai/pvp, 결과는 win/lose/draw만 허용합니다.
    assert "check (enhance_level between 0 and 10)" in sql
    for kind in ("'ai'", "'pvp'"):
        assert kind in sql
    for result in ("'win'", "'lose'", "'draw'"):
        assert f"result in ({result}" in sql or f", {result}" in sql


def test_phase5_creates_leaderboard_view() -> None:
    sql = normalized("supabase_phase5.sql")
    assert "create or replace view public.arena_leaderboard" in sql
    assert "rank() over (order by c.rating desc, c.wins desc)" in sql
    for column in ("rating", "wins", "losses", "draws", "win_rate"):
        assert column in sql, column


def test_phase5_is_idempotent_and_non_destructive() -> None:
    sql = normalized("supabase_phase5.sql")
    create_tables = re.findall(r"create table (if not exists )?public\.", sql)
    assert create_tables and all(flag for flag in create_tables)
    create_indexes = re.findall(
        r"create (?:unique )?index (if not exists )?[\w.]+ on public\.", sql
    )
    assert create_indexes and all(flag for flag in create_indexes)
    for forbidden in ("drop table", "truncate", "delete from", "drop column"):
        assert forbidden not in sql, forbidden


def test_phase5_protects_new_objects() -> None:
    sql = normalized("supabase_phase5.sql")
    for table in ("arena_characters", "arena_inventory", "arena_battles"):
        assert f"alter table public.{table} enable row level security" in sql, table
        assert f"revoke all on public.{table} from anon, authenticated" in sql, table
    assert "revoke all on public.arena_leaderboard from anon, authenticated" in sql
    assert "to service_role" in sql


def test_phase5_mentions_chip_only_policy() -> None:
    sql = normalized("supabase_phase5.sql")
    assert "게임 칩" in sql
    assert "리워드 포인트" in sql
    # 이 SQL은 포인트 원장을 건드리지 않습니다.
    assert "point_ledger" not in sql
