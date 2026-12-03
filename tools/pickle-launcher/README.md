# 피클 원클릭 설치·실행기

윈도우 PC에서 **터미널 명령·VS Code·Manus 없이** 버튼 몇 번으로
GitHub 프로젝트를 최신으로 받아 → **안드로이드 폰에 설치**하거나 → **PC 브라우저에서 실행**하는 도구입니다.

- 설치할 프로그램: **파이썬 3.10 이상** 하나 (pip install 필요 없음, 표준 라이브러리만 사용)
- 파일: `pickle_launcher.py` · `실행하기.bat` · `README.md` (`run.bat` 은 실행하기.bat 의 영문 이름 버전)

---

## 1. 사용법 (2단계)

### ① 파일 내려받기

이 폴더의 파일 3개(`pickle_launcher.py`, `실행하기.bat`, `README.md`)를
**한 폴더에 같이** 저장합니다. 예) `C:\dev\pickle-launcher\`

- GitHub에서 받는 경우: 저장소의 `tools/pickle-launcher/` 폴더에서 각 파일을 열고 **Raw → 다른 이름으로 저장**
- 압축파일(`pickle-launcher.zip`)을 받았다면: 마우스 오른쪽 클릭 → **압축 풀기** (압축 상태로 실행하지 마세요)

### ② `실행하기.bat` 더블클릭

검은 창이 잠깐 지나가고 실행기 화면이 뜹니다. 창이 안 뜨면 `run.bat` 을 더블클릭해 보세요.

> 파이썬이 없으면 "파이썬이 설치되어 있지 않습니다" 안내가 나옵니다.
> <https://www.python.org/downloads/windows/> 에서 설치할 때 **"Add python.exe to PATH"** 를 꼭 체크하세요.

---

## 2. 화면에서 하는 일

| 버튼 | 하는 일 |
|---|---|
| 📱 **안드로이드 폰에 최신 설치** | 최신 코드 받기 → `flutter clean` → `flutter pub get` → `flutter build apk --release` → USB로 연결된 폰에 `adb install -r` → 앱 실행 |
| 🌐 **PC 웹으로 바로 실행** | 안드로이드 앱이 안 돌아가는 PC에서도 바로 확인. 프로젝트에 맞춰 개발 서버를 띄우고 브라우저를 엽니다 |
| 🔄 **최신 코드만 받기** | 처음이면 `git clone --depth 1`, 이미 받았으면 `git pull --ff-only` |
| 🛠️ **환경 점검** | `git`·`python`·`flutter`·`adb`·`node` 설치 여부를 ✅/❌ 로 보여 주고, 없으면 설치 주소를 알려 줍니다 |

그 밖에

- **관리자 페이지** — 인사이트 나우 앱의 배포본 관리자 화면(`https://insight-now-app.onrender.com/admin`)을 바로 엽니다.
- **프로젝트 폴더 열기** — 내려받은 소스 폴더를 탐색기로 엽니다.
- **■ 중지** — 실행 중인 빌드·설치·서버를 자식 프로세스까지 정리하고 멈춥니다.
- **F5** 기기 새로고침 · **Esc** 중지

작업 폴더(기본 `C:\dev`) 아래에 저장소 이름으로 폴더가 만들어집니다.

```
C:\dev\insight-now-app\           ← 저장소
C:\dev\insight-now-app\insight_now_app\   ← 실제 Flutter 앱 (APK 빌드 위치)
C:\dev\behavior-mbti-game\
C:\dev\webdrama-studio\
```

---

## 3. 프로젝트별 동작

| 프로젝트 | 안드로이드 설치 | PC 웹 실행 |
|---|---|---|
| **인사이트 나우 앱** `Kinam80/insight-now-app` | ✅ APK 빌드 후 설치, 앱 실행까지 | `flutter run -d chrome --web-port 8080` → <http://localhost:8080> |
| **MBTI 심리 게임** `Kinam80/behavior-mbti-game` | ❌ (웹앱이라 APK 없음) | `npm install` → `npm run dev` → <http://localhost:5173> |
| **웹드라마 스튜디오** `Kinam80/webdrama-studio` | ❌ (파이썬 파이프라인) | `venv` 생성 → `pip install -r requirements.txt` → 프로젝트 폴더 열기 |

직접 입력한 다른 저장소는 **최신 코드만 받기**만 지원합니다.

---

## 4. 준비물 (필요한 것만 설치)

| 프로그램 | 쓰는 곳 | 설치 주소 |
|---|---|---|
| Python 3.10+ | 실행기 자체 | <https://www.python.org/downloads/windows/> |
| Git | 코드 받기 (모든 버튼) | <https://git-scm.com/download/win> |
| Flutter SDK | 인사이트 나우 앱 (APK·웹) | <https://docs.flutter.dev/get-started/install/windows> |
| Android platform-tools (adb) | 폰에 설치 | <https://developer.android.com/studio/releases/platform-tools> |
| Node.js LTS | MBTI 심리 게임 | <https://nodejs.org/ko> |

**폰 준비 (안드로이드 설치 시)**

1. 폰 설정 → 휴대전화 정보 → **빌드번호 7번 연타** → 개발자 옵션 켜기
2. 개발자 옵션 → **USB 디버깅** 켜기
3. USB로 PC에 연결 → 폰 화면의 **"USB 디버깅을 허용하시겠습니까?"** 에서 **허용**
4. 실행기에서 **🔄 새로고침** → 기기 목록에 내 폰이 보이면 준비 완료

---

## 5. 자주 막히는 곳

**"기기를 찾지 못했습니다"**
USB 케이블이 데이터 전송용인지 확인하고(충전 전용 케이블은 안 됩니다), 폰의 USB 디버깅 허용 팝업을 눌러 주세요.

**"flutter 를 찾을 수 없습니다" / "adb 를 찾을 수 없습니다"**
새로 설치했다면 **창을 닫고 `실행하기.bat` 을 다시 실행**하세요. PATH는 새로 시작한 프로그램에만 적용됩니다.

**APK 빌드가 실패합니다**
터미널에서 `flutter doctor` 를 실행해 빨간 X 항목(Android SDK, Java, 라이선스 동의)을 먼저 해결해 주세요.

**"RPC failed; HTTP 413" 처럼 저장소를 통째로 받지 못합니다**
인사이트 나우 앱은 저장소가 커서(약 98MB) 네트워크에 따라 전체 받기가 막힐 수 있습니다.
실행기가 이를 감지하면 **필요한 폴더(`insight_now_app`)만 받는 방식으로 자동 재시도**합니다. 로그에 그 안내가 나오면 정상입니다.

**비공개 저장소(웹드라마 스튜디오)에서 인증을 물어봅니다**
GitHub 로그인 창이 뜨면 로그인하면 됩니다. 창이 뜨지 않고 실패하면 GitHub 토큰이 필요합니다.

**PC 웹 실행 후 화면이 비어 있습니다**
- 인사이트 나우 앱: 백엔드가 Render 무료 서버라 **첫 접속에 40초쯤** 걸립니다. 잠시 기다려 주세요.
- MBTI 심리 게임: 5173 포트가 이미 쓰이면 Vite가 다른 주소를 로그에 알려 줍니다. 그 주소를 열어 주세요.

**처음 빌드는 왜 이렇게 오래 걸리나요?**
`flutter build apk` 첫 실행은 Gradle·라이브러리를 내려받아 **5~10분** 걸립니다. 두 번째부터는 1~2분입니다.

---

## 6. 설정이 저장되는 곳

| 상황 | 위치 |
|---|---|
| 보통 | `%APPDATA%\PickleLauncher\config.json` |
| 실행기 옆에 `config.json` 이 있으면 | 그 파일 (USB에 담아 쓰는 portable 모드) |
| 직접 지정 | 환경변수 `PICKLE_LAUNCHER_CONFIG` 에 파일 경로 |

저장 항목: 마지막 프로젝트·작업 폴더·기기·창 크기. 화면 아래 로그 첫 줄에 실제 경로가 표시됩니다.

---

## 7. 개발자용

```bash
# 화면 없이 환경만 점검
python pickle_launcher.py --self-test
python pickle_launcher.py --version

# 로직 테스트 (화면 불필요)
python3 -m pytest app/tests/test_pickle_launcher.py -q
```

코드 구조는 `pickle_launcher.py` 한 파일 안에서

1. **설정** — `load_config` / `save_config` / `resolve_config_path`
2. **명령 생성** — `build_steps` (화면 없이 순수 함수로 테스트)
3. **출력 해석** — `parse_adb_devices`, `summarize_probe`
4. **실행기** — `TaskRunner` (스레드 + 큐, 자식 프로세스 정리)
5. **화면** — `LauncherApp` (tkinter)

으로 나뉘어 있습니다. 외부 패키지 의존성은 없습니다.
