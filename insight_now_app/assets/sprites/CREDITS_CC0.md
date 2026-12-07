# 아레나 도트 스프라이트 — CC0 출처와 라이선스

`insight_now_app/assets/sprites/` 의 모든 PNG는 **CC0 1.0 Universal (퍼블릭 도메인 기증)** 에셋을
원본 팩에서 잘라 낸 것입니다. CC0는 출처 표기가 의무는 아니지만, 아래에 원본과 라이선스를
그대로 적어 둡니다. 상업적 이용·수정·재배포가 모두 허용됩니다.

스프라이트를 다시 만들려면 (원본 팩을 내려받은 뒤):

```bash
python3 scripts/arena_sprites_build.py \
    --dt2 <0x72_DungeonTilesetII_v1.7>/frames \
    --items <ChikenwingJJA>/costume1_25.png
```

---

## 1. 0x72 DungeonTileset II v1.7

- 제작: Robert Norenberg (0x72)
- 출처: https://0x72.itch.io/dungeontileset-ii
- 라이선스: **CC0 1.0 Universal** — 팩 페이지에 "You can use this tileset for whatever you like (CC-0)" 로 명시,
  itch.io 에셋 라이선스도 "Creative Commons Zero v1.0 Universal" 로 표기되어 있습니다.
- 내려받은 파일: `0x72_DungeonTilesetII_v1.7.zip` (프레임 낱개 PNG `frames/` 폴더 포함, 2024-03-11 v1.7)
- 가공: 원본 프레임 PNG를 **그대로 복사**했습니다(색 변형 없음). 게임 안에서 보스별로 다른 색을
  입히는 틴트는 코드(`lib/widgets/arena_sprites.dart` 의 `ArenaSpriteSpec.tint`)에서 실시간으로 곱합니다.

| 저장 이름 | 원본 프레임 | 쓰이는 곳 |
| --- | --- | --- |
| `hero_ranger.png` | `elf_m_idle_anim_f0` | 내 캐릭터(방어구 없음) |
| `hero_warrior.png` | `dwarf_m_idle_anim_f0` | 내 캐릭터(가죽 조끼·물타기 갑주) |
| `hero_knight.png` | `knight_m_idle_anim_f0` | 내 캐릭터(사슬 갑옷), 30층 보스 |
| `hero_knight_heavy.png` | `knight_f_idle_anim_f0` | 내 캐릭터(용비늘 판금·매파의 골렘 판금) |
| `hero_lizard.png` | `lizard_m_idle_anim_f0` | 내 캐릭터(타이탄의 외골격) |
| `mon_zone01.png` | `tiny_slug_anim_f0` | 1구역 일반 적 |
| `mon_zone02.png` | `goblin_idle_anim_f0` | 2구역 일반 적 |
| `mon_zone03.png` | `imp_idle_anim_f0` | 3구역 일반 적 |
| `mon_zone04.png` | `ice_zombie_anim_f0` | 4구역 일반 적 |
| `mon_zone05.png` | `skelet_idle_anim_f0` | 5구역 일반 적 |
| `mon_zone06.png` | `tiny_zombie_idle_anim_f0` | 6구역 일반 적 |
| `mon_zone07.png` | `muddy_anim_f0` | 7구역 일반 적 |
| `mon_zone08.png` | `swampy_anim_f0` | 8구역 일반 적 |
| `mon_zone09.png` | `orc_warrior_idle_anim_f0` | 9구역 일반 적 |
| `mon_zone10.png` | `orc_shaman_idle_anim_f0` | 10구역 일반 적 |
| `boss_stage010.png` | `slug_anim_f0` | 10층 · 물타기 대왕 슬라임 |
| `boss_stage020.png` | `masked_orc_idle_anim_f0` | 20층 · 작전세력 두목 |
| `boss_stage030.png` | `knight_m_idle_anim_f0` | 30층 · 무차입 공매도 기사 |
| `boss_stage040.png` | `angel_idle_anim_f0` | 40층 · 매파 연준 골렘 |
| `boss_stage050.png` | `chort_idle_anim_f0` | 50층 · 어닝쇼크 히드라 |
| `boss_stage060.png` | `ogre_idle_anim_f0` | 60층 · 재고폭탄 메카 |
| `boss_stage070.png` | `wogol_idle_anim_f0` | 70층 · 킹달러 레비아탄 |
| `boss_stage080.png` | `necromancer_anim_f0` | 80층 · 마진콜 사신 |
| `boss_stage090.png` | `big_zombie_idle_anim_f0` | 90층 · 사이드카 타이탄 |
| `boss_stage100.png` | `big_demon_idle_anim_f0` | 100층 · 블랙스완 드래곤 |

---

## 2. ChikenwingJJA — 16x16 item and weapon tiles

- 제작: ChikenwingJJA
- 출처: https://opengameart.org/content/16x16-item-and-weapon-tiles
- 라이선스: **CC0 1.0 Universal** — OpenGameArt 페이지 License(s): CC0 (2025-08-08 등록)
- 내려받은 파일: `costume1_25.png` (319×176 한 장짜리 아이콘 시트)
- 가공: 시트에서 아이콘을 낱개로 잘라 16×16 투명 PNG로 저장했습니다(`scripts/arena_sprites_build.py`).
  색·형태는 변경하지 않았습니다.

| 저장 이름 | 게임 장비 | 비고 |
| --- | --- | --- |
| `item_weapon_branch.png` | 튼튼한 나뭇가지 | 목검 아이콘 |
| `item_weapon_steel.png` | 강철 장검 | 은색 장검 |
| `item_weapon_meteor.png` | 유성 대검 | 보랏빛 검 |
| `item_armor_leather.png` | 가죽 조끼 | 갈색 방패형 방어구 |
| `item_armor_chain.png` | 사슬 갑옷 | 회색 사슬 방패형 |
| `item_armor_dragon.png` | 용비늘 판금 | 금색 판금 방패형 |
| `item_accessory_luck.png` | 행운의 반지 | 금 반지 |
| `item_accessory_storm.png` | 번개의 목걸이 | 파란 보석 목걸이 |
| `item_accessory_abyss.png` | 심연의 부적 | 검은 부적 |
| `item_loot_slime_bulwark.png` | 물타기 갑주 | 흰 원형 방패 |
| `item_loot_mob_signet.png` | 작전세력의 인장 | 붉은 보석 목걸이 |
| `item_loot_short_slash.png` | 공매도 참격검 | 푸른 검 |
| `item_loot_hawk_plate.png` | 매파의 골렘 판금 | 금/청 문장 방패 |
| `item_loot_hydra_eye.png` | 히드라의 공포의 눈 | 붉은 눈알 구슬 |
| `item_loot_inventory_cannon.png` | 재고폭탄 캐논 | 폭탄 |
| `item_loot_leviathan_heart.png` | 레비아탄의 심장 | 초록 심장 |
| `item_loot_margincall_scythe.png` | 마진콜 사신의 낫 | 낫 |
| `item_loot_sidecar_exosuit.png` | 타이탄의 외골격 | 적/청 문장 방패 |
| `item_loot_blackswan_sword.png` | 블랙스완 드래곤 소드 | 보랏빛 검 |

---

## 라이선스 원문

CC0 1.0 Universal: https://creativecommons.org/publicdomain/zero/1.0/legalcode

> The person who associated a work with this deed has dedicated the work to the public domain by
> waiving all of his or her rights to the work worldwide under copyright law, including all related
> and neighboring rights, to the extent allowed by law. You can copy, modify, distribute and perform
> the work, even for commercial purposes, all without asking permission.
