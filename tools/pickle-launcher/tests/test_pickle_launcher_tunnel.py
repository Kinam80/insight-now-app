"""pickle-launcher v1.6.9 — 외부 터널(Cloudflare Named Tunnel) 테스트.

`tests/test_pickle_launcher_office.py` 와 같은 모듈을 불러오되 파일 이름이 겹치면
pytest 가 같은 모듈로 착각하므로 이 파일은 `test_pickle_launcher_tunnel.py` 로 둔다.

검증 범위
- 터널 설정 파일 고정 경로(%USERPROFILE%\\.pickle-launcher\\tunnel_tokens.json)와 읽기 순서
- JSON 해석(projects·ports·이름→토큰)과 서버 매칭(저장소·이름·포트·폴더)
- cloudflared 명령 순서(--metrics·--loglevel 이 run **앞**)와 토큰 은닉(TUNNEL_TOKEN 환경변수)
- cloudflared 자동 다운로드·캐시·손상 파일 거절
- TunnelManager 시작/로그/연결 성공/중지, 실패해도 로컬 서버는 그대로
- 서버를 멈추면 그 서버의 터널도 함께 멈춘다(ServerManager 연동)
- TaskRunner 가 백엔드 서버를 켠 뒤 터널을 붙인다
"""

from __future__ import annotations

import importlib.util
import json
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MODULE_PATH = ROOT / "tools" / "pickle-launcher" / "pickle_launcher.py"

_spec = importlib.util.spec_from_file_location("pickle_launcher_tunnel", MODULE_PATH)
assert _spec and _spec.loader
pl = importlib.util.module_from_spec(_spec)
sys.modules["pickle_launcher_tunnel"] = pl
_spec.loader.exec_module(pl)


# ──────────────────────────────────────────────────────────────
# 도우미
# ──────────────────────────────────────────────────────────────


class FakeTunnelProc:
    """cloudflared 대신 쓰는 가짜 프로세스 — 정해 둔 줄을 출력하고 종료 여부를 흉내 낸다."""

    def __init__(self, lines: tuple[str, ...] = (), exit_code: int | None = None):
        self.pid = 999_999  # 실제 프로세스가 아니다 → kill_tree 가 OSError 받고 terminate 로 넘어간다
        self.exit_code = exit_code
        self.killed = False
        self.stdout = iter([line + "\n" for line in lines])

    def poll(self):
        if self.killed:
            return self.exit_code if self.exit_code is not None else 0
        return self.exit_code

    def terminate(self):
        self.killed = True

    def wait(self, timeout=None):
        self.killed = True
        return 0

    def kill(self):
        self.killed = True


def wait_for(predicate, timeout: float = 3.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


def tokens_file(tmp_path: Path, payload: object) -> Path:
    path = tmp_path / "tunnel_tokens.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


# ──────────────────────────────────────────────────────────────
# 1. 버전 · 설정 경로
# ──────────────────────────────────────────────────────────────


def test_version_is_1_6_16():
    assert pl.APP_VERSION == "1.6.16"


def test_tunnel_paths_are_fixed_under_user_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("USERPROFILE", raising=False)
    monkeypatch.delenv("PICKLE_LAUNCHER_HOME", raising=False)
    monkeypatch.delenv("PICKLE_LAUNCHER_TUNNEL_TOKENS", raising=False)

    assert pl.tunnel_home_dir() == tmp_path / ".pickle-launcher"
    assert pl.tunnel_tokens_path() == tmp_path / ".pickle-launcher" / "tunnel_tokens.json"
    assert pl.cloudflared_local_path() == tmp_path / ".pickle-launcher" / "bin" / pl.cloudflared_binary_name()
    # .bat 이 쓸 경로에는 폴더를 만들어 두지 않아도 되고, 경로 문자열은 그대로 고정이다
    assert pl.tunnel_tokens_path().name == "tunnel_tokens.json"


def test_tunnel_path_env_overrides(tmp_path, monkeypatch):
    custom_home = tmp_path / "custom-home"
    monkeypatch.setenv("PICKLE_LAUNCHER_HOME", str(custom_home))
    monkeypatch.delenv("PICKLE_LAUNCHER_TUNNEL_TOKENS", raising=False)
    assert pl.tunnel_tokens_path() == custom_home / "tunnel_tokens.json"

    custom_file = tmp_path / "elsewhere" / "tokens.json"
    monkeypatch.setenv("PICKLE_LAUNCHER_TUNNEL_TOKENS", str(custom_file))
    assert pl.tunnel_tokens_path() == custom_file


def test_tunnel_tokens_paths_include_config_dir(tmp_path):
    paths = pl.tunnel_tokens_paths(tmp_path / "config.json")
    assert paths[0] == pl.tunnel_tokens_path()
    assert paths[1] == tmp_path / "tunnel_tokens.json"


# ──────────────────────────────────────────────────────────────
# 2. JSON 해석 · 서버 매칭
# ──────────────────────────────────────────────────────────────


def test_parse_projects_ports_and_flat_forms():
    data = {
        "projects": {"ai-novel-st": {"token": "eyJaaa", "url": "novel.hancum.com"}},
        "ports": {"8000": {"token": "eyJbbb"}},
        "office-server": "eyJccc",
        "comment": "사람이 읽는 설명",
    }
    entries = pl.parse_tunnel_tokens(data)
    assert entries["ai-novel-st"] == {"token": "eyJaaa", "url": "https://novel.hancum.com"}
    assert entries["8000"] == {"token": "eyJbbb", "url": ""}
    assert entries["office-server"] == {"token": "eyJccc", "url": ""}
    assert "comment" not in entries


def test_parse_ignores_entries_without_token():
    entries = pl.parse_tunnel_tokens({"projects": {"a": {"url": "https://a.example.com"}, "b": {"token": ""}}})
    assert entries == {}


def test_normalize_tunnel_url():
    assert pl.normalize_tunnel_url("novel.hancum.com") == "https://novel.hancum.com"
    assert pl.normalize_tunnel_url("https://novel.hancum.com/") == "https://novel.hancum.com"
    assert pl.normalize_tunnel_url("  ") == ""


def test_lookup_by_slug_label_port_and_folder():
    tokens = pl.parse_tunnel_tokens({"projects": {"ai-novel-st": {"token": "t", "url": "novel.hancum.com"}}})

    by_slug = pl.tunnel_settings_for(slug="Kinam80/ai-novel-st", tokens=tokens)
    assert by_slug is not None and by_slug.token == "t" and by_slug.url == "https://novel.hancum.com"

    by_label_key = pl.tunnel_settings_for(name="ai-novel-st", tokens=tokens)
    assert by_label_key is not None

    by_folder = pl.tunnel_settings_for(folder=r"C:\dev\ai-novel-st", tokens=tokens)
    assert by_folder is not None

    by_port_tokens = pl.parse_tunnel_tokens({"ports": {"8000": {"token": "p9"}}})
    by_port = pl.tunnel_settings_for(port=8000, tokens=by_port_tokens)
    assert by_port is not None and by_port.token == "p9"


def test_lookup_returns_none_when_nothing_matches():
    tokens = pl.parse_tunnel_tokens({"projects": {"other-project": {"token": "x"}}})
    assert pl.tunnel_settings_for(slug="Kinam80/ai-novel-st", port=8000, tokens=tokens) is None
    assert pl.tunnel_settings_for(slug="Kinam80/ai-novel-st", tokens={}) is None


def test_lookup_keys_order_prefers_slug():
    keys = pl.tunnel_lookup_keys(slug="Kinam80/ai-novel-st", name="AI 소설 스튜디오", port=8000)
    assert keys[0] == "kinam80/ai-novel-st"
    assert "ai-novel-st" in keys
    assert keys[-3:] == ["8000", "port:8000", ":8000"]


def test_load_prefers_canonical_file_over_config_dir(tmp_path, monkeypatch):
    canonical = tmp_path / "home" / ".pickle-launcher"
    canonical.mkdir(parents=True)
    canonical_file = canonical / "tunnel_tokens.json"
    canonical_file.write_text(
        json.dumps({"projects": {"ai-novel-st": {"token": "canonical"}}}), encoding="utf-8"
    )
    monkeypatch.setenv("PICKLE_LAUNCHER_TUNNEL_TOKENS", str(canonical_file))
    sidecar = tmp_path / "tunnel_tokens.json"
    sidecar.write_text(json.dumps({"projects": {"ai-novel-st": {"token": "sidecar"}, "other": {"token": "o"}}}), encoding="utf-8")

    merged = pl.load_tunnel_tokens(config_path=tmp_path / "config.json")
    assert merged["ai-novel-st"]["token"] == "canonical"  # 앞 파일이 이긴다
    assert merged["other"]["token"] == "o"


def test_config_json_tunnels_key_is_supported(tmp_path):
    config = {"tunnels": {"projects": {"ai-novel-st": {"token": "from-config"}}}}
    settings = pl.tunnel_settings_for(slug="Kinam80/ai-novel-st", tokens={}, config=config)
    assert settings is not None and settings.token == "from-config"


def test_save_tunnel_token_writes_and_clears(tmp_path):
    target = tmp_path / "nested" / "tunnel_tokens.json"
    path = pl.save_tunnel_token("ai-novel-st", "eyJsecret", "novel.hancum.com", path=target)
    assert path == target
    data = json.loads(target.read_text(encoding="utf-8"))
    assert data["projects"]["ai-novel-st"] == {"token": "eyJsecret", "url": "https://novel.hancum.com"}
    assert target.stat().st_mode & 0o777 == 0o600  # 토큰 파일은 소유자만 읽는다

    pl.save_tunnel_token("ai-novel-st", "", path=target)
    data = json.loads(target.read_text(encoding="utf-8"))
    assert "ai-novel-st" not in data["projects"]


def test_summary_lines_never_print_the_token(tmp_path):
    target = tokens_file(tmp_path, {"projects": {"ai-novel-st": {"token": "eyJsupersecret", "url": "novel.hancum.com"}}})
    text = "\n".join(pl.tunnel_summary_lines(target))
    assert "eyJsupersecret" not in text
    assert "ai-novel-st" in text and "https://novel.hancum.com" in text


# ──────────────────────────────────────────────────────────────
# 3. cloudflared 명령 · 토큰 은닉
# ──────────────────────────────────────────────────────────────


def test_build_tunnel_command_puts_flags_before_run():
    command = pl.build_tunnel_command(r"C:\Users\me\.pickle-launcher\bin\cloudflared.exe")
    assert command == [
        r"C:\Users\me\.pickle-launcher\bin\cloudflared.exe",
        "tunnel",
        "--no-autoupdate",
        "--metrics",
        "127.0.0.1:0",
        "--loglevel",
        "info",
        "run",
    ]
    assert command.index("run") == len(command) - 1  # run 은 반드시 맨 끝
    assert command.index("--metrics") < command.index("run")
    assert command.index("--loglevel") < command.index("run")


def test_build_tunnel_command_with_protocol():
    command = pl.build_tunnel_command("cloudflared", protocol="http2")
    assert command[:5] == ["cloudflared", "tunnel", "--no-autoupdate", "--metrics", "127.0.0.1:0"]
    assert "--protocol" in command and command[command.index("--protocol") + 1] == "http2"
    assert command.index("--protocol") < command.index("run")
    assert command[-1] == "run"


def test_tunnel_env_carries_token_and_hides_it_from_command():
    secret = "eyJhIjoiNDA5NWRkIn0.secret"
    env = pl.tunnel_env(secret)
    assert env["TUNNEL_TOKEN"] == secret
    assert env["NO_COLOR"] == "1"
    command = pl.build_tunnel_command("cloudflared")
    assert secret not in " ".join(command)


def test_redact_tunnel_token():
    secret = "eyJverysecret"
    assert pl.redact_tunnel_token(f"token={secret} ok", secret) == "token=*** ok"
    assert pl.redact_tunnel_token("그대로", "") == "그대로"


# ──────────────────────────────────────────────────────────────
# 4. cloudflared 내려받기
# ──────────────────────────────────────────────────────────────


def test_cloudflared_asset_name():
    assert pl.cloudflared_asset_name("Windows", "AMD64") == "cloudflared-windows-amd64.exe"
    assert pl.cloudflared_asset_name("Windows", "x86") == "cloudflared-windows-386.exe"
    assert pl.cloudflared_asset_name("Linux", "aarch64") == "cloudflared-linux-arm64"
    assert pl.cloudflared_asset_name("Darwin", "arm64") is None


def test_ensure_cloudflared_downloads_once(tmp_path):
    calls: list[str] = []

    def opener(url: str) -> bytes:
        calls.append(url)
        return b"MZ" + b"\0" * 1_200_000

    binary = pl.ensure_cloudflared(
        tmp_path / "bin", opener=opener, os_name="nt", asset="cloudflared-windows-amd64.exe"
    )
    assert binary == tmp_path / "bin" / "cloudflared.exe"
    assert binary.stat().st_size > pl.CLOUDFLARED_MIN_BYTES
    assert calls == [pl.CLOUDFLARED_RELEASE_BASE + "/cloudflared-windows-amd64.exe"]

    again = pl.ensure_cloudflared(tmp_path / "bin", opener=opener, os_name="nt")
    assert again == binary
    assert len(calls) == 1  # 두 번째는 이미 받은 파일을 그대로 쓴다


def test_ensure_cloudflared_rejects_small_download(tmp_path):
    with pytest.raises(pl.LauncherError):
        pl.ensure_cloudflared(tmp_path / "bin", opener=lambda url: b"tiny", os_name="nt", asset="x.exe")


def test_ensure_cloudflared_without_download_is_an_error(tmp_path):
    with pytest.raises(pl.LauncherError):
        pl.ensure_cloudflared(tmp_path / "bin", download=False, os_name="nt")


# ──────────────────────────────────────────────────────────────
# 5. TunnelManager
# ──────────────────────────────────────────────────────────────


def make_manager(tmp_path, logs, lines=("INF Registered tunnel connection connIndex=0",), proc=None):
    spawned: list[dict[str, object]] = []

    def spawn(args, cwd, env):
        spawned.append({"args": list(args), "cwd": str(cwd), "env": dict(env)})
        return proc if proc is not None else FakeTunnelProc(lines)

    manager = pl.TunnelManager(
        spawn=spawn,
        ensure=lambda *a, **k: tmp_path / "bin" / "cloudflared.exe",
        log=lambda text, style: logs.append((text, style)),
        binary_dir=tmp_path / "bin",
    )
    return manager, spawned


def test_tunnel_manager_starts_with_token_env(tmp_path):
    logs: list[tuple[str, str]] = []
    manager, spawned = make_manager(tmp_path, logs)

    ok, message = manager.start(
        "ai-novel-st", token="eyJsecret", url="novel.hancum.com", name="AI 소설 스튜디오", port=8000
    )

    assert ok is True
    assert manager.is_running("ai-novel-st") is True
    assert manager.url_of("ai-novel-st") == "https://novel.hancum.com"
    assert len(spawned) == 1
    assert spawned[0]["env"]["TUNNEL_TOKEN"] == "eyJsecret"
    assert "eyJsecret" not in " ".join(spawned[0]["args"])  # 토큰은 명령줄에 없다
    assert spawned[0]["args"][-1] == "run"

    # 로그: 시작 안내 + 연결 성공
    assert wait_for(lambda: any("연결 성공" in text for text, _ in logs))
    assert any(text == "🌐 외부 터널 시작 중: https://novel.hancum.com" for text, _ in logs)
    assert any("https://novel.hancum.com" in text and "연결 성공" in text for text, _ in logs)

    manager.stop_all()
    assert manager.is_running("ai-novel-st") is False


def test_tunnel_manager_skips_without_token(tmp_path):
    logs: list[tuple[str, str]] = []
    manager, spawned = make_manager(tmp_path, logs)
    ok, message = manager.start("k", token="  ", url="novel.hancum.com")
    assert ok is False
    assert "토큰" in message
    assert spawned == []
    assert logs == []


def test_tunnel_manager_keeps_server_when_binary_missing(tmp_path):
    logs: list[tuple[str, str]] = []
    spawned: list[list[str]] = []

    def boom(*_a, **_k):
        raise pl.LauncherError("내려받기 실패")

    manager = pl.TunnelManager(
        spawn=lambda args, cwd, env: spawned.append(list(args)),
        ensure=boom,
        log=lambda text, style: logs.append((text, style)),
        binary_dir=tmp_path / "bin",
    )
    ok, message = manager.start("k", token="eyJ", url="novel.hancum.com")

    assert ok is False
    assert spawned == []  # cloudflared 를 띄우지 않는다 (로컬 서버는 계속 실행)
    assert any("로컬 서버는 그대로" in text for text, _ in logs)
    assert manager.is_running("k") is False


def test_tunnel_manager_stop_kills_process(tmp_path):
    logs: list[tuple[str, str]] = []
    proc = FakeTunnelProc()
    manager, _ = make_manager(tmp_path, logs, proc=proc)
    manager.start("k", token="eyJ", url="novel.hancum.com")
    assert manager.is_running("k") is True

    manager.stop("k")

    assert proc.killed is True
    assert manager.get("k") is None
    assert any("외부 터널을 멈췄습니다" in text for text, _ in logs)
    # 직접 멈춘 것을 '오류(종료 코드 -15)'로 경고하지 않는다
    time.sleep(0.6)
    assert not any("종료되었습니다" in text for text, _ in logs)


def test_tunnel_manager_reports_unexpected_exit(tmp_path):
    logs: list[tuple[str, str]] = []
    proc = FakeTunnelProc(lines=("ERR failed to connect",), exit_code=1)
    manager, _ = make_manager(tmp_path, logs, proc=proc)
    manager.start("k", token="eyJ", url="novel.hancum.com")

    assert wait_for(lambda: any("종료되었습니다" in text for text, _ in logs))


def test_tunnel_manager_start_replaces_previous_tunnel(tmp_path):
    logs: list[tuple[str, str]] = []
    manager, spawned = make_manager(tmp_path, logs)
    manager.start("k", token="first", url="novel.hancum.com")
    first = manager.get("k")
    manager.start("k", token="second", url="novel.hancum.com")
    second = manager.get("k")
    assert first is not None and second is not None and first is not second
    assert first.proc.killed is True
    assert len(spawned) == 2
    manager.stop_all()


def test_tunnel_log_file_is_written(tmp_path):
    logs: list[tuple[str, str]] = []
    log_path = tmp_path / "logs" / "tunnel-ai-novel-st.log"
    manager, _ = make_manager(tmp_path, logs)
    manager.start("k", token="eyJ", url="novel.hancum.com", log_path=log_path)
    assert wait_for(lambda: log_path.is_file() and "Registered tunnel connection" in log_path.read_text(encoding="utf-8"))
    manager.stop_all()


# ──────────────────────────────────────────────────────────────
# 6. 서버 중지 → 터널 중지 (ServerManager 연동)
# ──────────────────────────────────────────────────────────────


class RecordingTunnelManager:
    def __init__(self):
        self.stopped: list[str] = []

    def stop(self, key: str) -> None:
        self.stopped.append(str(key))

    def stop_all(self) -> None:
        for key in list(self.stopped):
            pass


def test_server_manager_stop_also_stops_tunnel():
    class FakeProc:
        def __init__(self):
            self.pid = 999_999
            self.killed = False

        def poll(self):
            return 0 if self.killed else None

        def terminate(self):
            self.killed = True

        def wait(self, timeout=None):
            self.killed = True
            return 0

        def kill(self):
            self.killed = True

    tunnels = RecordingTunnelManager()
    manager = pl.ServerManager(
        spawn=lambda args, cwd, log_path=None: FakeProc(),
        port_free=lambda port: True,
        tunnels=tunnels,
    )
    ok, _ = manager.start("proj", ["python", "-m", "uvicorn", "main:app", "--port", "8000"], "/tmp/proj")
    assert ok is True

    manager.stop("proj")

    assert tunnels.stopped == ["proj"]  # 서버를 멈추면 그 서버의 터널도 같이 멈춘다


def test_server_manager_without_tunnel_manager_is_fine():
    manager = pl.ServerManager(port_free=lambda port: True)
    assert manager.tunnels is None
    manager.stop("nothing")  # 예외 없이 지나간다


# ──────────────────────────────────────────────────────────────
# 7. TaskRunner — 서버를 켠 뒤 터널을 붙인다
# ──────────────────────────────────────────────────────────────


def test_backend_steps_mark_external_tunnel():
    steps = pl.build_backend_steps(pl.REPO_BY_KEY["ai-novel-st"], "/tmp/work")
    serve = [step for step in steps if step.kind == "serve"]
    assert len(serve) == 1
    assert serve[0].external_tunnel is True
    assert serve[0].server_port == 8000


def test_web_steps_do_not_mark_external_tunnel():
    steps = pl.build_web_steps(pl.REPO_BY_KEY["behavior-mbti-game"], "/tmp/work")
    assert all(step.external_tunnel is False for step in steps)


def test_task_runner_starts_tunnel_after_server(tmp_path):
    events: list[tuple[str, object]] = []
    logs: list[tuple[str, str]] = []
    spawned: list[dict[str, object]] = []

    def spawn(args, cwd, env):
        spawned.append({"args": list(args), "env": dict(env)})
        return FakeTunnelProc()

    tunnels = pl.TunnelManager(
        spawn=spawn,
        ensure=lambda *a, **k: tmp_path / "cloudflared.exe",
        log=lambda text, style: logs.append((text, style)),
        binary_dir=tmp_path,
    )
    servers = pl.ServerManager(tunnels=tunnels)
    step = pl.Step(
        kind="serve",
        title="백엔드 서버 실행",
        cwd=str(tmp_path),
        server_key="ai-novel-st",
        server_name="AI 소설 스튜디오",
        server_port=8000,
        external_tunnel=True,
    )
    runner = pl.TaskRunner(
        [step],
        tmp_path,
        lambda event: events.append(event),
        servers=servers,
        tunnel_settings=lambda s: pl.TunnelSettings(token="eyJsecret", url="https://novel.hancum.com", name="ai-novel-st"),
    )

    runner._start_external_tunnel(step, key="ai-novel-st", name="AI 소설 스튜디오", port=8000, tab_key="ai-novel-st")

    assert len(spawned) == 1
    assert spawned[0]["env"]["TUNNEL_TOKEN"] == "eyJsecret"
    assert ("log", ("🌐 외부 터널을 시작했습니다: https://novel.hancum.com", "ok")) in events
    assert any(text == "🌐 외부 터널 시작 중: https://novel.hancum.com" for text, _ in logs)
    tunnels.stop_all()


def test_task_runner_skips_tunnel_without_settings(tmp_path):
    spawned: list[list[str]] = []
    tunnels = pl.TunnelManager(
        spawn=lambda args, cwd, env: spawned.append(list(args)),
        ensure=lambda *a, **k: tmp_path / "cloudflared.exe",
        binary_dir=tmp_path,
    )
    servers = pl.ServerManager(tunnels=tunnels)
    step = pl.Step(kind="serve", title="서버", cwd=str(tmp_path), server_key="k", server_port=8000, external_tunnel=True)
    runner = pl.TaskRunner([step], tmp_path, lambda event: None, servers=servers, tunnel_settings=lambda s: None)

    runner._start_external_tunnel(step, key="k", name="서버", port=8000)

    assert spawned == []
    assert tunnels.snapshot() == []


def test_task_runner_ignores_tunnel_for_plain_web_steps(tmp_path):
    spawned: list[list[str]] = []
    tunnels = pl.TunnelManager(
        spawn=lambda args, cwd, env: spawned.append(list(args)),
        ensure=lambda *a, **k: tmp_path / "cloudflared.exe",
        binary_dir=tmp_path,
    )
    servers = pl.ServerManager(tunnels=tunnels)
    step = pl.Step(kind="serve", title="웹", cwd=str(tmp_path), server_key="web", server_port=5173)
    runner = pl.TaskRunner(
        [step],
        tmp_path,
        lambda event: None,
        servers=servers,
        tunnel_settings=lambda s: pl.TunnelSettings(token="eyJ", url="https://x.example.com"),
    )

    runner._start_external_tunnel(step, key="web", name="웹", port=5173)

    assert spawned == []
