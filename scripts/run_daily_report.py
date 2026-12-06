#!/usr/bin/env python3
"""10분 틱 워크플로(`.github/workflows/daily_report_tick.yml`)의 브리핑 발행 진입점.

GitHub Actions의 `schedule`은 부하가 몰리면 수십 분에서 수 시간 늦게 실행됩니다
(2026-12-06 실측 지연: 장전 +4h34m, 장중 +8h26m, 장마감 +9h06m). 그래서 하루 세 번의
예약 대신 10분마다 짧게 실행하며, 그중 창 안에서 성공한 한 번만 실제로 발행합니다.

- 회차는 기본적으로 **현재 시각**으로 판정합니다(`TICK_EDITION`을 주면 그 회차만 시도).
- 시각 창(`TICK_PUBLISH_WINDOWS`)을 벗어난 시도는 아무것도 발행하지 않고 바로 끝냅니다.
  늦게 도착한 장전 틱이 장중 브리핑을 09:30에 올리는 일을 막습니다.
- 중복 발행 가드는 `generate_and_upload_report`의 회차 검사를 그대로 씁니다. 틱은
  **정정 발행을 하지 않습니다**(사람이 수동 실행해도 `allow_republish=False`).
- 실행마다 `::notice::`로 KST 시각·판정 회차·발행/스킵 사유를 남겨, 나중에
  `gh run list`와 실행 로그로 "몇 시에 왜 발행/스킵됐는지" 추적할 수 있게 합니다.
"""

from __future__ import annotations

import json
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from app.services import report_generator  # noqa: E402


def _notice(message: str) -> None:
    """GitHub Actions 로그에서 눈에 띄게 남깁니다(로컬 실행에서는 그냥 한 줄)."""
    print(f"::notice::{message}", flush=True)


def _requested_edition() -> str | None:
    value = (os.getenv("TICK_EDITION") or "").strip()
    if not value or value == "auto":
        return None
    return value


def main() -> int:
    now = report_generator._now_kst()
    stamp = now.astimezone(report_generator.KST).strftime("%Y-%m-%d %H:%M:%S")
    requested = _requested_edition()
    edition, reason = report_generator.resolve_tick_edition(requested, now)
    _notice(
        f"브리핑 틱 {stamp} KST · 요청={requested or 'auto'}"
        f" · 판정={edition or '없음'} · 판정사유={reason}"
    )
    if edition is None:
        result = {
            "status": "skipped",
            "reason": reason,
            "tick_time_kst": stamp,
            "requested_edition": requested,
        }
        _notice(f"브리핑 틱 {stamp} KST · 발행하지 않음({reason})")
        print(json.dumps(result, ensure_ascii=False), flush=True)
        return 0

    result = report_generator.generate_and_upload_report(
        force=True,
        edition=edition,
        allow_republish=False,
    )
    status = str(result.get("status") or "unknown")
    detail = str(result.get("reason") or result.get("title") or result.get("error") or "")
    _notice(
        f"브리핑 틱 {stamp} KST · 결과={status}"
        + (f" ({detail})" if detail else "")
        + f" · 회차={result.get('edition') or edition}"
        + f" · id={result.get('id') or '-'}"
    )
    print(
        json.dumps(
            {**result, "tick_time_kst": stamp, "requested_edition": requested},
            ensure_ascii=False,
        ),
        flush=True,
    )
    # 스킵(이미 발행됨)은 정상 상태이므로 성공으로 끝냅니다. 예약 실행에서 실패로
    # 표시하면 매 틱마다 실패 알림이 가고, 진짜 장애가 묻힙니다.
    return 1 if status in {"failed", "deferred"} else 0


if __name__ == "__main__":
    raise SystemExit(main())
