# 포인트 월 패스 (30일 일일 레포트 열람권)

출석·광고로 모은 **인앱 포인트**를 한 번에 차감해, 30일 동안 일일 레포트를 포인트
차감 없이 읽는 이용권입니다. **현금·카드 결제는 없습니다.**
(약관 제4조 3항 "리워드 포인트는 유료로 판매하지 않습니다" — 포인트를 파는 것이 아니라
포인트로 기간을 사는 구조라 약관 개정이 필요 없습니다.)

- 코드: `app/services/point_pass.py`, `app/routers/payments.py`
- 권한 연결: `app/services/post_access.py` (`unlocked_by = "point_pass"`)
- 테이블·컬럼 추가 없음: `point_ledger` 1건으로 기록하고 만료일은 계산합니다.

## 가격·기간

| 항목 | 기본값 | 환경변수 |
| --- | --- | --- |
| 가격 | 1,000P | `REPORT_PASS_POINT_COST` |
| 기간 | 30일 | `REPORT_PASS_DAYS` (1~90) |

근거: 일일 레포트는 10P이고 하루 3회(장전·장중·장마감)이므로 30일이면 900P입니다.
1,000P는 그보다 조금 높게 잡아 "매일 한 건씩 여는 것보다 한 달을 통째로" 사 두는
쪽이 단순하다는 인상을 줍니다(2026-12-11 500P → 1,000P 인상).
하루 최대 적립은 출석 10P + 광고 25P + 커뮤니티 60P + 라운지 40P ≈ 135P입니다.

## API

### `GET /api/payments/point-pass`
로그인 필요. 앱 화면이 배지·버튼을 그리는 데 쓰는 단일 응답입니다.

```json
{
  "status": "success",
  "plan": "report_month_pass",
  "active": true,
  "cost": 1000,
  "days": 30,
  "expires_at": "2027-01-10T03:00:00+00:00",
  "days_left": 30,
  "hours_left": 720,
  "purchase_count": 1,
  "balance": 700,
  "can_purchase": true,
  "shortage": 0,
  "covers": "일일 레포트 전체(장전·장중·장마감·휴장일)",
  "payment": "in_app_points"
}
```

### `POST /api/payments/point-pass`
본문 없음. 포인트를 차감하고 패스를 삽니다.

| 상황 | 응답 |
| --- | --- |
| 구매 성공 | 200 `{"status":"purchased","charged":1000,"balance":700,"pass":{…}}` |
| 이미 산 요청(더블 클릭·연타) | 200 `{"status":"already_active","charged":0,"pass":{…}}` |
| 잔액 부족 | 402 `detail={"code":"INSUFFICIENT_POINTS","required_points":1000,"balance":..,"shortage":..}` |
| 차단 계정 | 403 |
| 비로그인 | 401 |

### 피드 응답의 패스 상태
`GET /api/posts/feed/latest`가 로그인 사용자에게 `point_pass` 블록을 함께 돌려줍니다
(비로그인은 `null`). 홈 카드에서 "패스 사용 중 · 30일 남음"을 그릴 때 씁니다.

```json
"point_pass": {"active": true, "plan": "report_month_pass", "cost": 1000, "days": 30,
               "expires_at": "…", "days_left": 30, "can_purchase": true, "shortage": 0}
```

## 동작 규칙

- **더블 클릭**: 같은 시점에 두 번 사면 `dedupe_key`
  (`report_month_pass:<account>:<시작시각>`)가 두 번째를 막고, 시작 시각이 매번 달라지는
  경우(만료 상태에서 연타)는 이벤트 쿨타임 60초가 막습니다. 어느 쪽이든 **1회만 차감**됩니다.
- **연장 구매**: 패스가 살아 있는 동안 사면 **현재 만료일부터** 30일이 더 붙습니다
  (겹쳐서 손해 보지 않음).
- **만료**: 저장된 플래그가 없어 되돌릴 코드도 없습니다. 만료 시각이 지나면 그때부터
  다시 포인트 차감 대상입니다(기존 `premium` role 누수 같은 문제가 생기지 않음).
- **취소(reversed)**: 취소된 구매는 기간 계산에서 빠집니다.
- **레거시 저장소**(`point_ledger` 없음): `chat_messages` 보상 행으로 같은 규칙을 씁니다.

## 앱 화면 (2026-12-11 2단계)

- 홈(지수) 탭 → 일일 레포트의 **'일일 브리핑' 바로 위** `PointEarnCard`
  (`insight_now_app/lib/widgets/point_earn_card.dart`)에 배지와 구매 버튼이 있습니다.
  - `home-point-pass-button`: `POST /api/payments/point-pass` (402면 안내 문구 표시)
  - 배지: 활성 `이용 중 · N일 남음` / 비활성 `1,000P / 30일`
- 같은 카드에서 **출석 체크**(하루 10P)와 **보상형 광고**(회당 5P)를 함께 처리하므로
  웹(`kIsWeb`, 광고 SDK 없음)에서도 포인트 적립 → 패스 구매 흐름을 시험할 수 있습니다.
- 머니톡 탭에서는 같은 카드를 중복해 그리지 않습니다(카드는 홈으로 이동).

## 확인

```bash
python -m pytest app/tests/test_point_pass.py -q
curl -s -H "Authorization: Bearer $TOKEN" https://api.hancum.com/api/payments/point-pass
```

> 주의: 앱이 **1순위로 사무실 PC(`api.hancum.com`)** 를 보므로, 새 API는 사무실 PC와
> Render 양쪽에 배포되어야 합니다(`docs/MISTAKES.md` 규칙 3).
