# 서버 자동 전환(1순위 사무실 PC → 2순위 Render)

앱은 **1순위 사무실 PC 서버(`https://api.hancum.com`)** 를 먼저 쓰고, 그 서버가 이 앱의
API를 제공하지 못하면 **2순위 Render(`https://insight-now-app.onrender.com`)** 로 자동으로
넘어갑니다. 사무실 서버에 `insight-now-app`이 올라오면 **앱을 다시 빌드하지 않아도** 자동으로
1순위를 씁니다.

## 왜 `/health` 200만으로 판단하지 않는가

`office-server-v2`(사무실 PC)는 `insight-now-app` 라우터가 아직 없는데도 `/health`에 200을
돌려줍니다. 그래서 "HTTP 200"만 보면 1순위가 정상이라고 오판해, 앱이 모든 요청을 엉뚱한
서버로 보내게 됩니다.

그래서 `ServerFailover`는 다음 두 가지 중 **하나**를 만족해야 1순위를 정상으로 인정합니다.

1. `GET /health` 응답의 `service`가 `insight-now-api`이다(이 앱 전용 표식).
2. `GET /api/chat/community/phase5/health`가 200이고 `phase: 5`, `status: "success"`를 담고
   있다(이 앱 전용 라우터가 실제로 마운트됨).

현재 사무실 서버는 `/health`에 `app: "office-server-v2"`를 돌려주고 5단계 헬스는 404이므로
**Render로 접속**합니다.

```bash
curl -s https://api.hancum.com/health
# {"status":"ok", ..., "app":"office-server-v2", ...}
curl -s -o /dev/null -w '%{http_code}\n' https://api.hancum.com/api/chat/community/phase5/health
# 404
curl -s https://insight-now-app.onrender.com/health
# {"status":"ok","service":"insight-now-api", ...}   ← 이 표식이 있어야 1순위로 인정
```

## 동작 방식

| 시점 | 하는 일 |
| --- | --- |
| 앱 시작(`main()`의 `ServerFailover.start()`) | 1순위를 3초 안에 프로브. 정상이면 1순위, 아니면 2순위로 시작 |
| 요청 실패(연결 오류·타임아웃·5xx) | 1순위를 다시 프로브해, 실제로 이 앱의 API가 없으면 2순위로 전환. GET은 새 주소로 한 번 재시도 |
| 5분마다(기본값) | 1순위 복구 여부를 확인. 살아나면 자동으로 1순위로 복귀 |
| `--dart-define=API_BASE_URL=...` | 자동 전환을 끄고 그 주소만 사용 |

안전장치:

- **POST는 절대 자동 재시도하지 않습니다.** 게임 베팅·포인트 차감·결제 요청이 두 번 도착하면
  칩이나 포인트가 두 번 빠지기 때문입니다. 서버 전환은 다음 요청부터 적용됩니다.
- **404만으로 서버를 바꾸지 않습니다.** 게시글·ETF가 없는 정상 응답일 수 있어, 서버 교체는
  항상 프로브로 확인한 뒤에만 합니다.
- 실패가 몰려도 프로브는 10초에 한 번만, 동시에 여러 개가 실패해도 한 번씩만 돕니다.

## 코드 지도

| 파일 | 역할 |
| --- | --- |
| `lib/services/server_failover.dart` | 1·2순위 후보, 프로브, 전환·복구 판단 |
| `lib/services/api_http.dart` | 앱의 모든 API 요청이 거치는 래퍼(실패 통보·GET 재시도) |
| `lib/constants/api_constants.dart` | 주소가 상수가 아니라 **지금 서버**를 가리킴 |
| `lib/main.dart` | 앱 시작 시 `ServerFailover.instance.start()` |
| `test/server_failover_test.dart` | 1순위 정상/530/404/타임아웃/복구 전환과 재시도 규칙 |

## 사무실 서버에 이 앱을 올릴 때

1. `office-server-v2`에서 `insight-now-app`의 FastAPI 앱(또는 라우터)을 마운트합니다.
2. `https://api.hancum.com/health`가 `service: "insight-now-api"`를 돌려주거나,
   `/api/chat/community/phase5/health`가 200이면 앱은 아무 수정 없이 1순위로 전환됩니다.
3. 앱을 다시 켜면 1순위를 쓰고, 켜 둔 상태에서도 5분 안에 1순위로 넘어갑니다.
