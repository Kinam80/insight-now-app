"""pickle-launcher v1.6.16 — 원격 실행 결과가 PC 모달 창(먹통)을 띄우지 않는지 검사한다.

왜 필요한가 (v1.6.16 사고)
- 밖에서 폰 리모콘으로 [📦 APK 파일 만들기] 를 눌렀다가 빌드가 실패하자, 집 PC 화면에
  빨간 X 경고 창(`messagebox.showerror`)이 떴습니다.
- Tkinter `messagebox` 는 **모달**이라, PC 앞에 아무도 없으면 그 창은 영원히 떠 있고
  Tk 메인 스레드는 [확인]을 누를 때까지 `_drain_queue` 안에 붙잡힙니다.
  v1.6.15 까지는 다음 조회 예약(`root.after`)이 그 함수의 **맨 끝**에 있어서 예약 자체가
  되지 않았고, 그래서 이후 폰에서 보내는 어떤 요청([🔁 런처 다시 시작] 포함)도
  화면 스레드에 닿지 못해 전부 `시간 초과`가 났습니다.

검증 범위
- 폰(원격)·자동 감시에서 시작한 작업이 실패해도 `messagebox` 가 **한 번도** 불리지 않는지
- PC 에서 직접 누른 작업은 (그대로) 오류 창이 뜨는지 — 원격만 조용해야 한다
- 실행 시작 단계(`_launch_steps`·`_run_saved_project`)의 잠금·설정 오류도 조용한지
- 폰에서 누른 런처 업데이트·다시 시작의 실패도 조용한지
- 화면이 멈췄을 때 [🔁 런처 다시 시작] 이 화면 스레드 없이 강제로 다시 시작하는지
- `_drain_queue` 가 처리 **전에** 다음 조회를 예약해, 창이 떠 있어도 큐가 살아 있는지
- `messagebox` 호출이 화면 클래스(LauncherApp) 밖으로 새지 않는지 (정적 검사)
"""

from __future__ import annotations

import ast
import importlib.util
import queue
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.tests import fake_tk  # noqa: E402

MODULE_PATH = ROOT / "tools" / "pickle-launcher" / "pickle_launcher.py"

_spec = importlib.util.spec_from_file_location("pickle_launcher_remote_popup", MODULE_PATH)
assert _spec and _spec.loader
pl = importlib.util.module_from_spec(_spec)
sys.modules["pickle_launcher_remote_popup"] = pl
_spec.loader.exec_module(pl)

SLUG = "Kinam80/insight-now-app"


# ──────────────────────────────────────────────────────────────
# 도우미
# ──────────────────────────────────────────────────────────────


def make_config(**overrides) -> dict[str, object]:
    config = dict(pl.DEFAULT_CONFIG)
    config.update(overrides)
    return config


def make_app(tmp_path, monkeypatch, **overrides):
    popups = fake_tk.install(monkeypatch, pl)
    app = pl.LauncherApp(fake_tk.FakeRoot(), make_config(**overrides), tmp_path / "config.json")
    return app, popups


class FakeRunner:
    """진행 중(또는 끝난) 작업 흉내 — JobBoard 는 is_alive() 만 본다."""

    def __init__(self, alive: bool = True):
        self.alive = alive
        self.stopped = False

    def is_alive(self) -> bool:
        return self.alive

    def request_stop(self) -> None:
        self.stopped = True


def log_text(app) -> str:
    lines, _next = app.log_buffer.since(0, 500)
    parts: list[str] = []
    for item in lines:
        if isinstance(item, dict):
            parts.append(str(item.get("text") or ""))
        elif isinstance(item, (list, tuple)) and len(item) > 1:
            parts.append(str(item[1]))
        else:
            parts.append(str(item))
    return "\n".join(parts)


def status_text(app) -> str:
    return str(app.status_var.get())


# ──────────────────────────────────────────────────────────────
# 1. 작업 결과 콜백 — 원격은 조용히, PC 는 그대로 창
# ──────────────────────────────────────────────────────────────


def test_version_is_1_6_16_or_later():
    parts = [int(part) for part in pl.APP_VERSION.split(".")[:3]]
    assert parts >= [1, 6, 16], f"APP_VERSION={pl.APP_VERSION}"


def test_remote_job_failure_never_shows_messagebox(tmp_path, monkeypatch):
    app, popups = make_app(tmp_path, monkeypatch)
    key = "insight-now-app:" + str(tmp_path)
    app.jobs.start(key, "인사이트 나우", "📦 APK 파일 만들기", FakeRunner(), mode="export", remote=True)

    app._finish(False, "flutter build apk 실패 — Gradle 오류", key=key)

    assert popups.calls == [], f"원격 작업 실패에 모달 창이 떴습니다: {popups.calls}"
    text = log_text(app)
    assert "flutter build apk 실패" in text
    assert "PC 확인 창을 띄우지 않습니다" in text
    assert "실패" in status_text(app)


def test_remote_origin_survives_lost_job_object(tmp_path, monkeypatch):
    """작업 객체가 이미 사라져도(러너가 먼저 죽어 prune 된 경우) 출처를 기억한다."""
    app, popups = make_app(tmp_path, monkeypatch)
    key = "insight-now-app:" + str(tmp_path)
    app._remote_jobs[key] = True

    app._finish(False, "빌드 실패", key=key)

    assert popups.calls == []


def test_pc_job_failure_still_shows_error_popup(tmp_path, monkeypatch):
    app, popups = make_app(tmp_path, monkeypatch)
    key = "insight-now-app:" + str(tmp_path)
    app.jobs.start(key, "인사이트 나우", "📦 APK 파일 만들기", FakeRunner(), mode="export", remote=False)

    app._finish(False, "빌드 실패", key=key)

    assert popups.last == "error", "PC 에서 직접 누른 작업의 실패 창은 그대로 떠야 합니다"


def test_remote_job_success_shows_no_popup(tmp_path, monkeypatch):
    app, popups = make_app(tmp_path, monkeypatch)
    key = "insight-now-app:" + str(tmp_path)
    app.jobs.start(key, "인사이트 나우", "APK", FakeRunner(), remote=True)

    app._finish(True, "완료했습니다", key=key)

    assert popups.calls == []


def test_remote_requests_still_work_after_remote_failure(tmp_path, monkeypatch):
    """폰에서 시작한 작업이 실패한 직후에도 폰 요청이 계속 처리된다(먹통 재현 방지)."""
    app, popups = make_app(tmp_path, monkeypatch)
    key = "insight-now-app:" + str(tmp_path)
    app.jobs.start(key, "인사이트 나우", "📦 APK 파일 만들기", FakeRunner(), remote=True)

    app.queue.put(("done", (False, "빌드 실패"), key))
    app._drain_queue()
    assert popups.calls == []

    slot: dict[str, object] = {"event": threading.Event(), "result": None}
    app.queue.put(("remote_action", {"action": "watch_off", "project": "", "target": "", "slot": slot}))
    app._drain_queue()

    event = slot["event"]
    assert isinstance(event, threading.Event) and event.is_set(), "폰 요청이 화면 스레드에서 처리되지 않았습니다"
    assert slot["result"][0] is True  # type: ignore[index]


# ──────────────────────────────────────────────────────────────
# 2. 실행 시작 단계 — 잠금·설정 오류도 원격이면 조용히
# ──────────────────────────────────────────────────────────────


def test_launch_steps_lock_conflict_is_silent_when_quiet(tmp_path, monkeypatch):
    app, popups = make_app(tmp_path, monkeypatch)
    key = "insight-now-app:" + str(tmp_path)
    app.jobs.start(key, "인사이트 나우", "진행 중", FakeRunner(alive=True), remote=False)

    app._launch_steps([], tmp_path, "APK", key=key, quiet=True)

    assert popups.calls == [], "폰에서 시작한 작업의 잠금 안내가 팝업으로 떴습니다"
    assert "이미 진행 중" in log_text(app)


def test_launch_steps_lock_conflict_still_pops_up_on_pc(tmp_path, monkeypatch):
    app, popups = make_app(tmp_path, monkeypatch)
    key = "insight-now-app:" + str(tmp_path)
    app.jobs.start(key, "인사이트 나우", "진행 중", FakeRunner(alive=True), remote=False)

    app._launch_steps([], tmp_path, "APK", key=key, quiet=False)

    assert popups.last == "info"


def test_run_saved_project_error_is_silent_when_quiet(tmp_path, monkeypatch):
    app, popups = make_app(tmp_path, monkeypatch)

    def boom(*args, **kwargs):
        raise pl.LauncherError("이 프로젝트에서는 APK 를 만들 수 없습니다")

    monkeypatch.setattr(pl, "project_steps", boom)
    entry = {"name": "인사이트 나우", "slug": SLUG, "target_dir": str(tmp_path), "mode": "export"}

    ok, message = app._run_saved_project(entry, mode="export", quiet=True)

    assert ok is False and "APK" in message
    assert popups.calls == [], "폰에서 누른 실행의 준비 오류가 팝업으로 떴습니다"
    assert "APK" in log_text(app)


def test_run_saved_project_error_still_pops_up_on_pc(tmp_path, monkeypatch):
    app, popups = make_app(tmp_path, monkeypatch)

    def boom(*args, **kwargs):
        raise pl.LauncherError("이 프로젝트에서는 APK 를 만들 수 없습니다")

    monkeypatch.setattr(pl, "project_steps", boom)
    entry = {"name": "인사이트 나우", "slug": SLUG, "target_dir": str(tmp_path), "mode": "export"}

    ok, _message = app._run_saved_project(entry, mode="export", quiet=False)

    assert ok is False
    assert popups.last == "warning"


def test_remote_export_marks_job_origin(tmp_path, monkeypatch):
    """폰에서 시작한 APK 작업은 Job.remote 로 표시되어 결과 콜백이 팝업을 건너뛴다."""
    app, _popups = make_app(tmp_path, monkeypatch)
    started: dict[str, object] = {}

    def fake_launch(steps, work_dir, title, *, extra=(), spec=None, mode="", record=False, key="", quiet=False):
        started["quiet"] = quiet
        started["key"] = key

    monkeypatch.setattr(app, "_launch_steps", fake_launch)
    entry = {"name": "인사이트 나우", "slug": SLUG, "target_dir": str(tmp_path), "mode": "export"}

    ok, _message = app._run_saved_project(entry, mode="export", quiet=True)

    assert ok is True
    assert started["quiet"] is True


# ──────────────────────────────────────────────────────────────
# 3. 폰에서 누른 업데이트·다시 시작 — 실패도 조용히
# ──────────────────────────────────────────────────────────────


def test_phone_update_install_failure_is_silent(tmp_path, monkeypatch):
    app, popups = make_app(tmp_path, monkeypatch)

    def boom(*args, **kwargs):
        raise pl.LauncherError("파일을 바꾸지 못했습니다")

    monkeypatch.setattr(pl, "install_launcher_update", boom)
    result = pl.LauncherUpdate(current="1.6.15", remote="1.6.16", files={}, method="git")

    app._install_update(result, ask_restart=False, remote_restart=True, remote=True)

    assert popups.calls == [], "폰에서 누른 업데이트의 실패가 팝업으로 떴습니다"
    assert "바꾸지 못했습니다" in log_text(app)


def test_pc_update_install_failure_still_pops_up(tmp_path, monkeypatch):
    app, popups = make_app(tmp_path, monkeypatch)

    def boom(*args, **kwargs):
        raise pl.LauncherError("파일을 바꾸지 못했습니다")

    monkeypatch.setattr(pl, "install_launcher_update", boom)
    result = pl.LauncherUpdate(current="1.6.15", remote="1.6.16", files={}, method="git")

    app._install_update(result, ask_restart=False, remote=False)

    assert popups.last == "error"


def test_phone_restart_failure_is_silent(tmp_path, monkeypatch):
    app, popups = make_app(tmp_path, monkeypatch)

    def boom(*args, **kwargs):
        raise OSError("python.exe 를 찾을 수 없습니다")

    monkeypatch.setattr(pl.subprocess, "Popen", boom)

    app._restart_launcher(tmp_path, quiet=True)

    assert popups.calls == [], "폰에서 요청한 다시 시작의 실패가 팝업으로 떴습니다"
    assert "다시 시작하지 못했습니다" in log_text(app)


# ──────────────────────────────────────────────────────────────
# 4. 화면이 멈췄을 때 — 화면 스레드 없이 강제 다시 시작
# ──────────────────────────────────────────────────────────────


class FakeBridgeApp:
    """LauncherRemoteBridge 가 보는 부분만 흉내 낸 앱 (화면 없음)."""

    def __init__(self, stuck: bool):
        self._ui_thread = -1  # 부른 쪽(테스트 스레드)과 다르게 둔다 → 큐 경로를 탄다
        self.queue: queue.Queue = queue.Queue()
        self._closing = False
        self.stuck = stuck
        self.emergency_calls: list[float] = []

    def ui_unresponsive(self, limit: float) -> bool:
        return self.stuck

    def schedule_emergency_restart(self, limit: float):
        self.emergency_calls.append(limit)
        return True, "PC 화면이 응답하지 않아 강제로 다시 시작합니다"


def test_phone_restart_is_forced_when_screen_is_stuck():
    app = FakeBridgeApp(stuck=True)
    app.queue.put = lambda item: None  # 아무도 꺼내 가지 않는(멈춘) 화면
    bridge = pl.LauncherRemoteBridge(app, wait_timeout=0.15)

    ok, message = bridge.perform("restart")

    assert ok is True
    assert "강제로 다시 시작" in message
    assert app.emergency_calls == [0.5]  # wait_timeout 은 최소 0.5초로 맞춰진다


def test_phone_restart_times_out_normally_when_screen_alive():
    app = FakeBridgeApp(stuck=False)
    app.queue.put = lambda item: None
    bridge = pl.LauncherRemoteBridge(app, wait_timeout=0.15)

    ok, message = bridge.perform("restart")

    assert ok is False
    assert "시간 초과" in message
    assert app.emergency_calls == []


def test_emergency_restart_spawns_new_launcher_and_exits(tmp_path, monkeypatch):
    app, popups = make_app(tmp_path, monkeypatch)
    calls: list[dict] = []
    exits: list[int] = []

    monkeypatch.setattr(pl.subprocess, "Popen", lambda args, **kwargs: calls.append({"args": args, **kwargs}))
    monkeypatch.setattr(app, "_exit_process", lambda code=0: exits.append(code))

    ok = app.emergency_restart(tmp_path)

    assert ok is True
    assert len(calls) == 1
    assert calls[0]["args"] == pl.relaunch_args(tmp_path)
    assert exits == [0], "새 실행기를 띄운 뒤 이 프로세스는 끝나야 합니다"
    assert popups.calls == [], "화면 스레드 없이 도는 길에는 팝업이 있으면 안 됩니다"
    rescue = tmp_path / "launcher-rescue.log"
    assert rescue.exists() and "강제로 다시 시작" in rescue.read_text(encoding="utf-8")


def test_emergency_restart_reports_failure_without_exiting(tmp_path, monkeypatch):
    app, _popups = make_app(tmp_path, monkeypatch)
    exits: list[int] = []

    def boom(*args, **kwargs):
        raise OSError("실행기를 다시 띄우지 못했습니다")

    monkeypatch.setattr(pl.subprocess, "Popen", boom)
    monkeypatch.setattr(app, "_exit_process", lambda code=0: exits.append(code))

    ok = app.emergency_restart(tmp_path)

    assert ok is False
    assert exits == []
    assert app._emergency_restart_scheduled is False
    assert "다시 띄우지 못했습니다" in (tmp_path / "launcher-rescue.log").read_text(encoding="utf-8")


def test_ui_unresponsive_uses_drain_heartbeat(tmp_path, monkeypatch):
    app, _popups = make_app(tmp_path, monkeypatch)

    app._ui_beat = time.monotonic()
    assert app.ui_unresponsive(5.0) is False

    app._ui_beat = time.monotonic() - 30.0
    assert app.ui_unresponsive(5.0) is True


# ──────────────────────────────────────────────────────────────
# 5. 큐 조회가 모달 창에 막혀도 살아 있는지
# ──────────────────────────────────────────────────────────────


def test_drain_queue_schedules_next_poll_before_handling(tmp_path, monkeypatch):
    app, _popups = make_app(tmp_path, monkeypatch)
    seen: list[str] = []

    app._drain_queue()

    assert app._poll_after_id is not None, "다음 조회가 예약되지 않았습니다"
    # 처리 도중(모달 창의 중첩 루프처럼) 다시 들어와도 두 번 처리하지 않는다
    app.queue.put(("log", ("첫 줄", "plain")))
    app.queue.put(("log", ("둘째 줄", "plain")))
    original_append = app._append

    def append_and_reenter(text, tag="plain"):
        seen.append(str(text))
        original_append(text, tag)
        app._drain_queue()  # 창이 떠 있는 동안 타이머가 다시 부른 상황

    monkeypatch.setattr(app, "_append", append_and_reenter)
    app._drain_queue()

    assert seen == ["첫 줄", "둘째 줄"], "중첩 호출이 같은 큐를 두 번 처리했습니다"


def test_reentrant_drain_does_not_refresh_heartbeat(tmp_path, monkeypatch):
    """창에 막혀 있으면 화면 생존 표시가 멈춰야 긴급 다시 시작이 판단할 수 있다."""
    app, _popups = make_app(tmp_path, monkeypatch)
    app._draining = True
    app._ui_beat = time.monotonic() - 30.0

    app._drain_queue()

    assert time.monotonic() - app._ui_beat > 20.0
    app._draining = False


# ──────────────────────────────────────────────────────────────
# 6. 자동 감시 — 실패해도 팝업 없음
# ──────────────────────────────────────────────────────────────


def test_auto_watch_failure_path_has_no_popup(tmp_path, monkeypatch):
    app, popups = make_app(tmp_path, monkeypatch)
    target = pl.WatchTarget(spec=pl.REPOS[0], repo=tmp_path, project=tmp_path)

    def failing_runner(args, **kwargs):
        return pl.CommandResult(args=tuple(args), returncode=128, output="fatal: could not read from remote")

    watcher = pl.AutoWatcher(lambda: [target], runner=failing_runner)
    result = watcher.tick()

    assert result.failed, "실패 회전을 만들어야 검사가 의미 있다"
    app._apply_watch_result(result)

    assert popups.calls == [], "자동 감시 실패가 PC 팝업을 띄웠습니다"


# ──────────────────────────────────────────────────────────────
# 7. 정적 검사 — messagebox 는 화면 코드 안에서만
# ──────────────────────────────────────────────────────────────


def _class_ranges(tree) -> list[tuple[int, int, str]]:
    ranges = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            ranges.append((node.lineno, node.end_lineno or node.lineno, node.name))
    return ranges


def test_messagebox_calls_stay_inside_launcher_app():
    tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
    classes = _class_ranges(tree)
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == "messagebox"):
            continue
        owner = ""
        for start, end, name in classes:
            if start <= node.lineno <= end:
                owner = name
                break
        if owner != "LauncherApp":
            offenders.append((node.lineno, owner or "(모듈 함수)"))
    assert offenders == [], f"화면 밖(원격·자동 감시) 경로에 팝업이 있습니다: {offenders}"


def test_remote_and_watch_paths_never_import_messagebox():
    """원격·자동 감시 로직(_remote·_watch·perform)은 messagebox 를 쓰지 않는다."""
    tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
    suspects: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        if not (
            node.name.startswith("_watch")
            or node.name.startswith("handle_remote")
            or node.name.startswith("_remote")
            or node.name == "perform"
            or node.name.startswith("_apply_watch")
            or node.name.startswith("_handle_remote")
        ):
            continue
        for inner in ast.walk(node):
            if isinstance(inner, ast.Attribute) and inner.attr in {
                "showinfo",
                "showwarning",
                "showerror",
                "askyesno",
            }:
                if isinstance(inner.value, ast.Name) and inner.value.id == "messagebox":
                    suspects.append(f"{node.name}:{inner.lineno}")
    assert suspects == [], f"원격·자동 감시 함수 안에 팝업 호출이 있습니다: {suspects}"
