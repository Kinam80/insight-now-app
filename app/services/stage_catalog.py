"""아레나 스테이지 100단계 카탈로그 — 주식 테마 10구역 × 10층 + 101층부터 무한 도전.

이 모듈은 **순수 데이터와 계산식만** 담습니다. 칩 차감·도전권·저장은
`app/services/arena.py`의 스테이지 구간이 담당합니다(순환 import 방지).

구성
- 1~10층   동학개미 입문        (보스: 물타기 대왕 슬라임)
- 11~20층  테마주 광풍          (보스: 작전세력 두목)
- 21~30층  공매도 그림자        (보스: 무차입 공매도 기사)
- 31~40층  금리 인상의 숲       (보스: 매파 연준 골렘)
- 41~50층  실적 시즌 전장       (보스: 어닝쇼크 히드라)
- 51~60층  반도체 사이클        (보스: 재고폭탄 메카)
- 61~70층  환율 폭풍 해협       (보스: 킹달러 레비아탄)
- 71~80층  파생상품 미궁        (보스: 마진콜 사신)
- 81~90층  서킷브레이커 성채    (보스: 사이드카 타이탄)
- 91~100층 월스트리트 정상      (보스: 블랙스완 드래곤)
- 101층~   무한 도전(구역 · 적 · 보스 이름이 계속 이어지고 능력치가 계속 오릅니다)

능력치
- 층이 오를수록 공격·방어·체력·치명타가 올라갑니다(결정적 계산식이라 서버·앱이
  같은 값을 봅니다). 10층마다 보스는 같은 층 일반 적보다 훨씬 강합니다.
- 100층 위로는 성장 폭이 커져서, 장비를 끝까지 강화해도 언젠가는 막히도록 두었습니다.
"""

from __future__ import annotations

from typing import Any

# 설계된 스테이지 수(101층부터는 같은 규칙으로 무한히 이어집니다).
MAX_DESIGNED_STAGE = 100
# 입력 안전 상한(이보다 큰 층은 애초에 도달할 수 없습니다).
MAX_STAGE_INDEX = 10000

ZONES: tuple[dict[str, Any], ...] = (
    {
        "index": 1,
        "name": "동학개미 입문",
        "emoji": "🐜",
        "enemy": "풋내기 개미",
        "description": "처음 주식 계좌를 연 날의 두근거림. 물타기의 유혹이 시작됩니다.",
        "boss_name": "물타기 대왕 슬라임",
        "boss_emoji": "🟢",
    },
    {
        "index": 2,
        "name": "테마주 광풍",
        "emoji": "🌪️",
        "enemy": "테마주 떡상꾼",
        "description": "풍문만으로 상한가를 치는 구역. 뒤에는 작전세력이 있습니다.",
        "boss_name": "작전세력 두목",
        "boss_emoji": "🕴️",
    },
    {
        "index": 3,
        "name": "공매도 그림자",
        "emoji": "🩳",
        "enemy": "그림자 매도꾼",
        "description": "빌린 주식으로 하락에 베팅하는 자들의 어두운 골목.",
        "boss_name": "무차입 공매도 기사",
        "boss_emoji": "🗡️",
    },
    {
        "index": 4,
        "name": "금리 인상의 숲",
        "emoji": "🌲",
        "enemy": "금리 인상 요정",
        "description": "한 번의 금리 인상이 모든 자산의 가격표를 다시 씁니다.",
        "boss_name": "매파 연준 골렘",
        "boss_emoji": "🦅",
    },
    {
        "index": 5,
        "name": "실적 시즌 전장",
        "emoji": "📉",
        "enemy": "실적 발표 유령",
        "description": "어닝 시즌마다 갈리는 희비. 숫자가 모든 것을 결정합니다.",
        "boss_name": "어닝쇼크 히드라",
        "boss_emoji": "🐍",
    },
    {
        "index": 6,
        "name": "반도체 사이클",
        "emoji": "⚙️",
        "enemy": "웨이퍼 좀비",
        "description": "재고와 수요가 엇갈리는 거대한 사이클의 심장부.",
        "boss_name": "재고폭탄 메카",
        "boss_emoji": "🤖",
    },
    {
        "index": 7,
        "name": "환율 폭풍 해협",
        "emoji": "🌊",
        "enemy": "환율 파도",
        "description": "달러가 오르면 모든 것이 흔들립니다. 킹달러의 영역.",
        "boss_name": "킹달러 레비아탄",
        "boss_emoji": "🐋",
    },
    {
        "index": 8,
        "name": "파생상품 미궁",
        "emoji": "🌀",
        "enemy": "레버리지 도깨비",
        "description": "지렛대 하나로 몇 배의 손익이 오가는 미로.",
        "boss_name": "마진콜 사신",
        "boss_emoji": "💀",
    },
    {
        "index": 9,
        "name": "서킷브레이커 성채",
        "emoji": "🚧",
        "enemy": "매매정지 골렘",
        "description": "거래가 멈추고 사이드카가 울리는 성벽.",
        "boss_name": "사이드카 타이탄",
        "boss_emoji": "🛡️",
    },
    {
        "index": 10,
        "name": "월스트리트 정상",
        "emoji": "🐉",
        "enemy": "황소의 그림자",
        "description": "모든 사이클이 만나는 정상. 검은 백조가 기다립니다.",
        "boss_name": "블랙스완 드래곤",
        "boss_emoji": "🐉",
    },
)

INFINITE_ZONE_PREFIX = "무한 도전"
INFINITE_ENEMY = "무한의 잔향"

# 일반 적 기본 능력치와 층당 성장 폭(결정적·정수 반올림).
_BASE_ENEMY = {"attack": 6.0, "defense": 0.0, "hp": 40.0, "crit": 3.0}
_GROWTH_PER_STAGE = {"attack": 0.35, "defense": 0.25, "hp": 3.9, "crit": 0.12}
_CRIT_GROWTH_CAP = 15.0
_BOSS_FACTOR = {"attack": 1.22, "defense": 1.15, "hp": 1.55}
_BOSS_CRIT_BONUS = 4
_ENEMY_CRIT_CAP = 20
_MIN_HP = 20


def _clamp_stage(stage: Any) -> int:
    try:
        value = int(stage)
    except (TypeError, ValueError):
        value = 1
    return max(1, min(MAX_STAGE_INDEX, value))


def stage_scale(stage: Any) -> float:
    """100층까지는 선형, 그 위로는 1.6배 빠르게 성장하는 스케일 값."""
    value = _clamp_stage(stage)
    if value <= MAX_DESIGNED_STAGE:
        return float(value - 1)
    return float(MAX_DESIGNED_STAGE - 1) + (value - MAX_DESIGNED_STAGE) * 1.6


def is_boss_stage(stage: Any) -> bool:
    return _clamp_stage(stage) % 10 == 0


def zone_for(stage: Any) -> dict[str, Any]:
    """해당 층이 속한 구역 정보(101층 위는 무한 도전 구역)."""
    value = _clamp_stage(stage)
    if value <= MAX_DESIGNED_STAGE:
        index = (value - 1) // 10  # 0~9
        zone = ZONES[index]
        return {
            "index": zone["index"],
            "name": zone["name"],
            "emoji": zone["emoji"],
            "enemy": zone["enemy"],
            "description": zone["description"],
            "boss_name": zone["boss_name"],
            "boss_emoji": zone["boss_emoji"],
            "from_stage": zone["index"] * 10 - 9,
            "to_stage": zone["index"] * 10,
            "infinite": False,
        }
    block = (value - 101) // 10 + 1
    base = ZONES[(value // 10 - 1) % 10]
    return {
        "index": 10 + block,
        "name": f"{INFINITE_ZONE_PREFIX} · {block}구역",
        "emoji": "♾️",
        "enemy": INFINITE_ENEMY,
        "description": "정해진 정상은 없습니다. 오를수록 더 강해지는 적만이 남았습니다.",
        "boss_name": f"무한의 {base['boss_name']}",
        "boss_emoji": base["boss_emoji"],
        "from_stage": 100 + (block - 1) * 10 + 1,
        "to_stage": 100 + block * 10,
        "infinite": True,
    }


def zone_list() -> list[dict[str, Any]]:
    """설계된 10개 구역 목록(앱의 구역 사다리 표시용)."""
    result: list[dict[str, Any]] = []
    for zone in ZONES:
        result.append(
            {
                "index": zone["index"],
                "name": zone["name"],
                "emoji": zone["emoji"],
                "enemy": zone["enemy"],
                "description": zone["description"],
                "from_stage": zone["index"] * 10 - 9,
                "to_stage": zone["index"] * 10,
                "boss": {
                    "stage": zone["index"] * 10,
                    "name": zone["boss_name"],
                    "emoji": zone["boss_emoji"],
                },
            }
        )
    return result


def stage_stats(stage: Any) -> dict[str, int]:
    """층별 적(또는 보스) 능력치 — 공격·방어·체력·치명타."""
    value = _clamp_stage(stage)
    scale = stage_scale(value)
    stats = {
        "attack": _BASE_ENEMY["attack"] + _GROWTH_PER_STAGE["attack"] * scale,
        "defense": _BASE_ENEMY["defense"] + _GROWTH_PER_STAGE["defense"] * scale,
        "hp": _BASE_ENEMY["hp"] + _GROWTH_PER_STAGE["hp"] * scale,
        "crit": min(
            _CRIT_GROWTH_CAP,
            _BASE_ENEMY["crit"] + _GROWTH_PER_STAGE["crit"] * scale,
        ),
    }
    if is_boss_stage(value):
        for key, factor in _BOSS_FACTOR.items():
            stats[key] = stats[key] * factor
        stats["crit"] = min(_ENEMY_CRIT_CAP, stats["crit"] + _BOSS_CRIT_BONUS)
    return {
        "attack": max(1, int(round(stats["attack"]))),
        "defense": max(0, int(round(stats["defense"]))),
        "hp": max(_MIN_HP, int(round(stats["hp"]))),
        "crit": max(0, min(_ENEMY_CRIT_CAP, int(round(stats["crit"])))),
    }


def stage_info(stage: Any) -> dict[str, Any]:
    """층 하나의 전체 정보(이름·구역·보스 여부·능력치)."""
    value = _clamp_stage(stage)
    zone = zone_for(value)
    boss = is_boss_stage(value)
    floor = (value - 1) % 10 + 1
    if boss:
        name = zone["boss_name"]
        emoji = zone["boss_emoji"]
        description = f"{zone['name']}의 수문장. 이 층을 넘으면 다음 구역이 열립니다."
    else:
        name = f"{zone['enemy']} {floor}층"
        emoji = zone["emoji"]
        description = zone["description"]
    return {
        "stage": value,
        "name": name,
        "emoji": emoji,
        "description": description,
        "is_boss": boss,
        "floor": floor,
        "zone_index": zone["index"],
        "zone_name": zone["name"],
        "zone_emoji": zone["emoji"],
        "zone_description": zone["description"],
        "infinite": zone["infinite"],
        "stats": stage_stats(value),
        "next_boss_stage": ((value - 1) // 10 + 1) * 10 if not boss else value,
    }
