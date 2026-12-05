"""pickle-launcher v1.6.0 — 사무실 서버(office-server-v2) 모니터링 테스트.

`app/tests/test_pickle_launcher.py`(기존 235건)와 같은 모듈을 불러오되,
파일 이름이 겹치면 pytest 가 두 파일을 같은 모듈로 착각하므로
이 파일은 `test_pickle_launcher_office.py` 로 둔다.

검증 범위
- 설정(주소·API 키·Render 주소·확인 주기) 저장/정규화
- 🟢/🟡/🔴/⚪ 판정 (정상·시작 중·차단·오류·응답 없음·미연결)
- 주기 확인(백그라운드 스레드)과 '지금 점검'
- 하트비트 수신(POST /api/office-heartbeat)과 tunnel_url 자동 갱신
- 원격 업데이트 지시(POST /api/office/update-check)
- Tk 화면·폰 리모콘에 사무실 상태 표시
- 실제 로컬 HTTP mock 서버를 띄운 왕복 검증
"""

from __future__ import annotations

import importlib.util
import json
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.tests import fake_tk  # noqa: E402

MODULE_PATH = ROOT / "tools" / "pickle-launcher" / "pickle_launcher.py"

_spec = importlib.util.spec_from_file_location("pickle_launcher_office", MODULE_PATH)
assert _spec and _spec.loader
pl = importlib.util.module_from_spec(_spec)
sys.modules["pickle_launcher_office"] = pl
_spec.loader.exec_module(pl)


# ──────────────────────────────────────────────────────────────
# 도우미
# ──────────────────────────────────────────────────────────────


class FakeFetcher:
    """URL 별로 정해 둔 응답을 돌려주고, 불린 내용을 기록한다."""

    def __init__(self, responses: dict[str, object] | None = None):
        self.responses = dict(responses or {})
        self.calls: list[dict[str, object]] = []

    def __call__(self, url, headers=None, method="GET", timeout=0):
        self.calls.append({"url": str(url), "headers": dict(headers or {}), "method": str(method)})
        value = self.responses.get(str(url))
        if value is None:
            return 0, None, "Connection refused"
        if callable(value):
            return value(url, headers, method)
        return value

    def urls(self) -> list[str]:
        return [str(call["url"]) for call in self.calls]

    def count(self, url: str, method: str | None = None) -> int:
        return sum(
            1
            for call in self.calls
            if call["url"] == url and (method is None or call["method"] == method)
        )


def make_config(**overrides) -> dict[str, object]:
    config = dict(pl.DEFAULT_CONFIG)
    config["office_render_url"] = "https://render.mock"
    config.update(overrides)
    return config


def health_payload(**overrides) -> dict[str, object]:
    payload = {
        "status": "ok",
        "version": "1.0.0",
        "uptime_sec": 125.0,
        "tunnel_url": "https://quiet-river.trycloudflare.com",
        "tunnel_status": "up",
        "tunnel_blocked": False,
        "host_mode": "office_pc",
        "timestamp": "2026-12-05T13:00:00+09:00",
        "local_url": "http://127.0.0.1:8000",
    }
    payload.update(overrides)
    return payload


def free_port() -> int:
    sock = socket.socket()
    try:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])
    finally:
        sock.close()


def post_json(url: str, payload: dict, headers: dict | None = None, timeout: float = 5.0):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - 테스트용 로컬 주소
            return int(response.status), json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:  # type: ignore[name-defined]  # noqa: F821
        return int(exc.code), json.loads(exc.read() or b"{}")


# ──────────────────────────────────────────────────────────────
# 1. 설정
# ──────────────────────────────────────────────────────────────


def test_default_config_has_office_keys():
    assert pl.DEFAULT_CONFIG["office_server_url"] == ""
    assert pl.DEFAULT_CONFIG["office_api_key"] == ""
    assert pl.DEFAULT_CONFIG["office_render_url"] == "https://insight-now-app.onrender.com"
    assert pl.DEFAULT_CONFIG["office_poll_interval_sec"] == 30


def test_office_settings_normalize_and_save(tmp_path):
    path = tmp_path / "config.json"
    config = make_config()
    monitor = pl.OfficeMonitor(config, path, fetcher=FakeFetcher())

    settings = monitor.save_settings("quiet-river.trycloudflare.com/dashboard", "  key-123456  ")

    assert settings["url"] == "https://quiet-river.trycloudflare.com"
    assert settings["api_key"] == "key-123456"
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["office_server_url"] == "https://quiet-river.trycloudflare.com"
    assert saved["office_api_key"] == "key-123456"


def test_office_settings_reject_unusable_url(tmp_path):
    monitor = pl.OfficeMonitor(make_config(), tmp_path / "config.json", fetcher=FakeFetcher())
    with pytest.raises(pl.LauncherError):
        monitor.save_settings("이건 주소가 아님", "")


def test_office_poll_interval_bounds():
    assert pl.normalize_office_poll_interval(45) == 45
    assert pl.normalize_office_poll_interval("15") == 15
    assert pl.normalize_office_poll_interval(1) == 30  # 너무 잦으면 기본값
    assert pl.normalize_office_poll_interval(99999) == 30
    assert pl.normalize_office_poll_interval("abc") == 30


def test_mask_secret_key_keeps_tail_only():
    assert pl.mask_secret_key("") == ""
    assert pl.mask_secret_key("abc") == "•••"
    assert pl.mask_secret_key("abcdefghijkl") == "••••••ijkl"


# ──────────────────────────────────────────────────────────────
# 2. 주소 · 상태 판정
# ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("https://a.trycloudflare.com", "https://a.trycloudflare.com"),
        ("a.trycloudflare.com/", "https://a.trycloudflare.com"),
        ("http://127.0.0.1:8000/health", "http://127.0.0.1:8000"),
        ("https://x.example.com/dashboard", "https://x.example.com"),
        ("https://x.example.com/base/", "https://x.example.com/base"),
        ("  https://x.example.com  ", "https://x.example.com"),
        ("", ""),
        ("ftp://x.example.com", ""),
        ("https://", ""),
    ],
)
def test_normalize_office_url(raw, expected):
    assert pl.normalize_office_url(raw) == expected


def test_state_up():
    result = pl.office_state_from_health(health_payload())
    assert result["state"] == pl.OFFICE_STATE_UP
    assert result["version"] == "1.0.0"
    assert result["uptime_sec"] == 125.0
    assert result["tunnel_url"] == "https://quiet-river.trycloudflare.com"


def test_state_starting():
    result = pl.office_state_from_health(health_payload(tunnel_status="starting", tunnel_url=""))
    assert result["state"] == pl.OFFICE_STATE_STARTING
    assert "여는 중" in str(result["detail"])


def test_state_blocked_is_down():
    result = pl.office_state_from_health(
        health_payload(tunnel_status="blocked", tunnel_blocked=True, tunnel_url="")
    )
    assert result["state"] == pl.OFFICE_STATE_DOWN
    assert result["tunnel_blocked"] is True
    assert "막혔" in str(result["detail"])


def test_state_error_is_down():
    result = pl.office_state_from_health(health_payload(status="error", tunnel_status="error"))
    assert result["state"] == pl.OFFICE_STATE_DOWN


def test_state_without_tunnel_info_is_starting():
    payload = health_payload()
    payload.pop("tunnel_status")
    result = pl.office_state_from_health(payload)
    assert result["state"] == pl.OFFICE_STATE_STARTING


def test_state_tunnel_disabled_is_starting_with_reason():
    result = pl.office_state_from_health(health_payload(tunnel_status="disabled", tunnel_url=""))
    assert result["state"] == pl.OFFICE_STATE_STARTING
    assert "꺼져" in str(result["detail"])


def test_state_garbage_is_down():
    assert pl.office_state_from_health(None)["state"] == pl.OFFICE_STATE_DOWN
    assert pl.office_state_from_health("nope")["state"] == pl.OFFICE_STATE_DOWN


def test_summary_text_badges():
    assert pl.office_summary_text({"state": "up", "version": "1.2.3", "uptime_sec": 3720}) == (
        "🟢 정상 · v1.2.3 · 가동 1시간 2분"
    )
    assert pl.office_summary_text({"state": "starting"}).startswith("🟡")
    assert pl.office_summary_text({"state": "down"}).startswith("🔴")
    assert pl.office_summary_text({"state": "unset"}).startswith("⚪")


def test_format_duration_and_ago():
    assert pl.format_duration(8) == "8초"
    assert pl.format_duration(90) == "1분 30초"
    assert pl.format_duration(3700) == "1시간 1분"
    assert pl.format_duration(90000) == "1일 1시간"
    assert pl.format_duration("x") == ""
    assert pl.format_ago(100.0, now=130.0) == "30초 전"
    assert pl.format_ago(None) == ""


# ──────────────────────────────────────────────────────────────
# 3. 주기 확인 (비동기 · 화면 없이)
# ──────────────────────────────────────────────────────────────


def test_check_once_up_and_render_up():
    config = make_config(
        office_server_url="https://office.example.com",
        office_render_url="https://render.mock",
    )
    fetcher = FakeFetcher(
        {
            "https://office.example.com/health": (200, health_payload(), ""),
            "https://render.mock/health": (200, {"status": "ok", "version": "2.0.0"}, ""),
        }
    )
    monitor = pl.OfficeMonitor(config, fetcher=fetcher)

    snapshot = monitor.check_once()

    assert snapshot["state"] == pl.OFFICE_STATE_UP
    assert snapshot["badge"] == "🟢"
    assert snapshot["label"] == "정상"
    assert snapshot["version"] == "1.0.0"
    assert snapshot["uptime_text"] == "2분 5초"
    assert snapshot["active_url"] == "https://quiet-river.trycloudflare.com"
    assert snapshot["dashboard_url"] == "https://quiet-river.trycloudflare.com/dashboard"
    assert snapshot["source"] == "설정 주소"
    assert snapshot["last_success"] is not None
    assert snapshot["render"]["state"] == pl.OFFICE_STATE_UP
    assert snapshot["render"]["text"].startswith("Render 예비 🟢")
    assert "v2.0.0" in snapshot["render"]["text"]


def test_check_once_blocked_shows_reason():
    config = make_config(office_server_url="https://office.example.com")
    fetcher = FakeFetcher(
        {
            "https://office.example.com/health": (
                200,
                health_payload(tunnel_status="blocked", tunnel_blocked=True, tunnel_url=""),
                "",
            ),
            "https://render.mock/health": (0, None, "timed out"),
        }
    )
    monitor = pl.OfficeMonitor(config, fetcher=fetcher)

    snapshot = monitor.check_once()

    assert snapshot["state"] == pl.OFFICE_STATE_DOWN
    assert "blocked" in str(snapshot["detail"])
    assert snapshot["tunnel_blocked"] is True
    assert snapshot["render"]["state"] == pl.OFFICE_STATE_DOWN
    assert "timed out" in snapshot["render"]["text"]


def test_check_once_offline_is_down():
    config = make_config(office_server_url="https://office.example.com")
    fetcher = FakeFetcher(
        {
            "https://office.example.com/health": (0, None, "Connection refused"),
            "https://render.mock/health": (0, None, "Connection refused"),
        }
    )
    monitor = pl.OfficeMonitor(config, fetcher=fetcher)

    snapshot = monitor.check_once()

    assert snapshot["state"] == pl.OFFICE_STATE_DOWN
    assert snapshot["detail"].startswith("응답이 없습니다")
    assert "Connection refused" in snapshot["error"]


def test_check_once_unset_url_is_grey_without_calling():
    config = make_config(office_server_url="")
    fetcher = FakeFetcher({})
    monitor = pl.OfficeMonitor(config, fetcher=fetcher)

    snapshot = monitor.check_once()

    assert snapshot["state"] == pl.OFFICE_STATE_UNSET
    assert snapshot["badge"] == "⚪"
    assert fetcher.urls() == ["https://render.mock/health"]  # 사무실 서버는 부르지 않는다


def test_check_once_reads_detail_status_with_api_key():
    config = make_config(office_server_url="https://office.example.com", office_api_key="secret")
    detail = {
        "auth": "full",
        **health_payload(),
        "version_label": "1.0.0+build7",
        "server": {"pid": 4242, "restarts": 3},
        "tunnel": {"status": "up", "detail": "", "mode": "quick"},
        "update": {"status": "idle", "last_check": "2026-12-05T12:59:00+09:00", "commits": "abc123"},
    }
    fetcher = FakeFetcher(
        {
            "https://office.example.com/health": (200, health_payload(), ""),
            "https://office.example.com/api/office/status": (200, detail, ""),
            "https://render.mock/health": (200, {"status": "ok"}, ""),
        }
    )
    monitor = pl.OfficeMonitor(config, fetcher=fetcher)

    snapshot = monitor.check_once()

    status_call = [c for c in fetcher.calls if c["url"].endswith("/api/office/status")][0]
    assert status_call["headers"]["X-API-Key"] == "secret"
    assert snapshot["api_key_status"] == "상세 상태 확인됨"
    assert snapshot["server"]["restarts"] == 3
    assert snapshot["update"]["commits"] == "abc123"


def test_check_once_wrong_api_key_is_reported_but_health_still_works():
    config = make_config(office_server_url="https://office.example.com", office_api_key="wrong")
    fetcher = FakeFetcher(
        {
            "https://office.example.com/health": (200, health_payload(), ""),
            "https://office.example.com/api/office/status": (401, {"detail": "invalid"}, "HTTP 401"),
            "https://render.mock/health": (200, {"status": "ok"}, ""),
        }
    )
    monitor = pl.OfficeMonitor(config, fetcher=fetcher)

    snapshot = monitor.check_once()

    assert snapshot["state"] == pl.OFFICE_STATE_UP
    assert snapshot["api_key_status"] == "API 키가 맞지 않습니다"


# ──────────────────────────────────────────────────────────────
# 4. 하트비트 (tunnel_url 자동 갱신)
# ──────────────────────────────────────────────────────────────


def test_heartbeat_updates_tunnel_url_and_state():
    config = make_config(office_server_url="https://old.trycloudflare.com", office_api_key="k")
    monitor = pl.OfficeMonitor(config, fetcher=FakeFetcher())

    record = monitor.note_heartbeat(
        {
            "source": "office-server-v2",
            "event": "heartbeat",
            **health_payload(tunnel_url="https://new.trycloudflare.com"),
            "pid": 777,
        }
    )

    snapshot = monitor.snapshot()
    assert record["tunnel_url"] == "https://new.trycloudflare.com"
    assert snapshot["state"] == pl.OFFICE_STATE_UP
    assert snapshot["active_url"] == "https://new.trycloudflare.com"
    assert snapshot["dashboard_url"] == "https://new.trycloudflare.com/dashboard"
    assert snapshot["heartbeat"]["fresh"] is True
    assert snapshot["heartbeat"]["pid"] == 777
    assert "하트비트" in snapshot["heartbeat"]["text"]
    assert snapshot["last_success"] is not None


def test_heartbeat_blocked_marks_down():
    monitor = pl.OfficeMonitor(make_config(), fetcher=FakeFetcher())
    monitor.note_heartbeat(
        {
            "source": "office-server-v2",
            "event": "heartbeat",
            **health_payload(tunnel_status="blocked", tunnel_blocked=True, tunnel_url=""),
        }
    )
    snapshot = monitor.snapshot()
    assert snapshot["state"] == pl.OFFICE_STATE_DOWN
    assert snapshot["tunnel_blocked"] is True


def test_poll_prefers_heartbeat_url_then_falls_back_to_configured():
    config = make_config(office_server_url="https://configured.example.com")
    fetcher = FakeFetcher(
        {
            "https://new.trycloudflare.com/health": (0, None, "Connection refused"),
            "https://configured.example.com/health": (200, health_payload(), ""),
            "https://render.mock/health": (200, {"status": "ok"}, ""),
        }
    )
    monitor = pl.OfficeMonitor(config, fetcher=fetcher)
    monitor.note_heartbeat(
        {"source": "office-server-v2", "event": "heartbeat", **health_payload(tunnel_url="https://new.trycloudflare.com")}
    )

    snapshot = monitor.check_once()

    assert snapshot["state"] == pl.OFFICE_STATE_UP
    assert snapshot["source"] == "설정 주소"
    assert snapshot["url"] == "https://configured.example.com"
    office_calls = [u for u in fetcher.urls() if u != "https://render.mock/health"]
    assert office_calls == [
        "https://new.trycloudflare.com/health",
        "https://configured.example.com/health",
    ]
    assert "앞 주소는 응답 없음" in str(snapshot["detail"])


def test_poll_uses_heartbeat_url_when_it_answers():
    config = make_config(office_server_url="https://configured.example.com")
    fetcher = FakeFetcher(
        {
            "https://new.trycloudflare.com/health": (200, health_payload(), ""),
            "https://render.mock/health": (200, {"status": "ok"}, ""),
        }
    )
    monitor = pl.OfficeMonitor(config, fetcher=fetcher)
    monitor.note_heartbeat(
        {"source": "office-server-v2", "event": "heartbeat", **health_payload(tunnel_url="https://new.trycloudflare.com")}
    )

    snapshot = monitor.check_once()

    assert snapshot["source"] == "하트비트 주소"
    assert snapshot["url"] == "https://new.trycloudflare.com"
    assert fetcher.count("https://configured.example.com/health") == 0


def test_heartbeat_receiver_requires_key_when_set():
    config = make_config(office_api_key="secret-key")
    monitor = pl.OfficeMonitor(config, fetcher=FakeFetcher())
    receiver = pl.OfficeHeartbeatReceiver(monitor, config)
    payload = {"source": "office-server-v2", "event": "heartbeat", **health_payload()}

    missing = receiver.handle(payload, {})
    wrong = receiver.handle(payload, {"X-API-Key": "nope"})
    ok_header = receiver.handle(payload, {"X-API-Key": "secret-key"})
    ok_bearer = receiver.handle(payload, {"Authorization": "Bearer secret-key"})

    assert missing.status == 401
    assert wrong.status == 401
    assert ok_header.status == 200
    assert ok_bearer.status == 200
    assert monitor.snapshot()["heartbeat"]["tunnel_url"] == "https://quiet-river.trycloudflare.com"


def test_heartbeat_receiver_allows_when_key_is_not_set():
    config = make_config(office_api_key="")
    monitor = pl.OfficeMonitor(config, fetcher=FakeFetcher())
    receiver = pl.OfficeHeartbeatReceiver(monitor, config)

    response = receiver.handle({"source": "office-server-v2", "event": "heartbeat", **health_payload()}, {})

    assert response.status == 200
    assert monitor.snapshot()["state"] == pl.OFFICE_STATE_UP


def test_heartbeat_receiver_rejects_empty_body():
    config = make_config()
    monitor = pl.OfficeMonitor(config, fetcher=FakeFetcher())
    receiver = pl.OfficeHeartbeatReceiver(monitor, config)

    assert receiver.handle({}, {}).status == 400
    assert receiver.handle(None, {}).status == 400


def test_mobile_router_accepts_heartbeat_without_login_or_csrf(tmp_path):
    config = make_config(office_api_key="secret-key")
    monitor = pl.OfficeMonitor(config, fetcher=FakeFetcher())
    receiver = pl.OfficeHeartbeatReceiver(monitor, config)
    pins = pl.MobilePinStore(config, tmp_path / "config.json")
    controller = pl.LauncherRemoteBridge.__new__(pl.LauncherRemoteBridge)  # 호출되지 않는다
    router = pl.RemoteRouter(controller, pins, office_receiver=receiver)

    response = router.handle(
        "POST",
        "/api/office-heartbeat",
        headers={"X-API-Key": "secret-key", "Host": "100.64.0.1:8765"},
        body=json.dumps({"source": "office-server-v2", "event": "heartbeat", **health_payload()}).encode(),
        client="100.64.0.1",
    )

    assert response.status == 200
    body = json.loads(response.body)
    assert body["ok"] is True
    assert body["tunnel_url"] == "https://quiet-river.trycloudflare.com"
    assert monitor.snapshot()["active_url"] == "https://quiet-river.trycloudflare.com"


def test_mobile_router_heartbeat_rejects_wrong_key(tmp_path):
    config = make_config(office_api_key="secret-key")
    monitor = pl.OfficeMonitor(config, fetcher=FakeFetcher())
    pins = pl.MobilePinStore(config, tmp_path / "config.json")
    router = pl.RemoteRouter(
        object(), pins, office_receiver=pl.OfficeHeartbeatReceiver(monitor, config)
    )

    response = router.handle(
        "POST",
        "/api/office-heartbeat",
        headers={"X-API-Key": "wrong"},
        body=json.dumps({"event": "heartbeat"}).encode(),
    )

    assert response.status == 401


def test_mobile_router_heartbeat_needs_receiver(tmp_path):
    config = make_config()
    pins = pl.MobilePinStore(config, tmp_path / "config.json")
    router = pl.RemoteRouter(object(), pins)

    response = router.handle("POST", "/api/office-heartbeat", body=b"{}")

    assert response.status == 503


# ──────────────────────────────────────────────────────────────
# 5. 원격 업데이트 지시
# ──────────────────────────────────────────────────────────────


def test_request_update_posts_with_api_key():
    config = make_config(office_server_url="https://office.example.com", office_api_key="secret")
    fetcher = FakeFetcher(
        {"https://office.example.com/api/office/update-check": (200, {"ok": True, "detail": "확인을 요청했습니다."}, "")}
    )
    monitor = pl.OfficeMonitor(config, fetcher=fetcher)

    ok, message = monitor.request_update()

    call = fetcher.calls[-1]
    assert ok is True
    assert call["method"] == "POST"
    assert call["headers"]["X-API-Key"] == "secret"
    assert message == "확인을 요청했습니다."


def test_request_update_without_key_explains():
    monitor = pl.OfficeMonitor(make_config(office_server_url="https://office.example.com"), fetcher=FakeFetcher())
    ok, message = monitor.request_update()
    assert ok is False
    assert "API 키" in message


def test_request_update_without_url_explains():
    monitor = pl.OfficeMonitor(make_config(), fetcher=FakeFetcher())
    ok, message = monitor.request_update()
    assert ok is False
    assert "주소" in message


def test_request_update_rejected_key():
    config = make_config(office_server_url="https://office.example.com", office_api_key="bad")
    fetcher = FakeFetcher(
        {"https://office.example.com/api/office/update-check": (401, {"detail": "invalid"}, "HTTP 401")}
    )
    monitor = pl.OfficeMonitor(config, fetcher=fetcher)

    ok, message = monitor.request_update()

    assert ok is False
    assert "API 키가 맞지 않습니다" in message


def test_request_update_uses_heartbeat_url():
    config = make_config(office_server_url="https://old.example.com", office_api_key="secret")
    fetcher = FakeFetcher(
        {"https://new.trycloudflare.com/api/office/update-check": (200, {"detail": "ok"}, "")}
    )
    monitor = pl.OfficeMonitor(config, fetcher=fetcher)
    monitor.note_heartbeat(
        {"source": "office-server-v2", "event": "heartbeat", **health_payload(tunnel_url="https://new.trycloudflare.com")}
    )

    ok, _ = monitor.request_update()

    assert ok is True
    assert fetcher.urls()[-1] == "https://new.trycloudflare.com/api/office/update-check"


# ──────────────────────────────────────────────────────────────
# 6. 백그라운드 확인 (화면을 막지 않는지)
# ──────────────────────────────────────────────────────────────


def test_monitor_thread_polls_and_notifies():
    config = make_config(office_server_url="https://office.example.com")
    fetcher = FakeFetcher(
        {
            "https://office.example.com/health": (200, health_payload(), ""),
            "https://render.mock/health": (200, {"status": "ok"}, ""),
        }
    )
    monitor = pl.OfficeMonitor(config, fetcher=fetcher)
    seen: list[dict] = []
    monitor.add_listener(lambda snapshot: seen.append(snapshot))

    monitor.start()
    try:
        deadline = time.time() + 5
        while time.time() < deadline and not seen:
            time.sleep(0.02)
    finally:
        monitor.stop()

    assert seen, "백그라운드 확인이 리스너에게 상태를 보내지 않았다"
    assert seen[0]["state"] == pl.OFFICE_STATE_UP
    assert fetcher.count("https://office.example.com/health") == 1


# ──────────────────────────────────────────────────────────────
# 7. 화면 (Tk 스텁)
# ──────────────────────────────────────────────────────────────


def test_gui_office_panel_builds_and_saves(tmp_path, monkeypatch):
    popups = fake_tk.install(monkeypatch, pl)
    config = make_config(work_dir=str(tmp_path))
    config["office_render_url"] = "https://render.mock"
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")
    monkeypatch.setattr(app.office, "poll_now", lambda: None)

    assert app.office_badge.cget("text") == "⚪"

    app.office_url_var.set("office.example.com")
    app.office_key_var.set("secret-key")
    app._save_office_settings()

    assert app.config["office_server_url"] == "https://office.example.com"
    assert app.config["office_api_key"] == "secret-key"
    saved = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert saved["office_server_url"] == "https://office.example.com"
    assert popups.calls == []


def test_gui_office_panel_rejects_bad_url(tmp_path, monkeypatch):
    popups = fake_tk.install(monkeypatch, pl)
    config = make_config(work_dir=str(tmp_path))
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    app.office_url_var.set("이건 주소가 아님")
    app._save_office_settings()

    assert popups.last == "info"
    assert app.config["office_server_url"] == ""


def test_gui_office_panel_applies_snapshot(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = make_config(work_dir=str(tmp_path))
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    app._apply_office_snapshot(
        {
            "state": pl.OFFICE_STATE_UP,
            "badge": "🟢",
            "label": "정상",
            "version": "1.0.0",
            "uptime_text": "3분 2초",
            "checked_ago": "4초 전",
            "active_url": "https://x.trycloudflare.com",
            "dashboard_url": "https://x.trycloudflare.com/dashboard",
            "detail": "",
            "render": {"text": "Render 예비 🟢 정상", "checked_ago": "4초 전"},
            "heartbeat": {"age_text": "30초 전"},
            "summary": "🟢 정상 · v1.0.0",
        }
    )

    assert app.office_badge.cget("text") == "🟢"
    assert "정상" in app.office_state_var.get()
    assert "1시간" not in app.office_state_var.get()
    assert "3분 2초" in app.office_state_var.get()
    assert app.office_link_var.get() == "https://x.trycloudflare.com"
    assert "하트비트 30초 전" in app.office_detail_var.get()
    assert app.office_render_var.get().startswith("Render 예비 🟢")

    # 같은 상태가 다시 와도 로그를 또 쌓지 않는다
    before = app.log.content
    app._apply_office_snapshot({"state": pl.OFFICE_STATE_UP, "summary": "🟢 정상"})
    assert app.log.content == before


def test_gui_office_key_toggle(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = make_config(work_dir=str(tmp_path))
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    app.office_show_key_var.set(True)
    app._toggle_office_key()
    assert app.office_key_entry.kwargs.get("show") == ""
    app.office_show_key_var.set(False)
    app._toggle_office_key()
    assert app.office_key_entry.kwargs.get("show") == "•"


# ──────────────────────────────────────────────────────────────
# 8. 폰 리모콘
# ──────────────────────────────────────────────────────────────


def test_mobile_actions_include_office_whitelist():
    assert "office_check" in pl.MOBILE_ACTIONS
    assert "office_update" in pl.MOBILE_ACTIONS
    assert pl.MOBILE_ACTION_LABELS["office_check"] == "사무실 서버 점검"
    assert pl.MOBILE_ACTION_LABELS["office_update"] == "사무실 업데이트 지시"


def test_mobile_snapshot_includes_office(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = make_config(work_dir=str(tmp_path), office_server_url="https://office.example.com")
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    snapshot = app.mobile_snapshot("100.64.0.9")

    assert "office" in snapshot
    assert snapshot["office"]["url_set"] is True
    assert snapshot["office"]["badge"] in ("⚪", "🟢", "🟡", "🔴")


def test_mobile_html_has_office_card():
    html = pl.mobile_html("1.6.0")
    assert "🏢 사무실 서버" in html
    assert 'id="officeCheckBtn"' in html
    assert 'id="officeUpdateBtn"' in html
    assert "renderOffice" in html
    assert "v1.6.0" in html


def test_remote_action_office_check_without_url(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = make_config(work_dir=str(tmp_path))
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    ok, message = app.handle_remote_action("office_check")

    assert ok is False
    assert "주소" in message


def test_remote_action_office_check_triggers_poll(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = make_config(work_dir=str(tmp_path), office_server_url="https://office.example.com")
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")
    calls: list[int] = []
    monkeypatch.setattr(app.office, "poll_now", lambda: calls.append(1))

    ok, message = app.handle_remote_action("office_check")

    assert ok is True
    assert calls == [1]
    assert "확인" in message


def test_remote_action_office_update_needs_key(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = make_config(work_dir=str(tmp_path), office_server_url="https://office.example.com")
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    ok, message = app.handle_remote_action("office_update")

    assert ok is False
    assert "API 키" in message


def test_remote_action_office_update_runs_in_background(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = make_config(
        work_dir=str(tmp_path),
        office_server_url="https://office.example.com",
        office_api_key="secret",
    )
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")
    monkeypatch.setattr(app.office, "request_update", lambda: (True, "업데이트 확인을 요청했습니다."))
    monkeypatch.setattr(app.office, "poll_now", lambda: None)

    ok, message = app.handle_remote_action("office_update")
    assert ok is True

    deadline = time.time() + 5
    while time.time() < deadline and app._office_update_busy:
        time.sleep(0.02)
    app._drain_queue()

    assert app._office_update_busy is False
    assert "업데이트 확인을 요청했습니다." in app.log.content


# ──────────────────────────────────────────────────────────────
# 9. 실제 로컬 HTTP mock 서버와의 왕복
# ──────────────────────────────────────────────────────────────


class MockOffice:
    """office-server-v2 를 흉내 내는 최소 HTTP 서버."""

    def __init__(self, api_key: str = "secret-key"):
        self.api_key = api_key
        self.health_calls = 0
        self.status_calls = 0
        self.update_calls: list[str] = []
        self.health = {
            "status": "ok",
            "version": "9.9.9",
            "uptime_sec": 3600.0,
            "tunnel_url": "https://mock-office.trycloudflare.com",
            "tunnel_status": "up",
            "tunnel_blocked": False,
            "host_mode": "office_pc",
            "timestamp": "2026-12-05T13:00:00+09:00",
            "local_url": "http://127.0.0.1:8000",
        }
        mock = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):  # 조용히
                pass

            def _send(self, code: int, payload: dict) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _drain(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    self.rfile.read(length)

            def do_GET(self):  # noqa: N802
                if self.path == "/health":
                    mock.health_calls += 1
                    self._send(200, mock.health)
                    return
                if self.path == "/api/office/status":
                    mock.status_calls += 1
                    if self.headers.get("X-API-Key") != mock.api_key:
                        self._send(401, {"detail": "invalid X-API-Key"})
                        return
                    self._send(
                        200,
                        {
                            "auth": "full",
                            **mock.health,
                            "version_label": "9.9.9",
                            "server": {"pid": 555, "restarts": 2},
                            "tunnel": {"status": "up", "detail": "", "mode": "quick", "restarts": 1},
                            "update": {"status": "idle", "last_check": "2026-12-05T12:50:00+09:00", "commits": "abc1234"},
                        },
                    )
                    return
                self._send(404, {"detail": "not found"})

            def do_POST(self):  # noqa: N802
                self._drain()
                if self.path == "/api/office/update-check":
                    if self.headers.get("X-API-Key") != mock.api_key:
                        self._send(401, {"detail": "invalid X-API-Key"})
                        return
                    mock.update_calls.append(self.headers.get("X-API-Key") or "")
                    self._send(200, {"ok": True, "detail": "업데이트 확인을 요청했습니다. 수 초 안에 런처가 확인합니다."})
                    return
                self._send(404, {"detail": "not found"})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = int(self.httpd.server_address[1])
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class _StubController:
    def snapshot(self, host: str = "") -> dict:
        return {"ok": True}

    def logs(self, since=0, limit=300) -> dict:
        return {"ok": True, "lines": [], "next": 0}

    def perform(self, action: str, project: str = "", target: str = "") -> tuple[bool, str]:
        return True, "ok"


@pytest.fixture()
def mock_office():
    office = MockOffice().start()
    try:
        yield office
    finally:
        office.stop()


def test_roundtrip_with_real_http_server(mock_office, tmp_path):
    config = make_config(
        office_server_url=mock_office.base,
        office_api_key="secret-key",
        office_render_url=mock_office.base,
    )
    monitor = pl.OfficeMonitor(config, tmp_path / "config.json")

    snapshot = monitor.check_once()

    assert snapshot["state"] == pl.OFFICE_STATE_UP
    assert snapshot["version"] == "9.9.9"
    assert snapshot["server"]["restarts"] == 2
    assert snapshot["api_key_status"] == "상세 상태 확인됨"
    assert snapshot["render"]["state"] == pl.OFFICE_STATE_UP
    assert mock_office.health_calls >= 2  # 사무실 /health + Render /health

    ok, message = monitor.request_update()
    assert ok is True
    assert "업데이트 확인" in message
    assert mock_office.update_calls == ["secret-key"]


def test_roundtrip_heartbeat_updates_launcher_state(mock_office, tmp_path):
    config = make_config(
        office_server_url=mock_office.base,
        office_api_key="secret-key",
        office_render_url=mock_office.base,
    )
    monitor = pl.OfficeMonitor(config, tmp_path / "config.json")
    monitor.check_once()
    before = monitor.snapshot()
    assert before["active_url"] == "https://mock-office.trycloudflare.com"

    # 이 실행기의 모바일 웹 서버를 실제로 띄우고, 사무실 서버처럼 하트비트를 POST 한다
    pins = pl.MobilePinStore(config, tmp_path / "config.json")
    mobile = pl.MobileRemoteServer(
        _StubController(),
        pins,
        host="127.0.0.1",
        port=free_port(),
        office_receiver=pl.OfficeHeartbeatReceiver(monitor, config),
    )
    started, message = mobile.start()
    assert started, message
    try:
        status, body = post_json(
            f"http://127.0.0.1:{mobile.port}/api/office-heartbeat",
            {"source": "office-server-v2", "event": "heartbeat", **mock_office.health,
             "tunnel_url": "https://restarted-tunnel.trycloudflare.com"},
            {"X-API-Key": "secret-key"},
        )
        assert status == 200
        assert body["ok"] is True

        # PIN 로그인이 필요한 다른 API 는 그대로 잠겨 있어야 한다
        request = urllib.request.Request(f"http://127.0.0.1:{mobile.port}/api/state")
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            urllib.request.urlopen(request, timeout=5)  # noqa: S310
        assert excinfo.value.code == 401

        # 잘못된 키는 거절
        bad_status, _ = post_json(
            f"http://127.0.0.1:{mobile.port}/api/office-heartbeat",
            {"event": "heartbeat"},
            {"X-API-Key": "wrong"},
        )
        assert bad_status == 401
    finally:
        mobile.stop()

    after = monitor.snapshot()
    assert after["heartbeat"]["tunnel_url"] == "https://restarted-tunnel.trycloudflare.com"
    assert after["active_url"] == "https://restarted-tunnel.trycloudflare.com"
    assert after["dashboard_url"] == "https://restarted-tunnel.trycloudflare.com/dashboard"
    assert after["state"] == pl.OFFICE_STATE_UP
