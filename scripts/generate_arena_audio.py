#!/usr/bin/env python3
"""(사용 중단 · 참고용) 아레나 전투 BGM·타격음 WAV를 합성하던 스크립트.

2026-12 이후 게임 오디오는 **CC0 실사 에셋**(Kenney · OpenGameArt)으로 교체되었습니다.
지금 앱이 쓰는 파일과 출처는 `insight_now_app/assets/audio/CREDITS.md`,
재생 코드는 `insight_now_app/lib/services/game_audio.dart`를 보세요.
이 스크립트가 만드는 WAV는 더 이상 번들되지 않습니다(용량만 차지합니다).

아래 설명은 당시 기록입니다.

아레나 전투 BGM·타격음 WAV를 파이썬 표준 라이브러리만으로 합성합니다.

저작권 걱정이 없는 **순수 신스(레트로 칩튠)** 음원을 직접 작곡해 만듭니다.
외부 샘플이나 라이브러리를 쓰지 않으므로 상업 배포에도 문제가 없습니다.

사용
    python3 scripts/generate_arena_audio.py                 # 기본: insight_now_app/assets/audio
    python3 scripts/generate_arena_audio.py --out /tmp/audio

만들어지는 파일(모두 22050Hz · 16bit · 모노 PCM WAV)
    bgm_stage_normal.wav  경쾌한 일반 스테이지·연습 전투 BGM(8초 루프)
    bgm_stage_boss.wav    10층마다 보스전 긴박한 BGM(8초 루프)
    bgm_pvp.wav           PvP 유저 대전 BGM(8초 루프)
    sfx_hit.wav           일반 타격음
    sfx_crit.wav          치명타·스킬 타격음
    sfx_boss_intro.wav    보스 등장 경고음
    sfx_victory.wav       승리 효과음
    sfx_defeat.wav        패배 효과음

모든 파형은 위상 누적(phase accumulation)으로 계산해 잡음 없는 깨끗한 루프를 만들고,
배음이 많은 톱니·사각파는 살짝 로우패스해 모바일 스피커에서 거슬리지 않게 했습니다.
"""

from __future__ import annotations

import argparse
import math
import os
import random
import struct
import wave

SR = 22050
PEAK = 0.82


# ---------------------------------------------------------------------------
# 기본 파형
# ---------------------------------------------------------------------------

def _saw(phase: float) -> float:
    return 2.0 * (phase - math.floor(phase + 0.5))


def _square(phase: float, duty: float = 0.5) -> float:
    return 1.0 if (phase % 1.0) < duty else -1.0


def _triangle(phase: float) -> float:
    frac = phase % 1.0
    return 4.0 * abs(frac - 0.5) - 1.0


def _sine(phase: float) -> float:
    return math.sin(2.0 * math.pi * (phase % 1.0))


def _adsr(t: float, length: float, attack: float, decay: float, sustain: float, release: float) -> float:
    """아주 짧은 어택 → 감쇠 → 서스테인 → 릴리즈 엔벨로프."""
    if t < 0 or t > length:
        return 0.0
    if t < attack:
        return t / max(1e-6, attack)
    if t < attack + decay:
        return 1.0 - (1.0 - sustain) * ((t - attack) / max(1e-6, decay))
    tail_start = max(attack + decay, length - release)
    if t >= tail_start:
        return sustain * max(0.0, (length - t) / max(1e-6, length - tail_start))
    return sustain


class Buffer:
    """모노 샘플 버퍼(±1 범위로 유지)."""

    def __init__(self, seconds: float) -> None:
        self.samples = [0.0] * int(SR * seconds)

    def add(self, start: float, data: list[float], gain: float = 1.0) -> None:
        offset = int(start * SR)
        for index, value in enumerate(data):
            position = offset + index
            if 0 <= position < len(self.samples):
                self.samples[position] += value * gain

    def normalize(self, peak: float = PEAK) -> None:
        top = max((abs(value) for value in self.samples), default=0.0)
        if top <= 0:
            return
        scale = peak / top
        for index, value in enumerate(self.samples):
            self.samples[index] = max(-1.0, min(1.0, value * scale))

    def fade_edges(self, seconds: float = 0.012) -> None:
        """루프 이음매의 딱 소리를 없애기 위해 양끝을 아주 짧게 페이드합니다."""
        count = min(len(self.samples) // 2, int(seconds * SR))
        for index in range(count):
            factor = index / max(1, count)
            self.samples[index] *= factor
            self.samples[-1 - index] *= factor

    def write(self, path: str) -> None:
        frames = bytearray()
        for value in self.samples:
            frames += struct.pack("<h", int(max(-1.0, min(1.0, value)) * 32767))
        with wave.open(path, "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(SR)
            handle.writeframes(bytes(frames))


# ---------------------------------------------------------------------------
# 악기
# ---------------------------------------------------------------------------

def _lowpass(data: list[float], cutoff: float = 0.35) -> list[float]:
    """1차 IIR 로우패스 — 톱니·사각파의 거친 고음을 부드럽게."""
    out: list[float] = []
    previous = 0.0
    for value in data:
        previous = previous + cutoff * (value - previous)
        out.append(previous)
    return out


def bass_note(freq: float, seconds: float, gain: float = 0.5) -> list[float]:
    count = int(SR * seconds)
    phase = 0.0
    step = freq / SR
    out: list[float] = []
    for index in range(count):
        t = index / SR
        phase += step
        env = _adsr(t, seconds, 0.004, 0.05, 0.72, 0.03)
        out.append(_triangle(phase) * env * gain)
    return out


def lead_note(freq: float, seconds: float, gain: float = 0.3, duty: float = 0.5) -> list[float]:
    count = int(SR * seconds)
    phase = 0.0
    step = freq / SR
    out: list[float] = []
    for index in range(count):
        t = index / SR
        phase += step
        env = _adsr(t, seconds, 0.006, 0.07, 0.6, 0.05)
        out.append(_square(phase, duty) * env * gain)
    return _lowpass(out, 0.5)


def arp_note(freq: float, seconds: float, gain: float = 0.20) -> list[float]:
    count = int(SR * seconds)
    phase = 0.0
    step = freq / SR
    out: list[float] = []
    for index in range(count):
        t = index / SR
        phase += step
        env = _adsr(t, seconds, 0.003, 0.08, 0.35, 0.02)
        out.append(_saw(phase) * env * gain)
    return _lowpass(out, 0.28)


def pad_note(freq: float, seconds: float, gain: float = 0.16) -> list[float]:
    count = int(SR * seconds)
    out: list[float] = []
    for index in range(count):
        t = index / SR
        env = _adsr(t, seconds, 0.25, 0.2, 0.85, 0.25)
        wave_value = 0.6 * _sine(freq * t) + 0.4 * _sine(freq * 2.0 * t + 0.3)
        out.append(wave_value * env * gain)
    return out


def kick(seconds: float = 0.16, gain: float = 0.55) -> list[float]:
    count = int(SR * seconds)
    out: list[float] = []
    phase = 0.0
    for index in range(count):
        t = index / SR
        freq = 130.0 * math.exp(-t * 26.0) + 42.0
        phase += freq / SR
        env = math.exp(-t * 18.0)
        out.append(_sine(phase) * env * gain)
    return out


def snare(seconds: float = 0.14, gain: float = 0.30, seed: int = 7) -> list[float]:
    rng = random.Random(seed)
    count = int(SR * seconds)
    out: list[float] = []
    phase = 0.0
    for index in range(count):
        t = index / SR
        phase += 180.0 / SR
        env = math.exp(-t * 30.0)
        noise = rng.uniform(-1.0, 1.0)
        out.append((0.55 * noise + 0.45 * _sine(phase)) * env * gain)
    return out


def hat(seconds: float = 0.05, gain: float = 0.12, seed: int = 11) -> list[float]:
    rng = random.Random(seed)
    count = int(SR * seconds)
    out: list[float] = []
    previous = 0.0
    for index in range(count):
        t = index / SR
        noise = rng.uniform(-1.0, 1.0)
        high = noise - previous
        previous = noise
        out.append(high * math.exp(-t * 60.0) * gain)
    return out


def metallic_ping(freqs: list[float], seconds: float, gain: float = 0.5) -> list[float]:
    count = int(SR * seconds)
    out: list[float] = []
    phases = [0.0 for _ in freqs]
    for index in range(count):
        t = index / SR
        mix = 0.0
        for slot, freq in enumerate(freqs):
            phases[slot] += freq / SR
            mix += _sine(phases[slot])
        env = math.exp(-t * (14.0 if seconds > 0.3 else 22.0))
        out.append((mix / max(1, len(freqs))) * env * gain)
    return out


def noise_burst(seconds: float, gain: float = 0.5, decay: float = 30.0, seed: int = 3) -> list[float]:
    rng = random.Random(seed)
    count = int(SR * seconds)
    out: list[float] = []
    previous = 0.0
    for index in range(count):
        t = index / SR
        noise = rng.uniform(-1.0, 1.0)
        shaped = 0.75 * noise + 0.25 * (noise - previous)
        previous = noise
        out.append(shaped * math.exp(-t * decay) * gain)
    return out


def sweep(start_freq: float, end_freq: float, seconds: float, gain: float = 0.4) -> list[float]:
    count = int(SR * seconds)
    out: list[float] = []
    phase = 0.0
    for index in range(count):
        t = index / SR
        ratio = index / max(1, count - 1)
        freq = start_freq * (end_freq / start_freq) ** ratio
        phase += freq / SR
        env = min(1.0, t / 0.05) * (1.0 - 0.85 * ratio)
        out.append(_saw(phase) * env * gain)
    return _lowpass(out, 0.30)


# ---------------------------------------------------------------------------
# 음이름 도우미
# ---------------------------------------------------------------------------

_NAMES = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}


def freq(note: str, octave: int) -> float:
    """예: freq('A', 3) = 220Hz."""
    return 440.0 * (2.0 ** ((_NAMES[note] + (octave - 4) * 12 - 9) / 12.0))


# ---------------------------------------------------------------------------
# BGM 작곡
# ---------------------------------------------------------------------------

def bgm_stage_normal() -> Buffer:
    """C장조 진행 I–V–vi–IV, 120BPM, 8초(4마디×2)."""
    beat = 0.5           # 120BPM 8분음 = 0.25s → 여기서는 4분음 0.5s
    bars = [
        (["C", "E", "G"], ["C", "G"]),
        (["G", "B", "D"], ["G", "D"]),
        (["A", "C", "E"], ["A", "E"]),
        (["F", "A", "C"], ["F", "C"]),
    ]
    buffer = Buffer(8.0)
    chord_len = 2.0
    for repeat in range(2):
        for bar_index, (triad, bass_pair) in enumerate(bars):
            start = repeat * 4.0 + bar_index
            # 베이스: 두 박씩
            buffer.add(start + 0.0, bass_note(freq(bass_pair[0], 2), beat * 2, 0.55))
            buffer.add(start + 1.0, bass_note(freq(bass_pair[1], 2), beat * 2, 0.5))
            # 리드: 8분음 아르페지오
            pattern = [triad[0], triad[1], triad[2], triad[1], triad[2], triad[0], triad[2], triad[1]]
            for step, note in enumerate(pattern):
                buffer.add(
                    start + step * (chord_len / 8.0),
                    lead_note(freq(note, 4), chord_len / 8.0 * 0.92, 0.26),
                )
            # 패드: 한 마디 화음을 길게
            for note in triad:
                buffer.add(start, pad_note(freq(note, 3), chord_len * 0.95, 0.05))
            # 드럼: 4분 킥 + 2·4박 스네어 + 8분 하이햇
            for beat_index in range(4):
                buffer.add(start + beat_index * beat, kick(0.16, 0.5))
                if beat_index % 2 == 1:
                    buffer.add(start + beat_index * beat, snare(0.14, 0.24))
                buffer.add(start + beat_index * beat + beat / 2, hat(0.05, 0.1))
    buffer.normalize(0.72)
    buffer.fade_edges(0.01)
    return buffer


def bgm_stage_boss() -> Buffer:
    """A단조, 132BPM, 긴장감 있는 8분 베이스 + 불협화음 리드, 8초."""
    buffer = Buffer(8.0)
    eighth = 0.227
    # Am - Am - F - E (긴장 → 해결 직전)
    roots = ["A", "A", "F", "E"]
    chords = [["A", "C", "E"], ["A", "C", "E"], ["F", "A", "C"], ["E", "G#", "B"]]
    for bar_index in range(4):
        start = bar_index * 2.0
        root = roots[bar_index]
        triad = chords[bar_index]
        # 몰아치는 8분 베이스
        for step in range(8):
            note = root if step % 2 == 0 else triad[1]
            buffer.add(start + step * eighth, bass_note(freq(note, 2), eighth * 0.9, 0.5))
        # 리드: 단조 아르페지오 + 반음 경과음
        lead_pattern = [triad[0], triad[2], triad[1], triad[0], triad[2], triad[1], triad[0], triad[2]]
        for step, note in enumerate(lead_pattern):
            buffer.add(
                start + step * eighth,
                lead_note(freq(note, 4), eighth * 0.8, 0.24, duty=0.25),
            )
        # 저음 패드(불협화음)
        buffer.add(start, pad_note(freq(triad[0], 3), 1.9, 0.07))
        buffer.add(start, pad_note(freq(triad[2], 3) * 1.06, 1.9, 0.05))
        # 드럼: 8분 킥, 2·4 스네어, 16분 하이햇
        for step in range(8):
            if step % 2 == 0:
                buffer.add(start + step * eighth, kick(0.15, 0.55))
            if step in (2, 6):
                buffer.add(start + step * eighth, snare(0.14, 0.28, seed=bar_index + 5))
            buffer.add(start + step * eighth + eighth / 2, hat(0.04, 0.09, seed=bar_index + 9))
    # 마지막 마디 끝에 경고성 상승 스윕
    buffer.add(7.2, sweep(180.0, 900.0, 0.8, 0.16))
    buffer.normalize(0.76)
    buffer.fade_edges(0.01)
    return buffer


def bgm_pvp() -> Buffer:
    """D단조, 126BPM, 통통 튀는 신스 + 당김음, 8초."""
    buffer = Buffer(8.0)
    eighth = 0.238
    progression = [
        ("D", ["D", "F", "A"]),
        ("A#", ["A#", "D", "F"]),
        ("F", ["F", "A", "C"]),
        ("C", ["C", "E", "G"]),
    ]
    for repeat in range(2):
        for bar_index, (root, triad) in enumerate(progression):
            start = repeat * 4.0 + bar_index
            # 당김음 베이스
            for step in (0, 3, 4, 6):
                buffer.add(start + step * eighth, bass_note(freq(root, 2), eighth * 0.85, 0.55))
            # 리드: 3화음 + 옥타브 도약
            pattern = [triad[0], triad[1], triad[2], triad[1], triad[2] * 1, triad[0], triad[1], triad[2]]
            for step, note in enumerate(pattern):
                octave = 4 if step % 4 != 2 else 5
                buffer.add(
                    start + step * eighth,
                    lead_note(freq(note, octave), eighth * 0.85, 0.22, duty=0.4),
                )
            for note in triad:
                buffer.add(start, pad_note(freq(note, 3), 1.9, 0.045))
            for step in range(8):
                if step in (0, 4):
                    buffer.add(start + step * eighth, kick(0.15, 0.52))
                if step in (2, 6):
                    buffer.add(start + step * eighth, snare(0.13, 0.26, seed=step + bar_index))
                buffer.add(start + step * eighth + eighth / 2, hat(0.04, 0.1, seed=step + 21))
    buffer.normalize(0.74)
    buffer.fade_edges(0.01)
    return buffer


# ---------------------------------------------------------------------------
# 효과음
# ---------------------------------------------------------------------------

def sfx_hit() -> Buffer:
    buffer = Buffer(0.20)
    buffer.add(0.0, noise_burst(0.14, 0.55, decay=42.0, seed=13))
    buffer.add(0.0, sweep(420.0, 120.0, 0.12, 0.35))
    buffer.normalize(0.8)
    buffer.fade_edges(0.004)
    return buffer


def sfx_crit() -> Buffer:
    buffer = Buffer(0.34)
    buffer.add(0.0, noise_burst(0.12, 0.45, decay=36.0, seed=17))
    buffer.add(0.0, metallic_ping([1180.0, 1620.0, 2310.0], 0.30, 0.42))
    buffer.add(0.02, sweep(900.0, 260.0, 0.18, 0.28))
    buffer.normalize(0.85)
    buffer.fade_edges(0.004)
    return buffer


def sfx_boss_intro() -> Buffer:
    buffer = Buffer(1.5)
    # 낮게 깔리는 럼블
    low = []
    phase = 0.0
    for index in range(int(SR * 1.4)):
        t = index / SR
        phase += (46.0 + 8.0 * math.sin(t * 3.0)) / SR
        low.append(_sine(phase) * (0.55 if t < 1.1 else max(0.0, 1.0 - (t - 1.1) / 0.3)) * 0.55)
    buffer.add(0.0, low)
    # 상승 경고 스윕 2회
    buffer.add(0.15, sweep(120.0, 700.0, 0.55, 0.30))
    buffer.add(0.70, sweep(160.0, 1000.0, 0.55, 0.34))
    buffer.add(1.15, metallic_ping([520.0, 780.0], 0.32, 0.30))
    buffer.normalize(0.82)
    buffer.fade_edges(0.01)
    return buffer


def sfx_victory() -> Buffer:
    buffer = Buffer(1.25)
    notes = [("C", 4), ("E", 4), ("G", 4), ("C", 5)]
    for index, (note, octave) in enumerate(notes):
        start = index * 0.13
        length = 0.45 if index == len(notes) - 1 else 0.16
        buffer.add(start, lead_note(freq(note, octave), length, 0.30, duty=0.4))
        buffer.add(start, bass_note(freq(note, octave - 2), length, 0.24))
    # 마지막 화음을 길게
    for note, octave in (("C", 5), ("E", 5), ("G", 5)):
        buffer.add(0.52, pad_note(freq(note, octave), 0.70, 0.14))
    buffer.add(0.52, hat(0.18, 0.10, seed=31))
    buffer.normalize(0.8)
    buffer.fade_edges(0.01)
    return buffer


def sfx_defeat() -> Buffer:
    buffer = Buffer(1.5)
    notes = [("A", 4), ("G", 4), ("F", 4), ("D", 3)]
    for index, (note, octave) in enumerate(notes):
        start = index * 0.24
        length = 0.75 if index == len(notes) - 1 else 0.26
        buffer.add(start, lead_note(freq(note, octave), length, 0.26, duty=0.3))
        buffer.add(start, bass_note(freq(note, octave - 1), length, 0.28))
    # 마지막 저음 여운
    buffer.add(0.72, pad_note(freq("D", 2), 0.75, 0.18))
    buffer.normalize(0.78)
    buffer.fade_edges(0.01)
    return buffer


FILES = {
    "bgm_stage_normal.wav": bgm_stage_normal,
    "bgm_stage_boss.wav": bgm_stage_boss,
    "bgm_pvp.wav": bgm_pvp,
    "sfx_hit.wav": sfx_hit,
    "sfx_crit.wav": sfx_crit,
    "sfx_boss_intro.wav": sfx_boss_intro,
    "sfx_victory.wav": sfx_victory,
    "sfx_defeat.wav": sfx_defeat,
}


def main() -> None:
    parser = argparse.ArgumentParser(description="아레나 BGM·효과음 WAV 생성")
    parser.add_argument(
        "--out",
        default=os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "insight_now_app",
            "assets",
            "audio",
        ),
        help="출력 폴더(기본: insight_now_app/assets/audio)",
    )
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)
    total = 0
    for name, builder in FILES.items():
        path = os.path.join(args.out, name)
        buffer = builder()
        buffer.write(path)
        size = os.path.getsize(path)
        total += size
        print(f"  {name:24s} {len(buffer.samples) / SR:5.2f}s  {size / 1024:7.1f} KB")
    print(f"합계 {total / 1024:.1f} KB → {args.out}")


if __name__ == "__main__":
    main()
