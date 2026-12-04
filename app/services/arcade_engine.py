"""포인트 아케이드 3종의 순수 게임 로직.

이 모듈은 Supabase/HTTP에 의존하지 않습니다. 확률표·배율표·궤적 계산을
한 곳에 모아 두고, 라우터(`app/routers/chat.py`)가 결과 저장과 잔액 검증만
담당하도록 분리했습니다. 덕분에 RTP(환수율)와 궤적의 정합성을 테스트로
검증할 수 있습니다.

설계 원칙
- 실제 오락기와 같은 환수율(약 95~97%)을 유지해 포인트가 무한정 늘지 않습니다.
- 화면에 보이는 결과(릴 정지 위치, 구슬이 떨어진 칸)와 정산 결과가 항상 같습니다.
- 확률표는 규칙 API로 그대로 공개합니다.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import random
import secrets
import time
from typing import Any

# ---------------------------------------------------------------------------
# 9칸 일확천금 777
# ---------------------------------------------------------------------------

SLOT_SYMBOLS: tuple[str, ...] = ("🍒", "🔔", "⭐", "💎", "7️⃣")

# 한 번에 배팅할 수 있는 기술적 상한(정수 오버플로·비정상 입력 방지용 안전장치).
#
# 실제 상한은 **보유 칩 전액(올인)** 입니다. 라우터가 요청 시점의 잔액을 기준으로
# `wager <= 현재 칩`을 다시 검증하므로, 이 값은 잔액이 비정상적으로 커진 경우에도
# 한 번의 요청이 지나치게 큰 수를 만들지 않도록 막는 역할만 합니다.
TECHNICAL_MAX_WAGER = 1_000_000

# 하위 호환 이름 — 기존 코드·공개 규칙·구버전 앱이 MAX_WAGER를 참조합니다.
MAX_WAGER = TECHNICAL_MAX_WAGER

# 앱·규칙 화면에 그대로 보여 주는 베팅 정책 한 줄.
WAGER_POLICY = (
    "보유 칩 전액까지 베팅할 수 있습니다(올인). "
    f"1회 기술 상한은 {TECHNICAL_MAX_WAGER:,}칩입니다."
)

# 심볼별 배당(배). 화면·규칙·정산이 모두 이 표 하나를 사용합니다.
SLOT_PAYTABLE: dict[str, int] = {"🍒": 2, "🔔": 4, "⭐": 6, "💎": 8, "7️⃣": 12}

# 한 줄이라도 완성되는 "당첨 보드"가 나올 확률.
SLOT_WIN_BOARD_RATE = 0.15

SLOT_LINES: tuple[tuple[int, int, int], ...] = (
    (0, 1, 2),  # 1행
    (3, 4, 5),  # 2행
    (6, 7, 8),  # 3행
    (0, 3, 6),  # 1열
    (1, 4, 7),  # 2열
    (2, 5, 8),  # 3열
    (0, 4, 8),  # ↘ 대각
    (2, 4, 6),  # ↙ 대각
)


def slot_rtp() -> float:
    """공개 배당표 기준 환수율."""
    average_multiplier = sum(SLOT_PAYTABLE.values()) / len(SLOT_PAYTABLE)
    return round(SLOT_WIN_BOARD_RATE * average_multiplier, 4)


def _slot_board(rng: random.Random) -> tuple[list[str], list[int], int]:
    """당첨 여부를 먼저 정하고, 그에 맞는 3×3 보드를 만듭니다."""
    if rng.random() < SLOT_WIN_BOARD_RATE:
        symbol = rng.choice(SLOT_SYMBOLS)
        line = rng.choice(SLOT_LINES)
        board = [rng.choice(SLOT_SYMBOLS) for _ in range(9)]
        for index in line:
            board[index] = symbol
        return board, list(line), SLOT_PAYTABLE[symbol]

    # 꽝 보드: 8개 페이라인 어디에도 3개 연속 같은 심볼이 없어야 합니다.
    for _ in range(80):
        board = [rng.choice(SLOT_SYMBOLS) for _ in range(9)]
        if not _slot_has_line(board):
            return board, [], 0

    # 극히 드물게 남는 경우를 결정적으로 깨뜨립니다.
    board = [rng.choice(SLOT_SYMBOLS) for _ in range(9)]
    for line in SLOT_LINES:
        if board[line[0]] == board[line[1]] == board[line[2]]:
            board[line[2]] = next(
                symbol for symbol in SLOT_SYMBOLS if symbol != board[line[0]]
            )
    return board, [], 0


def _slot_has_line(board: list[str]) -> bool:
    return any(board[a] == board[b] == board[c] for a, b, c in SLOT_LINES)


def spin_slot(wager: int, rng: random.Random | None = None) -> dict[str, Any]:
    """9칸 슬롯 1회. 배당은 wager × 배율, net은 배당 − 베팅."""
    rng = rng or random.SystemRandom()
    board, winning_line, multiplier = _slot_board(rng)
    payout = wager * multiplier
    return {
        "board": board,
        "winning_line": winning_line,
        "multiplier": multiplier,
        "payout": payout,
        "net": payout - wager,
        "hit": bool(winning_line),
    }


# ---------------------------------------------------------------------------
# 드랍볼 곱하기 파이낸스 (8칸 핀볼)
# ---------------------------------------------------------------------------

DROPBALL_ROWS = 7
DROPBALL_BUCKETS: tuple[int, ...] = (12, 4, 1, 0, 0, 1, 4, 12)
DROPBALL_LABELS: tuple[str, ...] = (
    "12배",
    "4배",
    "1배",
    "꽝",
    "꽝",
    "1배",
    "4배",
    "12배",
)


def dropball_probabilities() -> list[float]:
    """핀 7단을 좌/우 50%로 통과할 때의 이항분포 확률(%)."""
    total = 2**DROPBALL_ROWS
    return [round(math.comb(DROPBALL_ROWS, k) / total * 100, 2) for k in range(8)]


def dropball_rtp() -> float:
    weights = dropball_probabilities()
    return round(
        sum(weight / 100 * DROPBALL_BUCKETS[index] for index, weight in enumerate(weights)),
        4,
    )


def _dropball_path(decisions: list[int]) -> list[dict[str, float]]:
    """핀을 하나씩 통과한 실제 위치를 그대로 궤적으로 돌려줍니다.

    마지막 좌표는 반드시 도착 칸 중심(x = 6.25 + index×12.5)과 일치하므로,
    화면에서 구슬이 멈춘 칸과 정산 배율이 어긋나지 않습니다.
    """
    x = 50.0
    path: list[dict[str, float]] = [{"x": 50.0, "y": 0.0}]
    for row, direction in enumerate(decisions, start=1):
        # 핀에 부딪히는 지점
        path.append({"x": round(x, 2), "y": round(8 + (row - 1) * (78 / DROPBALL_ROWS), 2)})
        x += direction * 6.25
        # 핀을 통과해 다음 위치
        path.append({"x": round(x, 2), "y": round(8 + row * (78 / DROPBALL_ROWS), 2)})
    bucket_index = int(round((x - 6.25) / 12.5))
    path.append({"x": round(6.25 + bucket_index * 12.5, 2), "y": 92.0})
    return path


def drop_ball(wager: int, rng: random.Random | None = None) -> dict[str, Any]:
    """핀볼 1회. 결과(칸)와 궤적을 같은 난수에서 함께 만듭니다."""
    rng = rng or random.SystemRandom()
    decisions = [1 if rng.random() >= 0.5 else -1 for _ in range(DROPBALL_ROWS)]
    path = _dropball_path(decisions)
    bucket_index = int(round((path[-1]["x"] - 6.25) / 12.5))
    multiplier = DROPBALL_BUCKETS[bucket_index]
    payout = wager * multiplier
    return {
        "decisions": decisions,
        "path": path,
        "bucket_index": bucket_index,
        "bucket_label": DROPBALL_LABELS[bucket_index],
        "buckets": list(DROPBALL_BUCKETS),
        "multiplier": multiplier,
        "payout": payout,
        "net": payout - wager,
        "hit": multiplier > 1,
    }


# ---------------------------------------------------------------------------
# 동물 상자 러닝 배틀 (도전/멈춤)
# ---------------------------------------------------------------------------

RUNNER_BOXES = 5
RUNNER_BUST_RATE = 0.30
# 상자를 n개 통과했을 때의 배율. 5개를 모두 통과하면 자동 정산됩니다.
RUNNER_MULTIPLIERS: tuple[float, ...] = (1.3, 1.9, 2.8, 4.0, 5.8)
RUNNER_ANIMALS: tuple[str, ...] = ("고양이", "강아지", "여우", "토끼")
RUNNER_SESSION_SECONDS = 30 * 60


def runner_payout(wager: int, boxes: int) -> int:
    """n개 통과 시 정산 포인트. 소수 배율은 반올림합니다."""
    if boxes <= 0:
        return 0
    multiplier = RUNNER_MULTIPLIERS[min(boxes, RUNNER_BOXES) - 1]
    return int(math.floor(wager * multiplier + 0.5))


def runner_rtp() -> float:
    """'n번 상자에서 멈추기' 전략 중 가장 좋은 환수율."""
    return round(
        max(
            (1 - RUNNER_BUST_RATE) ** boxes * runner_payout(100, boxes) / 100
            for boxes in range(1, RUNNER_BOXES + 1)
        ),
        4,
    )


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def _sign(payload: str, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), payload.encode("ascii"), hashlib.sha256).hexdigest()


def create_runner_session(
    nickname: str,
    wager: int,
    animal: str,
    secret: str,
    *,
    now: float | None = None,
    account_key: str | None = None,
) -> dict[str, Any]:
    """참가 시점의 상태를 서명 토큰으로 돌려줍니다(서버 상태 저장 없이 진행).

    `account_key`는 인증 계정의 고유 키입니다. 세션 소유자를 닉네임 문자열이
    아니라 계정으로 확인해, 닉네임을 바꾸거나 같은 닉네임을 쓰는 다른 계정이
    남의 게임을 정산하지 못하게 합니다.
    """
    if not secret:
        raise ValueError("runner session secret is empty")
    issued = int(now if now is not None else time.time())
    state = {
        "v": 1,
        "n": nickname,
        "w": int(wager),
        "a": animal if animal in RUNNER_ANIMALS else RUNNER_ANIMALS[0],
        "s": 0,
        "i": issued,
        "j": secrets.token_hex(4),
    }
    if account_key:
        state["u"] = account_key
    body = _b64(json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    token = f"{body}.{_sign(body, secret)}"
    return {
        "session": token,
        "boxes": RUNNER_BOXES,
        "opened": 0,
        "bust_rate": RUNNER_BUST_RATE,
        "multipliers": list(RUNNER_MULTIPLIERS),
        "next_multiplier": RUNNER_MULTIPLIERS[0],
        "payout_if_cashout": 0,
        "wager": wager,
        "animal": state["a"],
    }


def read_runner_session(token: str, secret: str, *, now: float | None = None) -> dict[str, Any]:
    """토큰 위·변조와 만료를 확인하고 상태를 돌려줍니다."""
    if not secret:
        raise ValueError("runner session secret is empty")
    try:
        body, signature = token.split(".", 1)
    except ValueError as exc:
        raise ValueError("세션 형식이 올바르지 않습니다.") from exc
    if not hmac.compare_digest(signature, _sign(body, secret)):
        raise ValueError("세션 서명이 올바르지 않습니다.")
    try:
        state = json.loads(_unb64(body))
    except (ValueError, json.JSONDecodeError) as exc:
        raise ValueError("세션을 읽을 수 없습니다.") from exc
    if not isinstance(state, dict) or state.get("v") != 1:
        raise ValueError("지원하지 않는 세션입니다.")
    current = now if now is not None else time.time()
    if current - float(state.get("i") or 0) > RUNNER_SESSION_SECONDS:
        raise ValueError("세션이 만료되었습니다. 다시 참가해 주세요.")
    return state


def _runner_state_payload(state: dict[str, Any], secret: str) -> dict[str, Any]:
    body = _b64(json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    opened = int(state["s"])
    return {
        "session": f"{body}.{_sign(body, secret)}",
        "opened": opened,
        "boxes": RUNNER_BOXES,
        "bust_rate": RUNNER_BUST_RATE,
        "multipliers": list(RUNNER_MULTIPLIERS),
        "next_multiplier": (
            RUNNER_MULTIPLIERS[opened] if opened < RUNNER_BOXES else None
        ),
        "payout_if_cashout": runner_payout(int(state["w"]), opened),
        "wager": int(state["w"]),
        "animal": state["a"],
    }


def open_runner_box(
    token: str,
    secret: str,
    *,
    now: float | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """상자 하나를 엽니다. 폭탄이면 게임 오버, 마지막 상자면 자동 정산."""
    state = read_runner_session(token, secret, now=now)
    rng = rng or random.SystemRandom()
    opened = int(state["s"])
    if opened >= RUNNER_BOXES:
        raise ValueError("이미 모든 상자를 열었습니다.")

    if rng.random() < RUNNER_BUST_RATE:
        wager = int(state["w"])
        return {
            "result": "bust",
            "session": None,
            "opened": opened + 1,
            "boxes": RUNNER_BOXES,
            "multiplier": 0,
            "payout": 0,
            "net": -wager,
            "wager": wager,
            "animal": state["a"],
            "bust_rate": RUNNER_BUST_RATE,
            "multipliers": list(RUNNER_MULTIPLIERS),
            "next_multiplier": None,
            "payout_if_cashout": 0,
            "auto_cashout": False,
        }

    next_state = {**state, "s": opened + 1}
    payload = _runner_state_payload(next_state, secret)
    finished = next_state["s"] >= RUNNER_BOXES
    payout = payload["payout_if_cashout"] if finished else 0
    return {
        "result": "safe",
        "multiplier": RUNNER_MULTIPLIERS[next_state["s"] - 1],
        "payout": payout,
        "net": payout - int(state["w"]) if finished else 0,
        "auto_cashout": finished,
        **payload,
    }


def cashout_runner(
    token: str, secret: str, *, now: float | None = None
) -> dict[str, Any]:
    """지금 멈추고 정산합니다."""
    state = read_runner_session(token, secret, now=now)
    opened = int(state["s"])
    if opened < 1:
        raise ValueError("아직 상자를 열지 않았습니다.")
    payout = runner_payout(int(state["w"]), opened)
    return {
        "result": "cashout",
        "opened": opened,
        "multiplier": RUNNER_MULTIPLIERS[opened - 1],
        "payout": payout,
        "net": payout - int(state["w"]),
        "session": None,
        "wager": int(state["w"]),
        "animal": state["a"],
    }


# ---------------------------------------------------------------------------
# 클래식 블랙잭 21 (규칙·덱·손패 계산)
#
# 52장 덱, 딜러는 17에서 멈춤(S17), 블랙잭 3:2, 첫 두 장에서만 더블 다운.
# 세션 상태(덱·손패)는 `app/services/blackjack.py`가 서버 메모리에 보관하고,
# 이 모듈은 확률·규칙 계산만 담당합니다(다른 게임과 같은 원칙).
# ---------------------------------------------------------------------------

BLACKJACK_SUITS: tuple[str, ...] = ("♠", "♥", "♦", "♣")
BLACKJACK_RANKS: tuple[str, ...] = (
    "A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K",
)
BLACKJACK_MIN_WAGER = 1
BLACKJACK_MAX_WAGER = TECHNICAL_MAX_WAGER
BLACKJACK_DEALER_STANDS_ON = 17
BLACKJACK_SESSION_SECONDS = 30 * 60
BLACKJACK_MAX_OPEN_SESSIONS = 5


def card_value(rank: str) -> int:
    """에이스는 11로 계산하고, 손패 합계에서 필요하면 1로 낮춥니다."""
    if rank == "A":
        return 11
    if rank in ("10", "J", "Q", "K"):
        return 10
    return int(rank)


def make_card(rank: str, suit: str = "♠") -> dict[str, Any]:
    return {"rank": rank, "suit": suit, "value": card_value(rank)}


def build_deck(rng: random.Random | None = None) -> list[dict[str, Any]]:
    """52장 덱을 만들어 섞습니다(마지막 원소부터 뽑습니다)."""
    rng = rng or random.SystemRandom()
    deck = [make_card(rank, suit) for suit in BLACKJACK_SUITS for rank in BLACKJACK_RANKS]
    rng.shuffle(deck)
    return deck


def hand_total(cards: list[dict[str, Any]]) -> tuple[int, bool]:
    """(합계, 소프트 여부). 숨김 카드(value 0)는 합계에서 제외합니다."""
    total = 0
    aces = 0
    for card in cards:
        if card.get("hidden"):
            continue
        value = int(card.get("value") or 0)
        total += value
        if card.get("rank") == "A":
            aces += 1
    soft = False
    while total > 21 and aces:
        total -= 10
        aces -= 1
        soft = True
    if aces and total <= 21:
        # 에이스를 11로 세고 있는 상태 = 소프트 핸드
        soft = True
    return total, soft


def is_blackjack(cards: list[dict[str, Any]]) -> bool:
    return len(cards) == 2 and hand_total(cards)[0] == 21


def blackjack_return(bet: int, result: str) -> int:
    """정산 시 돌려줄 칩 총액(베팅 원금 포함)."""
    bet = max(0, int(bet))
    if result == "blackjack":
        return bet + (bet * 3) // 2
    if result == "win":
        return bet * 2
    if result == "push":
        return bet
    return 0  # lose / bust


# ---------------------------------------------------------------------------
# 하이로우 세븐 (기준 카드 + 다음 카드)
# ---------------------------------------------------------------------------

# A(1)~K(13). A는 1로 계산합니다(가장 낮은 카드).
HIGHLOW_RANKS: tuple[int, ...] = tuple(range(1, 14))
HIGHLOW_SUITS: tuple[tuple[str, str], ...] = (
    ("♠", "black"),
    ("♥", "red"),
    ("♦", "red"),
    ("♣", "black"),
)
HIGHLOW_RANK_LABELS: dict[int, str] = {1: "A", 11: "J", 12: "Q", 13: "K"}
HIGHLOW_MAX_WAGER = TECHNICAL_MAX_WAGER
HIGHLOW_MIN_WAGER = 1
HIGHLOW_SESSION_SECONDS = 30 * 60
HIGHLOW_MAX_OPEN_SESSIONS = 5
# 같은 숫자가 나오면 베팅의 절반을 돌려주는 푸시.
HIGHLOW_TIE_PUSH = 0.5
# 럭키 7(다음 카드가 정확히 7) 배당.
HIGHLOW_SEVEN_MULTIPLIER = 10.0
# 기준 카드 7에서 하이/로우가 1.90배가 되는 환수율.
HIGHLOW_TARGET_RTP = 0.924
# 연승 보너스: 하이/로우를 연속 적중하면 +0.05배.
# (기준 카드 1·13처럼 적중 확률이 94%인 판에서도 환수율이 100%를 넘지 않게 한 단계로 제한합니다.)
HIGHLOW_STREAK_STEP = 0.05
HIGHLOW_STREAK_CAP = 0.05
HIGHLOW_CARD_COUNT = len(HIGHLOW_RANKS) * len(HIGHLOW_SUITS)


def highlow_rank_label(value: int) -> str:
    return HIGHLOW_RANK_LABELS.get(int(value), str(int(value)))


def highlow_probabilities(base_value: int) -> dict[str, float]:
    """기준 카드가 주어졌을 때 다음 카드의 하이/로우/같은 숫자 확률."""
    value = int(base_value)
    remaining = HIGHLOW_CARD_COUNT - 1  # 기준 카드 한 장은 덱에서 빠져 있습니다.
    higher = (len(HIGHLOW_RANKS) - value) * len(HIGHLOW_SUITS)
    lower = (value - 1) * len(HIGHLOW_SUITS)
    tie = len(HIGHLOW_SUITS) - 1
    return {
        "high": round(higher / remaining, 4),
        "low": round(lower / remaining, 4),
        "tie": round(tie / remaining, 4),
        "seven": round(len(HIGHLOW_SUITS) / remaining, 4),
    }


def highlow_multiplier(base_value: int, side: str) -> float | None:
    """기준 카드·방향별 자동 배당(원금 포함). 확률 0이면 None."""
    probabilities = highlow_probabilities(base_value)
    chance = probabilities.get(side)
    if not chance:
        return None
    # 같은 숫자 푸시(50%) 몫을 제외한 뒤, 남은 환수율을 적중 확률로 나눕니다.
    value = (HIGHLOW_TARGET_RTP - HIGHLOW_TIE_PUSH * probabilities["tie"]) / chance
    return round(max(0.0, value), 2)


def highlow_paytable(base_value: int) -> dict[str, float | None]:
    return {
        "high": highlow_multiplier(base_value, "high"),
        "low": highlow_multiplier(base_value, "low"),
    }


def highlow_streak_bonus(streak: int) -> float:
    steps = min(max(int(streak), 0), int(HIGHLOW_STREAK_CAP / HIGHLOW_STREAK_STEP))
    return round(steps * HIGHLOW_STREAK_STEP, 2)


def highlow_payout(wager: int, multiplier: float) -> int:
    """원금 포함 배당을 칩 단위로 반올림합니다(0.5칩은 올림)."""
    return max(0, int(float(wager) * float(multiplier) + 0.5))


def highlow_tie_payout(wager: int) -> int:
    return max(0, int(wager) // 2)


def highlow_rtp(base_value: int = 7, streak: int = 0) -> float:
    """공개 배당표 기준 환수율(고를 수 있는 방향의 평균)."""
    probabilities = highlow_probabilities(base_value)
    table = highlow_paytable(base_value)
    bonus = highlow_streak_bonus(streak)
    total = 0.0
    sides = 0
    for side in ("high", "low"):
        multiplier = table[side]
        chance = probabilities[side]
        if multiplier is None or not chance:
            continue
        total += chance * (multiplier + bonus) + HIGHLOW_TIE_PUSH * probabilities["tie"]
        sides += 1
    return round(total / sides, 4) if sides else 0.0


def highlow_seven_rtp() -> float:
    # 다음 카드가 7일 확률(기준 카드가 7이면 3/51, 아니면 4/51)의 평균.
    chance = len(HIGHLOW_SUITS) / HIGHLOW_CARD_COUNT
    return round(chance * HIGHLOW_SEVEN_MULTIPLIER, 4)


# ---------------------------------------------------------------------------
# 홀짝 주사위 (1d6 / 1~100)
# ---------------------------------------------------------------------------

ODDEVEN_MIN_WAGER = 1
ODDEVEN_MAX_WAGER = TECHNICAL_MAX_WAGER
# 홀·짝은 정확히 50%이므로 1.88배면 환수율 94.0%(하우스 엣지 6.0%)입니다.
ODDEVEN_PAYOUT = 1.88
ODDEVEN_MODE_D6 = "d6"
ODDEVEN_MODE_HUNDRED = "hundred"
ODDEVEN_MODES: dict[str, int] = {ODDEVEN_MODE_D6: 6, ODDEVEN_MODE_HUNDRED: 100}
ODDEVEN_PICKS: tuple[str, ...] = ("odd", "even")


def oddeven_rtp() -> float:
    """홀/짝 50% × 1.88배."""
    return round(0.5 * ODDEVEN_PAYOUT, 4)


def oddeven_parity(value: int) -> str:
    return "odd" if int(value) % 2 else "even"


def roll_oddeven(
    wager: int,
    pick: str,
    mode: str = ODDEVEN_MODE_D6,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """홀/짝을 고르고 숫자 하나를 뽑아 정산합니다(원금 포함 배당)."""
    rng = rng or random.SystemRandom()
    choice = str(pick or "").strip().lower()
    if choice not in ODDEVEN_PICKS:
        raise ValueError("홀(odd) 또는 짝(even) 중에서 골라 주세요.")
    selected_mode = str(mode or ODDEVEN_MODE_D6).strip().lower()
    if selected_mode not in ODDEVEN_MODES:
        raise ValueError("주사위(d6) 또는 1~100(hundred) 중에서 골라 주세요.")
    sides = ODDEVEN_MODES[selected_mode]
    number = rng.randint(1, sides)
    landed = oddeven_parity(number)
    win = landed == choice
    payout = fixed_payout(wager, ODDEVEN_PAYOUT) if win else 0
    labels = {"odd": "홀", "even": "짝"}
    return {
        "mode": selected_mode,
        "sides": sides,
        "number": number,
        "parity": landed,
        "picked": choice,
        "picked_label": labels[choice],
        "landed_label": labels[landed],
        "result": "win" if win else "lose",
        "multiplier": ODDEVEN_PAYOUT if win else 0.0,
        "payout": payout,
        "net": payout - int(wager),
    }


# ---------------------------------------------------------------------------
# 주사위 대전 (내 2d6 vs 딜러 2d6)
# ---------------------------------------------------------------------------

DICEDUEL_MIN_WAGER = 1
DICEDUEL_MAX_WAGER = TECHNICAL_MAX_WAGER
# 승리 1.88배 · 무승부 1.0배(원금 환급).
DICEDUEL_WIN_PAYOUT = 1.88
DICEDUEL_DRAW_PAYOUT = 1.0


def _two_dice_distribution() -> list[float]:
    """2d6 합(2~12)의 확률. 36가지 조합의 삼각분포입니다."""
    counts = [6 - abs(total - 7) for total in range(2, 13)]
    return [count / 36 for count in counts]


def diceduel_probabilities() -> dict[str, float]:
    """양쪽이 같은 2d6 분포로 굴릴 때의 승/무/패 확률."""
    distribution = _two_dice_distribution()
    draws = sum(chance * chance for chance in distribution)
    win = (1 - draws) / 2
    return {
        "win": round(win, 4),
        "draw": round(draws, 4),
        "lose": round(win, 4),
    }


def diceduel_rtp() -> float:
    chances = diceduel_probabilities()
    return round(
        chances["win"] * DICEDUEL_WIN_PAYOUT + chances["draw"] * DICEDUEL_DRAW_PAYOUT,
        4,
    )


def _roll_two(rng: random.Random) -> list[int]:
    return [rng.randint(1, 6), rng.randint(1, 6)]


def roll_diceduel(wager: int, rng: random.Random | None = None) -> dict[str, Any]:
    """플레이어와 딜러가 각각 2d6을 굴려 합계를 비교합니다."""
    rng = rng or random.SystemRandom()
    player_dice = _roll_two(rng)
    dealer_dice = _roll_two(rng)
    player_total = sum(player_dice)
    dealer_total = sum(dealer_dice)
    if player_total > dealer_total:
        result, multiplier = "win", DICEDUEL_WIN_PAYOUT
    elif player_total == dealer_total:
        result, multiplier = "draw", DICEDUEL_DRAW_PAYOUT
    else:
        result, multiplier = "lose", 0.0
    payout = fixed_payout(wager, multiplier) if multiplier else 0
    return {
        "player_dice": player_dice,
        "dealer_dice": dealer_dice,
        "player_total": player_total,
        "dealer_total": dealer_total,
        "result": result,
        "multiplier": multiplier,
        "payout": payout,
        "net": payout - int(wager),
    }


def fixed_payout(wager: int, multiplier: float) -> int:
    """원금 포함 배당을 칩 단위로 반올림합니다(0.5칩은 올림)."""
    return max(0, int(float(wager) * float(multiplier) + 0.5))


# ---------------------------------------------------------------------------
# 공개 규칙(관리자 화면·앱이 함께 사용)
# ---------------------------------------------------------------------------

GAME_RULES: dict[str, dict[str, Any]] = {
    "slot777": {
        "name": "9칸 일확천금 777",
        "max_wager": MAX_WAGER,
        "max_wager_by_balance": True,
        "all_in": True,
        "daily_wager_cap": None,
        "rtp": slot_rtp(),
        "paytable": dict(SLOT_PAYTABLE),
        "notice": "당첨 보드 15% · 배당 2·4·6·8·12배(심볼별) · 환수율 96%",
        "probabilities": {"당첨 보드": 15, "꽝 보드": 85},
    },
    "dropball": {
        "name": "드랍볼 곱하기 파이낸스",
        "max_wager": MAX_WAGER,
        "max_wager_by_balance": True,
        "all_in": True,
        "daily_wager_cap": None,
        "rtp": dropball_rtp(),
        "buckets": list(DROPBALL_BUCKETS),
        "rows": DROPBALL_ROWS,
        "notice": "핀 7단 좌/우 50% · 8칸 배율 12·4·1·0·0·1·4·12배 · 환수율 95.3%",
        "probabilities": {
            DROPBALL_LABELS[index]: dropball_probabilities()[index] for index in range(8)
        },
    },
    "runner": {
        "name": "동물 상자 러닝 배틀",
        "max_wager": MAX_WAGER,
        "max_wager_by_balance": True,
        "all_in": True,
        "daily_wager_cap": None,
        "rtp": runner_rtp(),
        "bust_rate": RUNNER_BUST_RATE,
        "multipliers": list(RUNNER_MULTIPLIERS),
        "notice": "상자마다 폭탄 30% · 도전/멈춤 선택 · 5개 통과 시 자동 정산 · 환수율 96~97%",
        "probabilities": {"폭탄": 30, "안전": 70},
    },
    "blackjack": {
        "name": "클래식 블랙잭 21",
        "max_wager": BLACKJACK_MAX_WAGER,
        "max_wager_by_balance": True,
        "all_in": True,
        "min_wager": BLACKJACK_MIN_WAGER,
        "daily_wager_cap": None,
        "rtp": 0.994,
        "dealer_stands_on": BLACKJACK_DEALER_STANDS_ON,
        "blackjack_payout": "3:2",
        "double_down": "첫 두 장에서만, 베팅 2배",
        "session_seconds": BLACKJACK_SESSION_SECONDS,
        "notice": "52장 덱 · 딜러 17에서 멈춤 · 블랙잭 3:2 · 더블 다운 · 칩 전용",
        "probabilities": {"내추럴 블랙잭": 4.83},
    },
    "oddeven": {
        "name": "홀짝 주사위",
        "max_wager": ODDEVEN_MAX_WAGER,
        "max_wager_by_balance": True,
        "all_in": True,
        "min_wager": ODDEVEN_MIN_WAGER,
        "daily_wager_cap": None,
        "rtp": oddeven_rtp(),
        "payout": ODDEVEN_PAYOUT,
        "modes": {
            "d6": "1~6 주사위 1개",
            "hundred": "1~100 숫자 1개",
        },
        "notice": "홀/짝 50% · 적중 시 1.88배 · 환수율 94.0%",
        "probabilities": {"홀": 50, "짝": 50},
    },
    "diceduel": {
        "name": "주사위 대전",
        "max_wager": DICEDUEL_MAX_WAGER,
        "max_wager_by_balance": True,
        "all_in": True,
        "min_wager": DICEDUEL_MIN_WAGER,
        "daily_wager_cap": None,
        "rtp": diceduel_rtp(),
        "win_payout": DICEDUEL_WIN_PAYOUT,
        "draw_payout": DICEDUEL_DRAW_PAYOUT,
        "notice": (
            "내 2d6 vs 딜러 2d6 · 승리 1.88배 · 무승부는 원금 환급 · 환수율 94.7%"
        ),
        "probabilities": {
            "승리": round(diceduel_probabilities()["win"] * 100, 2),
            "무승부": round(diceduel_probabilities()["draw"] * 100, 2),
            "패배": round(diceduel_probabilities()["lose"] * 100, 2),
        },
    },
    "highlow": {
        "name": "하이로우 세븐",
        "max_wager": HIGHLOW_MAX_WAGER,
        "max_wager_by_balance": True,
        "all_in": True,
        "min_wager": HIGHLOW_MIN_WAGER,
        "daily_wager_cap": None,
        "rtp": highlow_rtp(7),
        "base_rtp": HIGHLOW_TARGET_RTP,
        "seven_payout": HIGHLOW_SEVEN_MULTIPLIER,
        "seven_rtp": highlow_seven_rtp(),
        "tie_push": HIGHLOW_TIE_PUSH,
        "streak_bonus": {"step": HIGHLOW_STREAK_STEP, "cap": HIGHLOW_STREAK_CAP},
        "session_seconds": HIGHLOW_SESSION_SECONDS,
        "paytable_by_base": {
            str(value): highlow_paytable(value) for value in HIGHLOW_RANKS
        },
        "notice": (
            "기준 카드에 따라 하이/로우 배당이 자동으로 바뀝니다(기준 7에서 1.90배) · "
            "같은 숫자는 베팅의 50% 환급 · 7 적중 10배 · 칩 전용"
        ),
        "probabilities": {"같은 숫자": round(3 / 51 * 100, 2)},
    },
}
