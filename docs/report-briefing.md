# 일일 브리핑(레포트) 운영 규칙

`app/services/report_generator.py`가 만드는 장전·장중·장마감 브리핑의 구조와
발행 조건을 정리한 문서입니다. 프롬프트를 고칠 때는 이 문서의 회차 역할과
금지사항을 함께 맞춰 주세요.

## 회차

| 회차 | 접두사 | 발행 시간대(KST) | 독자가 얻는 것 |
| --- | --- | --- | --- |
| `pre_open` 장 시작 전 | `[장시작 전]` | 05:30~09:25 | 간밤 글로벌 흐름 → 오늘 개장 전 체크포인트 3 |
| `intraday` 장중 | `[장중]` | 09:25~15:29 | 지금 시장 온도 → 오후 관전 포인트 3 |
| `closing_next_day` 장마감 | `[장마감]` | 15:30~23:59 | 오늘 장 원인 정리 → 다음 거래일 시나리오 |
| `closed_day` 휴장일 | `[휴장일]` | 주말·공휴일 | 직전 거래일 복기 → 다음 거래일 준비 |

- 정규장 마감은 15:30입니다. 그래서 장마감 브리핑은 15:30 이후에만 발행합니다
  (Render 스케줄러는 15:35 실행).
- 예약 실행이 늦게 도착하면 요청된 회차 대신 **현재 시각에 맞는 회차**로 발행합니다.
  결과 JSON의 `requested_edition`·`edition_adjusted_reason`에 흔적이 남습니다.
- 휴장일 판단은 평일 + `KR_MARKET_HOLIDAYS_2026` 목록입니다. 임시휴장이 생기면
  환경변수 `KR_MARKET_HOLIDAYS=2026-12-31,2027-01-01`로 코드 수정 없이 덮어쓸 수 있습니다.

## 입력

- 국내 지수(코스피·코스닥)는 **네이버 금융 확정치**(기준일·등락률·시/고/저)를 우선하고,
  Yahoo Finance는 미국 지수·금리·환율·원자재 보조로 씁니다. Yahoo의 `^KS11`은 당일 행을
  `Close=NaN`으로 먼저 넣거나 갱신이 하루 늦어, 2026-12-05 발행분이 12-03 종가를
  12-04 수치처럼 쓰는 오류가 있었습니다.
- 시장 수치: 코스피·코스닥·S&P500·나스닥·다우·필라델피아 반도체·VIX·미 10년물·달러인덱스·
  원달러·엔달러·WTI·금·비트코인. 각 항목에 **기준일**과 최근 5거래일 종가를 붙여
  휴장일·지연 데이터를 실시간처럼 쓰지 않게 합니다.
- 뉴스: 앱의 `ai_news`에서 최근 36시간, 카테고리별 최대 4건, 중복 제거 후 최대 12건.
- 이전 브리핑: 가장 최근 발행분 + 같은 회차의 지난 브리핑(보통 전 거래일).

## 예약 경로 (2026-12-07~)

GitHub Actions의 `schedule`은 부하가 몰리면 수십 분에서 수 시간 늦게 실행됩니다
(2026-12-06 실측 지연: 장전 +4h34m, 장중 +8h26m, 장마감 +9h06m — 예약 08:07분이
12:51에 실행). cron 시각을 고치는 것으로는 해결되지 않아, 브리핑은 여러 경로가
같은 회차 가드를 지나며 하나만 발행하는 구조입니다.

| 경로 | 시각(KST) | 역할 |
| --- | --- | --- |
| Render 내부 스케줄러(`app/main.py`) | 08:05·12:05·15:35 | 서버가 깨어 있을 때 1차 발행 |
| **10분 틱** `.github/workflows/daily_report_tick.yml` | 08:08~08:48·12:08~13:58·15:42~16:22 (10분 간격) | 예약 지연을 견디는 주 경로(자기치유) |
| 백업 `.github/workflows/daily_report.yml` | 08:07·08:17·12:07·12:17·15:40·15:50 | 틱까지 실패했을 때의 최후 수단 |

- 틱은 `scripts/run_daily_report.py`를 실행합니다. 회차는 현재 KST 시각으로 판정하고
  (`report_generator.resolve_tick_edition`, `TICK_PUBLISH_WINDOWS`), 시각 창을 벗어난
  실행은 **아무것도 발행하지 않고** 바로 끝납니다. 늦게 도착한 장전 틱이 장중 브리핑을
  09:30에 올리거나, 장전 브리핑을 밤에 올리는 일을 막기 위한 장치입니다.
- 시작 시각을 Render 스케줄(08:05·12:05·15:35)보다 몇 분 뒤로 둔 이유는, 서버가 먼저
  발행했을 때 틱이 회차 가드에 걸려 스킵되게 하기 위해서입니다.
- 이미 그 회차가 발행됐으면 `edition_already_published`로 스킵하므로, 하루에 20여 번
  돌아도 중복 발행이 없습니다. 틱은 **정정 발행을 하지 않습니다**(수동 실행도 동일).
- 같은 회차를 두 번 만들지 않도록 틱·백업·수동 실행은 `concurrency: group: daily-report`로
  직렬화합니다(Render 내부 스케줄은 이 잠금 밖입니다).
- Pickle의 GitHub 연결은 `.github/workflows/`에 쓸 수 없어, 워크플로 파일만은 GitHub 웹에서
  직접 반영합니다. 복사본·적용 방법은 `docs/workflows/README.md`에 있습니다.

## AI 제공자 키 진단 (2026-12-08~)

브리핑은 Gemini(주) → Groq(보조) 순서로 시도합니다. Render에는 `.env`가 없고
대시보드 Environment로만 키가 들어오므로, **키가 없으면 발행이 `deferred`로 남습니다.**

### 2026-12-08 08:05 장전 브리핑이 비었던 이유와 수정

| 증상 | 원인 | 수정 |
| --- | --- | --- |
| `gemini-2.5-flash` → 400(`retryable:false`) | `google-genai` SDK가 부르는 AI Studio **v1** 엔드포인트에 새 `AQ.A…`(Vertex Express) 키를 보냄. 같은 키가 사무실 서버(`office-server-v2`)에서는 **v1beta REST**로 정상 동작 | SDK 대신 `app/services/gemini_api.py`의 v1beta REST로 호출 |
| `gemini-2.5-flash-lite`·`gemini-2.0-flash` → 404 | 구글이 내린 모델 이름. 404는 인증보다 먼저 판정됩니다 | 모델 체인에 `gemini-flash-latest` 추가, 404 모델은 프로세스에서 비활성화 |
| `groq llama-3.3-70b-versatile` → 404 | Groq가 내린 모델 | `openai/gpt-oss-20b` → `gpt-oss-120b` → `llama-3.1-8b-instant` → `qwen/qwen3.8-27b` 순으로 시도, 404면 다음 모델 |
| 뉴스 한국어화(`translated_count: 0`) | 같은 SDK·같은 키를 쓰던 `app/news_service.py`도 같이 실패 | 같은 `gemini_api` 경로 사용 |

- **키 종류별 주소**: `AIza…`(AI Studio)와 `AQ.…`(Vertex Express) 모두
  `generativelanguage.googleapis.com/v1beta` → `aiplatform.googleapis.com/v1`
  순으로 시도합니다. 한 주소가 키를 거부(`API_KEY_INVALID`·`UNAUTHENTICATED`·
  `PERMISSION_DENIED`·`SERVICE_DISABLED`)하면 남은 모델을 부르지 않고 다음 주소로 넘어갑니다.
- **요청 모양**은 사무실 서버에서 실측으로 통과한 것과 같습니다
  (`contents`/`generationConfig{temperature,maxOutputTokens,responseMimeType}`).
  실험적 필드(`thinkingConfig` 등)는 넣지 않습니다 — 모델·키에 따라 400을 만듭니다.
- **진단 코드**: `client_unavailable:missing_key`(키 없음), `groq_status: auth_error`(Groq 키 만료)는
  그대로이고, 모델·주소별 실패는 `attempts[].reason`에 `http_400:INVALID_ARGUMENT:API_KEY_INVALID`
  처럼 남습니다. 키 값은 어디에도 남기지 않습니다.

### 발행 없이 지금 상태 확인 (관리자)

예약 시각을 기다리지 않고, 피드에 시험 글을 올리지도 않고 AI 경로만 점검합니다.
관리자 토큰이 필요하고 DB에 쓰지 않습니다.

```bash
curl -s -H "Authorization: Bearer $ADMIN_TOKEN" \
  https://insight-now-app.onrender.com/api/automation/provider-check | python3 -m json.tool
```

- `gemini_ok`·`groq_ok`·`provider`, 그리고 모델·주소별 `attempts`(상태코드·사유)를 돌려줍니다.
- `GET /api/automation/status`의 `providers`도 `gemini.key_kind`·`gemini.endpoints`·
  `gemini.last_attempts`·`groq.models`를 **비밀값 없이** 보여 줍니다(60초 캐시).

```bash
curl -s https://insight-now-app.onrender.com/api/automation/status \
  | python3 -c 'import sys,json;print(json.dumps(json.load(sys.stdin)["providers"],ensure_ascii=False,indent=2))'
```

## 정정 발행

`workflow_dispatch`(사람이 직접 실행)로 돌리면 같은 날 같은 회차의 기존 브리핑을
교체합니다. 새 글을 먼저 발행하고, 기존 글은 **삭제하지 않고** `is_published=False`로
내려 피드·목록에서만 사라지게 합니다(결과 JSON의 `retracted_reports`).
예약 실행(`schedule`)은 기존과 같이 하루 1회 발행을 지킵니다.

## 본문 구조 (2026-12-11 확대)

회차마다 아래 순서를 씁니다(회차별 지침은 `report_generator.REPORT_EDITIONS`).
포인트(10P)가 아깝지 않도록 실속 섹션을 넣되, **같은 말을 반복해 분량을 채우지 않습니다.**

| 섹션 | 역할 |
| --- | --- |
| `## 30초 요약` | 사실 3줄(잠금 화면 맛보기가 읽는 섹션 — 이름을 바꾸지 않습니다) |
| `## 숫자로 보는 오늘` | 핵심 수치 5~7개를 `항목: 값 · 기준일` 한 줄씩 |
| 회차별 시장 정리 | 간밤 글로벌 / 지금 시장 온도 / 오늘 장 정리 / 직전 거래일 복기 |
| 회차별 체크포인트 3 | 조건(수치) → 확인할 것 |
| `## 업종·테마 온도` | 뉴스 근거가 있는 업종·테마만, 온도(강/중립/약)와 파급 경로 |
| `## 시나리오 A/B` | 상승/하락 두 갈래, 조건부 |
| `## 리스크 조기경보 3` | 경보 임계값(수치) → 확인 지표 |
| `## 오늘의 결론 3줄` | 관점(지속/반전) · 대응 원칙 · 틀렸음을 알려 줄 첫 신호 |
| `## 다음 회차 체크리스트` | 다음 발행 전 확인 항목 3~4개(장마감 회차는 `내일 아침 체크리스트`) |
| `## 안내` | 정보 제공·투자 권유 아님 1문장 |

- 길이는 **2,000~3,000자**(`REPORT_MIN_CHARS`·`REPORT_MAX_CHARS`). 1,200자 미만이면
  발행은 하되 경고 로그를 남깁니다(예약 창을 놓쳐 그 회차가 비는 것보다 낫습니다).
- Groq 폴백의 출력 토큰은 `max_completion_tokens`/`max_tokens` **6,144**입니다.

## 포인트 월 패스 (30일 열람권)

출석·광고로 모은 인앱 포인트로 **30일 동안 일일 레포트를 포인트 차감 없이** 읽는
이용권입니다(현금 결제 아님). 자세한 내용은 `docs/point-pass.md`.

- `GET /api/payments/point-pass`, `POST /api/payments/point-pass`
- 패스가 살아 있으면 `post_access.unlock()`이 차감 없이 `status="point_pass"`로 통과합니다.
- 만료일이 지나면 별도 코드 없이 다시 포인트 차감 대상이 됩니다.

## 품질 규칙

1. 숫자는 입력에 있는 값만 인용하고 기준일을 붙입니다.
2. 외국인·기관 순매수, 프로그램 매매, 체결 강도, 공매도 잔고는 입력에 없으므로
   뉴스가 직접 인용한 경우에만 "○○ 보도에 따르면"으로 씁니다.
3. 특정 종목 매수·매도·목표가·손절가 지시, 수익 보장은 금지합니다.
   대신 "어떤 조건이 확인되면 무엇을 볼지"를 조건문으로 씁니다.
4. 제목은 45자 이내, 핵심 사실 하나, 숫자 최소 하나. "및/종합/동향" 나열 금지.
5. 본문은 **2,000~3,000자**, `##` 소제목 구조 유지, 표·코드블록·이모지 금지.
6. 같은 수치·문장을 두 섹션에 다시 쓰지 않습니다(요약은 사실, 결론은 대응).
6. 초안에 입력에 없는 숫자가 있으면 한 번 수정 요청을 보내고, 결과는
   `unverified_numbers` / `unverified_numbers_after_repair`로 남깁니다.

## 확인 방법

```bash
python -m pytest app/tests/test_report_generator.py -q   # 프롬프트·회차·수치 검증
python -m pytest app/tests/test_briefing_tick.py -q       # 틱 시각 창·중복 가드 검증
python -m pytest app/tests/test_briefing_points.py -q     # 포인트 유료 열람 검증
gh workflow run daily_report.yml -f edition=pre_open      # 수동 발행(정정 발행)

# 틱이 언제 왜 발행/스킵했는지 (::notice:: 줄에 KST 시각·판정 회차·사유가 남습니다)
gh run list --workflow=daily_report_tick.yml --limit 20
gh run view <run-id> --log | grep -F '::notice::'
gh workflow run daily_report_tick.yml                     # 틱 1회 수동 실행(창 밖이면 스킵)
```

발행 결과는 `GET /api/posts/feed/latest`(제목·미리보기)와 `GET /api/posts/{id}`(본문)로
확인합니다. 자동화 상태는 관리자 콘솔의 `/api/admin/automation/status`에서 볼 수 있습니다.

## 리워드 포인트 유료 열람 (2026-12-05~)

브리핑은 무료가 아니라 **리워드 포인트로 여는 글**입니다. 정책은
`app/services/post_access.py` 한곳에서 관리합니다.

| 항목 | 값 |
| --- | --- |
| 접근 유형(API) | `access_type = "points"` (읽을 때 카테고리 기준으로 계산) |
| 접근 유형(저장) | `access_type = "paid_single"` — 운영 enum `post_access`에 `points`가 없어서 |
| 가격 | `point_cost` 컬럼, 없으면 환경변수 `BRIEFING_POINT_COST` (기본 **10P**) |
| 차감 기록 | `point_ledger` 1건(`action="post_unlock"`, 음수 델타) |
| 중복 차감 방지 | `dedupe_key = post_unlock:<account_key>:<post_id>` 유니크 인덱스 |
| 재열람 | 원장에 기록이 있으면 차감 없음 |
| 무료 열람 | 관리자·프리미엄(구독/부여) 계정 |
| 잠금 화면 | 제목 · 미리보기(2문장) · 본문 `## 30초 요약` 2~3줄(`teaser`) · 가격 |

- **기존 발행분도 잠깁니다.** 잠금 판정은 저장된 `access_type`이 아니라 레포트
  카테고리(`레포트`)·회차 접두사(`[장시작 전]`·`[장중]`·`[장마감]`·`[휴장일]`)로 하므로
  배포 즉시 최신 `[휴장일]` 브리핑까지 같은 정책이 적용됩니다. 저장값은 발행 때마다
  `apply_paid_policy()`가 `access_type="free"`인 레포트를 `paid_single`로 정리합니다.
- 가격 근거: 보상형 광고 1편 5P·하루 25P, 출석 10P, 글 20P인 앱 보상 구조에서
  하루 3회 브리핑(장전·장중·장마감)을 모두 열어도 30P로 하루 적립 한도 안에서
  감당됩니다. 그래서 5P(광고 1편)보다 10P가 적정하다고 판단했습니다.
- `analysis_posts.point_cost` 컬럼이 아직 없어도 동작합니다(컬럼 존재를 한 번 확인해 10분 캐시하고,
  없으면 환경변수 기본값 사용). 컬럼을 만들려면 `supabase_phase6_briefing_points.sql`을 실행하세요.
- 앱: 홈 카드에 자물쇠·`NP` 배지, 상세 잠금 화면에서 `NP로 지금 열기`(원터치).
  402(포인트 부족)면 필요한 포인트·현재 잔액을 안내합니다.

