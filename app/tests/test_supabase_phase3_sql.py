"""3단계 SQL 마이그레이션 정적 검증 — 문법(pglast) + 멱등성/보안 규칙.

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


def test_phase3_sql_parses() -> None:
    statements = pglast.parse_sql(read("supabase_phase3.sql"))
    assert len(statements) >= 15


def test_phase3_adds_voucher_columns_idempotently() -> None:
    sql = normalized("supabase_phase3.sql")
    for column, kind in (
        ("voucher_code", "text"),
        ("admin_note", "text"),
        ("fulfilled_at", "timestamptz"),
        ("cancelled_at", "timestamptz"),
        ("refunded_points", "integer"),
    ):
        assert (
            f"add column if not exists {column}" in sql
        ), column
        assert kind in sql
    assert sql.count("alter table public.reward_redemptions add column if not exists") >= 5


def test_phase3_extends_status_constraint() -> None:
    sql = normalized("supabase_phase3.sql")
    assert "drop constraint if exists reward_redemptions_status_check" in sql
    assert "add constraint reward_redemptions_status_check" in sql
    for status in ("requested", "fulfilled", "cancelled", "rejected"):
        assert f"'{status}'" in sql, status


def test_phase3_creates_weekly_award_table_and_view() -> None:
    sql = normalized("supabase_phase3.sql")
    assert "create table if not exists public.weekly_leaderboard_awards" in sql
    assert "week_key text primary key" in sql
    assert "create or replace view public.chip_weekly_standings" in sql
    for action in ("slot_spin", "dropball", "runner", "blackjack", "highlow"):
        assert f"'{action}'" in sql, action
    assert "date_trunc('week', l.created_at at time zone 'asia/seoul')" in sql


def test_phase3_is_idempotent_and_non_destructive() -> None:
    sql = normalized("supabase_phase3.sql")
    create_tables = re.findall(r"create table (if not exists )?public\.", sql)
    assert create_tables and all(flag for flag in create_tables)
    create_indexes = re.findall(
        r"create (?:unique )?index (if not exists )?[\w.]+ on public\.", sql
    )
    assert create_indexes and all(flag for flag in create_indexes)
    for forbidden in ("drop table", "truncate", "delete from", "drop column"):
        assert forbidden not in sql, forbidden


def test_phase3_protects_new_objects() -> None:
    sql = normalized("supabase_phase3.sql")
    assert (
        "alter table public.weekly_leaderboard_awards enable row level security" in sql
    )
    assert (
        "revoke all on public.weekly_leaderboard_awards from anon, authenticated" in sql
    )
    assert "revoke all on public.chip_weekly_standings from anon, authenticated" in sql
    assert "to service_role" in sql


def test_phase3_keeps_phase2_sql_valid() -> None:
    statements = pglast.parse_sql(read("supabase_phase2.sql"))
    assert len(statements) >= 20
