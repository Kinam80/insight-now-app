"""클래식 블랙잭 21 — 서버 권위(session) 테이블.

왜 서버에 세션을 두는가
- 덱과 손패를 서버가 들고 있어야 클라이언트가 카드를 바꾸거나 결과를 다시 굴릴 수
  없습니다. 세션 id는 추측할 수 없는 난수이고, 정산된 세션은 어떤 요청으로도
  다시 딜하지 않습니다.
- 정산은 라우터가 `chip_ledger`에 dedupe 키(`blackjack:<session>:settle`)로
  기록하므로, 응답이 유실돼 같은 요청이 다시 와도 칩이 두 번 지급되지 않습니다.

Render 단일 인스턴스 기준의 메모리 보관이며, 세션은 30분 뒤 만료됩니다.
(여러 인스턴스로 늘릴 때는 이 테이블을 Redis/DB로 옮기면 됩니다.)
"""

from __future__ import annotations

import random
import secrets
import threading
import time
from typing import Any

from app.services import arcade_engine as engine


class SessionNotFound(Exception):
    """세션이 없거나 만료되었습니다."""


class NotSessionOwner(Exception):
    """다른 사용자의 세션입니다."""


class InvalidAction(Exception):
    """지금 상태에서 할 수 없는 동작입니다."""


_LOCK = threading.RLock()
_SESSIONS: dict[str, dict[str, Any]] = {}


def reset_sessions() -> None:
    """테스트·진단용: 모든 세션을 비웁니다."""
    with _LOCK:
        _SESSIONS.clear()


def _now(now: float | None = None) -> float:
    return float(now if now is not None else time.time())


def _purge(current: float) -> None:
    expired = [
        session_id
        for session_id, session in _SESSIONS.items()
        if current - float(session.get("updated_at") or 0) > engine.BLACKJACK_SESSION_SECONDS
    ]
    for session_id in expired:
        _SESSIONS.pop(session_id, None)


def _get(account_key: str, session_id: str, now: float | None = None) -> dict[str, Any]:
    current = _now(now)
    _purge(current)
    session = _SESSIONS.get(str(session_id or ""))
    if session is None:
        raise SessionNotFound("게임 세션을 찾을 수 없습니다. 새로 시작해 주세요.")
    if current - float(session.get("updated_at") or 0) > engine.BLACKJACK_SESSION_SECONDS:
        _SESSIONS.pop(session["id"], None)
        raise SessionNotFound("게임 세션이 만료되었습니다. 새로 시작해 주세요.")
    if str(session.get("account_key")) != str(account_key):
        raise NotSessionOwner("다른 사용자의 게임 세션입니다.")
    return session


def _draw(session: dict[str, Any]) -> dict[str, Any]:
    """덱에서 한 장 뽑습니다. 이론상 닿지 않지만, 덱이 비면 새로 섞습니다."""
    if not session["deck"]:
        session["deck"] = engine.build_deck()
    return session["deck"].pop()


def _public_card(card: dict[str, Any]) -> dict[str, Any]:
    return {
        "rank": card.get("rank"),
        "suit": card.get("suit"),
        "value": int(card.get("value") or 0),
        "hidden": False,
    }


def _visible_dealer(session: dict[str, Any]) -> list[dict[str, Any]]:
    if session["state"] == "settled":
        return [_public_card(card) for card in session["dealer"]]
    cards = [_public_card(session["dealer"][0])]
    cards.append({"rank": "?", "suit": "?", "value": 0, "hidden": True})
    return cards


def _view(session: dict[str, Any]) -> dict[str, Any]:
    settled = session["state"] == "settled"
    player_total, player_soft = engine.hand_total(session["player"])
    dealer_cards = _visible_dealer(session)
    dealer_total, dealer_soft = engine.hand_total(dealer_cards)
    return {
        "session": session["id"],
        "state": session["state"],
        "wager": session["wager"],
        "bet": session["bet"],
        "player": {
            "cards": [_public_card(card) for card in session["player"]],
            "total": player_total,
            "soft": player_soft,
            "blackjack": engine.is_blackjack(session["player"]),
        },
        "dealer": {
            "cards": dealer_cards,
            "total": dealer_total,
            "soft": dealer_soft,
            "blackjack": engine.is_blackjack(session["dealer"]) if settled else False,
        },
        "result": session.get("result"),
        "payout": int(session.get("payout") or 0) if settled else 0,
        "net": int(session.get("payout") or 0) - int(session["bet"]) if settled else 0,
        "doubled": bool(session.get("doubled")),
        "message": session.get("message"),
        "can_hit": not settled,
        "can_stand": not settled,
        "can_double": not settled
        and not session.get("doubled")
        and len(session["player"]) == 2,
        "rules": engine.GAME_RULES["blackjack"],
    }


def _settle(session: dict[str, Any], result: str, message: str) -> None:
    session["state"] = "settled"
    session["result"] = result
    session["payout"] = engine.blackjack_return(int(session["bet"]), result)
    session["message"] = message
    session["updated_at"] = _now()


def _compare(session: dict[str, Any]) -> None:
    """딜러를 17까지 뽑고 승패를 정합니다."""
    while engine.hand_total(session["dealer"])[0] < engine.BLACKJACK_DEALER_STANDS_ON:
        session["dealer"].append(_draw(session))
    player_total = engine.hand_total(session["player"])[0]
    dealer_total = engine.hand_total(session["dealer"])[0]
    if dealer_total > 21:
        _settle(session, "win", f"딜러 버스트! {player_total} 대 {dealer_total}로 이겼습니다.")
    elif player_total > dealer_total:
        _settle(session, "win", f"{player_total} 대 {dealer_total}로 이겼습니다.")
    elif player_total == dealer_total:
        _settle(session, "push", f"둘 다 {player_total}. 베팅을 돌려받았습니다.")
    else:
        _settle(session, "lose", f"{player_total} 대 {dealer_total}로 졌습니다.")


def start(
    account_key: str,
    wager: int,
    *,
    rng: random.Random | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """새 게임을 시작하고 두 장씩 나눠 줍니다(내추럴은 즉시 정산)."""
    current = _now(now)
    with _LOCK:
        _purge(current)
        open_count = sum(
            1
            for session in _SESSIONS.values()
            if session.get("account_key") == account_key and session["state"] == "player"
        )
        if open_count >= engine.BLACKJACK_MAX_OPEN_SESSIONS:
            raise InvalidAction("진행 중인 블랙잭 게임이 너무 많습니다. 먼저 정산해 주세요.")

        deck = engine.build_deck(rng)
        session = {
            "id": secrets.token_hex(16),
            "account_key": str(account_key),
            "deck": deck,
            "player": [deck.pop(), deck.pop()],
            "dealer": [deck.pop(), deck.pop()],
            "wager": int(wager),
            "bet": int(wager),
            "state": "player",
            "result": None,
            "payout": 0,
            "doubled": False,
            "message": "카드가 배분되었습니다.",
            "created_at": current,
            "updated_at": current,
        }
        _SESSIONS[session["id"]] = session

        player_bj = engine.is_blackjack(session["player"])
        dealer_bj = engine.is_blackjack(session["dealer"])
        if player_bj and dealer_bj:
            _settle(session, "push", "둘 다 블랙잭! 베팅을 돌려받았습니다.")
        elif player_bj:
            _settle(session, "blackjack", "블랙잭! 3:2로 정산했습니다.")
        elif dealer_bj:
            _settle(session, "lose", "딜러 블랙잭. 아쉽지만 다음 판에!")
        return _view(session)


def hit(account_key: str, session_id: str, *, now: float | None = None) -> dict[str, Any]:
    current = _now(now)
    with _LOCK:
        session = _get(account_key, session_id, current)
        if session["state"] == "settled":
            # 정산된 세션은 새 카드를 주지 않습니다(재굴림 차단). 결과만 다시 보여 줍니다.
            return _view(session)
        session["player"].append(_draw(session))
        session["updated_at"] = current
        total = engine.hand_total(session["player"])[0]
        if total > 21:
            _settle(session, "bust", f"{total}. 버스트로 베팅을 잃었습니다.")
        elif total == 21:
            _compare(session)
        else:
            session["message"] = f"현재 {total}. 한 장 더 받거나 멈출 수 있습니다."
        return _view(session)


def stand(account_key: str, session_id: str, *, now: float | None = None) -> dict[str, Any]:
    current = _now(now)
    with _LOCK:
        session = _get(account_key, session_id, current)
        if session["state"] == "settled":
            return _view(session)
        session["updated_at"] = current
        _compare(session)
        return _view(session)


def can_double(account_key: str, session_id: str, *, now: float | None = None) -> bool:
    with _LOCK:
        session = _get(account_key, session_id, now)
        return (
            session["state"] == "player"
            and not session.get("doubled")
            and len(session["player"]) == 2
        )


def peek(account_key: str, session_id: str, *, now: float | None = None) -> dict[str, Any]:
    """상태를 바꾸지 않고 현재 세션을 봅니다(더블 다운 베팅액 확인용)."""
    with _LOCK:
        return _view(_get(account_key, session_id, now))


def double(account_key: str, session_id: str, *, now: float | None = None) -> dict[str, Any]:
    """베팅을 2배로 올리고 카드 한 장만 받은 뒤 정산합니다."""
    current = _now(now)
    with _LOCK:
        session = _get(account_key, session_id, current)
        if session["state"] == "settled":
            return _view(session)
        if session.get("doubled") or len(session["player"]) != 2:
            raise InvalidAction("더블 다운은 첫 두 장에서만 할 수 있습니다.")
        session["bet"] = int(session["bet"]) * 2
        session["doubled"] = True
        session["player"].append(_draw(session))
        session["updated_at"] = current
        total = engine.hand_total(session["player"])[0]
        if total > 21:
            _settle(session, "bust", f"{total}. 더블 다운 후 버스트!")
        else:
            _compare(session)
        return _view(session)


def drop(session_id: str) -> None:
    """베팅 기록에 실패했을 때 세션을 정리합니다."""
    with _LOCK:
        _SESSIONS.pop(str(session_id or ""), None)
