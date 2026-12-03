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
import sys
from pathlib import Path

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


def test_sync_pulls_when_repo_exists(tmp_path):
    (tmp_path / "insight-now-app" / ".git").mkdir(parents=True)
    steps = pl.build_sync_steps("Kinam80/insight-now-app", tmp_path)
    assert steps[0].args == ["git", "-C", str(tmp_path / "insight-now-app"), "pull", "--ff-only"]


def test_sync_refuses_non_git_non_empty_folder(tmp_path):
    folder = tmp_path / "insight-now-app"
    folder.mkdir()
    (folder / "메모.txt").write_text("사용자 파일", encoding="utf-8")
    with pytest.raises(pl.LauncherError) as excinfo:
        pl.build_sync_steps("Kinam80/insight-now-app", tmp_path)
    assert "Git 저장소가 아닙니다" in str(excinfo.value)


def test_sync_allows_empty_existing_folder(tmp_path):
    (tmp_path / "insight-now-app").mkdir()
    steps = pl.build_sync_steps("Kinam80/insight-now-app", tmp_path)
    assert steps[0].args[0] == "git" and steps[0].args[1] == "clone"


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
    assert dev.args == ["npm", "run", "dev"]
    assert dev.url_after == "http://localhost:5173"
    assert dev.delay > 0
    assert steps.index(install) < steps.index(dev)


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


def test_prepare_command_wraps_batch_files_on_windows():
    args = pl.prepare_command(
        ["flutter", "build", "apk", "--release"],
        os_name="nt",
        which=lambda name: r"C:\flutter\bin\flutter.bat",
    )
    assert args[0].lower() == "cmd.exe"
    assert args[1:4] == ["/d", "/s", "/c"]
    assert "flutter.bat" in args[4]
    assert "build apk --release" in args[4]


def test_prepare_command_uses_full_exe_path_on_windows():
    args = pl.prepare_command(["git", "status"], os_name="nt", which=lambda name: r"C:\Program Files\Git\cmd\git.exe")
    assert args == [r"C:\Program Files\Git\cmd\git.exe", "status"]


def test_prepare_command_passthrough_on_posix():
    args = pl.prepare_command(["git", "status"], os_name="posix", which=lambda name: "/usr/bin/git")
    assert args == ["git", "status"]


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

    # 직접 입력한 저장소는 APK 설치를 막고 안내한다.
    app.repo_var.set(pl.CUSTOM_REPO_LABEL)
    app._on_repo_change()
    app.custom_var.set("Kinam80/insight-now-app")
    app._start("android")
    assert popups.last == "info"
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
