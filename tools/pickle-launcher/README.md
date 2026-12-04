# 피클 원클릭 설치·실행기

윈도우 PC에서 **터미널 명령·VS Code·Manus 없이** 버튼 몇 번으로
GitHub 프로젝트를 최신으로 받아 → **안드로이드 폰에 설치**하거나 → **PC 브라우저에서 실행**하는 도구입니다.
**자동 감시(Auto-Watch)** 를 켜 두면 3분·5분마다 GitHub을 스스로 확인해 **새 커밋이 있을 때 알아서 빌드·배포**까지 합니다.
**[🔄 런처 업데이트]** 로 이 실행기 자체도 새 버전으로 바꿀 수 있고, 한 번 실행한 프로젝트는
**[내 프로젝트]** 목록에 남아 폴더를 다시 고르지 않고 **[🔄 업데이트]** 한 번으로 갱신됩니다.

- 설치할 프로그램: **파이썬 3.10 이상** 하나 (pip install 필요 없음, 표준 라이브러리만 사용)
- 파일: `pickle_launcher.py` · `실행하기.bat` · `README.md` (`run.bat` 은 실행하기.bat 의 영문 이름 버전)
- 현재 버전: **v1.3.1**
  - v1.3.1: **PC 웹 실행**이 개발 서버 로그에 찍힌 실제 주소(예: `http://127.0.0.1:5173/`)를 그대로 엽니다. 설정된 기본 포트(5174 등)와 달라도 열린 주소를 쓰고, 상단 **[🌐 브라우저 열기]** 버튼으로도 다시 열 수 있습니다.

---

## 1. 사용법 (2단계)

### ① 파일 내려받기

이 폴더의 파일 3개(`pickle_launcher.py`, `실행하기.bat`, `README.md`)를
**한 폴더에 같이** 저장합니다. 예) `C:\dev\pickle-launcher\`

- GitHub에서 받는 경우: 저장소의 `tools/pickle-launcher/` 폴더에서 각 파일을 열고 **Raw → 다른 이름으로 저장**
- 압축파일(`pickle-launcher.zip`)을 받았다면: 마우스 오른쪽 클릭 → **압축 풀기** (압축 상태로 실행하지 마세요)

### ② `실행하기.bat` 더블클릭

검은 창이 잠깐 지나가고 실행기 화면이 뜹니다. 창이 안 뜨면 `run.bat` 을 더블클릭해 보세요.

`실행하기.bat` 은 파이썬을 **아래 순서로 스스로 찾습니다.** (PATH 등록 여부와 상관없이 대부분 실행됩니다)

1. PATH 에 등록된 `python` — 다만 **Microsoft Store 껍데기 `python.exe` 는 실행해 보고 걸러냅니다**
2. `py` 런처 — `py -3.12` → `py -3.11` → `py -3.10` → `py -3` → `py`
3. 윈도우 표준 설치 경로 — `%LOCALAPPDATA%\Programs\Python\Python3xx` · `C:\Python3xx` · `%ProgramFiles%\Python3xx` · `%ProgramFiles(x86)%\Python3xx` (`313`·`312`·`311`·`310`)

> 찾은 파이썬은 화면에 버전과 경로로 표시됩니다. `Python 3.12.4` / `C:\Users\...\Python312\python.exe` 처럼 나오면 정상입니다.
> 확인한 후보와 결과는 `%TEMP%\pickle_launcher_python_detect.log` 에도 남습니다.
> **모든 후보가 실패했을 때만** <https://www.python.org/downloads/windows/> 설치 안내가 나옵니다.
> 그때는 설치 첫 화면의 **"Add python.exe to PATH"** 를 꼭 체크하세요.

> 파이썬 3.10 미만이 설치돼 있거나 Microsoft Store 판만 있으면, 새 버전을 설치해야 실행됩니다(안내에 이유가 표시됩니다).

---

## 2. 화면에서 하는 일

| 버튼 | 하는 일 |
|---|---|
| 📱 **안드로이드 폰에 최신 설치** | 최신 코드 받기 → `flutter clean` → `flutter pub get` → `flutter build apk --release` → USB로 연결된 폰에 `adb install -r` → 앱 실행 |
| 🌐 **PC 웹으로 바로 실행** | 안드로이드 앱이 안 돌아가는 PC에서도 바로 확인. 개발 서버를 띄우고, **서버 로그에 찍힌 실제 주소**를 그대로 브라우저로 엽니다 |
| 🔄 **최신 코드만 받기** | 처음이면 `git clone --depth 1`, 이미 받았으면 `git pull --ff-only` |
| 🛠️ **환경 점검** | `git`·`python`·`flutter`·`adb`·`node` 설치 여부를 ✅/❌ 로 보여 주고, 없으면 설치 주소를 알려 줍니다 |
| 🔄 **런처 업데이트** (오른쪽 위) | 이 실행기 자체를 GitHub의 최신 버전으로 바꿉니다 |

그 밖에

- **🌐 브라우저 열기** — 마지막으로 확인한 개발 서버의 실제 주소(없으면 프로젝트 기본 주소)를 다시 엽니다.
- **관리자 페이지** — 인사이트 나우 앱의 배포본 관리자 화면(`https://insight-now-app.onrender.com/admin`)을 바로 엽니다.
- **프로젝트 폴더 열기** — 내려받은 소스 폴더를 탐색기로 엽니다.
- **■ 중지** — 실행 중인 빌드·설치·서버를 자식 프로세스까지 정리하고 멈춥니다.
- **F5** 기기 새로고침 · **Esc** 중지

작업 폴더(기본 `C:\dev`) 아래에 저장소 이름으로 폴더가 만들어집니다.

**이미 있는 폴더는 그 폴더 안에서만 갱신합니다 (v1.3.1).**
같은 프로젝트를 다시 받을 때 `insight-now-app-fresh`·`insight-now-app-20261204` 처럼 옆에 새 폴더를 만들지 않습니다.
- 이미 Git 저장소면: `git fetch origin` → `git checkout -f -B main origin/main` → `git reset --hard origin/main` 으로 그 자리에서 GitHub 최신 내용으로 맞춥니다. (PC에서 직접 고친 내용은 사라집니다)
- Git 이 아닌 폴더면: 그 자리에서 `git init` → `git remote add` → `git fetch` → `git checkout -f` 로 덮어씁니다. GitHub 에 없는 내 파일은 그대로 남습니다.
- 작업 폴더로 저장소 폴더 자체(`C:\dev\insight-now-app`)를 골랐다면, 그 안에 같은 이름의 폴더를 또 만들지 않고 그 폴더를 그대로 씁니다.

```
C:\dev\insight-now-app\           ← 저장소
C:\dev\insight-now-app\insight_now_app\   ← 실제 Flutter 앱 (APK 빌드 위치)
C:\dev\behavior-mbti-game\
C:\dev\quick-life-tools\
C:\dev\webdrama-studio\
```

### 오른쪽 [내 프로젝트] 목록

한 번이라도 실행한 프로젝트는 오른쪽 칸에 **이름 · 저장 위치 · 마지막 실행 시각 · 모드**와 함께 남습니다.
같은 폴더의 같은 저장소는 한 줄로만 남고, 실행할 때마다 시각만 새로 고칩니다.

| 버튼 | 하는 일 |
|---|---|
| 🔄 **업데이트** | 저장해 둔 폴더·저장소로 **그 자리에서 다시** 받아 빌드·설치합니다 (폴더를 다시 고를 필요 없음) |
| ▶ **실행** | 그 프로젝트를 **PC 웹**으로 띄웁니다 |
| 📂 **열기** | 받아 둔 프로젝트 폴더를 탐색기로 엽니다 |
| ✕ | 목록에서만 지웁니다 (PC의 파일은 그대로) |

- 폰이 연결돼 있지 않은데 [🔄 업데이트]를 누르면 **APK 만 만들고** 종료합니다. 폰을 연결한 뒤 다시 누르면 설치됩니다.
- 목록은 설정 파일(`config.json`)의 `"projects"` 에 저장되므로, 실행기를 껐다 켜도 그대로입니다.

### 오른쪽 위 [🔄 런처 업데이트]

1. GitHub(`Kinam80/insight-now-app` 의 `main` → `tools/pickle-launcher/`)에서 최신 실행기 파일을 받습니다.
   - 먼저 `git` 으로 필요한 폴더만 받고(`sparse clone`), 안 되면 GitHub 원본 파일을 직접 내려받습니다.
2. 지금 버전(`v1.3.1`)과 비교해 **이미 최신이면 그대로 두고**, 새 버전이면 확인을 받습니다.
3. 확인을 누르면 `pickle_launcher.py` · `실행하기.bat` · `run.bat` · `README.md` 를 이 실행기가 놓인 폴더에서 바꿉니다.
   - 새 `pickle_launcher.py` 가 문법에 맞는지 먼저 검사하고, 바꾸던 파일은 `%TEMP%` 에 백업합니다.
   - 중간에 실패하면 **모두 원래대로 되돌립니다.**
4. "지금 다시 실행할까요?" 에서 **예**를 누르면 새 버전으로 다시 열립니다.

---

## 3. 자동 감시 · 무인 배포 (Auto-Watch)

켜 두면 사람이 아무것도 하지 않아도 **GitHub에 올라온 새 커밋이 PC에 반영됩니다.**

### 켜는 방법

화면 아래 **「4. 자동 감시 · 무인 배포」** 에서

1. **확인 주기** — `3분` 또는 `5분` 선택 (다음 실행 때도 그대로 기억합니다)
2. **범위** — `현재 프로젝트만` 또는 `작업 폴더의 모든 프로젝트`
   (모든 프로젝트 = 작업 폴더에 이미 받아 둔 인사이트 나우 앱 · MBTI 심리 게임 · 생활 유틸리티 6종 · 웹드라마 스튜디오)
3. **▶ 자동 감시 켜기 (꺼짐)** 버튼 누르기 → 버튼이 **■ 자동 감시 끄기 (켜짐)** 로 바뀝니다.
   켜는 즉시 한 번 확인하고, 그다음부터는 고른 주기마다 확인합니다.

화면에는 **마지막 확인 시간**과 **최근 자동 업데이트 결과**가 한 줄로 표시되고,
자세한 진행 상황은 아래 **실행 로그** 창에 그대로 나옵니다.

### 확인할 때 하는 일

| 단계 | 내용 |
|---|---|
| 1 | `git fetch origin main` 으로 GitHub에 새 커밋이 있는지 확인 |
| 2 | `HEAD` 와 `origin/main` 이 다르면 **새 커밋 발견** → `git pull --ff-only origin main` |
| 3 | 프로젝트 종류에 따라 자동 빌드·배포 (아래 표) |

| 프로젝트 | 자동으로 하는 일 |
|---|---|
| **생활 유틸리티 6종**, **MBTI 심리 게임** (웹) | `package.json`·`package-lock.json` 이 바뀌었거나 `node_modules` 가 없으면 `npm install` → **`npm run build` 먼저** → 성공하면 미리보기 서버를 새 빌드로 재시작 (`npm run preview -- --port 5173/5174`) |
| **인사이트 나우 앱** (Flutter) | `pubspec.*` 이 바뀌었으면 `flutter pub get` → `flutter build apk --release` → **폰이 `device` 상태로 연결돼 있으면 `adb install -r`**, 없으면 APK만 만들어 두고 로그에 남김 |
| **웹드라마 스튜디오** (파이썬) | 코드만 최신으로 받기 (빌드 없음) |

### 안전장치

- **빌드가 실패하면 켜져 있던 서버는 절대 건드리지 않습니다.** 새 빌드를 먼저 시험하고, 성공했을 때만 서버를 갈아 끼웁니다. 실패하면 실패 이유가 화면 로그와 기록 파일에 남고, 사용자는 계속 이전 화면을 볼 수 있습니다.
- **한 번에 하나만 실행합니다.** 확인 주기와 [지금 확인] 버튼이 겹쳐도 동시에 두 번 빌드하지 않습니다.
- **PC에서 직접 고친 파일이 있으면** `git pull` 이 거부되고 자동 배포를 멈춥니다(기존 코드 보호).
- **자동 감시를 꺼도** 이미 만들어진 빌드와 서버는 그대로 둡니다.

### 기록 파일

| 파일 | 내용 |
|---|---|
| `%APPDATA%\PickleLauncher\logs\auto_watch.log` | 확인·pull·빌드·설치 결과와 실패 이유 (시간 포함, 계속 쌓임) |
| `%APPDATA%\PickleLauncher\logs\server-<프로젝트>.log` | 자동 감시가 띄운 미리보기 서버의 출력 |

화면의 **로그 파일 열기** 버튼으로 바로 열 수 있습니다.
압축파일·USB 처럼 `config.json` 을 실행기 옆에 두는 휴대용 모드에서는 **실행기 옆 `logs\` 폴더**를 씁니다.

---

## 4. 프로젝트별 동작

| 프로젝트 | 안드로이드 설치 | PC 웹 실행 |
|---|---|---|
| **인사이트 나우 앱** `Kinam80/insight-now-app` | ✅ APK 빌드 후 설치, 앱 실행까지 | `flutter run -d chrome --web-port 8080` → <http://localhost:8080> |
| **MBTI 심리 게임** `Kinam80/behavior-mbti-game` | ❌ (웹앱이라 APK 없음) | `npm install` → `npm run dev` → **로그에 찍힌 실제 주소**(예: <http://127.0.0.1:5173/>)를 자동으로 엽니다 (기본값 <http://localhost:5173>) |
| **생활 유틸리티 6종** `Kinam80/quick-life-tools` | ❌ (웹앱이라 APK 없음) | `npm install` → `npm run dev` → **로그에 찍힌 실제 주소**(예: <http://127.0.0.1:5173/>)를 자동으로 엽니다 (기본값 <http://localhost:5174>) |
| **웹드라마 스튜디오** `Kinam80/webdrama-studio` | ❌ (파이썬 파이프라인) | `venv` 생성 → `pip install -r requirements.txt` → 프로젝트 폴더 열기 |

직접 입력한 다른 저장소는 **최신 코드만 받기**(자동 감시 시 코드 갱신)만 지원합니다.

---

## 5. 준비물 (필요한 것만 설치)

| 프로그램 | 쓰는 곳 | 설치 주소 |
|---|---|---|
| Python 3.10+ | 실행기 자체 | <https://www.python.org/downloads/windows/> |
| Git | 코드 받기 (모든 버튼 · 자동 감시) | <https://git-scm.com/download/win> |
| Flutter SDK | 인사이트 나우 앱 (APK·웹) | <https://docs.flutter.dev/get-started/install/windows> |
| Android platform-tools (adb) | 폰에 설치 | <https://developer.android.com/studio/releases/platform-tools> |
| Node.js LTS | MBTI 심리 게임 · 생활 유틸리티 6종 | <https://nodejs.org/ko> |

**폰 준비 (안드로이드 설치 시)**

1. 폰 설정 → 휴대전화 정보 → **빌드번호 7번 연타** → 개발자 옵션 켜기
2. 개발자 옵션 → **USB 디버깅** 켜기
3. USB로 PC에 연결 → 폰 화면의 **"USB 디버깅을 허용하시겠습니까?"** 에서 **허용**
4. 실행기에서 **🔄 새로고침** → 기기 목록에 내 폰이 보이면 준비 완료

자동 감시는 폰이 연결돼 있으면 알아서 설치하고, 연결돼 있지 않으면 APK만 만들어 둡니다.

---

## 6. 자주 막히는 곳

**검은 창에 "python 이 없습니다" / 설치 안내가 나옵니다**
파이썬 3.10 이상이 하나도 없을 때만 나오는 안내입니다. 화면에 찍힌 **확인한 후보 목록**을 보면 어디까지 찾았는지 알 수 있습니다.
`%TEMP%\pickle_launcher_python_detect.log` 에 같은 내용이 남으니, 문의할 때 이 파일을 보내 주세요.
설치 후에는 창을 닫고 `실행하기.bat` 을 다시 실행하세요.

**파이썬을 설치했는데도 실행기가 파이썬을 못 찾습니다**
`py -3` 이 되는지 확인해 보세요(`py --version`). 안 되면 PATH 에 추가되지 않은 설치입니다 — 실행기는 표준 경로(`%LOCALAPPDATA%\Programs\Python\...`)를 직접 뒤지므로, 그 경로에 설치했다면 그래도 찾습니다.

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

**같은 프로젝트가 `insight-now-app-fresh`·`insight-now-app-20261204` 처럼 여러 폴더로 늘어났습니다 (v1.3.1 에서 고침)**
v1.3.1 부터는 이미 있는 폴더를 그 자리에서 갱신하고 새 폴더를 만들지 않습니다.
이미 생긴 중복 폴더는 지워도 되고, 원래 쓰던 폴더(예: `C:\dev\insight-now-app`)를 [작업 폴더]로 고르면
그 폴더를 그대로 최신 내용으로 맞춥니다.

**PC 웹 실행 후 화면이 비어 있습니다**
- 인사이트 나우 앱: 백엔드가 Render 무료 서버라 **첫 접속에 40초쯤** 걸립니다. 잠시 기다려 주세요.
- MBTI 심리 게임 · 생활 유틸리티 6종: v1.3.1 부터는 Vite가 로그에 알려 준 실제 주소를 자동으로 엽니다. 그래도 화면이 비어 있으면 상단 **[🌐 브라우저 열기]** 를 누르거나, 실행 로그의 `Local:` 주소를 직접 열어 주세요.

**자동 감시가 "GitHub 확인 실패" 만 반복합니다**
인터넷 연결과 GitHub 로그인(비공개 저장소)을 확인해 주세요. `auto_watch.log` 에 실패 이유가 남습니다.

**자동 감시가 "빌드 실패" 를 남겼습니다**
코드 자체에 문제가 있는 경우입니다. 이전 빌드 화면은 그대로 살아 있으니 급하지 않다면 그대로 쓰시면 됩니다.
실패 이유(예: `error TS2322 …`)를 확인해 고친 뒤 GitHub에 다시 올리면, 다음 확인 때 자동으로 다시 빌드합니다.

**`npm install` 이 `C:\Program Files\nodejs\npm.cmd` 를 찾지 못하고 종료 코드 1156 으로 끝납니다 (v1.3.0 에서 고침)**
윈도우 `cmd.exe` 는 파이썬이 넘긴 `\"…\"` 이스케이프를 풀지 않습니다.
그래서 경로에 공백이 있으면 실행 파일 이름이 `C:\Program` 에서 잘렸습니다.
v1.3.0 부터는 `cmd.exe /d /s /c ""C:\Program Files\nodejs\npm.cmd" install"` 형태의 **명령줄 문자열**로 넘기고,
모든 `.cmd`·`.bat`(npm·npx·flutter)에 같은 규칙을 적용했습니다. (로그에도 따옴표가 그대로 보입니다)

**"런처 업데이트를 확인하지 못했습니다"**
인터넷 연결과 `git` 설치를 확인해 주세요. 그래도 안 되면 `tools/pickle-launcher/` 폴더의 파일 3개를 GitHub에서 직접 받아 덮어쓰면 됩니다.

**"파일을 바꾸지 못했습니다" (업데이트 실패)**
실행기가 `C:\Program Files` 처럼 쓰기 권한이 없는 폴더에 있으면 생깁니다. `C:\dev\pickle-launcher` 같은 사용자 폴더로 옮겨 실행해 주세요.

**자동 감시 빌드가 몇 분씩 걸립니다**
정상입니다. 별도 창에서 조용히 진행되며, 확인 주기와 겹쳐도 두 번 빌드하지 않습니다.

**처음 빌드는 왜 이렇게 오래 걸리나요?**
`flutter build apk` 첫 실행은 Gradle·라이브러리를 내려받아 **5~10분** 걸립니다. 두 번째부터는 1~2분입니다.

---

## 7. 설정이 저장되는 곳

| 상황 | 위치 |
|---|---|
| 보통 | `%APPDATA%\PickleLauncher\config.json` |
| 실행기 옆에 `config.json` 이 있으면 | 그 파일 (USB에 담아 쓰는 portable 모드) |
| 직접 지정 | 환경변수 `PICKLE_LAUNCHER_CONFIG` 에 파일 경로 |

저장 항목: 마지막 프로젝트 · 작업 폴더 · 기기 · 창 크기 · **자동 감시 켜짐 여부(`watch_enabled`) · 확인 주기(`watch_interval_min`: 3 또는 5) · 감시 범위(`watch_scope`: `current` 또는 `all`)** · **내 프로젝트 목록(`projects`: 이름 · 저장소 · 폴더 · 모드 · 마지막 실행 시각)**.
화면 아래 로그 첫 줄에 실제 설정 파일 경로가 표시됩니다.

---

## 8. 개발자용

```bash
# 화면 없이 환경만 점검
python pickle_launcher.py --self-test
python pickle_launcher.py --version

# 로직 테스트 (화면 불필요)
python3 -m pytest app/tests/test_pickle_launcher.py -q
```

코드 구조는 `pickle_launcher.py` 한 파일 안에서

1. **설정** — `load_config` / `save_config` / `resolve_config_path`
2. **명령 생성** — `build_steps` / `prepare_command` (화면 없이 순수 함수로 테스트)
3. **출력 해석** — `parse_adb_devices`, `summarize_probe`, `error_line`
4. **실행기** — `TaskRunner` (스레드 + 큐, 자식 프로세스 정리)
5. **자동 감시 엔진** — `AutoWatcher`, `git_state`, `build_deploy_plan`, `ServerManager`, `AutoWatchLog`
6. **실행기 자체 업데이트** — `check_launcher_update`, `install_launcher_update`, `relaunch_args`
7. **내 프로젝트 목록** — `record_project`, `load_projects`, `project_steps`
8. **화면** — `LauncherApp` (tkinter)

윈도우 명령줄 인용은 `windows_command_line` / `wrap_batch_command` 가 한 곳에서 맡습니다.
`.cmd`·`.bat` 은 `cmd.exe /d /s /c` 에 **명령줄 문자열**로 넘기고(리스트로 넘기면 따옴표가 이스케이프됩니다),
그 밖의 `.exe` 는 인자 목록 그대로 넘깁니다.

으로 나뉘어 있습니다. 외부 패키지 의존성은 없습니다.
자동 감시는 `tick()` 한 번이 확인 1회전이고, 화면은 타이머로 `tick()` 만 부릅니다.
`threading.Lock` 으로 동시 실행을 막고, 모든 이벤트는 `AutoWatchLog`(파일)와 `emit`(화면 큐)으로 함께 나갑니다.
