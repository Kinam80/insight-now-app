"""4단계: 스토어 필수 고지 — 약관·개인정보·면책·재화 정책·확률 공시."""

from __future__ import annotations

import os
import sys

import pytest

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "sb_publishable_test")
os.environ.setdefault("SUPABASE_SECRET_KEY", "sb_secret_test")
os.environ.setdefault("JWT_SECRET", "insight-now-test-secret")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.routers import chat  # noqa: E402
from app.services import arcade_engine, legal  # noqa: E402
from app.tests.fake_env import reset  # noqa: E402

app = FastAPI()
app.include_router(chat.router, prefix="/api")
client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset() -> None:
    reset()


def notices() -> dict:
    response = client.get("/api/chat/community/legal/notices")
    assert response.status_code == 200, response.text
    return response.json()


def disclosure() -> dict:
    response = client.get("/api/chat/community/legal/probability")
    assert response.status_code == 200, response.text
    return response.json()


def test_notices_are_public_and_complete() -> None:
    body = notices()
    assert body["status"] == "success"
    assert body["version"] == legal.LEGAL_VERSION
    ids = [doc["id"] for doc in body["documents"]]
    assert ids == ["terms", "privacy", "investment_disclaimer", "arcade_policy"]
    for doc in body["documents"]:
        assert doc["title"]
        assert doc["body"].strip()
        assert doc["format"] == "markdown"
        assert doc["effective_date"] == legal.EFFECTIVE_DATE


def test_investment_disclaimer_text_is_exact() -> None:
    body = notices()
    assert body["investment_disclaimer"] == (
        "본 앱의 AI 리포트·뉴스·통계는 투자 권유가 아니며 투자 책임은 본인에게 있습니다."
    )
    disclaimer = next(doc for doc in body["documents"] if doc["id"] == "investment_disclaimer")
    assert "투자 권유가 아니며 투자 책임은 본인에게 있습니다" in disclaimer["body"]
    assert "투자자문업" in disclaimer["body"]


def test_arcade_policy_forbids_cash_conversion() -> None:
    body = notices()
    policy = next(doc for doc in body["documents"] if doc["id"] == "arcade_policy")
    assert "현금·상품권" in policy["body"]
    assert "환전할 수 없습니다" in policy["body"]

    chips = body["currency_policy"]["game_chips"]
    assert chips["cash_value"] is False
    assert chips["convertible_to_points"] is False
    assert chips["convertible_to_gift_cards"] is False
    assert "오락용" in chips["notice"]


def test_reward_points_are_earned_by_attendance_and_ads_only() -> None:
    body = notices()
    rewards = body["currency_policy"]["reward_points"]
    earn = " ".join(rewards["earn"])
    assert "출석" in earn
    assert "광고" in earn
    assert rewards["use"] == ["기프티콘 교환"]
    assert rewards["cash_value"] is False


def test_single_document_endpoint() -> None:
    response = client.get("/api/chat/community/legal/notices/privacy")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["document"]["id"] == "privacy"
    assert "개인정보" in body["document"]["title"]

    missing = client.get("/api/chat/community/legal/notices/nope")
    assert missing.status_code == 404


def test_probability_disclosure_covers_all_games() -> None:
    body = disclosure()
    ids = [game["id"] for game in body["games"]]
    assert set(ids) == set(arcade_engine.GAME_RULES.keys())
    assert len(ids) == len(arcade_engine.GAME_RULES)
    assert len(ids) >= 7
    for game in body["games"]:
        assert game["name"]
        assert game["rtp"] is not None
        assert 0.5 <= float(game["rtp"]) <= 1.0
        assert game["rtp_label"].startswith("환수율")
        assert game["notice"]
        assert isinstance(game["probabilities"], dict) and game["probabilities"]

    slot = next(game for game in body["games"] if game["id"] == "slot777")
    assert slot["rtp_percent"] == 96.0
    assert slot["rules"]["paytable"] == {"🍒": 2, "🔔": 4, "⭐": 6, "💎": 8, "7️⃣": 12}


def test_probability_disclosure_states_no_cash_value() -> None:
    body = disclosure()
    assert body["currency"] == "game_chips"
    assert body["cash_value"] is False
    assert "오락" in body["play_notice"]
    assert "환수율" in body["rtp_note"]


def test_disclosure_matches_game_rules_endpoint() -> None:
    rules = client.get("/api/chat/community/game/rules").json()["games"]
    body = disclosure()
    for game in body["games"]:
        assert game["rtp"] == rules[game["id"]]["rtp"]
        assert game["notice"] == rules[game["id"]]["notice"]


def test_disclosure_shows_wager_limits() -> None:
    body = disclosure()
    for game in body["games"]:
        assert game["wager"]["max"] is not None
        assert game["wager"]["max"] > 0
