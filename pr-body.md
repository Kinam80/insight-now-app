## 요약

`pickle-launcher` **v1.6.9 → v1.6.10**. 텔레그램 봇 토큰만 넣으면 **chat_id 를 스스로 찾아** APK 를 보내고, **폰 리모콘(8765)** 에서 텔레그램·외부 터널 토큰을 넣고 **공유용 APK 빌드**까지 할 수 있게 했습니다. 집 PC 앞에 가지 않고 폰만으로 `업데이트 → 토큰 → APK 텔레그램 수신` 을 끝내는 것이 목적입니다.

## 1. 텔레그램 Chat ID 자동 찾기 (`getUpdates`)

- `telegram_detect_chat_id(token)` — `GET https://api.telegram.org/bot{token}/getUpdates?offset=-100&limit=100&timeout=0` 으로 최근 업데이트를 받아 대화방을 고릅니다.
  - `message.chat.id` · `my_chat_member.chat.id` · `channel_post` · `callback_query.message.chat.id` 등을 모두 봅니다.
  - **개인 대화(private)를 우선**하고, 없으면 가장 최근 대화를 씁니다(그룹에 봇을 넣어 둔 경우에도 1:1 로 보냄).
  - 비어 있으면 → `텔레그램에서 봇에게 /start 를 한 번 보낸 뒤 다시 시도해 주세요.`
  - 401/409/연결 실패 문구에 **토큰·주소를 넣지 않습니다**.
- `resolve_telegram_chat_id(config)` — 토큰만 있고 `telegram_chat_id` 가 비어 있으면 찾아서 **설정 파일에 저장**합니다.
- 적용 지점: ① 설정 창 저장 ② `[📦 공유용 APK 만들기]` 전송 직전(작업 스레드) ③ 폰 리모콘 저장 ④ `--telegram-find-chat`.

## 2. 설정 파일 고정 경로 · 외부 `.bat` 호환

| 위치 | 설명 |
|---|---|
| **`%USERPROFILE%\.pickle-launcher\telegram.json`** | **고정 경로 (외부 `.bat`·폰 리모콘이 바로 씀)** · `PICKLE_LAUNCHER_TELEGRAM` 로 변경 가능 |
| `%APPDATA%\PickleLauncher\config.json` | 예전부터 쓰던 키 그대로 |

```json
{ "telegram_bot_token": "123456789:AAH...", "telegram_chat_id": "" }
```

- 두 파일의 **키 이름이 같습니다**: `telegram_bot_token` · `telegram_chat_id` (`bot_token`/`token`, `chat_id` 도 읽음, `{"telegram": {...}}` 중첩도 허용).
- 값이 있는 **telegram.json 이 우선**합니다(런처는 저장할 때 두 곳에 함께 씁니다).
- CLI: `--telegram-info`(토큰은 `123456…` 로 가려서 표시) · `--telegram-find-chat`(찾아서 저장).

## 3. APK 내보내기 = 자동 전송

- `apk_export_telegram` 기본값 **True**. 봇 토큰만 있으면 전송합니다(chat_id 는 그때 자동).
- 성공 로그 **`✔ 텔레그램으로 APK 전송 완료! (12.3MB) · 권기남`**, 50MB 초과면 **파일만 남기고 안내**.
- v1.6.9 이하 기본값(False)으로 저장된 설정은 chat_id 가 없을 때만 한 번 켭니다(직접 끈 설정은 유지).

## 4. 폰 리모콘 (v8765) — 회사·밖에서 폰만으로

- **✈️ 텔레그램으로 APK 받기** 카드 — 봇 토큰 붙여넣기 → `POST /api/telegram` → 저장 + `getUpdates` 로 chat_id 자동 (토큰은 응답·화면에 되돌려 보내지 않고 `123456…` 로만 표시).
- **🌐 외부 터널** 카드 — 프로젝트 이름 + 터널 토큰(+고정 주소) → `POST /api/tunnel` → `tunnel_tokens.json` 병합 저장.
- 프로젝트 카드에 **[📦 공유 APK]** — PC 에서 빌드 → 폴더 저장 → 텔레그램 전송, 진행 로그는 폰 로그창에 그대로.
- **[🔁 런처 다시 시작]** — 폰에서 요청한 업데이트는 설치 뒤 **2초 뒤 자동 재시작**(PC 앞에 가지 않아도 새 버전이 뜸).
- 두 저장 주소는 PIN 세션 + `X-Pickle-Remote` 헤더를 똑같이 요구합니다(임의 명령 실행 없음).

## 검증

- `pytest app/tests/test_pickle_launcher.py tools/pickle-launcher/tests -q` → **558 passed, 2 skipped**
  - 신규 `tests/test_pickle_launcher_telegram.py`: getUpdates 모킹(개인 우선·my_chat_member·빈 응답 `/start`·401·연결 실패), 설정 경로·키 별칭·우선순위, `sendDocument` 성공 문구/50MB, resolve 저장, 리모콘 라우트(로그인·CSRF), export·restart 동작 목록, Tk 스텁 화면 연결.
- `--version` → `1.6.10`, `--telegram-info` 동작 확인.

> 보안: 봇 토큰은 코드·커밋·로그·문서에 넣지 않았습니다(공개 저장소). 테스트도 가짜 토큰만 씁니다.
