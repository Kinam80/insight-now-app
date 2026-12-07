"""8단계 SQL 마이그레이션 정적 검증 — 문법(pglast) + 멱등성/보안 규칙.

pglast가 설치되지 않은 환경에서는 자동으로 skip됩니다.
"""

from __future__ import annotations

import os
import re

import pytest

pglast = pytest.importorskip("pglast")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FILE = "supabase_phase8_rpg_loot.sql"


def read(name: str = FILE) -> str:
    with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
        return handle.read()


def normalized(name: str = FILE) -> str:
    text = re.sub(r"--[^\n]*", " ", read(name))
    return re.sub(r"\s+", " ", text.lower())


def test_phase8_sql_parses() -> None:
    statements = pglast.parse_sql(read())
    assert len(statements) >= 8


def test_phase8_adds_loot_column_idempotently() -> None:
    sql = normalized()
    assert "alter table public.arena_battles add column if not exists loot jsonb" in sql
    assert "comment on column public.arena_battles.loot" in sql


def test_phase8_creates_supply_and_loot_views() -> None:
    sql = normalized()
    assert "create or replace view public.arena_item_supply" in sql
    assert "create or replace view public.arena_boss_drops" in sql
    assert "create or replace view public.arena_loot_events" in sql
    assert "arena_boss_drop" in sql
    assert "arena_enhance_break" in sql
    assert "arena_pvp_loot" in sql
    assert "from public.arena_inventory i" in sql


def test_phase8_is_idempotent_and_non_destructive() -> None:
    sql = normalized()
    assert "drop table" not in sql
    assert "truncate" not in sql
    assert "delete from" not in sql
    assert "drop column" not in sql


def test_phase8_protects_new_views() -> None:
    sql = normalized()
    for view in ("arena_item_supply", "arena_boss_drops", "arena_loot_events"):
        assert f"revoke all on public.{view} from anon, authenticated" in sql, view
        assert f"grant select on public.{view} to service_role" in sql, view


def test_phase8_does_not_touch_reward_points() -> None:
    sql = normalized()
    assert "insert into public.point" not in sql
    assert "update public.point" not in sql
    assert "point_ledger" not in sql
