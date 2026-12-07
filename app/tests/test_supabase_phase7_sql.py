"""7단계 SQL 마이그레이션 정적 검증 — 문법(pglast) + 멱등성/보안 규칙.

pglast가 설치되지 않은 환경에서는 자동으로 skip됩니다.
"""

from __future__ import annotations

import os
import re

import pytest

pglast = pytest.importorskip("pglast")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FILE = "supabase_phase7_stages.sql"


def read(name: str = FILE) -> str:
    with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
        return handle.read()


def normalized(name: str = FILE) -> str:
    text = re.sub(r"--[^\n]*", " ", read(name))
    return re.sub(r"\s+", " ", text.lower())


def test_phase7_sql_parses() -> None:
    statements = pglast.parse_sql(read())
    assert len(statements) >= 8


def test_phase7_allows_stage_battles() -> None:
    sql = normalized()
    assert "drop constraint if exists arena_battles_kind_check" in sql
    assert "check (kind in ('ai', 'pvp', 'stage'))" in sql
    for column in ("stage integer", "is_boss boolean", "zone text"):
        assert column in sql, column


def test_phase7_creates_progress_and_double_views() -> None:
    sql = normalized()
    assert "create or replace view public.arena_stage_progress" in sql
    assert "arena_stage_clear" in sql
    assert "arena_stage_double" in sql
    assert "max((l.metadata ->> 'stage')::integer)" in sql


def test_phase7_is_idempotent_and_non_destructive() -> None:
    sql = normalized()
    alters = re.findall(r"alter table public\.arena_battles add column (if not exists )?", sql)
    assert alters and all(flag for flag in alters)
    indexes = re.findall(r"create (?:unique )?index (if not exists )?[\w.]+ on public\.", sql)
    assert indexes and all(flag for flag in indexes)
    for forbidden in ("drop table", "truncate", "delete from", "drop column"):
        assert forbidden not in sql, forbidden


def test_phase7_protects_new_views() -> None:
    sql = normalized()
    for view in ("arena_stage_progress", "arena_stage_doubles"):
        assert f"revoke all on public.{view} from anon, authenticated" in sql, view
    assert "grant select on public.arena_stage_progress to service_role" in sql


def test_phase7_does_not_touch_reward_points() -> None:
    sql = normalized()
    # 포인트 원장·잔액은 건드리지 않습니다(게임 칩 전용 콘텐츠).
    assert "point_ledger" not in sql
    assert "insert into public.point" not in sql
    assert "update public.point" not in sql
