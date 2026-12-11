# 실수 노트 (MISTAKES)

이 문서는 **같은 실수를 두 번 하지 않기 위한 기록**입니다.
`insight_now_app/`(Flutter 앱)과 `app/`(FastAPI 백엔드)를 고치기 전에 이 문서를 읽고,
작업을 마친 뒤 아래 [작업 전·후 체크리스트](#작업-전후-체크리스트)를 그대로 확인합니다.

- 자동 검사: `python3 scripts/check_ui_inventory.py` (Flutter SDK 없이 소스만 검사)
- 화면 인벤토리 기준표: [부록 A. 화면별 필수 버튼·요소](#부록-a-화면별-필수-버튼요소)

---

## 규칙 1. 화면 분리·개편 시 기존 관리 버튼 누락 금지

**가장 자주 나온 사고입니다.** 화면을 쪼개거나(위젯 추출) 탭 순서를 바꾸면서
기존에 있던 관리 버튼·진입점이 조용히 사라졌습니다. 앱은 오류 없이 빌드되고
화면도 멀쩡히 보이기 때문에, 눌러 보기 전까지 아무도 모릅니다.

### 1-1. 버튼·액션 목록 체크리스트 (개편 전에 표로 먼저 적는다)

개편 대상 화면의 **모든 누를 수 있는 것**을 아래 표 형식으로 먼저 적습니다.
"이 정도는 당연히 남는다"는 판단으로 건너뛰지 않습니다.

| 화면 | 요소 | 현재 위치(파일:줄) | 개편 후 위치 | Key |
| --- | --- | --- | --- | --- |
| 홈(지수) 탭 | 일일 레포트 / 기초 지식 / 정부 보고서 서브탭 | `tabs/market_index_tab.dart` | 그대로 | `home-subtab-report` 등 |
| 홈(지수) 탭 | 게임 아케이드 바로가기 | `tabs/market_index_tab.dart` | 그대로 | `home-game-shortcut` |
| 상세 | `포인트로 지금 열기`(잠금 해제) | `widgets/briefing_lock_card.dart` | 그대로 | `briefing-unlock-button` |

- 표의 "개편 후 위치" 칸이 비어 있으면 **그 버튼은 사라지는 것**입니다.
  사라져도 되는지 기획 판단을 먼저 받고, 그 판단을 커밋 메시지에 남깁니다.

### 1-2. Key 부여 원칙

1. **누를 수 있는 것은 Key를 가진다.** 버튼·탭·토글·카드 진입점 모두 대상입니다.
2. Key 이름은 `화면-요소-동작` 순서의 소문자·케밥 표기로 통일합니다.
   - 좋은 예: `home-checkin-button`, `briefing-unlock-button`, `settings-logout-button`
   - 나쁜 예: `btn1`, `test`, `myKey`
3. **화면을 위젯으로 추출해도 Key는 그대로 옮깁니다.** 위젯이 바뀌었다고 Key를
   새로 짓지 않습니다(테스트·검사 스크립트가 깨집니다).
4. 한 화면 트리 안에서 같은 Key를 두 번 쓰지 않습니다(Flutter는 중복 Key에서
   런타임 예외를 냅니다). `scripts/check_ui_inventory.py`가 중복 Key를 경고합니다.
5. 테스트에서만 쓰는 Key라도 **운영 코드에 남깁니다**. 조건부로 지우면
   `flutter build web`에서는 사라지고 테스트에서만 존재하는 유령 버튼이 됩니다.

### 1-3. 개편 후 반드시 하는 것

```bash
python3 scripts/check_ui_inventory.py          # 버튼·요소 누락 검사 (Flutter 불필요)
python3 scripts/check_ui_inventory.py --strict-keys   # 새 Key까지 강제(개편 완료 후)
flutter analyze && flutter test                # 가능한 환경에서 (CI 또는 동생 PC)
```

검사 스크립트가 `✗`를 내면 **화면이 빌드되더라도 배포하지 않습니다.**
스크립트는 `insight_now_app/lib/`의 Dart 소스에서 주석을 제거한 뒤 문자열·Key를
찾으므로, 주석에만 남은 버튼은 통과하지 못합니다.

---

## 규칙 2. `kIsWeb` 호환 유지 (웹 = 작업 확인 창구, 앱 = 배포 대상)

- 지금 보는 웹(`https://kinam80.github.io/insight-now-app/`)은 **수정 확인용**입니다.
  최종 배포는 APK → 플레이스토어입니다. 그래서 **웹에서 되는 것과 앱에서 되는 것이
  다르다**는 사실을 항상 전제로 깔고 봅니다.
- 광고·인앱결제·알림처럼 플랫폼 API가 필요한 코드는 반드시 가드합니다.
  - `static bool enabled = !kIsWeb;` (`services/ad_service.dart`)
  - `dart:io`/`Platform` 직접 사용 금지 → `kIsWeb` 분기 또는 조건부 import
- **웹에서 안 되는 기능을 웹 첫 화면의 주 진입점으로 옮기지 않습니다.**
  (2026-12-11 확인: 웹에서는 보상형 광고가 꺼져 있어 "지금은 광고를 불러올 수
  없습니다"만 보입니다. 그래서 포인트 카드에는 웹에서도 되는 **출석 체크**를 함께 둡니다.)

---

## 규칙 3. 서버는 사무실 PC가 1순위, Render가 2순위 (이중 배포)

| 순위 | 주소 | 비고 |
| --- | --- | --- |
| 1 | `https://api.hancum.com` (사무실 PC, 포트 8001) | 앱이 실제로 쓰는 서버 |
| 2 | `https://insight-now-app.onrender.com` | Render, 자동 배포 |

- 앱의 서버 전환은 **5xx·연결 실패**에서만 일어납니다. 그래서 새 API를 Render에만
  배포하면 1순위 서버가 **404를 돌려주고, 앱은 전환하지 않고 조용히 실패**합니다.
- 백엔드(`app/`)를 고쳤으면 **두 곳 모두 반영**이 끝나야 "완료"입니다.
  사무실 PC는 `git pull` 후 서버 재시작이 필요합니다.
- 새 엔드포인트를 앱보다 먼저 배포하고(순서: 서버 → 앱), 앱에는 404/타임아웃
  폴백을 둡니다.

---

## 규칙 4. 손대지 않는 영역 (말씀 없이는 절대 수정 금지)

- `.github/workflows/` — 배포·스케줄 정의. Pickle 연결로는 쓸 수 없고, 사람이
  GitHub 웹에서 반영합니다(복사본: `docs/workflows/`).
- 보안·로그인·권한 코드 — `app/core/auth.py`, `app/core/security.py`,
  `app/routers/auth.py`, `app/services/legal.py`의 권한 판정.
- DB 스키마 파괴적 변경 — `DROP`/`ALTER ... TYPE`/컬럼 삭제. 새 SQL은
  `supabase_*.sql`에 **추가형(additive)** 으로만 쓰고, 코드는 컬럼·테이블이 아직
  없어도 동작하도록 방어합니다(PGRST204/PGRST205 폴백).
- 운영 데이터 정리(중복 글 삭제 등) — 과거 데이터는 원칙적으로 **건드리지 않습니다.**
  (2026-12-11 지시: "정부 보고서는 지금까지 것은 할 필요 없어. 새로 받을 것부터.")

---

## 규칙 5. 겪은 실수 기록 (재발 방지)

### 5-1. 정부 보고서가 50건 중복으로 쌓이고 본문이 자기중첩됨 (2026-12-11)

- **원인 1(중복)**: 중복 판정이 영문 원제목의 **마지막 토큰**(`KDI Monthly Economic
  Trends 2026. 12` → `12`)을 한글 제목에서 찾는 방식이었습니다. KDI 페이지 파싱이
  흔들려 제목이 `KDI Monthly Economic Trends`로 떨어지면 토큰이 `Trends`가 되어
  **매번 새 행 insert**. Render와 사무실 PC 두 곳이 24시간마다 돌아 중복이 배가됐습니다.
- **원인 2(중첩)**: 기존 카드 본문을 "원문 발췌"로 다시 넣어 브리핑을 재생성 →
  출력이 자기 안에 반복.
- **수정 원칙**: 중복 판정은 **발행 연·월(정규화 키)** 로 하고, 기존 카드 본문을
  입력으로 재사용하지 않습니다. 과거 카드는 그대로 둡니다.
- **교훈**: 파싱 결과 문자열 일부를 식별자로 쓰지 않습니다. 식별자는 계산 가능한
  정규화 키(연·월, 해시)로 만들고, 가능하면 DB 유니크 인덱스로 한 번 더 막습니다.

### 5-2. Groq 모델 이름을 코드에 굳혀 두면 어느 날 404 (2026-12-08)

- `llama-3.3-70b-versatile`이 Groq에서 내려가 404 → 브리핑 폴백 체인이 비었습니다.
- **원칙**: 모델은 **후보 체인 + 404 시 다음 모델**로 쓰고, 후보 목록은 환경변수로
  덮어쓸 수 있게 합니다(`GROQ_REPORT_MODEL`, `GROQ_GOV_MODEL` 등).
  401/403(키 문제)이면 다음 모델을 부르지 않고 즉시 중단합니다.

### 5-3. 웹에서 포인트 적립이 죽은 카드가 됨 (2026-12-11)

- 광고 SDK는 `kIsWeb`에서 꺼져 있는데, 포인트 카드를 웹 첫 화면으로 옮기려 했습니다.
- **원칙**: 웹에서 동작하지 않는 기능을 옮길 때는 **같은 카드에 웹에서 되는 수단**
  (출석 체크 등)을 함께 둡니다. 규칙 2 참고.

### 5-4. "포인트 유료 판매"는 자체 약관 위반 (2026-12-11)

- 약관(제4조 3항)에 "리워드 포인트는 유료로 판매하지 않습니다"가 명시돼 있습니다.
- **원칙**: 포인트는 **적립(출석·광고)으로만 얻고**, 사용처를 여는 데 씁니다.
  포인트를 현금으로 사고파는 기능·문구를 만들지 않습니다.
  (예: "월 포인트 패스"는 포인트를 **차감**해 30일 열람권을 얻는 것이며, 현금 결제가 아닙니다.)

### 5-5. 구독 만료 후에도 프리미엄이 유지되는 누수

- `/api/payments/confirm` 구독 경로가 `users.role=premium`만 바꾸고 만료를 되돌리지
  않았습니다(한 달 결제 = 영구 프리미엄).
- **원칙**: 권한은 **기간이 있는 근거**(구독 만료일, 패스 만료일)를 보고 판정합니다.
  role 같은 단발 플래그만으로 권한을 주지 않습니다.

### 5-6. 로컬에 Flutter SDK가 없어 analyze/test를 못 돌림

- 이 작업 환경은 SDK 설치가 불가(512MB 다운로드 제한)합니다. 그래서
  - Dart 변경은 **소스 정적 검사(`scripts/check_ui_inventory.py`) + 신중한 리뷰**로
    막고, 최종 확인은 GitHub Actions `Deploy Flutter Web` 결과로 합니다.
  - `.github/workflows/`에 `flutter analyze`/`flutter test` 스텝 추가는 **사람이**
    GitHub 웹에서 반영합니다(복사본: `docs/workflows/`).

---

## 작업 전·후 체크리스트

**작업 전**

- [ ] 이 문서를 읽었다.
- [ ] 고치는 화면의 버튼·액션 목록을 표로 적었다(규칙 1-1).
- [ ] 손대면 안 되는 영역(규칙 4)을 확인했다.
- [ ] 백엔드를 고치면 사무실 PC + Render 양쪽 배포 계획이 있다(규칙 3).

**작업 후**

- [ ] `python3 scripts/check_ui_inventory.py` → `✗` 없음
- [ ] 새로 만든 버튼에 Key를 붙였다(규칙 1-2)
- [ ] `kIsWeb` 분기에서 웹이 깨지지 않는다(규칙 2)
- [ ] `python -m pytest app/tests -q` 통과(백엔드 변경 시)
- [ ] 새 SQL은 추가형이고, 미적용 상태에서도 500이 나지 않는다
- [ ] 과거 데이터를 지우거나 다시 만들지 않았다(규칙 4)
- [ ] 커밋 메시지에 "왜"를 남겼다(무엇을 지웠는지 포함)

---

## 부록 A. 화면별 필수 버튼·요소

`scripts/check_ui_inventory.py`의 `REQUIREMENTS`와 **같은 내용**입니다.
버튼을 의도적으로 없앨 때는 코드와 이 표, 스크립트를 **한 커밋에서** 함께 고칩니다.

| 화면 | 필수 요소 | 파일 |
| --- | --- | --- |
| 하단 내비게이션 | 지수 · 뉴스 · 게임(가운데) · 머니톡 · ETF · 내 정보, `nav-*` Key | `lib/navigation.dart` |
| 홈(지수) 탭 | 서브탭 `일일 레포트`·`기초 지식`·`정부 보고서`(`home-subtab-*` Key), `일일 브리핑` 목록, 게임 아케이드 바로가기, 금융 캘린더 | `lib/tabs/market_index_tab.dart` |
| 홈 · 포인트 적립 카드 | `머니 포인트 모으기`(출석 체크·보상형 광고·포인트 월 패스), `home-checkin-button`·`home-reward-ad-button`·`home-point-pass-button` Key | `lib/widgets/point_earn_card.dart`, `lib/tabs/market_index_tab.dart` |
| 일일 레포트 목록 | 날짜 그룹 헤더, 회차 배지(장전/장중/마감/휴장), 발행시각·예상 읽기 시간, 회차 필터(`report-filter-*`), 더보기(20개씩, `report-load-more-button`) | `lib/tabs/market_index_tab.dart` |
| 기초 지식 | 지식 항목 목록(용어·계산식·실전 팁), 카테고리 필터(`knowledge-category-*`), 검색(`knowledge-search-field`) | `lib/tabs/market_index_tab.dart`, `lib/data/knowledge_items.dart`, `assets/data/knowledge_base.json` |
| 정부 보고서 탭 | 목록·새로고침(`gov-refresh-button`)·다시 시도(`gov-retry-button`)·본문 렌더, 잠긴 보고서 `3P로 열기` | `lib/tabs/gov_stats_tab.dart` |
| 일일 레포트 상세 | 잠금 카드(`포인트로 지금 열기`, `briefing-unlock-button`), 다시 시도, 본문 렌더, `핵심 3줄` 강조·섹션 목차 칩·글자 크기·카톡/링크 공유(`briefing-share-*`) | `lib/screens/detail_screen.dart`, `lib/widgets/briefing_body.dart`, `lib/widgets/briefing_lock_card.dart` |
| 머니톡 | 기프티콘 보관함, 라운지·랭킹, 법적 고지·퀵액션 (포인트 적립 카드는 홈으로 이동 — 적립 수단은 `lib/widgets/point_earn_card.dart`에 있음) | `lib/tabs/community_tab.dart` |
| 설정 | 로그아웃, 이용약관·개인정보, 화면 설정 초기화, 자동화 상태 | `lib/tabs/settings_tab.dart` |
| 내 정보 | 로그인/회원가입, 로그아웃, 머니 포인트 | `lib/screens/my_page_screen.dart` |
| 공통 | `kIsWeb` 가드, 서버 1순위(사무실 PC)·2순위(Render) 정의 | `lib/services/ad_service.dart`, `lib/services/server_failover.dart` |

> 포인트 카드처럼 **위치가 바뀌는 요소**는 파일이 아니라 "앱 어디엔가 존재"로
> 검사합니다(스크립트의 `files`에 여러 경로를 적으면 그중 하나에 있으면 통과).
>
> 2026-12-11 2단계: 머니톡의 '머니 포인트 모으기' 카드를 홈(일일 브리핑 위)으로 옮기고
> 같은 카드를 머니톡에서 지웠습니다. **버튼은 사라진 것이 아니라 이동**했으므로
> 위 표·`scripts/check_ui_inventory.py`·`widgets/point_earn_card.dart`를 같은 커밋에서
> 함께 갱신했습니다. 적립 수단(출석·광고)은 `home-checkin-button`·`home-reward-ad-button`으로
> 검사합니다.
