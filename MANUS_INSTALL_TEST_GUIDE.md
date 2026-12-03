# Insight Now — 마누스 AI 원스톱 설치·테스트 가이드 (5단계)

> 대상 환경: **윈도우 10/11 PC** + **USB로 연결한 안드로이드 테스트폰**
> 저장소: `https://github.com/Kinam80/insight-now-app` (기본 브랜치 `main`)
> 예상 소요: 처음 환경이면 40~60분, 이미 도구가 깔려 있으면 15~20분
> 이 문서는 5단계(홀짝·주사위 대전·캐릭터·강화·아레나)까지 반영된 `main`을 기준으로 합니다.

---

## 0. 이 문서로 확인해야 하는 것 (완료 기준)

1. `main` 최신 코드를 PC에서 받아 백엔드 테스트가 **전부 통과**한다.
2. Render에 배포된 API가 살아 있고 5단계 신규 엔드포인트(아레나·홀짝·주사위 대전)가 응답한다.
3. Flutter 앱을 **릴리스 APK로 빌드해 테스트폰에 설치**한다.
4. 폰에서 **E2E 체크리스트(6장)** 를 끝까지 수행하고 결과를 보고한다.

각 단계마다 **명령**, **기대 결과**, **실패 시 조치**를 적었습니다. 명령은 모두 **PowerShell** 기준이며,
프로젝트 경로는 `C:\dev\insight-now-app` 로 가정합니다. 다르면 본인 경로로 바꿔 쓰세요.

---

## 1. 준비물 체크리스트

PC에 아래가 있어야 합니다. 명령으로 한 번에 확인할 수 있습니다.

```powershell
git --version
py -3.12 --version      # 또는 python --version (3.12.x)
flutter --version       # Flutter 3.35 이상 권장 (검증: 3.50.1 / Dart 3.14)
adb version             # Android platform-tools
java -version           # JDK 17 (Flutter Gradle 빌드에 필요)
```

- [ ] Git for Windows
- [ ] Python 3.12
- [ ] Flutter SDK (Android toolchain 포함, `flutter doctor`에서 Android toolchain 체크)
- [ ] Android platform-tools(`adb`) — Android Studio 설치 시 함께 설치됨
- [ ] JDK 17 (Android Studio 내장 JDK 사용 가능)
- [ ] USB 케이블(데이터 전송 가능한 것)
- [ ] 테스트폰: **설정 → 휴대전화 정보 → 빌드번호 7회 탭**으로 개발자 옵션 활성화 후 **USB 디버깅** 켜기
- [ ] Render 대시보드 접근 권한(환경변수 확인용) — 없으면 3장부터는 읽기만 하면 됩니다

```powershell
flutter doctor -v
```

> `Android toolchain`, `Android Studio`, `Connected device` 항목이 초록이면 준비 완료입니다.
> `cmdline-tools component is missing` 이 나오면 Android Studio → SDK Manager에서 설치하세요.

---

## 2. 저장소 최신화

### 2-1. 처음 받는 경우

```powershell
mkdir C:\dev -Force
cd C:\dev
git clone --depth 1 https://github.com/Kinam80/insight-now-app.git
cd insight-now-app
```

> **주의**: 이 저장소에는 과거에 `venv/`가 커밋되어 있어 전체 클론이 매우 큽니다.
> `--depth 1`을 붙여 최신 커밋만 받으세요. `HTTP 413` 또는 시간 초과가 나면
> `git clone --depth 1 --single-branch https://github.com/Kinam80/insight-now-app.git` 를 시도하고,
> 그래도 실패하면 GitHub 웹에서 **Code → Download ZIP** 으로 받아 압축을 풀어도 됩니다(테스트에는 충분).

### 2-2. 이미 받아 둔 경우

```powershell
cd C:\dev\insight-now-app
git checkout main
git pull origin main
git log --oneline -1
```

**기대 결과**: 4단계가 머지된 `main` 최신 커밋이 보입니다. 작업 중인 변경이 있어 pull이 막히면
`git stash` 로 잠시 치워 두고 pull 후 `git stash pop` 하세요.

---

## 3. 백엔드(FastAPI) 검증

### 3-1. 가상환경과 의존성

```powershell
cd C:\dev\insight-now-app
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip
pip install -r requirements-dev.txt
```

> PowerShell에서 `Activate.ps1` 실행이 "스크립트를 실행할 수 없습니다"로 막히면:
> `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` 를 먼저 실행하세요.

### 3-2. `.env` 만들기 (중요)

`.env`는 보안상 저장소에서 제거되어 있습니다. `.env.example`을 복사해 **값을 채워야** 서버가 뜹니다.

```powershell
copy .env.example .env
notepad .env
```

채워야 하는 값(최소):

| 변수 | 설명 |
| --- | --- |
| `SUPABASE_URL` | Supabase 프로젝트 URL |
| `SUPABASE_ANON_KEY` | 공개(publishable/anon) 키 |
| `SUPABASE_SECRET_KEY` | 서버 전용 시크릿 키(service_role) |
| `JWT_SECRET` | 로그인 토큰 서명 키(임의의 긴 문자열) |
| `TOSS_SECRET_KEY` | 토스 테스트 시크릿 키(`test_sk_...`) — 없으면 결제는 "테스트 모드"로 표시됩니다 |
| `GROQ_API_KEY` | AI 리포트 생성용(없어도 앱 실행은 가능) |
| `ADMIN_EMAILS` | (선택) 운영 콘솔 관리자 이메일. 쉼표로 여러 개. 비우면 `hancum2@gmail.com` |

값은 Render 대시보드 → 서비스 → **Environment** 에서 그대로 복사해 오면 됩니다.
**절대 `.env`를 커밋하거나 채팅에 붙이지 마세요.**

4단계에서 새로 추가된 **선택** 변수(기프티콘 자동 발송):

| 변수 | 설명 |
| --- | --- |
| `GIFTCARD_WEBHOOK_URL` | 상용 기프티콘 API 주소. **비워 두면 기존 수동 발송** 그대로 동작 |
| `GIFTCARD_API_KEY` | 위 API의 인증 키 |
| `GIFTCARD_PROVIDER` | `manual` / `webhook` 강제 지정(기본은 URL 유무로 자동 결정) |

### 3-3. 백엔드 테스트 실행

```powershell
python -m pytest app/tests -q
```

**기대 결과**: `256 passed` (5단계 아레나·홀짝·주사위 대전 포함)

실패하면:

```powershell
python -m pytest app/tests -q --maxfail=1 -x
```

로 첫 실패 지점의 로그를 확인하고, **명령 전문과 마지막 30줄**을 보고서에 붙여 주세요.

### 3-4. 로컬 서버 기동(선택, 5분)

```powershell
uvicorn app.main:app --reload --port 8000
```

다른 PowerShell 창에서:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/api/chat/community/phase4/health
Invoke-RestMethod http://127.0.0.1:8000/api/chat/community/phase5/health
Invoke-RestMethod http://127.0.0.1:8000/api/chat/community/legal/probability
```

**기대 결과**
- `/health` → `status = ok`
- `/api/chat/community/phase4/health` → `phase = 4`, `legal.documents` 4종, `probability.games = 7`
- `/api/chat/community/phase5/health` → `phase = 5`, `arena.mode = table|memory`, `arena.equipment_items = 9`, `games.oddeven.rtp = 0.94`
- `/api/chat/community/legal/probability` → `games` 7개, 각 게임 `rtp_label` 포함

> 참고: 5단계는 **새 SQL이 하나 있습니다.** Supabase SQL Editor에서 `supabase_phase5.sql`을 실행해야
> 아레나 캐릭터·장비·전적이 DB에 저장됩니다. 실행하지 않아도 앱은 메모리 폴백으로 동작하지만
> 서버를 재시작하면 캐릭터가 사라지므로, 배포 전에 반드시 실행해 주세요.
> (`phase5/health`의 `arena.mode`가 `table`이면 적용 완료, `memory`면 미적용입니다.)

---

## 4. Render 라이브 확인

무료 인스턴스는 잠들어 있으면 **첫 응답이 40~60초** 걸립니다. 첫 요청은 느려도 정상입니다.

```powershell
$base = "https://insight-now-app.onrender.com"
Invoke-RestMethod "$base/health"
Invoke-RestMethod "$base/api/chat/community/phase3/health"
Invoke-RestMethod "$base/api/chat/community/phase4/health"
Invoke-RestMethod "$base/api/chat/community/phase5/health"
Invoke-RestMethod "$base/api/chat/community/legal/notices" | Select-Object version, effective_date
Invoke-RestMethod "$base/api/chat/community/legal/probability" | Select-Object -ExpandProperty games | Select-Object id, rtp_label
Invoke-RestMethod "$base/api/payments/config"
```

**기대 결과**

| 엔드포인트 | 기대 |
| --- | --- |
| `/health` | `status: ok` |
| `/api/chat/community/phase3/health` | `phase: 3`, `gift_cards.voucher_fields: true` |
| `/api/chat/community/phase4/health` | `phase: 4`, `payments.payment.mode: test` |
| `/api/chat/community/phase5/health` | `phase: 5`, `arena.mode: table`(SQL 적용 시), `games.diceduel.rtp: 0.9469` |
| `/api/chat/community/legal/notices` | `version: 2026.12.03`, 문서 4건 |
| `/api/chat/community/legal/probability` | 게임 7건, `oddeven` 94.0% · `diceduel` 94.7% 포함 |
| `/api/payments/config` | `provider: toss`, `mode: test`, `warning` 문구 |

`/api/payments/config`가 404라면 Render가 아직 4단계 커밋을 배포하지 않은 것입니다(3장 로컬 테스트는 계속 진행 가능).

---

## 5. Flutter — 분석·테스트·릴리스 APK 빌드

```powershell
cd C:\dev\insight-now-app\insight_now_app
flutter pub get
flutter analyze
flutter test
```

**기대 결과**

| 명령 | 기대 |
| --- | --- |
| `flutter pub get` | `Got dependencies!` |
| `flutter analyze` | **0 errors, 0 warnings** (info 30여 건은 Flutter 3.50의 deprecation 안내 — 실패 아님) |
| `flutter test` | `23 tests passed` (4단계 20건 + 5단계 신규 화면 3건) |

이제 릴리스 APK:

```powershell
flutter build apk --release
```

**기대 결과**: `build\app\outputs\flutter-apk\app-release.apk` 생성, 마지막 줄 `✓ Built build\app\outputs\flutter-apk\app-release.apk`

> - 릴리스 빌드는 현재 **디버그 키로 서명**됩니다(테스트 설치용, 스토어 업로드용 아님). 정상입니다.
> - 광고: 디버그 빌드는 Google 테스트 광고, 릴리스 빌드는 등록된 실제 보상형 광고 단위를 씁니다.
>   실제 광고가 안 뜨면 AdMob 계정 심사 상태일 수 있으니 "광고 로드 실패" 안내가 나와도 실패로 보지 말고 기록만 해 주세요.
> - `Gradle build failed` + `Unsupported class file major version` → JDK가 17이 아닙니다. Android Studio → Settings → Build Tools → Gradle → **Gradle JDK: 17** 로 지정 후 재시도.

---

## 6. 테스트폰에 설치 (USB/ADB)

1. 폰에서 **개발자 옵션 → USB 디버깅** 켜기
2. USB 연결 후 폰에 뜨는 **"USB 디버깅을 허용하시겠습니까?"** → **허용**(항상 허용 권장)
3. PC에서:

```powershell
adb devices
```

**기대 결과**: 아래처럼 기기 1대가 `device` 상태로 보여야 합니다.

```
List of devices attached
R58R1234ABCD    device
```

`unauthorized` 이면 폰 화면의 허용 팝업을 확인하고, `offline` 이면 케이블을 뺐다 다시 꽂으세요.

```powershell
adb install -r build\app\outputs\flutter-apk\app-release.apk
```

**기대 결과**: `Success`

`INSTALL_FAILED_UPDATE_INCOMPATIBLE` 이면 기존 앱을 지우고 다시 설치:

```powershell
adb uninstall com.example.insight_now_app
adb install -r build\app\outputs\flutter-apk\app-release.apk
```

앱 실행 + 로그 보기:

```powershell
adb shell monkey -p com.example.insight_now_app -c android.intent.category.LAUNCHER 1
adb logcat -s flutter:V
```

---

## 7. E2E 테스트 체크리스트 (폰에서 직접 수행)

각 항목을 수행하고 **PASS/FAIL**과 실패 시 화면 캡처를 남겨 주세요.
계정은 새로 하나 만들어 테스트하는 것을 권장합니다(포인트·칩 상태가 깨끗해야 확인이 쉽습니다).

| # | 화면 / 동작 | 기대 결과 | 확인 포인트 |
| --- | --- | --- | --- |
| 1 | 앱 최초 실행 → 회원가입 → 로그인 | 가입 후 자동 로그인, 하단 탭 6개(뉴스·시장·ETF·정부통계·커뮤니티·설정) 표시 | 닉네임이 커뮤니티 상단에 표시 |
| 2 | 커뮤니티 → 출석 체크 | `+10P` 적립, "오늘 출석 완료"로 바뀜, 두 번째 탭은 거절 | 리워드 포인트만 증가(게임 칩 아님) |
| 3 | 커뮤니티 → 수익 자랑 글 작성 | 글이 피드에 보이고 포인트·칩 보너스 적립 | 글 작성 적립은 하루 상한 내에서만 |
| 4 | 아케이드 → **777 슬롯** 1회 | 3×3 릴 결과와 배당이 함께 표시, 칩 잔액이 베팅·정산만큼 변동 | 결과 라인과 지급 배당이 일치 |
| 5 | 아케이드 → **드랍볼** 1회 | 7단 핀 궤적과 최종 칸이 일치, 배율 표시 | 칸 배율과 지급 칩 일치 |
| 6 | 아케이드 → **러너** 1회 | 도전/멈춤 선택, 폭탄이면 베팅 몰수·멈추면 배율 정산 | 5개 통과 시 자동 정산 |
| 7 | 아케이드 → **블랙잭** 1판 | 히트/스탠드/더블 동작, 딜러 17에서 멈춤, 블랙잭 3:2 | 칩 전용(포인트 사용 불가) |
| 8 | 아케이드 → **하이로우 세븐** 1판 | 기준 카드별 하이/로우 배당 자동 표시, 같은 숫자는 50% 환급, 7은 10배 | 진입 시 자동 베팅이 일어나지 않음 |
| 9 | 명예 상점 → 칭호 해금 → 장착 | 칩 차감, 프로필에 칭호 표시 | 이미 보유한 칭호 재구매 시 안내 |
| 10 | 명예 상점 → **광고 제거 1일권** 구매 | 구매 즉시 적용, 만료 시각 표시 | 설정 → 내 이용권한에 "광고 제거 적용" |
| 11 | 주간 리더보드 카드 | 이번 주 순위/내 순위 표시(데이터 없으면 "아직 기록 없음" 안내) | 앱이 죽지 않아야 함 |
| 12 | 보상형 광고 시청 → 적립 | `+5P`, 30초 쿨다운, 하루 5회(25P) 한도 안내 | 적립은 리워드 포인트 |
| 13 | 기프티콘 교환(예: 편의점 3,000원) | 포인트 차감, "신청 중" 상태, **내 기프티콘 보관함**에 표시 | 웹훅 미설정이면 `auto_fulfilled=false` |
| 14 | (관리자) 발송 처리 | `/admin` → 기프티콘 발송에 번호 입력 → 앱 보관함이 "발송 완료"+번호 표시 | 관리자 계정 필요 |
| 15 | 설정 → **내 이용권한** 카드 | 프리미엄(무료 이용자), 광고, **결제 모드: 테스트 결제** 표시 | 서버 `/api/payments/entitlements`와 일치 |
| 16 | 설정 → **이용약관·개인정보처리방침** | 4개 탭(약관·개인정보 / 금융투자 면책 / 재화 정책 / 확률 공시) 화면 | 상단에 "약관 2026.12.03 시행" |
| 17 | 설정 → **금융투자 면책 고지** | "본 앱의 AI 리포트·뉴스·통계는 투자 권유가 아니며 투자 책임은 본인에게 있습니다." 노출 | 문구가 정확히 보여야 함 |
| 18 | 설정 → **아케이드 확률·환수율 공시** | 게임 7종과 환수율(777 96.0%, 드랍볼 95.3%, 러너 97.5%, 블랙잭 99.4%, 하이로우 92.3%, 홀짝 94.0%, 주사위 대전 94.7%) | 1회 최대 베팅 표시 |
| 19 | 재화 정책 탭 | "게임 칩은 현금·상품권으로 환전할 수 없습니다", "환전 불가" 배지 | 리워드 포인트=출석·광고 적립 명시 |
| 20 | 커뮤니티 → **법적 고지·확률·환수율 공시** 카드 | 16~18과 같은 화면으로 이동 | 아케이드 카드 바로 아래 |
| 21 | 아케이드 → **홀짝 주사위** 1회 | 주사위(1~6) 또는 숫자(1~100) 선택, 홀/짝 적중 시 1.88배, 빗나가면 베팅 몰수 | 결과 숫자와 홀/짝 표시가 일치 |
| 22 | 아케이드 → **주사위 대전** 1회 | 내 2d6 vs 딜러 2d6 합계 비교, 승리 1.88배·무승부 원금 환급 | 두 주사위 눈 합계와 결과 일치 |
| 23 | 커뮤니티 → **캐릭터 아레나** 진입 | 캐릭터 자동 생성(브론즈·레이팅 1000), 기본 스탯 4종 표시 | 캐릭터 탭에서 전적 0전 |
| 24 | 아레나 → **장비 · 강화** | 칩으로 장비 구매(첫 장비 자동 장착), 보유 장비 +1 강화(성공/실패 안내, 실패해도 레벨 유지) | 칩 잔액이 구매·강화 비용만큼 감소 |
| 25 | 아레나 → **대전** | AI(연습/보통/챔피언) 예상 승률·보상 배율 표시, 도전 시 턴별 전투 로그와 결과·레이팅 변동 표시 | 보상 배율 1.00~4.00배, 기대 환수율 94% 이하 |
| 26 | 아레나 → **랭킹** | 레이팅 순위표(내 캐릭터 강조), PvP 상대 목록(같은 상대 하루 5회 제한) | 다른 유저 캐릭터가 없으면 안내 문구 |

### 비행기 모드(오프라인) 확인 — 30초

폰을 비행기 모드로 바꾸고 **설정 → 아케이드 확률·환수율 공시**를 열어 보세요.
서버에 연결하지 못해도 **내장 고지**로 4개 탭과 게임 7종(홀짝·주사위 대전 포함)이 그대로 보여야 합니다(스토어 심사 요건).

---

## 8. 5단계 신규 기능 빠른 확인 (선택, API로 확인)

폰 로그인 후 토큰이 필요합니다. 간단히는 **앱 화면(15~19번)** 으로 확인하면 충분하고,
API로도 보고 싶다면:

```powershell
# 1) 로그인 토큰 받기 (테스트 계정)
$login = Invoke-RestMethod -Method Post -Uri "$base/api/auth/login" `
  -ContentType "application/json" `
  -Body '{"email":"테스트계정@example.com","password":"비밀번호"}'
$token = $login.access_token

$h = @{ Authorization = "Bearer $token" }
Invoke-RestMethod -Uri "$base/api/payments/entitlements" -Headers $h | ConvertTo-Json -Depth 6
Invoke-RestMethod -Uri "$base/api/chat/community/arena/character" -Headers $h | ConvertTo-Json -Depth 6
Invoke-RestMethod -Uri "$base/api/chat/community/arena/shop" -Headers $h | Select-Object -ExpandProperty items | Select-Object id, price_chips, owned
Invoke-RestMethod -Uri "$base/api/chat/community/arena/bots" -Headers $h | Select-Object -ExpandProperty bots | Select-Object id, win_chance, win_payout_multiplier
```

**기대 결과**: `is_premium`, `ad_free_until`, `honor_ad_free_active`, `payment_mode` 가 모두 들어 있고,
`legal.version = 2026.12.03`, `currency_policy.game_chips.cash_value = false`.
아레나 응답에는 `character.stats`(공격·방어·체력·치명타), `equipment`(9종), `chips`(잔액)가 들어 있습니다.

> 응답 필드 이름이 앱 화면과 다르면 그대로 캡처해 보고해 주세요.

---

## 9. 문제 해결 (자주 나오는 것)

| 증상 | 원인 / 조치 |
| --- | --- |
| `RuntimeError: Supabase 환경변수가 없습니다` | `.env` 누락 또는 값 비어 있음 → 3-2장 다시 |
| `git clone` 이 413 / 매우 느림 | 저장소에 `venv/`가 커밋된 이력 때문 → `--depth 1` 또는 ZIP 다운로드 |
| `flutter doctor`에서 Android toolchain 빨강 | Android Studio SDK Manager에서 Android SDK + cmdline-tools 설치 후 `flutter doctor --android-licenses` |
| `flutter analyze`에서 info만 잔뜩 | 정상(Flutter 3.50 deprecation 안내). **error/warning 0** 이면 통과 |
| `adb devices`에 `unauthorized` | 폰의 USB 디버깅 허용 팝업 확인, 케이블 교체 |
| `INSTALL_FAILED_UPDATE_INCOMPATIBLE` | `adb uninstall com.example.insight_now_app` 후 재설치 |
| 앱 실행 직후 흰 화면/종료 | `adb logcat -s flutter:V` 마지막 50줄 캡처 |
| Render 첫 요청이 60초 | 무료 인스턴스 콜드 스타트 — 정상, 두 번째부터 빠름 |
| 로그인은 되는데 커뮤니티가 401 | Render의 `JWT_SECRET`과 서버 재시작 여부 확인 |
| 보상형 광고가 안 뜸 | AdMob 계정 심사/재고 문제일 수 있음 — 실패 문구만 기록 |
| 기프티콘 교환이 "신청 중"에서 안 바뀜 | 웹훅 미설정 시 정상(수동 발송). 관리자 콘솔에서 발송 처리 |
| `/admin` 로그인 뒤 "관리자 권한이 없습니다. (계정 역할: free)" | 로그인한 이메일이 관리자 목록에 없음 → Render `ADMIN_EMAILS`에 그 이메일 추가, 또는 Supabase SQL로 `role='admin'` 지정 |
| `/admin` 로그인 자체가 "이메일 또는 비밀번호가 잘못되었습니다" | 비밀번호/계정 문제 → `/admin` 화면의 "관리자 비밀번호 재설정 메일 받기" 또는 Supabase 대시보드 Auth → Users 에서 비밀번호 재설정 |
| `/admin` 로그인이 "서버 오류(500)" 또는 503 | Render `JWT_SECRET` 미설정 — Environment에 긴 임의 문자열 추가 후 재배포 |

---

## 10. 보고 양식 (이대로 정리해 주세요)

```
[환경]
- Windows: 11 23H2 / Python: 3.12.x / Flutter: 3.50.1 / JDK: 17 / 폰: 갤럭시 S22 (Android 15)
- 커밋: main @ <git log --oneline -1 결과>

[백엔드]
- pytest: 256 passed / 실패 n건 (실패 시 로그 첨부)
- 로컬 phase4/health: phase=4, games=7, fulfillment=manual
- 로컬 phase5/health: phase=5, arena.mode=table|memory, equipment_items=9

[Render]
- /health: ok
- phase4/health: phase=4 (또는 404 → 배포 지연)
- phase5/health: phase=5, arena.mode (또는 404 → 배포 지연)
- payments/config: mode=test

[Flutter]
- analyze: 0 errors, 0 warnings (info n건)
- test: 23 passed
- build apk --release: 성공 / 경로
- adb install: Success

[E2E]
- 1~26번: PASS ___ / FAIL ___ (실패 항목 번호 + 화면 캡처)
- supabase_phase5.sql 실행 여부: 예/아니오 (phase5/health arena.mode)
- 오프라인 고지 화면: PASS/FAIL
- 특이사항: (크래시, 광고 미노출, 느린 응답 등)

[첨부]
- 스크린샷: 가입, 출석, 아케이드 각 게임 결과, 명예 상점, 보관함, 설정 이용권한, 약관 탭, 확률 공시 탭
- 실패 로그
```

---

## 참고: 스토어 출시 전에 남은 일 (이번 단계 범위 아님)

- `applicationId`가 아직 `com.example.insight_now_app` 입니다. 출시 전 **고유 ID**로 바꿔야 합니다.
- 릴리스 서명 키(keystore)와 스토어 업로드용 `app bundle(.aab)` 준비가 필요합니다.
- 실제 결제를 켜려면 Render 환경변수의 Toss 키를 `live_...`로 바꾸면 되고, 앱의 결제 모드 표시도 자동으로 "실결제"로 바뀝니다.
- 기프티콘 자동 발송은 상용 API 계약 후 `GIFTCARD_WEBHOOK_URL`·`GIFTCARD_API_KEY`만 넣으면 코드 수정 없이 켜집니다.
