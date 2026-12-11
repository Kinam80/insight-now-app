# 정부·공공기관 경제 보고서 파이프라인

KDI 월간 경제동향을 받아 **한국어 브리핑 + 투자자 관점 주석**을 붙여 저장하고,
새 보고서는 **3P로 여는 글**로 발행합니다. 과거 카드는 표식이 없어 계속 무료입니다.

- 코드: `app/services/gov_report_service.py`
- 주석 생성: `app/services/investor_commentary.py` (Groq 70B 1순위)
- 화면: `insight_now_app/lib/tabs/gov_stats_tab.dart`
- SQL(선택): `supabase_phase9_gov_reports.sql`

## 2026-12-11에 고친 것

| 문제 | 원인 | 수정 |
| --- | --- | --- |
| 같은 KDI 보고서가 50건 중복(화면에 20개 카드) | 중복 판정이 영문 원제목의 **마지막 토큰**(`12`, 파싱 실패 시 `Trends`)을 한글 제목에서 찾음. Render + 사무실 PC가 24시간마다 돌아 중복이 배가 | 발행 **연·월 키**(`YYYY-MM`)로 판정. DB에 `report_key` 유니크 인덱스(있으면)로 한 번 더 차단 |
| 오래된 카드 본문이 자기 자신을 반복(중첩) | 기존 카드 본문을 "원문 발췌"로 다시 넣어 브리핑을 재생성 | 재번역 경로 폐지(`refresh_existing_korean_gov_reports`는 no-op). **과거 카드는 손대지 않음** |
| 모델 경로가 이 파일만 옛 SDK | `google-genai` SDK 사용 | 일일 레포트와 같은 `gemini_api`(v1beta REST) 사용 |
| 주석을 달 모델이 없음 | Groq 70B는 체인에서 빠져 있었음 | `GROQ_API_KEY`로 **`llama-3.3-70b-versatile` 1순위**, 404면 `openai/gpt-oss-20b` → `qwen/qwen3.8-27b` |
| 정부 보고서가 전부 무료 | 포인트 개념 없음 | 새 보고서만 **3P**(`GOV_REPORT_POINT_COST`) |

과거 데이터 정리는 **하지 않았습니다**(지시: "지금까지 것은 할 필요 없어. 새로 받을 것부터").
필요해지면 별도 작업으로 중복 카드를 정리하되, 화면은 최신순 20건만 보여 주므로 급하지 않습니다.

## 수집 주기

| 경로 | 시각 |
| --- | --- |
| Render/사무실 서버 내부 스케줄러 | 서버가 켜져 있는 동안 24시간 간격 |
| 서버 시작 시 1회 | 재시작할 때마다 1회(중복은 키가 막음) |
| 수동 | `POST /api/admin/refresh-gov-stats` (관리자 토큰) |

## 주석(투자자 관점)

`app/services/investor_commentary.py`가 아래 구조로 700~1,200자를 만듭니다.

```
## 투자자 관점 주석
**핵심 판단** — 한 문장
**주식시장 대응 전략** — 조건 → 확인할 것 (3개)
**리스크 관리** — 위험 신호 → 확인 지표 (3개)
**주목할 업종·자산** — 근거가 있는 것만
**확인 필요** — 이 주석으로 판단할 수 없는 것
```

- 금지: 본문 밖 수치·사실 창작, 매수·매도·목표가·손절가 지시, 수익 보장, 표·코드·이모지.
- GPU/로컬 Ollama가 아니라 **Groq API**를 씁니다(사무실 PC 서버는 GPU가 없음).
- 모델 후보는 환경변수로 바꿀 수 있습니다: `GROQ_GOV_MODEL`, `GROQ_GOV_MODELS`,
  `GROQ_GOV_TIMEOUT_SECONDS`, `GROQ_GOV_ATTEMPTS`.
- 401/403(키 문제)이면 다음 모델을 부르지 않고 즉시 멈춥니다. 주석 생성이 실패해도
  **보고서 저장은 계속**합니다(주석 없이 발행, 상태만 남김).

## 포인트(3P) 열람

| 항목 | 값 |
| --- | --- |
| 가격 | `GOV_REPORT_POINT_COST` (기본 **3P**, 0이면 무료) |
| 차감 기록 | `point_ledger` 1건 (`action="gov_report_unlock"`, 음수 델타) |
| 중복 차감 방지 | `dedupe_key = gov_report_unlock:<account>:<report_id>` |
| 무료 열람 | 관리자·프리미엄 계정, 과거 카드, 이미 연 보고서 |
| 잠금 판정 | 새 파이프라인 표식(`<!-- insight-gov-brief:v2 -->`) 또는 `point_cost > 0` |

### API

`GET /api/gov-stats?limit=20` (+ 선택적 `Authorization: Bearer <JWT>`)

```json
{
  "status": "success",
  "point_cost": 3,
  "reports": [
    {
      "id": "…", "title": "[KDI 경제 정밀분석] KDI 월간 경제동향 2026년 12월",
      "created_at": "2026-12-12T00:11:00+00:00",
      "published_date": "December 12, 2026",
      "source_url": "https://www.kdi.re.kr/eng/research/monTrends",
      "access_type": "points", "point_cost": 3,
      "is_locked": true, "is_unlocked": false, "unlocked_by": null,
      "has_annotation": true,
      "teaser": "수출은 반도체 중심으로 늘었고 소비는 완만합니다. …",
      "message": "리워드 3P로 열람할 수 있는 보고서입니다."
    }
  ]
}
```

- **잠긴 보고서는 `content`가 없습니다**. 열려 있으면 `content`(마크다운, 주석 포함)가
  들어갑니다. 과거 카드는 `access_type="free"`, `point_cost=0`, `content` 포함입니다.
- 앱(`gov_stats_tab.dart`, 2026-12-11 2단계)은 `Authorization` 헤더를 붙여 이 API를 부르고,
  `is_locked`(본문 없음)면 **맛보기 + `3P로 열기`** 카드로 그린 뒤
  `POST /api/gov-stats/{id}/unlock`으로 엽니다. 과거 무료 보고서는 예전처럼 바로 펼칩니다.
  본문은 `BriefingBody`로 그려 `## 투자자 관점 주석`이 별도 카드로 보입니다.

`POST /api/gov-stats/{report_id}/unlock` (로그인 필요)

| 상황 | 응답 |
| --- | --- |
| 열람 성공 | 200 `{"status":"unlocked","charged":3,"balance":497,"report":{…content 포함}}` |
| 이미 연 보고서 | 200 `{"status":"already_unlocked","charged":0,…}` |
| 무료(과거) 보고서 | 200 `{"status":"free","charged":0,…}` |
| 잔액 부족 | 402 `detail={"code":"INSUFFICIENT_POINTS","required_points":3,…}` |
| 보고서 없음 | 404 |

## 확인

```bash
python -m pytest app/tests/test_gov_report_service.py app/tests/test_investor_commentary.py -q
curl -s 'https://api.hancum.com/api/gov-stats?limit=5' | python3 -m json.tool
curl -s -X POST -H "Authorization: Bearer $ADMIN_TOKEN" https://api.hancum.com/api/admin/refresh-gov-stats
```
