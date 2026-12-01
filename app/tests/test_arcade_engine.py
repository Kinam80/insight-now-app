"""포인트 아케이드 로직 검증.

실행: `python3 -m pytest app/tests/test_arcade_engine.py -q`
      (pytest가 없으면 `python3 app/tests/test_arcade_engine.py`로도 실행됩니다.)

검증 항목
1. 공개 확률표와 실제 결과 분포가 일치하는지 (시뮬레이션)
2. 환수율(RTP)이 실제 오락기 수준(95~97%)인지
3. 드랍볼 궤적의 마지막 좌표가 정산 배율 칸과 일치하는지
4. 슬롯 '당첨 보드'에만 당첨 줄이 있는지
5. 러닝 배틀 도전/멈춤 세션의 서명·만료·정산이 맞는지
"""

from __future__ import annotations

import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from app.services import arcade_engine as engine  # noqa: E402


def _rng(seed: int = 20261201) -> random.Random:
    return random.Random(seed)


def test_slot_rtp_matches_paytable() -> None:
    assert engine.slot_rtp() == 0.96
    assert sum(engine.SLOT_PAYTABLE.values()) == 32  # 평균 6.4배


def test_slot_board_distribution_and_lines() -> None:
    rng = _rng()
    rounds = 60000
    hits = 0
    for _ in range(rounds):
        result = engine.spin_slot(10, rng)
        board, line = result["board"], result["winning_line"]
        assert len(board) == 9
        if line:
            hits += 1
            assert len(line) == 3
            symbols = {board[index] for index in line}
            assert len(symbols) == 1, "당첨 줄은 같은 심볼 3개여야 합니다."
            assert result["multiplier"] == engine.SLOT_PAYTABLE[board[line[0]]]
            assert result["payout"] == 10 * result["multiplier"]
        else:
            assert not engine._slot_has_line(board), "꽝 보드에 당첨 줄이 있으면 안 됩니다."
            assert result["multiplier"] == 0
    rate = hits / rounds
    assert abs(rate - engine.SLOT_WIN_BOARD_RATE) < 0.01, f"당첨률 {rate:.3f}"


def test_slot_rtp_simulated() -> None:
    rng = _rng(7)
    rounds = 120000
    total = sum(engine.spin_slot(10, rng)["payout"] for _ in range(rounds))
    rtp = total / (rounds * 10)
    assert 0.93 <= rtp <= 0.99, f"시뮬레이션 RTP {rtp:.3f}"


def test_dropball_probabilities_sum_to_100() -> None:
    probs = engine.dropball_probabilities()
    assert len(probs) == 8
    assert abs(sum(probs) - 100) < 0.1
    assert probs[0] == probs[7] == 0.78
    assert probs[3] == probs[4] == 27.34


def test_dropball_path_always_lands_in_paid_bucket() -> None:
    rng = _rng(11)
    for _ in range(5000):
        result = engine.drop_ball(10, rng)
        path = result["path"]
        bucket = result["bucket_index"]
        # 궤적 마지막 좌표 = 도착 칸 중심
        assert abs(path[-1]["x"] - (6.25 + bucket * 12.5)) < 0.01
        assert path[-1]["y"] == 92.0
        assert result["multiplier"] == engine.DROPBALL_BUCKETS[bucket]
        assert result["bucket_label"] == engine.DROPBALL_LABELS[bucket]
        assert result["payout"] == 10 * result["multiplier"]
        # 궤적은 위에서 아래로 단조 증가
        ys = [point["y"] for point in path]
        assert ys == sorted(ys)
        assert len(path) == 1 + engine.DROPBALL_ROWS * 2 + 1


def test_dropball_rtp() -> None:
    assert engine.dropball_rtp() == 0.953
    rng = _rng(13)
    rounds = 120000
    total = sum(engine.drop_ball(10, rng)["payout"] for _ in range(rounds))
    rtp = total / (rounds * 10)
    assert 0.93 <= rtp <= 0.98, f"시뮬레이션 RTP {rtp:.3f}"


def test_dropball_bucket_distribution_is_binomial() -> None:
    rng = _rng(17)
    rounds = 80000
    counts = [0] * 8
    for _ in range(rounds):
        counts[engine.drop_ball(1, rng)["bucket_index"]] += 1
    expected = engine.dropball_probabilities()
    for index, count in enumerate(counts):
        share = count / rounds * 100
        assert abs(share - expected[index]) < 0.6, f"{index}번 칸 {share:.2f}% vs {expected[index]}%"


def test_runner_multiplier_schedule_and_rtp() -> None:
    assert engine.runner_payout(10, 1) == 13
    assert engine.runner_payout(10, 2) == 19
    assert engine.runner_payout(10, 3) == 28
    assert engine.runner_payout(10, 5) == 58
    assert engine.runner_payout(1, 1) == 1  # 반올림
    assert 0.95 <= engine.runner_rtp() <= 0.98


def test_runner_session_flow() -> None:
    secret = "test-secret"
    start = engine.create_runner_session("개미", 10, "여우", secret, now=1_000_000)
    assert start["opened"] == 0
    assert start["payout_if_cashout"] == 0
    token = start["session"]

    # 밀어붙이다 폭탄을 만나는 흐름과, 안전하게 정산하는 흐름 모두 확인
    rng = _rng(23)
    run_token = token
    for _ in range(engine.RUNNER_BOXES):
        step = engine.open_runner_box(run_token, secret, now=1_000_001, rng=rng)
        if step["result"] == "bust":
            assert step["net"] == -10
            assert step["session"] is None
            assert step["payout"] == 0
            break
        assert step["opened"] >= 1
        assert step["multiplier"] == engine.RUNNER_MULTIPLIERS[step["opened"] - 1]
        assert step["payout_if_cashout"] == engine.runner_payout(10, step["opened"])
        if step["auto_cashout"]:
            assert step["opened"] == engine.RUNNER_BOXES
            break
        run_token = step["session"]

    # 정산
    fresh = engine.create_runner_session("개미", 10, "고양이", secret, now=1_000_000)
    safe = engine.open_runner_box(fresh["session"], secret, now=1_000_001, rng=random.Random(1))
    if safe["result"] == "safe":
        cash = engine.cashout_runner(safe["session"], secret, now=1_000_002)
        assert cash["result"] == "cashout"
        assert cash["payout"] == engine.runner_payout(10, 1)
        assert cash["net"] == engine.runner_payout(10, 1) - 10


def test_runner_rejects_tampered_and_expired_session() -> None:
    secret = "test-secret"
    token = engine.create_runner_session("개미", 10, "고양이", secret, now=1_000_000)["session"]
    body, signature = token.split(".", 1)

    for bad in (f"{body}.deadbeef", "not-a-token", body):
        try:
            engine.read_runner_session(bad, secret, now=1_000_010)
        except ValueError:
            pass
        else:
            raise AssertionError(f"위조 토큰이 통과했습니다: {bad[:20]}")

    try:
        engine.read_runner_session(token, secret, now=1_000_000 + engine.RUNNER_SESSION_SECONDS + 1)
    except ValueError as exc:
        assert "만료" in str(exc)
    else:
        raise AssertionError("만료된 세션이 통과했습니다.")

    # 다른 비밀키로 서명한 토큰도 거부
    other = engine.create_runner_session("개미", 10, "고양이", "other-secret", now=1_000_000)["session"]
    try:
        engine.read_runner_session(other, secret, now=1_000_010)
    except ValueError:
        pass
    else:
        raise AssertionError("다른 키로 서명한 세션이 통과했습니다.")


def test_runner_cashout_requires_one_box() -> None:
    secret = "test-secret"
    token = engine.create_runner_session("개미", 10, "고양이", secret, now=1_000_000)["session"]
    try:
        engine.cashout_runner(token, secret, now=1_000_001)
    except ValueError:
        pass
    else:
        raise AssertionError("상자를 열지 않고 정산되었습니다.")


if __name__ == "__main__":
    failures = 0
    for name, func in sorted(globals().items()):
        if name.startswith("test_") and callable(func):
            try:
                func()
                print(f"PASS {name}")
            except AssertionError as exc:
                failures += 1
                print(f"FAIL {name}: {exc}")
    print("실패:", failures)
    sys.exit(1 if failures else 0)
