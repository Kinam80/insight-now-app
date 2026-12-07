"""`app/services/gemini_api.py` — 키 형식별 주소 선택과 오류 진단을 검증합니다.

2026-12-08 08:05 KST Render 장전 브리핑이 새 `AQ.A…`(Vertex Express) 키로
400·404를 받고 비었습니다. 그때 로그에는 `ClientError 400`만 남아 무엇을 고쳐야
하는지 알 수 없었으므로, 이 모듈은 (1) 상태코드에 더해 구글 사유 코드와 안내
문장까지 남기고 (2) 키 종류와 무관하게 두 주소를 시도합니다.
"""

from __future__ import annotations

import io
import json
import urllib.error

import pytest

from app.services import gemini_api


def _http_error(code: int, payload: dict) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        "https://example.googleapis.com/v1beta/models/x:generateContent",
        code,
        "error",
        {},
        io.BytesIO(json.dumps(payload).encode("utf-8")),
    )


def test_key_kind_recognises_both_key_types():
    assert gemini_api.key_kind("AQ.Ab8RN6exampleKey") == "vertex_express"
    assert gemini_api.key_kind("AIzaSyExampleKey") == "ai_studio"
    assert gemini_api.key_kind("something-else") == "unknown"
    assert gemini_api.key_kind(None) == ""


def test_endpoint_plan_can_be_overridden(monkeypatch):
    monkeypatch.setenv("GEMINI_ENDPOINT_ORDER", "vertex,ai_studio")
    assert gemini_api.endpoint_plan("AQ.example") == ["vertex", "ai_studio"]

    monkeypatch.setenv("GEMINI_ENDPOINT_ORDER", "nonsense")
    assert gemini_api.endpoint_plan("AQ.example") == ["ai_studio", "vertex"]


def test_error_note_keeps_reason_and_guidance_without_secret():
    exc = _http_error(
        400,
        {
            "error": {
                "code": 400,
                "status": "FAILED_PRECONDITION",
                "message": (
                    "Gemini API has not been used in project 1234 before or it is disabled. "
                    "key=AQ.Ab8RN6thisIsAKeyLikeString"
                ),
                "details": [{"reason": "SERVICE_DISABLED"}],
            }
        },
    )

    note = gemini_api.error_note(exc)

    assert note.startswith("http_400:FAILED_PRECONDITION:SERVICE_DISABLED|")
    assert "has not been used in project" in note
    # 키로 보이는 문자열은 남기지 않습니다.
    assert "AQ.Ab8RN6thisIsAKeyLikeString" not in note
    assert "<redacted>" in note


def test_error_note_falls_back_to_status_code_when_body_is_not_json():
    exc = urllib.error.HTTPError("https://example", 503, "unavailable", {}, io.BytesIO(b"<html>"))
    assert gemini_api.error_note(exc) == "http_503"


def test_generate_text_posts_proven_payload_shape(monkeypatch):
    captured: dict = {}

    def fake_post(url, payload, api_key, timeout):  # noqa: ANN001
        captured.update(url=url, payload=payload, api_key=api_key, timeout=timeout)
        return {"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]}

    monkeypatch.setattr(gemini_api, "post_json", fake_post)
    gemini_api.clear_cache()

    text = gemini_api.generate_text(
        "prompt", api_key="AQ.example", model="gemini-2.5-flash", endpoint="ai_studio", timeout=5
    )

    assert text == '{"ok": true}'
    assert captured["url"] == (
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    )
    # 사무실 서버에서 통과한 모양 그대로: 실험적 필드(thinkingConfig 등) 없음.
    config = captured["payload"]["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert set(config) == {"temperature", "maxOutputTokens", "responseMimeType"}
    assert captured["payload"]["contents"][0]["role"] == "user"
    assert gemini_api.failure_summary()[-1]["outcome"] == "ok"


def test_generate_text_records_failure_and_raises(monkeypatch):
    def fake_post(url, payload, api_key, timeout):  # noqa: ANN001
        raise gemini_api.GeminiError(404, "http_404:NOT_FOUND", "HTTP 404")

    monkeypatch.setattr(gemini_api, "post_json", fake_post)
    gemini_api.clear_cache()

    with pytest.raises(gemini_api.GeminiError) as raised:
        gemini_api.generate_text(
            "prompt", api_key="AQ.example", model="gemini-2.0-flash", endpoint="vertex", timeout=5
        )

    assert raised.value.code == 404
    assert gemini_api.failure_summary()[-1] == {
        "endpoint": "vertex",
        "model": "gemini-2.0-flash",
        "outcome": "http_404:NOT_FOUND",
    }


def test_blocked_response_reports_reason(monkeypatch):
    def fake_post(url, payload, api_key, timeout):  # noqa: ANN001
        return {"promptFeedback": {"blockReason": "SAFETY"}}

    monkeypatch.setattr(gemini_api, "post_json", fake_post)
    gemini_api.clear_cache()

    with pytest.raises(gemini_api.GeminiError) as raised:
        gemini_api.generate_text(
            "prompt", api_key="AQ.example", model="gemini-2.5-flash", endpoint="ai_studio", timeout=5
        )

    assert raised.value.code == 400
    assert raised.value.note == "blocked:SAFETY"


def test_text_of_ignores_thought_parts():
    """2.5 계열이 함께 보내는 사고(thought) 조각은 본문에서 뺍니다.

    사고 문장이 JSON 앞에 붙으면 파싱이 깨집니다.
    """
    data = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "먼저 시장을 살펴보자. ", "thought": True},
                        {"text": '{"title": "요약"}'},
                    ]
                }
            }
        ]
    }

    assert gemini_api.text_of(data) == '{"title": "요약"}'


def test_output_budget_respects_model_limit():
    assert gemini_api.output_budget("gemini-2.5-flash") == gemini_api.DEFAULT_MAX_OUTPUT_TOKENS
    # 2.0-flash는 최대 출력이 8192라 더 큰 값을 보내면 400이 납니다.
    assert gemini_api.output_budget("gemini-2.0-flash") == 8192


def test_generate_text_uses_model_output_limit(monkeypatch):
    captured: dict = {}

    def fake_post(url, payload, api_key, timeout):  # noqa: ANN001
        captured.update(payload)
        return {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}

    monkeypatch.setattr(gemini_api, "post_json", fake_post)
    gemini_api.generate_text(
        "x", api_key="AQ.example", model="gemini-2.0-flash", endpoint="ai_studio", timeout=5
    )

    assert captured["generationConfig"]["maxOutputTokens"] == 8192
