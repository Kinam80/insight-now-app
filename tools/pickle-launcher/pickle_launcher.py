#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""피클 원클릭 설치·실행기 (Pickle One-Click Launcher)

권기남 님의 GitHub 프로젝트를 윈도우 PC에서 터미널 명령 없이
- 최신 코드로 갱신하고
- USB로 연결한 안드로이드 폰에 APK로 설치하거나
- PC 브라우저에서 바로 실행할 수 있게 해 주는 GUI 도구입니다.

자동 감시(Auto-Watch) 모드
- 3분·5분마다 GitHub(origin/main)에 새 커밋이 있는지 스스로 확인합니다.
- 새 커밋이 있으면 git pull → 빌드 → (웹) 미리보기 서버 재시작 / (플러터) APK → 폰에 자동 설치까지 무인으로 진행합니다.
- 빌드가 실패하면 켜져 있던 서버는 그대로 두고, 실패 이유를 화면과 logs/auto_watch.log 에 남깁니다.

실행기 스스로 업데이트
- [🔄 런처 업데이트] 를 누르면 GitHub(main)의 tools/pickle-launcher 최신 파일을 받아
  버전을 비교하고, 새 버전이면 이 실행기 파일들을 제자리에서 바꾼 뒤 다시 실행합니다.

내 프로젝트 목록
- 한 번이라도 받아서 실행한 프로젝트는 목록에 남습니다.
- 목록의 [🔄 업데이트] 한 번이면 폴더·저장소를 다시 고르지 않고 그 자리에서 갱신합니다.

모바일 웹 리모콘 (v1.5.0)
- 집 밖에서 폰 브라우저로 이 실행기를 조작합니다. PC 안에 작은 웹 서버(표준 라이브러리)를 띄우고,
  Tailscale 같은 VPN 주소(100.x)로 폰에서 접속합니다.
- PIN 하나로 로그인하고(5번 틀리면 1분 잠금), [최신 받기]·[PC 웹 실행]·[USB 폰 설치]·[자동 감시]·
  [작업 중지]·[런처 업데이트]·[서버 중지] 만 실행할 수 있습니다 (임의 명령 실행 불가).
- 실행 중인 서버는 폰에서 바로 열 수 있는 주소로 보여 줍니다. 개발 서버는 0.0.0.0 에 바인딩해
  같은 네트워크의 폰에서도 열립니다.

사무실 서버 모니터링 (v1.6.0)
- 사무실 PC 에서 도는 office-server-v2 의 /health 를 주기적으로(기본 30초) 확인해
  🟢 정상 · 🟡 시작 중 · 🔴 끊김 · ⚪ 미연결 로 보여 줍니다. Render 예비 서버 상태도 한 줄로 확인합니다.
- 사무실 서버가 보내는 하트비트(POST /api/office-heartbeat)로 Quick Tunnel 주소가 바뀌어도
  대시보드 주소를 자동으로 갱신합니다. API 키가 있으면 상세 상태·원격 업데이트 지시도 됩니다.

로컬 백엔드 서버 원클릭 (v1.6.4)
- `backend/main.py`(FastAPI) · `backend/start_server.bat` 가 있는 저장소(ai-novel-st)는
  [🖥️ PC 서버 켜기 (:8000)] 한 번으로 .venv 확인 → 패키지 설치 → uvicorn 을 명령 창 없이 실행합니다.
- 서버 출력은 그 서버 전용 로그 탭으로 가고, /docs 주소와 폰 앱 연결 주소(100.x · 192.168.x)를 알려 줍니다.

백엔드 방화벽 자동 허용 · 폰 접속 QR (v1.6.5)
- [🖥️ PC 서버 켜기] 때 그 포트의 인바운드 TCP 규칙이 없으면 **UAC 한 번**으로 자동 추가합니다.
  이미 규칙이 있으면 조용히 건너뛰고, UAC 를 취소하면 **복사할 명령 한 줄**만 남기고 서버는 그대로 뜹니다.
- 서버가 뜨면 `📱 폰에서 접속: http://192.168.x.x:8000` 을 크게 남기고, [📋 폰 주소]·[▣ QR 보기]로
  폰 카메라에 바로 비출 수 있습니다 (QR 은 표준 라이브러리만으로 만듭니다).
- 127.0.0.1 은 열리는데 같은 Wi-Fi 주소가 막히면 **방화벽 가능성**을 로그에 짚어 주고,
  지금 윈도우가 이 네트워크를 어떤 프로필(개인·공용)로 보는지와 다음 의심(공유기 AP 격리)을 함께 남깁니다.

방화벽 규칙이 프로필을 가리지 않음 (v1.6.6)
- 규칙을 `profile=any remoteip=LocalSubnet` 으로 만들어, 집 와이파이가 윈도우에서 **공용**으로
  분류돼 있어도 폰이 접속됩니다 (노출은 같은 와이파이 안으로 좁힘).
- v1.6.5 에서 이미 만든 `profile=private,domain` 규칙은 [🖥️ PC 서버 켜기] 때 **지우고 새로 추가**(UAC 1회)합니다.

앱당 최신 APK 1개만 남기기 (v1.6.14)
- [📦 APK 파일 만들기] 로 새 APK 를 저장하면, 같은 폴더에서 **같은 앱(프로젝트)의 예전 `.apk`** 를
  자동으로 지웁니다 — `앱이름_YYYYMMDD_HHMM(_2)?.apk` 모양이면서 **앱이름이 같은** 파일만 대상입니다.
  다른 프로젝트의 APK 나 사용자가 직접 넣은 파일(예: `myapp.apk`, `메모.txt`)은 건드리지 않습니다.
- 그래서 PC 저장 폴더에도, 폰 리모콘의 [📦 APK 파일 만들기 — 내 폰으로 바로 받기] 목록에도
  **앱마다 최신 1개**만 남습니다 (예전 기록은 새 APK 를 기록할 때 함께 정리).

공유용 APK 는 폴더에 딱 1개, 소스는 제자리에서 (v1.6.8)
- [📦 APK 파일 만들기] 로 고른 폴더에는 **완성된 .apk 파일 1개만** 생깁니다.
  그 폴더에 저장소를 새로 받거나(clone) 빌드 폴더를 만들지 않습니다 — 소스 받기·`flutter build` 는
  이미 있는 프로젝트 폴더(또는 런처 내부 작업 폴더 `~/pickle-launcher-work`)에서만 합니다.
- 작업 폴더로 이미 프로젝트가 들어 있는 폴더(예: `...\앱\인사이트`)를 골랐으면 **그 폴더를 그대로 씁니다.**
  이름이 같지 않아도 안에 이 저장소의 파일(`tools/pickle-launcher`·`runtime.txt`·`app/`,
  `backend/main.py`+`mobile_app/`, `.git` 의 origin)이 있으면 거기서 git 을 맞추고,
  그 안에 `insight-now-app` 같은 하위 폴더를 **또 만들지 않습니다.**

포트 중복 방지 · USB 포트 전달 · 콘솔 인코딩 (v1.6.7)
- [🖥️ PC 서버 켜기] 전에 `127.0.0.1:{port}` 에 **실제로 연결해 보고**, 이미 그 포트에서 서버가
  돌고 있으면(`/health` 가 200) **새 uvicorn 을 띄우지 않고 기존 서버를 그대로 씁니다** —
  두 서버가 겹쳐 `WinError 10048` 로 죽던 문제를 막습니다. `/health` 가 없으면 '다른 프로그램이
  쓰는 포트'로 분명히 알려 주고 멈춥니다.
- USB 로 폰이 붙어 있으면 `adb reverse tcp:{port} tcp:{port}` 를 자동으로 걸어
  폰 앱에서 `http://127.0.0.1:{port}` 로도 바로 붙게 합니다 (없으면 조용히 건너뜀).
- `--self-test`·`--check`·`--mobile-info` 가 한글 콘솔(cp949)에서도 기호 때문에 죽지 않습니다.

외부 터널 — Cloudflare Named Tunnel (v1.6.9)
- [🖥️ PC 서버 켜기] 로 백엔드(:8000)를 켤 때, 이 PC 에 그 프로젝트의 터널 토큰이 있으면
  `cloudflared` 를 **함께** 띄워 폰이 LTE 로도 접속할 수 있는 고정 주소(예: https://novel.hancum.com)를 엽니다.
  명령은 `cloudflared tunnel --no-autoupdate --metrics 127.0.0.1:0 --loglevel info run` —
  `--metrics`·`--loglevel` 은 `run` **앞**에 두고(뒤에 두면 도움말만 찍고 종료), 토큰은 `TUNNEL_TOKEN` 환경변수로만 넘깁니다.
- 토큰·고정 주소는 `%USERPROFILE%\\.pickle-launcher\\tunnel_tokens.json` 에만 두고 **코드·깃허브·로그에는 남기지 않습니다** —
  런처 위 [🌐 외부 터널] 버튼으로 붙여넣어 저장할 수도 있습니다.
- `cloudflared.exe` 가 없으면 공식 GitHub 릴리스에서 `%USERPROFILE%\\.pickle-launcher\\bin` 으로 자동으로 받습니다.
- [■ 중지] 나 창 닫기로 서버를 멈추면 `cloudflared` 도 함께 정리하고, 터널이 안 되더라도 로컬 서버는 그대로 뜹니다.

서버별 로그 분리 (v1.6.4)
- 하단 로그 헤더에 [📋 작업 로그] + 서버마다 [● 이름 :포트] 칩이 생깁니다.
- 서버마다 500줄 링버퍼를 따로 두어 탭을 바꾸면 그 서버 로그만 보입니다 (작업 로그와 섞이지 않음).

공유용 APK · 텔레그램 (v1.6.4 · v1.6.10)
- USB 폰 없이 [📦 APK 파일 만들기] 로 빌드해 바꿍화면·지정 폴더에 프로젝트명_YYYYMMDD_HHMM.apk 로 복사합니다.
- v1.6.10 — **봇 토큰만** 넣어 두면 getUpdates 로 내 대화방(chat_id)을 찾아 저장하고 sendDocument 로 APK 를 보냅니다 (50MB 제한).
  설정은 `config.json` 과 `%USERPROFILE%\\.pickle-launcher\\telegram.json` 에 같은 키(telegram_bot_token·telegram_chat_id)로 둘 다 씁니다.
- 폰 리모콘(v8765)에도 [✈️ 텔레그램]·[🌐 외부 터널] 카드와 프로젝트별 [📦 APK 파일 만들기]·[🔁 런처 다시 시작] 이 있어
  회사·밖에서 폰만으로 업데이트 → 토큰 → APK 텔레그램 수신까지 끝낼 수 있습니다 (v1.6.10).

공유 APK 를 폰에서 바로 다운로드 (v1.6.11)
- [📦 APK 파일 만들기] 가 성공하면 런처가 **직접 만든 .apk 의 경로·파일명·크기·시각·프로젝트명**을
  상태(config.json 의 last_export_apk · export_apk_history)에 적어 둡니다.
- PIN 로그인한 폰 리모콘에서 `GET /api/export-apk/download` 가 그 파일을
  `Content-Type: application/vnd.android.package-archive` · `Content-Disposition: attachment` 로 **스트리밍**합니다.
  텔레그램(봇 토큰)이 없어도 되고, 폰 브라우저에서 버튼 한 번이면 설치까지 갑니다.
- 요청에서 온 값은 '몇 번째 항목(번호)·파일명'일 뿐 **경로로 쓰지 않습니다** — 상태에 적힌
  허용된 `.apk` 만 내보내므로 경로 조작(../)이 불가능하고, 파일이 지워졌으면 404 로 알립니다.

폰 리모콘 [연결] 먹통 핫픽스 (v1.6.12)
- `MOBILE_HTML_TEMPLATE` 은 raw 문자열이 아닌 **일반 삼중따옴표 문자열**입니다. 그래서 소스에 `\\n` 을
  백슬래시 **하나**로 적으면 렌더링된 HTML 에서는 **진짜 줄바꿈**이 되고, 그 줄바꿈이 JavaScript
  문자열 리터럴 안에 들어가면 `SyntaxError: Unterminated string literal` 로 **<script> 전체가 죽습니다.**
- v1.6.11 에서 [🔁 런처 다시 시작] 확인 문구의 `\\n\\n` 이 그렇게 되어 `$("loginBtn").onclick = login;`
  같은 등록이 전부 실행되지 않았고, PIN 을 넣고 **[연결]** 을 눌러도 아무 반응이 없었습니다(폰 먹통).
- 그 줄을 `\\n\\n` 으로 고쳤고, 렌더링한 `<script>` 를 JavaScript 로 **어휘 분석**하고(문자열 안 날 줄바꿈·
  닫히지 않은 문자열·괄호 짝) esprima/node 가 있으면 **실제 파서**로도 검사하는
  `tests/test_pickle_launcher_mobile_html.py` 를 넣었습니다 — 같은 실수는 pytest 가 머지 전에 막습니다.

폰 리모콘 '앞선 요청' 잠금(먹통) 해결 (v1.6.15)
- 증상: [📦 APK 파일 만들기] 가 실패한 뒤 다른 버튼을 누르면 `잠깐만요 — 앞선 요청을 보내는 중입니다.`
  만 뜨고 [🔁 런처 다시 시작]·새로고침까지 먹통이 되었습니다.
- 원인: `act()` 의 `busy` 잠금은 요청이 성공/실패로 **끝나야만** 풀리는데 `fetch` 에 시간 제한이 없었습니다.
  PC 가 응답하지 않거나 폰 연결이 끊기면 promise 가 영원히 pending → 잠금이 영구히 남았고,
  잠금이 모든 버튼에 걸려 복구 버튼까지 막혔습니다. 2.5초 주기 조회도 시간 제한이 없어
  응답 없는 요청이 브라우저의 연결(호스트당 6개)을 모두 잡으면 새로고침조차 안 됩니다.
- 고침: 모든 요청에 `AbortController` **12초** 제한(`REQUEST_TIMEOUT_MS`)과 `release()` 한 곳으로
  모은 잠금 해제(성공·실패·시간 초과·예외 모두), 낡은 잠금(15초) 자동 해제,
  긴급 버튼(`EMERGENCY_ACTIONS` — 런처 다시 시작·작업 모두 중지·서버 중지) 잠금 예외,
  조회 1개 제한. 서버는 `MOBILE_ACTION_WAIT`(12초) 안에 반드시 답하고 화면이 닫히는 중이면 즉시 답합니다.
  회귀 테스트: `tests/test_pickle_launcher_mobile_busy.py` (quickjs 로 script 를 실제 실행).

원격 실행이 PC 모달 창으로 런처를 먹통으로 만들던 문제 (v1.6.16)
- 증상: 밖에서 폰으로 [📦 APK 파일 만들기] 를 눌렀다 실패하자 집 PC 에 빨간 X 경고 창이
  떴고, 그 뒤로는 폰의 어떤 요청([🔁 런처 다시 시작] 포함)도 전부 `시간 초과`가 되었습니다.
- 원인: `messagebox` 는 **모달**이라 PC 앞에 사람이 없으면 [확인]을 누를 때까지 Tk 메인
  스레드가 그 자리에 붙잡히고, 다음 조회 예약(`root.after`)이 `_drain_queue` 의 **맨 끝**에
  있어서 예약 자체가 되지 않았습니다 → 폰 요청을 나르는 큐가 **영구히** 멈췄습니다.
- 고침: ⑴ 작업 출처를 `Job.remote`·`_remote_jobs[key]` 로 기억하고, 폰·자동 감시에서
  시작한 작업의 성공·실패는 **어떤 경우에도 팝업 없이** 로그·상태·폰 화면에만 남깁니다
  (`_finish`, `_launch_steps`, `_run_saved_project`, `_install_update`, `_restart_launcher`).
  ⑵ `_drain_queue` 가 처리 **전에** 다음 조회를 예약하고, 중첩 진입은 `_draining` 으로 걸러
  어떤 창이 떠 있어도 큐가 살아 있습니다. ⑶ 화면이 멈췄으면(`ui_unresponsive`)
  폰의 [🔁 런처 다시 시작] 은 HTTP 스레드에서 `emergency_restart()` 로 강제 재시작합니다.
  회귀 테스트: `tests/test_pickle_launcher_remote_popup.py`.

멀티 서버 · 병렬 작업 (v1.4.0)
- 전역 '작업 중' 잠금을 없앴습니다. 프로젝트(작업 폴더)마다 따로 세므로
  A 프로젝트를 빌드하는 동안 B 프로젝트를 받거나 실행할 수 있습니다.
- PC 웹 서버는 백그라운드로 넘겨 [실행 중인 서버] 목록에 쌓입니다.
  여러 프로젝트의 서버가 서로 다른 포트로 **동시에** 뜨고, 하나만 골라 멈출 수 있습니다.
- 같은 폴더에만 잠금이 걸립니다 (git·빌드가 한 폴더에서 두 번 겹치지 않게).

설계 원칙
- 외부 패키지 없이 파이썬 3.10+ 표준 라이브러리만 사용합니다 (pip install 불필요).
- 화면(tkinter)과 로직(명령 생성·설정 저장·출력 해석)을 분리해,
  화면이 없는 환경에서도 로직을 테스트할 수 있습니다.
- 실행 중인 명령은 [중지] 버튼으로 프로세스 트리까지 정리합니다.

실행
    실행하기.bat 더블클릭
        (파이썬을 PATH → py 런처 → 표준 설치 경로 순서로 스스로 찾아 띄웁니다)
    python pickle_launcher.py --self-test   (화면 없이 환경만 점검)
    python pickle_launcher.py --tunnel-info (터널 토큰·cloudflared 위치 확인)
    python pickle_launcher.py --telegram-info (텔레그램 토큰·chat_id 확인 — 토큰은 가려서)
    python pickle_launcher.py --telegram-find-chat (봇 토큰만으로 chat_id 를 찾아 저장)
    python pickle_launcher.py --version
"""

from __future__ import annotations

import hmac
import http.server
import ipaddress
import json
import os
import platform
import queue
import re
import secrets
import shlex
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import zlib
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from dataclasses import dataclass, field
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Callable, Iterable, Mapping, Optional, Sequence
from urllib.parse import parse_qs, quote, urlencode, urlsplit, urlunsplit

APP_NAME = "피클 원클릭 설치·실행기"
APP_VERSION = "1.6.16"
CONFIG_APP_DIR = "PickleLauncher"
DEFAULT_SYNC_BRANCH = "main"
BACKEND_DEFAULT_PORT = 8000  # 로컬 백엔드 서버(FastAPI·uvicorn) 기본 포트 (v1.6.4)
BACKEND_DIR_CANDIDATES = ("backend", "server", "api", "")  # 저장소 안에서 백엔드를 찾을 순서 ("" = 저장소 루트)
BACKEND_MAIN_FILES = ("main.py", "app.py", "server.py")
BACKEND_VENV_DIR = ".venv"
BACKEND_START_FILES = ("start_server.bat", "start.bat")
BACKEND_FIREWALL_RULE_PREFIX = "Pickle Launcher"  # 예) Pickle Launcher 8000 (v1.6.5)
# v1.6.6 — 프로필을 가리지 않고(any) '같은 서브넷(LocalSubnet)'만 연다.
#   v1.6.5 는 profile=private,domain 이었는데, 윈도우는 새 와이파이를 기본 '공용(Public)'으로
#   분류하는 경우가 많아 그 규칙을 아예 무시했다 → 폰이 계속 막히는 가장 흔한 원인이었다.
#   profile=any 로 모든 프로필에 적용하면서 remoteip=LocalSubnet 로 노출을 같은 와이파이
#   (로컬 서브넷) 안으로 좁힌다 — 공용으로 분류된 집 와이파이에서도 그대로 동작한다.
BACKEND_FIREWALL_PROFILE = "any"
BACKEND_FIREWALL_REMOTE_IP = "LocalSubnet"
BACKEND_FIREWALL_PROFILES = BACKEND_FIREWALL_PROFILE  # (호환) v1.6.5 이름

IS_WINDOWS = os.name == "nt"

try:  # 화면이 없는 환경(서버·테스트)에서도 이 모듈을 읽을 수 있게 감싼다.
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    TK_AVAILABLE = True
except Exception:  # pragma: no cover - tkinter 미설치 환경
    tk = None  # type: ignore[assignment]
    ttk = None  # type: ignore[assignment]
    filedialog = None  # type: ignore[assignment]
    messagebox = None  # type: ignore[assignment]
    TK_AVAILABLE = False


# ──────────────────────────────────────────────────────────────
# 1. 오류 · 프로젝트 정의
# ──────────────────────────────────────────────────────────────


class LauncherError(RuntimeError):
    """사용자가 읽고 바로 고칠 수 있는 한국어 메시지를 담는 오류."""


@dataclass(frozen=True)
class RepoSpec:
    """실행기가 다루는 GitHub 프로젝트 한 건의 설명."""

    key: str
    label: str
    slug: str
    kind: str  # "flutter" | "node" | "python" | "custom"
    project_dir: str = ""  # 저장소 안 실제 프로젝트 폴더 (예: insight_now_app)
    web_url: str = ""  # PC 웹 실행 후 열 주소
    admin_url: str = ""  # 배포본 관리자 페이지 (있으면 버튼 노출)
    package_id: str = ""  # 안드로이드 applicationId
    note: str = ""
    web_port: Optional[int] = None
    has_web: bool = True  # PC 웹(flutter run -d chrome)으로도 열 수 있는지 (web/ 폴더 유무)
    branch: str = DEFAULT_SYNC_BRANCH  # 최신으로 맞출 브랜치
    dev_command: tuple[str, ...] = ()  # PC 웹 실행 시 마지막에 띄울 명령
    # 로컬 백엔드 서버 (v1.6.4) — ai-novel-st 처럼 이 PC에서 켜는 FastAPI 서버
    backend_dir: str = ""  # 저장소 안 백엔드 폴더 (예: backend, server) · 비우면 백엔드 없음
    backend_port: int = 0  # 백엔드 서버 포트 (0 이면 BACKEND_DEFAULT_PORT)
    backend_entry: str = "main:app"  # uvicorn 실행 대상 (파일:앱)
    backend_url: str = ""  # 서버가 뜬 뒤 열 주소 (비우면 http://127.0.0.1:<port>)

    @property
    def supports_android(self) -> bool:
        return self.kind == "flutter" and bool(self.package_id)

    @property
    def supports_web(self) -> bool:
        return self.kind in ("flutter", "node", "python") and self.has_web

    @property
    def supports_backend(self) -> bool:
        """이 저장소에 이 PC에서 바로 켜는 로컬 백엔드 서버(FastAPI·uvicorn)가 있는지."""
        return bool(self.backend_dir or self.backend_port)

    @property
    def server_action(self) -> str:
        """오른쪽 위 실행 버튼이 하는 일 — 'web'(브라우저 실행) 또는 'backend'(서버 켜기)."""
        if self.supports_backend and not self.supports_web:
            return "backend"
        return "web"

    @property
    def server_button_text(self) -> str:
        """버튼 글자 — 프로젝트 종류에 따라 '웹 실행'과 '서버 켜기'를 분명히 구분한다."""
        if self.server_action == "backend":
            port = self.backend_port or BACKEND_DEFAULT_PORT
            return f"🖥️  PC 서버 켜기 (:{port})"
        return "🌐  PC 웹으로 바로 실행"

    @property
    def server_url(self) -> str:
        """서버가 뜬 뒤 [🌐 브라우저 열기]가 열 주소."""
        if self.server_action == "backend":
            return self.backend_url or f"http://127.0.0.1:{self.backend_port or BACKEND_DEFAULT_PORT}"
        return self.web_url

    @property
    def display(self) -> str:
        return f"{self.label}  ·  {self.slug}"


REPOS: tuple[RepoSpec, ...] = (
    RepoSpec(
        key="insight-now-app",
        label="인사이트 나우 앱",
        slug="Kinam80/insight-now-app",
        kind="flutter",
        project_dir="insight_now_app",
        web_url="http://localhost:8080",
        admin_url="https://insight-now-app.onrender.com/admin",
        package_id="com.example.insight_now_app",
        note="Flutter 앱 · 백엔드는 Render(https://insight-now-app.onrender.com)",
        web_port=8080,
    ),
    RepoSpec(
        key="ai-novel-st",
        label="AI 소설 스튜디오",
        slug="Kinam80/ai-novel-st",
        kind="flutter",
        project_dir="mobile_app",  # 앱은 저장소 루트가 아니라 mobile_app/ 안에 있다 (v1.6.3)
        package_id="kr.kwon.ai_novel_studio",
        note=(
            "Flutter 앱(mobile_app) · 백엔드(backend)를 이 PC에서 :8000 으로 켭니다 "
            "— 웹 화면 없음, 폰 앱은 :8000 에 연결"
        ),
        has_web=False,  # mobile_app 에 web/ 폴더가 없어 크롬 실행은 지원하지 않는다
        # v1.6.4 — [🖥️ PC 서버 켜기 (:8000)] 한 번으로 backend/main.py 를 .venv 로 실행
        backend_dir="backend",
        backend_port=BACKEND_DEFAULT_PORT,
        backend_entry="main:app",
        backend_url=f"http://127.0.0.1:{BACKEND_DEFAULT_PORT}",
    ),
    RepoSpec(
        key="behavior-mbti-game",
        label="MBTI 심리 게임",
        slug="Kinam80/behavior-mbti-game",
        kind="node",
        web_url="http://localhost:5173",
        note="React + Vite 웹앱 (APK 없음)",
        web_port=5173,
        dev_command=("npm", "run", "dev"),
    ),
    RepoSpec(
        key="quick-life-tools",
        label="생활 유틸리티 6종",
        slug="Kinam80/quick-life-tools",
        kind="node",
        web_url="http://localhost:5174",
        note="React + Vite 생활 유틸 6종 (환율·단위·정산·글자수·랜덤·이름)",
        web_port=5174,
        dev_command=("npm", "run", "dev"),
    ),
    RepoSpec(
        key="webdrama-studio",
        label="웹드라마 스튜디오",
        slug="Kinam80/webdrama-studio",
        kind="python",
        note="파이썬 파이프라인 · 가상환경(venv) 자동 준비",
    ),
)

REPO_BY_KEY: dict[str, RepoSpec] = {spec.key: spec for spec in REPOS}
CUSTOM_REPO_LABEL = "직접 입력 · 다른 GitHub 저장소"


def repo_labels() -> list[str]:
    """프로젝트 선택 콤보박스에 넣을 목록."""
    return [spec.display for spec in REPOS] + [CUSTOM_REPO_LABEL]


def repo_by_label(label: str) -> Optional[RepoSpec]:
    for spec in REPOS:
        if spec.display == label:
            return spec
    return None


def spec_by_label(label: object) -> Optional[RepoSpec]:
    """'AI 소설 스튜디오'처럼 화면에 보이는 이름으로 프리셋을 찾는다 (v1.6.9 · 터널 열쇠 매칭)."""
    text = str(label or "").strip()
    if not text:
        return None
    for spec in REPOS:
        if text == spec.label or text == spec.display or text == spec.key or text == spec.slug:
            return spec
    return None


def custom_spec(slug: str) -> RepoSpec:
    """'계정/저장소'로 만든 최소 사양(코드 받기 + 안에 Flutter 앱이 있으면 폰 설치).

    폴더 이름만으로는 웹앱인지 Flutter 앱인지 알 수 없으므로,
    저장소를 받은 뒤 `find_flutter_project` 로 확인한다 (v1.6.3).
    """
    return RepoSpec(
        key=slug.split("/")[-1],
        label=slug.split("/")[-1],
        slug=slug,
        kind="custom",
        note="직접 입력한 저장소 · 안에 Flutter 앱(mobile_app 등)이 있으면 폰 설치까지 지원",
    )


# ──────────────────────────────────────────────────────────────
# 2. 설정 저장 (config.json)
# ──────────────────────────────────────────────────────────────

DEFAULT_CONFIG: dict[str, object] = {
    "repo_label": REPOS[0].display,
    "custom_url": "",
    "work_dir": "C:\\dev" if IS_WINDOWS else "~/dev",
    "last_device": "",
    "window_geometry": "",
    "log_font_size": 9,
    # 한 번 실행한 프로젝트 목록 (내 프로젝트 · 1클릭 업데이트)
    "projects": [],
    # 자동 감시(Auto-Watch) 설정
    "watch_enabled": False,
    "watch_interval_min": 3,
    "watch_scope": "current",
    # 모바일 웹 리모콘 (v1.5.0) — 폰에서 조작
    "mobile_enabled": True,
    "mobile_port": 8765,  # 아래 MOBILE_DEFAULT_PORT 와 같은 기본값
    "mobile_pin": "",  # 처음 켜질 때 자동으로 만들어 저장된다 (4~8자리 숫자)
    # 사무실 서버 모니터링 (v1.6.0) — office-server-v2 상태 확인·원격 업데이트
    "office_server_url": "",  # 예) https://quiet-river.trycloudflare.com (비우면 ⚪ 미연결)
    "office_api_key": "",  # 사무실 PC office_config.json 의 auth.api_key 와 같은 값
    "office_render_url": "https://insight-now-app.onrender.com",  # Render 예비 서버
    "office_poll_interval_sec": 30,  # 확인 주기 (초)
    # 공유용 APK 내보내기 (v1.6.4) — USB 없이 바탕화면·지정 폴더로 복사, 원하면 텔레그램 전송
    "apk_export_dir": "",  # 비우면 바탕화면 (Desktop)
    # v1.6.10 — 봇 토큰만 있으면 chat_id 는 getUpdates 로 스스로 찾아 채운다
    "apk_export_telegram": True,  # 만든 APK 를 텔레그램으로도 보내기 (토큰이 있으면 자동)
    "telegram_bot_token": "",  # BotFather 가 준 봇 토큰 (telegram.json 과 같은 키)
    "telegram_chat_id": "",  # 받을 사람·방의 chat id (비우면 자동으로 찾는다)
    # v1.6.11 — 폰 리모콘에서 바로 내려받을 공유 APK 기록 (런처가 직접 적는다 · 허용 목록)
    "last_export_apk": {},  # {path, name, size, created_at, created_text, project}
    "export_apk_history": [],  # 최근 것부터 최대 10개
    # 백엔드 방화벽 자동 허용 (v1.6.5) — [🖥️ PC 서버 켜기] 때 TCP 포트 인바운드 규칙을 확인·추가
    "auto_firewall": True,
}


def config_dir() -> Path:
    """OS별 설정 폴더 (윈도우: %APPDATA%\\PickleLauncher)."""
    if IS_WINDOWS:
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / CONFIG_APP_DIR
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "pickle-launcher"


def resolve_config_path(script_dir: Optional[Path] = None) -> Path:
    """설정 파일 위치 결정.

    1) 환경변수 PICKLE_LAUNCHER_CONFIG
    2) 실행기 옆에 config.json 이 있으면 그 파일 (USB·압축파일 portable 모드)
    3) %APPDATA%\\PickleLauncher\\config.json
    """
    override = os.environ.get("PICKLE_LAUNCHER_CONFIG")
    if override:
        return Path(override).expanduser()
    base = Path(script_dir) if script_dir is not None else Path(__file__).resolve().parent
    portable = base / "config.json"
    if portable.exists():
        return portable
    return config_dir() / "config.json"


def load_config(path: Optional[Path | str] = None) -> dict[str, object]:
    """설정 읽기. 파일이 없거나 깨졌으면 기본값으로 시작한다."""
    cfg = dict(DEFAULT_CONFIG)
    target = Path(path) if path is not None else resolve_config_path()
    try:
        raw = target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return cfg
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return cfg
    if not isinstance(data, dict):
        return cfg
    for key, value in data.items():
        if key in DEFAULT_CONFIG and not isinstance(value, type(DEFAULT_CONFIG[key])):
            continue
        cfg[key] = value
    # 기본값의 빈 목록을 함께 쓰지 않도록 복사해 둔다
    if isinstance(cfg.get("projects"), list):
        cfg["projects"] = [dict(item) for item in cfg["projects"] if isinstance(item, dict)]
    return cfg


def save_config(config: dict[str, object], path: Optional[Path | str] = None) -> Path:
    """설정을 UTF-8 JSON 으로 저장한다. 임시 파일에 쓴 뒤 교체해 깨짐을 막는다."""
    target = Path(path) if path is not None else resolve_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(DEFAULT_CONFIG)
    payload.update(config)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, target)
    _restrict_file(target)
    return target


def _restrict_file(path: Path) -> None:
    """설정 파일에는 PIN 이 들어 있다 — 윈도우 외 환경에서는 소유자만 읽게 한다."""
    if IS_WINDOWS:
        return
    try:
        os.chmod(path, 0o600)
    except OSError:  # pragma: no cover - 파일 시스템이 지원하지 않음
        pass


# ──────────────────────────────────────────────────────────────
# 3. 주소·경로 해석
# ──────────────────────────────────────────────────────────────

_SLUG_RE = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")
_GITHUB_URL_RE = re.compile(r"github\.com[/:]([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+)", re.IGNORECASE)


def normalize_repo(text: str) -> tuple[str, str]:
    """사용자가 붙여넣은 GitHub 주소를 (계정/저장소, clone 주소)로 정리한다.

    받아들이는 형태:
        Kinam80/insight-now-app
        https://github.com/Kinam80/insight-now-app
        https://github.com/Kinam80/insight-now-app.git
        git@github.com:Kinam80/insight-now-app.git
        https://github.com/Kinam80/insight-now-app/tree/main
    """
    raw = (text or "").strip().strip('"').strip("'")
    if not raw:
        raise LauncherError("GitHub 주소를 입력해 주세요.\n예) Kinam80/insight-now-app")

    match = _GITHUB_URL_RE.search(raw)
    if match:
        owner, name = match.group(1), match.group(2)
    else:
        cleaned = raw.strip().rstrip("/")
        if cleaned.startswith("git@") and ":" in cleaned:
            cleaned = cleaned.split(":", 1)[1]
        if not _SLUG_RE.match(cleaned):
            raise LauncherError(
                "GitHub 주소를 알아볼 수 없습니다: " + raw + "\n"
                "예) Kinam80/insight-now-app  또는  https://github.com/Kinam80/insight-now-app"
            )
        owner, name = cleaned.split("/", 1)

    name = re.sub(r"\.git$", "", name)
    if not owner or not name:
        raise LauncherError("GitHub 주소를 알아볼 수 없습니다: " + raw)
    slug = f"{owner}/{name}"
    return slug, f"https://github.com/{slug}.git"


def clone_url(slug: str) -> str:
    return f"https://github.com/{slug}.git"


def is_git_repo(path: Path | str) -> bool:
    return (Path(path) / ".git").exists()


def git_dir_of(path: Path | str) -> Optional[Path]:
    """'.git' 폴더(또는 worktree 의 .git 파일)가 가리키는 실제 Git 폴더."""
    git_path = Path(path) / ".git"
    try:
        if git_path.is_file():  # git worktree·submodule 은 .git 이 파일이다
            text = git_path.read_text(encoding="utf-8", errors="replace").strip()
            if text.lower().startswith("gitdir:"):
                target = text.split(":", 1)[1].strip()
                return (Path(path) / target).resolve()
        if git_path.is_dir():
            return git_path
    except OSError:
        return None
    return None


def git_origin_url(path: Path | str) -> str:
    """폴더의 .git/config 에서 origin 주소를 읽는다 (git 실행 없이)."""
    folder = git_dir_of(path)
    if folder is None:
        return ""
    try:
        lines = (folder / "config").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    in_origin = False
    for raw in lines:
        line = raw.strip()
        if line.startswith("["):
            in_origin = line.replace(" ", "").lower() == '[remote"origin"]'
            continue
        if in_origin and line.lower().startswith("url"):
            return line.split("=", 1)[-1].strip()
    return ""


def same_repo_url(remote: str, slug: str) -> bool:
    """origin 주소가 이 저장소(계정/이름)를 가리키는지 본다."""
    text = str(remote or "").replace("\\", "/").strip().lower().rstrip("/")
    if text.endswith(".git"):
        text = text[:-4]
    target = slug.strip().lower().strip("/")
    if not text or not target:
        return False
    return text.endswith("/" + target) or text.endswith(":" + target)


# ── 저장소 폴더 판별 (v1.6.8) ────────────────────────────────
#
#  예전에는 사용자가 고른 폴더가 **Git 저장소(.git)일 때만** 그 폴더를 그대로 썼기 때문에,
#  이미 프로젝트 파일이 들어 있는 폴더(예: `...\한컴\앱\인사이트`)를 작업 폴더로 골라도
#  그 안에 `insight-now-app` 폴더를 **또 하나 만들고** 거기에 통째로 받아 버렸다.
#  이제는 ① .git 이 없어도 프로젝트 파일이 있으면 그 폴더를 그대로 쓰고,
#  ② 작업 폴더 안에 이미 받아 둔 이 저장소 폴더(이름이 달라도)가 있으면 그것을 쓴다.

REPO_ROOT_MARKERS: dict[str, tuple[tuple[str, ...], ...]] = {
    # 이 저장소에만 있는 파일 조합 — 폴더 이름이 달라도 알아본다.
    "kinam80/insight-now-app": (
        ("runtime.txt", "app"),
        ("insight_now_app/pubspec.yaml",),
        ("tools/pickle-launcher/pickle_launcher.py",),
    ),
    "kinam80/ai-novel-st": (
        ("backend/main.py", "mobile_app/pubspec.yaml"),
    ),
}


def repo_markers(slug: str) -> tuple[tuple[str, ...], ...]:
    """저장소를 알아보는 파일 조합 (모르는 저장소면 빈 값)."""
    return REPO_ROOT_MARKERS.get((slug or "").strip().lower(), ())


def has_repo_markers(folder: Path | str, slug: str) -> bool:
    """이 폴더 안에 그 저장소의 고유한 파일 조합이 있는가."""
    base = Path(folder)
    groups = repo_markers(slug)
    if not groups or not base.is_dir():
        return False
    try:
        return any(all((base / part).exists() for part in group) for group in groups)
    except OSError:  # pragma: no cover - 접근 불가 폴더
        return False


def looks_like_repo_root(folder: Path | str, slug: str = "") -> bool:
    """이 폴더가 이미 받아 둔 프로젝트 폴더인가 (그 저장소 기준).

    .git 이 있거나, 안에 Flutter 앱이 있거나, 그 저장소의 고유 파일 조합이 있으면 참.
    (예: `인사이트` 폴더에 `runtime.txt` + `app/` 만 남아 있어도 프로젝트로 본다)
    """
    base = Path(folder)
    if not base.is_dir():
        return False
    if is_git_repo(base):
        return True
    if looks_like_flutter_app(base):
        return True
    if slug and has_repo_markers(base, slug):
        return True
    return not slug and any(
        all((base / part).exists() for part in group)
        for groups in REPO_ROOT_MARKERS.values()
        for group in groups
    )


def same_repo_folder_name(folder_name: str, repo_name: str) -> bool:
    """폴더 이름이 저장소 이름과 같은가 (`insight-now-app` == `Insight Now App`)."""
    def norm(text: object) -> str:
        return re.sub(r"[^0-9a-z가-힣]", "", str(text or "").lower())

    left, right = norm(folder_name), norm(repo_name)
    return bool(left) and left == right


def find_existing_repo_folder(base: Path | str, slug: str) -> Optional[Path]:
    """작업 폴더 안에 이미 받아 둔 이 저장소 폴더를 찾는다 (이름이 달라도).

    ① origin 주소가 이 저장소를 가리키는 폴더
    ② 이름이 같은 폴더
    ③ 이 저장소의 고유 파일 조합(tools/pickle-launcher 등)이 있는 폴더
    """
    root = Path(base)
    if not root.is_dir():
        return None
    name = slug.split("/")[-1]
    try:
        children = sorted(
            (child for child in root.iterdir() if child.is_dir() and not child.name.startswith(".")),
            key=lambda child: child.name.lower(),
        )
    except OSError:  # pragma: no cover - 접근 불가 폴더
        return None

    for child in children:
        if is_git_repo(child) and same_repo_url(git_origin_url(child), slug):
            return child
    for child in children:
        if same_repo_folder_name(child.name, name):
            return child
    marked = [child for child in children if has_repo_markers(child, slug)]
    if len(marked) == 1:
        return marked[0]
    if marked:
        # 여러 개면 가장 최근에 건드린 폴더를 쓴다 (백업 사본보다 실제 작업 폴더)
        try:
            return max(marked, key=lambda child: child.stat().st_mtime)
        except OSError:  # pragma: no cover - 접근 불가 폴더
            return marked[0]
    return None


def repo_dir(work_dir: Path | str, slug: str) -> Path:
    """저장소가 놓일 폴더 (예: C:\\dev\\insight-now-app).

    사용자가 고른 폴더가 이미 그 저장소 자체(예: C:\\dev\\insight-now-app)라면
    그 폴더를 그대로 쓴다. 안에 같은 이름의 폴더를 또 만들지 않는다.
    v1.6.8 — .git 이 없어도 프로젝트 파일이 있으면 그 폴더를 그대로 쓰고,
    작업 폴더 안에 이미 받아 둔 이 저장소 폴더가 있으면 이름이 달라도 그것을 쓴다.
    """
    base = Path(work_dir).expanduser()
    name = slug.split("/")[-1]
    if is_git_repo(base):
        remote = git_origin_url(base)
        if same_repo_url(remote, slug) or (not remote and same_repo_folder_name(base.name, name)):
            return base
        # 다른 저장소 폴더 — 그 저장소 파일을 건드리지 않도록 안쪽에 받는다
        return base / name

    if looks_like_repo_root(base, slug):
        # 이미 이 프로젝트 파일이 들어 있는 폴더 — 하위 폴더를 또 만들지 않는다
        return base

    direct = base / name
    if direct.exists() and (is_git_repo(direct) or looks_like_repo_root(direct, slug)):
        return direct

    sibling = find_existing_repo_folder(base, slug)
    if sibling is not None and not same_folder(sibling, direct):
        return sibling
    return direct



def sync_branch(slug: str) -> str:
    """이 저장소를 맞출 브랜치 (지금은 모두 main)."""
    spec = next((s for s in REPOS if s.slug == slug), None)
    return (spec.branch if spec else "") or DEFAULT_SYNC_BRANCH


def project_path(spec: RepoSpec, work_dir: Path | str) -> Path:
    """저장소 안에서 실제로 빌드·실행할 프로젝트 폴더."""
    root = repo_dir(work_dir, spec.slug)
    return root / spec.project_dir if spec.project_dir else root


# ── Flutter 앱 폴더 찾기 (v1.6.3) ────────────────────────────
#
#  예전에는 `spec.project_dir`(예: insight_now_app) 한 곳만 보았기 때문에
#  `mobile_app/` 처럼 한 단계 아래에 Flutter 앱이 있는 저장소
#  (Kinam80/ai-novel-st)를 받으면 APK 를 만들 수 없었다.
#  또 직접 입력한 저장소는 저장소 이름만 보고 "웹앱"으로 막았다.
#  이제는 저장소 안을 직접 보아 `pubspec.yaml` + `android/` 가 있는 폴더를 찾는다.

FLUTTER_DIR_HINTS = ("mobile_app", "app", "mobile", "client", "frontend")
"""1단계 하위 폴더 탐색 순서 — 흔한 Flutter 앱 폴더 이름을 먼저 본다."""

FLUTTER_NOT_FOUND_MESSAGE = (
    "'{slug}' 저장소 안에서 Flutter 앱(pubspec.yaml + android/ 폴더)을 찾지 못했습니다.\n"
    "안드로이드 APK 로 만들 수 없는 저장소(웹앱 등)일 수 있습니다.\n"
    "[🔄 최신 코드만 받기]로 소스를 받아 두고 GitHub 에서 구조를 확인해 주세요."
)


def looks_like_flutter_app(folder: Path | str) -> bool:
    """이 폴더가 안드로이드 APK 로 빌드할 수 있는 Flutter 앱인가."""
    base = Path(folder)
    return (base / "pubspec.yaml").is_file() and (base / "android").is_dir()


def find_flutter_project(root: Path | str) -> Optional[Path]:
    """저장소 안에서 APK 로 만들 수 있는 Flutter 앱 폴더를 찾는다.

    저장소 루트(pubspec.yaml + android/)를 먼저 보고, 없으면 1단계 하위 폴더를 본다.
    (예: Kinam80/ai-novel-st → mobile_app/)
    """
    base = Path(root)
    if not base.is_dir():
        return None
    if looks_like_flutter_app(base):
        return base
    children = [child for child in base.iterdir() if child.is_dir() and not child.name.startswith(".")]
    children.sort(
        key=lambda child: (
            FLUTTER_DIR_HINTS.index(child.name) if child.name in FLUTTER_DIR_HINTS else len(FLUTTER_DIR_HINTS),
            child.name.lower(),
        )
    )
    for child in children:
        if looks_like_flutter_app(child):
            return child
    return None


def flutter_project_in_repo(work_dir: Path | str, slug: str) -> Optional[Path]:
    """받아 둔 저장소 안 Flutter 앱 폴더 (프리셋의 project_dir 를 먼저 보고, 없으면 탐색)."""
    root = repo_dir(work_dir, slug)
    if not root.is_dir():
        return None
    spec = next((s for s in REPOS if s.slug.lower() == (slug or "").strip().lower()), None)
    if spec is not None and spec.project_dir:
        fixed = root / spec.project_dir
        if looks_like_flutter_app(fixed):
            return fixed
    return find_flutter_project(root)


# ── 로컬 백엔드 서버 찾기 (v1.6.4) ─────────────────────────
#
#  ai-novel-st 처럼 `backend/main.py`(FastAPI) + `backend/start_server.bat` 를 가진
#  저장소는 터미널·탐색기 없이 이 실행기에서 바로 서버를 켜야 한다.
#  저장소를 받은 뒤 그 안을 실제로 보고 판단한다 (직접 입력한 저장소도 같다).

BACKEND_NOT_FOUND_MESSAGE = (
    "'{slug}' 저장소 안에서 로컬 서버(backend/main.py · start_server.bat)를 찾지 못했습니다.\n"
    "[🌐 PC 웹으로 바로 실행]은 web/ 폴더가 있는 웹앱만, [🖥️ PC 서버 켜기]는 "
    "backend/main.py 같은 FastAPI 서버가 있어야 됩니다."
)

_PORT_IN_BAT = re.compile(r"--port\s+(\d{2,5})")
_UVICORN_TARGET = re.compile(r"uvicorn\s+([A-Za-z0-9_.]+)\s*:\s*([A-Za-z0-9_]+)")


@dataclass(frozen=True)
class BackendPlan:
    """저장소 안에서 찾은 로컬 백엔드 서버 한 건의 설명."""

    root: str = ""  # 저장소 기준 백엔드 폴더 ("" = 저장소 루트)
    port: int = BACKEND_DEFAULT_PORT
    entry: str = "main:app"  # uvicorn 실행 대상 (파일:앱)
    venv: str = BACKEND_VENV_DIR
    requirements: str = "requirements.txt"
    start_file: str = ""  # 참고용 — start_server.bat 이름 (있으면)

    @property
    def docs_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/docs"

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"


def _read_text(path: Path, limit: int = 20000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit]
    except OSError:
        return ""


def _looks_like_fastapi(folder: Path) -> tuple[str, str]:
    """이 폴더의 파이썬 파일이 FastAPI 서버인지 → (파일이름, 앱이름) 또는 ("", "")."""
    for name in BACKEND_MAIN_FILES:
        path = folder / name
        if not path.is_file():
            continue
        text = _read_text(path)
        if "FastAPI" in text or "uvicorn" in text:
            app_name = "app"
            found = re.search(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*FastAPI\s*\(", text, re.MULTILINE)
            if found:
                app_name = found.group(1)
            return name, app_name
    return "", ""


def _backend_from_folder(folder: Path, rel_root: str) -> Optional[BackendPlan]:
    start_file = next((name for name in BACKEND_START_FILES if (folder / name).is_file()), "")
    main_name, app_name = _looks_like_fastapi(folder)
    if not start_file and not main_name:
        return None
    bat_text = _read_text(folder / start_file) if start_file else ""
    port = BACKEND_DEFAULT_PORT
    port_match = _PORT_IN_BAT.search(bat_text)
    if port_match:
        try:
            port = int(port_match.group(1))
        except ValueError:
            port = BACKEND_DEFAULT_PORT
    entry = f"{main_name[:-3] if main_name else 'main'}:{app_name or 'app'}"
    target = _UVICORN_TARGET.search(bat_text)
    if target:
        entry = f"{target.group(1)}:{target.group(2)}"
    return BackendPlan(root=rel_root, port=port, entry=entry, start_file=start_file)


def detect_backend(root: Path | str) -> Optional[BackendPlan]:
    """저장소 안에서 이 PC로 켜는 백엔드 서버를 찾는다 (backend → server → api → 루트 순).

    `backend/main.py` 처럼 FastAPI 로 보이는 파이썬 파일이 있거나,
    `start_server.bat`(또는 start.bat)이 있으면 그 폴더를 백엔드로 본다.
    포트·uvicorn 실행 대상은 배치 파일이 알려 주는 값을 그대로 쓴다.
    """
    base = Path(root)
    if not base.is_dir():
        return None
    for name in BACKEND_DIR_CANDIDATES:
        folder = base / name if name else base
        if not folder.is_dir():
            continue
        plan = _backend_from_folder(folder, name)
        if plan is not None:
            return plan
    return None


def backend_in_repo(work_dir: Path | str, slug: str) -> Optional[tuple[Path, BackendPlan]]:
    """받아 둔 저장소 안 로컬 백엔드 폴더와 설명 (없으면 None)."""
    root = repo_dir(work_dir, slug)
    plan = detect_backend(root)
    if plan is None:
        return None
    folder = root / plan.root if plan.root else root
    return folder, plan


def backend_plan_for(spec: RepoSpec, work_dir: Path | str) -> Optional[tuple[Path, BackendPlan]]:
    """프리셋 설명(backend_dir·backend_port)을 먼저 믿고, 없으면 저장소 안을 직접 본다."""
    root = repo_dir(work_dir, spec.slug)
    if spec.supports_backend:
        folder = root / spec.backend_dir if spec.backend_dir else root
        wanted = spec.backend_port or BACKEND_DEFAULT_PORT
        if folder.is_dir():
            plan = _backend_from_folder(folder, spec.backend_dir)
            if plan is not None:
                if not spec.backend_port:
                    return folder, plan
                return folder, BackendPlan(
                    root=plan.root,
                    port=wanted,
                    entry=spec.backend_entry or plan.entry,
                    venv=plan.venv,
                    requirements=plan.requirements,
                    start_file=plan.start_file,
                )
        return folder, BackendPlan(
            root=spec.backend_dir,
            port=wanted,
            entry=spec.backend_entry or "main:app",
        )
    return backend_in_repo(work_dir, spec.slug)


def can_try_android(spec: RepoSpec) -> bool:
    """[🔌 USB 폰 설치]를 눌러 볼 수 있는 종류인지.

    직접 입력한 저장소(kind="custom")는 받은 뒤에 Flutter 앱인지 확인한다.
    웹앱(node)·파이썬 프리셋은 APK 를 만들 수 없으므로 바로 막는다.
    """
    return spec.kind in ("flutter", "custom")


def android_ready(spec: RepoSpec, work_dir: Path | str | None = None) -> bool:
    """지금 이 자리에서 APK 를 만들 수 있는지 (폰 리모콘 버튼을 보여 줄지 결정)."""
    if spec.kind == "flutter":
        return bool(spec.package_id)
    if spec.kind != "custom" or work_dir is None:
        return False
    return flutter_project_in_repo(work_dir, spec.slug) is not None


def expand_path(text: str) -> Path:
    return Path(os.path.expandvars(str(text))).expanduser()


def normalize_folder(path: Path | str) -> str:
    """같은 폴더를 가리키는 문자열을 하나로 맞춘다 (윈도우 대소문자·백슬래시 무시)."""
    text = str(path or "").strip()
    if not text:
        return ""
    raw = Path(os.path.expandvars(text)).expanduser()
    try:
        raw = raw.resolve()
    except OSError:  # pragma: no cover - 권한 문제·없는 경로
        pass
    return os.path.normcase(str(raw).replace("\\", "/").rstrip("/"))


def project_key(spec: Optional[RepoSpec], target_dir: Path | str) -> str:
    """한 프로젝트(저장소 + 작업 폴더)를 가리키는 열쇠.

    열쇠가 다르면 **동시에** 실행되고, 같으면 같은 폴더라서 한 번에 하나만 실행된다.
    같은 저장소라도 작업 폴더가 다르면 다른 열쇠다.
    """
    slug = (spec.slug if spec is not None else "") or ""
    folder = normalize_folder(target_dir)
    return f"{slug}|{folder}" if folder else slug


def venv_python(venv_dir: Path | str, os_name: Optional[str] = None) -> str:
    """가상환경 안 파이썬 실행 파일 경로."""
    os_name = os_name or os.name
    base = Path(venv_dir)
    if os_name == "nt":
        return str(base / "Scripts" / "python.exe")
    return str(base / "bin" / "python")


def python_executable() -> str:
    """이 실행기를 돌리고 있는 파이썬의 실제 실행 파일 경로.

    윈도우에서 `python` 이라는 이름만 부르면 PATH 의 Microsoft Store 껍데기
    python.exe 가 잡혀 실패할 수 있으므로, 항상 sys.executable 을 쓴다.
    (실행하기.bat 이 찾아 띄운 파이썬이 그대로 sys.executable 이 된다)
    """
    exe = getattr(sys, "executable", "") or ""
    if exe:
        return exe
    return shutil.which("python") or shutil.which("python3") or "python"


# ──────────────────────────────────────────────────────────────
# 4. 명령 생성 (화면 없이 테스트하는 부분)
# ──────────────────────────────────────────────────────────────

ACTION_TITLES = {
    "android": "USB 폰 설치",
    "web": "PC 웹으로 바로 실행",
    "backend": "PC 서버 켜기",
    "export": "APK 파일 만들기",
    "sync": "최신 코드만 받기",
    "check": "환경 점검",
}

ACTION_BUTTON_LABELS = (
    "🔌  USB 폰 설치",
    "🌐  PC 웹으로 바로 실행",
    "🔄  최신 코드만 받기",
    "🛠️  환경 점검",
    "📦  APK 파일 만들기 (USB 없이)",
    "⚙  APK 내보내기 설정",
)


def action_title(action: str, spec: Optional["RepoSpec"] = None) -> str:
    """작업 제목 — 백엔드 저장소의 'web' 은 'PC 서버 켜기'로 부른다 (v1.6.4)."""
    if action == "web" and spec is not None and spec.server_action == "backend":
        return ACTION_TITLES["backend"]
    return ACTION_TITLES.get(action, action)


def recorded_mode(action: str, spec: Optional["RepoSpec"] = None) -> str:
    """[내 프로젝트] 목록에 남길 작업 이름 (v1.6.7).

    백엔드 저장소(ai-novel-st 등)의 [🖥️ PC 서버 켜기] 는 'web' 이 아니라 'backend' 로 남겨야
    다음에 카드를 눌렀을 때 또 백엔드 서버를 켜고, 카드에 '🖥️ PC 서버' 로 보인다.
    """
    if action == "web" and spec is not None and spec.server_action == "backend":
        return "backend"
    return action


@dataclass
class Probe:
    """환경 점검 한 항목."""

    name: str
    args: list[str]
    hint: str


@dataclass
class Step:
    """실행기가 차례로 처리할 작업 한 단위."""

    kind: str = "cmd"  # cmd | probe | open | folder | note | export
    title: str = ""
    args: list[str] = field(default_factory=list)
    cwd: Optional[str] = None
    url: str = ""
    delay: float = 0.0  # open: 열기 전 대기 / cmd: url_after(또는 서버 로그 주소)를 기다리는 최대 시간
    url_after: str = ""  # 긴 명령을 띄운 뒤 브라우저를 열 주소 (기본값·대체 주소)
    url_from_output: bool = False  # True 면 출력에 찍힌 실제 서버 주소를 먼저 찾아 그 주소를 연다
    allow_failure: bool = False
    require_file: str = ""
    hint: str = ""
    probe: Optional[Probe] = None
    note: str = ""
    fallback: list["Step"] = field(default_factory=list)  # 실패 시 대신 시도할 작업
    recover_if: str = ""  # 이 정규식이 출력에 걸리면 fallback 으로 넘어간다
    # serve: 개발 서버를 '백그라운드 서버'로 넘기고 이 작업은 바로 끝낸다 (v1.4.0)
    server_key: str = ""  # 실행 중인 서버 목록의 열쇠 (비우면 작업 폴더로 만든다)
    server_name: str = ""  # 목록에 보여 줄 프로젝트 이름
    server_port: Optional[int] = None  # 원하는 포트 (이미 쓰면 다음 빈 포트로)
    open_server: bool = True  # 주소가 확인되면 브라우저까지 열지 (flutter 는 직접 연다)
    # 직접 입력한 저장소(kind="custom")는 저장소를 받은 뒤에 Flutter 폴더가 정해진다 (v1.6.3)
    cwd_from_repo: str = ""  # 저장소 slug — 실행 시점에 그 안 Flutter 앱 폴더를 찾아 cwd 로 쓴다
    # v1.6.8 — cwd_from_repo 를 찾을 기준 폴더 (비우면 작업 폴더).
    # 공유용 APK 는 내보낼 폴더 대신 런처 작업 폴더에서 빌드할 수 있다.
    repo_root: str = ""
    # v1.6.4 — 로컬 백엔드 서버
    skip_if_file: str = ""  # 이 파일이 이미 있으면 이 작업을 건넌다 (예: .venv 파이썬 — 매번 pip install 방지)
    phone_hint: bool = False  # 서버가 뜬 뒤 폰에서 접속할 주소를 로그에 알린다
    open_url: str = ""  # 서버가 뜨면 이 주소를 연다 (비우면 로그에서 찾은 주소·url_after)
    # v1.6.4 — 공유용 APK 내보내기
    export_dir: str = ""  # 복사할 폴더 (비우면 바탕화면)
    export_name: str = ""  # 저장할 파일 이름 ({프로젝트명}_{YYYYMMDD_HHMM}.apk)
    telegram: bool = False  # 복사 뒤 텔레그램으로도 보낼지
    # v1.6.7 — 포트 중복 방지 · USB 포트 전달
    reuse_if_running: bool = False  # 그 포트에 이미 서버가 떠 있으면 새로 켜지 않고 재사용
    adb_reverse: bool = False  # USB 로 붙은 폰에 adb reverse tcp:PORT 를 걸어 준다
    # v1.6.9 — 이 서버를 켤 때 외부 터널(Cloudflare)도 함께 켤 수 있다
    external_tunnel: bool = False  # 터널 토큰이 설정돼 있으면 cloudflared 를 같이 띄운다

    def resolved_args(self, cwd: Optional[str] = None) -> list[str]:
        """인자 목록의 `{apk}` 자리를 실제 APK 경로로 바꾼다 (실행 시점 cwd 기준)."""
        base = cwd or self.cwd or ""
        return resolve_step_args(self.args, base)

    def resolved_require_file(self, cwd: Optional[str] = None) -> str:
        """require_file 의 `{apk}` 자리를 실제 APK 경로로 바꾼다."""
        if self.require_file != APK_PLACEHOLDER:
            return self.require_file
        base = cwd or self.cwd or ""
        return str(apk_path(base)) if base else ""

    def resolved_skip_file(self, cwd: Optional[str] = None) -> str:
        """skip_if_file 을 실행 폴더 기준 절대 경로로 바꾼다 (비어 있으면 "")."""
        name = str(self.skip_if_file or "")
        if not name:
            return ""
        path = Path(name)
        if path.is_absolute():
            return str(path)
        base = cwd or self.cwd or ""
        return str(Path(base) / path) if base else name


# ── 윈도우 명령줄 인용(따옴표 처리) ────────────────────────────
#
# 윈도우에서 흔한 고장 두 가지를 여기서 한 번에 막는다.
#
#  ① `C:\Program Files\nodejs\npm.cmd` 처럼 경로에 공백이 있는 경우
#     → 실행 파일 이름을 그대로 넘기면 `C:\Program` 까지만 보고 실패한다.
#  ② 파이썬에 **리스트**로 넘긴 인자 중 따옴표가 있으면 subprocess 가
#     `\"C:\Program Files\...\"` 처럼 역슬래시로 이스케이프해 cmd.exe 에 전달한다.
#     cmd.exe 는 이스케이프를 풀지 않아 경로를 잃고, npm install 이
#     엉뚱한 종료 코드(예: 1156)로 끝난다.
#
# 그래서 `.cmd`/`.bat` 는
#   ① 안쪽 인자를 MS C 런타임 규칙으로 인용한 **명령줄 문자열**을 만들고
#   ② 그 문자열을 cmd.exe 의 **명령줄(문자열)** 으로 그대로 넘긴다.
#      (리스트로 넘기면 ②에서 다시 이스케이프된다)
# cmd.exe /s /c 는 명령 문자열이 따옴표로 시작하면 맨 앞·맨 뒤 따옴표를 하나씩
# 떼어 내므로, 전체를 한 겹 더 감싼 `""C:\...\npm.cmd" install"` 형태로 넘긴다.

# cmd.exe 가 따옴표 없이 만나면 특별히 해석하는 문자들 (공백 포함)
_CMD_SPECIAL = " \t\n\v\"&|<>^()"


def windows_command_line(parts: Sequence[str]) -> str:
    """CreateProcess·cmd.exe 가 그대로 받아들이는 명령줄 문자열을 만든다.

    subprocess.list2cmdline 과 같은 규칙(따옴표·끝 역슬래시)에 더해,
    cmd.exe 가 특별히 해석하는 문자(& | < > ^ ( ))가 든 인자도 따옴표로 감싼다.
    """
    rendered: list[str] = []
    for part in parts:
        text = str(part)
        if text and not any(ch in text for ch in _CMD_SPECIAL):
            rendered.append(text)
            continue
        buffer = ['"']
        backslashes = 0
        for ch in text:
            if ch == "\\":
                backslashes += 1
                continue
            if ch == '"':
                buffer.append("\\" * (backslashes * 2 + 1))
                buffer.append('"')
            else:
                buffer.append("\\" * backslashes)
                buffer.append(ch)
            backslashes = 0
        buffer.append("\\" * (backslashes * 2))
        buffer.append('"')
        rendered.append("".join(buffer))
    return " ".join(rendered)


def display_command(parts: Sequence[str], os_name: Optional[str] = None) -> str:
    """로그에 보여 줄 명령 한 줄 (이스케이프된 따옴표 없이 읽기 좋게)."""
    os_name = os_name or os.name
    if os_name == "nt":
        return windows_command_line(parts)
    try:
        return shlex.join([str(p) for p in parts])
    except (TypeError, ValueError):  # pragma: no cover - 방어용
        return " ".join(str(p) for p in parts)


def cmd_exe_path(which: Optional[Callable[[str], Optional[str]]] = None, exists: Optional[Callable[[str], bool]] = None) -> str:
    """cmd.exe 전체 경로.  COMSPEC → %SystemRoot%\\System32 → PATH 순서.

    PATH 가 망가진 PC 에서도 cmd.exe 를 찾도록 환경변수를 먼저 본다.
    """
    which = which or shutil.which
    exists = exists or (lambda path: Path(path).exists())
    candidates = [os.environ.get("COMSPEC"), os.environ.get("ComSpec")]
    root = os.environ.get("SystemRoot") or os.environ.get("windir")
    if root:
        candidates.append(str(Path(root) / "System32" / "cmd.exe"))
    candidates.append(which("cmd.exe"))
    candidates.append(which("cmd"))
    for candidate in candidates:
        if candidate and exists(candidate):
            return str(candidate)
    return "cmd.exe"


@dataclass(frozen=True)
class PreparedCommand:
    """실행에 넘길 명령 한 건.

    argv       : 원래 인자 목록 (로그·테스트에서 읽기용)
    popen_args : subprocess 에 실제로 넘길 값 — list[str] 또는 cmd.exe 용 문자열
    executable : lpApplicationName (cmd.exe 전체 경로). 문자열일 때만 채운다.
    display    : 로그에 보여 줄 한 줄

    왜 dataclass 인가: cmd.exe 를 거치는 명령은 리스트가 아니라 **문자열**로
    넘겨야 하기 때문이다. 리스트로 넘기면 subprocess 가 따옴표를 `\\"` 로
    이스케이프해 cmd.exe 가 경로를 잃는다.
    """

    argv: tuple[str, ...]
    popen_args: object
    executable: Optional[str] = None
    display: str = ""

    def __len__(self) -> int:
        return len(self.argv)

    def __iter__(self):
        return iter(self.argv)

    def __getitem__(self, index):
        return self.argv[index]

    @property
    def is_shell_wrapped(self) -> bool:
        """cmd.exe 를 거치는 명령인지."""
        return self.executable is not None

    def spawn(self, **kwargs) -> "subprocess.Popen[str]":
        if self.executable:
            return subprocess.Popen(self.popen_args, executable=self.executable, **kwargs)  # type: ignore[arg-type]
        return subprocess.Popen(self.popen_args, **kwargs)  # type: ignore[arg-type]

    def run(self, **kwargs) -> "subprocess.CompletedProcess[str]":
        if self.executable:
            return subprocess.run(self.popen_args, executable=self.executable, **kwargs)  # type: ignore[arg-type]
        return subprocess.run(self.popen_args, **kwargs)  # type: ignore[arg-type]


def wrap_batch_command(
    exe: str,
    args: Sequence[str],
    cmd: Optional[str] = None,
    which: Optional[Callable[[str], Optional[str]]] = None,
) -> PreparedCommand:
    """`.bat`/`.cmd` 를 cmd.exe 로 실행할 명령을 만든다.

    넘기는 명령줄은 표준 형태인 `cmd.exe /d /s /c ""C:\\Program Files\\nodejs\\npm.cmd" install"`
    이다. (맨 앞·맨 뒤에 따옴표가 한 겹 더 있는 것이 정상 — /s 가 그 한 겹을 벗겨 낸다)
    """
    cmd_path = cmd or cmd_exe_path(which)
    inner = windows_command_line([exe, *[str(a) for a in args]])
    raw = f"{windows_command_line([cmd_path])} /d /s /c \"{inner}\""
    return PreparedCommand(
        argv=(cmd_path, "/d", "/s", "/c", inner),
        popen_args=raw,
        executable=cmd_path,
        display=raw,
    )


def prepare_command(
    args: Sequence[str],
    os_name: Optional[str] = None,
    which: Optional[Callable[[str], Optional[str]]] = None,
    cmd: Optional[str] = None,
) -> PreparedCommand:
    """OS에 맞는 실행 명령으로 바꾼다.

    윈도우에서 flutter·npm·adb 는 .bat/.cmd 인 경우가 많아 그대로는 실행되지 않는다.
    배치 파일이면 cmd.exe /d /s /c 로 감싸고, 찾은 실행 파일의 전체 경로를 쓴다.
    """
    os_name = os_name or os.name
    which = which or shutil.which
    items = [str(a) for a in args]
    if not items:
        return PreparedCommand((), [], None, "")

    if os_name != "nt":
        argv = tuple(items)
        return PreparedCommand(argv, list(items), None, display_command(items, os_name))

    exe = items[0]
    resolved = which(exe) or exe
    if resolved.lower().endswith((".bat", ".cmd", ".btm")):
        return wrap_batch_command(resolved, items[1:], cmd=cmd, which=which)
    argv = (resolved, *items[1:])
    return PreparedCommand(argv, list(argv), None, display_command(argv, os_name))


def serial_args(device: Optional[str]) -> list[str]:
    return ["-s", device] if device else []


def apk_path(project: Path | str, build_name: str = "release") -> Path:
    return Path(project) / "build" / "app" / "outputs" / "flutter-apk" / f"app-{build_name}.apk"


APK_PLACEHOLDER = "{apk}"
"""Step 인자에 넣어 두면 실행 시점의 작업 폴더(build 결과)로 바뀐다.

직접 입력한 저장소는 clone 전에는 어느 폴더가 Flutter 앱인지 몰라
APK 경로를 미리 정할 수 없다 (v1.6.3).
"""

# ── 공유용 APK 내보내기 · 텔레그램 전송 (v1.6.4) ────────────

TELEGRAM_API_BASE = "https://api.telegram.org"
TELEGRAM_MAX_DOCUMENT_BYTES = 50 * 1024 * 1024  # Bot API 문서 전송 한도 (50MB)
APK_EXPORT_NAME_MAX = 80


def default_export_dir() -> Path:
    """APK 를 내보낼 기본 폴더 — 바탕화면이 있으면 바탕화면, 없으면 홈."""
    home = Path.home()
    for name in ("Desktop", "OneDrive/Desktop", "바탕화면", "바탕 화면"):
        candidate = home / name
        if candidate.is_dir():
            return candidate
    return home


def export_dir_from(value: object = "") -> Path:
    """설정에 저장한 내보낼 폴더 (비어 있으면 바탕화면)."""
    text = str(value or "").strip()
    return expand_path(text) if text else default_export_dir()


INTERNAL_WORK_DIR_NAME = "pickle-launcher-work"
"""내보낼 폴더가 작업 폴더와 같을 때 소스를 받아 둘 런처 내부 폴더 (v1.6.8)."""


def internal_work_dir() -> Path:
    """런처가 혼자 쓰는 작업 폴더 (예: C:\\Users\\me\\pickle-launcher-work)."""
    return Path.home() / INTERNAL_WORK_DIR_NAME


def _compare_path(path: Path | str) -> str:
    """폴더 비교용 경로 문자열 (절대경로·대소문자 정리, 없는 경로도 됨)."""
    try:
        text = os.path.abspath(os.path.expanduser(str(path)))
    except (OSError, ValueError):  # pragma: no cover - 이상한 경로
        text = str(path)
    return os.path.normcase(text).rstrip("\\/")


def same_folder(left: Path | str, right: Path | str) -> bool:
    """두 경로가 같은 폴더를 가리키는가."""
    return _compare_path(left) == _compare_path(right)


def is_inside(child: Path | str, parent: Path | str) -> bool:
    """child 가 parent 안(또는 같음)인가."""
    child_text, parent_text = _compare_path(child), _compare_path(parent)
    if not child_text or not parent_text:
        return False
    return child_text == parent_text or child_text.startswith(parent_text + os.sep)


def export_build_dir(
    spec: "RepoSpec", work_dir: Path | str, folder: Path | str
) -> tuple[Path, bool]:
    """공유용 APK 를 빌드할 폴더 — 내보낼 폴더 안에는 소스를 받지 않는다 (v1.6.8).

    돌려주는 값: (빌드 기준 폴더, 런처 내부 폴더로 비켜 갔는지)

    · 내보낼 폴더가 이미 프로젝트 폴더(또는 그 위)면: 원래대로 그 폴더의 프로젝트를 쓴다.
      (이미 있던 파일을 새로 받는 것이 아니므로 폴더에 소스가 쌓이지 않는다)
    · 내보낼 폴더 안에 저장소를 **새로 받게 되는** 경우에만 런처 내부 작업 폴더로 비켜 간다.
      그래서 사용자가 고른 폴더에는 `앱이름_날짜_시간.apk` 한 개만 생긴다.
    """
    base = Path(work_dir).expanduser()
    dest = repo_dir(base, spec.slug)
    target = Path(folder).expanduser()
    overlaps = same_folder(target, dest) or is_inside(dest, target)
    if not overlaps:
        return base, False
    if is_git_repo(dest) or looks_like_repo_root(dest, spec.slug):
        # 이미 그 자리에 프로젝트가 있다 — 새로 받지 않고 git 만 최신으로 맞춘다
        return base, False
    return internal_work_dir(), True


def apk_export_name(label: object = "", slug: object = "", when: Optional[float] = None) -> str:
    """`{프로젝트명}_{YYYYMMDD_HHMM}.apk` — 같은 분에 두 번 만들면 뒤에 _2 가 붙는다."""
    moment = time.localtime(when) if when is not None else time.localtime()
    stamp = time.strftime("%Y%m%d_%H%M", moment)
    raw = str(label or "").strip() or str(slug or "").split("/")[-1] or "app"
    base = re.sub(r"[^0-9A-Za-z가-힣]+", "_", raw).strip("_") or "app"
    return f"{base[:APK_EXPORT_NAME_MAX]}_{stamp}.apk"


def unique_target(folder: Path | str, name: str) -> Path:
    """같은 이름의 파일이 있으면 `이름_2.apk`, `이름_3.apk` 로 비켜 간다."""
    target = Path(folder) / str(name)
    if not target.exists():
        return target
    stem, suffix = target.stem, target.suffix
    for index in range(2, 1000):
        candidate = target.with_name(f"{stem}_{index}{suffix}")
        if not candidate.exists():
            return candidate
    return target.with_name(f"{stem}_{int(time.time())}{suffix}")


def copy_apk_to(src: Path | str, folder: Path | str, name: str) -> Path:
    """빌드된 APK 를 내보낼 폴더로 복사하고 최종 경로를 돌려준다 (원본은 그대로)."""
    source = Path(src)
    if not source.is_file():
        raise LauncherError(
            "빌드한 APK 파일을 찾을 수 없습니다:\n" + str(source) + "\n"
            "위쪽 로그에서 'flutter build apk' 오류를 확인해 주세요."
        )
    target_dir = Path(folder)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = unique_target(target_dir, name)
    shutil.copy2(source, target)
    return target


# ── 같은 앱의 예전 APK 자동 정리 (v1.6.14) ──────────────────────
#
#   [📦 APK 파일 만들기] 는 저장할 때마다 `앱이름_YYYYMMDD_HHMM.apk` 를 새로 만든다.
#   그대로 두면 폴더와 폰 리모콘 목록에 같은 앱의 APK 가 시간별로 쌓인다.
#   그래서 **새 APK 저장이 끝난 뒤** 같은 폴더의 **같은 앱 이름**으로 된 예전 `.apk` 만 지운다.
#
#   안전 규칙
#   · 방금 저장한 파일(keep)은 절대 지우지 않는다.
#   · 이름이 런처가 만든 모양(`앱이름_YYYYMMDD_HHMM.apk`, 같은 분 재빌드의 `_2`)이고
#     **앱이름까지 같은** 파일만 지운다 — 다른 프로젝트 APK·사용자가 직접 넣은 파일은 그대로 둔다.
#   · 파일을 지우다 실패해도(사용 중·권한) 멈추지 않고 지운 것만 돌려준다.
# ──────────────────────────────────────────────────────────────

APK_EXPORT_STAMP_RE = re.compile(r"^(?P<base>.+?)_(?P<date>\d{8})_(?P<time>\d{4})(?:_\d+)?$")


def apk_export_base(name: object) -> str:
    """파일 이름에서 **앱 이름 부분**만 뽑는다 (`앱이름_20261208_1507_2.apk` → `앱이름`).

    런처가 만든 모양이 아니면 확장자를 뺀 이름 그대로 돌려준다(비교용).
    """
    stem = Path(str(name or "")).stem
    match = APK_EXPORT_STAMP_RE.match(stem)
    return match.group("base") if match else stem


def prune_older_apks(folder: Path | str, keep: Path | str, base: str = "") -> list[Path]:
    """방금 저장한 APK 와 **같은 앱**의 예전 `.apk` 를 폴더에서 지운다 (v1.6.14).

    돌려주는 값: 실제로 지운 파일 경로 목록 (실패한 파일은 목록에 없다)

    `keep` 은 지우지 않는다. `base` 를 주지 않으면 `keep` 의 파일 이름에서 앱 이름을 뽑는다.
    """
    keep_path = Path(keep)
    folder_path = Path(folder).expanduser()
    app = str(base or "").strip() or apk_export_base(keep_path.name)
    if not app or not folder_path.is_dir():
        return []
    keep_key = _apk_path_key(keep_path)
    app_key = os.path.normcase(app)
    try:
        candidates = sorted(folder_path.iterdir())
    except OSError:  # pragma: no cover - 방어용 (폴더를 읽을 수 없음)
        return []
    removed: list[Path] = []
    for item in candidates:
        if not item.name.lower().endswith(".apk"):
            continue
        if _apk_path_key(item) == keep_key:
            continue  # 방금 만든 파일은 그대로 둔다
        if os.path.normcase(apk_export_base(item.name)) != app_key:
            continue  # 다른 앱·사용자가 직접 넣은 파일은 건드리지 않는다
        if not APK_EXPORT_STAMP_RE.match(item.stem):
            continue  # 런처가 만든 모양이 아니면 지우지 않는다
        try:
            if not item.is_file():
                continue
            item.unlink()
        except OSError:  # pragma: no cover - 사용 중·권한 오류
            continue
        removed.append(item)
    return removed


def reveal_in_folder(path: Path | str) -> None:
    """탐색기에서 그 파일을 골라 보여 준다 (윈도우). 다른 OS 는 폴더만 연다."""
    target = Path(path)
    if IS_WINDOWS and target.exists():
        try:
            subprocess.Popen(["explorer", f"/select,{target}"])  # noqa: S603,S607
            return
        except OSError:  # pragma: no cover - 탐색기 없음
            pass
    open_target(str(target if target.is_dir() else target.parent))


# ── 공유 APK 를 폰 리모콘에서 바로 받기 (v1.6.11) ────────────────
#
#   [📦 APK 파일 만들기] 가 성공하면 **런처가 직접 만든 .apk 의 경로만** 상태(config.json)에 적어 두고,
#   PIN 로그인한 폰 리모콘이 `GET /api/export-apk/download` 로 그 파일 하나를 그대로 내려받는다.
#   - 텔레그램(봇 토큰)·클라우드 없이 폰 브라우저에서 버튼 한 번으로 설치까지 간다.
#   - 요청에서 온 문자열은 '몇 번째 항목(번호)' 또는 '파일명'일 뿐 **경로로 쓰지 않는다**
#     → ../../ 같은 경로 조작(path traversal)이 성립하지 않는다.
#   - 상태에 적힌 경로라도 지금 파일이 없으면 내보내지 않고 404 로 알린다 (지운 파일·엉뚱한 파일 금지).
# ──────────────────────────────────────────────────────────────

APK_MIME_TYPE = "application/vnd.android.package-archive"
EXPORT_APK_ROUTE = "/api/export-apk"  # 목록(JSON)
EXPORT_APK_DOWNLOAD_ROUTE = "/api/export-apk/download"  # 실제 파일 스트리밍
EXPORT_APK_LAST_KEY = "last_export_apk"
EXPORT_APK_HISTORY_KEY = "export_apk_history"
EXPORT_APK_HISTORY_LIMIT = 10
EXPORT_APK_CHUNK = 256 * 1024  # 스트리밍 조각 크기 (메모리에 통째로 올리지 않는다)


def apk_size_text(size: object) -> str:
    """파일 크기를 폰 화면용 짧은 글로 (`12.3MB` · `840KB`)."""
    try:
        value = max(0.0, float(size))
    except (TypeError, ValueError):
        return "?"
    if value >= 1024 * 1024:
        return f"{value / (1024 * 1024):.1f}MB"
    return f"{value / 1024:.0f}KB"


def export_apk_record(path: object, project: object = "", when: Optional[float] = None) -> dict[str, object]:
    """`.apk` 하나를 상태에 남길 모양(경로·파일명·크기·시각·프로젝트명)으로 만든다."""
    target = Path(str(path or "")).expanduser()
    try:
        size = int(target.stat().st_size)
    except OSError:
        size = 0
    moment = float(time.time() if when is None else when)
    return {
        "path": str(target),
        "name": target.name,
        "size": size,
        "created_at": round(moment, 3),
        "created_text": time.strftime("%Y-%m-%d %H:%M", time.localtime(moment)),
        "project": str(project or "").strip(),
    }


def _apk_path_key(path: object) -> str:
    """같은 파일인지 비교할 열쇠 (윈도우 대소문자·상대경로 차이를 없엔다)."""
    return os.path.normcase(os.path.abspath(str(path or "")))


def record_exported_apk(
    config: dict[str, object],
    path: object,
    project: object = "",
    when: Optional[float] = None,
    limit: int = EXPORT_APK_HISTORY_LIMIT,
) -> dict[str, object]:
    """방금 만든 공유 APK 를 런처 상태에 적는다 (가장 최근 + 최근 목록).

    이 함수가 적은 경로만 폰으로 내려받을 수 있다 — 상태가 허용 목록의 역할을 한다.

    v1.6.14 — 같은 앱의 예전 기록은 함께 지운다. 예전 APK 파일은 새 APK 를 저장할 때
    이미 지워지므로(prune_older_apks), 목록에 남겨 두면 폰 화면에 '파일이 지워졌습니다'
    항목만 늘어난다. 그래서 **앱(파일 이름의 앱이름)마다 최신 1개**만 남긴다.
    """
    record = export_apk_record(path, project, when)
    if not str(record["name"]).lower().endswith(".apk"):
        raise LauncherError(f"공유 APK 가 아닙니다(.apk 아님): {record['name'] or path}")
    config[EXPORT_APK_LAST_KEY] = dict(record)
    existing = config.get(EXPORT_APK_HISTORY_KEY)
    items = [dict(item) for item in existing if isinstance(item, dict)] if isinstance(existing, list) else []
    key = _apk_path_key(record["path"])
    app_key = os.path.normcase(apk_export_base(record["name"]))
    items = [item for item in items if _apk_path_key(item.get("path")) != key]
    # 같은 앱의 예전 기록은 지운다 (v1.6.14 — 앱당 최신 1개만)
    items = [item for item in items if os.path.normcase(apk_export_base(item.get("name") or item.get("path"))) != app_key]
    items.insert(0, dict(record))
    config[EXPORT_APK_HISTORY_KEY] = items[: max(1, int(limit))]
    return dict(record)


def exported_apk_records(config: Mapping[str, object]) -> list[dict[str, object]]:
    """상태에 적힌 공유 APK 목록 (최근 것이 먼저) — 지금 파일이 있는지도 함께 표시.

    v1.6.14 — 예전 버전 상태(config.json)에 같은 앱의 기록이 여러 개 쌓여 있어도
    **앱마다 최근 것 1개**만 돌려준다 (폰 리모콘 목록이 지저분해지지 않게).
    """
    candidates: list[object] = []
    last = config.get(EXPORT_APK_LAST_KEY)
    if isinstance(last, Mapping):
        candidates.append(last)
    history = config.get(EXPORT_APK_HISTORY_KEY)
    if isinstance(history, list):
        candidates.extend(history)
    records: list[dict[str, object]] = []
    seen: set[str] = set()
    seen_apps: set[str] = set()
    for item in candidates:
        if not isinstance(item, Mapping):
            continue
        raw_path = str(item.get("path") or "").strip()
        name = str(item.get("name") or "").strip() or Path(raw_path).name
        if not raw_path or not name.lower().endswith(".apk"):
            continue
        key = _apk_path_key(raw_path)
        if key in seen:
            continue
        seen.add(key)
        app_key = os.path.normcase(apk_export_base(name))
        if app_key in seen_apps:
            continue  # 같은 앱의 예전 APK — 앱당 최신 1개만 보여 준다 (v1.6.14)
        seen_apps.add(app_key)
        target = Path(raw_path).expanduser()
        try:
            exists = target.is_file()
        except OSError:  # pragma: no cover - 방어용
            exists = False
        try:
            size = int(target.stat().st_size) if exists else int(item.get("size") or 0)
        except (OSError, TypeError, ValueError):
            size = 0
        try:
            moment = float(item.get("created_at") or 0.0)
        except (TypeError, ValueError):
            moment = 0.0
        created_text = str(item.get("created_text") or "")
        if not created_text and moment > 0:
            created_text = time.strftime("%Y-%m-%d %H:%M", time.localtime(moment))
        records.append(
            {
                "path": str(target),
                "name": name,
                "size": size,
                "size_text": apk_size_text(size),
                "created_at": moment,
                "created_text": created_text,
                "project": str(item.get("project") or "").strip(),
                "exists": exists,
            }
        )
    return records


def pick_exported_apk(records: Sequence[Mapping[str, object]], selector: object = "") -> Optional[Path]:
    """고른 항목의 `.apk` 경로 — **기록에 있는 파일만** 돌려준다 (없으면 None).

    selector 는 번호(index, 0=가장 최근) 또는 파일명이다. 경로 문자열은 받지 않는다.
    """
    text = str(selector or "").strip()
    chosen: Optional[Mapping[str, object]] = None
    if text.isdigit():
        index = int(text)
        if 0 <= index < len(records):
            chosen = records[index]
    elif text:
        lowered = text.lower()
        for item in records:
            name = str(item.get("name") or "")
            if name.lower() == lowered or Path(str(item.get("path") or "")).name.lower() == lowered:
                chosen = item
                break
    else:
        for item in records:
            if item.get("exists"):
                chosen = item
                break
    if chosen is None or not chosen.get("exists"):
        return None
    target = Path(str(chosen.get("path") or ""))
    if not target.name.lower().endswith(".apk"):
        return None
    try:
        if not target.is_file():  # is_file 은 심볼릭 링크를 따라가 실제 파일일 때만 True
            return None
    except OSError:  # pragma: no cover - 방어용
        return None
    return target


def public_apk_record(record: Mapping[str, object], index: int = 0) -> dict[str, object]:
    """폰 화면으로 보낼 모양 — PC 의 전체 경로는 빼고 내려받기 주소만 준다."""
    return {
        "index": int(index),
        "name": str(record.get("name") or ""),
        "size": int(record.get("size") or 0),
        "size_text": str(record.get("size_text") or apk_size_text(record.get("size"))),
        "created_text": str(record.get("created_text") or ""),
        "project": str(record.get("project") or ""),
        "exists": bool(record.get("exists")),
        "download": f"/api/export-apk/download?index={int(index)}",
    }


def content_disposition(filename: object, fallback: str = "app.apk") -> str:
    """`attachment; filename="…"; filename*=UTF-8''%ED…` — 한글 파일명도 폰에서 그대로 보이게."""
    name = str(filename or "").replace("\\", "_").replace("/", "_").replace('"', "_").strip()
    if not name:
        name = fallback
    ascii_name = re.sub(r"[^0-9A-Za-z._-]+", "_", name).strip("_") or fallback
    if not ascii_name.lower().endswith(".apk"):
        ascii_name += ".apk"
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name, safe='')}"


def telegram_configured(token: object = "", chat_id: object = "") -> bool:
    """텔레그램으로 보낼 준비가 됐는지 (토큰·채팅ID 둘 다 있어야 한다)."""
    return bool(str(token or "").strip() and str(chat_id or "").strip())


# ── 텔레그램 Chat ID 자동 찾기 · 외부 설정 파일 (v1.6.10) ────────
#
#   BotFather 가 준 **봇 토큰만** 넣으면, 런처가 getUpdates 로 그 봇과
#   대화한 방(내 텔레그램)의 chat_id 를 스스로 찾아 저장합니다.
#   일반 사용자는 자기 chat_id 숫자를 모르므로 [📦 APK 파일 만들기] 만
#   누르면 텔레그램으로 APK 가 오게 하려는 것입니다.
#
#   설정은 **두 곳**에 같은 JSON 키로 둔다 (외부 .bat 이 바로 쓸 수 있게 고정 경로):
#     (우선) %USERPROFILE%\.pickle-launcher\telegram.json
#              (그 밖의 OS: ~/.pickle-launcher/telegram.json,
#               환경변수 PICKLE_LAUNCHER_TELEGRAM 로 경로 변경)
#     (기존) %APPDATA%\PickleLauncher\config.json   ← 예전부터 쓰던 키 그대로
#   두 파일의 키 이름은 같다: "telegram_bot_token", "telegram_chat_id"
#   ("bot_token"/"token", "chat_id" 도 읽어 준다. 값이 있는 파일이 이긴다.)
#
#   토큰은 코드·깃허브·로그·화면 캡처에 남기지 않는다 (공개 저장소!).
# ──────────────────────────────────────────────────────────

TELEGRAM_SETTINGS_FILENAME = "telegram.json"
TELEGRAM_UPDATES_LIMIT = 100  # getUpdates 한 번에 받을 최대 개수
TELEGRAM_LOOKUP_TIMEOUT = 20.0  # chat_id 찾기 요청 제한 시간 (초)
TELEGRAM_START_HINT = "텔레그램에서 봇에게 /start 를 한 번 보낸 뒤 다시 시도해 주세요."
TELEGRAM_CHAT_MESSAGE_KEYS = (
    "message",
    "edited_message",
    "business_message",
    "channel_post",
    "edited_channel_post",
    "my_chat_member",
    "chat_member",
    "my_chat_join_request",
)


@dataclass(frozen=True)
class TelegramChatLookup:
    """getUpdates 로 찾은 대화방 (또는 못 찾은 이유)."""

    chat_id: str = ""
    title: str = ""  # 사람 이름·그룹 이름 (있을 때만)
    kind: str = ""  # private · group · supergroup · channel
    error: str = ""  # 사람에게 그대로 보여 줄 안내문
    token_ok: bool = True  # False = 텔레그램이 토큰을 거부했다(저장하지 않음)

    @property
    def ok(self) -> bool:
        return bool(str(self.chat_id or "").strip())

    @property
    def label(self) -> str:
        """'권기남 (개인 대화)' 처럼 사람이 읽을 이름."""
        kinds = {"private": "개인 대화", "group": "그룹", "supergroup": "그룹", "channel": "채널"}
        name = str(self.title or "").strip() or str(self.chat_id or "").strip()
        kind = kinds.get(str(self.kind or ""), "")
        return f"{name} ({kind})" if kind else name

    def message(self) -> str:
        """사용자에게 보여 줄 한 줄."""
        if not self.ok:
            return str(self.error or "텔레그램 대화방을 찾지 못했습니다.")
        return f"텔레그램 대화방을 찾았습니다: {self.label} · chat_id {self.chat_id}"


def telegram_settings_path() -> Path:
    """텔레그램 설정의 **고정 경로** — 외부 .bat 파일이 토큰을 바로 써넣을 수 있다.

    윈도우: `%USERPROFILE%\\.pickle-launcher\\telegram.json`
    (환경변수 `PICKLE_LAUNCHER_TELEGRAM` 로 경로를 바꿀 수 있다 — 테스트·이식용)
    """
    override = str(os.environ.get("PICKLE_LAUNCHER_TELEGRAM") or "").strip()
    if override:
        return Path(override).expanduser()
    return tunnel_home_dir() / TELEGRAM_SETTINGS_FILENAME


def telegram_settings_paths(config_path: Optional[Path | str] = None) -> list[Path]:
    """읽어 볼 텔레그램 설정 파일 — 앞에 있는 파일의 값이 이긴다."""
    paths = [telegram_settings_path()]
    try:
        folder = Path(config_path).parent if config_path is not None else config_dir()
    except (OSError, ValueError):  # pragma: no cover - 방어용
        folder = None
    if folder is not None and (folder / TELEGRAM_SETTINGS_FILENAME) not in paths:
        paths.append(folder / TELEGRAM_SETTINGS_FILENAME)
    return paths


def mask_secret(value: object, *, keep: int = 6) -> str:
    """토큰을 화면·폰에 보여 줄 때 가림 (`123456…`) — 비밀 부분은 끝까지 가린다."""
    text = str(value or "").strip()
    if not text:
        return ""
    if len(text) <= keep:
        return "•" * len(text)
    return f"{text[:keep]}…"


def _first_text(*values: object) -> str:
    """값들 중 처음으로 비어 있지 않은 것 → 문자열 (chat_id 숫자도 받는다)."""
    for value in values:
        if isinstance(value, bool):
            continue
        if isinstance(value, (str, int)):
            text = str(value).strip()
            if text:
                return text
    return ""


def read_telegram_settings_file(path: Path | str) -> dict[str, str]:
    """telegram.json 한 파일 → {'token': ..., 'chat_id': ...} (없거나 깨졌으면 빈 값).

    받아들이는 형태 (외부 .bat 이 어떤 모양으로 써도 읽도록):
        {"telegram_bot_token": "123:ABC", "telegram_chat_id": "987654321"}
        {"bot_token": "123:ABC", "chat_id": 987654321}
        {"telegram": {"token": "123:ABC", "chat_id": "987654321"}}
    """
    try:
        raw = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return {}
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {}
    if not isinstance(data, Mapping):
        return {}
    sections: list[Mapping] = [data]
    for key in ("telegram", "Telegram", "TELEGRAM"):
        nested = data.get(key)
        if isinstance(nested, Mapping):
            sections.append(nested)
    token = _first_text(
        *(section.get(name) for section in sections for name in ("telegram_bot_token", "bot_token", "token"))
    )
    chat = _first_text(
        *(section.get(name) for section in sections for name in ("telegram_chat_id", "chat_id", "chatId"))
    )
    result: dict[str, str] = {}
    if token:
        result["token"] = token
    if chat:
        result["chat_id"] = chat
    return result


def effective_telegram_settings(
    config: Mapping[str, object], *, config_path: Optional[Path | str] = None
) -> tuple[str, str]:
    """지금 쓸 봇 토큰·chat_id — telegram.json(고정 경로) 이 config.json 보다 세다."""
    token = str(config.get("telegram_bot_token") or "").strip()
    chat = str(config.get("telegram_chat_id") or "").strip()
    file_token = ""
    file_chat = ""
    for path in telegram_settings_paths(config_path):
        data = read_telegram_settings_file(path)
        file_token = file_token or data.get("token", "")
        file_chat = file_chat or data.get("chat_id", "")
        if file_token and file_chat:
            break
    return (file_token or token, file_chat or chat)


def save_telegram_settings(
    config: Mapping[str, object],
    *,
    config_path: Optional[Path | str] = None,
    target: Optional[Path | str] = None,
    token: Optional[str] = None,
    chat_id: Optional[str] = None,
) -> Path:
    """토큰·chat_id 를 telegram.json 에 쓴다 (외부 .bat 과 같은 파일·같은 키, v1.6.10).

    config.json 은 부르는 쪽이 저장한다(GUI 는 `_save_state`). 이 파일은 토큰만 담은
    작은 파일이라 .bat 이 바로 덮어쓸 수 있고, 토큰은 깃허브·로그에 남지 않는다.
    """
    token_value = str(token if token is not None else config.get("telegram_bot_token") or "").strip()
    chat_value = str(chat_id if chat_id is not None else config.get("telegram_chat_id") or "").strip()
    path = Path(target) if target is not None else telegram_settings_path()
    payload = {
        "telegram_bot_token": token_value,
        "telegram_chat_id": chat_value,
        "_comment": (
            "pickle-launcher 텔레그램 설정 — 이 파일은 이 PC 에만 두세요. "
            "chat_id 를 비워 두면 런처가 getUpdates 로 직접 찾아 채웁니다."
        ),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    _restrict_file(path)
    return path


def _telegram_chat_fields(value: object) -> tuple[str, str, str]:
    """업데이트 안의 대화 정보 → (chat_id, 이름, 종류). 없으면 빈 값."""
    if not isinstance(value, Mapping):
        return "", "", ""
    chat = value.get("chat")
    if not isinstance(chat, Mapping):
        chat = value  # my_chat_member 처럼 chat 정보가 바로 들어 있는 경우
    chat_id = _first_text(chat.get("id"))
    if not chat_id:
        return "", "", ""
    name = _first_text(chat.get("title"))
    if not name:
        parts = [str(part).strip() for part in (chat.get("first_name"), chat.get("last_name")) if str(part or "").strip()]
        name = " ".join(parts) or _first_text(chat.get("username"))
    return chat_id, name, _first_text(chat.get("type"))


def telegram_chat_from_updates(payload: object) -> TelegramChatLookup:
    """getUpdates 응답(JSON) → 가장 최근 대화방 (개인 대화를 우선, v1.6.10)."""
    if not isinstance(payload, Mapping):
        return TelegramChatLookup(error="텔레그램 응답을 이해하지 못했습니다. 잠시 뒤 다시 시도해 주세요.")
    if payload.get("ok") is False:
        detail = str(payload.get("description") or "").strip()
        head = "봇 토큰이 올바르지 않은 것 같습니다" if any(
            word in detail.lower() for word in ("unauthorized", "not found", "token")
        ) else "텔레그램이 요청을 거부했습니다"
        return TelegramChatLookup(
            error=head
            + (f" ({detail})" if detail else "")
            + " — @BotFather 에서 받은 토큰을 다시 확인해 주세요."
        )
    updates = payload.get("result")
    if not isinstance(updates, list) or not updates:
        return TelegramChatLookup(error="아직 봇과 대화한 기록이 없습니다. " + TELEGRAM_START_HINT)
    candidates: list[tuple[int, str, str, str]] = []
    for item in updates:
        if not isinstance(item, Mapping):
            continue
        try:
            order = int(item.get("update_id") or 0)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            order = 0
        chat_id, name, kind = "", "", ""
        for key in TELEGRAM_CHAT_MESSAGE_KEYS:
            if key in item:
                chat_id, name, kind = _telegram_chat_fields(item.get(key))
                break
        if not chat_id:
            callback = item.get("callback_query")
            if isinstance(callback, Mapping):
                chat_id, name, kind = _telegram_chat_fields(callback.get("message"))
        if chat_id:
            candidates.append((order, chat_id, name, kind))
    if not candidates:
        return TelegramChatLookup(
            error="봇과 대화한 방을 찾지 못했습니다. " + TELEGRAM_START_HINT
        )
    candidates.sort(key=lambda item: item[0], reverse=True)
    chosen = next((item for item in candidates if item[3] == "private"), candidates[0])
    return TelegramChatLookup(chat_id=chosen[1], title=chosen[2], kind=chosen[3])


def telegram_get_updates_url(token: object, *, base_url: str = TELEGRAM_API_BASE, limit: int = TELEGRAM_UPDATES_LIMIT) -> str:
    """getUpdates 주소 — 토큰이 들어 있으니 로그·화면에 절대 찍지 않는다."""
    query = urlencode(
        {
            "offset": str(-abs(int(limit))),  # 마지막 N개 (최근 대화부터 본다)
            "limit": str(int(limit)),
            "timeout": "0",
            "allowed_updates": json.dumps(list(TELEGRAM_CHAT_MESSAGE_KEYS) + ["callback_query"]),
        }
    )
    return f"{str(base_url).rstrip('/')}/bot{str(token or '').strip()}/getUpdates?{query}"


def telegram_detect_chat_id(
    token: object,
    *,
    base_url: str = TELEGRAM_API_BASE,
    limit: int = TELEGRAM_UPDATES_LIMIT,
    timeout: float = TELEGRAM_LOOKUP_TIMEOUT,
) -> TelegramChatLookup:
    """봇 토큰만으로 `getUpdates` 를 조회해 **내 대화방 chat_id** 를 찾는다 (v1.6.10).

    · 봇에게 /start 를 보낸 적이 있으면 `message.chat.id` 로 찾는다.
    · 그룹에 봇을 넣은 경우는 `my_chat_member.chat.id` 로도 찾는다.
    · 아직 대화가 없으면 "텔레그램에서 봇에게 /start 를 …" 안내를 돌려준다.
    토큰·주소는 어떤 경우에도 오류 문구에 넣지 않는다.
    """
    bot = str(token or "").strip()
    if not bot:
        return TelegramChatLookup(error="텔레그램 봇 토큰을 먼저 넣어 주세요.")
    request = urllib.request.Request(
        telegram_get_updates_url(bot, base_url=base_url, limit=limit),
        headers={"User-Agent": f"PickleLauncher/{APP_VERSION}", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - https 텔레그램 API
            payload = json.loads(response.read().decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            return TelegramChatLookup(
                error="봇 토큰이 올바르지 않습니다 (HTTP 401). @BotFather 에서 받은 토큰을 다시 확인해 주세요.",
                token_ok=False,
            )
        if exc.code == 409:
            return TelegramChatLookup(
                error="같은 봇을 다른 프로그램이 쓰고 있습니다 (HTTP 409). 그 프로그램을 잠시 끄고 다시 시도해 주세요."
            )
        detail = ""
        try:
            detail = str(json.loads(exc.read().decode("utf-8", "replace")).get("description") or "")
        except Exception:  # pragma: no cover - 방어용
            detail = ""
        return TelegramChatLookup(
            error=f"텔레그램이 요청을 거부했습니다 (HTTP {exc.code})" + (f": {detail}" if detail else "") + "."
        )
    except (urllib.error.URLError, OSError) as exc:
        return TelegramChatLookup(error=f"텔레그램에 연결하지 못했습니다: {exc}")
    except (ValueError, TypeError):  # pragma: no cover - 깨진 응답
        return TelegramChatLookup(error="텔레그램 응답을 이해하지 못했습니다. 잠시 뒤 다시 시도해 주세요.")
    return telegram_chat_from_updates(payload)


def resolve_telegram_chat_id(
    config: dict[str, object],
    *,
    config_path: Optional[Path | str] = None,
    detect: Optional[Callable[[str], TelegramChatLookup]] = None,
) -> TelegramChatLookup:
    """토큰만 있고 chat_id 가 비어 있으면 getUpdates 로 찾아 **설정 파일에 저장**한다.

    이미 chat_id 가 있으면 조회하지 않고 그대로 쓴다. 실패하면 error 를 담아 돌려주고,
    부르는 쪽이 로그에 그 안내(예: "/start 를 보내 주세요")를 그대로 남긴다.
    """
    token, chat = effective_telegram_settings(config, config_path=config_path)
    if chat:
        return TelegramChatLookup(chat_id=chat, title=str(config.get("telegram_chat_name") or ""))
    if not token:
        return TelegramChatLookup(error="텔레그램 봇 토큰을 먼저 넣어 주세요.")
    found = (detect or telegram_detect_chat_id)(token)
    if not found.ok:
        return found
    config["telegram_bot_token"] = token
    config["telegram_chat_id"] = found.chat_id
    try:
        save_telegram_settings(config, config_path=config_path)
    except OSError:  # pragma: no cover - 디스크 오류 — 이번 전송은 찾은 값으로 한다
        pass
    return found


def telegram_summary_lines(
    path: Optional[Path | str] = None,
    *,
    config_path: Optional[Path | str] = None,
) -> list[str]:
    """--self-test·--telegram-info 에서 보여 줄 텔레그램 설정 요약 (토큰 값은 가림)."""
    target = Path(path) if path is not None else telegram_settings_path()
    config = load_config(config_path) if config_path is not None else load_config()
    token, chat = effective_telegram_settings(config, config_path=config_path)
    lines = [f"텔레그램      : {target}"]
    lines.append(
        "   봇 토큰    : " + (f"있음 ({mask_secret(token)})" if token else "없음")
    )
    lines.append("   chat_id    : " + (chat if chat else "비어 있음 (APK 를 보낼 때 자동으로 찾습니다)"))
    lines.append(
        "   APK 자동전송: "
        + ("켜짐" if bool(config.get("apk_export_telegram", True)) and bool(token) else "꺼짐")
    )
    return lines


def _multipart_body(fields: Mapping[str, str], file_field: str, file_path: Path) -> tuple[bytes, str]:
    """Bot API sendDocument 용 multipart/form-data 본문을 만든다 (표준 라이브러리만)."""
    boundary = "----PickleApk" + secrets.token_hex(12)
    chunks: list[bytes] = []
    for key, value in fields.items():
        chunks.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n".encode("utf-8"))
    safe_name = re.sub(r'[\r\n"\\]', "_", file_path.name) or "app.apk"
    chunks.append(
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{file_field}"; filename="{safe_name}"\r\n'
            "Content-Type: application/vnd.android.package-archive\r\n\r\n"
        ).encode("utf-8")
    )
    chunks.append(file_path.read_bytes())
    chunks.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def telegram_send_document(
    token: object,
    chat_id: object,
    file_path: Path | str,
    caption: str = "",
    *,
    base_url: str = TELEGRAM_API_BASE,
    max_bytes: int = TELEGRAM_MAX_DOCUMENT_BYTES,
    timeout: float = 180.0,
) -> tuple[bool, str]:
    """만든 APK 를 텔레그램 봇 API(sendDocument)로 보낸다 (50MB 제한)."""
    bot = str(token or "").strip()
    chat = str(chat_id or "").strip()
    if not bot or not chat:
        return False, "텔레그램 봇 토큰과 채팅 ID 를 먼저 넣어 주세요."
    path = Path(file_path)
    if not path.is_file():
        return False, f"보낼 파일이 없습니다: {path}"
    size = path.stat().st_size
    if size > int(max_bytes):
        return False, (
            f"파일이 {size / (1024 * 1024):.1f}MB 라 텔레그램 봇 한도({int(max_bytes) // (1024 * 1024)}MB)를 넘습니다. "
            f"APK 는 내보낸 폴더에 그대로 있으니 직접 전송해 주세요: {path}"
        )
    fields = {"chat_id": chat}
    if caption:
        fields["caption"] = caption[:1000]
    body, content_type = _multipart_body(fields, "document", path)
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/bot{bot}/sendDocument",
        data=body,
        method="POST",
        headers={"Content-Type": content_type, "Content-Length": str(len(body))},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = str(json.loads(exc.read().decode("utf-8", "replace")).get("description") or "")
        except Exception:  # pragma: no cover - 방어용
            detail = ""
        return False, f"텔레그램이 거부했습니다 (HTTP {exc.code})" + (f": {detail}" if detail else "") + " — 봇 토큰·채팅 ID 를 확인해 주세요."
    except (urllib.error.URLError, OSError) as exc:
        return False, f"텔레그램에 연결하지 못했습니다: {exc}"
    if payload.get("ok"):
        return True, f"✔ 텔레그램으로 APK 전송 완료! ({size / (1024 * 1024):.1f}MB)"
    return False, "텔레그램 전송 실패: " + str(payload.get("description") or payload)



def resolve_step_args(args: Sequence[str], cwd: Path | str) -> list[str]:
    """인자 목록의 `{apk}` 를 실제 APK 경로로 바꾼다."""
    if not any(str(arg) == APK_PLACEHOLDER for arg in args):
        return [str(arg) for arg in args]
    target = str(apk_path(cwd)) if str(cwd or "") else APK_PLACEHOLDER
    return [target if str(arg) == APK_PLACEHOLDER else str(arg) for arg in args]


def sparse_path_for(slug: str) -> str:
    """큰 저장소에서 부분만 받을 때 쓸 폴더 (프로젝트 폴더가 저장소 루트면 빈 값)."""
    spec = next((s for s in REPOS if s.slug == slug), None)
    return spec.project_dir if spec else ""


# 저장소가 너무 커서 통째로 받지 못할 때(프록시·서버 제한) 다시 시도할 신호
RECOVER_PATTERN = r"HTTP 413|RPC failed|early EOF|expected 'packfile'|index-pack failed|unexpected disconnect"


def build_sync_steps(slug: str, work_dir: Path | str) -> list[Step]:
    """저장소를 처음 받거나(git clone) 이미 있으면 **그 폴더 안에서** 최신으로 맞춘다.

    사용자가 고른 폴더에 이미 프로젝트가 있으면 옆에 '-fresh'·날짜가 붙은 새 폴더를
    만들지 않는다. Git 저장소면 fetch→checkout→reset --hard, Git 이 아니면 그 자리에서
    git init→fetch→checkout 으로 덮어쓴다.
    """
    dest = repo_dir(work_dir, slug)
    branch = sync_branch(slug)
    origin_url = clone_url(slug)

    if is_git_repo(dest):
        steps: list[Step] = []
        remote = git_origin_url(dest)
        if not same_repo_url(remote, slug):
            # 다른 저장소를 가리키던 폴더면 이 프로젝트 주소로 바로잡는다.
            if remote:
                steps.append(
                    Step(
                        kind="cmd",
                        title="GitHub 주소 바로잡기 (git remote set-url)",
                        args=["git", "-C", str(dest), "remote", "set-url", "origin", origin_url],
                    )
                )
            else:
                steps.append(
                    Step(
                        kind="cmd",
                        title="GitHub 주소 연결 (git remote add)",
                        args=["git", "-C", str(dest), "remote", "add", "origin", origin_url],
                        allow_failure=True,
                    )
                )
                steps.append(
                    Step(
                        kind="cmd",
                        title="GitHub 주소 확인 (git remote set-url)",
                        args=["git", "-C", str(dest), "remote", "set-url", "origin", origin_url],
                    )
                )
        steps.extend(
            [
                Step(
                    kind="cmd",
                    title="최신 정보 받기 (git fetch origin)",
                    args=["git", "-C", str(dest), "fetch", "origin", "--prune"],
                    hint="인터넷 연결을 확인해 주세요. 비공개 저장소라면 GitHub 로그인이 필요할 수 있습니다.",
                ),
                Step(
                    kind="cmd",
                    title=f"'{branch}' 브랜치로 맞추기 (git checkout)",
                    args=["git", "-C", str(dest), "checkout", "-f", "-B", branch, f"origin/{branch}"],
                    hint=f"GitHub 에 '{branch}' 브랜치가 있는지 확인해 주세요.",
                ),
                Step(
                    kind="cmd",
                    title=f"이 폴더를 GitHub 최신 내용으로 덮어쓰기 (git reset --hard origin/{branch})",
                    args=["git", "-C", str(dest), "reset", "--hard", f"origin/{branch}"],
                    hint=(
                        "이 폴더에서 PC로 직접 고친(저장한) 내용은 사라지고 GitHub 내용으로 바뀝니다. "
                        "계속 쓸 파일이면 복사해 둔 뒤 실행해 주세요."
                    ),
                ),
            ]
        )
        return steps

    if dest.exists():
        # Git 이 아니거나 엉킨 폴더라도 **그 폴더 안에서** 정리한다 (새 폴더를 만들지 않는다).
        return [
            Step(
                kind="cmd",
                title=f"이 폴더를 Git 저장소로 준비 (git init) · {dest}",
                args=["git", "init", str(dest)],
                hint="이미 있던 파일은 지우지 않습니다. GitHub 에도 있는 파일만 최신 내용으로 바뀝니다.",
            ),
            Step(
                kind="cmd",
                title="GitHub 주소 연결 (git remote add)",
                args=["git", "-C", str(dest), "remote", "add", "origin", origin_url],
                allow_failure=True,
            ),
            Step(
                kind="cmd",
                title="GitHub 주소 확인 (git remote set-url)",
                args=["git", "-C", str(dest), "remote", "set-url", "origin", origin_url],
            ),
            Step(
                kind="cmd",
                title="최신 코드 받기 (git fetch --depth 1)",
                args=["git", "-C", str(dest), "fetch", "--depth", "1", "origin", branch],
                hint="인터넷 연결을 확인해 주세요. 비공개 저장소라면 GitHub 로그인이 필요할 수 있습니다.",
            ),
            Step(
                kind="cmd",
                title=f"이 폴더를 GitHub 최신 내용으로 덮어쓰기 ({branch} 브랜치)",
                args=["git", "-C", str(dest), "checkout", "-f", "-B", branch, "FETCH_HEAD"],
                hint=(
                    "GitHub 에도 있는 파일은 최신 내용으로 바뀝니다. "
                    "GitHub 에 없는 내 파일은 그대로 남습니다."
                ),
            ),
        ]

    fallback: list[Step] = []
    sparse = sparse_path_for(slug)
    if sparse:
        fallback = [
            Step(
                kind="cmd",
                title="필요한 폴더만 받기 (sparse clone)",
                args=["git", "clone", "--depth", "1", "--filter=blob:none", "--sparse", clone_url(slug), str(dest)],
                hint=("Git 2.25 이상이 필요합니다. 오래된 Git 이라면 새 버전으로 업데이트해 주세요."),
            ),
            Step(
                kind="cmd",
                title=f"필요한 폴더만 꺼내기 (sparse-checkout: {sparse})",
                args=["git", "-C", str(dest), "sparse-checkout", "set", sparse],
            ),
            Step(
                kind="note",
                note=(
                    f"저장소가 커서 '{sparse}' 폴더만 받았습니다. "
                    "나머지 소스는 GitHub 웹에서 볼 수 있습니다."
                ),
            ),
        ]

    return [
        Step(
            kind="cmd",
            title=f"저장소 내려받기 (git clone) · {slug}",
            args=["git", "clone", "--depth", "1", clone_url(slug), str(dest)],
            hint=(
                "인터넷 연결을 확인해 주세요. 비공개 저장소라면 GitHub 로그인 창이 뜰 수 있습니다. "
                "(로그인 창이 뜨지 않고 실패하면 GitHub 토큰이 필요합니다)"
            ),
            fallback=fallback,
            recover_if=RECOVER_PATTERN,
        )
    ]


def build_android_steps(spec: RepoSpec, work_dir: Path | str, device: Optional[str] = None) -> list[Step]:
    """[🔌 USB 폰 설치] — 받기 → Flutter 폴더 찾기 → APK 빌드 → adb 설치.

    v1.6.3: `mobile_app/` 처럼 한 단계 아래에 Flutter 앱이 있는 저장소와
    '직접 입력 · 다른 GitHub 저장소'(저장소를 받은 뒤 폴더를 찾는다)를 지원한다.
    """
    if not can_try_android(spec):
        raise LauncherError(
            f"'{spec.label}' 은(는) 안드로이드 앱이 아니라 웹앱입니다.\n"
            "[PC 웹으로 바로 실행]을 사용해 주세요."
        )

    dynamic = not spec.supports_android  # 직접 입력한 저장소 — 받은 뒤에 폴더가 정해진다
    found = flutter_project_in_repo(work_dir, spec.slug)
    if found is None and repo_dir(work_dir, spec.slug).is_dir():
        # 이미 받아 둔 폴더인데 Flutter 앱이 없다 → git 을 만지기 전에 안내만 한다
        raise LauncherError(FLUTTER_NOT_FOUND_MESSAGE.format(slug=spec.slug))
    # 이미 받아 둔 저장소면 실제 Flutter 폴더를 확인해 쓴다 (mobile_app 자동 감지)
    project = found or project_path(spec, work_dir)

    cwd = "" if dynamic else str(project)
    cwd_from_repo = spec.slug if dynamic else ""
    apk = APK_PLACEHOLDER if dynamic else str(apk_path(project))

    steps = build_sync_steps(spec.slug, work_dir)
    if dynamic:
        steps.append(
            Step(
                kind="note",
                title="Flutter 앱 폴더 찾기",
                note=(
                    "받은 저장소 안에서 pubspec.yaml + android/ 가 있는 폴더를 찾아 "
                    "그 폴더에서 APK 를 만듭니다 (예: mobile_app/)."
                ),
            )
        )
    steps.extend(
        [
            Step(
                kind="note",
                title="빌드 준비",
                note="Flutter 빌드는 처음 한 번 5~10분 걸립니다. 창을 닫지 말고 기다려 주세요.",
            ),
            Step(
                kind="cmd",
                title="빌드 캐시 정리 (flutter clean)",
                args=["flutter", "clean"],
                cwd=cwd,
                cwd_from_repo=cwd_from_repo,
                allow_failure=True,
            ),
            Step(
                kind="cmd",
                title="패키지 받기 (flutter pub get)",
                args=["flutter", "pub", "get"],
                cwd=cwd,
                cwd_from_repo=cwd_from_repo,
            ),
            Step(
                kind="cmd",
                title="APK 만들기 (flutter build apk --release)",
                args=["flutter", "build", "apk", "--release"],
                cwd=cwd,
                cwd_from_repo=cwd_from_repo,
                hint=(
                    "Android SDK·Java 가 필요합니다. 터미널에서 'flutter doctor' 를 실행해 "
                    "빨간 X 항목을 먼저 해결해 주세요."
                ),
            ),
        ]
    )
    steps.append(
        Step(
            kind="cmd",
            title="폰에 설치 (adb install -r)",
            args=["adb", *serial_args(device), "install", "-r", apk],
            require_file=apk,
            cwd=cwd,
            cwd_from_repo=cwd_from_repo,
            hint=(
                "폰이 USB로 연결돼 있고 'USB 디버깅'이 켜져 있어야 합니다. "
                "폰 화면에 뜨는 '허용'을 눌러 주세요."
            ),
        )
    )
    if spec.package_id:
        steps.append(
            Step(
                kind="cmd",
                title="설치한 앱 실행",
                args=["adb", *serial_args(device), "shell", "am", "start", "-n", f"{spec.package_id}/.MainActivity"],
                allow_failure=True,
            )
        )
    return steps


def build_backend_steps(
    spec: RepoSpec,
    work_dir: Path | str,
    *,
    expose: bool = True,
    folder: Optional[Path | str] = None,
    plan: Optional[BackendPlan] = None,
    open_docs: bool = False,
) -> list[Step]:
    """[🖥️ PC 서버 켜기] — 로컬 백엔드(FastAPI·uvicorn)를 창 없이 백그라운드로 켠다.

    v1.6.4: ai-novel-st 의 `backend/start_server.bat` 이 하던 일(가상환경 확인 →
    없으면 만들고 requirements 설치 → uvicorn 실행)을 그대로 하되,
    ① 별도 명령 창을 띄우지 않고 ② stdout/stderr 를 서버별 로그 탭으로 가져온다.
    """
    found = (Path(folder), plan) if folder is not None and plan is not None else backend_plan_for(spec, work_dir)
    if found is None:
        raise LauncherError(BACKEND_NOT_FOUND_MESSAGE.format(slug=spec.slug))
    backend_dir, backend = found

    venv = Path(backend_dir) / backend.venv
    py = venv_python(venv)
    # 윈도우는 .venv\\Scripts\\python.exe, 그 밖의 OS 는 .venv/bin/python — 실행 때 확인해 건넌다.
    venv_rel = os.path.relpath(py, str(backend_dir))
    requirements = Path(backend_dir) / backend.requirements
    port = int(backend.port or BACKEND_DEFAULT_PORT)
    host_flag = "0.0.0.0" if expose else "127.0.0.1"
    docs_url = backend.docs_url

    steps = build_sync_steps(spec.slug, work_dir)
    steps.extend(
        [
            Step(
                kind="note",
                title="백엔드 서버 준비",
                note=(
                    f"{spec.label} 백엔드를 {Path(backend_dir).name or '.'} 폴더에서 :{port} 로 켭니다. "
                    "명령 창이 따로 뜨지 않고, 서버 출력은 아래 [● " + server_tab_label(spec.label, port) + "] 탭에 찍힙니다."
                ),
            ),
            Step(
                kind="cmd",
                title=f"파이썬 가상환경 확인 (python -m venv {backend.venv})",
                args=[python_executable(), "-m", "venv", str(venv)],
                cwd=str(backend_dir),
                allow_failure=True,
                skip_if_file=venv_rel,
                hint=(
                    "파이썬 3.10+ 가 필요합니다. https://www.python.org/downloads/ 에서 설치하고 "
                    "'Add python.exe to PATH' 를 체크해 주세요."
                ),
            ),
            Step(
                kind="cmd",
                title=f"필요한 패키지 설치 ({backend.requirements})",
                args=[py, "-m", "pip", "install", "-r", backend.requirements],
                cwd=str(backend_dir),
                allow_failure=True,
                skip_if_file=venv_rel,
                hint=(
                    "인터넷 연결을 확인해 주세요. 이미 .venv 가 있으면 이 단계는 건넙니다 "
                    f"(패키지가 빠졌으면 직접: {Path(py).name} -m pip install -r {backend.requirements})."
                ),
            ),
            Step(
                kind="serve",
                title=f"백엔드 서버 실행 (uvicorn {backend.entry})",
                args=[py, "-m", "uvicorn", backend.entry, "--host", host_flag, "--port", str(port)],
                cwd=str(backend_dir),
                url_after=backend.base_url,
                open_url=docs_url if open_docs else "",
                open_server=open_docs,
                delay=12.0,
                server_name=spec.label,
                server_port=port,
                server_key=project_key(spec, work_dir),
                # 폰 접속(0.0.0.0 바인딩)일 때만 폰 주소·방화벽 안내를 한다 (v1.6.5)
                phone_hint=bool(expose),
                # v1.6.7 — 이미 그 포트에 서버가 있으면 재사용하고, USB 폰에는 adb reverse 를 건다
                reuse_if_running=True,
                adb_reverse=True,
                # v1.6.9 — 터널 토큰이 있으면 cloudflared 로 외부(https)에 함께 공개한다
                external_tunnel=True,
                hint=(
                    f"서버가 바로 종료되면 위 로그의 오류를 보세요. .venv 패키지가 빠졌으면 "
                    f"{Path(py).name} -m pip install -r {backend.requirements} 를 한 번 실행해 주세요."
                ),
            ),
            Step(
                kind="note",
                title="열어 보기",
                note=(
                    f"브라우저에서 {docs_url} 를 열면 API 문서가 보입니다. "
                    f"[🖥️ PC 서버 켜기]를 다시 누르면 이 서버만 새로 켜고 다른 서버는 그대로 둡니다."
                ),
            ),
        ]
    )
    return steps


def server_tab_label(name: str, port: Optional[int] = None) -> str:
    """로그 탭에 쓸 짧은 이름 — 'ai-novel-st :8000'."""
    base = str(name or "서버").strip()
    return f"{base} :{int(port)}" if port else base


def build_export_steps(
    spec: RepoSpec,
    work_dir: Path | str,
    *,
    export_dir: str = "",
    export_name: str = "",
    telegram: bool = False,
) -> list[Step]:
    """[📦 APK 파일 만들기] — USB 폰 없이 APK 를 만들어 폴더로 내보낸다 (v1.6.4).

    insight-now-app · ai-novel-st(mobile_app) 처럼 Flutter 앱이 있는 프로젝트에서
    git → clean → pub get → build apk --release 위에,
    바탕화면(또는 지정한 폴더)에 `{프로젝트명}_{YYYYMMDD_HHMM}.apk` 로 복사하는
    단계를 붙인다. adb 설치 단계는 넣지 않는다 (폰을 연결하지 않아도 된다).
    """
    if not can_try_android(spec):
        raise LauncherError(
            f"'{spec.label}' 은(는) 안드로이드 APK 를 만드는 프로젝트가 아닙니다.\n"
            "Flutter 앱(insight-now-app · ai-novel-st)에서만 [📦 APK 파일 만들기]를 쓸 수 있습니다."
        )
    folder = export_dir_from(export_dir)
    name = export_name or apk_export_name(spec.label, spec.slug)
    # v1.6.8 — 내보낼 폴더 안에는 소스를 받지 않는다 (원래 있던 프로젝트 폴더는 그대로 쓴다)
    build_dir, moved = export_build_dir(spec, work_dir, folder)

    found = flutter_project_in_repo(build_dir, spec.slug)
    if found is None and repo_dir(build_dir, spec.slug).is_dir() and not spec.supports_android:
        raise LauncherError(FLUTTER_NOT_FOUND_MESSAGE.format(slug=spec.slug))
    dynamic = not spec.supports_android
    project = found or project_path(spec, build_dir)
    cwd = "" if dynamic else str(project)
    cwd_from_repo = spec.slug if dynamic else ""
    apk = APK_PLACEHOLDER if dynamic else str(apk_path(project))
    repo_root = str(build_dir) if dynamic else ""
    repo_here = repo_dir(build_dir, spec.slug)

    steps = build_sync_steps(spec.slug, build_dir)
    if moved:
        steps.insert(
            0,
            Step(
                kind="note",
                title="빌드는 런처 작업 폴더에서",
                note=(
                    f"내보낼 폴더 '{folder}' 에는 APK 파일만 저장합니다.\n"
                    f"소스 받기·빌드는 런처 작업 폴더 '{repo_here}' 에서 합니다."
                ),
            ),
        )
    steps.extend(
        [
            Step(
                kind="note",
                title="APK 파일 만들기",
                note=(
                    "폰을 USB 로 연결하지 않아도 됩니다. 빌드가 끝나면 "
                    f"'{name}' 로 {folder} 에 저장하고 탐색기로 보여 줍니다. (첫 빌드는 5~10분)"
                ),
            ),
            Step(
                kind="cmd",
                title="빌드 캐시 정리 (flutter clean)",
                args=["flutter", "clean"],
                cwd=cwd,
                cwd_from_repo=cwd_from_repo,
                repo_root=repo_root,
                allow_failure=True,
            ),
            Step(
                kind="cmd",
                title="패키지 받기 (flutter pub get)",
                args=["flutter", "pub", "get"],
                cwd=cwd,
                cwd_from_repo=cwd_from_repo,
                repo_root=repo_root,
            ),
            Step(
                kind="cmd",
                title="APK 만들기 (flutter build apk --release)",
                args=["flutter", "build", "apk", "--release"],
                cwd=cwd,
                cwd_from_repo=cwd_from_repo,
                repo_root=repo_root,
                hint=(
                    "Android SDK·Java 가 필요합니다. 터미널에서 'flutter doctor' 를 실행해 "
                    "빨간 X 항목을 먼저 해결해 주세요."
                ),
            ),
            Step(
                kind="export",
                title=spec.label,
                args=[apk],
                cwd=cwd,
                cwd_from_repo=cwd_from_repo,
                repo_root=repo_root,
                export_dir=str(folder),
                export_name=name,
                telegram=bool(telegram),
            ),
        ]
    )
    return steps


def build_web_steps(
    spec: RepoSpec, work_dir: Path | str, expose: bool = False, action: str = "web"
) -> list[Step]:
    """PC에서 바로 실행 — 웹앱은 브라우저, 백엔드가 있는 저장소는 로컬 서버를 켠다.

    expose=True (모바일 리모콘·외부 접속 모드)이면 개발 서버를 0.0.0.0 에 바인딩해
    같은 Wi-Fi·Tailscale 로 연결한 폰에서도 열리게 한다.
    v1.6.4: `backend/main.py`·`start_server.bat` 가 있는 저장소(ai-novel-st 등)는
    [🖥️ PC 서버 켜기]로 로컬 백엔드를 바로 실행한다.
    """
    wants_backend = action == "backend" or (not spec.supports_web and spec.supports_backend)
    if wants_backend and spec.supports_backend:
        return build_backend_steps(spec, work_dir, expose=expose)
    if not spec.supports_web and spec.kind == "custom":
        # 받아 둔 저장소에 백엔드가 있으면 그것을 켜고, 아니면 이유를 알려 준다.
        if backend_in_repo(work_dir, spec.slug) is not None:
            return build_backend_steps(spec, work_dir, expose=expose)
        raise LauncherError(
            "직접 입력한 저장소는 [🔌 USB 폰 설치]와 [최신 코드만 받기]를 지원합니다.\n"
            "(Flutter 앱이면 폰 설치까지, backend/main.py 같은 서버가 있으면 PC 서버 켜기까지 됩니다)"
        )
    if not spec.supports_web:
        if backend_in_repo(work_dir, spec.slug) is not None:
            return build_backend_steps(spec, work_dir, expose=expose)
        raise LauncherError(
            f"'{spec.label}' 은(는) PC 웹(web/ 폴더)으로도, 로컬 백엔드 서버로도 실행할 수 없는 프로젝트입니다.\n"
            "[🔌 USB 폰 설치]를 사용해 주세요."
        )

    project = project_path(spec, work_dir)
    steps = build_sync_steps(spec.slug, work_dir)

    if spec.kind == "flutter":
        flutter_args = ["flutter", "run", "-d", "chrome", "--web-port", str(spec.web_port or 8080)]
        if expose:
            flutter_args += ["--web-hostname", "0.0.0.0"]
        steps.extend(
            [
                Step(
                    kind="note",
                    title="Flutter 웹 실행",
                    note=(
                        "크롬이 자동으로 열립니다. 처음 빌드는 1~2분 걸리고, "
                        "백엔드는 Render 무료 서버라 첫 접속에 40초쯤 걸릴 수 있습니다."
                    ),
                ),
                Step(kind="cmd", title="패키지 받기 (flutter pub get)", args=["flutter", "pub", "get"], cwd=str(project)),
                Step(
                    kind="serve",
                    title="크롬에서 실행 (flutter run -d chrome)" + (" · 폰에서도 열림" if expose else ""),
                    args=flutter_args,
                    cwd=str(project),
                    url_after=spec.web_url,
                    url_from_output=True,
                    delay=120.0,
                    server_name=spec.label,
                    server_port=spec.web_port or 8080,
                    server_key=project_key(spec, work_dir),
                    open_server=False,  # flutter run 이 크롬을 직접 열므로 또 열지 않는다
                    hint=(
                        "크롬이 설치돼 있지 않거나 기기 목록이 비어 있으면 터미널에서 "
                        "'flutter devices' 로 확인해 주세요. (엣지: flutter run -d edge)"
                    ),
                ),
            ]
        )
    elif spec.kind == "node":
        dev_args = [
            *list(spec.dev_command or ("npm", "run", "dev")),
            "--",
            "--port",
            str(spec.web_port or 5173),
        ]
        if expose:
            # Vite: --host 0.0.0.0 → Tailscale·LAN 주소로도 응답 (폰에서 열기)
            dev_args += ["--host", "0.0.0.0"]
        steps.extend(
            [
                Step(
                    kind="cmd",
                    title="패키지 설치 (npm install)",
                    args=["npm", "install"],
                    cwd=str(project),
                    hint="Node.js LTS(https://nodejs.org/ko)가 설치돼 있어야 합니다.",
                ),
                Step(
                    kind="serve",
                    title="개발 서버 실행 (npm run dev)" + (" · 폰에서도 열림" if expose else ""),
                    args=dev_args,
                    cwd=str(project),
                    url_after=spec.web_url,
                    url_from_output=True,
                    delay=30.0,
                    server_name=spec.label,
                    server_port=spec.web_port or 5173,
                    server_key=project_key(spec, work_dir),
                    hint=(
                        "개발 서버가 로그에 찍는 실제 주소(예: http://127.0.0.1:5173)를 그대로 엽니다. "
                        "이미 다른 프로젝트가 그 포트를 쓰고 있으면 다음 빈 포트로 뜨고, "
                        "두 서버는 동시에 실행됩니다."
                    ),
                ),
            ]
        )
    elif spec.kind == "python":
        venv = project / "venv"
        py = venv_python(venv)
        if not Path(py).exists():
            steps.append(
                Step(
                    kind="cmd",
                    title="파이썬 가상환경 만들기 (python -m venv venv)",
                    args=[python_executable(), "-m", "venv", str(venv)],
                    cwd=str(project),
                    allow_failure=True,
                )
            )
        # 가상환경을 방금 만들었더라도 이 시점에는 이미 존재하므로 항상 설치를 시도한다.
        steps.append(
            Step(
                kind="cmd",
                title="필요한 패키지 설치 (pip install -r requirements.txt)",
                args=[py, "-m", "pip", "install", "-r", "requirements.txt"],
                cwd=str(project),
                allow_failure=True,
                hint="인터넷 연결을 확인해 주세요. 영상 합성에는 ffmpeg 도 필요합니다.",
            )
        )
        steps.extend(
            [
                Step(kind="folder", title="프로젝트 폴더 열기", url=str(project)),
                Step(
                    kind="note",
                    title="실행 방법",
                    note=(
                        "이 프로젝트는 서버가 아니라 '한 편씩 만드는' 파이프라인입니다. "
                        "폴더에서 'run_episode.py' 를 열어 --part 1 --ep 1 로 실행하거나, "
                        "README.md 의 3. 실행 항목을 따라 주세요."
                    ),
                ),
            ]
        )
    return steps


def env_probes() -> list[Probe]:
    python_exe = python_executable()
    return [
        Probe("git", ["git", "--version"], "Git 설치 → https://git-scm.com/download/win"),
        Probe("python", [python_exe, "--version"], "파이썬 3.10+ 설치 → https://www.python.org/downloads/"),
        Probe(
            "flutter",
            ["flutter", "--version"],
            "Flutter SDK 설치 → https://docs.flutter.dev/get-started/install/windows",
        ),
        Probe(
            "adb",
            ["adb", "version"],
            "Android platform-tools 설치 → https://developer.android.com/studio/releases/platform-tools",
        ),
        Probe("node", ["node", "--version"], "Node.js LTS 설치 → https://nodejs.org/ko"),
        Probe("npm", ["npm", "--version"], "Node.js 를 설치하면 함께 설치됩니다."),
    ]


def build_check_steps() -> list[Step]:
    return [
        Step(
            kind="note",
            title="환경 점검",
            note="필요한 프로그램이 설치돼 있는지 확인합니다. ❌ 항목은 안내된 주소에서 설치해 주세요.",
        )
    ] + [Step(kind="probe", title=p.name, probe=p) for p in env_probes()]


def build_steps(
    action: str,
    spec: RepoSpec,
    work_dir: Path | str,
    device: Optional[str] = None,
    expose: bool = False,
) -> list[Step]:
    """버튼 하나에 해당하는 전체 작업 목록."""
    if action == "android":
        return build_android_steps(spec, work_dir, device)
    if action == "web":
        return build_web_steps(spec, work_dir, expose=expose)
    if action == "backend":
        return build_backend_steps(spec, work_dir, expose=expose)
    if action == "sync":
        return build_sync_steps(spec.slug, work_dir)
    if action == "check":
        return build_check_steps()
    raise LauncherError(f"알 수 없는 작업입니다: {action}")


# ──────────────────────────────────────────────────────────────
# 5. 출력 해석 (adb·버전)
# ──────────────────────────────────────────────────────────────

_DEVICE_STATES = {"device", "unauthorized", "offline", "recovery", "sideload", "bootloader", "connecting"}
_STATE_KR = {
    "device": "정상",
    "unauthorized": "권한 허용 필요",
    "offline": "연결 끊김",
    "recovery": "복구 모드",
    "sideload": "사이드로드",
    "bootloader": "부트로더",
    "connecting": "연결 중",
}


def parse_adb_devices(output: str) -> list[dict[str, str]]:
    """'adb devices' 출력에서 기기 목록을 뽑는다."""
    devices: list[dict[str, str]] = []
    for raw_line in (output or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("*") or line.lower().startswith("list of devices"):
            continue
        parts = line.split()
        if len(parts) >= 2 and parts[1] in _DEVICE_STATES:
            devices.append({"serial": parts[0], "state": parts[1]})
    return devices


def device_display(device: dict[str, str]) -> str:
    state = device.get("state", "")
    return f"{device.get('serial', '')}  ({_STATE_KR.get(state, state)})"


def device_warning(devices: Iterable[dict[str, str]]) -> str:
    devices = list(devices)
    if not devices:
        return "기기를 찾지 못했습니다. USB를 꽂고 폰의 'USB 디버깅'을 켠 뒤 새로고침해 주세요."
    unauthorized = [d for d in devices if d.get("state") == "unauthorized"]
    if unauthorized:
        return "폰 화면에 뜬 'USB 디버깅 허용'을 눌러 주세요."
    return ""


_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_VERSION_RE = re.compile(r"\d+\.\d+(?:\.\d+)?")


def clean_output_line(line: str, limit: int = 400) -> str:
    """진행 표시(\r)·색상 코드·과도한 길이를 정리한다.

    진행률처럼 한 줄을 계속 덮어쓰는 출력은 마지막 조각만 남긴다.
    """
    segments = [seg for seg in re.split(r"[\r\n]+", line) if seg.strip()]
    if not segments:
        return ""
    text = _ANSI_RE.sub("", segments[-1]).strip()
    if len(text) > limit:
        text = text[:limit] + " …"
    return text


# 개발 서버가 알려 주는 '지금 실제로 열려 있는' 로컬 주소
#   Vite   : ➜  Local:   http://127.0.0.1:5173/
#   Next.js: - Local:     http://localhost:3000
#   Flask  : Running on http://127.0.0.1:5000
#   기타   : http://localhost:5173
# 같은 줄의 'Network:' 주소(외부 IP)는 이 PC 브라우저에서 열 대상이 아니므로 고르지 않는다.
_LOCAL_SERVER_URL_RE = re.compile(
    r"(?P<url>https?://(?:127\.0\.0\.1|localhost|0\.0\.0\.0|\[::1\])(?::(?P<port>\d{2,5}))?(?P<path>/[^\s\"'`<>]*)?)",
    re.IGNORECASE,
)


def normalize_web_url(url: str) -> str:
    """브라우저로 열 주소를 다듬는다 (문장부호 제거, 0.0.0.0 → 127.0.0.1)."""
    text = str(url or "").strip().strip("'\"")
    text = text.rstrip(".,;:)]}>")
    return re.sub(r"^http://0\.0\.0\.0(?=[:/]|$)", "http://127.0.0.1", text, flags=re.IGNORECASE)


def same_web_url(left: str, right: str) -> bool:
    """끝 슬래시만 다른 같은 주소인지 비교한다."""
    def key(value: str) -> str:
        text = normalize_web_url(value).lower()
        return text[:-1] if text.endswith("/") else text

    return bool(left) and bool(right) and key(left) == key(right)


def detect_server_url(line: str) -> str:
    """개발 서버 출력 한 줄에서 실제로 열어야 할 주소를 뽑는다 (색상 코드 무시).

    한 줄에 여러 주소가 있으면 'Local:' 처럼 이 PC에서 열 주소를 우선한다.
    서버가 주소를 알려 주지 않으면 빈 문자열을 돌려주고, 호출한 쪽이 기본 주소로 대체한다.
    """
    text = _ANSI_RE.sub("", str(line or ""))
    best_score = 0
    best_url = ""
    for match in _LOCAL_SERVER_URL_RE.finditer(text):
        url = normalize_web_url(match.group("url"))
        if not url:
            continue
        prefix = text[max(0, match.start() - 24) : match.start()].lower()
        score = 1
        if "local" in prefix:
            score += 3
        if "network" in prefix:
            score -= 3
        if re.search(r"\b(ready|started|serving|listening|running|available)\b", text, re.IGNORECASE):
            score += 1
        if score > best_score:
            best_score, best_url = score, url
    return best_url


def extract_version(output: str) -> str:
    for line in (output or "").splitlines():
        match = _VERSION_RE.search(line)
        if match:
            return match.group(0)
    return ""


def summarize_probe(probe: Probe, returncode: int, output: str) -> tuple[bool, str]:
    """환경 점검 결과를 '✅ git 2.43.0' 형태의 한 줄로 만든다."""
    if returncode != 0:
        return False, f"{probe.name} — 설치되지 않았거나 실행할 수 없습니다"
    version = extract_version(output)
    if version:
        return True, f"{probe.name} {version}"
    first = next((line.strip() for line in (output or "").splitlines() if line.strip()), "")
    return True, f"{probe.name} {first}".strip()


def kill_tree(proc: "subprocess.Popen[str]") -> None:
    """실행 중인 명령과 그 자식 프로세스를 함께 정리한다."""
    if proc.poll() is not None:
        return
    if IS_WINDOWS:
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError:
            proc.terminate()
    else:
        import signal

        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except OSError:
            proc.terminate()
    try:
        proc.wait(timeout=6)
    except subprocess.TimeoutExpired:  # pragma: no cover - 느린 종료
        proc.kill()


def build_env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    env.pop("PIP_DISABLE_PIP_VERSION_CHECK", None)
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    return env


def popen_kwargs() -> dict[str, object]:
    kwargs: dict[str, object] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "bufsize": 1,
        "env": build_env(),
    }
    if IS_WINDOWS:
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        kwargs["start_new_session"] = True
    return kwargs


Event = tuple[str, object]


def _prefixed_emit(
    emit: Callable[[Event], None],
    prefix_provider: Optional[Callable[[], str]],
) -> Callable[[Event], None]:
    """로그 줄 앞에 [프로젝트명] 을 붙이는 emit 래퍼.

    여러 프로젝트가 동시에 돌 때만 붙인다 (prefix_provider 가 빈 문자열을 주면 그대로).
    """
    if prefix_provider is None:
        return emit

    def wrapped(event: Event) -> None:
        kind, payload = event
        if kind == "log" and isinstance(payload, tuple) and len(payload) == 2:
            text, tag = payload
            try:
                prefix = str(prefix_provider() or "")
            except Exception:  # pragma: no cover - 화면이 닫힌 뒤 등
                prefix = ""
            if prefix:
                event = (kind, (prefix + str(text), tag))
        emit(event)

    return wrapped


class TaskRunner(threading.Thread):
    """작업 목록을 차례로 실행하며 진행 상황을 큐로 알린다."""

    def __init__(
        self,
        steps: Sequence[Step],
        base_dir: Path | str,
        emit: Callable[[Event], None],
        *,
        servers: Optional["ServerManager"] = None,
        job_key: str = "",
        job_label: str = "",
        log_dir: Optional[Path | str] = None,
        prefix_provider: Optional[Callable[[], str]] = None,
        telegram: Optional[Callable[[Path, str], tuple[bool, str]]] = None,
        firewall: Optional[Callable[[int], "FirewallOutcome"]] = None,
        tunnel_settings: Optional[Callable[["Step"], Optional["TunnelSettings"]]] = None,
    ):
        super().__init__(daemon=True)
        self.steps = list(steps)
        self.base_dir = Path(base_dir)
        self.emit = _prefixed_emit(emit, prefix_provider)
        self.servers = servers if servers is not None else ServerManager()
        self.job_key = job_key
        self.job_label = job_label
        self.log_dir = Path(log_dir) if log_dir is not None else None
        # APK 를 텔레그램으로 보내는 함수 (화면이 설정을 읽어 넘겨 준다)
        self.telegram = telegram
        # 백엔드 서버를 켜기 전에 방화벽 규칙을 확인·추가하는 함수 (v1.6.5 · 화면이 설정을 읽어 넘긴다)
        self.firewall = firewall
        # 서버에 붙일 외부 터널 설정을 찾는 함수 (v1.6.9 · 화면이 토큰 파일을 그때그때 읽어 넘긴다)
        self.tunnel_settings = tunnel_settings
        self._stop_event = threading.Event()
        self._proc: Optional[subprocess.Popen[str]] = None
        self._serving: Optional[ServerProcess] = None
        self._lock = threading.Lock()
        self.ok = False

    # ── 제어 ──
    def request_stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            proc = self._proc
            serving = self._serving
        if proc is not None:
            kill_tree(proc)
        if serving is not None:
            # 서버를 띄우는 도중에 멈추면 그 서버도 정리한다 (이미 떠 있던 다른 서버는 그대로)
            self.servers.stop(serving.key)

    @property
    def stopped(self) -> bool:
        return self._stop_event.is_set()

    # ── 실행 ──
    def run(self) -> None:
        try:
            total = len(self.steps)
            for index, step in enumerate(self.steps, 1):
                if self.stopped:
                    self.emit(("done", (False, "사용자가 중지했습니다.")))
                    return
                self.emit(("step", (index, total, step.title or step.kind)))
                self._run_step(step)
            self.ok = True
            self.emit(("done", (True, "모든 작업이 끝났습니다.")))
        except LauncherError as exc:
            if self.stopped:
                self.emit(("log", ("■ " + str(exc), "warn")))
            else:
                self.emit(("log", (f"✖ {exc}", "err")))
            self.emit(("done", (False, str(exc))))
        except Exception as exc:  # pragma: no cover - 예상치 못한 오류
            self.emit(("log", (f"✖ 예상치 못한 오류: {exc}", "err")))
            self.emit(("done", (False, f"예상치 못한 오류: {exc}")))
        finally:
            with self._lock:
                self._proc = None
                self._serving = None

    def _run_step(self, step: Step) -> None:
        if step.kind == "cmd":
            self._run_cmd(step)
        elif step.kind == "serve":
            self._run_serve(step)
        elif step.kind == "probe":
            if step.probe is None:
                return
            self._run_probe(step.probe)
        elif step.kind == "note":
            self.emit(("log", ("• " + (step.note or step.title), "info")))
        elif step.kind == "open":
            self._sleep(step.delay)
            self._open(step.url)
            self.emit(("log", ("🌐 열었습니다: " + step.url, "ok")))
        elif step.kind == "folder":
            self._open(step.url)
            self.emit(("log", ("📂 폴더를 열었습니다: " + step.url, "ok")))
        elif step.kind == "export":
            self._run_export(step)
        else:
            raise LauncherError(f"알 수 없는 작업 종류입니다: {step.kind}")

    def _run_export(self, step: Step) -> None:
        """빌드한 APK 를 내보낼 폴더로 복사하고(원하면 텔레그램 전송) 탐색기로 보여 준다 (v1.6.4)."""
        cwd = self._step_cwd(step)
        args = step.resolved_args(cwd)
        source = args[0] if args else ""
        folder = export_dir_from(step.export_dir)
        name = step.export_name or apk_export_name(step.title or Path(cwd).name)
        target = copy_apk_to(source, folder, name)
        size_mb = target.stat().st_size / (1024 * 1024)
        self.emit(("log", (f"📦 APK 파일을 저장했습니다: {target}  ({size_mb:.1f}MB)", "ok")))
        self.emit(("log", ("   ↳ 이 파일을 카카오톡·메일·USB로 보내면 폰에서 바로 설치할 수 있습니다.", "info")))
        # v1.6.14 — 같은 앱의 예전 APK 는 지운다 (앱당 최신 1개만 · 다른 프로젝트 파일은 그대로)
        removed = prune_older_apks(folder, target)
        if removed:
            names = ", ".join(item.name for item in removed[:4])
            more = f" 외 {len(removed) - 4}개" if len(removed) > 4 else ""
            self.emit(("log", (f"🧹 같은 앱의 예전 APK {len(removed)}개를 정리했습니다 — {names}{more}", "info")))
        # 화면(실행기)이 이 경로를 상태에 적어 두면 폰 리모콘에서 바로 내려받을 수 있다 (v1.6.11).
        self.emit(("apk_exported", (str(target), str(folder), self.job_label or str(step.title or ""))))

        if step.telegram:
            if self.telegram is None:
                self.emit(("log", ("⚠ 텔레그램 설정을 읽지 못해 전송을 건너뜁니다.", "warn")))
            else:
                ok, message = self.telegram(target, f"{target.stem}")
                self.emit(("log", ((message if ok else "⚠ " + message), "ok" if ok else "warn")))

        try:
            reveal_in_folder(target)
        except Exception:  # pragma: no cover - 탐색기를 못 열어도 복사는 끝났다
            self.emit(("log", ("📂 탐색기를 열지 못했습니다. 폴더를 직접 열어 주세요: " + str(folder), "warn")))


    def _step_cwd(self, step: Step) -> str:
        """이 작업을 실행할 폴더.

        `cwd_from_repo`(저장소 slug)가 있으면 받아 둔 저장소 안에서 Flutter 앱 폴더를
        실행 시점에 찾는다 — 직접 입력한 저장소는 clone 뒤에야 폴더가 정해지기 때문이다 (v1.6.3).
        """
        if not step.cwd_from_repo:
            return step.cwd or str(self.base_dir)
        root = step.repo_root or str(self.base_dir)
        found = flutter_project_in_repo(root, step.cwd_from_repo)
        if found is None:
            raise LauncherError(FLUTTER_NOT_FOUND_MESSAGE.format(slug=step.cwd_from_repo))
        return str(found)

    def _run_cmd(self, step: Step) -> None:
        cwd = self._step_cwd(step)
        skip_file = step.resolved_skip_file(cwd)
        if skip_file and Path(skip_file).exists():
            # v1.6.4 — 이미 준비된 가상환경이면 만들기·설치를 다시 하지 않는다 (start_server.bat 과 같은 동작)
            self.emit(("log", ("↷ " + (step.title or "준비") + " — 이미 있어 건너뜁니다.", "info")))
            return
        args = step.resolved_args(cwd)
        require_file = step.resolved_require_file(cwd)
        if require_file and not Path(require_file).exists():
            raise LauncherError(
                "빌드 결과물을 찾을 수 없습니다:\n" + require_file + "\n"
                "APK 빌드가 실패했는지 위쪽 로그를 확인해 주세요."
            )

        prepared = prepare_command(args)
        self.emit(("log", ("$ " + prepared.display, "cmd")))

        try:
            proc = prepared.spawn(cwd=cwd, **popen_kwargs())
        except FileNotFoundError:
            raise LauncherError(
                f"'{args[0]}' 명령을 찾을 수 없습니다.\n"
                "[환경 점검]을 눌러 무엇이 없는지 확인해 주세요."
            )
        except OSError as exc:
            raise LauncherError(f"명령을 시작하지 못했습니다: {exc}")

        with self._lock:
            self._proc = proc

        found_url: dict[str, str] = {}
        url_ready = threading.Event()
        opener_cancel = threading.Event()
        if step.url_after or step.url_from_output:
            threading.Thread(
                target=self._open_when_ready,
                args=(step.url_after, step.delay, step.url_from_output, found_url, url_ready, opener_cancel),
                daemon=True,
            ).start()

        assert proc.stdout is not None
        collected: list[str] = []
        try:
            for raw in proc.stdout:
                if self.stopped:
                    break
                line = clean_output_line(raw)
                if line:
                    # 서버가 실제로 뜬 주소를 로그에서 확인하면 기다리지 않고 바로 연다.
                    # (예: 설정은 5174 인데 Vite 가 5173 에 떴을 때 5173 을 연다)
                    if step.url_from_output and not url_ready.is_set():
                        detected = detect_server_url(line)
                        if detected:
                            found_url["url"] = detected
                            url_ready.set()
                    collected.append(line)
                    if len(collected) > 800:  # 로그가 넘치지 않게 앞부분만 버린다
                        del collected[:200]
                    self.emit(("log", (line, "plain")))
        finally:
            if self.stopped:
                kill_tree(proc)

        returncode = proc.wait()
        with self._lock:
            self._proc = None

        if returncode != 0 or self.stopped:
            # 서버가 실패했는데 엉뚱한 포트를 열지 않도록 대기 중인 브라우저 열기를 취소한다.
            opener_cancel.set()
            url_ready.set()

        if self.stopped:
            raise LauncherError("사용자가 중지했습니다.")

        if returncode == 0:
            self.emit(("log", ("✔ " + (step.title or "완료"), "ok")))
            return

        output = "\n".join(collected)
        if step.fallback and step.recover_if and re.search(step.recover_if, output, re.IGNORECASE):
            self.emit(
                ("log", ("⚠ 이 방식으로는 받지 못했습니다. 다른 방식으로 다시 시도합니다.", "warn"))
            )
            for fallback_step in step.fallback:
                if self.stopped:
                    raise LauncherError("사용자가 중지했습니다.")
                self.emit(("step", (0, 0, "재시도 · " + (fallback_step.title or fallback_step.kind))))
                self._run_step(fallback_step)
            return

        message = f"{step.title or '명령'} 실패 (종료 코드 {returncode})"
        if step.hint:
            message += "\n" + step.hint
        if step.allow_failure:
            self.emit(("log", ("⚠ " + message + " — 계속 진행합니다.", "warn")))
            return
        raise LauncherError(message)

    def _run_serve(self, step: Step) -> None:
        """개발 서버를 백그라운드로 넘긴다.

        예전에는 서버 명령이 이 작업 안에서 계속 돌아 '작업 중'이 끝나지 않았지만,
        이제는 서버를 ServerManager 에 넘기고 이 작업은 바로 끝난다.
        그래서 서버를 띄운 뒤에도 다른 프로젝트를 받거나 실행할 수 있다.

        v1.6.7 — 같은 포트에 이미 서버가 떠 있으면(uvicorn 재실행 → WinError 10048) 새로 켜지 않고
        그 서버를 재사용하며, 그 포트가 다른 프로그램 것이면 분명한 충돌 안내로 멈춘다.
        """
        key = step.server_key or normalize_folder(step.cwd or self.base_dir)
        name = step.server_name or step.title or key
        wanted = step.server_port or port_from_args(step.args)

        if step.reuse_if_running and wanted:
            state = backend_port_state(wanted)
            if state == BACKEND_PORT_RUNNING and not self._owns_server_port(key, wanted):
                number = normalize_backend_port(wanted)
                self.emit(
                    (
                        "log",
                        (
                            f"이미 포트 {number}에서 서버가 정상 실행 중입니다 — 새로 켜지 않고 기존 서버를 그대로 사용합니다",
                            "ok",
                        ),
                    )
                )
                # [실행 중인 서버] 카드(열기·폰 주소·QR)를 그대로 쓰도록 목록에 붙인다.
                record = self.servers.attach(key, port=number, name=name, url=f"http://127.0.0.1:{number}")
                self.emit(("server", record))
                self.emit(("web_url", (record.key, record.display_url)))
                self.emit(
                    (
                        "log",
                        (
                            "   ↳ 이 실행기에서 켠 서버가 아니라 [실행 중인 서버]의 [■ 중지]는 목록에서만 빼고 서버는 그대로 둡니다.",
                            "info",
                        ),
                    )
                )
                # 재사용해도 폰이 같은 와이파이에서 붙으려면 방화벽 규칙이 있어야 한다 (v1.6.7)
                self._check_backend_firewall(number, step)
                self._announce_backend_access(number, step)
                # 외부 터널 토큰이 있으면 이미 돌고 있는 서버에도 터널을 붙여 준다 (v1.6.9)
                self._start_external_tunnel(step, key=key, name=name, port=number, tab_key=key)
                return
            if state == BACKEND_PORT_BUSY:
                number = normalize_backend_port(wanted)
                raise LauncherError(
                    f"포트 {number}를 다른 프로그램이 사용 중입니다.\n"
                    f"127.0.0.1:{number}/health 가 응답하지 않아 '{name}' 서버로 확인되지 않았습니다.\n"
                    "그 포트를 쓰는 프로그램을 끄거나, 프로젝트의 서버 포트를 바꾸고 다시 눌러 주세요."
                )

        port = self.servers.choose_port(wanted)
        args = replace_port_arg(step.args, port) if wanted else list(step.args)

        # 백엔드(폰 접속) 서버는 켜기 전에 방화벽 인바운드 규칙을 확인한다 (v1.6.5).
        # 규칙이 있으면 조용히 지나가고, 없을 때만 UAC 한 번이 뜨다.
        self._check_backend_firewall(port, step)

        prepared = prepare_command(step.args)
        self.emit(("log", ("$ " + prepared.display + "   (백그라운드로 실행)", "cmd")))

        opened = {"done": False}

        def on_log(line: str, record: ServerProcess) -> None:
            # v1.6.4 — 서버 출력은 이 서버 전용 탭으로 간다 (작업 로그와 섞이지 않는다).
            # ServerManager 가 이미 자기 로그 버퍼에 쌓아 두므로,
            # 화면에는 '어느 서버의 줄인지'만 알려 주면 된다 (줄은 탭이 직접 그린다).
            self.emit(("server_log", (line, "plain", record.key)))

        def on_url(url: str, record: ServerProcess) -> None:
            if opened["done"] or not step.open_server or self.stopped:
                return
            opened["done"] = True
            target = step.open_url or url
            self._open(target)
            self.emit(("web_url", (record.key, target)))
            self.emit(("log", ("🌐 브라우저를 열었습니다: " + target, "ok")))

        def on_exit(record: ServerProcess) -> None:
            code = record.proc.poll() if record.proc is not None else None
            self.emit(("log", (f"■ {record.label} 서버가 종료되었습니다 (종료 코드 {code})", "warn")))
            self.emit(("server", record))

        ok, message = self.servers.start(
            key,
            args,
            step.cwd or str(self.base_dir),
            name=name,
            port=wanted,
            log_path=self._server_log_path(step, key, name),
            url=step.url_after,
            on_log=on_log,
            on_url=on_url,
            on_exit=on_exit,
        )
        record = self.servers.get(key)
        if not ok or record is None:
            raise LauncherError(message or "서버를 시작하지 못했습니다.")

        with self._lock:
            self._serving = record
        try:
            self.emit(("server", record))
            self.emit(("web_url", (record.key, record.display_url)))

            if step.open_server:
                detected = record.wait_for_url(step.delay)
                if self.stopped:
                    raise LauncherError("사용자가 중지했습니다.")
                if not record.running:
                    # 서버가 죽었는데 엉뚱한 주소를 여는 일을 막는다 (v1.6.4)
                    raise LauncherError(
                        f"서버가 바로 종료되었습니다 (종료 코드 {record.proc.poll() if record.proc else '?'}). "
                        "위 로그에서 'vite'·'npm'·'uvicorn' 오류를 확인해 주세요."
                    )
                target = step.open_url or detected or step.url_after
                if target and not opened["done"]:
                    opened["done"] = True
                    self._open(target)
                    self.emit(("web_url", (record.key, target)))
                    self.emit(("log", ("🌐 브라우저를 열었습니다: " + target, "ok")))

            port_text = f"포트 {record.port}" if record.port else "백그라운드"
            self.emit(
                (
                    "log",
                    (
                        f"✔ {record.label} 서버가 {port_text}에서 실행 중입니다 — [실행 중인 서버] 목록에서 열거나 멈출 수 있고, "
                        "다른 프로젝트도 지금 함께 실행할 수 있습니다.",
                        "ok",
                    ),
                )
            )
            if step.phone_hint or step.adb_reverse:
                self._announce_backend_access(record.port or port, step)
            # 외부 터널(Cloudflare) — 토큰이 설정돼 있을 때만, 로컬 서버 뒤에 붙인다 (v1.6.9)
            self._start_external_tunnel(
                step, key=key, name=name, port=record.port or port, tab_key=record.key
            )
        finally:
            with self._lock:
                self._serving = None

    def _tunnel_log_path(self, key: str, name: str) -> Optional[Path]:
        """터널 로그 파일 — 서버 로그와 같은 폴더에 tunnel-이름.log 로 남긴다 (v1.6.9)."""
        if self.log_dir is None:
            return None
        safe = re.sub(r"[^0-9A-Za-z가-힣._-]+", "-", name or key).strip("-")[:60]
        return Path(self.log_dir) / f"tunnel-{safe or 'tunnel'}.log"

    def _start_external_tunnel(
        self, step: Step, *, key: str, name: str, port: object, tab_key: str = ""
    ) -> None:
        """[🖥️ PC 서버 켜기] 뒤에 외부 터널(Cloudflare)을 함께 켠다 (v1.6.9).

        토큰이 없으면 아무 것도 하지 않는다 — 외부 공개는 선택이고 로컬 서버는 그대로 뜨다.
        터널이 실패해도 이 작업은 실패로 만들지 않는다 (서버는 이미 실행 중).
        """
        if not step.external_tunnel or self.tunnel_settings is None:
            return
        try:
            settings = self.tunnel_settings(step)
        except Exception as exc:  # pragma: no cover - 설정 파일 읽기 실패 등
            self.emit(("log", (f"⚠ 터널 설정을 읽지 못해 외부 터널을 건너뜁니다: {exc}", "warn")))
            return
        if settings is None or not settings.enabled:
            return
        manager = getattr(self.servers, "tunnels", None)
        if manager is None:
            return
        owner = tab_key or key

        def on_line(line: str) -> None:
            # cloudflared 출력은 그 서버의 로그 탭에 쌓는다 (작업 로그와 섞지 않음)
            self.emit(("server_log", (line, "plain", owner)))

        try:
            ok, message = manager.start(
                key,
                name=name,
                token=settings.token,
                url=settings.url,
                port=port,
                log_path=self._tunnel_log_path(key, name),
                on_line=on_line,
                cwd=step.cwd or "",
            )
        except Exception as exc:  # pragma: no cover - 예상치 못한 오류
            self.emit(("log", (f"⚠ 외부 터널을 켜지 못했습니다: {exc}", "warn")))
            return
        if ok:
            self.emit(("log", (message, "ok")))
        else:
            self.emit(("log", (message, "warn")))

    def _check_backend_firewall(self, port: int, step: Step) -> None:
        """폰 접속 서버면 그 포트의 인바운드 허용 규칙을 확인·추가한다 (v1.6.5 · 재사용도 v1.6.7)."""
        if not step.phone_hint:
            return
        self.emit(("log", (f"🛡️ 방화벽: TCP {port} 인바운드 허용 규칙을 확인합니다…", "info")))
        for line, style in firewall_log_lines(self._ensure_firewall(port)):
            self.emit(("log", (line, style)))

    def _owns_server_port(self, key: str, port: object) -> bool:
        """그 포트의 서버를 이 실행기가 켜서 직접 끌 수 있는지 (v1.6.7)."""
        record = self.servers.get(str(key or ""))
        return bool(
            record is not None
            and record.running
            and not record.external
            and record.port == normalize_backend_port(port)
        )

    def _announce_backend_access(self, port: object, step: Step) -> None:
        """서버가 뜬(또는 이미 돌고 있는) 뒤 폰 접속 주소와 USB 포트 전달을 안내한다 (v1.6.5 · v1.6.7).

        v1.6.7 — USB 로 폰이 붙어 있으면 `adb reverse tcp:PORT tcp:PORT` 를 걸고, 안 되면 말없이 건넌다.
        """
        live_port = normalize_backend_port(port)
        try:
            access = detect_access_addresses(live_port)
        except Exception:  # pragma: no cover - 방어용
            access = None
        if step.phone_hint:
            for index, line in enumerate(
                backend_phone_hints(
                    live_port,
                    prefer="lan",
                    prefix="📱 폰에서 접속",
                    addresses=access,
                    usb=bool(step.adb_reverse),
                )
            ):
                self.emit(("log", (line, "ok" if index == 0 else "info")))
            self.emit(("log", ("   ↳ 폰 카메라로 열려면 [실행 중인 서버] 카드의 [▣ QR 보기]를 누르세요.", "info")))
        if step.adb_reverse:
            ok, message = adb_reverse_port(live_port)
            if ok:
                self.emit(
                    ("log", (f"🔌 USB 포트 전달 완료: 폰 앱에서 http://127.0.0.1:{live_port} 로도 바로 연결됩니다", "ok"))
                )
            # 기기가 없거나 adb 가 없으면 조용히 건넌다 — 와이파이(LAN IP) 접속은 그대로 쓸 수 있다.
        lan_host = access.lan[0] if access is not None and access.lan else ""
        if step.phone_hint:
            for line, style in backend_diagnosis_lines(live_port, lan_host=lan_host):
                self.emit(("log", (line, style)))

    def _ensure_firewall(self, port: int) -> "FirewallOutcome":
        """화면이 넘긴 방화벽 함수(설정 auto_firewall 반영)를 먼저 쓰고, 없으면 기본값."""
        if self.firewall is not None:
            try:
                outcome = self.firewall(port)
                if isinstance(outcome, FirewallOutcome):
                    return outcome
            except Exception:  # pragma: no cover - 화면이 닫힌 뒤 등
                pass
        return ensure_backend_firewall(port)

    def _server_log_path(self, step: Step, key: str, name: str) -> Optional[Path]:
        if self.log_dir is None:
            return None
        safe = re.sub(r"[^0-9A-Za-z가-힣._-]+", "-", name or key).strip("-")[:60]
        return Path(self.log_dir) / f"server-{safe or 'server'}.log"

    def _run_probe(self, probe: Probe) -> None:
        prepared = prepare_command(probe.args)
        output = ""
        returncode = -1
        try:
            proc = prepared.run(
                **popen_kwargs(),  # type: ignore[arg-type]
                timeout=90,
            )
            output = proc.stdout or ""
            returncode = proc.returncode
        except FileNotFoundError:
            output, returncode = "", 127
        except subprocess.TimeoutExpired:
            output, returncode = "", 124
        except OSError:
            output, returncode = "", 126

        ok, message = summarize_probe(probe, returncode, output)
        self.emit(("log", (("✅ " if ok else "❌ ") + message, "ok" if ok else "err")))
        if not ok:
            self.emit(("log", ("   ↳ " + probe.hint, "warn")))

    def _open_when_ready(
        self,
        fallback: str,
        timeout: float,
        follow_output: bool,
        found_url: dict[str, str],
        url_ready: threading.Event,
        cancelled: threading.Event,
    ) -> None:
        """서버 로그에 실제 주소가 찍히면 그 주소를, 끝까지 안 나오면 기본 주소를 연다.

        고정 시간만 기다렸다가 여는 대신, 주소가 보이는 순간 바로 연다.
        아직 뜨지 않은 포트를 열어 '새로고침해도 접속이 안 되는' 일을 막는다.
        """
        limit = max(0.0, float(timeout or 0.0))
        deadline = time.monotonic() + limit
        while not self.stopped:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            if url_ready.wait(min(0.2, remaining)):
                break
        if self.stopped or cancelled.is_set():
            return

        detected = found_url.get("url", "") if follow_output else ""
        url = detected or fallback
        if not url:
            return

        self._open(url)
        self.emit(("web_url", url))
        if detected:
            self.emit(("log", ("🌐 브라우저를 열었습니다: " + url + "  (개발 서버 로그에 찍힌 실제 주소)", "ok")))
            if fallback and not same_web_url(url, fallback):
                self.emit(("log", (f"   ↳ 기본 주소({fallback}) 대신 서버가 알려 준 주소를 열었습니다.", "info")))
            return

        self.emit(("log", ("🌐 브라우저를 열었습니다: " + url, "ok")))
        if follow_output:
            self.emit(
                (
                    "log",
                    (
                        f"   ↳ {int(limit)}초 안에 서버 로그에서 주소를 못 찾아 기본 주소로 열었습니다. "
                        "화면이 안 뜨면 로그의 주소와 다른지 확인해 주세요.",
                        "warn",
                    ),
                )
            )

    def _sleep(self, seconds: float) -> bool:
        deadline = time.monotonic() + max(0.0, seconds)
        while time.monotonic() < deadline:
            if self.stopped:
                return False
            time.sleep(min(0.2, max(0.0, deadline - time.monotonic())))
        return not self.stopped

    @staticmethod
    def _open(target: str) -> None:
        open_target(target)


def open_target(target: str) -> None:
    """주소면 브라우저로, 폴더면 탐색기로 연다."""
    target = str(target)
    if target.startswith(("http://", "https://")):
        webbrowser.open(target)
        return
    path = Path(target)
    if IS_WINDOWS:
        os.startfile(str(path))  # type: ignore[attr-defined]  # noqa: S606
    else:
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        try:
            subprocess.Popen([opener, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass


def adb_devices(timeout: float = 20.0) -> tuple[list[dict[str, str]], str]:
    """연결된 기기 목록과 오류 메시지."""
    try:
        proc = prepare_command(["adb", "devices"]).run(
            **popen_kwargs(),  # type: ignore[arg-type]
            timeout=timeout,
        )
    except FileNotFoundError:
        return [], "adb(Android platform-tools)가 설치되어 있지 않습니다."
    except (subprocess.TimeoutExpired, OSError):
        return [], "adb 응답이 없습니다. USB 연결을 확인해 주세요."
    devices = parse_adb_devices(proc.stdout or "")
    return devices, ""


def run_command_capture(args: Sequence[str], timeout: float = 20.0) -> tuple[int, str]:
    """명령 한 번을 돌리고 (종료 코드, 출력) 을 돌려준다 (없는 명령은 127)."""
    try:
        proc = prepare_command(args).run(
            **popen_kwargs(),  # type: ignore[arg-type]
            timeout=timeout,
        )
    except FileNotFoundError:
        return 127, f"'{args[0] if args else ''}' 명령을 찾지 못했습니다."
    except (subprocess.TimeoutExpired, OSError) as exc:
        return 1, str(exc)
    return int(proc.returncode if proc.returncode is not None else 1), proc.stdout or ""


def adb_reverse_args(port: object, serial: str = "") -> list[str]:
    """`adb [-s serial] reverse tcp:PORT tcp:PORT` — 폰의 127.0.0.1:PORT 를 PC 로 넘긴다."""
    number = normalize_backend_port(port)
    args = ["adb"]
    if serial:
        args += ["-s", str(serial)]
    args += ["reverse", f"tcp:{number}", f"tcp:{number}"]
    return args


def adb_reverse_port(
    port: object,
    *,
    devices_fn: Optional[Callable[[], tuple[list[dict[str, str]], str]]] = None,
    run_fn: Optional[Callable[[Sequence[str]], tuple[int, str]]] = None,
    timeout: float = 20.0,
) -> tuple[bool, str]:
    """USB 로 연결된 기기에 `adb reverse tcp:{port} tcp:{port}` 를 걸어 준다 (v1.6.7).

    폰 앱에 `http://127.0.0.1:{port}` 를 넣어도 PC 의 서버로 붙는다. adb 가 없거나
    USB 기기가 없으면 (False, 이유) 만 돌려주고 서버 기동은 그대로 둔다 (와이파이 접속은 따로).
    """
    number = normalize_backend_port(port)
    devices, error = (devices_fn or (lambda: adb_devices(timeout=8.0)))()
    if error:
        return False, error
    ready = [
        str(device.get("serial") or "")
        for device in devices
        if device.get("state") == "device" and device.get("serial")
    ]
    if not ready:
        return False, "USB 로 연결된 기기가 없습니다."
    runner = run_fn or (lambda items: run_command_capture(items, timeout))
    done: list[str] = []
    failed: list[str] = []
    for serial in ready:
        # 기기가 하나면 `adb reverse …` 그대로, 여러 대면 `-s 일련번호` 로 하나씩 건다.
        code, output = runner(adb_reverse_args(number, serial if len(ready) > 1 else ""))
        if code == 0:
            done.append(serial)
        else:
            failed.append(f"{serial}: {(output or '').strip() or f'종료 코드 {code}'}")
    if done:
        return True, f"USB 기기 {len(done)}대에 포트 {number} 전달을 걸었습니다."
    return False, "adb reverse 실패 — " + " / ".join(failed)


# ──────────────────────────────────────────────────────────────
# 5-b. 프로젝트별 동시 작업 (JobBoard)
#
#     v1.4.0: 전역 '작업 중' 잠금을 없앴습니다.
#     - 열쇠(프로젝트 + 작업 폴더)마다 작업 하나 → 같은 폴더에만 잠금
#     - 열쇠가 다르면 서로 기다리지 않고 동시에 실행
# ──────────────────────────────────────────────────────────────


@dataclass
class Job:
    """한 프로젝트에서 지금 돌고 있는 작업."""

    key: str
    label: str
    title: str
    runner: "TaskRunner"
    started: float = field(default_factory=time.time)
    mode: str = ""
    # v1.6.16 — 폰(모바일 리모콘)·자동 감시에서 시작한 작업인가.
    #   True 이면 결과·오류를 PC 화면의 모달 확인 창(messagebox)으로 띄우지 않는다.
    #   모달 창은 Tk 메인 스레드를 붙잡아 두어(사용자가 PC 에서 [확인]을 누를 때까지)
    #   폰 요청을 나르는 큐가 멈추고, 이후 모든 원격 조작이 '시간 초과'로 죽었다.
    remote: bool = False

    @property
    def alive(self) -> bool:
        try:
            return bool(self.runner is not None and self.runner.is_alive())
        except RuntimeError:  # pragma: no cover - 방어용
            return False

    @property
    def elapsed_text(self) -> str:
        seconds = int(max(0.0, time.time() - float(self.started or 0.0)))
        if seconds < 60:
            return f"{seconds}초"
        return f"{seconds // 60}분 {seconds % 60}초"


class JobBoard:
    """프로젝트별로 동시에 도는 작업을 기억한다.

    - 같은 열쇠(프로젝트 폴더)에는 작업 하나만: git·빌드가 한 폴더에서 겹치지 않는다.
    - 다른 열쇠의 작업은 **동시에** 실행된다 (기다리지 않는다).
    """

    def __init__(self, clock: Callable[[], float] = time.time):
        self._jobs: dict[str, Job] = {}
        self._lock = threading.RLock()
        self._clock = clock

    # ── 조회 ──
    def prune(self) -> list[str]:
        """이미 끝난 작업을 목록에서 지운다."""
        with self._lock:
            dead = [key for key, job in self._jobs.items() if not job.alive]
            for key in dead:
                self._jobs.pop(key, None)
        return dead

    def get(self, key: str) -> Optional[Job]:
        with self._lock:
            return self._jobs.get(str(key))

    def is_busy(self, key: str) -> bool:
        self.prune()
        job = self.get(key)
        return bool(job is not None and job.alive)

    def busy_keys(self) -> list[str]:
        self.prune()
        with self._lock:
            return [key for key, job in self._jobs.items() if job.alive]

    def count(self) -> int:
        return len(self.busy_keys())

    def jobs(self) -> list[Job]:
        self.prune()
        with self._lock:
            return sorted(self._jobs.values(), key=lambda job: job.started)

    def can_start(self, key: str) -> tuple[bool, str]:
        """이 프로젝트에서 지금 작업을 시작해도 되는지 (다른 프로젝트는 상관없다)."""
        self.prune()
        job = self.get(key)
        if job is not None and job.alive:
            return False, (
                f"'{job.label}' 작업이 이미 진행 중입니다.\n"
                f"({job.title} · {job.elapsed_text} 지남)\n\n"
                "그 작업이 끝난 뒤에 다시 눌러 주세요. 다른 프로젝트는 지금도 실행할 수 있습니다."
            )
        return True, ""

    # ── 변경 ──
    def start(
        self,
        key: str,
        label: str,
        title: str,
        runner: "TaskRunner",
        mode: str = "",
        remote: bool = False,
    ) -> Job:
        job = Job(
            key=str(key),
            label=str(label),
            title=str(title),
            runner=runner,
            started=float(self._clock()),
            mode=str(mode),
            remote=bool(remote),
        )
        with self._lock:
            self._jobs[job.key] = job
        return job

    def finish(self, key: str, runner: Optional["TaskRunner"] = None) -> Optional[Job]:
        """끝난 작업을 목록에서 지운다 (다른 runner 의 기록은 건드리지 않는다)."""
        with self._lock:
            job = self._jobs.get(str(key))
            if job is None:
                return None
            if runner is not None and job.runner is not runner:
                return None
            self._jobs.pop(str(key), None)
            return job

    def request_stop(self, key: Optional[str] = None) -> list[str]:
        """한 프로젝트(또는 모두)의 작업을 중지한다. 중지를 요청한 열쇠들을 돌려준다."""
        if key is None:
            targets = self.jobs()
        else:
            job = self.get(key)
            targets = [job] if job is not None else []
        stopped: list[str] = []
        for job in targets:
            if job is None or not job.alive:
                continue
            try:
                job.runner.request_stop()
            except Exception:  # pragma: no cover - 방어용
                continue
            stopped.append(job.key)
        return stopped

    def prefix_for(self, key: str) -> str:
        """동시에 여러 작업이 돌 때만 붙일 '[프로젝트명] '."""
        self.prune()
        with self._lock:
            concurrent = len(self._jobs) > 1
            job = self._jobs.get(str(key))
        if not concurrent or job is None:
            return ""
        return f"[{job.label}] "

    def summary(self) -> str:
        jobs = self.jobs()
        if not jobs:
            return "준비됨"
        if len(jobs) == 1:
            job = jobs[0]
            return f"⏳ {job.label} — {job.title} ({job.elapsed_text})"
        return " · ".join(f"{job.label} {job.elapsed_text}" for job in jobs) + f" — {len(jobs)}개 동시 진행 중"


# ──────────────────────────────────────────────────────────────
# 6. 자동 감시 · 무인 배포 (Auto-Watch & Unattended Deploy)
#
#     3분·5분마다 origin/main 을 확인해 새 커밋이 있으면 스스로 배포한다.
#     - 화면(tkinter)과 분리된 순수 로직이라 화면 없이 테스트할 수 있다.
#     - 여러 차례 확인이 겹쳐도 threading.Lock 으로 한 번에 하나만 실행한다.
#     - 빌드가 실패하면 켜져 있던 서버를 건드리지 않고 실패 이유를 남긴다.
# ──────────────────────────────────────────────────────────────

WATCH_INTERVAL_CHOICES: tuple[int, ...] = (3, 5)  # 분
DEFAULT_WATCH_INTERVAL = WATCH_INTERVAL_CHOICES[0]
WATCH_SCOPE_CURRENT = "current"
WATCH_SCOPE_ALL = "all"
WATCH_SCOPE_LABELS: dict[str, str] = {
    WATCH_SCOPE_CURRENT: "현재 프로젝트만",
    WATCH_SCOPE_ALL: "작업 폴더의 모든 프로젝트",
}
AUTO_WATCH_LOG_NAME = "auto_watch.log"

GIT_FETCH_TIMEOUT = 180.0
GIT_PULL_TIMEOUT = 300.0
NPM_INSTALL_TIMEOUT = 900.0
NPM_BUILD_TIMEOUT = 900.0
FLUTTER_BUILD_TIMEOUT = 1800.0
ADB_INSTALL_TIMEOUT = 300.0

# 자동 배포 결과 중 '사람이 봐야 하는' 상태
FAILED_STATUSES = ("build-failed", "install-failed", "pull-failed", "fetch-failed", "error")
UPDATED_STATUSES = ("updated", "build-only")
STATUS_LABELS: dict[str, str] = {
    "up-to-date": "최신 상태",
    "updated": "자동 업데이트 완료",
    "build-only": "APK만 생성",
    "build-failed": "빌드 실패",
    "install-failed": "설치 실패",
    "pull-failed": "코드 받기 실패",
    "fetch-failed": "GitHub 확인 실패",
    "error": "오류",
    "no-targets": "감시할 프로젝트 없음",
}

_WATCH_IMPORTANT_FILES = ("package.json", "package-lock.json", "npm-shrinkwrap.json")
_PUB_FILES = ("pubspec.yaml", "pubspec.lock")


def normalize_interval(value: object) -> int:
    """설정에 저장된 값을 3분·5분 중 하나로 맞춘다."""
    try:
        minutes = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return DEFAULT_WATCH_INTERVAL
    return minutes if minutes in WATCH_INTERVAL_CHOICES else DEFAULT_WATCH_INTERVAL


def normalize_scope(value: object) -> str:
    text = str(value or "")
    return text if text in WATCH_SCOPE_LABELS else WATCH_SCOPE_CURRENT


def watch_interval_ms(minutes: object) -> int:
    """화면 타이머에 넣을 밀리초."""
    return normalize_interval(minutes) * 60_000


def format_timestamp(moment: Optional[float] = None) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() if moment is None else moment))


def auto_watch_log_path(config_path: Optional[Path | str] = None) -> Path:
    """자동 감시 기록 파일 위치.

    설정 파일 옆의 logs/auto_watch.log 를 쓴다.
    (보통: %APPDATA%\\PickleLauncher\\logs\\auto_watch.log · portable: 실행기 옆 logs\\)
    """
    base = Path(config_path) if config_path is not None else resolve_config_path()
    return base.parent / "logs" / AUTO_WATCH_LOG_NAME


def short_sha(sha: str, length: int = 7) -> str:
    sha = (sha or "").strip()
    return sha[:length] if sha else "?"


def first_line(text: str, limit: int = 200) -> str:
    """여러 줄 출력에서 사람이 읽을 첫 줄만 뽑는다."""
    for raw in (text or "").splitlines():
        line = clean_output_line(raw, limit=limit)
        if line:
            return line
    return ""


def last_lines(text: str, count: int = 5, limit: int = 200) -> str:
    lines = [clean_output_line(raw, limit=limit) for raw in (text or "").splitlines()]
    lines = [line for line in lines if line]
    return " | ".join(lines[-count:])


_ERROR_HINT_RE = re.compile(r"error|failed|failure|fatal|cannot|not \w+able|ERR!|denied|찾을 수 없", re.IGNORECASE)


def error_line(text: str, limit: int = 200) -> str:
    """출력에서 '실패 이유'로 보이는 줄을 고른다.

    npm 은 실패해도 첫 줄이 '> name@1.0.0 build' 같은 껍데기라,
    error/failed 같은 표시가 있는 마지막 줄을 먼저 찾는다.
    """
    lines = [clean_output_line(raw, limit=limit) for raw in (text or "").splitlines()]
    lines = [line for line in lines if line]
    for line in reversed(lines):
        if _ERROR_HINT_RE.search(line):
            return line
    return first_line(text, limit=limit)


class AutoWatchLog:
    """자동 감시 기록을 파일에 남긴다 (여러 스레드에서 동시에 써도 안전)."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        self._lock = threading.Lock()

    def write(self, message: str, moment: Optional[float] = None) -> str:
        line = f"[{format_timestamp(moment)}] {message}"
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
            except OSError:
                # 기록에 실패해도 감시 자체는 계속돼야 한다.
                pass
        return line

    def tail(self, limit: int = 200) -> list[str]:
        try:
            lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return []
        return lines[-limit:] if limit > 0 else lines


@dataclass(frozen=True)
class CommandResult:
    """감시 모드가 실행한 명령 한 건의 결과."""

    args: tuple[str, ...]
    returncode: int
    output: str = ""

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    @property
    def reason(self) -> str:
        """실패 이유를 한 줄로."""
        return error_line(self.output) or f"종료 코드 {self.returncode}"


def run_command(
    args: Sequence[str],
    cwd: Optional[Path | str] = None,
    timeout: float = 600.0,
    os_name: Optional[str] = None,
) -> CommandResult:
    """명령을 실행하고 출력을 모은다. 실패해도 예외를 던지지 않는다."""
    raw = [str(a) for a in args]
    prepared = prepare_command(raw, os_name=os_name)
    try:
        proc = prepared.run(
            cwd=str(cwd) if cwd is not None else None,
            timeout=timeout,
            **popen_kwargs(),  # type: ignore[arg-type]
        )
    except FileNotFoundError:
        return CommandResult(prepared.argv, 127, f"'{raw[0] if raw else ''}' 명령을 찾을 수 없습니다.")
    except subprocess.TimeoutExpired:
        return CommandResult(prepared.argv, 124, f"시간 초과 ({timeout:.0f}초)")
    except OSError as exc:
        return CommandResult(prepared.argv, 126, f"명령을 시작하지 못했습니다: {exc}")
    return CommandResult(prepared.argv, proc.returncode, proc.stdout or "")


@dataclass(frozen=True)
class GitState:
    """감시 대상 저장소의 현재 위치와 GitHub(origin/main)와의 차이."""

    head: str = ""
    remote: str = ""
    branch: str = ""
    ref: str = "origin/main"
    behind: int = 0
    ahead: int = 0
    changed_files: tuple[str, ...] = ()

    @property
    def has_updates(self) -> bool:
        """HEAD 와 origin/main 이 다르면 새 커밋이 있다."""
        return bool(self.head) and bool(self.remote) and self.head != self.remote

    @property
    def summary(self) -> str:
        if self.has_updates:
            return (
                f"새 커밋 {self.behind}개 (HEAD {short_sha(self.head)} → {self.ref} {short_sha(self.remote)}) · "
                f"바뀐 파일 {len(self.changed_files)}개"
            )
        return f"최신 상태 (HEAD {short_sha(self.head) or '알 수 없음'})"


def _rev(output: str) -> str:
    """rev-parse 출력에서 해시만."""
    for raw in (output or "").splitlines():
        line = raw.strip()
        if line:
            return line
    return ""


def _count(output: str) -> int:
    for raw in (output or "").splitlines():
        line = raw.strip()
        if line.lstrip("-").isdigit():
            return int(line)
    return 0


def git_state(
    repo: Path | str,
    runner: Callable[..., CommandResult] = run_command,
    remote_ref: str = "origin/main",
    timeout: float = 60.0,
) -> GitState:
    """저장소의 HEAD 와 origin/main 을 비교한다 (네트워크 접속 없음 · fetch 는 따로)."""
    repo_path = str(repo)
    base = ["git", "-C", repo_path]

    head = _rev(runner([*base, "rev-parse", "HEAD"], timeout=timeout).output)
    branch = _rev(runner([*base, "rev-parse", "--abbrev-ref", "HEAD"], timeout=timeout).output)

    ref = remote_ref
    resolved = runner([*base, "rev-parse", remote_ref], timeout=timeout)
    if not resolved.ok:
        ref = "@{u}"
        resolved = runner([*base, "rev-parse", "@{u}"], timeout=timeout)
    remote = _rev(resolved.output) if resolved.ok else ""
    if not head or not remote:
        return GitState(head=head, remote="", branch=branch, ref=ref)

    behind = _count(runner([*base, "rev-list", "--count", f"HEAD..{ref}"], timeout=timeout).output)
    ahead = _count(runner([*base, "rev-list", "--count", f"{ref}..HEAD"], timeout=timeout).output)
    diff = runner([*base, "diff", "--name-only", "HEAD", ref], timeout=timeout)
    changed = tuple(line.strip() for line in (diff.output or "").splitlines() if line.strip()) if diff.ok else ()
    return GitState(
        head=head,
        remote=remote,
        branch=branch,
        ref=ref,
        behind=behind,
        ahead=ahead,
        changed_files=changed,
    )


@dataclass(frozen=True)
class WatchTarget:
    """감시할 프로젝트 한 건 (저장소 폴더 + 실제 빌드 폴더)."""

    spec: RepoSpec
    repo: Path
    project: Path

    @property
    def key(self) -> str:
        return self.spec.key

    @property
    def label(self) -> str:
        return self.spec.label


def watch_targets(scope: str, current: Optional[RepoSpec], work_dir: Path | str) -> list[WatchTarget]:
    """감시 범위에 따라 확인할 프로젝트 목록.

    - current: 화면에서 고른 프로젝트 하나 (아직 받지 않았으면 빈 목록)
    - all: 작업 폴더에 이미 받아 둔 기본 프로젝트 전부
    """
    scope = normalize_scope(scope)
    candidates: list[RepoSpec] = list(REPOS) if scope == WATCH_SCOPE_ALL else ([current] if current else [])
    targets: list[WatchTarget] = []
    for spec in candidates:
        repo = repo_dir(work_dir, spec.slug)
        if not is_git_repo(repo):
            continue
        # mobile_app/ 처럼 한 단계 아래에 앱이 있는 저장소도 그 폴더에서 빌드한다 (v1.6.3)
        project = flutter_project_in_repo(work_dir, spec.slug) or project_path(spec, work_dir)
        targets.append(WatchTarget(spec=spec, repo=repo, project=project))
    return targets


def project_kind(spec: RepoSpec, project: Path | str) -> str:
    """실제 폴더 내용까지 보고 'web' | 'flutter' | 'plain' 을 정한다."""
    folder = Path(project)
    if (
        spec.kind == "flutter"
        or (folder / "pubspec.yaml").exists()
        or find_flutter_project(folder) is not None  # mobile_app 등 하위 폴더의 Flutter 앱
    ):
        return "flutter"
    if spec.kind == "node" or (folder / "package.json").exists():
        return "web"
    return "plain"


def changed_names(changed_files: Iterable[str]) -> set[str]:
    """바뀐 파일 경로에서 파일 이름만 모은다."""
    names: set[str] = set()
    for item in changed_files or ():
        text = str(item).replace("\\", "/").rstrip("/")
        if text:
            names.add(text.rsplit("/", 1)[-1])
    return names


def needs_npm_install(
    changed_files: Iterable[str],
    project: Path | str,
    node_modules_present: Optional[bool] = None,
) -> bool:
    """package 파일이 바뀌었거나 node_modules 가 없으면 npm install 이 필요하다."""
    if node_modules_present is None:
        node_modules_present = (Path(project) / "node_modules").is_dir()
    return (not node_modules_present) or bool(changed_names(changed_files) & set(_WATCH_IMPORTANT_FILES))


def needs_pub_get(
    changed_files: Iterable[str],
    project: Path | str,
    dart_tool_present: Optional[bool] = None,
) -> bool:
    """pubspec 이 바뀌었거나 .dart_tool 이 없으면 flutter pub get 이 필요하다."""
    if dart_tool_present is None:
        dart_tool_present = (Path(project) / ".dart_tool").is_dir()
    return (not dart_tool_present) or bool(changed_names(changed_files) & set(_PUB_FILES))


@dataclass
class DeployStep:
    """무인 배포 한 단계."""

    stage: str  # npm_install | pub_get | build | flutter_build | server_restart | adb_install
    title: str
    args: list[str] = field(default_factory=list)
    cwd: str = ""
    port: Optional[int] = None
    artifact: str = ""


def watch_port(spec: RepoSpec, fallback: int = 5173) -> int:
    return int(spec.web_port or fallback)


def preview_args(spec: RepoSpec, port: Optional[int] = None, expose: bool = False) -> list[str]:
    """빌드 결과를 바로 띄우는 미리보기 서버 명령 (vite preview)."""
    target_port = watch_port(spec) if port is None else int(port)
    args = ["npm", "run", "preview", "--", "--port", str(target_port)]
    if expose:
        args += ["--host", "0.0.0.0"]
    return args


def build_deploy_plan(
    spec: RepoSpec,
    project: Path | str,
    changed_files: Iterable[str] = (),
    *,
    kind: Optional[str] = None,
    node_modules_present: Optional[bool] = None,
    dart_tool_present: Optional[bool] = None,
    expose: bool = False,
) -> list[DeployStep]:
    """새 커밋을 반영한 뒤 할 일을 순서대로 만든다 (화면·실행 없이 테스트 가능)."""
    folder = Path(project)
    resolved_kind = kind or project_kind(spec, folder)
    files = tuple(changed_files or ())
    steps: list[DeployStep] = []

    if resolved_kind == "web":
        if needs_npm_install(files, folder, node_modules_present):
            steps.append(
                DeployStep(stage="npm_install", title="패키지 설치 (npm install)", args=["npm", "install"], cwd=str(folder))
            )
        # 빌드가 먼저다. 빌드가 실패하면 아래 server_restart 는 절대 실행되지 않는다.
        steps.append(DeployStep(stage="build", title="빌드 (npm run build)", args=["npm", "run", "build"], cwd=str(folder)))
        port = watch_port(spec)
        steps.append(
            DeployStep(
                stage="server_restart",
                title=f"미리보기 서버 재시작 (포트 {port})",
                args=preview_args(spec, port, expose=expose),
                cwd=str(folder),
                port=port,
            )
        )
    elif resolved_kind == "flutter":
        if needs_pub_get(files, folder, dart_tool_present):
            steps.append(
                DeployStep(stage="pub_get", title="패키지 받기 (flutter pub get)", args=["flutter", "pub", "get"], cwd=str(folder))
            )
        apk = apk_path(folder)
        steps.append(
            DeployStep(
                stage="flutter_build",
                title="APK 만들기 (flutter build apk --release)",
                args=["flutter", "build", "apk", "--release"],
                cwd=str(folder),
                artifact=str(apk),
            )
        )
        steps.append(
            DeployStep(stage="adb_install", title="폰에 자동 설치 (adb install -r)", cwd=str(folder), artifact=str(apk))
        )
    return steps


def first_online_serial(devices: Iterable[dict[str, str]]) -> str:
    """adb 기기 목록에서 실제로 설치할 수 있는(device 상태) 기기 하나."""
    for device in devices or ():
        if device.get("state") == "device" and device.get("serial"):
            return str(device["serial"])
    return ""


@dataclass(frozen=True)
class TargetResult:
    """프로젝트 한 건의 자동 감시 결과."""

    key: str
    label: str
    status: str
    message: str
    head: str = ""
    remote: str = ""

    @property
    def failed(self) -> bool:
        return self.status in FAILED_STATUSES

    @property
    def status_text(self) -> str:
        return STATUS_LABELS.get(self.status, self.status)


@dataclass(frozen=True)
class CycleResult:
    """한 번의 확인(1회전) 결과."""

    started: float
    finished: float
    results: tuple[TargetResult, ...] = ()
    skipped: bool = False
    reason: str = ""

    @property
    def failed(self) -> list[TargetResult]:
        return [r for r in self.results if r.failed]

    @property
    def updated(self) -> list[TargetResult]:
        return [r for r in self.results if r.status in UPDATED_STATUSES]

    @property
    def ok(self) -> bool:
        return not self.skipped and not self.failed

    @property
    def summary(self) -> str:
        if self.skipped:
            return "건너뜀 — " + (self.reason or "이미 진행 중")
        if not self.results:
            return "확인한 프로젝트가 없습니다"
        parts = [f"{len(self.results)}개 확인", f"{len(self.updated)}개 반영"]
        failed = self.failed
        if failed:
            parts.append(f"{len(failed)}개 실패 — " + " / ".join(f"{r.label}: {r.message}" for r in failed))
        else:
            parts.append("실패 없음")
        return " · ".join(parts)


# ── 서버별 로그 분리 (v1.6.4) ──
#
#   예전에는 하단 `5. 진행 상황 / 로그` 한 칸에 모든 출력이 섮여,
#   서버를 둘 이상 켜면 git·빌드·서버 출력이 뒤밌혔다.
#   이제 탭(칩)마다 자기 링버퍼(기본 500줄)를 가진다.
#     [📋 작업 로그]  — git·adb·빌드·요약 (이전의 전체 로그)
#     [● 이름 :포트] — 서버마다 하나, 끝나면 [○ 이름 :포트] (닫기 가능)

LOG_TAB_JOB = "job"
LOG_TAB_JOB_TITLE = "📋 작업 로그"
LOG_TAB_LIMIT = 500  # 탭 하나가 기억하는 최대 줄 수
LOG_TAB_MAX = 8  # 동시에 둘 수 있는 서버 탭 수 (넘으면 끝난 탭부터 닫는다)
LOG_TAB_CHIP_CHARS = 20  # 칩 글자 최대 길이 (넘으면 잘라서 폭을 지킨다)


@dataclass
class LogTab:
    """로그 탭 하나 (작업 로그 또는 서버 하나)."""

    key: str
    label: str = ""
    port: Optional[int] = None
    running: bool = True
    created: float = field(default_factory=time.time)
    lines: list[tuple[int, str, str]] = field(default_factory=list)  # (seq, text, tag)
    seq: int = 0

    @property
    def title(self) -> str:
        return self.label or self.key

    def chip_text(self, width: int = LOG_TAB_CHIP_CHARS) -> str:
        """헤더에 그릴 짧은 이름 — [● ai-novel-st :8000] / [○ quick-life-tools :5173]."""
        if self.key == LOG_TAB_JOB:
            return LOG_TAB_JOB_TITLE
        mark = "●" if self.running else "○"
        name = self.title
        if self.port and f":{self.port}" not in name:
            name = f"{name} :{self.port}"
        if len(name) > width:
            name = name[: max(1, width - 1)] + "…"
        return f"{mark} {name}"


class LogTabs:
    """탭별 로그 링버퍼 모음 (화면 없이 테스트).

    - 열쇠(key) 하나에 탭 하나. 작업 로그는 항상 첫 번째에 있다.
    - 각 탭은 최근 `limit` 줄만 기억한다 (링버퍼).
    - `since()` 로 새 줄만 가져갈 수 있어 화면은 늘린 줄만 그리면 된다.
    """

    def __init__(self, limit: int = LOG_TAB_LIMIT, max_tabs: int = LOG_TAB_MAX) -> None:
        self._lock = threading.RLock()
        self._limit = max(1, int(limit))
        self._max_tabs = max(1, int(max_tabs))
        self._tabs: dict[str, LogTab] = {LOG_TAB_JOB: LogTab(key=LOG_TAB_JOB, label=LOG_TAB_JOB_TITLE)}

    # ── 탭 목록 ──
    def register(self, key: str, label: str = "", port: Optional[int] = None) -> LogTab:
        """서버 탭을 만들거나(있으면) 지금 상태로 맞춘다."""
        target = str(key or "")
        if not target or target == LOG_TAB_JOB:
            return self._tabs[LOG_TAB_JOB]
        with self._lock:
            tab = self._tabs.get(target)
            if tab is None:
                tab = LogTab(key=target, label=str(label or target), port=port if port else None)
                self._tabs[target] = tab
                self._prune()
            else:
                if label:
                    tab.label = str(label)
                if port:
                    tab.port = int(port)
                tab.running = True
            return tab

    def get(self, key: str) -> Optional[LogTab]:
        with self._lock:
            return self._tabs.get(str(key or ""))

    def tabs(self) -> list[LogTab]:
        """작업 로그 먼저, 그 다음 만든 순서의 서버 탭."""
        with self._lock:
            others = [tab for key, tab in self._tabs.items() if key != LOG_TAB_JOB]
        others.sort(key=lambda tab: (tab.created, tab.key))
        return [self._tabs[LOG_TAB_JOB], *others]

    def keys(self) -> list[str]:
        return [tab.key for tab in self.tabs()]

    def servers(self) -> list[LogTab]:
        return [tab for tab in self.tabs() if tab.key != LOG_TAB_JOB]

    # ── 쌓기 · 읽기 ──
    def append(self, key: str, text: str, tag: str = "plain") -> int:
        """한 줄을 그 탭에 넣는다 (없는 탭이면 작업 로그가 아닌 한 새로 만든다)."""
        target = str(key or LOG_TAB_JOB)
        with self._lock:
            tab = self._tabs.get(target)
            if tab is None:
                tab = LogTab(key=target, label=target)
                self._tabs[target] = tab
                self._prune()
            tab.seq += 1
            tab.lines.append((tab.seq, str(text or ""), str(tag or "plain")))
            if len(tab.lines) > self._limit:
                del tab.lines[: len(tab.lines) - self._limit]
            return tab.seq

    def since(self, key: str, seq: int = 0, limit: int = 0) -> list[tuple[int, str, str]]:
        """그 탭에서 seq 이후의 줄만 (화면이 늘어난 부분만 그릴 때)."""
        with self._lock:
            tab = self._tabs.get(str(key or ""))
            if tab is None:
                return []
            items = [item for item in tab.lines if item[0] > int(seq or 0)]
        if limit and len(items) > int(limit):
            items = items[-int(limit):]
        return items

    def lines(self, key: str, limit: int = 0) -> list[tuple[int, str, str]]:
        return self.since(key, 0, limit)

    def seq_of(self, key: str) -> int:
        with self._lock:
            tab = self._tabs.get(str(key or ""))
            return tab.seq if tab is not None else 0

    def texts(self, key: str, limit: int = 0) -> list[str]:
        return [text for _seq, text, _tag in self.lines(key, limit)]

    # ── 상태 · 정리 ──
    def mark_exited(self, key: str, code: Optional[int] = None) -> None:
        target = str(key or "")
        with self._lock:
            tab = self._tabs.get(target)
            if tab is None or not tab.running:
                return  # 이미 끝났다고 표시했다 — 종료 줄이 두 번 생기지 않는다
            tab.running = False
            if code is not None and target != LOG_TAB_JOB:
                tab.lines.append((tab.seq + 1, f"■ 서버 종료 (종료 코드 {code})", "warn"))
                tab.seq += 1

    def clear(self, key: str) -> None:
        with self._lock:
            tab = self._tabs.get(str(key or ""))
            if tab is not None:
                tab.lines.clear()
                tab.seq = 0

    def remove(self, key: str) -> None:
        """탭을 니다 (작업 로그는 닫지 않는다)."""
        target = str(key or "")
        if target == LOG_TAB_JOB:
            return
        with self._lock:
            self._tabs.pop(target, None)

    def prune(self, keep: Iterable[str] = ()) -> list[str]:
        """끝난 탭이 너무 많으면 오래된 것부터 니다."""
        keep_set = {str(item) for item in keep}
        with self._lock:
            return self._prune(keep_set)

    def _prune(self, keep: Iterable[str] = ()) -> list[str]:
        keep_set = set(keep)
        closed = [tab for tab in self._tabs.values() if tab.key != LOG_TAB_JOB and not tab.running and tab.key not in keep_set]
        closed.sort(key=lambda tab: (tab.created, tab.key))
        removed: list[str] = []
        while len([key for key in self._tabs if key != LOG_TAB_JOB]) > self._max_tabs and closed:
            victim = closed.pop(0)
            self._tabs.pop(victim.key, None)
            removed.append(victim.key)
        return removed

    def count(self) -> int:
        return len(self.servers())


def spawn_server(args: Sequence[str], cwd: Path | str, log_path: Optional[Path | str] = None) -> "subprocess.Popen[str]":
    """미리보기 서버를 백그라운드로 띄운다.

    출력은 항상 파이프로 받는다 — ServerManager 가 줄 단위로 읽어
    (1) 로그 파일에 쓰고 (2) 화면에 보내고 (3) 서버가 알려 주는 실제 주소를 찾기 때문이다.
    log_path 는 호출부 호환을 위해 받아만 두고, 파일 쓰기는 ServerManager 가 한다.
    """
    return prepare_command(list(args)).spawn(cwd=str(cwd) if cwd else None, **popen_kwargs())


_PORT_FLAGS = ("--port", "--web-port")
_DEFAULT_DEV_PORT = 5173


def port_from_args(args: Sequence[str]) -> Optional[int]:
    """명령줄에서 원하는 포트를 읽는다 (--port 5174 / --web-port 8080)."""
    items = list(args)
    for flag in _PORT_FLAGS:
        for index, item in enumerate(items):
            if item == flag and index + 1 < len(items):
                try:
                    return int(items[index + 1])
                except ValueError:
                    return None
    return None


def replace_port_arg(args: Sequence[str], port: int) -> list[str]:
    """명령줄의 포트 값을 다른 포트로 바꿔 준다 (없으면 그대로)."""
    items = [str(item) for item in args]
    for flag in _PORT_FLAGS:
        if flag in items:
            index = items.index(flag)
            if index + 1 < len(items):
                items[index + 1] = str(int(port))
                return items
    return items


def port_is_free(port: int, host: str = "127.0.0.1") -> bool:
    """지금 이 PC에서 그 포트를 쓸 수 있는지 확인한다."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((host, int(port)))
        return True
    except OSError:
        return False


def port_is_listening(port: object, host: str = "127.0.0.1", timeout: float = 0.6) -> bool:
    """그 주소:포트에 지금 TCP 로 연결되는지 — '서버가 이미 떠 있는지'를 본다 (v1.6.7).

    port_is_free 와 달리 **실제로 연결**해 본다. 윈도우는 SO_REUSEADDR 로 bind 하면
    이미 쓰는 포트에도 성공해 버려 '비었다'고 잘못 볼 수 있어, 중복 실행 판단에는 이 함수를 쓴다.
    """
    try:
        with socket.create_connection((host, int(port)), timeout=max(0.1, float(timeout))):
            return True
    except (OSError, ValueError, TypeError):
        return False


# 로컬 주소 확인은 프록시를 타면 안 된다 (PC 에 프록시 설정이 있어도 127.0.0.1 은 그대로 본다).
_LOCAL_HTTP_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http_status_code(url: str, timeout: float = 2.0) -> Optional[int]:
    """GET 한 번의 HTTP 상태 코드 (연결 실패·시간 초과면 None)."""
    try:
        request = urllib.request.Request(
            str(url),
            # User-Agent 는 HTTP 헤더라 ASCII 만 된다 (앱 이름은 한글이라 쓰면 안 된다).
            headers={"User-Agent": f"PickleLauncher/{APP_VERSION}", "Accept": "application/json, */*"},
        )
        with _LOCAL_HTTP_OPENER.open(request, timeout=max(0.2, float(timeout))) as response:
            return int(getattr(response, "status", 200) or 200)
    except urllib.error.HTTPError as exc:  # 404·500 이라도 '응답은 했다'
        return int(exc.code)
    except (urllib.error.URLError, OSError, ValueError):
        return None


BACKEND_PORT_FREE = "free"
BACKEND_PORT_RUNNING = "running"
BACKEND_PORT_BUSY = "busy"


def backend_port_state(
    port: object,
    host: str = "127.0.0.1",
    *,
    listen: Optional[Callable[[int], bool]] = None,
    status: Optional[Callable[[str], Optional[int]]] = None,
    timeout: float = 2.0,
) -> str:
    """그 포트가 비었는지(free)·우리 서버가 도는지(running)·다른 프로그램인지(busy) (v1.6.7).

    포트가 열려 있어도 `/health` 가 200 을 주면 같은 서버로 보고 **새로 켜지 않는다** —
    uvicorn 두 개가 같은 포트에 붙어 `WinError 10048` 로 죽는 일을 막는다.
    """
    number = normalize_backend_port(port)
    checker = listen or (lambda value: port_is_listening(value, host))
    if not checker(number):
        return BACKEND_PORT_FREE
    reader = status or (lambda url: http_status_code(url, timeout))
    code = reader(f"http://{host}:{number}/health")
    if code is not None and 200 <= int(code) < 300:
        return BACKEND_PORT_RUNNING
    return BACKEND_PORT_BUSY


def choose_port(
    preferred: Optional[int] = None,
    taken: Iterable[int] = (),
    is_free: Optional[Callable[[int], bool]] = None,
    attempts: int = 40,
) -> int:
    """이미 쓰는 포트(다른 프로젝트의 서버·PC의 다른 프로그램)를 피해 빈 포트를 고른다.

    5173 이 쓰이고 있으면 5174, 5175 … 순서로 처음 비어 있는 포트를 돌려준다.
    빈 포트를 끝내 못 찾으면 원하는 포트를 그대로 돌려준다 (Vite 등이 스스로 다음 포트를 잡는다).
    """
    is_free = is_free or port_is_free
    used = {int(port) for port in taken if port}
    start = int(preferred or _DEFAULT_DEV_PORT)
    for offset in range(max(1, int(attempts))):
        candidate = start + offset
        if candidate in used:
            continue
        if is_free(candidate):
            return candidate
    return start


@dataclass
class ServerProcess:
    """백그라운드로 돌고 있는 웹 서버 한 건."""

    key: str
    name: str
    proc: Optional["subprocess.Popen[str]"] = None
    port: Optional[int] = None
    fallback_url: str = ""  # 서버가 주소를 알려 주기 전까지 쓸 기본 주소
    log_path: Optional[Path] = None
    started: float = field(default_factory=time.time)
    args: tuple[str, ...] = ()
    cwd: str = ""
    last_line: str = ""
    url: str = ""  # 서버 로그에서 확인한 실제 주소
    reader: Optional[threading.Thread] = None
    # v1.6.7 — 이 실행기가 켜지 않았지만 그 포트에서 이미 돌고 있는 서버 (재사용)
    external: bool = False

    @property
    def running(self) -> bool:
        if self.external:
            # 내 프로세스가 아니라 '그 포트가 아직 살아 있는지'로 본다
            return bool(self.port) and port_is_listening(int(self.port or 0))
        try:
            return self.proc is not None and self.proc.poll() is None
        except (OSError, ValueError):  # pragma: no cover - 이미 정리된 프로세스
            return False

    @property
    def label(self) -> str:
        return self.name or self.key

    @property
    def display_url(self) -> str:
        if self.url:
            return self.url
        if self.fallback_url:
            return self.fallback_url
        return f"http://localhost:{self.port}" if self.port else ""

    @property
    def uptime_seconds(self) -> float:
        return max(0.0, time.time() - float(self.started or 0.0))

    def uptime_text(self) -> str:
        if self.external:
            return "이전부터 실행 중"
        seconds = int(self.uptime_seconds)
        if seconds < 60:
            return f"{seconds}초"
        minutes = seconds // 60
        if minutes < 60:
            return f"{minutes}분"
        return f"{minutes // 60}시간 {minutes % 60}분"

    def wait_for_url(self, timeout: float) -> str:
        """서버 로그에서 실제 주소가 나올 때까지(또는 서버가 죽을 때까지) 기다린다."""
        deadline = time.monotonic() + max(0.0, float(timeout or 0.0))
        while time.monotonic() < deadline:
            if self.url:
                return self.url
            if not self.running:
                break
            time.sleep(0.1)
        return self.url


class ServerManager:
    """여러 프로젝트의 웹 서버를 **동시에** 띄우고, 각각 따로 멈춘다.

    - 열쇠(key) 하나에 서버 하나: 같은 프로젝트를 다시 시작하면 그 서버만 새로 뜨고,
      다른 프로젝트의 서버는 건드리지 않는다.
    - 포트가 이미 쓰이고 있으면 다음 빈 포트로 띄운다 (5173 → 5174 → 5175 …).
    - 출력은 줄 단위로 읽어 (1) 로그 파일에 남기고 (2) 화면 콜백으로 보내고
      (3) 서버가 알려 주는 실제 주소(http://127.0.0.1:5173 등)를 찾아 둔다.
    """

    def __init__(
        self,
        spawn: Optional[Callable[..., "subprocess.Popen[str]"]] = None,
        clock: Callable[[], float] = time.time,
        port_free: Optional[Callable[[int], bool]] = None,
        logs: Optional[LogTabs] = None,
        tunnels: Optional["TunnelManager"] = None,
    ):
        self._spawn = spawn or spawn_server
        self._clock = clock
        self._port_free = port_free or port_is_free
        self._servers: dict[str, ServerProcess] = {}
        self._lock = threading.RLock()
        self._listeners: list[Callable[[str, Optional[ServerProcess]], None]] = []
        # 서버별 로그 탭 (v1.6.4) — 화면과 같은 객체를 본다
        self.logs = logs if logs is not None else LogTabs()
        # 서버와 함께 켜는 외부 터널(cloudflared) — 서버를 멈추면 같이 멈춘다 (v1.6.9)
        self.tunnels = tunnels

    # ── 목록 ──
    def add_listener(self, listener: Callable[[str, Optional[ServerProcess]], None]) -> None:
        """서버가 뜨고·죽고·주소를 알릴 때 부를 함수 (화면 패널 새로고침)."""
        self._listeners.append(listener)

    def _notify(self, key: str, record: Optional[ServerProcess] = None) -> None:
        for listener in list(self._listeners):
            try:
                listener(key, record)
            except Exception:  # pragma: no cover - 화면이 닫힌 뒤 등
                pass

    def get(self, key: str) -> Optional[ServerProcess]:
        with self._lock:
            return self._servers.get(str(key))

    def snapshot(self) -> list[ServerProcess]:
        """지금 살아 있는 서버만, 먼저 뜬 순서로."""
        with self._lock:
            records = list(self._servers.values())
        return sorted((record for record in records if record.running), key=lambda r: r.started)

    def is_running(self, key: str) -> bool:
        record = self.get(key)
        return bool(record is not None and record.running)

    def count(self) -> int:
        return len(self.snapshot())

    def url_of(self, key: str) -> str:
        record = self.get(key)
        return record.display_url if record is not None and record.running else ""

    def running_ports(self) -> set[int]:
        return {record.port for record in self.snapshot() if record.port}

    def choose_port(self, preferred: Optional[int] = None, attempts: int = 40) -> int:
        """다른 서버가 쓰고 있지 않은 빈 포트를 고른다."""
        return choose_port(preferred, taken=self.running_ports(), is_free=self._port_free, attempts=attempts)

    def prune(self) -> list[str]:
        """이미 끝난 서버를 목록에서 지운다."""
        with self._lock:
            dead = [key for key, record in self._servers.items() if not record.running]
            for key in dead:
                self._servers.pop(key, None)
        return dead

    def attach(self, key: str, *, port: object, name: str = "", url: str = "") -> ServerProcess:
        """이 실행기가 켜지 않은 서버(이미 그 포트에서 돌고 있음)를 목록에 붙인다 (v1.6.7).

        포트 중복 방지로 기존 서버를 재사용할 때, [실행 중인 서버] 카드(열기·폰 주소·QR)를
        그대로 쓰기 위해 등록한다. 프로세스는 우리 것이 아니라 ‘중지’는 목록에서만 뺀다.
        """
        number = normalize_backend_port(port)
        record = ServerProcess(
            key=str(key),
            name=name or str(key),
            proc=None,
            port=number,
            fallback_url=url or f"http://127.0.0.1:{number}",
            external=True,
        )
        with self._lock:
            self._servers[str(key)] = record
        self.logs.register(str(key), label=name or str(key), port=number)
        self._notify(str(key), record)
        return record

    # ── 시작 ──
    def start(
        self,
        key: str,
        args: Sequence[str],
        cwd: Path | str,
        *,
        name: str = "",
        port: Optional[int] = None,
        log_path: Optional[Path | str] = None,
        url: str = "",
        on_log: Optional[Callable[[str, ServerProcess], None]] = None,
        on_url: Optional[Callable[[str, ServerProcess], None]] = None,
        on_exit: Optional[Callable[[ServerProcess], None]] = None,
        grace: float = 0.0,
    ) -> tuple[bool, str]:
        """서버를 새로 띄운다 (같은 열쇠의 이전 서버만 정리하고, 다른 서버는 그대로 둔다)."""
        key = str(key or "")
        items = [str(item) for item in args]
        requested = port if port is not None else port_from_args(items)
        # 같은 프로젝트의 이전 서버를 먼저 정리한다 (그 서버가 쓰던 포트는 다시 쓸 수 있다).
        self.stop(key)
        chosen = self.choose_port(requested) if requested is not None else None
        if chosen is not None:
            items = replace_port_arg(items, chosen)

        try:
            proc = self._spawn(items, str(cwd), log_path)
        except OSError as exc:
            return False, f"서버를 시작하지 못했습니다: {exc}"

        record = ServerProcess(
            key=key,
            name=name or key,
            proc=proc,
            port=chosen,
            fallback_url=url or "",
            log_path=Path(log_path) if log_path else None,
            started=float(self._clock()),
            args=tuple(items),
            cwd=str(cwd),
        )
        with self._lock:
            self._servers[key] = record

        # 이 서버 전용 로그 탭을 만들고, 지금부터 오는 모든 출력을 그 탭에 쌓는다 (v1.6.4)
        self.logs.register(key, label=name or key, port=chosen)

        record.reader = threading.Thread(
            target=self._pump,
            args=(record, on_log, on_url, on_exit),
            name=f"server-{key}",
            daemon=True,
        )
        record.reader.start()

        if grace > 0:
            time.sleep(grace)
            if not record.running:
                self.stop(key)
                return False, f"서버가 바로 종료됐습니다 (종료 코드 {proc.poll()}) · 로그: {log_path or '없음'}"

        self._notify(key, record)
        port_text = f" (포트 {chosen})" if chosen else ""
        return True, f"서버를 백그라운드로 실행했습니다{port_text}"

    def restart(
        self,
        key: str,
        args: Sequence[str],
        cwd: Path | str,
        log_path: Optional[Path | str] = None,
        grace: float = 0.8,
        name: str = "",
        port: Optional[int] = None,
    ) -> tuple[bool, str]:
        """기존 서버를 정리하고 새 빌드를 띄운다.

        grace 초 동안 기다려 프로세스가 바로 죽지 않았는지 확인한다
        (예: preview 스크립트가 없는 프로젝트).
        """
        ok, message = self.start(
            key, args, cwd, name=name, port=port, log_path=log_path, grace=grace
        )
        if not ok:
            return False, message
        record = self.get(key)
        shown = record.port if record is not None else port
        return True, "미리보기 서버 재시작 완료" + (f" (포트 {shown})" if shown else "")

    # ── 정지 ──
    def stop(self, key: str) -> None:
        """이 프로젝트의 서버 하나만 멈춘다 (다른 서버는 계속 실행)."""
        with self._lock:
            record = self._servers.pop(str(key), None)
        if record is None:
            return
        self.logs.mark_exited(str(key), record.proc.poll() if record.proc is not None else None)
        if record.proc is not None:  # 재사용한 남의 서버는 프로세스를 건드리지 않는다 (v1.6.7)
            try:
                kill_tree(record.proc)
            except OSError:  # pragma: no cover - 이미 끝난 프로세스
                pass
        # 이 서버에 붙여 둔 외부 터널도 함께 정리한다 (v1.6.9) — 터널은 이 실행기가 켠 것이다
        if self.tunnels is not None:
            self.tunnels.stop(str(key))
        self._notify(str(key), record)

    def stop_all(self) -> None:
        for key in [record.key for record in self.snapshot()] + list(self._servers):
            self.stop(key)

    # ── 출력 읽기 ──
    def _pump(
        self,
        record: ServerProcess,
        on_log: Optional[Callable[[str, ServerProcess], None]],
        on_url: Optional[Callable[[str, ServerProcess], None]],
        on_exit: Optional[Callable[[ServerProcess], None]],
    ) -> None:
        stream = getattr(record.proc, "stdout", None)
        if stream is not None:
            try:
                for raw in stream:
                    line = clean_output_line(raw)
                    if not line:
                        continue
                    record.last_line = line
                    self._write_log(record, line)
                    self.logs.append(record.key, line, "plain")
                    if not record.url:
                        detected = detect_server_url(line)
                        if detected:
                            record.url = detected
                            self._write_log(record, "[실제 실행 주소] " + detected)
                            self.logs.append(record.key, "[실제 실행 주소] " + detected, "info")
                            self._notify(record.key, record)
                            if on_url is not None:
                                try:
                                    on_url(detected, record)
                                except Exception:  # pragma: no cover - 화면이 닫힘
                                    pass
                    if on_log is not None:
                        try:
                            on_log(line, record)
                        except Exception:  # pragma: no cover - 화면이 닫힘
                            pass
            except (OSError, ValueError):  # pragma: no cover - 파이프가 먼저 닫힘
                pass

        # 프로세스가 끝날 때까지 기다렸다가 화면에 알린다 (다른 서버는 그대로).
        while record.running:
            time.sleep(0.4)
        code = record.proc.poll() if record.proc is not None else None
        self._write_log(record, f"■ 서버 종료 (종료 코드 {code})")
        self.logs.mark_exited(record.key, code)
        if on_exit is not None:
            try:
                on_exit(record)
            except Exception:  # pragma: no cover
                pass
        self._notify(record.key, record)

    @staticmethod
    def _write_log(record: ServerProcess, line: str) -> None:
        if record.log_path is None:
            return
        try:
            record.log_path.parent.mkdir(parents=True, exist_ok=True)
            with record.log_path.open("a", encoding="utf-8") as handle:
                handle.write(f"[{time.strftime('%H:%M:%S')}] {line}\n")
        except OSError:  # pragma: no cover - 디스크 문제
            pass


class AutoWatcher:
    """GitHub 자동 감시 + 무인 배포 엔진.

    tick() 한 번이 '확인 1회전'이다. 화면은 타이머로 tick() 을 부르기만 하고,
    같은 순간에 여러 번 불려도 Lock 으로 한 번만 실제 실행된다.
    """

    def __init__(
        self,
        targets_provider: Callable[[], Iterable[WatchTarget]],
        *,
        log: Optional[AutoWatchLog] = None,
        emit: Optional[Callable[[str, str], None]] = None,
        runner: Callable[..., CommandResult] = run_command,
        adb: Optional[Callable[[], tuple[list[dict[str, str]], str]]] = None,
        servers: Optional[ServerManager] = None,
        clock: Callable[[], float] = time.time,
        interval_minutes: object = DEFAULT_WATCH_INTERVAL,
        expose: bool = False,
    ):
        self.targets_provider = targets_provider
        self.log = log
        self._emit = emit
        self.runner = runner
        self.adb = adb or adb_devices
        self.servers = servers if servers is not None else ServerManager()
        self.clock = clock
        self.interval_minutes = normalize_interval(interval_minutes)
        self.expose = bool(expose)  # 미리보기 서버를 0.0.0.0 에 바인딩 (폰에서도 열기)
        self._cycle_lock = threading.Lock()
        self._busy = False
        self._stop_event = threading.Event()
        self.last_result: Optional[CycleResult] = None
        self.last_checked: Optional[float] = None

    # ── 상태 ──
    @property
    def is_busy(self) -> bool:
        return self._busy

    def stop(self) -> None:
        self._stop_event.set()

    def resume(self) -> None:
        self._stop_event.clear()

    def close(self) -> None:
        self.stop()
        self.servers.stop_all()

    # ── 기록 ──
    def _record(self, message: str, tag: str = "plain") -> None:
        line = ""
        if self.log is not None:
            try:
                line = self.log.write(message, self.clock())
            except OSError:  # pragma: no cover - 디스크 문제
                line = ""
        if self._emit is not None:
            self._emit(line or message, tag)

    def _notify(self, message: str, tag: str = "plain") -> None:
        if self._emit is not None:
            self._emit(message, tag)

    def _server_log_path(self, target: WatchTarget) -> Optional[Path]:
        if self.log is None:
            return None
        return self.log.path.parent / f"server-{target.key}.log"

    # ── 1회전 ──
    def tick(self) -> CycleResult:
        """확인 1회전. 이미 진행 중이면 skipped=True 로 바로 돌아온다."""
        started = float(self.clock())
        if not self._cycle_lock.acquire(blocking=False):
            result = CycleResult(
                started=started,
                finished=started,
                skipped=True,
                reason="이미 확인·배포가 진행 중이라 이번 차례는 건너뜁니다.",
            )
            self._notify("⚠ " + result.reason, "warn")
            return result

        self._busy = True
        try:
            results: list[TargetResult] = []
            try:
                targets = list(self.targets_provider())
            except Exception as exc:  # 설정·경로 문제
                targets = []
                self._record(f"감시 대상 확인 실패: {exc}", "err")
                results.append(TargetResult(key="-", label="감시 대상", status="error", message=str(exc)))

            if targets:
                self._record(
                    f"자동 감시 확인 시작 — {len(targets)}개 프로젝트 · 주기 {self.interval_minutes}분",
                    "step",
                )
            elif not results:
                self._record("작업 폴더에 받아 둔 프로젝트가 없어 확인할 것이 없습니다. 먼저 [최신 코드만 받기]를 실행해 주세요.")
                results.append(
                    TargetResult(key="-", label="감시 대상", status="no-targets", message="받아 둔 프로젝트가 없습니다")
                )

            for target in targets:
                if self._stop_event.is_set():
                    self._record("자동 감시가 꺼져 이번 확인을 여기서 마칩니다.", "warn")
                    break
                results.append(self.check_and_deploy(target))

            finished = float(self.clock())
            result = CycleResult(started=started, finished=finished, results=tuple(results))
            self.last_result = result
            self.last_checked = finished
            self._record("확인 결과 — " + result.summary, "ok" if result.ok else "warn")
            return result
        finally:
            self._busy = False
            self._cycle_lock.release()

    # ── 프로젝트 한 건 ──
    def check_and_deploy(self, target: WatchTarget) -> TargetResult:
        label = target.label
        self._record(f"확인: {label} ({target.repo})")

        fetch = self.runner(["git", "-C", str(target.repo), "fetch", "origin", "main", "--quiet"], timeout=GIT_FETCH_TIMEOUT)
        if not fetch.ok:
            message = f"GitHub 확인 실패 — {fetch.reason}"
            self._record(f"{label}: {message} (인터넷 연결·비공개 저장소 인증을 확인해 주세요)", "err")
            return TargetResult(key=target.key, label=label, status="fetch-failed", message=message)

        state = git_state(target.repo, runner=self.runner)
        if not state.has_updates:
            self._record(f"{label}: {state.summary}")
            return TargetResult(
                key=target.key, label=label, status="up-to-date", message=state.summary, head=state.head, remote=state.remote
            )

        self._record(f"{label}: 새 커밋 발견 — {state.summary}", "step")
        pull = self.runner(
            ["git", "-C", str(target.repo), "pull", "--ff-only", "origin", "main"],
            timeout=GIT_PULL_TIMEOUT,
        )
        if not pull.ok:
            message = f"코드 받기 실패 — {pull.reason}"
            self._record(
                f"{label}: {message} (PC에서 직접 고친 파일이 있으면 자동 배포를 멈춥니다. 'git status'로 확인해 주세요)",
                "err",
            )
            return TargetResult(
                key=target.key, label=label, status="pull-failed", message=message, head=state.head, remote=state.remote
            )
        self._record(f"{label}: 최신 코드 반영 완료 (git pull --ff-only)", "ok")

        return self._deploy(target, state)

    def _deploy(self, target: WatchTarget, state: GitState) -> TargetResult:
        label = target.label
        kind = project_kind(target.spec, target.project)
        plan = build_deploy_plan(target.spec, target.project, state.changed_files, kind=kind, expose=self.expose)

        if not plan:
            self._record(f"{label}: 코드만 최신으로 받았습니다 (자동 빌드 단계 없음)", "ok")
            return TargetResult(
                key=target.key,
                label=label,
                status="updated",
                message="코드만 갱신 (빌드 없음)",
                head=state.head,
                remote=state.remote,
            )

        server_note = ""
        for step in plan:
            if self._stop_event.is_set():
                self._record(f"{label}: 자동 감시가 꺼져 배포를 중단했습니다.", "warn")
                return TargetResult(
                    key=target.key, label=label, status="updated", message="중간에 감시가 꺼져 배포를 멈췄습니다", head=state.head, remote=state.remote
                )

            if step.stage in ("npm_install", "pub_get"):
                self._record(f"{label}: {step.title} …")
                result = self.runner(step.args, cwd=step.cwd, timeout=NPM_INSTALL_TIMEOUT)
                if not result.ok:
                    message = f"{step.title} 실패 — {result.reason}"
                    self._record(f"{label}: {message}", "err")
                    return TargetResult(
                        key=target.key, label=label, status="install-failed", message=message, head=state.head, remote=state.remote
                    )
                self._record(f"{label}: {step.title} 완료", "ok")
                continue

            if step.stage in ("build", "flutter_build"):
                self._record(f"{label}: {step.title} 시작 — 빌드가 끝날 때까지 기존 서버는 그대로 둡니다.")
                timeout = FLUTTER_BUILD_TIMEOUT if step.stage == "flutter_build" else NPM_BUILD_TIMEOUT
                result = self.runner(step.args, cwd=step.cwd, timeout=timeout)
                if not result.ok:
                    message = f"빌드 실패 — {result.reason}"
                    detail = last_lines(result.output, 5)
                    self._record(
                        f"{label}: {message}" + (f" · 기존 서버는 계속 실행 중입니다 (그대로 둡니다)." if kind == "web" else "")
                        + (f" · 마지막 출력: {detail}" if detail else ""),
                        "err",
                    )
                    return TargetResult(
                        key=target.key, label=label, status="build-failed", message=message, head=state.head, remote=state.remote
                    )
                self._record(f"{label}: {step.title} 성공", "ok")
                continue

            if step.stage == "server_restart":
                was_running = self.servers.is_running(target.key)
                ok, message = self.servers.restart(target.key, step.args, step.cwd, self._server_log_path(target))
                if not ok:
                    # preview 스크립트가 없는 프로젝트는 개발 서버로 대신 띄운다.
                    dev_args = ["npm", "run", "dev"] + (["--", "--port", str(step.port)] if step.port else [])
                    if self.expose:
                        dev_args += ["--host", "0.0.0.0"]
                    self._record(f"{label}: {message} → 개발 서버(npm run dev)로 다시 시도합니다.", "warn")
                    ok, message = self.servers.restart(target.key, dev_args, step.cwd, self._server_log_path(target))
                if not ok:
                    self._record(f"{label}: {message}", "err")
                    return TargetResult(
                        key=target.key, label=label, status="error", message=message, head=state.head, remote=state.remote
                    )
                server_note = ("기존 서버 재시작" if was_running else "새 빌드로 서버 시작") + f" · {message}"
                self._record(f"{label}: {server_note} — {target.spec.web_url or ''}", "ok")
                continue

            if step.stage == "adb_install":
                devices, error = self.adb()
                serial = first_online_serial(devices)
                if not serial:
                    note = error or "연결된 안드로이드 기기가 없습니다."
                    message = f"APK 생성 완료 · {note}"
                    self._record(
                        f"{label}: {message} (폰을 USB로 연결해 두면 다음 확인 때 자동 설치합니다) — {step.artifact}",
                        "warn",
                    )
                    return TargetResult(
                        key=target.key, label=label, status="build-only", message=message, head=state.head, remote=state.remote
                    )
                if not Path(step.artifact).exists():
                    message = f"빌드 결과물(APK)을 찾을 수 없습니다: {step.artifact}"
                    self._record(f"{label}: {message}", "err")
                    return TargetResult(
                        key=target.key, label=label, status="error", message=message, head=state.head, remote=state.remote
                    )
                self._record(f"{label}: 폰({serial})에 설치 중 …")
                result = self.runner(
                    ["adb", *serial_args(serial), "install", "-r", step.artifact],
                    cwd=step.cwd,
                    timeout=ADB_INSTALL_TIMEOUT,
                )
                if not result.ok:
                    message = f"폰 설치 실패 — {result.reason}"
                    self._record(f"{label}: {message}", "err")
                    return TargetResult(
                        key=target.key, label=label, status="install-failed", message=message, head=state.head, remote=state.remote
                    )
                self._record(f"{label}: 폰({serial})에 설치 완료", "ok")
                return TargetResult(
                    key=target.key,
                    label=label,
                    status="updated",
                    message=f"APK 빌드 후 {serial}에 설치 완료",
                    head=state.head,
                    remote=state.remote,
                )

            self._record(f"{label}: 알 수 없는 배포 단계를 건너뜁니다: {step.stage}", "warn")

        message = "자동 업데이트 완료" + (f" · {server_note}" if server_note else "")
        self._record(f"{label}: {message}", "ok")
        return TargetResult(
            key=target.key, label=label, status="updated", message=message, head=state.head, remote=state.remote
        )


# ──────────────────────────────────────────────────────────────
# 7. 실행기 스스로 업데이트 (Self-Update)
#
#     [🔄 런처 업데이트] 한 번이면 GitHub(main)의 tools/pickle-launcher 최신 파일을
#     받아 버전을 비교하고, 새 버전이면 이 실행기 파일들을 제자리에서 바꿔 다시 실행한다.
#     - 받는 길은 두 가지: git(sparse clone) → 안 되면 원본 파일 다운로드
#     - 새 파일이 고장났으면 덮어쓰지 않는다 (문법 검사 → 백업 → 교체 → 실패 시 되돌림)
# ──────────────────────────────────────────────────────────────

LAUNCHER_REPO = "Kinam80/insight-now-app"
LAUNCHER_REPO_DIR = "tools/pickle-launcher"
LAUNCHER_FILES: tuple[str, ...] = ("pickle_launcher.py", "실행하기.bat", "run.bat", "README.md")
LAUNCHER_VERSION_RE = re.compile(r'^APP_VERSION\s*=\s*"([0-9][0-9A-Za-z.+-]*)"', re.MULTILINE)


def parse_app_version(text: str) -> str:
    """파이썬 소스에서 APP_VERSION 값을 읽는다."""
    match = LAUNCHER_VERSION_RE.search(text or "")
    return match.group(1) if match else ""


def version_key(text: str) -> tuple[int, ...]:
    """'1.3.10' → (1, 3, 10). 숫자가 아닌 부분을 만나면 거기서 끊는다."""
    numbers: list[int] = []
    for piece in re.split(r"[.+-]", (text or "").strip()):
        if not piece.isdigit():
            break
        numbers.append(int(piece))
    return tuple(numbers)


def is_newer_version(remote: str, current: str = APP_VERSION) -> bool:
    """remote 가 current 보다 새 버전인지 (1.3.10 > 1.3.9).

    버전을 읽지 못하면 False — 확인되지 않은 파일로 덮어쓰지 않는다.
    """
    remote_key, current_key = version_key(remote), version_key(current)
    if not remote_key or not current_key:
        return False
    return remote_key > current_key


@dataclass
class LauncherUpdate:
    """업데이트 확인 결과 한 건."""

    current: str = APP_VERSION
    remote: str = ""
    files: dict[str, bytes] = field(default_factory=dict)
    method: str = ""  # "git" | "http"
    error: str = ""

    @property
    def available(self) -> bool:
        return bool(self.files) and is_newer_version(self.remote, self.current)

    @property
    def status_text(self) -> str:
        if self.error:
            return "업데이트를 확인하지 못했습니다 — " + self.error
        if not self.remote:
            return "받은 파일에서 버전을 읽지 못했습니다."
        if self.available:
            return f"새 버전 v{self.remote} 이 있습니다 (지금 v{self.current})."
        return f"이미 최신 버전(v{self.current})입니다."


def launcher_raw_url(name: str, slug: str = LAUNCHER_REPO, folder: str = LAUNCHER_REPO_DIR) -> str:
    """GitHub 원본(raw) 파일 주소 (한글 파일명은 퍼센트 인코딩)."""
    from urllib.parse import quote

    return f"https://raw.githubusercontent.com/{slug}/main/{folder}/{quote(name)}"


def http_get_bytes(url: str, timeout: float = 30.0) -> bytes:
    import urllib.request

    request = urllib.request.Request(
        url,
        headers={"User-Agent": f"PickleLauncher/{APP_VERSION}", "Cache-Control": "no-store"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - 고정된 GitHub 주소
        return response.read()


def fetch_launcher_files_via_git(
    tmp_dir: Path | str,
    runner: Optional[Callable[..., "CommandResult"]] = None,
    slug: str = LAUNCHER_REPO,
    folder: str = LAUNCHER_REPO_DIR,
    files: Sequence[str] = LAUNCHER_FILES,
) -> dict[str, bytes]:
    """git 으로 도구 폴더만 받아 온다 (공개·비공개 저장소 모두, 기존 git 로그인 그대로)."""
    run = runner or run_command
    clone_dir = Path(tmp_dir) / "insight-now-app"
    shutil.rmtree(clone_dir, ignore_errors=True)
    clone = run(
        [
            "git",
            "clone",
            "--depth",
            "1",
            "--filter=blob:none",
            "--sparse",
            f"https://github.com/{slug}.git",
            str(clone_dir),
        ],
        timeout=300,
    )
    if not clone.ok:
        raise LauncherError("git 으로 받지 못했습니다: " + clone.reason)
    checkout = run(["git", "-C", str(clone_dir), "sparse-checkout", "set", folder], timeout=120)
    if not checkout.ok:
        raise LauncherError("필요한 폴더만 꺼내지 못했습니다: " + checkout.reason)

    base = clone_dir / folder
    collected: dict[str, bytes] = {}
    for name in files:
        path = base / name
        if path.is_file():
            collected[name] = path.read_bytes()
    if "pickle_launcher.py" not in collected:
        raise LauncherError("받은 폴더에 pickle_launcher.py 가 없습니다.")
    return collected


def download_launcher_files(
    downloader: Optional[Callable[[str], bytes]] = None,
    slug: str = LAUNCHER_REPO,
    folder: str = LAUNCHER_REPO_DIR,
    files: Sequence[str] = LAUNCHER_FILES,
) -> dict[str, bytes]:
    """GitHub 원본 주소에서 파일을 직접 받는다 (git 이 없거나 실패했을 때)."""
    fetch = downloader or http_get_bytes
    collected: dict[str, bytes] = {}
    for name in files:
        collected[name] = fetch(launcher_raw_url(name, slug=slug, folder=folder))
    if "pickle_launcher.py" not in collected:
        raise LauncherError("pickle_launcher.py 를 받지 못했습니다.")
    return collected


def check_launcher_update(
    runner: Optional[Callable[..., "CommandResult"]] = None,
    downloader: Optional[Callable[[str], bytes]] = None,
    tmp_dir: Optional[Path | str] = None,
    current: str = APP_VERSION,
    slug: str = LAUNCHER_REPO,
    folder: str = LAUNCHER_REPO_DIR,
) -> LauncherUpdate:
    """GitHub(main)의 실행기 파일을 받아 지금 버전과 비교한다. 실패해도 예외를 던지지 않는다."""
    errors: list[str] = []
    files: dict[str, bytes] = {}
    method = ""
    temp_root = Path(tmp_dir) if tmp_dir is not None else Path(tempfile.mkdtemp(prefix="pickle-launcher-update-"))
    try:
        files = fetch_launcher_files_via_git(temp_root, runner=runner, slug=slug, folder=folder)
        method = "git"
    except Exception as exc:  # git 이 없거나 저장소가 막혔으면 다운로드로
        errors.append("git: " + str(exc))
        try:
            files = download_launcher_files(downloader=downloader, slug=slug, folder=folder)
            method = "다운로드"
        except Exception as exc2:
            errors.append("다운로드: " + str(exc2))
            return LauncherUpdate(current=current, error=" / ".join(errors))

    text = (files.get("pickle_launcher.py") or b"").decode("utf-8", "replace")
    return LauncherUpdate(current=current, remote=parse_app_version(text), files=files, method=method)


@dataclass
class UpdateInstall:
    """업데이트 설치 결과."""

    paths: tuple[Path, ...] = ()
    backup_dir: Optional[Path] = None
    version: str = ""


def install_launcher_update(
    files: Mapping[str, bytes],
    target_dir: Optional[Path | str] = None,
    backup_dir: Optional[Path | str] = None,
    names: Sequence[str] = LAUNCHER_FILES,
) -> UpdateInstall:
    """받은 파일로 실행기 폴더를 덮어쓴다.

    - 새 pickle_launcher.py 가 문법에 맞는지 먼저 확인한다 (고장난 파일로 덮어쓰지 않는다)
    - 바꿀 파일은 임시 폴더에 원본을 백업하고, 중간에 실패하면 전부 되돌린다
    """
    target = Path(target_dir) if target_dir is not None else Path(__file__).resolve().parent
    target.mkdir(parents=True, exist_ok=True)
    backup_root = Path(backup_dir) if backup_dir is not None else Path(tempfile.mkdtemp(prefix="pickle-launcher-backup-"))
    backup_root.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")

    payload = {name: files[name] for name in names if name in files}
    if not payload:
        raise LauncherError("받은 파일이 없습니다.")
    if "pickle_launcher.py" in payload:
        try:
            compile(payload["pickle_launcher.py"].decode("utf-8"), "pickle_launcher.py", "exec")
        except (SyntaxError, UnicodeDecodeError) as exc:
            raise LauncherError(f"받은 pickle_launcher.py 가 올바른 파이썬 파일이 아닙니다: {exc}")
    version = parse_app_version((payload.get("pickle_launcher.py") or b"").decode("utf-8", "replace"))

    originals: list[tuple[Path, Optional[bytes]]] = []
    written: list[Path] = []
    temporary: Optional[Path] = None
    try:
        for name, data in payload.items():
            path = target / name
            previous = path.read_bytes() if path.is_file() else None
            if previous is not None:  # 원본은 임시 폴더에 잠깐 남겨 둔다
                (backup_root / f"{name}.{stamp}.bak").write_bytes(previous)
            originals.append((path, previous))
            temporary = target / (name + ".new")
            temporary.write_bytes(data)
            os.replace(temporary, path)
            temporary = None
            written.append(path)
    except OSError as exc:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
        for path, previous in reversed(originals):
            try:
                if previous is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(previous)
            except OSError:
                pass
        raise LauncherError(
            "파일을 바꾸지 못했습니다: " + str(exc) + "\n"
            "실행기가 놓인 폴더에 쓸 수 있는 권한이 있는지 확인해 주세요. (예: Program Files 안이면 안 됩니다)"
        )
    return UpdateInstall(paths=tuple(written), backup_dir=backup_root, version=version)


def relaunch_python(python: str, os_name: Optional[str] = None) -> str:
    """업데이트 뒤 다시 실행할 파이썬 — 윈도우에서는 검은 창이 안 뜨는 pythonw 를 먼저 본다."""
    os_name = os_name or os.name
    if os_name == "nt" and python.lower().endswith("python.exe"):
        candidate = python[: -len("python.exe")] + "pythonw.exe"
        if Path(candidate).is_file():
            return candidate
    return python


def relaunch_args(target_dir: Optional[Path | str] = None) -> list[str]:
    """업데이트 뒤 실행기를 다시 띄울 인자."""
    base = Path(target_dir) if target_dir is not None else Path(__file__).resolve().parent
    return [relaunch_python(sys.executable), str(base / "pickle_launcher.py")]


# ──────────────────────────────────────────────────────────────
# 8. 내 프로젝트 목록 (한 번 실행한 프로젝트를 골라서 바로 업데이트)
#
#     config.json 의 "projects" 에 남긴다:
#       {name, slug, repo_url, target_dir, mode, last_updated_at}
#     같은 폴더 + 같은 저장소는 한 줄로 보고 시각만 새로 고친다.
# ──────────────────────────────────────────────────────────────

PROJECT_MODE_LABELS: dict[str, str] = {
    "android": "🔌 USB 폰 설치",
    "web": "🌐 PC 웹",
    "backend": "🖥️ PC 서버",
    "sync": "🔄 코드 받기",
    "check": "🛠️ 점검",
    "export": "📦 APK 파일 만들기",
}
PROJECT_FIELDS = ("name", "slug", "repo_url", "target_dir", "mode", "last_updated_at")
MAX_SAVED_PROJECTS = 30


def spec_for_slug(slug: str) -> RepoSpec:
    """저장소 이름으로 프로젝트 사양을 찾는다 (모르는 저장소는 직접 입력 사양)."""
    wanted = (slug or "").strip().lower()
    for spec in REPOS:
        if spec.slug.lower() == wanted:
            return spec
    return custom_spec(slug)


def normalize_project(raw: object) -> Optional[dict[str, str]]:
    """저장된 한 줄을 믿을 수 있는 모양으로 정리한다. 쓸 수 없으면 None."""
    if not isinstance(raw, dict):
        return None
    entry = {key: str(raw.get(key) or "") for key in PROJECT_FIELDS}
    if not entry["target_dir"] or not entry["slug"]:
        return None
    entry["name"] = entry["name"] or entry["slug"].split("/")[-1]
    entry["repo_url"] = entry["repo_url"] or clone_url(entry["slug"])
    if entry["mode"] not in PROJECT_MODE_LABELS:
        entry["mode"] = "sync"
    return entry


def project_identity(entry: Mapping[str, str]) -> str:
    """같은 폴더의 같은 저장소인지 판단하는 열쇠 (경로 대소문자·끝 구분자 무시)."""
    folder = str(entry.get("target_dir") or "").replace("\\", "/").rstrip("/").lower()
    return f"{str(entry.get('slug') or '').lower()}|{folder}"


def load_projects(config: Mapping[str, object]) -> list[dict[str, str]]:
    """설정에서 프로젝트 목록을 읽는다 (깨진 줄·중복은 버린다)."""
    raw = config.get("projects")
    items: list[dict[str, str]] = []
    if not isinstance(raw, (list, tuple)):
        return items
    seen: set[str] = set()
    for item in raw:
        entry = normalize_project(item)
        if entry is None:
            continue
        identity = project_identity(entry)
        if identity in seen:
            continue
        seen.add(identity)
        items.append(entry)
        if len(items) >= MAX_SAVED_PROJECTS:
            break
    return items


def record_project(
    config: dict[str, object],
    *,
    name: str,
    slug: str,
    target_dir: Path | str,
    mode: str,
    repo_url: str = "",
    at: Optional[float] = None,
) -> list[dict[str, str]]:
    """실행·설치한 프로젝트를 목록 맨 앞에 남긴다 (같은 폴더·저장소는 시각만 새로)."""
    when = time.time() if at is None else at
    entry = normalize_project(
        {
            "name": name,
            "slug": slug,
            "repo_url": repo_url or clone_url(slug),
            "target_dir": str(Path(str(target_dir)).expanduser()),
            "mode": mode,
            "last_updated_at": time.strftime("%Y-%m-%d %H:%M", time.localtime(when)),
        }
    )
    if entry is None:
        return load_projects(config)
    identity = project_identity(entry)
    items = [item for item in load_projects(config) if project_identity(item) != identity]
    items.insert(0, entry)
    config["projects"] = items[:MAX_SAVED_PROJECTS]
    return list(items[:MAX_SAVED_PROJECTS])


def remove_project(config: dict[str, object], entry: Mapping[str, str]) -> list[dict[str, str]]:
    """목록에서 한 줄을 지운다."""
    identity = project_identity(entry)
    items = [item for item in load_projects(config) if project_identity(item) != identity]
    config["projects"] = items
    return items


def project_steps(
    entry: Mapping[str, str],
    device: Optional[str] = None,
    expose: bool = False,
    *,
    export_dir: str = "",
    telegram: bool = False,
) -> list[Step]:
    """목록 한 줄의 [🔄 업데이트]가 실행할 작업 (폴더·저장소를 다시 고를 필요 없음).

    mode="export" 는 [📦 APK 파일 만들기] — 폰 리모콘에서도 같은 일을 한다 (v1.6.10).
    """
    slug = str(entry.get("slug") or "")
    raw_dir = str(entry.get("target_dir") or "")
    if not slug or not raw_dir:
        raise LauncherError("저장된 프로젝트 정보가 올바르지 않습니다.")
    spec = spec_for_slug(slug)
    mode = str(entry.get("mode") or "sync")
    if mode == "check":  # 점검은 업데이트 대상이 아니다 → 코드 받기로 대신한다
        mode = "sync"
    if mode == "export":
        return build_export_steps(
            spec,
            Path(raw_dir).expanduser(),
            export_dir=export_dir,
            telegram=bool(telegram),
        )
    return build_steps(mode, spec, Path(raw_dir).expanduser(), device=device, expose=expose)


def project_without_device_steps(steps: Sequence[Step]) -> list[Step]:
    """연결된 폰이 없을 때: adb 설치 단계를 빼고 APK 만 만든다."""
    kept = [step for step in steps if not (step.args and str(step.args[0]).lower() == "adb")]
    kept.append(
        Step(
            kind="note",
            title="기기 없음",
            note="연결된 폰이 없어 APK 만 만들었습니다. 폰을 USB 로 연결한 뒤 [🔄 업데이트]를 다시 누르면 설치됩니다.",
        )
    )
    return kept


# ──────────────────────────────────────────────────────────────
# 8-B. 모바일 웹 리모콘 (v1.5.0)
#
#   집 밖(5G/LTE · Tailscale VPN)에서 폰 브라우저로 PC의 실행기를 조작한다.
#   - 표준 라이브러리(http.server)만 쓰는 경량 HTTP 서버 — pip install 없음
#   - PIN 하나로 로그인 → 세션 쿠키(HttpOnly · SameSite=Lax) 또는 Bearer 토큰
#   - 연속 5회 실패면 1분 쿨다운(429), 허용된 동작만 실행 (임의 셸 명령 불가)
#   - [폰에서 열기] 주소는 '폰이 이 페이지에 접속한 호스트'(예: Tailscale 100.x)로 만든다
#   - 개발 서버(Vite · Flutter web)는 모바일 리모콘이 켜져 있으면 0.0.0.0 에 바인딩
# ──────────────────────────────────────────────────────────────

MOBILE_DEFAULT_PORT = 8765
MOBILE_PORT_ATTEMPTS = 10  # 8765 가 쓰이면 8766, 8767 … 순서로 시도
MOBILE_PIN_DIGITS = 6
MOBILE_PIN_MIN_DIGITS = 4
MOBILE_PIN_MAX_DIGITS = 8
MOBILE_SESSION_SECONDS = 12 * 3600
MOBILE_MAX_FAILURES = 5
MOBILE_LOCK_SECONDS = 60
MOBILE_COOKIE_NAME = "pickle_remote_session"
MOBILE_CSRF_HEADER = "X-Pickle-Remote"
MOBILE_MAX_BODY = 64 * 1024
# 폰 요청 하나를 화면(Tk) 스레드가 처리해 줄 때까지 기다리는 최대 시간 (v1.6.15)
#   화면이 응답하지 않아도 이 시간이 지나면 폰에 반드시 답을 준다 — 예전에는 20초를 기다린 뒤였고,
#   그 사이 폰은 '앞선 요청 진행 중' 잠금에 갇혀 새로고침조차 되지 않았다.
MOBILE_ACTION_WAIT = 12.0

# 폰에서 실행할 수 있는 동작은 이 목록뿐이다 (화이트리스트 · 임의 명령 실행 불가).
MOBILE_ACTIONS: tuple[str, ...] = (
    "sync",  # 최신 받기 (git pull)
    "web",  # PC 웹 실행
    "android",  # 안드로이드 폰(공기계) 설치
    "export",  # 공유용 APK 만들기 + 텔레그램 전송 (v1.6.10)
    "watch_on",  # 자동 감시 ON
    "watch_off",  # 자동 감시 OFF
    "stop",  # 작업 중지
    "update",  # 런처 자체 업데이트
    "restart",  # 런처 다시 시작 (업데이트 뒤 새 버전으로, v1.6.10)
    "stop_server",  # 실행 중인 서버 하나 중지
    "office_check",  # 사무실 서버 상태 지금 점검 (v1.6.0)
    "office_update",  # 사무실 서버에 업데이트 확인 지시 (v1.6.0)
)

MOBILE_ACTION_LABELS: dict[str, str] = {
    "sync": "최신 받기",
    "web": "PC 웹 실행",
    "android": "USB 폰 설치",
    "export": "APK 파일 만들기",
    "watch_on": "자동 감시 켜기",
    "watch_off": "자동 감시 끄기",
    "stop": "작업 중지",
    "update": "런처 업데이트",
    "restart": "런처 다시 시작",
    "stop_server": "서버 중지",
    "office_check": "사무실 서버 점검",
    "office_update": "사무실 업데이트 지시",
}

_TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")  # Tailscale CGNAT 대역
_LOOPBACK_NET = ipaddress.ip_network("127.0.0.0/8")
_LAN_NETS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)
_IPV4_RE = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b")


# ── PIN ──
def normalize_pin_digits(value: object, fallback: int = MOBILE_PIN_DIGITS) -> int:
    try:
        digits = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return fallback
    if MOBILE_PIN_MIN_DIGITS <= digits <= MOBILE_PIN_MAX_DIGITS:
        return digits
    return fallback


def generate_pin(digits: object = MOBILE_PIN_DIGITS) -> str:
    """0으로 시작해도 되는 PIN (secrets 로 만든다)."""
    count = normalize_pin_digits(digits)
    return "".join(str(secrets.randbelow(10)) for _ in range(count))


def normalize_pin(value: object) -> str:
    """4~8자리 숫자만 PIN 으로 인정한다 (아니면 빈 문자열)."""
    text = "".join(ch for ch in str(value or "").strip() if not ch.isspace())
    text = text.replace("-", "")
    if not text.isdigit():
        return ""
    if MOBILE_PIN_MIN_DIGITS <= len(text) <= MOBILE_PIN_MAX_DIGITS:
        return text
    return ""


def normalize_mobile_port(value: object, fallback: int = MOBILE_DEFAULT_PORT) -> int:
    try:
        port = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return fallback
    if 1024 <= port <= 65535:
        return port
    return fallback


def ensure_mobile_pin(config: dict[str, object], path: Optional[Path | str] = None) -> str:
    """설정에 PIN 이 없으면 새로 만들어 저장한다 (있으면 그대로)."""
    pin = normalize_pin(config.get("mobile_pin"))
    if pin:
        config["mobile_pin"] = pin
        return pin
    pin = generate_pin()
    config["mobile_pin"] = pin
    if path is not None:
        try:
            save_config(config, path)
        except OSError:  # pragma: no cover - 읽기 전용 폴더
            pass
    return pin


# ── 윈도우 방화벽 · 폰에서 접속이 안 될 때 (v1.6.4) ──
#
#   PC 브라우저에서 http://127.0.0.1:8765 는 열리는데 폰에서는 페이지가 아예 안 열린다면
#   거의 항상 '윈도우 방화벽이 파이썬의 인바운드를 막은' 경우다.
#   명령 한 줄을 복사해 주거나, 관리자 권한으로 대신 실행해 준다.

FIREWALL_RULE_PREFIX = "Pickle Launcher Remote"


def firewall_rule_name(port: object = MOBILE_DEFAULT_PORT) -> str:
    return f"{FIREWALL_RULE_PREFIX} {normalize_mobile_port(port)}"


def firewall_command(port: object = MOBILE_DEFAULT_PORT) -> str:
    """폰 접속 포트를 여는 윈도우 방화벽 명령 한 줄 (관리자 명령 프롬프트에 붙여넣기)."""
    number = normalize_mobile_port(port)
    return (
        'netsh advfirewall firewall add rule '
        f'name="{firewall_rule_name(number)}" dir=in action=allow protocol=TCP localport={number}'
    )


def firewall_delete_command(port: object = MOBILE_DEFAULT_PORT) -> str:
    number = normalize_mobile_port(port)
    return f'netsh advfirewall firewall delete rule name="{firewall_rule_name(number)}"'


def allow_firewall_rule(
    port: object = MOBILE_DEFAULT_PORT,
    *,
    os_name: Optional[str] = None,
    runner: Optional[Callable[[str], int]] = None,
) -> tuple[bool, str]:
    """관리자 권한(예: UAC 창)으로 방화벽 인바운드 규칙을 추가한다.

    윈도우가 아니면 명령만 알려 준다. UAC 창을 사용자가 한 번 승인해야 한다.
    """
    number = normalize_mobile_port(port)
    command = firewall_command(number)
    system = os_name or os.name
    if system != "nt":
        return False, (
            "윈도우에서만 자동으로 열 수 있습니다.\n"
            f"공유기·방화벽에서 TCP {number} 인바운드를 허용해 주세요.\n{command}"
        )
    if runner is not None:
        code = runner(command)
        ok = int(code or 0) == 0
        return ok, ("방화벽 규칙을 추가했습니다." if ok else f"방화벽 규칙을 추가하지 못했습니다 (종료 코드 {code}).")
    # ShellExecuteW 로 관리자 권한 창을 띄운다 (ctypes 표준 라이브러리만 사용).
    try:
        import ctypes

        result = ctypes.windll.shell32.ShellExecuteW(  # type: ignore[attr-defined]
            None, "runas", "cmd.exe", f'/c {command} & echo. & echo 완료되었습니다. 이 창을 닫아 주세요. & pause', None, 1
        )
    except Exception as exc:  # pragma: no cover - 윈도우 전용
        return False, f"방화벽 창을 열지 못했습니다: {exc}\n아래 명령을 관리자 명령 프롬프트에 붙여넣어 주세요:\n{command}"
    if int(result or 0) <= 32:  # ShellExecuteW: 32 이하는 실행 실패(UAC 취소 포함)
        return False, (
            "관리자 권한 창이 열리지 않았습니다(취소되었을 수 있습니다).\n"
            f"명령 프롬프트를 '관리자로 실행'하고 아래를 붙여넣어 주세요:\n{command}"
        )
    return True, (
        "관리자 권한 창에서 방화벽 허용을 승인해 주세요.\n"
        f"(규칙 이름: {firewall_rule_name(number)} · TCP {number} 인바운드)"
    )


# ── 백엔드 서버 포트 자동 허용 (v1.6.5) ──
#
#   폰 앱이 http://192.168.x.x:8000 으로 들어오지 못하는 가장 흔한 원인은
#   윈도우 방화벽이 파이썬(uvicorn)의 인바운드를 막은 것이다.
#   [🖥️ PC 서버 켜기] 가 규칙을 먼저 확인하고, 없을 때만 UAC 를 한 번 띄워 추가한다.
#   (규칙이 이미 있으면 매번 UAC 가 뜨지 않는다)

BACKEND_FIREWALL_SHOW_TIMEOUT = 8.0


def normalize_backend_port(value: object, fallback: int = BACKEND_DEFAULT_PORT) -> int:
    try:
        port = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return int(fallback)
    if 1 <= port <= 65535:
        return port
    return int(fallback)


def backend_firewall_rule_name(port: object = BACKEND_DEFAULT_PORT) -> str:
    """예) 'Pickle Launcher 8000' — 모바일 리모콘 규칙('Pickle Launcher Remote 8765')과 구분한다."""
    return f"{BACKEND_FIREWALL_RULE_PREFIX} {normalize_backend_port(port)}"


def backend_firewall_command(port: object = BACKEND_DEFAULT_PORT) -> str:
    """관리자 명령 프롬프트에 붙여넣을 방화벽 허용 명령 한 줄 (v1.6.6).

    `profile=any` — 공용(Public)으로 분류된 와이파이에서도 규칙이 적용된다.
    `remoteip=LocalSubnet` — 같은 와이파이(로컬 서브넷) 안에서만 열려 노출 범위는 좁다.
    """
    number = normalize_backend_port(port)
    return (
        "netsh advfirewall firewall add rule "
        f'name="{backend_firewall_rule_name(number)}" dir=in action=allow protocol=TCP '
        f"localport={number} profile={BACKEND_FIREWALL_PROFILE} remoteip={BACKEND_FIREWALL_REMOTE_IP}"
    )


def backend_firewall_delete_command(port: object = BACKEND_DEFAULT_PORT) -> str:
    """같은 이름의 예전 규칙을 지우는 명령 (v1.6.5 사용자에게 이미 생긴 규칙)."""
    return f'netsh advfirewall firewall delete rule name="{backend_firewall_rule_name(port)}"'


def backend_firewall_replace_command(port: object = BACKEND_DEFAULT_PORT) -> str:
    """예전 규칙(개인·도메인 전용)을 지우고 새 규칙으로 바꾸는 명령 — UAC 는 한 번만.

    관리자 권한 창 하나에서 두 명령을 이어서 실행한다 (`&`).
    """
    return f"{backend_firewall_delete_command(port)} & {backend_firewall_command(port)}"


def backend_firewall_show_command_text(port: object = BACKEND_DEFAULT_PORT) -> str:
    """규칙이 이미 있는지 확인하는 명령 (netsh 출력 파싱용)."""
    return f'netsh advfirewall firewall show rule name="{backend_firewall_rule_name(port)}"'


def parse_firewall_rule_output(text: str, rule_name: str = "") -> bool:
    """`netsh advfirewall firewall show rule` 출력에 그 규칙이 있는지 판정한다.

    한글 윈도우는 '지정한 조건과 일치하는 규칙이 없습니다.', 영문 윈도우는
    'No rules match the specified criteria.' 를 돌려준다 — 둘 다 '없음'으로 본다.
    규칙 이름은 ASCII('Pickle Launcher 8000')라서 인코딩이 깨져도 찾을 수 있다.
    """
    body = str(text or "")
    if not body.strip():
        return False
    lowered = body.lower()
    for marker in ("no rules match", "규칙이 없습니다", "일치하는 규칙이 없", "does not exist"):
        if marker in lowered:
            return False
    name = str(rule_name or "").strip()
    if not name:
        return False
    return name.lower() in lowered


# 프로필 이름 — 한글·영문 netsh 출력을 같은 값으로 모은다 (v1.6.6).
_FIREWALL_PROFILE_TOKENS = {
    "any": "any",
    "all": "any",
    "모든": "any",
    "private": "private",
    "개인": "private",
    "domain": "domain",
    "도메인": "domain",
    "public": "public",
    "공용": "public",
}
_FIREWALL_PROFILE_KEYS = ("profiles", "profile", "프로파일")
_FIREWALL_PROFILE_ORDER = ("domain", "private", "public")


def _normalize_firewall_profile_value(value: object) -> str:
    """'개인, 도메인' · 'Private,Domain' · 'Any' 같은 값을 'private,domain' / 'any' 로."""
    tokens: list[str] = []
    for raw in re.split(r"[,/&]+|\s+", str(value or "").strip().lower()):
        mapped = _FIREWALL_PROFILE_TOKENS.get(raw.strip())
        if mapped and mapped not in tokens:
            tokens.append(mapped)
    if "any" in tokens:
        return "any"
    return ",".join(tokens)


def parse_firewall_rule_profile(text: str, rule_name: str = "") -> str:
    """`netsh advfirewall firewall show rule` 출력에서 그 규칙의 `Profiles:` 값을 읽는다.

    한글 윈도우는 '프로파일: 개인, 도메인', 영문 윈도우는 'Profiles: Private,Domain'.
    규칙이 없으면 빈 문자열 — 'any' 와 구분해야 예전 규칙을 다시 만들 수 있다 (v1.6.6).
    """
    body = str(text or "")
    name = str(rule_name or "").strip()
    if not body.strip() or not parse_firewall_rule_output(body, name):
        return ""
    for line in body.splitlines():
        stripped = line.strip()
        if ":" not in stripped:
            continue
        key, _sep, value = stripped.partition(":")
        if key.strip().lower() not in _FIREWALL_PROFILE_KEYS:
            continue
        profile = _normalize_firewall_profile_value(value)
        if profile:
            return profile
    return ""


def describe_firewall_profile(profile: object) -> str:
    """'private,domain' → '개인·도메인', 'any' → '모든 프로필' (로그 문구용)."""
    tokens = [item for item in str(profile or "").split(",") if item]
    if not tokens:
        return "확인하지 못함"
    if "any" in tokens:
        return "모든 프로필"
    labels = {"domain": "도메인", "private": "개인", "public": "공용"}
    return "·".join(labels.get(item, item) for item in tokens)


NETSH_OUTPUT_ENCODINGS = ("utf-8", "cp949", "mbcs")


def decode_netsh_output(raw: object) -> str:
    """netsh 출력 바이트를 글자로 풀어 준다 — 한글 윈도우는 cp949(OEM)로 내보낸다 (v1.6.6).

    v1.6.5 는 utf-8 로만 읽어 '프로파일:' 줄이 깨졌다(규칙 이름은 ASCII 라 유무는 알았다).
    프로필을 읽어야 예전 규칙을 바꿀 수 있으므로 cp949 로도 풀어 본다.
    """
    if isinstance(raw, str):
        return raw
    if not isinstance(raw, (bytes, bytearray)):
        return str(raw or "")
    data = bytes(raw)
    for encoding in NETSH_OUTPUT_ENCODINGS:
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", "replace")


def run_netsh_capture(command: str, timeout: float) -> str:
    """netsh 명령을 실행해 출력을 글자로 돌려준다 (실행 실패면 빈 문자열)."""
    kwargs: dict[str, object] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "env": build_env(),
    }
    if IS_WINDOWS:
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        kwargs["start_new_session"] = True
    try:
        proc = subprocess.run(command, timeout=timeout, **kwargs)  # type: ignore[arg-type]
    except (OSError, subprocess.SubprocessError):
        return ""
    return decode_netsh_output(proc.stdout)


@dataclass(frozen=True)
class FirewallRuleState:
    """`netsh … show rule` 한 번의 결과 — 규칙이 있는지, 있으면 어떤 프로필인지 (v1.6.6)."""

    present: bool = False
    profile: str = ""  # 'any' · 'private,domain' · ''(읽지 못함)


def backend_firewall_rule_state(
    port: object = BACKEND_DEFAULT_PORT,
    *,
    runner: Optional[Callable[[str], object]] = None,
    timeout: float = BACKEND_FIREWALL_SHOW_TIMEOUT,
) -> FirewallRuleState:
    """그 포트의 인바운드 규칙 유무와 프로필을 한 번의 `show rule` 로 읽는다.

    runner(command) 는 (종료 코드, 출력) 또는 출력 문자열을 돌려주면 된다 (테스트용).
    """
    number = normalize_backend_port(port)
    name = backend_firewall_rule_name(number)
    command = backend_firewall_show_command_text(number)
    if runner is not None:
        result = runner(command)
        text = str(result[1] or "") if isinstance(result, tuple) else str(result or "")
    else:
        text = run_netsh_capture(command, timeout)
    if not parse_firewall_rule_output(text, name):
        return FirewallRuleState(False, "")
    return FirewallRuleState(True, parse_firewall_rule_profile(text, name))


def backend_firewall_rule_exists(
    port: object = BACKEND_DEFAULT_PORT,
    *,
    runner: Optional[Callable[[str], object]] = None,
    timeout: float = BACKEND_FIREWALL_SHOW_TIMEOUT,
) -> bool:
    """그 포트의 인바운드 허용 규칙이 이미 있는지 (없거나 확인 실패면 False).

    runner(command) 는 (종료 코드, 출력) 또는 출력 문자열을 돌려주면 된다 (테스트용).
    """
    number = normalize_backend_port(port)
    name = backend_firewall_rule_name(number)
    command = backend_firewall_show_command_text(number)
    if runner is not None:
        result = runner(command)
        if isinstance(result, tuple):
            return parse_firewall_rule_output(str(result[1] or ""), name)
        return parse_firewall_rule_output(str(result or ""), name)
    # 문자열로 넘겨 사용자가 직접 치는 명령과 똑같이 실행한다
    # (규칙 이름에 공백이 있어 리스트로 넘기면 인용부호가 netsh 까지 전달되지 않는다).
    return parse_firewall_rule_output(run_netsh_capture(command, timeout), name)


def allow_backend_firewall_rule(
    port: object = BACKEND_DEFAULT_PORT,
    *,
    os_name: Optional[str] = None,
    runner: Optional[Callable[[str], int]] = None,
    uac: Optional[Callable[[str], int]] = None,
) -> tuple[bool, str]:
    """관리자 권한(UAC)으로 백엔드 포트의 인바운드 TCP 규칙을 추가한다."""
    number = normalize_backend_port(port)
    command = backend_firewall_command(number)
    system = os_name or os.name
    if system != "nt":
        return False, (
            "윈도우에서만 자동으로 열 수 있습니다.\n"
            f"공유기·방화벽에서 TCP {number} 인바운드를 허용해 주세요.\n{command}"
        )
    if runner is not None:
        code = runner(command)
        ok = int(code or 0) == 0
        return ok, ("방화벽 규칙을 추가했습니다." if ok else f"방화벽 규칙을 추가하지 못했습니다 (종료 코드 {code}).")
    if uac is not None:  # 테스트·다른 방식의 UAC 실행기
        code = uac(command)
        ok = int(code or 0) > 32
        return ok, ("방화벽 규칙 창을 열었습니다." if ok else "방화벽 규칙 창을 열지 못했습니다(취소되었을 수 있습니다).")
    try:
        import ctypes

        result = ctypes.windll.shell32.ShellExecuteW(  # type: ignore[attr-defined]
            None, "runas", "cmd.exe", f'/c {command} & exit', None, 0
        )
    except Exception as exc:  # pragma: no cover - 윈도우 전용
        return False, f"방화벽 창을 열지 못했습니다: {exc}\n{command}"
    if int(result or 0) <= 32:  # ShellExecuteW: 32 이하는 실행 실패(UAC 취소 포함)
        return False, "관리자 권한 창이 열리지 않았습니다(취소되었을 수 있습니다)."
    return True, f"관리자 권한 창에서 [예]를 누르면 TCP {number} 인바운드 규칙이 추가됩니다."


@dataclass(frozen=True)
class FirewallOutcome:
    """백엔드 방화벽 자동 허용 결과 — 로그 문구까지 함께 담는다."""

    status: str  # exists | added | declined | disabled | unsupported | error
    ok: bool
    message: str
    port: int = BACKEND_DEFAULT_PORT
    command: str = ""
    rule_name: str = ""


def ensure_backend_firewall(
    port: object = BACKEND_DEFAULT_PORT,
    *,
    enabled: bool = True,
    os_name: Optional[str] = None,
    exists: Optional[Callable[[], bool]] = None,
    state: Optional[Callable[[], object]] = None,
    added: Optional[Callable[[str], tuple[bool, str]]] = None,
) -> FirewallOutcome:
    """[🖥️ PC 서버 켜기] 직전에 부른다 — 규칙이 없거나 프로필이 틀릴 때만 UAC 를 띄운다.

    v1.6.6 — v1.6.5 사용자에게 이미 생긴 `profile=private,domain` 규칙은
    공용으로 분류된 와이파이에서 무시되므로, 같은 이름 규칙을 **지우고 새로 추가**한다
    (삭제+추가를 한 줄로 묶어 UAC 는 한 번만 뜬다). 이미 `Any` 면 조용히 통과한다.

    사용자가 UAC 를 취소해도 예외를 던지지 않는다 (서버는 그대로 켜고,
    복사할 명령 한 줄을 남기면 사용자가 직접 열 수 있게 한다).
    """
    number = normalize_backend_port(port)
    name = backend_firewall_rule_name(number)
    command = backend_firewall_command(number)
    if not enabled:
        return FirewallOutcome(
            "disabled", False, "방화벽 자동 허용이 꺼져 있습니다 (설정 auto_firewall).", number, command, name
        )
    system = os_name or os.name
    if system != "nt":
        return FirewallOutcome(
            "unsupported", False, "윈도우에서만 방화벽 규칙을 자동으로 확인·추가합니다.", number, command, name
        )
    error_text = ""
    try:
        if state is not None:
            current = _as_firewall_rule_state(state())
        elif exists is not None:
            current = FirewallRuleState(bool(exists()), "")
        else:
            current = backend_firewall_rule_state(number)
    except Exception as exc:  # pragma: no cover - netsh 실행 실패
        current = FirewallRuleState(False, "")
        error_text = str(exc)
    if current.present and current.profile in ("", "any"):
        # 프로필을 읽지 못한 경우('')는 예전처럼 조용히 통과한다 — 괜한 UAC 를 띄우지 않는다.
        detail = f" · {describe_firewall_profile(current.profile)}" if current.profile else ""
        return FirewallOutcome(
            "exists",
            True,
            f"이미 허용 규칙이 있습니다 (규칙 이름: {name}{detail}) — UAC 를 다시 띄우지 않습니다.",
            number,
            command,
            name,
        )
    if error_text:
        return FirewallOutcome("error", False, f"방화벽 규칙을 확인하지 못했습니다: {error_text}", number, command, name)
    target = "updated" if current.present else "added"
    if current.present:
        command = backend_firewall_replace_command(number)
    try:
        if added is not None:
            ok, message = added(command)
        else:
            ok, message = allow_backend_firewall_rule(number)
    except Exception as exc:  # pragma: no cover - UAC 실행 실패
        ok, message = False, str(exc)
    if ok:
        if target == "updated":
            detail = describe_firewall_profile(current.profile)
            return FirewallOutcome(
                "updated",
                True,
                f"예전 규칙({detail})을 지우고 모든 프로필 · 같은 서브넷 규칙으로 바꿨습니다.",
                number,
                command,
                name,
            )
        return FirewallOutcome(
            "added", True, message or "방화벽 규칙을 추가했습니다.", number, command, name
        )
    return FirewallOutcome(
        "declined", False, message or "방화벽 규칙을 추가하지 못했습니다.", number, command, name
    )


def _as_firewall_rule_state(value: object) -> FirewallRuleState:
    """state() 가 FirewallRuleState · (present, profile) · bool 중 무엇을 돌려줘도 받는다."""
    if isinstance(value, FirewallRuleState):
        return value
    if isinstance(value, tuple):
        present = bool(value[0]) if value else False
        profile = str(value[1] or "") if len(value) > 1 else ""
        return FirewallRuleState(present, profile)
    return FirewallRuleState(bool(value), "")



def firewall_log_lines(outcome: FirewallOutcome) -> list[tuple[str, str]]:
    """방화벽 결과를 작업 로그 줄 (문구, 스타일) 로 바꾼다."""
    number = outcome.port
    if outcome.status == "exists":
        return [(f"🛡️ 방화벽: TCP {number} 인바운드 허용 규칙이 이미 있습니다 — UAC 없이 넘어갑니다.", "info")]
    if outcome.status == "updated":
        return [
            (
                f"🛡️ 방화벽: {outcome.message} (TCP {number}) — 이제 집 와이파이가 '공용'으로 분류돼 있어도 폰이 접속됩니다.",
                "ok",
            )
        ]
    if outcome.status == "added":
        return [
            (
                f"🛡️ 방화벽: TCP {number} 인바운드 허용 규칙을 관리자 권한으로 추가했습니다 "
                "(모든 프로필 · 같은 서브넷) — 다음에 서버를 켜면 규칙이 확인됩니다.",
                "ok",
            )
        ]
    if outcome.status == "disabled":
        return [
            ("🛡️ 방화벽 자동 허용이 꺼져 있습니다 (설정 auto_firewall). 폰에서 연결이 안 되면 아래 한 줄을 '관리자 명령 프롬프트'에 붙여넣어 주세요.", "info"),
            ("   " + outcome.command, "cmd"),
        ]
    if outcome.status == "unsupported":
        return [
            (f"🛡️ 윈도우가 아니어서 방화벽 규칙은 건너뜁니다 — 공유기에서 TCP {number} 인바운드를 허용해 주세요.", "info")
        ]
    return [
        ("⚠ 방화벽 자동 허용을 마치지 못했습니다 — 서버는 그대로 켭니다.", "warn"),
        ("   " + (outcome.message or "방화벽 규칙을 추가하지 못했습니다."), "warn"),
        ("   폰에서 연결이 안 되면 아래 한 줄을 '관리자 명령 프롬프트'에 붙여넣어 주세요:", "warn"),
        ("   " + outcome.command, "cmd"),
    ]


class MobilePinStore:
    """config['mobile_pin'] 을 화면 스레드와 HTTP 스레드가 함께 읽고 바꾼다."""

    def __init__(
        self,
        config: dict[str, object],
        path: Optional[Path | str] = None,
        digits: object = MOBILE_PIN_DIGITS,
    ):
        self._lock = threading.RLock()
        self.config = config
        self.path = Path(path) if path is not None else None
        self.digits = normalize_pin_digits(digits)
        self._pin = ensure_mobile_pin(config, self.path)

    @property
    def pin(self) -> str:
        with self._lock:
            return self._pin

    @property
    def digits(self) -> int:
        with self._lock:
            return self._digits

    @digits.setter
    def digits(self, value: object) -> None:
        self._digits = normalize_pin_digits(value)

    def matches(self, value: object) -> bool:
        """PIN 비교 (hmac.compare_digest — 길이·내용 모두 일정 시간)."""
        candidate = normalize_pin(value)
        with self._lock:
            current = self._pin
        if not candidate or not current:
            return False
        return hmac.compare_digest(candidate, current)

    def set(self, value: object) -> str:
        candidate = normalize_pin(value)
        if not candidate:
            raise LauncherError(f"PIN 은 {MOBILE_PIN_MIN_DIGITS}~{MOBILE_PIN_MAX_DIGITS}자리 숫자로 정해 주세요.")
        with self._lock:
            self._pin = candidate
            self.config["mobile_pin"] = candidate
            self.digits = len(candidate)
            self._save()
        return candidate

    def regenerate(self) -> str:
        return self.set(generate_pin(self.digits))

    def _save(self) -> None:
        if self.path is None:
            return
        try:
            save_config(self.config, self.path)
        except OSError:  # pragma: no cover - 읽기 전용 폴더
            pass


# ── 주소 찾기 (Tailscale · LAN) ──
def is_tailscale_ip(value: str) -> bool:
    try:
        return ipaddress.ip_address(str(value).strip()) in _TAILSCALE_NET
    except ValueError:
        return False


def is_lan_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(str(value).strip())
    except ValueError:
        return False
    if address in _LOOPBACK_NET or address in _TAILSCALE_NET:
        return False
    return any(address in network for network in _LAN_NETS)


def _unique(items: Iterable[str]) -> tuple[str, ...]:
    seen: list[str] = []
    for item in items:
        text = str(item or "").strip()
        if text and text not in seen:
            seen.append(text)
    return tuple(seen)


def parse_tailscale_ips(text: str) -> list[str]:
    """`tailscale ip -4` 출력에서 100.x 주소만 뽑는다."""
    found: list[str] = []
    for candidate in _IPV4_RE.findall(text or ""):
        if is_tailscale_ip(candidate) and candidate not in found:
            found.append(candidate)
    return found


def parse_ipv4_candidates(text: str) -> list[str]:
    """ipconfig 등에서 100.x(Tailscale) → 사설 LAN 순서로 주소를 뽑는다."""
    tailscale: list[str] = []
    lan: list[str] = []
    for line in (text or "").splitlines():
        lowered = line.lower()
        if "ipv4" not in lowered and "ip 주소" not in lowered and "ipv4 주소" not in lowered:
            continue
        for candidate in _IPV4_RE.findall(line):
            if is_tailscale_ip(candidate):
                if candidate not in tailscale:
                    tailscale.append(candidate)
            elif is_lan_ip(candidate):
                if candidate not in lan:
                    lan.append(candidate)
    return tailscale + lan


def interface_ipv4_addresses() -> list[str]:
    """PC 자신의 IPv4 주소 (외부 패키지 없이 best-effort)."""
    found: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.append(str(info[4][0]))
    except OSError:  # pragma: no cover - 이름 해석 실패
        pass
    for probe in ("8.8.8.8", "1.1.1.1"):
        sock = None
        try:  # UDP connect 는 패킷을 보내지 않고 '나가는 인터페이스' 주소만 알려 준다
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(0.3)
            sock.connect((probe, 80))
            found.append(str(sock.getsockname()[0]))
        except OSError:  # pragma: no cover - 네트워크 없음
            pass
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:  # pragma: no cover
                    pass
    return _unique(found)


def tailscale_ip_command() -> list[str]:
    """`tailscale ip -4` 를 부를 실행 파일 (윈도우 기본 설치 경로 포함)."""
    if IS_WINDOWS:
        candidates = (
            str(Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tailscale" / "tailscale.exe"),
            str(Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Tailscale" / "tailscale.exe"),
        )
        for candidate in candidates:
            if Path(candidate).is_file():
                return [candidate, "ip", "-4"]
        return ["tailscale", "ip", "-4"]
    return ["tailscale", "ip", "-4"]


def tailscale_ips(timeout: float = 4.0) -> list[str]:
    """`tailscale ip -4` 로 이 PC 의 Tailscale 주소를 읽는다 (없으면 빈 목록)."""
    try:
        proc = subprocess.run(
            tailscale_ip_command(),
            timeout=timeout,
            **popen_kwargs(),  # type: ignore[arg-type]  (stdout=PIPE · text 모드 포함)
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return parse_tailscale_ips(proc.stdout or "")


@dataclass(frozen=True)
class AccessAddress:
    """폰이 접속할 PC 주소 후보 (Tailscale 우선, 그다음 같은 Wi-Fi)."""

    tailscale: tuple[str, ...] = ()
    lan: tuple[str, ...] = ()

    @property
    def hosts(self) -> tuple[str, ...]:
        return _unique(list(self.tailscale) + list(self.lan))

    @property
    def best(self) -> str:
        hosts = self.hosts
        return hosts[0] if hosts else ""

    def url(self, port: object = MOBILE_DEFAULT_PORT) -> str:
        host = self.best
        if not host:
            return ""
        return f"http://{host}:{normalize_mobile_port(port)}"

    def urls(self, port: object = MOBILE_DEFAULT_PORT) -> list[str]:
        return [f"http://{host}:{normalize_mobile_port(port)}" for host in self.hosts]

    @property
    def summary(self) -> str:
        if self.tailscale:
            return "Tailscale " + self.tailscale[0]
        if self.lan:
            return "같은 Wi-Fi " + self.lan[0]
        return "주소를 찾지 못했습니다"


def detect_access_addresses(
    port: object = MOBILE_DEFAULT_PORT,
    *,
    tailscale_output: Optional[str] = None,
    local_ips: Optional[Iterable[str]] = None,
    ipconfig_text: Optional[str] = None,
    use_command: bool = True,
) -> AccessAddress:
    """PC 의 접속 주소를 모은다 (테스트에서는 tailscale_output·local_ips 를 넣는다)."""
    tailscale: list[str] = []
    lan: list[str] = []

    if tailscale_output is not None:
        tailscale.extend(parse_tailscale_ips(tailscale_output))
    elif use_command:
        tailscale.extend(tailscale_ips())

    if ipconfig_text:
        for candidate in parse_ipv4_candidates(ipconfig_text):
            if is_tailscale_ip(candidate):
                tailscale.append(candidate)
            else:
                lan.append(candidate)

    ips = list(local_ips) if local_ips is not None else interface_ipv4_addresses()
    for candidate in ips:
        if is_tailscale_ip(candidate):
            tailscale.append(candidate)
        elif is_lan_ip(candidate):
            lan.append(candidate)

    return AccessAddress(tailscale=_unique(tailscale), lan=_unique(lan))


def phone_url(url: str, host: str, default_port: Optional[int] = None) -> str:
    """서버 주소의 호스트만 폰이 접속한 호스트로 바꾼다 (포트·경로는 그대로).

    예) http://127.0.0.1:5173/  +  100.101.102.103  →  http://100.101.102.103:5173/
    """
    text = str(url or "").strip()
    if not text or not host:
        return text
    try:
        parsed = urlsplit(text)
    except ValueError:
        return text
    if not parsed.scheme or not parsed.netloc:
        return text
    port = parsed.port or (int(default_port) if default_port else None)
    hostname = str(host).strip()
    if ":" in hostname and not hostname.startswith("["):  # IPv6
        hostname = f"[{hostname}]"
    netloc = hostname + (f":{port}" if port else "")
    return urlunsplit((parsed.scheme, netloc, parsed.path or "/", parsed.query, parsed.fragment))


def lan_url_for(port: object = BACKEND_DEFAULT_PORT, addresses: Optional[AccessAddress] = None) -> str:
    """같은 와이파이 폰이 쓸 주소 (LAN 우선, 없으면 Tailscale)."""
    number = normalize_backend_port(port)
    info = addresses if addresses is not None else detect_access_addresses(number)
    host = (info.lan or info.tailscale or ("",))[0]
    return f"http://{host}:{number}" if host else ""


def backend_phone_hints(
    port: object = BACKEND_DEFAULT_PORT,
    host: str = "",
    *,
    prefer: str = "tailscale",
    prefix: str = "📱 폰 앱 연결 주소",
    addresses: Optional[AccessAddress] = None,
    usb: bool = False,
) -> list[str]:
    """로컬 백엔드 서버를 켠 뒤 폰 앱이 연결할 주소를 안내하는 로그 줄 (v1.6.4).

    Tailscale(100.x) 주소가 있으면 그것을, 없으면 같은 Wi-Fi 주소를 알려 준다.
    prefer="lan" 이면 같은 와이파이 주소를 먼저 알려 준다 (v1.6.5 백엔드 서버 로그).
    host 를 넣으면 주소 탐색 없이 그 호스트로만 만든다 (테스트·원격 요청용).
    usb=True 이면 USB 케이블로 붙였을 때의 `http://127.0.0.1:{port}` 도 함께 알려 준다 (v1.6.7).
    """
    number = normalize_backend_port(port)
    usb_url = f"http://127.0.0.1:{number}"
    if host:
        hosts = [str(host)]
    else:
        try:
            info = addresses if addresses is not None else detect_access_addresses(number)
            hosts = list(info.hosts)
            if prefer == "lan":
                hosts = list(info.lan) + [item for item in info.tailscale if item not in info.lan]
        except Exception:  # pragma: no cover - 방어용
            hosts = []
    if not hosts:
        lines = [
            f"{prefix}: PC 주소를 찾지 못했습니다 — PC 와 폰을 같은 Wi-Fi 에 두거나 "
            f"Tailscale 을 켜고, 폰 앱 서버 주소에 http://PC-IP:{number} 를 넣어 주세요."
        ]
        if usb:
            lines.append(f"   ↳ USB 케이블 연결 시: {usb_url} — 폰 앱 서버 주소에 그대로 넣으세요.")
        return lines
    first = f"{prefix}: http://{hosts[0]}:{number}"
    if usb:
        first += f" · USB 케이블 연결 시: {usb_url}"
    lines = [first]
    for extra_host in hosts[1:3]:
        lines.append(f"   ↳ 또는 http://{extra_host}:{number}")
    lines.append(f"   ↳ 이 PC 에서는 http://127.0.0.1:{number}/docs 로 API 문서를 볼 수 있습니다.")
    return lines


def port_accepts_connections(host: str, port: object, timeout: float = 0.6) -> bool:
    """그 주소:포트에 실제로 TCP 연결이 되는지 (서버 진단용)."""
    target = str(host or "").strip()
    if not target:
        return False
    try:
        with socket.create_connection((target, normalize_backend_port(port)), timeout=timeout):
            return True
    except OSError:
        return False


def parse_current_firewall_profile(text: str) -> str:
    """`netsh advfirewall show currentprofile` 출력에서 지금 활성인 네트워크 프로필을 뽑는다.

    한글 윈도우는 '개인 프로필 설정:' · '공용 프로필 설정:', 영문은
    'Private Profile Settings:' · 'Public Profile Settings:' 를 돌려준다 —
    출력에 나온 프로필 머리줄이 곥 지금 붙어 있는 네트워크다 (v1.6.6).
    """
    body = str(text or "")
    found: list[str] = []
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        lowered = stripped.lower()
        if "프로필 설정" not in stripped and "profile settings" not in lowered:
            continue
        for name, markers in (
            ("domain", ("\ub3c4\uba54\uc778", "domain")),
            ("private", ("\uac1c\uc778", "private")),
            ("public", ("\uacf5\uc6a9", "public")),
        ):
            for marker in markers:
                if (marker in stripped) or (marker in lowered and marker.isascii()):
                    if name not in found:
                        found.append(name)
                    break
    found.sort(key=lambda item: _FIREWALL_PROFILE_ORDER.index(item) if item in _FIREWALL_PROFILE_ORDER else 99)
    return ",".join(found)


def current_firewall_profile(
    *,
    runner: Optional[Callable[[str], object]] = None,
    timeout: float = 8.0,
) -> str:
    """지금 윈도우 방화벽이 쓰는 네트워크 프로필 ('public' · 'private,domain' …).

    관리자 권한이 필요 없다(`show` 만 한다). 읽지 못하면 빈 문자열.
    """
    command = "netsh advfirewall show currentprofile"
    if runner is not None:
        result = runner(command)
        text = str(result[1] or "") if isinstance(result, tuple) else str(result or "")
        return parse_current_firewall_profile(text)
    return parse_current_firewall_profile(run_netsh_capture(command, timeout))


def backend_diagnosis_lines(
    port: object = BACKEND_DEFAULT_PORT,
    *,
    lan_host: str = "",
    probe: Optional[Callable[[str, int], bool]] = None,
    wait_seconds: float = 5.0,
    sleep: Callable[[float], None] = time.sleep,
    profile_reader: Optional[Callable[[], str]] = None,
) -> list[tuple[str, str]]:
    """서버가 뜬 뒤 '이 PC 안에서' 두 주소를 찔러 보는 진단 로그 (v1.6.5 · 프로필 확인은 v1.6.6).

    한계를 분명히 적는다: 이 PC 자신에서 LAN 주소가 열린다고 폰이 연결된다는
    보장은 없다. 다만 127.0.0.1 은 되는데 LAN 주소가 막히면 방화벽 가능성이 크다.
    """
    number = normalize_backend_port(port)
    check = probe or (lambda host, value: port_accepts_connections(host, value))
    local = "127.0.0.1"

    deadline = time.monotonic() + max(0.0, float(wait_seconds))
    loopback_open = bool(check(local, number))
    while not loopback_open and time.monotonic() < deadline:
        sleep(0.5)
        loopback_open = bool(check(local, number))
    if not loopback_open:
        return [
            (f"🩺 진단: {local}:{number} 도 아직 응답하지 않습니다 — 위 서버 로그의 오류를 확인해 주세요.", "warn")
        ]
    host = str(lan_host or "").strip()
    if not host:
        return [
            (f"🩺 진단: {local}:{number} 는 열렸습니다. 폰 주소를 찾지 못했으니 PC 와 폰을 같은 Wi-Fi 에 두거나 Tailscale 을 켜 주세요.", "info")
        ]
    lan_open = bool(check(host, number))
    if lan_open:
        return [
            (f"🩺 진단: 이 PC 안에서는 {local}:{number} · {host}:{number} 모두 응답합니다 (폰 연결까지 보장하지는 않습니다).", "info")
        ]
    # 같은 와이파이 주소가 막혔다 — 지금 윈도우가 이 네트워크를 어떤 프로필로 보는지 남긴다 (v1.6.6).
    reader = profile_reader or current_firewall_profile
    try:
        profile = str(reader() or "")
    except Exception:  # pragma: no cover - netsh 실행 실패
        profile = ""
    lines: list[tuple[str, str]] = [
        (f"🩺 진단: {local}:{number} 는 열렸는데 같은 와이파이 주소 {host}:{number} 연결이 실패했습니다 — 방화벽이 막고 있을 가능성이 큽니다.", "warn"),
    ]
    if profile:
        lines.append(
            (
                f"   ↳ 윈도우 방화벽의 지금 네트워크 프로필: {describe_firewall_profile(profile)} "
                "— v1.6.6 규칙은 모든 프로필(any) + 같은 서브넷(LocalSubnet)이라 "
                "공용으로 분류돼 있어도 적용됩니다.",
                "info",
            )
        )
    else:
        lines.append(
            (
                "   ↳ 네트워크 프로필을 읽지 못했습니다 — v1.6.6 규칙은 모든 프로필(any) + 같은 서브넷이라 "
                "공용으로 분류돼 있어도 적용됩니다.",
                "info",
            )
        )
    lines.extend(
        [
            ("   ↳ [🖥️ PC 서버 켜기]를 다시 누르면(UAC 자동 허용) 규칙을 다시 확인합니다.", "warn"),
            (
                "   ↳ 그래도 안 되면 공유기의 'AP 격리(클라이언트 격리)'나 폰이 다른 와이파이(2.4/5GHz·게스트)에 "
                "붙어 있는지 확인해 주세요.",
                "warn",
            ),
            ("   ↳ 또는 아래 한 줄을 '관리자 명령 프롬프트'에 붙여넣어 주세요:", "warn"),
            ("   " + backend_firewall_command(number), "cmd"),
        ]
    )
    return lines


# ────────────────────────────────────────────────────────────
# 8-C. QR 코드 (v1.6.5) — 폰 카메라로 접속 주소 열기
#
#   외부 라이브러리(qrcode·Pillow) 없이 표준 라이브러리만으로 QR 을 만든다.
#   바이트 모드 · 오류정정 M · 버전 1~10 — 200바이트가 넘는 주소까지 담는다.
#   ISO/IEC 18004 표준 순서(데이터 → 리드-솔로몬 ECC → 인터리브 → 마스크)를 따른다.
# ────────────────────────────────────────────────────────────

QR_TEXT_ENCODING = "utf-8"
QR_ECC_LEVEL = "M"
QR_MIN_VERSION = 1
QR_MAX_VERSION = 10

# 버전: (블록당 ECC 코드워드 수, ((블록 수, 블록당 데이터 코드워드 수), ...)) — 오류정정 M
_QR_M_BLOCKS: dict[int, tuple[int, tuple[tuple[int, int], ...]]] = {
    1: (10, ((1, 16),)),
    2: (16, ((1, 28),)),
    3: (26, ((1, 44),)),
    4: (18, ((2, 32),)),
    5: (24, ((2, 43),)),
    6: (16, ((4, 27),)),
    7: (18, ((4, 31),)),
    8: (22, ((2, 38), (2, 39))),
    9: (22, ((3, 36), (2, 37))),
    10: (26, ((4, 43), (1, 44))),
}

_QR_ALIGNMENT_POSITIONS: dict[int, tuple[int, ...]] = {
    1: (),
    2: (6, 18),
    3: (6, 22),
    4: (6, 26),
    5: (6, 30),
    6: (6, 34),
    7: (6, 22, 38),
    8: (6, 24, 42),
    9: (6, 26, 46),
    10: (6, 28, 50),
}

_QR_ECL_BITS = {"L": 1, "M": 0, "Q": 3, "H": 2}

_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_value = 1
for _i in range(255):
    _GF_EXP[_i] = _value
    _GF_LOG[_value] = _i
    _value <<= 1
    if _value & 0x100:
        _value ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _qr_rs_divisor(degree: int) -> list[int]:
    """리드-솔로몬 제수 다항식 (최고차항 1 제외)."""
    result = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(degree):
            result[j] = _gf_mul(result[j], root)
            if j + 1 < degree:
                result[j] ^= result[j + 1]
        root = _gf_mul(root, 2)
    return result


def _qr_rs_remainder(data: list[int], degree: int) -> list[int]:
    divisor = _qr_rs_divisor(degree)
    result = [0] * degree
    for byte in data:
        factor = byte ^ result[0]
        result.pop(0)
        result.append(0)
        if factor:
            for i in range(degree):
                result[i] ^= _gf_mul(divisor[i], factor)
    return result


def _qr_data_capacity_bytes(version: int) -> int:
    _ecc_len, groups = _QR_M_BLOCKS[version]
    return sum(count * length for count, length in groups)


def _qr_char_count_bits(version: int) -> int:
    return 8 if version <= 9 else 16


def qr_version_for(text: str) -> int:
    """이 글자를 담을 수 있는 가장 작은 QR 버전 (1~10)."""
    data = text.encode(QR_TEXT_ENCODING)
    for version in range(QR_MIN_VERSION, QR_MAX_VERSION + 1):
        capacity = _qr_data_capacity_bytes(version) * 8
        needed = 4 + _qr_char_count_bits(version) + len(data) * 8
        if needed <= capacity:
            return version
    raise ValueError(f"QR 로 담기에는 글자가 너무 깁니다 ({len(data)}바이트).")


def _qr_encode_codewords(text: str, version: int) -> list[int]:
    data = text.encode(QR_TEXT_ENCODING)
    capacity_bits = _qr_data_capacity_bytes(version) * 8
    bits: list[int] = []

    def append(value: int, length: int) -> None:
        for shift in range(length - 1, -1, -1):
            bits.append((value >> shift) & 1)

    append(0b0100, 4)  # 바이트 모드
    append(len(data), _qr_char_count_bits(version))
    for byte in data:
        append(byte, 8)
    if len(bits) > capacity_bits:
        raise ValueError("QR 데이터가 버전 용량을 넘었습니다.")
    append(0, min(4, capacity_bits - len(bits)))  # 종료 비트
    while len(bits) % 8:
        bits.append(0)
    codewords = [int("".join(str(bit) for bit in bits[i : i + 8]), 2) for i in range(0, len(bits), 8)]
    pad = (0xEC, 0x11)
    index = 0
    while len(codewords) < capacity_bits // 8:
        codewords.append(pad[index % 2])
        index += 1
    return codewords


def _qr_interleave(codewords: list[int], version: int) -> list[int]:
    ecc_len, groups = _QR_M_BLOCKS[version]
    blocks: list[list[int]] = []
    offset = 0
    for count, length in groups:
        for _ in range(count):
            blocks.append(codewords[offset : offset + length])
            offset += length
    eccs = [_qr_rs_remainder(block, ecc_len) for block in blocks]
    result: list[int] = []
    for i in range(max(len(block) for block in blocks)):
        for block in blocks:
            if i < len(block):
                result.append(block[i])
    for i in range(ecc_len):
        for ecc in eccs:
            result.append(ecc[i])
    return result


class _QrMatrix:
    """QR 모듈 행렬 — 기능 패턴·데이터 배치·마스크를 한 곳에서 그린다."""

    def __init__(self, version: int) -> None:
        self.version = version
        self.size = 21 + 4 * (version - 1)
        self.modules = [[False] * self.size for _ in range(self.size)]
        self.function = [[False] * self.size for _ in range(self.size)]

    def set(self, x: int, y: int, dark: bool) -> None:
        if 0 <= x < self.size and 0 <= y < self.size:
            self.modules[y][x] = bool(dark)
            self.function[y][x] = True

    def draw_finder(self, cx: int, cy: int) -> None:
        for dy in range(-1, 8):
            for dx in range(-1, 8):
                x, y = cx + dx, cy + dy
                if not (0 <= x < self.size and 0 <= y < self.size):
                    continue
                dark = (
                    (0 <= dx <= 6 and dy in (0, 6))
                    or (0 <= dy <= 6 and dx in (0, 6))
                    or (2 <= dx <= 4 and 2 <= dy <= 4)
                )
                self.set(x, y, dark)

    def draw_alignment(self, cx: int, cy: int) -> None:
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                self.set(cx + dx, cy + dy, max(abs(dx), abs(dy)) != 1)

    def draw_timing(self) -> None:
        for i in range(self.size):
            if not self.function[6][i]:
                self.set(i, 6, i % 2 == 0)
            if not self.function[i][6]:
                self.set(6, i, i % 2 == 0)

    def draw_function_patterns(self) -> None:
        self.draw_finder(0, 0)
        self.draw_finder(self.size - 7, 0)
        self.draw_finder(0, self.size - 7)
        self.draw_timing()
        positions = _QR_ALIGNMENT_POSITIONS.get(self.version, ())
        for cy in positions:
            for cx in positions:
                if (cx, cy) in ((6, 6), (6, positions[-1]), (positions[-1], 6)):
                    continue
                self.draw_alignment(cx, cy)
        self.draw_version()
        self.draw_format(0)  # 자리만 잡아 둔다 (마스크를 고른 뒤 다시 그린다)

    def draw_format(self, mask: int) -> None:
        data = (_QR_ECL_BITS[QR_ECC_LEVEL] << 3) | (mask & 0x7)
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        bits = ((data << 10) | rem) ^ 0x5412

        def bit(index: int) -> bool:
            return ((bits >> index) & 1) != 0

        for i in range(6):
            self.set(8, i, bit(i))
        self.set(8, 7, bit(6))
        self.set(8, 8, bit(7))
        self.set(7, 8, bit(8))
        for i in range(9, 15):
            self.set(14 - i, 8, bit(i))
        for i in range(8):
            self.set(self.size - 1 - i, 8, bit(i))
        for i in range(8, 15):
            self.set(8, self.size - 15 + i, bit(i))
        self.set(8, self.size - 8, True)

    def draw_version(self) -> None:
        if self.version < 7:
            return
        rem = self.version
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        bits = (self.version << 12) | rem
        for i in range(18):
            dark = ((bits >> i) & 1) != 0
            a = self.size - 11 + i % 3
            b = i // 3
            self.set(a, b, dark)
            self.set(b, a, dark)

    def place_codewords(self, codewords: list[int]) -> None:
        total = len(codewords) * 8
        index = 0
        right = self.size - 1
        while right >= 1:
            if right == 6:
                right = 5
            for vertical in range(self.size):
                for j in range(2):
                    x = right - j
                    upward = ((right + 1) & 2) == 0
                    y = (self.size - 1 - vertical) if upward else vertical
                    if not self.function[y][x] and index < total:
                        self.modules[y][x] = ((codewords[index >> 3] >> (7 - (index & 7))) & 1) != 0
                        index += 1
            right -= 2

    def apply_mask(self, mask: int) -> None:
        for y in range(self.size):
            for x in range(self.size):
                if self.function[y][x]:
                    continue
                if mask == 0:
                    invert = (x + y) % 2 == 0
                elif mask == 1:
                    invert = y % 2 == 0
                elif mask == 2:
                    invert = x % 3 == 0
                elif mask == 3:
                    invert = (x + y) % 3 == 0
                elif mask == 4:
                    invert = (x // 3 + y // 2) % 2 == 0
                elif mask == 5:
                    invert = (x * y) % 2 + (x * y) % 3 == 0
                elif mask == 6:
                    invert = ((x * y) % 2 + (x * y) % 3) % 2 == 0
                else:
                    invert = ((x + y) % 2 + (x * y) % 3) % 2 == 0
                if invert:
                    self.modules[y][x] = not self.modules[y][x]


def _qr_penalty(modules: list[list[bool]]) -> int:
    """ISO/IEC 18004 의 마스크 페널티 점수 (낮을수록 읽기 좋다)."""
    size = len(modules)
    score = 0
    rows = modules
    cols = [[modules[y][x] for y in range(size)] for x in range(size)]

    for line in list(rows) + list(cols):
        run = 1
        for i in range(1, size):
            if line[i] == line[i - 1]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)

    for y in range(size - 1):
        for x in range(size - 1):
            if modules[y][x] == modules[y][x + 1] == modules[y + 1][x] == modules[y + 1][x + 1]:
                score += 3

    pattern_a = [True, False, True, True, True, False, True, False, False, False, False]
    pattern_b = [False, False, False, False, True, False, True, True, True, False, True]
    for line in list(rows) + list(cols):
        for i in range(size - 10):
            segment = line[i : i + 11]
            if segment == pattern_a or segment == pattern_b:
                score += 40

    dark = sum(1 for row in modules for value in row if value)
    total = size * size
    k = (abs(dark * 20 - total * 10) + total - 1) // total - 1
    if k > 0:
        score += k * 10
    return score


def qr_matrix(
    text: str, *, mask: Optional[int] = None, version: Optional[int] = None
) -> list[list[bool]]:
    """글자를 QR 모듈 행렬(True=검정)로 만든다. mask 를 주면 그 마스크로 고정한다."""
    if not text:
        raise ValueError("QR 로 만들 글자가 비었습니다.")
    chosen = int(version or qr_version_for(text))
    if not (QR_MIN_VERSION <= chosen <= QR_MAX_VERSION):
        raise ValueError(f"지원하지 않는 QR 버전입니다: {chosen}")
    codewords = _qr_interleave(_qr_encode_codewords(text, chosen), chosen)
    best: Optional[tuple[int, list[list[bool]]]] = None
    masks = [int(mask)] if mask is not None else list(range(8))
    for candidate in masks:
        matrix = _QrMatrix(chosen)
        matrix.draw_function_patterns()
        matrix.place_codewords(codewords)
        matrix.apply_mask(candidate)
        matrix.draw_format(candidate)
        score = _qr_penalty(matrix.modules)
        if best is None or score < best[0]:
            best = (score, matrix.modules)
    assert best is not None
    return [list(row) for row in best[1]]


def qr_png_bytes(
    text: str,
    *,
    scale: int = 8,
    border: int = 4,
    mask: Optional[int] = None,
    version: Optional[int] = None,
) -> bytes:
    """QR 을 PNG 파일 바이트로 만든다 (모듈 1개 = scale 픽셀, 테두리 border 모듈)."""
    matrix = qr_matrix(text, mask=mask, version=version)
    modules = len(matrix)
    cell = max(1, int(scale))
    margin = max(0, int(border))
    size = (modules + margin * 2) * cell
    white = b"\xff\xff\xff"
    black = b"\x00\x00\x00"
    rows: list[bytes] = []
    for y in range(size):
        module_y = y // cell - margin
        row = bytearray()
        for x in range(size):
            module_x = x // cell - margin
            inside = 0 <= module_y < modules and 0 <= module_x < modules
            row += black if inside and matrix[module_y][module_x] else white
        rows.append(b"\x00" + bytes(row))  # PNG 필터 타입 0

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
        + chunk(b"IEND", b"")
    )


def qr_png_size(png: bytes) -> tuple[int, int]:
    """PNG 바이트의 (가로, 세로) 픽셀 — 안내·테스트용."""
    if len(png) < 24 or png[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("PNG 가 아닙니다.")
    return struct.unpack(">II", png[16:24])


def qr_default_path(name: str = "pickle-qr") -> Path:
    """QR PNG 를 둘 곳 — 바탕화면이 있으면 바탕화면, 없으면 임시 폴더."""
    desktop = Path.home() / "Desktop"
    folder = desktop if desktop.is_dir() else Path(tempfile.gettempdir())
    safe = re.sub(r"[^0-9A-Za-z가-힣._-]+", "-", name or "pickle-qr").strip("-") or "pickle-qr"
    return folder / f"{safe}.png"


def qr_save_png(text: str, path: Optional[Path | str] = None, *, scale: int = 8, border: int = 4) -> Path:
    """QR 을 PNG 파일로 저장하고 그 경로를 돌려준다 (Tk 창을 못 여는 환경의 대안)."""
    target = Path(path) if path is not None else qr_default_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(qr_png_bytes(text, scale=scale, border=border))
    return target


def server_binds_all(args: Sequence[object]) -> bool:
    """이 서버 명령이 폰(다른 기기)에서도 열리도록 0.0.0.0 에 바인딩됐는지."""
    items = [str(item) for item in args or ()]
    for flag in ("--host", "--web-hostname"):
        if flag in items:
            index = items.index(flag)
            if index + 1 < len(items) and items[index + 1] in ("0.0.0.0", "::"):
                return True
    return False


def host_from_header(value: str) -> str:
    """Host: 100.x.x.x:8765 → 100.x.x.x (IPv6 대괄호 유지)."""
    text = str(value or "").strip()
    if not text:
        return ""
    if text.startswith("["):
        end = text.find("]")
        return text[: end + 1] if end > 0 else text
    return text.split(":", 1)[0]


# ── 로그 · 세션 · 잠금 ──
class LogBuffer:
    """폰 로그 뷰어가 읽는 최근 로그 (메모리 링버퍼)."""

    def __init__(self, limit: int = 600):
        self._lock = threading.Lock()
        self._lines: list[dict[str, object]] = []
        self._limit = max(50, int(limit))
        self._seq = 0

    def add(self, text: str, tag: str = "plain") -> int:
        line = str(text or "")
        with self._lock:
            self._seq += 1
            self._lines.append({"seq": self._seq, "text": line, "tag": str(tag or "plain")})
            if len(self._lines) > self._limit:
                del self._lines[: len(self._lines) - self._limit]
            return self._seq

    @property
    def last_seq(self) -> int:
        with self._lock:
            return self._seq

    def since(self, since: object = 0, limit: int = 300) -> tuple[list[dict[str, object]], int]:
        try:
            after = int(since)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            after = 0
        with self._lock:
            items = [dict(line) for line in self._lines if int(line["seq"]) > after]
            seq = self._seq
        if limit > 0:
            items = items[-int(limit):]
        return items, seq

    def tail(self, count: int = 120) -> list[str]:
        with self._lock:
            return [str(line["text"]) for line in self._lines[-max(1, int(count)):]]


class PinGuard:
    """같은 주소에서 연속으로 PIN 을 틀리면 잠깐 막는다 (브루트포스 방어)."""

    def __init__(
        self,
        max_failures: int = MOBILE_MAX_FAILURES,
        lock_seconds: int = MOBILE_LOCK_SECONDS,
        clock: Callable[[], float] = time.time,
    ):
        self.max_failures = max(1, int(max_failures))
        self.lock_seconds = max(1, int(lock_seconds))
        self._clock = clock
        self._lock = threading.Lock()
        self._state: dict[str, dict[str, float]] = {}

    def retry_after(self, client: str = "") -> int:
        key = str(client or "?")
        with self._lock:
            state = self._state.get(key)
            if not state:
                return 0
            remaining = float(state.get("until", 0.0)) - float(self._clock())
        return max(0, int(remaining + 0.999))

    def fail(self, client: str = "") -> int:
        key = str(client or "?")
        now = float(self._clock())
        with self._lock:
            state = self._state.setdefault(key, {"count": 0.0, "until": 0.0})
            if float(state.get("until", 0.0)) > now:
                return max(1, int(float(state["until"]) - now + 0.999))
            state["count"] = float(state.get("count", 0.0)) + 1
            if state["count"] >= self.max_failures:
                state["count"] = 0.0
                state["until"] = now + self.lock_seconds
                return self.lock_seconds
        return 0

    def remaining(self, client: str = "") -> int:
        """잠기기 전까지 남은 시도 횟수."""
        key = str(client or "?")
        with self._lock:
            state = self._state.get(key) or {}
            try:
                used = int(float(state.get("count", 0.0)))
            except (TypeError, ValueError):  # pragma: no cover
                used = 0
        return max(0, self.max_failures - used)

    def succeed(self, client: str = "") -> None:
        with self._lock:
            self._state.pop(str(client or "?"), None)

    def reset(self) -> None:
        with self._lock:
            self._state.clear()


class RemoteSessions:
    """로그인 세션 토큰 (메모리에만 둔다 — 런처를 끄면 모두 사라진다)."""

    def __init__(
        self,
        ttl: int = MOBILE_SESSION_SECONDS,
        clock: Callable[[], float] = time.time,
        token_factory: Optional[Callable[[], str]] = None,
    ):
        self.ttl = max(60, int(ttl))
        self._clock = clock
        self._factory = token_factory or (lambda: secrets.token_urlsafe(32))
        self._lock = threading.Lock()
        self._tokens: dict[str, float] = {}

    def create(self) -> str:
        token = str(self._factory())
        with self._lock:
            self._prune()
            self._tokens[token] = float(self._clock()) + self.ttl
        return token

    def valid(self, token: str) -> bool:
        text = str(token or "")
        if not text:
            return False
        with self._lock:
            expiry = self._tokens.get(text)
            if expiry is None:
                return False
            if expiry <= float(self._clock()):
                self._tokens.pop(text, None)
                return False
        return True

    def revoke(self, token: str) -> None:
        with self._lock:
            self._tokens.pop(str(token or ""), None)

    def revoke_all(self) -> None:
        with self._lock:
            self._tokens.clear()

    def count(self) -> int:
        with self._lock:
            self._prune()
            return len(self._tokens)

    def _prune(self) -> None:
        now = float(self._clock())
        for token, expiry in list(self._tokens.items()):
            if expiry <= now:
                self._tokens.pop(token, None)


def session_cookie(token: str, max_age: int = MOBILE_SESSION_SECONDS) -> str:
    return (
        f"{MOBILE_COOKIE_NAME}={token}; Path=/; Max-Age={max(0, int(max_age))}; "
        "HttpOnly; SameSite=Lax"
    )


# ── 응답 · 라우터 ──
@dataclass
class RemoteResponse:
    status: int = 200
    body: bytes = b""
    content_type: str = "application/json; charset=utf-8"
    headers: dict[str, str] = field(default_factory=dict)
    # v1.6.11 — APK 같은 큰 파일은 메모리에 올리지 않고 파일에서 조각내어 보낸다.
    file_path: Optional[Path] = None
    file_size: int = 0

    @property
    def body_length(self) -> int:
        """Content-Length 로 알릴 길이 (파일이면 파일 크기)."""
        return int(self.file_size) if self.file_path is not None else len(self.body)


def json_response(payload: object, status: int = 200, headers: Optional[Mapping[str, str]] = None) -> RemoteResponse:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return RemoteResponse(status=status, body=body, headers=dict(headers or {}))


def file_response(path: Path | str, download_name: object = "") -> RemoteResponse:
    """파일 하나를 `attachment` 로 내려보내는 응답 (실제 전송은 핸들러가 조각내어 스트리밍)."""
    target = Path(path)
    try:
        size = int(target.stat().st_size)
    except OSError:
        size = 0
    name = str(download_name or "").strip() or target.name or "app.apk"
    return RemoteResponse(
        status=200,
        body=b"",
        content_type=APK_MIME_TYPE,
        headers={
            "Content-Disposition": content_disposition(name),
            "Accept-Ranges": "none",
        },
        file_path=target,
        file_size=size,
    )


def iter_response_chunks(response: RemoteResponse, chunk_size: int = EXPORT_APK_CHUNK) -> Iterable[bytes]:
    """응답 본문을 조각내어 돌려준다 (파일이면 읽는 만큼만 메모리에 둔다)."""
    if response.file_path is None:
        if response.body:
            yield response.body
        return
    with open(response.file_path, "rb") as handle:
        while True:
            chunk = handle.read(max(1024, int(chunk_size)))
            if not chunk:
                break
            yield chunk


def _header(headers: Mapping[str, str], name: str) -> str:
    target = name.lower()
    for key, value in (headers or {}).items():
        if str(key).lower() == target:
            return str(value)
    return ""


def token_from_headers(headers: Mapping[str, str]) -> str:
    """Authorization: Bearer … 또는 세션 쿠키에서 토큰을 꺼낸다."""
    auth = _header(headers, "Authorization")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    raw = _header(headers, "Cookie")
    if not raw:
        return ""
    try:
        jar = SimpleCookie()
        jar.load(raw)
    except Exception:  # pragma: no cover - 깨진 쿠키
        return ""
    morsel = jar.get(MOBILE_COOKIE_NAME)
    return morsel.value if morsel is not None else ""


class RemoteRouter:
    """모바일 리모콘의 HTTP 요청을 처리한다 (소켓과 분리해 테스트 가능).

    controller 는 아래 세 가지를 제공해야 한다.
        snapshot(host: str) -> dict
        logs(since: int) -> dict
        perform(action: str, project: str, target: str) -> tuple[bool, str]
    """

    def __init__(
        self,
        controller: object,
        pins: MobilePinStore,
        sessions: Optional[RemoteSessions] = None,
        guard: Optional[PinGuard] = None,
        version: str = APP_VERSION,
        office_receiver: Optional["OfficeHeartbeatReceiver"] = None,
    ):
        self.controller = controller
        self.pins = pins
        self.sessions = sessions or RemoteSessions()
        self.guard = guard or PinGuard()
        self.version = version
        self.office_receiver = office_receiver

    # ── 공개 진입점 ──
    def handle(
        self,
        method: str,
        path: str,
        query: Optional[Mapping[str, list[str]]] = None,
        headers: Optional[Mapping[str, str]] = None,
        body: bytes = b"",
        client: str = "",
    ) -> RemoteResponse:
        verb = str(method or "GET").upper()
        headers = headers or {}
        query = query or {}
        route = str(path or "/")
        try:
            if verb in ("GET", "HEAD"):
                return self._get(route, query, headers)
            if verb == "POST":
                return self._post(route, headers, body, client)
            return json_response({"ok": False, "error": "지원하지 않는 방식입니다."}, 405)
        except LauncherError as exc:
            return json_response({"ok": False, "error": str(exc)}, 400)
        except Exception as exc:  # pragma: no cover - 방어용
            return json_response({"ok": False, "error": f"서버 오류: {exc}"}, 500)

    # ── GET ──
    def _get(self, route: str, query: Mapping[str, list[str]], headers: Mapping[str, str]) -> RemoteResponse:
        if route in ("/", "/index.html"):
            return RemoteResponse(
                status=200,
                body=mobile_html(self.version).encode("utf-8"),
                content_type="text/html; charset=utf-8",
            )
        if route == "/healthz":
            return json_response({"ok": True, "app": "pickle-launcher", "version": self.version})
        if route == "/manifest.webmanifest":
            return RemoteResponse(
                status=200,
                body=json.dumps(MOBILE_MANIFEST, ensure_ascii=False).encode("utf-8"),
                content_type="application/manifest+json; charset=utf-8",
            )
        if route == "/icon.svg":
            return RemoteResponse(status=200, body=MOBILE_ICON_SVG.encode("utf-8"), content_type="image/svg+xml")

        token = token_from_headers(headers)
        protected = route in ("/api/state", "/api/logs", "/api/session") or route.startswith(EXPORT_APK_ROUTE)
        if protected:
            if not self.sessions.valid(token):
                return json_response({"ok": False, "error": "로그인이 필요합니다.", "need_login": True}, 401)
        if route == "/api/session":
            return json_response({"ok": True, "version": self.version})
        # ── 공유 APK 바로 다운로드 (v1.6.11) ──
        if route == EXPORT_APK_ROUTE:
            items = [public_apk_record(record, index) for index, record in enumerate(self._export_apks())]
            return json_response({"ok": True, "count": len(items), "items": items, "latest": items[0] if items else None})
        if route == EXPORT_APK_DOWNLOAD_ROUTE:
            return self._download_export_apk(query)
        if route == "/api/state":
            payload = dict(self.controller.snapshot(host_from_header(_header(headers, "Host"))))
            payload.setdefault("ok", True)
            payload["server"] = {"version": self.version}
            return json_response(payload)
        if route == "/api/logs":
            since = (query.get("since") or ["0"])[0]
            limit = (query.get("limit") or ["300"])[0]
            try:
                count = int(limit)
            except (TypeError, ValueError):
                count = 300
            return json_response(self.controller.logs(since, count))
        return json_response({"ok": False, "error": "없는 주소입니다."}, 404)

    # ── 공유 APK (v1.6.11) ──
    def _export_apks(self) -> list[dict[str, object]]:
        """런처(화면)가 상태에 적어 둔 공유 APK 목록 — 런처가 직접 기록한 것만 온다."""
        getter = getattr(self.controller, "export_apks", None)
        if getter is None:
            return []
        try:
            items = getter()
        except Exception:  # pragma: no cover - 화면이 닫힌 뒤 등
            return []
        if not isinstance(items, (list, tuple)):
            return []
        return [dict(item) for item in items if isinstance(item, Mapping)]

    def _download_export_apk(self, query: Mapping[str, list[str]]) -> RemoteResponse:
        """최근에 만든 `.apk` 하나를 실제 파일로 내려보낸다.

        `?index=0`(0=가장 최근) 또는 `?name=파일명` 으로 고를 수 있으나, 둘 다 **경로가 아니라**
        상태 목록에서 항목을 고르는 데만 쓰인다 (path traversal 불가).
        """
        records = self._export_apks()
        selector = (query.get("index") or query.get("name") or [""])[0]
        if not records:
            return json_response(
                {"ok": False, "error": "아직 만든 APK 파일이 없습니다. PC 실행기에서 [📦 APK 파일 만들기] 를 먼저 눌러 주세요."},
                404,
            )
        target = pick_exported_apk(records, selector)
        if target is None:
            return json_response(
                {"ok": False, "error": "그 APK 파일을 찾을 수 없습니다. 지워졌거나 옮겨졌으면 [📦 APK 파일 만들기] 를 다시 눌러 주세요."},
                404,
            )
        return file_response(target)

    # ── POST ──
    def _post(self, route: str, headers: Mapping[str, str], body: bytes, client: str) -> RemoteResponse:
        if len(body or b"") > MOBILE_MAX_BODY:
            return json_response({"ok": False, "error": "요청이 너무 큽니다."}, 413)
        payload = self._payload(body)

        # 사무실 서버(office-server-v2)의 하트비트 — PIN 세션·CSRF 없이 API 키로만 받는다.
        if route == "/api/office-heartbeat":
            if self.office_receiver is None:
                return json_response({"ok": False, "error": "이 실행기는 사무실 하트비트를 받지 않습니다."}, 503)
            return self.office_receiver.handle(payload, headers)

        if route == "/api/login":
            return self._login(payload, client)

        token = token_from_headers(headers)
        if not route.startswith("/api/"):
            return json_response({"ok": False, "error": "없는 주소입니다."}, 404)
        if not self.sessions.valid(token):
            return json_response({"ok": False, "error": "로그인이 필요합니다.", "need_login": True}, 401)
        # CSRF: 쿠키만으로는 실행되지 않게 사용자 정의 헤더를 요구한다 (SameSite=Lax 와 함께).
        if _header(headers, MOBILE_CSRF_HEADER) != "1":
            return json_response(
                {"ok": False, "error": "요청 형식이 올바르지 않습니다. (브라우저 새로고침 후 다시 시도)"}, 403
            )

        if route == "/api/logout":
            self.sessions.revoke(token)
            return json_response(
                {"ok": True, "message": "로그아웃했습니다."},
                headers={"Set-Cookie": session_cookie("", 0)},
            )
        if route == "/api/action":
            return self._action(payload)
        if route == "/api/pin":
            return self._change_pin(payload, token)
        if route == "/api/telegram":
            return self._save_telegram(payload)
        if route == "/api/tunnel":
            return self._save_tunnel(payload)
        return json_response({"ok": False, "error": "없는 주소입니다."}, 404)

    # ── 폰에서 붙여넣은 설정 저장 (v1.6.10) ──
    def _save_telegram(self, payload: Mapping[str, object]) -> RemoteResponse:
        """폰 리모콘에서 봇 토큰을 저장하고 chat_id 를 자동으로 찾는다.

        토큰 값은 응답·로그에 다시 담지 않는다 (상태만 돌려준다).
        """
        handler = getattr(self.controller, "save_telegram", None)
        if handler is None:  # pragma: no cover - 방어용
            return json_response({"ok": False, "error": "이 실행기는 텔레그램 설정을 받지 않습니다."}, 503)
        result = handler(payload.get("bot_token"), payload.get("chat_id"))
        return self._settings_response(result)

    def _save_tunnel(self, payload: Mapping[str, object]) -> RemoteResponse:
        """폰 리모콘에서 외부 터널 토큰을 저장한다 (tunnel_tokens.json)."""
        handler = getattr(self.controller, "save_tunnel", None)
        if handler is None:  # pragma: no cover - 방어용
            return json_response({"ok": False, "error": "이 실행기는 터널 설정을 받지 않습니다."}, 503)
        result = handler(payload.get("name"), payload.get("token"), payload.get("url"))
        return self._settings_response(result)

    def _settings_response(self, result: object) -> RemoteResponse:
        if not isinstance(result, Mapping):  # pragma: no cover - 방어용
            return json_response({"ok": False, "error": "설정을 저장하지 못했습니다."}, 500)
        body: dict[str, object] = {
            "ok": bool(result.get("ok")),
            "message": str(result.get("message") or ""),
            "error": str(result.get("error") or ""),
        }
        for key in ("chat_id", "chat_name", "has_token", "name", "url"):
            if key in result:
                body[key] = result[key]
        return json_response(body, 200 if body["ok"] else 400)

    def _payload(self, body: bytes) -> dict[str, object]:
        if not body:
            return {}
        try:
            data = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise LauncherError("요청 본문을 읽지 못했습니다.")
        if not isinstance(data, dict):
            raise LauncherError("요청 본문이 올바르지 않습니다.")
        return data

    def _login(self, payload: Mapping[str, object], client: str) -> RemoteResponse:
        retry = self.guard.retry_after(client)
        if retry:
            return json_response(
                {"ok": False, "error": f"너무 많이 틀렸습니다. {retry}초 뒤에 다시 시도해 주세요.", "retry_after": retry},
                429,
                {"Retry-After": str(retry)},
            )
        if not self.pins.matches(payload.get("pin")):
            locked = self.guard.fail(client)
            if locked:
                return json_response(
                    {
                        "ok": False,
                        "error": f"PIN 을 {MOBILE_MAX_FAILURES}번 틀렸습니다. {locked}초 동안 잠깁니다.",
                        "retry_after": locked,
                    },
                    429,
                    {"Retry-After": str(locked)},
                )
            left = self.guard.remaining(client)
            return json_response(
                {"ok": False, "error": f"PIN 이 맞지 않습니다. (남은 시도 {left}회)"}, 401
            )
        self.guard.succeed(client)
        token = self.sessions.create()
        return json_response(
            {"ok": True, "message": "연결됐습니다.", "version": self.version, "token": token},
            headers={"Set-Cookie": session_cookie(token)},
        )

    def _action(self, payload: Mapping[str, object]) -> RemoteResponse:
        action = str(payload.get("action") or "").strip()
        if action not in MOBILE_ACTIONS:
            return json_response(
                {"ok": False, "error": f"허용되지 않은 동작입니다: {action or '(없음)'}", "allowed": list(MOBILE_ACTIONS)},
                400,
            )
        project = str(payload.get("project") or "").strip()[:200]
        target = str(payload.get("target") or "").strip()[:200]
        ok, message = self.controller.perform(action, project, target)
        return json_response({"ok": bool(ok), "message": str(message or "")})

    def _change_pin(self, payload: Mapping[str, object], token: str) -> RemoteResponse:
        try:
            if payload.get("regenerate"):
                pin = self.pins.regenerate()
            else:
                pin = self.pins.set(payload.get("pin"))
        except LauncherError as exc:
            return json_response({"ok": False, "error": str(exc)}, 400)
        self.sessions.revoke_all()
        fresh = self.sessions.create()
        return json_response(
            {"ok": True, "message": "PIN 을 바꿨습니다.", "pin_digits": len(pin), "token": fresh},
            headers={"Set-Cookie": session_cookie(fresh)},
        )


class MobileHTTPServer(http.server.ThreadingHTTPServer):
    """모바일 리모콘용 HTTP 서버.

    윈도우에서는 SO_REUSEADDR 를 쓰지 않는다 — 윈도우의 SO_REUSEADDR 는
    '이미 쓰는 포트도 잡을 수 있게' 해 주기 때문에, 다른 프로그램이 쓰는 포트를
    가로챌 수 있다. 그래서 이미 쓰는 포트면 OSError 로 알리고 다음 포트로 넘어간다.
    """

    allow_reuse_address = not IS_WINDOWS
    daemon_threads = True
    # 접속이 몰려도(폰이 요청을 여러 개 보내며 기다릴 때) 연결 줄이 넘치지 않게 늘린다 (v1.6.15)
    request_queue_size = 64


class MobileRemoteServer:
    """폰 브라우저와 통신하는 내장 HTTP 서버 (ThreadingHTTPServer)."""

    def __init__(
        self,
        controller: object,
        pins: MobilePinStore,
        *,
        host: str = "0.0.0.0",
        port: object = MOBILE_DEFAULT_PORT,
        version: str = APP_VERSION,
        router: Optional[RemoteRouter] = None,
        httpd_factory: Optional[Callable[..., object]] = None,
        office_receiver: Optional["OfficeHeartbeatReceiver"] = None,
    ):
        self.controller = controller
        self.pins = pins
        self.host = host
        self.requested_port = normalize_mobile_port(port)
        self.port = 0
        self.version = version
        self.router = router or RemoteRouter(
            controller, pins, version=version, office_receiver=office_receiver
        )
        self._httpd_factory = httpd_factory or MobileHTTPServer
        self.httpd: Optional[object] = None
        self.thread: Optional[threading.Thread] = None
        self.last_error = ""

    @property
    def running(self) -> bool:
        return self.httpd is not None and self.thread is not None and self.thread.is_alive()

    @property
    def url(self) -> str:
        host = self.host if self.host not in ("", "0.0.0.0", "::") else "127.0.0.1"
        return f"http://{host}:{self.port}" if self.port else ""

    def start(self) -> tuple[bool, str]:
        if self.running:
            return True, f"모바일 리모콘이 이미 켜져 있습니다 (포트 {self.port})"
        handler = self._make_handler()
        last_error = ""
        for offset in range(MOBILE_PORT_ATTEMPTS):
            candidate = self.requested_port + offset
            if candidate > 65535:
                break
            try:
                httpd = self._httpd_factory((self.host, candidate), handler)
            except OSError as exc:
                last_error = str(exc)
                continue
            try:
                httpd.daemon_threads = True
            except Exception:  # pragma: no cover - 스텁
                pass
            self.httpd = httpd
            self.port = int(getattr(httpd, "server_address", ("", candidate))[1] or candidate)
            self.thread = threading.Thread(target=self._serve, name="pickle-mobile-remote", daemon=True)
            self.thread.start()
            self.last_error = ""
            return True, f"모바일 리모콘을 켰습니다 (포트 {self.port})"
        self.last_error = last_error or "포트를 열 수 없습니다"
        return False, (
            f"모바일 리모콘을 켜지 못했습니다 — {self.last_error}\n"
            f"(PC 방화벽에서 파이썬의 {self.requested_port} 포트 허용을 확인해 주세요)"
        )

    def _serve(self) -> None:  # pragma: no cover - 소켓 루프
        httpd = self.httpd
        if httpd is None:
            return
        try:
            httpd.serve_forever(poll_interval=0.4)  # type: ignore[attr-defined]
        except Exception:
            pass

    def stop(self) -> None:
        httpd, self.httpd = self.httpd, None
        self.thread = None
        if httpd is None:
            return
        for action in ("shutdown", "server_close"):
            try:
                getattr(httpd, action)()
            except Exception:  # pragma: no cover - 이미 닫힘
                pass

    # ── 실제 HTTP 처리기 ──
    def _make_handler(self):
        remote = self

        class _MobileHandler(http.server.BaseHTTPRequestHandler):
            server_version = f"PickleRemote/{remote.version}"
            sys_version = ""
            protocol_version = "HTTP/1.1"
            # v1.6.15 — 폰이 사라진 연결(와이파이 끊김·화면 꺼짐)을 0으로 묶지 않도록
            #   소켓 읽기/쓰기에도 시간 제한을 둔다. 기본값(None)이면 영원히 매달려 있다.
            timeout = 30

            def log_message(self, fmt, *args):  # 콘솔을 조용하게 (요청마다 출력하지 않는다)
                remote.last_request = (self.command, self.path, fmt % args)

            def _write(self, response: RemoteResponse) -> None:
                try:
                    self.send_response(int(response.status))
                    self.send_header("Content-Type", response.content_type)
                    self.send_header("Content-Length", str(response.body_length))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Referrer-Policy", "no-referrer")
                    for key, value in response.headers.items():
                        self.send_header(str(key), str(value))
                    self.end_headers()
                    if self.command == "HEAD" or not response.body_length:
                        return
                    # 파일(APK)은 조각내어 보낸다 — 50MB 를 통째로 메모리에 올리지 않는다 (v1.6.11)
                    for chunk in iter_response_chunks(response):
                        self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):  # pragma: no cover - 폰이 먼저 닫음
                    pass
                except OSError:  # pragma: no cover - 전송 중 파일이 지워짐 등
                    pass

            def _respond(self, method: str) -> None:
                parsed = urlsplit(self.path)
                query = parse_qs(parsed.query, keep_blank_values=True)
                body = b""
                if method == "POST":
                    try:
                        length = int(self.headers.get("Content-Length") or 0)
                    except ValueError:
                        length = 0
                    if length < 0 or length > MOBILE_MAX_BODY:
                        self._write(json_response({"ok": False, "error": "요청이 너무 큽니다."}, 413))
                        return
                    body = self.rfile.read(length) if length else b""
                headers = {str(key): str(value) for key, value in self.headers.items()}
                client = self.client_address[0] if self.client_address else ""
                try:
                    response = remote.router.handle(method, parsed.path, query, headers, body, client)
                except Exception as exc:  # pragma: no cover - 방어용
                    # 어떤 경우라도 폰에는 답을 준다 — 침묵이 '앞선 요청 진행 중' 먹통을 만든다
                    response = json_response({"ok": False, "error": f"서버 오류: {exc}"}, 500)
                self._write(response)

            def do_GET(self):  # noqa: N802 - 표준 라이브러리 규칙
                self._respond("GET")

            def do_HEAD(self):  # noqa: N802
                self._respond("HEAD")

            def do_POST(self):  # noqa: N802
                self._respond("POST")

        return _MobileHandler


# ── 화면(HTML/CSS/JS) ──
MOBILE_MANIFEST: dict[str, object] = {
    "name": "피클 리모콘",
    "short_name": "피클 리모콘",
    "start_url": "/",
    "display": "standalone",
    "background_color": "#0f1117",
    "theme_color": "#0f1117",
    "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml"}],
}

MOBILE_ICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 192 192">'
    '<rect width="192" height="192" rx="44" fill="#0f1117"/>'
    '<circle cx="96" cy="96" r="62" fill="#4f8cff" opacity="0.18"/>'
    '<text x="96" y="128" font-size="96" text-anchor="middle">🥒</text></svg>'
)

# ⚠ raw 문자열(r""" )이 아니라 일반 문자열입니다 —
#   이 안의 JavaScript 문자열 리터럴에서 줄바꿈은 반드시 \\n (백슬래시 두 개)로 적으세요.
#   백슬래시 하나면 렌더된 HTML 에 진짜 줄바꿈이 들어가 <script> 전체가
#   SyntaxError: Unterminated string literal 로 죽습니다 (v1.6.11 [연결] 먹통 사고).
#   tests/test_pickle_launcher_mobile_html.py 가 이 실수를 잡습니다.
MOBILE_HTML_TEMPLATE = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="format-detection" content="telephone=no">
<meta name="theme-color" content="#0f1117">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<title>피클 리모콘</title>
<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" href="/icon.svg" type="image/svg+xml">
<style>
:root{
  --bg:#0f1117; --card:#171b24; --card2:#1d2230; --line:#272d3b;
  --text:#e7ebf3; --sub:#94a0b4; --accent:#4f8cff; --ok:#46d19a;
  --warn:#ffc857; --err:#ff7b7b; --radius:16px;
}
*{box-sizing:border-box; -webkit-tap-highlight-color:transparent}
input,button,textarea{-webkit-user-select:text;user-select:auto;touch-action:manipulation}
input{-webkit-appearance:none;appearance:none;font-size:16px}
html,body{margin:0;padding:0;background:var(--bg);color:var(--text);
  font-family:-apple-system,BlinkMacSystemFont,"Pretendard","Malgun Gothic","Apple SD Gothic Neo",system-ui,sans-serif;
  font-size:16px;line-height:1.45;-webkit-text-size-adjust:100%}
body{padding:12px 12px calc(24px + env(safe-area-inset-bottom));max-width:520px;margin:0 auto}
.topbar{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:6px 4px 12px}
.brand{display:flex;align-items:center;gap:8px;font-weight:700;font-size:17px}
.ver{color:var(--sub);font-weight:500;font-size:12px}
.dot{width:9px;height:9px;border-radius:50%;background:var(--sub);box-shadow:0 0 0 4px rgba(255,255,255,.04)}
.dot.on{background:var(--ok)} .dot.off{background:var(--err)}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);
  padding:14px;margin:0 0 12px;box-shadow:0 8px 24px rgba(0,0,0,.18);position:relative;z-index:1}
h1{font-size:20px;margin:0 0 6px}
h2{font-size:14px;margin:0 0 10px;color:#c8d2e3;letter-spacing:.02em;display:flex;align-items:center;justify-content:space-between}
.sub{color:var(--sub);font-size:13px;margin:0 0 12px}
.hint{color:var(--sub);font-size:12px;margin:10px 0 0}
.err{color:var(--err);font-size:13px;min-height:18px;margin:10px 0 0;white-space:pre-wrap}
.login{margin-top:8vh;text-align:center;pointer-events:auto}
.login input{width:100%;margin:14px 0 10px;padding:16px 14px;font-size:26px;letter-spacing:10px;text-align:center;
  border-radius:14px;border:1px solid var(--line);background:#0c0f15;color:var(--text);font-family:ui-monospace,Menlo,Consolas,monospace;
  display:block;opacity:1}
.login label{display:block;text-align:left;color:var(--sub);font-size:13px;margin-top:6px}
.login input:focus{outline:2px solid rgba(79,140,255,.55);border-color:var(--accent)}
button{font-family:inherit;font-size:15px;border-radius:12px;border:1px solid var(--line);
  background:var(--card2);color:var(--text);padding:11px 14px;min-height:44px;cursor:pointer;font-weight:600}
button:active{transform:translateY(1px)}
button.primary{background:var(--accent);border-color:var(--accent);color:#fff;width:100%}
button.ghost{background:transparent;min-height:36px;padding:7px 12px;font-size:13px;color:var(--sub);font-weight:500}
button.danger{color:#ffd5d5;border-color:#4a2a2f;background:#2a1a1e}
button:disabled{opacity:.5}
.row{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
.row button{flex:1 1 33%;min-width:96px}
.item{padding:12px 0;border-top:1px solid var(--line)}
.item:first-child{border-top:none;padding-top:2px}
.item .name{font-weight:700;font-size:15px;display:flex;justify-content:space-between;gap:8px;align-items:baseline}
.chip{font-size:11px;color:#b8c6e0;background:#1b2436;border:1px solid #26314a;border-radius:999px;padding:2px 8px;white-space:nowrap}
.meta{color:var(--sub);font-size:12px;margin-top:3px;word-break:break-all}
.status{font-size:12px;margin-top:4px;color:var(--ok)}
.status.busy{color:var(--warn)}
.status.err{color:var(--err)}
.badge{font-size:12px;color:var(--sub)}
.link{display:inline-flex;align-items:center;justify-content:center;gap:6px;text-decoration:none;
  background:var(--accent);color:#fff;border-radius:12px;padding:11px 14px;min-height:44px;font-weight:700;font-size:15px;flex:1 1 60%}
.link.secondary{background:var(--card2);color:var(--text);border:1px solid var(--line);flex:0 0 auto}
.link.dl{flex:1 1 100%;flex-direction:column;gap:2px;background:#1f7a4d;border:1px solid #2b9a63;color:#fff;
  margin-top:8px;line-height:1.3;text-align:center}
.link.dl:active{transform:translateY(1px)}
.dlname{font-size:12px;font-weight:500;opacity:.92;word-break:break-all}
pre#log{margin:0;padding:10px;background:#0b0e14;border:1px solid var(--line);border-radius:12px;
  font-family:ui-monospace,Menlo,Consolas,monospace;font-size:11.5px;line-height:1.5;
  max-height:260px;overflow:auto;white-space:pre-wrap;word-break:break-all;color:#c8d2e3}
pre#log .err{color:var(--err);display:block} pre#log .ok{color:var(--ok);display:block}
pre#log .warn{color:var(--warn);display:block} pre#log .step{color:#c9b6ff;display:block}
pre#log .cmd{color:#7fd1ff;display:block} pre#log .info{color:#8fa0b8;display:block}
.toggle{font-size:12px;color:var(--sub);display:flex;align-items:center;gap:6px;font-weight:500}
.field{margin-top:8px}
.field label{display:block;color:var(--sub);font-size:12px;margin-bottom:4px}
.field input{width:100%;padding:12px;border-radius:12px;border:1px solid var(--line);background:#0c0f15;color:var(--text);
  font-family:ui-monospace,Menlo,Consolas,monospace;font-size:15px;display:block;opacity:1}
.field input:focus{outline:2px solid rgba(79,140,255,.55);border-color:var(--accent)}
.field button{margin-top:8px}
.field .hint{margin:8px 0 0}
.toast{position:fixed;left:50%;bottom:calc(18px + env(safe-area-inset-bottom));transform:translateX(-50%);
  background:#222a3a;border:1px solid #33405a;color:var(--text);padding:11px 16px;border-radius:999px;
  font-size:13px;max-width:92vw;box-shadow:0 10px 30px rgba(0,0,0,.4);z-index:50}
.toast.err{border-color:#5a2b32;color:#ffd5d5}
.hidden{display:none!important}
.empty{color:var(--sub);font-size:13px;padding:6px 0}
.warnbox{background:#2a2410;border:1px solid #4a3f16;color:#ffe6a8;border-radius:12px;padding:9px 11px;font-size:12px;margin-top:8px}
.banner{display:none;background:#2a1a1e;border:1px solid #5a2b32;color:#ffd5d5;border-radius:12px;
  padding:10px 12px;font-size:13px;margin-top:10px}
.banner.show{display:block}
.banner code{display:block;margin-top:6px;padding:6px 8px;background:#160d10;border-radius:8px;
  font-size:11.5px;white-space:pre-wrap;word-break:break-all;color:#ffe9e9}
</style>
</head>
<body>
<div class="topbar">
  <div class="brand"><span class="dot" id="dot"></span>피클 리모콘 <span class="ver">v__VERSION__</span></div>
  <button class="ghost hidden" id="logout">로그아웃</button>
</div>

<section class="card login" id="loginCard">
  <h1>PIN 으로 연결</h1>
  <p class="sub">PC 실행기 화면의 <b>현재 PIN</b> 을 넣어 주세요.</p>
  <label for="pin">PIN (숫자만)</label>
  <input id="pin" type="tel" inputmode="numeric" pattern="[0-9]*" maxlength="8"
         autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false"
         placeholder="숫자 PIN" enterkeyhint="go">
  <button class="primary" id="loginBtn" type="button">연결</button>
  <p class="err" id="loginErr" role="alert" aria-live="polite"></p>
  <p class="hint">PIN 을 5번 틀리면 1분 동안 잠깁니다.<br>PC 와 폰이 같은 Tailscale·Wi-Fi 에 있어야 합니다.</p>
  <div class="banner" id="connBanner"></div>
  <noscript><p class="err">이 화면은 자바스크립트가 필요합니다. 브라우저에서 JavaScript 를 켜 주세요.</p></noscript>
</section>

<main id="main" class="hidden">
  <section class="card">
    <h2>🏢 사무실 서버 <span class="badge" id="officeBadge">-</span></h2>
    <div id="office"><p class="empty">불러오는 중…</p></div>
    <div class="row">
      <button id="officeCheckBtn">🔍 지금 점검</button>
      <button id="officeUpdateBtn">🔄 업데이트 지시</button>
    </div>
  </section>

  <section class="card">
    <h2>자동 감시 <span class="badge" id="watchBadge">-</span></h2>
    <div class="row">
      <button id="watchBtn">자동 감시</button>
      <button id="stopAllBtn" class="danger">작업 모두 중지</button>
      <button id="updateBtn">📦 런처 업데이트</button>
      <button id="restartBtn" class="danger">🔁 런처 다시 시작</button>
    </div>
    <p class="hint" id="watchHint"></p>
  </section>

  <section class="card">
    <h2>✈️ 텔레그램으로 APK 받기 <span class="badge" id="tgBadge">-</span></h2>
    <div class="meta" id="tgInfo">불러오는 중…</div>
    <div class="field">
      <label for="tgToken">봇 토큰 (BotFather 가 준 값)</label>
      <input id="tgToken" type="password" autocomplete="off" autocapitalize="off" autocorrect="off"
             spellcheck="false" placeholder="123456789:AA...">
      <button class="primary" id="tgSaveBtn" type="button">저장하고 내 대화방 찾기</button>
      <p class="hint" id="tgHint">텔레그램에서 봇에게 /start 를 한 번 보낸 뒤 저장하면 대화방(chat_id)을 자동으로 찾습니다.</p>
      <p class="hint">프로젝트 카드의 [📦 APK 파일 만들기] 를 누르면 PC 에서 빌드해 이 대화방으로 바로 보냅니다.</p>
      <p class="hint">텔레그램을 쓰지 않아도 됩니다 — 빌드가 끝나면 아래 <b>📦 APK 파일 만들기</b> 카드에 <b>[⬇️ 내 폰으로 바로 다운받기]</b> 버튼이 생깁니다.</p>
    </div>
  </section>

  <section class="card">
    <h2>🌐 외부 터널 <span class="badge" id="tnBadge">-</span></h2>
    <div class="meta" id="tnInfo">불러오는 중…</div>
    <div class="field">
      <label for="tnName">프로젝트 이름</label>
      <input id="tnName" type="text" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="ai-novel-st">
      <label for="tnToken" style="margin-top:8px">터널 토큰 (Cloudflare)</label>
      <input id="tnToken" type="password" autocomplete="off" autocapitalize="off" autocorrect="off"
             spellcheck="false" placeholder="eyJhIjoi...">
      <label for="tnUrl" style="margin-top:8px">고정 주소 (선택)</label>
      <input id="tnUrl" type="url" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="https://novel.hancum.com">
      <button class="primary" id="tnSaveBtn" type="button">터널 토큰 저장</button>
      <p class="hint">저장해 두면 다음에 [🖥️ PC 서버] 를 켜를 때 cloudflared 가 함께 떠 LTE 로도 접속됩니다.</p>
    </div>
  </section>

  <section class="card">
    <h2>📦 APK 파일 만들기 — 내 폰으로 바로 받기 <span class="badge" id="apkBadge">-</span></h2>
    <div id="apkBox"><p class="empty">불러오는 중…</p></div>
    <p class="hint" id="apkHint">PC 에서 [📦 APK 파일 만들기] 를 누르면 빌드가 끝난 뒤 여기에 버튼이 생깁니다 — 앱마다 최신 1개만 보입니다(예전 APK 는 자동 정리). 텔레그램 봇 토큰이 없어도 됩니다.</p>
  </section>

  <section class="card">
    <h2>내 프로젝트</h2>
    <div id="projects"><p class="empty">불러오는 중…</p></div>
  </section>

  <section class="card">
    <h2>실행 중인 서버</h2>
    <div id="servers"><p class="empty">불러오는 중…</p></div>
  </section>

  <section class="card">
    <h2>실행 로그 <label class="toggle"><input type="checkbox" id="autoLog" checked> 자동</label></h2>
    <pre id="log"></pre>
  </section>
</main>

<div id="toast" class="toast hidden"></div>

<script>
(function(){
  "use strict";
  var state = null, logSeq = 0, busy = false, busySince = 0;
  var $ = function(id){ return document.getElementById(id); };
  // ── v1.6.15 — '앞선 요청' 하나가 끝나지 않아 폰 전체가 먹통이 되던 문제 ──
  //   ① 모든 요청에 시간 제한을 둔다 — 제한을 넘으면 스스로 끊는다(AbortController).
  //   ② 잠금(busy)은 성공·실패·시간초과·예외 어느 쪽으로 끝나도 반드시 풀린다.
  //   ③ 제한 시간이 지나도 남아 있는 잠금은 '낡은 잠금'으로 보고 다음 버튼에서 스스로 푼다.
  //   ④ [🔁 런처 다시 시작]·[작업 모두 중지] 같은 긴급 복구 버튼은 잠금과 상관없이 늘 눌린다.
  var REQUEST_TIMEOUT_MS = 12000;   // 요청 하나의 최대 대기 (PC 응답이 없으면 12초 뒤 취소)
  var BUSY_STALE_MS = 15000;        // 이보다 오래 잠겨 있으면 낡은 잠금으로 보고 푼다
  var EMERGENCY_ACTIONS = {restart: 1, stop: 1, stop_server: 1};
  // 쿠키가 막힌 브라우저(사생활 보호·앱 내 브라우저)에서도 로그인이 유지되도록
  // 서버가 준 토큰을 sessionStorage 에도 둔다 (v1.6.4).
  var TOKEN_KEY = "pickleRemoteToken";
  var token = "";
  try { token = window.sessionStorage.getItem(TOKEN_KEY) || ""; } catch(e) { token = ""; }
  function saveToken(value){
    token = String(value || "");
    try { if(token) window.sessionStorage.setItem(TOKEN_KEY, token); else window.sessionStorage.removeItem(TOKEN_KEY); } catch(e) {}
  }

  function api(path, options){
    options = options || {};
    var headers = Object.assign({"Content-Type":"application/json","X-Pickle-Remote":"1"}, options.headers || {});
    if(token) headers["Authorization"] = "Bearer " + token;
    var init = {method: options.method || "GET", credentials: "same-origin",
      headers: headers, body: options.body, cache: "no-store", mode: "same-origin"};
    var limit = options.timeout || REQUEST_TIMEOUT_MS;
    if(typeof AbortController === "undefined"){
      // 아주 오래된 브라우저 — 끊을 수단이 없어도 act() 가 잠금 감시 시계로 풀어 준다
      return fetch(path, init);
    }
    var ctrl = new AbortController(), timer = 0;
    init.signal = ctrl.signal;
    var request = fetch(path, init);
    // 응답 머리가 오지 않으면 limit 뒤에 요청을 취소하고 '시간 초과' 오류로 끝낸다
    return new Promise(function(resolve, reject){
      timer = setTimeout(function(){
        try { ctrl.abort(); } catch(e) {}
        var err = new Error("PC 응답 시간 초과 (" + Math.round(limit / 1000) + "초)");
        err.pickleTimeout = true;
        reject(err);
      }, limit);
      request.then(function(res){ clearTimeout(timer); resolve(res); },
                   function(err){ clearTimeout(timer); reject(err); });
    });
  }
  function el(tag, cls, text){ var n=document.createElement(tag); if(cls) n.className=cls; if(text!==undefined) n.textContent=text; return n; }
  function toast(text, bad){
    var box=$("toast"); box.textContent=text; box.className="toast"+(bad?" err":"");
    clearTimeout(toast._t); toast._t=setTimeout(function(){ box.className="toast hidden"; }, 2600);
  }
  function connProblem(show, detail){
    var box = $("connBanner"); if(!box) return;
    if(!show){ box.className = "banner"; box.innerHTML = ""; return; }
    box.innerHTML = "";
    box.appendChild(el("div", "", "PC 와 연결이 끊겼습니다. 폰이 같은 Wi-Fi·Tailscale 에 있는지, PC 실행기의 모바일 리모콘이 켜져 있는지 확인해 주세요."));
    if(detail) box.appendChild(el("code", "", detail));
    box.className = "banner show";
  }
  function loggedIn(){ connProblem(false); $("loginCard").classList.add("hidden"); $("main").classList.remove("hidden"); $("logout").classList.remove("hidden"); }
  function loggedOut(){ $("loginCard").classList.remove("hidden"); $("main").classList.add("hidden"); $("logout").classList.add("hidden"); }

  function login(){
    var pin = ($("pin").value || "").replace(/\\D/g, "");
    if(!pin){ $("loginErr").textContent = "PIN 을 넣어 주세요."; $("pin").focus(); return; }
    $("loginBtn").disabled = true; $("loginErr").textContent = ""; connProblem(false);
    api("/api/login", {method:"POST", body: JSON.stringify({pin: pin})}).then(function(res){
      return res.json().catch(function(){ return {}; }).then(function(data){
        $("loginBtn").disabled = false;
        if(res.ok){
          saveToken(data.token || "");
          $("pin").value=""; loggedIn(); probeDownloadAuth(); refresh(); pollLogs();
        }
        else { $("loginErr").textContent = data.error || ("로그인하지 못했습니다 (" + res.status + ")"); }
      });
    }).catch(function(){
      $("loginBtn").disabled=false;
      $("loginErr").textContent="PC 에 연결하지 못했습니다. 주소를 확인해 주세요.";
      connProblem(true, location.href);
    });
  }

  function act(action, project, target, label){
    var emergency = !!EMERGENCY_ACTIONS[action];
    if(busy && !emergency){
      var waited = Date.now() - busySince;
      if(waited < BUSY_STALE_MS){
        toast("잠깐만요 — 앞선 요청을 보내는 중입니다. (PC 응답이 없으면 잠금이 저절로 풀립니다)", true);
        return;
      }
      // v1.6.15 — 응답이 영영 오지 않아 남아 있던 낡은 잠금은 스스로 푼다 (예전엔 영구 먹통)
      busy = false;
    }
    busy = true; busySince = Date.now();
    var released = false;
    function release(){ if(!released){ released = true; busy = false; } }
    function done(res, data){
      release();
      if(res.status === 401){ saveToken(""); loggedOut(); toast("다시 로그인해 주세요.", true); return; }
      toast((data.ok ? "▶ " : "✕ ") + (data.message || data.error || "요청을 보냈습니다."), !data.ok);
      setDot(data.ok);
      refresh();
    }
    function failed(err){
      release();
      setDot(false);
      var name = label || action;
      if(err && err.pickleTimeout){
        if(emergency){
          toast(name + " — PC 가 응답하지 않습니다. 5~10초 뒤 이 화면을 새로고침해 주세요. (잠금은 풀었습니다)", true);
        } else {
          toast(name + " — PC 응답이 없어 " + Math.round(REQUEST_TIMEOUT_MS / 1000) + "초 뒤 취소했습니다. 잠금은 풀었습니다.", true);
        }
      } else {
        toast(name + " — 요청을 보내지 못했습니다. 잠금은 풀었습니다.", true);
      }
      connProblem(true, location.origin);
    }
    // try/catch + then/catch 어느 쪽으로 끝나도 release() 를 반드시 지나간다
    try {
      api("/api/action", {method:"POST", body: JSON.stringify({action: action, project: project || "", target: target || ""})})
        .then(function(res){
          return res.json().catch(function(){ return {}; }).then(function(data){ done(res, data); }, function(){ failed(null); });
        }, function(err){ failed(err); });
    } catch(err) { failed(err); }
  }

  function setDot(ok){ var d=$("dot"); d.className = "dot " + (ok===false ? "off" : "on"); }

  function projectCard(p){
    var box = el("div","item");
    var head = el("div","name"); head.appendChild(el("span", "", p.name || p.slug || "프로젝트")); head.appendChild(el("span","chip", p.mode_label || p.mode || ""));
    box.appendChild(head);
    box.appendChild(el("div","meta", p.dir || ""));
    box.appendChild(el("div","meta", "마지막: " + (p.last_updated || "기록 없음")));
    if(p.status){ box.appendChild(el("div","status" + (p.busy ? " busy" : ""), p.status)); }
    var row = el("div","row");
    function btn(text, action, cls){ var b=el("button", cls || "", text); b.onclick=function(){ act(action, p.key, "", text); }; row.appendChild(b); return b; }
    btn("🔄 최신 받기","sync");
    if(p.supports_web) btn("🌐 PC 웹","web");
    else if(p.supports_backend) btn("🖥️ PC 서버","web");
    if(p.supports_android) btn("🔌 USB 폰 설치","android");
    if(p.supports_android) btn("📦 APK 파일 만들기","export");
    if(p.busy){ var stop = el("button","danger","■ 중지"); stop.onclick=function(){ act("stop", p.key, "", "작업 중지"); }; row.appendChild(stop); }
    box.appendChild(row);
    return box;
  }

  function serverCard(s){
    var box = el("div","item");
    var head = el("div","name"); head.appendChild(el("span","", s.name || s.key)); head.appendChild(el("span","chip","포트 " + (s.port || "?")));
    box.appendChild(head);
    box.appendChild(el("div","meta", s.uptime || ""));
    box.appendChild(el("div","meta", s.url || ""));
    if(!s.shared){ box.appendChild(el("div","warnbox","PC 에서 이 서버를 다시 실행하면 폰에서도 열립니다. (지금은 PC 안에서만 열려 있음)")); }
    var row = el("div","row");
    if(s.phone_url){
      var a = el("a","link"); a.href=s.phone_url; a.target="_blank"; a.rel="noreferrer"; a.textContent="📱 폰에서 열기";
      row.appendChild(a);
    }
    var stop = el("button","danger","■ 중지"); stop.onclick=function(){ act("stop_server","",s.key,"서버 중지"); }; row.appendChild(stop);
    box.appendChild(row);
    return box;
  }

  function renderOffice(o){
    o = o || {};
    var box = $("office"); box.innerHTML = "";
    $("officeBadge").textContent = (o.badge || "⚪") + " " + (o.label || "미연결");
    var head = el("div","name");
    head.appendChild(el("span", "", o.version_text || o.version || "사무실 PC"));
    if(o.uptime_text) head.appendChild(el("span","chip","가동 " + o.uptime_text));
    box.appendChild(head);
    if(o.active_url){
      var row = el("div","row"), a = el("a","link","🏢 대시보드 열기");
      a.href = o.dashboard_url || o.active_url; a.target = "_blank"; a.rel = "noreferrer";
      row.appendChild(a); box.appendChild(row);
    }
    if(o.detail) box.appendChild(el("div","meta", o.detail));
    var lines = [];
    if(o.heartbeat && o.heartbeat.text) lines.push(o.heartbeat.text);
    if(o.render && o.render.text) lines.push(o.render.text);
    if(o.checked_ago) lines.push("마지막 확인 " + o.checked_ago + (o.source ? " · " + o.source : ""));
    if(!lines.length) lines.push("사무실 서버 주소를 PC 실행기에서 넣어 주세요.");
    lines.forEach(function(line){ box.appendChild(el("div","meta", line)); });
  }

  function renderTelegram(tg, ex){
    tg = tg || {}; ex = ex || {};
    var badge = $("tgBadge"), info = $("tgInfo");
    badge.textContent = tg.has_token ? ("토큰 있음 " + (tg.token_hint || "")) : "토큰 없음";
    var lines = [];
    lines.push(tg.has_token ? ("봇 토큰 " + (tg.token_hint || "저장됨")) : "봇 토큰 없음 — BotFather 토큰을 넣어 주세요");
    lines.push(tg.chat_id ? ("대화방 chat_id " + tg.chat_id) : "대화방 아직 없음 (저장하면 자동으로 찾습니다)");
    lines.push("APK 자동 전송 " + (tg.auto_send ? "켜짐" : "꺼짐"));
    if(ex.dir) lines.push("저장 폴더 " + ex.dir);
    info.textContent = lines.join(" · ");
  }

  // ── 공유 APK 바로 다운로드 (v1.6.11) ──
  // 링크를 누르면 쿠키 세션으로 바로 스트리밍다운로드된다.
  // 쿠키가 막힌 브라우저(사생활 보호·앱 내 브라우저)에서는 링크 이동에 세션이 실리지 않으므로,
  // 시작할 때 한 번 확인(probe)해 두고 안 되면 fetch+Bearer 로 받아 저장한다.
  var blobMode = false;
  function probeDownloadAuth(){
    fetch("/api/export-apk", {credentials:"same-origin", cache:"no-store"})
      .then(function(res){ blobMode = (res.status === 401); })
      .catch(function(){});
  }
  function fetchApkDownload(url, name){
    toast("APK 를 받는 중… 잠시만요.");
    var headers = {};
    if(token) headers["Authorization"] = "Bearer " + token;
    fetch(url, {credentials:"same-origin", headers:headers, cache:"no-store"})
      .then(function(res){
        if(res.status === 401){ saveToken(""); loggedOut(); toast("다시 로그인해 주세요.", true); return null; }
        if(!res.ok){ toast("다운로드하지 못했습니다 (" + res.status + ")", true); return null; }
        return res.blob();
      })
      .then(function(blob){
        if(!blob) return;
        var a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = name || "app.apk";
        document.body.appendChild(a); a.click();
        setTimeout(function(){ URL.revokeObjectURL(a.href); if(a.parentNode) a.parentNode.removeChild(a); }, 5000);
        toast("⬇️ 다운로드를 시작했습니다 — 알림을 열어 설치하세요.");
      })
      .catch(function(){ toast("다운로드하지 못했습니다.", true); });
  }

  function renderExport(ex){
    ex = ex || {};
    var items = ex.items || [], box = $("apkBox"), badge = $("apkBadge");
    if(!box) return;
    box.innerHTML = "";
    var ready = items.filter(function(it){ return it.exists; });
    badge.textContent = ready.length ? (ready.length + "개") : (items.length ? "파일 없음" : "없음");
    if(!ready.length){
      box.appendChild(el("p","empty", items.length
        ? "기록은 있지만 파일이 지워졌습니다 — PC 또는 이 화면의 [📦 APK 파일 만들기] 를 다시 눌러 주세요."
        : "아직 만든 APK 파일이 없습니다. PC 에서 [📦 APK 파일 만들기] 를 누르면 여기에 버튼이 생깁니다."));
      return;
    }
    // v1.6.14 — 같은 앱의 APK 는 최신 1개만 온다 (PC 가 예전 파일·기록을 정리한다)
    ready.slice(0, 6).forEach(function(it, index){
      var row = el("div", index ? "item" : "");
      var head = el("div","name");
      head.appendChild(el("span", "", it.name || "app.apk"));
      head.appendChild(el("span","chip", "APK " + (it.size_text || "?")));
      row.appendChild(head);
      var meta = [];
      if(it.project) meta.push(it.project);
      if(it.created_text) meta.push(it.created_text + " 생성");
      if(meta.length) row.appendChild(el("div","meta", meta.join(" · ")));
      var a = el("a","link dl");
      a.href = it.download || "/api/export-apk/download";
      a.setAttribute("download", it.name || "app.apk");
      a.appendChild(el("span", "", "⬇️ 내 폰으로 바로 다운받기"));
      a.appendChild(el("span", "dlname", "(" + (it.name || "app.apk") + " · " + (it.size_text || "?") + ")"));
      a.addEventListener("click", function(ev){ if(blobMode){ ev.preventDefault(); fetchApkDownload(a.href, it.name); } });
      row.appendChild(a);
      box.appendChild(row);
    });
    var hint = $("apkHint");
    if(hint){
      hint.textContent = ready.length > 6
        ? "앱마다 최신 1개만 보입니다 (전체 " + ready.length + "개 중 6개)."
        : "앱(프로젝트)마다 최신 APK 1개만 보입니다 — 새로 만들면 예전 APK 는 자동으로 정리됩니다.";
    }
  }

  function renderTunnel(tn){
    tn = tn || {};
    var entries = tn.entries || [], badge = $("tnBadge"), info = $("tnInfo");
    badge.textContent = entries.length ? (entries.length + "개 저장됨") : "없음";
    info.textContent = entries.length
      ? entries.map(function(e){ return e.name + (e.url ? " → " + e.url : ""); }).join(" · ")
      : "터널 토큰이 없습니다 — 로컬 서버(:8000)는 그대로 켜집니다.";
    if(!$("tnName").value && entries.length){ $("tnName").value = entries[0].name || ""; }
  }

  function postSetting(path, body, btn, busyText, doneText){
    if(!btn) return;
    btn.disabled = true; btn.textContent = busyText;
    api(path, {method:"POST", body: JSON.stringify(body)})
      .then(function(res){ return res.json().catch(function(){return {};}).then(function(data){
        btn.disabled = false; btn.textContent = doneText;
        if(res.status === 401){ saveToken(""); loggedOut(); toast("다시 로그인해 주세요.", true); return; }
        if(data.ok){ toast(data.message || "저장했습니다."); }
        else { toast(data.error || "저장하지 못했습니다.", true); }
        refresh();
      });})
      .catch(function(){ btn.disabled = false; btn.textContent = doneText; toast("PC 에 요청을 보내지 못했습니다.", true); });
  }

  function saveTelegram(){
    var value = ($("tgToken").value || "").trim();
    if(!value){ toast("봇 토큰을 넣어 주세요.", true); $("tgToken").focus(); return; }
    postSetting("/api/telegram", {bot_token: value}, $("tgSaveBtn"), "찾는 중…", "저장하고 내 대화방 찾기");
    $("tgToken").value = "";
  }

  function saveTunnel(){
    var name = ($("tnName").value || "").trim();
    var value = ($("tnToken").value || "").trim();
    var url = ($("tnUrl").value || "").trim();
    if(!name){ toast("프로젝트 이름을 넣어 주세요 (예: ai-novel-st).", true); $("tnName").focus(); return; }
    if(!value){ toast("터널 토큰을 넣어 주세요.", true); $("tnToken").focus(); return; }
    postSetting("/api/tunnel", {name: name, token: value, url: url}, $("tnSaveBtn"), "저장 중…", "터널 토큰 저장");
    $("tnToken").value = "";
  }

  function render(data){
    state = data;
    setDot(true);
    renderOffice(data.office);
    var watch = data.watch || {};
    $("watchBadge").textContent = watch.on ? ("켜짐 · " + (watch.interval || 3) + "분") : "꺼짐";
    $("watchBtn").textContent = watch.on ? "■ 자동 감시 끄기" : "▶ 자동 감시 켜기";
    $("watchBtn").onclick = function(){ act(watch.on ? "watch_off" : "watch_on", "", "", "자동 감시"); };
    $("watchHint").textContent = watch.last_checked ? ("마지막 확인 " + watch.last_checked + (watch.last_result ? " · " + watch.last_result : "")) : "아직 확인 기록이 없습니다.";
    $("stopAllBtn").onclick = function(){ act("stop","","","작업 중지"); };
    $("updateBtn").onclick = function(){ act("update","","","런처 업데이트"); };
    $("restartBtn").onclick = function(){
      if(!window.confirm("런처를 다시 시작할까요?\\n\\n돌고 있는 서버·빌드는 멈추고, 5~10초 뒤 같은 주소로 새 버전이 뜹니다.")) return;
      act("restart","","","런처 다시 시작");
    };
    renderTelegram(data.telegram, data.export);
    renderExport(data.export);
    renderTunnel(data.tunnel);

    var projects = data.projects || [], box = $("projects"); box.innerHTML = "";
    if(!projects.length){ box.appendChild(el("p","empty","아직 기록이 없습니다. PC 실행기에서 한 번 실행하면 여기에 남습니다.")); }
    projects.forEach(function(p){ box.appendChild(projectCard(p)); });

    var servers = data.servers || [], sbox = $("servers"); sbox.innerHTML = "";
    if(!servers.length){ sbox.appendChild(el("p","empty","실행 중인 서버가 없습니다. 프로젝트에서 [PC 웹]을 누르면 여기에 쌓입니다.")); }
    servers.forEach(function(s){ sbox.appendChild(serverCard(s)); });
  }

  // v1.6.15 — 2.5초 주기 조회가 응답 없는 요청으로 쌓이면 브라우저의 연결(6개)이 모두 묶여
  //   화면이 통째로 멈추던 문제를 막는다. 같은 조회는 한 번에 하나만 보낸다.
  var refreshing = false, polling = false;
  function refresh(){
    if(refreshing) return Promise.resolve();
    refreshing = true;
    return api("/api/state").then(function(res){
      if(res.status === 401){ saveToken(""); loggedOut(); return; }
      connProblem(false);
      return res.json().then(render);
    }, function(){ setDot(false); connProblem(true, location.origin); })
      .then(function(){ refreshing = false; }, function(){ refreshing = false; });
  }

  function applyLogs(data){
    var lines = data.lines || [];
    if(lines.length){
      var pre = $("log"), near = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 40;
      lines.forEach(function(line){
        var span = el("span", line.tag || "", line.text || "");
        pre.appendChild(span);
        logSeq = Math.max(logSeq, line.seq || logSeq);
      });
      while(pre.childNodes.length > 600){ pre.removeChild(pre.firstChild); }
      if(near) pre.scrollTop = pre.scrollHeight;
    }
    if(typeof data.next === "number") logSeq = Math.max(logSeq, data.next);
  }

  function pollLogs(){
    var box = $("autoLog");
    if(!box || !box.checked || polling) return;
    polling = true;
    api("/api/logs?since=" + logSeq).then(function(res){
      if(res.status === 401){ saveToken(""); loggedOut(); return; }
      return res.json().then(applyLogs);
    }, function(){})
      .then(function(){ polling = false; }, function(){ polling = false; });
  }

  $("officeCheckBtn").onclick = function(){ act("office_check", "", "", "사무실 점검"); };
  $("officeUpdateBtn").onclick = function(){ act("office_update", "", "", "사무실 업데이트"); };
  $("tgSaveBtn").onclick = saveTelegram;
  $("tnSaveBtn").onclick = saveTunnel;

  $("loginBtn").onclick = login;
  $("loginBtn").type = "button";
  $("pin").addEventListener("keydown", function(e){ if(e.key === "Enter") login(); });
  // 입력칸 바깥(카드 안)을 눌러도 PIN 칸에 초점이 가게 — 폰에서 "누를 수 없다"는 느낌을 없앤다
  $("loginCard").addEventListener("click", function(e){
    var t = e.target;
    if(t && (t.id === "pin" || t.tagName === "BUTTON" || t.tagName === "A")) return;
    try { $("pin").focus(); } catch(err) {}
  });
  $("logout").onclick = function(){ api("/api/logout",{method:"POST"}).then(function(){ saveToken(""); loggedOut(); }); };

  // 처음 열면 세션이 살아 있는지 확인한다 (있으면 바로 앱 화면).
  api("/api/session").then(function(res){
    if(res.ok){ loggedIn(); probeDownloadAuth(); refresh(); pollLogs(); }
    else if(!token){ connProblem(false); }
  })
    .catch(function(){ setDot(false); connProblem(true, location.origin); });
  // 폰 화면이 꺼져 있거나 다른 앱을 보고 있을 때는 조회하지 않는다 (연결이 쌓이지 않게, v1.6.15)
  setInterval(function(){
    if(document.hidden) return;
    if(!$("main").classList.contains("hidden")){ refresh(); pollLogs(); }
  }, 2500);
})();
</script>
</body>
</html>
"""


def mobile_html(version: str = APP_VERSION) -> str:
    """폰 화면(360~430px)용 HTML 한 장."""
    return MOBILE_HTML_TEMPLATE.replace("__VERSION__", str(version))


# ──────────────────────────────────────────────────────────────
# 8-D. 외부 터널 — Cloudflare Named Tunnel (v1.6.9)
#
#   집 PC 에서 켠 백엔드(예: AI 소설 스튜디오 :8000)를 폰이 LTE 로도 열 수 있도록
#   Cloudflare 의 '이름 있는 터널'(Named Tunnel)을 서버와 함께 켜고 끈다.
#
#   - 토큰·주소는 코드·깃허브에 넣지 않는다. 이 PC 의
#       (윈도우) %USERPROFILE%\.pickle-launcher\tunnel_tokens.json
#       (그 밖)  ~/.pickle-launcher/tunnel_tokens.json
#     에서만 읽는다 (%APPDATA%\PickleLauncher\tunnel_tokens.json 도 함께 읽는다).
#   - cloudflared.exe 가 없으면 공식 릴리스에서 %USERPROFILE%\.pickle-launcher\bin 으로 받는다.
#   - 명령: cloudflared tunnel --no-autoupdate --metrics 127.0.0.1:0 --loglevel info run
#     (--metrics·--loglevel 은 반드시 'run' **앞** — 뒤에 붙이면 도움말만 찍고 즉시 종료한다)
#   - 토큰은 명령줄이 아니라 TUNNEL_TOKEN 환경변수로만 넘긴다 (화면·로그에 남지 않게).
#   - 서버를 멈추거나 런처 창을 닫으면 cloudflared 도 함께 정리한다.
#   - 터널이 안 되더라도 로컬 서버(:8000)는 그대로 뜬다 — 외부 공개만 포기한다.
# ──────────────────────────────────────────────────────────────

TUNNEL_HOME_DIRNAME = ".pickle-launcher"
TUNNEL_TOKENS_FILENAME = "tunnel_tokens.json"
TUNNEL_BIN_DIRNAME = "bin"
CLOUDFLARED_RELEASE_BASE = "https://github.com/cloudflare/cloudflared/releases/latest/download"
CLOUDFLARED_MIN_BYTES = 1_000_000  # 정상 cloudflared 는 60MB 안팎 — 이보다 작으면 깨진 파일로 본다
TUNNEL_DEFAULT_METRICS = "127.0.0.1:0"  # 메트릭 포트를 0 으로 두어 다른 프로그램과 겹치지 않게
TUNNEL_DEFAULT_LOGLEVEL = "info"
TUNNEL_CONNECTED_MARKERS = (
    "registered tunnel connection",
    "connection registered",
)
TUNNEL_TOKENS_GROUPS = ("projects", "tunnels", "servers", "ports", "hosts")
TUNNEL_TOKENS_META = ("version", "comment", "_comment", "$schema")


def tunnel_home_dir() -> Path:
    """터널 설정·실행 파일을 두는 폴더 (환경변수 PICKLE_LAUNCHER_HOME 으로 바꿀 수 있다)."""
    override = str(os.environ.get("PICKLE_LAUNCHER_HOME") or "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / TUNNEL_HOME_DIRNAME


def tunnel_tokens_path() -> Path:
    """터널 토큰 파일의 **고정 경로** — 외부 .bat 파일이 이 경로에 바로 쓸 수 있다.

    윈도우: `%USERPROFILE%\\.pickle-launcher\\tunnel_tokens.json`
    """
    override = str(os.environ.get("PICKLE_LAUNCHER_TUNNEL_TOKENS") or "").strip()
    if override:
        return Path(override).expanduser()
    return tunnel_home_dir() / TUNNEL_TOKENS_FILENAME


def tunnel_bin_dir() -> Path:
    """cloudflared 실행 파일을 두는 폴더 (`%USERPROFILE%\\.pickle-launcher\\bin`)."""
    return tunnel_home_dir() / TUNNEL_BIN_DIRNAME


def cloudflared_binary_name(os_name: Optional[str] = None) -> str:
    return "cloudflared.exe" if (os_name or os.name) == "nt" else "cloudflared"


def cloudflared_local_path(binary_dir: Optional[Path | str] = None) -> Path:
    folder = Path(binary_dir) if binary_dir is not None else tunnel_bin_dir()
    return folder / cloudflared_binary_name()


def tunnel_tokens_paths(config_path: Optional[Path | str] = None) -> list[Path]:
    """읽어 볼 터널 설정 파일 — 앞에 있는 파일의 값이 이긴다."""
    paths = [tunnel_tokens_path()]
    try:
        folder = Path(config_path).parent if config_path is not None else config_dir()
    except (OSError, ValueError):  # pragma: no cover - 방어용
        folder = None
    if folder is not None and (folder / TUNNEL_TOKENS_FILENAME) not in paths:
        paths.append(folder / TUNNEL_TOKENS_FILENAME)
    return paths


_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*://", re.IGNORECASE)


def normalize_tunnel_url(url: object) -> str:
    """'novel.hancum.com' → 'https://novel.hancum.com' (끝 슬래시 제거)."""
    text = str(url or "").strip()
    if not text:
        return ""
    if not _SCHEME_RE.match(text):
        text = "https://" + text
    return text.rstrip("/")


def _tunnel_entry(value: object) -> Optional[dict[str, str]]:
    """설정 한 항목 → {'token','url'} (토큰이 없으면 None)."""
    if isinstance(value, str):
        token = value.strip()
        return {"token": token, "url": ""} if token else None
    if not isinstance(value, Mapping):
        return None
    token = str(value.get("token") or value.get("tunnel_token") or value.get("TUNNEL_TOKEN") or "").strip()
    url = str(value.get("url") or value.get("custom_url") or value.get("hostname") or "").strip()
    if not token:
        return None
    return {"token": token, "url": normalize_tunnel_url(url)}


def parse_tunnel_tokens(data: object) -> dict[str, dict[str, str]]:
    """tunnel_tokens.json 내용 → {이름 또는 포트: {'token','url'}}.

    받아들이는 형태 (섞여 있어도 된다):
        {"projects": {"ai-novel-st": {"token": "eyJ...", "url": "https://novel.hancum.com"}}}
        {"ports":    {"8000": {"token": "eyJ...", "url": "novel.hancum.com"}}}
        {"ai-novel-st": "eyJ..."}                     (이름 → 토큰 문자열)
        {"ai-novel-st": {"token": "eyJ...", "url": "..."}}
    """
    entries: dict[str, dict[str, str]] = {}
    if not isinstance(data, Mapping):
        return entries
    groups: list[Mapping] = []
    for group_name in TUNNEL_TOKENS_GROUPS:
        value = data.get(group_name)
        if isinstance(value, Mapping):
            groups.append(value)
    groups.append({key: value for key, value in data.items() if key not in TUNNEL_TOKENS_GROUPS + TUNNEL_TOKENS_META})
    for group in groups:
        for name, raw in group.items():
            label = str(name or "").strip()
            if not label:
                continue
            entry = _tunnel_entry(raw)
            if entry is None:
                continue
            entries.setdefault(label.lower(), entry)
    return entries


def read_tunnel_tokens_file(path: Path | str) -> dict[str, dict[str, str]]:
    """파일 하나를 읽어 터널 설정으로 바꾼다 (없거나 깨졌으면 빈 값)."""
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {}
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {}
    return parse_tunnel_tokens(data)


def load_tunnel_tokens(
    path: Optional[Path | str] = None,
    *,
    config_path: Optional[Path | str] = None,
) -> dict[str, dict[str, str]]:
    """터널 토큰 설정을 합쳐서 읽는다 — 앞(우선순위 높은) 파일의 값이 이긴다."""
    candidates = [Path(path)] if path is not None else tunnel_tokens_paths(config_path)
    merged: dict[str, dict[str, str]] = {}
    for candidate in candidates:
        for name, entry in read_tunnel_tokens_file(candidate).items():
            merged.setdefault(name, entry)
    return merged


@dataclass(frozen=True)
class TunnelSettings:
    """한 서버에 붙일 외부 터널 설정."""

    token: str = ""
    url: str = ""
    name: str = ""  # 어떤 설정 항목에 걸렸는지 (예: ai-novel-st · 8000)

    @property
    def enabled(self) -> bool:
        return bool(str(self.token).strip())

    @property
    def display_url(self) -> str:
        return self.url or "(고정 주소 없음)"


def _last_path_part(text: object) -> str:
    return re.split(r"[\\/]+", str(text or "").strip())[-1]


def tunnel_lookup_keys(
    *,
    name: object = "",
    slug: object = "",
    label: object = "",
    port: object = None,
    folder: object = "",
) -> list[str]:
    """터널 설정에서 이 서버를 찾을 때 시도할 이름들 (소문자·우선순위 순)."""
    keys: list[str] = []

    def add(value: object) -> None:
        text = str(value or "").strip().lower()
        if not text:
            return
        for variant in (text, _last_path_part(text)):
            variant = variant.strip()
            if variant and variant not in keys:
                keys.append(variant)

    add(slug)  # Kinam80/ai-novel-st → ai-novel-st 도 함께
    add(name)
    add(label)
    if str(folder or "").strip():
        add(_last_path_part(str(folder)))  # C:\dev\ai-novel-st → ai-novel-st
    number = str(port or "").strip()
    if number:
        for variant in (number, f"port:{number}", f":{number}"):
            if variant not in keys:
                keys.append(variant)
    return keys


def tunnel_settings_for(
    *,
    name: object = "",
    slug: object = "",
    label: object = "",
    port: object = None,
    folder: object = "",
    tokens: Optional[Mapping[str, Mapping[str, str]]] = None,
    config: Optional[Mapping[str, object]] = None,
) -> Optional[TunnelSettings]:
    """이 서버(이름·저장소·포트)에 맞는 터널 설정 — 토큰이 없으면 None."""
    entries: dict[str, dict[str, str]] = {
        str(key).lower(): dict(value)
        for key, value in (tokens or {}).items()
        if isinstance(value, Mapping)
    }
    if isinstance(config, Mapping):
        # config.json 의 "tunnels" 에 둔 경우도 받아 준다 (예전 방식·수동 편집)
        for key, value in parse_tunnel_tokens(config.get("tunnels")).items():
            entries.setdefault(key, value)
    if not entries:
        return None
    for key in tunnel_lookup_keys(name=name, slug=slug, label=label, port=port, folder=folder):
        entry = entries.get(key)
        if entry is None:
            continue
        token = str(entry.get("token") or "").strip()
        if not token:
            continue
        return TunnelSettings(token=token, url=str(entry.get("url") or ""), name=key)
    return None


def build_tunnel_command(
    binary: Path | str,
    *,
    metrics: str = TUNNEL_DEFAULT_METRICS,
    loglevel: str = TUNNEL_DEFAULT_LOGLEVEL,
    protocol: str = "",
) -> list[str]:
    """토큰(Named Tunnel) 실행 명령.

    `--metrics`·`--protocol`·`--loglevel` 은 서브커맨드 `run` **앞**에 와야 한다.
    뒤에 붙이면 cloudflared 가 그 플래그의 도움말만 찍고 즉시 종료한다
    (2026-12-07 사무실 PC 실기에서 확인한 버그 — 런처도 같은 순서를 지킨다).
    토큰은 명령줄에 넣지 않는다 (TUNNEL_TOKEN 환경변수로 넘긴다).
    """
    items = [str(binary), "tunnel", "--no-autoupdate", "--metrics", str(metrics)]
    if protocol:
        items += ["--protocol", str(protocol)]
    items += ["--loglevel", str(loglevel), "run"]
    return items


def tunnel_env(token: str, base: Optional[Mapping[str, str]] = None) -> dict[str, str]:
    """cloudflared 에 넘길 환경변수 — 토큰은 TUNNEL_TOKEN 으로만, 색은 끈다."""
    env = dict(base if base is not None else build_env())
    env["NO_COLOR"] = "1"
    env["TUNNEL_TOKEN"] = str(token)
    return env


def redact_tunnel_token(text: object, token: object) -> str:
    """로그 한 줄에서 토큰을 지운다 (cloudflared 가 토큰을 찍는 경우 대비)."""
    line = str(text or "")
    secret = str(token or "")
    return line.replace(secret, "***") if secret else line


def cloudflared_asset_name(system: Optional[str] = None, machine: Optional[str] = None) -> Optional[str]:
    """이 운영체제·CPU 에 맞는 공식 릴리스 파일 이름 (지원하지 않으면 None)."""
    system_name = (system or platform.system()).lower()
    machine_name = (machine or platform.machine()).lower()
    arch = {
        "amd64": "amd64",
        "x86_64": "amd64",
        "x64": "amd64",
        "arm64": "arm64",
        "aarch64": "arm64",
        "x86": "386",
        "i386": "386",
        "i686": "386",
    }.get(machine_name, machine_name)
    if system_name == "windows":
        return {"amd64": "cloudflared-windows-amd64.exe", "386": "cloudflared-windows-386.exe"}.get(arch)
    if system_name == "linux":
        return {
            "amd64": "cloudflared-linux-amd64",
            "arm64": "cloudflared-linux-arm64",
            "386": "cloudflared-linux-386",
            "arm": "cloudflared-linux-arm",
        }.get(arch)
    return None


def _curl_download(url: str, timeout: float = 300.0) -> Optional[bytes]:
    """SSL 검증·프록시 문제로 urllib 이 실패할 때 curl.exe 로 한 번 더 시도한다."""
    exe = shutil.which("curl") or shutil.which("curl.exe")
    if not exe:
        return None
    try:
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "cloudflared.download"
            proc = subprocess.run(
                [exe, "-L", "--fail", "--silent", "--show-error", "-o", str(target), str(url)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout,
            )
            if proc.returncode != 0 or not target.is_file():
                return None
            return target.read_bytes()
    except (OSError, subprocess.SubprocessError):
        return None


def _default_cloudflared_fetch(url: str, timeout: float = 300.0) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": f"PickleLauncher/{APP_VERSION}"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - 공식 릴리스 고정 주소
            return bytes(response.read())
    except (urllib.error.URLError, OSError) as exc:
        fallback = _curl_download(url, timeout=timeout)
        if fallback is not None:
            return fallback
        raise LauncherError(f"cloudflared 다운로드 실패: {exc}") from exc


def ensure_cloudflared(
    binary_dir: Optional[Path | str] = None,
    *,
    download: bool = True,
    opener: Optional[Callable[[str], bytes]] = None,
    log: Optional[Callable[[str], None]] = None,
    os_name: Optional[str] = None,
    asset: Optional[str] = None,
    asset_base: str = CLOUDFLARED_RELEASE_BASE,
    min_bytes: int = CLOUDFLARED_MIN_BYTES,
) -> Path:
    """cloudflared 실행 파일을 찾거나 내려받는다 (없으면 LauncherError)."""
    folder = Path(binary_dir) if binary_dir is not None else tunnel_bin_dir()
    local = folder / cloudflared_binary_name(os_name)
    say = log or (lambda _text: None)
    if local.is_file() and local.stat().st_size >= min_bytes:
        return local
    on_path = shutil.which("cloudflared")
    if on_path:
        return Path(on_path)
    if not download:
        raise LauncherError(
            "cloudflared 실행 파일이 없고 자동 다운로드가 꺼져 있습니다. "
            f"{local} 에 cloudflared.exe 를 넣어 주세요."
        )
    name = asset or cloudflared_asset_name()
    if not name:
        raise LauncherError(
            "이 운영체제에서는 cloudflared 자동 다운로드를 지원하지 않습니다. "
            f"cloudflared 를 직접 설치해 PATH 에 두거나 {local} 에 넣어 주세요."
        )
    url = f"{asset_base.rstrip('/')}/{name}"
    say(f"🌐 cloudflared 준비 중… ({name})")
    fetch = opener or _default_cloudflared_fetch
    data = fetch(url)
    if not data or len(data) < min_bytes:
        raise LauncherError("내려받은 cloudflared 파일이 손상되었습니다(용량 부족). 다시 시도해 주세요.")
    folder.mkdir(parents=True, exist_ok=True)
    tmp = local.with_name(local.name + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, local)
    try:
        os.chmod(local, 0o755)
    except OSError:  # pragma: no cover - 윈도우
        pass
    say(f"🌐 cloudflared 준비 완료: {local}")
    return local


def tunnel_spawn(
    args: Sequence[str],
    cwd: Optional[Path | str] = None,
    env: Optional[Mapping[str, str]] = None,
) -> "subprocess.Popen[str]":
    """cloudflared 를 창 없이 띄운다 (출력은 파이프로 받아 로그 탭에 보낸다)."""
    kwargs = popen_kwargs()
    if env is not None:
        kwargs["env"] = dict(env)
    return prepare_command(list(args)).spawn(cwd=str(cwd) if cwd else None, **kwargs)


@dataclass
class TunnelProcess:
    """돌고 있는 cloudflared 한 건."""

    key: str
    name: str = ""
    proc: Optional["subprocess.Popen[str]"] = None
    url: str = ""
    port: Optional[int] = None
    token: str = ""
    binary: str = ""
    started: float = field(default_factory=time.time)
    log_path: Optional[Path] = None
    last_line: str = ""
    connected: bool = False
    stopping: bool = False  # 이 실행기가 [■ 중지]로 직접 끝낸 경우 — 오류 경고를 남기지 않는다 (v1.6.9)
    reader: Optional[threading.Thread] = None

    @property
    def running(self) -> bool:
        try:
            return self.proc is not None and self.proc.poll() is None
        except (OSError, ValueError):  # pragma: no cover - 이미 정리된 프로세스
            return False

    @property
    def label(self) -> str:
        return self.url or self.name or self.key

    def uptime_text(self) -> str:
        seconds = int(max(0.0, time.time() - float(self.started or 0.0)))
        if seconds < 60:
            return f"{seconds}초"
        minutes = seconds // 60
        if minutes < 60:
            return f"{minutes}분"
        return f"{minutes // 60}시간 {minutes % 60}분"


class TunnelManager:
    """프로젝트(서버 열쇠)마다 cloudflared 를 하나씩 켜고 끈다.

    - 서버를 멈추면 그 서버의 터널도 같이 멈춘다 (ServerManager 가 불러 준다).
    - 터널이 죽어도 로컬 서버는 그대로 — 외부 공개만 끊기고 이유를 로그에 남긴다.
    - 토큰은 프로세스 환경변수로만 넘기고, 로그에 찍히면 지운다.
    """

    def __init__(
        self,
        *,
        spawn: Optional[Callable[..., "subprocess.Popen[str]"]] = None,
        ensure: Optional[Callable[..., Path]] = None,
        log: Optional[Callable[[str, str], None]] = None,
        clock: Callable[[], float] = time.time,
        binary_dir: Optional[Path | str] = None,
        download: bool = True,
    ):
        self._spawn = spawn or tunnel_spawn
        self._ensure_binary = ensure or ensure_cloudflared
        self._log_hook = log
        self._clock = clock
        self.binary_dir = Path(binary_dir) if binary_dir is not None else tunnel_bin_dir()
        self.download = download
        self._tunnels: dict[str, TunnelProcess] = {}
        self._lock = threading.RLock()

    # ── 로그 ──
    def _log(self, text: str, style: str = "info") -> None:
        hook = self._log_hook
        if hook is None:
            return
        try:
            hook(str(text), str(style))
        except Exception:  # pragma: no cover - 화면이 닫힌 뒤 등
            pass

    # ── 목록 ──
    def get(self, key: str) -> Optional[TunnelProcess]:
        with self._lock:
            return self._tunnels.get(str(key or ""))

    def is_running(self, key: str) -> bool:
        record = self.get(key)
        return bool(record is not None and record.running)

    def snapshot(self) -> list[TunnelProcess]:
        with self._lock:
            records = list(self._tunnels.values())
        return [record for record in records if record.running]

    def url_of(self, key: str) -> str:
        record = self.get(key)
        return record.url if record is not None and record.running else ""

    # ── 시작 ──
    def start(
        self,
        key: str,
        *,
        token: str,
        url: str = "",
        name: str = "",
        port: object = None,
        log_path: Optional[Path | str] = None,
        on_line: Optional[Callable[[str], None]] = None,
        cwd: Optional[Path | str] = None,
    ) -> tuple[bool, str]:
        """cloudflared 를 백그라운드로 띄운다 (토큰이 없으면 켜지 않고 이유를 돌려준다)."""
        key = str(key or "")
        secret = str(token or "").strip()
        address = normalize_tunnel_url(url)
        self.stop(key)
        if not secret:
            return False, "터널 토큰이 없어 외부 터널을 켜지 않았습니다."
        try:
            binary = self._ensure_binary(
                self.binary_dir,
                download=self.download,
                log=lambda text: self._log(str(text), "info"),
            )
        except Exception as exc:  # 다운로드 실패 · 지원하지 않는 OS 등
            message = f"⚠ 외부 터널을 켜지 못했습니다: {exc} — 로컬 서버는 그대로 실행 중입니다."
            self._log(message, "warn")
            return False, message
        args = build_tunnel_command(binary)
        self._log(f"🌐 외부 터널 시작 중: {address or '(고정 주소 없음)'}", "info")
        try:
            proc = self._spawn(args, str(cwd or Path(binary).parent), tunnel_env(secret))
        except OSError as exc:
            message = f"⚠ cloudflared 를 실행하지 못했습니다: {exc} — 로컬 서버는 그대로 실행 중입니다."
            self._log(message, "warn")
            return False, message
        record = TunnelProcess(
            key=key,
            name=str(name or key),
            proc=proc,
            url=address,
            port=int(port) if port else None,
            token=secret,
            binary=str(binary),
            started=float(self._clock()),
            log_path=Path(log_path) if log_path else None,
        )
        with self._lock:
            self._tunnels[key] = record
        record.reader = threading.Thread(
            target=self._pump,
            args=(record, on_line),
            name=f"tunnel-{key}",
            daemon=True,
        )
        record.reader.start()
        return True, f"🌐 외부 터널을 시작했습니다: {address or '(고정 주소 없음)'}"

    # ── 정지 ──
    def stop(self, key: str) -> None:
        """이 프로젝트의 cloudflared 만 멈춘다 (다른 터널·서버는 그대로)."""
        with self._lock:
            record = self._tunnels.pop(str(key or ""), None)
        if record is None:
            return
        record.stopping = True
        if record.proc is not None:
            try:
                kill_tree(record.proc)
            except OSError:  # pragma: no cover - 이미 끝난 프로세스
                pass
        self._log(f"■ 외부 터널을 멈췄습니다: {record.label}", "warn")

    def stop_all(self) -> None:
        with self._lock:
            keys = list(self._tunnels)
        for key in keys:
            self.stop(key)

    # ── 출력 읽기 ──
    def _pump(self, record: TunnelProcess, on_line: Optional[Callable[[str], None]]) -> None:
        stream = getattr(record.proc, "stdout", None)
        if stream is not None:
            try:
                for raw in stream:
                    line = redact_tunnel_token(clean_output_line(raw), record.token)
                    if not line:
                        continue
                    record.last_line = line
                    self._write_log(record, line)
                    if not record.connected and any(
                        marker in line.lower() for marker in TUNNEL_CONNECTED_MARKERS
                    ):
                        record.connected = True
                        self._log(
                            f"✔ 외부 터널 연결 성공: {record.url or '(고정 주소 없음)'} — 인터넷(LTE)에서도 접속됩니다.",
                            "ok",
                        )
                    if on_line is not None:
                        try:
                            on_line(line)
                        except Exception:  # pragma: no cover - 화면이 닫힌 뒤 등
                            pass
            except (OSError, ValueError):  # pragma: no cover - 파이프가 먼저 닫힘
                pass
        while record.running:
            time.sleep(0.4)
        code = record.proc.poll() if record.proc is not None else None
        self._write_log(record, f"■ 외부 터널 종료 (종료 코드 {code})")
        if code not in (0, None) and not record.stopping:
            self._log(
                f"⚠ 외부 터널이 종료되었습니다 (종료 코드 {code}) — 터널 토큰·인터넷 연결을 확인해 주세요. "
                "로컬 서버는 그대로 실행 중입니다.",
                "warn",
            )

    @staticmethod
    def _write_log(record: TunnelProcess, line: str) -> None:
        if record.log_path is None:
            return
        try:
            record.log_path.parent.mkdir(parents=True, exist_ok=True)
            with record.log_path.open("a", encoding="utf-8") as handle:
                handle.write(f"[{time.strftime('%H:%M:%S')}] {line}\n")
        except OSError:  # pragma: no cover - 디스크 문제
            pass


def save_tunnel_token(
    name: str,
    token: str,
    url: object = "",
    *,
    path: Optional[Path | str] = None,
) -> Path:
    """터널 토큰을 고정 경로의 tunnel_tokens.json 에 저장한다 (토큰을 비우면 그 항목을 지운다)."""
    target = Path(path) if path is not None else tunnel_tokens_path()
    key = str(name or "").strip()
    if not key:
        raise LauncherError("터널을 붙일 프로젝트 이름을 적어 주세요 (예: ai-novel-st).")
    data: dict[str, object] = {}
    try:
        loaded = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data = loaded
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        data = {}
    projects = data.get("projects")
    if not isinstance(projects, dict):
        projects = {}
    secret = str(token or "").strip()
    if secret:
        entry: dict[str, str] = {"token": secret}
        address = normalize_tunnel_url(url)
        if address:
            entry["url"] = address
        projects[key] = entry
    else:
        projects.pop(key, None)
    data["projects"] = projects
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, target)
    _restrict_file(target)
    return target


def tunnel_summary_lines(
    path: Optional[Path | str] = None,
    *,
    config_path: Optional[Path | str] = None,
) -> list[str]:
    """--self-test·--tunnel-info 에서 보여 줄 터널 설정 요약 (토큰 값은 찍지 않는다)."""
    target = Path(path) if path is not None else tunnel_tokens_path()
    lines = [
        f"터널 설정  : {target}",
        f"cloudflared: {cloudflared_local_path()}",
        f"   내려받기: {CLOUDFLARED_RELEASE_BASE}/cloudflared-windows-amd64.exe",
    ]
    entries = load_tunnel_tokens(path, config_path=config_path)
    if not entries:
        lines.append("터널 토큰  : 없음 (로컬 서버만 실행 — 외부 공개 안 함)")
        return lines
    for name, entry in sorted(entries.items()):
        lines.append(f"터널 토큰  : {name} → {entry.get('url') or '주소 미지정'} (토큰 있음)")
    return lines


# ──────────────────────────────────────────────────────────────
# 8-C. 사무실 서버 모니터링 · 원격 업데이트 지시 (v1.6.0)
#
#   사무실 PC 에서 도는 office-server-v2(Render 대용)의 상태를
#   집 PC 실행기와 폰 리모콘에서 한눈에 본다.
#   - GET  {office_server_url}/health                 (공개)
#   - GET  {office_server_url}/api/office/status      (X-API-Key, 상세)
#   - POST {office_server_url}/api/office/update-check (X-API-Key)
#   - POST {이 실행기}/api/office-heartbeat           (사무실 서버 → 실행기)
#   - GET  {office_render_url}/health                 (Render 예비 서버)
#
#   확인은 항상 백그라운드 스레드에서 하므로 화면(Tk)이 멈추지 않는다.
# ──────────────────────────────────────────────────────────────

OFFICE_DEFAULT_RENDER_URL = "https://insight-now-app.onrender.com"
OFFICE_POLL_DEFAULT_SEC = 30
OFFICE_POLL_MIN_SEC = 5
OFFICE_POLL_MAX_SEC = 3600
OFFICE_HTTP_TIMEOUT = 6.0
OFFICE_HEARTBEAT_STALE_SEC = 180  # 이보다 오래된 하트비트는 '오래됨'으로 본다

OFFICE_STATE_UNSET = "unset"
OFFICE_STATE_UP = "up"
OFFICE_STATE_STARTING = "starting"
OFFICE_STATE_DOWN = "down"

OFFICE_BADGES: dict[str, str] = {
    OFFICE_STATE_UNSET: "⚪",
    OFFICE_STATE_UP: "🟢",
    OFFICE_STATE_STARTING: "🟡",
    OFFICE_STATE_DOWN: "🔴",
}
OFFICE_LABELS: dict[str, str] = {
    OFFICE_STATE_UNSET: "미연결",
    OFFICE_STATE_UP: "정상",
    OFFICE_STATE_STARTING: "시작 중",
    OFFICE_STATE_DOWN: "끊김",
}
OFFICE_STATE_COLORS: dict[str, str] = {
    OFFICE_STATE_UNSET: "#5b6472",
    OFFICE_STATE_UP: "#128a52",
    OFFICE_STATE_STARTING: "#a06a00",
    OFFICE_STATE_DOWN: "#b3261e",
}
OFFICE_TUNNEL_BLOCKED_STATUSES = ("blocked", "error")
OFFICE_URL_SUFFIXES = ("/health", "/dashboard", "/api/office/status", "/api/office/update-check")


def normalize_office_url(value: object) -> str:
    """사무실 서버 주소를 'http(s)://호스트[:포트][/경로]' 로 정리한다.

    scheme 이 없으면 https:// 를 붙이고, 끝에 붙은 /health·/dashboard 같은 경로는 잘라낸다.
    알아볼 수 없으면 빈 문자열. (설정 파일에 무엇이 들어 있어도 여기서 한 번 거른다)
    """
    text = str(value or "").strip().strip('"').strip("'")
    if not text:
        return ""
    if not re.match(r"^[A-Za-z][A-Za-z0-9+.\-]*://", text):
        text = "https://" + text
    try:
        parsed = urlsplit(text)
    except ValueError:
        return ""
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    if not re.match(r"^[A-Za-z0-9.\-_:\[\]]+$", parsed.netloc):
        return ""
    path = parsed.path.rstrip("/")
    for suffix in OFFICE_URL_SUFFIXES:
        if path.endswith(suffix):
            path = path[: -len(suffix)].rstrip("/")
    return urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


def normalize_office_poll_interval(value: object) -> int:
    """확인 주기(초) — 5초~1시간 밖의 값은 기본 30초로 돌린다."""
    try:
        seconds = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return OFFICE_POLL_DEFAULT_SEC
    if seconds < OFFICE_POLL_MIN_SEC or seconds > OFFICE_POLL_MAX_SEC:
        return OFFICE_POLL_DEFAULT_SEC
    return seconds


def mask_secret_key(value: object) -> str:
    """API 키를 화면에 보여 줄 때 쓰는 가림 문자열 (끝 4자리만 남긴다)."""
    text = str(value or "").strip()
    if not text:
        return ""
    if len(text) <= 6:
        return "•" * len(text)
    return "•" * 6 + text[-4:]


def clock_text(moment: object) -> str:
    """시각을 '12-05 13:48:02' 형태로 (비어 있으면 빈 문자열)."""
    try:
        value = float(moment)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return ""
    if value <= 0:
        return ""
    return time.strftime("%m-%d %H:%M:%S", time.localtime(value))


def format_duration(seconds: object) -> str:
    """초를 '3일 4시간 · 12분 30초 · 8초' 처럼 읽기 좋게."""
    try:
        total = int(float(seconds))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return ""
    if total < 0:
        total = 0
    days, rest = divmod(total, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    if days:
        return f"{days}일 {hours}시간"
    if hours:
        return f"{hours}시간 {minutes}분"
    if minutes:
        return f"{minutes}분 {secs}초"
    return f"{secs}초"


def format_ago(moment: object, now: Optional[float] = None) -> str:
    """'12초 전' / '3분 전' (시각이 없으면 빈 문자열)."""
    try:
        value = float(moment)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return ""
    if value <= 0:
        return ""
    current = float(now) if now is not None else time.time()
    return format_duration(max(0.0, current - value)) + " 전"


def _float_or_none(value: object) -> Optional[float]:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _parse_json(body: bytes) -> object:
    if not body:
        return None
    try:
        return json.loads(body.decode("utf-8", "replace"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def http_json_request(
    url: str,
    headers: Optional[Mapping[str, str]] = None,
    method: str = "GET",
    timeout: float = OFFICE_HTTP_TIMEOUT,
) -> tuple[int, object, str]:
    """JSON 한 번 주고받기 → (HTTP 코드, 파싱한 값, 오류 문구).

    코드 0 + 오류 문구는 '연결 자체를 못 했다'는 뜻이다 (응답 없음 · 시간 초과).
    """
    payload_headers = {
        "User-Agent": f"PickleLauncher/{APP_VERSION}",
        "Accept": "application/json",
        "Cache-Control": "no-store",
    }
    for key, value in (headers or {}).items():
        payload_headers[str(key)] = str(value)
    verb = str(method or "GET").upper()
    data = b"" if verb == "POST" else None
    request = urllib.request.Request(str(url), data=data, method=verb, headers=payload_headers)
    try:
        with urllib.request.urlopen(request, timeout=float(timeout)) as response:  # noqa: S310 - 사용자가 지정한 주소
            body = response.read(512 * 1024)
            code = int(getattr(response, "status", 200) or 200)
    except urllib.error.HTTPError as exc:
        body = b""
        try:
            body = exc.read(64 * 1024)
        except Exception:  # pragma: no cover - 본문이 없는 오류
            pass
        return int(exc.code or 0), _parse_json(body), f"HTTP {exc.code}"
    except (urllib.error.URLError, OSError, ValueError) as exc:
        reason = getattr(exc, "reason", exc)
        return 0, None, str(reason) or type(exc).__name__
    except Exception as exc:  # pragma: no cover - 방어용
        return 0, None, f"{type(exc).__name__}: {exc}"
    return code, _parse_json(body), ""


def office_state_from_health(payload: object) -> dict[str, object]:
    """/health 응답을 🟢/🟡/🔴 판정과 표시 값으로 바꾼다."""
    result: dict[str, object] = {
        "state": OFFICE_STATE_DOWN,
        "detail": "",
        "status": "",
        "version": "",
        "uptime_sec": None,
        "tunnel_url": "",
        "tunnel_status": "",
        "tunnel_blocked": False,
        "host_mode": "",
        "local_url": "",
        "timestamp": "",
    }
    if not isinstance(payload, Mapping):
        result["detail"] = "응답을 읽지 못했습니다"
        return result

    tunnel_url = normalize_office_url(payload.get("tunnel_url"))
    tunnel_status = str(payload.get("tunnel_status") or "").strip().lower()
    status = str(payload.get("status") or "").strip().lower()
    blocked = bool(payload.get("tunnel_blocked")) or tunnel_status in OFFICE_TUNNEL_BLOCKED_STATUSES
    result.update(
        {
            "status": status,
            "version": str(payload.get("version") or ""),
            "uptime_sec": _float_or_none(payload.get("uptime_sec")),
            "tunnel_url": tunnel_url,
            "tunnel_status": tunnel_status,
            "tunnel_blocked": blocked,
            "host_mode": str(payload.get("host_mode") or ""),
            "local_url": str(payload.get("local_url") or ""),
            "timestamp": str(payload.get("timestamp") or ""),
        }
    )

    if blocked:
        result["state"] = OFFICE_STATE_DOWN
        result["detail"] = "터널이 막혔습니다" + (f" ({tunnel_status})" if tunnel_status else "")
    elif status in ("error", "failed", "down"):
        result["state"] = OFFICE_STATE_DOWN
        result["detail"] = f"서버가 오류를 보고했습니다 ({status})"
    elif tunnel_status == "up":
        result["state"] = OFFICE_STATE_UP
    elif tunnel_status == "starting":
        result["state"] = OFFICE_STATE_STARTING
        result["detail"] = "터널 주소를 여는 중입니다"
    elif tunnel_status == "disabled":
        result["state"] = OFFICE_STATE_STARTING
        result["detail"] = "터널이 꺼져 있어 사무실 PC 안에서만 열립니다"
    elif status in ("ok", "healthy", "up"):
        result["state"] = OFFICE_STATE_STARTING
        result["detail"] = "터널 상태를 확인하는 중입니다"
    else:
        result["state"] = OFFICE_STATE_DOWN
        result["detail"] = "상태를 알 수 없습니다" + (f" ({tunnel_status})" if tunnel_status else "")
    return result


def version_text(value: object) -> str:
    """버전 표시 — 숫자로 시작하면 'v1.0.0', 'dev' 같은 값은 그대로."""
    text = str(value or "").strip()
    if not text:
        return ""
    return f"v{text}" if text[:1].isdigit() else text


def office_summary_text(status: Mapping[str, object]) -> str:
    """'🟢 정상 · v1.0.0 · 가동 3시간 12분' 한 줄."""
    state = str(status.get("state") or OFFICE_STATE_UNSET)
    parts = [f"{OFFICE_BADGES.get(state, '⚪')} {OFFICE_LABELS.get(state, '미연결')}"]
    version = version_text(status.get("version"))
    if version:
        parts.append(version)
    if status.get("uptime_sec") is not None:
        parts.append("가동 " + format_duration(status.get("uptime_sec")))
    return " · ".join(parts)


def empty_office_status() -> dict[str, object]:
    return {
        "state": OFFICE_STATE_UNSET,
        "badge": OFFICE_BADGES[OFFICE_STATE_UNSET],
        "label": OFFICE_LABELS[OFFICE_STATE_UNSET],
        "detail": "사무실 서버 주소를 넣어 주세요.",
        "status": "",
        "version": "",
        "uptime_sec": None,
        "tunnel_url": "",
        "tunnel_status": "",
        "tunnel_blocked": False,
        "host_mode": "",
        "local_url": "",
        "source": "",
        "url": "",
        "checked_at": None,
        "last_success": None,
        "error": "",
        "api_key_set": False,
        "url_set": False,
        "api_key_status": "",
        "server": {},
        "tunnel": {},
        "update": {},
    }


def render_summary_text(render: Mapping[str, object]) -> str:
    state = str(render.get("state") or OFFICE_STATE_UNSET)
    if state == OFFICE_STATE_UNSET:
        return "Render 예비: 주소 없음"
    parts = [f"Render 예비 {OFFICE_BADGES.get(state, '⚪')} {OFFICE_LABELS.get(state, '')}".strip()]
    version = version_text(render.get("version"))
    if version:
        parts.append(version)
    if state == OFFICE_STATE_DOWN and render.get("error"):
        parts.append(str(render["error"]))
    return " · ".join(parts)


def office_heartbeat_url(host: str, port: object = MOBILE_DEFAULT_PORT) -> str:
    """사무실 서버가 POST 할 하트비트 주소 (이 실행기의 모바일 웹 서버)."""
    text = str(host or "").strip()
    if not text:
        return ""
    if ":" in text and not text.startswith("["):
        text = f"[{text}]"
    return f"http://{text}:{normalize_mobile_port(port)}/api/office-heartbeat"


class OfficeMonitor:
    """사무실 서버(office-server-v2) 상태를 주기적으로 확인한다.

    화면과 분리돼 있어 테스트에서는 fetcher 만 바꿔 끼우면 된다.
    check_once() 는 한 번 확인하고, start() 는 설정된 주기로 계속 확인한다.
    """

    def __init__(
        self,
        config: dict[str, object],
        path: Optional[Path | str] = None,
        *,
        fetcher: Optional[Callable[..., tuple[int, object, str]]] = None,
        clock: Callable[[], float] = time.time,
    ):
        self.config = config
        self.path = Path(path) if path is not None else None
        self._clock = clock
        self._fetch = fetcher or http_json_request
        self._lock = threading.RLock()
        self._listeners: list[Callable[[dict], None]] = []
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._checking = False
        self.status: dict[str, object] = empty_office_status()
        self.render: dict[str, object] = {
            "state": OFFICE_STATE_UNSET,
            "version": "",
            "checked_at": None,
            "error": "",
            "url": "",
        }
        self.heartbeat: Optional[dict[str, object]] = None

    # ── 설정 ──
    def settings(self) -> dict[str, object]:
        with self._lock:
            url = normalize_office_url(self.config.get("office_server_url"))
            api_key = str(self.config.get("office_api_key") or "").strip()
            render_url = normalize_office_url(self.config.get("office_render_url")) or OFFICE_DEFAULT_RENDER_URL
            interval = normalize_office_poll_interval(self.config.get("office_poll_interval_sec"))
        return {"url": url, "api_key": api_key, "render_url": render_url, "interval": interval}

    def save_settings(self, url: object, api_key: object, path: Optional[Path | str] = None) -> dict[str, object]:
        """화면에서 입력한 주소·API 키를 설정에 저장한다 (빈 주소는 ⚪ 미연결)."""
        raw = str(url or "").strip()
        clean_url = normalize_office_url(raw)
        if raw and not clean_url:
            raise LauncherError("사무실 서버 주소를 확인해 주세요. 예) https://quiet-river.trycloudflare.com")
        key = str(api_key or "").strip()
        with self._lock:
            self.config["office_server_url"] = clean_url
            self.config["office_api_key"] = key
        target = Path(path) if path is not None else self.path
        if target is not None:
            try:
                save_config(self.config, target)
            except OSError:  # pragma: no cover - 읽기 전용 폴더
                pass
        return self.settings()

    # ── 이벤트 ──
    def add_listener(self, listener: Callable[[dict], None]) -> None:
        with self._lock:
            self._listeners.append(listener)

    def _notify(self) -> None:
        snapshot = self.snapshot()
        for listener in list(self._listeners):
            try:
                listener(snapshot)
            except Exception:  # pragma: no cover - 화면 큐가 닫힌 경우
                pass

    # ── 주소 ──
    def heartbeat_tunnel_url(self) -> str:
        with self._lock:
            record = dict(self.heartbeat) if self.heartbeat else {}
        return normalize_office_url(record.get("tunnel_url"))

    def active_url(self) -> str:
        """지금 열어야 할 주소 — 하트비트 > /health 가 알려 준 터널 주소 > 설정 주소."""
        heartbeat = self.heartbeat_tunnel_url()
        if heartbeat:
            return heartbeat
        with self._lock:
            polled = normalize_office_url(self.status.get("tunnel_url"))
        return polled or str(self.settings()["url"])

    def command_url(self) -> str:
        """명령(업데이트 지시)을 보낼 주소 — 하트비트로 확인된 주소 > 설정 주소.

        /health 가 알려 준 터널 주소는 '보여 주는' 주소로만 쓴다(이 PC 에서 닿는지 확인되지 않았다).
        """
        return self.heartbeat_tunnel_url() or str(self.settings()["url"]) or self.active_url()

    def dashboard_url(self) -> str:
        active = self.active_url()
        return active + "/dashboard" if active else ""

    # ── 상태 보기 ──
    def snapshot(self) -> dict[str, object]:
        now = float(self._clock())
        settings = self.settings()
        with self._lock:
            status = dict(self.status)
            render = dict(self.render)
            heartbeat = dict(self.heartbeat) if self.heartbeat else None

        state = str(status.get("state") or OFFICE_STATE_UNSET)
        status["state"] = state
        status["badge"] = OFFICE_BADGES.get(state, "⚪")
        status["label"] = OFFICE_LABELS.get(state, "미연결")
        active = normalize_office_url((heartbeat or {}).get("tunnel_url"))
        if not active:
            active = normalize_office_url(status.get("tunnel_url")) or str(settings["url"])
        status["active_url"] = active
        status["dashboard_url"] = active + "/dashboard" if active else ""
        status["url_set"] = bool(settings["url"] or active)
        status["api_key_set"] = bool(settings["api_key"])
        status["poll_interval"] = settings["interval"]
        status["summary"] = office_summary_text(status)
        status["checked_at_text"] = clock_text(status.get("checked_at"))
        status["checked_ago"] = format_ago(status.get("checked_at"), now)
        status["success_ago"] = format_ago(status.get("last_success"), now)
        status["uptime_text"] = format_duration(status.get("uptime_sec"))
        status["version_text"] = version_text(status.get("version"))

        if heartbeat:
            try:
                age = max(0.0, now - float(heartbeat.get("received_at") or 0))
            except (TypeError, ValueError):
                age = 0.0
            heartbeat["age_text"] = format_duration(age) + " 전"
            heartbeat["fresh"] = age <= OFFICE_HEARTBEAT_STALE_SEC
            parts = ["하트비트 " + heartbeat["age_text"]]
            if heartbeat.get("tunnel_url"):
                parts.append(str(heartbeat["tunnel_url"]))
            elif heartbeat.get("tunnel_status"):
                parts.append("터널 " + str(heartbeat["tunnel_status"]))
            heartbeat["text"] = " · ".join(parts)

        render["state"] = str(render.get("state") or OFFICE_STATE_UNSET)
        render["checked_ago"] = format_ago(render.get("checked_at"), now)
        render["version_text"] = version_text(render.get("version"))
        render["text"] = render_summary_text(render)

        return {
            "ok": True,
            **status,
            "render": render,
            "heartbeat": heartbeat,
            "settings": {
                "url": settings["url"],
                "api_key_masked": mask_secret_key(settings["api_key"]),
                "api_key_set": bool(settings["api_key"]),
                "render_url": settings["render_url"],
                "poll_interval": settings["interval"],
            },
        }

    # ── 확인 ──
    def check_once(self) -> dict[str, object]:
        """지금 한 번 확인하고 결과를 돌려준다 (동시에 두 번 돌지 않는다)."""
        with self._lock:
            if self._checking:
                return self.snapshot()
            self._checking = True
        try:
            status, render = self._poll()
        finally:
            with self._lock:
                self._checking = False
        with self._lock:
            self.status = status
            self.render = render
        self._notify()
        return self.snapshot()

    def _poll(self) -> tuple[dict[str, object], dict[str, object]]:
        now = float(self._clock())
        settings = self.settings()
        with self._lock:
            previous_success = self.status.get("last_success")
        status = empty_office_status()
        status["checked_at"] = now
        status["last_success"] = previous_success
        status["url_set"] = bool(settings["url"] or self.heartbeat_tunnel_url())
        status["api_key_set"] = bool(settings["api_key"])
        render = self._poll_render(str(settings["render_url"]), now)

        if not status["url_set"]:
            status["detail"] = "사무실 서버 주소를 넣어 주세요."
            return status, render

        candidates: list[str] = []
        active = self.heartbeat_tunnel_url()
        if active:
            candidates.append(active)
        configured = str(settings["url"])
        if configured and configured not in candidates:
            candidates.append(configured)

        errors: list[str] = []
        for base in candidates:
            code, payload, error = self._fetch(base + "/health", None, "GET", OFFICE_HTTP_TIMEOUT)
            if error or code != 200 or not isinstance(payload, Mapping):
                host = urlsplit(base).netloc or base
                reason = error or (f"HTTP {code}" if code else "응답 없음")
                errors.append(f"{host}: {reason}")
                continue
            interpreted = office_state_from_health(payload)
            status.update(interpreted)
            status["source"] = "하트비트 주소" if base == active else "설정 주소"
            status["url"] = base
            status["error"] = ""
            status["last_success"] = now
            if settings["api_key"]:
                self._enrich_status(status, base, str(settings["api_key"]))
            if len(errors):  # 앞 후보가 실패하고 뒤 후보로 성공한 경우
                status["detail"] = (str(status.get("detail") or "") + " · 앞 주소는 응답 없음").strip(" ·")
            return status, render

        status["state"] = OFFICE_STATE_DOWN
        status["detail"] = "응답이 없습니다" + (f" ({errors[0]})" if errors else "")
        status["error"] = "; ".join(errors)
        status["url"] = candidates[0] if candidates else ""
        return status, render

    def _enrich_status(self, status: dict[str, object], base: str, api_key: str) -> None:
        code, payload, error = self._fetch(
            base + "/api/office/status", {"X-API-Key": api_key}, "GET", OFFICE_HTTP_TIMEOUT
        )
        if code in (401, 403):
            status["api_key_status"] = "API 키가 맞지 않습니다"
            return
        if error or code != 200 or not isinstance(payload, Mapping):
            status["api_key_status"] = "상세 상태를 읽지 못했습니다"
            return
        status["api_key_status"] = "상세 상태 확인됨"
        server = payload.get("server") if isinstance(payload.get("server"), Mapping) else {}
        tunnel = payload.get("tunnel") if isinstance(payload.get("tunnel"), Mapping) else {}
        update = payload.get("update") if isinstance(payload.get("update"), Mapping) else {}
        status["server"] = dict(server)  # type: ignore[arg-type]
        status["tunnel"] = dict(tunnel)  # type: ignore[arg-type]
        status["update"] = dict(update)  # type: ignore[arg-type]
        status["version_label"] = str(payload.get("version_label") or "")
        detail = str(tunnel.get("detail") or "").strip()
        if detail and status.get("state") != OFFICE_STATE_UP:
            status["detail"] = detail[:300]
        elif tunnel.get("status") and not status.get("tunnel_status"):
            status["tunnel_status"] = str(tunnel.get("status"))

    def _poll_render(self, render_url: str, now: float) -> dict[str, object]:
        render: dict[str, object] = {
            "state": OFFICE_STATE_UNSET,
            "version": "",
            "checked_at": None,
            "error": "",
            "url": render_url,
        }
        if not render_url:
            return render
        code, payload, error = self._fetch(render_url + "/health", None, "GET", OFFICE_HTTP_TIMEOUT)
        render["checked_at"] = now
        if error or code != 200 or not isinstance(payload, Mapping):
            render["state"] = OFFICE_STATE_DOWN
            render["error"] = error or (f"HTTP {code}" if code else "응답 없음")
            return render
        reported = str(payload.get("status") or "").strip().lower()
        if reported in ("error", "failed", "down"):
            render["state"] = OFFICE_STATE_DOWN
            render["error"] = f"서버가 {reported} 를 보고했습니다"
            return render
        render["state"] = OFFICE_STATE_UP
        render["version"] = str(payload.get("version") or "")
        return render

    # ── 백그라운드 확인 ──
    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="pickle-office-monitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def poll_now(self) -> None:
        """'지금 점검' — 돌고 있으면 바로 한 번, 아니면 한 번만 도는 스레드를 띄운다."""
        if self.running:
            self._wake.set()
            return
        threading.Thread(target=self._safe_check, name="pickle-office-check", daemon=True).start()

    def _safe_check(self) -> None:
        try:
            self.check_once()
        except Exception:  # pragma: no cover - 확인 실패가 화면을 죽이면 안 됨
            pass

    def _loop(self) -> None:  # pragma: no cover - 스레드 루프
        while not self._stop.is_set():
            self._safe_check()
            interval = float(self.settings()["interval"])  # type: ignore[arg-type]
            self._wake.wait(interval)
            self._wake.clear()

    # ── 하트비트 수신 ──
    def note_heartbeat(self, payload: object) -> dict[str, object]:
        """사무실 서버가 보낸 하트비트로 최신 tunnel_url·상태를 갱신한다."""
        if not isinstance(payload, Mapping):
            raise LauncherError("하트비트 내용이 올바르지 않습니다.")
        now = float(self._clock())
        interpreted = office_state_from_health(payload)
        tunnel_url = normalize_office_url(payload.get("tunnel_url"))
        record: dict[str, object] = {
            "received_at": now,
            "source": str(payload.get("source") or ""),
            "event": str(payload.get("event") or ""),
            "status": str(payload.get("status") or ""),
            "version": str(payload.get("version") or ""),
            "uptime_sec": interpreted.get("uptime_sec"),
            "tunnel_url": tunnel_url,
            "tunnel_status": interpreted.get("tunnel_status"),
            "tunnel_blocked": interpreted.get("tunnel_blocked"),
            "host_mode": interpreted.get("host_mode"),
            "pid": payload.get("pid"),
            "timestamp": str(payload.get("timestamp") or ""),
        }
        state = str(interpreted.get("state"))
        with self._lock:
            self.heartbeat = record
            self.status.update(
                {
                    "state": state,
                    "detail": str(interpreted.get("detail") or ""),
                    "status": record["status"],
                    "version": record["version"] or str(self.status.get("version") or ""),
                    "uptime_sec": record["uptime_sec"],
                    "tunnel_url": tunnel_url,
                    "tunnel_status": record["tunnel_status"],
                    "tunnel_blocked": record["tunnel_blocked"],
                    "host_mode": record["host_mode"],
                    "source": "하트비트",
                    "url_set": True,
                    "checked_at": now,
                    "error": "" if state != OFFICE_STATE_DOWN else self.status.get("error", ""),
                    "last_success": now if state != OFFICE_STATE_DOWN else self.status.get("last_success"),
                }
            )
        if self.running:
            self._wake.set()
        return record

    # ── 원격 업데이트 지시 ──
    def request_update(self) -> tuple[bool, str]:
        """사무실 서버에 '지금 업데이트 확인'을 지시한다 (API 키 필요)."""
        settings = self.settings()
        base = self.command_url()
        api_key = str(settings["api_key"])
        if not base:
            return False, "사무실 서버 주소를 먼저 넣어 주세요."
        if not api_key:
            return False, "API 키를 넣어야 원격 업데이트를 지시할 수 있습니다. (사무실 PC office_config.json 의 auth.api_key)"
        code, payload, error = self._fetch(
            base + "/api/office/update-check", {"X-API-Key": api_key}, "POST", OFFICE_HTTP_TIMEOUT
        )
        if code in (401, 403):
            return False, "API 키가 맞지 않습니다 — 사무실 PC office_config.json 의 auth.api_key 와 같아야 합니다."
        if code == 0 or (error and not code):
            return False, f"사무실 서버에 연결하지 못했습니다 — {error or '응답 없음'}"
        if code != 200:
            return False, f"사무실 서버가 거절했습니다 (HTTP {code})"
        detail = ""
        if isinstance(payload, Mapping):
            detail = str(payload.get("detail") or payload.get("message") or "")
        return True, detail or "사무실 서버에 업데이트 확인을 지시했습니다."


class OfficeHeartbeatReceiver:
    """사무실 서버(office-server-v2)가 보내는 하트비트를 받는다.

    서버끼리 부르는 요청이라 PIN 로그인 세션을 요구하지 않는다.
    office_api_key 가 설정돼 있으면 X-API-Key 또는 Authorization: Bearer 가 그 키와 같아야 하고,
    키를 비워 두면(처음 설정 전) 같은 네트워크의 하트비트를 그대로 받는다.
    """

    def __init__(self, monitor: OfficeMonitor, config: Mapping[str, object]):
        self.monitor = monitor
        self.config = config

    def supplied_key(self, headers: Mapping[str, str]) -> str:
        text = _header(headers, "X-API-Key").strip()
        if text:
            return text
        auth = _header(headers, "Authorization").strip()
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        return ""

    def handle(self, payload: object, headers: Optional[Mapping[str, str]] = None) -> RemoteResponse:
        headers = headers or {}
        expected = str(self.config.get("office_api_key") or "").strip()
        if expected:
            supplied = self.supplied_key(headers)
            if not supplied or not hmac.compare_digest(supplied, expected):
                return json_response({"ok": False, "error": "API 키가 맞지 않습니다."}, 401)
        if not isinstance(payload, Mapping) or not payload:
            return json_response({"ok": False, "error": "하트비트 내용이 비어 있거나 올바르지 않습니다."}, 400)
        try:
            record = self.monitor.note_heartbeat(payload)
        except LauncherError as exc:
            return json_response({"ok": False, "error": str(exc)}, 400)
        return json_response(
            {
                "ok": True,
                "message": "하트비트를 받았습니다.",
                "received_at": clock_text(record.get("received_at")),
                "tunnel_url": record.get("tunnel_url", ""),
                "version": record.get("version", ""),
            }
        )


# ──────────────────────────────────────────────────────────────
# 9. 화면 (tkinter)
# ──────────────────────────────────────────────────────────────


WATCH_BUTTON_ON = "■ 자동 감시 끄기 (켜짐)"
WATCH_BUTTON_OFF = "▶ 자동 감시 켜기 (꺼짐)"
MOBILE_BUTTON_ON = "📱 모바일 리모콘 끄기 (켜짐)"
MOBILE_BUTTON_OFF = "📱 모바일 리모콘 켜기 (꺼짐)"

# ── 창 크기·레이아웃 (v1.6.1) ────────────────────────────────
# 사용자 화면(1080p·125% 배율)에서 창이 모니터를 넘지 않고,
# 아래 검은 로그창이 항상 보이도록 잡아 둔 값이다.
WINDOW_DEFAULT_WIDTH = 1160
WINDOW_DEFAULT_HEIGHT = 760
WINDOW_MIN_WIDTH = 1000
WINDOW_MIN_HEIGHT = 700
WINDOW_SCREEN_MARGIN_X = 80  # 창 좌우로 남겨 둘 여백 (화면 폭 기준)
WINDOW_SCREEN_MARGIN_Y = 96  # 제목 줄·작업 표시줄 자리
WINDOW_LOWEST_HEIGHT = 560  # 아주 작은 화면에서도 이 아래론 줄이지 않는다
WINDOW_LOWEST_WIDTH = 860
RIGHT_PANEL_MIN_WIDTH = 380  # 오른쪽 탭 패널 폭 — 카드 버튼 4개가 잘리지 않는 최소 폭 (v1.6.2)
RIGHT_INNER_WRAP = 300  # 오른쪽 탭 안 글자의 줄바꿈 폭 (스크롤바·여백을 뺀 값)
RIGHT_CANVAS_WIDTH = 300  # 스크롤 캔버스 기본 폭 (실제 폭은 창 크기에 맞춰 늘어난다)
CARD_BUTTON_TEXTS = ("🔄 업데이트", "▶ 실행", "📂 열기", "✕")
CARD_DELETE_BUTTON_WIDTH = 3  # ✕ 삭제 버튼은 글자 3개 폭 고정 — 좁은 폭에서도 밀려 잘리지 않는다
LOG_MIN_LINES = 10  # 로그 글자 줄 수 (요청 최소)
LOG_MIN_HEIGHT = 168  # 로그 영역 최소 높이(px)
LOG_MIN_PIXELS = 150  # 실제로 그려진 로그가 이보다 낮으면 창을 늘린다
LOG_CHIP_HEIGHT = 28  # 로그 탭 칩 줄 높이 (v1.6.4) — 기존 로그 높이를 거의 잡지 않는다
LOG_CHIP_AREA_MIN_WIDTH = 240  # 칩 영역이 이보다 좁으면 [‹ ›] 로 민다
LEFT_PANEL_MIN_WIDTH = 620
RIGHT_TAB_TITLES = ("📁 내 프로젝트", "🏢 사무실 서버", "📱 모바일 리모콘")
SERVER_LIST_HEIGHT = 96  # 오른쪽 탭 안의 '실행 중인 서버' 목록 높이


def fit_window_size(
    width: object,
    height: object,
    screen_width: object = 0,
    screen_height: object = 0,
) -> tuple[int, int]:
    """창 크기를 화면 안에 들어오는 값으로 맞춘다.

    화면(작업 표시줄·제목 줄 포함)보다 큰 값이 설정 파일에 남아 있어도
    그대로 복원하지 않고 줄여서 연다 — 예전 버전에서 저장한 1240x820 같은
    크기 때문에 창 아래가 잘리던 문제를 막는다.
    """

    def _int(value: object) -> int:
        try:
            return int(float(str(value).strip()))
        except (TypeError, ValueError):
            return 0

    wanted_w = _int(width) or WINDOW_DEFAULT_WIDTH
    wanted_h = _int(height) or WINDOW_DEFAULT_HEIGHT
    screen_w = _int(screen_width)
    screen_h = _int(screen_height)
    if screen_w > 0:
        available_w = max(WINDOW_LOWEST_WIDTH, screen_w - WINDOW_SCREEN_MARGIN_X)
        wanted_w = min(max(wanted_w, WINDOW_MIN_WIDTH), available_w)
    if screen_h > 0:
        available_h = max(WINDOW_LOWEST_HEIGHT, screen_h - WINDOW_SCREEN_MARGIN_Y)
        wanted_h = min(max(wanted_h, WINDOW_MIN_HEIGHT), available_h)
    return wanted_w, wanted_h


def fit_window_geometry(
    geometry: object,
    screen_width: object = 0,
    screen_height: object = 0,
) -> str:
    """`1240x820+100+50` 같은 창 위치 문자열을 화면 안으로 맞춰 돌려준다.

    알아볼 수 없는 문자열이면 빈 문자열 (부르는 쪽이 기본 크기를 쓴다).
    """

    text = str(geometry or "").strip()
    match = re.match(r"^(\d+)x(\d+)([+-]-?\d+)([+-]-?\d+)?$", text)
    if not match:
        return ""
    width, height = fit_window_size(match.group(1), match.group(2), screen_width, screen_height)
    try:
        screen_w = int(float(str(screen_width or 0)))
        screen_h = int(float(str(screen_height or 0)))
    except (TypeError, ValueError):
        screen_w = screen_h = 0
    x = int(match.group(3).lstrip("+"))
    y = int((match.group(4) or "+0").lstrip("+"))
    if screen_w > 0:
        x = min(max(x, 0), max(0, screen_w - width))
    if screen_h > 0:
        y = min(max(y, 0), max(0, screen_h - height))
    return f"{width}x{height}{x:+d}{y:+d}"


def office_summary_badge(status: Mapping[str, object]) -> str:
    """오른쪽 위 1줄 요약에 쓰는 사무실 서버 문구 (`🏢 사무실: 🟢 정상`)."""
    state = str(status.get("state") or OFFICE_STATE_UNSET)
    badge = str(status.get("badge") or OFFICE_BADGES.get(state, "⚪"))
    label = str(status.get("label") or OFFICE_LABELS.get(state, "미연결"))
    text = f"🏢 사무실: {badge} {label}".strip()
    version = str(status.get("version_text") or status.get("version") or "").strip()
    if version and state == OFFICE_STATE_UP:
        text += " " + version
    return text


def mobile_summary_badge(running: bool, enabled: bool = False, pin: str = "") -> str:
    """오른쪽 위 1줄 요약에 쓰는 모바일 리모콘 문구 (PIN 포함)."""
    if running:
        text = "📱 리모콘: 🟢 켜짐"
        if pin:
            text += f" (PIN {pin})"
        return text
    if enabled:
        return "📱 리모콘: 🟡 켜는 중"
    return "📱 리모콘: ⚪ 꺼짐"


MOBILE_HELP_TEXT = (
    "집 밖(5G/LTE)에서 폰으로 이 PC의 실행기를 조작하는 3단계\n\n"
    "① PC 에 Tailscale 을 설치하고 같은 계정으로 로그인합니다.\n"
    "   https://tailscale.com/download/windows\n\n"
    "② 폰에도 Tailscale 앱을 설치하고 '같은 계정'으로 로그인합니다.\n"
    "   (앱스토어·플레이스토어에서 Tailscale)\n\n"
    "③ 이 화면의 접속 주소(100.x.x.x:8765)를 폰 브라우저에 열고 PIN 을 넣습니다.\n\n"
    "· 같은 Wi-Fi 안에서만 쓴다면 Tailscale 없이 '192.168.x.x' 주소로도 열립니다.\n"
    "· PIN 은 이 PC 화면에서만 보입니다. 폰을 잃어버렸다면 [🎲 새 PIN]을 누르세요.\n\n"
    "[폰에서 페이지가 안 열릴 때 — 순서대로]\n"
    "1) PC 브라우저에서 http://127.0.0.1:8765 가 열리는지 확인합니다. (열리면 서버는 정상)\n"
    "2) 폰이 PC 와 같은 Wi-Fi(또는 같은 Tailscale 계정)인지 확인합니다.\n"
    "3) 아래 [🛡️ 방화벽 허용]을 한 번 누르고 UAC 창에서 '예'를 누릅니다.\n"
    "   (윈도우 방화벽이 파이썬의 인바운드를 막는 것이 가장 흔한 원인입니다)\n"
    "4) 그래도 안 되면 [📋 명령 복사]로 관리자 명령 프롬프트에 붙여넣습니다.\n\n"
    f"방화벽 명령: {FIREWALL_RULE_PREFIX} 규칙 · TCP 8765 인바운드 허용"
)


class LauncherRemoteBridge:
    """모바일 리모콘(HTTP 스레드) ↔ 화면(Tk 스레드) 사이의 다리.

    Tk 위젯은 다른 스레드에서 만지면 안 되므로, 화면이 필요한 일은 큐에 넣고
    화면 루프(_drain_queue)가 처리한 뒤 결과를 돌려받는다.
    """

    def __init__(self, app: "LauncherApp", wait_timeout: float = MOBILE_ACTION_WAIT):
        self.app = app
        self.wait_timeout = float(wait_timeout)

    def snapshot(self, host: str = "") -> dict:
        return self.app.mobile_snapshot(host)

    def logs(self, since: object = 0, limit: int = 300) -> dict:
        lines, next_seq = self.app.log_buffer.since(since, limit)
        return {"ok": True, "lines": lines, "next": next_seq}

    # ── 폰에서 붙여넣은 토큰 저장 (v1.6.10) — 긴 네트워크 조회가 있어 Tk 스레드를 쓰지 않는다 ──
    def save_telegram(self, bot_token: object = "", chat_id: object = "") -> dict:
        return self.app.save_telegram_remote(bot_token, chat_id)

    def save_tunnel(self, name: object = "", token: object = "", url: object = "") -> dict:
        return self.app.save_tunnel_remote(name, token, url)

    # ── 공유 APK 내려받기 (v1.6.11) ──
    def export_apks(self) -> list[dict[str, object]]:
        return self.app.export_apks()

    def perform(self, action: str, project: str = "", target: str = "") -> tuple[bool, str]:
        """폰이 누른 동작을 화면 스레드에 맡기고 결과를 기다린다 (v1.6.15).

        기다리는 시간에는 반드리 한계가 있다 — 화면이 줄을 잡고 있어도
        `wait_timeout` 초가 지나면 폰에 **답을 준다**. 폰이 영원히 기다리다
        '앞선 요청 진행 중' 잠금에 갇혀 먹통이 되던 문제의 서버 쪽 원인이다.
        """
        app = self.app
        if threading.get_ident() == getattr(app, "_ui_thread", 0):
            return app.handle_remote_action(action, project, target)
        if bool(getattr(app, "_closing", False)):
            return False, "실행기를 닫는 중입니다. 다시 열어 주세요."
        limit = max(0.5, float(self.wait_timeout))
        slot: dict[str, object] = {
            "event": threading.Event(),
            "result": (False, f"시간 초과 — PC 실행기 화면이 {limit:g}초 안에 응답하지 않았습니다."),
        }
        app.queue.put(("remote_action", {"action": action, "project": project, "target": target, "slot": slot}))
        event = slot.get("event")
        answered = True
        if isinstance(event, threading.Event):
            answered = event.wait(limit)
        result = slot.get("result") or (False, "결과를 받지 못했습니다.")
        if not answered:
            # 화면이 아직 응답하지 않았다 — 나중에 (화면이 살아나면) 실행되더라도
            # 폰에는 이미 '시간 초과'를 알려 주었다. 중복 실행을 막기 위해 표시를 남긴다.
            slot["expired"] = True
            # v1.6.16 — 긴급 복구: 화면이 정말 멈춰 있으면(모달 창·멈춘 Tk 스레드)
            #   [🔁 런처 다시 시작]만은 화면을 거치지 않고 HTTP 스레드에서 처리한다.
            #   폰에 답이 닿을 시간을 두고 새 실행기를 띄운 뒤 이 프로세스를 끝낸다.
            if action == "restart":
                stuck = getattr(app, "ui_unresponsive", None)
                emergency = getattr(app, "schedule_emergency_restart", None)
                if callable(stuck) and callable(emergency) and bool(stuck(limit)):
                    return tuple(emergency(limit))  # type: ignore[return-value]
        return tuple(result)  # type: ignore[return-value]


class LauncherApp:  # pragma: no cover - 화면 코드는 GUI 환경에서만 실행
    POLL_MS = 80

    def __init__(self, root: "tk.Tk", config: dict[str, object], config_path: Path):
        self.root = root
        self.config = dict(config)
        self.config_path = Path(config_path)
        # telegram.json(고정 경로)에 토큰만 넣어 둔 경우도 화면·내보내기에서 바로 쓰게 한다 (v1.6.10)
        token, chat = effective_telegram_settings(self.config, config_path=self.config_path)
        if token:
            self.config["telegram_bot_token"] = token
        if chat:
            self.config["telegram_chat_id"] = chat
        if not chat and not bool(self.config.get("apk_export_telegram", True)):
            # v1.6.9 이하는 기본값이 False 라 한 번도 쓰지 않은 설정도 꺼져 있다 —
            # chat_id 가 없는(=아직 텔레그램을 안 쓴) 설정은 "토큰만 넣으면 보내기"로 한 번만 켍다.
            self.config["apk_export_telegram"] = True
        self.queue: "queue.Queue[Event]" = queue.Queue()
        self._closing = False  # 창을 닫는 중인가 — 폰 요청을 기다리지 않고 바로 답한다 (v1.6.15)
        self.jobs = JobBoard()  # 프로젝트별로 동시에 도는 작업들
        # 외부 터널(Cloudflare) — 로컬 서버를 https 주소로도 연다 (v1.6.9)
        self.tunnels = TunnelManager(log=self._tunnel_log)
        self.servers = ServerManager(tunnels=self.tunnels)  # 동시에 여러 개 돌아가는 웹 서버들
        self.servers.add_listener(lambda key, record: self.queue.put(("servers", record, key)))
        # 서버별 로그 탭 (v1.6.4) — 서버 출력은 자기 탭에만 쌓인다
        self.log_tabs = self.servers.logs
        self.log_tab = LOG_TAB_JOB  # 지금 화면에 보여 주는 탭
        self._tab_seq: dict[str, int] = {LOG_TAB_JOB: 0}
        self._log_chip_buttons: dict[str, object] = {}
        self._log_chip_keys: list[str] = []
        self.devices: list[dict[str, str]] = []
        self._device_map: dict[str, str] = {}
        self._action_buttons: list["ttk.Button"] = []
        self.watcher: Optional[AutoWatcher] = None
        self.watch_on = False
        self._watch_after_id: Optional[str] = None
        self._updating = False
        self._project_buttons: list["ttk.Button"] = []
        self._project_rows: dict[str, dict[str, object]] = {}
        self._server_rows: dict[str, dict[str, object]] = {}
        self._pending_runs: dict[str, dict[str, object]] = {}
        self._last_runner: Optional[TaskRunner] = None
        # 개발 서버 로그에서 확인한 실제 주소 (프로젝트 열쇠별)
        self._web_urls: dict[str, str] = {}
        self.last_web_url = ""
        self.last_web_url_key = ""
        self._active_key = ""

        # 모바일 웹 리모콘 (v1.5.0)
        self._ui_thread = threading.get_ident()
        self.log_buffer = LogBuffer()
        self.mobile_server: Optional[MobileRemoteServer] = None
        self.mobile_access = AccessAddress()
        self.mobile_port = normalize_mobile_port(self.config.get("mobile_port"))
        self.pin_store = MobilePinStore(self.config, self.config_path)
        self._remote_update = False
        # v1.6.16 — 작업별 출처(폰·자동 감시)와 화면 큐 감시용 상태
        self._remote_jobs: dict[str, bool] = {}
        self._draining = False
        self._poll_after_id: Optional[str] = None
        self._ui_beat = time.monotonic()  # 화면(_drain_queue)이 살아 있다는 표시
        self._emergency_restart_scheduled = False
        self._watch_last_text = "아직 없음"
        self._watch_result_text = "아직 없음"

        # 사무실 서버 모니터링 (v1.6.0)
        self.office = OfficeMonitor(self.config, self.config_path)
        self.office.add_listener(lambda snapshot: self.queue.put(("office", snapshot)))
        self.office_receiver = OfficeHeartbeatReceiver(self.office, self.config)
        self._office_update_busy = False

        self._build_style()
        self._build_ui()
        self._restore_state()
        self._refresh_busy_state()
        self._refresh_servers()
        self._refresh_mobile_panel()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._schedule_poll()
        self.root.after(500, self.refresh_devices)
        self.root.after(400, self._detect_mobile_addresses)
        self.root.after(1200, self._auto_start_mobile)
        self.root.after(2500, self._start_office_monitor)

    @property
    def runner(self) -> Optional[TaskRunner]:
        """가장 최근에 시작한 작업의 실행기 (예전 코드·검사 호환용)."""
        return self._last_runner

    @runner.setter
    def runner(self, value: Optional[TaskRunner]) -> None:
        self._last_runner = value

    # ── 외부 터널 (v1.6.9) ──
    def _tunnel_log(self, text: str, style: str = "info") -> None:
        """터널 스레드에서 부른다 — 화면에는 큐를 거쳐 작업 로그로 보낸다."""
        self.queue.put(("log", (str(text), str(style))))

    def _tunnel_settings(self, step: Step) -> Optional[TunnelSettings]:
        """서버를 켜는 순간에 토큰 파일을 새로 읽어 이 서버의 터널 설정을 찾는다 (v1.6.9).

        .bat 으로 토큰을 넣거나 지워도 런처를 다시 켜지 않고 바로 적용된다.
        """
        try:
            tokens = load_tunnel_tokens(config_path=self.config_path)
        except Exception:  # pragma: no cover - 방어용
            tokens = {}
        spec = spec_by_label(step.server_name)
        return tunnel_settings_for(
            name=step.server_name,
            slug=spec.slug if spec is not None else "",
            label=spec.label if spec is not None else "",
            port=step.server_port,
            folder=step.cwd or "",
            tokens=tokens,
            config=self.config,
        )

    # ── 화면 구성 ──
    def _font_family(self) -> str:
        if IS_WINDOWS:
            return "Malgun Gothic"
        try:
            import tkinter.font as tkfont

            families = set(tkfont.families(self.root))
            for candidate in ("Noto Sans CJK KR", "NanumGothic", "Apple SD Gothic Neo", "DejaVu Sans"):
                if candidate in families:
                    return candidate
        except Exception:
            pass
        return "Helvetica"

    def _mono_family(self) -> str:
        return "Consolas" if IS_WINDOWS else "DejaVu Sans Mono"

    def _build_style(self) -> None:
        style = ttk.Style(self.root)
        for theme in ("vista", "winnative", "clam", "default"):
            if theme in style.theme_names():
                style.theme_use(theme)
                break
        family = self._font_family()
        self.family = family
        style.configure(".", font=(family, 10))
        style.configure("Title.TLabel", font=(family, 18, "bold"))
        style.configure("Sub.TLabel", font=(family, 9), foreground="#5b6472")
        style.configure("Section.TLabelframe.Label", font=(family, 10, "bold"), foreground="#1f3a5f")
        style.configure("Action.TButton", font=(family, 10, "bold"), padding=(10, 7))
        style.configure("Small.TButton", font=(family, 9), padding=(8, 4))
        # 프로젝트 카드 안 버튼 — 한 줄에 여러 개가 들어가야 해서 좌우 여백을 줄인다 (v1.6.2)
        style.configure("Card.TButton", font=(family, 9), padding=(4, 3))
        style.configure("Status.TLabel", font=(family, 9), foreground="#3d4450")
        style.configure("Summary.TLabel", font=(family, 9, "bold"), foreground="#1f3a5f")
        # 로그 탭 칩 — 한 줄에 여러 개가 들어가야 해서 여백을 줄인다 (v1.6.4)
        style.configure("Chip.TButton", font=(family, 9), padding=(7, 2))
        style.configure("ChipOn.TButton", font=(family, 9, "bold"), padding=(7, 2))

    def _build_ui(self) -> None:
        root = self.root
        root.title(APP_NAME)
        screen_w, screen_h = self._screen_size()
        # 마우스로 줄일 수 있는 최소 크기 — 화면이 작으면 그 화면에 맞춰 더 줄인다.
        min_w, min_h = fit_window_size(WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT, screen_w, screen_h)
        root.minsize(min_w, min_h)
        root.columnconfigure(0, weight=1, minsize=LEFT_PANEL_MIN_WIDTH)
        root.columnconfigure(1, minsize=RIGHT_PANEL_MIN_WIDTH)
        # 로그 줄(5)이 남는 세로 공간을 모두 가져간다 — 어떤 크기에서도 0px 로 찌그러지지 않게.
        root.rowconfigure(5, weight=1, minsize=LOG_MIN_HEIGHT)

        # 머리말
        header = ttk.Frame(root, padding=(16, 10, 16, 2))
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text=APP_NAME, style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(
            header,
            text="GitHub 프로젝트를 최신으로 받아 → 안드로이드 폰에 설치하거나, PC 브라우저에서 바로 실행합니다.",
            style="Sub.TLabel",
        ).grid(row=1, column=0, sticky="w", pady=(3, 0))

        header_side = ttk.Frame(header)
        header_side.grid(row=0, column=1, sticky="e")
        self.version_var = tk.StringVar(value=f"v{APP_VERSION}")
        ttk.Label(header_side, textvariable=self.version_var, style="Sub.TLabel").grid(row=0, column=0, padx=(0, 10))
        # 외부 터널(Cloudflare) 토큰·주소를 여기서 붙여넣어 저장한다 (v1.6.9)
        self.tunnel_button = ttk.Button(
            header_side, text="🌐 외부 터널", style="Small.TButton", command=self._open_tunnel_settings
        )
        self.tunnel_button.grid(row=0, column=1, padx=(0, 6))
        self.update_button = ttk.Button(
            header_side, text="🔄 런처 업데이트", style="Small.TButton", command=self._self_update
        )
        self.update_button.grid(row=0, column=2)

        # 1. 프로젝트 / 폴더
        project = ttk.LabelFrame(root, text=" 1. 프로젝트와 폴더 ", padding=(12, 6))
        project.grid(row=1, column=0, sticky="ew", padx=16, pady=(4, 4))
        project.columnconfigure(1, weight=1)

        ttk.Label(project, text="프로젝트").grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.repo_var = tk.StringVar()
        self.repo_box = ttk.Combobox(project, textvariable=self.repo_var, values=repo_labels(), state="readonly")
        self.repo_box.grid(row=0, column=1, sticky="ew")

        self.custom_var = tk.StringVar()
        self.custom_entry = ttk.Entry(project, textvariable=self.custom_var)
        self.custom_entry.grid(row=1, column=1, sticky="ew", pady=(4, 0))
        self.custom_hint = ttk.Label(project, text="예) https://github.com/Kinam80/insight-now-app", style="Sub.TLabel")
        self.custom_hint.grid(row=2, column=1, sticky="w", pady=(1, 0))
        self.repo_note = ttk.Label(project, text="", style="Sub.TLabel")
        self.repo_note.grid(row=3, column=1, sticky="w", pady=(1, 0))

        ttk.Label(project, text="작업 폴더").grid(row=4, column=0, sticky="w", padx=(0, 10), pady=(4, 0))
        folder_row = ttk.Frame(project)
        folder_row.grid(row=4, column=1, sticky="ew", pady=(4, 0))
        folder_row.columnconfigure(0, weight=1)
        self.workdir_var = tk.StringVar()
        ttk.Entry(folder_row, textvariable=self.workdir_var).grid(row=0, column=0, sticky="ew")
        ttk.Button(folder_row, text="폴더 선택…", style="Small.TButton", command=self._choose_folder).grid(
            row=0, column=1, padx=(8, 0)
        )
        self.path_preview = ttk.Label(project, text="", style="Sub.TLabel")
        self.path_preview.grid(row=5, column=1, sticky="w", pady=(1, 0))

        self.repo_box.bind("<<ComboboxSelected>>", lambda _e: self._on_repo_change())
        self.repo_var.trace_add("write", lambda *_: self._on_repo_change())
        self.workdir_var.trace_add("write", lambda *_: self._update_preview())

        # 2. 작업 버튼
        actions = ttk.LabelFrame(root, text=" 2. 실행할 작업 ", padding=(12, 6))
        actions.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 4))
        for col in (0, 1):
            actions.columnconfigure(col, weight=1, uniform="action")

        specs = [
            (ACTION_BUTTON_LABELS[0], "android"),
            (ACTION_BUTTON_LABELS[1], "web"),
            (ACTION_BUTTON_LABELS[2], "sync"),
            (ACTION_BUTTON_LABELS[3], "check"),
        ]
        for index, (label, action) in enumerate(specs):
            button = ttk.Button(actions, text=label, style="Action.TButton", command=lambda a=action: self._start(a))
            button.grid(row=index // 2, column=index % 2, sticky="ew", padx=4, pady=3)
            self._action_buttons.append(button)

        sub = ttk.Frame(actions)
        sub.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        sub.columnconfigure(0, weight=1)
        ttk.Label(
            sub,
            text="설치 = git → flutter build apk → adb install  ·  PC 웹 = 개발 서버 실행 후 브라우저 열기",
            style="Sub.TLabel",
        ).grid(row=0, column=0, sticky="w")
        self.web_button = ttk.Button(sub, text="🌐 브라우저 열기", style="Small.TButton", command=self._open_web_page)
        self.web_button.grid(row=0, column=1, padx=(6, 0))
        self.admin_button = ttk.Button(sub, text="관리자 페이지", style="Small.TButton", command=self._open_admin)
        self.admin_button.grid(row=0, column=2, padx=(6, 0))
        self.folder_button = ttk.Button(sub, text="프로젝트 폴더 열기", style="Small.TButton", command=self._open_project_folder)
        self.folder_button.grid(row=0, column=3, padx=(6, 0))

        # 공유용 APK 내보내기 (v1.6.4) — USB 없이 빌드해 바탕화면·지정 폴더로 복사
        #   작업 버튼 4개(2줄) 아래 작은 버튼 두 개로 놓아 창 높이를 거의 쓰지 않는다.
        share_row = ttk.Frame(actions)
        share_row.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        share_row.columnconfigure(0, weight=1)
        self.export_hint_var = tk.StringVar(value="")
        ttk.Label(share_row, textvariable=self.export_hint_var, style="Sub.TLabel").grid(row=0, column=0, sticky="w")
        self.export_button = ttk.Button(
            share_row, text="📦 APK 파일 만들기", style="Small.TButton", command=lambda: self._start("export")
        )
        self.export_button.grid(row=0, column=1, padx=(6, 0))
        self.export_settings_button = ttk.Button(
            share_row, text="⚙ 내보내기 설정", style="Small.TButton", command=self._open_export_settings
        )
        self.export_settings_button.grid(row=0, column=2, padx=(6, 0))
        self._refresh_export_hint()

        # 3. 기기
        device = ttk.LabelFrame(root, text=" 3. 안드로이드 기기 (USB 연결 후 새로고침) ", padding=(12, 6))
        device.grid(row=3, column=0, sticky="ew", padx=16, pady=(0, 4))
        device.columnconfigure(1, weight=1)
        ttk.Label(device, text="연결된 기기").grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.device_var = tk.StringVar()
        self.device_box = ttk.Combobox(device, textvariable=self.device_var, values=[], state="readonly")
        self.device_box.grid(row=0, column=1, sticky="ew")
        ttk.Button(device, text="🔄 새로고침", style="Small.TButton", command=self.refresh_devices).grid(
            row=0, column=2, padx=(8, 0)
        )
        self.device_state = ttk.Label(device, text="확인 전", style="Sub.TLabel")
        self.device_state.grid(row=1, column=1, sticky="w", pady=(1, 0))

        # 4. 자동 감시 · 무인 배포
        watch = ttk.LabelFrame(root, text=" 4. 자동 감시 · 무인 배포 (GitHub 새 커밋을 스스로 확인) ", padding=(12, 6))
        watch.grid(row=4, column=0, sticky="ew", padx=16, pady=(0, 4))
        watch.columnconfigure(2, weight=1)

        self.watch_button = ttk.Button(watch, text=WATCH_BUTTON_OFF, style="Action.TButton", command=self._toggle_watch)
        self.watch_button.grid(row=0, column=0, rowspan=2, sticky="nsw", padx=(0, 12))

        watch_row = ttk.Frame(watch)
        watch_row.grid(row=0, column=1, columnspan=2, sticky="ew")

        ttk.Label(watch_row, text="확인 주기").grid(row=0, column=0, padx=(0, 8))
        self.watch_interval_var = tk.StringVar(value=str(normalize_interval(self.config.get("watch_interval_min"))))
        for index, minutes in enumerate(WATCH_INTERVAL_CHOICES):
            ttk.Radiobutton(
                watch_row,
                text=f"{minutes}분",
                value=str(minutes),
                variable=self.watch_interval_var,
                command=self._on_watch_settings,
            ).grid(row=0, column=1 + index, padx=(0, 10))

        ttk.Label(watch_row, text="범위").grid(row=0, column=3, padx=(12, 8))
        self.watch_scope_var = tk.StringVar(value=WATCH_SCOPE_LABELS[normalize_scope(self.config.get("watch_scope"))])
        scope_box = ttk.Combobox(
            watch_row,
            textvariable=self.watch_scope_var,
            values=list(WATCH_SCOPE_LABELS.values()),
            state="readonly",
            width=22,
        )
        scope_box.grid(row=0, column=4)
        scope_box.bind("<<ComboboxSelected>>", lambda _e: self._on_watch_settings())

        watch_tools = ttk.Frame(watch_row)
        watch_tools.grid(row=0, column=5, padx=(12, 0))
        self.watch_now_button = ttk.Button(watch_tools, text="지금 확인", style="Small.TButton", command=self._watch_now)
        self.watch_now_button.grid(row=0, column=0)
        ttk.Button(watch_tools, text="로그 파일 열기", style="Small.TButton", command=self._open_watch_log).grid(
            row=0, column=1, padx=(6, 0)
        )

        self.watch_last_var = tk.StringVar(value="마지막 확인: 아직 없음")
        ttk.Label(watch, textvariable=self.watch_last_var, style="Status.TLabel").grid(
            row=1, column=1, columnspan=2, sticky="w", pady=(3, 0)
        )
        self.watch_result_var = tk.StringVar(value="최근 자동 업데이트: 아직 없음")
        ttk.Label(watch, textvariable=self.watch_result_var, style="Status.TLabel").grid(
            row=2, column=0, columnspan=3, sticky="w", pady=(1, 0)
        )

        # 5. 로그 — 창을 어떻게 줄여도 이 칸이 먼저 보인다 (검은 콘솔)
        log_frame = ttk.LabelFrame(root, text=" 5. 진행 상황 / 로그 ", padding=(10, 6))
        log_frame.grid(row=5, column=0, sticky="nsew", padx=16, pady=(0, 4))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(1, weight=1, minsize=LOG_MIN_HEIGHT - 56)
        self.log_frame = log_frame

        # 로그 탭 칩 줄 (v1.6.4) — 작업 로그 + 서버마다 하나씩.
        #   칩은 가로로만 늘어서고[‹ ›] 로 밀어 보므로 창 폭이 줄어도 줄바꿈·겹침이 없다.
        #   [지우기][■ 중지] 는 스크롤 밖 오른쪽에 고정해 폭이 모자라도 절대 잘리지 않는다.
        log_tools = ttk.Frame(log_frame)
        log_tools.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        log_tools.columnconfigure(0, weight=1)
        self.log_tools = log_tools

        chips_holder = ttk.Frame(log_tools)
        chips_holder.grid(row=0, column=0, sticky="ew")
        chips_holder.columnconfigure(0, weight=1)
        self.chips_canvas = tk.Canvas(
            chips_holder,
            height=LOG_CHIP_HEIGHT,
            highlightthickness=0,
            borderwidth=0,
            bg=self._panel_bg(),
            width=LOG_CHIP_AREA_MIN_WIDTH,
        )
        self.chips_canvas.grid(row=0, column=0, sticky="ew")
        self.chips_inner = ttk.Frame(self.chips_canvas)
        self._chips_window = self.chips_canvas.create_window((0, 0), window=self.chips_inner, anchor="nw")
        self._bind_chips_scroll()
        self.chip_prev_button = ttk.Button(
            log_tools, text="‹", width=2, style="Small.TButton", command=lambda: self._scroll_chips(-1)
        )
        self.chip_prev_button.grid(row=0, column=1, padx=(4, 0))
        self.chip_next_button = ttk.Button(
            log_tools, text="›", width=2, style="Small.TButton", command=lambda: self._scroll_chips(1)
        )
        self.chip_next_button.grid(row=0, column=2, padx=(2, 0))
        self.clear_log_button = ttk.Button(log_tools, text="지우기", style="Small.TButton", command=self._clear_log)
        self.clear_log_button.grid(row=0, column=3, padx=(6, 0))
        self.stop_button = ttk.Button(log_tools, text="■ 중지", style="Small.TButton", command=self._stop, state="disabled")
        self.stop_button.grid(row=0, column=4, padx=(6, 0))

        self.log = tk.Text(
            log_frame,
            height=LOG_MIN_LINES,
            wrap="word",
            bg="#111827",
            fg="#d7dae0",
            insertbackground="#d7dae0",
            relief="flat",
            padx=10,
            pady=8,
            font=(self._mono_family(), 9),
            state="disabled",
        )
        self.log.grid(row=1, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log.yview)
        scroll.grid(row=1, column=1, sticky="ns")
        self.log.configure(yscrollcommand=scroll.set)
        self.log.tag_configure("plain", foreground="#d7dae0")
        self.log.tag_configure("cmd", foreground="#7fd1ff")
        self.log.tag_configure("ok", foreground="#6ee7a8")
        self.log.tag_configure("err", foreground="#ff8b8b")
        self.log.tag_configure("warn", foreground="#ffd479")
        self.log.tag_configure("step", foreground="#c9b6ff")
        self.log.tag_configure("info", foreground="#9aa4b2")

        # 상태줄
        bar = ttk.Frame(root, padding=(16, 2, 16, 6))
        bar.grid(row=6, column=0, sticky="ew")
        bar.columnconfigure(0, weight=1)
        self.status_var = tk.StringVar(value="준비됨")
        ttk.Label(bar, textvariable=self.status_var, style="Status.TLabel").grid(row=0, column=0, sticky="w")
        self.progress = ttk.Progressbar(bar, mode="indeterminate", length=200)
        self.progress.grid(row=0, column=1, sticky="e")

        self.root.bind("<F5>", lambda _e: self.refresh_devices())
        self.root.bind("<Escape>", lambda _e: self._stop())

        self._build_right_panel(root)
        self._refresh_log_chips()
        self._refresh_action_buttons()

    # ── 오른쪽 패널: 1줄 요약 + 3개 탭 (v1.6.1) ──
    def _build_right_panel(self, parent) -> None:
        """오른쪽은 항상 같은 자리에 고정하고, 내용은 탭으로만 바꿔 보여 준다.

        예전에는 내 프로젝트·사무실·리모콘·서버 네 칸을 세로로 쌓아 두어서
        해상도가 납작하면 맨 아래(PIN 버튼 등)가 화면 밖으로 나갔다.
        """
        right = ttk.Frame(parent)
        right.grid(row=1, column=1, rowspan=6, sticky="nsew", padx=(0, 16), pady=(4, 8))
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)
        self.right_panel = right

        # 1줄 요약 배지 — 탭을 보지 않아도 사무실·리모콘 상태가 한눈에 보인다.
        summary = tk.Frame(right, bg="#e9eef6", highlightthickness=1, highlightbackground="#c3cfdf")
        summary.grid(row=0, column=0, sticky="ew")
        summary.columnconfigure(0, weight=1)
        self.summary_var = tk.StringVar(value="")
        self.summary_label = tk.Label(
            summary,
            textvariable=self.summary_var,
            bg="#e9eef6",
            fg="#1f3a5f",
            font=(self.family, 9, "bold"),
            anchor="w",
            justify="left",
            wraplength=RIGHT_PANEL_MIN_WIDTH - 40,
            padx=8,
            pady=4,
        )
        self.summary_label.grid(row=0, column=0, sticky="ew")

        self.right_tabs = ttk.Notebook(right)
        self.right_tabs.grid(row=1, column=0, sticky="nsew", pady=(6, 0))

        self.projects_tab = ttk.Frame(self.right_tabs, padding=(8, 6))
        self.office_tab = ttk.Frame(self.right_tabs, padding=(8, 6))
        self.mobile_tab = ttk.Frame(self.right_tabs, padding=(8, 6))
        for tab in (self.projects_tab, self.office_tab, self.mobile_tab):
            tab.columnconfigure(0, weight=1)
            tab.rowconfigure(0, weight=1)
        self.right_tabs.add(self.projects_tab, text=RIGHT_TAB_TITLES[0])
        self.right_tabs.add(self.office_tab, text=RIGHT_TAB_TITLES[1])
        self.right_tabs.add(self.mobile_tab, text=RIGHT_TAB_TITLES[2])

        self._build_projects_panel(self.projects_tab)
        self._build_office_panel(self.office_tab)
        self._build_mobile_panel(self.mobile_tab)
        self._build_servers_panel(self.projects_tab)
        self._refresh_summary_badge()
        self.root.after(600, self._ensure_log_visible)

    def _screen_size(self) -> tuple[int, int]:
        """화면(논리 픽셀) 폭·높이. 못 읽으면 (0, 0) — 그러면 기본 크기를 그대로 쓴다."""
        try:
            return int(self.root.winfo_screenwidth()), int(self.root.winfo_screenheight())
        except Exception:  # pragma: no cover - 방어용
            return 0, 0

    def _ensure_log_visible(self) -> None:
        """창이 뜬 뒤 로그 콘솔이 실제로 보이는지 확인한다.

        윈도우 배율·글꼴에 따라 위 칸들이 예상보다 커지면 로그가 밀려나므로,
        그때는 화면에 들어오는 만큼 창을 한 번 더 늘린다.
        """
        log = getattr(self, "log", None)
        if log is None:  # pragma: no cover - 방어용
            return
        try:
            self.root.update_idletasks()
            drawn = int(log.winfo_height())
            current_w = int(self.root.winfo_width()) or WINDOW_DEFAULT_WIDTH
            current_h = int(self.root.winfo_height()) or WINDOW_DEFAULT_HEIGHT
        except Exception:  # pragma: no cover - 화면을 못 읽는 환경
            return
        self.log_pixels = drawn
        try:
            needed = int(self.root.winfo_reqheight())
        except Exception:  # pragma: no cover - 방어용
            needed = current_h
        short = drawn < LOG_MIN_PIXELS
        # 로그가 충분해도 창 높이가 '필요한 높이'보다 작으면 아래 상태줄이 화면 밖으로 밀린다 (v1.6.4)
        overflow = needed > current_h + 4
        if not short and not overflow:
            return
        screen_w, screen_h = self._screen_size()
        target = current_h + (LOG_MIN_PIXELS - drawn) + 12 if short else needed
        target = max(target, needed)
        width, height = fit_window_size(current_w, target, screen_w, screen_h)
        if height <= current_h:
            if short:
                self._append(
                    "⚠ 화면이 작아 로그 칸을 더 넓히지 못했습니다. 창을 키우거나 윈도우 화면 배율을 낮춰 주세요.",
                    "warn",
                )
            return
        self.root.geometry(f"{width}x{height}")
        self._append(f"🪟 화면에 맞춰 창 높이를 {current_h} → {height}px 로 늘렸습니다.", "info")
        try:
            self.root.update_idletasks()
            self.log_pixels = int(log.winfo_height())
        except Exception:  # pragma: no cover - 방어용
            pass

    def _refresh_summary_badge(self, office_snapshot: object = None) -> None:
        """오른쪽 위 1줄 요약(사무실·리모콘 상태)을 지금 값으로 맞춘다."""
        if not hasattr(self, "summary_var"):
            return
        snapshot = office_snapshot if isinstance(office_snapshot, Mapping) else self.office.snapshot()
        try:
            office_text = office_summary_badge(snapshot)  # type: ignore[arg-type]
        except Exception:  # pragma: no cover - 방어용
            office_text = office_summary_badge(empty_office_status())
        running = bool(self.mobile_server is not None and getattr(self.mobile_server, "running", False))
        mobile_text = mobile_summary_badge(running, self.mobile_enabled(), self.pin_store.pin)
        self.summary_var.set(f"{office_text}   |   {mobile_text}")

    # ── 실행 중인 서버 (여러 개 동시 실행) ──
    def _make_scroll_area(
        self, holder, *, height: Optional[int] = None, row: int = 0, sticky: str = "nsew"
    ) -> tuple["tk.Canvas", "tk.Frame", object]:
        """세로 스크롤 목록(캔버스 + 내부 프레임)을 만들고 폭을 캔버스에 맞춘다.

        안쪽 프레임을 캔버스 가시 영역(스크롤바 제외) 폭에 그대로 묶어 두지 않으면
        카드 안 버튼이 오른쪽 경계 밖으로 밀려 잘린다 (v1.6.2).
        """
        options = dict(bg=self._panel_bg(), highlightthickness=0, width=RIGHT_CANVAS_WIDTH)
        if height is not None:
            options["height"] = height
        canvas = tk.Canvas(holder, **options)
        canvas.grid(row=row, column=0, sticky=sticky)
        scroll = ttk.Scrollbar(holder, orient="vertical", command=canvas.yview)
        scroll.grid(row=row, column=1, sticky="ns")
        canvas.configure(yscrollcommand=scroll.set)
        inner = tk.Frame(canvas, bg=self._panel_bg())
        window_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda _e, c=canvas: c.configure(scrollregion=c.bbox("all")))
        canvas.bind("<Configure>", lambda e, c=canvas, w=window_id: self._sync_canvas_width(c, w, e))
        return canvas, inner, window_id

    def _sync_canvas_width(self, canvas, window_id, event) -> None:
        """캔버스 폭이 바뀌면 안쪽 프레임 폭을 꼭 같이 맞춘다 (가로 잘림 방지)."""
        try:
            width = int(getattr(event, "width", 0))
        except (TypeError, ValueError):  # pragma: no cover - 방어용
            return
        if width <= 0:
            return
        canvas.itemconfigure(window_id, width=width)
        canvas.configure(scrollregion=canvas.bbox("all"))

    # ── 로그 탭 칩 (v1.6.4) ──
    def _bind_chips_scroll(self) -> None:
        """칩 영역 크기가 바뀔 때마다 밀어 보는 범위를 다시 잡는다."""
        def _update(_event=None) -> None:
            self._sync_chip_scrollregion()

        bound = False
        for widget in (self.chips_inner, self.chips_canvas):
            try:
                widget.bind("<Configure>", _update)
                bound = True
            except Exception:  # pragma: no cover - 스텁
                pass
        if not bound:  # pragma: no cover - 방어용
            return

    def _sync_chip_scrollregion(self) -> None:
        """칩 전체 폭을 스크롤 범위로 잡고, 넘칠 때만 [‹ ›] 를 보여 준다."""
        canvas = getattr(self, "chips_canvas", None)
        inner = getattr(self, "chips_inner", None)
        if canvas is None or inner is None:
            return
        try:
            needed = int(getattr(inner, "winfo_reqwidth", lambda: 0)() or 0)
            visible = int(getattr(canvas, "winfo_width", lambda: 0)() or 0)
            canvas.configure(scrollregion=(0, 0, max(needed, 1), LOG_CHIP_HEIGHT))
        except Exception:  # pragma: no cover - 화면이 없는 환경
            needed, visible = 0, 0
        overflow = bool(needed and visible and needed > visible + 2)
        for button in (getattr(self, "chip_prev_button", None), getattr(self, "chip_next_button", None)):
            if button is None:
                continue
            try:
                if overflow:
                    button.grid()
                else:
                    button.grid_remove()
            except Exception:  # pragma: no cover - 스텁
                pass

    def _scroll_chips(self, direction: int) -> None:
        """[‹ ›] — 칩 줄을 한 칩씩 옆으로 민다 (줄바꿈·겹침 없이)."""
        canvas = getattr(self, "chips_canvas", None)
        if canvas is None:
            return
        try:
            canvas.xview_scroll(int(direction), "units")
        except Exception:  # pragma: no cover - 스텁
            pass

    def _refresh_log_chips(self) -> None:
        """탭 목록이 바뀌었을 때만 칩 줄을 다시 그린다 (매 폴링마다 만들지 않는다)."""
        inner = getattr(self, "chips_inner", None)
        if inner is None:
            return
        tabs = self.log_tabs.tabs()
        keys = [tab.key for tab in tabs]
        chips = [tab.chip_text() for tab in tabs]
        signature = tuple(zip(keys, chips))
        if signature == getattr(self, "_log_chip_signature", None):
            return
        self._log_chip_signature = signature
        self._log_chip_keys = keys

        for child in list(getattr(inner, "winfo_children", lambda: [])()):
            try:
                child.destroy()
            except Exception:  # pragma: no cover - 스텁
                pass
        self._log_chip_buttons = {}
        active = self.log_tab if self.log_tab in keys else LOG_TAB_JOB
        self.log_tab = active

        holder = ttk.Frame(inner)
        holder.grid(row=0, column=0, sticky="w")
        for index, (tab, chip) in enumerate(zip(tabs, chips)):
            cell = ttk.Frame(holder)
            cell.grid(row=0, column=index, padx=(0, 4))
            style = "ChipOn.TButton" if tab.key == active else "Chip.TButton"
            button = ttk.Button(
                cell, text=f"[{chip}]", style=style, command=lambda k=tab.key: self._select_log_tab(k)
            )
            button.grid(row=0, column=0)
            self._log_chip_buttons[tab.key] = button
            if tab.key != LOG_TAB_JOB and not tab.running:
                # 끝난 서버 탭만 닫을 수 있다 (실행 중인 서버는 [실행 중인 서버]에서 멈춘다)
                close = ttk.Button(
                    cell, text="✕", width=2, style="Chip.TButton", command=lambda k=tab.key: self._close_log_tab(k)
                )
                close.grid(row=0, column=1, padx=(2, 0))
        self._sync_chip_scrollregion()

    def _select_log_tab(self, key: str) -> None:
        """칩을 누르면 그 탭의 로그만 까만 창에 보여 준다."""
        key = str(key or LOG_TAB_JOB)
        if self.log_tabs.get(key) is None:
            key = LOG_TAB_JOB
        self.log_tab = key
        self._render_active_tab(full=True)
        self._refresh_log_chips()

    def _close_log_tab(self, key: str) -> None:
        """끝난 서버의 로그 탭을 닫는다 (탭은 사라지고 작업 로그로 돌아간다)."""
        self.log_tabs.remove(key)
        self._tab_seq.pop(key, None)
        self._log_chip_signature = None
        if self.log_tab == key:
            self.log_tab = LOG_TAB_JOB
            self._render_active_tab(full=True)
        self._refresh_log_chips()

    def _render_active_tab(self, full: bool = False) -> None:
        """지금 고른 탭의 로그를 까만 창에 그린다 (full=False 면 늘어난 줄만)."""
        log = getattr(self, "log", None)
        if log is None:  # pragma: no cover - 방어용
            return
        key = self.log_tab if self.log_tabs.get(self.log_tab) is not None else LOG_TAB_JOB
        seen = 0 if full else int(self._tab_seq.get(key, 0))
        if full:
            log.configure(state="normal")
            log.delete("1.0", "end")
            log.configure(state="disabled")
        items = self.log_tabs.since(key, seen)
        if not items:
            return
        at_bottom = True
        try:
            at_bottom = log.yview()[1] >= 0.995
        except Exception:  # pragma: no cover - 스텁
            pass
        log.configure(state="normal")
        for _seq, text, tag in items:
            log.insert("end", str(text).rstrip("\n") + "\n", str(tag or "plain"))
        log.configure(state="disabled")
        self._tab_seq[key] = int(items[-1][0])
        if at_bottom:
            log.see("end")

    def _sync_log_tabs(self) -> None:
        """폴링마다: 탭 목록이 바뀌면 칩을 고치고, 지금 탭에 새 줄을 채운다."""
        if not hasattr(self, "log_tabs"):  # pragma: no cover - 화면을 만들기 전
            return
        self.log_tabs.prune(keep=(self.log_tab,))
        self._refresh_log_chips()
        self._render_active_tab()


    def _build_servers_panel(self, parent) -> None:
        panel = ttk.LabelFrame(parent, text=" 🌐 실행 중인 서버 ", padding=(8, 5))
        panel.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        panel.columnconfigure(0, weight=1)

        self.servers_hint_var = tk.StringVar(value="")
        ttk.Label(panel, textvariable=self.servers_hint_var, style="Sub.TLabel", wraplength=RIGHT_INNER_WRAP).grid(
            row=0, column=0, sticky="w"
        )
        # [■ 전체 중지]는 안내줄과 같은 줄에 두면 좁은 폭에서 잘리므로 아래 줄 오른쪽에 둔다 (v1.6.2)
        self.servers_stop_all_button = ttk.Button(
            panel, text="■ 전체 중지", style="Small.TButton", command=self._stop_all_servers, state="disabled"
        )
        self.servers_stop_all_button.grid(row=1, column=0, sticky="e", pady=(3, 3))

        # 서버가 여러 개 쌓여도 탭 높이를 밀어내지 않도록 이 목록만 안에서 스크롤한다.
        holder = tk.Frame(panel, bg=self._panel_bg(), highlightthickness=0)
        holder.grid(row=2, column=0, sticky="ew")
        holder.columnconfigure(0, weight=1)
        self.servers_canvas, self.servers_inner, self._servers_window = self._make_scroll_area(
            holder, height=SERVER_LIST_HEIGHT, sticky="ew"
        )

    # ── 사무실 서버 모니터링 (v1.6.0) ──
    def _build_office_panel(self, parent) -> None:
        panel = ttk.Frame(parent)
        panel.grid(row=0, column=0, sticky="nsew")
        panel.columnconfigure(0, weight=1)

        head = ttk.Frame(panel)
        head.grid(row=0, column=0, sticky="ew")
        head.columnconfigure(1, weight=1)
        self.office_badge = tk.Label(
            head, text="⚪", bg=self._panel_bg(), fg=OFFICE_STATE_COLORS[OFFICE_STATE_UNSET], font=(self.family, 16)
        )
        self.office_badge.grid(row=0, column=0, sticky="w")
        self.office_state_var = tk.StringVar(value="미연결 · 주소를 넣어 주세요")
        ttk.Label(head, textvariable=self.office_state_var, style="Sub.TLabel", wraplength=RIGHT_INNER_WRAP - 30).grid(
            row=0, column=1, sticky="w", padx=(4, 0)
        )

        # [🔍 지금 점검] · [🔄 사무실 업데이트 지시]는 오른쪽 폭을 반씩 나눠 쓴다 — 넘치면 잘리므로 (v1.6.2)
        top_row = ttk.Frame(panel)
        top_row.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        top_row.columnconfigure(0, weight=1, uniform="office-top")
        top_row.columnconfigure(1, weight=1, uniform="office-top")
        ttk.Button(top_row, text="🔍 지금 점검", style="Small.TButton", command=self._office_poll_now).grid(
            row=0, column=0, sticky="ew"
        )
        ttk.Button(
            top_row, text="🔄 업데이트 지시", style="Small.TButton", command=self._office_update_now
        ).grid(row=0, column=1, sticky="ew", padx=(4, 0))

        fields = ttk.Frame(panel)
        fields.grid(row=2, column=0, sticky="ew", pady=(7, 0))
        fields.columnconfigure(1, weight=1)
        ttk.Label(fields, text="주소", style="Sub.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.office_url_var = tk.StringVar(value=str(self.config.get("office_server_url") or ""))
        ttk.Entry(fields, textvariable=self.office_url_var).grid(row=0, column=1, sticky="ew")
        ttk.Button(fields, text="저장", style="Small.TButton", command=self._save_office_settings).grid(
            row=0, column=2, padx=(6, 0)
        )
        ttk.Label(fields, text="API 키", style="Sub.TLabel").grid(row=1, column=0, sticky="w", padx=(0, 6), pady=(4, 0))
        self.office_key_var = tk.StringVar(value=str(self.config.get("office_api_key") or ""))
        self.office_key_entry = ttk.Entry(fields, textvariable=self.office_key_var, show="•")
        self.office_key_entry.grid(row=1, column=1, sticky="ew", pady=(4, 0))
        self.office_show_key_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            fields, text="보기", variable=self.office_show_key_var, command=self._toggle_office_key
        ).grid(row=1, column=2, padx=(6, 0), pady=(4, 0))

        link_row = ttk.Frame(panel)
        link_row.grid(row=3, column=0, sticky="ew", pady=(7, 0))
        link_row.columnconfigure(0, weight=1)
        self.office_link_var = tk.StringVar(value="주소를 저장하면 대시보드 링크가 나옵니다")
        self.office_link = tk.Label(
            link_row,
            textvariable=self.office_link_var,
            bg=self._panel_bg(),
            fg="#1f5fbf",
            cursor="hand2",
            anchor="w",
            justify="left",
            wraplength=RIGHT_INNER_WRAP,
            font=(self._mono_family(), 8),
        )
        self.office_link.grid(row=0, column=0, sticky="w")
        self.office_link.bind("<Button-1>", lambda _e: self._open_office_dashboard())
        ttk.Button(link_row, text="🏢 대시보드 열기", style="Small.TButton", command=self._open_office_dashboard).grid(
            row=1, column=0, sticky="ew", pady=(3, 0)
        )

        tools_row = ttk.Frame(panel)
        tools_row.grid(row=4, column=0, sticky="ew", pady=(6, 0))
        tools_row.columnconfigure(0, weight=1)
        ttk.Button(
            tools_row, text="📋 하트비트 주소", style="Small.TButton", command=self._copy_office_heartbeat
        ).grid(row=0, column=0, sticky="ew")

        self.office_render_var = tk.StringVar(value="Render 예비: 확인 전")
        ttk.Label(panel, textvariable=self.office_render_var, style="Status.TLabel", wraplength=RIGHT_INNER_WRAP).grid(
            row=5, column=0, sticky="w", pady=(6, 0)
        )
        self.office_detail_var = tk.StringVar(value="")
        ttk.Label(panel, textvariable=self.office_detail_var, style="Sub.TLabel", wraplength=RIGHT_INNER_WRAP).grid(
            row=6, column=0, sticky="w", pady=(2, 0)
        )

    def _start_office_monitor(self) -> None:
        self.office.start()
        self._refresh_office_panel(self.office.snapshot())

    def _toggle_office_key(self) -> None:
        self.office_key_entry.configure(show="" if self.office_show_key_var.get() else "•")

    def _save_office_settings(self) -> None:
        try:
            settings = self.office.save_settings(self.office_url_var.get(), self.office_key_var.get())
        except LauncherError as exc:
            messagebox.showinfo(APP_NAME, str(exc), parent=self.root)
            return
        self.office_url_var.set(str(settings["url"]))
        self.office_key_var.set(str(settings["api_key"]))
        self._refresh_office_panel(self.office.snapshot())
        self.office.poll_now()
        self._append(
            "🏢 사무실 서버 설정 저장 — "
            + (str(settings["url"]) or "주소 없음")
            + (" · API 키 있음" if settings["api_key"] else " · API 키 없음"),
            "ok",
        )

    def _office_poll_now(self) -> None:
        self.office_state_var.set("확인 중…")
        self.office_badge.configure(text="⏳", fg=OFFICE_STATE_COLORS[OFFICE_STATE_STARTING])
        self.office.poll_now()

    def _apply_office_snapshot(self, snapshot: object) -> None:
        """모니터가 보낸 상태를 화면에 입힌다 (화면 스레드에서만).

        로그에는 상태가 바뀔 때만 한 줄 남긴다 (30초마다 쌓이지 않게).
        """
        if not isinstance(snapshot, Mapping):
            return
        state = str(snapshot.get("state") or OFFICE_STATE_UNSET)
        previous = getattr(self, "_office_last_state", None)
        self._office_last_state = state
        self._refresh_office_panel(snapshot)
        changed = previous != state
        if changed and (previous is not None or state == OFFICE_STATE_DOWN):
            tag = "ok" if state == OFFICE_STATE_UP else ("warn" if state == OFFICE_STATE_DOWN else "info")
            detail = str(snapshot.get("detail") or "")
            self._append(
                "🏢 사무실 서버 — " + str(snapshot.get("summary") or "") + (" · " + detail if detail else ""),
                tag,
            )

    def _refresh_office_panel(self, snapshot: object) -> None:
        if not isinstance(snapshot, Mapping):
            return
        state = str(snapshot.get("state") or OFFICE_STATE_UNSET)
        badge = str(snapshot.get("badge") or OFFICE_BADGES.get(state, "⚪"))
        try:
            self.office_badge.configure(text=badge, fg=OFFICE_STATE_COLORS.get(state, "#5b6472"))
        except Exception:  # pragma: no cover - 화면을 만들기 전
            pass
        parts = [str(snapshot.get("label") or OFFICE_LABELS.get(state, "미연결"))]
        if snapshot.get("version_text") or snapshot.get("version"):
            parts.append(str(snapshot.get("version_text") or snapshot["version"]))
        if snapshot.get("uptime_text"):
            parts.append("가동 " + str(snapshot["uptime_text"]))
        if snapshot.get("checked_ago"):
            parts.append(str(snapshot["checked_ago"]) + " 확인")
        self.office_state_var.set(" · ".join(parts))

        active = str(snapshot.get("active_url") or "")
        self.office_link_var.set(active or "주소를 저장하면 대시보드 링크가 나옵니다")

        detail_parts: list[str] = []
        if snapshot.get("detail"):
            detail_parts.append(str(snapshot["detail"]))
        if snapshot.get("api_key_status"):
            detail_parts.append(str(snapshot["api_key_status"]))
        heartbeat = snapshot.get("heartbeat")
        if isinstance(heartbeat, Mapping) and heartbeat.get("age_text"):
            detail_parts.append("하트비트 " + str(heartbeat["age_text"]))
        self.office_detail_var.set(" · ".join(detail_parts))

        render = snapshot.get("render")
        if isinstance(render, Mapping):
            text = str(render.get("text") or "")
            if render.get("checked_ago"):
                text += " · " + str(render["checked_ago"])
            self.office_render_var.set(text)
        self._refresh_summary_badge(snapshot)

    def _open_office_dashboard(self) -> None:
        url = str(self.office.snapshot().get("dashboard_url") or "")
        if not url:
            messagebox.showinfo(APP_NAME, "사무실 서버 주소를 먼저 저장해 주세요.", parent=self.root)
            return
        open_target(url)

    def _office_update_now(self) -> None:
        if self._office_update_busy:
            return
        self._office_update_busy = True
        self.status_var.set("⏳ 사무실 서버에 업데이트 확인을 지시하는 중…")

        def worker() -> None:
            ok, message = self.office.request_update()
            self.queue.put(("office_update_result", (ok, message)))

        threading.Thread(target=worker, name="pickle-office-update", daemon=True).start()

    def _copy_office_heartbeat(self) -> None:
        host = self.mobile_access.best
        url = office_heartbeat_url(host, self._mobile_active_port())
        if not url:
            messagebox.showinfo(
                APP_NAME,
                "PC 접속 주소를 찾지 못했습니다.\n[📱 모바일 리모콘]의 [🔄 주소 새로고침]을 먼저 눌러 주세요.",
                parent=self.root,
            )
            return
        if self.mobile_server is None or not self.mobile_server.running:
            self._append("⚠ 모바일 리모콘이 꺼져 있어 사무실 서버가 하트비트를 보낼 수 없습니다.", "warn")
        self._copy_text(url, "사무실 하트비트 주소")
        self._append(
            "  · 사무실 PC office_config.json 의 heartbeat.url 에 넣으세요. "
            "auth.api_key 는 실행기의 API 키와 같게 두면 됩니다.",
            "info",
        )

    # ── 모바일 웹 리모콘 (폰에서 조작) ──
    def _build_mobile_panel(self, parent) -> None:
        panel = ttk.Frame(parent)
        panel.grid(row=0, column=0, sticky="nsew")
        panel.columnconfigure(0, weight=1)

        head = ttk.Frame(panel)
        head.grid(row=0, column=0, sticky="ew")
        head.columnconfigure(0, weight=1)
        self.mobile_state_var = tk.StringVar(value="확인 중…")
        ttk.Label(head, textvariable=self.mobile_state_var, style="Sub.TLabel", wraplength=RIGHT_INNER_WRAP).grid(
            row=0, column=0, sticky="w"
        )
        self.mobile_button = ttk.Button(
            head, text=MOBILE_BUTTON_OFF, style="Small.TButton", command=self._toggle_mobile
        )
        self.mobile_button.grid(row=1, column=0, sticky="w", pady=(4, 0))

        ttk.Label(panel, text="접속 주소 (폰 브라우저에 입력)", style="Sub.TLabel").grid(
            row=1, column=0, sticky="w", pady=(8, 2)
        )
        self.mobile_url_var = tk.StringVar(value="주소를 찾는 중…")
        tk.Label(
            panel,
            textvariable=self.mobile_url_var,
            bg=self._panel_bg(),
            fg="#1f3a5f",
            font=(self._mono_family(), 9, "bold"),
            anchor="w",
            justify="left",
            wraplength=RIGHT_INNER_WRAP,
        ).grid(row=2, column=0, sticky="w")

        # 버튼은 두 줄로 나눠 폭이 좁아도 오른쪽이 잘리지 않게 한다 (v1.6.2)
        url_row = ttk.Frame(panel)
        url_row.grid(row=3, column=0, sticky="ew", pady=(3, 0))
        url_row.columnconfigure(0, weight=1, uniform="mobile-url")
        url_row.columnconfigure(1, weight=1, uniform="mobile-url")
        ttk.Button(url_row, text="📋 주소 복사", style="Small.TButton", command=self._copy_mobile_url).grid(
            row=0, column=0, sticky="ew"
        )
        ttk.Button(url_row, text="🔄 주소 새로고침", style="Small.TButton", command=self._detect_mobile_addresses).grid(
            row=0, column=1, sticky="ew", padx=(4, 0)
        )
        ttk.Button(url_row, text="📖 연결 안내", style="Small.TButton", command=self._mobile_help).grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=(4, 0)
        )

        ttk.Label(panel, text="현재 PIN", style="Sub.TLabel").grid(row=4, column=0, sticky="w", pady=(8, 0))
        self.mobile_pin_var = tk.StringVar(value="······")
        tk.Label(
            panel,
            textvariable=self.mobile_pin_var,
            bg=self._panel_bg(),
            fg="#8a3b12",
            font=(self._mono_family(), 15, "bold"),
            anchor="w",
        ).grid(row=5, column=0, sticky="w")

        pin_row = ttk.Frame(panel)
        pin_row.grid(row=6, column=0, sticky="ew", pady=(3, 0))
        pin_row.columnconfigure(0, weight=1, uniform="mobile-pin")
        pin_row.columnconfigure(1, weight=1, uniform="mobile-pin")
        ttk.Button(pin_row, text="📋 PIN 복사", style="Small.TButton", command=self._copy_mobile_pin).grid(
            row=0, column=0, sticky="ew"
        )
        ttk.Button(pin_row, text="🎲 새 PIN", style="Small.TButton", command=self._regenerate_pin).grid(
            row=0, column=1, sticky="ew", padx=(4, 0)
        )
        ttk.Button(pin_row, text="✏ PIN 변경", style="Small.TButton", command=self._change_pin).grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=(4, 0)
        )

        self.mobile_hint_var = tk.StringVar(value="")
        ttk.Label(panel, textvariable=self.mobile_hint_var, style="Sub.TLabel", wraplength=RIGHT_INNER_WRAP).grid(
            row=6, column=0, sticky="w", pady=(6, 0)
        )

        # 폰에서 페이지가 안 열리는 가장 흔한 원인(윈도우 방화벽)을 한 번에 풀어 준다 (v1.6.4)
        firewall_row = ttk.Frame(panel)
        firewall_row.grid(row=7, column=0, sticky="ew", pady=(6, 0))
        firewall_row.columnconfigure(0, weight=1, uniform="mobile-fw")
        firewall_row.columnconfigure(1, weight=1, uniform="mobile-fw")
        self.mobile_firewall_button = ttk.Button(
            firewall_row, text="🛡️ 방화벽 허용", style="Small.TButton", command=self._allow_firewall
        )
        self.mobile_firewall_button.grid(row=0, column=0, sticky="ew")
        self.mobile_fw_copy_button = ttk.Button(
            firewall_row, text="📋 명령 복사", style="Small.TButton", command=self._copy_firewall_command
        )
        self.mobile_fw_copy_button.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        # [🖥️ PC 서버 켜기] 때 백엔드 포트도 자동으로 열지 (v1.6.5 · 기본 켜짐)
        self.auto_firewall_var = tk.BooleanVar(value=bool(self.config.get("auto_firewall", True)))
        ttk.Checkbutton(
            panel,
            text="🖥️ PC 서버를 켤 때 방화벽도 자동 허용 (UAC 1회)",
            variable=self.auto_firewall_var,
            command=self._toggle_auto_firewall,
        ).grid(row=8, column=0, sticky="w", pady=(8, 0))

    def mobile_enabled(self) -> bool:
        return bool(self.config.get("mobile_enabled"))

    def _auto_start_mobile(self) -> None:
        if self.mobile_enabled():
            self._start_mobile()
        self._refresh_mobile_panel()

    def _start_mobile(self) -> tuple[bool, str]:
        """내장 HTTP 서버를 0.0.0.0 에 띄운다 (폰에서 접속 가능)."""
        if self.mobile_server is not None and self.mobile_server.running:
            self.mobile_port = self.mobile_server.port
            return True, f"모바일 리모콘이 이미 켜져 있습니다 (포트 {self.mobile_port})"
        server = MobileRemoteServer(
            LauncherRemoteBridge(self),
            self.pin_store,
            host="0.0.0.0",
            port=self.mobile_port,
            office_receiver=self.office_receiver,
        )
        ok, message = server.start()
        if ok:
            self.mobile_server = server
            url = self.mobile_access.url(server.port) or f"http://127.0.0.1:{server.port}"
            self._append(f"📱 모바일 리모콘 켜짐 — {url} · PIN {self.pin_store.pin}", "ok")
            self._append("  · 폰에서 이 주소를 열고 PIN 을 넣으면 실행기를 조작할 수 있습니다. (같은 Tailscale·Wi-Fi)", "info")
        else:
            self.mobile_server = None
            self._append("⚠ " + message, "err")
        return ok, message

    def _stop_mobile(self) -> None:
        if self.mobile_server is None:
            return
        self.mobile_server.stop()
        self.mobile_server = None
        self._append("■ 모바일 리모콘을 껐습니다. (폰에서는 더 이상 접속되지 않습니다)", "warn")

    def _toggle_mobile(self) -> None:
        enabled = not self.mobile_enabled()
        self.config["mobile_enabled"] = enabled
        if enabled:
            ok, _message = self._start_mobile()
            if not ok:
                self.config["mobile_enabled"] = False
        else:
            self._stop_mobile()
        self._save_state()
        self._refresh_mobile_panel()

    def _refresh_mobile_panel(self) -> None:
        if not hasattr(self, "mobile_state_var"):
            return
        enabled = self.mobile_enabled()
        running = bool(self.mobile_server is not None and self.mobile_server.running)
        port = self.mobile_server.port if (self.mobile_server is not None and self.mobile_server.running) else self.mobile_port
        if running:
            self.mobile_state_var.set(f"✅ 켜짐 · 포트 {port} · 폰에서 접속 가능")
        elif enabled:
            self.mobile_state_var.set("⚠ 켜 두었지만 서버가 열리지 않았습니다 — 주소 새로고침 후 다시 시도해 주세요")
        else:
            self.mobile_state_var.set("꺼짐 · 폰에서는 접속되지 않습니다")
        self.mobile_button.configure(text=MOBILE_BUTTON_ON if enabled else MOBILE_BUTTON_OFF)
        urls = self.mobile_access.urls(port)
        self.mobile_url_var.set("\n".join(urls) if urls else "(PC 주소를 찾지 못했습니다 — 🔄 주소 새로고침)")
        self.mobile_pin_var.set(self.pin_store.pin)
        self.mobile_hint_var.set(
            f"폰에서 위 주소 → PIN {len(self.pin_store.pin)}자리 입력. 5번 틀리면 1분 잠깁니다.\n"
            "폰에서 페이지가 안 열릴 때 ① 같은 Wi-Fi·Tailscale 확인 ② 아래 [🛡️ 방화벽 허용]을 한 번 눌러 주세요."
        )
        self._refresh_summary_badge()

    def _copy_text(self, text: str, label: str) -> None:
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self._append(f"📋 {label}을(를) 클립보드에 복사했습니다: {text}", "ok")
        except Exception as exc:  # pragma: no cover - 클립보드 없는 환경
            self._append(f"⚠ 복사하지 못했습니다: {exc} · 값을 직접 옮겨 적어 주세요: {text}", "warn")

    def _mobile_active_port(self) -> int:
        if self.mobile_server is not None and self.mobile_server.running:
            return int(self.mobile_server.port)
        return int(self.mobile_port)

    def _copy_mobile_url(self) -> None:
        urls = self.mobile_access.urls(self._mobile_active_port())
        if not urls:
            self._append("⚠ 접속 주소를 아직 찾지 못했습니다. [🔄 주소 새로고침]을 눌러 주세요.", "warn")
            return
        self._copy_text(urls[0], "접속 주소")

    def _copy_mobile_pin(self) -> None:
        self._copy_text(self.pin_store.pin, "PIN")

    def _regenerate_pin(self) -> None:
        pin = self.pin_store.regenerate()
        if self.mobile_server is not None:
            self.mobile_server.router.sessions.revoke_all()
        self._append(f"🎲 새 PIN 을 만들었습니다: {pin} (이미 로그인한 폰은 다시 로그인해야 합니다)", "ok")
        self._save_state()
        self._refresh_mobile_panel()

    def _ask_pin(self) -> str:
        """새 PIN 입력 창 (4~8자리 숫자)."""
        try:
            from tkinter import simpledialog

            answer = simpledialog.askstring(
                APP_NAME, f"새 PIN ({MOBILE_PIN_MIN_DIGITS}~{MOBILE_PIN_MAX_DIGITS}자리 숫자)", parent=self.root, show="•"
            )
        except Exception:  # pragma: no cover - 대화상자를 못 여는 환경
            return ""
        return normalize_pin(answer)

    def _change_pin(self) -> None:
        candidate = self._ask_pin()
        if not candidate:
            return
        try:
            pin = self.pin_store.set(candidate)
        except LauncherError as exc:
            messagebox.showwarning(APP_NAME, str(exc), parent=self.root)
            return
        if self.mobile_server is not None:
            self.mobile_server.router.sessions.revoke_all()
        self._append(f"✏ PIN 을 바꿨습니다: {pin} (이미 로그인한 폰은 다시 로그인해야 합니다)", "ok")
        self._save_state()
        self._refresh_mobile_panel()

    def _allow_firewall(self) -> None:
        """폰 접속 포트를 윈도우 방화벽에서 열어 준다 (관리자 권한 창)."""
        port = self._mobile_active_port()
        self._append(f"🛡️ 방화벽 규칙을 추가합니다 — TCP {port} 인바운드 허용 …", "info")
        self._append("   " + firewall_command(port), "cmd")
        ok, message = allow_firewall_rule(port)
        self._append(("✅ " if ok else "⚠ ") + message, "ok" if ok else "warn")
        if not ok:
            messagebox.showinfo(APP_NAME, message, parent=self.root)

    def _copy_firewall_command(self) -> None:
        command = firewall_command(self._mobile_active_port())
        self._copy_text(command, "방화벽 명령어 (관리자 명령 프롬프트)")

    # ── 백엔드 방화벽 자동 허용 · 폰 접속 QR (v1.6.5) ──
    def auto_firewall_enabled(self) -> bool:
        return bool(self.config.get("auto_firewall", True))

    def _toggle_auto_firewall(self) -> None:
        enabled = bool(self.auto_firewall_var.get())
        self.config["auto_firewall"] = enabled
        self._save_state()
        self._append(
            "🛡️ [PC 서버 켜기] 때 방화벽 인바운드 규칙을 "
            + ("자동으로 확인·허용합니다." if enabled else "자동으로 허용하지 않습니다 (필요하면 [🛡️ 방화벽 허용]을 직접 누르세요)."),
            "ok" if enabled else "info",
        )

    def _firewall_for_server(self, port: int) -> "FirewallOutcome":
        """작업 스레드에서 [🖥️ PC 서버 켜기] 직전에 부른다 — 설정 auto_firewall 을 따른다."""
        return ensure_backend_firewall(port, enabled=self.auto_firewall_enabled())

    def _phone_url_for_port(self, port: Optional[int]) -> str:
        """폰이 쓸 접속 주소 — 같은 와이파이(LAN) 우선, 없으면 Tailscale."""
        if not port:
            return ""
        number = normalize_backend_port(port)
        address = self.mobile_access
        host = (address.lan[0] if address.lan else (address.tailscale[0] if address.tailscale else ""))
        return f"http://{host}:{number}" if host else ""

    def _copy_server_phone_url(self, record: "ServerProcess") -> None:
        url = self._phone_url_for_port(record.port)
        if not url:
            self._append(
                "⚠ 폰 주소를 아직 찾지 못했습니다. [🔄 주소 새로고침](모바일 리모콘 탭)을 눌러 주세요.",
                "warn",
            )
            return
        self._copy_text(url, f"{record.label} 폰 접속 주소")

    def _show_server_qr(self, record: "ServerProcess") -> None:
        url = self._phone_url_for_port(record.port)
        if not url:
            self._append(
                "⚠ 폰 주소를 아직 찾지 못했습니다. [🔄 주소 새로고침](모바일 리모콘 탭)을 눌러 주세요.",
                "warn",
            )
            return
        self._show_qr_window(url, title=f"{record.label} 폰 접속")

    def _show_qr_window(self, text: str, title: str = "폰 접속 주소") -> bool:
        """QR 을 Tk 창에 그리고, 창을 못 열면 PNG 로 저장해 연다 (v1.6.5)."""
        try:
            matrix = qr_matrix(text)
            cell = 6
            margin = 4
            size = (len(matrix) + margin * 2) * cell
            win = tk.Toplevel(self.root)
            win.title(f"▣ QR — {title}")
            try:
                win.resizable(False, False)
            except Exception:  # pragma: no cover - 스텁
                pass
            canvas = tk.Canvas(win, width=size, height=size, bg="white", highlightthickness=0)
            canvas.pack(padx=10, pady=(10, 4))
            for y, row in enumerate(matrix):
                for x, dark in enumerate(row):
                    if not dark:
                        continue
                    x0 = (x + margin) * cell
                    y0 = (y + margin) * cell
                    canvas.create_rectangle(x0, y0, x0 + cell, y0 + cell, fill="black", outline="black")
            tk.Label(win, text=text, bg="white", font=(self._mono_family(), 10, "bold")).pack(padx=10)
            buttons = ttk.Frame(win)
            buttons.pack(pady=(4, 10))
            ttk.Button(
                buttons, text="📋 주소 복사", style="Small.TButton", command=lambda: self._copy_text(text, "QR 주소")
            ).grid(row=0, column=0, padx=(0, 4))
            ttk.Button(
                buttons, text="🖼 PNG 저장", style="Small.TButton", command=lambda: self._save_qr_png(text)
            ).grid(row=0, column=1)
            self._append(f"▣ QR 창을 열었습니다 — 폰 카메라로 비추면 {text} 로 열립니다.", "ok")
            return True
        except Exception as exc:
            try:
                path = qr_save_png(text)
            except Exception as save_exc:  # pragma: no cover - 디스크 오류
                self._append(f"⚠ QR 을 만들지 못했습니다: {exc} / {save_exc}", "warn")
                return False
            open_target(str(path))
            self._append(f"▣ QR PNG 를 저장해 열었습니다: {path}", "ok")
            return False

    def _save_qr_png(self, text: str) -> None:
        try:
            path = qr_save_png(text, qr_default_path("pickle-qr"))
        except Exception as exc:  # pragma: no cover - 디스크 오류
            self._append(f"⚠ QR PNG 를 저장하지 못했습니다: {exc}", "warn")
            return
        self._append(f"🖼 QR PNG 를 저장했습니다: {path}", "ok")
        open_target(str(path.parent))

    def _telegram_lookup_async(
        self,
        token: str,
        on_done: Callable[[TelegramChatLookup], None],
        *,
        widget: object = None,
    ) -> None:
        """`getUpdates` 조회를 백그라운드로 돌리고 Tk 스레드에서 결과를 받는다 (v1.6.10).

        조회에 몇 초가 걸려도 창이 멈추지 않게 한다. on_done 은 항상 Tk 스레드에서 불린다.
        """
        holder: dict[str, object] = {}

        def worker() -> None:
            try:
                holder["result"] = telegram_detect_chat_id(token)
            except Exception as exc:  # pragma: no cover - 예상치 못한 오류
                holder["result"] = TelegramChatLookup(error=f"대화방을 찾지 못했습니다: {exc}")

        thread = threading.Thread(target=worker, name="pickle-telegram-lookup", daemon=True)
        thread.start()
        host = widget if widget is not None else self.root

        def poll() -> None:
            if thread.is_alive():
                try:
                    host.after(200, poll)  # type: ignore[attr-defined]
                except Exception:  # pragma: no cover - 창이 닫힘
                    pass
                return
            result = holder.get("result")
            on_done(result if isinstance(result, TelegramChatLookup) else TelegramChatLookup(error="대화방을 찾지 못했습니다."))

        try:
            host.after(200, poll)  # type: ignore[attr-defined]
        except Exception:  # pragma: no cover - 창이 닫힘
            pass

    def _open_export_settings(self) -> None:
        """APK 내보낼 폴더 · 텔레그램 설정 창 (v1.6.10).

        **봇 토큰만** 넣으면 [🔎 자동으로 내 대화방 찾기] 로 chat_id 를 찾아 채운다.
        저장하면 `config.json` 과 `%USERPROFILE%\\.pickle-launcher\\telegram.json` 에
        같은 키(`telegram_bot_token` · `telegram_chat_id`)로 함께 쓴다 — 외부 .bat 과 같은 파일.
        """
        token_now, chat_now = effective_telegram_settings(self.config, config_path=self.config_path)
        try:
            win = tk.Toplevel(self.root)
        except Exception:  # pragma: no cover - 창을 못 여는 환경
            messagebox.showinfo(
                APP_NAME,
                "내보낼 폴더: " + str(export_dir_from(self.config.get("apk_export_dir"))) + "\n"
                "· 텔레그램 봇 토큰은 아래 파일에 넣어도 됩니다:\n"
                + str(telegram_settings_path())
                + '\n  { "telegram_bot_token": "123456:ABC…" }',
                parent=self.root,
            )
            return
        win.title("APK 내보내기 · 텔레그램 설정")
        try:
            win.transient(self.root)
            win.resizable(False, False)
        except Exception:  # pragma: no cover - 스텁
            pass

        body = ttk.Frame(win, padding=(14, 12))
        body.grid(row=0, column=0, sticky="nsew")
        body.columnconfigure(1, weight=1)

        folder_var = tk.StringVar(value=str(self.config.get("apk_export_dir") or ""))
        token_var = tk.StringVar(value=token_now)
        chat_var = tk.StringVar(value=chat_now)
        send_var = tk.BooleanVar(value=bool(self.config.get("apk_export_telegram", True)))
        status_var = tk.StringVar(
            value=("✔ 대화방: chat_id " + chat_now) if chat_now else "텔레그램에서 봇에게 /start 를 한 번 보내면 아래 [🔎 자동으로 내 대화방 찾기] 로 찾을 수 있습니다."
        )

        ttk.Label(body, text="APK 를 저장할 폴더").grid(row=0, column=0, sticky="w", padx=(0, 8))
        folder_entry = ttk.Entry(body, textvariable=folder_var, width=44)
        folder_entry.grid(row=0, column=1, sticky="ew")
        ttk.Button(
            body,
            text="폴더 선택…",
            style="Small.TButton",
            command=lambda: self._pick_export_dir(folder_var),
        ).grid(row=0, column=2, padx=(6, 0))
        ttk.Label(body, text="비우면 바탕화면에 저장합니다.", style="Sub.TLabel").grid(
            row=1, column=1, columnspan=2, sticky="w", pady=(0, 8)
        )

        ttk.Separator(body, orient="horizontal").grid(row=2, column=0, columnspan=3, sticky="ew", pady=(0, 8))

        ttk.Checkbutton(
            body,
            text="APK 를 만들면 텔레그램으로도 보내기 (봇 토큰만 있으면 자동)",
            variable=send_var,
        ).grid(row=3, column=0, columnspan=3, sticky="w")
        ttk.Label(body, text="봇 토큰 (BotFather)").grid(row=4, column=0, sticky="w", pady=(8, 0), padx=(0, 8))
        ttk.Entry(body, textvariable=token_var, width=44, show="•").grid(
            row=4, column=1, columnspan=2, sticky="ew", pady=(8, 0)
        )
        ttk.Label(body, text="채팅 ID").grid(row=5, column=0, sticky="w", pady=(6, 0), padx=(0, 8))
        ttk.Entry(body, textvariable=chat_var, width=44).grid(row=5, column=1, sticky="ew", pady=(6, 0))
        find_button = ttk.Button(
            body,
            text="🔎 자동으로 내 대화방 찾기",
            style="Small.TButton",
        )
        find_button.grid(row=5, column=2, padx=(6, 0), pady=(6, 0))
        ttk.Label(
            body,
            textvariable=status_var,
            style="Sub.TLabel",
            wraplength=470,
            justify="left",
        ).grid(row=6, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Label(
            body,
            text=(
                "· 텔레그램에서 @BotFather → /newbot → 토큰만 받아 오면 됩니다.\n"
                "· 봇에게 /start 를 보낸 적이 있으면 채팅 ID 는 자동으로 찾아 저장합니다 (직접 넣어도 됩니다).\n"
                "· 파일이 50MB 를 넘으면 전송하지 않고 폴더에만 저장합니다.\n"
                "· 설정은 " + str(telegram_settings_path()) + " 에도 같은 이름으로 저장됩니다."
            ),
            style="Sub.TLabel",
            wraplength=470,
            justify="left",
        ).grid(row=7, column=0, columnspan=3, sticky="w", pady=(8, 0))

        buttons = ttk.Frame(body)
        buttons.grid(row=8, column=0, columnspan=3, sticky="e", pady=(12, 0))
        save_button = ttk.Button(buttons, text="저장", style="Small.TButton")

        def find_chat() -> None:
            token_value = token_var.get().strip()
            if not token_value:
                status_var.set("⚠ 봇 토큰을 먼저 넣어 주세요.")
                return
            status_var.set("🔎 텔레그램에서 내 대화방을 찾는 중…")
            find_button.configure(state="disabled")

            def done(found: TelegramChatLookup) -> None:
                try:
                    find_button.configure(state="normal")
                except Exception:  # pragma: no cover - 창이 닫힘
                    return
                if found.ok:
                    chat_var.set(found.chat_id)
                    status_var.set("✔ " + found.message())
                else:
                    status_var.set("⚠ " + found.error)

            self._telegram_lookup_async(token_value, done, widget=win)

        find_button.configure(command=find_chat)

        def finish(final_chat: str, note: str = "", bad: bool = False) -> None:
            self.config["apk_export_dir"] = folder_var.get().strip()
            self.config["telegram_bot_token"] = token_var.get().strip()
            self.config["telegram_chat_id"] = str(final_chat or "").strip()
            self.config["apk_export_telegram"] = bool(send_var.get())
            self._save_state()
            try:
                save_telegram_settings(self.config, config_path=self.config_path)
            except OSError as exc:  # pragma: no cover - 디스크 오류
                self._append(f"⚠ 텔레그램 설정 파일을 쓰지 못했습니다: {exc}", "warn")
            self._append(
                "📦 APK 내보내기 설정을 저장했습니다 — 폴더: "
                + str(export_dir_from(self.config.get("apk_export_dir")))
                + " · 텔레그램: "
                + ("켜짐" if self.export_telegram_enabled() else "꺼짐"),
                "ok",
            )
            if note:
                self._append(note, "warn" if bad else "ok")
            self._refresh_export_hint()
            self._close_dialog(win)

        def save() -> None:
            token_value = token_var.get().strip()
            chat_value = chat_var.get().strip()
            if not token_value:
                finish(chat_value)
                return
            if chat_value:
                finish(chat_value)
                return
            # 토큰만 있고 채팅 ID 가 비었으면 — 저장하면서 getUpdates 로 찾는다
            status_var.set("🔎 대화방을 찾는 중… (텔레그램에서 봇에게 /start 를 보낸 적이 있어야 합니다)")
            save_button.configure(state="disabled")

            def done(found: TelegramChatLookup) -> None:
                try:
                    save_button.configure(state="normal")
                except Exception:  # pragma: no cover - 창이 닫힘
                    return
                if found.ok:
                    chat_var.set(found.chat_id)
                    finish(found.chat_id, "✔ " + found.message())
                    return
                status_var.set("⚠ " + found.error)
                if not found.token_ok:
                    # 텔레그램이 토큰을 거부했다 — 저장하지 않고 창을 열어 둔다 (지금 토큰도 지키기)
                    return
                finish("", "⚠ " + found.error + " (봇 토큰은 저장했습니다 — APK 를 보낼 때 다시 찾습니다.)", bad=True)

            self._telegram_lookup_async(token_value, done, widget=win)

        save_button.configure(command=save)
        save_button.grid(row=0, column=0)
        ttk.Button(buttons, text="취소", style="Small.TButton", command=lambda: self._close_dialog(win)).grid(
            row=0, column=1, padx=(6, 0)
        )
        try:
            win.grab_set()
        except Exception:  # pragma: no cover - 스텁
            pass
        try:
            win.wait_window()
        except Exception:  # pragma: no cover - 스텁
            pass

    def _tunnel_default_name(self) -> str:
        """터널 설정에 쓸 기본 이름 — 지금 고른 프로젝트의 저장소 이름 (예: ai-novel-st)."""
        try:
            spec = self._current_spec()
        except LauncherError:
            return "ai-novel-st"
        return spec.key or spec.slug.split("/")[-1]

    def _open_tunnel_settings(self) -> None:
        """외부 터널(Cloudflare Named Tunnel) 토큰·고정 주소를 저장하는 작은 창 (v1.6.9).

        토큰은 이 PC 의 `%USERPROFILE%\\.pickle-launcher\\tunnel_tokens.json` 에만 쓰고
        화면(••• 가림)·로그·깃허브에는 남기지 않는다.
        """
        target = tunnel_tokens_path()
        saved = load_tunnel_tokens(config_path=self.config_path)
        default_name = self._tunnel_default_name()
        try:
            win = tk.Toplevel(self.root)
        except Exception:  # pragma: no cover - 창을 못 여는 환경
            messagebox.showinfo(
                APP_NAME,
                "터널 토큰은 아래 파일에 직접 넣어도 됩니다:\n"
                + str(target)
                + '\n\n{"projects": {"ai-novel-st": {"token": "eyJ...", "url": "https://novel.hancum.com"}}}',
                parent=self.root,
            )
            return
        win.title("외부 터널 (Cloudflare) 설정")
        try:
            win.transient(self.root)
            win.resizable(False, False)
        except Exception:  # pragma: no cover - 스텁
            pass

        body = ttk.Frame(win, padding=(14, 12))
        body.grid(row=0, column=0, sticky="nsew")
        body.columnconfigure(1, weight=1)

        choices = [spec.key for spec in REPOS if spec.supports_backend] + [spec.key for spec in REPOS]
        name_var = tk.StringVar(value=default_name)
        token_var = tk.StringVar(value="")
        url_var = tk.StringVar(value="")

        ttk.Label(body, text="프로젝트 이름").grid(row=0, column=0, sticky="w", padx=(0, 8))
        name_box = ttk.Combobox(body, textvariable=name_var, values=list(dict.fromkeys(choices)), width=42)
        name_box.grid(row=0, column=1, sticky="ew")
        ttk.Label(
            body,
            text="저장소 이름(예: ai-novel-st) · 포트(예: 8000) 어느 쪽으로 넣어도 됩니다.",
            style="Sub.TLabel",
        ).grid(row=1, column=1, sticky="w", pady=(0, 8))

        ttk.Label(body, text="터널 토큰").grid(row=2, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(body, textvariable=token_var, width=42, show="•").grid(row=2, column=1, sticky="ew")
        ttk.Label(
            body,
            text="Cloudflare Zero Trust → Networks → Tunnels → 해당 터널의 '토큰 복사' 값(eyJ...)",
            style="Sub.TLabel",
        ).grid(row=3, column=1, sticky="w", pady=(0, 8))

        ttk.Label(body, text="고정 주소").grid(row=4, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(body, textvariable=url_var, width=42).grid(row=4, column=1, sticky="ew")
        ttk.Label(
            body,
            text="예) https://novel.hancum.com — 로그에 이 주소로 '외부 터널 시작 중'이 찍힙니다.",
            style="Sub.TLabel",
        ).grid(row=5, column=1, sticky="w", pady=(0, 8))

        ttk.Separator(body, orient="horizontal").grid(row=6, column=0, columnspan=2, sticky="ew", pady=(2, 6))
        saved_text = (
            "지금 저장된 터널: " + ", ".join(f"{name} ({entry.get('url') or '주소 미지정'})" for name, entry in sorted(saved.items()))
            if saved
            else "지금 저장된 터널: 없음 (토큰이 없으면 로컬 서버만 켜집니다)"
        )
        ttk.Label(body, text=saved_text, style="Sub.TLabel", wraplength=430, justify="left").grid(
            row=7, column=0, columnspan=2, sticky="w"
        )
        ttk.Label(body, text=f"저장 위치: {target}", style="Sub.TLabel", wraplength=430, justify="left").grid(
            row=8, column=0, columnspan=2, sticky="w"
        )
        ttk.Label(
            body,
            text=(
                "· 토큰은 이 PC 의 파일에만 저장하고 깃허브·로그에는 남기지 않습니다.\n"
                "· 칸을 비우고 저장하면 그 항목을 지웁니다.\n"
                "· [🖥️ PC 서버 켜기]를 누를 때 cloudflared 도 함께 켜고, 서버를 멈추면 함께 끔니다."
            ),
            style="Sub.TLabel",
            wraplength=430,
            justify="left",
        ).grid(row=9, column=0, columnspan=2, sticky="w", pady=(6, 0))

        buttons = ttk.Frame(body)
        buttons.grid(row=10, column=0, columnspan=2, sticky="e", pady=(12, 0))

        def save() -> None:
            name = name_var.get().strip() or default_name
            token = token_var.get().strip()
            url = url_var.get().strip()
            try:
                path = save_tunnel_token(name, token, url)
            except LauncherError as exc:
                messagebox.showwarning(APP_NAME, str(exc), parent=win)
                return
            except OSError as exc:
                messagebox.showerror(APP_NAME, f"저장하지 못했습니다:\n{exc}", parent=win)
                return
            if token:
                self._append(
                    f"🌐 외부 터널 토큰을 저장했습니다 — '{name}' · "
                    f"{normalize_tunnel_url(url) or '주소 미지정'} · {path}",
                    "ok",
                )
            else:
                self._append(f"🌐 '{name}' 의 터널 토큰을 지웠습니다 — {path}", "warn")
            self._close_dialog(win)

        ttk.Button(buttons, text="저장", style="Small.TButton", command=save).grid(row=0, column=0)
        ttk.Button(buttons, text="취소", style="Small.TButton", command=lambda: self._close_dialog(win)).grid(
            row=0, column=1, padx=(6, 0)
        )
        try:
            win.grab_set()
        except Exception:  # pragma: no cover - 스텁
            pass
        try:
            win.wait_window()
        except Exception:  # pragma: no cover - 스텁
            pass

    def _pick_export_dir(self, variable: object) -> None:
        initial = str(variable.get() or "") or str(export_dir_from(""))
        try:
            chosen = filedialog.askdirectory(title="APK 를 저장할 폴더", initialdir=initial, mustexist=False)
        except Exception:  # pragma: no cover - 대화상자를 못 여는 환경
            return
        if chosen:
            variable.set(chosen)

    def _close_dialog(self, window: object) -> None:
        try:
            window.grab_release()
        except Exception:
            pass
        try:
            window.destroy()
        except Exception:  # pragma: no cover - 이미 닫힘
            pass

    def export_telegram_enabled(self) -> bool:
        """[📦 APK 파일 만들기] 가 끝나면 텔레그램으로도 보낼지 (v1.6.10 — 봇 토큰만 있으면 된다)."""
        token, _chat = effective_telegram_settings(self.config, config_path=self.config_path)
        return bool(self.config.get("apk_export_telegram")) and bool(token)

    def _telegram_send(self, path: Path, caption: str = "") -> tuple[bool, str]:
        """작업 스레드에서 부른다 — 봇 토큰만 있으면 대화방(chat_id)을 스스로 찾아 APK 를 보낸다 (v1.6.10).

        chat_id 가 비어 있으면 `getUpdates` 로 내 대화방을 찾아 설정 파일에 저장한다.
        찾지 못하면 "텔레그램에서 봇에게 /start 를 …" 안내를 돌려주고 APK 는 폴더에 그대로 둔다.
        """
        token, chat = effective_telegram_settings(self.config, config_path=self.config_path)
        if not token:
            return False, "텔레그램 봇 토큰이 없습니다. [⚙ 내보내기 설정]이나 폰 리모콘에서 토큰을 넣어 두면 다음부터 자동으로 보냅니다."
        found = TelegramChatLookup(chat_id=chat) if chat else resolve_telegram_chat_id(
            self.config, config_path=self.config_path
        )
        if not found.ok:
            return False, found.error
        ok, message = telegram_send_document(token, found.chat_id, path, caption)
        if ok and found.title:
            message = f"{message} · {found.title}"
        return ok, message

    def _mobile_help(self) -> None:
        messagebox.showinfo(APP_NAME, MOBILE_HELP_TEXT, parent=self.root)

    def _detect_mobile_addresses(self) -> None:
        """Tailscale·LAN 주소를 찾는다 (tailscale 명령이 느릴 수 있어 백그라운드에서)."""

        def worker() -> None:
            try:
                info = detect_access_addresses(self._mobile_active_port())
            except Exception:  # pragma: no cover - 방어용
                info = AccessAddress()
            self.queue.put(("mobile_info", info))

        threading.Thread(target=worker, name="pickle-mobile-detect", daemon=True).start()

    def _apply_mobile_info(self, info: object) -> None:
        if isinstance(info, AccessAddress):
            self.mobile_access = info
            self._append(
                "📱 접속 주소: "
                + (", ".join(self.mobile_access.urls(self._mobile_active_port())) or "찾지 못함(같은 Wi-Fi·Tailscale 확인)"),
                "info",
            )
        self._refresh_mobile_panel()

    # ── 폰(모바일 리모콘)이 요청한 일 ──
    def _entry_supports_backend(self, entry: Mapping[str, str], spec: RepoSpec) -> bool:
        """이 목록 줄이 'PC 서버 켜기'를 할 수 있는지 (프리셋이거나, 받아 둔 저장소에 백엔드가 있음)."""
        if spec.supports_backend:
            return True
        target = str(entry.get("target_dir") or "")
        if not target or not spec.slug:
            return False
        try:
            return backend_in_repo(target, spec.slug) is not None
        except Exception:  # pragma: no cover - 방어용
            return False

    # ── 폰 리모콘에서 붙여넣은 토큰 저장 (v1.6.10) ──
    #
    #   HTTP 스레드에서 부르므로 Tk 위젯은 만지지 않는다 (파일 쓰기·dict 만).
    #   화면 반영은 queue 이벤트('telegram_saved'·'tunnel_saved')로 한다.
    def save_telegram_remote(self, bot_token: object = "", chat_id: object = "") -> dict:
        """폰에서 받은 봇 토큰을 저장하고, chat_id 가 비어 있으면 getUpdates 로 찾는다."""
        token = str(bot_token or "").strip()
        chat = str(chat_id or "").strip()
        if not token:
            current, _chat = effective_telegram_settings(self.config, config_path=self.config_path)
            token = current
        if not token:
            return {"ok": False, "error": "봇 토큰을 입력해 주세요. (@BotFather → /newbot)"}
        found = TelegramChatLookup(chat_id=chat)
        if not chat:
            found = telegram_detect_chat_id(token)
        if not found.ok and not found.token_ok:
            # 텔레그램이 토큰을 거부했다 — 지금 쓰던 토큰을 덮어쓰지 않는다
            return {"ok": False, "error": found.error, "has_token": False, "chat_id": ""}
        try:
            save_telegram_settings(
                self.config, config_path=self.config_path, token=token, chat_id=found.chat_id
            )
        except OSError as exc:  # pragma: no cover - 디스크 오류
            return {"ok": False, "error": f"설정 파일을 쓰지 못했습니다: {exc}"}
        if not found.ok:
            # 토큰은 저장해 두고 chat_id 만 나중에 다시 찾는다
            self.queue.put(("telegram_saved", {"token": token, "chat_id": ""}))
            return {"ok": False, "error": found.error, "has_token": True, "chat_id": ""}
        self.queue.put(("telegram_saved", {"token": token, "chat_id": found.chat_id}))
        return {
            "ok": True,
            "message": "✅ " + found.message() + " — 이제 [📦 APK 파일 만들기] 를 누르면 텔레그램으로 보냅니다.",
            "has_token": True,
            "chat_id": found.chat_id,
            "chat_name": found.label,
        }

    def save_tunnel_remote(self, name: object = "", token: object = "", url: object = "") -> dict:
        """폰에서 받은 외부 터널 토큰을 tunnel_tokens.json 에 저장한다."""
        label = str(name or "").strip()
        if not label:
            return {"ok": False, "error": "터널을 쓸 프로젝트 이름을 넣어 주세요 (예: ai-novel-st)."}
        secret = str(token or "").strip()
        if not secret:
            return {"ok": False, "error": "터널 토큰을 넣어 주세요. (Cloudflare 대시보드의 터널 토큰)"}
        try:
            save_tunnel_token(label, secret, url)
        except LauncherError as exc:
            return {"ok": False, "error": str(exc)}
        except OSError as exc:  # pragma: no cover - 디스크 오류
            return {"ok": False, "error": f"터널 설정 파일을 쓰지 못했습니다: {exc}"}
        saved_url = normalize_tunnel_url(url)
        self.queue.put(("tunnel_saved", {"name": label, "url": saved_url}))
        return {
            "ok": True,
            "message": f"✅ 터널 토큰을 저장했습니다: {label}" + (f" → {saved_url}" if saved_url else ""),
            "name": label,
            "url": saved_url,
        }

    def export_apks(self) -> list[dict[str, object]]:
        """폰 리모콘이 내려받을 수 있는 공유 APK 목록 (런처가 직접 기록한 파일만, v1.6.11).

        HTTP 스레드에서 부를 수 있게 Tk 위젯은 만지지 않는다 (설정 dict 만 읽는다).
        """
        return exported_apk_records(self.config)

    def mobile_snapshot(self, host: str = "") -> dict:
        """폰 화면에 보여 줄 현재 상태 (HTTP 스레드에서 읽는다 — Tk 위젯은 만지지 않는다)."""
        port = self.mobile_server.port if (self.mobile_server is not None and self.mobile_server.running) else self.mobile_port
        host = str(host or "").strip() or self.mobile_access.best
        projects: list[dict[str, object]] = []
        for entry in load_projects(self.config):
            key = self._entry_key(entry)
            slug = str(entry.get("slug") or "")
            try:
                spec = spec_for_slug(slug)
            except LauncherError:  # pragma: no cover - 방어용
                spec = custom_spec(slug)
            job = self.jobs.get(key)
            status = f"⏳ {job.title} ({job.elapsed_text})" if job is not None else ""
            projects.append(
                {
                    "key": key,
                    "name": str(entry.get("name") or slug),
                    "slug": slug,
                    "mode": str(entry.get("mode") or "sync"),
                    "mode_label": PROJECT_MODE_LABELS.get(str(entry.get("mode") or ""), str(entry.get("mode") or "")),
                    "dir": str(entry.get("target_dir") or ""),
                    "last_updated": str(entry.get("last_updated_at") or ""),
                    "status": status,
                    "busy": bool(job is not None),
                    "supports_web": bool(spec.supports_web),
                    "supports_backend": self._entry_supports_backend(entry, spec),
                    "supports_android": bool(android_ready(spec, entry.get("target_dir") or "")),
                }
            )
        servers: list[dict[str, object]] = []
        for record in self.servers.snapshot():
            local = record.display_url
            servers.append(
                {
                    "key": record.key,
                    "name": record.label,
                    "port": record.port,
                    "uptime": record.uptime_text(),
                    "url": local,
                    "local_url": local,
                    "phone_url": phone_url(local, host) if host else local,
                    "shared": server_binds_all(record.args),
                    "running": True,
                }
            )
        jobs = [
            {"key": job.key, "label": job.label, "title": job.title, "elapsed": job.elapsed_text}
            for job in self.jobs.jobs()
        ]
        # 공유 APK 바로 다운로드 (v1.6.11) — 런처가 기록한 파일만, PC 전체 경로는 빼고 보낸다
        export_items = [public_apk_record(record, index) for index, record in enumerate(exported_apk_records(self.config))]
        # 폰 리모콘의 설정 카드 (v1.6.10) — 토큰 원문은 절대 보내지 않는다
        telegram_token, telegram_chat = effective_telegram_settings(
            self.config, config_path=self.config_path
        )
        tunnel_entries: list[dict[str, object]] = []
        try:
            for entry_name, entry_value in sorted(load_tunnel_tokens(config_path=self.config_path).items()):
                tunnel_entries.append({"name": entry_name, "url": str(entry_value.get("url") or "")})
        except Exception:  # pragma: no cover - 방어용
            tunnel_entries = []
        return {
            "ok": True,
            "app": APP_NAME,
            "version": APP_VERSION,
            "time": format_timestamp(),
            "telegram": {
                "has_token": bool(telegram_token),
                "token_hint": mask_secret(telegram_token),
                "chat_id": telegram_chat,
                "auto_send": bool(self.config.get("apk_export_telegram", True)),
            },
            "tunnel": {"entries": tunnel_entries},
            "export": {
                "dir": str(export_dir_from(self.config.get("apk_export_dir"))),
                "items": export_items,
                "latest": export_items[0] if export_items else None,
            },
            "mobile": {
                "on": bool(self.mobile_server is not None and self.mobile_server.running),
                "port": port,
                "url": self.mobile_access.url(port),
                "pin_digits": len(self.pin_store.pin),
                "host": host,
            },
            "watch": {
                "on": bool(self.watch_on),
                "interval": self._watch_minutes(),
                "last_checked": self._watch_last_text,
                "last_result": self._watch_result_text,
            },
            "projects": projects,
            "servers": servers,
            "jobs": jobs,
            "office": self.office.snapshot(),
            "actions": list(MOBILE_ACTIONS),
        }

    def handle_remote_action(self, action: str, project: str = "", target: str = "") -> tuple[bool, str]:
        """폰에서 누른 버튼 하나를 실행한다 (허용 목록 밖은 절대 실행하지 않는다)."""
        action = str(action or "").strip()
        if action not in MOBILE_ACTIONS:
            return False, f"허용되지 않은 동작입니다: {action or '(없음)'}"
        if action in ("sync", "web", "android", "export"):
            entry = self._entry_for_key(str(project or ""))
            if entry is None:
                return False, "그 프로젝트를 찾을 수 없습니다. PC 화면에서 한 번 실행해 [내 프로젝트]에 남겨 주세요."
            if action == "export":
                slug = str(entry.get("slug") or "")
                try:
                    spec = spec_for_slug(slug)
                except LauncherError as exc:  # pragma: no cover - 방어용
                    return False, str(exc)
                if not can_try_android(spec):
                    return False, f"'{spec.label}' 은(는) APK 를 만드는 프로젝트가 아닙니다."
                ok, message = self._run_saved_project(entry, mode="export", quiet=True)
                if ok:
                    telegram = "텔레그램으로도 보냅니다" if self.export_telegram_enabled() else "텔레그램은 꺼져 있습니다"
                    message = f"📦 APK 파일 만들기를 시작했습니다 — {telegram}. 진행 상황은 아래 로그에 보입니다."
                return ok, message
            return self._run_saved_project(entry, mode=action, quiet=True)
        if action == "stop":
            stopped = self._stop(str(project or "") or None)
            if not stopped:
                return False, "지금 멈출 작업이 없습니다. (서버는 [서버 중지]로 끕니다)"
            return True, f"작업 {len(stopped)}개에 중지를 요청했습니다."
        if action in ("watch_on", "watch_off"):
            want = action == "watch_on"
            if bool(self.watch_on) == want:
                return True, "자동 감시는 이미 " + ("켜져" if want else "꺼져") + " 있습니다."
            self._toggle_watch()
            return True, "자동 감시를 켰습니다." if want else "자동 감시를 껐습니다."
        if action == "update":
            if self._updating:
                return False, "이미 런처 업데이트를 확인하는 중입니다."
            self._remote_update = True
            self._self_update()
            return True, (
                "런처 업데이트를 확인합니다. 새 버전이면 확인 창 없이 바로 설치하고, "
                "설치가 끝나면 2초 뒤 저절로 새 버전으로 다시 시작합니다 — 잠시 뒤 폰 화면을 새로고침하고 같은 PIN 으로 연결해 주세요."
            )
        if action == "restart":
            # v1.6.10 — 폰에서 업데이트를 끝냈을 때 PC 앞에 가지 않고 새 버전으로 다시 뜨게 한다.
            # 응답이 폰에 닿은 뒤(0.8초) 다시 시작해야 브라우저가 '연결 끊김'을 잡지 않는다.
            self._append("🔁 폰에서 요청한 런처 다시 시작 — 새 버전으로 뜨면 폰 화면을 새로고칠해 주세요.", "ok")
            self.root.after(800, lambda: self._restart_launcher(Path(__file__).resolve().parent, quiet=True))
            return True, "런처를 다시 시작합니다. 5~10초 뒤 폰 화면을 새로고침하고 같은 PIN 으로 다시 연결해 주세요."
        if action == "stop_server":
            record = self.servers.get(str(target or project or ""))
            if record is None or not record.running:
                return False, "그 서버는 이미 꺼져 있습니다."
            reused = record.external
            self._stop_server(record)
            if reused:
                return True, f"목록에서만 뺐습니다: {record.label} (이 실행기가 켠 서버가 아니라 그대로 둡니다)"
            return True, f"서버를 멈췄습니다: {record.label}"
        if action == "office_check":
            if not self.office.snapshot().get("url_set"):
                return False, "사무실 서버 주소를 PC 실행기에서 먼저 저장해 주세요."
            self.office.poll_now()
            return True, "사무실 서버 상태를 확인합니다. 잠시 뒤 카드에 반영됩니다."
        if action == "office_update":
            settings = self.office.settings()
            if not settings["url"] and not self.office.heartbeat_tunnel_url():
                return False, "사무실 서버 주소를 PC 실행기에서 먼저 저장해 주세요."
            if not settings["api_key"]:
                return False, "PC 실행기에 사무실 API 키를 먼저 저장해 주세요."
            if self._office_update_busy:
                return False, "이미 사무실 업데이트를 지시하는 중입니다."
            self._office_update_busy = True
            self.status_var.set("⏳ 사무실 서버에 업데이트 확인을 지시하는 중…")

            def worker() -> None:
                ok, message = self.office.request_update()
                self.queue.put(("office_update_result", (ok, message)))

            threading.Thread(target=worker, name="pickle-office-update", daemon=True).start()
            return True, "사무실 서버에 업데이트 확인을 지시했습니다. 잠시 뒤 상태 카드에 반영됩니다."
        return False, "알 수 없는 동작입니다."

    def _refresh_servers(self) -> None:
        """실행 중인 서버 목록을 다시 그린다 (프로젝트마다 한 줄, 각각 열기/중지)."""
        if not hasattr(self, "servers_inner"):  # pragma: no cover - 화면을 만들기 전
            return
        for child in list(self.servers_inner.winfo_children()):
            child.destroy()
        self._server_rows = {}
        running = self.servers.snapshot()
        if not running:
            self.servers_hint_var.set(
                "실행 중인 서버가 없습니다.\n[🌐 PC 웹으로 바로 실행]·[🖥️ PC 서버 켜기]를 누른 프로젝트가 여기에 하나씩 쌓입니다."
            )
            self.servers_stop_all_button.configure(state="disabled")
            return
        self.servers_hint_var.set(f"{len(running)}개 실행 중 · 다른 프로젝트를 더 실행해도 됩니다")
        self.servers_stop_all_button.configure(state="normal")
        for record in running:
            self._add_server_row(record)

    def _add_server_row(self, record: ServerProcess) -> None:
        card = tk.Frame(self.servers_inner, bg=self._panel_bg(), pady=4)
        card.pack(fill="x", padx=2)
        card.columnconfigure(0, weight=1)

        tk.Label(
            card,
            text=record.label + ("  (재사용)" if record.external else ""),
            bg=self._panel_bg(),
            font=(self.family, 10, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        tk.Label(
            card,
            text=(f"포트 {record.port}" if record.port else "포트 ?") + f" · {record.uptime_text()}",
            bg=self._panel_bg(),
            fg="#2f7d4f",
            font=(self.family, 8),
            anchor="e",
        ).grid(row=0, column=1, sticky="e")
        tk.Label(
            card,
            text=record.display_url,
            bg=self._panel_bg(),
            fg="#5b6472",
            font=(self.family, 8),
            anchor="w",
            justify="left",
            wraplength=RIGHT_INNER_WRAP,
        ).grid(row=1, column=0, columnspan=2, sticky="w")

        # 폰 접속 주소를 카드에 그대로 보여 준다 (v1.6.5) — 복사·QR 버튼도 같이
        phone = self._phone_url_for_port(record.port)
        phone_label = tk.Label(
            card,
            text=("📱 " + phone) if phone else "📱 폰 주소를 찾는 중 — [🔄 주소 새로고침]",
            bg=self._panel_bg(),
            fg="#1f3a5f" if phone else "#8a6a2f",
            font=(self._mono_family(), 8, "bold"),
            anchor="w",
            justify="left",
            wraplength=RIGHT_INNER_WRAP,
        )
        phone_label.grid(row=2, column=0, columnspan=2, sticky="w")

        buttons = tk.Frame(card, bg=self._panel_bg())
        buttons.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(3, 0))
        buttons.columnconfigure(0, weight=1, uniform="server-btn")
        buttons.columnconfigure(1, weight=1, uniform="server-btn")
        open_button = ttk.Button(
            buttons, text="🌐 열기", style="Small.TButton", command=lambda r=record: self._open_server(r)
        )
        open_button.grid(row=0, column=0, sticky="ew")
        stop_button = ttk.Button(
            buttons, text="■ 중지", style="Small.TButton", command=lambda r=record: self._stop_server(r)
        )
        stop_button.grid(row=0, column=1, sticky="ew", padx=(4, 0))
        phone_copy = ttk.Button(
            buttons,
            text="📋 폰 주소",
            style="Small.TButton",
            command=lambda r=record: self._copy_server_phone_url(r),
        )
        phone_copy.grid(row=1, column=0, sticky="ew", pady=(4, 0))
        qr_button = ttk.Button(
            buttons, text="▣ QR 보기", style="Small.TButton", command=lambda r=record: self._show_server_qr(r)
        )
        qr_button.grid(row=1, column=1, sticky="ew", padx=(4, 0), pady=(4, 0))
        self._server_rows[record.key] = {
            "open": open_button,
            "stop": stop_button,
            "phone": phone_copy,
            "qr": qr_button,
            "phone_label": phone_label,
            "record": record,
        }
        ttk.Separator(self.servers_inner, orient="horizontal").pack(fill="x", pady=(2, 0))

    def _open_server(self, record: ServerProcess) -> None:
        url = self.servers.url_of(record.key) or record.display_url
        if not url:
            messagebox.showinfo(APP_NAME, "이 서버의 주소를 아직 알 수 없습니다. 로그를 확인해 주세요.", parent=self.root)
            return
        open_target(url)
        self._append(f"🌐 브라우저를 열었습니다: {record.label} — {url}", "ok")

    def _stop_server(self, record: ServerProcess) -> None:
        self.servers.stop(record.key)
        if record.external:
            # 이 실행기가 켜지 않은 서버 — 목록에서만 뺀다 (프로세스는 그대로) (v1.6.7)
            self._append(
                f"■ 목록에서 뺐습니다: {record.label}"
                + (f" (포트 {record.port})" if record.port else "")
                + " — 이 실행기가 켠 서버가 아니라 그대로 둡니다.",
                "warn",
            )
        else:
            self._append(
                f"■ 서버를 멈췄습니다: {record.label}" + (f" (포트 {record.port})" if record.port else ""), "warn"
            )
        self._refresh_servers()
        self._refresh_busy_state()

    def _stop_all_servers(self) -> None:
        running = self.servers.snapshot()
        if not running:
            return
        if len(running) > 1 and not messagebox.askyesno(
            APP_NAME,
            f"실행 중인 서버 {len(running)}개를 모두 멈출까요?\n\n" + "\n".join(f"· {r.label} (포트 {r.port})" for r in running),
            parent=self.root,
        ):
            return
        self.servers.stop_all()
        self.tunnels.stop_all()
        self._append(
            f"■ 서버 {len(running)}개를 목록에서 정리했습니다"
            + (" (이미 돌고 있던 서버는 그대로 둡니다)" if any(record.external for record in running) else "."),
            "warn",
        )
        self._refresh_servers()
        self._refresh_busy_state()

    # ── 내 프로젝트 목록 ──
    def _panel_bg(self) -> str:
        try:
            return str(self.root.cget("background"))
        except Exception:  # pragma: no cover - 방어용
            return "#f2f2f2"

    def _build_projects_panel(self, parent) -> None:
        panel = ttk.Frame(parent)
        panel.grid(row=0, column=0, sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)

        self.projects_hint_var = tk.StringVar(value="")
        ttk.Label(panel, textvariable=self.projects_hint_var, style="Sub.TLabel", wraplength=RIGHT_INNER_WRAP).grid(
            row=0, column=0, sticky="w", pady=(0, 6)
        )

        holder = tk.Frame(panel, bg=self._panel_bg(), highlightthickness=0)
        holder.grid(row=1, column=0, sticky="nsew")
        holder.columnconfigure(0, weight=1)
        holder.rowconfigure(0, weight=1)
        self.projects_canvas, self.projects_inner, self._projects_window = self._make_scroll_area(holder)
        self._refresh_projects()

    def _refresh_projects(self) -> None:
        """저장된 프로젝트 목록으로 패널을 다시 그린다."""
        for child in self.projects_inner.winfo_children():
            child.destroy()
        self._project_buttons = []
        self._project_rows = {}
        projects = load_projects(self.config)
        if not projects:
            self.projects_hint_var.set("아직 기록이 없습니다. 위에서 한 번 실행하면 여기에 남고, 다음부터는 [🔄 업데이트] 한 번으로 갱신됩니다.")
            self._refresh_busy_state()
            return
        self.projects_hint_var.set(
            f"{len(projects)}개 · 폴더를 다시 고를 필요 없이 [🔄 업데이트]를 누르면 됩니다."
        )
        for entry in projects:
            self._add_project_row(entry)
        self._refresh_busy_state()

    def _add_project_row(self, entry: dict[str, str]) -> None:
        card = tk.Frame(self.projects_inner, bg=self._panel_bg(), pady=6)
        card.pack(fill="x", padx=2)
        card.columnconfigure(0, weight=1)

        tk.Label(
            card,
            text=entry.get("name") or entry.get("slug") or "",
            bg=self._panel_bg(),
            font=(self.family, 10, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        tk.Label(
            card,
            text=PROJECT_MODE_LABELS.get(entry.get("mode", ""), entry.get("mode", "")),
            bg=self._panel_bg(),
            font=(self.family, 9),
            anchor="e",
        ).grid(row=0, column=1, sticky="e")
        tk.Label(
            card,
            text=entry.get("target_dir") or "",
            bg=self._panel_bg(),
            fg="#5b6472",
            font=(self.family, 8),
            anchor="w",
            justify="left",
            wraplength=RIGHT_INNER_WRAP,
        ).grid(row=1, column=0, columnspan=2, sticky="w")
        tk.Label(
            card,
            text="마지막: " + (entry.get("last_updated_at") or "기록 없음"),
            bg=self._panel_bg(),
            fg="#5b6472",
            font=(self.family, 8),
            anchor="w",
        ).grid(row=2, column=0, columnspan=2, sticky="w")

        key = self._entry_key(entry)
        status_row = tk.Frame(card, bg=self._panel_bg())
        status_row.grid(row=3, column=0, columnspan=2, sticky="ew")
        status_row.columnconfigure(0, weight=1)
        status = tk.Label(
            status_row,
            text="",
            bg=self._panel_bg(),
            fg="#2f6f4f",
            font=(self.family, 8),
            anchor="w",
            justify="left",
            wraplength=RIGHT_INNER_WRAP - 70,
        )
        status.grid(row=0, column=0, sticky="w")
        # [■ 중지]는 상태줄 오른쪽 끝 — 버튼줄에서 빼 두어 4개 버튼이 폭 안에 들어온다 (v1.6.2)
        stop_button = ttk.Button(
            status_row, text="■ 중지", style="Card.TButton", command=lambda k=key: self._stop_project(k), state="disabled"
        )
        stop_button.grid(row=0, column=1, sticky="e")

        # 버튼 4개: 업데이트·실행·열기는 남는 폭을 똑같이 나눠 쓰고,
        # ✕ 는 글자 3개 폭으로 고정해 어떤 창 폭에서도 오른쪽으로 밀려 잘리지 않는다.
        buttons = tk.Frame(card, bg=self._panel_bg())
        buttons.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        for column in (0, 1, 2):
            buttons.columnconfigure(column, weight=1, uniform="card-action")
        buttons.columnconfigure(3, weight=0)
        row_buttons: list["ttk.Button"] = []
        update_button = ttk.Button(
            buttons, text=CARD_BUTTON_TEXTS[0], style="Card.TButton", command=lambda e=entry: self._run_saved_project(e)
        )
        update_button.grid(row=0, column=0, sticky="ew")
        row_buttons.append(update_button)
        self._project_buttons.append(update_button)
        run_button = ttk.Button(
            buttons, text=CARD_BUTTON_TEXTS[1], style="Card.TButton", command=lambda e=entry: self._run_saved_project(e, mode="web")
        )
        run_button.grid(row=0, column=1, sticky="ew", padx=(4, 0))
        row_buttons.append(run_button)
        open_button = ttk.Button(
            buttons, text=CARD_BUTTON_TEXTS[2], style="Card.TButton", command=lambda e=entry: self._open_saved_folder(e)
        )
        open_button.grid(row=0, column=2, sticky="ew", padx=(4, 0))
        row_buttons.append(open_button)
        forget_button = ttk.Button(
            buttons,
            text=CARD_BUTTON_TEXTS[3],
            style="Card.TButton",
            width=CARD_DELETE_BUTTON_WIDTH,
            command=lambda e=entry: self._forget_project(e),
        )
        forget_button.grid(row=0, column=3, sticky="e", padx=(4, 0))
        row_buttons.append(forget_button)
        self._project_rows[key] = {
            "buttons": row_buttons,
            "status": status,
            "stop": stop_button,
            "entry": entry,
        }
        ttk.Separator(self.projects_inner, orient="horizontal").pack(fill="x", pady=(2, 0))

    # ── 상태 복원/저장 ──
    def _restore_state(self) -> None:
        labels = repo_labels()
        saved_label = str(self.config.get("repo_label") or labels[0])
        if saved_label not in labels:
            saved_label = labels[0]
        self.repo_var.set(saved_label)
        self.custom_var.set(str(self.config.get("custom_url") or ""))
        self.workdir_var.set(str(self.config.get("work_dir") or DEFAULT_CONFIG["work_dir"]))
        screen_w, screen_h = self._screen_size()
        geometry = fit_window_geometry(self.config.get("window_geometry") or "", screen_w, screen_h)
        if geometry:
            # 예전 버전이 저장한 큰 창(1240x820 등)도 화면 안으로 줄여서 연다.
            self.root.geometry(geometry)
        else:
            width, height = fit_window_size(WINDOW_DEFAULT_WIDTH, WINDOW_DEFAULT_HEIGHT, screen_w, screen_h)
            self.root.geometry(f"{width}x{height}")
        self._on_repo_change()
        self._update_preview()
        self._append(f"설정 파일: {self.config_path}", "info")
        self._append("준비됐습니다. 프로젝트와 작업 폴더를 확인한 뒤 위 버튼을 눌러 주세요.", "info")
        self._append(f"자동 감시 기록: {auto_watch_log_path(self.config_path)}", "info")
        if bool(self.config.get("watch_enabled")):
            # 지난번에 켜 두었으면 화면이 뜬 뒤 자동 감시를 이어서 시작한다.
            self.root.after(1500, self._resume_watch)

    def _save_state(self) -> None:
        self.config["repo_label"] = self.repo_var.get()
        self.config["custom_url"] = self.custom_var.get().strip()
        self.config["work_dir"] = self.workdir_var.get().strip()
        self.config["watch_enabled"] = bool(self.watch_on)
        self.config["watch_interval_min"] = self._watch_minutes()
        self.config["watch_scope"] = self._watch_scope()
        self.config["mobile_enabled"] = self.mobile_enabled()
        self.config["mobile_port"] = self.mobile_port
        self.config["mobile_pin"] = self.pin_store.pin
        selected = self.device_var.get()
        self.config["last_device"] = self._device_map.get(selected, "")
        try:
            self.config["window_geometry"] = self.root.geometry()
        except Exception:
            pass
        try:
            save_config(self.config, self.config_path)
        except OSError as exc:
            self._append(f"⚠ 설정을 저장하지 못했습니다: {exc}", "warn")

    def _on_repo_change(self) -> None:
        is_custom = self.repo_var.get() == CUSTOM_REPO_LABEL
        self.custom_entry.configure(state="normal" if is_custom else "disabled")
        self.custom_hint.configure(foreground="#5b6472" if is_custom else "#b9bfc8")
        spec = repo_by_label(self.repo_var.get())
        if is_custom:
            self.repo_note.configure(text="다른 저장소도 안에 Flutter 앱(mobile_app 등)이 있으면 [🔌 USB 폰 설치]까지 됩니다.")
        elif spec is not None:
            self.repo_note.configure(text=spec.note)
        self._refresh_action_buttons()
        self._update_preview()

    def _refresh_action_buttons(self) -> None:
        """프로젝트 종류에 따라 [🌐 PC 웹] ↔ [🖥️ PC 서버 켜기] 글자를 바꾼다 (v1.6.4)."""
        buttons = getattr(self, "_action_buttons", [])
        try:
            spec = self._current_spec()
        except LauncherError:
            return
        if len(buttons) > 1:
            labels = list(ACTION_BUTTON_LABELS[:4])
            labels[1] = spec.server_button_text
            for button, label in zip(buttons, labels):
                try:
                    button.configure(text=label)
                except Exception:  # pragma: no cover - 스텁
                    pass
        self._refresh_export_hint(spec)

    def _refresh_export_hint(self, spec: Optional[RepoSpec] = None) -> None:
        """공유용 APK 줄의 안내 글자 (내보낼 폴더 · 텔레그램 상태)."""
        variable = getattr(self, "export_hint_var", None)
        if variable is None:  # pragma: no cover - 화면을 만들기 전
            return
        if spec is None:
            try:
                spec = self._current_spec()
            except LauncherError:
                spec = None
        if spec is not None and not can_try_android(spec):
            variable.set("이 프로젝트는 APK 없음 · Flutter 앱에서만")
            return
        folder = export_dir_from(self.config.get("apk_export_dir"))
        telegram = "텔레그램 켜짐" if self.export_telegram_enabled() else "텔레그램 꺼짐"
        variable.set(f"USB 없이 APK → {folder} · 앱당 최신 1개만 · {telegram}")

    def _current_spec(self) -> RepoSpec:
        spec = repo_by_label(self.repo_var.get())
        if spec is not None:
            return spec
        slug, _ = normalize_repo(self.custom_var.get())
        return custom_spec(slug)

    def _update_preview(self) -> None:
        try:
            spec = self._current_spec()
        except LauncherError:
            self.path_preview.configure(text="")
            return
        work = self.workdir_var.get().strip()
        if not work:
            self.path_preview.configure(text="")
            return
        self.path_preview.configure(text=f"→ 받을 위치: {repo_dir(expand_path(work), spec.slug)}")

    def _choose_folder(self) -> None:
        initial = self.workdir_var.get().strip() or str(Path.home())
        chosen = filedialog.askdirectory(title="작업 폴더 선택", initialdir=initial, mustexist=False)
        if chosen:
            self.workdir_var.set(chosen)

    # ── 프로젝트 열쇠·상태 ──
    def _current_work_dir(self) -> str:
        return self.workdir_var.get().strip()

    def _current_key(self) -> str:
        try:
            spec = self._current_spec()
        except LauncherError:
            return ""
        return project_key(spec, self._current_work_dir())

    def _entry_key(self, entry: Mapping[str, str]) -> str:
        slug = str(entry.get("slug") or "")
        spec = spec_for_slug(slug)
        return project_key(spec, str(entry.get("target_dir") or ""))

    def _entry_for_key(self, key: str) -> Optional[dict[str, str]]:
        for entry in load_projects(self.config):
            if self._entry_key(entry) == key:
                return entry
        return None

    def _server_log_dir(self) -> Path:
        return self.config_path.parent / "logs" / "servers"

    def _project_status_text(self, key: str) -> str:
        """프로젝트 한 줄에 보여 줄 상태 (작업 중·서버 실행 중)."""
        job = self.jobs.get(key)
        if job is not None and job.alive:
            return f"⏳ 작업 중 · {job.title} ({job.elapsed_text})"
        server = self.servers.get(key)
        if server is not None and server.running:
            return f"🟢 서버 실행 중 · 포트 {server.port}"
        return ""

    def _refresh_busy_state(self) -> None:
        """프로젝트별 버튼 상태를 맞춘다.

        다른 프로젝트가 작업 중이어도 이 프로젝트의 버튼은 그대로 누를 수 있다 (v1.4.0).
        """
        self.jobs.prune()
        busy_any = self.jobs.count() > 0
        current_key = self._current_key()
        current_busy = bool(current_key) and self.jobs.is_busy(current_key)
        for button in self._action_buttons:
            button.configure(state="disabled" if current_busy else "normal")
        for key, row in list(self._project_rows.items()):
            busy = self.jobs.is_busy(key)
            serving = self.servers.is_running(key)
            for button in row.get("buttons", []):  # type: ignore[union-attr]
                button.configure(state="disabled" if busy else "normal")
            status = row.get("status")
            if status is not None:
                status.configure(text=self._project_status_text(key))  # type: ignore[union-attr]
            stop = row.get("stop")
            if stop is not None:
                stop.configure(state="normal" if (busy or serving) else "disabled")  # type: ignore[union-attr]
        if hasattr(self, "update_button"):
            self.update_button.configure(state="disabled" if self._updating else "normal")
        if hasattr(self, "stop_button"):
            self.stop_button.configure(state="normal" if busy_any else "disabled")
        if hasattr(self, "progress"):
            if busy_any:
                self.progress.start(12)
            else:
                self.progress.stop()
                self.progress.configure(value=0)
        if busy_any and hasattr(self, "status_var"):
            self.status_var.set(self.jobs.summary())

    # ── 버튼 동작 ──
    def _start(self, action: str) -> None:
        try:
            spec = self._current_spec()
        except LauncherError as exc:
            messagebox.showwarning(APP_NAME, str(exc), parent=self.root)
            return

        if action == "android" and not can_try_android(spec):
            messagebox.showinfo(
                APP_NAME,
                f"'{spec.label}' 은(는) 안드로이드 앱(APK)이 아니라 웹앱입니다.\n[PC 웹으로 바로 실행]을 사용해 주세요.",
                parent=self.root,
            )
            return
        if action == "export" and not can_try_android(spec):
            messagebox.showinfo(
                APP_NAME,
                f"'{spec.label}' 은(는) 안드로이드 APK 를 만드는 프로젝트가 아닙니다.\n"
                "Flutter 앱(인사이트 나우 앱 · AI 소설 스튜디오)에서만 [📦 APK 파일 만들기]를 쓸 수 있습니다.",
                parent=self.root,
            )
            return
        if action == "web" and not spec.supports_web and not spec.supports_backend:
            if spec.kind == "custom":
                messagebox.showinfo(
                    APP_NAME,
                    "직접 입력한 저장소는 [🔌 USB 폰 설치]와 [최신 코드만 받기]를 지원합니다.\n"
                    "(안에 Flutter 앱이 있으면 폰 설치까지, backend/main.py 같은 서버가 있으면 PC 서버 켜기까지 됩니다)",
                    parent=self.root,
                )
            else:
                messagebox.showinfo(
                    APP_NAME,
                    f"'{spec.label}' 은(는) web/ 폴더도, 로컬 백엔드 서버도 없어 PC 에서 실행할 수 없습니다.\n"
                    "[🔌 USB 폰 설치]를 사용해 주세요.",
                    parent=self.root,
                )
            return

        raw_work = self.workdir_var.get().strip()
        if action == "check":
            work_dir = expand_path(raw_work) if raw_work else Path(__file__).resolve().parent
        else:
            if not raw_work:
                messagebox.showwarning(APP_NAME, "작업 폴더를 지정해 주세요.\n예) C:\\dev", parent=self.root)
                return
            work_dir = expand_path(raw_work)

        # 같은 프로젝트(폴더)만 잠근다 — 다른 프로젝트는 지금도 실행할 수 있다.
        key = project_key(spec, work_dir)
        allowed, why = self.jobs.can_start(key)
        if not allowed:
            messagebox.showinfo(APP_NAME, why, parent=self.root)
            return

        device = self._device_map.get(self.device_var.get(), "")
        if action == "android" and not device:
            if not messagebox.askyesno(
                APP_NAME,
                "연결된 기기가 선택되지 않았습니다.\nAPK를 만드는 것까지만 진행할까요?",
                parent=self.root,
            ):
                return

        try:
            work_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror(APP_NAME, f"작업 폴더를 사용할 수 없습니다:\n{work_dir}\n\n{exc}", parent=self.root)
            return

        try:
            if action == "export":
                steps = build_export_steps(
                    spec,
                    work_dir,
                    export_dir=str(self.config.get("apk_export_dir") or ""),
                    telegram=self.export_telegram_enabled(),
                )
            else:
                steps = build_steps(action, spec, work_dir, device=device, expose=self.mobile_enabled())
        except LauncherError as exc:
            messagebox.showwarning(APP_NAME, str(exc), parent=self.root)
            return

        title = f"{action_title(action, spec)} · {spec.slug}"
        extra = [f"작업 폴더: {work_dir}"]
        if action == "android" and device:
            extra.append(f"설치 대상 기기: {device}")
        if action == "export":
            extra.append(f"내보낼 폴더: {export_dir_from(self.config.get('apk_export_dir'))}")
            extra.append(
                "텔레그램 전송: " + ("켜짐" if self.export_telegram_enabled() else "꺼짐 (설정에서 켤 수 있습니다)")
            )
        self._launch_steps(
            steps,
            work_dir,
            title,
            extra=extra,
            spec=spec,
            mode=recorded_mode(action, spec),
            record=action not in ("check", "export"),
            key=key,
        )

    def _launch_steps(
        self,
        steps: Sequence[Step],
        work_dir: Path | str,
        title: str,
        *,
        extra: Sequence[str] = (),
        spec: Optional[RepoSpec] = None,
        mode: str = "",
        record: bool = False,
        key: str = "",
        quiet: bool = False,
    ) -> None:
        """작업 목록을 실행기에 넘긴다 (직접 고른 작업·목록의 1클릭 업데이트 공통).

        record=True 이면 이 프로젝트를 [내 프로젝트] 목록에 남긴다.
        작업은 프로젝트별로 따로 돈다 — 다른 프로젝트의 작업을 막지 않는다.
        quiet=True 는 폰(모바일 리모콘)·자동 감시에서 온 실행 — PC 화면에 모달 창을
        띄우지 않는다 (v1.6.16). 이 작업의 결과도 `_finish` 에서 팝업 없이 기록만 된다.
        """
        label = spec.label if spec is not None else (title or "작업")
        key = key or project_key(spec, work_dir)
        allowed, why = self.jobs.can_start(key)
        if not allowed:
            if quiet:
                self._append(f"⚠ {why}", "warn")
            else:
                messagebox.showinfo(APP_NAME, why, parent=self.root)
            return
        self._active_key = spec.key if spec is not None else ""
        if record and spec is not None:
            record_project(self.config, name=spec.label, slug=spec.slug, target_dir=str(work_dir), mode=mode)
            self._pending_runs[key] = {
                "name": spec.label,
                "slug": spec.slug,
                "target_dir": str(work_dir),
                "mode": mode,
            }
        else:
            self._pending_runs.pop(key, None)
        self._save_state()
        self._append("", "plain")
        self._append(f"══════ {time.strftime('%H:%M:%S')}  [{label}] {title} ══════", "step")
        for line in extra:
            self._append(line, "info")
        if record:
            self._refresh_projects()

        runner = TaskRunner(
            steps,
            work_dir,
            self._emitter(key),
            servers=self.servers,
            job_key=key,
            job_label=label,
            log_dir=self._server_log_dir(),
            telegram=self._telegram_send,
            firewall=self._firewall_for_server,
            tunnel_settings=self._tunnel_settings,
        )
        self.jobs.start(key, label, title, runner, mode=mode, remote=quiet)
        # 결과 콜백(_finish)이 작업 객체를 이미 잃어버려도 출처를 알 수 있게 따로 적어 둔다
        self._remote_jobs[key] = bool(quiet)
        self._last_runner = runner
        self._refresh_busy_state()
        self.status_var.set(f"⏳ [{label}] {title} 시작…")
        runner.start()

    def _emitter(self, key: str) -> Callable[[Event], None]:
        """실행기 이벤트에 어느 프로젝트(열쇠)의 것인지 붙여서 큐에 넣는다."""

        def emit(event: Event) -> None:
            kind, payload = event
            self.queue.put((kind, payload, key))

        return emit

    def _stop(self, key: Optional[str] = None) -> list[str]:
        """한 프로젝트(또는 모든)의 진행 중 작업을 멈춘다. 실행 중인 서버는 건드리지 않는다."""
        stopped = self.jobs.request_stop(key)
        if not stopped:
            return []
        if key is None and len(stopped) > 1:
            self._append(f"■ 중지 요청 — 진행 중인 작업 {len(stopped)}개를 정리합니다.", "warn")
        else:
            self._append("■ 중지 요청 — 실행 중인 명령을 정리합니다.", "warn")
        self.status_var.set("중지하는 중…")
        self.stop_button.configure(state="disabled")
        return stopped

    def _clear_log(self) -> None:
        """지금 보고 있는 로그 탭만 지운다 (다른 서버 로그는 그대로)."""
        key = self.log_tab if self.log_tabs.get(self.log_tab) is not None else LOG_TAB_JOB
        self.log_tabs.clear(key)
        self._tab_seq[key] = 0
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def _open_admin(self) -> None:
        try:
            spec = self._current_spec()
        except LauncherError as exc:
            messagebox.showwarning(APP_NAME, str(exc), parent=self.root)
            return
        if not spec.admin_url:
            messagebox.showinfo(APP_NAME, "이 프로젝트에는 열 수 있는 관리자 페이지가 없습니다.", parent=self.root)
            return
        open_target(spec.admin_url)
        self._append(f"🌐 관리자 페이지를 열었습니다: {spec.admin_url}", "ok")

    def _open_web_page(self) -> None:
        """이 프로젝트의 실행 중 서버 주소(없으면 마지막으로 본 주소·기본 주소)를 브라우저로 연다."""
        try:
            spec = self._current_spec()
        except LauncherError as exc:
            messagebox.showwarning(APP_NAME, str(exc), parent=self.root)
            return
        key = project_key(spec, self._current_work_dir())
        url = self.servers.url_of(key) or self._web_urls.get(key, "")
        if not url and self.last_web_url_key == spec.key:
            url = self.last_web_url
        url = url or spec.server_url
        if not url:
            messagebox.showinfo(
                APP_NAME,
                "이 프로젝트에는 PC 웹 주소가 없습니다.\n[PC 웹으로 바로 실행]을 먼저 사용해 주세요.",
                parent=self.root,
            )
            return
        open_target(url)
        self._append(f"🌐 브라우저를 열었습니다: {url}", "ok")

    def _open_project_folder(self) -> None:
        try:
            spec = self._current_spec()
        except LauncherError as exc:
            messagebox.showwarning(APP_NAME, str(exc), parent=self.root)
            return
        work = self.workdir_var.get().strip()
        if not work:
            messagebox.showwarning(APP_NAME, "작업 폴더를 먼저 지정해 주세요.", parent=self.root)
            return
        target = repo_dir(expand_path(work), spec.slug)
        if not target.exists():
            messagebox.showinfo(
                APP_NAME,
                f"아직 받지 않은 프로젝트입니다:\n{target}\n\n[최신 코드만 받기]를 먼저 실행해 주세요.",
                parent=self.root,
            )
            return
        open_target(str(target))

    # ── 자동 감시 ──
    def _watch_minutes(self) -> int:
        return normalize_interval(self.watch_interval_var.get())

    def _watch_scope(self) -> str:
        label = self.watch_scope_var.get()
        for key, text in WATCH_SCOPE_LABELS.items():
            if text == label:
                return key
        return WATCH_SCOPE_CURRENT

    def _watch_targets(self) -> list[WatchTarget]:
        raw = self.workdir_var.get().strip()
        if not raw:
            return []
        try:
            spec = self._current_spec()
        except LauncherError:
            return []
        return watch_targets(self._watch_scope(), spec, expand_path(raw))

    def _ensure_watcher(self) -> AutoWatcher:
        if self.watcher is None:
            self.watcher = AutoWatcher(
                self._watch_targets,
                log=AutoWatchLog(auto_watch_log_path(self.config_path)),
                emit=lambda text, tag="plain": self.queue.put(("log", (str(text), str(tag)))),
                interval_minutes=self._watch_minutes(),
                servers=self.servers,  # 자동 감시가 다시 띄운 서버도 [실행 중인 서버]에 모인다
                expose=self.mobile_enabled(),  # 폰에서도 열리도록 0.0.0.0 에 바인딩
            )
        self.watcher.interval_minutes = self._watch_minutes()
        self.watcher.expose = self.mobile_enabled()
        return self.watcher

    def _resume_watch(self) -> None:
        """지난 실행에서 켜 두었던 자동 감시를 이어서 시작한다."""
        if not self.watch_on:
            self._toggle_watch()

    def _toggle_watch(self) -> None:
        self.watch_on = not self.watch_on
        if self.watch_on:
            watcher = self._ensure_watcher()
            watcher.resume()
            self.watch_button.configure(text=WATCH_BUTTON_ON)
            self._append(
                f"▶ 자동 감시를 켰습니다 — {self._watch_minutes()}분마다 GitHub(origin/main)를 확인해 "
                f"새 커밋이 있으면 빌드·배포까지 스스로 진행합니다.",
                "ok",
            )
            self.status_var.set(f"자동 감시 켜짐 · {self._watch_minutes()}분 주기")
            self._schedule_watch()
            self._watch_now()  # 켜자마자 한 번 확인
        else:
            if self.watcher is not None:
                self.watcher.stop()
            self._cancel_watch_timer()
            self.watch_button.configure(text=WATCH_BUTTON_OFF)
            self._append("■ 자동 감시를 껐습니다. (이미 만들어진 빌드와 서버는 그대로 둡니다)", "warn")
            self.status_var.set("자동 감시 꺼짐")
        self._save_state()

    def _on_watch_settings(self) -> None:
        if self.watch_on:
            self._schedule_watch()
        self._append(f"자동 감시 설정: {self._watch_minutes()}분마다 · {WATCH_SCOPE_LABELS[self._watch_scope()]}", "info")
        self._save_state()

    def _schedule_watch(self) -> None:
        self._cancel_watch_timer()
        self._watch_after_id = self.root.after(watch_interval_ms(self._watch_minutes()), self._watch_tick)

    def _cancel_watch_timer(self) -> None:
        if self._watch_after_id is not None:
            try:
                self.root.after_cancel(self._watch_after_id)
            except Exception:
                pass
            self._watch_after_id = None

    def _watch_tick(self) -> None:
        self._watch_after_id = None
        if not self.watch_on:
            return
        self._schedule_watch()
        self._watch_now()

    def _watch_now(self) -> None:
        if self.watcher is not None and self.watcher.is_busy:
            self._append("이미 확인·배포가 진행 중입니다. 끝나면 다음 주기에 다시 확인합니다.", "warn")
            return
        watcher = self._ensure_watcher()
        threading.Thread(target=self._run_watch_cycle, args=(watcher,), daemon=True).start()

    def _run_watch_cycle(self, watcher: AutoWatcher) -> None:
        try:
            result = watcher.tick()
        except Exception as exc:  # pragma: no cover - 방어용
            self.queue.put(("log", (f"✖ 자동 감시 오류: {exc}", "err")))
            return
        self.queue.put(("watch", result))

    def _apply_watch_result(self, result: "CycleResult") -> None:
        self.watch_last_var.set(
            "마지막 확인: "
            + format_timestamp(result.started)
            + (f" · {len(result.results)}개 프로젝트" if result.results else "")
        )
        self._watch_last_text = format_timestamp(result.started) + (f" · {len(result.results)}개 프로젝트" if result.results else "")
        if result.skipped:
            text = "최근 자동 업데이트: " + result.summary
        elif result.updated:
            latest = result.updated[0]
            text = f"최근 자동 업데이트: {latest.label} — {latest.message}"
            if len(result.updated) > 1:
                text += f" 외 {len(result.updated) - 1}개"
        elif result.failed:
            text = "최근 자동 업데이트: 실패 — " + result.failed[0].message
        elif result.results:
            text = "최근 자동 업데이트: " + result.results[0].message
        else:
            text = "최근 자동 업데이트: 변경 없음"
        self.watch_result_var.set(text)
        self._watch_result_text = text.replace("최근 자동 업데이트: ", "")
        if self.watch_on and not result.skipped:
            self.status_var.set("자동 감시 켜짐 · " + result.summary)

    def _open_watch_log(self) -> None:
        path = auto_watch_log_path(self.config_path)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch(exist_ok=True)
        except OSError:
            pass
        open_target(str(path))
        self._append(f"자동 감시 기록: {path}", "info")

    # ── 기기 새로고침 ──
    def refresh_devices(self) -> None:
        self.device_state.configure(text="기기 확인 중…")
        previous = self._device_map.get(self.device_var.get(), str(self.config.get("last_device") or ""))

        def worker() -> None:
            devices, error = adb_devices()
            self.queue.put(("devices", (devices, error, previous)))

        threading.Thread(target=worker, daemon=True).start()

    def _apply_devices(self, devices: list[dict[str, str]], error: str, previous: str) -> None:
        self.devices = devices
        self._device_map = {device_display(d): d["serial"] for d in devices}
        self.device_box.configure(values=list(self._device_map.keys()))
        if previous:
            match = next((label for label, serial in self._device_map.items() if serial == previous), "")
            if match:
                self.device_var.set(match)
        if not self.device_var.get() and self._device_map:
            self.device_var.set(next(iter(self._device_map)))

        if error:
            self.device_state.configure(text=error)
            return
        warning = device_warning(devices)
        if warning:
            self.device_state.configure(text=warning)
        else:
            self.device_state.configure(text=f"{len(devices)}대 연결됨 — 설치 준비 완료")

    # ── 내 프로젝트 목록 동작 (1클릭 업데이트) ──
    def _run_saved_project(self, entry: dict[str, str], mode: Optional[str] = None, quiet: bool = False) -> tuple[bool, str]:
        """저장된 줄 하나를 그 자리에서 갱신·실행한다 (폴더·저장소를 다시 고를 필요 없음).

        quiet=True 는 폰(모바일 리모콘)에서 온 요청 — PC 화면에 팝업을 띄우지 않고
        결과만 돌려준다 (대화상자가 열려 있으면 폰 조작이 멈추기 때문).
        """
        chosen = dict(entry)
        work_dir = Path(str(chosen.get("target_dir") or "")).expanduser()
        slug = str(chosen.get("slug") or "")
        spec = spec_for_slug(slug)
        if mode:
            # 카드·폰 리모콘은 'web' 으로 부르지만, 백엔드 저장소는 'backend' 로 남긴다 (v1.6.7)
            chosen["mode"] = recorded_mode(mode, spec)
        key = project_key(spec, work_dir)
        # 이 프로젝트만 잠근다 — 다른 프로젝트가 돌고 있어도 이 줄은 누를 수 있다.
        allowed, why = self.jobs.can_start(key)
        if not allowed:
            if quiet:
                self._append(f"⚠ {why}", "warn")
            else:
                messagebox.showinfo(APP_NAME, why, parent=self.root)
            return False, why

        device = self._device_map.get(self.device_var.get(), "")
        try:
            steps = project_steps(
                chosen,
                device=device or None,
                expose=self.mobile_enabled(),
                export_dir=str(self.config.get("apk_export_dir") or ""),
                telegram=self.export_telegram_enabled(),
            )
        except LauncherError as exc:
            if quiet:
                self._append(f"⚠ {exc}", "warn")
            else:
                messagebox.showwarning(APP_NAME, str(exc), parent=self.root)
            return False, str(exc)

        extra = [f"저장된 프로젝트 · {slug}", f"작업 폴더: {work_dir}"]
        if str(chosen.get("mode")) == "export":
            extra.append(f"내보낼 폴더: {export_dir_from(self.config.get('apk_export_dir'))}")
            extra.append(
                "텔레그램 전송: " + ("켜짐" if self.export_telegram_enabled() else "꺼짐 (설정에서 켈 수 있습니다)")
            )
        if chosen.get("mode") == "android" and not device:
            steps = project_without_device_steps(steps)
            extra.append("연결된 기기가 없어 APK 만 만듭니다.")
        title = f"{PROJECT_MODE_LABELS.get(str(chosen.get('mode')), chosen.get('mode', ''))} · {slug}"
        self._launch_steps(
            steps,
            work_dir,
            title,
            extra=extra,
            spec=spec,
            mode=str(chosen.get("mode") or "sync"),
            record=True,
            key=key,
            quiet=quiet,
        )
        return True, f"{title} — 시작했습니다."

    def _stop_project(self, key: str) -> None:
        """카드의 [■ 중지] — 진행 중인 작업과 그 프로젝트의 서버를 함께 멈춘다 (v1.6.4).

        백엔드 서버(ai-novel-st)처럼 작업은 끝났는데 서버만 남은 경우에도
        카드에서 바로 끌 수 있게 한다.
        """
        stopped = self._stop(key)
        record = self.servers.get(str(key or ""))
        if record is not None and record.running:
            self._stop_server(record)
            if not stopped:
                self.status_var.set(f"■ 서버를 멈췄습니다: {record.label}")

    def _open_saved_folder(self, entry: dict[str, str]) -> None:
        try:
            spec = spec_for_slug(str(entry.get("slug") or ""))
            folder = project_path(spec, Path(str(entry.get("target_dir") or "")).expanduser())
        except Exception as exc:  # pragma: no cover - 방어용
            messagebox.showwarning(APP_NAME, str(exc), parent=self.root)
            return
        target = folder if folder.exists() else Path(str(entry.get("target_dir") or "")).expanduser()
        if not target.exists():
            messagebox.showwarning(APP_NAME, "폴더가 없습니다:\n" + str(target), parent=self.root)
            return
        open_target(str(target))
        self._append(f"📂 폴더를 열었습니다: {target}", "ok")

    def _forget_project(self, entry: dict[str, str]) -> None:
        name = entry.get("name") or entry.get("slug") or "이 프로젝트"
        if not messagebox.askyesno(APP_NAME, f"'{name}' 을(를) 목록에서 지울까요?\n(PC에 받은 파일은 지우지 않습니다)", parent=self.root):
            return
        remove_project(self.config, entry)
        self._save_state()
        self._refresh_projects()
        self._append(f"• 목록에서 지웠습니다: {name}", "info")

    # ── 실행기 스스로 업데이트 ──
    def _self_update(self) -> None:
        if self._updating:
            return
        self._updating = True
        self.update_button.configure(state="disabled")
        self.status_var.set("⏳ 런처 업데이트를 확인하는 중…")
        self._append("\n▶ 런처 업데이트 확인 — GitHub(main)의 최신 실행기 파일을 봅니다.", "step")
        threading.Thread(target=self._self_update_worker, daemon=True).start()

    def _self_update_worker(self) -> None:
        try:
            result = check_launcher_update()
        except Exception as exc:  # pragma: no cover - 방어용
            self.queue.put(("update", ("error", str(exc))))
            return
        if result.error:
            self.queue.put(("update", ("error", result.error)))
        elif result.available:
            self.queue.put(("update", ("available", result)))
        else:
            self.queue.put(("update", ("current", result)))

    def _apply_update_event(self, kind: str, payload: object) -> None:
        self._updating = False
        remote = bool(self._remote_update)
        self._remote_update = False
        self.update_button.configure(state="normal")
        if kind == "error":
            self.status_var.set("⚠ 런처 업데이트 확인 실패")
            self._append("⚠ 런처 업데이트를 확인하지 못했습니다: " + str(payload), "err")
            if remote:
                return
            messagebox.showwarning(
                APP_NAME,
                "런처 업데이트를 확인하지 못했습니다.\n\n" + str(payload) + "\n\n인터넷 연결과 git 설치를 확인해 주세요.",
                parent=self.root,
            )
            return
        if kind == "current":
            result = payload  # type: LauncherUpdate
            self.status_var.set("✅ " + result.status_text)
            self._append("✅ " + result.status_text, "ok")
            if remote:
                return
            messagebox.showinfo(APP_NAME, result.status_text, parent=self.root)
            return

        result = payload  # type: LauncherUpdate
        self._append(
            f"• 새 버전 v{result.remote} 발견 (지금 v{result.current}) · {result.method} 방식으로 받음",
            "info",
        )
        if remote:
            # 폰에서 누른 업데이트 — 물어보지 않고 그대로 설치한다 (다시 시작은 PC에서).
            self._append("• 폰에서 요청한 업데이트라 확인 창 없이 설치하고, 설치가 끝나면 2초 뒤 새 버전으로 다시 시작합니다.", "info")
            self._install_update(result, ask_restart=False, remote_restart=True, remote=True)
            return
        if not messagebox.askyesno(
            APP_NAME,
            f"새 버전 v{result.remote} 이 있습니다.\n지금 업데이트할까요?\n\n"
            f"현재 v{result.current} · 실행기 파일 {len(result.files)}개를 바꿉니다.",
            parent=self.root,
        ):
            self._updating = False
            self.update_button.configure(state="normal")
            self.status_var.set("런처 업데이트를 미뤘습니다")
            self._append("• 업데이트를 미뤘습니다.", "warn")
            return
        self._install_update(result)

    def _install_update(
        self,
        result: "LauncherUpdate",
        ask_restart: bool = True,
        remote_restart: bool = False,
        remote: bool = False,
    ) -> None:
        base = Path(__file__).resolve().parent
        try:
            installed = install_launcher_update(result.files, target_dir=base)
        except (LauncherError, OSError) as exc:
            self._updating = False
            self.update_button.configure(state="normal")
            self._append("✖ " + str(exc), "err")
            if remote:
                # v1.6.16 — 폰에서 누른 업데이트의 실패도 모달 창을 띄우지 않는다
                self._append("📱 폰에서 요청한 업데이트라 PC 확인 창 없이 기록만 남깁니다.", "info")
                return
            messagebox.showerror(APP_NAME, str(exc), parent=self.root)
            return

        self._updating = False
        self.update_button.configure(state="normal")
        for path in installed.paths:
            self._append("  · 바꿈: " + str(path), "ok")
        if installed.backup_dir:
            self._append("  · 이전 파일 백업: " + str(installed.backup_dir), "info")
        version = installed.version or result.remote
        self.version_var.set(f"v{version}")
        self.status_var.set("✅ 런처 업데이트 완료")
        self._append(f"✅ 런처를 v{version} 로 업데이트했습니다.", "ok")
        if not ask_restart:
            if remote_restart:
                # v1.6.10 — 폰에서 올린 업데이트는 2초 뒤 새 버전으로 **저절로** 다시 시작한다
                # (PC 앞에 가지 않아도 새 화면·새 기능이 바로 뜨게).
                self._append(
                    "  · 폰에서 요청한 업데이트라 2초 뒤 새 버전으로 다시 시작합니다 — 잠시 뒤 폰 화면을 새로고침하고 같은 PIN 으로 다시 연결해 주세요.",
                    "info",
                )
                self.root.after(2000, lambda: self._restart_launcher(base, quiet=True))
                return
            self._append("  · 폰에서 요청한 업데이트 — PC 화면의 [🔄 런처 업데이트]나 실행하기.bat 로 다시 시작하면 새 버전으로 뜨던 리모콘도 새로 열립니다.", "info")
            return
        if messagebox.askyesno(
            APP_NAME,
            f"업데이트 완료 (v{version}).\n지금 실행기를 다시 시작할까요?\n\n(다시 시작하면 새 버전으로 열립니다)",
            parent=self.root,
        ):
            self._restart_launcher(base)

    def _restart_launcher(self, base: Path, quiet: bool = False) -> None:
        try:
            subprocess.Popen(
                relaunch_args(base),
                cwd=str(base),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0,
                close_fds=True,
            )
        except OSError as exc:
            self._append("⚠ 다시 시작하지 못했습니다: " + str(exc), "err")
            if quiet:
                # v1.6.16 — 폰에서 요청한 다시 시작의 실패도 모달 창을 띄우지 않는다
                self._append("📱 폰에서 요청한 다시 시작이라 PC 확인 창 없이 기록만 남깁니다.", "info")
                return
            messagebox.showwarning(
                APP_NAME,
                "다시 시작하지 못했습니다. 실행하기.bat 을 다시 더블클릭해 주세요.\n\n" + str(exc),
                parent=self.root,
            )
            return
        self._append("🔁 새 버전으로 다시 시작합니다.", "ok")
        self._shutdown()

    # ── 긴급 복구 (v1.6.16) — 화면(Tk) 스레드 없이 다시 시작 ──
    def ui_unresponsive(self, limit: float = MOBILE_ACTION_WAIT) -> bool:
        """화면(Tk) 스레드가 `limit` 초 넘게 큐를 돌지 못했는가 (v1.6.16).

        `_drain_queue` 는 정상일 때 80ms 마다 `_ui_beat` 를 새로 잡는다.
        모달 확인 창(중첩 이벤트 루프)이 떠 있거나 화면 스레드가 막혀 있으면
        큐가 중첩으로만 들어와 `_ui_beat` 가 멈추므로, 이 값이 그 상태를 알려 준다.
        """
        try:
            waited = time.monotonic() - float(self._ui_beat)
        except Exception:  # pragma: no cover - 방어용
            return True
        return waited > max(1.0, float(limit))

    def schedule_emergency_restart(self, limit: float = MOBILE_ACTION_WAIT) -> tuple[bool, str]:
        """폰의 [🔁 런처 다시 시작] 이 화면 스레드에 닿지 못했을 때 (v1.6.16).

        HTTP 스레드에서 부른다 — Tk 를 만지지 않고, 폰에 답이 닿을 시간(1.2초)을
        기다렸다가 새 실행기를 띄우고 이 프로세스를 끝낸다.
        """
        if self._emergency_restart_scheduled:
            return True, "이미 강제 다시 시작을 준비하고 있습니다. 5~10초 뒤 폰 화면을 새로고침해 주세요."
        self._emergency_restart_scheduled = True
        timer = threading.Timer(1.2, self.emergency_restart)
        timer.daemon = True
        timer.start()
        return True, (
            "PC 화면이 응답하지 않아 강제로 다시 시작합니다 — 5~10초 뒤 폰 화면을 새로고침하고 "
            "같은 PIN 으로 다시 연결해 주세요."
        )

    def emergency_restart(self, base: Optional[Path | str] = None) -> bool:
        """Tk 화면 스레드 없이 새 실행기를 띄우고 지금 프로세스를 끝낸다 (v1.6.16).

        정상 흐름(폰 요청이 화면에 닿는 경우)에서는 쓰이지 않는다 — 모달 창이나
        멈춘 화면 때문에 폰의 [🔁 런처 다시 시작] 이 실행되지 못한 **긴급** 경우에만
        타이머 스레드에서 부른다. Tk 위젯은 절대 만지지 않는다.
        """
        target = Path(base) if base is not None else Path(__file__).resolve().parent
        args = relaunch_args(target)
        try:
            subprocess.Popen(
                args,
                cwd=str(target),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0,
                close_fds=True,
            )
        except OSError as exc:
            self._emergency_restart_scheduled = False
            self._rescue_log(f"강제 다시 시작 실패: {exc}")
            return False
        self._rescue_log("화면이 응답하지 않아 강제로 다시 시작했습니다 — " + " ".join(args))
        self._rescue_log("서버·터널은 그대로 두었습니다 — 새 실행기가 그대로 다시 찾아 씁니다.")
        # 서버·빌드 프로세스는 이 창과 따로 떠 있으므로 이 프로세스만 끝낸다.
        # (새 실행기는 1~3초 뒤에 시작해 모바일 리모콘 포트를 그대로 다시 잡는다)
        self._exit_process(0)
        return True

    def _exit_process(self, code: int = 0) -> None:  # pragma: no cover - 테스트가 바꿔 끼운다
        """긴급 다시 시작으로 이 프로세스를 끝낸다 (화면 객체는 건드리지 않는다)."""
        os._exit(code)

    def _rescue_log(self, text: str) -> None:
        """화면 없이 일어난 일을 파일에 남긴다 (긴급 다시 시작 기록 · v1.6.16)."""
        try:
            path = Path(self.config_path).parent / "launcher-rescue.log"
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(f"{format_timestamp()} {text}\n")
        except OSError:
            pass

    def _shutdown(self) -> None:
        if self.watcher is not None:
            self._cancel_watch_timer()
            self.watcher.close()
        self.office.stop()
        self._stop_mobile()
        self.servers.stop_all()
        self._save_state()
        self.root.destroy()

    # ── 큐 처리 ──
    def _schedule_poll(self) -> None:
        """다음 큐 조회를 예약한다 (v1.6.16).

        v1.6.15 까지는 재예약이 `_drain_queue` 의 **맨 끝**에 있어서, 처리 중에
        모달 확인 창(messagebox)이 뜨면 그 줄에 닿지 못해 조회가 영원히 멈췄다.
        이제는 처리 **전에** 먼저 예약해 둔다.
        """
        try:
            self._poll_after_id = self.root.after(self.POLL_MS, self._drain_queue)
        except Exception:  # pragma: no cover - 창을 닫는 중 등
            self._poll_after_id = None

    def _drain_queue(self) -> None:
        self._poll_after_id = None
        # 처리보다 먼저 다음 조회를 걸어 둔다 — 어떤 핸들러가 모달 창에 막혀도
        # 타이머는 계속 돌아 창을 닫는 순간 큐가 바로 다시 흐른다.
        self._schedule_poll()
        if self._draining:
            # 모달 창의 중첩 이벤트 루프에서 다시 들어온 경우 — 지금 처리 중인
            # 핸들러를 방해하지 않고 다음 주기로 미룬다 (화면 생존 표시도 멈춘다).
            return
        self._draining = True
        self._ui_beat = time.monotonic()
        try:
            while True:
                item = self.queue.get_nowait()
                kind = str(item[0]) if item else ""
                payload = item[1] if len(item) > 1 else None
                key = str(item[2]) if len(item) > 2 else ""
                if kind == "log":
                    text, tag = payload  # type: ignore[misc]
                    # 여러 프로젝트가 동시에 돌 때만 [프로젝트명] 을 붙인다
                    prefix = self.jobs.prefix_for(key) if key else ""
                    self._append(prefix + str(text), str(tag))
                elif kind == "server_log":
                    # 서버 출력 — 작업 로그와 섞이지 않게 그 서버 전용 탭에만 쌓는다 (v1.6.4)
                    server_key = ""
                    if isinstance(payload, tuple) and len(payload) >= 3:
                        server_key = str(payload[2])
                    self._log_server_line(server_key, payload)
                elif kind == "step":
                    index, total, title = payload  # type: ignore[misc]
                    name = self._job_label(key) or self._active_label()
                    if total:
                        self.status_var.set(f"⏳ {name + ' · ' if name else ''}({index}/{total}) {title}")
                        self._append(f"\n▶ ({index}/{total}) {title}", "step")
                    else:
                        self.status_var.set(f"⏳ {name + ' · ' if name else ''}{title}")
                        self._append(f"▶ {title}", "step")
                elif kind == "web_url":
                    if isinstance(payload, tuple) and len(payload) == 2:
                        url_key, url = str(payload[0]), str(payload[1])
                    else:
                        url_key, url = key, str(payload)
                    if url:
                        if url_key:
                            self._web_urls[url_key] = url
                        self.last_web_url = url
                        entry = self._entry_for_key(url_key)
                        self.last_web_url_key = (
                            str((entry or {}).get("slug") or "").split("/")[-1] or self.last_web_url_key
                        )
                        host = url.split("//", 1)[-1].rstrip("/")
                        self.web_button.configure(text=f"🌐 브라우저 열기 ({host})")
                elif kind == "server":
                    self._remember_server_url(payload)
                    self._refresh_servers()
                    self._refresh_busy_state()
                elif kind == "servers":
                    self._remember_server_url(payload)
                    self._refresh_servers()
                    self._refresh_busy_state()
                elif kind == "devices":
                    devices, error, previous = payload  # type: ignore[misc]
                    self._apply_devices(devices, error, previous)
                elif kind == "watch":
                    self._apply_watch_result(payload)  # type: ignore[arg-type]
                elif kind == "mobile_info":
                    self._apply_mobile_info(payload)
                elif kind == "remote_action":
                    self._handle_remote_request(payload)
                elif kind == "remote_servers":
                    self._refresh_servers()
                elif kind == "office":
                    self._apply_office_snapshot(payload)
                elif kind == "office_update_result":
                    ok, message = payload  # type: ignore[misc]
                    self._office_update_busy = False
                    self._append(("✅ " if ok else "⚠ ") + str(message), "ok" if ok else "warn")
                    self.status_var.set(("✅ " if ok else "⚠ ") + str(message))
                    if ok:
                        self.office.poll_now()
                elif kind == "update":
                    event, data = payload  # type: ignore[misc]
                    self._apply_update_event(str(event), data)
                elif kind == "telegram_saved":
                    # 폰에서 저장한 토큰·chat_id 를 PC 설정에도 반영한다 (v1.6.10)
                    info = payload if isinstance(payload, dict) else {}
                    if info.get("token"):
                        self.config["telegram_bot_token"] = str(info.get("token"))
                    if info.get("chat_id"):
                        self.config["telegram_chat_id"] = str(info.get("chat_id"))
                    self.config["apk_export_telegram"] = True
                    try:
                        save_config(self.config, self.config_path)
                    except OSError as exc:  # pragma: no cover - 디스크 오류
                        self._append(f"⚠ 설정을 저장하지 못했습니다: {exc}", "warn")
                    try:
                        self._refresh_export_hint()
                    except Exception:  # pragma: no cover - 화면을 만들기 전
                        pass
                    if info.get("chat_id"):
                        self._append(f"✈️ 폰에서 텔레그램 설정을 저장했습니다 — chat_id {info.get('chat_id')}", "ok")
                    else:
                        self._append("✈️ 폰에서 텔레그램 봇 토큰을 저장했습니다 — 대화방은 APK 를 보낼 때 다시 찾습니다.", "info")
                elif kind == "tunnel_saved":
                    info = payload if isinstance(payload, dict) else {}
                    self._append(
                        f"🌐 폰에서 외부 터널 토큰을 저장했습니다: {info.get('name') or '?'}"
                        + (f" → {info.get('url')}" if info.get("url") else ""),
                        "ok",
                    )
                elif kind == "apk_exported":
                    # 만든 공유 APK 를 상태에 적어 둔다 — 폰 리모콘의 [⬇️ 내 폰으로 바로 다운받기] 가 이 기록을 쓴다 (v1.6.11)
                    info = payload if isinstance(payload, tuple) else ()
                    path = str(info[0]) if len(info) >= 1 else ""
                    label = str(info[2]) if len(info) >= 3 and info[2] else self._job_label(key)
                    try:
                        record = record_exported_apk(self.config, path, label)
                    except LauncherError as exc:
                        self._append(f"⚠ 공유 APK 기록을 남기지 못했습니다: {exc}", "warn")
                    else:
                        self._save_state()
                        self._append(
                            "📱 폰 리모콘의 [📦 APK 파일 만들기] 카드에서 바로 받을 수 있습니다 — "
                            f"{record['name']} · {apk_size_text(record['size'])}",
                            "info",
                        )
                elif kind == "done":
                    ok, message = payload  # type: ignore[misc]
                    self._finish(bool(ok), str(message), key=key)
        except queue.Empty:
            pass
        finally:
            self._draining = False
        self._sync_log_tabs()

    def _log_server_line(self, server_key: str, payload: object) -> None:
        """서버 한 줄을 그 서버의 로그 탭에만 넣는다 (작업 로그는 깨끗하게 남긴다)."""
        text, tag = ("", "plain")
        if isinstance(payload, tuple) and len(payload) >= 2:
            text, tag = str(payload[0]), str(payload[1])
        if not server_key:
            return
        tab = self.log_tabs.get(server_key)
        if tab is None:
            return
        self.log_tabs.append(server_key, text, tag)
        # 폰 로그 뷰어는 한 칸이라 어느 서버 줄인지는 이름을 붙여 준다
        self.log_buffer.add(f"[{tab.title}] {text}", tag)

    def _handle_remote_request(self, payload: object) -> None:
        """HTTP 스레드가 큐에 넣은 폰 요청을 화면 스레드에서 실행하고 결과를 돌려준다."""
        data = payload if isinstance(payload, dict) else {}
        slot = data.get("slot")
        if isinstance(slot, dict) and slot.get("expired"):
            # 폰에는 이미 '시간 초과'를 알려 주었지만, 누른 사람의 뜻은 살려서 그대로 실행한다.
            self._append(
                f"⌛ {data.get('action') or ''} — 폰은 기다리다 끊었지만 받은 요청이라 그대로 실행합니다.",
                "info",
            )
        try:
            ok, message = self.handle_remote_action(
                str(data.get("action") or ""),
                str(data.get("project") or ""),
                str(data.get("target") or ""),
            )
        except Exception as exc:  # pragma: no cover - 방어용
            ok, message = False, f"실행기 오류: {exc}"
        if isinstance(slot, dict) and isinstance(slot.get("event"), threading.Event):
            slot["result"] = (ok, message)
            slot["event"].set()  # type: ignore[union-attr]

    def _remember_server_url(self, record: object) -> None:
        if isinstance(record, ServerProcess) and record.running and record.display_url:
            self._web_urls[record.key] = record.display_url

    def _job_label(self, key: str) -> str:
        job = self.jobs.get(key) if key else None
        return job.label if job is not None else ""

    def _active_label(self) -> str:
        try:
            spec = self._current_spec()
        except LauncherError:
            return ""
        return spec.label

    def _finish(self, ok: bool, message: str, key: str = "") -> None:
        job = self.jobs.finish(key) if key else None
        remote = bool(getattr(job, "remote", False)) or bool(self._remote_jobs.pop(key, False))
        label = job.label if job is not None else ""
        prefix = f"[{label}] " if label else ""
        if ok and key and key in self._pending_runs:
            # 끝까지 성공했으면 '마지막 업데이트' 시각을 다시 한 번 맞춘다
            pending = self._pending_runs.pop(key, None) or {}
            record_project(
                self.config,
                name=str(pending.get("name") or ""),
                slug=str(pending.get("slug") or ""),
                target_dir=str(pending.get("target_dir") or ""),
                mode=str(pending.get("mode") or "sync"),
            )
            self._save_state()
            self._refresh_projects()
        else:
            self._pending_runs.pop(key, None)

        self._refresh_busy_state()
        remaining = self.jobs.count()
        if ok:
            if not remaining:
                self.status_var.set("✅ 완료 — " + message)
            self._append(f"\n✅ {prefix}{message}", "ok")
        elif "중지" in message:
            # 사용자가 직접 눌렀거나 서버 단계에서 중지한 경우 — 오류 창을 띄우지 않는다.
            if not remaining:
                self.status_var.set("■ 중지됨")
            self._append(f"\n■ {prefix}{message}", "warn")
        else:
            if not remaining:
                self.status_var.set("⚠ 중단/실패 — 로그를 확인해 주세요")
            self._append(f"\n⚠ {prefix}{message}", "err")
            if remote:
                # v1.6.16 — 폰(모바일 리모콘)·자동 감시가 시작한 작업의 실패는
                #   PC 화면에 모달 확인 창을 띄우지 않는다. 모달 창 하나가 Tk 메인
                #   스레드를 붙잡으면(사용자가 PC 앞에 없으면 영원히) 폰 요청을
                #   나르는 큐가 멈춰 이후 모든 원격 조작이 '시간 초과'로 죽었다.
                #   실패는 실행 로그·상태 줄·폰 화면으로만 알린다.
                self._append(
                    "📱 폰에서 요청한 작업이라 PC 확인 창을 띄우지 않습니다 — 결과는 이 로그와 "
                    "폰 리모콘 화면에 남았습니다. (v1.6.16)",
                    "info",
                )
                return
            messagebox.showerror(
                APP_NAME,
                prefix + message + "\n\n자세한 내용은 실행 로그를 확인해 주세요.",
                parent=self.root,
            )

    def _append(self, text: str, tag: str = "plain") -> None:
        """작업 로그(📋)에 한 줄을 남긴다. 지금 그 탭을 보고 있을 때만 까만 창에 바로 쓴다."""
        line = str(text)
        self.log_buffer.add(line, tag)
        self.log_tabs.append(LOG_TAB_JOB, line, tag)
        if getattr(self, "log_tab", LOG_TAB_JOB) == LOG_TAB_JOB:
            self._render_active_tab()

    def _on_close(self) -> None:
        # v1.6.15 — 닫는 중에는 폰 요청을 12초씩 기다리지 않고 바로 "닫는 중"이라고 답한다
        self._closing = True
        busy = self.jobs.count() > 0
        # 이미 돌고 있던(재사용) 서버는 이 실행기가 끌 수 없으니 닫기 확인에서 뺐다 (v1.6.7)
        running_servers = len([record for record in self.servers.snapshot() if not record.external])
        if busy or running_servers:
            lines = []
            if busy:
                lines.append(f"진행 중인 작업 {self.jobs.count()}개")
            if running_servers:
                lines.append(f"실행 중인 서버 {running_servers}개")
            if not messagebox.askyesno(
                APP_NAME,
                "\n".join(lines) + "가 있습니다.\n모두 중지하고 창을 닫을까요?",
                parent=self.root,
            ):
                return
        stopped = self.jobs.request_stop(None)
        for job in self.jobs.jobs():
            try:
                job.runner.join(timeout=5)
            except RuntimeError:  # pragma: no cover - 방어용
                pass
        self.servers.stop_all()
        self.tunnels.stop_all()
        if self.watcher is not None:
            self._cancel_watch_timer()
            self.watcher.close()
        self.office.stop()
        self._stop_mobile()
        self._save_state()
        self.root.destroy()


def make_console_safe(*streams: object) -> None:
    """한글 윈도우 콘솔(cp949)이 ⚪·✔·❌ 같은 기호를 못 써도 죽지 않게 만든다 (v1.6.7).

    `reconfigure(errors="replace")` 가 되는 스트림(보통 sys.stdout/stderr)에는 그대로 걸고,
    안 되는 스트림·오래된 파이썬은 console_print 의 대체 출력이 받아 준다.
    """
    targets = streams or (sys.stdout, sys.stderr)
    for target in targets:
        reconfigure = getattr(target, "reconfigure", None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(errors="replace")
        except (ValueError, OSError):  # pragma: no cover - 이미 닫힌 스트림 등
            pass


def console_print(*args: object, sep: str = " ", end: str = "\n", file: object = None) -> None:
    """콘솔이 그 글자를 못 써도 UnicodeEncodeError 로 죽지 않는 print (v1.6.7)."""
    stream = sys.stdout if file is None else file
    text = str(sep).join(str(item) for item in args) + str(end)
    try:
        stream.write(text)  # type: ignore[attr-defined]
    except UnicodeEncodeError:
        encoding = str(getattr(stream, "encoding", "") or "ascii")
        safe = text.encode(encoding, "replace").decode(encoding, "replace")
        stream.write(safe)  # type: ignore[attr-defined]
    flush = getattr(stream, "flush", None)
    if callable(flush):
        flush()


# ──────────────────────────────────────────────────────────────
# 8. 진입점
# ──────────────────────────────────────────────────────────────


def cli_self_test() -> int:  # pragma: no cover - 콘솔 진단용
    make_console_safe()
    console_print(f"{APP_NAME} v{APP_VERSION}")
    console_print(f"파이썬     : {sys.version.split()[0]} ({sys.executable})")
    console_print(f"운영체제   : {os.name} / {sys.platform}")
    console_print(f"tkinter    : {'사용 가능' if TK_AVAILABLE else '없음 (GUI 실행 불가)'}")
    console_print(f"설정 파일  : {resolve_config_path()}")
    console_print(f"감시 기록  : {auto_watch_log_path(resolve_config_path())}")
    for line in tunnel_summary_lines():  # 외부 터널(Cloudflare) — 토큰 값은 찍지 않는다 (v1.6.9)
        console_print(line)
    for line in telegram_summary_lines(config_path=resolve_config_path(Path(__file__).resolve().parent)):
        console_print(line)  # 텔레그램(APK 전송) — 토큰은 가려서 보여 준다 (v1.6.10)
    mobile_info_lines()
    config = load_config()
    office_url = normalize_office_url(config.get("office_server_url")) or "미설정 (⚪)"
    office_key = "있음" if str(config.get("office_api_key") or "").strip() else "없음"
    console_print(f"사무실 서버: {office_url} · API 키 {office_key}")
    console_print(f"   주기    : {normalize_office_poll_interval(config.get('office_poll_interval_sec'))}초")
    console_print(f"   Render  : {normalize_office_url(config.get('office_render_url')) or OFFICE_DEFAULT_RENDER_URL}")
    console_print("프로젝트   :")
    for spec in REPOS:
        console_print(f"   - {spec.key:18s} {spec.slug:32s} ({spec.kind})")
    console_print("환경 점검  :")
    for probe in env_probes():
        try:
            proc = prepare_command(probe.args).run(**popen_kwargs(), timeout=90)  # type: ignore[arg-type]
            ok, message = summarize_probe(probe, proc.returncode, proc.stdout or "")
        except FileNotFoundError:
            ok, message = summarize_probe(probe, 127, "")
        except subprocess.TimeoutExpired:
            ok, message = summarize_probe(probe, 124, "")
        console_print(("   ✅ " if ok else "   ❌ ") + message)
        if not ok:
            console_print("      ↳ " + probe.hint)
    return 0


def mobile_info_lines(path: Optional[Path | str] = None) -> None:  # pragma: no cover - 콘솔 진단용
    """--mobile-info · --self-test 가 보여 주는 폰 접속 정보."""
    make_console_safe()
    config_path = Path(path) if path is not None else resolve_config_path(Path(__file__).resolve().parent)
    config = load_config(config_path)
    pin = ensure_mobile_pin(config, config_path)
    port = normalize_mobile_port(config.get("mobile_port"))
    console_print(f"모바일 리모콘: {'켜짐' if bool(config.get('mobile_enabled')) else '꺼짐'} · 포트 {port}")
    console_print(f"PIN          : {pin} ({len(pin)}자리)")
    access = detect_access_addresses(port)
    if access.tailscale:
        console_print(f"Tailscale    : {', '.join(access.urls(port))}")
    if access.lan:
        console_print(f"같은 Wi-Fi   : {', '.join('http://' + host + ':' + str(port) for host in access.lan)}")
    if not access.hosts:
        console_print("접속 주소    : 찾지 못함 — 네트워크 연결을 확인해 주세요")


def telegram_find_chat_cli(path: Optional[Path | str] = None) -> int:  # pragma: no cover - 콘솔 진단용
    """`--telegram-find-chat` — 봇 토큰만으로 getUpdates 에서 chat_id 를 찾아 설정에 저장한다 (v1.6.10).

    외부 .bat 이 토큰을 `telegram.json` 에 넣은 뒤 이 명령을 한 번 부르면 chat_id 까지 끝난다.
    """
    make_console_safe()
    config_path = Path(path) if path is not None else resolve_config_path(Path(__file__).resolve().parent)
    config = load_config(config_path)
    token, chat = effective_telegram_settings(config, config_path=config_path)
    if not token:
        console_print("⚠ 텔레그램 봇 토큰이 없습니다. 먼저 아래 파일의 telegram_bot_token 에 넣어 주세요:")
        console_print("   " + str(telegram_settings_path()))
        return 1
    if chat:
        console_print(f"이미 chat_id 가 있습니다: {chat}")
        return 0
    found = telegram_detect_chat_id(token)
    if not found.ok:
        console_print("⚠ " + found.error)
        return 1
    config["telegram_bot_token"] = token
    config["telegram_chat_id"] = found.chat_id
    try:
        save_config(config, config_path)
    except OSError as exc:  # pragma: no cover - 디스크 오류
        console_print(f"⚠ config.json 에 쓰지 못했습니다: {exc}")
    try:
        save_telegram_settings(config, config_path=config_path)
    except OSError as exc:  # pragma: no cover - 디스크 오류
        console_print(f"⚠ telegram.json 에 쓰지 못했습니다: {exc}")
    console_print("✔ " + found.message())
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # 한글 윈도우 콘솔(cp949)에서 --version 의 기호·이모지가 죽이지 않게 (v1.6.7)
    make_console_safe()

    if "--version" in argv:
        console_print(f"{APP_NAME} {APP_VERSION}")
        return 0
    if "--mobile-info" in argv:
        mobile_info_lines()
        return 0
    if "--tunnel-info" in argv:
        make_console_safe()
        for line in tunnel_summary_lines(config_path=resolve_config_path(Path(__file__).resolve().parent)):
            console_print(line)
        return 0
    if "--telegram-info" in argv:
        make_console_safe()
        for line in telegram_summary_lines(config_path=resolve_config_path(Path(__file__).resolve().parent)):
            console_print(line)
        return 0
    if "--telegram-find-chat" in argv:
        return telegram_find_chat_cli()
    if "--self-test" in argv or "--check" in argv:
        return cli_self_test()

    if not TK_AVAILABLE:
        console_print(
            "이 실행기는 화면(tkinter)이 필요합니다. 파이썬을 python.org 배포판으로 설치해 주세요.",
            file=sys.stderr,
        )
        return 2

    config_path = resolve_config_path(Path(__file__).resolve().parent)
    config = load_config(config_path)

    if IS_WINDOWS:
        try:  # 고해상도 화면에서 흐릿하지 않게 (창을 만들기 전에 설정)
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # type: ignore[attr-defined]
        except Exception:
            pass

    root = tk.Tk()
    LauncherApp(root, config, config_path)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
