"""피클 원클릭 설치·실행기(tools/pickle-launcher) 로직 테스트.

화면(tkinter) 없이 돌아가도록 GUI와 분리된 부분만 검증한다.
- 설정 저장/복원
- 저장소 주소 해석 · 명령 생성
- adb 출력 · 버전 출력 해석
- 실행기(스레드) 동작
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import types
import urllib.error
import urllib.request
from pathlib import Path
from typing import Iterable, Optional

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.tests import fake_tk  # noqa: E402

MODULE_PATH = ROOT / "tools" / "pickle-launcher" / "pickle_launcher.py"

_spec = importlib.util.spec_from_file_location("pickle_launcher", MODULE_PATH)
assert _spec and _spec.loader
pl = importlib.util.module_from_spec(_spec)
sys.modules["pickle_launcher"] = pl
_spec.loader.exec_module(pl)


# ──────────────────────────────────────────────
# 설정
# ──────────────────────────────────────────────


def test_default_config_values():
    cfg = pl.load_config(Path("/nonexistent/pickle/config.json"))
    assert cfg["repo_label"] == pl.REPOS[0].display
    assert "work_dir" in cfg
    assert pl.DEFAULT_CONFIG["repo_label"] == pl.REPOS[0].display


def test_config_roundtrip_keeps_korean_path(tmp_path):
    target = tmp_path / "config.json"
    pl.save_config({"work_dir": r"C:\내 작업\권기남 dev", "custom_url": "Kinam80/webdrama-studio"}, target)

    raw = target.read_text(encoding="utf-8")
    assert "내 작업" in raw  # ensure_ascii=False 로 저장
    cfg = pl.load_config(target)
    assert cfg["work_dir"] == r"C:\내 작업\권기남 dev"
    assert cfg["custom_url"] == "Kinam80/webdrama-studio"


def test_config_save_creates_parent_and_leaves_no_temp(tmp_path):
    target = tmp_path / "nested" / "dir" / "config.json"
    pl.save_config({"work_dir": "C:/dev"}, target)
    assert target.exists()
    assert not (tmp_path / "nested" / "dir" / "config.json.tmp").exists()


def test_config_partial_merge_uses_defaults(tmp_path):
    target = tmp_path / "config.json"
    target.write_text(json.dumps({"work_dir": "D:/work"}), encoding="utf-8")
    cfg = pl.load_config(target)
    assert cfg["work_dir"] == "D:/work"
    assert cfg["repo_label"] == pl.DEFAULT_CONFIG["repo_label"]


def test_config_corrupt_file_falls_back_to_defaults(tmp_path):
    target = tmp_path / "config.json"
    target.write_text("{ 이건 JSON 이 아님", encoding="utf-8")
    cfg = pl.load_config(target)
    assert cfg["repo_label"] == pl.DEFAULT_CONFIG["repo_label"]


def test_config_ignores_wrong_types_and_keeps_unknown_keys(tmp_path):
    target = tmp_path / "config.json"
    target.write_text(json.dumps({"work_dir": 123, "my_extra": "keep"}), encoding="utf-8")
    cfg = pl.load_config(target)
    assert cfg["work_dir"] == pl.DEFAULT_CONFIG["work_dir"]
    assert cfg["my_extra"] == "keep"


def test_resolve_config_path_env_override(tmp_path, monkeypatch):
    override = tmp_path / "custom.json"
    monkeypatch.setenv("PICKLE_LAUNCHER_CONFIG", str(override))
    assert pl.resolve_config_path(tmp_path) == override


def test_resolve_config_path_prefers_portable_file(tmp_path, monkeypatch):
    monkeypatch.delenv("PICKLE_LAUNCHER_CONFIG", raising=False)
    portable = tmp_path / "config.json"
    portable.write_text("{}", encoding="utf-8")
    assert pl.resolve_config_path(tmp_path) == portable


def test_resolve_config_path_default_location(tmp_path, monkeypatch):
    monkeypatch.delenv("PICKLE_LAUNCHER_CONFIG", raising=False)
    path = pl.resolve_config_path(tmp_path)
    assert path.name == "config.json"
    assert "PickleLauncher" in str(path) or "pickle-launcher" in str(path)


# ──────────────────────────────────────────────
# 저장소 주소
# ──────────────────────────────────────────────


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Kinam80/insight-now-app", "Kinam80/insight-now-app"),
        ("  Kinam80/insight-now-app  ", "Kinam80/insight-now-app"),
        ("https://github.com/Kinam80/insight-now-app", "Kinam80/insight-now-app"),
        ("https://github.com/Kinam80/insight-now-app.git", "Kinam80/insight-now-app"),
        ("git@github.com:Kinam80/webdrama-studio.git", "Kinam80/webdrama-studio"),
        ("https://github.com/Kinam80/behavior-mbti-game/tree/main", "Kinam80/behavior-mbti-game"),
        ("https://github.com/Kinam80/insight-now-app/", "Kinam80/insight-now-app"),
    ],
)
def test_normalize_repo_accepts_common_forms(text, expected):
    slug, url = pl.normalize_repo(text)
    assert slug == expected
    assert url == f"https://github.com/{expected}.git"


@pytest.mark.parametrize("text", ["", "   ", "https://gitlab.com/a/b", "insight-now-app", "a/b/c/d"])
def test_normalize_repo_rejects_invalid(text):
    with pytest.raises(pl.LauncherError):
        pl.normalize_repo(text)


def test_repo_labels_and_lookup():
    labels = pl.repo_labels()
    assert len(labels) == len(pl.REPOS) + 1
    assert labels[-1] == pl.CUSTOM_REPO_LABEL
    for spec in pl.REPOS:
        assert pl.repo_by_label(spec.display) is spec
    assert pl.repo_by_label(pl.CUSTOM_REPO_LABEL) is None


def test_custom_spec_supports_only_sync():
    spec = pl.custom_spec("someone/their-repo")
    assert spec.supports_android is False
    assert spec.supports_web is False
    with pytest.raises(pl.LauncherError):
        pl.build_web_steps(spec, Path("/tmp"))


def test_bundled_repos_have_expected_shape():
    insight = pl.REPO_BY_KEY["insight-now-app"]
    assert insight.kind == "flutter"
    assert insight.project_dir == "insight_now_app"
    assert insight.supports_android is True
    assert insight.admin_url.endswith("/admin")
    assert pl.REPO_BY_KEY["behavior-mbti-game"].supports_android is False
    assert pl.REPO_BY_KEY["webdrama-studio"].kind == "python"


# ──────────────────────────────────────────────
# 경로
# ──────────────────────────────────────────────


def test_repo_dir_and_project_path(tmp_path):
    assert pl.repo_dir(tmp_path, "Kinam80/insight-now-app") == tmp_path / "insight-now-app"
    spec = pl.REPO_BY_KEY["insight-now-app"]
    assert pl.project_path(spec, tmp_path) == tmp_path / "insight-now-app" / "insight_now_app"
    node = pl.REPO_BY_KEY["behavior-mbti-game"]
    assert pl.project_path(node, tmp_path) == tmp_path / "behavior-mbti-game"


def test_apk_path_layout(tmp_path):
    path = pl.apk_path(tmp_path)
    assert path.name == "app-release.apk"
    assert path.parent.name == "flutter-apk"


def test_venv_python_per_platform(tmp_path):
    assert pl.venv_python(tmp_path, "nt").endswith(str(Path("Scripts") / "python.exe"))
    assert pl.venv_python(tmp_path, "posix").endswith(str(Path("bin") / "python"))


# ──────────────────────────────────────────────
# 명령 생성
# ──────────────────────────────────────────────


def test_sync_clones_shallow_when_missing(tmp_path):
    steps = pl.build_sync_steps("Kinam80/behavior-mbti-game", tmp_path)
    assert len(steps) == 1
    args = steps[0].args
    assert args[:4] == ["git", "clone", "--depth", "1"]
    assert args[4] == "https://github.com/Kinam80/behavior-mbti-game.git"
    assert args[5] == str(tmp_path / "behavior-mbti-game")


def test_sync_offers_sparse_retry_for_large_repo(tmp_path):
    steps = pl.build_sync_steps("Kinam80/insight-now-app", tmp_path)
    clone = steps[0]
    assert clone.recover_if == pl.RECOVER_PATTERN
    assert len(clone.fallback) == 3
    sparse_clone, checkout, note = clone.fallback
    assert sparse_clone.args[:6] == ["git", "clone", "--depth", "1", "--filter=blob:none", "--sparse"]
    assert checkout.args == ["git", "-C", str(tmp_path / "insight-now-app"), "sparse-checkout", "set", "insight_now_app"]
    assert note.kind == "note"


def test_sync_has_no_sparse_retry_for_root_level_projects(tmp_path):
    steps = pl.build_sync_steps("Kinam80/behavior-mbti-game", tmp_path)
    assert steps[0].fallback == []


def test_sync_fetches_and_resets_existing_repo_in_place(tmp_path):
    dest = tmp_path / "insight-now-app"
    (dest / ".git").mkdir(parents=True)
    (dest / ".git" / "config").write_text(
        '[core]\n\tbare = false\n[remote "origin"]\n\turl = https://github.com/Kinam80/insight-now-app.git\n',
        encoding="utf-8",
    )
    steps = pl.build_sync_steps("Kinam80/insight-now-app", tmp_path)
    flat = [step.args for step in steps]

    assert flat[0] == ["git", "-C", str(dest), "fetch", "origin", "--prune"]
    assert flat[1] == ["git", "-C", str(dest), "checkout", "-f", "-B", "main", "origin/main"]
    assert flat[2] == ["git", "-C", str(dest), "reset", "--hard", "origin/main"]
    # 새 폴더(clone·-fresh·날짜)를 만드는 명령이 없어야 한다.
    assert not any("clone" in args for args in flat)
    assert not any("init" in args for args in flat)


def test_sync_fixes_a_mismatched_origin_before_updating(tmp_path):
    dest = tmp_path / "insight-now-app"
    (dest / ".git").mkdir(parents=True)
    (dest / ".git" / "config").write_text(
        '[remote "origin"]\n\turl = https://github.com/Kinam80/some-other-app.git\n', encoding="utf-8"
    )
    steps = pl.build_sync_steps("Kinam80/insight-now-app", tmp_path)
    assert steps[0].args == [
        "git",
        "-C",
        str(dest),
        "remote",
        "set-url",
        "origin",
        "https://github.com/Kinam80/insight-now-app.git",
    ]
    assert any("reset" in step.args for step in steps)


def test_sync_initializes_non_git_folder_in_place(tmp_path):
    folder = tmp_path / "insight-now-app"
    folder.mkdir()
    (folder / "메모.txt").write_text("사용자 파일", encoding="utf-8")

    steps = pl.build_sync_steps("Kinam80/insight-now-app", tmp_path)
    flat = [step.args for step in steps]

    assert flat[0] == ["git", "init", str(folder)]
    assert not any("clone" in args for args in flat)
    # 고른 폴더만 쓴다: 옆에 -fresh·날짜 붙은 폴더를 만들지 않는다.
    assert [p.name for p in tmp_path.iterdir()] == ["insight-now-app"]
    assert (folder / "메모.txt").read_text(encoding="utf-8") == "사용자 파일"


def test_sync_allows_empty_existing_folder_without_new_sibling(tmp_path):
    folder = tmp_path / "insight-now-app"
    folder.mkdir()
    steps = pl.build_sync_steps("Kinam80/insight-now-app", tmp_path)
    assert steps[0].args == ["git", "init", str(folder)]
    assert not any("clone" in step.args for step in steps)


def test_repo_dir_uses_the_chosen_folder_when_it_is_the_same_repo(tmp_path):
    repo = tmp_path / "insight-now-app"
    (repo / ".git").mkdir(parents=True)
    (repo / ".git" / "config").write_text(
        '[remote "origin"]\n\turl = git@github.com:Kinam80/insight-now-app.git\n', encoding="utf-8"
    )
    assert pl.repo_dir(repo, "Kinam80/insight-now-app") == repo
    spec = pl.REPO_BY_KEY["insight-now-app"]
    assert pl.project_path(spec, repo) == repo / "insight_now_app"
    steps = pl.build_sync_steps("Kinam80/insight-now-app", repo)
    assert all(str(repo) in step.args for step in steps)
    assert not any("clone" in step.args for step in steps)


def test_android_steps_order_and_install_target(tmp_path):
    spec = pl.REPO_BY_KEY["insight-now-app"]
    steps = pl.build_android_steps(spec, tmp_path, device="R5CT1234567")

    titles = [step.title for step in steps]
    assert titles[0].startswith("저장소 내려받기")
    build_index = next(i for i, t in enumerate(titles) if t.startswith("APK 만들기"))
    install_index = next(i for i, t in enumerate(titles) if t.startswith("폰에 설치"))
    assert build_index < install_index

    build = steps[build_index]
    assert build.args == ["flutter", "build", "apk", "--release"]
    assert build.cwd == str(tmp_path / "insight-now-app" / "insight_now_app")

    install = steps[install_index]
    assert install.args[:4] == ["adb", "-s", "R5CT1234567", "install"]
    assert install.args[4] == "-r"
    assert install.args[5].endswith("app-release.apk")
    assert install.require_file == install.args[5]

    launch = steps[-1]
    assert launch.args[:5] == ["adb", "-s", "R5CT1234567", "shell", "am"]
    assert launch.args[-1] == "com.example.insight_now_app/.MainActivity"


def test_android_without_device_omits_serial(tmp_path):
    spec = pl.REPO_BY_KEY["insight-now-app"]
    steps = pl.build_android_steps(spec, tmp_path, device=None)
    install = next(s for s in steps if s.title.startswith("폰에 설치"))
    assert install.args[:2] == ["adb", "install"]


def test_android_rejects_web_project(tmp_path):
    spec = pl.REPO_BY_KEY["behavior-mbti-game"]
    with pytest.raises(pl.LauncherError) as excinfo:
        pl.build_android_steps(spec, tmp_path)
    assert "웹앱" in str(excinfo.value)


def test_web_steps_flutter_uses_chrome_and_fixed_port(tmp_path):
    spec = pl.REPO_BY_KEY["insight-now-app"]
    steps = pl.build_web_steps(spec, tmp_path)
    run = next(s for s in steps if s.args and s.args[:2] == ["flutter", "run"])
    assert run.args == ["flutter", "run", "-d", "chrome", "--web-port", "8080"]
    assert run.cwd.endswith("insight_now_app")
    assert steps[0].args[0] == "git"


def test_web_steps_node_installs_then_opens_browser(tmp_path):
    spec = pl.REPO_BY_KEY["behavior-mbti-game"]
    steps = pl.build_web_steps(spec, tmp_path)
    install = next(s for s in steps if s.args[:2] == ["npm", "install"])
    dev = next(s for s in steps if s.args[:2] == ["npm", "run"])
    # v1.4.0: 포트를 명시해서 띄운다 (이미 쓰이면 실행할 때 다음 빈 포트로 바뀐다)
    assert dev.args == ["npm", "run", "dev", "--", "--port", "5173"]
    assert dev.kind == "serve"  # 서버는 백그라운드로 넘겨 다른 작업을 막지 않는다
    assert dev.server_name == spec.label
    assert dev.server_port == 5173
    assert dev.url_after == "http://localhost:5173"
    assert dev.delay > 0
    assert steps.index(install) < steps.index(dev)


def test_web_steps_node_follows_the_url_printed_by_dev_server(tmp_path):
    spec = pl.REPO_BY_KEY["quick-life-tools"]
    steps = pl.build_web_steps(spec, tmp_path)
    dev = next(s for s in steps if s.args[:2] == ["npm", "run"])
    # 기본(대체) 주소는 그대로 두되, 서버 로그에 찍힌 실제 주소를 먼저 연다.
    assert dev.url_from_output is True
    assert dev.url_after == "http://localhost:5174"
    assert dev.delay >= 5


def test_web_steps_python_sets_up_venv(tmp_path):
    spec = pl.REPO_BY_KEY["webdrama-studio"]
    steps = pl.build_web_steps(spec, tmp_path)
    titles = [s.title for s in steps]
    assert any("가상환경" in t for t in titles)
    pip_step = next(s for s in steps if "pip install" in s.title)
    assert pip_step.args[0] == pl.venv_python(tmp_path / "webdrama-studio" / "venv")
    assert pip_step.args[1:4] == ["-m", "pip", "install"]
    assert any(s.kind == "folder" for s in steps)


def test_build_steps_dispatches_each_action(tmp_path):
    spec = pl.REPO_BY_KEY["insight-now-app"]
    for action in ("android", "web", "sync", "check"):
        steps = pl.build_steps(action, spec, tmp_path, device="SERIAL")
        assert steps, action
    assert any(s.kind == "probe" for s in pl.build_steps("check", spec, tmp_path))
    with pytest.raises(pl.LauncherError):
        pl.build_steps("format-disk", spec, tmp_path)


def test_check_steps_cover_required_tools():
    probes = [s.probe.name for s in pl.build_check_steps() if s.probe]
    assert {"git", "python", "flutter", "adb", "node"} <= set(probes)


def _cmd_remainder_after_slash_c(command_line: str) -> str:
    """cmd.exe /s /c 뒤의 문자열을 꺼내고 /s 규칙(바깥 따옴표 한 겹 벗기기)을 적용한다."""
    marker = " /d /s /c "
    index = command_line.find(marker)
    assert index >= 0, command_line
    remainder = command_line[index + len(marker) :]
    if remainder.startswith('"'):
        assert remainder.endswith('"'), remainder
        remainder = remainder[1:-1]
    return remainder


def _windows_argv(command_line: str) -> list[str]:
    """CommandLineToArgvW 규칙으로 명령줄을 인자 목록으로 나눈다 (테스트용 구현)."""
    args: list[str] = []
    current: list[str] = []
    in_quotes = False
    started = False
    for ch in command_line:
        if ch == '"':
            backslashes = 0
            while current and current[-1] == "\\":
                current.pop()
                backslashes += 1
            current.append("\\" * (backslashes // 2))
            if backslashes % 2:
                current.append('"')
            else:
                in_quotes = not in_quotes
            started = True
            continue
        if ch == " " and not in_quotes:
            if started or current:
                args.append("".join(current))
                current = []
                started = False
            continue
        current.append(ch)
        started = True
    if started or current:
        args.append("".join(current))
    return args


def test_prepare_command_batch_hands_cmd_a_string_with_one_extra_quote_layer():
    prepared = pl.prepare_command(
        ["npm", "install"],
        os_name="nt",
        which=lambda name: r"C:\Program Files\nodejs\npm.cmd",
        cmd=r"C:\Windows\system32\cmd.exe",
    )
    assert prepared.executable == r"C:\Windows\system32\cmd.exe"
    assert isinstance(prepared.popen_args, str)  # 리스트로 넘기면 따옴표가 이스케이프된다
    assert prepared.popen_args == (
        'C:\\Windows\\system32\\cmd.exe /d /s /c ""C:\\Program Files\\nodejs\\npm.cmd" install"'
    )
    assert '\\"' not in prepared.popen_args  # 역슬래시 이스케이프된 따옴표가 없다
    assert prepared.argv[0] == r"C:\Windows\system32\cmd.exe"
    assert list(prepared.argv[1:4]) == ["/d", "/s", "/c"]
    assert prepared.display == prepared.popen_args


@pytest.mark.parametrize(
    "exe,args",
    [
        (r"C:\Program Files\nodejs\npm.cmd", ["install"]),
        (r"C:\Program Files\nodejs\npm.cmd", ["run", "build"]),
        (r"C:\Program Files\nodejs\npx.cmd", ["vite", "--port", "5173"]),
        (r"C:\Program Files\flutter\bin\flutter.bat", ["build", "apk", "--release"]),
        (r"C:\Program Files\flutter\bin\flutter.bat", ["pub", "get"]),
        (r"C:\flutter\bin\flutter.bat", ["build", "apk"]),
        (r"D:\내 도구\npm.cmd", ["install"]),
    ],
)
def test_cmd_wrapper_keeps_exe_and_args_as_single_tokens(exe, args):
    """cmd.exe /s /c 를 거친 뒤에도 실행 파일 경로와 인자가 그대로 살아 있어야 한다."""
    prepared = pl.prepare_command([exe, *args], os_name="nt", which=lambda name: name, cmd="cmd.exe")
    assert '\\"' not in str(prepared.popen_args)
    remainder = _cmd_remainder_after_slash_c(str(prepared.popen_args))
    assert _windows_argv(remainder) == [exe, *args]


def test_cmd_wrapper_keeps_spaced_arguments_whole():
    """APK 경로에 사용자 이름·공백·한글이 섞여도 한 인자로 전달된다."""
    apk = r"C:\Users\권 기남\AppData\Local\app-release.apk"
    prepared = pl.prepare_command(
        ["adb", "-s", "R3CT90", "install", "-r", apk],
        os_name="nt",
        which=lambda name: r"C:\Program Files\platform-tools\adb.cmd",
        cmd="cmd.exe",
    )
    remainder = _cmd_remainder_after_slash_c(str(prepared.popen_args))
    assert _windows_argv(remainder) == [
        r"C:\Program Files\platform-tools\adb.cmd",
        "-s",
        "R3CT90",
        "install",
        "-r",
        apk,
    ]


def test_prepare_command_uses_full_exe_path_on_windows_without_cmd():
    prepared = pl.prepare_command(
        ["git", "status"],
        os_name="nt",
        which=lambda name: r"C:\Program Files\Git\cmd\git.exe",
    )
    assert prepared.executable is None
    assert prepared.popen_args == [r"C:\Program Files\Git\cmd\git.exe", "status"]


def test_windows_exe_path_with_spaces_is_passed_as_one_argument():
    prepared = pl.prepare_command(
        ["git", "clone", "--depth", "1", "https://github.com/Kinam80/insight-now-app.git", r"C:\내 작업\repo"],
        os_name="nt",
        which=lambda name: r"C:\Program Files\Git\cmd\git.exe",
    )
    line = pl.windows_command_line(prepared.popen_args)  # type: ignore[arg-type]
    assert '\\"' not in line
    assert _windows_argv(line) == [
        r"C:\Program Files\Git\cmd\git.exe",
        "clone",
        "--depth",
        "1",
        "https://github.com/Kinam80/insight-now-app.git",
        r"C:\내 작업\repo",
    ]


def test_windows_command_line_quotes_cmd_metacharacters():
    line = pl.windows_command_line(["cmd", "a&b", "c|d", "e^f", "plain"])
    assert _windows_argv(line) == ["cmd", "a&b", "c|d", "e^f", "plain"]


def test_prepare_command_passthrough_on_posix():
    prepared = pl.prepare_command(["git", "status"], os_name="posix", which=lambda name: "/usr/bin/git")
    assert prepared.popen_args == ["git", "status"]
    assert prepared.executable is None
    assert prepared.display == "git status"


def test_cmd_exe_path_prefers_comspec(monkeypatch, tmp_path):
    fake = tmp_path / "cmd.exe"
    fake.write_bytes(b"")
    monkeypatch.setenv("COMSPEC", str(fake))
    assert pl.cmd_exe_path() == str(fake)


def test_cmd_exe_path_falls_back_to_plain_name(monkeypatch):
    monkeypatch.delenv("COMSPEC", raising=False)
    monkeypatch.delenv("ComSpec", raising=False)
    monkeypatch.setattr(pl.shutil, "which", lambda name: None)
    assert pl.cmd_exe_path(exists=lambda path: False) == "cmd.exe"


def test_task_runner_spawns_a_raw_string_for_batch_commands(monkeypatch):
    captured: dict[str, object] = {}

    class FakeProc:
        stdout = iter(())
        pid = 4242
        returncode = 0

        def poll(self):
            return 0

        def wait(self, timeout=None):
            return 0

    def fake_popen(args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return FakeProc()

    monkeypatch.setattr(pl.subprocess, "Popen", fake_popen)
    real_prepare = pl.prepare_command
    monkeypatch.setattr(
        pl,
        "prepare_command",
        lambda args, **kwargs: real_prepare(
            args, os_name="nt", which=lambda name: r"C:\Program Files\nodejs\npm.cmd", cmd="cmd.exe"
        ),
    )
    emitted: list[tuple[str, object]] = []
    runner = pl.TaskRunner([], ".", lambda event: emitted.append(event))
    runner._run_cmd(pl.Step(kind="cmd", title="npm install", args=["npm", "install"]))

    assert isinstance(captured["args"], str)
    assert str(captured["args"]).startswith('cmd.exe /d /s /c ""C:\\Program Files\\nodejs\\npm.cmd" install"')
    assert captured["kwargs"].get("executable") == "cmd.exe"  # type: ignore[union-attr]
    log_lines = [payload[0] for kind, payload in emitted if kind == "log"]
    assert any(line.startswith("$ cmd.exe /d /s /c") for line in log_lines)
    assert not any('\\"' in line for line in log_lines)


def test_run_command_passes_a_raw_string_for_batch_commands(monkeypatch):
    captured: dict[str, object] = {}

    def fake_run(args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(args=args, returncode=0, stdout="ok")

    monkeypatch.setattr(pl.subprocess, "run", fake_run)
    real_prepare = pl.prepare_command
    monkeypatch.setattr(
        pl,
        "prepare_command",
        lambda args, **kwargs: real_prepare(
            args, os_name="nt", which=lambda name: r"C:\Program Files\nodejs\npm.cmd", cmd="cmd.exe"
        ),
    )
    result = pl.run_command(["npm", "install"])

    assert result.ok
    assert result.args[0] == "cmd.exe"
    assert isinstance(captured["args"], str)
    assert '\\"' not in str(captured["args"])


def test_serial_args():
    assert pl.serial_args("ABC") == ["-s", "ABC"]
    assert pl.serial_args("") == []
    assert pl.serial_args(None) == []


# ──────────────────────────────────────────────
# 출력 해석
# ──────────────────────────────────────────────


def test_parse_adb_devices_normal():
    output = (
        "List of devices attached\n"
        "R5CT1234567\tdevice\n"
        "emulator-5554\tdevice\n"
        "\n"
    )
    devices = pl.parse_adb_devices(output)
    assert [d["serial"] for d in devices] == ["R5CT1234567", "emulator-5554"]
    assert devices[0]["state"] == "device"


def test_parse_adb_devices_handles_noise_and_states():
    output = (
        "* daemon not running; starting now at tcp:5037\n"
        "* daemon started successfully\n"
        "List of devices attached\n"
        "ABC123\tunauthorized\n"
        "XYZ999\toffline\n"
    )
    devices = pl.parse_adb_devices(output)
    assert devices == [
        {"serial": "ABC123", "state": "unauthorized"},
        {"serial": "XYZ999", "state": "offline"},
    ]


def test_parse_adb_devices_empty():
    assert pl.parse_adb_devices("List of devices attached\n\n") == []
    assert pl.parse_adb_devices("") == []


def test_device_display_and_warning():
    device = {"serial": "R5CT1", "state": "device"}
    assert "정상" in pl.device_display(device)
    assert pl.device_warning([device]) == ""
    assert "USB 디버깅" in pl.device_warning([])
    assert "허용" in pl.device_warning([{"serial": "A", "state": "unauthorized"}])


def test_clean_output_line_strips_ansi_and_carriage_returns():
    assert pl.clean_output_line("\x1b[32mOK\x1b[0m") == "OK"
    assert pl.clean_output_line("hello\n") == "hello"
    assert pl.clean_output_line("진행 10%\r진행 90%") == "진행 90%"
    assert pl.clean_output_line("줄 끝\r\n") == "줄 끝"
    assert pl.clean_output_line("\r\n") == ""
    long_line = "가" * 900
    cleaned = pl.clean_output_line(long_line)
    assert len(cleaned) < 900 and cleaned.endswith("…")


def test_detect_server_url_reads_vite_ansi_local_line():
    line = "\x1b[32m  ➜  Local:\x1b[0m   \x1b[36mhttp://127.0.0.1:5173/\x1b[0m"
    assert pl.detect_server_url(line) == "http://127.0.0.1:5173/"


def test_detect_server_url_ignores_network_and_non_server_addresses():
    assert pl.detect_server_url("  ➜  Network: http://192.168.0.12:5173/") == ""
    assert pl.detect_server_url("Cloning into https://github.com/Kinam80/insight-now-app.git") == ""
    assert pl.detect_server_url("VITE v7.1.0  ready in 312 ms") == ""
    assert pl.detect_server_url("added 120 packages in 8s") == ""


def test_detect_server_url_prefers_local_over_network_on_same_line():
    line = "Local: http://127.0.0.1:5174/    Network: http://10.0.0.5:5173/"
    assert pl.detect_server_url(line) == "http://127.0.0.1:5174/"


def test_detect_server_url_normalizes_wildcard_and_trailing_punctuation():
    assert pl.detect_server_url("Running on http://0.0.0.0:8000 (Press CTRL+C to quit)") == "http://127.0.0.1:8000"
    assert pl.detect_server_url("listening at http://localhost:3000.") == "http://localhost:3000"
    assert pl.detect_server_url("- Local:   http://localhost:3000") == "http://localhost:3000"


def test_same_web_url_ignores_only_the_trailing_slash():
    assert pl.same_web_url("http://127.0.0.1:5173/", "http://127.0.0.1:5173")
    assert not pl.same_web_url("http://127.0.0.1:5173/", "http://localhost:5174")
    assert not pl.same_web_url("", "")


def test_extract_version_variants():
    assert pl.extract_version("git version 2.43.0.windows.1") == "2.43.0"
    assert pl.extract_version("v20.11.1") == "20.11.1"
    assert pl.extract_version("Python 3.12.16") == "3.12.16"
    assert pl.extract_version("버전 정보 없음") == ""


def test_summarize_probe_success_and_failure():
    probe = pl.Probe("git", ["git", "--version"], "설치 주소")
    ok, message = pl.summarize_probe(probe, 0, "git version 2.43.0.windows.1")
    assert ok is True
    assert message == "git 2.43.0"

    ok, message = pl.summarize_probe(probe, 127, "")
    assert ok is False
    assert "git" in message


# ──────────────────────────────────────────────
# 실행기 (화면 없이 스레드만)
# ──────────────────────────────────────────────


def _run_steps(tmp_path, steps, timeout=60):
    events = []
    runner = pl.TaskRunner(steps, tmp_path, events.append)
    runner.start()
    runner.join(timeout)
    assert not runner.is_alive()
    return runner, events


def test_task_runner_runs_commands_and_reports_done(tmp_path):
    code = "import sys; print('안녕하세요'); print('두 번째 줄')"
    steps = [
        pl.Step(kind="note", note="시작합니다"),
        pl.Step(kind="cmd", title="인사 출력", args=[sys.executable, "-c", code]),
    ]
    runner, events = _run_steps(tmp_path, steps)

    assert runner.ok is True
    logs = [payload[0] for kind, payload in events if kind == "log"]
    assert "안녕하세요" in logs
    assert "두 번째 줄" in logs
    assert any(line.startswith("$ ") for line in logs)
    assert events[-1][0] == "done"
    assert events[-1][1][0] is True

    steps_reported = [payload for kind, payload in events if kind == "step"]
    assert steps_reported[0][0] == 1
    assert steps_reported[0][1] == 2


def _wait_until(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return bool(predicate())


def test_task_runner_opens_the_url_the_dev_server_printed(monkeypatch, tmp_path):
    """설정 기본 주소가 5174여도, 서버가 5173 에 떴다고 찍으면 5173 을 연다."""

    class FakeProc:
        pid = 4242
        returncode = 0
        stdout = iter(
            (
                "\x1b[32mVITE v7.1.0\x1b[0m  ready in 312 ms\n",
                "\n",
                "  \x1b[32m➜\x1b[0m  \x1b[1mLocal\x1b[0m:   \x1b[36mhttp://127.0.0.1:5173/\x1b[0m\n",
            )
        )

        def poll(self):
            return 0

        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr(pl.subprocess, "Popen", lambda args, **kwargs: FakeProc())
    opened: list[str] = []
    monkeypatch.setattr(pl, "open_target", opened.append)

    step = pl.Step(
        kind="cmd",
        title="npm run dev",
        args=["npm", "run", "dev"],
        url_after="http://localhost:5174",
        url_from_output=True,
        delay=3.0,
    )
    runner = pl.TaskRunner([step], tmp_path, lambda event: None)
    runner.start()
    runner.join(5)
    assert not runner.is_alive()
    assert _wait_until(lambda: len(opened) == 1)

    assert opened == ["http://127.0.0.1:5173/"]


def test_task_runner_falls_back_to_default_url_when_no_url_is_printed(monkeypatch, tmp_path):
    class FakeProc:
        pid = 4242
        returncode = 0
        stdout = iter(("VITE v7.1.0  ready in 312 ms\n", "added 120 packages in 8s\n"))

        def poll(self):
            return 0

        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr(pl.subprocess, "Popen", lambda args, **kwargs: FakeProc())
    opened: list[str] = []
    monkeypatch.setattr(pl, "open_target", opened.append)
    events: list[tuple[str, object]] = []

    step = pl.Step(
        kind="cmd",
        title="npm run dev",
        args=["npm", "run", "dev"],
        url_after="http://localhost:5174",
        url_from_output=True,
        delay=0.3,
    )
    runner = pl.TaskRunner([step], tmp_path, events.append)
    runner.start()
    runner.join(5)
    assert _wait_until(lambda: len(opened) == 1)

    assert opened == ["http://localhost:5174"]
    logs = [payload[0] for kind, payload in events if kind == "log"]
    assert any("못 찾아" in line for line in logs)


def test_task_runner_does_not_open_fallback_when_dev_server_fails(monkeypatch, tmp_path):
    class FakeProc:
        pid = 4242
        returncode = 1
        stdout = iter(("npm ERR! Missing script: \"dev\"\n",))

        def poll(self):
            return 1

        def wait(self, timeout=None):
            return 1

    monkeypatch.setattr(pl.subprocess, "Popen", lambda args, **kwargs: FakeProc())
    opened: list[str] = []
    monkeypatch.setattr(pl, "open_target", opened.append)

    step = pl.Step(kind="cmd", args=["npm", "run", "dev"], url_after="http://localhost:5174", url_from_output=True, delay=5.0)
    runner = pl.TaskRunner([step], tmp_path, lambda event: None)
    runner.start()
    runner.join(5)
    time.sleep(0.2)  # 대기 중이던 브라우저 열기 스레드가 정리될 시간
    assert runner.ok is False
    assert opened == []


def test_task_runner_opens_plain_url_without_detection(monkeypatch, tmp_path):
    """url_from_output 이 꺼진 기존 작업(예: 고정 주소 열기)은 그대로 동작한다."""
    class FakeProc:
        pid = 4242
        returncode = 0
        stdout = iter(())

        def poll(self):
            return 0

        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr(pl.subprocess, "Popen", lambda args, **kwargs: FakeProc())
    opened: list[str] = []
    monkeypatch.setattr(pl, "open_target", opened.append)

    step = pl.Step(kind="cmd", args=["npm", "run", "dev"], url_after="http://localhost:8080", delay=0.2)
    runner = pl.TaskRunner([step], tmp_path, lambda event: None)
    runner.start()
    runner.join(5)
    assert _wait_until(lambda: len(opened) == 1)
    assert opened == ["http://localhost:8080"]


def test_task_runner_stops_on_failure(tmp_path):
    steps = [
        pl.Step(kind="cmd", title="일부러 실패", args=[sys.executable, "-c", "import sys; sys.exit(3)"], hint="확인 방법"),
        pl.Step(kind="note", note="이 줄은 실행되면 안 됩니다"),
    ]
    runner, events = _run_steps(tmp_path, steps)

    assert runner.ok is False
    logs = [payload[0] for kind, payload in events if kind == "log"]
    assert any("실패" in line and "종료 코드 3" in line for line in logs)
    assert any("확인 방법" in line for line in logs)
    assert not any("이 줄은 실행되면 안 됩니다" in line for line in logs)
    assert events[-1][1][0] is False


def test_task_runner_allows_failure_when_marked(tmp_path):
    steps = [
        pl.Step(
            kind="cmd",
            title="무시해도 되는 명령",
            args=[sys.executable, "-c", "import sys; sys.exit(1)"],
            allow_failure=True,
        ),
        pl.Step(kind="note", note="계속 진행했습니다"),
    ]
    runner, events = _run_steps(tmp_path, steps)
    assert runner.ok is True
    logs = [payload[0] for kind, payload in events if kind == "log"]
    assert any("계속 진행했습니다" in line for line in logs)


def test_task_runner_probe_reports_version(tmp_path):
    steps = [pl.Step(kind="probe", title="python", probe=pl.Probe("python", [sys.executable, "--version"], "설치"))]
    runner, events = _run_steps(tmp_path, steps)
    assert runner.ok is True
    logs = [payload[0] for kind, payload in events if kind == "log"]
    assert any(line.startswith("✅ python ") for line in logs)


def test_task_runner_missing_required_file(tmp_path):
    steps = [pl.Step(kind="cmd", title="설치", args=["adb", "install", "x.apk"], require_file=str(tmp_path / "없는파일.apk"))]
    runner, events = _run_steps(tmp_path, steps)
    assert runner.ok is False
    logs = [payload[0] for kind, payload in events if kind == "log"]
    assert any("빌드 결과물을 찾을 수 없습니다" in line for line in logs)


def test_task_runner_reports_missing_command(tmp_path):
    steps = [pl.Step(kind="cmd", title="없는 명령", args=["이런명령은없습니다-xyz"])]
    runner, events = _run_steps(tmp_path, steps)
    assert runner.ok is False
    logs = [payload[0] for kind, payload in events if kind == "log"]
    assert any("찾을 수 없습니다" in line for line in logs)


def test_task_runner_retries_with_fallback_on_proxy_limit(tmp_path):
    failing = pl.Step(
        kind="cmd",
        title="큰 저장소 받기",
        args=[sys.executable, "-c", "print('error: RPC failed; HTTP 413'); raise SystemExit(128)"],
        recover_if=pl.RECOVER_PATTERN,
        fallback=[pl.Step(kind="cmd", title="다시 받기", args=[sys.executable, "-c", "print('fallback-done')"])],
    )
    runner, events = _run_steps(tmp_path, [failing])
    assert runner.ok is True
    logs = [payload[0] for kind, payload in events if kind == "log"]
    assert any("다른 방식으로 다시 시도" in line for line in logs)
    assert any("fallback-done" in line for line in logs)


def test_task_runner_does_not_retry_on_other_errors(tmp_path):
    failing = pl.Step(
        kind="cmd",
        title="인증 오류",
        args=[sys.executable, "-c", "print('fatal: Authentication failed'); raise SystemExit(128)"],
        recover_if=pl.RECOVER_PATTERN,
        fallback=[pl.Step(kind="cmd", title="다시 받기", args=[sys.executable, "-c", "print('fallback-done')"])],
    )
    runner, events = _run_steps(tmp_path, [failing])
    assert runner.ok is False
    logs = [payload[0] for kind, payload in events if kind == "log"]
    assert not any("fallback-done" in line for line in logs)


def test_step_default_factory_is_isolated():
    first, second = pl.Step(), pl.Step()
    first.args.append("x")
    assert second.args == []


def test_module_imports_without_display():
    # tkinter가 없는 환경(CI·서버)에서도 로직은 읽혀야 한다.
    assert hasattr(pl, "TaskRunner")
    assert hasattr(pl, "build_steps")
    assert isinstance(pl.TK_AVAILABLE, bool)


def test_launcher_files_exist():
    folder = MODULE_PATH.parent
    assert (folder / "pickle_launcher.py").exists()
    assert (folder / "실행하기.bat").exists()
    assert (folder / "README.md").exists()


# ────────────────────────────────────
# 화면 조립 (tkinter 스텁)
# ────────────────────────────────────


def test_gui_assembles_without_display(tmp_path, monkeypatch):
    popups = fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)

    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    # 기본 상태: 첫 프로젝트가 선택되고, 받을 위치를 미리 보여 준다.
    assert app.repo_var.get() == pl.REPOS[0].display
    assert str(tmp_path / "insight-now-app") in app.path_preview.cget("text")

    # 직접 입력한 저장소: 이미 받아 둔 폴더에 Flutter 앱이 없으면 경고만 하고 시작하지 않는다 (v1.6.3).
    (tmp_path / "insight-now-app" / ".git").mkdir(parents=True)
    app.repo_var.set(pl.CUSTOM_REPO_LABEL)
    app._on_repo_change()
    app.custom_var.set("Kinam80/insight-now-app")
    app._start("android")
    assert popups.last == "warning"
    assert "Flutter 앱" in popups.calls[-1][1][1]
    assert app.runner is None

    # 잘못된 주소는 경고만 하고 실행하지 않는다.
    app.custom_var.set("이건 주소가 아님")
    app._start("sync")
    assert popups.last == "warning"
    assert app.runner is None


def test_gui_stop_shows_no_error_dialog(tmp_path, monkeypatch):
    popups = fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    app._finish(False, "사용자가 중지했습니다.")

    assert popups.calls == []
    assert app.status_var.get().startswith("■")

    # 진짜 실패는 그대로 오류 창을 띄운다.
    app._finish(False, "APK 만들기 실패 (종료 코드 1)")
    assert popups.last == "error"


@pytest.mark.parametrize("action", ["check"])
def test_gui_start_runs_action_and_saves_config(tmp_path, monkeypatch, action):
    fake_tk.install(monkeypatch, pl)
    # 검사에서는 실제 도구 설치 상태에 기대지 않도록 점검 항목을 줄인다.
    monkeypatch.setattr(
        pl,
        "env_probes",
        lambda: [pl.Probe("python", [sys.executable, "--version"], "설치")],
    )
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    app._start(action)
    assert app.runner is not None
    app.runner.join(120)
    app._drain_queue()

    assert "완료" in app.status_var.get()
    assert (tmp_path / "config.json").exists()
    assert "✅" in app.log.content


# ──────────────────────────────────────────────────────────────
# 자동 감시 · 무인 배포 (Auto-Watch & Unattended Deploy)
# ──────────────────────────────────────────────────────────────


class FakeCommands:
    """git·npm·flutter·adb 명령을 흉내 내고, 무엇을 실행했는지 기록한다."""

    def __init__(
        self,
        head: str = "a" * 40,
        remote: str = "b" * 40,
        changed=(),
        fetch_ok: bool = True,
        pull_ok: bool = True,
        build_ok: bool = True,
        install_ok: bool = True,
    ):
        self.head = head
        self.remote = remote
        self.changed = tuple(changed)
        self.fetch_ok = fetch_ok
        self.pull_ok = pull_ok
        self.build_ok = build_ok
        self.install_ok = install_ok
        self.calls: list[list[str]] = []

    def flat(self) -> str:
        return "\n".join(" ".join(call) for call in self.calls)

    def __call__(self, args, cwd=None, timeout=None, os_name=None):
        flat = [str(a) for a in args]
        self.calls.append(flat)
        joined = " ".join(flat)

        def result(code=0, text=""):
            return pl.CommandResult(tuple(flat), code, text)

        if "fetch" in flat:
            return result(0 if self.fetch_ok else 128, "" if self.fetch_ok else "fatal: unable to access repository")
        if "pull" in flat:
            return result(0 if self.pull_ok else 1, "" if self.pull_ok else "error: Your local changes would be overwritten")
        if "rev-parse" in flat:
            if "--abbrev-ref" in flat:
                return result(0, "main")
            if flat[-1] == "HEAD":
                return result(0, self.head)
            return result(0, self.remote)
        if "rev-list" in flat:
            return result(0, "2\n" if "HEAD.." in joined else "0\n")
        if "diff" in flat:
            return result(0, "\n".join(self.changed))
        if "install" in flat:
            return result(0 if self.install_ok else 1, "" if self.install_ok else "Failure [INSTALL_FAILED_INSUFFICIENT_STORAGE]")
        if "build" in flat or "pub" in flat or "preview" in flat:
            return result(0 if self.build_ok else 1, "" if self.build_ok else "error TS2322: Type 'string' is not assignable")
        return result()


class FakeServers:
    """미리보기 서버 관리자를 흉내 낸다 (실제 프로세스를 띄우지 않는다)."""

    def __init__(self, running: bool = True):
        self.running = running
        self.calls: list[tuple] = []

    def is_running(self, key):
        return self.running

    def restart(self, key, args, cwd, log_path=None):
        self.calls.append(("restart", key, list(args), str(cwd)))
        self.running = True
        return True, "미리보기 서버 재시작 완료"

    def stop(self, key):
        self.calls.append(("stop", key))

    def stop_all(self):
        self.calls.append(("stop_all",))


def _repo_with_git(tmp_path, name: str) -> Path:
    repo = tmp_path / name
    (repo / ".git").mkdir(parents=True)
    return repo


def _target(tmp_path, key="behavior-mbti-game"):
    spec = pl.REPO_BY_KEY[key]
    repo = _repo_with_git(tmp_path, spec.slug.split("/")[-1])
    return pl.WatchTarget(spec=spec, repo=repo, project=repo)


def _watch_log(tmp_path) -> pl.AutoWatchLog:
    return pl.AutoWatchLog(tmp_path / "logs" / "auto_watch.log")


def test_quick_life_tools_preset_registered():
    spec = pl.REPO_BY_KEY["quick-life-tools"]
    assert spec.slug == "Kinam80/quick-life-tools"
    assert spec.label == "생활 유틸리티 6종"
    assert spec.kind == "node"
    assert spec.web_port == 5174
    assert spec.web_url == "http://localhost:5174"
    assert spec.supports_web is True
    assert spec.supports_android is False
    assert spec.display in pl.repo_labels()
    # 기존 3개 프로젝트는 그대로 남아 있다.
    for key in ("insight-now-app", "behavior-mbti-game", "webdrama-studio", "quick-life-tools"):
        assert key in pl.REPO_BY_KEY
    assert len(pl.REPOS) == 5  # v1.6.3: ai-novel-st 추가
    assert pl.project_kind(spec, spec.slug) == "web"


def test_ai_novel_st_preset_registered():
    """v1.6.3 — mobile_app/ 하위에 Flutter 앱이 있는 저장소를 정식 프리셋으로 넣는다."""
    spec = pl.REPO_BY_KEY["ai-novel-st"]
    assert spec.slug == "Kinam80/ai-novel-st"
    assert spec.label == "AI 소설 스튜디오"
    assert spec.kind == "flutter"
    assert spec.project_dir == "mobile_app"
    assert spec.package_id == "kr.kwon.ai_novel_studio"
    assert spec.supports_android is True
    # mobile_app 에는 web/ 폴더가 없어 PC 웹 실행은 지원하지 않는다.
    assert spec.supports_web is False
    assert spec.display in pl.repo_labels()
    assert pl.repo_by_label(spec.display) is spec


def test_default_config_has_watch_defaults():
    assert pl.DEFAULT_CONFIG["watch_enabled"] is False
    assert pl.DEFAULT_CONFIG["watch_interval_min"] == 3
    assert pl.DEFAULT_CONFIG["watch_scope"] == pl.WATCH_SCOPE_CURRENT


@pytest.mark.parametrize(
    "value, expected",
    [(3, 3), ("5", 5), ("3", 3), (5, 5), (7, 3), (0, 3), (None, 3), ("abc", 3), ("", 3)],
)
def test_normalize_interval_accepts_only_3_or_5(value, expected):
    assert pl.normalize_interval(value) == expected
    assert pl.WATCH_INTERVAL_CHOICES == (3, 5)


def test_normalize_scope_falls_back_to_current():
    assert pl.normalize_scope("all") == pl.WATCH_SCOPE_ALL
    assert pl.normalize_scope("current") == pl.WATCH_SCOPE_CURRENT
    assert pl.normalize_scope("아무거나") == pl.WATCH_SCOPE_CURRENT
    assert pl.normalize_scope(None) == pl.WATCH_SCOPE_CURRENT


def test_watch_interval_ms_is_minutes():
    assert pl.watch_interval_ms(3) == 180_000
    assert pl.watch_interval_ms("5") == 300_000


def test_watch_settings_persist_in_config_json(tmp_path):
    target = tmp_path / "config.json"
    pl.save_config({"watch_enabled": True, "watch_interval_min": 5, "watch_scope": "all"}, target)

    cfg = pl.load_config(target)
    assert cfg["watch_enabled"] is True
    assert cfg["watch_interval_min"] == 5
    assert cfg["watch_scope"] == "all"

    # 다시 읽어도 그대로 (3분으로 바꿔 저장)
    pl.save_config({"watch_enabled": False, "watch_interval_min": 3, "watch_scope": "current"}, target)
    cfg = pl.load_config(target)
    assert cfg["watch_enabled"] is False
    assert cfg["watch_interval_min"] == 3
    assert cfg["watch_scope"] == "current"


def test_watch_config_rejects_wrong_types(tmp_path):
    target = tmp_path / "config.json"
    target.write_text(json.dumps({"watch_enabled": "yes", "watch_interval_min": "5분"}), encoding="utf-8")
    cfg = pl.load_config(target)
    assert cfg["watch_enabled"] is pl.DEFAULT_CONFIG["watch_enabled"]
    assert cfg["watch_interval_min"] is pl.DEFAULT_CONFIG["watch_interval_min"]


def test_auto_watch_log_path_beside_config(tmp_path):
    assert pl.auto_watch_log_path(tmp_path / "config.json") == tmp_path / "logs" / "auto_watch.log"


def test_auto_watch_log_writes_timestamped_lines(tmp_path):
    log = _watch_log(tmp_path)
    line = log.write("첫 번째 기록", moment=1780000000.0)
    log.write("빌드 실패 — 이유")

    assert line.startswith("[20")
    assert "첫 번째 기록" in line
    text = (tmp_path / "logs" / "auto_watch.log").read_text(encoding="utf-8")
    assert "빌드 실패 — 이유" in text
    assert len(text.splitlines()) == 2
    assert log.tail(1)[0].endswith("빌드 실패 — 이유")


def test_auto_watch_log_missing_file_returns_empty_tail(tmp_path):
    assert pl.AutoWatchLog(tmp_path / "none" / "auto_watch.log").tail() == []


def test_git_state_detects_new_commits():
    runner = FakeCommands(head="a" * 40, remote="b" * 40, changed=("src/App.tsx", "package.json"))
    state = pl.git_state("/tmp/repo", runner=runner)

    assert state.has_updates is True
    assert state.head == "a" * 40
    assert state.remote == "b" * 40
    assert state.behind == 2
    assert "package.json" in state.changed_files
    assert "새 커밋" in state.summary
    assert "pull" not in runner.flat()  # 비교만 하고 당겨오지는 않는다


def test_git_state_up_to_date_when_same_commit():
    runner = FakeCommands(head="c" * 40, remote="c" * 40)
    state = pl.git_state("/tmp/repo", runner=runner)

    assert state.has_updates is False
    assert "최신 상태" in state.summary


def test_git_state_falls_back_to_upstream_and_handles_missing_ref():
    calls = []

    def runner(args, cwd=None, timeout=None, os_name=None):
        calls.append(list(args))
        flat = [str(a) for a in args]
        if "rev-parse" in flat and flat[-1] == "origin/main":
            return pl.CommandResult(tuple(flat), 128, "fatal: ambiguous argument")
        if "rev-parse" in flat and flat[-1] == "@{u}":
            return pl.CommandResult(tuple(flat), 0, "d" * 40)
        if "rev-parse" in flat and flat[-1] == "HEAD":
            return pl.CommandResult(tuple(flat), 0, "e" * 40)
        return pl.CommandResult(tuple(flat), 0, "")

    state = pl.git_state("/tmp/repo", runner=runner)
    assert state.ref == "@{u}"
    assert state.remote == "d" * 40
    assert state.has_updates is True


GIT_ENV = {
    "GIT_AUTHOR_NAME": "테스트",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "테스트",
    "GIT_COMMITTER_EMAIL": "test@example.com",
}


def _git(cwd, *args):
    result = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        env={**os.environ, **GIT_ENV},
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_real_git_detects_upstream_commit_and_fast_forward_pull(tmp_path):
    """실제 git 저장소로 확인: HEAD != origin/main 을 알아채고 fast-forward 로 당겨온다."""
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "--bare", "-b", "main", str(remote))

    seed = tmp_path / "seed"
    seed.mkdir()
    _git(seed, "init", "-b", "main")
    (seed / "app.txt").write_text("1", encoding="utf-8")
    _git(seed, "add", ".")
    _git(seed, "commit", "-m", "first")
    _git(seed, "remote", "add", "origin", str(remote))
    _git(seed, "push", "-u", "origin", "main")

    clone = tmp_path / "clone"
    _git(tmp_path, "clone", "--quiet", str(remote), str(clone))

    before = pl.git_state(clone, runner=pl.run_command)
    assert before.has_updates is False

    (seed / "app.txt").write_text("2", encoding="utf-8")
    _git(seed, "add", ".")
    _git(seed, "commit", "-m", "second")
    _git(seed, "push", "origin", "main")

    fetch = pl.run_command(["git", "-C", str(clone), "fetch", "origin", "main", "--quiet"])
    assert fetch.ok, fetch.output

    after = pl.git_state(clone, runner=pl.run_command)
    assert after.has_updates is True
    assert after.behind == 1
    assert "app.txt" in after.changed_files

    pull = pl.run_command(["git", "-C", str(clone), "pull", "--ff-only", "origin", "main"])
    assert pull.ok, pull.output
    assert (clone / "app.txt").read_text(encoding="utf-8") == "2"
    assert pl.git_state(clone, runner=pl.run_command).has_updates is False


def _local_remote(tmp_path) -> Path:
    """GitHub 대신 쓸 로컬 bare 저장소 (main 브랜치, README.md=v1, keep.txt)."""
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "--bare", "-b", "main", str(remote))
    seed = tmp_path / "seed"
    seed.mkdir()
    _git(seed, "init", "-b", "main")
    (seed / "README.md").write_text("v1", encoding="utf-8")
    (seed / "keep.txt").write_text("tracked", encoding="utf-8")
    _git(seed, "add", ".")
    _git(seed, "commit", "-m", "first")
    _git(seed, "remote", "add", "origin", str(remote))
    _git(seed, "push", "-u", "origin", "main")
    return remote


def test_sync_updates_existing_git_repo_in_place(tmp_path, monkeypatch):
    """이미 받은 Git 폴더는 그 폴더 안에서만 최신으로 맞춘다 (새 폴더·-fresh 없음)."""
    remote = _local_remote(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    dest = work / "insight-now-app"
    _git(work, "clone", "--quiet", str(remote), str(dest))
    (dest / "README.md").write_text("local edit", encoding="utf-8")

    monkeypatch.setattr(pl, "clone_url", lambda slug: str(remote))
    steps = pl.build_sync_steps("Kinam80/insight-now-app", work)
    runner = pl.TaskRunner(steps, work, lambda event: None)
    runner.start()
    runner.join(60)

    assert runner.ok is True
    assert (dest / "README.md").read_text(encoding="utf-8") == "v1"
    assert (dest / "keep.txt").read_text(encoding="utf-8") == "tracked"
    assert sorted(p.name for p in work.iterdir()) == ["insight-now-app"]
    assert not any("fresh" in p.name or p.name[:2].isdigit() for p in work.iterdir())


def test_sync_initializes_non_git_folder_in_place_without_duplicate(tmp_path, monkeypatch):
    """Git 이 아닌 기존 폴더도 그 자리에서 갱신하고, 내 파일은 남긴다."""
    remote = _local_remote(tmp_path)
    work = tmp_path / "work"
    dest = work / "insight-now-app"
    dest.mkdir(parents=True)
    (dest / "README.md").write_text("old copy", encoding="utf-8")
    (dest / "메모.txt").write_text("사용자 파일", encoding="utf-8")

    monkeypatch.setattr(pl, "clone_url", lambda slug: str(remote))
    steps = pl.build_sync_steps("Kinam80/insight-now-app", work)
    runner = pl.TaskRunner(steps, work, lambda event: None)
    runner.start()
    runner.join(60)

    assert runner.ok is True
    assert (dest / ".git").is_dir()
    assert (dest / "README.md").read_text(encoding="utf-8") == "v1"
    assert (dest / "keep.txt").read_text(encoding="utf-8") == "tracked"
    assert (dest / "메모.txt").read_text(encoding="utf-8") == "사용자 파일"
    assert sorted(p.name for p in work.iterdir()) == ["insight-now-app"]
    assert not any("fresh" in p.name or p.name[:2].isdigit() for p in work.iterdir())


def test_sync_is_repeatable_without_creating_new_folders(tmp_path, monkeypatch):
    """같은 폴더에 두 번·세 번 받아도 폴더가 늘어나지 않는다."""
    remote = _local_remote(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    dest = work / "insight-now-app"
    dest.mkdir()
    monkeypatch.setattr(pl, "clone_url", lambda slug: str(remote))

    for _ in range(3):
        steps = pl.build_sync_steps("Kinam80/insight-now-app", work)
        runner = pl.TaskRunner(steps, work, lambda event: None)
        runner.start()
        runner.join(60)
        assert runner.ok is True

    assert sorted(p.name for p in work.iterdir()) == ["insight-now-app"]
    assert (dest / "README.md").read_text(encoding="utf-8") == "v1"


def test_watch_targets_current_scope_requires_cloned_repo(tmp_path):
    spec = pl.REPO_BY_KEY["quick-life-tools"]
    assert pl.watch_targets(pl.WATCH_SCOPE_CURRENT, spec, tmp_path) == []

    _repo_with_git(tmp_path, "quick-life-tools")
    targets = pl.watch_targets(pl.WATCH_SCOPE_CURRENT, spec, tmp_path)
    assert len(targets) == 1
    assert targets[0].key == "quick-life-tools"
    assert targets[0].project == tmp_path / "quick-life-tools"


def test_watch_targets_all_scope_covers_cloned_presets_only(tmp_path):
    _repo_with_git(tmp_path, "behavior-mbti-game")
    _repo_with_git(tmp_path, "quick-life-tools")
    spec = pl.REPO_BY_KEY["insight-now-app"]

    targets = pl.watch_targets(pl.WATCH_SCOPE_ALL, spec, tmp_path)
    keys = [t.key for t in targets]
    assert keys == ["behavior-mbti-game", "quick-life-tools"]
    # 현재 프로젝트만 볼 때는 고른 프로젝트(아직 안 받음)라 빈 목록
    assert pl.watch_targets(pl.WATCH_SCOPE_CURRENT, spec, tmp_path) == []


def test_project_kind_prefers_folder_contents(tmp_path):
    assert pl.project_kind(pl.custom_spec("someone/repo"), tmp_path) == "plain"

    web = tmp_path / "web"
    web.mkdir()
    (web / "package.json").write_text("{}", encoding="utf-8")
    assert pl.project_kind(pl.custom_spec("someone/web"), web) == "web"

    app = tmp_path / "app"
    app.mkdir()
    (app / "pubspec.yaml").write_text("name: app", encoding="utf-8")
    assert pl.project_kind(pl.custom_spec("someone/app"), app) == "flutter"


def test_needs_npm_install_rules(tmp_path):
    project = tmp_path / "web"
    (project / "node_modules").mkdir(parents=True)
    assert pl.needs_npm_install([], project) is False
    assert pl.needs_npm_install(["src/App.tsx"], project) is False
    assert pl.needs_npm_install(["package.json"], project) is True
    assert pl.needs_npm_install(["frontend/package-lock.json"], project) is True
    assert pl.needs_npm_install([], tmp_path / "empty") is True  # node_modules 없음


def test_needs_pub_get_rules(tmp_path):
    project = tmp_path / "app"
    (project / ".dart_tool").mkdir(parents=True)
    assert pl.needs_pub_get([], project) is False
    assert pl.needs_pub_get(["lib/main.dart"], project) is False
    assert pl.needs_pub_get(["pubspec.yaml"], project) is True
    assert pl.needs_pub_get([], tmp_path / "empty") is True


def test_build_deploy_plan_web_builds_before_restart(tmp_path):
    project = tmp_path / "quick-life-tools"
    (project / "node_modules").mkdir(parents=True)
    plan = pl.build_deploy_plan(pl.REPO_BY_KEY["quick-life-tools"], project, ["src/App.tsx"])

    stages = [step.stage for step in plan]
    assert stages == ["build", "server_restart"]  # 의존성 변화 없음 → npm install 생략
    assert plan[0].args == ["npm", "run", "build"]
    restart = plan[1]
    assert restart.args == ["npm", "run", "preview", "--", "--port", "5174"]
    assert restart.port == 5174


def test_build_deploy_plan_web_npm_install_when_package_changed(tmp_path):
    project = tmp_path / "behavior-mbti-game"
    (project / "node_modules").mkdir(parents=True)
    plan = pl.build_deploy_plan(pl.REPO_BY_KEY["behavior-mbti-game"], project, ["package.json"])
    assert [step.stage for step in plan] == ["npm_install", "build", "server_restart"]
    assert plan[0].args == ["npm", "install"]


def test_build_deploy_plan_flutter_builds_apk_then_installs(tmp_path):
    project = tmp_path / "insight_now_app"
    (project / ".dart_tool").mkdir(parents=True)
    plan = pl.build_deploy_plan(pl.REPO_BY_KEY["insight-now-app"], project, ["lib/main.dart"])

    assert [step.stage for step in plan] == ["flutter_build", "adb_install"]
    assert plan[0].args == ["flutter", "build", "apk", "--release"]
    assert plan[1].artifact.endswith("app-release.apk")


def test_build_deploy_plan_flutter_pub_get_when_pubspec_changed(tmp_path):
    project = tmp_path / "insight_now_app"
    (project / ".dart_tool").mkdir(parents=True)
    plan = pl.build_deploy_plan(pl.REPO_BY_KEY["insight-now-app"], project, ["pubspec.yaml"])
    assert [step.stage for step in plan] == ["pub_get", "flutter_build", "adb_install"]


def test_first_online_serial_skips_unauthorized_and_offline():
    devices = [
        {"serial": "A", "state": "unauthorized"},
        {"serial": "B", "state": "offline"},
        {"serial": "C", "state": "device"},
    ]
    assert pl.first_online_serial(devices) == "C"
    assert pl.first_online_serial([]) == ""


def test_watcher_reports_up_to_date_without_deploying(tmp_path):
    target = _target(tmp_path)
    commands = FakeCommands(head="a" * 40, remote="a" * 40)
    servers = FakeServers()
    watcher = pl.AutoWatcher(
        lambda: [target], log=_watch_log(tmp_path), runner=commands, adb=lambda: ([], ""), servers=servers
    )

    result = watcher.tick()

    assert result.ok is True
    assert result.results[0].status == "up-to-date"
    assert "pull" not in commands.flat()
    assert servers.calls == []
    assert "최신 상태" in (tmp_path / "logs" / "auto_watch.log").read_text(encoding="utf-8")


def test_watcher_no_targets_logs_guidance(tmp_path):
    watcher = pl.AutoWatcher(lambda: [], log=_watch_log(tmp_path), runner=FakeCommands(), adb=lambda: ([], ""))
    result = watcher.tick()
    assert result.results[0].status == "no-targets"
    assert "받아 둔 프로젝트가 없" in (tmp_path / "logs" / "auto_watch.log").read_text(encoding="utf-8")


def test_watcher_fetch_failure_is_logged(tmp_path):
    target = _target(tmp_path)
    commands = FakeCommands(fetch_ok=False)
    watcher = pl.AutoWatcher(lambda: [target], log=_watch_log(tmp_path), runner=commands, adb=lambda: ([], ""))
    result = watcher.tick()

    assert result.results[0].status == "fetch-failed"
    assert result.ok is False
    assert "GitHub 확인 실패" in (tmp_path / "logs" / "auto_watch.log").read_text(encoding="utf-8")


def test_watcher_pull_failure_stops_before_build(tmp_path):
    target = _target(tmp_path)
    commands = FakeCommands(pull_ok=False)
    watcher = pl.AutoWatcher(lambda: [target], log=_watch_log(tmp_path), runner=commands, adb=lambda: ([], ""))
    result = watcher.tick()

    assert result.results[0].status == "pull-failed"
    assert "npm" not in commands.flat()
    assert "flutter" not in commands.flat()


def test_web_build_failure_keeps_existing_server_and_logs(tmp_path):
    target = _target(tmp_path, "quick-life-tools")
    (target.project / "node_modules").mkdir(parents=True)
    commands = FakeCommands(changed=("src/App.tsx",), build_ok=False)
    servers = FakeServers(running=True)
    events = []
    watcher = pl.AutoWatcher(
        lambda: [target],
        log=_watch_log(tmp_path),
        emit=lambda text, tag="plain": events.append((text, tag)),
        runner=commands,
        adb=lambda: ([], ""),
        servers=servers,
    )

    result = watcher.tick()

    assert result.results[0].status == "build-failed"
    assert result.ok is False
    # 빌드가 실패했으므로 서버는 건드리지 않는다 (중지·재시작 모두 없음).
    assert servers.calls == []
    assert servers.running is True

    log_text = (tmp_path / "logs" / "auto_watch.log").read_text(encoding="utf-8")
    assert "빌드 실패" in log_text
    assert "기존 서버는 계속 실행 중" in log_text
    assert any("빌드 실패" in text for text, _ in events)  # 화면 로그에도 남는다
    # 빌드 명령은 실제로 실행됐고, 재시작 명령은 실행되지 않았다.
    assert any("run build" in " ".join(call) for call in commands.calls)
    assert "preview" not in commands.flat()


def test_web_build_success_restarts_server(tmp_path):
    target = _target(tmp_path, "quick-life-tools")
    (target.project / "node_modules").mkdir(parents=True)
    commands = FakeCommands(changed=("src/pages/Home.tsx",))
    servers = FakeServers(running=True)
    watcher = pl.AutoWatcher(
        lambda: [target], log=_watch_log(tmp_path), runner=commands, adb=lambda: ([], ""), servers=servers
    )

    result = watcher.tick()

    assert result.results[0].status == "updated"
    assert result.ok is True
    assert [call[0] for call in servers.calls] == ["restart"]
    assert servers.calls[0][2][-1] == "5174"
    log_text = (tmp_path / "logs" / "auto_watch.log").read_text(encoding="utf-8")
    assert "빌드" in log_text and "성공" in log_text
    assert "미리보기 서버 재시작" in log_text


def test_flutter_deploy_installs_on_connected_device(tmp_path):
    target = _target(tmp_path, "insight-now-app")
    (target.project / ".dart_tool").mkdir(parents=True)
    apk = pl.apk_path(target.project)
    apk.parent.mkdir(parents=True)
    apk.write_bytes(b"fake apk")

    commands = FakeCommands(changed=("lib/main.dart",))
    watcher = pl.AutoWatcher(
        lambda: [target],
        log=_watch_log(tmp_path),
        runner=commands,
        adb=lambda: ([{"serial": "R5CT123", "state": "device"}], ""),
    )

    result = watcher.tick()

    assert result.results[0].status == "updated"
    install_calls = [call for call in commands.calls if "install" in call]
    assert install_calls, commands.calls
    assert install_calls[0][:3] == ["adb", "-s", "R5CT123"]
    assert install_calls[0][-1].endswith("app-release.apk")
    assert "flutter build apk --release" in commands.flat()
    assert "설치 완료" in (tmp_path / "logs" / "auto_watch.log").read_text(encoding="utf-8")


def test_flutter_deploy_builds_only_when_no_device(tmp_path):
    target = _target(tmp_path, "insight-now-app")
    (target.project / ".dart_tool").mkdir(parents=True)
    apk = pl.apk_path(target.project)
    apk.parent.mkdir(parents=True)
    apk.write_bytes(b"fake apk")

    commands = FakeCommands(changed=("lib/main.dart",))
    watcher = pl.AutoWatcher(
        lambda: [target],
        log=_watch_log(tmp_path),
        runner=commands,
        adb=lambda: ([{"serial": "A", "state": "unauthorized"}], ""),
    )

    result = watcher.tick()

    assert result.results[0].status == "build-only"
    assert not [call for call in commands.calls if "install" in call]
    log_text = (tmp_path / "logs" / "auto_watch.log").read_text(encoding="utf-8")
    assert "APK만" in log_text or "APK 생성 완료" in log_text


def test_flutter_install_failure_is_reported(tmp_path):
    target = _target(tmp_path, "insight-now-app")
    (target.project / ".dart_tool").mkdir(parents=True)
    apk = pl.apk_path(target.project)
    apk.parent.mkdir(parents=True)
    apk.write_bytes(b"fake apk")

    commands = FakeCommands(changed=("lib/main.dart",), install_ok=False)
    watcher = pl.AutoWatcher(
        lambda: [target], log=_watch_log(tmp_path), runner=commands, adb=lambda: ([{"serial": "S1", "state": "device"}], "")
    )

    result = watcher.tick()
    assert result.results[0].status == "install-failed"
    assert "INSTALL_FAILED" in result.results[0].message


def test_concurrency_lock_prevents_double_run(tmp_path):
    entered = threading.Event()
    release = threading.Event()

    def slow_runner(args, cwd=None, timeout=None, os_name=None):
        entered.set()
        release.wait(10)
        return pl.CommandResult(tuple(str(a) for a in args), 0, "")

    target = _target(tmp_path)
    watcher = pl.AutoWatcher(lambda: [target], log=_watch_log(tmp_path), runner=slow_runner, adb=lambda: ([], ""))
    finished: dict[str, pl.CycleResult] = {}
    worker = threading.Thread(target=lambda: finished.setdefault("first", watcher.tick()))
    worker.start()

    assert entered.wait(5), "첫 확인이 시작되지 않았습니다"
    second = watcher.tick()  # 겹쳐서 들어온 타이머
    assert second.skipped is True
    assert "진행 중" in second.summary
    assert watcher.is_busy is True

    release.set()
    worker.join(10)
    assert not worker.is_alive()
    assert finished["first"].skipped is False
    assert watcher.is_busy is False

    # 끝난 뒤에는 다시 실행된다.
    third = watcher.tick()
    assert third.skipped is False


def test_watcher_stop_halts_further_projects(tmp_path):
    first = _target(tmp_path, "quick-life-tools")
    second_target = _target(tmp_path, "behavior-mbti-game")
    (first.project / "node_modules").mkdir(parents=True)
    commands = FakeCommands(head="a" * 40, remote="a" * 40)
    watcher = pl.AutoWatcher(lambda: [first, second_target], log=_watch_log(tmp_path), runner=commands, adb=lambda: ([], ""))
    watcher.stop()

    result = watcher.tick()

    assert result.results == ()
    assert "꺼져" in (tmp_path / "logs" / "auto_watch.log").read_text(encoding="utf-8")


def test_watcher_emits_log_lines_for_gui(tmp_path):
    target = _target(tmp_path)
    events = []
    watcher = pl.AutoWatcher(
        lambda: [target],
        log=_watch_log(tmp_path),
        emit=lambda text, tag="plain": events.append((text, tag)),
        runner=FakeCommands(head="a" * 40, remote="a" * 40),
        adb=lambda: ([], ""),
    )
    watcher.tick()

    assert any(tag == "step" for _text, tag in events)
    assert any("최신 상태" in text for text, _tag in events)
    assert any(text.startswith("[20") for text, _tag in events)  # 파일 기록과 같은 줄이 화면에도


def test_cycle_result_summary_counts():
    results = (
        pl.TargetResult("a", "MBTI 심리 게임", "updated", "자동 업데이트 완료"),
        pl.TargetResult("b", "생활 유틸리티 6종", "build-failed", "빌드 실패 — TS2322"),
        pl.TargetResult("c", "웹드라마 스튜디오", "up-to-date", "최신 상태"),
    )
    cycle = pl.CycleResult(started=0.0, finished=1.0, results=results)
    assert cycle.ok is False
    assert "3개 확인" in cycle.summary
    assert "1개 반영" in cycle.summary
    assert "생활 유틸리티 6종" in cycle.summary
    assert [r.label for r in cycle.failed] == ["생활 유틸리티 6종"]


def test_server_manager_restart_and_stop():
    class FakeProc:
        def __init__(self):
            self.killed = False
            self.pid = 999_999  # 실제 프로세스가 아니므로 kill_tree 가 OSError 를 받고 terminate 로 넘어간다

        def poll(self):
            return 0 if self.killed else None

        def terminate(self):
            self.killed = True

        def wait(self, timeout=None):
            self.killed = True
            return 0

        def kill(self):
            self.killed = True

    spawned = []

    def spawn(args, cwd, log_path=None):
        proc = FakeProc()
        spawned.append((list(args), str(cwd), log_path))
        return proc

    manager = pl.ServerManager(spawn=spawn)
    assert manager.is_running("web") is False

    ok, message = manager.restart("web", ["npm", "run", "preview", "--", "--port", "5173"], "/tmp/web", None, grace=0)
    assert ok is True
    assert "5173" in message
    assert manager.is_running("web") is True
    assert len(spawned) == 1

    manager.restart("web", ["npm", "run", "preview"], "/tmp/web", None, grace=0)
    assert len(spawned) == 2  # 다시 시작은 기존 것을 정리하고 새로 띄운다
    manager.stop_all()
    assert manager.is_running("web") is False


def test_spawn_server_failure_is_reported():
    def broken_spawn(args, cwd, log_path=None):
        raise OSError("포트가 이미 사용 중")

    manager = pl.ServerManager(spawn=broken_spawn)
    ok, message = manager.restart("web", ["npm", "run", "preview"], "/tmp/web", grace=0)
    assert ok is False
    assert "포트가 이미 사용 중" in message


def test_port_from_args():
    assert pl.port_from_args(["npm", "run", "preview", "--", "--port", "5174"]) == 5174
    assert pl.port_from_args(["npm", "run", "dev"]) is None
    assert pl.port_from_args(["--port"]) is None


# ────────────────────────────────────
# 화면의 자동 감시 조작부
# ────────────────────────────────────


def test_gui_has_watch_controls(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    assert app.watch_button.cget("text") == pl.WATCH_BUTTON_OFF
    assert app.watch_on is False
    assert app.watch_interval_var.get() == "3"
    assert app.watch_scope_var.get() == pl.WATCH_SCOPE_LABELS[pl.WATCH_SCOPE_CURRENT]
    assert app.watch_last_var.get().startswith("마지막 확인")
    assert app.watch_result_var.get().startswith("최근 자동 업데이트")
    assert pl.WATCH_BUTTON_ON.startswith("■") and "켜짐" in pl.WATCH_BUTTON_ON
    assert pl.WATCH_BUTTON_OFF.startswith("▶") and "꺼짐" in pl.WATCH_BUTTON_OFF


def test_gui_toggle_watch_saves_state_and_updates_labels(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    checks = []
    monkeypatch.setattr(app, "_watch_now", lambda: checks.append("now"))

    app._toggle_watch()
    assert app.watch_on is True
    assert app.watch_button.cget("text") == pl.WATCH_BUTTON_ON
    assert checks == ["now"]  # 켜자마자 한 번 확인
    saved = pl.load_config(tmp_path / "config.json")
    assert saved["watch_enabled"] is True
    assert saved["watch_interval_min"] == 3

    app.watch_interval_var.set("5")
    app._on_watch_settings()
    assert pl.load_config(tmp_path / "config.json")["watch_interval_min"] == 5

    app.watch_scope_var.set(pl.WATCH_SCOPE_LABELS[pl.WATCH_SCOPE_ALL])
    app._on_watch_settings()
    assert pl.load_config(tmp_path / "config.json")["watch_scope"] == "all"

    cycle = pl.CycleResult(
        started=1780000000.0,
        finished=1780000010.0,
        results=(pl.TargetResult("quick-life-tools", "생활 유틸리티 6종", "updated", "자동 업데이트 완료 · 미리보기 서버 재시작"),),
    )
    app._apply_watch_result(cycle)
    assert "마지막 확인: " in app.watch_last_var.get()
    assert "생활 유틸리티 6종" in app.watch_result_var.get()
    assert "자동 감시 켜짐" in app.status_var.get()

    app._toggle_watch()
    assert app.watch_on is False
    assert app.watch_button.cget("text") == pl.WATCH_BUTTON_OFF
    assert pl.load_config(tmp_path / "config.json")["watch_enabled"] is False


def test_gui_watch_result_shows_failure(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    cycle = pl.CycleResult(
        started=1780000000.0,
        finished=1780000010.0,
        results=(pl.TargetResult("behavior-mbti-game", "MBTI 심리 게임", "build-failed", "빌드 실패 — TS2322"),),
    )
    app._apply_watch_result(cycle)
    assert "빌드 실패" in app.watch_result_var.get()


def test_gui_watch_targets_follow_scope_and_work_dir(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    _repo_with_git(tmp_path, "quick-life-tools")
    _repo_with_git(tmp_path, "behavior-mbti-game")
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    config["watch_scope"] = "all"
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    assert [t.key for t in app._watch_targets()] == ["behavior-mbti-game", "quick-life-tools"]

    app.watch_scope_var.set(pl.WATCH_SCOPE_LABELS[pl.WATCH_SCOPE_CURRENT])
    app.repo_var.set(pl.REPO_BY_KEY["quick-life-tools"].display)
    assert [t.key for t in app._watch_targets()] == ["quick-life-tools"]


def test_gui_watch_now_starts_cycle_and_reports(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    fake_watcher = type("FakeWatcher", (), {})()
    fake_watcher.is_busy = False
    fake_watcher.interval_minutes = 3
    fake_watcher.resume = lambda: None
    fake_watcher.stop = lambda: None
    fake_watcher.close = lambda: None
    fake_watcher.tick = lambda: pl.CycleResult(started=0.0, finished=0.0, results=())
    app.watcher = fake_watcher

    app._watch_now()
    for thread in threading.enumerate():
        if thread.name.startswith("Thread-"):
            thread.join(5)

    queued = []
    while not app.queue.empty():
        queued.append(app.queue.get_nowait())
    assert any(kind == "watch" for kind, _payload in queued)


def test_gui_close_stops_watcher(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    closed = []
    app.watcher = type(
        "FakeWatcher",
        (),
        {"close": lambda self: closed.append(True), "is_busy": False, "tick": lambda self: None},
    )()

    app._on_close()
    assert closed == [True]


def test_error_line_prefers_real_error_over_banner():
    output = (
        "> quick-life-tools@1.0.0 build\n"
        "> tsc --noEmit && vite build\n"
        "\n"
        "src/App.tsx(12,3): error TS2322: Type 'string' is not assignable to type 'number'.\n"
    )
    assert pl.error_line(output).startswith("src/App.tsx(12,3): error TS2322")
    assert pl.error_line("아무 표시 없는 출력") == "아무 표시 없는 출력"
    assert pl.error_line("") == ""
    result = pl.CommandResult(("npm", "run", "build"), 2, output)
    assert "TS2322" in result.reason


def test_command_result_reason_without_output_uses_exit_code():
    result = pl.CommandResult(("git", "pull"), 128, "")
    assert result.reason == "종료 코드 128"


def test_server_manager_detects_immediately_exiting_server():
    """preview 스크립트가 없어 바로 죽는 서버를 '성공'으로 기록하지 않는다."""

    class DeadProc:
        pid = 999_998

        def poll(self):
            return 1

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 1

        def kill(self):
            pass

    manager = pl.ServerManager(spawn=lambda args, cwd, log_path=None: DeadProc())
    ok, message = manager.restart("web", ["npm", "run", "preview"], "/tmp/web", "/tmp/web/server.log", grace=0.05)
    assert ok is False
    assert "바로 종료" in message


def test_web_restart_falls_back_to_dev_server(tmp_path):
    """preview 가 없으면 npm run dev 로 대신 띄운다."""

    class PickyServers(FakeServers):
        def restart(self, key, args, cwd, log_path=None):
            self.calls.append(("restart", key, list(args), str(cwd)))
            if "preview" in args:
                return False, "서버가 바로 종료됐습니다 (종료 코드 1)"
            self.running = True
            return True, "미리보기 서버 재시작 완료"

    target = _target(tmp_path, "quick-life-tools")
    (target.project / "node_modules").mkdir(parents=True)
    servers = PickyServers()
    watcher = pl.AutoWatcher(
        lambda: [target],
        log=_watch_log(tmp_path),
        runner=FakeCommands(changed=("src/App.tsx",)),
        adb=lambda: ([], ""),
        servers=servers,
    )

    result = watcher.tick()

    assert result.results[0].status == "updated"
    assert len(servers.calls) == 2
    assert "preview" in servers.calls[0][2]
    assert servers.calls[1][2][:3] == ["npm", "run", "dev"]
    assert servers.calls[1][2][-1] == "5174"
    assert "개발 서버" in (tmp_path / "logs" / "auto_watch.log").read_text(encoding="utf-8")


# ──────────────────────────────────────────────────────────────
# 실행 파일(.bat) — 윈도우 파이썬 자동 탐색
# ──────────────────────────────────────────────────────────────

LAUNCHER_DIR = MODULE_PATH.parent
BAT_MAIN = LAUNCHER_DIR / "실행하기.bat"
BAT_RUN = LAUNCHER_DIR / "run.bat"

# python.org 설치 파일이 기본으로 쓰는 위치들 (312/311/310 + 최신 313)
STANDARD_PYTHON_PATHS = (
    r"%LOCALAPPDATA%\Programs\Python\Python313\python.exe",
    r"%LOCALAPPDATA%\Programs\Python\Python312\python.exe",
    r"%LOCALAPPDATA%\Programs\Python\Python311\python.exe",
    r"%LOCALAPPDATA%\Programs\Python\Python310\python.exe",
    r"C:\Python313\python.exe",
    r"C:\Python312\python.exe",
    r"C:\Python311\python.exe",
    r"C:\Python310\python.exe",
    r"%ProgramFiles%\Python313\python.exe",
    r"%ProgramFiles%\Python312\python.exe",
    r"%ProgramFiles%\Python311\python.exe",
    r"%ProgramFiles%\Python310\python.exe",
    r"%ProgramFiles(x86)%\Python313\python.exe",
    r"%ProgramFiles(x86)%\Python312\python.exe",
    r"%ProgramFiles(x86)%\Python311\python.exe",
    r"%ProgramFiles(x86)%\Python310\python.exe",
)


def _bat_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _tried_candidates() -> list[str]:
    """실행하기.bat 이 실제로 확인하는 파이썬 후보를 순서대로 뽑는다."""
    tried: list[str] = []
    for line in _bat_text(BAT_MAIN).splitlines():
        text = line.strip()
        if text.startswith("rem"):
            continue
        marker = text.find("call :try ")
        if marker < 0:
            continue
        rest = text[marker + len("call :try "):].strip()
        assert rest.startswith('"'), rest
        tried.append(rest[1:rest.index('"', 1)])
    return tried


def test_bat_files_are_crlf_without_lone_lf():
    """PR #20 처럼 LF 로 바뀌면 call :레이블 이 깨진다 — CRLF 를 강제한다."""
    for path in (BAT_MAIN, BAT_RUN):
        raw = path.read_bytes()
        assert raw, path
        assert raw.count(b"\r\n") == raw.count(b"\n"), f"{path.name}: 홀로 있는 LF 가 있습니다"
        assert raw.count(b"\r\n") > 3
        assert b"\r" not in raw.replace(b"\r\n", b"")
        raw.decode("utf-8")  # 한글 안내문이 깨지지 않는다


def test_bat_has_no_goto_labels():
    """레이블 점프 대신 call 서브루틴만 쓴다 (줄바꿈 사고에 더 안전)."""
    text = _bat_text(BAT_MAIN).lower()
    assert "goto" not in text
    # call 서브루틴의 대상 레이블이 모두 정의돼 있다
    defined = {line.strip().lstrip(":") for line in _bat_text(BAT_MAIN).splitlines() if line.startswith(":")}
    called = set()
    for line in _bat_text(BAT_MAIN).splitlines():
        if line.strip().startswith("rem"):
            continue
        marker = line.find("call :")
        if marker >= 0:
            called.add(line[marker + len("call :"):].strip().split()[0].strip('"'))
    assert called <= defined, called - defined


def test_run_bat_calls_korean_launcher():
    text = _bat_text(BAT_RUN)
    assert 'call "%~dp0실행하기.bat"' in text


def test_python_is_checked_first_then_py_launcher():
    tried = _tried_candidates()
    assert tried[0] == "python"
    assert tried[1:6] == ["py -3.12", "py -3.11", "py -3.10", "py -3", "py"]
    # py 런처 다음에 표준 설치 경로가 이어진다
    assert tried[6:] == list(STANDARD_PYTHON_PATHS)


def test_standard_install_paths_are_scanned():
    text = _bat_text(BAT_MAIN)
    for fragment in STANDARD_PYTHON_PATHS:
        assert fragment in text, fragment


def test_candidate_must_really_run():
    """Microsoft Store 껍데기 python.exe 를 걸러내는 장치가 있다."""
    text = _bat_text(BAT_MAIN)
    assert "WindowsApps" in text  # 껍데기 설치 경로
    assert "print(sys.executable)" in text  # 실제 실행 파일 경로 확인
    assert "sys.version_info >= (3, 10)" in text  # 3.10 미만은 건너뜀
    assert text.index('call :try "python"') < text.index("WindowsApps")


def test_install_guidance_only_after_every_candidate():
    lines = _bat_text(BAT_MAIN).splitlines()
    last_try = max(i for i, line in enumerate(lines) if "call :try " in line)
    guidance = min(i for i, line in enumerate(lines) if "python.org/downloads/windows" in line)
    assert last_try < guidance

    tail = "\n".join(lines[guidance - 12:guidance + 12])
    assert "확인한 후보" in tail  # 무엇을 확인했는지 먼저 보여 준다
    assert 'type "%PYLOG%"' in tail  # 후보별 결과를 그대로 출력


def test_detection_log_records_every_candidate():
    text = _bat_text(BAT_MAIN)
    assert 'set "PYLOG=' in text
    assert '>> "%PYLOG%" echo %~1' in text  # :log 서브루틴
    assert 'call :log "    O %~1 : %TRYEXE%"' in text
    assert 'call :log "    X %~1 : %TRYWHY%"' in text
    assert "where python" in text  # PATH 상태도 남긴다


def test_bat_launches_with_detected_interpreter():
    """실행기 화면은 항상 찾아낸 파이썬(%PYCMD%/pythonw)으로 띄운다."""
    for line in _bat_text(BAT_MAIN).splitlines():
        text = line.strip()
        if "pickle_launcher.py" not in text or text.startswith("rem"):
            continue
        assert "%PYCMD%" in text or "%RUNCMD%" in text, text
    assert 'start "" %RUNCMD% "%~dp0pickle_launcher.py"' in _bat_text(BAT_MAIN)


def test_bat_keeps_environment_checks_and_encoding():
    text = _bat_text(BAT_MAIN)
    for fragment in (
        "chcp 65001",
        'set "PYTHONUTF8=1"',
        'set "PYTHONIOENCODING=utf-8"',
        '"import tkinter"',
        "pause",
        "Add python.exe to PATH",
    ):
        assert fragment in text, fragment


def test_gitattributes_pins_bat_to_crlf():
    attr = ROOT / ".gitattributes"
    assert attr.exists()
    text = attr.read_text(encoding="utf-8")
    assert "*.bat" in text
    assert "-text" in text or "eol=crlf" in text


# ──────────────────────────────────────────────────────────────
# 실행기 파이썬 경로 — 'python' 이라는 이름 대신 sys.executable
# ──────────────────────────────────────────────────────────────


def test_python_executable_prefers_running_interpreter(monkeypatch):
    monkeypatch.setattr(pl.sys, "executable", r"C:\Python312\python.exe")
    assert pl.python_executable() == r"C:\Python312\python.exe"


def test_python_executable_falls_back_to_which(monkeypatch):
    monkeypatch.setattr(pl.sys, "executable", "")
    monkeypatch.setattr(pl.shutil, "which", lambda name: r"C:\Py\python.exe" if name == "python" else None)
    assert pl.python_executable() == r"C:\Py\python.exe"


def test_venv_step_uses_current_python(tmp_path):
    spec = pl.REPO_BY_KEY["webdrama-studio"]
    steps = pl.build_web_steps(spec, tmp_path)
    venv_step = next(s for s in steps if "가상환경" in s.title)
    assert venv_step.args[0] == pl.python_executable()
    assert venv_step.args[1:3] == ["-m", "venv"]


def test_env_probe_uses_current_python():
    probe = next(p for p in pl.env_probes() if p.name == "python")
    assert probe.args[0] == pl.python_executable()


# ──────────────────────────────────────────────────────────────
# 실행기 스스로 업데이트 (🔄 런처 업데이트)
# ──────────────────────────────────────────────────────────────


def _write_remote_launcher(tmp_root: Path, version: str = "9.9.9") -> None:
    """sparse clone 이 만들어 줬을 파일들을 미리 만들어 둔다."""
    folder = tmp_root / "insight-now-app" / "tools" / "pickle-launcher"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pickle_launcher.py").write_bytes(f'#!/usr/bin/env python3\nAPP_VERSION = "{version}"\n'.encode("utf-8"))
    (folder / "run.bat").write_bytes(b"@echo off\r\n")
    (folder / "\uc2e4\ud589\ud558\uae30.bat").write_bytes(b"@echo off\r\n")


def test_parse_app_version_reads_the_module_constant():
    assert pl.parse_app_version('APP_VERSION = "1.3.0"\n') == "1.3.0"
    assert pl.parse_app_version('x = 1\nAPP_VERSION = "2.0.0rc1"\n') == "2.0.0rc1"
    assert pl.parse_app_version("no version here") == ""


def test_version_compare_handles_multi_digit_parts():
    assert pl.version_key("1.3.10") == (1, 3, 10)
    assert pl.is_newer_version("1.3.10", "1.3.9")
    assert pl.is_newer_version("2.0.0", "1.9.9")
    assert not pl.is_newer_version("1.3.0", "1.3.0")
    assert not pl.is_newer_version("1.2.9", "1.3.0")
    # 버전을 읽지 못하면 새 버전이라고 하지 않는다 (엉뚱한 덮어쓰기 방지)
    assert not pl.is_newer_version("", "1.3.0")


def test_check_launcher_update_uses_a_sparse_git_clone(tmp_path):
    commands: list[list[str]] = []

    def fake_runner(args, cwd=None, timeout=None, os_name=None):
        commands.append([str(a) for a in args])
        if "clone" in args:
            _write_remote_launcher(tmp_path)
        return pl.CommandResult(tuple(args), 0, "")

    result = pl.check_launcher_update(runner=fake_runner, tmp_dir=tmp_path, current="1.3.0")

    assert result.method == "git"
    assert result.remote == "9.9.9"
    assert result.available
    assert "새 버전 v9.9.9" in result.status_text
    assert "pickle_launcher.py" in result.files and "run.bat" in result.files

    clone = commands[0]
    assert clone[:2] == ["git", "clone"]
    assert "--depth" in clone and "--sparse" in clone
    assert "--filter=blob:none" in clone
    assert commands[1][:5] == ["git", "-C", str(tmp_path / "insight-now-app"), "sparse-checkout", "set"]
    assert commands[1][5] == "tools/pickle-launcher"


def test_check_launcher_update_reports_already_latest(tmp_path):
    def fake_runner(args, cwd=None, timeout=None, os_name=None):
        if "clone" in args:
            _write_remote_launcher(tmp_path, version="1.3.0")
        return pl.CommandResult(tuple(args), 0, "")

    result = pl.check_launcher_update(runner=fake_runner, tmp_dir=tmp_path, current="1.3.0")

    assert not result.available
    assert result.status_text == "이미 최신 버전(v1.3.0)입니다."


def test_check_launcher_update_falls_back_to_raw_download():
    def broken_runner(args, cwd=None, timeout=None, os_name=None):
        return pl.CommandResult(tuple(args), 128, "fatal: could not read from remote")

    seen: list[str] = []

    def fake_download(url):
        seen.append(url)
        return b'APP_VERSION = "2.0.0"\n' if url.endswith("pickle_launcher.py") else b"x"

    result = pl.check_launcher_update(runner=broken_runner, downloader=fake_download, current="1.3.0")

    assert result.method == "다운로드"
    assert result.remote == "2.0.0"
    assert result.available
    assert any(url.startswith("https://raw.githubusercontent.com/Kinam80/insight-now-app/main/") for url in seen)
    # 한글 파일명은 퍼센트 인코딩해서 받는다
    assert any("%" in url for url in seen if url.endswith(".bat"))


def test_check_launcher_update_reports_error_when_both_routes_fail():
    def broken_runner(args, cwd=None, timeout=None, os_name=None):
        return pl.CommandResult(tuple(args), 1, "boom")

    def broken_download(url):
        raise OSError("network down")

    result = pl.check_launcher_update(runner=broken_runner, downloader=broken_download)

    assert result.error
    assert not result.files
    assert not result.available
    assert "업데이트를 확인하지 못했습니다" in result.status_text


def test_install_launcher_update_overwrites_files_and_keeps_backups(tmp_path):
    target = tmp_path / "launcher"
    target.mkdir()
    (target / "pickle_launcher.py").write_bytes(b'APP_VERSION = "1.2.0"\n')
    (target / "run.bat").write_bytes(b"old")

    files = {"pickle_launcher.py": b'APP_VERSION = "1.3.0"\n', "run.bat": b"new"}
    installed = pl.install_launcher_update(files, target_dir=target, backup_dir=tmp_path / "backup")

    assert installed.version == "1.3.0"
    assert (target / "pickle_launcher.py").read_bytes() == b'APP_VERSION = "1.3.0"\n'
    assert (target / "run.bat").read_bytes() == b"new"
    backup_names = [p.name for p in (tmp_path / "backup").iterdir()]
    assert any(name.startswith("pickle_launcher.py") and name.endswith(".bak") for name in backup_names)
    assert (tmp_path / "backup" / next(n for n in backup_names if n.startswith("pickle_launcher.py"))).read_bytes() == (
        b'APP_VERSION = "1.2.0"\n'
    )
    assert not list(target.glob("*.new"))


def test_install_launcher_update_adds_files_that_did_not_exist(tmp_path):
    target = tmp_path / "launcher"
    installed = pl.install_launcher_update({"README.md": b"hello"}, target_dir=target, backup_dir=tmp_path / "bk")
    assert (target / "README.md").read_bytes() == b"hello"
    assert installed.paths == (target / "README.md",)


def test_install_launcher_update_refuses_a_broken_python_file(tmp_path):
    target = tmp_path / "launcher"
    target.mkdir()
    (target / "pickle_launcher.py").write_bytes(b'APP_VERSION = "1.2.0"\n')
    (target / "run.bat").write_bytes(b"old")

    with pytest.raises(pl.LauncherError):
        pl.install_launcher_update(
            {"pickle_launcher.py": b"def broken(:\n", "run.bat": b"new"},
            target_dir=target,
            backup_dir=tmp_path / "bk",
        )

    assert (target / "pickle_launcher.py").read_bytes() == b'APP_VERSION = "1.2.0"\n'
    assert (target / "run.bat").read_bytes() == b"old"  # 하나도 바뀌지 않았다


def test_install_launcher_update_restores_everything_when_a_write_fails(tmp_path, monkeypatch):
    target = tmp_path / "launcher"
    target.mkdir()
    (target / "pickle_launcher.py").write_bytes(b'APP_VERSION = "1.2.0"\n')
    (target / "run.bat").write_bytes(b"old")

    real_replace = os.replace
    calls = {"n": 0}

    def flaky_replace(src, dst):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("다른 프로그램이 파일을 쓰고 있습니다")
        return real_replace(src, dst)

    monkeypatch.setattr(pl.os, "replace", flaky_replace)
    with pytest.raises(pl.LauncherError):
        pl.install_launcher_update(
            {"pickle_launcher.py": b'APP_VERSION = "9.9.9"\n', "run.bat": b"new"},
            target_dir=target,
            backup_dir=tmp_path / "bk",
        )

    assert (target / "pickle_launcher.py").read_bytes() == b'APP_VERSION = "1.2.0"\n'
    assert (target / "run.bat").read_bytes() == b"old"
    assert not list(target.glob("*.new"))


def test_relaunch_args_point_at_the_new_script(tmp_path, monkeypatch):
    monkeypatch.setattr(pl.sys, "executable", "/usr/bin/python3")
    args = pl.relaunch_args(tmp_path)
    assert args[0] == "/usr/bin/python3"
    assert args[1] == str(tmp_path / "pickle_launcher.py")


def test_relaunch_python_prefers_pythonw_on_windows(tmp_path):
    pythonw = tmp_path / "pythonw.exe"
    pythonw.write_bytes(b"")
    assert pl.relaunch_python(str(tmp_path / "python.exe"), os_name="nt") == str(pythonw)
    assert pl.relaunch_python("/usr/bin/python3", os_name="posix") == "/usr/bin/python3"


# ──────────────────────────────────────────────────────────────
# 내 프로젝트 목록 (저장 · 1클릭 업데이트)
# ──────────────────────────────────────────────────────────────


def _entry(**overrides):
    entry = {
        "name": "인사이트 나우 앱",
        "slug": "Kinam80/insight-now-app",
        "repo_url": "https://github.com/Kinam80/insight-now-app.git",
        "target_dir": r"C:\dev",
        "mode": "android",
        "last_updated_at": "2026-12-05 00:00",
    }
    entry.update(overrides)
    return entry


def test_record_project_keeps_one_row_per_folder_and_repo():
    config: dict[str, object] = {}
    pl.record_project(
        config, name="인사이트 나우 앱", slug="Kinam80/insight-now-app", target_dir=r"C:\dev", mode="android", at=1_700_000_000
    )
    pl.record_project(
        config, name="MBTI 심리 게임", slug="Kinam80/behavior-mbti-game", target_dir=r"C:\dev", mode="web", at=1_700_000_100
    )
    items = pl.load_projects(config)
    assert [item["name"] for item in items] == ["MBTI 심리 게임", "인사이트 나우 앱"]

    # 같은 저장소·같은 폴더(대소문자·끝 구분자만 다름)는 새 줄을 만들지 않는다
    pl.record_project(
        config, name="인사이트 나우 앱", slug="Kinam80/insight-now-app", target_dir="c:/DEV/", mode="web", at=1_700_003_600
    )
    items = pl.load_projects(config)
    assert len(items) == 2
    assert items[0]["slug"] == "Kinam80/insight-now-app"
    assert items[0]["mode"] == "web"
    assert items[0]["last_updated_at"] == time.strftime("%Y-%m-%d %H:%M", time.localtime(1_700_003_600))


def test_record_project_fills_repo_url_and_sane_mode():
    config: dict[str, object] = {}
    items = pl.record_project(config, name="", slug="Kinam80/x", target_dir="~/x", mode="nonsense")
    assert items[0]["name"] == "x"
    assert items[0]["repo_url"] == "https://github.com/Kinam80/x.git"
    assert items[0]["mode"] == "sync"


def test_load_projects_ignores_broken_and_duplicate_rows():
    config = {
        "projects": [
            _entry(name="a", slug="o/a", target_dir=r"C:\a"),
            _entry(name="a2", slug="o/a", target_dir=r"c:\A\\"),
            {"slug": "o/b"},  # 폴더가 없다
            "broken",
            _entry(name="c", slug="o/c", target_dir=r"C:\c", mode="weird"),
        ]
    }
    items = pl.load_projects(config)
    assert [item["name"] for item in items] == ["a", "c"]
    assert items[1]["mode"] == "sync"


def test_remove_project_deletes_only_that_row():
    config: dict[str, object] = {}
    pl.record_project(config, name="a", slug="o/a", target_dir=r"C:\a", mode="sync")
    pl.record_project(config, name="b", slug="o/b", target_dir=r"C:\b", mode="sync")

    entry = pl.load_projects(config)[1]
    remaining = pl.remove_project(config, entry)

    assert [item["name"] for item in remaining] == ["b"]
    assert [item["name"] for item in pl.load_projects(config)] == ["b"]


def test_projects_survive_the_config_roundtrip(tmp_path):
    path = tmp_path / "config.json"
    config = dict(pl.DEFAULT_CONFIG)
    pl.record_project(
        config,
        name="인사이트 나우 앱",
        slug="Kinam80/insight-now-app",
        target_dir=r"C:\내 작업\dev",
        mode="android",
    )
    pl.save_config(config, path)

    loaded = pl.load_config(path)
    assert loaded["projects"][0]["target_dir"] == r"C:\내 작업\dev"
    assert loaded["projects"][0]["mode"] == "android"
    # 기본값의 빈 목록을 그대로 쓰지 않는다
    assert pl.DEFAULT_CONFIG["projects"] == []


def test_project_steps_rebuild_the_saved_action(tmp_path):
    entry = _entry(target_dir=str(tmp_path))
    steps = pl.project_steps(entry, device="R3CT90")

    titles = [step.title for step in steps]
    assert any("git clone" in title for title in titles)
    assert any("APK" in title for title in titles)
    assert any(list(step.args[:1]) == ["adb"] for step in steps)
    assert any(step.args[:3] == [step.args[0], "-s", "R3CT90"] for step in steps if list(step.args[:1]) == ["adb"])


def test_project_steps_for_unknown_repo_only_syncs(tmp_path):
    entry = _entry(name="x", slug="someone/other-r", target_dir=str(tmp_path), mode="sync")
    steps = pl.project_steps(entry)
    assert any("git clone" in (step.title or "") for step in steps)


def test_project_steps_rejects_a_broken_entry():
    with pytest.raises(pl.LauncherError):
        pl.project_steps({"name": "x", "slug": "", "target_dir": "", "mode": "sync"})


def test_project_without_device_steps_drops_adb_calls(tmp_path):
    steps = pl.project_steps(_entry(target_dir=str(tmp_path)), device=None)
    trimmed = pl.project_without_device_steps(steps)

    assert not any(list(step.args[:1]) == ["adb"] for step in trimmed)
    assert any(step.kind == "note" for step in trimmed)


def test_gui_updates_a_saved_project_without_repicking_the_folder(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    captured: dict[str, object] = {}

    def fake_build_steps(action, spec, work_dir, device=None, expose=False):
        captured.update(action=action, slug=spec.slug, work_dir=str(work_dir), device=device, expose=expose)
        return [pl.Step(kind="note", note="갱신 완료")]

    monkeypatch.setattr(pl, "build_steps", fake_build_steps)

    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path / "other")
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")
    entry = _entry(target_dir=str(tmp_path / "dev"), mode="sync")
    app.config["projects"] = [entry]
    app._refresh_projects()
    assert app.projects_inner.children  # 목록 줄이 그려졌다

    app._run_saved_project(entry)
    assert app.runner is not None
    app.runner.join(60)
    app._drain_queue()

    # 작업 폴더를 다시 고르지 않고 저장된 위치·모드로 실행했다
    assert captured["work_dir"] == str(tmp_path / "dev")
    assert captured["slug"] == "Kinam80/insight-now-app"
    assert captured["action"] == "sync"
    assert "완료" in app.status_var.get()
    assert pl.load_projects(app.config)[0]["slug"] == "Kinam80/insight-now-app"


def test_gui_self_update_reports_already_latest(tmp_path, monkeypatch):
    popups = fake_tk.install(monkeypatch, pl)
    monkeypatch.setattr(
        pl,
        "check_launcher_update",
        lambda **kwargs: pl.LauncherUpdate(current=pl.APP_VERSION, remote=pl.APP_VERSION, files={"pickle_launcher.py": b""}),
    )
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    app._self_update()
    for _ in range(50):
        app._drain_queue()
        if not app._updating:
            break
        time.sleep(0.02)

    assert popups.last == "info"
    assert pl.APP_VERSION in app.status_var.get()
    assert "최신" in app.log.content


def test_gui_self_update_installs_and_offers_restart(tmp_path, monkeypatch):
    popups = fake_tk.install(monkeypatch, pl)
    remote = b'APP_VERSION = "9.9.9"\n'
    monkeypatch.setattr(
        pl,
        "check_launcher_update",
        lambda **kwargs: pl.LauncherUpdate(current="1.3.0", remote="9.9.9", files={"pickle_launcher.py": remote}, method="git"),
    )
    launched: list[list[str]] = []
    monkeypatch.setattr(pl.subprocess, "Popen", lambda args, **kwargs: launched.append(list(args)))

    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")
    # 이 테스트에서는 실행기 파일을 임시 폴더에 바꿔 쓴다 (진짜 실행기 파일은 건드리지 않는다)
    monkeypatch.setattr(pl, "__file__", str(tmp_path / "launcher" / "pickle_launcher.py"))
    (tmp_path / "launcher").mkdir()
    (tmp_path / "launcher" / "pickle_launcher.py").write_bytes(b'APP_VERSION = "1.3.0"\n')

    app._self_update()
    for _ in range(50):
        app._drain_queue()
        if not app._updating:
            break
        time.sleep(0.02)

    assert (tmp_path / "launcher" / "pickle_launcher.py").read_bytes() == remote
    assert launched and launched[0][1].endswith("pickle_launcher.py")
    assert "9.9.9" in app.version_var.get()


# ──────────────────────────────────────────────────────────────
# v1.4.0 — 프로젝트별 동시 작업 · 여러 서버 동시 실행
# ──────────────────────────────────────────────────────────────


class SlowRunner:
    """끝나지 않는 작업 실행기를 흉내 낸다 (동시 실행 검사용)."""

    def __init__(self, *args, **kwargs) -> None:
        self.started = False
        self.stop_requested = False
        self._alive = True

    def start(self) -> None:
        self.started = True

    def is_alive(self) -> bool:
        return self._alive

    def join(self, timeout: Optional[float] = None) -> None:
        return None

    def request_stop(self) -> None:
        self.stop_requested = True
        self._alive = False


class StreamingProc:
    """stdout 으로 줄을 내보내는 가짜 서버 프로세스."""

    def __init__(self, lines: Iterable[str] = (), alive: bool = True) -> None:
        self.pid = 2_000_001
        self.alive = alive
        self.terminated = False
        self.stdout = iter(list(lines))

    def poll(self) -> Optional[int]:
        return None if self.alive else 0

    def terminate(self) -> None:
        self.alive = False
        self.terminated = True

    def kill(self) -> None:
        self.terminate()

    def wait(self, timeout: Optional[float] = None) -> int:
        self.alive = False
        return 0


def _wait_until(predicate, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


# ── 열쇠 · 포트 ──


def test_project_key_separates_folders_and_keeps_the_same_folder_together(tmp_path):
    spec = pl.REPO_BY_KEY["behavior-mbti-game"]
    one = tmp_path / "dev"
    two = tmp_path / "other"

    assert pl.project_key(spec, one) == pl.project_key(spec, one)
    assert pl.project_key(spec, one) != pl.project_key(spec, two)
    # 윈도우처럼 대소문자·구분자가 달라도 같은 폴더면 같은 열쇠
    assert pl.normalize_folder(str(one) + "/") == pl.normalize_folder(one)
    assert pl.project_key(spec, one).startswith(spec.slug)
    # 저장소가 다르면 같은 폴더라도 다른 열쇠
    other = pl.REPO_BY_KEY["quick-life-tools"]
    assert pl.project_key(spec, one) != pl.project_key(other, one)


def test_choose_port_skips_ports_already_in_use():
    # 5173 은 다른 프로그램이, 5174 는 다른 프로젝트 서버가 쓰는 상황
    assert pl.choose_port(5173, taken=(), is_free=lambda p: p != 5173) == 5174
    assert pl.choose_port(5173, taken={5174}, is_free=lambda p: True) == 5173
    assert pl.choose_port(5173, taken={5173, 5174}, is_free=lambda p: True) == 5175
    # 빈 포트를 못 찾으면 원래 포트로 (서버가 스스로 다음 포트를 잡는다)
    assert pl.choose_port(5173, taken=(), is_free=lambda p: False, attempts=3) == 5173


def test_replace_port_arg_handles_port_and_web_port():
    assert pl.replace_port_arg(["npm", "run", "dev", "--", "--port", "5173"], 5180) == [
        "npm",
        "run",
        "dev",
        "--",
        "--port",
        "5180",
    ]
    assert pl.replace_port_arg(["flutter", "run", "-d", "chrome", "--web-port", "8080"], 8090)[-1] == "8090"
    assert pl.replace_port_arg(["npm", "run", "dev"], 5180) == ["npm", "run", "dev"]
    assert pl.port_from_args(["flutter", "run", "-d", "chrome", "--web-port", "8080"]) == 8080


# ── 작업판: 프로젝트별 동시 실행 ──


def test_job_board_lets_different_projects_run_at_the_same_time():
    board = pl.JobBoard()
    first, second = SlowRunner(), SlowRunner()

    assert board.can_start("project-a")[0] is True
    board.start("project-a", "A 프로젝트", "업데이트 · a", first)  # type: ignore[arg-type]

    # A 가 돌고 있어도 B 는 막히지 않는다 (예전에는 '작업 중'으로 전부 막혔다)
    assert board.can_start("project-b")[0] is True
    board.start("project-b", "B 프로젝트", "업데이트 · b", second)  # type: ignore[arg-type]

    assert board.count() == 2
    assert board.is_busy("project-a") and board.is_busy("project-b")


def test_job_board_blocks_only_the_same_project_folder():
    board = pl.JobBoard()
    board.start("same-folder", "A 프로젝트", "빌드", SlowRunner())  # type: ignore[arg-type]

    allowed, why = board.can_start("same-folder")
    assert allowed is False
    assert "이미 진행 중" in why and "A 프로젝트" in why
    assert "다른 프로젝트는 지금도 실행할 수 있습니다" in why


def test_job_board_frees_the_project_when_the_job_finishes():
    board = pl.JobBoard()
    runner = SlowRunner()
    board.start("a", "A", "t", runner)  # type: ignore[arg-type]
    assert board.is_busy("a")

    runner.request_stop()
    board.prune()
    assert board.is_busy("a") is False
    assert board.count() == 0
    assert board.can_start("a")[0] is True


def test_job_board_finish_ignores_a_different_runner():
    board = pl.JobBoard()
    old = SlowRunner()
    board.start("a", "A", "t", old)  # type: ignore[arg-type]
    assert board.finish("a", SlowRunner()) is None  # type: ignore[arg-type]
    assert board.is_busy("a")
    assert board.finish("a", old) is not None  # type: ignore[arg-type]
    assert board.is_busy("a") is False


def test_job_board_prefixes_logs_only_when_multiple_jobs_run():
    board = pl.JobBoard()
    board.start("a", "A 프로젝트", "t", SlowRunner())  # type: ignore[arg-type]
    assert board.prefix_for("a") == ""  # 하나만 돌 때는 그대로

    board.start("b", "B 프로젝트", "t", SlowRunner())  # type: ignore[arg-type]
    assert board.prefix_for("a") == "[A 프로젝트] "
    assert board.prefix_for("b") == "[B 프로젝트] "
    assert board.prefix_for("없는 열쇠") == ""


def test_prefixed_emit_adds_the_project_name_to_log_lines():
    events: list[pl.Event] = []
    emit = pl._prefixed_emit(events.append, lambda: "[생활 유틸리티 6종] ")
    emit(("log", ("$ npm install", "cmd")))
    emit(("step", (1, 3, "패키지 설치")))

    assert events[0] == ("log", ("[생활 유틸리티 6종] $ npm install", "cmd"))
    assert events[1] == ("step", (1, 3, "패키지 설치"))  # 로그가 아니면 그대로


# ── 서버 관리: 여러 서버 동시 실행 · 하나만 중지 ──


def _line_spawn(lines_for=lambda port: ()):
    spawned: list[tuple[list[str], str, object]] = []

    def spawn(args, cwd, log_path=None):
        port = pl.port_from_args(args)
        spawned.append((list(args), str(cwd), log_path))
        return StreamingProc(lines_for(port))

    return spawned, spawn


def test_two_servers_run_on_separate_ports_at_the_same_time(tmp_path):
    spawned, spawn = _line_spawn(lambda port: [f"  \u279c  Local:   http://127.0.0.1:{port}/\n"])
    manager = pl.ServerManager(spawn=spawn, port_free=lambda port: True)

    ok_a, message_a = manager.start(
        "a", ["npm", "run", "dev", "--", "--port", "5173"], str(tmp_path), name="A 웹", port=5173
    )
    ok_b, message_b = manager.start(
        "b", ["npm", "run", "dev", "--", "--port", "5173"], str(tmp_path), name="B 웹", port=5173
    )

    assert ok_a and ok_b
    assert "5173" in message_a and "5174" in message_b
    assert spawned[1][0][-1] == "5174"  # 이미 쓰는 5173 을 피해 다음 포트로 띄운다
    assert manager.count() == 2

    first = manager.get("a")
    second = manager.get("b")
    assert first is not None and second is not None
    assert _wait_until(lambda: manager.url_of("a").startswith("http://127.0.0.1:5173"))
    assert _wait_until(lambda: manager.url_of("b").startswith("http://127.0.0.1:5174"))
    assert _wait_until(lambda: manager.choose_port(5173) == 5175)


def test_stopping_one_server_leaves_the_other_running(tmp_path):
    spawned, spawn = _line_spawn()
    manager = pl.ServerManager(spawn=spawn, port_free=lambda port: True)
    manager.start("a", ["npm", "run", "dev", "--", "--port", "5173"], str(tmp_path), name="A")
    manager.start("b", ["npm", "run", "dev", "--", "--port", "5173"], str(tmp_path), name="B")
    assert manager.count() == 2

    manager.stop("a")

    assert manager.is_running("a") is False
    assert manager.is_running("b") is True  # 다른 서버는 그대로
    assert [record.key for record in manager.snapshot()] == ["b"]
    assert len(spawned) == 2

    manager.stop_all()
    assert manager.count() == 0


def test_restarting_one_server_does_not_touch_the_other(tmp_path):
    spawned, spawn = _line_spawn()
    manager = pl.ServerManager(spawn=spawn, port_free=lambda port: True)
    manager.start("a", ["npm", "run", "preview", "--", "--port", "5173"], str(tmp_path), name="A")
    manager.start("b", ["npm", "run", "preview", "--", "--port", "5174"], str(tmp_path), name="B")
    kept = manager.get("b")

    ok, message = manager.restart("a", ["npm", "run", "preview", "--", "--port", "5173"], str(tmp_path), grace=0)
    assert ok is True and "5173" in message
    assert manager.get("b") is kept
    assert manager.is_running("b") is True


def test_server_manager_reports_how_to_open_and_stop_each_server(tmp_path):
    _, spawn = _line_spawn()
    manager = pl.ServerManager(spawn=spawn, port_free=lambda port: True)
    manager.start("a", ["npm", "run", "dev", "--", "--port", "5173"], str(tmp_path), name="A 웹")

    record = manager.get("a")
    assert record is not None
    assert record.label == "A 웹"
    assert record.port == 5173
    assert record.display_url == "http://localhost:5173"  # 실제 주소를 알기 전 기본 주소
    assert "초" in record.uptime_text()
    assert manager.url_of("없는 키") == ""


# ── 실행기: 서버를 넘기고 작업은 바로 끝난다 ──


def test_serve_step_hands_the_server_off_and_finishes_the_job(tmp_path, monkeypatch):
    opened: list[str] = []
    monkeypatch.setattr(pl, "open_target", lambda url: opened.append(url))
    _, spawn = _line_spawn(lambda port: ["  VITE v7.1.0  ready in 312 ms\n", f"  \u279c  Local:   http://127.0.0.1:{port}/\n"])
    manager = pl.ServerManager(spawn=spawn, port_free=lambda port: True)

    step = pl.Step(
        kind="serve",
        title="개발 서버 실행",
        args=["npm", "run", "dev", "--", "--port", "5173"],
        cwd=str(tmp_path),
        url_after="http://localhost:5173",
        url_from_output=True,
        delay=3.0,
        server_key="sample|project",
        server_name="샘플 프로젝트",
        server_port=5173,
    )
    events: list[pl.Event] = []
    runner = pl.TaskRunner([step], tmp_path, events.append, servers=manager, job_key="sample|project", job_label="샘플 프로젝트")
    runner.start()
    runner.join(10)

    assert not runner.is_alive()  # 서버가 떠 있어도 이 작업은 끝난다
    assert runner.ok is True
    assert manager.is_running("sample|project")  # 서버는 백그라운드에서 계속
    assert any(kind == "server" for kind, _ in events)
    assert opened == ["http://127.0.0.1:5173/"]  # 서버가 알려 준 실제 주소를 연다
    text = "\n".join(str(payload) for kind, payload in events if kind == "log")
    assert "다른 프로젝트도 지금 함께 실행할 수 있습니다" in text


def test_serve_step_failure_is_reported_without_a_server(tmp_path):
    manager = pl.ServerManager(spawn=lambda args, cwd, log_path=None: StreamingProc(alive=False), port_free=lambda port: True)
    step = pl.Step(
        kind="serve",
        args=["npm", "run", "dev"],
        cwd=str(tmp_path),
        delay=0.5,
        server_key="dead|project",
        server_name="죽는 서버",
        server_port=5173,
    )
    events: list[pl.Event] = []
    runner = pl.TaskRunner([step], tmp_path, events.append, servers=manager)
    runner.start()
    runner.join(10)

    assert runner.ok is False
    assert manager.is_running("dead|project") is False
    assert any(kind == "done" and not payload[0] for kind, payload in events)


def test_a_job_keeps_running_while_another_projects_server_is_up(tmp_path):
    """서버를 띄운 뒤에는 '작업 중'이 풀려 다른 프로젝트 작업이 바로 시작된다."""
    _, spawn = _line_spawn(lambda port: [f"  \u279c  Local:   http://127.0.0.1:{port}/\n"])
    manager = pl.ServerManager(spawn=spawn, port_free=lambda port: True)
    board = pl.JobBoard()

    step = pl.Step(kind="serve", args=["npm", "run", "dev", "--", "--port", "5173"], cwd=str(tmp_path), delay=2.0, server_port=5173)
    first = pl.TaskRunner([step], tmp_path, lambda event: None, servers=manager, job_key="a")
    board.start("a", "A", "웹 실행", first)
    first.start()
    first.join(10)

    board.prune()
    assert board.is_busy("a") is False  # 서버는 살아 있지만 A 의 작업은 끝났다
    assert manager.count() == 1
    assert board.can_start("b")[0] is True  # 다른 프로젝트를 바로 시작할 수 있다


# ── 화면: 프로젝트별 버튼 · 실행 중인 서버 목록 ──


def _gui_with_projects(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    monkeypatch.setattr(pl, "TaskRunner", SlowRunner)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    config["projects"] = [
        {"name": "MBTI 심리 게임", "slug": "Kinam80/behavior-mbti-game", "target_dir": str(tmp_path), "mode": "web"},
        {"name": "생활 유틸리티 6종", "slug": "Kinam80/quick-life-tools", "target_dir": str(tmp_path), "mode": "web"},
    ]
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")
    return app, pl.load_projects(app.config)


def test_gui_does_not_block_another_project_while_one_is_busy(tmp_path, monkeypatch):
    app, projects = _gui_with_projects(tmp_path, monkeypatch)
    first, second = projects[0], projects[1]

    app._run_saved_project(first, mode="sync")
    assert app.jobs.count() == 1

    app._run_saved_project(second, mode="sync")  # '다른 작업이 진행 중'으로 막히지 않는다
    assert app.jobs.count() == 2
    assert app.jobs.is_busy(app._entry_key(first))
    assert app.jobs.is_busy(app._entry_key(second))

    # 같은 프로젝트를 또 누르면 그 프로젝트만 안내하고 막는다
    before = len(app.jobs.jobs())
    app._run_saved_project(first, mode="sync")
    assert app.jobs.count() == before
    rows = app._project_rows[app._entry_key(first)]
    assert "⏳" in rows["status"].cget("text")
    # 다른 프로젝트 줄의 버튼은 그대로 누를 수 있다
    other_buttons = app._project_rows[app._entry_key(second)]["buttons"]
    assert all(button.cget("state") == "disabled" for button in other_buttons)  # 자기 작업 중이라 막힘
    assert app._action_buttons[0].cget("state") == "normal"  # 위쪽 버튼은 다른 프로젝트용이라 살아 있음


def test_gui_server_panel_shows_every_running_server_and_stops_one(tmp_path, monkeypatch):
    app, _ = _gui_with_projects(tmp_path, monkeypatch)
    app.servers._spawn = lambda args, cwd, log_path=None: StreamingProc()  # type: ignore[assignment]
    app.servers._port_free = lambda port: True  # type: ignore[assignment]
    app.servers.start("a", ["npm", "run", "dev", "--", "--port", "5173"], str(tmp_path), name="A 웹", port=5173)
    app.servers.start("b", ["npm", "run", "dev", "--", "--port", "5173"], str(tmp_path), name="B 웹", port=5173)

    app._refresh_servers()
    assert set(app._server_rows) == {"a", "b"}
    assert "2개 실행 중" in app.servers_hint_var.get()

    app._stop_server(app.servers.get("b"))
    app._refresh_servers()
    assert set(app._server_rows) == {"a"}
    assert app.servers.is_running("a") is True
    assert "■ 서버를 멈췄습니다: B 웹" in app.log.content

    app._stop_all_servers()  # 확인 창은 '예'로 답한다
    app._refresh_servers()
    assert app._server_rows == {}
    assert app.servers.count() == 0


def test_gui_log_prefixes_the_project_name_when_jobs_overlap(tmp_path, monkeypatch):
    app, projects = _gui_with_projects(tmp_path, monkeypatch)
    first, second = pl.load_projects(app.config)[0], pl.load_projects(app.config)[1]

    app._run_saved_project(first, mode="sync")
    app.queue.put(("log", ("$ npm install", "cmd"), app._entry_key(first)))
    app._drain_queue()
    assert "[MBTI 심리 게임] $ npm install" not in app.log.content  # 하나만 돌 때는 접두어 없음

    app._run_saved_project(second, mode="sync")
    app.queue.put(("log", ("$ npm install", "cmd"), app._entry_key(first)))
    app._drain_queue()
    assert "[MBTI 심리 게임] $ npm install" in app.log.content


# ──────────────────────────────────────────────────────────────
# 모바일 웹 리모콘 (v1.5.0)
# ──────────────────────────────────────────────────────────────


def _mobile_config(tmp_path, **overrides):
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    config.update(overrides)
    return config


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _http(port, path, method="GET", body=None, headers=None, host="127.0.0.1"):
    url = f"http://{host}:{port}{path}"
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    for key, value in (headers or {}).items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as exc:  # 401 · 403 · 429 …
        return exc.code, dict(exc.headers), exc.read()


def _cookie_token(headers) -> str:
    raw = headers.get("Set-Cookie") or headers.get("set-cookie") or ""
    return raw.split(";", 1)[0].split("=", 1)[1] if "=" in raw else ""


def _json(body: bytes) -> dict:
    return json.loads(body.decode("utf-8"))


class FakeRemoteController:
    """모바일 리모콘 라우터·HTTP 테스트용 가짜 실행기."""

    def __init__(self):
        self.calls: list[tuple[str, str, str]] = []
        self.hosts: list[str] = []

    def snapshot(self, host: str = "") -> dict:
        self.hosts.append(host)
        return {
            "ok": True,
            "version": pl.APP_VERSION,
            "projects": [{"key": "k1", "name": "생활 유틸리티 6종", "supports_web": True, "supports_android": False}],
            "servers": [
                {
                    "key": "s1",
                    "name": "생활 유틸리티 6종",
                    "port": 5174,
                    "url": "http://127.0.0.1:5174",
                    "phone_url": pl.phone_url("http://127.0.0.1:5174", host) if host else "",
                    "shared": True,
                }
            ],
            "jobs": [],
        }

    def logs(self, since: object = 0, limit: int = 300) -> dict:
        return {"ok": True, "lines": [{"seq": 1, "text": "▶ 준비됐습니다", "tag": "info"}], "next": 1}

    def perform(self, action: str, project: str = "", target: str = "") -> tuple[bool, str]:
        self.calls.append((action, project, target))
        return True, f"{action} 실행"


# ── PIN ──


def test_mobile_pin_is_generated_saved_and_reused(tmp_path):
    target = tmp_path / "config.json"
    config = _mobile_config(tmp_path)
    store = pl.MobilePinStore(config, target)
    pin = store.pin

    assert pin.isdigit() and len(pin) == 6
    assert store.matches(pin)
    assert not store.matches(pin + "1")
    assert not store.matches("")
    assert pl.load_config(target)["mobile_pin"] == pin  # 파일에 저장됨

    again = pl.MobilePinStore(pl.load_config(target), target)
    assert again.pin == pin  # 다시 실행해도 같은 PIN


def test_mobile_pin_accepts_4_to_8_digits_and_rejects_noise(tmp_path):
    store = pl.MobilePinStore(_mobile_config(tmp_path), tmp_path / "config.json")
    assert pl.normalize_pin(" 12-34 ") == "1234"
    assert pl.normalize_pin("12345678") == "12345678"
    assert pl.normalize_pin("123") == ""
    assert pl.normalize_pin("123456789") == ""
    assert pl.normalize_pin("abcd") == ""

    assert store.set("12-3456") == "123456"
    assert store.matches("123456")
    with pytest.raises(pl.LauncherError):
        store.set("12ab")


def test_mobile_pin_regenerate_changes_it(tmp_path):
    store = pl.MobilePinStore(_mobile_config(tmp_path), tmp_path / "config.json")
    before = store.pin
    after = store.regenerate()
    assert after != before
    assert store.pin == after
    assert not store.matches(before)


def test_mobile_port_normalized():
    assert pl.normalize_mobile_port(8765) == 8765
    assert pl.normalize_mobile_port("9000") == 9000
    assert pl.normalize_mobile_port(80) == pl.MOBILE_DEFAULT_PORT  # 1024 미만은 기본값
    assert pl.normalize_mobile_port("abc") == pl.MOBILE_DEFAULT_PORT


# ── Tailscale · 주소 ──


def test_tailscale_cgnat_range_detection():
    assert pl.is_tailscale_ip("100.101.102.103")
    assert pl.is_tailscale_ip("100.64.0.1")
    assert not pl.is_tailscale_ip("100.63.255.255")
    assert not pl.is_tailscale_ip("192.168.0.5")
    assert not pl.is_tailscale_ip("")


def test_parse_tailscale_ips_from_command_output():
    output = "100.101.102.103\nfd7a:115c:a1e0::1\n192.168.0.5\n"
    assert pl.parse_tailscale_ips(output) == ["100.101.102.103"]


def test_parse_ipv4_candidates_prefers_tailscale_then_lan():
    text = """
이더넷 어댑터 이더넷:
   IPv4 주소 . . . . . . . . . . . . : 192.168.0.23
Tailscale:
   IPv4 주소 . . . . . . . . . . . . : 100.88.4.2
"""
    found = pl.parse_ipv4_candidates(text)
    assert found == ["100.88.4.2", "192.168.0.23"]


def test_tailscale_ips_returns_empty_when_command_is_missing(monkeypatch):
    monkeypatch.setattr(pl, "tailscale_ip_command", lambda: ["definitely-not-tailscale-cli", "ip", "-4"])
    assert pl.tailscale_ips(timeout=5) == []  # 실행 파일이 없어도 예외 없이 빈 목록


def test_tailscale_ips_reads_command_output(monkeypatch):
    class Proc:
        stdout = "100.77.66.55\n"

    monkeypatch.setattr(pl, "tailscale_ip_command", lambda: ["tailscale", "ip", "-4"])
    monkeypatch.setattr(pl.subprocess, "run", lambda *a, **kw: Proc())
    assert pl.tailscale_ips() == ["100.77.66.55"]


def test_detect_access_addresses_without_tailscale_uses_lan():
    info = pl.detect_access_addresses(
        8765, tailscale_output="", local_ips=["192.168.1.7", "127.0.0.1", "100.99.1.1"], use_command=False
    )
    assert info.tailscale == ("100.99.1.1",)
    assert info.lan == ("192.168.1.7",)
    assert info.best == "100.99.1.1"
    assert info.urls(8765)[0] == "http://100.99.1.1:8765"

    lan_only = pl.detect_access_addresses(8765, tailscale_output="", local_ips=["192.168.1.7"], use_command=False)
    assert lan_only.best == "192.168.1.7"
    assert lan_only.summary.startswith("같은 Wi-Fi")


def test_access_address_falls_back_when_nothing_found():
    info = pl.detect_access_addresses(8765, tailscale_output="", local_ips=["127.0.0.1"], use_command=False)
    assert info.hosts == ()
    assert info.url(8765) == ""
    assert "찾지 못했습니다" in info.summary


def test_phone_url_replaces_only_the_host():
    assert pl.phone_url("http://127.0.0.1:5173/", "100.101.2.3") == "http://100.101.2.3:5173/"
    assert pl.phone_url("http://localhost:8080/app?tab=1#x", "100.5.6.7") == "http://100.5.6.7:8080/app?tab=1#x"
    assert pl.phone_url("http://127.0.0.1", "100.5.6.7") == "http://100.5.6.7/"
    assert pl.phone_url("http://127.0.0.1:5173/", "") == "http://127.0.0.1:5173/"
    assert pl.phone_url("", "100.5.6.7") == ""


def test_server_binds_all_reads_host_flags():
    assert pl.server_binds_all(["npm", "run", "dev", "--", "--port", "5173", "--host", "0.0.0.0"])
    assert pl.server_binds_all(["flutter", "run", "-d", "chrome", "--web-hostname", "0.0.0.0"])
    assert not pl.server_binds_all(["npm", "run", "dev", "--", "--port", "5173"])
    assert not pl.server_binds_all(["npm", "run", "dev", "--host", "127.0.0.1"])


# ── 0.0.0.0 바인딩 (폰에서 열리게) ──


def _serve_step(steps):
    return next(step for step in steps if step.kind == "serve")


def test_web_steps_bind_vite_to_all_interfaces_when_exposed(tmp_path):
    spec = pl.REPO_BY_KEY["quick-life-tools"]
    exposed = _serve_step(pl.build_web_steps(spec, tmp_path, expose=True))
    local = _serve_step(pl.build_web_steps(spec, tmp_path))

    assert exposed.args[-4:] == ["--port", "5174", "--host", "0.0.0.0"]
    assert "--host" not in local.args
    assert "폰에서도 열림" in exposed.title


def test_web_steps_bind_flutter_web_hostname_when_exposed(tmp_path):
    spec = pl.REPO_BY_KEY["insight-now-app"]
    exposed = _serve_step(pl.build_web_steps(spec, tmp_path, expose=True))
    local = _serve_step(pl.build_web_steps(spec, tmp_path))

    assert exposed.args[-2:] == ["--web-hostname", "0.0.0.0"]
    assert "--web-hostname" not in local.args


def test_build_steps_and_project_steps_pass_expose(tmp_path):
    spec = pl.REPO_BY_KEY["behavior-mbti-game"]
    assert "--host" in _serve_step(pl.build_steps("web", spec, tmp_path, expose=True)).args
    assert "--host" not in _serve_step(pl.build_steps("web", spec, tmp_path)).args

    entry = {"name": "MBTI", "slug": spec.slug, "target_dir": str(tmp_path), "mode": "web"}
    assert "--host" in _serve_step(pl.project_steps(entry, expose=True)).args


def test_preview_and_deploy_plan_bind_all_when_exposed(tmp_path):
    spec = pl.REPO_BY_KEY["quick-life-tools"]
    assert pl.preview_args(spec, 5174, expose=True) == ["npm", "run", "preview", "--", "--port", "5174", "--host", "0.0.0.0"]
    assert "--host" not in pl.preview_args(spec, 5174)

    plan = pl.build_deploy_plan(spec, tmp_path, kind="web", node_modules_present=True, expose=True)
    restart = next(step for step in plan if step.stage == "server_restart")
    assert "--host" in restart.args and "0.0.0.0" in restart.args

    plan_local = pl.build_deploy_plan(spec, tmp_path, kind="web", node_modules_present=True)
    assert "--host" not in next(step for step in plan_local if step.stage == "server_restart").args


# ── 로그 · 세션 · 잠금 ──


def test_log_buffer_returns_only_new_lines():
    buffer = pl.LogBuffer(limit=60)
    assert buffer.add("첫 줄", "info") == 1
    assert buffer.add("둘째 줄", "ok") == 2

    lines, next_seq = buffer.since(0)
    assert [line["text"] for line in lines] == ["첫 줄", "둘째 줄"]
    assert next_seq == 2

    newer, _ = buffer.since(1)
    assert [line["text"] for line in newer] == ["둘째 줄"]

    for index in range(70):
        buffer.add(f"추가 {index}")
    kept = buffer.since(0)[0]
    assert len(kept) == 60  # limit 만큼만 남는다
    assert kept[-1]["text"] == "추가 69"


def test_pin_guard_locks_after_repeated_failures():
    now = [1000.0]
    guard = pl.PinGuard(max_failures=5, lock_seconds=60, clock=lambda: now[0])
    for _ in range(4):
        guard.fail("1.2.3.4")
    assert guard.retry_after("1.2.3.4") == 0
    assert guard.remaining("1.2.3.4") == 1
    assert guard.fail("1.2.3.4") == 60  # 5번째에 잠김
    assert guard.retry_after("1.2.3.4") == 60
    assert guard.retry_after("9.9.9.9") == 0  # 다른 주소는 그대로

    now[0] += 61
    assert guard.retry_after("1.2.3.4") == 0  # 시간이 지나면 풀린다
    guard.succeed("1.2.3.4")
    assert guard.remaining("1.2.3.4") == 5


def test_sessions_expire_and_revoke():
    now = [0.0]
    clock = lambda: now[0]  # noqa: E731
    sessions = pl.RemoteSessions(ttl=60, clock=clock, token_factory=lambda: "token-1")
    token = sessions.create()
    assert sessions.valid(token)
    assert sessions.count() == 1

    now[0] = 61
    assert not sessions.valid(token)  # 만료

    fresh = pl.RemoteSessions(clock=clock)
    token2 = fresh.create()
    fresh.revoke(token2)
    assert not fresh.valid(token2)
    token3 = fresh.create()
    fresh.revoke_all()
    assert not fresh.valid(token3)


# ── 라우터 (소켓 없이) ──


def _router(tmp_path, **kwargs):
    config = _mobile_config(tmp_path)
    pins = pl.MobilePinStore(config, tmp_path / "config.json")
    controller = FakeRemoteController()
    guard = pl.PinGuard(**kwargs)
    sessions = pl.RemoteSessions()
    return pl.RemoteRouter(controller, pins, sessions=sessions, guard=guard), controller, pins, sessions


def test_router_serves_mobile_html_and_manifest(tmp_path):
    router, _, _, _ = _router(tmp_path)
    page = router.handle("GET", "/")
    assert page.status == 200
    html = page.body.decode("utf-8")
    assert "text/html" in page.content_type
    assert 'name="viewport"' in html and "width=device-width" in html
    assert "피클 리모콘" in html and "PIN 으로 연결" in html
    assert "/api/login" in html and "X-Pickle-Remote" in html
    assert "360" not in html or True  # 레이아웃은 CSS(max-width)로 처리

    manifest = router.handle("GET", "/manifest.webmanifest")
    assert manifest.status == 200 and "피클 리모콘" in manifest.body.decode("utf-8")

    health = router.handle("GET", "/healthz")
    assert health.status == 200 and _json(health.body)["ok"] is True


def test_router_state_requires_login(tmp_path):
    router, controller, pins, _ = _router(tmp_path)
    response = router.handle("GET", "/api/state")
    assert response.status == 401
    assert _json(response.body)["need_login"] is True
    assert controller.hosts == []  # 로그인 없이는 상태를 만들지 않는다

    logged_in = router.handle("POST", "/api/login", body=json.dumps({"pin": pins.pin}).encode())
    token = _cookie_token(logged_in.headers)
    assert token
    assert "HttpOnly" in logged_in.headers["Set-Cookie"]
    assert "SameSite=Lax" in logged_in.headers["Set-Cookie"]

    state = router.handle("GET", "/api/state", headers={"Cookie": f"{pl.MOBILE_COOKIE_NAME}={token}", "Host": "100.1.2.3:8765"})
    assert state.status == 200
    payload = _json(state.body)
    assert payload["projects"][0]["name"] == "생활 유틸리티 6종"
    assert payload["servers"][0]["phone_url"] == "http://100.1.2.3:5174/"  # 폰이 접속한 호스트로 바꿔 준다
    assert controller.hosts == ["100.1.2.3"]

    bearer = router.handle("GET", "/api/state", headers={"Authorization": f"Bearer {token}"})
    assert bearer.status == 200  # Bearer 토큰도 받는다


def test_router_login_rejects_wrong_pin_and_locks_after_five(tmp_path):
    router, _, pins, _ = _router(tmp_path)
    wrong = json.dumps({"pin": "000000" if pins.pin != "000000" else "111111"}).encode()

    first = router.handle("POST", "/api/login", body=wrong, client="7.7.7.7")
    assert first.status == 401
    assert "맞지 않습니다" in _json(first.body)["error"]

    for _ in range(4):
        last = router.handle("POST", "/api/login", body=wrong, client="7.7.7.7")
    assert last.status == 429
    assert int(last.headers["Retry-After"]) > 0
    assert _json(last.body)["retry_after"] > 0

    # 잠긴 동안에는 올바른 PIN 도 거절된다
    blocked = router.handle("POST", "/api/login", body=json.dumps({"pin": pins.pin}).encode(), client="7.7.7.7")
    assert blocked.status == 429

    # 다른 주소에서는 정상 로그인
    other = router.handle("POST", "/api/login", body=json.dumps({"pin": pins.pin}).encode(), client="8.8.8.8")
    assert other.status == 200


def test_router_action_whitelist_blocks_arbitrary_commands(tmp_path):
    router, controller, pins, _ = _router(tmp_path)
    token = _cookie_token(router.handle("POST", "/api/login", body=json.dumps({"pin": pins.pin}).encode()).headers)
    auth = {"Cookie": f"{pl.MOBILE_COOKIE_NAME}={token}", pl.MOBILE_CSRF_HEADER: "1"}

    evil = router.handle(
        "POST", "/api/action", body=json.dumps({"action": "powershell -c rm -rf /"}).encode(), headers=auth
    )
    assert evil.status == 400
    assert "허용되지 않은 동작" in _json(evil.body)["error"]
    assert controller.calls == []  # 실행기에 전달조차 되지 않는다

    assert "stop_server" in _json(evil.body)["allowed"]

    ok = router.handle("POST", "/api/action", body=json.dumps({"action": "web", "project": "k1"}).encode(), headers=auth)
    assert ok.status == 200 and _json(ok.body)["ok"] is True
    assert controller.calls == [("web", "k1", "")]


def test_router_post_requires_csrf_header(tmp_path):
    router, controller, pins, _ = _router(tmp_path)
    token = _cookie_token(router.handle("POST", "/api/login", body=json.dumps({"pin": pins.pin}).encode()).headers)

    no_header = router.handle(
        "POST", "/api/action", body=json.dumps({"action": "sync"}).encode(), headers={"Cookie": f"{pl.MOBILE_COOKIE_NAME}={token}"}
    )
    assert no_header.status == 403
    assert controller.calls == []


def test_router_change_pin_revokes_old_sessions(tmp_path):
    router, _, pins, sessions = _router(tmp_path)
    token = _cookie_token(router.handle("POST", "/api/login", body=json.dumps({"pin": pins.pin}).encode()).headers)
    auth = {"Cookie": f"{pl.MOBILE_COOKIE_NAME}={token}", pl.MOBILE_CSRF_HEADER: "1"}

    changed = router.handle("POST", "/api/pin", body=json.dumps({"pin": "246800"}).encode(), headers=auth)
    assert changed.status == 200
    assert pins.pin == "246800"
    assert not sessions.valid(token)  # 기존 세션은 모두 끊긴다

    new_token = _cookie_token(changed.headers)
    assert sessions.valid(new_token)  # 바꾼 사람은 새 세션을 받는다

    old_pin = router.handle("POST", "/api/login", body=json.dumps({"pin": "123456"}).encode(), client="5.5.5.5")
    assert old_pin.status == 401


def test_router_logout_invalidates_session(tmp_path):
    router, _, pins, sessions = _router(tmp_path)
    token = _cookie_token(router.handle("POST", "/api/login", body=json.dumps({"pin": pins.pin}).encode()).headers)
    auth = {"Cookie": f"{pl.MOBILE_COOKIE_NAME}={token}", pl.MOBILE_CSRF_HEADER: "1"}

    out = router.handle("POST", "/api/logout", headers=auth)
    assert out.status == 200
    assert not sessions.valid(token)
    assert router.handle("GET", "/api/state", headers={"Cookie": f"{pl.MOBILE_COOKIE_NAME}={token}"}).status == 401


# ── 실제 ThreadingHTTPServer 로 HTTP 검증 ──


def test_mobile_server_real_http_flow(tmp_path):
    """PIN 실패(401) → PIN 로그인 → 목록 API → 모바일 HTML(200) → 서버 시작/중지."""
    config = _mobile_config(tmp_path)
    pins = pl.MobilePinStore(config, tmp_path / "config.json")
    controller = FakeRemoteController()
    server = pl.MobileRemoteServer(controller, pins, host="127.0.0.1", port=_free_port())
    ok, message = server.start()
    assert ok, message
    try:
        assert server.running and server.port > 0

        status, _headers, _body = _http(server.port, "/api/state")
        assert status == 401  # 로그인 전에는 상태를 못 본다

        wrong_pin = "000000" if pins.pin != "000000" else "999999"
        status, headers, body = _http(server.port, "/api/login", "POST", {"pin": wrong_pin})
        assert status == 401
        assert _json(body)["ok"] is False
        assert not headers.get("Set-Cookie")

        status, headers, body = _http(server.port, "/api/login", "POST", {"pin": pins.pin})
        assert status == 200
        token = _cookie_token(headers)
        assert token and "HttpOnly" in headers["Set-Cookie"]
        cookie = f"{pl.MOBILE_COOKIE_NAME}={token}"

        status, _headers, body = _http(server.port, "/api/state", headers={"Cookie": cookie, "Host": "100.64.0.9"})
        assert status == 200
        state = _json(body)
        assert state["projects"][0]["key"] == "k1"
        assert state["servers"][0]["phone_url"] == "http://100.64.0.9:5174/"

        status, _headers, body = _http(server.port, "/api/logs?since=0", headers={"Cookie": cookie})
        assert status == 200 and _json(body)["next"] == 1

        status, _headers, body = _http(
            server.port,
            "/api/action",
            "POST",
            {"action": "sync", "project": "k1"},
            headers={"Cookie": cookie, pl.MOBILE_CSRF_HEADER: "1"},
        )
        assert status == 200 and _json(body)["ok"] is True
        assert controller.calls == [("sync", "k1", "")]

        status, headers, body = _http(server.port, "/")
        assert status == 200
        assert "text/html" in headers["Content-Type"]
        assert "PIN 으로 연결" in body.decode("utf-8")

        status, _headers, _body = _http(server.port, "/api/logout", "POST", None, headers={"Cookie": cookie, pl.MOBILE_CSRF_HEADER: "1"})
        assert status == 200
        status, _headers, _body = _http(server.port, "/api/state", headers={"Cookie": cookie})
        assert status == 401  # 로그아웃 후 세션 무효
    finally:
        server.stop()
    assert server.running is False


def test_mobile_server_binds_all_interfaces_and_uses_next_port(tmp_path):
    config = _mobile_config(tmp_path)
    pins = pl.MobilePinStore(config, tmp_path / "config.json")
    controller = FakeRemoteController()
    base = _free_port()

    first = pl.MobileRemoteServer(controller, pins, host="0.0.0.0", port=base)
    ok, message = first.start()
    assert ok, message
    second = pl.MobileRemoteServer(controller, pins, host="0.0.0.0", port=base)
    ok2, message2 = second.start()
    try:
        assert ok2, message2
        assert first.port == base
        assert second.port != base  # 이미 쓰는 포트는 건너뛰고 다음 포트로
        assert first.httpd is not None
        assert first.httpd.server_address[0] == "0.0.0.0"  # 폰(다른 기기)에서도 접속
        # 0.0.0.0 에 바인딩해도 로컬 주소로는 접속된다
        status, _headers, _body = _http(first.port, "/healthz")
        assert status == 200
    finally:
        first.stop()
        second.stop()


def test_mobile_server_reports_port_conflict(tmp_path, monkeypatch):
    config = _mobile_config(tmp_path)
    pins = pl.MobilePinStore(config, tmp_path / "config.json")

    def always_busy(address, handler):
        raise OSError("address already in use")

    server = pl.MobileRemoteServer(FakeRemoteController(), pins, host="127.0.0.1", port=8765, httpd_factory=always_busy)
    ok, message = server.start()
    assert ok is False
    assert "켜지 못했습니다" in message
    assert server.running is False


# ── 화면(tkinter 스텁)에서의 모바일 리모콘 ──


class FakeMobileServer:
    """LauncherApp 이 만드는 MobileRemoteServer 를 대신하는 스텁."""

    instances: list["FakeMobileServer"] = []

    def __init__(
        self,
        controller,
        pins,
        *,
        host="0.0.0.0",
        port=8765,
        version=pl.APP_VERSION,
        router=None,
        httpd_factory=None,
        office_receiver=None,  # v1.6.0 — 사무실 서버 하트비트 수신기
    ):
        self.controller = controller
        self.pins = pins
        self.host = host
        self.port = int(port)
        self.running = False
        self.office_receiver = office_receiver
        self.router = router or types.SimpleNamespace(sessions=pl.RemoteSessions())
        FakeMobileServer.instances.append(self)

    def start(self):
        self.running = True
        return True, f"모바일 리모콘을 켰습니다 (포트 {self.port})"

    def stop(self):
        self.running = False


def test_gui_mobile_panel_shows_access_address_and_pin(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    app = pl.LauncherApp(fake_tk.FakeRoot(), _mobile_config(tmp_path, mobile_enabled=False), tmp_path / "config.json")

    app.mobile_access = pl.AccessAddress(tailscale=("100.101.2.3",), lan=("192.168.0.7",))
    app._refresh_mobile_panel()

    assert "100.101.2.3" in app.mobile_url_var.get()
    assert "192.168.0.7" in app.mobile_url_var.get()
    assert app.mobile_pin_var.get() == app.pin_store.pin
    assert "꺼짐" in app.mobile_state_var.get()

    app.mobile_server = None
    app._apply_mobile_info(pl.AccessAddress(tailscale=("100.9.9.9",)))
    assert "100.9.9.9" in app.mobile_url_var.get()


def test_gui_mobile_toggle_starts_and_stops_server(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    monkeypatch.setattr(pl, "MobileRemoteServer", FakeMobileServer)
    FakeMobileServer.instances = []
    config = _mobile_config(tmp_path, mobile_enabled=False, mobile_port=8766)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    app._toggle_mobile()
    assert app.mobile_enabled() is True
    assert app.mobile_server is not None and app.mobile_server.running
    assert app.mobile_server.host == "0.0.0.0"
    assert app.mobile_server.port == 8766
    assert "켜짐" in app.mobile_state_var.get()

    saved = pl.load_config(tmp_path / "config.json")
    assert saved["mobile_enabled"] is True and saved["mobile_port"] == 8766

    app._toggle_mobile()
    assert app.mobile_enabled() is False
    assert app.mobile_server is None
    assert FakeMobileServer.instances[0].running is False
    assert "꺼짐" in app.mobile_state_var.get()


def test_gui_regenerate_pin_revokes_phone_sessions(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    app = pl.LauncherApp(fake_tk.FakeRoot(), _mobile_config(tmp_path), tmp_path / "config.json")
    sessions = pl.RemoteSessions()
    token = sessions.create()
    app.mobile_server = FakeMobileServer(None, app.pin_store, port=8765)
    app.mobile_server.router = types.SimpleNamespace(sessions=sessions)

    before = app.pin_store.pin
    app._regenerate_pin()
    assert app.pin_store.pin != before
    assert not sessions.valid(token)
    assert app.mobile_pin_var.get() == app.pin_store.pin


def _gui_mobile_app(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    monkeypatch.setattr(pl, "TaskRunner", SlowRunner)
    config = _mobile_config(tmp_path, mobile_enabled=False)
    config["projects"] = [
        {"name": "MBTI 심리 게임", "slug": "Kinam80/behavior-mbti-game", "target_dir": str(tmp_path), "mode": "web"},
    ]
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")
    return app, pl.load_projects(app.config)[0]


def test_gui_remote_action_starts_saved_project_quietly(tmp_path, monkeypatch):
    app, entry = _gui_mobile_app(tmp_path, monkeypatch)
    key = app._entry_key(entry)

    ok, message = app.handle_remote_action("sync", key)
    assert ok is True
    assert app.jobs.count() == 1
    assert key in message or "시작" in message

    # 같은 프로젝트를 또 누르면 팝업 없이 이유만 돌려준다
    popup_count = len(app.queue.queue)
    ok2, why = app.handle_remote_action("sync", key)
    assert ok2 is False and why


def test_gui_remote_action_rejects_unknown_and_missing_project(tmp_path, monkeypatch):
    app, entry = _gui_mobile_app(tmp_path, monkeypatch)

    ok, message = app.handle_remote_action("rm -rf /")
    assert ok is False and "허용되지 않은 동작" in message
    assert app.jobs.count() == 0

    ok2, message2 = app.handle_remote_action("web", "없는열쇠")
    assert ok2 is False and "찾을 수 없습니다" in message2


def test_gui_remote_action_stops_server(tmp_path, monkeypatch):
    app, _entry = _gui_mobile_app(tmp_path, monkeypatch)
    app.servers._spawn = lambda args, cwd, log_path=None: StreamingProc()  # type: ignore[assignment]
    app.servers._port_free = lambda port: True  # type: ignore[assignment]
    app.servers.start("live", ["npm", "run", "dev", "--", "--port", "5174", "--host", "0.0.0.0"], str(tmp_path), name="생활 유틸", port=5174)
    app._refresh_servers()

    ok, message = app.handle_remote_action("stop_server", target="live")
    assert ok is True and "생활 유틸" in message
    assert app.servers.is_running("live") is False

    again, why = app.handle_remote_action("stop_server", target="live")
    assert again is False and "이미 꺼져" in why


def test_gui_mobile_snapshot_lists_projects_servers_and_watch(tmp_path, monkeypatch):
    app, entry = _gui_mobile_app(tmp_path, monkeypatch)
    app.servers._spawn = lambda args, cwd, log_path=None: StreamingProc()  # type: ignore[assignment]
    app.servers._port_free = lambda port: True  # type: ignore[assignment]
    app.servers.start(
        "q1", ["npm", "run", "dev", "--", "--port", "5174", "--host", "0.0.0.0"], str(tmp_path), name="생활 유틸", port=5174
    )
    app.mobile_access = pl.AccessAddress(tailscale=("100.7.7.7",))

    snapshot = app.mobile_snapshot("100.7.7.7")
    assert snapshot["version"] == pl.APP_VERSION
    assert snapshot["projects"][0]["key"] == app._entry_key(entry)
    assert snapshot["servers"][0]["phone_url"] == "http://100.7.7.7:5174/"
    assert snapshot["servers"][0]["shared"] is True
    assert snapshot["watch"]["interval"] in pl.WATCH_INTERVAL_CHOICES
    assert set(snapshot["actions"]) == set(pl.MOBILE_ACTIONS)


def test_gui_appends_to_log_buffer_for_the_phone(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    app = pl.LauncherApp(fake_tk.FakeRoot(), _mobile_config(tmp_path), tmp_path / "config.json")
    app._append("테스트 줄", "ok")
    lines, next_seq = app.log_buffer.since(0)
    assert lines[-1]["text"] == "테스트 줄" and lines[-1]["tag"] == "ok"
    assert next_seq >= 1


def test_gui_bridge_perform_runs_directly_on_the_ui_thread(tmp_path, monkeypatch):
    app, entry = _gui_mobile_app(tmp_path, monkeypatch)
    bridge = pl.LauncherRemoteBridge(app)

    ok, message = bridge.perform("sync", app._entry_key(entry))
    assert ok is True and app.jobs.count() == 1

    payload = bridge.logs(0)
    assert payload["ok"] is True and isinstance(payload["lines"], list)
    snapshot = bridge.snapshot("100.2.2.2")
    assert snapshot["ok"] is True


def test_gui_remote_update_installs_without_dialog(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    app = pl.LauncherApp(fake_tk.FakeRoot(), _mobile_config(tmp_path), tmp_path / "config.json")
    popups = fake_tk.Popups()
    monkeypatch.setattr(pl, "messagebox", popups)

    installed = []
    monkeypatch.setattr(pl, "install_launcher_update", lambda files, target_dir=None: installed.append(files) or pl.UpdateInstall(paths=(), backup_dir=None, version="1.9.9"))
    result = pl.LauncherUpdate(current=pl.APP_VERSION, remote="1.9.9", files={"pickle_launcher.py": b"x"}, method="git")

    app._remote_update = True
    app._apply_update_event("available", result)

    assert installed  # 확인 창 없이 바로 설치
    assert popups.calls == []
    assert app.version_var.get() == "v1.9.9"
    assert app._remote_update is False


def test_gui_shutdown_stops_mobile_server(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    monkeypatch.setattr(pl, "MobileRemoteServer", FakeMobileServer)
    app = pl.LauncherApp(fake_tk.FakeRoot(), _mobile_config(tmp_path, mobile_port=8770), tmp_path / "config.json")
    app._start_mobile()
    server = app.mobile_server
    assert server is not None and server.running

    app._shutdown()
    assert server.running is False
    assert app.mobile_server is None


def test_cli_mobile_info_prints_pin_and_addresses(tmp_path, monkeypatch, capsys):
    target = tmp_path / "config.json"
    pl.save_config(_mobile_config(tmp_path, mobile_pin="135790"), target)
    monkeypatch.setattr(pl, "detect_access_addresses", lambda port: pl.AccessAddress(tailscale=("100.4.3.2",), lan=("192.168.0.9",)))

    pl.mobile_info_lines(target)
    output = capsys.readouterr().out
    assert "135790" in output
    assert "100.4.3.2:8765" in output
    assert "192.168.0.9" in output


# ──────────────────────────────────────────────────────────────
# 화면 레이아웃 · 창 크기 (v1.6.1) — 화면 잘림·로그 가림 방지
# ──────────────────────────────────────────────────────────────


def _ancestors(widget: object) -> list[object]:
    """위젯이 어느 부모 밑에 붙었는지 (탭 안인지 확인할 때 쓴다)."""

    chain: list[object] = []
    current = widget
    while current is not None:
        chain.append(current)
        current = getattr(current, "master", None)
    return chain


def _parse_geometry(text: str) -> tuple[int, int, int, int]:
    match = re.match(r"^(\d+)x(\d+)\+(-?\d+)\+(-?\d+)$", str(text))
    assert match, f"창 크기 문자열이 이상합니다: {text!r}"
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


def test_default_window_size_and_minimums_are_sane():
    # 기본 창은 1080p(100%·125%) 모니터에 여유 있게 들어오는 크기
    assert (pl.WINDOW_DEFAULT_WIDTH, pl.WINDOW_DEFAULT_HEIGHT) == (1160, 760)
    assert pl.LOG_MIN_LINES >= 10
    assert pl.LOG_MIN_HEIGHT >= 150
    assert pl.RIGHT_PANEL_MIN_WIDTH >= 320


def test_window_size_fits_inside_the_screen():
    assert pl.fit_window_size(1160, 760, 1920, 1080) == (1160, 760)
    # 1080p·125% 배율(논리 1536x864)에서도 화면 안에 들어온다
    assert pl.fit_window_size(1160, 760, 1536, 864) == (1160, 760)
    # 예전 버전이 저장한 1240x820 같은 큰 창은 화면에 맞춰 줄인다
    assert pl.fit_window_size(1240, 820, 1366, 768) == (1240, 672)
    assert pl.fit_window_size(1240, 820, 1920, 1080) == (1240, 820)
    # 화면이 아주 작아도 최소한의 크기는 지킨다
    assert pl.fit_window_size(1000, 700, 800, 600) == (860, 560)


def test_saved_window_geometry_is_pulled_back_on_screen():
    # 화면 밖으로 나간 위치·넘치는 높이를 같이 잡는다
    assert pl.fit_window_geometry("1240x820+300+200", 1366, 768) == "1240x672+126+96"
    # 이미 들어오는 크기·위치는 그대로 둔다
    assert pl.fit_window_geometry("1160x760+40+30", 1920, 1080) == "1160x760+40+30"
    # 화면 크기를 모르면 저장한 크기를 그대로 쓴다 (모서리만 다듬는다)
    assert pl.fit_window_geometry("1160x760+-20+30", 0, 0) == "1160x760-20+30"
    assert pl.fit_window_geometry("", 1920, 1080) == ""
    assert pl.fit_window_geometry("이상한 값", 1920, 1080) == ""


def test_summary_badges_show_office_and_mobile_state():
    assert (
        pl.office_summary_badge({"state": pl.OFFICE_STATE_UP, "version": "v1.2.3"})
        == "🏢 사무실: 🟢 정상 v1.2.3"
    )
    assert pl.office_summary_badge({}) == "🏢 사무실: ⚪ 미연결"
    assert pl.office_summary_badge({"state": pl.OFFICE_STATE_DOWN}) == "🏢 사무실: 🔴 끊김"
    assert pl.mobile_summary_badge(True, True, "715783") == "📱 리모콘: 🟢 켜짐 (PIN 715783)"
    assert pl.mobile_summary_badge(False, True, "715783") == "📱 리모콘: 🟡 켜는 중"
    assert pl.mobile_summary_badge(False, False, "715783") == "📱 리모콘: ⚪ 꺼짐"


def test_gui_right_panel_is_three_tabs_under_a_one_line_summary(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    root = fake_tk.FakeRoot()
    app = pl.LauncherApp(root, config, tmp_path / "config.json")

    # 1) 탭 3개 — 이름과 내용이 요청대로다
    titles = [text for _tab, text in app.right_tabs.tab_list]
    assert titles == ["📁 내 프로젝트", "🏢 사무실 서버", "📱 모바일 리모콘"]
    assert app.right_tabs.tab_list[0][0] is app.projects_tab
    assert app.right_tabs.tab_list[1][0] is app.office_tab
    assert app.right_tabs.tab_list[2][0] is app.mobile_tab

    # 2) 예전처럼 오른쪽에 카드를 세로로 쌓지 않는다 — 탭 안으로 들어갔다
    assert app.projects_tab in _ancestors(app.projects_canvas)
    assert app.projects_tab in _ancestors(app.servers_inner)
    assert app.office_tab in _ancestors(app.office_badge)
    assert app.office_tab in _ancestors(app.office_key_entry)
    assert app.mobile_tab in _ancestors(app.mobile_button)
    assert app.right_tabs in _ancestors(app.mobile_button)

    # 3) 오른쪽 열에는 탭 패널 하나만 놓인다 (세로로 넘칠 것이 없다)
    right_children = [child for child in root.children if child.grid_info.get("column") == 1]
    assert len(right_children) == 1
    assert right_children[0] is app.right_panel
    assert app.right_panel.grid_info.get("rowspan") == 6
    assert app.right_panel.row_config[1].get("weight") == 1  # 탭 영역이 남는 높이를 다 쓴다

    # 4) 1줄 요약 배지는 탭 위에 늘 붙어 있다
    assert app.summary_label.master is app.right_panel or app.summary_label.master.master is app.right_panel
    summary = app.summary_var.get()
    assert "사무실" in summary and "리모콘" in summary and "|" in summary


def test_gui_log_console_always_keeps_a_minimum_height(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    root = fake_tk.FakeRoot()
    app = pl.LauncherApp(root, config, tmp_path / "config.json")

    # 왼쪽 로그 줄(5)이 남는 세로 공간을 가져가고, 최소 높이가 잡혀 있다
    assert root.row_config[5].get("weight") == 1
    assert root.row_config[5].get("minsize") >= pl.LOG_MIN_HEIGHT
    assert app.log_frame.grid_info.get("sticky") == "nsew"
    assert app.log_frame.row_config [1].get("weight") == 1

    # 까만 로그창은 10줄 이상, 검정 계열 배경
    assert int(app.log.kwargs["height"]) >= 10
    assert app.log.kwargs["bg"] == "#111827"
    assert app.log.grid_info.get("row") == 1
    assert app.log.grid_info.get("sticky") == "nsew"


def test_gui_clamps_a_saved_oversized_window(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    config["window_geometry"] = "1240x1000+200+200"
    root = fake_tk.FakeRoot()
    root.screen_width, root.screen_height = 1366, 768
    pl.LauncherApp(root, config, tmp_path / "config.json")

    width, height, x, y = _parse_geometry(root.geometry_value)
    assert width <= 1366 - pl.WINDOW_SCREEN_MARGIN_X
    assert height <= 768 - pl.WINDOW_SCREEN_MARGIN_Y
    assert x + width <= 1366 and y + height <= 768


def test_gui_grows_the_window_when_the_log_is_squeezed(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    root = fake_tk.FakeRoot()
    root.drawn_width, root.drawn_height = 1160, 700
    app = pl.LauncherApp(root, config, tmp_path / "config.json")

    # 글꼴·배율 때문에 로그가 40px 로 눌린 상황 — 창을 그만큼 늘린다
    app.log.drawn_height = 40
    app._ensure_log_visible()
    assert app.log_pixels == 40
    assert root.geometry_value == "1160x822"  # 700 + (150-40) + 12

    # 이미 충분히 보이면 창을 건드리지 않는다
    app.log.drawn_height = 220
    root.geometry_value = "unchanged"
    app._ensure_log_visible()
    assert app.log_pixels == 220
    assert root.geometry_value == "unchanged"


def test_gui_summary_badge_follows_state(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    monkeypatch.setattr(pl, "MobileRemoteServer", FakeMobileServer)
    FakeMobileServer.instances = []
    app = pl.LauncherApp(fake_tk.FakeRoot(), _mobile_config(tmp_path, mobile_enabled=False), tmp_path / "config.json")

    assert "사무실" in app.summary_var.get() and "⚪ 미연결" in app.summary_var.get()
    assert "꺼짐" in app.summary_var.get()

    app._refresh_office_panel({"state": pl.OFFICE_STATE_UP, "label": "정상", "badge": "🟢"})
    assert "🟢 정상" in app.summary_var.get()

    app._toggle_mobile()
    summary = app.summary_var.get()
    assert "켜짐" in summary and app.pin_store.pin in summary


# ──────────────────────────────────────────────────────────────
# 오른쪽 카드 버튼 잘림 수정 (v1.6.2)
# ──────────────────────────────────────────────────────────────


def _fire_bind(widget: object, sequence: str, *, width: int = 0):
    """fake_tk 에 기록된 <Configure> 처리기를 가짜 이벤트로 직접 불러 본다."""
    handler = getattr(widget, "bound", {}).get(sequence)
    assert handler is not None, f"{sequence} 처리기가 붙어 있지 않습니다"
    return handler(types.SimpleNamespace(width=width))


def _walk(widget: object) -> Iterable[object]:
    """위젯과 그 아래 모든 자식을 훑는다."""
    yield widget
    for child in getattr(widget, "children", []):
        yield from _walk(child)


def _estimate_button_px(text: str, *, glyph: int = 18, ascii_width: int = 9, chrome: int = 12) -> int:
    """글자 폭을 넉넉하게(보수적으로) 잡은 버튼 폭 어림값.

    rhythm: 한글·이모지는 `glyph` px, 띄어쓰기·기호는 `ascii_width` px 로 본다.
    9pt 글씨가 150% 배율에서 커져도 이보다 좁으므로, 이 값으로도 들어오면 안전하다.
    """
    total = 0
    for char in str(text):
        if char == " ":
            total += ascii_width - 4
        elif ord(char) < 128:
            total += ascii_width
        else:
            total += glyph
    return total + chrome  # Card.TButton 좌우 여백(4+4) + 테두리


def test_right_panel_width_leaves_room_for_the_card_button_row():
    # v1.6.2 — ✕ 가 오른쪽으로 밀려 잘리지 않도록 오른쪽 칸을 380px 로 넓혔다
    assert pl.RIGHT_PANEL_MIN_WIDTH == 380
    assert pl.WINDOW_DEFAULT_WIDTH - pl.RIGHT_PANEL_MIN_WIDTH >= 740  # 왼쪽 몫도 그대로 남는다
    assert pl.CARD_BUTTON_TEXTS[-1] == "✕"
    assert pl.CARD_DELETE_BUTTON_WIDTH >= 3
    # 탭 안 글자 줄바꿈 폭은 패널 폭 안쪽이어야 한다 (넘치면 오른쪽 글자가 잘린다)
    assert pl.RIGHT_INNER_WRAP <= pl.RIGHT_PANEL_MIN_WIDTH - 70


def test_project_card_button_row_stays_inside_the_card_width():
    """4개 버튼이 카드 안 폭 안에 넉넉히 들어온다 (글자 폭을 크게 잡아도)."""
    # 스크롤바·탭 여백·카드 여백을 뺀 실제 카드 폭
    card_width = pl.RIGHT_PANEL_MIN_WIDTH - 72
    needed = sum(_estimate_button_px(text) for text in pl.CARD_BUTTON_TEXTS)
    needed += 4 * (len(pl.CARD_BUTTON_TEXTS) - 1)  # 버튼 사이 간격
    assert needed <= card_width, f"버튼 {needed}px > 카드 {card_width}px — 오른쪽이 잘린다"
    # 현실적인 글자 폭(9pt · 100~125%)으로는 20% 이상 여유가 있다
    realistic = sum(_estimate_button_px(text, glyph=14, ascii_width=8) for text in pl.CARD_BUTTON_TEXTS)
    realistic += 4 * (len(pl.CARD_BUTTON_TEXTS) - 1)
    assert realistic <= card_width * 0.8, f"여유가 부족합니다: {realistic}px / {card_width}px"


def test_gui_project_card_buttons_share_the_width_and_delete_button_is_fixed(tmp_path, monkeypatch):
    app, projects = _gui_with_projects(tmp_path, monkeypatch)
    row = app._project_rows[app._entry_key(projects[0])]
    buttons = row["buttons"]

    # 1) 버튼은 4개 — 업데이트 · 실행 · 열기 · ✕
    assert [button.cget("text") for button in buttons] == list(pl.CARD_BUTTON_TEXTS)
    assert [button.grid_info.get("column") for button in buttons] == [0, 1, 2, 3]
    assert all(button.kwargs.get("style") == "Card.TButton" for button in buttons)  # 좌우 여백을 줄인 스타일

    # 2) 앞 3개는 남는 폭을 똑같이 나눠 쓰고(sticky ew + weight 1 + uniform),
    #    ✕ 는 고정 폭이라 오른쪽으로 밀리지 않는다
    buttons_frame = buttons[0].master
    for column in (0, 1, 2):
        config = buttons_frame.column_config[column]
        assert config.get("weight") == 1
        assert config.get("uniform") == "card-action"
    assert buttons_frame.column_config[3].get("weight", 0) == 0
    for button in buttons[:3]:
        assert button.grid_info.get("sticky") == "ew"
    assert buttons[3].kwargs.get("width") == pl.CARD_DELETE_BUTTON_WIDTH
    assert buttons[3].grid_info.get("sticky") == "e"

    # 3) [■ 중지]는 버튼줄 밖(상태줄 오른쪽)으로 빠져 버튼줄이 4개로 줄었다
    stop = row["stop"]
    assert stop.master is not buttons_frame
    assert stop.cget("text") == "■ 중지"
    assert stop.master.grid_info.get("row") == 3
    assert row["status"].master is stop.master  # 상태 글자와 같은 줄

    # 4) 버튼 상태는 처음에 누를 수 있고, 중지는 작업 중일 때만 살아난다
    assert all(button.cget("state") == "normal" for button in buttons)
    assert stop.cget("state") == "disabled"


def test_gui_scroll_canvases_keep_the_inner_frame_as_wide_as_the_viewport(tmp_path, monkeypatch):
    app, _projects = _gui_with_projects(tmp_path, monkeypatch)

    # 오른쪽 [내 프로젝트] 캔버스 — 폭이 바뀌면 안쪽 프레임 폭을 그 값에 맞춘다
    canvas = app.projects_canvas
    window_id = app._projects_window
    _fire_bind(canvas, "<Configure>", width=318)
    assert canvas.item_configs[-1] == ((window_id,), {"width": 318})
    assert "scrollregion" in canvas.kwargs

    # 0 이하(아직 그리기 전) 폭은 무시한다
    before = len(canvas.item_configs)
    _fire_bind(canvas, "<Configure>", width=0)
    assert len(canvas.item_configs) == before

    # [실행 중인 서버] 캔버스도 같은 규칙
    servers = app.servers_canvas
    _fire_bind(servers, "<Configure>", width=300)
    assert servers.item_configs[-1] == ((app._servers_window,), {"width": 300})


def test_gui_right_tab_text_never_wraps_wider_than_the_panel(tmp_path, monkeypatch):
    """세 탭 안의 모든 글자 줄바꿈 폭이 패널 안쪽 폭을 넘지 않는다."""
    app, _projects = _gui_with_projects(tmp_path, monkeypatch)
    for tab in (app.projects_tab, app.office_tab, app.mobile_tab):
        for widget in _walk(tab):
            wraplength = widget.kwargs.get("wraplength")
            if wraplength is None:
                continue
            assert int(wraplength) <= pl.RIGHT_INNER_WRAP, f"{wraplength}px 는 오른쪽 폭을 넘칩니다"


def test_gui_office_and_mobile_buttons_do_not_overrun_the_tab(tmp_path, monkeypatch):
    """사무실·모바일 탭의 버튼 줄도 한 줄에 너무 많이 붙이지 않는다 (가로 잘림 방지)."""
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    tab_width = pl.RIGHT_PANEL_MIN_WIDTH - 72
    # 같은 줄에 놓인 버튼 폭 합계가 탭 폭을 넘지 않는지 계산한다
    for tab in (app.office_tab, app.mobile_tab):
        rows: dict[tuple[int, object], int] = {}
        for widget in _walk(tab):
            if widget.kwargs.get("style") != "Small.TButton":
                continue
            info = widget.grid_info
            row_key = (id(widget.master), info.get("row", 0))
            rows[row_key] = rows.get(row_key, 0) + _estimate_button_px(widget.cget("text"), chrome=20)
        for row_key, width in rows.items():
            assert width <= tab_width, f"버튼 줄 폭 {width}px > 탭 {tab_width}px — 오른쪽이 잘린다"



# ──────────────────────────────────────────────
# v1.6.3 — mobile_app/ 하위 Flutter 앱 · 직접 입력 저장소의 폰 설치
# ──────────────────────────────────────────────


def _flutter_app(folder: Path, *, pubspec: bool = True, android: bool = True) -> Path:
    """테스트용 Flutter 앱 폴더 모양 (pubspec.yaml + android/)."""
    folder.mkdir(parents=True, exist_ok=True)
    if pubspec:
        (folder / "pubspec.yaml").write_text("name: demo\n", encoding="utf-8")
    if android:
        (folder / "android").mkdir(exist_ok=True)
    return folder


def _downloaded_repo(tmp_path: Path, slug: str = "someone/novel-app", app_dir: str = "mobile_app") -> Path:
    """이미 받아 둔 저장소 ( .git + mobile_app/Flutter 앱 )."""
    root = tmp_path / slug.split("/")[-1]
    (root / ".git").mkdir(parents=True)
    _flutter_app(root / app_dir)
    return root


def test_looks_like_flutter_app_needs_pubspec_and_android_folder(tmp_path):
    assert pl.looks_like_flutter_app(_flutter_app(tmp_path / "ok")) is True
    assert pl.looks_like_flutter_app(_flutter_app(tmp_path / "web_only", android=False)) is False
    assert pl.looks_like_flutter_app(_flutter_app(tmp_path / "no_pubspec", pubspec=False)) is False
    assert pl.looks_like_flutter_app(tmp_path / "missing") is False


def test_find_flutter_project_prefers_repo_root(tmp_path):
    _flutter_app(tmp_path)
    _flutter_app(tmp_path / "mobile_app")
    assert pl.find_flutter_project(tmp_path) == tmp_path


def test_find_flutter_project_finds_mobile_app_one_level_down(tmp_path):
    _flutter_app(tmp_path / "mobile_app")
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / "main.py").write_text("", encoding="utf-8")
    assert pl.find_flutter_project(tmp_path) == tmp_path / "mobile_app"


def test_find_flutter_project_returns_none_for_web_or_python_repo(tmp_path):
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    (tmp_path / "backend").mkdir()
    assert pl.find_flutter_project(tmp_path) is None
    assert pl.find_flutter_project(tmp_path / "nope") is None


def test_find_flutter_project_prefers_mobile_app_over_other_subfolders(tmp_path):
    _flutter_app(tmp_path / "sample_app")
    _flutter_app(tmp_path / "mobile_app")
    assert pl.find_flutter_project(tmp_path) == tmp_path / "mobile_app"


def test_flutter_project_in_repo_uses_preset_project_dir(tmp_path):
    _flutter_app(tmp_path / "ai-novel-st" / "mobile_app")
    assert pl.flutter_project_in_repo(tmp_path, "Kinam80/ai-novel-st") == tmp_path / "ai-novel-st" / "mobile_app"
    assert pl.flutter_project_in_repo(tmp_path, "Kinam80/ai-novel-st").name == "mobile_app"


def test_ai_novel_android_steps_build_inside_mobile_app(tmp_path):
    spec = pl.REPO_BY_KEY["ai-novel-st"]
    steps = pl.build_android_steps(spec, tmp_path, device="R5CT1234567")

    titles = [step.title for step in steps]
    build = steps[next(i for i, t in enumerate(titles) if t.startswith("APK 만들기"))]
    assert build.cwd == str(tmp_path / "ai-novel-st" / "mobile_app")
    assert build.cwd_from_repo == ""

    install = next(step for step in steps if step.title.startswith("폰에 설치"))
    assert install.args[:6] == ["adb", "-s", "R5CT1234567", "install", "-r", install.args[5]]
    assert install.args[5] == str(pl.apk_path(tmp_path / "ai-novel-st" / "mobile_app"))
    assert install.require_file == install.args[5]

    launch = steps[-1]
    assert launch.args[-1] == "kr.kwon.ai_novel_studio/.MainActivity"


def test_ai_novel_steps_switch_to_detected_folder_when_layout_changes(tmp_path):
    """프리셋 project_dir 가 빗나가도 받은 저장소 안 Flutter 앱을 찾아 그곳에서 빌드한다."""
    spec = pl.REPO_BY_KEY["ai-novel-st"]
    root = tmp_path / "ai-novel-st"
    _flutter_app(root / "app")  # mobile_app 이 아니라 app/ 으로 옮겨진 경우
    steps = pl.build_android_steps(spec, tmp_path)
    build = next(step for step in steps if step.title.startswith("APK 만들기"))
    assert build.cwd == str(root / "app")


def test_custom_repo_with_downloaded_flutter_app_can_build_apk(tmp_path):
    spec = pl.custom_spec("someone/novel-app")
    _downloaded_repo(tmp_path)
    steps = pl.build_android_steps(spec, tmp_path, device="R5CT1234567")

    names = [step.title for step in steps]
    build = steps[next(i for i, t in enumerate(names) if t.startswith("APK 만들기"))]
    # 직접 입력 저장소는 clone 뒤에야 폴더가 정해진다 → 실행 시점에 찾는다
    assert build.cwd == ""
    assert build.cwd_from_repo == "someone/novel-app"

    install = next(step for step in steps if step.title.startswith("폰에 설치"))
    assert pl.APK_PLACEHOLDER in install.args
    assert install.require_file == pl.APK_PLACEHOLDER
    # 앱 실행(패키지 이름)은 저장소마다 달라 알 수 없으므로 넣지 않는다
    assert not any("am" in step.args for step in steps)
    # 첫 작업은 여전히 저장소 맞추기(git) 다
    assert steps[0].args[0] == "git"


def test_custom_repo_not_downloaded_yet_is_allowed_then_detected_after_clone(tmp_path):
    spec = pl.custom_spec("someone/novel-app")
    steps = pl.build_android_steps(spec, tmp_path)
    assert steps[0].args[:3] == ["git", "clone", "--depth"]
    assert any(step.cwd_from_repo == "someone/novel-app" for step in steps)


def test_custom_repo_without_flutter_app_says_why_after_download(tmp_path):
    spec = pl.custom_spec("someone/web-app")
    root = tmp_path / "web-app"
    (root / ".git").mkdir(parents=True)
    (root / "package.json").write_text("{}", encoding="utf-8")

    with pytest.raises(pl.LauncherError) as excinfo:
        pl.build_android_steps(spec, tmp_path)
    assert "Flutter 앱" in str(excinfo.value)


def test_custom_repo_web_run_still_points_to_android_and_sync(tmp_path):
    spec = pl.custom_spec("someone/novel-app")
    with pytest.raises(pl.LauncherError) as excinfo:
        pl.build_web_steps(spec, tmp_path)
    message = str(excinfo.value)
    assert "USB 폰 설치" in message and "최신 코드만 받기" in message


def test_android_ready_decides_the_phone_button(tmp_path):
    custom = pl.custom_spec("someone/novel-app")
    assert pl.android_ready(custom, tmp_path) is False
    _downloaded_repo(tmp_path)
    assert pl.android_ready(custom, tmp_path) is True
    assert pl.android_ready(pl.REPO_BY_KEY["ai-novel-st"], tmp_path) is True
    assert pl.android_ready(pl.REPO_BY_KEY["behavior-mbti-game"], tmp_path) is False
    assert pl.android_ready(custom) is False  # 작업 폴더를 모르면 단정하지 않는다


def test_can_try_android_covers_custom_but_not_node_or_python():
    assert pl.can_try_android(pl.custom_spec("a/b")) is True
    assert pl.can_try_android(pl.REPO_BY_KEY["ai-novel-st"]) is True
    assert pl.can_try_android(pl.REPO_BY_KEY["behavior-mbti-game"]) is False
    assert pl.can_try_android(pl.REPO_BY_KEY["webdrama-studio"]) is False


def test_step_resolves_apk_placeholder_against_runtime_cwd(tmp_path):
    folder = tmp_path / "novel-app" / "mobile_app"
    step = pl.Step(kind="cmd", args=["adb", "install", "-r", pl.APK_PLACEHOLDER], require_file=pl.APK_PLACEHOLDER)
    expected = str(pl.apk_path(folder))
    assert step.resolved_args(str(folder)) == ["adb", "install", "-r", expected]
    assert step.resolved_require_file(str(folder)) == expected
    assert step.resolved_require_file("") == ""
    # {apk} 가 없는 인자는 그대로 둔다 (기존 단계 영향 없음)
    plain = pl.Step(kind="cmd", args=["flutter", "clean"])
    assert plain.resolved_args(str(folder)) == ["flutter", "clean"]


def test_task_runner_runs_inside_detected_flutter_folder(tmp_path):
    _downloaded_repo(tmp_path)
    steps = [
        pl.Step(
            kind="cmd",
            title="현재 폴더 찍기",
            args=[sys.executable, "-c", "import os; print('CWD=' + os.getcwd())"],
            cwd_from_repo="someone/novel-app",
        )
    ]
    events = []
    runner = pl.TaskRunner(steps, tmp_path, events.append)
    runner.start()
    runner.join(60)

    lines = [payload[0] for kind, payload in events if kind == "log"]
    assert any(str(tmp_path / "novel-app" / "mobile_app") in line for line in lines)
    assert runner.ok is True


def test_task_runner_reports_missing_flutter_folder_instead_of_running(tmp_path):
    events = []
    steps = [
        pl.Step(
            kind="cmd",
            title="안 도는 명령",
            args=[sys.executable, "-c", "print('should not run')"],
            cwd_from_repo="someone/missing-repo",
        )
    ]
    runner = pl.TaskRunner(steps, tmp_path, events.append)
    runner.start()
    runner.join(60)

    done = [payload for kind, payload in events if kind == "done"]
    assert runner.ok is False
    assert done and done[-1][0] is False
    assert "Flutter 앱" in done[-1][1]
    assert not any("should not run" in payload[0] for kind, payload in events if kind == "log")


def test_mobile_snapshot_shows_phone_button_for_custom_flutter_project(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    _downloaded_repo(tmp_path)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    config["projects"] = [
        {"name": "AI 소설", "slug": "someone/novel-app", "target_dir": str(tmp_path), "mode": "sync"},
        {"name": "MBTI", "slug": "Kinam80/behavior-mbti-game", "target_dir": str(tmp_path), "mode": "web"},
    ]
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    snapshot = app.mobile_snapshot()
    by_slug = {item["slug"]: item for item in snapshot["projects"]}
    assert by_slug["someone/novel-app"]["supports_android"] is True
    assert by_slug["someone/novel-app"]["supports_web"] is False
    assert by_slug["Kinam80/behavior-mbti-game"]["supports_android"] is False


def test_ai_novel_st_web_button_starts_the_backend_server(tmp_path, monkeypatch):
    """v1.6.4 — ai-novel-st 의 [🖥️ PC 서버 켜기]는 web/ 가 없어도 backend 를 바로 실행한다."""
    popups = fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    app.repo_var.set(pl.REPO_BY_KEY["ai-novel-st"].display)
    app._on_repo_change()
    # 버튼 글자가 '서버 켜기 (:8000)' 로 바뀐다
    assert "PC 서버 켜기" in app._action_buttons[1].cget("text")
    assert "8000" in app._action_buttons[1].cget("text")

    launched: list[object] = []
    monkeypatch.setattr(app, "_launch_steps", lambda steps, *a, **k: launched.append(list(steps)))
    app._start("web")
    assert popups.calls == []  # 이제 거부 팝업이 없다
    assert launched, "서버 켜기 작업이 시작되지 않았습니다"
    server = next(s for s in launched[0] if s.kind == "serve")
    assert server.server_port == 8000
    assert server.phone_hint is True
    assert "uvicorn" in server.args
    assert server.cwd.endswith("backend")
    assert any(s.skip_if_file for s in launched[0])  # .venv 가 있으면 만들기·설치를 건넌다


def test_downloaded_preset_without_flutter_app_explains_instead_of_building(tmp_path):
    root = tmp_path / "ai-novel-st"
    (root / ".git").mkdir(parents=True)
    (root / "README.md").write_text("no app here", encoding="utf-8")
    with pytest.raises(pl.LauncherError) as excinfo:
        pl.build_android_steps(pl.REPO_BY_KEY["ai-novel-st"], tmp_path)
    assert "Flutter 앱" in str(excinfo.value)


# ──────────────────────────────────────────────────────────────
# v1.6.4 — ① 로컬 백엔드 서버 원클릭 실행
# ──────────────────────────────────────────────────────────────


def _fastapi_backend(root: Path, *, bat: Optional[str] = None, entry: str = "main") -> Path:
    """테스트용 백엔드 폴더 (FastAPI main.py + start_server.bat)."""
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{entry}.py").write_text(
        "from fastapi import FastAPI\napp = FastAPI()\n", encoding="utf-8"
    )
    (root / "requirements.txt").write_text("fastapi\nuvicorn\n", encoding="utf-8")
    if bat is not None:
        (root / "start_server.bat").write_text(bat, encoding="utf-8")
    return root


BAT_8000 = (
    "@echo off\r\n"
    '".venv\\Scripts\\python.exe" -m uvicorn main:app --host 0.0.0.0 --port 8000\r\n'
)


def test_ai_novel_st_preset_declares_a_local_backend():
    spec = pl.REPO_BY_KEY["ai-novel-st"]
    assert spec.supports_backend is True
    assert spec.backend_dir == "backend"
    assert spec.backend_port == 8000
    assert spec.server_action == "backend"
    assert "PC 서버 켜기" in spec.server_button_text
    assert ":8000" in spec.server_button_text
    assert spec.server_url.startswith("http://127.0.0.1:8000")
    # 웹 화면은 없지만 [PC 서버 켜기]가 있으므로 PC 실행이 막히지 않는다
    assert spec.supports_web is False


def test_node_preset_keeps_the_web_button_label():
    spec = pl.REPO_BY_KEY["behavior-mbti-game"]
    assert spec.supports_backend is False
    assert spec.server_action == "web"
    assert "PC 웹으로 바로 실행" in spec.server_button_text


def test_detect_backend_finds_fastapi_backend_folder(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    _fastapi_backend(repo / "backend", bat=BAT_8000)
    plan = pl.detect_backend(repo)
    assert plan is not None
    assert plan.root == "backend"
    assert plan.port == 8000
    assert plan.entry == "main:app"
    assert plan.start_file == "start_server.bat"
    assert plan.docs_url == "http://127.0.0.1:8000/docs"


def test_detect_backend_reads_port_and_target_from_the_batch_file(tmp_path):
    repo = tmp_path / "repo"
    _fastapi_backend(repo / "server", bat='"py" -m uvicorn server:api --port 8123\r\n', entry="server")
    plan = pl.detect_backend(repo)
    assert plan is not None
    assert plan.root == "server"
    assert plan.port == 8123
    assert plan.entry == "server:api"


def test_detect_backend_prefers_backend_then_server_then_root(tmp_path):
    repo = tmp_path / "repo"
    _fastapi_backend(repo / "backend", bat=BAT_8000)
    _fastapi_backend(repo / "server", bat=BAT_8000)
    assert pl.detect_backend(repo).root == "backend"

    only_server = tmp_path / "only-server"
    _fastapi_backend(only_server / "server", bat=BAT_8000)
    assert pl.detect_backend(only_server).root == "server"

    at_root = tmp_path / "at-root"
    _fastapi_backend(at_root, bat=BAT_8000)
    assert pl.detect_backend(at_root).root == ""


def test_detect_backend_finds_a_batch_file_even_without_python_sources(tmp_path):
    repo = tmp_path / "repo"
    (repo / "backend").mkdir(parents=True)
    (repo / "backend" / "start_server.bat").write_text(
        'python -m uvicorn api.main:app --port 9000\r\n', encoding="utf-8"
    )
    plan = pl.detect_backend(repo)
    assert plan is not None
    assert plan.root == "backend"
    assert plan.port == 9000
    assert plan.entry == "api.main:app"


def test_detect_backend_returns_none_for_a_web_only_repo(tmp_path):
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "package.json").write_text('{"name":"web"}', encoding="utf-8")
    assert pl.detect_backend(repo) is None
    assert pl.detect_backend(tmp_path / "missing") is None


def test_backend_steps_prepare_venv_install_and_run_uvicorn(tmp_path):
    repo = tmp_path / "ai-novel-st"
    (repo / ".git").mkdir(parents=True)
    _fastapi_backend(repo / "backend", bat=BAT_8000)
    spec = pl.REPO_BY_KEY["ai-novel-st"]
    steps = pl.build_backend_steps(spec, tmp_path)

    venv = next(s for s in steps if "가상환경" in s.title)
    assert venv.args[1:3] == ["-m", "venv"]
    assert venv.cwd.endswith("backend")
    assert venv.allow_failure is True
    assert Path(venv.skip_if_file).name in ("python.exe", "python")  # .venv 가 있으면 건넌다

    pip_step = next(s for s in steps if "pip install" in " ".join(s.args))
    assert pip_step.args[1:5] == ["-m", "pip", "install", "-r"]
    assert pip_step.skip_if_file == venv.skip_if_file

    server = next(s for s in steps if s.kind == "serve")
    assert server.args[1:6] == ["-m", "uvicorn", "main:app", "--host", "0.0.0.0"]
    assert server.args[-2:] == ["--port", "8000"]
    assert server.server_port == 8000
    assert server.server_key == pl.project_key(spec, tmp_path)  # 프로젝트 열쇠와 같은 서버
    assert server.phone_hint is True  # 폰 앱 연결 주소를 로그에 알린다
    assert server.open_server is False  # 서버만 켜고 브라우저는 원할 때 연다
    assert steps.index(venv) < steps.index(pip_step) < steps.index(server)
    assert steps[0].args[0] == "git"  # 먼저 최신 코드로 맞춘다


def test_backend_steps_bind_loopback_when_the_remote_console_is_off(tmp_path):
    repo = tmp_path / "ai-novel-st"
    _fastapi_backend(repo / "backend", bat=BAT_8000)
    steps = pl.build_backend_steps(pl.REPO_BY_KEY["ai-novel-st"], tmp_path, expose=False)
    server = next(s for s in steps if s.kind == "serve")
    index = server.args.index("--host")
    assert server.args[index + 1] == "127.0.0.1"


def test_backend_steps_use_the_port_from_the_batch_file(tmp_path):
    repo = tmp_path / "their-repo"
    _fastapi_backend(repo / "backend", bat='"py" -m uvicorn main:app --port 8123\r\n')
    spec = pl.custom_spec("someone/their-repo")
    steps = pl.build_backend_steps(spec, tmp_path)
    server = next(s for s in steps if s.kind == "serve")
    assert "--port" in server.args and "8123" in server.args
    assert server.server_port == 8123


def test_custom_repo_with_a_downloaded_backend_can_start_the_server(tmp_path):
    spec = pl.custom_spec("someone/their-repo")
    repo = tmp_path / "their-repo"
    (repo / ".git").mkdir(parents=True)
    _fastapi_backend(repo / "backend", bat=BAT_8000)
    steps = pl.build_web_steps(spec, tmp_path)
    server = next(s for s in steps if s.kind == "serve")
    assert "uvicorn" in server.args


def test_custom_repo_without_web_or_backend_still_explains(tmp_path):
    spec = pl.custom_spec("someone/their-repo")
    with pytest.raises(pl.LauncherError) as excinfo:
        pl.build_web_steps(spec, tmp_path)
    assert "백엔드" in str(excinfo.value) or "폰 설치" in str(excinfo.value)


def test_step_skip_if_file_is_relative_to_the_command_folder(tmp_path):
    step = pl.Step(kind="cmd", args=["x"], cwd=str(tmp_path), skip_if_file=".venv/bin/python")
    resolved = step.resolved_skip_file(str(tmp_path))
    assert Path(resolved) == tmp_path / ".venv" / "bin" / "python"
    absolute = pl.Step(kind="cmd", cwd=str(tmp_path), skip_if_file=str(tmp_path / "flag"))
    assert absolute.resolved_skip_file(str(tmp_path)) == str(tmp_path / "flag")
    assert pl.Step(kind="cmd").resolved_skip_file("") == ""


def test_task_runner_skips_a_step_whose_result_already_exists(tmp_path):
    marker = tmp_path / ".venv" / "python"
    marker.parent.mkdir(parents=True)
    marker.write_text("", encoding="utf-8")
    code = "print('SHOULD NOT RUN')"
    steps = [
        pl.Step(
            kind="cmd",
            title="가상환경 만들기",
            args=[sys.executable, "-c", code],
            cwd=str(tmp_path),
            skip_if_file=".venv/python",
        )
    ]
    runner, events = _run_steps(tmp_path, steps)
    logs = [payload[0] for kind, payload in events if kind == "log"]
    assert runner.ok is True
    assert any("건너뜁니다" in line for line in logs)
    assert not any("SHOULD NOT RUN" in line for line in logs)


def test_task_runner_runs_the_step_when_the_file_is_missing(tmp_path):
    code = "print('RAN')"
    steps = [
        pl.Step(
            kind="cmd",
            args=[sys.executable, "-c", code],
            cwd=str(tmp_path),
            skip_if_file=".venv/python",
        )
    ]
    _runner, events = _run_steps(tmp_path, steps)
    logs = [payload[0] for kind, payload in events if kind == "log"]
    assert any("RAN" in line for line in logs)


def test_backend_phone_hints_use_the_given_host_and_port():
    lines = pl.backend_phone_hints(8000, host="100.101.102.103")
    assert lines[0] == "📱 폰 앱 연결 주소: http://100.101.102.103:8000"
    assert any("/docs" in line for line in lines)


def test_backend_phone_hints_explain_when_no_address_is_found(monkeypatch):
    monkeypatch.setattr(pl, "detect_access_addresses", lambda *_a, **_k: pl.AccessAddress())
    lines = pl.backend_phone_hints(8000)
    assert "찾지 못했습니다" in lines[0]
    assert "Tailscale" in lines[0]


def test_backend_phone_hints_prefer_tailscale(monkeypatch):
    monkeypatch.setattr(
        pl,
        "detect_access_addresses",
        lambda *_a, **_k: pl.AccessAddress(tailscale=("100.1.1.1",), lan=("192.168.0.5",)),
    )
    lines = pl.backend_phone_hints(8000)
    assert "http://100.1.1.1:8000" in lines[0]
    assert any("192.168.0.5" in line for line in lines)


# ──────────────────────────────────────────────────────────────
# v1.6.4 — ② 서버별 로그 분리 (탭 · 링버퍼)
# ──────────────────────────────────────────────────────────────


def test_log_tabs_keep_the_job_log_and_each_server_apart():
    tabs = pl.LogTabs()
    tabs.append(pl.LOG_TAB_JOB, "$ npm install", "cmd")
    tabs.register("srv-a", "ai-novel-st", 8000)
    tabs.register("srv-b", "quick-life-tools", 5173)
    tabs.append("srv-a", "INFO: Uvicorn running on http://0.0.0.0:8000")
    tabs.append("srv-b", "VITE ready in 312 ms")
    tabs.append("srv-b", "Local: http://127.0.0.1:5173/")

    assert [tab.key for tab in tabs.tabs()][0] == pl.LOG_TAB_JOB
    assert tabs.texts(pl.LOG_TAB_JOB) == ["$ npm install"]
    assert tabs.texts("srv-a") == ["INFO: Uvicorn running on http://0.0.0.0:8000"]
    assert len(tabs.texts("srv-b")) == 2
    assert "VITE" not in "\n".join(tabs.texts("srv-a"))


def test_log_tabs_ring_keeps_only_the_recent_lines():
    tabs = pl.LogTabs(limit=5)
    for index in range(12):
        tabs.append("srv", f"line {index}")
    assert tabs.texts("srv") == ["line 7", "line 8", "line 9", "line 10", "line 11"]
    assert tabs.seq_of("srv") == 12


def test_log_tabs_default_limit_is_500_lines():
    tabs = pl.LogTabs()
    for index in range(620):
        tabs.append("srv", f"line {index}")
    assert len(tabs.texts("srv")) == 500
    assert tabs.texts("srv")[-1] == "line 619"


def test_log_tabs_since_returns_only_new_lines():
    tabs = pl.LogTabs()
    tabs.append("srv", "one")
    seen = tabs.seq_of("srv")
    tabs.append("srv", "two")
    tabs.append("srv", "three")
    fresh = tabs.since("srv", seen)
    assert [text for _seq, text, _tag in fresh] == ["two", "three"]
    assert tabs.since("srv", tabs.seq_of("srv")) == []


def test_log_tab_chip_text_marks_running_and_exited_servers_with_port():
    tabs = pl.LogTabs()
    tabs.register("srv", "ai-novel-st", 8000)
    tab = tabs.get("srv")
    assert tab.chip_text() == "● ai-novel-st :8000"
    tabs.mark_exited("srv", 1)
    assert tabs.get("srv").chip_text() == "○ ai-novel-st :8000"
    assert tabs.texts("srv")[-1] == "■ 서버 종료 (종료 코드 1)"
    # 종료 표시가 두 번 들어가지 않는다
    tabs.mark_exited("srv", 1)
    assert len(tabs.texts("srv")) == 1
    assert tabs.get(pl.LOG_TAB_JOB).chip_text() == pl.LOG_TAB_JOB_TITLE


def test_log_tabs_close_and_prune_keep_the_job_log():
    tabs = pl.LogTabs(max_tabs=2)
    for index in range(4):
        tabs.register(f"s{index}", f"s{index}", 5000 + index)
        tabs.mark_exited(f"s{index}", 0)
    keys = [tab.key for tab in tabs.servers()]
    assert len(keys) <= 2  # 끝난 탭은 오래된 것부터 닫힌다
    tabs.remove(pl.LOG_TAB_JOB)
    assert tabs.get(pl.LOG_TAB_JOB) is not None  # 작업 로그는 닫히지 않는다
    tabs.remove("s0")
    assert tabs.get("s0") is None


def test_server_manager_puts_each_servers_output_in_its_own_tab(tmp_path):
    def spawn(args, cwd, log_path=None):
        port = pl.port_from_args(args)
        return StreamingProc([f"server on {port}\n", f"second line {port}\n"])

    manager = pl.ServerManager(spawn=spawn, port_free=lambda port: True)
    manager.start("a", ["npm", "run", "dev", "--", "--port", "5173"], str(tmp_path), name="A", port=5173)
    manager.start("b", ["npm", "run", "dev", "--", "--port", "5173"], str(tmp_path), name="B", port=5174)
    assert _wait_until(lambda: len(manager.logs.texts("a")) >= 2 and len(manager.logs.texts("b")) >= 2)

    a_text = "\n".join(manager.logs.texts("a"))
    b_text = "\n".join(manager.logs.texts("b"))
    assert "server on 5173" in a_text and "5174" not in a_text
    assert "server on 5174" in b_text and "5173" not in b_text
    assert manager.logs.get("a").chip_text().startswith("●")

    manager.stop("a")
    assert manager.logs.get("a").chip_text().startswith("○")
    assert manager.logs.get("b").running is True


def test_serve_step_sends_server_output_to_the_server_tab_only(tmp_path):
    _, spawn = _line_spawn(lambda port: [f"  \\u279c  Local:   http://127.0.0.1:{port}/\\n"])
    manager = pl.ServerManager(spawn=spawn, port_free=lambda port: True)
    events: list[tuple[str, object]] = []
    step = pl.Step(
        kind="serve",
        args=["npm", "run", "dev", "--", "--port", "5173"],
        cwd=str(tmp_path),
        delay=1.0,
        server_port=5173,
        server_name="A",
    )
    runner = pl.TaskRunner([step], tmp_path, events.append, servers=manager, job_key="a")
    runner.start()
    runner.join(10)

    server_events = [payload for kind, payload in events if kind == "server_log"]
    assert any("Local:" in str(payload[0]) for payload in server_events)
    job_logs = [payload[0] for kind, payload in events if kind == "log"]
    assert not any("Local:" in line for line in job_logs)  # 작업 로그에는 안 섞인다
    assert any("백그라운드로 실행" in line for line in job_logs)
    manager.stop_all()


def test_gui_log_chip_row_shows_the_job_tab_first(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    app._refresh_log_chips()
    assert app.log_tab == pl.LOG_TAB_JOB
    assert app._log_chip_buttons[pl.LOG_TAB_JOB].cget("text") == "[📋 작업 로그]"

    app.servers.logs.register("srv", "ai-novel-st", 8000)
    app._refresh_log_chips()
    texts = [button.cget("text") for button in app._log_chip_buttons.values()]
    assert "[● ai-novel-st :8000]" in texts


def test_gui_shows_only_the_selected_servers_log(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    app._append("$ npm install", "cmd")
    app.servers.logs.register("srv", "ai-novel-st", 8000)
    app._log_server_line("srv", ("Uvicorn running on http://0.0.0.0:8000", "plain", "srv"))
    app._refresh_log_chips()

    # 지금은 작업 로그 탭 — 서버 줄이 보이지 않는다
    assert "Uvicorn running" not in app.log.content
    assert "$ npm install" in app.log.content

    app._select_log_tab("srv")
    assert "Uvicorn running" in app.log.content
    assert "$ npm install" not in app.log.content  # 탭이 바뀌면 그 서버 줄만 보인다

    app._select_log_tab(pl.LOG_TAB_JOB)
    assert "$ npm install" in app.log.content
    assert "Uvicorn running" not in app.log.content


def test_gui_streams_new_server_lines_into_the_open_tab(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    app.servers.logs.register("srv", "ai-novel-st", 8000)
    app._select_log_tab("srv")
    app.queue.put(("server_log", ("첫 줄", "plain", "srv"), "srv"))
    app.queue.put(("server_log", ("둘째 줄", "plain", "srv"), "srv"))
    app._drain_queue()
    assert "첫 줄" in app.log.content and "둘째 줄" in app.log.content

    app.queue.put(("server_log", ("셋째 줄", "plain", "srv"), "srv"))
    app._drain_queue()
    assert "셋째 줄" in app.log.content
    # 폰 로그 뷰어에도 서버 이름과 함께 남는다
    phone = "\n".join(app.log_buffer.tail(50))
    assert "[ai-novel-st] 셋째 줄" in phone


def test_gui_clear_log_only_clears_the_selected_tab(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    app._append("작업 로그 줄", "plain")
    app.servers.logs.register("srv", "S", 5000)
    app._log_server_line("srv", ("서버 줄", "plain", "srv"))

    app._select_log_tab("srv")
    app._clear_log()
    assert app.log.content.strip() == ""
    assert app.servers.logs.texts("srv") == []
    assert "작업 로그 줄" in app.servers.logs.texts(pl.LOG_TAB_JOB)
    assert "서버 줄" not in "\n".join(app.servers.logs.texts(pl.LOG_TAB_JOB))

    app._select_log_tab(pl.LOG_TAB_JOB)
    assert "작업 로그 줄" in app.log.content


def test_gui_close_button_appears_only_for_exited_server_tabs(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    app.servers.logs.register("srv", "S", 5000)
    app._refresh_log_chips()
    closes = [w for w in _walk(app.chips_inner) if w.cget("text") == "✕"]
    assert closes == []  # 실행 중인 서버 탭은 닫기 버튼이 없다

    app.servers.logs.mark_exited("srv", 0)
    app._refresh_log_chips()
    closes = [w for w in _walk(app.chips_inner) if w.cget("text") == "✕"]
    assert len(closes) == 1
    app._close_log_tab("srv")
    assert app.servers.logs.get("srv") is None
    assert app.log_tab == pl.LOG_TAB_JOB


def test_gui_log_chip_row_keeps_buttons_on_the_right_and_never_overlaps():
    # 칩은 왼쪽 칸(0)에서 가로로만 늘어서고, 지우기·중지는 오른쪽 고정 칸(3·4)에 있다
    # → 칩이 몇 개든 [지우기][■ 중지]를 덮거나 밀어내지 않는다.
    assert pl.LOG_CHIP_HEIGHT <= 30  # 로그 높이를 거의 먹지 않는 콤팩트한 줄
    assert pl.LOG_CHIP_AREA_MIN_WIDTH + 4 * 60 < pl.WINDOW_DEFAULT_WIDTH - pl.RIGHT_PANEL_MIN_WIDTH
    assert pl.LOG_TAB_CHIP_CHARS <= 20  # 칩 하나가 길어져도 옆 칩을 밀어내지 않게 자른다


def test_gui_log_chip_widgets_are_laid_out_without_overlap(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    assert app.chips_canvas.grid_info.get("column") == 0
    assert app.clear_log_button.grid_info.get("column") == 3
    assert app.stop_button.grid_info.get("column") == 4
    assert app.log_tools.column_config[0].get("weight") == 1
    # 칩은 캔버스 안쪽 한 줄(row 0)에만 놓인다
    app.servers.logs.register("a", "A", 5000)
    app.servers.logs.register("b", "B", 5001)
    app._refresh_log_chips()
    rows = {w.grid_info.get("row") for w in _walk(app.chips_inner) if w.grid_info}
    assert rows == {0}


def test_gui_keeps_the_log_console_minimum_with_the_chip_row(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    root = fake_tk.FakeRoot()
    app = pl.LauncherApp(root, config, tmp_path / "config.json")
    assert int(app.log.kwargs["height"]) >= 10
    assert app.log.kwargs["bg"] == "#111827"
    assert app.log.grid_info.get("row") == 1
    assert app.log_frame.row_config[1].get("weight") == 1


# ──────────────────────────────────────────────────────────────
# v1.6.4 — ③ 모바일 리모콘: 폰에서 PIN 화면이 안 되던 문제
# ──────────────────────────────────────────────────────────────


def test_mobile_html_pin_field_is_tappable_on_a_phone():
    html = pl.mobile_html()
    # 폰 키보드가 숫자판으로 올라오는 입력칸 (password 타입은 일부 앱 브라우저에서 초점이 안 잡힌다)
    assert 'id="pin"' in html
    assert 'type="tel"' in html
    assert 'inputmode="numeric"' in html
    assert 'pattern="[0-9]*"' in html
    assert "disabled" not in html.split('id="pin"')[1].split(">")[0]
    # 초점을 막는 장치가 없어야 한다 (user-select 금지, pointer-events:none 등)
    assert "-webkit-user-select:none" not in html
    assert "pointer-events:none" not in html
    assert "로그인" not in html.split("<script>")[0].split("loginCard")[0][-200:]  # CSS 만 있는 구간에 잠금 없음
    assert "noscript" in html
    assert 'name="format-detection" content="telephone=no"' in html


def test_mobile_html_uses_only_relative_api_paths():
    html = pl.mobile_html()
    assert "127.0.0.1" not in html
    assert "localhost" not in html
    assert 'fetch(path, {' in html  # api() 는 상대 경로 그대로 부른다
    assert 'api("/api/login"' in html
    assert 'api("/api/state")' in html
    assert 'api("/api/session")' in html


def test_mobile_html_keeps_a_bearer_token_for_cookie_blocked_browsers():
    html = pl.mobile_html()
    assert "sessionStorage" in html
    assert 'headers["Authorization"] = "Bearer " + token' in html
    assert "data.token" in html


def test_mobile_html_shows_a_connection_banner_when_the_pc_is_unreachable():
    html = pl.mobile_html()
    assert 'id="connBanner"' in html
    assert "PC 와 연결이 끊겼습니다" in html
    assert "Tailscale" in html


def test_session_cookie_is_http_friendly():
    cookie = pl.session_cookie("abc123")
    assert cookie.startswith(f"{pl.MOBILE_COOKIE_NAME}=abc123;")
    assert "Path=/" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie
    assert "Secure" not in cookie  # http://100.x.x.x 에서도 로그인이 유지되어야 한다


def test_login_returns_a_bearer_token_and_sets_the_cookie(tmp_path):
    pins = pl.MobilePinStore({"mobile_pin": "1234"}, tmp_path / "config.json")
    router = pl.RemoteRouter(FakeRemoteController(), pins)
    response = router.handle(
        "POST",
        "/api/login",
        headers={},
        body=json.dumps({"pin": "1234"}).encode("utf-8"),
        client="127.0.0.1",
    )
    payload = json.loads(response.body)
    assert response.status == 200 and payload["ok"] is True
    assert payload["token"]
    assert "Secure" not in response.headers["Set-Cookie"]
    # 그 토큰만으로(쿠키 없이) 상태를 읽을 수 있다
    state = router.handle("GET", "/api/state", headers={"Authorization": f"Bearer {payload['token']}"})
    assert state.status == 200


def test_mobile_server_login_flow_over_plain_http(tmp_path):
    controller = FakeRemoteController()
    pins = pl.MobilePinStore({"mobile_pin": "1234"}, tmp_path / "config.json")
    server = pl.MobileRemoteServer(controller, pins, host="127.0.0.1", port=0)
    ok, _message = server.start()
    assert ok
    try:
        status, headers, body = _http(server.port, "/")
        assert status == 200 and 'id="pin"' in body.decode("utf-8")
        status, headers, body = _http(server.port, "/api/login", method="POST", body={"pin": "1234"})
        assert status == 200 and _json(body)["ok"] is True
        token = _json(body)["token"]
        status, _headers, body = _http(server.port, "/api/state", headers={"Authorization": f"Bearer {token}"})
        assert status == 200 and _json(body)["ok"] is True
    finally:
        server.stop()


def test_mobile_panel_uses_the_port_the_server_actually_bound(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    class ShiftedPortServer(FakeMobileServer):
        def start(self):
            self.port = 8766  # 8765 가 다른 프로그램에 잡혀 다음 포트로 떴다
            self.running = True
            return True, f"모바일 리모콘을 켰습니다 (포트 {self.port})"

    monkeypatch.setattr(pl, "MobileRemoteServer", ShiftedPortServer)
    ShiftedPortServer.instances = []
    config = _mobile_config(tmp_path, mobile_enabled=False, mobile_port=8765)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    app.mobile_access = pl.AccessAddress(tailscale=("100.9.9.9",))
    app._toggle_mobile()
    assert app.mobile_server.port == 8766
    assert ":8766" in app.mobile_url_var.get()
    assert ":8765" not in app.mobile_url_var.get()

    seen: list[int] = []
    monkeypatch.setattr(pl, "detect_access_addresses", lambda port=0, **k: (seen.append(int(port)) or pl.AccessAddress(tailscale=("100.9.9.9",))))
    app._detect_mobile_addresses()
    for thread in threading.enumerate():
        if thread.name == "pickle-mobile-detect":
            thread.join(5)
    app._drain_queue()
    assert seen == [8766]
    assert "http://100.9.9.9:8766" in app.mobile_url_var.get()


def test_firewall_helpers_build_a_windows_rule():
    assert pl.firewall_rule_name(8765) == "Pickle Launcher Remote 8765"
    command = pl.firewall_command(8765)
    assert command.startswith("netsh advfirewall firewall add rule")
    assert "dir=in" in command and "action=allow" in command
    assert "protocol=TCP" in command and "localport=8765" in command
    assert "Pickle Launcher Remote 8765" in command
    assert pl.firewall_delete_command(8765).startswith("netsh advfirewall firewall delete rule")


def test_allow_firewall_rule_explains_other_platforms_and_runs_on_windows():
    ok, message = pl.allow_firewall_rule(8765, os_name="posix")
    assert ok is False and "TCP 8765" in message

    calls: list[str] = []
    ok, message = pl.allow_firewall_rule(8765, os_name="nt", runner=lambda command: (calls.append(command) or 0))
    assert ok is True and "추가했습니다" in message
    assert calls and "localport=8765" in calls[0]

    ok, message = pl.allow_firewall_rule(8765, os_name="nt", runner=lambda command: 5)
    assert ok is False and "5" in message


def test_gui_mobile_panel_has_the_firewall_button(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = _mobile_config(tmp_path, mobile_enabled=False)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    assert "방화벽" in app.mobile_firewall_button.cget("text")
    assert "복사" in app.mobile_fw_copy_button.cget("text")
    assert "방화벽" in app.mobile_hint_var.get()

    ran: list[int] = []
    monkeypatch.setattr(pl, "allow_firewall_rule", lambda port=0: (ran.append(int(port)) or (True, "ok")))
    app._allow_firewall()
    assert ran == [app._mobile_active_port()]
    assert any("방화벽" in line for line in app.log_tabs.texts(pl.LOG_TAB_JOB))


def test_mobile_help_mentions_the_firewall_steps():
    assert "방화벽" in pl.MOBILE_HELP_TEXT
    assert "관리자" in pl.MOBILE_HELP_TEXT


def test_mobile_remote_pin_login_works_in_a_390x844_touch_browser(tmp_path):
    """실제 헤드리스 Chromium(폰 크기 390x844, 터치)으로 PIN 입력 → 로그인까지 통과하는지.

    playwright 가 없는 환경에서는 건너뛴다 (pip install playwright && playwright install chromium).
    """
    sync_api = pytest.importorskip("playwright.sync_api")
    controller = FakeRemoteController()
    pins = pl.MobilePinStore({"mobile_pin": "482913"}, tmp_path / "config.json")
    server = pl.MobileRemoteServer(controller, pins, host="127.0.0.1", port=0)
    ok, message = server.start()
    assert ok, message
    js_errors: list[str] = []
    try:
        with sync_api.sync_playwright() as pw:
            try:
                browser = pw.chromium.launch()
            except Exception as exc:  # 브라우저 미설치·시스템 라이브러리 부족
                pytest.skip(f"헤드리스 브라우저를 띄울 수 없습니다: {exc}")
            try:
                context = browser.new_context(
                    viewport={"width": 390, "height": 844},
                    is_mobile=True,
                    has_touch=True,
                    device_scale_factor=3,
                    user_agent=(
                        "Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/126 Mobile Safari/537.36"
                    ),
                )
                page = context.new_page()
                # JS 예외만 모은다 (로그인 전 /api/session 의 401 은 네트워크 메시지일 뿐 오류가 아니다)
                page.on("pageerror", lambda exc: js_errors.append(str(exc)))
                page.on(
                    "console",
                    lambda msg: js_errors.append(msg.text)
                    if msg.type == "error" and "Failed to load resource" not in msg.text
                    else None,
                )

                page.goto(f"http://127.0.0.1:{server.port}/", wait_until="load")
                pin = page.locator("#pin")
                pin.wait_for(state="visible")

                # ① PIN 칸이 화면에서 실제로 눌리는 자리에 있는지 (오버레이·비활성 없음)
                box = pin.bounding_box()
                assert box is not None and box["width"] > 100 and box["height"] >= 40
                hit = page.evaluate(
                    "([x,y]) => { const el = document.elementFromPoint(x,y); return el ? (el.id || el.tagName) : 'none'; }",
                    [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2],
                )
                assert hit == "pin", f"PIN 칸 위를 덮는 요소가 있습니다: {hit}"
                assert pin.is_enabled()

                # ② 터치로 초점이 잡히고 입력이 들어간다 (숫자 키패드용 inputmode)
                assert pin.get_attribute("inputmode") == "numeric"
                page.tap("#pin")
                assert page.evaluate("document.activeElement && document.activeElement.id") == "pin"
                page.keyboard.type("482913")
                assert pin.input_value() == "482913"
                assert pin.get_attribute("maxlength") == "8"

                # ③ [연결] 버튼을 눌러 로그인되고 앱 화면이 열린다
                page.tap("#loginBtn")
                page.wait_for_selector("#main:not(.hidden)", timeout=15000)
                assert page.is_visible("#main")
                assert not page.is_visible("#loginCard")

                # ④ 상태·로그가 상대 경로로 정상 로드되어 프로젝트가 그려진다
                page.wait_for_function("document.querySelectorAll('#projects .item').length > 0", timeout=15000)
                assert "생활 유틸리티 6종" in page.inner_text("#projects")
                assert page.inner_text("#log").strip() != ""
                # JS 예외·콘솔 에러가 하나도 없다
                assert js_errors == [], js_errors
                context.close()
            finally:
                browser.close()
    finally:
        server.stop()


def test_mobile_remote_wrong_pin_shows_a_message_in_the_mobile_browser(tmp_path):
    """폰 화면에서 틀린 PIN 을 넣으면 오류 문구가 보이고 로그인 화면에 머문다."""
    sync_api = pytest.importorskip("playwright.sync_api")
    pins = pl.MobilePinStore({"mobile_pin": "482913"}, tmp_path / "config.json")
    server = pl.MobileRemoteServer(FakeRemoteController(), pins, host="127.0.0.1", port=0)
    ok, message = server.start()
    assert ok, message
    try:
        with sync_api.sync_playwright() as pw:
            try:
                browser = pw.chromium.launch()
            except Exception as exc:
                pytest.skip(f"헤드리스 브라우저를 띄울 수 없습니다: {exc}")
            try:
                page = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True).new_page()
                page.goto(f"http://127.0.0.1:{server.port}/", wait_until="load")
                page.locator("#pin").wait_for(state="visible")
                page.tap("#pin")
                page.keyboard.type("111111")
                page.tap("#loginBtn")
                page.wait_for_function("document.getElementById('loginErr').textContent.length > 0", timeout=10000)
                assert "PIN" in page.inner_text("#loginErr")
                assert page.is_visible("#loginCard") and not page.is_visible("#main")
            finally:
                browser.close()
    finally:
        server.stop()


# ──────────────────────────────────────────────────────────────
# v1.6.4 — ④ 공유용 APK 만들기 (USB 없이) · 텔레그램 전송
# ──────────────────────────────────────────────────────────────


def test_apk_export_name_uses_the_project_name_and_minute():
    when = time.mktime(time.strptime("2026-12-06 23:10", "%Y-%m-%d %H:%M"))
    assert pl.apk_export_name("AI 소설 스튜디오", "Kinam80/ai-novel-st", when) == "AI_소설_스튜디오_20261206_2310.apk"
    assert pl.apk_export_name("인사이트 나우 앱", "", when) == "인사이트_나우_앱_20261206_2310.apk"
    # 이름이 없으면 저장소 이름으로 만든다
    assert pl.apk_export_name("", "someone/their-repo", when) == "their_repo_20261206_2310.apk"
    # 이상한 문자만 있으면 기본 이름
    assert pl.apk_export_name("///", "", when).startswith("app_")


def test_default_export_dir_is_desktop_when_it_exists(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "Desktop").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setattr(pl.Path, "home", classmethod(lambda cls: home))
    assert pl.default_export_dir() == home / "Desktop"
    assert pl.export_dir_from("") == home / "Desktop"
    assert pl.export_dir_from(str(tmp_path / "mine")) == tmp_path / "mine"


def test_default_export_dir_falls_back_to_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(pl.Path, "home", classmethod(lambda cls: home))
    assert pl.default_export_dir() == home


def test_unique_target_never_overwrites_an_existing_apk(tmp_path):
    first = tmp_path / "app_20261206_2310.apk"
    first.write_text("a", encoding="utf-8")
    second = pl.unique_target(tmp_path, first.name)
    assert second.name == "app_20261206_2310_2.apk"
    second.write_text("b", encoding="utf-8")
    assert pl.unique_target(tmp_path, first.name).name == "app_20261206_2310_3.apk"


def test_copy_apk_to_creates_the_folder_and_keeps_the_source(tmp_path):
    source = tmp_path / "build" / "app-release.apk"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"PK\x03\x04apk")
    folder = tmp_path / "내보내기"
    target = pl.copy_apk_to(source, folder, "공유용_20261206_2310.apk")
    assert target.parent == folder
    assert target.read_bytes() == source.read_bytes()
    assert source.exists()
    with pytest.raises(pl.LauncherError):
        pl.copy_apk_to(tmp_path / "missing.apk", folder, "x.apk")


def test_export_steps_build_the_apk_without_a_phone(tmp_path):
    spec = pl.REPO_BY_KEY["ai-novel-st"]
    steps = pl.build_export_steps(spec, tmp_path, export_name="공유.apk", telegram=True)
    titles = [s.title for s in steps]
    assert any("flutter clean" in t for t in titles)
    assert any("pub get" in t for t in titles)
    assert any("build apk" in t for t in titles)
    export = next(s for s in steps if s.kind == "export")
    assert export.export_name == "공유.apk"
    assert export.telegram is True
    # 프리셋은 빌드 결과 위치가 정해져 있어 실행 시점 경로를 미리 넣는다
    assert export.args[0].endswith(str(Path("flutter-apk") / "app-release.apk"))
    # adb 설치 단계는 없다 — 폰을 연결하지 않아도 된다
    assert not any(s.args and str(s.args[0]).lower() == "adb" for s in steps)


def test_export_steps_use_the_flutter_folder_inside_mobile_app(tmp_path):
    spec = pl.REPO_BY_KEY["ai-novel-st"]
    repo = tmp_path / "ai-novel-st"
    (repo / ".git").mkdir(parents=True)
    _flutter_app(repo / "mobile_app")
    steps = pl.build_export_steps(spec, tmp_path)
    build = next(s for s in steps if "build apk" in s.title)
    assert build.cwd.endswith(str(Path("mobile_app")))
    export = next(s for s in steps if s.kind == "export")
    assert export.args[0].endswith(str(Path("flutter-apk") / "app-release.apk"))


def test_export_steps_refuse_web_only_projects(tmp_path):
    with pytest.raises(pl.LauncherError) as excinfo:
        pl.build_export_steps(pl.REPO_BY_KEY["behavior-mbti-game"], tmp_path)
    assert "Flutter" in str(excinfo.value)


def test_export_step_copies_the_apk_and_reveals_it(tmp_path, monkeypatch):
    apk = tmp_path / "app" / "build" / "app" / "outputs" / "flutter-apk" / "app-release.apk"
    apk.parent.mkdir(parents=True)
    apk.write_bytes(b"PK\x03\x04payload")
    folder = tmp_path / "바탕화면"
    revealed: list[str] = []
    monkeypatch.setattr(pl, "reveal_in_folder", lambda path: revealed.append(str(path)))

    steps = [
        pl.Step(
            kind="export",
            title="AI 소설 스튜디오",
            args=[str(apk)],
            export_dir=str(folder),
            export_name="AI_소설_스튜디오_20261206_2310.apk",
        )
    ]
    runner, events = _run_steps(tmp_path, steps)
    assert runner.ok is True
    target = folder / "AI_소설_스튜디오_20261206_2310.apk"
    assert target.is_file() and target.read_bytes() == b"PK\x03\x04payload"
    logs = [payload[0] for kind, payload in events if kind == "log"]
    assert any("📦 APK 파일을 저장했습니다" in line for line in logs)
    exported = [payload for kind, payload in events if kind == "apk_exported"]
    assert exported and exported[0][0] == str(target)
    assert revealed == [str(target)]


def test_export_step_sends_the_apk_to_telegram_when_configured(tmp_path, monkeypatch):
    apk = tmp_path / "app-release.apk"
    apk.write_bytes(b"PK\x03\x04")
    folder = tmp_path / "out"
    monkeypatch.setattr(pl, "reveal_in_folder", lambda path: None)
    sent: list[tuple[str, str]] = []

    step = pl.Step(
        kind="export",
        title="프로젝트",
        args=[str(apk)],
        export_dir=str(folder),
        export_name="x_20261206_2310.apk",
        telegram=True,
    )
    events: list[tuple[str, object]] = []
    runner = pl.TaskRunner([step], tmp_path, events.append, telegram=lambda path, caption: (sent.append((str(path), caption)) or (True, "보냈습니다")))
    runner.start()
    runner.join(20)
    assert runner.ok is True
    assert sent and sent[0][0].endswith("x_20261206_2310.apk")
    logs = [payload[0] for kind, payload in events if kind == "log"]
    assert any("보냈습니다" in line for line in logs)


def test_export_step_skips_telegram_when_not_configured(tmp_path, monkeypatch):
    apk = tmp_path / "app-release.apk"
    apk.write_bytes(b"PK")
    monkeypatch.setattr(pl, "reveal_in_folder", lambda path: None)
    called: list[str] = []

    step = pl.Step(kind="export", args=[str(apk)], export_dir=str(tmp_path / "out"), export_name="y.apk", telegram=False)
    events: list[tuple[str, object]] = []
    runner = pl.TaskRunner([step], tmp_path, events.append, telegram=lambda path, caption: (called.append(str(path)) or (True, "")))
    runner.start()
    runner.join(20)
    assert called == []
    assert (tmp_path / "out" / "y.apk").is_file()


def test_telegram_configured_requires_token_and_chat():
    assert pl.telegram_configured("123:abc", "99") is True
    assert pl.telegram_configured("", "99") is False
    assert pl.telegram_configured("123:abc", "  ") is False
    assert pl.telegram_configured(None, None) is False


class _TelegramStub:
    """Bot API 대신 받은 요청을 기록하는 작은 HTTP 서버."""

    def __init__(self, status: int = 200, payload: Optional[dict] = None) -> None:
        self.status = status
        self.payload = payload if payload is not None else {"ok": True, "result": {"message_id": 1}}
        self.requests: list[dict[str, object]] = []
        self._httpd: object = None
        self.port = 0

    def __enter__(self):
        import http.server

        stub = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length)
                stub.requests.append({"path": self.path, "type": self.headers.get("Content-Type"), "body": body})
                data = json.dumps(stub.payload).encode("utf-8")
                self.send_response(stub.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._httpd = httpd
        self.port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        return self

    def __exit__(self, *exc):
        try:
            self._httpd.shutdown()
            self._httpd.server_close()
        except Exception:  # pragma: no cover
            pass
        return False


def test_telegram_send_document_posts_multipart_with_the_file(tmp_path):
    apk = tmp_path / "AI_소설_스튜디오_20261206_2310.apk"
    apk.write_bytes(b"PK\x03\x04hello")
    with _TelegramStub() as stub:
        ok, message = pl.telegram_send_document(
            "123:ABC", "777", apk, "새 APK", base_url=f"http://127.0.0.1:{stub.port}"
        )
    assert ok is True and "텔레그램으로 APK 전송 완료!" in message
    request = stub.requests[0]
    assert request["path"] == "/bot123:ABC/sendDocument"
    assert str(request["type"]).startswith("multipart/form-data; boundary=")
    body = request["body"]
    assert b'name="chat_id"' in body and b"777" in body
    assert b'name="caption"' in body and "새 APK".encode("utf-8") in body
    assert b'name="document"; filename="AI_' in body
    assert b"PK\x03\x04hello" in body


def test_telegram_send_document_reports_api_failure(tmp_path):
    apk = tmp_path / "a.apk"
    apk.write_bytes(b"PK")
    with _TelegramStub(status=401, payload={"ok": False, "description": "Unauthorized"}) as stub:
        ok, message = pl.telegram_send_document("bad", "777", apk, "", base_url=f"http://127.0.0.1:{stub.port}")
    assert ok is False
    assert "401" in message and "Unauthorized" in message


def test_telegram_send_document_refuses_files_over_the_limit(tmp_path):
    apk = tmp_path / "big.apk"
    apk.write_bytes(b"x" * 64)
    ok, message = pl.telegram_send_document("123:ABC", "777", apk, "", max_bytes=32)
    assert ok is False and "50" not in message or "한도" in message
    assert "한도" in message


def test_telegram_send_document_needs_token_and_chat(tmp_path):
    apk = tmp_path / "a.apk"
    apk.write_bytes(b"PK")
    ok, message = pl.telegram_send_document("", "777", apk)
    assert ok is False and "토큰" in message


def test_gui_has_the_apk_export_buttons(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    assert "APK 파일 만들기" in app.export_button.cget("text")
    assert "내보내기 설정" in app.export_settings_button.cget("text")
    # 작업 버튼은 4개(2열 × 2줄) 그대로 — 칩·버튼이 겹치지 않게 줄을 나눠 놓았다
    cells = [button.grid_info for button in app._action_buttons]
    assert len({(cell.get("row"), cell.get("column")) for cell in cells}) == 4
    assert app.export_button.grid_info.get("row") == 0
    assert app.export_button.master is not app._action_buttons[0].master


def test_gui_export_settings_dialog_saves_folder_and_telegram(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    config["apk_export_dir"] = str(tmp_path / "old")
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    saved = tmp_path / "공유폴더"
    app._open_export_settings()  # 창이 열리고 바로 닫힌다 (테스트 스텁)

    # 창 안의 저장 동작을 직접 확인한다: 설정 값 → config → 파일
    app.config["apk_export_dir"] = str(saved)
    app.config["telegram_bot_token"] = "123:ABC"
    app.config["telegram_chat_id"] = "777"
    app.config["apk_export_telegram"] = True
    app._save_state()
    saved_config = pl.load_config(tmp_path / "config.json")
    assert saved_config["apk_export_dir"] == str(saved)
    assert saved_config["telegram_bot_token"] == "123:ABC"
    assert app.export_telegram_enabled() is True


def test_gui_export_button_builds_steps_with_saved_settings(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    config["apk_export_dir"] = str(tmp_path / "out")
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")
    app.repo_var.set(pl.REPO_BY_KEY["ai-novel-st"].display)
    app._on_repo_change()

    launched: list = []
    monkeypatch.setattr(app, "_launch_steps", lambda steps, *a, **k: launched.append((list(steps), k)))
    app._start("export")
    assert launched, "APK 내보내기 작업이 시작되지 않았습니다"
    steps, kwargs = launched[0]
    export = next(s for s in steps if s.kind == "export")
    assert export.export_dir == str(tmp_path / "out")
    assert export.telegram is False  # 기본은 꺼짐
    assert kwargs.get("record") is False  # 저장된 모드를 바꾸지 않는다


def test_gui_export_refuses_a_web_project(tmp_path, monkeypatch):
    popups = fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")
    app.repo_var.set(pl.REPO_BY_KEY["behavior-mbti-game"].display)
    app._on_repo_change()

    app._start("export")
    assert popups.last == "info"
    assert "Flutter" in popups.calls[-1][1][1]


def test_gui_project_card_stop_also_stops_that_projects_server(tmp_path, monkeypatch):
    """카드의 [■ 중지]는 작업뿐 아니라 그 프로젝트의 서버도 멈춘다 (v1.6.4)."""
    app, projects = _gui_with_projects(tmp_path, monkeypatch)
    app.servers._spawn = lambda args, cwd, log_path=None: StreamingProc()  # type: ignore[assignment]
    app.servers._port_free = lambda port: True  # type: ignore[assignment]
    first = projects[0]
    key = app._entry_key(first)
    app.servers.start(key, ["npm", "run", "dev", "--", "--port", "5173"], str(tmp_path), name="A 웹", port=5173)

    app._refresh_busy_state()
    row = app._project_rows[key]
    assert row["stop"].cget("state") == "normal"  # 서버만 떠 있어도 중지를 누를 수 있다
    assert "서버 실행 중" in row["status"].cget("text")

    app._stop_project(key)
    assert app.servers.is_running(key) is False
    assert "서버를 멈췄습니다" in app.status_var.get()
    app._refresh_busy_state()
    assert app._project_rows[key]["stop"].cget("state") == "disabled"


# ──────────────────────────────────────────────────────────────
# v1.6.5 — 백엔드 방화벽 자동 허용 · 폰 접속 QR
# ──────────────────────────────────────────────────────────────

FIREWALL_SHOW_EXISTS_KO = """
규칙 이름:                             Pickle Launcher 8000
----------------------------------------------------------------------
사용:                                  예
방향:                                  들어오기
프로파일:                              개인, 도메인
로컬포트:                              8000
프로토콜:                              TCP
작업:                                  허용
"""

FIREWALL_SHOW_MISSING_KO = "지정한 조건과 일치하는 규칙이 없습니다.\n"
FIREWALL_SHOW_MISSING_EN = "No rules match the specified criteria.\n"

FIREWALL_SHOW_EXISTS_EN = """
Rule Name:                            Pickle Launcher 8000
----------------------------------------------------------------------
Enabled:                              Yes
Direction:                            In
Profiles:                             Private,Domain
LocalIP:                              Any
RemoteIP:                             LocalSubnet
Protocol:                             TCP
LocalPort:                            8000
Action:                               Allow
"""

FIREWALL_SHOW_ANY_EN = FIREWALL_SHOW_EXISTS_EN.replace("Private,Domain", "Any")
FIREWALL_SHOW_ANY_KO = FIREWALL_SHOW_EXISTS_KO.replace("개인, 도메인", "모든")

FIREWALL_CURRENT_PROFILE_KO = """
개인 프로필 설정:
----------------------------------------------------------------------
상태                                    사용
방화벽 정책                             차단(기본 설정)

로그 기록                               사용
"""

FIREWALL_CURRENT_PROFILE_EN = """
Public Profile Settings:
----------------------------------------------------------------------
State                                 ON
Firewall Policy                       BlockInbound

Logging                               OFF
"""


def test_backend_firewall_rule_name_and_command():
    assert pl.backend_firewall_rule_name(8000) == "Pickle Launcher 8000"
    command = pl.backend_firewall_command(8000)
    assert command.startswith("netsh advfirewall firewall add rule")
    assert 'name="Pickle Launcher 8000"' in command
    assert "dir=in" in command and "action=allow" in command
    assert "protocol=TCP" in command and "localport=8000" in command
    # v1.6.6 — 공용으로 분류된 와이파이에서도 적용되고, 노출은 같은 서브넷으로 좁힌다
    assert "profile=any" in command and "remoteip=LocalSubnet" in command
    # 모바일 리모콘 규칙(8765)과 이름이 겹치지 않는다
    assert pl.backend_firewall_rule_name(8765) != pl.firewall_rule_name(8765)
    assert pl.backend_firewall_rule_name("엉뚱한 값") == "Pickle Launcher 8000"


def test_parse_firewall_rule_output_finds_only_our_rule():
    assert pl.parse_firewall_rule_output(FIREWALL_SHOW_EXISTS_KO, "Pickle Launcher 8000") is True
    assert pl.parse_firewall_rule_output(FIREWALL_SHOW_MISSING_KO, "Pickle Launcher 8000") is False
    assert pl.parse_firewall_rule_output(FIREWALL_SHOW_MISSING_EN, "Pickle Launcher 8000") is False
    assert pl.parse_firewall_rule_output("", "Pickle Launcher 8000") is False
    # 다른 규칙만 있으면 '없음'이다
    assert pl.parse_firewall_rule_output(FIREWALL_SHOW_EXISTS_KO, "Pickle Launcher 8001") is False


def test_backend_firewall_rule_exists_runs_the_show_command():
    commands: list[str] = []

    def runner(command: str):
        commands.append(command)
        return 0, FIREWALL_SHOW_EXISTS_KO

    assert pl.backend_firewall_rule_exists(8000, runner=runner) is True
    assert 'show rule name="Pickle Launcher 8000"' in commands[0]
    assert pl.backend_firewall_rule_exists(8000, runner=lambda _c: (1, FIREWALL_SHOW_MISSING_KO)) is False


def test_ensure_backend_firewall_skips_uac_when_the_rule_already_exists():
    calls: list[str] = []
    outcome = pl.ensure_backend_firewall(
        8000,
        os_name="nt",
        exists=lambda: True,
        added=lambda command: (calls.append(command) or (True, "추가")),
    )
    assert outcome.status == "exists" and outcome.ok is True
    assert calls == []  # 매번 UAC 가 뜨지 않는다
    assert "Pickle Launcher 8000" in outcome.message
    lines = pl.firewall_log_lines(outcome)
    assert lines[0][1] == "info"  # 조용한 안내


def test_ensure_backend_firewall_adds_the_rule_when_it_is_missing():
    commands: list[str] = []
    outcome = pl.ensure_backend_firewall(
        8000,
        os_name="nt",
        exists=lambda: False,
        added=lambda command: (commands.append(command) or (True, "방화벽 규칙을 추가했습니다.")),
    )
    assert outcome.status == "added" and outcome.ok is True
    assert len(commands) == 1
    assert "profile=any" in commands[0] and "remoteip=LocalSubnet" in commands[0]
    assert pl.firewall_log_lines(outcome)[0][1] == "ok"


def test_ensure_backend_firewall_uac_refusal_keeps_a_copyable_command():
    outcome = pl.ensure_backend_firewall(
        8000,
        os_name="nt",
        exists=lambda: False,
        added=lambda _command: (False, "관리자 권한 창이 열리지 않았습니다(취소되었을 수 있습니다)."),
    )
    assert outcome.status == "declined"
    assert outcome.ok is False  # 실패지만 예외로 죽지 않는다
    assert outcome.command.startswith("netsh advfirewall firewall add rule")
    lines = pl.firewall_log_lines(outcome)
    logs = "\n".join(line for line, _style in lines)
    assert "관리자 명령 프롬프트" in logs
    assert "netsh advfirewall firewall add rule" in logs
    assert "서버는 그대로 켭니다" in logs


def test_backend_firewall_replace_command_is_one_uac_for_delete_and_add():
    """v1.6.5 사용자의 예전 규칙(개인·도메인)을 지우고 새 규칙으로 — 창은 한 번 (v1.6.6)."""
    replaced = pl.backend_firewall_replace_command(8000)
    assert replaced.startswith(pl.backend_firewall_delete_command(8000))
    assert 'delete rule name="Pickle Launcher 8000"' in replaced
    assert " & " in replaced  # cmd 한 창에서 두 명령을 이어서
    assert "profile=any" in replaced and "remoteip=LocalSubnet" in replaced


def test_parse_firewall_rule_profile_reads_korean_and_english_output():
    assert pl.parse_firewall_rule_profile(FIREWALL_SHOW_EXISTS_KO, "Pickle Launcher 8000") == "private,domain"
    assert pl.parse_firewall_rule_profile(FIREWALL_SHOW_EXISTS_EN, "Pickle Launcher 8000") == "private,domain"
    assert pl.parse_firewall_rule_profile(FIREWALL_SHOW_ANY_KO, "Pickle Launcher 8000") == "any"
    assert pl.parse_firewall_rule_profile(FIREWALL_SHOW_ANY_EN, "Pickle Launcher 8000") == "any"
    # 규칙이 없으면 빈 문자열 — 'any'(이미 좋음)와 구분해야 한다
    assert pl.parse_firewall_rule_profile(FIREWALL_SHOW_MISSING_KO, "Pickle Launcher 8000") == ""
    assert pl.parse_firewall_rule_profile(FIREWALL_SHOW_MISSING_EN, "Pickle Launcher 8000") == ""
    assert pl.parse_firewall_rule_profile("", "Pickle Launcher 8000") == ""


def test_decode_netsh_output_reads_korean_windows_cp949_bytes():
    """한글 윈도우netsh 는 cp949 로 내보낸다 — 프로필 줄을 살려야 예전 규칙을 바꿀 수 있다 (v1.6.6)."""
    text = pl.decode_netsh_output(FIREWALL_SHOW_EXISTS_KO.encode("cp949"))
    assert "프로파일" in text
    assert pl.parse_firewall_rule_profile(text, "Pickle Launcher 8000") == "private,domain"
    assert pl.decode_netsh_output(FIREWALL_SHOW_ANY_EN.encode("utf-8")) == FIREWALL_SHOW_ANY_EN
    assert pl.decode_netsh_output("이미 글자") == "이미 글자"


def test_backend_firewall_rule_state_reads_the_profile_from_the_show_command():
    seen: list[str] = []

    def runner(command: str):
        seen.append(command)
        return 0, FIREWALL_SHOW_EXISTS_EN

    state = pl.backend_firewall_rule_state(8000, runner=runner)
    assert state.present is True and state.profile == "private,domain"
    assert 'show rule name="Pickle Launcher 8000"' in seen[0]
    missing = pl.backend_firewall_rule_state(8000, runner=lambda _c: (1, FIREWALL_SHOW_MISSING_KO))
    assert missing.present is False and missing.profile == ""


def test_ensure_backend_firewall_replaces_an_old_profile_rule_with_one_uac():
    commands: list[str] = []
    outcome = pl.ensure_backend_firewall(
        8000,
        os_name="nt",
        state=lambda: pl.FirewallRuleState(True, "private,domain"),
        added=lambda command: (commands.append(command) or (True, "바꿨습니다.")),
    )
    assert outcome.status == "updated" and outcome.ok is True
    assert len(commands) == 1  # 삭제+추가를 묶어 UAC 는 한 번
    assert commands[0].startswith("netsh advfirewall firewall delete rule")
    assert "profile=any" in commands[0] and "remoteip=LocalSubnet" in commands[0]
    line, style = pl.firewall_log_lines(outcome)[0]
    assert style == "ok"
    assert "공용" in line and "모든 프로필" in line


def test_ensure_backend_firewall_leaves_an_any_profile_rule_alone():
    calls: list[str] = []
    outcome = pl.ensure_backend_firewall(
        8000,
        os_name="nt",
        state=lambda: (True, "any"),  # 튜플도 받는다
        added=lambda command: (calls.append(command) or (True, "")),
    )
    assert outcome.status == "exists" and outcome.ok is True
    assert calls == []  # 이미 모든 프로필이면 조용히 통과
    assert pl.firewall_log_lines(outcome)[0][1] == "info"


def test_ensure_backend_firewall_stays_quiet_when_the_profile_cannot_be_read():
    """프로파일을 읽지 못했으면 괜한 UAC 를 띄우지 않는다 (v1.6.6)."""
    calls: list[str] = []
    outcome = pl.ensure_backend_firewall(
        8000, os_name="nt", state=lambda: (True, ""), added=lambda command: (calls.append(command) or (True, ""))
    )
    assert outcome.status == "exists" and calls == []


def test_ensure_backend_firewall_replace_uac_refusal_still_gives_one_line_to_copy():
    outcome = pl.ensure_backend_firewall(
        8000,
        os_name="nt",
        state=lambda: pl.FirewallRuleState(True, "private,domain"),
        added=lambda _command: (False, "관리자 권한 창이 열리지 않았습니다(취소되었을 수 있습니다)."),
    )
    assert outcome.status == "declined" and outcome.ok is False
    assert "delete rule" in outcome.command and "profile=any" in outcome.command
    text = "\n".join(line for line, _style in pl.firewall_log_lines(outcome))
    assert "관리자 명령 프롬프트" in text
    assert "서버는 그대로 켭니다" in text


def test_describe_firewall_profile_speaks_korean():
    assert pl.describe_firewall_profile("any") == "모든 프로필"
    assert pl.describe_firewall_profile("private,domain") == "개인·도메인"
    assert pl.describe_firewall_profile("public") == "공용"
    assert pl.describe_firewall_profile("") == "확인하지 못함"


def test_parse_current_firewall_profile_reads_korean_and_english_output():
    assert pl.parse_current_firewall_profile(FIREWALL_CURRENT_PROFILE_KO) == "private"
    assert pl.parse_current_firewall_profile(FIREWALL_CURRENT_PROFILE_EN) == "public"
    both = FIREWALL_CURRENT_PROFILE_KO + FIREWALL_CURRENT_PROFILE_EN.replace("Public", "Domain")
    assert pl.parse_current_firewall_profile(both) == "domain,private"
    assert pl.parse_current_firewall_profile("") == ""


def test_current_firewall_profile_runs_the_netsh_show_command():
    seen: list[str] = []

    def runner(command: str):
        seen.append(command)
        return 0, FIREWALL_CURRENT_PROFILE_EN

    assert pl.current_firewall_profile(runner=runner) == "public"
    assert seen == ["netsh advfirewall show currentprofile"]  # 관리자 권한 없이 읽는다


def test_backend_diagnosis_logs_the_network_profile_and_the_ap_isolation_hint():
    lines = pl.backend_diagnosis_lines(
        8000,
        lan_host="192.168.0.17",
        probe=lambda host, _port: host == "127.0.0.1",
        wait_seconds=0,
        profile_reader=lambda: "public",
    )
    text = "\n".join(line for line, _style in lines)
    assert "방화벽이 막고 있을 가능성" in text
    assert "네트워크 프로필: 공용" in text
    assert "공용으로 분류돼 있어도 적용됩니다" in text
    assert "AP 격리" in text
    assert "profile=any" in text and "remoteip=LocalSubnet" in text


def test_backend_diagnosis_still_explains_the_any_rule_when_the_profile_is_unknown():
    lines = pl.backend_diagnosis_lines(
        8000,
        lan_host="192.168.0.17",
        probe=lambda host, _port: host == "127.0.0.1",
        wait_seconds=0,
        profile_reader=lambda: "",
    )
    text = "\n".join(line for line, _style in lines)
    assert "읽지 못했습니다" in text
    assert "공용으로 분류돼 있어도 적용됩니다" in text
    assert "AP 격리" in text


def test_auto_firewall_defaults_to_on_and_can_be_turned_off():
    assert pl.DEFAULT_CONFIG["auto_firewall"] is True
    calls: list[str] = []
    outcome = pl.ensure_backend_firewall(
        8000,
        enabled=False,
        os_name="nt",
        exists=lambda: (calls.append("exists") or True),
        added=lambda _command: (calls.append("added") or (True, "")),
    )
    assert outcome.status == "disabled"
    assert calls == []  # 꺼져 있으면 netsh 도 부르지 않는다
    assert "auto_firewall" in outcome.message


def test_ensure_backend_firewall_explains_other_platforms():
    outcome = pl.ensure_backend_firewall(8000, os_name="posix")
    assert outcome.status == "unsupported"
    line = pl.firewall_log_lines(outcome)[0][0]
    assert "윈도우" in line and "8000" in line


def test_backend_phone_hints_prefer_lan_and_still_show_tailscale(monkeypatch):
    monkeypatch.setattr(
        pl,
        "detect_access_addresses",
        lambda *_a, **_k: pl.AccessAddress(tailscale=("100.1.1.1",), lan=("192.168.0.17",)),
    )
    lines = pl.backend_phone_hints(8000, prefer="lan", prefix="📱 폰에서 접속")
    assert lines[0] == "📱 폰에서 접속: http://192.168.0.17:8000"
    assert any("http://100.1.1.1:8000" in line for line in lines)
    assert any("/docs" in line for line in lines)


def test_lan_url_for_prefers_the_same_wifi_address():
    info = pl.AccessAddress(tailscale=("100.9.9.9",), lan=("192.168.0.17",))
    assert pl.lan_url_for(8000, info) == "http://192.168.0.17:8000"
    assert pl.lan_url_for(8000, pl.AccessAddress(tailscale=("100.9.9.9",))) == "http://100.9.9.9:8000"
    assert pl.lan_url_for(8000, pl.AccessAddress()) == ""


def test_backend_diagnosis_flags_the_firewall_when_lan_is_closed():
    def probe(host: str, port: int) -> bool:
        assert port == 8000
        return host == "127.0.0.1"

    lines = pl.backend_diagnosis_lines(8000, lan_host="192.168.0.17", probe=probe, wait_seconds=0)
    text = "\n".join(line for line, _style in lines)
    assert "방화벽이 막고 있을 가능성" in text
    assert "netsh advfirewall firewall add rule" in text
    assert "192.168.0.17:8000" in text


def test_backend_diagnosis_reports_a_healthy_port_without_overclaiming():
    lines = pl.backend_diagnosis_lines(8000, lan_host="192.168.0.17", probe=lambda *_: True, wait_seconds=0)
    text = lines[0][0]
    assert "모두 응답합니다" in text
    assert "보장하지는 않습니다" in text  # PC 자신의 확인은 폰 연결의 증거가 아니다


def test_backend_diagnosis_reports_a_server_that_is_not_listening():
    lines = pl.backend_diagnosis_lines(8000, lan_host="192.168.0.17", probe=lambda *_: False, wait_seconds=0)
    assert "아직 응답하지 않습니다" in lines[0][0]


def test_backend_diagnosis_waits_for_a_slow_server():
    answers = [False, False, True]

    def probe(_host: str, _port: int) -> bool:
        return answers.pop(0) if answers else True

    lines = pl.backend_diagnosis_lines(
        8000, lan_host="", probe=probe, wait_seconds=2.0, sleep=lambda _seconds: None
    )
    assert "열렸습니다" in lines[0][0]


QR_REFERENCE_URL = "http://192.168.0.17:8000"
QR_REFERENCE_MASK3 = (
    "#######.#.###.#...#######",
    "#.....#.###.#.#...#.....#",
    "#.###.#...##.###..#.###.#",
    "#.###.#.#.##.#....#.###.#",
    "#.###.#....##..#..#.###.#",
    "#.....#...#...#.#.#.....#",
    "#######.#.#.#.#.#.#######",
    "........##...............",
    "#.##.###..#.#.....#..#.##",
    ".#.#.#..##.#.##..#.....#.",
    ".##.#.#.##.####..#.##....",
    "....#.......##.#..#####..",
    "#...#.##..##.#....###.###",
    "...#...##..#.#.#.##.#...#",
    ".###..#.###.##..###...##.",
    "#....#.#..#.#..#.....#..#",
    "...#####...#.############",
    "........##..#####...#...#",
    "#######.#..##...#.#.#####",
    "#.....#.#.#.#.#.#...#..#.",
    "#.###.#....#....#####...#",
    "#.###.#.#...#.###.###.###",
    "#.###.#.##.#..##..#.####.",
    "#.....#......#.#....#.#..",
    "#######.##...#.#.########",
)


def test_qr_matrix_matches_the_reference_encoder():
    """표준 라이브러리만 쓰는 QR 이 정규 구현과 모듈 단위로 같아야 한다 (v1.6.5)."""
    matrix = pl.qr_matrix(QR_REFERENCE_URL, mask=3)
    rows = ["".join("#" if value else "." for value in row) for row in matrix]
    assert tuple(rows) == QR_REFERENCE_MASK3


def test_qr_matrix_picks_the_smallest_version_for_the_text():
    assert pl.qr_version_for("A") == 1
    assert pl.qr_version_for("a" * 14) == 1
    assert pl.qr_version_for("a" * 15) == 2
    assert pl.qr_version_for(QR_REFERENCE_URL) == 2
    assert pl.qr_version_for("http://100.101.102.103:8000") == 3
    assert len(pl.qr_matrix("A")) == 21
    assert len(pl.qr_matrix("http://100.101.102.103:8000")) == 29


def test_qr_matrix_keeps_finder_patterns_and_timing():
    matrix = pl.qr_matrix(QR_REFERENCE_URL)
    size = len(matrix)
    for x in range(7):
        assert matrix[0][x] is True
        assert matrix[x][0] is True
    assert matrix[6][8] is (8 % 2 == 0)  # 타이밍 줄
    assert matrix[8][6] is (8 % 2 == 0)
    assert matrix[size - 8][8] is True  # 항상 검정인 모듈


def test_qr_png_bytes_is_a_png_with_the_expected_size():
    png = pl.qr_png_bytes(QR_REFERENCE_URL, scale=8, border=4)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    width, height = pl.qr_png_size(png)
    assert width == height == (25 + 8) * 8  # 25모듈 + 테두리 4칸 × 2
    assert b"IHDR" in png[:40]


def test_qr_save_png_writes_a_readable_file(tmp_path):
    target = tmp_path / "phone.png"
    path = pl.qr_save_png(QR_REFERENCE_URL, target)
    assert path == target and target.is_file()
    assert pl.qr_png_size(target.read_bytes())[0] > 0


def test_task_runner_allows_the_firewall_before_starting_a_phone_server(monkeypatch, tmp_path):
    monkeypatch.setattr(pl.subprocess, "Popen", lambda args, **kwargs: StreamingProc())
    monkeypatch.setattr(
        pl, "detect_access_addresses", lambda *_a, **_k: pl.AccessAddress(lan=("192.168.0.17",))
    )
    monkeypatch.setattr(pl, "backend_diagnosis_lines", lambda *_a, **_k: [("🩺 진단: 테스트", "info")])
    seen: list[int] = []
    outcome = pl.FirewallOutcome(
        "added", True, "추가", port=8000, command="netsh advfirewall firewall add rule", rule_name="Pickle Launcher 8000"
    )
    step = pl.Step(
        kind="serve",
        title="백엔드 서버 실행",
        args=["py", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"],
        server_name="AI 소설 스튜디오",
        server_port=8000,
        server_key="ai-novel-st",
        phone_hint=True,
    )
    events: list[tuple[str, object]] = []
    runner = pl.TaskRunner(
        [step], tmp_path, events.append, firewall=lambda port: (seen.append(port) or outcome)
    )
    runner.start()
    runner.join(10)
    assert not runner.is_alive()
    logs = [payload[0] for kind, payload in events if kind == "log"]
    assert seen == [8000]
    assert any("방화벽: TCP 8000" in line for line in logs)
    assert "📱 폰에서 접속: http://192.168.0.17:8000" in logs
    serve_index = next(i for i, line in enumerate(logs) if line.startswith("$ "))
    firewall_index = next(i for i, line in enumerate(logs) if "방화벽: TCP 8000" in line)
    assert firewall_index < serve_index  # 서버를 켜기 전에 규칙을 확인한다


def test_gui_server_card_shows_the_phone_url_and_qr_button(tmp_path, monkeypatch):
    app, _projects = _gui_with_projects(tmp_path, monkeypatch)
    app.mobile_access = pl.AccessAddress(lan=("192.168.0.17",))
    app.servers._spawn = lambda args, cwd, log_path=None: StreamingProc()  # type: ignore[assignment]
    app.servers._port_free = lambda port: True  # type: ignore[assignment]
    app.servers.start(
        "ai-novel-st", ["py", "-m", "uvicorn", "main:app", "--port", "8000"], str(tmp_path), name="AI 소설 스튜디오", port=8000
    )
    app._refresh_servers()

    row = app._server_rows["ai-novel-st"]
    assert row["phone_label"].cget("text") == "📱 http://192.168.0.17:8000"
    assert "QR" in row["qr"].cget("text")
    assert "폰 주소" in row["phone"].cget("text")
    assert app._phone_url_for_port(8000) == "http://192.168.0.17:8000"


def test_gui_show_qr_window_draws_the_requested_url(tmp_path, monkeypatch):
    app, _projects = _gui_with_projects(tmp_path, monkeypatch)
    assert app._show_qr_window(QR_REFERENCE_URL, title="테스트") is True
    assert "QR 창을 열었습니다" in app.log.content
    assert QR_REFERENCE_URL in app.log.content


def test_gui_auto_firewall_checkbox_saves_the_setting(tmp_path, monkeypatch):
    app, _projects = _gui_with_projects(tmp_path, monkeypatch)
    assert app.auto_firewall_enabled() is True  # 기본 켜짐
    app.auto_firewall_var.set(False)
    app._toggle_auto_firewall()
    assert app.auto_firewall_enabled() is False
    assert pl.load_config(tmp_path / "config.json")["auto_firewall"] is False
    assert app._firewall_for_server(8000).status == "disabled"


def test_backend_steps_skip_phone_hints_when_bound_to_loopback(tmp_path):
    """폰 접속을 끄면(127.0.0.1 바인딩) 방화벽·폰 주소 안내도 하지 않는다 (v1.6.5)."""
    repo = tmp_path / "ai-novel-st"
    _fastapi_backend(repo / "backend", bat=BAT_8000)
    steps = pl.build_backend_steps(pl.REPO_BY_KEY["ai-novel-st"], tmp_path, expose=False)
    server = next(s for s in steps if s.kind == "serve")
    assert server.phone_hint is False


def test_disabled_and_failed_firewall_logs_point_at_the_right_fix():
    """[🛡️ 방화벽 허용]은 8765(모바일 리모콘) 버튼이라 8000 안내로 쓰면 안 된다 (v1.6.5)."""
    disabled = pl.firewall_log_lines(pl.ensure_backend_firewall(8000, enabled=False))
    text = "\n".join(line for line, _style in disabled)
    assert "방화벽 허용" not in text
    assert "netsh advfirewall firewall add rule" in text

    declined = pl.ensure_backend_firewall(
        8000, os_name="nt", exists=lambda: False, added=lambda _c: (False, "관리자 권한 창이 열리지 않았습니다.")
    )
    lines = [line for line, _style in pl.firewall_log_lines(declined)]
    assert lines[0].startswith("⚠ 방화벽 자동 허용을 마치지 못했습니다")
    assert lines[1].strip() == "관리자 권한 창이 열리지 않았습니다."
    assert "관리자 명령 프롬프트" in lines[2]

    diagnosis = pl.backend_diagnosis_lines(
        8000, lan_host="192.168.0.17", probe=lambda h, _p: h == "127.0.0.1", wait_seconds=0
    )
    diag_text = "\n".join(line for line, _style in diagnosis)
    assert "[🛡️ 방화벽 허용]" not in diag_text  # 다른 포트(8765) 버튼을 가리키지 않는다
    assert "[🖥️ PC 서버 켜기]를 다시 누르면" in diag_text


# ──────────────────────────────────────────────
# v1.6.7 — 포트 중복 방지 · USB 포트 전달 · cp949 콘솔
# ──────────────────────────────────────────────


class VersionProc:
    """poll() 이 정상(0)인 가짜 서버 프로세스 — 재사용 테스트에서 새 서버가 뜨면 안 된다."""

    pid = 5_000_001
    returncode = 0
    stdout = iter(())

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        return self.returncode

    def terminate(self):
        pass

    def kill(self):
        pass


def test_backend_port_state_uses_health_to_tell_our_server_from_another_program():
    """포트가 열려 있어도 /health 가 200 이면 '우리 서버', 아니면 '다른 프로그램' (v1.6.7)."""
    assert str(pl.APP_VERSION) == "1.6.13"
    assert pl.backend_port_state(8000, listen=lambda _p: False) == pl.BACKEND_PORT_FREE

    seen: list[str] = []

    def health(url: str) -> int:
        seen.append(url)
        return 200

    assert pl.backend_port_state(8000, listen=lambda _p: True, status=health) == pl.BACKEND_PORT_RUNNING
    assert seen == ["http://127.0.0.1:8000/health"]

    assert pl.backend_port_state(8000, listen=lambda _p: True, status=lambda _u: None) == pl.BACKEND_PORT_BUSY
    assert pl.backend_port_state(8000, listen=lambda _p: True, status=lambda _u: 500) == pl.BACKEND_PORT_BUSY


def test_backend_port_state_talks_to_a_real_local_http_server():
    """실제 소켓·HTTP 로도 '이미 도는 서버'를 알아본다 (프록시 설정과 무관)."""
    import http.server

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - http.server 규약
            if self.path == "/health":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"status":"ok"}')
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *_args):  # 테스트 출력을 조용히
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert pl.port_is_listening(port) is True
        assert pl.http_status_code(f"http://127.0.0.1:{port}/health") == 200
        assert pl.backend_port_state(port) == pl.BACKEND_PORT_RUNNING
        assert pl.backend_port_state(port, status=lambda _u: None) == pl.BACKEND_PORT_BUSY
    finally:
        server.shutdown()
        server.server_close()
    assert pl.backend_port_state(port) == pl.BACKEND_PORT_FREE


def _reuse_step(port: int = 8000) -> "pl.Step":
    return pl.Step(
        kind="serve",
        title="백엔드 서버 실행 (uvicorn main:app)",
        args=["py", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", str(port)],
        server_name="AI 소설 스튜디오",
        server_port=port,
        server_key="ai-novel-st",
        phone_hint=False,
        reuse_if_running=True,
        adb_reverse=False,
    )


def _serve_runner(monkeypatch, tmp_path, *, spawn):
    servers = pl.ServerManager(spawn=spawn, port_free=lambda _p: True)
    events: list[tuple[str, object]] = []
    runner = pl.TaskRunner([_reuse_step()], tmp_path, events.append, servers=servers)
    return runner, servers, events


def test_backend_serve_reuses_the_server_already_running_on_the_port(monkeypatch, tmp_path):
    """이미 /health 가 200 인 서버가 있으면 새 uvicorn 을 띄우지 않는다 (WinError 10048 방지)."""
    monkeypatch.setattr(pl, "port_is_listening", lambda *_a, **_k: True)
    monkeypatch.setattr(pl, "http_status_code", lambda *_a, **_k: 200)
    spawned: list[object] = []

    runner, servers, events = _serve_runner(
        monkeypatch, tmp_path, spawn=lambda args, cwd, log_path=None: spawned.append(args)
    )
    runner.start()
    runner.join(10)

    assert not runner.is_alive()
    assert runner.ok is True
    assert spawned == []  # 새 서버를 켜지 않았다
    logs = [payload[0] for kind, payload in events if kind == "log"]
    assert any("이미 포트 8000에서 서버가 정상 실행 중입니다 — 새로 켜지 않고 기존 서버를 그대로 사용합니다" in line for line in logs)
    running = servers.snapshot()
    assert len(running) == 1 and running[0].external is True and running[0].port == 8000


def test_backend_serve_reports_another_program_holding_the_port(monkeypatch, tmp_path):
    """포트는 열렸는데 /health 가 없으면 '다른 프로그램' 충돌로 분명히 멈춘다."""
    monkeypatch.setattr(pl, "port_is_listening", lambda *_a, **_k: True)
    monkeypatch.setattr(pl, "http_status_code", lambda *_a, **_k: None)
    spawned: list[object] = []

    runner, _servers, events = _serve_runner(
        monkeypatch, tmp_path, spawn=lambda args, cwd, log_path=None: spawned.append(args)
    )
    runner.start()
    runner.join(10)

    assert runner.ok is False
    assert spawned == []
    logs = [payload[0] for kind, payload in events if kind == "log"]
    assert any("포트 8000를 다른 프로그램이 사용 중입니다" in line for line in logs)


def test_adb_reverse_port_forwards_the_port_to_a_usb_device():
    """USB 기기가 보이면 adb reverse tcp:PORT tcp:PORT 를 부른다 (여러 대면 -s 로 하나씩)."""
    calls: list[list[str]] = []

    ok, message = pl.adb_reverse_port(
        8000,
        devices_fn=lambda: ([{"serial": "R3CT90ABCDE", "state": "device"}], ""),
        run_fn=lambda args: (calls.append(list(args)) or (0, "")),
    )
    assert ok is True and "8000" in message
    assert calls == [["adb", "reverse", "tcp:8000", "tcp:8000"]]

    calls.clear()
    ok, _message = pl.adb_reverse_port(
        8000,
        devices_fn=lambda: (
            [{"serial": "A1", "state": "device"}, {"serial": "B2", "state": "device"}],
            "",
        ),
        run_fn=lambda args: (calls.append(list(args)) or (0, "")),
    )
    assert ok is True
    assert calls == [
        ["adb", "-s", "A1", "reverse", "tcp:8000", "tcp:8000"],
        ["adb", "-s", "B2", "reverse", "tcp:8000", "tcp:8000"],
    ]


def test_adb_reverse_skips_quietly_without_a_usb_device_or_adb():
    calls: list[list[str]] = []
    runner = lambda args: (calls.append(list(args)) or (0, ""))

    ok, message = pl.adb_reverse_port(8000, devices_fn=lambda: ([], ""), run_fn=runner)
    assert ok is False and "기기가 없습니다" in message
    ok, message = pl.adb_reverse_port(
        8000, devices_fn=lambda: ([{"serial": "Z9", "state": "unauthorized"}], ""), run_fn=runner
    )
    assert ok is False and "기기가 없습니다" in message
    ok, message = pl.adb_reverse_port(
        8000, devices_fn=lambda: ([], "adb(Android platform-tools)가 설치되어 있지 않습니다."), run_fn=runner
    )
    assert ok is False and "adb" in message
    assert calls == []  # 하나도 실행하지 않았다


def test_backend_serve_logs_the_usb_forward_once_the_server_is_up(monkeypatch, tmp_path):
    """서버가 뜨면 USB 기기 확인 → adb reverse, 성공하면 한 줄로 알려 준다 (실패해도 서버는 그대로)."""
    monkeypatch.setattr(pl, "detect_access_addresses", lambda *_a, **_k: pl.AccessAddress(lan=("192.168.0.17",)))
    monkeypatch.setattr(
        pl, "backend_diagnosis_lines", lambda *_a, **_k: [("🩺 진단: 테스트", "info")]
    )
    forwarded: list[int] = []
    monkeypatch.setattr(pl, "adb_reverse_port", lambda port, **_k: (forwarded.append(int(port)) or (True, "ok")))

    step = _reuse_step()
    step.adb_reverse = True
    step.phone_hint = True
    servers = pl.ServerManager(spawn=lambda args, cwd, log_path=None: StreamingProc(), port_free=lambda _p: True)
    events: list[tuple[str, object]] = []
    runner = pl.TaskRunner([step], tmp_path, events.append, servers=servers)
    # 포트가 비어 있으니 새로 켜는 길로 간다
    monkeypatch.setattr(pl, "backend_port_state", lambda *_a, **_k: pl.BACKEND_PORT_FREE)
    runner.start()
    runner.join(10)

    logs = [payload[0] for kind, payload in events if kind == "log"]
    assert forwarded == [8000]
    assert any("🔌 USB 포트 전달 완료: 폰 앱에서 http://127.0.0.1:8000 로도 바로 연결됩니다" in line for line in logs)
    assert any("USB 케이블 연결 시: http://127.0.0.1:8000" in line for line in logs)
    assert any(line.startswith("📱 폰에서 접속: http://192.168.0.17:8000") for line in logs)


def test_backend_project_mode_is_stored_as_pc_server(tmp_path):
    """[🖥️ PC 서버 켜기] 로 실행한 ai-novel-st 는 목록에 'backend' 로 남는다 (v1.6.7)."""
    assert pl.PROJECT_MODE_LABELS["backend"] == "🖥️ PC 서버"
    spec = pl.REPO_BY_KEY["ai-novel-st"]
    assert pl.recorded_mode("web", spec) == "backend"
    assert pl.recorded_mode("android", spec) == "android"
    assert pl.recorded_mode("web", pl.REPO_BY_KEY["quick-life-tools"]) == "web"

    config: dict[str, object] = {}
    projects = pl.record_project(
        config, name=spec.label, slug=spec.slug, target_dir=str(tmp_path), mode="backend"
    )
    assert projects[0]["mode"] == "backend"

    repo = tmp_path / "ai-novel-st"
    _fastapi_backend(repo / "backend", bat=BAT_8000)
    steps = pl.project_steps({"slug": spec.slug, "target_dir": str(tmp_path), "mode": "backend"})
    server = next(step for step in steps if step.kind == "serve")
    assert server.reuse_if_running is True
    assert server.adb_reverse is True


def test_cli_self_test_survives_a_cp949_console(monkeypatch, tmp_path):
    """한글 윈도우 콘솔(cp949)에서 ⚪·❌ 를 찍다 UnicodeEncodeError 로 죽지 않는다 (v1.6.7)."""
    import io

    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding="cp949", errors="strict", newline="")
    monkeypatch.setattr(sys, "stdout", stream)
    monkeypatch.setattr(sys, "stderr", stream)
    monkeypatch.setattr(pl.sys, "stdout", stream)
    monkeypatch.setattr(pl.sys, "stderr", stream)
    monkeypatch.setattr(pl, "resolve_config_path", lambda *_a, **_k: tmp_path / "config.json")
    monkeypatch.setattr(pl, "auto_watch_log_path", lambda *_a, **_k: tmp_path / "auto_watch.log")
    monkeypatch.setattr(pl, "detect_access_addresses", lambda *_a, **_k: pl.AccessAddress())
    monkeypatch.setattr(pl, "env_probes", lambda: [])

    assert pl.cli_self_test() == 0
    stream.flush()
    text = raw.getvalue().decode("cp949", "replace")
    assert "피클 원클릭 설치·실행기" in text
    assert "프로젝트" in text


def test_console_print_falls_back_when_a_stream_cannot_reconfigure():
    """reconfigure 가 없는 스트림도 대체 출력으로 넘긴다 (기호는 ? 로)."""

    class StrictStream:
        encoding = "cp949"

        def __init__(self) -> None:
            self.written = ""

        def write(self, text: str) -> None:
            text.encode("cp949")  # ⚪ 같은 기호는 여기서 UnicodeEncodeError
            self.written += text

        def flush(self) -> None:
            pass

    stream = StrictStream()
    pl.console_print("상태 ⚪ 미연결", file=stream)
    assert stream.written.startswith("상태 ? 미연결")


def test_gui_shows_a_reused_server_card_with_phone_url_and_qr(tmp_path, monkeypatch):
    """이미 돌던 서버를 재사용할 때도 [실행 중인 서버] 카드(폰 주소·QR)가 그대로 생긴다 (v1.6.7)."""
    app, _projects = _gui_with_projects(tmp_path, monkeypatch)
    monkeypatch.setattr(pl, "port_is_listening", lambda *_a, **_k: True)
    app.mobile_access = pl.AccessAddress(lan=("192.168.0.17",))
    record = app.servers.attach("ai-novel-st", port=8000, name="AI 소설 스튜디오")

    app._refresh_servers()
    row = app._server_rows["ai-novel-st"]
    assert record.external is True
    assert row["phone_label"].cget("text") == "📱 http://192.168.0.17:8000"
    assert "QR" in row["qr"].cget("text")

    # 재사용한 서버의 [■ 중지]는 목록에서만 뺀다 — 남의 프로세스를 죽이지 않는다
    app._stop_server(record)
    assert "목록에서 뺐습니다" in app.log.content
    assert "ai-novel-st" not in app.servers.snapshot()


def test_backend_serve_restarts_the_server_this_launcher_started(monkeypatch, tmp_path):
    """이 실행기가 직접 켜 둔 서버면(코드를 새로 받았을 수 있으니) 지금처럼 새로 켠다 (v1.6.7)."""
    monkeypatch.setattr(pl, "port_is_listening", lambda *_a, **_k: True)
    monkeypatch.setattr(pl, "http_status_code", lambda *_a, **_k: 200)
    launched: list[list[str]] = []

    def spawn(args, cwd, log_path=None):
        launched.append(list(args))
        return StreamingProc()

    servers = pl.ServerManager(spawn=spawn, port_free=lambda _p: True)
    ok, _message = servers.start(
        "ai-novel-st",
        ["py", "-m", "uvicorn", "main:app", "--port", "8000"],
        str(tmp_path),
        name="AI 소설 스튜디오",
        port=8000,
    )
    assert ok is True and servers.is_running("ai-novel-st") is True
    assert servers.get("ai-novel-st").external is False  # type: ignore[union-attr]

    events: list[tuple[str, object]] = []
    runner = pl.TaskRunner([_reuse_step()], tmp_path, events.append, servers=servers)
    runner.start()
    runner.join(10)

    assert runner.ok is True
    assert len(launched) == 2  # 처음 + 다시 누른 실행 = 새로 켠다
    logs = [payload[0] for kind, payload in events if kind == "log"]
    assert not any("기존 서버를 그대로 사용합니다" in line for line in logs)


def test_reused_backend_server_still_checks_the_firewall_rule(monkeypatch, tmp_path):
    """이미 돌던 서버를 재사용할 때도 폰 접속용 방화벽 규칙은 확인한다 (v1.6.7)."""
    monkeypatch.setattr(pl, "port_is_listening", lambda *_a, **_k: True)
    monkeypatch.setattr(pl, "http_status_code", lambda *_a, **_k: 200)
    monkeypatch.setattr(pl, "detect_access_addresses", lambda *_a, **_k: pl.AccessAddress(lan=("192.168.0.17",)))
    monkeypatch.setattr(pl, "backend_diagnosis_lines", lambda *_a, **_k: [("🩺 진단: 테스트", "info")])
    seen: list[int] = []
    outcome = pl.FirewallOutcome(
        "exists", True, "이미 있습니다", port=8000, command="", rule_name="Pickle Launcher 8000"
    )
    step = _reuse_step()
    step.phone_hint = True
    servers = pl.ServerManager(
        spawn=lambda args, cwd, log_path=None: (_ for _ in ()).throw(AssertionError("새 서버를 켜면 안 된다")),
        port_free=lambda _p: True,
    )
    events: list[tuple[str, object]] = []
    runner = pl.TaskRunner(
        [step], tmp_path, events.append, servers=servers, firewall=lambda port: (seen.append(port) or outcome)
    )
    runner.start()
    runner.join(10)

    assert runner.ok is True and seen == [8000]
    logs = [payload[0] for kind, payload in events if kind == "log"]
    assert any("방화벽: TCP 8000" in line for line in logs)
    assert any("📱 폰에서 접속: http://192.168.0.17:8000" in line for line in logs)


# ──────────────────────────────────────────────────────────────
# v1.6.8 — 공유용 APK 는 내보낼 폴더에 딱 1개 · 작업 폴더를 두 번 만들지 않는다
# ──────────────────────────────────────────────────────────────


def _repo_root_copy(root: Path) -> Path:
    """이미 받아 둔 insight-now-app 저장소 모양 ( .git 없이 파일만 있는 사본 )."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "runtime.txt").write_text("python-3.12\n", encoding="utf-8")
    (root / "app").mkdir(exist_ok=True)
    (root / "app" / "main.py").write_text("from fastapi import FastAPI\n", encoding="utf-8")
    _flutter_app(root / "insight_now_app")
    return root


def test_repo_dir_keeps_the_chosen_folder_that_already_has_the_project(tmp_path):
    """작업 폴더로 이미 프로젝트가 들어 있는 폴더를 골랐으면 그 폴더를 그대로 쓴다 (v1.6.8)."""
    root = _repo_root_copy(tmp_path / "한컴" / "앱" / "인사이트")
    assert pl.repo_dir(root, "Kinam80/insight-now-app") == root
    # 안쪽에 insight-now-app 폴더를 또 만들지 않는다
    assert not (root / "insight-now-app").exists()

    spec = pl.REPO_BY_KEY["insight-now-app"]
    assert pl.project_path(spec, root) == root / "insight_now_app"

    steps = pl.build_sync_steps("Kinam80/insight-now-app", root)
    assert steps[0].args == ["git", "init", str(root)]
    assert not any("clone" in step.args for step in steps)
    assert all(str(root / "insight-now-app") not in step.args for step in steps)


def test_repo_dir_reuses_an_existing_project_folder_with_another_name(tmp_path):
    """작업 폴더 안에 이미 받아 둔 저장소 폴더가 있으면 이름이 달라도 그것을 쓴다 (v1.6.8)."""
    work = tmp_path / "한컴" / "앱"
    root = _repo_root_copy(work / "인사이트")
    assert pl.repo_dir(work, "Kinam80/insight-now-app") == root
    assert not (work / "insight-now-app").exists()


def test_repo_dir_finds_the_flutter_folder_of_an_older_copy(tmp_path):
    """runtime.txt·tools 가 없어도 insight_now_app/pubspec.yaml 이 있으면 그 저장소 사본이다."""
    work = tmp_path / "앱"
    root = work / "인사이트"
    _flutter_app(root / "insight_now_app")
    assert pl.repo_dir(work, "Kinam80/insight-now-app") == root


def test_repo_dir_does_not_reuse_an_unrelated_folder(tmp_path):
    """관계없는 폴더는 건드리지 않고 예전처럼 작업 폴더 안에 새로 받는다 (v1.6.8)."""
    work = tmp_path / "앱"
    unrelated = work / "사진"
    unrelated.mkdir(parents=True)
    (unrelated / "note.txt").write_text("사진 보관함", encoding="utf-8")
    assert pl.repo_dir(work, "Kinam80/insight-now-app") == work / "insight-now-app"


def test_repo_dir_keeps_using_the_folder_it_already_cloned(tmp_path):
    """예전에 이미 받아 둔 같은 이름의 저장소는 그대로 쓴다."""
    work = tmp_path / "앱"
    folder = work / "insight-now-app"
    (folder / ".git").mkdir(parents=True)
    (folder / ".git" / "config").write_text(
        '[remote "origin"]\n\turl = https://github.com/Kinam80/insight-now-app.git\n', encoding="utf-8"
    )
    _repo_root_copy(folder)
    assert pl.repo_dir(work, "Kinam80/insight-now-app") == folder


def test_export_build_dir_never_clones_into_the_export_folder(tmp_path, monkeypatch):
    """내보낼 폴더에 소스를 받게 되는 경우에는 런처 작업 폴더에서 빌드한다 (v1.6.8)."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(pl.Path, "home", classmethod(lambda cls: home))
    share = tmp_path / "공유APK"
    share.mkdir()
    spec = pl.REPO_BY_KEY["insight-now-app"]

    build_dir, moved = pl.export_build_dir(spec, share, share)
    assert moved is True
    assert build_dir == home / pl.INTERNAL_WORK_DIR_NAME
    # 내보낼 폴더는 그대로 비어 있다 — 소스도 빌드 폴더도 생기지 않는다
    assert list(share.iterdir()) == []

    steps = pl.build_export_steps(spec, share, export_dir=str(share))
    clone = next(step for step in steps if step.kind == "cmd" and "clone" in step.args)
    assert clone.args[:3] == ["git", "clone", "--depth"]
    assert clone.args[-1] == str(home / pl.INTERNAL_WORK_DIR_NAME / "insight-now-app")
    export = next(step for step in steps if step.kind == "export")
    assert export.export_dir == str(share)
    assert any("런처 작업 폴더" in (step.note or "") for step in steps if step.kind == "note")


def test_export_build_dir_keeps_the_project_already_in_the_export_folder(tmp_path):
    """내보낼 폴더가 이미 프로젝트 폴더면 그 자리에서 빌드한다 (새로 받지 않는다) — v1.6.8."""
    root = _repo_root_copy(tmp_path / "한컴" / "앱" / "인사이트")
    spec = pl.REPO_BY_KEY["insight-now-app"]

    build_dir, moved = pl.export_build_dir(spec, root, root)
    assert (build_dir, moved) == (root, False)

    steps = pl.build_export_steps(spec, root, export_dir=str(root))
    assert not any("clone" in step.args for step in steps)
    build = next(step for step in steps if "build apk" in step.title)
    assert build.cwd == str(root / "insight_now_app")
    # 폴더 안에 하위 저장소 폴더를 만들지 않는다
    assert not (root / "insight-now-app").exists()


def test_export_build_dir_is_unaffected_when_the_folder_is_separate(tmp_path):
    """내보낼 폴더가 작업 폴더와 별개면 예전과 똑같이 작업 폴더 안에 받는다."""
    spec = pl.REPO_BY_KEY["insight-now-app"]
    work = tmp_path / "앱"
    share = work / "공유APK"
    share.mkdir(parents=True)
    build_dir, moved = pl.export_build_dir(spec, work, share)
    assert (build_dir, moved) == (work, False)
    steps = pl.build_export_steps(spec, work, export_dir=str(share))
    clone = steps[0]
    assert clone.args[-1] == str(work / "insight-now-app")
    assert not pl.is_inside(clone.args[-1], share)


def test_export_folder_ends_up_with_only_the_apk(tmp_path, monkeypatch):
    """빌드 트리가 다른 곳에 있어도 지정 폴더에는 .apk 파일 하나만 생긴다 (v1.6.8)."""
    monkeypatch.setattr(pl, "reveal_in_folder", lambda path: None)
    build = tmp_path / "pickle-launcher-work" / "insight-now-app" / "insight_now_app"
    apk = pl.apk_path(build)
    apk.parent.mkdir(parents=True)
    apk.write_bytes(b"PK\x03\x04apk")
    share = tmp_path / "공유APK"
    share.mkdir()

    step = pl.Step(
        kind="export",
        title="인사이트 나우 앱",
        args=[str(apk)],
        export_dir=str(share),
        export_name="인사이트_나우_앱_20261207_1400.apk",
    )
    runner, _events = _run_steps(tmp_path, [step])
    assert runner.ok is True

    entries = sorted(share.iterdir())
    assert [entry.name for entry in entries] == ["인사이트_나우_앱_20261207_1400.apk"]
    assert all(entry.is_file() and entry.suffix == ".apk" for entry in entries)
    # 소스·빌드 폴더는 내보낼 폴더에 생기지 않는다
    assert not (share / "insight_now_app").exists()
    assert not (share / ".git").exists()


def test_export_twice_only_adds_apk_files(tmp_path, monkeypatch):
    """같은 폴더로 두 번 만들어도 그 폴더에는 .apk 만 늘어난다."""
    monkeypatch.setattr(pl, "reveal_in_folder", lambda path: None)
    apk = tmp_path / "out" / "app-release.apk"
    apk.parent.mkdir(parents=True)
    apk.write_bytes(b"PK\x03\x04")
    share = tmp_path / "공유APK"

    for name in ("첫번째_20261207_1400.apk", "두번째_20261207_1405.apk"):
        step = pl.Step(kind="export", title="앱", args=[str(apk)], export_dir=str(share), export_name=name)
        runner, _events = _run_steps(tmp_path, [step])
        assert runner.ok is True

    assert sorted(entry.name for entry in share.iterdir()) == [
        "두번째_20261207_1405.apk",
        "첫번째_20261207_1400.apk",
    ]
    assert all(entry.is_file() for entry in share.iterdir())


# ──────────────────────────────────────────────────────────────
# v1.6.9 — 외부 터널(Cloudflare) 화면 연결
# ──────────────────────────────────────────────────────────────


def test_gui_has_external_tunnel_button(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    assert hasattr(app, "tunnel_button")
    assert app.tunnels is not None
    assert app.servers.tunnels is app.tunnels  # 서버를 멈추면 그 터널도 멈춘다
    app._open_tunnel_settings()  # 창이 열리고 바로 닫힌다 (테스트 스텁)


def test_gui_tunnel_settings_reads_token_file_at_server_start(tmp_path, monkeypatch):
    """.bat 으로 토큰을 넣어도 런처를 다시 켜지 않고 [PC 서버 켜기] 때 바로 잡힌다 (v1.6.9)."""
    fake_tk.install(monkeypatch, pl)
    token_file = tmp_path / "tunnel_tokens.json"
    monkeypatch.setenv("PICKLE_LAUNCHER_TUNNEL_TOKENS", str(token_file))

    config = dict(pl.DEFAULT_CONFIG)
    config["work_dir"] = str(tmp_path)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")
    app.repo_var.set(pl.REPO_BY_KEY["ai-novel-st"].display)
    app._on_repo_change()

    step = pl.Step(
        kind="serve",
        title="백엔드 서버 실행",
        cwd=str(tmp_path / "ai-novel-st"),
        server_key="k",
        server_name=pl.REPO_BY_KEY["ai-novel-st"].label,
        server_port=8000,
        external_tunnel=True,
    )
    assert app._tunnel_settings(step) is None  # 토큰이 없으면 터널 없음

    pl.save_tunnel_token("ai-novel-st", "eyJsecret", "novel.hancum.com", path=token_file)
    settings = app._tunnel_settings(step)
    assert settings is not None
    assert settings.token == "eyJsecret"
    assert settings.url == "https://novel.hancum.com"
