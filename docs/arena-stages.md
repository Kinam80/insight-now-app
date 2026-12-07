# 아레나 스테이지 (100단계 + 무한 도전) · 전투 BGM/SFX · 보상 2배

2026-12 아레나 확장. 게임 칩 전용 콘텐츠이며 **리워드 포인트·기프티콘과 완전히 분리**되어 있습니다.

## 1. 스테이지 구성

`app/services/stage_catalog.py`가 유일한 정의입니다(서버·앱이 같은 값을 봅니다).

| 구역 | 층 | 보스(10층) |
| --- | --- | --- |
| 1. 동학개미 입문 | 1~10 | 물타기 대왕 슬라임 |
| 2. 테마주 광풍 | 11~20 | 작전세력 두목 |
| 3. 공매도 그림자 | 21~30 | 무차입 공매도 기사 |
| 4. 금리 인상의 숲 | 31~40 | 매파 연준 골렘 |
| 5. 실적 시즌 전장 | 41~50 | 어닝쇼크 히드라 |
| 6. 반도체 사이클 | 51~60 | 재고폭탄 메카 |
| 7. 환율 폭풍 해협 | 61~70 | 킹달러 레비아탄 |
| 8. 파생상품 미궁 | 71~80 | 마진콜 사신 |
| 9. 서킷브레이커 성채 | 81~90 | 사이드카 타이탄 |
| 10. 월스트리트 정상 | 91~100 | 블랙스완 드래곤 |
| 무한 도전 | 101~ | 10층마다 `무한의 <보스>` |

- 능력치는 층에 대한 결정적 계산식입니다: 공격 `6 + 0.35×scale`, 방어 `0.25×scale`,
  체력 `40 + 3.9×scale`, 치명 `0.12×scale`(최대 15). 10층 보스는 공격 ×1.22,
  방어 ×1.15, 체력 ×1.55, 치명 +4(최대 20).
- 100층까지는 `scale = 층 - 1`, 101층부터는 `99 + (층-100)×1.6`으로 더 빠르게 강해집니다.

## 2. 진행도 저장

새 테이블 없이 **칩 원장(`chip_ledger`)의 delta 0 표식**으로 남깁니다.

- action `arena_stage_clear`, dedupe key `arena:{account}:stageclear:{stage}`
  → 같은 층은 한 번만 기록되고, 잔액 합에는 영향이 없습니다.
- 최고 기록 = 그 표식들의 `metadata.stage` 최댓값(`arena.stage_progress`).
- SQL을 실행하지 않은 환경(메모리 폴백)에서도 동작하고, 서버가 재시작돼도 유지됩니다.

## 3. API

| 메서드 | 경로 | 설명 |
| --- | --- | --- |
| GET | `/api/chat/community/arena/stages?wager=10&stage=` | 현재 층·구역·다음 보스·예상 보상·구역 10개·진행도 |
| POST | `/api/chat/community/arena/stages/battle` | `{stage, wager, request_id}` → 전투 결과 + `reward_token` |
| POST | `/api/chat/community/arena/stages/reward-ad` | `{battle_id, ad_session, ad_unit}` → 승리 보상 1회 2배 |
| GET | `/api/chat/community/arena/stages/reward?battle_id=` | 해당 전투의 2배 수령 여부 |

- **도전 조건**: `stage <= highest_cleared_stage + 1`(이미 깬 층은 재도전 가능).
  아직 열리지 않은 층은 `409` + `X-Arena-Stage-Highest` 헤더로 거절하고,
  칩·도전권을 쓰지 않습니다.
- **도전권**: 기존 아레나와 같은 하루 10회(+광고 5회 충전, 하루 5번)를 공유합니다.
- **정산**: AI 대전과 같은 엔진(`estimate_matchup`)을 써서 어떤 층에서도 기대 환수율이
  94%를 넘지 않습니다. 무승부는 참가비 환급.

## 4. 승리 보상 2배 (보상형 광고)

1. 승리 응답에 `reward_token`(= `battle_id`)과 `double_available: true`가 실립니다.
2. 앱이 광고를 끝까지 본 뒤 `POST /stages/reward-ad`를 호출합니다.
3. 서버는 **칩 원장의 정산 기록**(`arena:{battle_id}:settle`, `metadata.kind=stage`,
   `metadata.result=win`)을 근거로 그 승리의 정산액만큼(`delta`)을 한 번 더 지급합니다.
4. 중복 방지
   - `arena:{account}:stage_double:{battle_id}` → 전투 1건당 1회.
   - `arena:{account}:stage_ad:{ad_session}` → 광고 1편을 다른 전투에 재사용할 수 없음.
   - 패배·무승부·AI/PvP 대전은 `422`, 이미 받은 전투는 `409`.
5. 부활권 광고는 넣지 않았습니다(도전권 소비와 중복).

## 5. 전투 BGM · 효과음 (Flutter)

`insight_now_app/assets/audio/` (모두 22050Hz·16bit·모노 WAV, 합계 약 1.2MB)

| 파일 | 쓰임 |
| --- | --- |
| `bgm_stage_normal.wav` | 일반 스테이지 · 연습(AI) 전투 (C장조 I–V–vi–IV, 8초 루프) |
| `bgm_stage_boss.wav` | 10층 보스전 (A단조, 8초 루프 + 경고 스윕) |
| `bgm_pvp.wav` | 유저 PvP (D단조, 8초 루프) |
| `sfx_hit.wav` | 일반 타격음 |
| `sfx_crit.wav` | 치명타 타격음 |
| `sfx_boss_intro.wav` | 보스 등장 경고음 |
| `sfx_victory.wav` / `sfx_defeat.wav` | 승리 / 패배 |

- **저작권 없는 순수 신스**입니다. `python3 scripts/generate_arena_audio.py`로 언제든
  다시 만들 수 있고(표준 라이브러리만 사용), 외부 샘플이 없습니다.
- `lib/services/arena_audio.dart`가 루프 재생·음소거(`SharedPreferences`
  `arena_audio_muted`)·효과음 1회 재생을 맡습니다. 오디오 장치가 없는 환경
  (위젯 테스트 등)에서는 **예외 없이 조용히 동작**합니다.
- 화면 상단의 🔊/🔇 버튼으로 음악과 효과음을 함께 끄고 켤 수 있습니다.

## 6. 마이그레이션 · 검증

- `supabase_phase7_stages.sql`: `arena_battles`의 kind 제약에 `stage` 추가,
  `stage`·`is_boss`·`zone` 컬럼, `arena_stage_progress`·`arena_stage_doubles` 뷰.
  멱등·비파괴이며, 실행하지 않아도 스테이지·2배 보상은 동작합니다(전투 기록만 메모리).
- 테스트: `app/tests/test_phase7_stages.py`, `app/tests/test_supabase_phase7_sql.py`,
  `insight_now_app/test/arena_stage_flow_test.dart`, `insight_now_app/test/arena_audio_test.dart`.

10층 보스를 이기면 떨어지는 **보스 전용 장비(레어/영웅/신화)·서버 수량 상한·강화 파괴·
PvP 약탈·전투력 랭킹**은 [`docs/arena-loot.md`](arena-loot.md)에 정리했습니다.
