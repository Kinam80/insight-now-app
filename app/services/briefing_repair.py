"""이미 발행된 중복 휴장일 브리핑의 제목을 날짜로 구분합니다.

배경
- 2026-12-05 10:37 KST 에 발행된 `[휴장일] 코스피 5,241로 급락…` 브리핑 뒤,
  15:40 예약분이 9시간 늦게 도착해 2026-12-06 00:56 KST 에 **같은 제목의 글**이
  한 번 더 발행됐습니다. 피드 맨 위에 10P 잠금 상태의 같은 제목 두 건이
  나란히 보였습니다.
- 원인은 `report_generator._edition_report_exists` 가 '발행 날짜'만 비교한 것입니다.
  그 로직은 고쳤지만, 이미 올라간 두 글은 피드에 남아 있습니다.

원칙
- **삭제·비공개 전환을 하지 않습니다.** 포인트를 내고 연 사용자가 있을 수 있어
  글, 본문, 열람 권한(`access_type`), 발행 시각은 그대로 두고 **제목만** 손봅니다.
- 더 최신 글의 제목 접두사 `[휴장일]` 을 발행 날짜가 붙은 `[휴장일·12/6]` 로
  바꿉니다. 그러면 두 글의 제목이 달라져 '같은 제목이 두 번 보이는 상태'가 없어집니다.
- 같은 회차·같은 제목·48시간 이내일 때만, 그리고 아직 날짜가 안 붙은 글에만
  동작합니다(멱등). 사실이 다르면 아무것도 바꾸지 않습니다.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from app.services.news_dedup import normalize_title, title_key

KST = ZoneInfo("Asia/Seoul")
BRIEFING_CATEGORY = "레포트"
CLOSED_DAY_TAG = "[휴장일]"
CLOSED_DAY_PREFIX = "[휴장일"
DUPLICATE_WINDOW_HOURS = 48
LOOKUP_LIMIT = 20


def _parse(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _fingerprint(title: str) -> str:
    return title_key(normalize_title(title))


def _recent_closed_day_posts(client: Any) -> list[tuple[dict[str, Any], datetime]]:
    rows = (
        client.table("analysis_posts")
        .select("id,title,published_at,created_at")
        .eq("is_published", True)
        .eq("category", BRIEFING_CATEGORY)
        .order("published_at", desc=True, nullsfirst=False)
        .limit(LOOKUP_LIMIT)
        .execute()
        .data
        or []
    )
    posts: list[tuple[dict[str, Any], datetime]] = []
    for row in rows:
        title = str(row.get("title") or "")
        if not title.startswith(CLOSED_DAY_PREFIX):
            continue
        published = _parse(row.get("published_at") or row.get("created_at"))
        if published is None:
            continue
        posts.append((row, published.astimezone(KST)))
    return posts


def repair_duplicate_closed_day_titles(
    client: Any, now: datetime | None = None
) -> dict[str, Any]:
    """같은 제목의 휴장일 브리핑이 있으면 최신 글 제목에 발행 날짜를 붙입니다.

    반환값은 `{"updated": 0|1, ...}` 이며 진단 로그·관리 확인용입니다.
    """
    local_now = (now or datetime.now(KST)).astimezone(KST)
    try:
        posts = _recent_closed_day_posts(client)
    except Exception as exc:  # noqa: BLE001 - 정리 실패가 서버 기동을 막지 않습니다.
        return {"updated": 0, "reason": "lookup_failed", "error": type(exc).__name__}

    if len(posts) < 2:
        return {"updated": 0, "reason": "no_duplicate"}

    newest_row, newest_at = posts[0]
    newest_title = str(newest_row.get("title") or "")
    if not newest_title.startswith(CLOSED_DAY_TAG):
        # 이미 날짜가 붙었거나 형식이 다릅니다.
        return {"updated": 0, "reason": "already_dated"}

    newest_key = _fingerprint(newest_title)
    window = timedelta(hours=DUPLICATE_WINDOW_HOURS)
    for other_row, other_at in posts[1:]:
        if abs(newest_at - other_at) > window:
            continue
        if _fingerprint(str(other_row.get("title") or "")) != newest_key:
            continue
        dated_title = (
            f"[휴장일·{newest_at.month}/{newest_at.day}]"
            f"{newest_title[len(CLOSED_DAY_TAG):]}"
        )
        # 그 사이 다른 곳에서 제목이 바뀌지 않았을 때만 반영합니다.
        client.table("analysis_posts").update({"title": dated_title}).eq(
            "id", newest_row.get("id")
        ).eq("title", newest_title).execute()
        print(
            f"[브리핑 정리] 중복 휴장일 브리핑 제목을 날짜로 구분했습니다: "
            f"{newest_row.get('id')} {newest_title!r} → {dated_title!r}",
            flush=True,
        )
        return {
            "updated": 1,
            "id": newest_row.get("id"),
            "before": newest_title,
            "after": dated_title,
            "duplicate_of": other_row.get("id"),
            "checked_at": local_now.isoformat(),
        }

    return {"updated": 0, "reason": "no_duplicate_in_window"}
