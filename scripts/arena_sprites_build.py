#!/usr/bin/env python3
"""아레나 CC0 도트 스프라이트를 원본 팩에서 잘라 `insight_now_app/assets/sprites/`에 넣습니다.

원본 팩(둘 다 CC0 1.0, 상업적 이용 자유):

  1) 0x72 DungeonTileset II v1.7 — https://0x72.itch.io/dungeontileset-ii
     캐릭터·몬스터 프레임. 이 팩은 프레임을 낱개 PNG로 이미 제공하므로 그대로 복사합니다.
     (압축을 풀면 `0x72_DungeonTilesetII_v1.7/frames/*.png`)

  2) ChikenwingJJA "16x16 item and weapon tiles" — https://opengameart.org/content/16x16-item-and-weapon-tiles
     장비 아이콘 한 장짜리 시트(costume1_25.png). 아이콘끼리 붙어 있지 않아서
     알파 채널의 연결 요소(connected component)를 찾아 하나씩 잘라 냅니다.
     아래 ITEMS 의 숫자는 그 연결 요소의 인덱스입니다.

사용 예:
  python3 scripts/arena_sprites_build.py \
      --dt2 ~/Downloads/0x72_DungeonTilesetII_v1.7/frames \
      --items ~/Downloads/costume1_25.png \
      --out insight_now_app/assets/sprites

라이선스·출처 표기는 `insight_now_app/assets/sprites/CREDITS_CC0.md` 에 함께 기록되어 있습니다.
"""

from __future__ import annotations

import argparse
import shutil
from collections import deque
from pathlib import Path

from PIL import Image

# ---------------------------------------------------------------------------
# 1) 0x72 DungeonTileset II — 프레임 이름 -> 저장 이름
# ---------------------------------------------------------------------------
DT2_FRAMES: dict[str, str] = {
    # 내 캐릭터(방어구 슬롯에 따라 몸이 바뀝니다)
    "hero_ranger": "elf_m_idle_anim_f0",
    "hero_warrior": "dwarf_m_idle_anim_f0",
    "hero_knight": "knight_m_idle_anim_f0",
    "hero_knight_heavy": "knight_f_idle_anim_f0",
    "hero_lizard": "lizard_m_idle_anim_f0",
    # 구역별 일반 몬스터 (1~10구역)
    "mon_zone01": "tiny_slug_anim_f0",
    "mon_zone02": "goblin_idle_anim_f0",
    "mon_zone03": "imp_idle_anim_f0",
    "mon_zone04": "ice_zombie_anim_f0",
    "mon_zone05": "skelet_idle_anim_f0",
    "mon_zone06": "tiny_zombie_idle_anim_f0",
    "mon_zone07": "muddy_anim_f0",
    "mon_zone08": "swampy_anim_f0",
    "mon_zone09": "orc_warrior_idle_anim_f0",
    "mon_zone10": "orc_shaman_idle_anim_f0",
    # 10층 단위 보스 10종
    "boss_stage010": "slug_anim_f0",
    "boss_stage020": "masked_orc_idle_anim_f0",
    "boss_stage030": "knight_m_idle_anim_f0",
    "boss_stage040": "angel_idle_anim_f0",
    "boss_stage050": "chort_idle_anim_f0",
    "boss_stage060": "ogre_idle_anim_f0",
    "boss_stage070": "wogol_idle_anim_f0",
    "boss_stage080": "necromancer_anim_f0",
    "boss_stage090": "big_zombie_idle_anim_f0",
    "boss_stage100": "big_demon_idle_anim_f0",
}

# ---------------------------------------------------------------------------
# 2) ChikenwingJJA 아이템 시트 — 연결 요소 인덱스 -> 저장 이름
# ---------------------------------------------------------------------------
ITEMS: dict[str, int] = {
    # 상점 일반 장비 9종
    "item_weapon_branch": 112,
    "item_weapon_steel": 110,
    "item_weapon_meteor": 135,
    "item_armor_leather": 162,
    "item_armor_chain": 117,
    "item_armor_dragon": 52,
    "item_accessory_luck": 155,
    "item_accessory_storm": 121,
    "item_accessory_abyss": 122,
    # 보스 드롭 10종
    "item_loot_slime_bulwark": 116,
    "item_loot_mob_signet": 120,
    "item_loot_short_slash": 133,
    "item_loot_hawk_plate": 53,
    "item_loot_hydra_eye": 148,
    "item_loot_inventory_cannon": 49,
    "item_loot_leviathan_heart": 212,
    "item_loot_margincall_scythe": 172,
    "item_loot_sidecar_exosuit": 92,
    "item_loot_blackswan_sword": 146,
}


def icon_components(sheet: Image.Image, min_pixels: int = 10) -> list[tuple[int, int, int, int]]:
    """알파가 있는 픽셀의 8방향 연결 요소 경계 상자를 (x0, y0, x1, y1)로 돌려줍니다.

    아이콘 사이에는 빈 칸이 있어서 서로 붙지 않습니다. 정렬은 위->아래, 왼->오른쪽입니다.
    """
    alpha = sheet.getchannel("A").point(lambda v: 255 if v > 8 else 0)
    w, h = alpha.size
    px = alpha.load()
    seen = [[False] * w for _ in range(h)]
    boxes: list[tuple[int, int, int, int, int]] = []
    for y in range(h):
        for x in range(w):
            if not px[x, y] or seen[y][x]:
                continue
            queue = deque([(y, x)])
            seen[y][x] = True
            x0 = x1 = x
            y0 = y1 = y
            count = 0
            while queue:
                cy, cx = queue.popleft()
                count += 1
                x0, x1 = min(x0, cx), max(x1, cx)
                y0, y1 = min(y0, cy), max(y1, cy)
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        ny, nx = cy + dy, cx + dx
                        if 0 <= ny < h and 0 <= nx < w and px[nx, ny] and not seen[ny][nx]:
                            seen[ny][nx] = True
                            queue.append((ny, nx))
            if count >= min_pixels:
                boxes.append((x0, y0, x1 + 1, y1 + 1, count))
    boxes.sort(key=lambda b: (b[1] // 10, b[0]))
    return [b[:4] for b in boxes]


def square_icon(sheet: Image.Image, box: tuple[int, int, int, int], size: int = 16) -> Image.Image:
    """잘라 낸 아이콘을 투명 여백과 함께 size×size 정사각형 가운데에 놓습니다."""
    crop = sheet.crop(box)
    side = max(size, crop.width, crop.height)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(crop, ((side - crop.width) // 2, (side - crop.height) // 2), crop)
    return canvas


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dt2", required=True, help="0x72 DungeonTilesetII_v1.7/frames 디렉터리")
    parser.add_argument("--items", required=True, help="ChikenwingJJA costume1_25.png 경로")
    parser.add_argument("--out", default="insight_now_app/assets/sprites", help="출력 디렉터리")
    args = parser.parse_args()

    dt2 = Path(args.dt2)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    for name, frame in DT2_FRAMES.items():
        src = dt2 / f"{frame}.png"
        if not src.exists():
            raise SystemExit(f"프레임을 찾을 수 없습니다: {src}")
        shutil.copyfile(src, out / f"{name}.png")

    sheet = Image.open(args.items).convert("RGBA")
    boxes = icon_components(sheet)
    for name, index in ITEMS.items():
        try:
            box = boxes[index]
        except IndexError:
            raise SystemExit(f"아이템 인덱스 {index} ({name}) 를 찾을 수 없습니다. 아이콘 {len(boxes)}개.") from None
        square_icon(sheet, box).save(out / f"{name}.png")

    print(f"{len(DT2_FRAMES) + len(ITEMS)}개 스프라이트를 {out} 에 저장했습니다.")


if __name__ == "__main__":
    main()
