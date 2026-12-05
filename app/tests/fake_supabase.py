"""테스트용 인메모리 Supabase 대역.

실제 Supabase 없이 커뮤니티 저장소(chat_messages), 포인트 원장(point_ledger),
회원 테이블(users), RPC(point_ledger_append / point_leaderboard)를 흉내 냅니다.
"""

from __future__ import annotations

import itertools
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

KST = timezone(timedelta(hours=9))


def _parse(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


class FakeResponse(SimpleNamespace):
    def __init__(
        self, data: list[dict[str, Any]] | None = None, count: int | None = None
    ) -> None:
        super().__init__(data=data or [], count=len(data or []) if count is None else count)


class _MissingTableError(Exception):
    def __init__(self, table: str) -> None:
        super().__init__(
            {
                "code": "PGRST205",
                "message": f"Could not find the table 'public.{table}' in the schema cache",
            }
        )


def _matches(row: dict[str, Any], filters: list[tuple[str, str, Any]]) -> bool:
    for op, column, value in filters:
        current = row.get(column)
        if op == "eq" and current != value:
            return False
        if op == "in" and current not in value:
            return False
        if op == "ilike":
            pattern = str(value)
            text = "" if current is None else str(current)
            if pattern.endswith("%"):
                if not text.lower().startswith(pattern[:-1].lower()):
                    return False
            elif text.lower() != pattern.lower():
                return False
        if op == "not_ilike":
            pattern = str(value)
            text = "" if current is None else str(current)
            if pattern.endswith("%"):
                if text.lower().startswith(pattern[:-1].lower()):
                    return False
            elif text.lower() == pattern.lower():
                return False
        if op == "neq" and current == value:
            return False
        if op == "gte":
            if current is None or str(current) < str(value):
                return False
        if op == "lt":
            current_time, value_time = _parse(current), _parse(value)
            if current_time is not None and value_time is not None:
                if not current_time < value_time:
                    return False
            elif current is None or str(current) >= str(value):
                return False
    return True


class FakeQuery:
    def __init__(self, db: "FakeSupabase", table: str) -> None:
        self.db = db
        self.table = table
        self.filters: list[tuple[str, str, Any]] = []
        self.columns: str | None = None
        self.insert_payload: dict[str, Any] | None = None
        self.update_payload: dict[str, Any] | None = None
        self.order_by: list[tuple[str, bool, bool | None]] = []
        self.limit_value: int | None = None
        self.range_values: tuple[int, int] | None = None
        self.delete_mode = False
        self.delete_returning = "representation"
        self._negate_next_filter = False

    # --- builder ---
    @property
    def not_(self) -> "FakeQuery":
        """PostgREST의 `not` 연산자(예: `.not_.ilike(...)`)."""
        self._negate_next_filter = True
        return self

    def select(self, columns: str = "*") -> "FakeQuery":
        self.columns = columns
        return self

    def insert(self, payload: dict[str, Any]) -> "FakeQuery":
        self.insert_payload = payload
        return self

    def update(self, payload: dict[str, Any]) -> "FakeQuery":
        self.update_payload = payload
        return self

    def delete(
        self, *, count: str | None = None, returning: str = "representation"
    ) -> "FakeQuery":
        self.delete_mode = True
        self.delete_returning = returning
        return self

    def eq(self, column: str, value: Any) -> "FakeQuery":
        op = "neq" if self._negate_next_filter else "eq"
        self._negate_next_filter = False
        self.filters.append((op, column, value))
        return self

    def in_(self, column: str, values: list[Any]) -> "FakeQuery":
        self.filters.append(("in", column, list(values)))
        return self

    def ilike(self, column: str, pattern: str) -> "FakeQuery":
        op = "not_ilike" if self._negate_next_filter else "ilike"
        self._negate_next_filter = False
        self.filters.append((op, column, pattern))
        return self

    def gte(self, column: str, value: Any) -> "FakeQuery":
        self.filters.append(("gte", column, value))
        return self

    def lt(self, column: str, value: Any) -> "FakeQuery":
        self.filters.append(("lt", column, value))
        return self

    def order(
        self, column: str, desc: bool = False, nullsfirst: bool | None = None
    ) -> "FakeQuery":
        """PostgREST처럼 여러 컬럼 정렬을 순서대로 쌓습니다(뒤 호출이 뒤 기준)."""
        self.order_by.append((column, desc, nullsfirst))
        return self

    def limit(self, value: int) -> "FakeQuery":
        self.limit_value = value
        return self

    def range(self, start: int, end: int) -> "FakeQuery":
        """PostgREST의 range(양끝 포함) 페이지네이션을 흉내 냅니다."""
        self.range_values = (start, end)
        self.limit_value = end - start + 1
        return self

    def execute(self) -> FakeResponse:
        db = self.db
        if self.table not in db.tables:
            if self.table == "point_balances" and db.ledger_present:
                selected = [row for row in db.balances() if _matches(row, self.filters)][
                    : self.limit_value
                ]
                return FakeResponse(selected)
            if self.table == "chip_balances" and db.chips_present:
                selected = [row for row in db.chip_balances() if _matches(row, self.filters)][
                    : self.limit_value
                ]
                return FakeResponse(selected)
            raise _MissingTableError(self.table)

        rows = db.tables[self.table]

        if (
            self.table == "point_ledger"
            and not db.ledger_status_column
            and self.columns
            and "status" in [part.strip() for part in self.columns.split(",")]
        ):
            raise Exception(
                {
                    "code": "PGRST204",
                    "message": "Could not find the 'status' column of 'point_ledger' in the schema cache",
                }
            )

        if self.table == "reward_redemptions" and not db.redemption_voucher_column:
            touched = (
                (self.columns and "voucher_code" in self.columns)
                or (self.insert_payload and "voucher_code" in self.insert_payload)
                or (self.update_payload and "voucher_code" in self.update_payload)
                or (self.update_payload and "refunded_points" in self.update_payload)
            )
            if touched:
                raise Exception(
                    {
                        "code": "PGRST204",
                        "message": "Could not find the 'voucher_code' column of "
                        "'reward_redemptions' in the schema cache",
                    }
                )

        if self.table == "analysis_posts" and not db.post_point_cost_column:
            # point_cost 컬럼 미적용 DB(운영 초기 상태)를 흉내냅니다.
            touched = (
                (self.columns and "point_cost" in self.columns)
                or (self.insert_payload is not None
                    and "point_cost" in self.insert_payload)
                or (self.update_payload is not None
                    and "point_cost" in self.update_payload)
            )
            if touched:
                raise Exception(
                    {
                        "code": "PGRST204",
                        "message": "Could not find the 'point_cost' column of "
                        "'analysis_posts' in the schema cache",
                    }
                )

        if self.delete_mode:
            removed = [dict(row) for row in rows if _matches(row, self.filters)]
            rows[:] = [row for row in rows if not _matches(row, self.filters)]
            keep_body = self.delete_returning != "minimal"
            return FakeResponse(removed if keep_body else [], count=len(removed))

        if self.insert_payload is not None:
            # 한 번에 여러 행을 넣는 일괄 insert도 지원합니다.
            payloads = (
                list(self.insert_payload)
                if isinstance(self.insert_payload, list)
                else [self.insert_payload]
            )
            inserted_rows: list[dict[str, Any]] = []
            for raw in payloads:
                payload = dict(raw)
                payload.setdefault("id", db.next_id(self.table))
                payload.setdefault("created_at", datetime.now(timezone.utc).isoformat())
                if self.table == "point_ledger":
                    payload.setdefault("status", "posted")
                if self.table == "point_ledger" and payload.get("dedupe_key"):
                    for existing in rows:
                        if existing.get("dedupe_key") == payload["dedupe_key"]:
                            raise Exception(
                                {
                                    "code": "23505",
                                    "message": "duplicate key value violates unique constraint "
                                    "\"point_ledger_dedupe_key_idx\"",
                                }
                            )
                rows.append(payload)
                inserted_rows.append(dict(payload))
            return FakeResponse(inserted_rows)

        if self.update_payload is not None:
            updated = []
            for row in rows:
                if _matches(row, self.filters):
                    row.update(self.update_payload)
                    updated.append(dict(row))
            return FakeResponse(updated)

        selected = [dict(row) for row in rows if _matches(row, self.filters)]
        # 나중에 지정한 컬럼부터 차례로 정렬합니다(파이썬 정렬은 안정 정렬).
        # PostgreSQL 기본값은 DESC에서 NULL 먼저이므로 `nullsfirst`도 그대로 흉내 냅니다.
        for column, desc, nullsfirst in reversed(self.order_by):
            if nullsfirst is None:
                nullsfirst = desc
            present = [item for item in selected if item.get(column) is not None]
            missing = [item for item in selected if item.get(column) is None]
            present.sort(key=lambda item: str(item.get(column) or ""), reverse=desc)
            selected = (missing + present) if nullsfirst else (present + missing)
        if self.limit_value is not None:
            if self.range_values is not None:
                start, end = self.range_values
                selected = selected[start : end + 1]
            else:
                selected = selected[: self.limit_value]
        if self.columns and self.columns != "*":
            keep = [part.strip() for part in self.columns.split(",")]
            selected = [{key: row.get(key) for key in keep} for row in selected]
        return FakeResponse(selected)


class FakeRpc:
    def __init__(self, db: "FakeSupabase", name: str, params: dict[str, Any]) -> None:
        self.db = db
        self.name = name
        self.params = params

    def execute(self) -> FakeResponse:
        if not self.db.rpc_enabled:
            raise Exception(
                {
                    "code": "PGRST202",
                    "message": "Could not find the function public.point_ledger_append",
                }
            )
        if self.name == "point_ledger_append":
            return FakeResponse([self.db.append_ledger(self.params)])
        if self.name == "chip_ledger_append":
            return FakeResponse([self.db.append_chip_ledger(self.params)])
        if self.name == "point_leaderboard":
            limit = int(self.params.get("p_limit") or 20)
            return FakeResponse(
                [
                    {
                        "account_key": row["account_key"],
                        "nickname": row["nickname"],
                        "points": row["balance"],
                    }
                    for row in self.db.balances()[:limit]
                ]
            )
        raise Exception({"code": "PGRST202", "message": f"unknown function {self.name}"})


class FakeAuth:
    def __init__(self, db: "FakeSupabase") -> None:
        self.db = db

    def get_user(self, token: str):  # noqa: ANN201
        user = self.db.supabase_users.get(token)
        if user is None:
            raise Exception("invalid token")
        return user


class FakeSupabase:
    """필요한 테이블을 담은 최소 구현. `ledger_present=False`로 폴백을 검증합니다."""

    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {
            "chat_messages": [],
            "users": [],
            "point_ledger": [],
            "user_point_status": [],
            "chip_ledger": [],
            "user_honor_items": [],
            "reward_redemptions": [],
            "weekly_leaderboard_awards": [],
            "arena_characters": [],
            "arena_inventory": [],
            "arena_battles": [],
            "ai_news": [],
            "analysis_posts": [],
            "post_purchases": [],
        }
        self.ledger_present = True
        self.ledger_status_column = True
        self.status_table_present = True
        self.chips_present = True
        self.honor_present = True
        self.redemptions_present = True
        self.redemption_voucher_column = True
        self.awards_present = True
        self.arena_present = True
        self.rpc_enabled = True
        # 일일 브리핑 포인트 열람: point_cost 컬럼 미적용 DB를 검증하기 위한 스위치
        self.post_point_cost_column = True
        self._ids: dict[str, itertools.count] = {}
        self.supabase_users: dict[str, Any] = {}
        self.auth = FakeAuth(self)

    # --- helpers ---
    def next_id(self, table: str) -> int:
        counter = self._ids.setdefault(table, itertools.count(1))
        return next(counter)

    def table(self, name: str) -> FakeQuery:
        if name == "point_ledger" and not self.ledger_present:
            raise _MissingTableError(name)
        if name == "user_point_status" and not self.status_table_present:
            raise _MissingTableError(name)
        if name == "chip_ledger" and not self.chips_present:
            raise _MissingTableError(name)
        if name == "user_honor_items" and not self.honor_present:
            raise _MissingTableError(name)
        if name == "reward_redemptions" and not self.redemptions_present:
            raise _MissingTableError(name)
        if name == "weekly_leaderboard_awards" and not self.awards_present:
            raise _MissingTableError(name)
        if name in ("arena_characters", "arena_inventory", "arena_battles") and not self.arena_present:
            raise _MissingTableError(name)
        return FakeQuery(self, name)

    def rpc(self, name: str, params: dict[str, Any] | None = None) -> FakeRpc:
        return FakeRpc(self, name, params or {})

    def reset(self) -> None:
        for rows in self.tables.values():
            rows.clear()
        self._ids.clear()
        self.supabase_users.clear()
        self.ledger_present = True
        self.ledger_status_column = True
        self.status_table_present = True
        self.chips_present = True
        self.honor_present = True
        self.redemptions_present = True
        self.redemption_voucher_column = True
        self.awards_present = True
        self.arena_present = True
        self.rpc_enabled = True
        self.post_point_cost_column = True

    def clear_points(self) -> None:
        self.tables["chat_messages"].clear()
        self.tables["point_ledger"].clear()
        self.tables["user_point_status"].clear()
        self.tables["chip_ledger"].clear()
        self.tables["user_honor_items"].clear()
        self.tables["reward_redemptions"].clear()
        self.tables["weekly_leaderboard_awards"].clear()
        self.tables["arena_characters"].clear()
        self.tables["arena_inventory"].clear()
        self.tables["arena_battles"].clear()

    def add_user(self, user_id: str, email: str, nickname: str, role: str = "free") -> None:
        self.tables["users"].append(
            {
                "id": user_id,
                "email": email,
                "nickname": nickname,
                "role": role,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        )

    def ledger_rows(self, account_key: str | None = None) -> list[dict[str, Any]]:
        rows = self.tables["point_ledger"]
        if account_key is None:
            return rows
        return [row for row in rows if row.get("account_key") == account_key]

    def balances(self) -> list[dict[str, Any]]:
        totals: dict[str, int] = {}
        nicknames: dict[str, str] = {}
        entries: dict[str, int] = {}
        for row in self.tables["point_ledger"]:
            if str(row.get("status") or "posted") != "posted":
                continue
            key = str(row.get("account_key"))
            totals[key] = totals.get(key, 0) + int(row.get("delta") or 0)
            entries[key] = entries.get(key, 0) + 1
            if row.get("nickname"):
                nicknames[key] = str(row["nickname"])
        result = [
            {
                "account_key": key,
                "balance": value,
                "entries": entries.get(key, 0),
                "nickname": nicknames.get(key),
            }
            for key, value in totals.items()
        ]
        result.sort(key=lambda item: item["balance"], reverse=True)
        return result

    # --- 계정 상태(user_point_status) ---
    def status_row(self, account_key: str) -> dict[str, Any] | None:
        if not self.status_table_present:
            return None
        for row in self.tables["user_point_status"]:
            if row.get("account_key") == account_key:
                return row
        return None

    def account_status_value(self, account_key: str) -> str:
        row = self.status_row(account_key)
        return str(row.get("status") or "active") if row else "active"

    def flag_account(self, account_key: str, reason: str | None, *, hard: bool = False) -> None:
        if not self.status_table_present:
            return
        now = datetime.now(timezone.utc).isoformat()
        row = self.status_row(account_key)
        if row is not None:
            row["flag_count"] = int(row.get("flag_count") or 0) + (0 if hard else 1)
            row["status"] = "blocked" if hard else ("blocked" if row.get("status") == "blocked" else "flagged")
            row["reason"] = reason or row.get("reason")
            row["updated_at"] = now
            return
        self.tables["user_point_status"].append(
            {
                "account_key": account_key,
                "status": "blocked" if hard else "flagged",
                "flag_count": 1,
                "reason": reason,
                "created_at": now,
                "updated_at": now,
            }
        )

    def _posted(self, account_key: str) -> list[dict[str, Any]]:
        return [
            row
            for row in self.tables["point_ledger"]
            if row.get("account_key") == account_key
            and str(row.get("status") or "posted") == "posted"
        ]

    def append_ledger(self, params: dict[str, Any]) -> dict[str, Any]:
        account_key = params["p_account_key"]
        delta = int(params.get("p_delta") or 0)
        action = params.get("p_action")
        payout = int(params.get("p_payout") or 0)
        now = datetime.now(timezone.utc)

        account_status = self.account_status_value(account_key)
        if bool(params.get("p_enforce_account_status", True)) and account_status == "blocked":
            raise Exception({"code": "P0001", "message": "ACCOUNT_BLOCKED"})

        current = sum(int(row.get("delta") or 0) for row in self._posted(account_key))
        min_balance = params.get("p_min_balance")
        if min_balance is not None and current + delta < int(min_balance):
            raise Exception({"code": "P0001", "message": "INSUFFICIENT_POINTS"})

        cooldown = params.get("p_cooldown_seconds")
        if cooldown and int(cooldown) > 0:
            latest: datetime | None = None
            for row in self.tables["point_ledger"]:
                if row.get("account_key") != account_key or row.get("action") != action:
                    continue
                if str(row.get("status") or "posted") == "reversed":
                    continue
                created = _parse(row.get("created_at"))
                if created is not None and (latest is None or created > latest):
                    latest = created
            if latest is not None and (now - latest).total_seconds() < int(cooldown):
                raise Exception({"code": "P0001", "message": "EVENT_COOLDOWN"})

        status_value = str(params.get("p_force_status") or "posted")
        status_reason: str | None = None
        if bool(params.get("p_enforce_limits", True)) and status_value == "posted" and delta > 0:
            hard = params.get("p_hard_award_limit")
            single = params.get("p_max_single_award")
            max_payout = params.get("p_max_payout")
            max_daily = params.get("p_max_daily_earn")
            if account_status == "flagged":
                status_value, status_reason = "flagged", "account_flagged"
            elif hard is not None and delta > int(hard):
                status_value, status_reason = "flagged", "hard_award_limit"
            elif single is not None and delta > int(single):
                status_value, status_reason = "flagged", "single_award_limit"
            elif max_payout is not None and payout > int(max_payout):
                status_value, status_reason = "flagged", "payout_limit"
            elif max_daily is not None:
                today = now.astimezone(KST).date()
                used = 0
                for row in self._posted(account_key):
                    if row.get("action") != action:
                        continue
                    created = _parse(row.get("created_at"))
                    if created is None or created.astimezone(KST).date() != today:
                        continue
                    used += max(0, int(row.get("delta") or 0))
                if used + delta > int(max_daily):
                    status_value, status_reason = "flagged", "daily_earn_limit"

        dedupe_key = params.get("p_dedupe_key")
        if dedupe_key and any(row.get("dedupe_key") == dedupe_key for row in self.tables["point_ledger"]):
            return {
                "balance": current,
                "entry_id": None,
                "applied": False,
                "entry_status": None,
                "status_reason": None,
            }

        row = {
            "id": self.next_id("point_ledger"),
            "account_key": account_key,
            "nickname": params.get("p_nickname"),
            "delta": delta,
            "action": action,
            "reason": params.get("p_reason"),
            "game": params.get("p_game"),
            "wager": params.get("p_wager"),
            "payout": params.get("p_payout"),
            "session_id": params.get("p_session_id"),
            "stage": params.get("p_stage"),
            "dedupe_key": dedupe_key,
            "metadata": params.get("p_metadata") or {},
            "status": status_value,
            "flag_reason": status_reason,
            "created_at": now.isoformat(),
        }
        self.tables["point_ledger"].append(row)

        if status_value == "flagged":
            hard_limit = params.get("p_hard_award_limit")
            hard_hit = hard_limit is not None and delta > int(hard_limit)
            self.flag_account(account_key, status_reason, hard=hard_hit)

        balance = sum(int(item.get("delta") or 0) for item in self._posted(account_key))
        return {
            "balance": balance,
            "entry_id": row["id"],
            "applied": True,
            "entry_status": status_value,
            "status_reason": status_reason,
        }

    # --- 게임 칩(chip_ledger) ---
    def chip_balances(self) -> list[dict[str, Any]]:
        totals: dict[str, int] = {}
        nicknames: dict[str, str] = {}
        entries: dict[str, int] = {}
        for row in self.tables["chip_ledger"]:
            key = str(row.get("account_key"))
            totals[key] = totals.get(key, 0) + int(row.get("delta") or 0)
            entries[key] = entries.get(key, 0) + 1
            if row.get("nickname"):
                nicknames[key] = str(row["nickname"])
        result = [
            {
                "account_key": key,
                "balance": value,
                "entries": entries.get(key, 0),
                "nickname": nicknames.get(key),
            }
            for key, value in totals.items()
        ]
        result.sort(key=lambda item: item["balance"], reverse=True)
        return result

    def chip_rows(self, account_key: str | None = None) -> list[dict[str, Any]]:
        rows = self.tables["chip_ledger"]
        if account_key is None:
            return rows
        return [row for row in rows if row.get("account_key") == account_key]

    def chip_balance_of(self, account_key: str) -> int:
        return sum(
            int(row.get("delta") or 0)
            for row in self.tables["chip_ledger"]
            if row.get("account_key") == account_key
        )

    def append_chip_ledger(self, params: dict[str, Any]) -> dict[str, Any]:
        account_key = params["p_account_key"]
        delta = int(params.get("p_delta") or 0)
        current = self.chip_balance_of(account_key)
        min_balance = params.get("p_min_balance")
        if min_balance is not None and current + delta < int(min_balance):
            raise Exception({"code": "P0001", "message": "INSUFFICIENT_CHIPS"})

        dedupe_key = params.get("p_dedupe_key")
        if dedupe_key and any(
            row.get("dedupe_key") == dedupe_key for row in self.tables["chip_ledger"]
        ):
            return {
                "balance": current,
                "entry_id": None,
                "applied": False,
            }

        row = {
            "id": self.next_id("chip_ledger"),
            "account_key": account_key,
            "nickname": params.get("p_nickname"),
            "delta": delta,
            "action": params.get("p_action"),
            "reason": params.get("p_reason"),
            "game": params.get("p_game"),
            "wager": params.get("p_wager"),
            "payout": params.get("p_payout"),
            "session_id": params.get("p_session_id"),
            "stage": params.get("p_stage"),
            "dedupe_key": dedupe_key,
            "metadata": params.get("p_metadata") or {},
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        self.tables["chip_ledger"].append(row)
        return {
            "balance": self.chip_balance_of(account_key),
            "entry_id": row["id"],
            "applied": True,
        }
