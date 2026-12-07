"""10분 틱(`daily_report_tick.yml` → `scripts/run_daily_report.py`) 경로를 검증합니다.

틱은 예약 지연을 견디려고 여러 번 도는데, 그 대신 (1) 회차 시각 창을 벗어나면 아무것도
발행하지 않고 (2) 이미 발행된 회차는 기존 가드로 스킵하며 (3) 수동 실행이어도 정정
발행을 하지 않아야 합니다. 그 세 가지를 경계 시각과 함께 고정합니다.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "sb_publishable_test")
os.environ.setdefault("SUPABASE_SECRET_KEY", "sb_secret_test")
os.environ.setdefault("JWT_SECRET", "insight-now-test-secret")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.services import report_generator  # noqa: E402

KST = ZoneInfo("Asia/Seoul")


def _load_tick_script():
    path = os.path.join(ROOT, "scripts", "run_daily_report.py")
    spec = importlib.util.spec_from_file_location("run_daily_report_tick", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _at(hour: int, minute: int, day: int = 4) -> datetime:
    """2026-12-04(금)은 거래일, 2026-12-05(토)는 휴장일입니다."""
    return datetime(2026, 12, day, hour, minute, tzinfo=KST)


# --- 회차 시각 경계 (기존 05:30·09:25·15:30 창) --------------------------------


@pytest.mark.parametrize(
    ("hour", "minute", "expected"),
    [
        (5, 29, None),
        (5, 30, "pre_open"),
        (9, 24, "pre_open"),
        # 09:25 정각은 회차 창이 양끝을 포함하고 pre_open을 먼저 보므로 pre_open입니다
        # (09:26부터 intraday). 틱은 08:55에 멈추므로 이 1분 경계에는 닿지 않습니다.
        (9, 25, "pre_open"),
        (9, 26, "intraday"),
        (15, 29, "intraday"),
        (15, 30, "closing_next_day"),
    ],
)
def test_clock_edition_boundaries(hour, minute, expected):
    assert report_generator._edition_for_clock(_at(hour, minute)) == expected


@pytest.mark.parametrize(
    ("hour", "minute", "prefix"),
    [
        (5, 29, "[장마감]"),  # 05:30 이전은 아직 '마감 후' 시간대로 봅니다.
        (5, 30, "[장시작 전]"),
        (9, 24, "[장시작 전]"),
        (9, 25, "[장시작 전]"),
        (9, 26, "[장중]"),
        (15, 29, "[장중]"),
        (15, 30, "[장마감]"),
    ],
)
def test_resolved_edition_boundaries(hour, minute, prefix):
    info = report_generator._resolve_report_edition(None, _at(hour, minute))
    assert info["title_prefix"] == prefix


# --- 틱 발행 창 ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("hour", "minute", "edition"),
    [
        (8, 7, None),
        (8, 8, "pre_open"),
        (8, 55, "pre_open"),
        (8, 56, None),
        (12, 7, None),
        (12, 8, "intraday"),
        (13, 58, "intraday"),
        (13, 59, None),
        (15, 41, None),
        (15, 42, "closing_next_day"),
        (16, 50, "closing_next_day"),
        (16, 51, None),
    ],
)
def test_tick_window_boundaries(hour, minute, edition):
    resolved, _reason = report_generator.resolve_tick_edition(None, _at(hour, minute))
    assert resolved == edition


def test_tick_outside_window_reports_reason():
    assert report_generator.resolve_tick_edition(None, _at(8, 7))[1] == "outside_tick_window"
    assert report_generator.resolve_tick_edition(None, _at(20, 30))[1] == "outside_tick_window"
    assert report_generator.resolve_tick_edition(None, _at(8, 8))[1] == "in_window"


def test_pre_open_tick_arriving_at_market_open_does_not_publish_intraday():
    """08:08 장전 틱이 09:40에 도착해도 장중 브리핑을 이른 시각에 올리지 않습니다."""
    resolved, reason = report_generator.resolve_tick_edition("pre_open", _at(9, 40))

    assert resolved is None
    assert reason == "edition_window_mismatch"


def test_pre_open_tick_arriving_at_night_is_dropped():
    """장전 틱이 밤에 도착하면 장마감 브리핑으로 바뀌어 발행되지 않습니다."""
    resolved, reason = report_generator.resolve_tick_edition("pre_open", _at(20, 30))

    assert resolved is None
    assert reason == "edition_window_mismatch"


def test_intraday_tick_arriving_after_close_is_dropped():
    resolved, reason = report_generator.resolve_tick_edition("intraday", _at(15, 45))

    assert resolved is None
    assert reason == "edition_window_mismatch"


# --- 휴장일 -------------------------------------------------------------------


def test_holiday_tick_only_publishes_closed_day_briefing_in_the_morning():
    resolved, reason = report_generator.resolve_tick_edition(None, _at(8, 10, day=5))

    assert resolved == "closed_day"
    assert reason == "holiday_in_window"
    # 같은 날 장중·장마감 틱 창에서는 휴장일 브리핑을 다시 시도하지 않습니다.
    assert report_generator.resolve_tick_edition(None, _at(12, 10, day=5)) == (
        None,
        "holiday_outside_window",
    )
    assert report_generator.resolve_tick_edition("intraday", _at(12, 10, day=5)) == (
        None,
        "edition_window_mismatch",
    )


def test_holiday_morning_tick_publishes_dated_closed_day_edition():
    """휴장일 아침 틱이 고른 회차는 발행 날짜가 붙은 휴장일 브리핑입니다."""
    edition, _reason = report_generator.resolve_tick_edition(None, _at(8, 10, day=5))

    info = report_generator._resolve_report_edition(edition, _at(8, 10, day=5))

    assert info["key"] == "closed_day"
    assert info["title_prefix"] == "[휴장일·12/5]"
    assert info["match_prefix"] == "[휴장일"


# --- 틱 스크립트 ---------------------------------------------------------------


class _Spy:
    def __init__(self, result: dict | None = None):
        self.calls: list[dict] = []
        self.result = result or {
            "status": "published",
            "title": "[장시작 전] 틱 발행",
            "edition": "장 시작 전 브리핑",
            "id": "post-tick",
        }

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        return dict(self.result)


def _run_tick(monkeypatch, now: datetime, result: dict | None = None):
    module = _load_tick_script()
    spy = _Spy(result)
    monkeypatch.setattr(report_generator, "_now_kst", lambda: now)
    monkeypatch.setattr(report_generator, "generate_and_upload_report", spy)
    code = module.main()
    return code, spy


def test_tick_publishes_with_force_and_without_republish(monkeypatch, capsys):
    code, spy = _run_tick(monkeypatch, _at(8, 8))

    assert code == 0
    assert spy.calls == [{"force": True, "edition": "pre_open", "allow_republish": False}]
    out = capsys.readouterr().out
    assert "::notice::" in out
    assert "08:08:00 KST" in out
    assert "판정=pre_open" in out
    assert "결과=published" in out
    body = json.loads(out.strip().splitlines()[-1])
    assert body["tick_time_kst"] == "2026-12-04 08:08:00"


def test_tick_never_republishes_even_on_manual_dispatch(monkeypatch):
    """수동 실행(workflow_dispatch)이어도 틱은 정정 발행을 하지 않습니다."""
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")

    code, spy = _run_tick(monkeypatch, _at(12, 8))

    assert code == 0
    assert spy.calls[0]["allow_republish"] is False
    assert spy.calls[0]["edition"] == "intraday"


def test_tick_outside_window_does_not_generate(monkeypatch, capsys):
    module = _load_tick_script()
    monkeypatch.setattr(report_generator, "_now_kst", lambda: _at(9, 40))

    def _boom(**kwargs):  # pragma: no cover - 호출되면 실패
        raise AssertionError("창 밖에서는 발행을 시도하면 안 됩니다")

    monkeypatch.setattr(report_generator, "generate_and_upload_report", _boom)

    assert module.main() == 0
    out = capsys.readouterr().out
    assert "판정=없음" in out
    assert "outside_tick_window" in out
    body = json.loads(out.strip().splitlines()[-1])
    assert body == {
        "status": "skipped",
        "reason": "outside_tick_window",
        "tick_time_kst": "2026-12-04 09:40:00",
        "requested_edition": None,
    }


def test_tick_skip_on_already_published_edition_is_success(monkeypatch, capsys):
    code, _spy = _run_tick(
        monkeypatch,
        _at(12, 8),
        result={
            "status": "skipped",
            "reason": "edition_already_published",
            "edition": "장중 브리핑",
        },
    )

    assert code == 0
    out = capsys.readouterr().out
    assert "결과=skipped" in out
    assert "edition_already_published" in out


def test_tick_deferred_makes_the_run_fail(monkeypatch):
    code, _spy = _run_tick(
        monkeypatch,
        _at(15, 42),
        result={
            "status": "deferred",
            "reason": "all_report_providers_unavailable",
            "edition": "장마감·내일장 대비 브리핑",
        },
    )

    assert code == 1


def test_tick_uses_requested_edition_env(monkeypatch):
    monkeypatch.setenv("TICK_EDITION", "intraday")

    code, spy = _run_tick(monkeypatch, _at(12, 8))

    assert code == 0
    assert spy.calls[0]["edition"] == "intraday"


def test_tick_auto_edition_env_falls_back_to_clock(monkeypatch):
    monkeypatch.setenv("TICK_EDITION", "auto")

    _code, spy = _run_tick(monkeypatch, _at(8, 18))

    assert spy.calls[0]["edition"] == "pre_open"


def test_tick_and_guard_together_do_not_publish_twice(monkeypatch):
    """틱이 하루 여러 번 돌아도 회차 가드가 두 번째 발행을 막습니다."""
    from app.tests.fake_supabase import FakeSupabase

    module = _load_tick_script()
    db = FakeSupabase()
    db.tables.setdefault("analysis_posts", [])

    def _never(*args, **kwargs):  # pragma: no cover - 생성기가 불리면 실패
        raise AssertionError("이미 발행된 회차는 생성기까지 가면 안 됩니다")

    monkeypatch.setattr(report_generator, "_now_kst", lambda: _at(12, 18))
    monkeypatch.setattr(report_generator, "_supabase_client", lambda: db)
    monkeypatch.setattr(report_generator, "_edition_report_exists", lambda *args: True)
    monkeypatch.setattr(report_generator, "_gemini_generate_text", _never)

    assert module.main() == 0
    assert db.tables["analysis_posts"] == []
