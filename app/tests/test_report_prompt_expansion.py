"""일일 레포트 프롬프트 확대(실속 섹션·길이·토큰) 테스트.

검증하는 것
- 네 회차 모두 `숫자로 보는 오늘`·`업종·테마 온도`·`리스크 조기경보 3`·`오늘의 결론 3줄`을 갖는지
- 같은 회차 안에 같은 소제목이 두 번 들어가지 않는지(중복 섹션 금지)
- 본문 길이 지침이 2,000~3,000자로 바뀌었는지, 반복 금지 규칙이 남아 있는지
- Groq 폴백 본문 토큰 한도가 6144인지(2,000~3,000자를 담을 수 있게)
"""

from __future__ import annotations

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

from app.services import report_generator as rg  # noqa: E402

KST = ZoneInfo("Asia/Seoul")
NOW = datetime(2026, 12, 4, 8, 5, tzinfo=KST)

COMMON_SECTIONS = ("숫자로 보는 오늘", "업종·테마 온도", "리스크 조기경보 3", "오늘의 결론 3줄")
NEXT_SECTIONS = {
    "pre_open": "다음 회차 체크리스트",
    "intraday": "다음 회차 체크리스트",
    "closing_next_day": "내일 아침 체크리스트",
    "closed_day": "다음 회차 체크리스트",
}


def _section_names(edition: str) -> list[str]:
    return [name for name, _guide in rg.REPORT_EDITIONS[edition]["sections"]]


@pytest.mark.parametrize("edition", sorted(rg.REPORT_EDITIONS))
def test_each_edition_carries_the_substantive_sections(edition):
    names = _section_names(edition)

    for expected in (*COMMON_SECTIONS, NEXT_SECTIONS[edition]):
        assert expected in names, f"{edition}: {expected} 누락"

    # 첫 섹션은 잠금 화면 맛보기(teaser)가 읽는 '30초 요약'이어야 합니다.
    assert names[0] == "30초 요약"


@pytest.mark.parametrize("edition", sorted(rg.REPORT_EDITIONS))
def test_no_duplicate_section_titles(edition):
    names = _section_names(edition)
    assert len(names) == len(set(names)), f"{edition}: 중복 소제목 {names}"


@pytest.mark.parametrize("edition", sorted(rg.REPORT_EDITIONS))
def test_every_section_has_a_guide(edition):
    for name, guide in rg.REPORT_EDITIONS[edition]["sections"]:
        assert name.strip()
        assert len(guide.strip()) >= 15, f"{edition}: '{name}' 지침이 너무 짧습니다"


@pytest.mark.parametrize("edition", sorted(rg.REPORT_EDITIONS))
def test_prompt_asks_for_two_thousand_to_three_thousand_chars(edition):
    info = rg.REPORT_EDITIONS[edition]
    prompt, _allowed = rg._build_report_prompt(None, None, NOW, [], [], info)

    assert "2,000~3,000자" in prompt
    assert "900~1,800자" not in prompt
    # 분량을 채우려는 반복을 금지하는 규칙이 남아 있어야 합니다.
    assert "같은 수치·문장을 두 섹션에 다시 쓰지 않는다" in prompt
    assert "같은 말을 반복하지 않는다" in prompt
    # 새 섹션이 프롬프트 본문 구조에 실제로 실립니다.
    for expected in (*COMMON_SECTIONS, NEXT_SECTIONS[edition]):
        assert f"## {expected}" in prompt


def test_groq_token_budget_allows_longer_body():
    messages = [{"role": "user", "content": "x"}]

    reasoning = rg._groq_payload("openai/gpt-oss-20b", messages, structured=False)
    classic = rg._groq_payload("llama-3.1-8b-instant", messages, structured=False)

    assert reasoning["max_completion_tokens"] == 6144
    assert "max_tokens" not in reasoning
    assert classic["max_tokens"] == 6144


def test_length_constants_documented():
    assert rg.REPORT_MIN_CHARS == 2_000
    assert rg.REPORT_MAX_CHARS == 3_000
    assert rg.SOFT_MIN_CHARS < rg.REPORT_MIN_CHARS
