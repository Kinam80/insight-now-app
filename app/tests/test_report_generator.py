"""일일 레포트 생성기의 재시도·모델 폴백·Groq 폴백 동작을 검증합니다.

무료 Gemini 쿼터에서 `ServerError`/429가 나거나, 주 모델이 막히거나, Groq 키가
만료돼도 예약 실행이 깨지지 않고 (1) 재시도 (2) 모델 교체 (3) Groq 폴백 순서로
이어지며, 끝까지 실패하면 크래시 없이 `deferred`로 남는지 확인합니다.
"""

from __future__ import annotations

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

NOW = datetime(2026, 12, 4, 8, 5, tzinfo=ZoneInfo("Asia/Seoul"))
REPORT_BODY = "## 작성 시점 및 시장 컨디션\n" + ("제공된 지표만으로 시장 온도를 관찰합니다. " * 20)


class ServerError(Exception):
    """google-genai 의 ServerError(5xx)를 흉내내는 오류."""

    def __init__(self, code: int = 503, message: str = "The model is overloaded"):
        super().__init__(message)
        self.code = code
        self.status = "UNAVAILABLE"


class ClientError(Exception):
    """재시도해도 결과가 같은 4xx 오류(없는 모델·잘못된 요청)."""

    def __init__(self, code: int = 404, message: str = "model not found"):
        super().__init__(message)
        self.code = code
        self.status = "NOT_FOUND"


class GroqAuthError(Exception):
    """만료·폐기된 Groq 키의 401 응답."""

    def __init__(self, code: int = 401, message: str = "Invalid API Key"):
        super().__init__(message)
        self.code = code


class FakeResponse:
    def __init__(self, text: str):
        self.text = text


class FakeGeminiClient:
    """모델별 호출 횟수를 세면서 지정한 동작을 수행합니다."""

    def __init__(self, handler):
        self.handler = handler
        self.calls: list[str] = []
        self.models = self

    def generate_content(self, model, contents, config=None):
        self.calls.append(model)
        count = self.calls.count(model)
        return self.handler(model, count)


class _InsertBuilder:
    def __init__(self, data):
        self._data = data

    def execute(self):
        return type("Result", (), {"data": [{**self._data, "id": "post-1"}]})()


class _Table:
    def __init__(self, inserted):
        self._inserted = inserted

    def insert(self, data):
        self._inserted.append(data)
        return _InsertBuilder(data)


class FakeReportClient:
    def __init__(self):
        self.inserted: list[dict] = []

    def table(self, name):
        return _Table(self.inserted)


def _valid_report_json(title: str = "테스트 시장 브리핑") -> str:
    return json.dumps(
        {
            "title": title,
            "preview": "핵심 요약 첫 문장입니다. 두 번째 문장입니다.",
            "content": REPORT_BODY,
        },
        ensure_ascii=False,
    )


@pytest.fixture(autouse=True)
def _report_env(monkeypatch):
    """기본 모델·시도 횟수를 고정하고 실제 대기·네트워크를 차단합니다."""
    monkeypatch.delenv("GEMINI_REPORT_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_REPORT_FALLBACK_MODELS", raising=False)
    monkeypatch.delenv("GROQ_REPORT_MODEL", raising=False)
    monkeypatch.setenv("GEMINI_REPORT_ATTEMPTS_PER_MODEL", "3")
    monkeypatch.setenv("GROQ_REPORT_ATTEMPTS", "2")
    monkeypatch.setenv("REPORT_RETRY_BASE_SECONDS", "0")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(report_generator, "_sleep", lambda seconds: None)


def _generate(edition: str = "pre_open"):
    return report_generator._ai_report(None, NOW, [], [], edition=edition)


def test_gemini_model_chain_deduplicates_primary(monkeypatch):
    monkeypatch.setenv("GEMINI_REPORT_MODEL", "gemini-2.0-flash")

    assert report_generator._gemini_model_chain() == [
        "gemini-2.0-flash",
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
    ]


def test_gemini_transient_server_error_retries_then_succeeds(monkeypatch):
    def handler(model, count):
        if count == 1:
            raise ServerError(503)
        return FakeResponse(_valid_report_json())

    client = FakeGeminiClient(handler)
    monkeypatch.setattr(report_generator, "_gemini_client", lambda: client)

    report, diagnostics = _generate()

    assert report is not None
    assert report["provider"] == "gemini:gemini-2.5-flash"
    assert report["content"].startswith("## 작성 시점")
    assert [item["ok"] for item in diagnostics["attempts"]] == [False, True]
    assert diagnostics["attempts"][0]["status"] == 503
    assert client.calls == ["gemini-2.5-flash", "gemini-2.5-flash"]


def test_gemini_primary_fails_secondary_model_succeeds(monkeypatch):
    def handler(model, count):
        if model == "gemini-2.5-flash":
            raise ClientError(404)
        return FakeResponse(_valid_report_json())

    client = FakeGeminiClient(handler)
    monkeypatch.setattr(report_generator, "_gemini_client", lambda: client)

    report, diagnostics = _generate()

    assert report is not None
    assert report["provider"] == "gemini:gemini-2.5-flash-lite"
    # 재시도해도 같은 404이므로 주 모델은 한 번만 호출하고 다음 모델로 넘어갑니다.
    assert client.calls == ["gemini-2.5-flash", "gemini-2.5-flash-lite"]
    assert diagnostics["attempts"][0]["retryable"] is False


def test_all_gemini_models_fail_groq_fallback_succeeds(monkeypatch):
    def handler(model, count):
        raise ServerError(429, "quota exceeded")

    monkeypatch.setattr(report_generator, "_gemini_client", lambda: FakeGeminiClient(handler))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")

    payloads: list[dict] = []

    def fake_post(payload, api_key, timeout=90.0):
        payloads.append(payload)
        return {"choices": [{"message": {"content": _valid_report_json("Groq 폴백 브리핑")}}]}

    monkeypatch.setattr(report_generator, "_groq_post_json", fake_post)

    report, diagnostics = _generate()

    assert report is not None
    assert report["provider"] == "groq:llama-3.3-70b-versatile"
    assert report["title"] == "Groq 폴백 브리핑"
    assert diagnostics["groq_status"] == "success"
    assert "gemini" in diagnostics["errors"]
    assert len(diagnostics["gemini_models"]) == 3
    assert payloads[0]["response_format"] == {"type": "json_object"}
    assert payloads[0]["model"] == "llama-3.3-70b-versatile"
    # 같은 프롬프트(연속성 서식)를 Groq에도 그대로 전달합니다.
    assert "[이전 분석 레포트]" in payloads[0]["messages"][1]["content"]


def test_groq_expired_key_is_skipped_without_masking_gemini_error(monkeypatch, capsys):
    def handler(model, count):
        raise ServerError(503)

    monkeypatch.setattr(report_generator, "_gemini_client", lambda: FakeGeminiClient(handler))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_expired_key")

    def fake_post(payload, api_key, timeout=90.0):
        raise GroqAuthError(401)

    monkeypatch.setattr(report_generator, "_groq_post_json", fake_post)

    report, diagnostics = _generate()

    assert report is None
    assert diagnostics["groq_status"] == "auth_error"
    assert diagnostics["errors"]["groq"] == "GroqAuthError(401)"
    # Gemini 쪽 실패 원인은 Groq 건너뜀에 가려지지 않고 남습니다.
    assert diagnostics["errors"]["gemini"] == "gemini-2.0-flash:ServerError(503)"
    logs = capsys.readouterr().out
    assert "만료(401)" in logs
    assert "Groq 폴백 건너뜀" in logs


def test_groq_missing_key_is_skipped(monkeypatch):
    def handler(model, count):
        raise ServerError(503)

    monkeypatch.setattr(report_generator, "_gemini_client", lambda: FakeGeminiClient(handler))

    report, diagnostics = _generate()

    assert report is None
    assert diagnostics["groq_status"] == "missing_key"
    assert diagnostics["errors"]["gemini"].endswith("ServerError(503)")


def test_all_providers_fail_returns_clean_deferred(monkeypatch):
    def handler(model, count):
        raise ServerError(503)

    monkeypatch.setattr(report_generator, "_gemini_client", lambda: FakeGeminiClient(handler))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_expired_key")

    def fake_post(payload, api_key, timeout=90.0):
        raise GroqAuthError(401)

    monkeypatch.setattr(report_generator, "_groq_post_json", fake_post)
    monkeypatch.setattr(report_generator, "_supabase_client", lambda: FakeReportClient())
    monkeypatch.setattr(report_generator, "_edition_report_exists", lambda *args: False)
    monkeypatch.setattr(report_generator, "_latest_quality_report", lambda client: None)
    monkeypatch.setattr(report_generator, "_market_snapshot", lambda: [])
    monkeypatch.setattr(report_generator, "_recent_korean_news", lambda client: [])

    result = report_generator.generate_and_upload_report(force=True, edition="pre_open")

    assert result["status"] == "deferred"
    assert result["reason"] == "all_report_providers_unavailable"
    assert result["groq_status"] == "auth_error"
    assert result["gemini_error"]
    assert result["attempts"]
    assert result["attempts"][-1]["provider"] == "groq"


def test_published_report_records_provider_and_time_slot_prefix(monkeypatch):
    def handler(model, count):
        return FakeResponse(_valid_report_json("주식 시장 브리핑"))

    monkeypatch.setattr(report_generator, "_gemini_client", lambda: FakeGeminiClient(handler))
    client = FakeReportClient()
    monkeypatch.setattr(report_generator, "_supabase_client", lambda: client)
    monkeypatch.setattr(report_generator, "_edition_report_exists", lambda *args: False)
    monkeypatch.setattr(report_generator, "_latest_quality_report", lambda c: None)
    monkeypatch.setattr(report_generator, "_market_snapshot", lambda: [])
    monkeypatch.setattr(report_generator, "_recent_korean_news", lambda c: [])
    monkeypatch.setattr(report_generator, "_hide_legacy_placeholder_reports", lambda c: 0)

    result = report_generator.generate_and_upload_report(force=True, edition="pre_open")

    assert result["status"] == "published"
    assert result["provider"] == "gemini:gemini-2.5-flash"
    assert result["quality"] == "gemini_continuity"
    assert result["title"].startswith("[장시작 전]")
    assert client.inserted[0]["category"] == "레포트"
    assert client.inserted[0]["is_published"] is True


def test_published_report_after_groq_fallback(monkeypatch):
    def handler(model, count):
        raise ServerError(503)

    monkeypatch.setattr(report_generator, "_gemini_client", lambda: FakeGeminiClient(handler))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")
    monkeypatch.setattr(
        report_generator,
        "_groq_post_json",
        lambda payload, api_key, timeout=90.0: {
            "choices": [{"message": {"content": _valid_report_json("장마감 점검")}}]
        },
    )
    client = FakeReportClient()
    monkeypatch.setattr(report_generator, "_supabase_client", lambda: client)
    monkeypatch.setattr(report_generator, "_edition_report_exists", lambda *args: False)
    monkeypatch.setattr(report_generator, "_latest_quality_report", lambda c: None)
    monkeypatch.setattr(report_generator, "_market_snapshot", lambda: [])
    monkeypatch.setattr(report_generator, "_recent_korean_news", lambda c: [])
    monkeypatch.setattr(report_generator, "_hide_legacy_placeholder_reports", lambda c: 0)

    result = report_generator.generate_and_upload_report(force=True, edition="closing_next_day")

    assert result["status"] == "published"
    assert result["provider"] == "groq:llama-3.3-70b-versatile"
    assert result["quality"] == "groq_continuity"
    assert result["title"].startswith("[장마감]")
    assert client.inserted[0]["content"] == REPORT_BODY.strip()
