# 포인트 원장 운영 안내 (검증·모니터링)

`insight-now-app` 커뮤니티 포인트 원장(`point_ledger`)의 v2 기능을 켜고 점검하는 순서입니다.

## 1. 무엇이 추가되었나

| 기능 | 내용 |
| --- | --- |
| 일일 출석 | `POST /api/chat/community/checkin` — KST 하루 1회, 10P. 같은 날 재요청은 409. |
| 이벤트 쿨타임 | 같은 이벤트의 연속 지급을 거절합니다(예: 라운지 메시지 12초). 출석은 KST 자정까지. |
| 중복 지급 방지 | `dedupe_key` 유니크 + 글/댓글 id 기반 보상 키. |
| 지급 보류(flagged) | 일일/한 건/게임 지급 상한을 넘으면 원장에 `flagged`로 기록하고 잔액에서 제외합니다. |
| 계정 차단(blocked) | 비정상적으로 큰 적립(10,000P 초과)은 계정을 즉시 차단합니다. 차단 계정은 적립·게임·사용 API가 403입니다. |
| 관리자 검토 | 보류 항목 승인(`posted`)/취소(`reversed`), 계정 차단·해제. |
| 일일 출석 대조 | KST 날짜별 출석 인원 × 10P와 실제 지급 합계를 비교해 불일치를 표시합니다. |

정책 값은 `app/services/points.py`의 `EVENT_COOLDOWNS`, `DAILY_EARN_CAPS`,
`MAX_SINGLE_AWARD`, `HARD_ANOMALY_AWARD`, `GAME_MAX_PAYOUTS`에 모여 있습니다.

## 2. 켜는 순서 (중요)

앱은 SQL 적용 전에도 예전처럼 동작합니다. 새 기능은 아래 순서로 켜집니다.

1. Supabase Dashboard → SQL Editor에서 `supabase_point_ledger.sql` 전체를 실행합니다.
   (여러 번 실행해도 안전합니다. v1에서 만든 함수는 새 시그니처로 교체됩니다.)
2. 배포된 API에서 확인합니다.

   ```bash
   curl -s "https://insight-now-app.onrender.com/api/chat/community/points/health?refresh=true"
   ```

   기대값:

   ```json
   {
     "mode": "ledger",
     "ledger_schema": "v2",
     "anomaly_rules": true,
     "account_status": true,
     "enforcement": "ledger"
   }
   ```

   - `mode: "legacy"` → SQL이 아직 실행되지 않았습니다.
   - `mode: "ledger", ledger_schema: "v1"` → 예전 SQL만 적용된 상태입니다(새 규칙 비활성, 앱은 정상 동작).
3. SQL 적용 직후에는 서버의 60초 캐시 때문에 `?refresh=true`를 붙여 확인하세요.

## 3. 정기 점검

### API (관리자 JWT 필요)

```bash
# 최근 7일 출석 대조 + 보류/차단 요약
GET /api/admin/community/ledger/audit?days=7
GET /api/admin/community/ledger/audit?date=2026-12-02

# 검토할 보류 항목
GET /api/admin/community/ledger/flagged?limit=100

# 검토/차단 계정
GET /api/admin/community/ledger/accounts?status=blocked

# 보류 항목 승인 / 취소
POST /api/admin/community/ledger/entries/{entry_id}/review
{"decision": "approve"}   # 또는 "reject"

# 계정 상태 변경(차단 해제 포함)
POST /api/admin/community/ledger/accounts/{account_key}/status
{"status": "active", "reason": "검토 완료"}
```

### CLI

`SUPABASE_URL`·`SUPABASE_SECRET_KEY`가 있는 환경(Render Shell 등)에서 실행합니다.

```bash
python scripts/audit_point_ledger.py                       # 최근 7일 대조
python scripts/audit_point_ledger.py --date 2026-12-02     # 특정 날짜
python scripts/audit_point_ledger.py --list-flagged        # 보류 항목
python scripts/audit_point_ledger.py --list-accounts --status blocked
python scripts/audit_point_ledger.py --approve 1234        # 보류 승인
python scripts/audit_point_ledger.py --reject 1235         # 보류 취소
python scripts/audit_point_ledger.py --unblock user:ab12…  # 차단 해제
python scripts/audit_point_ledger.py --json --strict       # 모니터링용(불일치·보류 시 종료 코드 1)
```

종료 코드: `0` 정상, `1` 불일치(또는 `--strict`에서 보류 존재), `2` 실행 오류.

### SQL에서 직접 확인

```sql
select * from public.point_ledger_checkin_reconciliation order by checkin_date desc limit 7;
select account_key, status, flag_count, reason, updated_at
  from public.user_point_status where status <> 'active' order by updated_at desc;
select id, account_key, delta, action, flag_reason, created_at
  from public.point_ledger where status = 'flagged' order by created_at desc limit 20;
```

## 4. 동작 메모

- 잔액(`point_balances`)은 `status = 'posted'` 행만 합산합니다. 보류(`flagged`)·취소(`reversed`)는 잔액에 들어가지 않습니다.
- 보류가 생기면 계정 상태가 자동으로 `flagged`가 되고, 그 뒤 적립은 모두 보류됩니다. 검토 후 `active`로 돌려 주세요.
- 10,000P 초과 적립은 계정을 `blocked`로 바꿉니다. 관리자 조정(`admin_adjustment`)과 레거시 이월(`legacy_import`)은 상한·차단 검사를 적용하지 않습니다.
- 원장이 없는(legacy) 환경에서도 출석·쿨타임·차단은 동작하지만, 계정 상태는 서버 프로세스 메모리에만 남습니다(`health.enforcement = "memory"`). 운영에서는 SQL 적용을 권장합니다.

## 5. 게임 칩은 별도 원장 (`chip_ledger`)

명예 포인트(`point_ledger`)와 게임 칩(`chip_ledger`)은 **서로 환전되지 않는 두 원장**입니다.
그래서 관리자 **"명예 포인트·계급 수동 조정"**으로 포인트를 아무리 올려도 **게임 칩은 그대로**입니다.
(포인트만으로 칩을 채우면 앱테크 포인트가 게임 재화가 되어 재화 분리 원칙이 깨지기 때문입니다.)

칩을 직접 지급·회수해야 할 때는 관리자 콘솔 `/admin` → **머니톡·계급** 탭의
**"게임 칩 수동 조정"** 패널을 씁니다(대상·조정 칩·사유 → [잔액 확인] → [칩 조정 적용]).
대상 칸에는 **닉네임·이메일·사용자 ID(UUID)** 를 모두 넣을 수 있고, 회원 관리 탭의
각 회원 행에 있는 **[포인트]** 버튼을 누르면 그 회원의 이메일이 두 패널의 대상 칸에
바로 채워집니다.

```bash
# 두 잔액 함께 보기 (관리자 JWT 필요)
GET /api/admin/community/balances?nickname=기남
GET /api/admin/community/balances?nickname=hancum2@gmail.com

# 게임 칩 조정 (delta 음수는 차감, 잔액을 넘는 차감은 잔액까지만 적용)
POST /api/admin/community/chips
{"nickname": "기남", "delta": 10000, "reason": "제보 보상 칩"}
# → {"nickname": "기남", "adjusted": 10000, "chip_balance": 10500, "point_balance": 0, "level": …, "points": 0}
```

- 기록은 `chip_ledger`에 `action = 'admin_adjustment'`, `reason = '관리자 조정: …'`로 남습니다.
- 잔액이 0인 계정을 더 차감하면 422(한국어 메시지)입니다.
- 조정 결과는 앱의 게임 화면을 다시 열거나 **앱으로 돌아올 때(lifecycle resumed)**·게임 잔액을 재조회할 때 표시됩니다.
- 처음 잔액을 조회하는 계정은 시작 칩 500칩이 함께 지급됩니다(앱과 같은 규칙).
- 식별자는 최대 120자까지 받습니다(긴 이메일·36자 UUID 대응). 관리자 정제는 18자로 자르거나 커뮤니티 금칙어 필터를 적용하지 않습니다.

### 5-1. 없는 대상은 404입니다 (`legacy:` 별칭 생성 중단)

포인트 조정·칩 조정·잔액 조회 모두 **실제 가입 회원만** 대상입니다.
대상이 실회원이 아니면(닉네임 오타·미가입 이메일·잘못된 UUID) 셋 다 `404`와
`"실제 회원의 표시 이름·이메일·사용자 ID를 입력해 주세요. 레거시 별칭에는 조정할 수 없습니다."`를
돌려 줍니다.

예전에는 잔액 조회가 없는 닉네임을 `legacy:<닉네임>`으로 읽어 시작 칩 500칩을 새로
만들었습니다. 그 칩은 휴대폰 계정(`user:<uuid>`)과 다른 원장이라 관리자 화면에만
가짜 잔액이 보이고 앱에는 반영되지 않았습니다. 지금은 그런 별칭을 만들지 않습니다.

### 5-2. 공개 프로필은 이메일·UUID를 해석하지 않습니다

앱의 공개 프로필 `GET /api/chat/community/profile/{nickname}`은 **표시 이름이 정확히 일치하는
회원**만 찾습니다(`points.account_for_nickname`). 이메일·UUID를 훑는
`points.account_for_identifier`는 관리자 API 전용입니다.

- 외부인이 이메일로 `GET /api/chat/community/profile/hancum2@gmail.com`을 호출해도
  가입 여부·닉네임·포인트가 드러나지 않습니다(없는 닉네임과 같은 0P 응답).
- 미스마다 `users` 전체를 훑던 500행 스캔도 없어졌습니다.
- 해석 중 오류는 조용히 삼키지 않고 `logger.warning`으로 남깁니다.
