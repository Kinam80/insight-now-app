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
    python pickle_launcher.py --version
"""

from __future__ import annotations

import json
import os
import queue
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Mapping, Optional, Sequence

APP_NAME = "피클 원클릭 설치·실행기"
APP_VERSION = "1.4.0"
CONFIG_APP_DIR = "PickleLauncher"
DEFAULT_SYNC_BRANCH = "main"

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
    branch: str = DEFAULT_SYNC_BRANCH  # 최신으로 맞출 브랜치
    dev_command: tuple[str, ...] = ()  # PC 웹 실행 시 마지막에 띄울 명령

    @property
    def supports_android(self) -> bool:
        return self.kind == "flutter" and bool(self.package_id)

    @property
    def supports_web(self) -> bool:
        return self.kind in ("flutter", "node", "python")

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


def custom_spec(slug: str) -> RepoSpec:
    """'계정/저장소'로 만든 최소 사양(코드 받기만 지원)."""
    return RepoSpec(
        key=slug.split("/")[-1],
        label=slug.split("/")[-1],
        slug=slug,
        kind="custom",
        note="직접 입력한 저장소 · 최신 코드 받기만 지원",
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
    return target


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


def repo_dir(work_dir: Path | str, slug: str) -> Path:
    """저장소가 놓일 폴더 (예: C:\\dev\\insight-now-app).

    사용자가 고른 폴더가 이미 그 저장소 자체(예: C:\\dev\\insight-now-app)라면
    그 폴더를 그대로 쓴다. 안에 같은 이름의 폴더를 또 만들지 않는다.
    """
    base = Path(work_dir).expanduser()
    name = slug.split("/")[-1]
    if is_git_repo(base):
        remote = git_origin_url(base)
        if same_repo_url(remote, slug) or (not remote and base.name.lower() == name.lower()):
            return base
    return base / name



def sync_branch(slug: str) -> str:
    """이 저장소를 맞출 브랜치 (지금은 모두 main)."""
    spec = next((s for s in REPOS if s.slug == slug), None)
    return (spec.branch if spec else "") or DEFAULT_SYNC_BRANCH


def project_path(spec: RepoSpec, work_dir: Path | str) -> Path:
    """저장소 안에서 실제로 빌드·실행할 프로젝트 폴더."""
    root = repo_dir(work_dir, spec.slug)
    return root / spec.project_dir if spec.project_dir else root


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
    "android": "안드로이드 폰에 최신 설치",
    "web": "PC 웹으로 바로 실행",
    "sync": "최신 코드만 받기",
    "check": "환경 점검",
}


@dataclass
class Probe:
    """환경 점검 한 항목."""

    name: str
    args: list[str]
    hint: str


@dataclass
class Step:
    """실행기가 차례로 처리할 작업 한 단위."""

    kind: str = "cmd"  # cmd | probe | open | folder | note | clear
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
    if not spec.supports_android:
        raise LauncherError(
            f"'{spec.label}' 은(는) 안드로이드 앱이 아니라 웹앱입니다.\n"
            "[PC 웹으로 바로 실행]을 사용해 주세요."
        )
    project = project_path(spec, work_dir)
    steps = build_sync_steps(spec.slug, work_dir)
    steps.extend(
        [
            Step(
                kind="note",
                title="빌드 준비",
                note="Flutter 빌드는 처음 한 번 5~10분 걸립니다. 창을 닫지 말고 기다려 주세요.",
            ),
            Step(kind="cmd", title="빌드 캐시 정리 (flutter clean)", args=["flutter", "clean"], cwd=str(project), allow_failure=True),
            Step(kind="cmd", title="패키지 받기 (flutter pub get)", args=["flutter", "pub", "get"], cwd=str(project)),
            Step(
                kind="cmd",
                title="APK 만들기 (flutter build apk --release)",
                args=["flutter", "build", "apk", "--release"],
                cwd=str(project),
                hint=(
                    "Android SDK·Java 가 필요합니다. 터미널에서 'flutter doctor' 를 실행해 "
                    "빨간 X 항목을 먼저 해결해 주세요."
                ),
            ),
        ]
    )
    apk = apk_path(project)
    steps.append(
        Step(
            kind="cmd",
            title="폰에 설치 (adb install -r)",
            args=["adb", *serial_args(device), "install", "-r", str(apk)],
            require_file=str(apk),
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


def build_web_steps(spec: RepoSpec, work_dir: Path | str) -> list[Step]:
    """PC에서 브라우저로 바로 실행."""
    if not spec.supports_web:
        raise LauncherError("직접 입력한 저장소는 [최신 코드만 받기]만 지원합니다.")

    project = project_path(spec, work_dir)
    steps = build_sync_steps(spec.slug, work_dir)

    if spec.kind == "flutter":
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
                    title="크롬에서 실행 (flutter run -d chrome)",
                    args=["flutter", "run", "-d", "chrome", "--web-port", str(spec.web_port or 8080)],
                    cwd=str(project),
                    url_after=spec.web_url,
                    url_from_output=True,
                    delay=120.0,
                    server_name=spec.label,
                    server_port=spec.web_port or 8080,
                    open_server=False,  # flutter run 이 크롬을 직접 열므로 또 열지 않는다
                    hint=(
                        "크롬이 설치돼 있지 않거나 기기 목록이 비어 있으면 터미널에서 "
                        "'flutter devices' 로 확인해 주세요. (엣지: flutter run -d edge)"
                    ),
                ),
            ]
        )
    elif spec.kind == "node":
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
                    title="개발 서버 실행 (npm run dev)",
                    args=[
                        *list(spec.dev_command or ("npm", "run", "dev")),
                        "--",
                        "--port",
                        str(spec.web_port or 5173),
                    ],
                    cwd=str(project),
                    url_after=spec.web_url,
                    url_from_output=True,
                    delay=30.0,
                    server_name=spec.label,
                    server_port=spec.web_port or 5173,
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


def build_steps(action: str, spec: RepoSpec, work_dir: Path | str, device: Optional[str] = None) -> list[Step]:
    """버튼 하나에 해당하는 전체 작업 목록."""
    if action == "android":
        return build_android_steps(spec, work_dir, device)
    if action == "web":
        return build_web_steps(spec, work_dir)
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
    ):
        super().__init__(daemon=True)
        self.steps = list(steps)
        self.base_dir = Path(base_dir)
        self.emit = _prefixed_emit(emit, prefix_provider)
        self.servers = servers if servers is not None else ServerManager()
        self.job_key = job_key
        self.job_label = job_label
        self.log_dir = Path(log_dir) if log_dir is not None else None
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
        else:
            raise LauncherError(f"알 수 없는 작업 종류입니다: {step.kind}")

    def _run_cmd(self, step: Step) -> None:
        if step.require_file and not Path(step.require_file).exists():
            raise LauncherError(
                "빌드 결과물을 찾을 수 없습니다:\n" + step.require_file + "\n"
                "APK 빌드가 실패했는지 위쪽 로그를 확인해 주세요."
            )

        prepared = prepare_command(step.args)
        cwd = step.cwd or str(self.base_dir)
        self.emit(("log", ("$ " + prepared.display, "cmd")))

        try:
            proc = prepared.spawn(cwd=cwd, **popen_kwargs())
        except FileNotFoundError:
            raise LauncherError(
                f"'{step.args[0]}' 명령을 찾을 수 없습니다.\n"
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
        """
        key = step.server_key or normalize_folder(step.cwd or self.base_dir)
        name = step.server_name or step.title or key
        prepared = prepare_command(step.args)
        self.emit(("log", ("$ " + prepared.display + "   (백그라운드로 실행)", "cmd")))

        wanted = step.server_port or port_from_args(step.args)
        port = self.servers.choose_port(wanted)
        args = replace_port_arg(step.args, port) if wanted else list(step.args)
        opened = {"done": False}

        def on_log(line: str, record: ServerProcess) -> None:
            self.emit(("log", (line, "plain")))

        def on_url(url: str, record: ServerProcess) -> None:
            if opened["done"] or not step.open_server or self.stopped:
                return
            opened["done"] = True
            self._open(url)
            self.emit(("web_url", (record.key, url)))
            self.emit(("log", ("🌐 브라우저를 열었습니다: " + url, "ok")))

        def on_exit(record: ServerProcess) -> None:
            code = record.proc.poll() if record.proc is not None else None
            self.emit(("log", (f"■ {record.label} 서버가 종료되었습니다 (종료 코드 {code})", "warn")))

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
                if detected and not opened["done"]:
                    opened["done"] = True
                    self._open(detected)
                    self.emit(("web_url", (record.key, detected)))
                    self.emit(("log", ("🌐 브라우저를 열었습니다: " + detected, "ok")))
                elif not opened["done"] and step.url_after:
                    opened["done"] = True
                    self._open(step.url_after)
                    self.emit(("web_url", (record.key, step.url_after)))
                    self.emit(
                        (
                            "log",
                            (
                                f"🌐 {int(step.delay)}초 안에 서버 로그에서 주소를 못 찾아 기본 주소({step.url_after})로 열었습니다. "
                                "[🌐 열기]로 다시 열 수 있습니다.",
                                "warn",
                            ),
                        )
                    )
                if not record.running:
                    raise LauncherError(
                        f"서버가 바로 종료되었습니다 (종료 코드 {record.proc.poll() if record.proc else '?'}). "
                        "위 로그에서 'vite'·'npm' 오류를 확인해 주세요."
                    )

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
        finally:
            with self._lock:
                self._serving = None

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
    def start(self, key: str, label: str, title: str, runner: "TaskRunner", mode: str = "") -> Job:
        job = Job(
            key=str(key),
            label=str(label),
            title=str(title),
            runner=runner,
            started=float(self._clock()),
            mode=str(mode),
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
        targets.append(WatchTarget(spec=spec, repo=repo, project=project_path(spec, work_dir)))
    return targets


def project_kind(spec: RepoSpec, project: Path | str) -> str:
    """실제 폴더 내용까지 보고 'web' | 'flutter' | 'plain' 을 정한다."""
    folder = Path(project)
    if spec.kind == "flutter" or (folder / "pubspec.yaml").exists():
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


def preview_args(spec: RepoSpec, port: Optional[int] = None) -> list[str]:
    """빌드 결과를 바로 띄우는 미리보기 서버 명령 (vite preview)."""
    target_port = watch_port(spec) if port is None else int(port)
    return ["npm", "run", "preview", "--", "--port", str(target_port)]


def build_deploy_plan(
    spec: RepoSpec,
    project: Path | str,
    changed_files: Iterable[str] = (),
    *,
    kind: Optional[str] = None,
    node_modules_present: Optional[bool] = None,
    dart_tool_present: Optional[bool] = None,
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
                args=preview_args(spec, port),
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
    proc: "subprocess.Popen[str]"
    port: Optional[int] = None
    fallback_url: str = ""  # 서버가 주소를 알려 주기 전까지 쓸 기본 주소
    log_path: Optional[Path] = None
    started: float = field(default_factory=time.time)
    args: tuple[str, ...] = ()
    cwd: str = ""
    last_line: str = ""
    url: str = ""  # 서버 로그에서 확인한 실제 주소
    reader: Optional[threading.Thread] = None

    @property
    def running(self) -> bool:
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
    ):
        self._spawn = spawn or spawn_server
        self._clock = clock
        self._port_free = port_free or port_is_free
        self._servers: dict[str, ServerProcess] = {}
        self._lock = threading.RLock()
        self._listeners: list[Callable[[str, Optional[ServerProcess]], None]] = []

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
        try:
            kill_tree(record.proc)
        except OSError:  # pragma: no cover - 이미 끝난 프로세스
            pass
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
                    if not record.url:
                        detected = detect_server_url(line)
                        if detected:
                            record.url = detected
                            self._write_log(record, "[실제 실행 주소] " + detected)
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
    ):
        self.targets_provider = targets_provider
        self.log = log
        self._emit = emit
        self.runner = runner
        self.adb = adb or adb_devices
        self.servers = servers if servers is not None else ServerManager()
        self.clock = clock
        self.interval_minutes = normalize_interval(interval_minutes)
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
        plan = build_deploy_plan(target.spec, target.project, state.changed_files, kind=kind)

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
    "android": "📱 폰에 설치",
    "web": "🌐 PC 웹",
    "sync": "🔄 코드 받기",
    "check": "🛠️ 점검",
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


def project_steps(entry: Mapping[str, str], device: Optional[str] = None) -> list[Step]:
    """목록 한 줄의 [🔄 업데이트]가 실행할 작업 (폴더·저장소를 다시 고를 필요 없음)."""
    slug = str(entry.get("slug") or "")
    raw_dir = str(entry.get("target_dir") or "")
    if not slug or not raw_dir:
        raise LauncherError("저장된 프로젝트 정보가 올바르지 않습니다.")
    spec = spec_for_slug(slug)
    mode = str(entry.get("mode") or "sync")
    if mode == "check":  # 점검은 업데이트 대상이 아니다 → 코드 받기로 대신한다
        mode = "sync"
    return build_steps(mode, spec, Path(raw_dir).expanduser(), device=device)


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
# 9. 화면 (tkinter)
# ──────────────────────────────────────────────────────────────


WATCH_BUTTON_ON = "■ 자동 감시 끄기 (켜짐)"
WATCH_BUTTON_OFF = "▶ 자동 감시 켜기 (꺼짐)"


class LauncherApp:  # pragma: no cover - 화면 코드는 GUI 환경에서만 실행
    POLL_MS = 80

    def __init__(self, root: "tk.Tk", config: dict[str, object], config_path: Path):
        self.root = root
        self.config = dict(config)
        self.config_path = Path(config_path)
        self.queue: "queue.Queue[Event]" = queue.Queue()
        self.jobs = JobBoard()  # 프로젝트별로 동시에 도는 작업들
        self.servers = ServerManager()  # 동시에 여러 개 돌아가는 웹 서버들
        self.servers.add_listener(lambda key, record: self.queue.put(("servers", record, key)))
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

        self._build_style()
        self._build_ui()
        self._restore_state()
        self._refresh_busy_state()
        self._refresh_servers()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(self.POLL_MS, self._drain_queue)
        self.root.after(500, self.refresh_devices)

    @property
    def runner(self) -> Optional[TaskRunner]:
        """가장 최근에 시작한 작업의 실행기 (예전 코드·검사 호환용)."""
        return self._last_runner

    @runner.setter
    def runner(self, value: Optional[TaskRunner]) -> None:
        self._last_runner = value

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
        style.configure("Action.TButton", font=(family, 11, "bold"), padding=(12, 12))
        style.configure("Small.TButton", font=(family, 9), padding=(8, 4))
        style.configure("Status.TLabel", font=(family, 9), foreground="#3d4450")

    def _build_ui(self) -> None:
        root = self.root
        root.title(APP_NAME)
        root.minsize(1000, 640)
        root.columnconfigure(0, weight=1)
        root.columnconfigure(1, minsize=320)
        root.rowconfigure(5, weight=1)

        # 머리말
        header = ttk.Frame(root, padding=(18, 14, 18, 4))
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
        self.update_button = ttk.Button(
            header_side, text="🔄 런처 업데이트", style="Small.TButton", command=self._self_update
        )
        self.update_button.grid(row=0, column=1)

        # 1. 프로젝트 / 폴더
        project = ttk.LabelFrame(root, text=" 1. 프로젝트와 폴더 ", padding=(14, 10))
        project.grid(row=1, column=0, sticky="ew", padx=18, pady=(6, 6))
        project.columnconfigure(1, weight=1)

        ttk.Label(project, text="프로젝트").grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.repo_var = tk.StringVar()
        self.repo_box = ttk.Combobox(project, textvariable=self.repo_var, values=repo_labels(), state="readonly")
        self.repo_box.grid(row=0, column=1, sticky="ew")

        self.custom_var = tk.StringVar()
        self.custom_entry = ttk.Entry(project, textvariable=self.custom_var)
        self.custom_entry.grid(row=1, column=1, sticky="ew", pady=(6, 0))
        self.custom_hint = ttk.Label(project, text="예) https://github.com/Kinam80/insight-now-app", style="Sub.TLabel")
        self.custom_hint.grid(row=2, column=1, sticky="w", pady=(2, 0))
        self.repo_note = ttk.Label(project, text="", style="Sub.TLabel")
        self.repo_note.grid(row=3, column=1, sticky="w", pady=(2, 0))

        ttk.Label(project, text="작업 폴더").grid(row=4, column=0, sticky="w", padx=(0, 10), pady=(8, 0))
        folder_row = ttk.Frame(project)
        folder_row.grid(row=4, column=1, sticky="ew", pady=(8, 0))
        folder_row.columnconfigure(0, weight=1)
        self.workdir_var = tk.StringVar()
        ttk.Entry(folder_row, textvariable=self.workdir_var).grid(row=0, column=0, sticky="ew")
        ttk.Button(folder_row, text="폴더 선택…", style="Small.TButton", command=self._choose_folder).grid(
            row=0, column=1, padx=(8, 0)
        )
        self.path_preview = ttk.Label(project, text="", style="Sub.TLabel")
        self.path_preview.grid(row=5, column=1, sticky="w", pady=(2, 0))

        self.repo_box.bind("<<ComboboxSelected>>", lambda _e: self._on_repo_change())
        self.repo_var.trace_add("write", lambda *_: self._on_repo_change())
        self.workdir_var.trace_add("write", lambda *_: self._update_preview())

        # 2. 작업 버튼
        actions = ttk.LabelFrame(root, text=" 2. 실행할 작업 ", padding=(14, 10))
        actions.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 6))
        for col in (0, 1):
            actions.columnconfigure(col, weight=1, uniform="action")

        specs = [
            ("📱  안드로이드 폰에 최신 설치", "android"),
            ("🌐  PC 웹으로 바로 실행", "web"),
            ("🔄  최신 코드만 받기", "sync"),
            ("🛠️  환경 점검", "check"),
        ]
        for index, (label, action) in enumerate(specs):
            button = ttk.Button(actions, text=label, style="Action.TButton", command=lambda a=action: self._start(a))
            button.grid(row=index // 2, column=index % 2, sticky="ew", padx=5, pady=5)
            self._action_buttons.append(button)

        sub = ttk.Frame(actions)
        sub.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 0))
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

        # 3. 기기
        device = ttk.LabelFrame(root, text=" 3. 안드로이드 기기 (USB 연결 후 새로고침) ", padding=(14, 8))
        device.grid(row=3, column=0, sticky="ew", padx=18, pady=(0, 6))
        device.columnconfigure(1, weight=1)
        ttk.Label(device, text="연결된 기기").grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.device_var = tk.StringVar()
        self.device_box = ttk.Combobox(device, textvariable=self.device_var, values=[], state="readonly")
        self.device_box.grid(row=0, column=1, sticky="ew")
        ttk.Button(device, text="🔄 새로고침", style="Small.TButton", command=self.refresh_devices).grid(
            row=0, column=2, padx=(8, 0)
        )
        self.device_state = ttk.Label(device, text="확인 전", style="Sub.TLabel")
        self.device_state.grid(row=1, column=1, sticky="w", pady=(2, 0))

        # 4. 자동 감시 · 무인 배포
        watch = ttk.LabelFrame(root, text=" 4. 자동 감시 · 무인 배포 (GitHub 새 커밋을 스스로 확인) ", padding=(14, 8))
        watch.grid(row=4, column=0, sticky="ew", padx=18, pady=(0, 6))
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
            row=1, column=1, columnspan=2, sticky="w", pady=(6, 0)
        )
        self.watch_result_var = tk.StringVar(value="최근 자동 업데이트: 아직 없음")
        ttk.Label(watch, textvariable=self.watch_result_var, style="Status.TLabel").grid(
            row=2, column=0, columnspan=3, sticky="w", pady=(2, 0)
        )

        # 5. 로그
        log_frame = ttk.LabelFrame(root, text=" 5. 실행 로그 ", padding=(10, 8))
        log_frame.grid(row=5, column=0, sticky="nsew", padx=18, pady=(0, 6))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(1, weight=1)

        log_tools = ttk.Frame(log_frame)
        log_tools.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        log_tools.columnconfigure(0, weight=1)
        ttk.Button(log_tools, text="지우기", style="Small.TButton", command=self._clear_log).grid(row=0, column=1)
        self.stop_button = ttk.Button(log_tools, text="■ 중지", style="Small.TButton", command=self._stop, state="disabled")
        self.stop_button.grid(row=0, column=2, padx=(6, 0))

        self.log = tk.Text(
            log_frame,
            height=16,
            wrap="word",
            bg="#14161d",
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
        bar = ttk.Frame(root, padding=(18, 2, 18, 10))
        bar.grid(row=6, column=0, sticky="ew")
        bar.columnconfigure(0, weight=1)
        self.status_var = tk.StringVar(value="준비됨")
        ttk.Label(bar, textvariable=self.status_var, style="Status.TLabel").grid(row=0, column=0, sticky="w")
        self.progress = ttk.Progressbar(bar, mode="indeterminate", length=200)
        self.progress.grid(row=0, column=1, sticky="e")

        self.root.bind("<F5>", lambda _e: self.refresh_devices())
        self.root.bind("<Escape>", lambda _e: self._stop())

        self._build_projects_panel(root)
        self._build_servers_panel(root)

    # ── 실행 중인 서버 (여러 개 동시 실행) ──
    def _build_servers_panel(self, parent) -> None:
        panel = ttk.LabelFrame(parent, text=" 실행 중인 서버 · 여러 개 동시 실행 ", padding=(10, 8))
        panel.grid(row=4, column=1, rowspan=2, sticky="nsew", padx=(0, 18), pady=(0, 6))
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)

        head = ttk.Frame(panel)
        head.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        head.columnconfigure(0, weight=1)
        self.servers_hint_var = tk.StringVar(value="")
        ttk.Label(head, textvariable=self.servers_hint_var, style="Sub.TLabel", wraplength=190).grid(
            row=0, column=0, sticky="w"
        )
        self.servers_stop_all_button = ttk.Button(
            head, text="■ 전체 서버 중지", style="Small.TButton", command=self._stop_all_servers, state="disabled"
        )
        self.servers_stop_all_button.grid(row=0, column=1, sticky="e")

        self.servers_inner = tk.Frame(panel, bg=self._panel_bg(), highlightthickness=0)
        self.servers_inner.grid(row=1, column=0, sticky="nsew")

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
                "실행 중인 서버가 없습니다.\n[PC 웹으로 바로 실행]을 누른 프로젝트가 여기에 하나씩 쌓입니다."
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
            text=record.label,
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
            wraplength=270,
        ).grid(row=1, column=0, columnspan=2, sticky="w")

        buttons = tk.Frame(card, bg=self._panel_bg())
        buttons.grid(row=2, column=0, columnspan=2, sticky="w", pady=(3, 0))
        open_button = ttk.Button(
            buttons, text="🌐 열기", style="Small.TButton", command=lambda r=record: self._open_server(r)
        )
        open_button.grid(row=0, column=0)
        stop_button = ttk.Button(
            buttons, text="■ 중지", style="Small.TButton", command=lambda r=record: self._stop_server(r)
        )
        stop_button.grid(row=0, column=1, padx=(4, 0))
        self._server_rows[record.key] = {"open": open_button, "stop": stop_button, "record": record}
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
        self._append(f"■ 서버를 멈췄습니다: {record.label}" + (f" (포트 {record.port})" if record.port else ""), "warn")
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
        self._append(f"■ 서버 {len(running)}개를 모두 멈췄습니다.", "warn")
        self._refresh_servers()
        self._refresh_busy_state()

    # ── 내 프로젝트 목록 ──
    def _panel_bg(self) -> str:
        try:
            return str(self.root.cget("background"))
        except Exception:  # pragma: no cover - 방어용
            return "#f2f2f2"

    def _build_projects_panel(self, parent) -> None:
        panel = ttk.LabelFrame(parent, text=" 내 프로젝트 · 누르면 바로 업데이트 ", padding=(10, 8))
        panel.grid(row=1, column=1, rowspan=3, sticky="nsew", padx=(0, 18), pady=(6, 6))
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)

        self.projects_hint_var = tk.StringVar(value="")
        ttk.Label(panel, textvariable=self.projects_hint_var, style="Sub.TLabel", wraplength=280).grid(
            row=0, column=0, sticky="w", pady=(0, 6)
        )

        holder = tk.Frame(panel, bg=self._panel_bg(), highlightthickness=0)
        holder.grid(row=1, column=0, sticky="nsew")
        holder.columnconfigure(0, weight=1)
        holder.rowconfigure(0, weight=1)
        self.projects_canvas = tk.Canvas(holder, bg=self._panel_bg(), highlightthickness=0, width=296)
        self.projects_canvas.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(holder, orient="vertical", command=self.projects_canvas.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.projects_canvas.configure(yscrollcommand=scroll.set)

        self.projects_inner = tk.Frame(self.projects_canvas, bg=self._panel_bg())
        self._projects_window = self.projects_canvas.create_window((0, 0), window=self.projects_inner, anchor="nw")
        self.projects_inner.bind(
            "<Configure>",
            lambda _e: self.projects_canvas.configure(scrollregion=self.projects_canvas.bbox("all")),
        )
        self.projects_canvas.bind(
            "<Configure>",
            lambda e: self.projects_canvas.itemconfigure(self._projects_window, width=e.width),
        )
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
            wraplength=270,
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
        status = tk.Label(
            card,
            text="",
            bg=self._panel_bg(),
            fg="#2f6f4f",
            font=(self.family, 8),
            anchor="w",
        )
        status.grid(row=3, column=0, columnspan=2, sticky="w")

        buttons = tk.Frame(card, bg=self._panel_bg())
        buttons.grid(row=4, column=0, columnspan=2, sticky="w", pady=(4, 0))
        row_buttons: list["ttk.Button"] = []
        update_button = ttk.Button(
            buttons, text="🔄 업데이트", style="Small.TButton", command=lambda e=entry: self._run_saved_project(e)
        )
        update_button.grid(row=0, column=0)
        row_buttons.append(update_button)
        self._project_buttons.append(update_button)
        run_button = ttk.Button(
            buttons, text="▶ 실행", style="Small.TButton", command=lambda e=entry: self._run_saved_project(e, mode="web")
        )
        run_button.grid(row=0, column=1, padx=(4, 0))
        row_buttons.append(run_button)
        open_button = ttk.Button(
            buttons, text="📂 열기", style="Small.TButton", command=lambda e=entry: self._open_saved_folder(e)
        )
        open_button.grid(row=0, column=2, padx=(4, 0))
        row_buttons.append(open_button)
        forget_button = ttk.Button(
            buttons, text="✕", style="Small.TButton", command=lambda e=entry: self._forget_project(e)
        )
        forget_button.grid(row=0, column=3, padx=(4, 0))
        row_buttons.append(forget_button)
        stop_button = ttk.Button(
            buttons, text="■ 중지", style="Small.TButton", command=lambda k=key: self._stop(k), state="disabled"
        )
        stop_button.grid(row=0, column=4, padx=(4, 0))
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
        geometry = str(self.config.get("window_geometry") or "")
        if geometry:
            self.root.geometry(geometry)
        else:
            width, height = 1240, 820
            try:  # 작은 화면에서 창이 화면 밖으로 나가지 않게
                width = min(width, max(1000, int(self.root.winfo_screenwidth()) - 80))
                height = min(height, max(640, int(self.root.winfo_screenheight()) - 100))
            except Exception:
                pass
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
            self.repo_note.configure(text="다른 저장소는 [최신 코드만 받기]만 지원합니다.")
        elif spec is not None:
            self.repo_note.configure(text=spec.note)
        self._update_preview()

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
            for button in row.get("buttons", []):  # type: ignore[union-attr]
                button.configure(state="disabled" if busy else "normal")
            status = row.get("status")
            if status is not None:
                status.configure(text=self._project_status_text(key))  # type: ignore[union-attr]
            stop = row.get("stop")
            if stop is not None:
                stop.configure(state="normal" if busy else "disabled")  # type: ignore[union-attr]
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

        if action == "android" and not spec.supports_android:
            messagebox.showinfo(
                APP_NAME,
                f"'{spec.label}' 은(는) 안드로이드 앱(APK)이 아니라 웹앱입니다.\n[PC 웹으로 바로 실행]을 사용해 주세요.",
                parent=self.root,
            )
            return
        if action == "web" and not spec.supports_web:
            messagebox.showinfo(APP_NAME, "직접 입력한 저장소는 [최신 코드만 받기]만 지원합니다.", parent=self.root)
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
            steps = build_steps(action, spec, work_dir, device=device)
        except LauncherError as exc:
            messagebox.showwarning(APP_NAME, str(exc), parent=self.root)
            return

        title = f"{ACTION_TITLES.get(action, action)} · {spec.slug}"
        extra = [f"작업 폴더: {work_dir}"]
        if action == "android" and device:
            extra.append(f"설치 대상 기기: {device}")
        self._launch_steps(
            steps,
            work_dir,
            title,
            extra=extra,
            spec=spec,
            mode=action,
            record=action != "check",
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
    ) -> None:
        """작업 목록을 실행기에 넘긴다 (직접 고른 작업·목록의 1클릭 업데이트 공통).

        record=True 이면 이 프로젝트를 [내 프로젝트] 목록에 남긴다.
        작업은 프로젝트별로 따로 돈다 — 다른 프로젝트의 작업을 막지 않는다.
        """
        label = spec.label if spec is not None else (title or "작업")
        key = key or project_key(spec, work_dir)
        allowed, why = self.jobs.can_start(key)
        if not allowed:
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
        )
        self.jobs.start(key, label, title, runner, mode=mode)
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

    def _stop(self, key: Optional[str] = None) -> None:
        """한 프로젝트(또는 모든)의 진행 중 작업을 멈춘다. 실행 중인 서버는 건드리지 않는다."""
        stopped = self.jobs.request_stop(key)
        if not stopped:
            return
        if key is None and len(stopped) > 1:
            self._append(f"■ 중지 요청 — 진행 중인 작업 {len(stopped)}개를 정리합니다.", "warn")
        else:
            self._append("■ 중지 요청 — 실행 중인 명령을 정리합니다.", "warn")
        self.status_var.set("중지하는 중…")
        self.stop_button.configure(state="disabled")

    def _clear_log(self) -> None:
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
        url = url or spec.web_url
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
            )
        self.watcher.interval_minutes = self._watch_minutes()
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
    def _run_saved_project(self, entry: dict[str, str], mode: Optional[str] = None) -> None:
        """저장된 줄 하나를 그 자리에서 갱신·실행한다 (폴더·저장소를 다시 고를 필요 없음)."""
        chosen = dict(entry)
        if mode:
            chosen["mode"] = mode
        work_dir = Path(str(chosen.get("target_dir") or "")).expanduser()
        slug = str(chosen.get("slug") or "")
        spec = spec_for_slug(slug)
        key = project_key(spec, work_dir)
        # 이 프로젝트만 잠근다 — 다른 프로젝트가 돌고 있어도 이 줄은 누를 수 있다.
        allowed, why = self.jobs.can_start(key)
        if not allowed:
            messagebox.showinfo(APP_NAME, why, parent=self.root)
            return

        device = self._device_map.get(self.device_var.get(), "")
        try:
            steps = project_steps(chosen, device=device or None)
        except LauncherError as exc:
            messagebox.showwarning(APP_NAME, str(exc), parent=self.root)
            return

        extra = [f"저장된 프로젝트 · {slug}", f"작업 폴더: {work_dir}"]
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
        )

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
        self.update_button.configure(state="normal")
        if kind == "error":
            self.status_var.set("⚠ 런처 업데이트 확인 실패")
            self._append("⚠ 런처 업데이트를 확인하지 못했습니다: " + str(payload), "err")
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
            messagebox.showinfo(APP_NAME, result.status_text, parent=self.root)
            return

        result = payload  # type: LauncherUpdate
        self._append(
            f"• 새 버전 v{result.remote} 발견 (지금 v{result.current}) · {result.method} 방식으로 받음",
            "info",
        )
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

    def _install_update(self, result: "LauncherUpdate") -> None:
        base = Path(__file__).resolve().parent
        try:
            installed = install_launcher_update(result.files, target_dir=base)
        except (LauncherError, OSError) as exc:
            self._updating = False
            self.update_button.configure(state="normal")
            self._append("✖ " + str(exc), "err")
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
        if messagebox.askyesno(
            APP_NAME,
            f"업데이트 완료 (v{version}).\n지금 실행기를 다시 시작할까요?\n\n(다시 시작하면 새 버전으로 열립니다)",
            parent=self.root,
        ):
            self._restart_launcher(base)

    def _restart_launcher(self, base: Path) -> None:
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
            messagebox.showwarning(
                APP_NAME,
                "다시 시작하지 못했습니다. 실행하기.bat 을 다시 더블클릭해 주세요.\n\n" + str(exc),
                parent=self.root,
            )
            return
        self._append("🔁 새 버전으로 다시 시작합니다.", "ok")
        self._shutdown()

    def _shutdown(self) -> None:
        if self.watcher is not None:
            self._cancel_watch_timer()
            self.watcher.close()
        self.servers.stop_all()
        self._save_state()
        self.root.destroy()

    # ── 큐 처리 ──
    def _drain_queue(self) -> None:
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
                elif kind == "update":
                    event, data = payload  # type: ignore[misc]
                    self._apply_update_event(str(event), data)
                elif kind == "done":
                    ok, message = payload  # type: ignore[misc]
                    self._finish(bool(ok), str(message), key=key)
        except queue.Empty:
            pass
        self.root.after(self.POLL_MS, self._drain_queue)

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
            messagebox.showerror(
                APP_NAME,
                prefix + message + "\n\n자세한 내용은 실행 로그를 확인해 주세요.",
                parent=self.root,
            )

    def _append(self, text: str, tag: str = "plain") -> None:
        self.log.configure(state="normal")
        at_bottom = self.log.yview()[1] >= 0.995
        self.log.insert("end", text.rstrip("\n") + "\n", tag)
        self.log.configure(state="disabled")
        if at_bottom:
            self.log.see("end")

    def _on_close(self) -> None:
        busy = self.jobs.count() > 0
        running_servers = self.servers.count()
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
        if self.watcher is not None:
            self._cancel_watch_timer()
            self.watcher.close()
        self._save_state()
        self.root.destroy()


# ──────────────────────────────────────────────────────────────
# 8. 진입점
# ──────────────────────────────────────────────────────────────


def cli_self_test() -> int:  # pragma: no cover - 콘솔 진단용
    print(f"{APP_NAME} v{APP_VERSION}")
    print(f"파이썬     : {sys.version.split()[0]} ({sys.executable})")
    print(f"운영체제   : {os.name} / {sys.platform}")
    print(f"tkinter    : {'사용 가능' if TK_AVAILABLE else '없음 (GUI 실행 불가)'}")
    print(f"설정 파일  : {resolve_config_path()}")
    print(f"감시 기록  : {auto_watch_log_path(resolve_config_path())}")
    print("프로젝트   :")
    for spec in REPOS:
        print(f"   - {spec.key:18s} {spec.slug:32s} ({spec.kind})")
    print("환경 점검  :")
    for probe in env_probes():
        try:
            proc = prepare_command(probe.args).run(**popen_kwargs(), timeout=90)  # type: ignore[arg-type]
            ok, message = summarize_probe(probe, proc.returncode, proc.stdout or "")
        except FileNotFoundError:
            ok, message = summarize_probe(probe, 127, "")
        except subprocess.TimeoutExpired:
            ok, message = summarize_probe(probe, 124, "")
        print(("   ✅ " if ok else "   ❌ ") + message)
        if not ok:
            print("      ↳ " + probe.hint)
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)

    if "--version" in argv:
        print(f"{APP_NAME} {APP_VERSION}")
        return 0
    if "--self-test" in argv or "--check" in argv:
        return cli_self_test()

    if not TK_AVAILABLE:
        print("이 실행기는 화면(tkinter)이 필요합니다. 파이썬을 python.org 배포판으로 설치해 주세요.", file=sys.stderr)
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
