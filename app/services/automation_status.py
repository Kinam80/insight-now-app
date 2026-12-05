"""자동화 작업 상태를 DB의 실제 발행 기록과 맞춰 보여 줍니다.

배경
- `daily_reports` 상태는 FastAPI 프로세스 메모리(`app.main.automation_status`)에만
  남습니다. 그런데 일일 브리핑은 Render 스케줄러뿐 아니라 GitHub Actions
  (`Daily Report Automation`)에서도 발행됩니다.
- 그래서 다른 경로로 발행된 뒤에는 화면이 `daily_reports.state: "not_started"`를
  보여 주고, 무료 플랜에서 프로세스가 재시작되면 이미 성공한 발행 기록도 사라집니다
  (2026-12-05 15:56Z 발행 · 2026-12-06 04:57 KST 조회에서 확인).

이 모듈은 메모리 상태에 `updated_at`이 없거나 DB의 마지막 발행 시각보다 이르면,
마지막으로 공개된 브리핑 기록을 읽어 상태를 채웁니다. 스케줄러 동작 자체는
바꾸지 않습니다(상태 표시만 보정).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping

BRIEFING_CATEGORY = "레포트"
# 브리핑이 아닌 관리자 글까지 훑지 않도록 최근 글 몇 건만 봅니다.
LATEST_LOOKUP_LIMIT = 20


def _parse(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def latest_published_briefing(client: Any) -> dict[str, Any] | None:
    """가장 최근에 공개된 브리핑(카테고리 `레포트`) 한 건을 읽습니다."""
    try:
        rows = (
            client.table("analysis_posts")
            .select("id,title,published_at,created_at")
            .eq("is_published", True)
            .eq("category", BRIEFING_CATEGORY)
            .order("published_at", desc=True, nullsfirst=False)
            .limit(LATEST_LOOKUP_LIMIT)
            .execute()
            .data
            or []
        )
    except Exception:
        return None
    for row in rows:
        if _parse(row.get("published_at") or row.get("created_at")):
            return row
    return None


def _status_is_stale(status: Mapping[str, Any], published_at: datetime) -> bool:
    """메모리 상태가 DB의 마지막 발행보다 오래됐는지 판단합니다."""
    updated = _parse(status.get("updated_at"))
    if updated is None:
        return True
    return updated < published_at


def snapshot(status: Mapping[str, Any], client: Any) -> dict[str, Any]:
    """상태 딕셔너리를 반환용으로 복사하면서 `daily_reports`만 DB와 맞춥니다."""
    result: dict[str, Any] = {name: dict(state) for name, state in status.items()}
    reports = dict(result.get("daily_reports") or {"state": "not_started"})

    latest = latest_published_briefing(client)
    if latest is None:
        result["daily_reports"] = reports
        return result

    published = _parse(latest.get("published_at") or latest.get("created_at"))
    if published is None or not _status_is_stale(reports, published):
        result["daily_reports"] = reports
        return result

    result["daily_reports"] = {
        "state": "success",
        "source": "published_report",
        "edition_note": "DB 발행 기록으로 확인한 상태(서버 밖 예약 실행 포함)",
        "id": latest.get("id"),
        "title": str(latest.get("title") or "")[:120],
        "published_at": latest.get("published_at") or latest.get("created_at"),
        "previous_state": reports.get("state"),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    return result
