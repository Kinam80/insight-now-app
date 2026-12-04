"""하이로우 세븐 — 기준 카드와 다음 카드를 비교하는 칩 전용 카드 게임.

게임 흐름
1. `start`가 52장 덱을 섞어 기준 카드 한 장을 펼칩니다.
2. 앱은 기준 카드의 숫자에 맞춰 자동으로 계산된 배당(하이/로우)을 보여 줍니다.
3. `guess`가 덱에서 다음 카드를 뽑아 승패를 정산합니다.

왜 배당이 기준 카드에 따라 달라지는가
- 기준 카드가 낮으면 하이가 거의 확실하고, 높으면 로우가 거의 확실합니다.
  양쪽에 같은 배당(1.9배)을 주면 기준 카드가 1일 때 하이 적중률이 94%라
  플레이어가 무조건 이기는 판이 생깁니다(환수율 139%).
- 실제 카지노 하이로우와 같이 기준 카드별 자동 배당을 쓰고, 기준 카드 7에서
  하이/로우가 1.90배가 되도록 맞췄습니다. 이때 전체 환수율은 약 92.4%,
  연승 보너스를 더하면 약 94~95%가 됩니다.

정산 규칙
- 하이: 다음 카드 > 기준 카드 / 로우: 다음 카드 < 기준 카드
- 같은 숫자(무늬만 다름): 베팅의 50%를 돌려주는 푸시(소수점 버림)
- 럭키 7: 다음 카드가 정확히 7이면 베팅의 10배(기준 카드와 무관)
- 정산은 게임 칩(`chip_ledger`)으로만 합니다. 리워드 포인트는 건드리지 않습니다.

서버 권위
- 덱과 세션은 서버 메모리에 있고, 세션 id는 추측할 수 없는 난수입니다.
- 정산된 세션은 다시 뽑지 않습니다(재굴림 차단). 같은 요청이 와도 결과만 돌려줍니다.
- 라우터가 `highlow:<session>:bet` / `:settle` dedupe 키로 칩을 기록하므로,
  응답이 유실돼 같은 요청이 다시 와도 칩이 두 번 오가지 않습니다.
"""

from __future__ import annotations

import random
import secrets
import threading
import time
from typing import Any

from app.services import arcade_engine as engine

PICK_HIGH = "high"
PICK_LOW = "low"
PICK_SEVEN = "seven"
PICKS: tuple[str, ...] = (PICK_HIGH, PICK_LOW, PICK_SEVEN)


class SessionNotFound(Exception):
    """세션이 없거나 만료되었습니다."""


class NotSessionOwner(Exception):
    """다른 사용자의 세션입니다."""


class InvalidAction(Exception):
    """지금 상태에서 할 수 없는 동작입니다."""


_LOCK = threading.RLock()
_SESSIONS: dict[str, dict[str, Any]] = {}
_STREAKS: dict[str, int] = {}


def reset_sessions() -> None:
    """테스트·진단용: 모든 세션과 연승 기록을 비웁니다."""
    with _LOCK:
        _SESSIONS.clear()
        _STREAKS.clear()


def _now(now: float | None = None) -> float:
    return float(now if now is not None else time.time())


def _purge(current: float) -> None:
    expired = [
        session_id
        for session_id, session in _SESSIONS.items()
        if current - float(session.get("updated_at") or 0)
        > engine.HIGHLOW_SESSION_SECONDS
    ]
    for session_id in expired:
        _SESSIONS.pop(session_id, None)


def _get(account_key: str, session_id: str, now: float | None = None) -> dict[str, Any]:
    current = _now(now)
    _purge(current)
    session = _SESSIONS.get(str(session_id or ""))
    if session is None:
        raise SessionNotFound("게임 세션을 찾을 수 없습니다. 새로 시작해 주세요.")
    if current - float(session.get("updated_at") or 0) > engine.HIGHLOW_SESSION_SECONDS:
        _SESSIONS.pop(session["id"], None)
        raise SessionNotFound("게임 세션이 만료되었습니다. 새로 시작해 주세요.")
    if str(session.get("account_key")) != str(account_key):
        raise NotSessionOwner("다른 사용자의 게임 세션입니다.")
    return session


def _draw(session: dict[str, Any]) -> dict[str, Any]:
    """덱에서 한 장 뽑습니다. 이론상 닿지 않지만, 덱이 비면 새로 섞습니다."""
    if not session["deck"]:
        session["deck"] = build_deck()
    return session["deck"].pop()


def _public_card(card: dict[str, Any]) -> dict[str, Any]:
    return {
        "rank": card.get("rank"),
        "label": card.get("label") or str(card.get("value")),
        "suit": card.get("suit"),
        "value": int(card.get("value") or 0),
        "color": card.get("color") or "black",
    }


def build_deck(rng: random.Random | None = None) -> list[dict[str, Any]]:
    """A(1)~K(13) 52장 덱. 마지막 원소부터 뽑습니다(기준 카드 → 다음 카드)."""
    rng = rng or random.SystemRandom()
    deck: list[dict[str, Any]] = []
    for suit, color in engine.HIGHLOW_SUITS:
        for value in engine.HIGHLOW_RANKS:
            deck.append(
                {
                    "rank": engine.highlow_rank_label(value),
                    "label": engine.highlow_rank_label(value),
                    "suit": suit,
                    "value": value,
                    "color": color,
                }
            )
    rng.shuffle(deck)
    return deck


def streak_of(account_key: str) -> int:
    with _LOCK:
        return max(0, int(_STREAKS.get(str(account_key)) or 0))


def _paytable(base_value: int, streak: int) -> dict[str, Any]:
    table = engine.highlow_paytable(base_value)
    bonus = engine.highlow_streak_bonus(streak)
    return {
        "base_value": base_value,
        "high": table["high"],
        "low": table["low"],
        "seven": engine.HIGHLOW_SEVEN_MULTIPLIER,
        "streak": streak,
        "streak_bonus": bonus,
        "high_with_bonus": (
            None if table["high"] is None else round(table["high"] + bonus, 2)
        ),
        "low_with_bonus": (
            None if table["low"] is None else round(table["low"] + bonus, 2)
        ),
        "tie_push": engine.HIGHLOW_TIE_PUSH,
        "probabilities": engine.highlow_probabilities(base_value),
    }


def _view(session: dict[str, Any]) -> dict[str, Any]:
    settled = session["state"] == "settled"
    base = session["base"]
    base_value = int(base["value"])
    streak = int(session.get("streak") or 0)
    multiplier = session.get("multiplier")
    payout = int(session.get("payout") or 0) if settled else 0
    return {
        "session": session["id"],
        "state": session["state"],
        "wager": int(session["wager"]),
        "base_card": _public_card(base),
        "base_value": base_value,
        "paytable": _paytable(base_value, streak),
        "pick": session.get("pick"),
        "next_card": _public_card(session["next"]) if settled and session.get("next") else None,
        "result": session.get("result"),
        "multiplier": float(multiplier) if multiplier is not None else None,
        "payout": payout,
        "net": payout - int(session["wager"]) if settled else 0,
        "streak": streak,
        "next_streak": (
            int(session.get("next_streak"))
            if settled and session.get("next_streak") is not None
            else streak
        ),
        "message": session.get("message"),
        "can_guess": not settled,
        "rules": engine.GAME_RULES["highlow"],
    }


def start(
    account_key: str,
    wager: int,
    *,
    rng: random.Random | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """새 라운드를 열고 기준 카드를 펼칩니다(베팅은 라우터가 차감)."""
    current = _now(now)
    if int(wager) < 1 or int(wager) > engine.HIGHLOW_MAX_WAGER:
        raise InvalidAction(
            "하이로우는 보유 칩 전액까지 베팅할 수 있습니다. "
            f"(1회 기술 상한 {engine.HIGHLOW_MAX_WAGER:,}칩)"
        )
    with _LOCK:
        _purge(current)
        open_count = sum(
            1
            for session in _SESSIONS.values()
            if session.get("account_key") == account_key and session["state"] == "guessing"
        )
        if open_count >= engine.HIGHLOW_MAX_OPEN_SESSIONS:
            raise InvalidAction("진행 중인 하이로우 게임이 너무 많습니다. 먼저 정산해 주세요.")

        deck = build_deck(rng)
        base = deck.pop()
        session = {
            "id": secrets.token_hex(16),
            "account_key": str(account_key),
            "deck": deck,
            "base": base,
            "next": None,
            "wager": int(wager),
            "state": "guessing",
            "pick": None,
            "result": None,
            "multiplier": None,
            "payout": 0,
            "streak": streak_of(account_key),
            "next_streak": streak_of(account_key),
            "message": (
                f"기준 카드 {base['rank']}{base['suit']} · "
                "높을지(하이) 낮을지(로우) 고르세요."
            ),
            "created_at": current,
            "updated_at": current,
        }
        _SESSIONS[session["id"]] = session
        return _view(session)


def guess(
    account_key: str,
    session_id: str,
    pick: str,
    *,
    now: float | None = None,
) -> dict[str, Any]:
    """다음 카드를 뽑아 승패를 정산합니다. 정산된 세션은 다시 뽑지 않습니다."""
    choice = str(pick or "").strip().lower()
    if choice in ("hi", "high", "상승", "하이"):
        choice = PICK_HIGH
    elif choice in ("lo", "low", "하락", "로우"):
        choice = PICK_LOW
    elif choice in ("7", "lucky7", "seven", "럭키7", "세븐"):
        choice = PICK_SEVEN
    if choice not in PICKS:
        raise InvalidAction("하이(high) · 로우(low) · 럭키 7(seven) 중에서 골라 주세요.")

    current = _now(now)
    with _LOCK:
        session = _get(account_key, session_id, current)
        if session["state"] == "settled":
            # 재굴림 차단: 이미 정산된 판은 결과만 다시 보여 줍니다.
            return _view(session)

        wager = int(session["wager"])
        base = session["base"]
        base_value = int(base["value"])
        card = _draw(session)
        next_value = int(card["value"])
        streak = int(session.get("streak") or 0)

        result = "lose"
        multiplier = 0.0
        payout = 0
        next_streak = streak

        if choice == PICK_SEVEN:
            if next_value == 7:
                result = "win"
                multiplier = float(engine.HIGHLOW_SEVEN_MULTIPLIER)
                payout = engine.highlow_payout(wager, multiplier)
                message = (
                    f"럭키 7! 다음 카드가 7{card['suit']} · "
                    f"{engine.HIGHLOW_SEVEN_MULTIPLIER:g}배 적중!"
                )
            else:
                message = f"다음 카드 {card['rank']}{card['suit']} · 7이 아니었습니다."
        else:
            table = engine.highlow_paytable(base_value)
            side_multiplier = table[choice]
            if side_multiplier is None:
                # 확률 0인 쪽은 버튼 자체가 비활성화되므로 여기까지 오지 않습니다.
                raise InvalidAction("이 기준 카드에서는 고를 수 없는 선택입니다.")
            if next_value == base_value:
                result = "tie"
                payout = engine.highlow_tie_payout(wager)
                multiplier = float(engine.HIGHLOW_TIE_PUSH)
                message = (
                    f"같은 숫자({card['rank']}{card['suit']}) · "
                    "베팅의 50%를 돌려받았습니다."
                )
            elif (choice == PICK_HIGH and next_value > base_value) or (
                choice == PICK_LOW and next_value < base_value
            ):
                result = "win"
                multiplier = round(side_multiplier + engine.highlow_streak_bonus(streak), 2)
                payout = engine.highlow_payout(wager, multiplier)
                next_streak = streak + 1
                label = "하이" if choice == PICK_HIGH else "로우"
                bonus_text = (
                    f" (연승 보너스 +{engine.highlow_streak_bonus(streak):.2f}x)"
                    if engine.highlow_streak_bonus(streak)
                    else ""
                )
                message = (
                    f"{label} 적중! {base['rank']} → {card['rank']}{card['suit']} · "
                    f"{multiplier:.2f}배{bonus_text}"
                )
            else:
                next_streak = 0
                label = "하이" if choice == PICK_HIGH else "로우"
                message = (
                    f"{label} 실패 · {base['rank']} → {card['rank']}{card['suit']} "
                    "다음 카드에 다시 도전하세요."
                )

        session["state"] = "settled"
        session["next"] = card
        session["pick"] = choice
        session["result"] = result
        session["multiplier"] = multiplier
        session["payout"] = payout
        session["next_streak"] = max(0, next_streak)
        session["message"] = message
        session["updated_at"] = current
        _STREAKS[str(account_key)] = max(0, next_streak)
        return _view(session)


def peek(account_key: str, session_id: str, *, now: float | None = None) -> dict[str, Any]:
    """상태를 바꾸지 않고 현재 세션을 봅니다."""
    with _LOCK:
        return _view(_get(account_key, session_id, now))


def drop(session_id: str) -> None:
    """베팅 기록에 실패했을 때 세션을 정리합니다."""
    with _LOCK:
        _SESSIONS.pop(str(session_id or ""), None)
