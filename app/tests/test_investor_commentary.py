"""투자자 관점 주석(Groq 70B 1순위) 체인·폴백 테스트.

검증하는 것
- `llama-3.3-70b-versatile`을 **1순위**로 부르고, 404면 20B → qwen으로 내려가는지
- 401/403(키 문제)이면 다음 모델을 부르지 않고 즉시 멈추는지
- 키가 없으면 조용히 건너뛰는지(보고서 저장은 계속)
- 프롬프트에 "본문 밖 수치 금지·매매 지시 금지" 규칙이 남아 있는지
"""

from __future__ import annotations

import io
import os
import sys
import urllib.error

import pytest

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "sb_publishable_test")
os.environ.setdefault("SUPABASE_SECRET_KEY", "sb_secret_test")
os.environ.setdefault("JWT_SECRET", "insight-now-test-secret")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.services import investor_commentary as commentary  # noqa: E402

GOOD_TEXT = """## 투자자 관점 주석
**핵심 판단** — 수출 개선이 이어지지만 내수 회복이 늦어 지수 상단은 제한적입니다.

**주식시장 대응 전략**
- 수출 증가율이 두 달 연속 개선되면 반도체 업종 거래량과 외국인 수급을 함께 봅니다.
- 원달러 환율이 1,350원을 넘으면 수출주 단기 차익 실현 압력을 확인합니다.

**리스크 관리**
- 미국 10년물이 5%를 넘으면 성장주 밸류에이션 조정 신호로 봅니다.

**주목할 업종·자산**
- 반도체 — 본문에서 수출 개선의 중심으로 언급되었습니다.

**확인 필요**
- 본문에 없는 고용·소비 세부 지표는 이 주석으로 판단할 수 없습니다."""


def _http_error(code: int, body: bytes = b'{"error":{"code":"model_not_found"}}') -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        commentary.GROQ_CHAT_COMPLETIONS_URL, code, "error", {}, io.BytesIO(body)
    )


def _body(text: str) -> dict:
    return {"choices": [{"message": {"content": text}}]}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")
    monkeypatch.delenv("GROQ_GOV_MODEL", raising=False)
    monkeypatch.delenv("GROQ_GOV_MODELS", raising=False)
    monkeypatch.delenv("GROQ_GOV_ATTEMPTS", raising=False)


def test_model_chain_puts_70b_first_and_can_be_overridden(monkeypatch):
    assert commentary.model_chain() == [
        "llama-3.3-70b-versatile",
        "openai/gpt-oss-20b",
        "qwen/qwen3.8-27b",
    ]

    monkeypatch.setenv("GROQ_GOV_MODEL", "llama-3.3-70b-versatile")
    monkeypatch.setenv("GROQ_GOV_MODELS", "openai/gpt-oss-20b")
    assert commentary.model_chain() == ["llama-3.3-70b-versatile", "openai/gpt-oss-20b"]


def test_first_model_success_uses_70b(monkeypatch):
    calls: list[str] = []

    def fake_post(payload, key, timeout):
        calls.append(payload["model"])
        return _body(GOOD_TEXT)

    monkeypatch.setattr(commentary, "_post_json", fake_post)

    result = commentary.annotate("제목", "2026-12-12", "본문 요약")

    assert result["ok"] is True
    assert result["model"] == "llama-3.3-70b-versatile"
    assert calls == ["llama-3.3-70b-versatile"]
    assert result["chars"] == len(result["text"])


def test_missing_model_falls_back_to_20b(monkeypatch):
    calls: list[str] = []

    def fake_post(payload, key, timeout):
        calls.append(payload["model"])
        if payload["model"] == "llama-3.3-70b-versatile":
            raise _http_error(404)
        return _body(GOOD_TEXT)

    monkeypatch.setattr(commentary, "_post_json", fake_post)

    result = commentary.annotate("제목", "2026-12-12", "본문 요약")

    assert result["ok"] is True
    assert result["model"] == "openai/gpt-oss-20b"
    assert calls[:2] == ["llama-3.3-70b-versatile", "openai/gpt-oss-20b"]
    assert result["attempts"][0]["status"] == 404


def test_all_models_missing_returns_unavailable(monkeypatch):
    calls: list[str] = []

    def fake_post(payload, key, timeout):
        calls.append(payload["model"])
        raise _http_error(404)

    monkeypatch.setattr(commentary, "_post_json", fake_post)

    result = commentary.annotate("제목", "2026-12-12", "본문 요약")

    assert result["ok"] is False
    assert result["text"] == ""
    assert result["status"] == "unavailable"
    assert calls == [
        "llama-3.3-70b-versatile",
        "openai/gpt-oss-20b",
        "qwen/qwen3.8-27b",
    ]


def test_auth_error_stops_immediately(monkeypatch):
    calls: list[str] = []

    def fake_post(payload, key, timeout):
        calls.append(payload["model"])
        raise _http_error(401, b'{"error":{"code":"invalid_api_key"}}')

    monkeypatch.setattr(commentary, "_post_json", fake_post)

    result = commentary.annotate("제목", "2026-12-12", "본문 요약")

    assert result["ok"] is False
    assert result["status"] == "auth_error"
    assert calls == ["llama-3.3-70b-versatile"]


def test_missing_key_skips_without_calls(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    calls: list[str] = []
    monkeypatch.setattr(commentary, "_post_json", lambda *a, **k: calls.append("x"))

    result = commentary.annotate("제목", "2026-12-12", "본문 요약")

    assert result["status"] == "missing_key"
    assert calls == []


def test_too_short_answer_moves_to_next_model(monkeypatch):
    calls: list[str] = []

    def fake_post(payload, key, timeout):
        calls.append(payload["model"])
        if payload["model"] == "llama-3.3-70b-versatile":
            return _body("짧음")
        return _body(GOOD_TEXT)

    monkeypatch.setattr(commentary, "_post_json", fake_post)

    result = commentary.annotate("제목", "2026-12-12", "본문 요약")

    assert result["ok"] is True
    assert result["model"] == "openai/gpt-oss-20b"
    assert result["attempts"][0]["reason"] == "too_short"


def test_heading_is_added_when_model_omits_it(monkeypatch):
    monkeypatch.setattr(
        commentary, "_post_json", lambda payload, key, timeout: _body(GOOD_TEXT.split("\n", 1)[1])
    )

    result = commentary.annotate("제목", "2026-12-12", "본문 요약")

    assert result["text"].startswith(commentary.ANNOTATION_HEADING)


def test_prompt_keeps_safety_rules():
    prompt = commentary.build_prompt("제목", "2026-12-12", "본문 요약")

    assert "## 투자자 관점 주석" in prompt
    assert "매수·매도·목표가·손절가를 지시하지 않는다" in prompt
    assert "700~1,200자" in prompt
    assert "표·코드블록·이모지를 쓰지 않는다" in prompt


def test_summary_hides_secret_and_lists_models():
    summary = commentary.summary(
        {"status": "success", "model": "llama-3.3-70b-versatile", "chars": 500, "attempts": []}
    )

    assert summary["provider"] == "groq"
    assert summary["key_present"] is True
    assert "gsk_test_key" not in str(summary)
    assert summary["models"][0] == "llama-3.3-70b-versatile"
