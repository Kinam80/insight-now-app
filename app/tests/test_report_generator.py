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
from app.services.gemini_api import GeminiError  # noqa: E402

NOW = datetime(2026, 12, 4, 8, 5, tzinfo=ZoneInfo("Asia/Seoul"))
REPORT_BODY = "\n".join(
    [
        "## 30초 요약",
        "- 코스피 5,241.55(-5.01%)로 마감하며 6거래일 상승이 꺾였습니다.",
        "- 오픈AI 성장정체 우려가 기술주 전반의 투자심리를 누릅니다.",
        "",
        "## 오늘 국내장 체크포인트 3",
        "**코스피 5,200선** — 5,241.55(-5.01%) 기준 → 5,200선이 무너지면 낙폭 확대를 관찰합니다.",
        "",
        "## 다음 확인",
        "- 개장 후 환율 1,322.7원과 미 10년물 5.04% 흐름을 확인합니다.",
        "- 코스피 5,200선과 코스닥 711.39선의 지지 여부를 함께 봅니다.",
        "- 확인되지 않은 수급 수치는 이번 판단에 쓰지 않았습니다.",
    ]
)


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
    """Gemini REST 호출(`_gemini_generate_text`)을 대신하는 가짜.

    실제 코드는 (prompt, model, endpoint, api_key)로 부르고, 모델이 404면 그 조합을
    프로세스에서 비활성화합니다. 테스트는 `calls`(모델 이름)와 `endpoints`(주소)로
    어떤 순서로 불렸는지 확인합니다.
    """

    def __init__(self, handler):
        self.handler = handler
        self.calls: list[str] = []
        self.endpoints: list[str] = []

    def __call__(self, prompt, model, endpoint, api_key):  # noqa: ANN001
        self.calls.append(model)
        self.endpoints.append(endpoint)
        count = self.calls.count(model)
        result = self.handler(model, count)
        # 예전 테스트는 response.text 를 돌려주므로 그대로 받아 텍스트만 넘깁니다.
        return getattr(result, "text", result)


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
    # 실제 생성 경로는 키 존재를 먼저 확인합니다(예전에는 SDK 클라이언트를 패치해
    # 이 검사를 건너뛰었습니다). 키가 없는 경우를 보는 테스트는 지웁니다.
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_ENDPOINT_ORDER", raising=False)
    # SDK 최후 폴백은 실제 네트워크를 타므로 기본은 끄고, 폴백 테스트에서만 켭니다.
    monkeypatch.setenv("GEMINI_SDK_FALLBACK", "0")
    report_generator.gemini_api.clear_cache()
    monkeypatch.setattr(report_generator, "_sleep", lambda seconds: None)


def _generate(edition: str = "pre_open"):
    return report_generator._ai_report(None, NOW, [], [], edition=edition)


def test_gemini_model_chain_deduplicates_primary(monkeypatch):
    monkeypatch.setenv("GEMINI_REPORT_MODEL", "gemini-2.0-flash")

    assert report_generator._gemini_model_chain() == [
        "gemini-2.0-flash",
        "gemini-2.5-flash",
        "gemini-flash-latest",
        "gemini-2.5-flash-lite",
    ]


def test_gemini_transient_server_error_retries_then_succeeds(monkeypatch):
    def handler(model, count):
        if count == 1:
            raise ServerError(503)
        return FakeResponse(_valid_report_json())

    client = FakeGeminiClient(handler)
    monkeypatch.setattr(report_generator, "_gemini_generate_text", client)

    report, diagnostics = _generate()

    assert report is not None
    assert report["provider"] == "gemini:gemini-2.5-flash"
    assert report["content"].startswith("## 30초 요약")
    assert [item["ok"] for item in diagnostics["attempts"]] == [False, True]
    assert diagnostics["attempts"][0]["status"] == 503
    assert client.calls == ["gemini-2.5-flash", "gemini-2.5-flash"]


def test_gemini_primary_fails_secondary_model_succeeds(monkeypatch):
    def handler(model, count):
        if model == "gemini-2.5-flash":
            raise ClientError(404)
        return FakeResponse(_valid_report_json())

    client = FakeGeminiClient(handler)
    monkeypatch.setattr(report_generator, "_gemini_generate_text", client)

    report, diagnostics = _generate()

    assert report is not None
    assert report["provider"] == "gemini:gemini-flash-latest"
    # 재시도해도 같은 404이므로 주 모델은 한 번만 호출하고 다음 모델로 넘어갑니다.
    assert client.calls == ["gemini-2.5-flash", "gemini-flash-latest"]
    assert diagnostics["attempts"][0]["retryable"] is False


def test_all_gemini_models_fail_groq_fallback_succeeds(monkeypatch):
    def handler(model, count):
        raise ServerError(429, "quota exceeded")

    monkeypatch.setattr(report_generator, "_gemini_generate_text", FakeGeminiClient(handler))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")

    payloads: list[dict] = []

    def fake_post(payload, api_key, timeout=90.0):
        payloads.append(payload)
        return {"choices": [{"message": {"content": _valid_report_json("Groq 폴백 브리핑")}}]}

    monkeypatch.setattr(report_generator, "_groq_post_json", fake_post)

    report, diagnostics = _generate()

    assert report is not None
    assert report["provider"] == "groq:openai/gpt-oss-20b"
    assert report["title"] == "Groq 폴백 브리핑"
    assert diagnostics["groq_status"] == "success"
    assert "gemini" in diagnostics["errors"]
    assert len(diagnostics["gemini_models"]) == 4
    assert payloads[0]["response_format"] == {"type": "json_object"}
    assert payloads[0]["model"] == "openai/gpt-oss-20b"
    # 같은 프롬프트(연속성 서식)를 Groq에도 그대로 전달합니다.
    assert "[직전 브리핑 (가장 최근 발행분)]" in payloads[0]["messages"][1]["content"]


def test_groq_expired_key_is_skipped_without_masking_gemini_error(monkeypatch, capsys):
    def handler(model, count):
        raise ServerError(503)

    monkeypatch.setattr(report_generator, "_gemini_generate_text", FakeGeminiClient(handler))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_expired_key")

    def fake_post(payload, api_key, timeout=90.0):
        raise GroqAuthError(401)

    monkeypatch.setattr(report_generator, "_groq_post_json", fake_post)

    report, diagnostics = _generate()

    assert report is None
    assert diagnostics["groq_status"] == "auth_error"
    assert diagnostics["errors"]["groq"] == "GroqAuthError(401)"
    # Gemini 쪽 실패 원인은 Groq 건너뜀에 가려지지 않고 남습니다.
    assert diagnostics["errors"]["gemini"].startswith("gemini-2.0-flash@")
    logs = capsys.readouterr().out
    assert "만료(401)" in logs
    assert "Groq 폴백 건너뜀" in logs


def test_gemini_sdk_fallback_runs_when_rest_fails(monkeypatch):
    """REST가 전부 실패하면 예전 SDK 경로로 한 번 더 시도합니다(08:12까지 쓰던 경로)."""
    import sys
    import types

    def handler(model, count):
        raise ServerError(503)

    monkeypatch.setattr(report_generator, "_gemini_generate_text", FakeGeminiClient(handler))
    monkeypatch.setenv("GEMINI_SDK_FALLBACK", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyTestKey")

    calls: list[str] = []

    class _Models:
        def generate_content(self, model, contents, config=None):  # noqa: ANN001
            calls.append(model)
            return FakeResponse(_valid_report_json("SDK 폴백 브리핑"))

    class _Client:
        models = _Models()

    fake_genai = types.SimpleNamespace(Client=lambda api_key: _Client())
    monkeypatch.setitem(sys.modules, "google", types.SimpleNamespace(genai=fake_genai))
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)

    report, diagnostics = _generate()

    assert report is not None
    assert report["provider"] == "gemini:gemini-2.5-flash"
    assert calls == ["gemini-2.5-flash"]
    assert any(a.get("provider") == "gemini_sdk" and a.get("ok") for a in diagnostics["attempts"])


def test_gemini_sdk_fallback_is_skipped_for_location_block(monkeypatch):
    """`User location is not supported`처럼 코드로 풀 수 없는 막힘이면 SDK로 다시 부르지 않습니다."""
    def fake_generate(prompt, model, endpoint, api_key):
        raise GeminiError(400, "http_400:FAILED_PRECONDITION|User location is not supported")

    monkeypatch.setattr(report_generator, "_gemini_generate_text", fake_generate)
    monkeypatch.setenv("GEMINI_SDK_FALLBACK", "1")

    diagnostics = {"attempts": [], "errors": {}}
    assert report_generator._generate_with_gemini("prompt", diagnostics) is None
    assert not any(a.get("provider") == "gemini_sdk" for a in diagnostics["attempts"])
    assert diagnostics["errors"]["gemini"].endswith("User location is not supported")


def test_gemini_missing_key_diagnosis_says_missing_key(monkeypatch, capsys):
    """키가 없을 때 `client_unavailable` 하나로 뭉개지 않고 이유를 남깁니다.

    2026-12-07 12:05 KST Render 장중 브리핑이 이 경로로 실패했는데, 진단 코드가
    하나뿐이라 키 누락인지 SDK 미설치인지 구분할 수 없었습니다.
    """
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    diagnostics = {"attempts": [], "errors": {}}
    assert report_generator._generate_with_gemini("prompt", diagnostics) is None

    assert diagnostics["errors"]["gemini"] == "client_unavailable:missing_key"
    assert diagnostics["gemini_client"]["reason"] == "missing_key"
    assert diagnostics["gemini_client"]["key_present"] is False
    assert diagnostics["gemini_client"]["endpoints"] == []
    logs = capsys.readouterr().out
    assert "missing_key" in logs
    assert "GEMINI_API_KEY" in logs


def test_gemini_google_api_key_alias_is_used(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "  test-google-key  ")

    name, key = report_generator._gemini_api_key()

    assert name == "GOOGLE_API_KEY"
    assert key == "test-google-key"  # 붙여넣기 공백은 잘라 냅니다.


def test_gemini_key_kind_and_endpoint_plan(monkeypatch):
    """`AQ.A…`(Vertex Express) 키도 두 주소를 모두 시도합니다.

    2026-12-08 08:05 KST Render 장전 브리핑은 새 `AQ.A…` 키로 AI Studio(v1)에서
    400/404를 받아 비었습니다. 사무실 서버 실측에서는 같은 종류의 키가 v1beta
    REST로 정상 동작했으므로, 어느 콘솔에서 만든 키든 살아 있는 주소를 찾습니다.
    """
    monkeypatch.setenv("GEMINI_ENDPOINT_ORDER", "")
    assert report_generator.gemini_api.key_kind("AQ.Ab8RN6example") == "vertex_express"
    assert report_generator.gemini_api.key_kind("AIzaSyExample") == "ai_studio"
    assert report_generator.gemini_api.endpoint_plan("AQ.Ab8RN6example") == [
        "ai_studio",
        "vertex",
    ]
    assert report_generator.gemini_api.endpoint_plan("AIzaSyExample") == [
        "ai_studio",
        "vertex",
    ]


def test_gemini_key_rejection_moves_to_next_endpoint(monkeypatch):
    """한 주소가 키를 거부(400 API_KEY_INVALID)하면 남은 모델을 부르지 않고 다음 주소로 갑니다."""
    calls: list[tuple[str, str]] = []

    def fake_generate(prompt, model, endpoint, api_key):
        calls.append((endpoint, model))
        if endpoint == "ai_studio":
            raise GeminiError(400, "http_400:INVALID_ARGUMENT:API_KEY_INVALID")
        return _valid_report_json("Vertex 응답")

    monkeypatch.setattr(report_generator, "_gemini_generate_text", fake_generate)

    diagnostics = {"attempts": [], "errors": {}}
    report = report_generator._generate_with_gemini("prompt", diagnostics)

    assert report is not None
    assert report["provider"] == "gemini:gemini-2.5-flash"
    # 주소당 첫 모델에서만 실패하고 곧바로 다음 주소로 넘어갑니다.
    assert calls == [("ai_studio", "gemini-2.5-flash"), ("vertex", "gemini-2.5-flash")]
    assert diagnostics["attempts"][0]["reason"] == "http_400:INVALID_ARGUMENT:API_KEY_INVALID"


def test_gemini_retired_model_is_skipped_after_404(monkeypatch):
    """404(모델 없음)를 받은 모델은 다음 실행에서 부르지 않습니다.

    2026-12-08 실측에서 `gemini-2.5-flash-lite`·`gemini-2.0-flash`가 404였습니다.
    """
    calls: list[str] = []

    def fake_generate(prompt, model, endpoint, api_key):
        calls.append(f"{endpoint}:{model}")
        if model == "gemini-2.5-flash":
            raise GeminiError(404, "http_404:NOT_FOUND")
        return _valid_report_json("대체 모델")

    monkeypatch.setattr(report_generator, "_gemini_generate_text", fake_generate)

    first = {"attempts": [], "errors": {}}
    assert report_generator._generate_with_gemini("prompt", first) is not None
    assert "ai_studio:gemini-2.5-flash" in calls
    calls.clear()

    second = {"attempts": [], "errors": {}}
    assert report_generator._generate_with_gemini("prompt", second) is not None
    # 두 번째 실행에서는 404였던 모델을 다시 부르지 않습니다.
    assert f"ai_studio:gemini-2.5-flash" not in calls


def test_provider_readiness_reports_missing_key_without_secret(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_old_key")

    readiness = report_generator.provider_readiness(refresh=True)

    assert readiness["gemini"]["key_present"] is False
    assert readiness["gemini"]["reason"] == "missing_key"
    assert readiness["gemini"]["transport"] == "rest_v1beta"
    assert readiness["groq"]["key_present"] is True
    assert "openai/gpt-oss-20b" in readiness["groq"]["models"]
    assert readiness["report_models"] == [
        "gemini-2.5-flash",
        "gemini-flash-latest",
        "gemini-2.5-flash-lite",
        "gemini-2.0-flash",
    ]
    # 비밀값이 응답에 새지 않습니다.
    assert "gsk_old_key" not in json.dumps(readiness, ensure_ascii=False)


def test_provider_readiness_shows_vertex_express_key_kind(monkeypatch):
    """`AQ.A…` 키를 넣었을 때 어떤 키로 인식했는지 응답에서 바로 보입니다."""
    monkeypatch.setenv("GEMINI_API_KEY", "AQ.Ab8RN6exampleKey")

    readiness = report_generator.provider_readiness(refresh=True)

    assert readiness["gemini"]["key_present"] is True
    assert readiness["gemini"]["key_kind"] == "vertex_express"
    assert readiness["gemini"]["endpoints"] == ["ai_studio", "vertex"]
    assert "AQ.Ab8RN6exampleKey" not in json.dumps(readiness, ensure_ascii=False)


def test_deferred_result_explains_missing_gemini_key(monkeypatch):
    """발행 보류 결과에 어떤 키를 넣어야 하는지까지 실립니다."""
    monkeypatch.setattr(report_generator, "_now_kst", lambda: NOW)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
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
    assert result["gemini_error"] == "client_unavailable:missing_key"
    assert result["gemini_client"]["reason"] == "missing_key"
    assert result["gemini_client"]["key_env"] is None
    assert result["groq_status"] == "auth_error"


class GroqNotFound(Exception):
    """Groq가 모델을 내렸을 때의 404."""

    def __init__(self, code: int = 404, message: str = "model_not_found"):
        super().__init__(message)
        self.code = code


def test_groq_retired_model_falls_through_to_next(monkeypatch):
    """Groq 404(모델 없음)면 다음 모델로 넘어갑니다.

    2026-12-08 실측: `llama-3.3-70b-versatile` → 404. 사무실 서버는 같은 시각
    `openai/gpt-oss-20b`로 정상 응답했습니다.
    """
    def handler(model, count):
        raise ServerError(503)

    monkeypatch.setattr(report_generator, "_gemini_generate_text", FakeGeminiClient(handler))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")

    payloads: list[dict] = []

    def fake_post(payload, api_key, timeout=90.0):
        payloads.append(payload)
        if payload["model"] == report_generator.GROQ_DEFAULT_MODEL:
            raise GroqNotFound(404)
        return {"choices": [{"message": {"content": _valid_report_json("차선 모델 브리핑")}}]}

    monkeypatch.setattr(report_generator, "_groq_post_json", fake_post)

    report, diagnostics = _generate()

    assert report is not None
    assert report["provider"] == "groq:openai/gpt-oss-120b"
    assert [item["model"] for item in payloads][:2] == [
        "openai/gpt-oss-20b",
        "openai/gpt-oss-120b",
    ]
    # gpt-oss 계열은 추론 모델이라 max_completion_tokens 를 씁니다.
    assert payloads[1]["max_completion_tokens"] == 6144
    assert "max_tokens" not in payloads[1]
    assert diagnostics["groq_status"] == "success"


def test_groq_structured_output_rejection_retries_plain(monkeypatch):
    """`response_format=json_object`를 거부(400)하면 같은 모델을 일반 출력으로 다시 부릅니다."""
    def handler(model, count):
        raise ServerError(503)

    monkeypatch.setattr(report_generator, "_gemini_generate_text", FakeGeminiClient(handler))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")

    payloads: list[dict] = []

    class _BadRequest(Exception):
        def __init__(self):
            super().__init__("response_format is not supported")
            self.code = 400

    def fake_post_400(payload, api_key, timeout=90.0):
        payloads.append(payload)
        if "response_format" in payload:
            raise _BadRequest()
        return {"choices": [{"message": {"content": _valid_report_json("일반 출력")}}]}

    monkeypatch.setattr(report_generator, "_groq_post_json", fake_post_400)

    report, _ = _generate()

    assert report is not None
    assert "response_format" in payloads[0]
    assert "response_format" not in payloads[1]
    assert payloads[0]["model"] == payloads[1]["model"]


def test_groq_missing_key_is_skipped(monkeypatch):
    def handler(model, count):
        raise ServerError(503)

    monkeypatch.setattr(report_generator, "_gemini_generate_text", FakeGeminiClient(handler))

    report, diagnostics = _generate()

    assert report is None
    assert diagnostics["groq_status"] == "missing_key"
    assert diagnostics["errors"]["gemini"].endswith("ServerError(503)")


def test_all_providers_fail_returns_clean_deferred(monkeypatch):
    monkeypatch.setattr(report_generator, "_now_kst", lambda: NOW)

    def handler(model, count):
        raise ServerError(503)

    monkeypatch.setattr(report_generator, "_gemini_generate_text", FakeGeminiClient(handler))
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
    monkeypatch.setattr(report_generator, "_now_kst", lambda: NOW)

    def handler(model, count):
        return FakeResponse(_valid_report_json("주식 시장 브리핑"))

    monkeypatch.setattr(report_generator, "_gemini_generate_text", FakeGeminiClient(handler))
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
    monkeypatch.setattr(
        report_generator,
        "_now_kst",
        lambda: datetime(2026, 12, 4, 15, 50, tzinfo=ZoneInfo("Asia/Seoul")),
    )

    def handler(model, count):
        raise ServerError(503)

    monkeypatch.setattr(report_generator, "_gemini_generate_text", FakeGeminiClient(handler))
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
    assert result["provider"] == "groq:openai/gpt-oss-20b"
    assert result["quality"] == "groq_continuity"
    assert result["title"].startswith("[장마감]")
    assert client.inserted[0]["content"] == REPORT_BODY.strip()


# --- 2026-12-05 브리핑 프롬프트 고도화 ----------------------------------------
from datetime import timedelta  # noqa: E402


def _market_sample() -> list[dict]:
    return [
        {
            "name": "코스피",
            "group": "국내 지수",
            "value": 5241.55,
            "change_pct": -5.01,
            "prev_value": 5518.2,
            "as_of": "2026-12-04",
            "prev_as_of": "2026-12-03",
            "recent_closes": [
                {"date": "2026-12-01", "value": 5420.1},
                {"date": "2026-12-04", "value": 5241.55},
            ],
        },
        {
            "name": "미 10년물 국채금리",
            "group": "금리",
            "value": 5.04,
            "change_pct": -0.71,
            "change_bp": -3.6,
            "as_of": "2026-12-04",
            "prev_as_of": "2026-12-03",
            "recent_closes": [{"date": "2026-12-04", "value": 5.04}],
        },
        {
            "name": "코스닥",
            "group": "국내 지수",
            "value": 711.39,
            "change_pct": -5.92,
            "prev_value": 756.15,
            "as_of": "2026-12-04",
            "prev_as_of": "2026-12-03",
            "recent_closes": [{"date": "2026-12-04", "value": 711.39}],
        },
        {
            "name": "원·달러 환율",
            "group": "환율",
            "value": 1322.7,
            "change_pct": 0.11,
            "as_of": "2026-12-04",
            "prev_as_of": "2026-12-03",
            "recent_closes": [{"date": "2026-12-04", "value": 1322.7}],
        },
    ]


def _news_sample() -> list[dict]:
    return [
        {
            "title": "코스피 5% 급락 마감",
            "summary": "오픈AI 성장정체 우려로 매도 사이드카가 발동했습니다.",
            "category": "kr_market",
            "category_label": "국내 증시",
            "source_name": "연합뉴스",
            "published_at": "12-04 15:40",
        }
    ]


def _prompt_for(edition: str, when: datetime | None = None) -> str:
    when = when or NOW
    info = report_generator.REPORT_EDITIONS[edition]
    prompt, _ = report_generator._build_report_prompt(
        None, None, when, _market_sample(), _news_sample(), info
    )
    return prompt


def test_pre_open_prompt_carries_mission_sections_and_dated_numbers():
    prompt = _prompt_for("pre_open")

    assert "장 시작 전 브리핑" in prompt
    assert "오늘 국내장 체크포인트 3" in prompt
    assert "시나리오 A/B" in prompt
    assert "기준일 2026-12-04" in prompt
    assert "코스피: 5,241.55 (-5.01%)" in prompt
    assert "미 10년물 국채금리: 5.04" in prompt and "bp" in prompt
    assert "코스피 5% 급락 마감" in prompt
    # 할루시네이션·투자자문 금지 규칙이 프롬프트에 남아 있어야 합니다.
    assert "수급 수치는 확인되지 않음" in prompt
    assert "목표가·손절가를 지시하지 않고" in prompt
    assert "제목 규칙" in prompt


def test_intraday_prompt_forbids_closing_claims():
    prompt = _prompt_for("intraday", datetime(2026, 12, 4, 12, 5, tzinfo=ZoneInfo("Asia/Seoul")))

    assert "장중 브리핑" in prompt
    assert "종가·마감 등락률을 단정하지 않는다" in prompt
    assert "오후 관전 포인트 3" in prompt
    assert "정규장 진행 중" in prompt


def test_closing_prompt_asks_for_next_day_plan():
    prompt = _prompt_for(
        "closing_next_day", datetime(2026, 12, 4, 15, 35, tzinfo=ZoneInfo("Asia/Seoul"))
    )

    assert "장마감·내일장 대비 브리핑" in prompt
    assert "다음 거래일 시나리오 A/B" in prompt
    assert "내일 아침 체크리스트" in prompt
    assert "정규장(15:30)이 끝난 뒤" in prompt


def test_pre_open_prompt_does_not_allow_inventing_session_flows():
    prompt = _prompt_for("pre_open")
    assert "장중 수급·체결 강도·프로그램 매매를 아는 것처럼 쓰지 않는다" in prompt


def test_late_scheduled_run_is_relabelled_to_the_current_window():
    late_pre_open = datetime(2026, 12, 4, 20, 30, tzinfo=ZoneInfo("Asia/Seoul"))
    early_closing = datetime(2026, 12, 4, 12, 5, tzinfo=ZoneInfo("Asia/Seoul"))
    before_close = datetime(2026, 12, 4, 15, 5, tzinfo=ZoneInfo("Asia/Seoul"))

    assert report_generator._resolve_report_edition("pre_open", late_pre_open)["title_prefix"] == "[장마감]"
    assert report_generator._resolve_report_edition("closing_next_day", early_closing)["title_prefix"] == "[장중]"
    # 장마감(15:30) 전에 도착한 '장마감' 예약 실행은 장중 브리핑으로 처리합니다.
    assert report_generator._resolve_report_edition("closing_next_day", before_close)["title_prefix"] == "[장중]"


def test_weekend_run_becomes_closed_day_briefing():
    saturday = datetime(2026, 12, 5, 8, 5, tzinfo=ZoneInfo("Asia/Seoul"))

    info = report_generator._resolve_report_edition("pre_open", saturday)

    # 연휴가 이어져도 제목이 겹치지 않도록 발행 날짜를 붙입니다.
    assert info["title_prefix"] == "[휴장일·12/5]"
    assert report_generator._is_trading_day(saturday) is False
    prompt = _prompt_for("closed_day", saturday)
    assert "휴장일" in prompt
    assert "휴장일에 존재하지 않는 내용을 쓰지 않는다" in prompt


def test_closed_day_report_is_published_with_closed_prefix(monkeypatch):
    monkeypatch.setattr(
        report_generator,
        "_now_kst",
        lambda: datetime(2026, 12, 5, 8, 5, tzinfo=ZoneInfo("Asia/Seoul")),
    )
    monkeypatch.setattr(
        report_generator,
        "_gemini_generate_text",
        FakeGeminiClient(lambda model, count: FakeResponse(_valid_report_json("주말 점검"))),
    )
    client = FakeReportClient()
    monkeypatch.setattr(report_generator, "_supabase_client", lambda: client)
    monkeypatch.setattr(report_generator, "_edition_report_exists", lambda *args: False)
    monkeypatch.setattr(report_generator, "_latest_quality_report", lambda c: None)
    monkeypatch.setattr(report_generator, "_market_snapshot", lambda: [])
    monkeypatch.setattr(report_generator, "_recent_korean_news", lambda c: [])
    monkeypatch.setattr(report_generator, "_hide_legacy_placeholder_reports", lambda c: 0)

    result = report_generator.generate_and_upload_report(force=True, edition="pre_open")

    assert result["status"] == "published"
    assert result["title"].startswith("[휴장일")
    assert result["requested_edition"] == "pre_open"


def test_unknown_number_in_draft_is_repaired_once(monkeypatch):
    bad = json.dumps(
        {
            "title": "코스피 급락",
            "preview": "핵심 요약 첫 문장입니다. 두 번째 문장입니다.",
            "content": REPORT_BODY + " 코스피는 9,999.99까지 밀렸습니다.",
        },
        ensure_ascii=False,
    )
    calls: list[str] = []

    def handler(model, count):
        calls.append(model)
        if len(calls) == 1:
            return FakeResponse(bad)
        return FakeResponse(_valid_report_json("코스피 급락"))

    monkeypatch.setattr(report_generator, "_gemini_generate_text", FakeGeminiClient(handler))

    report, diagnostics = report_generator._ai_report(
        None, datetime(2026, 12, 4, 15, 35, tzinfo=ZoneInfo("Asia/Seoul")),
        _market_sample(), _news_sample(), edition="closing_next_day",
    )

    assert report is not None
    assert "9,999.99" not in report["content"]
    assert diagnostics["unverified_numbers"] == ["9999.99"]
    assert len(calls) == 2


def test_known_numbers_do_not_trigger_a_repair_call(monkeypatch):
    calls: list[str] = []

    def handler(model, count):
        calls.append(model)
        return FakeResponse(_valid_report_json("코스피 5% 급락"))

    monkeypatch.setattr(report_generator, "_gemini_generate_text", FakeGeminiClient(handler))

    report, diagnostics = report_generator._ai_report(
        None, datetime(2026, 12, 4, 15, 35, tzinfo=ZoneInfo("Asia/Seoul")),
        _market_sample(), _news_sample(), edition="closing_next_day",
    )

    assert report is not None
    assert diagnostics["unverified_numbers"] == []
    assert len(calls) == 1


def test_prompt_includes_previous_same_edition_for_continuity():
    info = report_generator.REPORT_EDITIONS["pre_open"]
    prompt, _ = report_generator._build_report_prompt(
        {"title": "[장마감] 전일 마감", "content": "전일에는 코스피가 5,241.55로 마감했습니다."},
        {"title": "[장시작 전] 어제 장전", "content": "어제는 5,500선 회복을 관찰 포인트로 제시했습니다."},
        NOW,
        _market_sample(),
        _news_sample(),
        info,
    )

    assert "[같은 회차의 지난 브리핑 (비교 기준)]" in prompt
    assert "어제는 5,500선 회복을" in prompt
    assert "지속" in prompt and "반전" in prompt


# --- 2026-12-05 실제 발행분에서 발견한 데이터·형식 결함 --------------------------
class _FakeIndex:
    def __init__(self, date: str):
        self.date = date

    def strftime(self, fmt: str) -> str:
        return self.date


class _FakeHistory:
    def __init__(self, dates: list[str], closes: list[float]):
        self.index = [_FakeIndex(date) for date in dates]
        self._closes = closes

    @property
    def empty(self) -> bool:
        return not self._closes

    def __getitem__(self, key: str):
        assert key == "Close"
        history = self

        class _Series:
            def tolist(self_inner):
                return list(history._closes)

        return _Series()


class _FakeTicker:
    def __init__(self, history: _FakeHistory):
        self._history = history

    def history(self, period: str = "10d", auto_adjust: bool = False):
        return self._history


class _FakeYf:
    def __init__(self, mapping: dict[str, _FakeHistory]):
        self._mapping = mapping

    def Ticker(self, ticker: str):
        return _FakeTicker(self._mapping[ticker])


def test_nan_close_row_does_not_shift_the_date(monkeypatch):
    """Yahoo가 당일 행을 NaN으로 넣어도 어제 종가에 오늘 날짜가 붙지 않아야 합니다."""
    import sys
    import types

    fake = _FakeYf(
        {
            "^KS11": _FakeHistory(
                ["2026-12-02", "2026-12-03", "2026-12-04"], [5348.86, 5518.27, float("nan")]
            )
        }
    )
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=fake.Ticker))
    monkeypatch.setattr(report_generator, "_naver_domestic_index_quotes", lambda: {})

    pairs = report_generator._yfinance_closes(fake, "^KS11")

    assert pairs[-1] == ("2026-12-03", 5518.27)
    assert all(value == value for _, value in pairs)


def test_naver_quote_overrides_stale_yahoo_domestic_index(monkeypatch):
    """코스피·코스닥은 네이버 금융 확정치(기준일·등락률)를 우선합니다."""
    import sys
    import types

    fake = _FakeYf(
        {
            "^KS11": _FakeHistory(["2026-12-03", "2026-12-04"], [5518.27, float("nan")]),
            "^KQ11": _FakeHistory(["2026-12-03", "2026-12-04"], [756.13, float("nan")]),
        }
    )
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=fake.Ticker))
    monkeypatch.setattr(
        report_generator,
        "_naver_domestic_index_quotes",
        lambda: {
            "코스피": {
                "value": 5241.55,
                "change_pct": -5.01,
                "prev_value": 5518.27,
                "as_of": "2026-12-04",
                "as_of_time": "15:30",
                "market_status": "CLOSE",
            },
            "코스닥": {
                "value": 711.39,
                "change_pct": -5.92,
                "prev_value": 756.13,
                "as_of": "2026-12-04",
                "as_of_time": "15:30",
                "market_status": "CLOSE",
            },
        },
    )

    snapshot = report_generator._market_snapshot()
    by_name = {item["name"]: item for item in snapshot}

    assert by_name["코스피"]["value"] == 5241.55
    assert by_name["코스피"]["change_pct"] == -5.01
    assert by_name["코스피"]["as_of"] == "2026-12-04"
    assert by_name["코스피"]["recent_closes"][-1] == {"date": "2026-12-04", "value": 5241.55}
    # 어제 종가가 오늘 값으로 중복되지 않습니다.
    assert [row["date"] for row in by_name["코스피"]["recent_closes"]].count("2026-12-04") == 1


def test_section_guide_does_not_mix_instructions_into_headings():
    info = report_generator.REPORT_EDITIONS["pre_open"]
    prompt, _ = report_generator._build_report_prompt(
        None, None, NOW, _market_sample(), _news_sample(), info
    )

    assert "1. ## 30초 요약\n   지침:" in prompt
    assert "## 30초 요약 —" not in prompt


def test_manual_run_republishes_and_hides_previous_same_day_report(monkeypatch):
    from app.tests.fake_supabase import FakeSupabase

    db = FakeSupabase()
    db.tables.setdefault("analysis_posts", [])
    stale_id = "old-post"
    db.tables["analysis_posts"].append(
        {
            "id": stale_id,
            "title": "[휴장일] 코스피 5,518.27 마감…잘못된 수치",
            "preview": "잘못된 요약",
            "content": REPORT_BODY,
            "category": "레포트",
            "is_published": True,
            "published_at": "2026-12-04T23:09:33+00:00",
            "created_at": "2026-12-04T23:09:34+00:00",
        }
    )
    monkeypatch.setattr(
        report_generator,
        "_now_kst",
        lambda: datetime(2026, 12, 5, 8, 30, tzinfo=ZoneInfo("Asia/Seoul")),
    )
    monkeypatch.setattr(
        report_generator,
        "_gemini_generate_text",
        FakeGeminiClient(
            lambda model, count: FakeResponse(_valid_report_json("코스피 5,241.55 급락"))
        ),
    )
    monkeypatch.setattr(report_generator, "_supabase_client", lambda: db)
    monkeypatch.setattr(report_generator, "_latest_quality_report", lambda c: None)
    monkeypatch.setattr(report_generator, "_market_snapshot", lambda: [])
    monkeypatch.setattr(report_generator, "_recent_korean_news", lambda c: [])
    monkeypatch.setattr(report_generator, "_hide_legacy_placeholder_reports", lambda c: 0)

    result = report_generator.generate_and_upload_report(
        force=True, edition="pre_open", allow_republish=True
    )

    assert result["status"] == "published"
    assert result["retracted_reports"] == 1
    stale = next(row for row in db.tables["analysis_posts"] if row["id"] == stale_id)
    assert stale["is_published"] is False
    published = [row for row in db.tables["analysis_posts"] if row["is_published"]]
    assert len(published) == 1
    assert published[0]["title"].startswith("[휴장일")


def test_scheduled_run_still_skips_already_published_edition(monkeypatch):
    from app.tests.fake_supabase import FakeSupabase

    db = FakeSupabase()
    db.tables.setdefault("analysis_posts", [])
    monkeypatch.setattr(
        report_generator,
        "_now_kst",
        lambda: datetime(2026, 12, 5, 8, 30, tzinfo=ZoneInfo("Asia/Seoul")),
    )
    monkeypatch.setattr(report_generator, "_supabase_client", lambda: db)
    monkeypatch.setattr(report_generator, "_edition_report_exists", lambda *args: True)

    result = report_generator.generate_and_upload_report(
        force=True, edition="pre_open", allow_republish=False
    )

    assert result["status"] == "skipped"
    assert result["reason"] == "edition_already_published"


# --- 2026-12-06 같은 제목 브리핑 중복 발행 사고 ---------------------------------
def test_late_run_crossing_midnight_does_not_republish_closed_day_briefing(monkeypatch):
    """토요일 휴장일 브리핑 뒤 자정을 넘겨 도착한 실행은 같은 글을 또 올리지 않습니다.

    2026-12-05 10:37 KST 휴장일 브리핑이 있는 상태에서, 15:40 예약분이 9시간 늦게
    도착해 2026-12-06 00:55 KST에 돌았습니다. 예전에는 '오늘 날짜'만 비교해 발행을
    막지 못했고, 같은 제목의 글이 피드 맨 위에 두 번 보였습니다.
    """
    from app.tests.fake_supabase import FakeSupabase

    db = FakeSupabase()
    db.tables["analysis_posts"].append(
        {
            "id": "saturday-closed",
            "title": "[휴장일] 코스피 5,241로 급락, 오픈AI 충격…개장 전 점검할 3가지",
            "preview": "직전 거래일 요약",
            "content": REPORT_BODY,
            "category": "레포트",
            "is_published": True,
            "published_at": "2026-12-05T01:37:20+00:00",
            "created_at": "2026-12-05T01:37:21+00:00",
        }
    )
    monkeypatch.setattr(
        report_generator,
        "_now_kst",
        lambda: datetime(2026, 12, 6, 0, 55, tzinfo=ZoneInfo("Asia/Seoul")),
    )
    monkeypatch.setattr(report_generator, "_supabase_client", lambda: db)
    monkeypatch.setattr(
        report_generator,
        "_gemini_generate_text",
        FakeGeminiClient(
            lambda model, count: FakeResponse(
                _valid_report_json("코스피 5,241로 급락, 오픈AI 충격…개장 전 점검할 3가지")
            )
        ),
    )

    result = report_generator.generate_and_upload_report(
        force=True, edition="closing_next_day", allow_republish=False
    )

    assert result["status"] == "skipped"
    assert result["reason"] == "edition_already_published"
    # 새 글이 끼어들지 않아야 합니다.
    assert len(db.tables["analysis_posts"]) == 1


def test_next_closed_day_after_more_than_dedupe_window_publishes_dated_title(monkeypatch):
    """20시간이 지난 다음 휴장일은 날짜가 붙은 새 회차로 발행합니다."""
    from app.tests.fake_supabase import FakeSupabase

    db = FakeSupabase()
    db.tables["analysis_posts"].append(
        {
            "id": "saturday-closed",
            "title": "[휴장일·12/5] 코스피 5,241로 급락, 오픈AI 충격…개장 전 점검할 3가지",
            "preview": "직전 거래일 요약",
            "content": REPORT_BODY,
            "category": "레포트",
            "is_published": True,
            "published_at": "2026-12-05T04:00:00+00:00",
            "created_at": "2026-12-05T04:00:01+00:00",
        }
    )
    monkeypatch.setattr(
        report_generator,
        "_now_kst",
        lambda: datetime(2026, 12, 6, 13, 13, tzinfo=ZoneInfo("Asia/Seoul")),
    )
    monkeypatch.setattr(report_generator, "_supabase_client", lambda: db)
    monkeypatch.setattr(report_generator, "_latest_quality_report", lambda c: None)
    monkeypatch.setattr(report_generator, "_market_snapshot", lambda: [])
    monkeypatch.setattr(report_generator, "_recent_korean_news", lambda c: [])
    monkeypatch.setattr(report_generator, "_hide_legacy_placeholder_reports", lambda c: 0)
    monkeypatch.setattr(
        report_generator,
        "_gemini_generate_text",
        FakeGeminiClient(
            lambda model, count: FakeResponse(_valid_report_json("주말 이후 첫 거래일 준비"))
        ),
    )

    result = report_generator.generate_and_upload_report(
        force=True, edition="pre_open", allow_republish=False
    )

    assert result["status"] == "published"
    assert result["title"].startswith("[휴장일·12/6]")
    assert result["edition"] == "휴장일·다음 거래일 준비 브리핑"


def test_same_title_within_window_is_blocked_even_with_another_edition(monkeypatch):
    from app.tests.fake_supabase import FakeSupabase

    db = FakeSupabase()
    db.tables["analysis_posts"].append(
        {
            "id": "morning-report",
            "title": "[장시작 전] 코스피 5,241로 급락, 오픈AI 충격",
            "preview": "요약",
            "content": REPORT_BODY,
            "category": "레포트",
            "is_published": True,
            "published_at": "2026-12-04T02:10:00+00:00",
            "created_at": "2026-12-04T02:10:01+00:00",
        }
    )
    monkeypatch.setattr(
        report_generator,
        "_now_kst",
        lambda: datetime(2026, 12, 4, 12, 5, tzinfo=ZoneInfo("Asia/Seoul")),
    )
    monkeypatch.setattr(report_generator, "_supabase_client", lambda: db)
    monkeypatch.setattr(report_generator, "_latest_quality_report", lambda c: None)
    monkeypatch.setattr(report_generator, "_market_snapshot", lambda: [])
    monkeypatch.setattr(report_generator, "_recent_korean_news", lambda c: [])
    monkeypatch.setattr(report_generator, "_hide_legacy_placeholder_reports", lambda c: 0)
    monkeypatch.setattr(
        report_generator,
        "_gemini_generate_text",
        FakeGeminiClient(
            lambda model, count: FakeResponse(
                _valid_report_json("코스피 5,241로 급락, 오픈AI 충격")
            )
        ),
    )

    result = report_generator.generate_and_upload_report(
        force=True, edition="intraday", allow_republish=False
    )

    assert result["status"] == "skipped"
    assert result["reason"] == "duplicate_title_recent"
    assert result["duplicate_of"] == "morning-report"
    assert len(db.tables["analysis_posts"]) == 1


def test_different_title_still_publishes(monkeypatch):
    from app.tests.fake_supabase import FakeSupabase

    db = FakeSupabase()
    db.tables["analysis_posts"].append(
        {
            "id": "morning-report",
            "title": "[장시작 전] 코스피 5,241로 급락, 오픈AI 충격",
            "preview": "요약",
            "content": REPORT_BODY,
            "category": "레포트",
            "is_published": True,
            "published_at": "2026-12-04T02:10:00+00:00",
            "created_at": "2026-12-04T02:10:01+00:00",
        }
    )
    monkeypatch.setattr(
        report_generator,
        "_now_kst",
        lambda: datetime(2026, 12, 4, 12, 5, tzinfo=ZoneInfo("Asia/Seoul")),
    )
    monkeypatch.setattr(report_generator, "_supabase_client", lambda: db)
    monkeypatch.setattr(report_generator, "_latest_quality_report", lambda c: None)
    monkeypatch.setattr(report_generator, "_market_snapshot", lambda: [])
    monkeypatch.setattr(report_generator, "_recent_korean_news", lambda c: [])
    monkeypatch.setattr(report_generator, "_hide_legacy_placeholder_reports", lambda c: 0)
    monkeypatch.setattr(
        report_generator,
        "_gemini_generate_text",
        FakeGeminiClient(
            lambda model, count: FakeResponse(_valid_report_json("오후 수급과 환율이 변수"))
        ),
    )

    result = report_generator.generate_and_upload_report(
        force=True, edition="intraday", allow_republish=False
    )

    assert result["status"] == "published"
    assert result["title"].startswith("[장중]")
