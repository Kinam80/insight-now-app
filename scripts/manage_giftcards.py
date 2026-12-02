#!/usr/bin/env python3
"""기프티콘 교환 요청을 명령줄에서 처리하는 관리자 도구.

준비
    export SUPABASE_URL=...
    export SUPABASE_SECRET_KEY=...      # service_role 키
    # 저장소 루트의 .env를 쓰면 자동으로 읽습니다.

사용 예
    python scripts/manage_giftcards.py --list
    python scripts/manage_giftcards.py --list --status pending
    python scripts/manage_giftcards.py --fulfill 3f2a9c... --code "1234-5678-9012-3456" --note "카톡 발송"
    python scripts/manage_giftcards.py --cancel 3f2a9c... --reason "재고 소진"

종료 코드
    0 성공 · 1 처리 실패 · 2 사용법 오류
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="manage_giftcards.py",
        description="리워드 포인트로 접수된 기프티콘 교환 요청을 조회·발송·취소합니다.",
    )
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--list", action="store_true", help="교환 요청 목록을 봅니다.")
    action.add_argument("--fulfill", metavar="REQUEST_ID", help="상품권 번호를 등록하고 발송 완료로 바꿉니다.")
    action.add_argument("--cancel", metavar="REQUEST_ID", help="요청을 취소하고 포인트를 환불합니다.")
    parser.add_argument(
        "--status",
        default="pending",
        choices=["pending", "requested", "fulfilled", "cancelled", "all"],
        help="--list 필터(기본 pending = 신청 중)",
    )
    parser.add_argument("--code", help="--fulfill 과 함께 쓰는 상품권 핀/바코드 번호")
    parser.add_argument("--note", default=None, help="--fulfill 메모(선택)")
    parser.add_argument("--reason", default=None, help="--cancel 취소 사유(필수)")
    parser.add_argument("--limit", type=int, default=50, help="--list 최대 건수(기본 50)")
    parser.add_argument("--json", action="store_true", help="JSON으로 출력합니다.")
    parser.add_argument("--actor", default="cli", help="처리자 표시(감사 로그)")
    return parser


def _print_items(payload: dict[str, Any]) -> None:
    items = payload.get("items") or []
    counts = payload.get("counts") or {}
    print(
        f"[{payload.get('filter', 'all')}] {len(items)}건 · "
        f"신청 중 {counts.get('requested', 0)} · "
        f"발송 완료 {counts.get('fulfilled', 0)} · "
        f"취소/환불 {counts.get('cancelled', 0)} · "
        f"저장 {payload.get('storage')} / 상품권 필드 {'적용' if payload.get('voucher_fields') else '미적용'}"
    )
    if not items:
        print("요청이 없습니다.")
        return
    print("-" * 96)
    for item in items:
        print(
            f"{item.get('request_id')}  {item.get('status_label'):<5}  "
            f"{item.get('nickname') or '-'}  {item.get('reward_name')}  "
            f"{item.get('cost_points')}P  {item.get('created_at')}"
        )
        if item.get("voucher_code"):
            print(f"    상품권 번호: {item['voucher_code']}")
        if item.get("admin_note"):
            print(f"    처리 메모: {item['admin_note']}")
        if item.get("refunded_points"):
            print(f"    환불 포인트: {item['refunded_points']}P")
    print("-" * 96)


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        from app.services import rewards
    except RuntimeError as exc:
        print(f"환경변수가 필요합니다: {exc}", file=sys.stderr)
        return 1

    try:
        if args.list:
            payload = rewards.list_all(args.status, args.limit)
            if args.json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                _print_items(payload)
            return 0

        if args.fulfill:
            if not args.code:
                parser.error("--fulfill 에는 --code 가 필요합니다.")
            item = rewards.fulfill(
                args.fulfill, args.code, args.note, actor=args.actor
            )
            if args.json:
                print(json.dumps(item, ensure_ascii=False, indent=2))
            else:
                print(
                    f"발송 완료 · {item['request_id']} · {item['nickname']} · "
                    f"{item['reward_name']} · 번호 {item['voucher_code']}"
                )
            return 0

        if args.cancel:
            if not args.reason:
                parser.error("--cancel 에는 --reason 이 필요합니다.")
            item = rewards.cancel(args.cancel, args.reason, actor=args.actor)
            if args.json:
                print(json.dumps(item, ensure_ascii=False, indent=2))
            else:
                print(
                    f"취소/환불 · {item['request_id']} · {item['nickname']} · "
                    f"{item['refunded']}P 환불"
                    + (" (이미 처리됨)" if item.get("already") else "")
                )
            return 0
    except rewards.RedemptionNotFound as exc:
        print(f"요청을 찾을 수 없습니다: {exc}", file=sys.stderr)
        return 1
    except rewards.RedemptionStateError as exc:
        print(f"처리할 수 없는 상태입니다: {exc}", file=sys.stderr)
        return 1
    except rewards.StorageUnavailable as exc:
        print(f"저장소 준비가 필요합니다: {exc}", file=sys.stderr)
        return 1
    except rewards.RefundFailed as exc:
        print(f"환불에 실패했습니다: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"입력이 올바르지 않습니다: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - CLI는 원인을 그대로 보여 줍니다.
        print(f"처리 중 오류가 발생했습니다: {exc}", file=sys.stderr)
        return 1

    parser.error("실행할 작업을 지정해 주세요.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
