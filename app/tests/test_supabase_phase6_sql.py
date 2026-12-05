"""6단계 SQL(일일 브리핑 포인트 유료 열람) 정적 검증 — 문법 + 멱등성.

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


def test_phase6_sql_parses() -> None:
    statements = pglast.parse_sql(read("supabase_phase6_briefing_points.sql"))
    assert len(statements) >= 3


def test_phase6_adds_point_cost_idempotently() -> None:
    sql = normalized("supabase_phase6_briefing_points.sql")
    assert "add column if not exists point_cost integer" in sql
    assert "comment on column public.analysis_posts.point_cost" in sql


def test_phase6_converts_existing_free_briefings() -> None:
    sql = normalized("supabase_phase6_briefing_points.sql")
    assert "update public.analysis_posts" in sql
    # enum post_access에는 'points'가 없어 저장값은 paid_single을 씁니다.
    assert "set access_type = 'paid_single'" in sql
    assert "where category = '레포트'" in sql
    assert "access_type = 'free'" in sql


def test_phase6_indexes_unlock_lookup() -> None:
    sql = normalized("supabase_phase6_briefing_points.sql")
    assert "create index if not exists point_ledger_post_unlock_idx" in sql
    assert "(account_key, action, dedupe_key)" in sql
