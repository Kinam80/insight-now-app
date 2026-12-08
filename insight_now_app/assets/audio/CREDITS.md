# 게임 오디오 출처 (전부 CC0 · 상업적 이용 가능)

이 폴더의 배경음악·효과음은 모두 **CC0 1.0 (Public Domain / 퍼블릭 도메인)** 에셋입니다.
저작자 표시 의무는 없지만, 출처를 남겨 두면 나중에 교체·추적이 쉽습니다.
아래 표의 원본 파일을 MP3(96kbps, 효과음은 모노)로 변환해 `bgm/`·`sfx/`에 넣었습니다.

## 배경음악 (bgm/)

| 앱 파일 | 원본 | 저작자 | 라이선스 | 원본 길이 |
| --- | --- | --- | --- | --- |
| `bgm_arcade.mp3` | 12 Indie Game Music Loops — `[Misc Extras] bgm_menu_title_6_sporty.ogg` | SubspaceAudio | CC0 | 21초 |
| `bgm_arena_stage.mp3` | 12 Indie Game Music Loops — `[Retro Sports] bgm_stage_3.ogg` | SubspaceAudio | CC0 | 60초 |
| `bgm_arena_boss.mp3` | 12 Indie Game Music Loops — `[Misc Extras] bgm_gojira_battle_A.ogg` | SubspaceAudio | CC0 | 98초 |
| `bgm_arena_pvp.mp3` | 12 Indie Game Music Loops — `[Chiptune Heroes] bgm_dangerous_encounter_A (faster).ogg` | SubspaceAudio | CC0 | 20초 |

- 원본 팩: https://opengameart.org/content/12-music-loops (CC0)

## 효과음 (sfx/) — Kenney (https://kenney.nl, CC0)

| 앱 파일 | 원본 파일 | 팩 |
| --- | --- | --- |
| `sfx_ui_click.mp3` | `click_002.ogg` | Interface Sounds |
| `sfx_ui_select.mp3` | `select_001.ogg` | Interface Sounds |
| `sfx_reel_spin.mp3` | `scratch_002.ogg` | Interface Sounds |
| `sfx_reel_stop.mp3` | `tick_004.ogg` | Interface Sounds |
| `sfx_roulette_tick.mp3` | `tick_001.ogg` | Interface Sounds |
| `sfx_ball_drop.mp3` | `drop_002.ogg` | Interface Sounds |
| `sfx_run_start.mp3` | `confirmation_001.ogg` | Interface Sounds |
| `sfx_error.mp3` | `error_001.ogg` | Interface Sounds |
| `sfx_chip_bet.mp3` | `chips-stack-2.ogg` | Casino Audio |
| `sfx_card_deal.mp3` | `card-place-2.ogg` | Casino Audio |
| `sfx_card_flip.mp3` | `card-slide-3.ogg` | Casino Audio |
| `sfx_card_shuffle.mp3` | `card-shuffle.ogg` | Casino Audio |
| `sfx_dice_roll.mp3` | `dice-shake-2.ogg` | Casino Audio |
| `sfx_dice_throw.mp3` | `dice-throw-1.ogg` | Casino Audio |
| `sfx_ball_bounce.mp3` | `chip-lay-1.ogg` | Casino Audio |
| `sfx_coin.mp3` | `handleCoins.ogg` | RPG Audio |
| `sfx_cashout.mp3` | `handleCoins2.ogg` | RPG Audio |
| `sfx_footstep.mp3` | `footstep_concrete_000.ogg` | Impact Sounds |
| `sfx_hit.mp3` | `impactPunch_medium_000.ogg` | Impact Sounds |
| `sfx_crit.mp3` | `impactPunch_heavy_002.ogg` | Impact Sounds |
| `sfx_boss_intro.mp3` | `impactBell_heavy_000.ogg` | Impact Sounds |
| `sfx_lose.mp3` | `impactSoft_medium_000.ogg` | Impact Sounds |

- 팩: https://kenney.nl/assets/interface-sounds · /casino-audio · /rpg-audio · /impact-sounds

## 승리·패배·잭팟 징글 — OpenGameArt (CC0)

| 앱 파일 | 원본 | 저작자 | 라이선스 |
| --- | --- | --- | --- |
| `sfx_victory.mp3` | 8-bit Victory Loop (`8bitvictory_0.ogg`, 앞 6.5초) | Wolfgang_ | CC0 |
| `sfx_jackpot.mp3` | Level Complete (`level_complete_1.wav`, 앞 7.5초) | Umplix | CC0 |
| `sfx_defeat.mp3` | Game Over Short Jingle (`Game over jingle.ogg`) | Kosmo The Cat | CC0 |

- https://opengameart.org/content/8-bit-victory-loop
- https://opengameart.org/content/level-complete
- https://opengameart.org/content/game-over-short-jingle

## 기타

- `insight_now_classical_ambience.mp3` — 앱 공통 잔잔한 배경음(기존 파일, 용량 절감을 위해 80kbps로 다시 인코딩).
- 변환: `ffmpeg -i <원본> -ac 1(효과음)/2(BGM) -ar 44100 -codec:a libmp3lame -b:a 96k`.
