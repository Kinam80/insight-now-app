#!/usr/bin/env python3
"""포인트 원장 감사 CLI — 일일 출석 대조와 보류/차단 점검.

사용 예 (Render/로컬에서 SUPABASE_URL·SUPABASE_SECRET_KEY가 설정된 상태):

    python scripts/audit_point_ledger.py                     # 최근 7일 출석 대조
    python scripts/audit_point_ledger.py --date 2026-12-02   # 특정 날짜만
    python scripts/audit_point_ledger.py --list-flagged      # 지급 보류 항목
    python scripts/audit_point_ledger.py --list-accounts --status blocked
    python scripts/audit_point_ledger.py --approve 1234      # 보류 항목 승인
    python scripts/audit_point_ledger.py --reject 1235       # 보류 항목 취소
    python scripts/audit_point_ledger.py --unblock user:ab12...  # 차단 해제
    python scripts/audit_point_ledger.py --json              # 기계 판독용

종료 코드
  0  대조 이상 없음
  1  출석 수/포인트 불일치 발견(--strict면 보류 항목도 실패로 처리)
  2  실행 오류(환경변수·인자 등)

원장이 아직 없는(legacy) 환경에서도 실행되며, 이때는 chat_messages 보상 행을
기준으로 대조하고 계정 상태는 프로세스 메모리에서만 다룹니다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date as date_type
from typing import Any

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="insight-now 포인트 원장 감사/모니터링")
    parser.add_argument("--days", type=int, default=7, help="최근 N일 대조(기본 7, 최대 90)")
    parser.add_argument("--date", dest="day", help="특정 날짜(YYYY-MM-DD, KST)만 대조")
    parser.add_argument("--list-flagged", action="store_true", help="보류(flagged) 항목 목록")
    parser.add_argument("--list-accounts", action="store_true", help="검토/차단 계정 목록")
    parser.add_argument("--status", choices=["active", "flagged", "blocked"], help="계정 목록 필터")
    parser.add_argument("--approve", type=str, metavar="ENTRY_ID", help="보류 항목 승인(posted)")
    parser.add_argument("--reject", type=str, metavar="ENTRY_ID", help="보류 항목 취소(reversed)")
    parser.add_argument("--block", type=str, metavar="ACCOUNT_KEY", help="계정 차단(blocked)")
    parser.add_argument("--unblock", type=str, metavar="ACCOUNT_KEY", help="계정 차단 해제(active)")
    parser.add_argument("--flag", type=str, metavar="ACCOUNT_KEY", help="계정 검토 표시(flagged)")
    parser.add_argument("--reason", type=str, default=None, help="상태 변경/검토 사유")
    parser.add_argument("--actor", type=str, default="audit-cli", help="검토자 표시(기본 audit-cli)")
    parser.add_argument("--limit", type=int, default=50, help="목록 최대 건수(기본 50)")
    parser.add_argument("--json", action="store_true", help="JSON으로 출력")
    parser.add_argument("--strict", action="store_true", help="보류 항목도 있으면 종료 코드 1")
    return parser.parse_args(argv)


def _print_report(report: dict[str, Any]) -> None:
    print(
        f"[포인트 원장 감사] 모드={report.get('mode')} "
        f"규칙적용={report.get('enforcement')} 기준일={report.get('generated_at')}"
    )
    print(f"{'날짜(KST)':<12} {'출석':>4} {'인원':>4} {'지급P':>7} {'기대P':>7} {'보류':>4}  판정")
    for row in report.get("daily", []):
        verdict = "불일치" if row["mismatch"] else "정상"
        print(
            f"{row['date']:<12} {row['attendance_count']:>4} {row['distinct_accounts']:>4} "
            f"{row['points_recorded']:>7} {row['expected_points']:>7} {row['flagged_entries']:>4}  {verdict}"
        )
        for problem in row.get("problems", []):
            print(f"    - {problem}")
    print(
        f"요약: 불일치 {report.get('mismatch_days', 0)}일 / "
        f"보류 항목 {report.get('flagged_entries', 0)}건 / "
        f"검토 계정 {report.get('flagged_accounts', 0)}개 / "
        f"차단 계정 {report.get('blocked_accounts', 0)}개"
    )


def _print_flagged(rows: list[dict[str, Any]]) -> None:
    if not rows:
        print("보류(flagged) 항목이 없습니다.")
        return
    print(f"보류(flagged) 항목 {len(rows)}건")
    for row in rows:
        print(
            f"  #{row.get('entry_id')} {str(row.get('created_at') or '')[:19]} "
            f"{row.get('nickname') or row.get('account_key')} {row.get('action')} "
            f"{row.get('delta'):+}P 사유={row.get('reason')}"
        )


def _print_accounts(rows: list[dict[str, Any]]) -> None:
    if not rows:
        print("검토/차단 계정이 없습니다.")
        return
    print(f"계정 상태 {len(rows)}건")
    for row in rows:
        print(
            f"  {row.get('status'):<8} {row.get('account_key')} "
            f"flag={row.get('flag_count') or 0} 사유={row.get('reason')}"
        )


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    try:
        from app.services import ledger_audit, points
    except Exception as exc:  # noqa: BLE001 - 환경변수 누락 등
        print(f"앱 모듈을 불러오지 못했습니다: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    result: dict[str, Any] = {"ok": True}

    try:
        if args.approve or args.reject:
            entry_id = args.approve or args.reject
            decision = "approve" if args.approve else "reject"
            reviewed = ledger_audit.review_entry(entry_id, decision, actor=args.actor)
            result["reviewed"] = reviewed
            if not args.json:
                print(
                    f"검토 완료: #{reviewed['entry_id']} → {reviewed['entry_status']} "
                    f"(계정 {reviewed['account_key']}, 잔액 {reviewed['balance']}P)"
                )

        status_change = None
        for key, status in (
            (args.block, points.ACCOUNT_BLOCKED),
            (args.unblock, points.ACCOUNT_ACTIVE),
            (args.flag, points.ACCOUNT_FLAGGED),
        ):
            if key:
                status_change = ledger_audit.set_account_status(
                    key, status, args.reason, actor=args.actor
                )
                result["account"] = status_change
                if not args.json:
                    print(
                        f"계정 상태 변경: {status_change['account_key']} → "
                        f"{status_change['status']} (사유 {status_change.get('reason')})"
                    )

        target_day: date_type | None = None
        if args.day:
            try:
                target_day = date_type.fromisoformat(args.day)
            except ValueError:
                print("--date는 YYYY-MM-DD 형식이어야 합니다.", file=sys.stderr)
                return 2

        report = ledger_audit.audit_report(
            days=1 if target_day else args.days,
            end_day=target_day,
        )
        result["report"] = report

        if args.list_flagged or args.strict:
            result["flagged"] = ledger_audit.flagged_entries(args.limit)
        if args.list_accounts or args.strict:
            result["accounts"] = ledger_audit.account_statuses(args.status)

        result["ok"] = bool(report.get("ok"))
        did_action = bool(args.approve or args.reject or args.block or args.unblock or args.flag)
        if did_action:
            # 검토/차단 명령은 그 자체가 성공했으면 종료 코드 0입니다.
            result["ok"] = True
        if args.strict and not did_action and (result.get("flagged") or result.get("accounts")):
            result["ok"] = False

        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
            return 0 if result["ok"] else 1

        if not (args.approve or args.reject or args.block or args.unblock or args.flag):
            _print_report(report)
        if "flagged" in result:
            _print_flagged(result["flagged"])
        if "accounts" in result:
            _print_accounts(result["accounts"])

        return 0 if result["ok"] else 1
    except ledger_audit.ReviewError as exc:
        print(f"검토 실패: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"실행 오류: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
