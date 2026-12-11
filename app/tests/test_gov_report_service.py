"""정부 보고서: 중복 방지 · 과거 데이터 무손상 · 투자자 주석 · 3P 열람 테스트.

검증하는 것
- 같은 호(號)는 두 번 저장되지 않고, 판정이 제목의 마지막 토큰에 의존하지 않는지
- 이미 저장된 카드(과거 데이터)의 제목·본문을 **다시 쓰지 않는지**
- 새 보고서에 투자자 주석과 새 파이프라인 표식이 들어가는지
- `gov_stats` 선택 컬럼이 없는 DB에서도 저장이 깨지지 않는지
- 새 보고서만 3P로 잠기고, 과거 카드는 계속 무료인지
- 포인트 차감이 원장 1건으로 기록되고 재열람은 무료인지
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timezone

import pytest

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "sb_publishable_test")
os.environ.setdefault("SUPABASE_SECRET_KEY", "sb_secret_test")
os.environ.setdefault("JWT_SECRET", "insight-now-test-secret")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.services import gov_report_service as gov  # noqa: E402
from app.services import points  # noqa: E402
from app.services.points import Account  # noqa: E402
from app.tests.fake_env import DB, reset  # noqa: E402

BRIEF = """### 한 줄 핵심 진단
수출 회복과 내수 부진이 엇갈린다.

### 주요 실물경제·수출·소비·물가·금융 포인트
- 수출은 반도체 중심으로 늘었다.
- 소비는 완만하다."""

ANNOTATION = """## 투자자 관점 주석
**핵심 판단** — 수출 개선은 있으나 내수 회복이 늦어 지수 상단은 제한적입니다.

**주식시장 대응 전략**
- 수출 증가율이 두 달 연속 개선되면 반도체 업종 거래량을 봅니다.

**리스크 관리**
- 환율이 급등하면 외국인 수급 지표를 확인합니다."""

LEGACY_CONTENT = "# KDI 월간 경제동향\n\n## 핵심 경제 브리핑\n\n예전에 만들어진 카드 본문입니다."


def make_account(nickname: str = "독자", *, role: str = "free", key: str | None = None) -> Account:
    account_key = key or f"user:{nickname}"
    return Account(
        key=account_key,
        nickname=nickname,
        user_id=account_key.split(":", 1)[1],
        email=f"{nickname}@example.com",
        role=role,
    )


def seed_points(account: Account, amount: int) -> None:
    DB.tables["point_ledger"].append(
        {
            "id": len(DB.tables["point_ledger"]) + 1,
            "account_key": account.key,
            "nickname": account.nickname,
            "delta": amount,
            "action": "seed",
            "reason": "테스트 지급",
            "status": "posted",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    )


def seed_report(**overrides) -> dict:
    row = {
        "id": overrides.pop("id", "gov-1"),
        "title": overrides.pop("title", "[KDI 경제 정밀분석] KDI 월간 경제동향 2026년 12월"),
        "content": overrides.pop("content", LEGACY_CONTENT),
        "created_at": overrides.pop("created_at", "2026-12-05T00:10:00+00:00"),
    }
    row.update(overrides)
    DB.tables["gov_stats"].append(row)
    return row


def incoming_report(**overrides) -> dict:
    report = {
        "title": "KDI Monthly Economic Trends 2026. 12",
        "published_date": "December 12, 2026",
        "summary": "Exports rose on semiconductors while domestic consumption stayed weak.",
    }
    report.update(overrides)
    return report


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    reset()
    DB.tables.setdefault("gov_stats", [])
    gov.supabase = DB
    gov.reset_column_probe()
    monkeypatch.setenv("GOV_REPORT_POINT_COST", "3")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")


def _stub_pipeline(monkeypatch, *, annotation: str = ANNOTATION):
    monkeypatch.setattr(gov, "fetch_latest_kdi_report", lambda: incoming_report())
    monkeypatch.setattr(gov, "_gemini_korean_brief", lambda *args, **kwargs: BRIEF)
    monkeypatch.setattr(
        gov.investor_commentary,
        "annotate",
        lambda *args, **kwargs: {
            "ok": bool(annotation),
            "text": annotation,
            "model": "llama-3.3-70b-versatile",
            "status": "success" if annotation else "unavailable",
            "attempts": [],
            "chars": len(annotation),
        },
    )


# --- 중복 판정 키 -------------------------------------------------------------


@pytest.mark.parametrize(
    "title,published,expected",
    [
        ("KDI Monthly Economic Trends 2026. 12", "", "2026-12"),
        ("[KDI 경제 정밀분석] KDI 월간 경제동향 2026년 12월", "", "2026-12"),
        ("KDI Monthly Economic Trends", "December 12, 2026", "2026-12"),
        ("KDI Monthly Economic Trends", "2026. 1", "2026-01"),
        ("KDI Monthly Economic Trends", "", None),
    ],
)
def test_issue_key_is_derived_from_year_and_month(title, published, expected):
    assert gov.issue_key(title, published) == expected


def test_issue_key_ignores_parsing_dependent_last_token():
    """예전 버그: 마지막 토큰('12')이 'Trends'로 떨어지면 매번 새 행이 쌓였습니다."""
    parsed_ok = gov.issue_key("KDI Monthly Economic Trends 2026. 12", "December 12, 2026")
    parsed_flaky = gov.issue_key("KDI Monthly Economic Trends", "December 12, 2026")
    assert parsed_ok == parsed_flaky == "2026-12"


# --- 저장·중복 ---------------------------------------------------------------


def test_new_report_is_saved_with_annotation_and_marker(monkeypatch):
    _stub_pipeline(monkeypatch)

    result = gov.refresh_government_reports()

    assert result["status"] == "created"
    assert result["report_key"] == "2026-12"
    assert len(DB.tables["gov_stats"]) == 1
    saved = DB.tables["gov_stats"][0]
    assert saved["report_key"] == "2026-12"
    assert saved["annotation"] == ANNOTATION
    assert saved["point_cost"] == 3
    assert gov.NEW_PIPELINE_MARKER in saved["content"]
    assert "## 투자자 관점 주석" in saved["content"]
    assert "## 핵심 경제 브리핑" in saved["content"]
    # 발행일·원문 링크도 함께 남깁니다.
    assert saved["published_date"] == "December 12, 2026"
    assert saved["source_url"] == gov.KDI_MONTHLY_TRENDS_URL


def test_same_issue_is_not_saved_twice(monkeypatch):
    _stub_pipeline(monkeypatch)
    gov.refresh_government_reports()

    second = gov.refresh_government_reports()

    assert second["status"] == "up_to_date"
    assert len(DB.tables["gov_stats"]) == 1


def test_flaky_title_variant_does_not_create_duplicate(monkeypatch):
    """제목에 연·월이 없어도 발행일로 같은 호를 알아봅니다(예전 중복의 원인)."""
    _stub_pipeline(monkeypatch)
    gov.refresh_government_reports()

    monkeypatch.setattr(
        gov,
        "fetch_latest_kdi_report",
        lambda: incoming_report(title="KDI Monthly Economic Trends"),
    )
    again = gov.refresh_government_reports()

    assert again["status"] == "up_to_date"
    assert len(DB.tables["gov_stats"]) == 1


def test_past_report_is_never_rewritten(monkeypatch):
    """과거 카드(다른 호)는 제목·본문이 그대로 남고, 새 호만 추가됩니다."""
    past = seed_report(id="old-nov", title="[KDI 경제 정밀분석] KDI 월간 경제동향 2026년 11월")
    before_content, before_title = past["content"], past["title"]
    _stub_pipeline(monkeypatch)

    result = gov.refresh_government_reports()

    assert result["status"] == "created"
    assert len(DB.tables["gov_stats"]) == 2
    assert past["content"] == before_content
    assert past["title"] == before_title


def test_refresh_existing_reports_is_a_noop():
    """예전 '기존 카드 재번역' 경로는 본문 자기중첩을 만들었으므로 폐지했습니다."""
    past = seed_report(id="legacy-english", content="KDI Monthly Economic Trends Summary ...")
    before = dict(past)

    assert gov.refresh_existing_korean_gov_reports(10) == 0
    assert past == before


def test_save_survives_missing_optional_columns(monkeypatch):
    """`gov_stats`에 새 컬럼이 아직 없어도(PGRST204) 저장·잠금 판정이 됩니다."""
    _stub_pipeline(monkeypatch)
    monkeypatch.setattr(gov, "supported_columns", lambda *args, **kwargs: set())

    result = gov.refresh_government_reports()

    assert result["status"] == "created"
    saved = DB.tables["gov_stats"][0]
    assert "point_cost" not in saved
    assert "report_key" not in saved
    # 컬럼이 없어도 본문 표식으로 유료 보고서임을 압니다.
    assert gov.is_paid_report(saved) is True
    assert gov.report_point_cost(saved) == 3


# --- 3P 열람 ----------------------------------------------------------------


def _paid_report() -> dict:
    return seed_report(
        id="gov-paid",
        title="[KDI 경제 정밀분석] KDI 월간 경제동향 2026년 12월",
        content=f"# KDI 월간 경제동향\n\n## 핵심 경제 브리핑\n\n- 수출이 늘고 소비는 완만합니다.\n\n{gov.NEW_PIPELINE_MARKER}\n",
        point_cost=3,
    )


def test_new_report_is_locked_for_anonymous_and_hides_body():
    row = _paid_report()

    payload = gov.public_report(row, None)

    assert payload["is_locked"] is True
    assert payload["point_cost"] == 3
    assert payload["access_type"] == "points"
    assert "content" not in payload
    assert payload["teaser"]


def test_legacy_report_stays_free():
    row = seed_report(id="gov-legacy")

    payload = gov.public_report(row, None)

    assert payload["is_locked"] is False
    assert payload["point_cost"] == 0
    assert payload["content"] == LEGACY_CONTENT


def test_unlock_charges_three_points_once():
    row = _paid_report()
    account = make_account("열람자")
    seed_points(account, 100)

    first = gov.unlock_report(account, row["id"])
    second = gov.unlock_report(account, row["id"])

    assert first["status"] == "unlocked"
    assert first["charged"] == 3
    assert second["status"] == "already_unlocked"
    assert second["charged"] == 0
    assert points.balance(account) == 97
    unlock_rows = [
        entry for entry in DB.tables["point_ledger"] if entry.get("action") == gov.UNLOCK_ACTION
    ]
    assert len(unlock_rows) == 1
    assert unlock_rows[0]["dedupe_key"] == gov.unlock_key(account.key, row["id"])


def test_unlock_requires_balance():
    row = _paid_report()
    account = make_account("가난한독자")
    seed_points(account, 2)

    with pytest.raises(points.InsufficientPoints):
        gov.unlock_report(account, row["id"])


def test_premium_account_reads_without_charge():
    row = _paid_report()
    account = make_account("구독자", role="premium")

    payload = gov.public_report(row, account)
    result = gov.unlock_report(account, row["id"])

    assert payload["is_locked"] is False
    assert payload["unlocked_by"] == "premium"
    assert result["status"] == "premium"
    assert result["charged"] == 0


def test_missing_report_raises_lookup_error():
    with pytest.raises(LookupError):
        gov.unlock_report(make_account("아무개"), "does-not-exist")


def test_list_reports_masks_locked_content():
    _paid_report()
    seed_report(id="gov-legacy-2", created_at="2026-12-04T00:10:00+00:00")
    account = make_account("목록독자")
    seed_points(account, 100)
    gov.unlock_report(account, "gov-paid")

    payload = gov.list_reports(5, account)
    by_id = {row["id"]: row for row in payload["reports"]}

    assert by_id["gov-paid"]["is_locked"] is False
    assert by_id["gov-paid"]["unlocked_by"] == "points"
    assert by_id["gov-legacy-2"]["is_locked"] is False
    assert payload["point_cost"] == 3


def test_point_cost_env_is_clamped(monkeypatch):
    monkeypatch.delenv("GOV_REPORT_POINT_COST", raising=False)
    assert gov.point_cost() == gov.DEFAULT_POINT_COST == 3

    monkeypatch.setenv("GOV_REPORT_POINT_COST", "0")
    assert gov.point_cost() == 0

    monkeypatch.setenv("GOV_REPORT_POINT_COST", "-5")
    assert gov.point_cost() == gov.MIN_POINT_COST

    monkeypatch.setenv("GOV_REPORT_POINT_COST", "9999")
    assert gov.point_cost() == gov.MAX_POINT_COST

    monkeypatch.setenv("GOV_REPORT_POINT_COST", "abc")
    assert gov.point_cost() == gov.DEFAULT_POINT_COST


def test_annotation_failure_still_saves_report(monkeypatch):
    _stub_pipeline(monkeypatch, annotation="")
    monkeypatch.setattr(
        gov.investor_commentary,
        "annotate",
        lambda *args, **kwargs: {
            "ok": False,
            "text": "",
            "model": None,
            "status": "unavailable",
            "attempts": [{"model": "llama-3.3-70b-versatile", "ok": False, "status": 404}],
            "chars": 0,
        },
    )

    result = gov.refresh_government_reports()

    assert result["status"] == "created"
    saved = DB.tables["gov_stats"][0]
    assert "## 투자자 관점 주석" not in saved["content"]
    assert gov.NEW_PIPELINE_MARKER in saved["content"]
