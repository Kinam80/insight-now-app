# insight_now_app (Flutter 앱)

인사이트나우 한국 금융 정보 앱의 Flutter 클라이언트입니다.
백엔드는 `Kinam80/insight-now-app`의 FastAPI(`/api/...`)를 씁니다.

## 화면 구성 (2026-12 UI 개편)

하단 탭은 6칸입니다. 가운데 큰 원형 버튼이 **게임**이라, 어느 화면에서든 한 번에
아케이드로 들어갑니다. 게임으로 들어가는 곳은 **하단 가운데 게임 버튼**과 **홈의 게임
바로가기 카드** 두 곳뿐이고, 머니톡(커뮤니티) 탭에는 게임 진입 UI를 두지 않습니다.

| 탭 | 화면 | 내용 |
|---|---|---|
| 지수(홈) | `tabs/market_index_tab.dart` | 주요 지수·코인 → 게임 바로가기 → **금융 캘린더** → (일일 레포트 / 기초 지식 / 정부 보고서) |
| 뉴스 | `tabs/news_tab.dart` | 수집 뉴스 |
| 게임 | `tabs/games_tab.dart` | 아케이드 허브(캐릭터 아레나 + 미니게임 7종) |
| 머니톡 | `tabs/community_tab.dart` | 커뮤니티·광고 보상·기프티콘·주간 랭킹 (게임 진입은 두지 않습니다) |
| ETF | `tabs/etf_tab.dart` | ETF 목록·검색 |
| 내 정보 | `screens/my_page_screen.dart` | 계정·포인트·설정 진입 |

정부 경제보고서(예전 하단 '지표' 탭)는 홈의 세 번째 서브 탭으로 옮겼습니다.

## 디자인 시스템

색·모양은 `theme/app_theme.dart`의 토큰만 씁니다. 새 화면에서 hex를 직접 적지 마세요.

- 배경 `AppColors.bg`(#F4F6FB) · 카드 `AppColors.surface`(#FFFFFF) · 보조면 `surfaceAlt`
- 글자 `ink` / `ink2` / `ink3`, 포인트 `primary`(인디고), 보조 `teal`, 강조 `amber`,
  정보 `sky`, 경고·상승 `rose`, 하락 `down`
- 카드 기본형 `AppCard`, 섹션 머리 `AppSectionHeader`, 배지 `AppPill`
- 게임 테이블(펠트)처럼 의도적으로 어두운 면만 어두운 색을 유지합니다.

## 금융 캘린더

`assets/data/economic_calendar.json`에 KST 기준 발표 일정을 두고, 앱이 시작할 때
읽습니다(서버 응답에 의존하지 않아 오프라인에서도 보입니다).

- 출처: 미 연준(FOMC), 노동통계국(BLS: CPI·고용보고서), 경제분석국(BEA: GDP·PCE),
  한국은행 금통위 일정
- 각 일정은 `date`, `time`(KST, 모르면 빈 문자열 → '종일'), `market`(US/KR),
  `title`, `importance`(1 참고 / 2 보통 / 3 중요), `category`로 적습니다.
- 일정이 바뀌면 이 파일만 고쳐 배포하면 됩니다. 화면에는 `updated` 기준일과 출처가
  함께 표시됩니다.

## 브리핑 본문 렌더링

`screens/detail_screen.dart`는 본문을 `widgets/briefing_body.dart`로 그립니다.

- `##` 제목 단위로 섹션 카드를 만들고, 문단은 줄간격 1.6·문단 여백으로 읽기 쉽게
- 표(`| a | b |`)는 칸이 잘리지 않도록 **행마다 라벨–값 카드**로 변환
- `[cite: 1]`, 짝이 안 맞는 `**`, 표 구분선 같은 마크다운 잔재는 `sanitizeReportMarkdown`이 제거

## 테스트

```bash
flutter test          # 단위·위젯 테스트 전체
flutter analyze       # 정적 분석
```

위젯 테스트에서는 `AdService.enabled = false`로 광고 SDK 호출을 끄고,
`SharedPreferences.setMockInitialValues({'settings_background_music_enabled': false})`로
배경음 재생을 끕니다(플러그인이 없는 테스트 환경 대비).
