"""9단계 SQL(정부 보고서 중복 키·주석·포인트) 정적 검증 — 문법 + 안전성.

pglast가 설치되지 않은 환경에서는 자동으로 skip됩니다.
`supabase_phase9_gov_reports.sql`은 **추가형**이어야 합니다:
기존 행을 지우거나 바꾸지 않고, 여러 번 실행해도 같은 결과여야 합니다.
"""

from __future__ import annotations

import os
import re

import pytest

pglast = pytest.importorskip("pglast")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SQL_FILE = "supabase_phase9_gov_reports.sql"


def read() -> str:
    with open(os.path.join(ROOT, SQL_FILE), encoding="utf-8") as handle:
        return handle.read()


def normalized() -> str:
    text = re.sub(r"--[^\n]*", " ", read())
    return re.sub(r"\s+", " ", text.lower())


def test_phase9_sql_parses() -> None:
    statements = pglast.parse_sql(read())
    assert len(statements) >= 4


def test_phase9_adds_columns_idempotently() -> None:
    sql = normalized()
    for column in (
        "report_key text",
        "annotation text",
        "point_cost integer",
        "published_date text",
        "source_url text",
    ):
        assert f"add column if not exists {column}" in sql
    assert "comment on column public.gov_stats.report_key" in sql


def test_phase9_prevents_duplicate_issues_in_db() -> None:
    sql = normalized()
    assert "create unique index if not exists gov_stats_report_key_idx" in sql
    assert "where report_key is not null" in sql


def test_phase9_is_additive_and_never_destroys_past_reports() -> None:
    sql = normalized()
    for forbidden in ("drop table", "drop column", "truncate", "delete from", "update public.gov_stats"):
        assert forbidden not in sql, f"과거 데이터를 건드리는 구문: {forbidden}"


def test_phase9_indexes_listing_and_unlock_lookup() -> None:
    sql = normalized()
    assert "create index if not exists gov_stats_created_at_idx" in sql
    assert "create index if not exists point_ledger_gov_unlock_idx" in sql
    assert "(account_key, action, dedupe_key)" in sql
