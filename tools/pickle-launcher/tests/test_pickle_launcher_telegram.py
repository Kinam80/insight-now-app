"""pickle-launcher v1.6.10 — 텔레그램 Chat ID 자동 찾기 · 폰 리모콘 설정 테스트.

`tests/test_pickle_launcher_office.py` · `test_pickle_launcher_tunnel.py` 와 같은 모듈을
불러오되 파일 이름이 겹치면 pytest 가 같은 모듈로 착각하므로 이 파일은
`test_pickle_launcher_telegram.py` 로 둔다.

검증 범위
- 고정 설정 파일 경로(%USERPROFILE%\\.pickle-launcher\\telegram.json)와 읽기 우선순위
- JSON 키 호환(telegram_bot_token · telegram_chat_id / bot_token · chat_id / 중첩 telegram)
- getUpdates 응답 해석 — 가장 최근 대화(개인 대화 우선), my_chat_member, 빈 응답 안내
- getUpdates HTTP 호출·401·연결 실패에서 토큰이 새지 않는지
- sendDocument 성공 문구 "✔ 텔레그램으로 APK 전송 완료!", 50MB 초과 안내
- 봇 토큰만 있을 때 chat_id 자동 저장(resolve)과 APK 내보내기 자동 전송 연결
- 폰 리모콘 API(/api/telegram · /api/tunnel)와 export·restart 동작 허용 목록
"""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.tests import fake_tk  # noqa: E402

MODULE_PATH = ROOT / "tools" / "pickle-launcher" / "pickle_launcher.py"

_spec = importlib.util.spec_from_file_location("pickle_launcher_telegram", MODULE_PATH)
assert _spec and _spec.loader
pl = importlib.util.module_from_spec(_spec)
sys.modules["pickle_launcher_telegram"] = pl
_spec.loader.exec_module(pl)

TOKEN = "123456789:AAHfakeTOKENvalue_for_tests_only"


# ──────────────────────────────────────────────────────────────
# 도우미
# ──────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch):
    """모든 테스트가 홈 폴더의 진짜 telegram.json 을 건드리지 않게 한다."""
    monkeypatch.setenv("PICKLE_LAUNCHER_TELEGRAM", str(tmp_path / "telegram.json"))
    monkeypatch.delenv("PICKLE_LAUNCHER_HOME", raising=False)
    return tmp_path / "telegram.json"


class FakeResponse:
    def __init__(self, payload: bytes):
        self._payload = payload

    def read(self) -> bytes:
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def make_config(**overrides) -> dict[str, object]:
    config = dict(pl.DEFAULT_CONFIG)
    config.update(overrides)
    return config


def updates(*items: dict) -> dict:
    return {"ok": True, "result": list(items)}


def message_update(update_id: int, chat_id: int, *, first_name: str = "권기남", chat_type: str = "private") -> dict:
    return {
        "update_id": update_id,
        "message": {
            "message_id": update_id,
            "chat": {"id": chat_id, "type": chat_type, "first_name": first_name},
            "text": "/start",
        },
    }


# ──────────────────────────────────────────────────────────────
# 1. 설정 파일 경로 · 키 호환
# ──────────────────────────────────────────────────────────────


def test_settings_path_is_fixed_under_user_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("USERPROFILE", raising=False)
    monkeypatch.delenv("PICKLE_LAUNCHER_HOME", raising=False)
    monkeypatch.delenv("PICKLE_LAUNCHER_TELEGRAM", raising=False)

    path = pl.telegram_settings_path()
    assert path == tmp_path / ".pickle-launcher" / "telegram.json"


def test_settings_path_env_override(tmp_path, monkeypatch):
    custom = tmp_path / "custom" / "tg.json"
    monkeypatch.setenv("PICKLE_LAUNCHER_TELEGRAM", str(custom))
    assert pl.telegram_settings_path() == custom


def test_read_settings_accepts_key_aliases(tmp_path):
    shape = tmp_path / "a.json"
    shape.write_text(json.dumps({"telegram_bot_token": TOKEN, "telegram_chat_id": "111"}), encoding="utf-8")
    assert pl.read_telegram_settings_file(shape) == {"token": TOKEN, "chat_id": "111"}

    shape.write_text(json.dumps({"bot_token": TOKEN, "chat_id": 222}), encoding="utf-8")
    assert pl.read_telegram_settings_file(shape) == {"token": TOKEN, "chat_id": "222"}

    shape.write_text(json.dumps({"telegram": {"token": TOKEN, "chat_id": "333"}}), encoding="utf-8")
    assert pl.read_telegram_settings_file(shape) == {"token": TOKEN, "chat_id": "333"}


def test_read_settings_ignores_broken_file(tmp_path):
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    assert pl.read_telegram_settings_file(broken) == {}
    assert pl.read_telegram_settings_file(tmp_path / "missing.json") == {}


def test_effective_settings_prefers_telegram_json(tmp_path, isolated_settings):
    isolated_settings.write_text(
        json.dumps({"bot_token": "file-token", "chat_id": 42}), encoding="utf-8"
    )
    config = make_config(telegram_bot_token="config-token", telegram_chat_id="")
    assert pl.effective_telegram_settings(config) == ("file-token", "42")


def test_effective_settings_falls_back_to_config(tmp_path, isolated_settings):
    config = make_config(telegram_bot_token="config-token", telegram_chat_id="900")
    assert pl.effective_telegram_settings(config) == ("config-token", "900")


def test_save_settings_writes_both_keys(tmp_path, isolated_settings):
    config = make_config(telegram_bot_token=TOKEN, telegram_chat_id="555")
    path = pl.save_telegram_settings(config)
    assert path == isolated_settings
    data = json.loads(isolated_settings.read_text(encoding="utf-8"))
    assert data["telegram_bot_token"] == TOKEN
    assert data["telegram_chat_id"] == "555"


def test_summary_masks_token(isolated_settings):
    isolated_settings.write_text(json.dumps({"telegram_bot_token": TOKEN}), encoding="utf-8")
    lines = pl.telegram_summary_lines(config_path=isolated_settings.parent / "config.json")
    text = "\n".join(lines)
    assert TOKEN not in text
    assert "123456…" in text
    assert "fakeTOKEN" not in text


# ──────────────────────────────────────────────────────────────
# 2. getUpdates 응답 해석
# ──────────────────────────────────────────────────────────────


def test_chat_from_updates_picks_latest_private():
    payload = updates(
        message_update(1, 111, first_name="예전"),
        message_update(2, 222, first_name="최근"),
    )
    found = pl.telegram_chat_from_updates(payload)
    assert found.ok
    assert found.chat_id == "222"
    assert found.title == "최근"
    assert found.kind == "private"


def test_chat_from_updates_prefers_private_over_group():
    group = message_update(9, -1001, first_name="", chat_type="supergroup")
    group["message"]["chat"]["title"] = "소설 스튜디오"
    private = message_update(3, 777, first_name="권기남")
    found = pl.telegram_chat_from_updates(updates(private, group))
    assert found.chat_id == "777"


def test_chat_from_updates_uses_my_chat_member():
    payload = updates(
        {
            "update_id": 5,
            "my_chat_member": {
                "chat": {"id": -1002, "type": "supergroup", "title": "가족방"},
                "from": {"id": 1},
                "date": 0,
            },
        }
    )
    found = pl.telegram_chat_from_updates(payload)
    assert found.chat_id == "-1002"
    assert found.title == "가족방"


def test_chat_from_updates_empty_asks_for_start():
    found = pl.telegram_chat_from_updates(updates())
    assert not found.ok
    assert "/start" in found.error


def test_chat_from_updates_error_payload():
    found = pl.telegram_chat_from_updates({"ok": False, "description": "Unauthorized"})
    assert not found.ok
    assert "BotFather" in found.error


def test_chat_from_updates_garbage():
    assert not pl.telegram_chat_from_updates("nope").ok
    assert not pl.telegram_chat_from_updates({"ok": True, "result": [{"update_id": 1}]}).ok


# ──────────────────────────────────────────────────────────────
# 3. getUpdates HTTP
# ──────────────────────────────────────────────────────────────


def test_detect_chat_id_calls_getupdates(monkeypatch):
    seen: dict[str, str] = {}

    def fake_urlopen(request, timeout=0):
        seen["url"] = request.full_url
        return FakeResponse(json.dumps(updates(message_update(4, 987))).encode("utf-8"))

    monkeypatch.setattr(pl.urllib.request, "urlopen", fake_urlopen)
    found = pl.telegram_detect_chat_id(TOKEN)

    assert found.chat_id == "987"
    assert f"/bot{TOKEN}/getUpdates" in seen["url"]
    assert "offset=-" in seen["url"]


def test_detect_chat_id_401_hides_token(monkeypatch):
    def fake_urlopen(request, timeout=0):
        raise urllib.error.HTTPError(request.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"ok":false}'))

    monkeypatch.setattr(pl.urllib.request, "urlopen", fake_urlopen)
    found = pl.telegram_detect_chat_id(TOKEN)
    assert not found.ok
    assert "401" in found.error
    assert TOKEN not in found.error


def test_detect_chat_id_network_error(monkeypatch):
    def fake_urlopen(request, timeout=0):
        raise urllib.error.URLError("no route")

    monkeypatch.setattr(pl.urllib.request, "urlopen", fake_urlopen)
    found = pl.telegram_detect_chat_id(TOKEN)
    assert not found.ok
    assert "연결하지 못했습니다" in found.error
    assert TOKEN not in found.error


def test_detect_chat_id_needs_token():
    found = pl.telegram_detect_chat_id("")
    assert not found.ok
    assert "토큰" in found.error


# ──────────────────────────────────────────────────────────────
# 4. resolve — 찾아서 저장
# ──────────────────────────────────────────────────────────────


def test_resolve_fills_chat_id_and_saves(isolated_settings):
    config = make_config(telegram_bot_token=TOKEN, telegram_chat_id="")

    def detect(token: str) -> pl.TelegramChatLookup:
        assert token == TOKEN
        return pl.TelegramChatLookup(chat_id="4242", title="권기남", kind="private")

    found = pl.resolve_telegram_chat_id(config, detect=detect)
    assert found.ok
    assert config["telegram_chat_id"] == "4242"
    saved = json.loads(isolated_settings.read_text(encoding="utf-8"))
    assert saved["telegram_chat_id"] == "4242"
    assert saved["telegram_bot_token"] == TOKEN


def test_resolve_keeps_existing_chat_id(isolated_settings):
    config = make_config(telegram_bot_token=TOKEN, telegram_chat_id="777")
    called: list[str] = []

    def detect(token: str):
        called.append(token)
        return pl.TelegramChatLookup(chat_id="999")

    found = pl.resolve_telegram_chat_id(config, detect=detect)
    assert found.chat_id == "777"
    assert called == []


def test_resolve_passes_start_hint_and_keeps_config(isolated_settings):
    config = make_config(telegram_bot_token=TOKEN, telegram_chat_id="")

    def detect(token: str):
        return pl.TelegramChatLookup(error="아직 봇과 대화한 기록이 없습니다. " + pl.TELEGRAM_START_HINT)

    found = pl.resolve_telegram_chat_id(config, detect=detect)
    assert not found.ok
    assert "/start" in found.error
    assert config["telegram_chat_id"] == ""
    assert not isolated_settings.exists()


def test_resolve_without_token(isolated_settings):
    found = pl.resolve_telegram_chat_id(make_config())
    assert not found.ok
    assert "토큰" in found.error


# ──────────────────────────────────────────────────────────────
# 5. sendDocument
# ──────────────────────────────────────────────────────────────


def test_send_document_success_message(tmp_path, monkeypatch):
    apk = tmp_path / "앱.apk"
    apk.write_bytes(b"x" * 1024)
    bodies: list[bytes] = []

    def fake_urlopen(request, timeout=0):
        bodies.append(request.data or b"")
        return FakeResponse(b'{"ok":true,"result":{}}')

    monkeypatch.setattr(pl.urllib.request, "urlopen", fake_urlopen)
    ok, message = pl.telegram_send_document(TOKEN, "987", apk, "앱")
    assert ok
    assert message.startswith("✔ 텔레그램으로 APK 전송 완료!")
    assert b'name="chat_id"' in bodies[0]
    assert b"987" in bodies[0]


def test_send_document_too_large_leaves_file(tmp_path, monkeypatch):
    apk = tmp_path / "big.apk"
    apk.write_bytes(b"x" * 4096)

    def fake_urlopen(request, timeout=0):  # pragma: no cover - 불리면 실패
        raise AssertionError("50MB 초과인데 전송을 시도했습니다")

    monkeypatch.setattr(pl.urllib.request, "urlopen", fake_urlopen)
    ok, message = pl.telegram_send_document(TOKEN, "987", apk, max_bytes=1024)
    assert not ok
    assert "한도" in message
    assert str(apk) in message


def test_send_document_needs_chat_id(tmp_path):
    apk = tmp_path / "a.apk"
    apk.write_bytes(b"x")
    ok, message = pl.telegram_send_document(TOKEN, "", apk)
    assert not ok
    assert "채팅 ID" in message


# ──────────────────────────────────────────────────────────────
# 6. 외부 터널 토큰 저장
# ──────────────────────────────────────────────────────────────


def test_save_tunnel_token_merges_existing(tmp_path):
    target = tmp_path / "tunnel_tokens.json"
    target.write_text(json.dumps({"projects": {"old": {"token": "t1", "url": "https://old.example.com"}}}), encoding="utf-8")

    pl.save_tunnel_token("ai-novel-st", "t2", "novel.hancum.com", path=target)
    data = json.loads(target.read_text(encoding="utf-8"))
    assert data["projects"]["old"]["token"] == "t1"
    assert data["projects"]["ai-novel-st"] == {"token": "t2", "url": "https://novel.hancum.com"}


def test_save_tunnel_token_empty_removes_entry(tmp_path):
    target = tmp_path / "tunnel_tokens.json"
    pl.save_tunnel_token("ai-novel-st", "t2", "", path=target)
    pl.save_tunnel_token("ai-novel-st", "  ", "", path=target)
    data = json.loads(target.read_text(encoding="utf-8"))
    assert "ai-novel-st" not in data["projects"]


def test_save_tunnel_remote_requires_name_and_token(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    monkeypatch.setenv("PICKLE_LAUNCHER_TUNNEL_TOKENS", str(tmp_path / "tunnel_tokens.json"))
    app = pl.LauncherApp(fake_tk.FakeRoot(), make_config(work_dir=str(tmp_path)), tmp_path / "config.json")

    assert app.save_tunnel_remote("", "t")["ok"] is False
    assert app.save_tunnel_remote("ai-novel-st", "  ")["ok"] is False
    assert app.save_tunnel_remote("ai-novel-st", "tok", "novel.hancum.com")["ok"] is True
    saved = json.loads((tmp_path / "tunnel_tokens.json").read_text(encoding="utf-8"))
    assert saved["projects"]["ai-novel-st"]["token"] == "tok"


# ──────────────────────────────────────────────────────────────
# 7. APK 내보내기 · 동작 목록
# ──────────────────────────────────────────────────────────────


def test_export_steps_flag_telegram(tmp_path):
    entry = {"name": "인사이트 나우", "slug": "Kinam80/insight-now-app", "target_dir": str(tmp_path), "mode": "export"}
    steps = pl.project_steps(entry, export_dir=str(tmp_path / "out"), telegram=True)
    last = steps[-1]
    assert last.kind == "export"
    assert last.telegram is True
    assert last.export_dir == str(tmp_path / "out")


def test_export_mode_has_label():
    assert pl.PROJECT_MODE_LABELS["export"]
    assert pl.MOBILE_ACTION_LABELS["export"] == "공유용 APK 만들기"


def test_mobile_actions_allow_export_and_restart():
    assert "export" in pl.MOBILE_ACTIONS
    assert "restart" in pl.MOBILE_ACTIONS


def test_mobile_html_has_settings_cards():
    html = pl.mobile_html("1.6.10")
    for needle in ("tgSaveBtn", "tnSaveBtn", "restartBtn", "/api/telegram", "/api/tunnel", "1.6.10"):
        assert needle in html


# ──────────────────────────────────────────────────────────────
# 8. 폰 리모콘 API
# ──────────────────────────────────────────────────────────────


class FakeController:
    def __init__(self):
        self.telegram_calls: list[tuple[object, object]] = []
        self.tunnel_calls: list[tuple[object, object, object]] = []
        self.actions: list[tuple[str, str, str]] = []

    def snapshot(self, host: str = "") -> dict:
        return {"ok": True, "projects": []}

    def logs(self, since: object = 0, limit: int = 300) -> dict:
        return {"ok": True, "lines": [], "next": 0}

    def perform(self, action: str, project: str = "", target: str = "") -> tuple[bool, str]:
        self.actions.append((action, project, target))
        return True, "ok"

    def save_telegram(self, bot_token: object = "", chat_id: object = "") -> dict:
        self.telegram_calls.append((bot_token, chat_id))
        return {"ok": True, "message": "저장했습니다.", "chat_id": "4242", "has_token": True}

    def save_tunnel(self, name: object = "", token: object = "", url: object = "") -> dict:
        self.tunnel_calls.append((name, token, url))
        return {"ok": True, "message": "저장했습니다.", "name": name}


def build_router(tmp_path):
    pins = pl.MobilePinStore({"mobile_pin": "123456"}, tmp_path / "config.json")
    controller = FakeController()
    router = pl.RemoteRouter(controller, pins)
    login = router.handle("POST", "/api/login", {}, {}, json.dumps({"pin": "123456"}).encode("utf-8"))
    token = json.loads(login.body.decode("utf-8"))["token"]
    headers = {"Authorization": f"Bearer {token}", pl.MOBILE_CSRF_HEADER: "1", "Content-Type": "application/json"}
    return router, controller, headers


def test_router_saves_telegram(tmp_path):
    router, controller, headers = build_router(tmp_path)
    body = json.dumps({"bot_token": TOKEN}).encode("utf-8")
    response = router.handle("POST", "/api/telegram", {}, headers, body)
    assert response.status == 200
    payload = json.loads(response.body.decode("utf-8"))
    assert payload["ok"] is True
    assert payload["chat_id"] == "4242"
    assert TOKEN not in response.body.decode("utf-8")  # 토큰을 되돌려 보내지 않는다
    assert controller.telegram_calls == [(TOKEN, None)]


def test_router_saves_tunnel(tmp_path):
    router, controller, headers = build_router(tmp_path)
    body = json.dumps({"name": "ai-novel-st", "token": "t", "url": "novel.hancum.com"}).encode("utf-8")
    response = router.handle("POST", "/api/tunnel", {}, headers, body)
    assert response.status == 200
    assert controller.tunnel_calls == [("ai-novel-st", "t", "novel.hancum.com")]


def test_router_settings_require_login(tmp_path):
    router, _controller, _headers = build_router(tmp_path)
    response = router.handle("POST", "/api/telegram", {}, {"Content-Type": "application/json"}, b"{}")
    assert response.status == 401


def test_router_settings_need_csrf_header(tmp_path):
    router, _controller, headers = build_router(tmp_path)
    headers = {"Authorization": headers["Authorization"], "Content-Type": "application/json"}
    response = router.handle("POST", "/api/tunnel", {}, headers, b"{}")
    assert response.status == 403


# ──────────────────────────────────────────────────────────────
# 9. 화면 연결 (Tk 스텁)
# ──────────────────────────────────────────────────────────────


def test_gui_auto_send_needs_only_token(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = make_config(work_dir=str(tmp_path), telegram_bot_token=TOKEN, telegram_chat_id="")
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    assert app.export_telegram_enabled() is True


def test_gui_send_finds_chat_id_first(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = make_config(work_dir=str(tmp_path), telegram_bot_token=TOKEN, telegram_chat_id="")
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")
    apk = tmp_path / "앱.apk"
    apk.write_bytes(b"x")
    sent: list[tuple[object, object]] = []

    monkeypatch.setattr(
        pl,
        "telegram_detect_chat_id",
        lambda token, **kw: pl.TelegramChatLookup(chat_id="4242", title="권기남", kind="private"),
    )

    def fake_send(token, chat_id, path, caption="", **kw):
        sent.append((token, chat_id))
        return True, "✔ 텔레그램으로 APK 전송 완료! (0.0MB)"

    monkeypatch.setattr(pl, "telegram_send_document", fake_send)

    ok, message = app._telegram_send(apk, "앱")
    assert ok
    assert sent == [(TOKEN, "4242")]
    assert "권기남" in message
    assert app.config["telegram_chat_id"] == "4242"


def test_gui_send_without_token_explains(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    app = pl.LauncherApp(fake_tk.FakeRoot(), make_config(work_dir=str(tmp_path)), tmp_path / "config.json")
    apk = tmp_path / "앱.apk"
    apk.write_bytes(b"x")
    ok, message = app._telegram_send(apk)
    assert not ok
    assert "토큰" in message


def test_gui_save_telegram_remote(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    app = pl.LauncherApp(fake_tk.FakeRoot(), make_config(work_dir=str(tmp_path)), tmp_path / "config.json")
    monkeypatch.setattr(
        pl,
        "telegram_detect_chat_id",
        lambda token, **kw: pl.TelegramChatLookup(chat_id="4242", title="권기남", kind="private"),
    )

    result = app.save_telegram_remote(TOKEN, "")

    assert result["ok"] is True
    assert result["chat_id"] == "4242"
    saved = json.loads(pl.telegram_settings_path().read_text(encoding="utf-8"))
    assert saved["telegram_chat_id"] == "4242"
    assert saved["telegram_bot_token"] == TOKEN


def test_gui_save_telegram_remote_reports_start_hint(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    app = pl.LauncherApp(fake_tk.FakeRoot(), make_config(work_dir=str(tmp_path)), tmp_path / "config.json")
    monkeypatch.setattr(
        pl,
        "telegram_detect_chat_id",
        lambda token, **kw: pl.TelegramChatLookup(error="아직 봇과 대화한 기록이 없습니다. " + pl.TELEGRAM_START_HINT),
    )

    result = app.save_telegram_remote(TOKEN)

    assert result["ok"] is False
    assert "/start" in result["error"]
    assert result["has_token"] is True


def test_remote_restart_schedules_relaunch(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    root = fake_tk.FakeRoot()
    app = pl.LauncherApp(root, make_config(work_dir=str(tmp_path)), tmp_path / "config.json")
    relaunched: list[Path] = []
    monkeypatch.setattr(app, "_restart_launcher", lambda base: relaunched.append(Path(base)))

    ok, message = app.handle_remote_action("restart")

    assert ok is True
    assert "다시 시작" in message
    # 응답이 폰에 닿은 뒤 다시 시작하도록 예약만 한다 (0.8초)
    assert any(delay == 800 for delay, _cb in root.after_calls)
    assert relaunched == []


def test_remote_export_needs_saved_project(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    app = pl.LauncherApp(fake_tk.FakeRoot(), make_config(work_dir=str(tmp_path)), tmp_path / "config.json")

    ok, message = app.handle_remote_action("export", "없는-열쇠")

    assert ok is False
    assert "찾을 수 없습니다" in message


def test_gui_migrates_legacy_off_flag(tmp_path, monkeypatch):
    """v1.6.9 이하 기본값(False)으로 저장된 설정도 토큰만 있으면 보내도록 켠다."""
    fake_tk.install(monkeypatch, pl)
    config = make_config(work_dir=str(tmp_path), apk_export_telegram=False, telegram_bot_token=TOKEN)
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")
    assert app.config["apk_export_telegram"] is True
    assert app.export_telegram_enabled() is True


def test_gui_keeps_explicit_off_when_chat_id_set(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    config = make_config(
        work_dir=str(tmp_path), apk_export_telegram=False, telegram_bot_token=TOKEN, telegram_chat_id="777"
    )
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")
    assert app.config["apk_export_telegram"] is False
    assert app.export_telegram_enabled() is False


def test_mobile_server_round_trip_saves_telegram(tmp_path, monkeypatch):
    """실제 8765 서버(HTTP)로 PIN 로그인 → /api/telegram 저장 → 설정 파일 확인."""
    import socket
    import urllib.request

    fake_tk.install(monkeypatch, pl)
    config = make_config(work_dir=str(tmp_path), mobile_pin="123456")
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")
    monkeypatch.setattr(
        pl,
        "telegram_detect_chat_id",
        lambda token, **kw: pl.TelegramChatLookup(chat_id="4242", title="권기남", kind="private"),
    )

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()

    server = pl.MobileRemoteServer(pl.LauncherRemoteBridge(app), app.pin_store, host="127.0.0.1", port=port)
    server.start()
    try:
        base = f"http://127.0.0.1:{server.port}"
        login = urllib.request.Request(
            base + "/api/login",
            data=json.dumps({"pin": "123456"}).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(login, timeout=5) as response:  # noqa: S310 - 테스트용 로컬 주소
            token = json.loads(response.read().decode("utf-8"))["token"]

        request = urllib.request.Request(
            base + "/api/telegram",
            data=json.dumps({"bot_token": TOKEN}).encode("utf-8"),
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
                pl.MOBILE_CSRF_HEADER: "1",
            },
        )
        with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310
            body = json.loads(response.read().decode("utf-8"))

        assert body["ok"] is True
        assert body["chat_id"] == "4242"
        saved = json.loads(pl.telegram_settings_path().read_text(encoding="utf-8"))
        assert saved["telegram_chat_id"] == "4242"
        assert saved["telegram_bot_token"] == TOKEN
    finally:
        server.stop()


def test_remote_save_does_not_store_rejected_token(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    app = pl.LauncherApp(fake_tk.FakeRoot(), make_config(work_dir=str(tmp_path)), tmp_path / "config.json")
    monkeypatch.setattr(
        pl,
        "telegram_detect_chat_id",
        lambda token, **kw: pl.TelegramChatLookup(error="봇 토큰이 올바르지 않습니다 (HTTP 401).", token_ok=False),
    )

    result = app.save_telegram_remote("123456789:wrong", "")

    assert result["ok"] is False
    assert "401" in result["error"]
    assert not pl.telegram_settings_path().exists()
    assert app.config["telegram_bot_token"] == ""
