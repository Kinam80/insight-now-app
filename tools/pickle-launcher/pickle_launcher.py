#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""피클 원클릭 설치·실행기 (Pickle One-Click Launcher)

권기남 님의 GitHub 프로젝트를 윈도우 PC에서 터미널 명령 없이
- 최신 코드로 갱신하고
- USB로 연결한 안드로이드 폰에 APK로 설치하거나
- PC 브라우저에서 바로 실행할 수 있게 해 주는 GUI 도구입니다.

설계 원칙
- 외부 패키지 없이 파이썬 3.10+ 표준 라이브러리만 사용합니다 (pip install 불필요).
- 화면(tkinter)과 로직(명령 생성·설정 저장·출력 해석)을 분리해,
  화면이 없는 환경에서도 로직을 테스트할 수 있습니다.
- 실행 중인 명령은 [중지] 버튼으로 프로세스 트리까지 정리합니다.

실행
    실행하기.bat 더블클릭  (또는  python pickle_launcher.py)
    python pickle_launcher.py --self-test   (화면 없이 환경만 점검)
    python pickle_launcher.py --version
"""

from __future__ import annotations

import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Optional, Sequence

APP_NAME = "피클 원클릭 설치·실행기"
APP_VERSION = "1.0.0"
CONFIG_APP_DIR = "PickleLauncher"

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


def repo_dir(work_dir: Path | str, slug: str) -> Path:
    """작업 폴더 아래 저장소가 놓일 경로 (예: C:\\dev\\insight-now-app)."""
    return Path(work_dir).expanduser() / slug.split("/")[-1]


def is_git_repo(path: Path | str) -> bool:
    return (Path(path) / ".git").exists()


def project_path(spec: RepoSpec, work_dir: Path | str) -> Path:
    """저장소 안에서 실제로 빌드·실행할 프로젝트 폴더."""
    root = repo_dir(work_dir, spec.slug)
    return root / spec.project_dir if spec.project_dir else root


def expand_path(text: str) -> Path:
    return Path(os.path.expandvars(str(text))).expanduser()


def venv_python(venv_dir: Path | str, os_name: Optional[str] = None) -> str:
    """가상환경 안 파이썬 실행 파일 경로."""
    os_name = os_name or os.name
    base = Path(venv_dir)
    if os_name == "nt":
        return str(base / "Scripts" / "python.exe")
    return str(base / "bin" / "python")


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
    delay: float = 0.0  # open: 열기 전 대기 / cmd: url_after 열기까지 대기
    url_after: str = ""  # 긴 명령을 띄운 뒤 브라우저를 열 주소
    allow_failure: bool = False
    require_file: str = ""
    hint: str = ""
    probe: Optional[Probe] = None
    note: str = ""
    fallback: list["Step"] = field(default_factory=list)  # 실패 시 대신 시도할 작업
    recover_if: str = ""  # 이 정규식이 출력에 걸리면 fallback 으로 넘어간다


def prepare_command(
    args: Sequence[str],
    os_name: Optional[str] = None,
    which: Optional[Callable[[str], Optional[str]]] = None,
) -> list[str]:
    """OS에 맞는 실행 명령으로 바꾼다.

    윈도우에서 flutter·npm·adb 는 .bat/.cmd 인 경우가 많아 그대로는 실행되지 않는다.
    배치 파일이면 cmd.exe /c 로 감싸고, 찾은 실행 파일의 전체 경로를 쓴다.
    """
    os_name = os_name or os.name
    which = which or shutil.which
    args = [str(a) for a in args]
    if not args:
        return []
    if os_name != "nt":
        return list(args)

    exe = args[0]
    resolved = which(exe) or exe
    if resolved.lower().endswith((".bat", ".cmd")):
        inner = subprocess.list2cmdline([resolved, *args[1:]])
        return ["cmd.exe", "/d", "/s", "/c", inner]
    return [resolved, *args[1:]]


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
    """저장소를 처음 받거나(git clone) 이미 있으면 최신으로(git pull) 맞춘다."""
    dest = repo_dir(work_dir, slug)
    if is_git_repo(dest):
        return [
            Step(
                kind="cmd",
                title="최신 코드 받기 (git pull)",
                args=["git", "-C", str(dest), "pull", "--ff-only"],
                hint=(
                    "PC에서 직접 고친 내용과 GitHub 내용이 달라 멈춘 경우입니다. "
                    "해당 폴더에서 'git status' 로 확인하거나 폴더를 지우고 다시 받아 주세요."
                ),
            )
        ]
    if dest.exists():
        try:
            has_content = any(dest.iterdir())
        except OSError:
            has_content = True
        if has_content:
            raise LauncherError(
                f"'{dest}' 폴더가 이미 있는데 Git 저장소가 아닙니다.\n"
                "그 폴더를 비우거나, [작업 폴더]를 다른 곳으로 바꿔 주세요."
            )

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
                    kind="cmd",
                    title="크롬에서 실행 (flutter run -d chrome)",
                    args=["flutter", "run", "-d", "chrome", "--web-port", str(spec.web_port or 8080)],
                    cwd=str(project),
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
                    kind="cmd",
                    title="개발 서버 실행 (npm run dev)",
                    args=list(spec.dev_command or ("npm", "run", "dev")),
                    cwd=str(project),
                    url_after=spec.web_url,
                    delay=8.0,
                    hint="5173 포트가 이미 쓰이면 Vite가 다른 포트를 안내합니다. 로그의 주소를 열어 주세요.",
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
                    args=[sys.executable or "python", "-m", "venv", str(venv)],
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
    python_exe = sys.executable or "python"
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


class TaskRunner(threading.Thread):
    """작업 목록을 차례로 실행하며 진행 상황을 큐로 알린다."""

    def __init__(self, steps: Sequence[Step], base_dir: Path | str, emit: Callable[[Event], None]):
        super().__init__(daemon=True)
        self.steps = list(steps)
        self.base_dir = Path(base_dir)
        self.emit = emit
        self._stop_event = threading.Event()
        self._proc: Optional[subprocess.Popen[str]] = None
        self._lock = threading.Lock()
        self.ok = False

    # ── 제어 ──
    def request_stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            proc = self._proc
        if proc is not None:
            kill_tree(proc)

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

    def _run_step(self, step: Step) -> None:
        if step.kind == "cmd":
            self._run_cmd(step)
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

        args = prepare_command(step.args)
        cwd = step.cwd or str(self.base_dir)
        self.emit(("log", ("$ " + subprocess.list2cmdline(args), "cmd")))

        try:
            proc = subprocess.Popen(args, cwd=cwd, **popen_kwargs())  # type: ignore[arg-type]
        except FileNotFoundError:
            raise LauncherError(
                f"'{step.args[0]}' 명령을 찾을 수 없습니다.\n"
                "[환경 점검]을 눌러 무엇이 없는지 확인해 주세요."
            )
        except OSError as exc:
            raise LauncherError(f"명령을 시작하지 못했습니다: {exc}")

        with self._lock:
            self._proc = proc

        if step.url_after:
            threading.Thread(target=self._open_later, args=(step.url_after, step.delay), daemon=True).start()

        assert proc.stdout is not None
        collected: list[str] = []
        try:
            for raw in proc.stdout:
                if self.stopped:
                    break
                line = clean_output_line(raw)
                if line:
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

    def _run_probe(self, probe: Probe) -> None:
        args = prepare_command(probe.args)
        output = ""
        returncode = -1
        try:
            proc = subprocess.run(
                args,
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

    def _open_later(self, url: str, delay: float) -> None:
        if self._sleep(delay) and not self.stopped:
            self._open(url)
            self.emit(("log", ("🌐 브라우저를 열었습니다: " + url, "ok")))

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
        proc = subprocess.run(
            prepare_command(["adb", "devices"]),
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
# 6. 화면 (tkinter)
# ──────────────────────────────────────────────────────────────


class LauncherApp:  # pragma: no cover - 화면 코드는 GUI 환경에서만 실행
    POLL_MS = 80

    def __init__(self, root: "tk.Tk", config: dict[str, object], config_path: Path):
        self.root = root
        self.config = dict(config)
        self.config_path = Path(config_path)
        self.queue: "queue.Queue[Event]" = queue.Queue()
        self.runner: Optional[TaskRunner] = None
        self.devices: list[dict[str, str]] = []
        self._device_map: dict[str, str] = {}
        self._action_buttons: list["ttk.Button"] = []

        self._build_style()
        self._build_ui()
        self._restore_state()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(self.POLL_MS, self._drain_queue)
        self.root.after(500, self.refresh_devices)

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
        root.minsize(900, 640)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(4, weight=1)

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
        ttk.Label(header, text=f"v{APP_VERSION}", style="Sub.TLabel").grid(row=0, column=1, sticky="e")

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
        self.admin_button = ttk.Button(sub, text="관리자 페이지", style="Small.TButton", command=self._open_admin)
        self.admin_button.grid(row=0, column=1, padx=(6, 0))
        self.folder_button = ttk.Button(sub, text="프로젝트 폴더 열기", style="Small.TButton", command=self._open_project_folder)
        self.folder_button.grid(row=0, column=2, padx=(6, 0))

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

        # 4. 로그
        log_frame = ttk.LabelFrame(root, text=" 4. 실행 로그 ", padding=(10, 8))
        log_frame.grid(row=4, column=0, sticky="nsew", padx=18, pady=(0, 6))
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
        bar.grid(row=5, column=0, sticky="ew")
        bar.columnconfigure(0, weight=1)
        self.status_var = tk.StringVar(value="준비됨")
        ttk.Label(bar, textvariable=self.status_var, style="Status.TLabel").grid(row=0, column=0, sticky="w")
        self.progress = ttk.Progressbar(bar, mode="indeterminate", length=200)
        self.progress.grid(row=0, column=1, sticky="e")

        self.root.bind("<F5>", lambda _e: self.refresh_devices())
        self.root.bind("<Escape>", lambda _e: self._stop())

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
        self.root.geometry(geometry if geometry else "1000x780")
        self._on_repo_change()
        self._update_preview()
        self._append(f"설정 파일: {self.config_path}", "info")
        self._append("준비됐습니다. 프로젝트와 작업 폴더를 확인한 뒤 위 버튼을 눌러 주세요.", "info")

    def _save_state(self) -> None:
        self.config["repo_label"] = self.repo_var.get()
        self.config["custom_url"] = self.custom_var.get().strip()
        self.config["work_dir"] = self.workdir_var.get().strip()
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

    # ── 버튼 동작 ──
    def _start(self, action: str) -> None:
        if self.runner is not None and self.runner.is_alive():
            return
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

        self._save_state()
        self._append("", "plain")
        self._append(
            f"══════ {time.strftime('%H:%M:%S')}  {ACTION_TITLES.get(action, action)} · {spec.slug} ══════", "step"
        )
        self._append(f"작업 폴더: {work_dir}", "info")
        if action == "android" and device:
            self._append(f"설치 대상 기기: {device}", "info")

        self._set_running(True)
        self.status_var.set(f"⏳ {ACTION_TITLES.get(action, action)} 시작…")
        self.runner = TaskRunner(steps, work_dir, self.queue.put)
        self.runner.start()

    def _stop(self) -> None:
        if self.runner is not None and self.runner.is_alive():
            self.status_var.set("중지하는 중…")
            self._append("■ 중지 요청 — 실행 중인 명령을 정리합니다.", "warn")
            self.runner.request_stop()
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

    # ── 큐 처리 ──
    def _drain_queue(self) -> None:
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                if kind == "log":
                    text, tag = payload  # type: ignore[misc]
                    self._append(str(text), str(tag))
                elif kind == "step":
                    index, total, title = payload  # type: ignore[misc]
                    if total:
                        self.status_var.set(f"⏳ ({index}/{total}) {title}")
                        self._append(f"\n▶ ({index}/{total}) {title}", "step")
                    else:
                        self.status_var.set(f"⏳ {title}")
                        self._append(f"▶ {title}", "step")
                elif kind == "devices":
                    devices, error, previous = payload  # type: ignore[misc]
                    self._apply_devices(devices, error, previous)
                elif kind == "done":
                    ok, message = payload  # type: ignore[misc]
                    self._finish(bool(ok), str(message))
        except queue.Empty:
            pass
        self.root.after(self.POLL_MS, self._drain_queue)

    def _finish(self, ok: bool, message: str) -> None:
        self._set_running(False)
        if ok:
            self.status_var.set("✅ 완료 — " + message)
            self._append("\n✅ " + message, "ok")
        elif "중지" in message:
            # 사용자가 직접 누른 중지 — 오류 창을 띄우지 않는다.
            self.status_var.set("■ 중지됨")
            self._append("\n■ " + message, "warn")
        else:
            self.status_var.set("⚠ 중단/실패 — 로그를 확인해 주세요")
            self._append("\n⚠ " + message, "err")
            messagebox.showerror(APP_NAME, message + "\n\n자세한 내용은 실행 로그를 확인해 주세요.", parent=self.root)

    def _set_running(self, running: bool) -> None:
        for button in self._action_buttons:
            button.configure(state="disabled" if running else "normal")
        self.stop_button.configure(state="normal" if running else "disabled")
        if running:
            self.progress.start(12)
        else:
            self.progress.stop()
            self.progress.configure(value=0)

    def _append(self, text: str, tag: str = "plain") -> None:
        self.log.configure(state="normal")
        at_bottom = self.log.yview()[1] >= 0.995
        self.log.insert("end", text.rstrip("\n") + "\n", tag)
        self.log.configure(state="disabled")
        if at_bottom:
            self.log.see("end")

    def _on_close(self) -> None:
        if self.runner is not None and self.runner.is_alive():
            if not messagebox.askyesno(APP_NAME, "작업이 진행 중입니다.\n중지하고 창을 닫을까요?", parent=self.root):
                return
            self.runner.request_stop()
            self.runner.join(timeout=5)
        self._save_state()
        self.root.destroy()


# ──────────────────────────────────────────────────────────────
# 7. 진입점
# ──────────────────────────────────────────────────────────────


def cli_self_test() -> int:  # pragma: no cover - 콘솔 진단용
    print(f"{APP_NAME} v{APP_VERSION}")
    print(f"파이썬     : {sys.version.split()[0]} ({sys.executable})")
    print(f"운영체제   : {os.name} / {sys.platform}")
    print(f"tkinter    : {'사용 가능' if TK_AVAILABLE else '없음 (GUI 실행 불가)'}")
    print(f"설정 파일  : {resolve_config_path()}")
    print("프로젝트   :")
    for spec in REPOS:
        print(f"   - {spec.key:18s} {spec.slug:32s} ({spec.kind})")
    print("환경 점검  :")
    for probe in env_probes():
        try:
            proc = subprocess.run(prepare_command(probe.args), **popen_kwargs(), timeout=90)  # type: ignore[arg-type]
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
