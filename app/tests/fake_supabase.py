"""테스트용 인메모리 Supabase 대역.

실제 Supabase 없이 커뮤니티 저장소(chat_messages), 포인트 원장(point_ledger),
회원 테이블(users), RPC(point_ledger_append / point_leaderboard)를 흉내 냅니다.
"""

from __future__ import annotations

import itertools
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any


class FakeResponse(SimpleNamespace):
    def __init__(self, data: list[dict[str, Any]] | None = None) -> None:
        super().__init__(data=data or [], count=len(data or []))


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
        if op == "gte":
            if current is None or str(current) < str(value):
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
        self.order_by: tuple[str, bool] | None = None
        self.limit_value: int | None = None

    # --- builder ---
    def select(self, columns: str = "*") -> "FakeQuery":
        self.columns = columns
        return self

    def insert(self, payload: dict[str, Any]) -> "FakeQuery":
        self.insert_payload = payload
        return self

    def update(self, payload: dict[str, Any]) -> "FakeQuery":
        self.update_payload = payload
        return self

    def eq(self, column: str, value: Any) -> "FakeQuery":
        self.filters.append(("eq", column, value))
        return self

    def gte(self, column: str, value: Any) -> "FakeQuery":
        self.filters.append(("gte", column, value))
        return self

    def order(self, column: str, desc: bool = False) -> "FakeQuery":
        self.order_by = (column, desc)
        return self

    def limit(self, value: int) -> "FakeQuery":
        self.limit_value = value
        return self

    def execute(self) -> FakeResponse:
        db = self.db
        if self.table not in db.tables:
            if self.table == "point_balances" and db.ledger_present:
                selected = [row for row in db.balances() if _matches(row, self.filters)][
                    : self.limit_value
                ]
                return FakeResponse(selected)
            raise _MissingTableError(self.table)

        rows = db.tables[self.table]

        if self.insert_payload is not None:
            payload = dict(self.insert_payload)
            payload.setdefault("id", db.next_id(self.table))
            payload.setdefault("created_at", datetime.now(timezone.utc).isoformat())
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
            return FakeResponse([dict(payload)])

        if self.update_payload is not None:
            updated = []
            for row in rows:
                if _matches(row, self.filters):
                    row.update(self.update_payload)
                    updated.append(dict(row))
            return FakeResponse(updated)

        selected = [dict(row) for row in rows if _matches(row, self.filters)]
        if self.order_by:
            column, desc = self.order_by
            selected.sort(key=lambda item: str(item.get(column) or ""), reverse=desc)
        if self.limit_value is not None:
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
        }
        self.ledger_present = True
        self.rpc_enabled = True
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
        return FakeQuery(self, name)

    def rpc(self, name: str, params: dict[str, Any] | None = None) -> FakeRpc:
        return FakeRpc(self, name, params or {})

    def reset(self) -> None:
        for rows in self.tables.values():
            rows.clear()
        self._ids.clear()
        self.supabase_users.clear()
        self.ledger_present = True
        self.rpc_enabled = True

    def clear_points(self) -> None:
        self.tables["chat_messages"].clear()
        self.tables["point_ledger"].clear()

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
        for row in self.tables["point_ledger"]:
            key = str(row.get("account_key"))
            totals[key] = totals.get(key, 0) + int(row.get("delta") or 0)
            if row.get("nickname"):
                nicknames[key] = str(row["nickname"])
        result = [
            {
                "account_key": key,
                "balance": value,
                "entries": len([r for r in self.tables["point_ledger"] if r.get("account_key") == key]),
                "nickname": nicknames.get(key),
            }
            for key, value in totals.items()
        ]
        result.sort(key=lambda item: item["balance"], reverse=True)
        return result

    def append_ledger(self, params: dict[str, Any]) -> dict[str, Any]:
        account_key = params["p_account_key"]
        delta = int(params.get("p_delta") or 0)
        current = sum(int(row.get("delta") or 0) for row in self.tables["point_ledger"] if row.get("account_key") == account_key)
        min_balance = params.get("p_min_balance")
        if min_balance is not None and current + delta < int(min_balance):
            raise Exception({"code": "P0001", "message": "INSUFFICIENT_POINTS"})
        dedupe_key = params.get("p_dedupe_key")
        if dedupe_key and any(row.get("dedupe_key") == dedupe_key for row in self.tables["point_ledger"]):
            return {"balance": current, "entry_id": None, "applied": False}
        row = {
            "id": self.next_id("point_ledger"),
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
        self.tables["point_ledger"].append(row)
        return {"balance": current + delta, "entry_id": row["id"], "applied": True}
