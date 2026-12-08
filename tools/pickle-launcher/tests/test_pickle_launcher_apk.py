"""pickle-launcher v1.6.14 — 폰 리모콘에서 만든 APK 파일을 바로 내려받고, 앱당 최신 1개만 남기는 테스트.

검증 범위
- [📦 APK 파일 만들기] 결과를 런처 상태(config.json)에 남기는지 (경로·파일명·크기·시각·프로젝트명)
- v1.6.14 — 새 APK 를 저장하면 **같은 앱의 예전 `.apk` 만** 지우고(다른 앱·사용자 파일은 그대로),
  상태 기록도 앱당 최신 1개만 남기는지
- 상태에 적힌 `.apk` 만 내려보내는지 (임의 경로·경로 조작 `../` 불가)
- `GET /api/export-apk/download` — PIN 로그인 필요(401), 기록 없음/파일 없음(404),
  `application/vnd.android.package-archive` + `Content-Disposition: attachment` 로 **실제 파일** 전송
- 실제 HTTP 서버(8765 방식)로 쿠키 세션 다운로드가 끝까지 되는지
- 폰 화면(HTML)에 [⬇️ 내 폰으로 바로 다운받기] 버튼과 카드가 있는지
"""

from __future__ import annotations

import importlib.util
import json
import socket
import sys
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from urllib.parse import unquote
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.tests import fake_tk  # noqa: E402

MODULE_PATH = ROOT / "tools" / "pickle-launcher" / "pickle_launcher.py"

_spec = importlib.util.spec_from_file_location("pickle_launcher_apk", MODULE_PATH)
assert _spec and _spec.loader
pl = importlib.util.module_from_spec(_spec)
sys.modules["pickle_launcher_apk"] = pl
_spec.loader.exec_module(pl)

PIN = "123456"


# ──────────────────────────────────────────────────────────────
# 도우미
# ──────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch):
    """모든 테스트가 홈 폴더의 진짜 설정 파일을 건드리지 않게 한다."""
    monkeypatch.setenv("PICKLE_LAUNCHER_TELEGRAM", str(tmp_path / "telegram.json"))
    monkeypatch.setenv("PICKLE_LAUNCHER_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("PICKLE_LAUNCHER_TUNNEL_TOKENS", raising=False)
    return tmp_path


def make_config(**overrides) -> dict[str, object]:
    config = dict(pl.DEFAULT_CONFIG)
    config.update(overrides)
    return config


def make_apk(folder: Path, name: str = "인사이트_나우_20261208_1030.apk", size: int = 64 * 1024) -> Path:
    apk = folder / name
    apk.write_bytes(b"PK\x03\x04" + bytes(range(256)) * (size // 256 + 1))
    return apk


class FakeController:
    """화면(Tk) 대신 상태 목록만 돌려주는 최소 실행기."""

    def __init__(self, records=None):
        self.records = list(records or [])

    def snapshot(self, host: str = "") -> dict:
        return {"ok": True, "projects": []}

    def logs(self, since: object = 0, limit: int = 300) -> dict:
        return {"ok": True, "lines": [], "next": 0}

    def perform(self, action: str, project: str = "", target: str = "") -> tuple[bool, str]:
        return True, "ok"

    def export_apks(self) -> list[dict[str, object]]:
        return list(self.records)


def build_router(tmp_path, records=None):
    pins = pl.MobilePinStore({"mobile_pin": PIN}, tmp_path / "config.json")
    controller = FakeController(records)
    router = pl.RemoteRouter(controller, pins)
    login = router.handle("POST", "/api/login", {}, {}, json.dumps({"pin": PIN}).encode("utf-8"))
    token = json.loads(login.body.decode("utf-8"))["token"]
    headers = {"Authorization": f"Bearer {token}", pl.MOBILE_CSRF_HEADER: "1"}
    return router, controller, headers


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


# ──────────────────────────────────────────────────────────────
# 1. 상태 기록
# ──────────────────────────────────────────────────────────────


def test_version_is_1_6_14():
    assert pl.APP_VERSION == "1.6.14"


def test_record_exported_apk_keeps_path_name_size_time_project(tmp_path):
    apk = make_apk(tmp_path, size=128 * 1024)
    config = make_config()

    record = pl.record_exported_apk(config, apk, "인사이트 나우", when=1_800_000_000)

    assert record["path"] == str(apk)
    assert record["name"] == apk.name
    assert record["size"] == apk.stat().st_size
    assert record["created_text"].startswith("20")
    assert record["project"] == "인사이트 나우"
    assert config["last_export_apk"] == record
    assert config["export_apk_history"][0] == record


def test_record_exported_apk_dedupes_and_limits_history(tmp_path):
    config = make_config()
    files = [make_apk(tmp_path, f"앱_{index}.apk", size=1024) for index in range(4)]
    for apk in files:
        pl.record_exported_apk(config, apk, "앱")

    # 같은 파일을 다시 기록해도 목록에 한 번만 남는다
    pl.record_exported_apk(config, files[0], "앱")
    paths = [item["path"] for item in config["export_apk_history"]]
    assert paths[0] == str(files[0])
    assert paths.count(str(files[0])) == 1
    assert len(paths) == 4

    for index in range(20):
        pl.record_exported_apk(config, make_apk(tmp_path, f"많음_{index}.apk", size=512), "앱")
    assert len(config["export_apk_history"]) == pl.EXPORT_APK_HISTORY_LIMIT


def test_record_exported_apk_rejects_non_apk(tmp_path):
    config = make_config()
    other = tmp_path / "메모.txt"
    other.write_text("x", encoding="utf-8")
    with pytest.raises(pl.LauncherError):
        pl.record_exported_apk(config, other, "앱")
    assert config.get("last_export_apk") == {}


def test_exported_apk_records_marks_missing_file(tmp_path):
    apk = make_apk(tmp_path)
    config = make_config()
    pl.record_exported_apk(config, apk, "앱")
    apk.unlink()

    records = pl.exported_apk_records(config)

    assert len(records) == 1
    assert records[0]["exists"] is False
    assert records[0]["size_text"].endswith("KB")


def test_pick_exported_apk_only_uses_recorded_files(tmp_path):
    apk = make_apk(tmp_path)
    config = make_config()
    pl.record_exported_apk(config, apk, "앱")
    records = pl.exported_apk_records(config)

    assert pl.pick_exported_apk(records) == apk
    assert pl.pick_exported_apk(records, "0") == apk
    # 경로 조작·다른 파일 이름은 기록에 없으므로 절대 열리지 않는다
    for bad in ("../etc/passwd", "/etc/passwd", "C:\\Windows\\win.ini", "다른파일.apk", "9"):
        assert pl.pick_exported_apk(records, bad) is None

    apk.unlink()
    assert pl.pick_exported_apk(pl.exported_apk_records(config)) is None


def test_content_disposition_keeps_korean_filename(tmp_path):
    header = pl.content_disposition("인사이트 나우 20261208.apk")

    assert header.startswith("attachment; filename=")
    assert "filename*=UTF-8''" in header
    assert "%EC%9D%B8%EC%82%AC%EC%9D%B4%ED%8A%B8" in header  # 인사이트
    assert '"' in header.split(";")[1]


# ──────────────────────────────────────────────────────────────
# 1-1. 앱당 최신 APK 1개만 — 예전 APK 자동 정리 (v1.6.14)
# ──────────────────────────────────────────────────────────────


def test_apk_export_base_strips_timestamp():
    assert pl.apk_export_base("AI_소설_스튜디오_20261208_1532.apk") == "AI_소설_스튜디오"
    assert pl.apk_export_base("AI_소설_스튜디오_20261208_1532_2.apk") == "AI_소설_스튜디오"
    assert pl.apk_export_base("인사이트_나우_20261208_1030.APK") == "인사이트_나우"
    assert pl.apk_export_base("앱_2_20261208_1532.apk") == "앱_2"
    # 런처가 만든 모양이 아니면 확장자만 뗀 이름 그대로 (사용자가 직접 넣은 파일)
    assert pl.apk_export_base("myapp.apk") == "myapp"
    assert pl.apk_export_base("AI_소설_스튜디오.apk") == "AI_소설_스튜디오"


def test_prune_older_apks_keeps_only_latest_per_app(tmp_path):
    old1 = make_apk(tmp_path, "AI_소설_스튜디오_20261208_1507.apk", size=1024)
    old2 = make_apk(tmp_path, "AI_소설_스튜디오_20261208_1532.apk", size=1024)
    new = make_apk(tmp_path, "AI_소설_스튜디오_20261208_1601.apk", size=2048)
    other = make_apk(tmp_path, "인사이트_나우_20261208_1030.apk", size=1024)
    manual = make_apk(tmp_path, "myapp.apk", size=512)
    memo = tmp_path / "메모.txt"
    memo.write_text("건드리지 마세요", encoding="utf-8")

    removed = pl.prune_older_apks(tmp_path, new)

    assert sorted(item.name for item in removed) == sorted([old1.name, old2.name])
    assert new.is_file()  # 방금 만든 파일은 그대로
    assert other.is_file()  # 다른 프로젝트 APK 는 그대로
    assert manual.is_file()  # 사용자가 직접 넣은 APK 는 그대로
    assert memo.is_file()
    left = sorted(item.name for item in tmp_path.iterdir() if item.suffix.lower() == ".apk")
    assert left == sorted([new.name, other.name, manual.name])


def test_prune_older_apks_leaves_user_file_named_like_app(tmp_path):
    """이름이 앱 이름과 같아도 타임스탬프가 없으면(런처가 만든 모양이 아니면) 지우지 않는다."""
    new = make_apk(tmp_path, "AI_소설_스튜디오_20261208_1601.apk", size=2048)
    kept = make_apk(tmp_path, "AI_소설_스튜디오.apk", size=1024)
    stamped = make_apk(tmp_path, "AI_소설_스튜디오_20261208_1507.apk", size=1024)

    removed = pl.prune_older_apks(tmp_path, new, base="AI_소설_스튜디오")

    assert [item.name for item in removed] == [stamped.name]
    assert kept.is_file() and new.is_file()


def test_prune_older_apks_without_folder_or_base(tmp_path):
    new = make_apk(tmp_path, "AI_소설_스튜디오_20261208_1601.apk")
    assert pl.prune_older_apks(tmp_path / "없는폴더", new) == []
    missing = tmp_path / "없는파일.apk"
    assert pl.prune_older_apks(tmp_path, missing) == []


def test_export_step_cleans_previous_apk_of_same_app(tmp_path, monkeypatch):
    """[📦 APK 파일 만들기] 단계가 실제로 예전 APK 를 지우고 로그·기록을 남기는지."""
    monkeypatch.setattr(pl, "reveal_in_folder", lambda path: None)
    source = tmp_path / "build" / "app-release.apk"
    source.parent.mkdir()
    source.write_bytes(b"PK\x03\x04 build")
    folder = tmp_path / "out"
    folder.mkdir()
    old = make_apk(folder, "AI_소설_스튜디오_20261208_1507.apk", size=1024)
    other = make_apk(folder, "인사이트_나우_20261208_1030.apk", size=1024)
    events: list[tuple[str, object]] = []
    runner = pl.TaskRunner([], tmp_path, events.append, job_label="AI 소설 스튜디오")
    step = pl.Step(
        kind="export",
        title="AI 소설 스튜디오",
        args=[str(source)],
        export_dir=str(folder),
        export_name="AI_소설_스튜디오_20261208_1601.apk",
    )

    runner._run_export(step)

    left = sorted(item.name for item in folder.iterdir())
    assert left == ["AI_소설_스튜디오_20261208_1601.apk", "인사이트_나우_20261208_1030.apk"]
    assert not old.exists() and other.is_file()
    exported = [payload for kind, payload in events if kind == "apk_exported"]
    assert exported, "폰 리모콘이 내려받을 수 있게 apk_exported 를 알려야 한다"
    assert Path(exported[0][0]).name == "AI_소설_스튜디오_20261208_1601.apk"
    logs = [str(payload[0]) for kind, payload in events if kind == "log"]
    assert any("정리" in line for line in logs)


def test_record_exported_apk_keeps_one_record_per_app(tmp_path):
    config = make_config()
    old = make_apk(tmp_path, "AI_소설_스튜디오_20261208_1507.apk", size=1024)
    other = make_apk(tmp_path, "인사이트_나우_20261208_1030.apk", size=1024)
    new = make_apk(tmp_path, "AI_소설_스튜디오_20261208_1532.apk", size=2048)
    pl.record_exported_apk(config, old, "AI 소설 스튜디오", when=1_800_000_000)
    pl.record_exported_apk(config, other, "인사이트 나우", when=1_800_000_100)
    pl.record_exported_apk(config, new, "AI 소설 스튜디오", when=1_800_000_200)

    names = [item["name"] for item in config["export_apk_history"]]
    assert names == [new.name, other.name]
    assert [record["name"] for record in pl.exported_apk_records(config)] == [new.name, other.name]


def test_exported_apk_records_hides_legacy_duplicates(tmp_path):
    """v1.6.13 이하가 남긴 상태에 같은 앱 기록이 쌓여 있어도 최신 1개만 보여 준다."""
    old = make_apk(tmp_path, "AI_소설_스튜디오_20261208_1507.apk", size=1024)
    new = make_apk(tmp_path, "AI_소설_스튜디오_20261208_1532.apk", size=2048)
    other = make_apk(tmp_path, "인사이트_나우_20261208_1030.apk", size=1024)
    records = [
        pl.export_apk_record(new, "AI 소설 스튜디오", when=1_800_000_200),
        pl.export_apk_record(old, "AI 소설 스튜디오", when=1_800_000_000),
        pl.export_apk_record(other, "인사이트 나우", when=1_800_000_100),
    ]
    config = make_config(last_export_apk=dict(records[0]), export_apk_history=records)

    shown = pl.exported_apk_records(config)

    assert [item["name"] for item in shown] == [new.name, other.name]
    # 목록의 번호(index)로 내려받으면 최신 파일이 온다
    assert pl.pick_exported_apk(shown, "0") == new
    assert pl.pick_exported_apk(shown, "1") == other
    assert pl.pick_exported_apk(shown, old.name) is None  # 정리된 예전 파일은 열리지 않는다


def test_gui_export_drops_previous_apk_of_same_app(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    old = make_apk(tmp_path, "AI_소설_스튜디오_20261208_1507.apk", size=1024)
    new = make_apk(tmp_path, "AI_소설_스튜디오_20261208_1532.apk", size=2048)
    app = pl.LauncherApp(fake_tk.FakeRoot(), make_config(work_dir=str(tmp_path)), tmp_path / "config.json")

    app.queue.put(("apk_exported", (str(old), str(tmp_path), "AI 소설 스튜디오")))
    app._drain_queue()
    app.queue.put(("apk_exported", (str(new), str(tmp_path), "AI 소설 스튜디오")))
    app._drain_queue()

    saved = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert [item["name"] for item in saved["export_apk_history"]] == [new.name]
    snapshot = app.mobile_snapshot("100.64.0.9")
    assert [item["name"] for item in snapshot["export"]["items"]] == [new.name]
    assert snapshot["export"]["latest"]["name"] == new.name


# ──────────────────────────────────────────────────────────────
# 2. 폰 리모콘 API
# ──────────────────────────────────────────────────────────────


def test_download_requires_login(tmp_path):
    apk = make_apk(tmp_path)
    config = make_config()
    pl.record_exported_apk(config, apk, "앱")
    pins = pl.MobilePinStore({"mobile_pin": PIN}, tmp_path / "config.json")
    router = pl.RemoteRouter(FakeController(pl.exported_apk_records(config)), pins)

    for route in (pl.EXPORT_APK_ROUTE, pl.EXPORT_APK_DOWNLOAD_ROUTE):
        response = router.handle("GET", route, {}, {}, b"")
        assert response.status == 401
    # 로그인 전에는 파일(경로)을 아예 쥐여 주지 않는다
    assert router.handle("GET", pl.EXPORT_APK_DOWNLOAD_ROUTE, {}, {}, b"").file_path is None


def test_apk_list_does_not_leak_local_path(tmp_path):
    apk = make_apk(tmp_path)
    config = make_config()
    pl.record_exported_apk(config, apk, "인사이트 나우")
    router, _controller, headers = build_router(tmp_path, pl.exported_apk_records(config))

    response = router.handle("GET", pl.EXPORT_APK_ROUTE, {}, headers, b"")

    assert response.status == 200
    payload = json.loads(response.body.decode("utf-8"))
    assert payload["count"] == 1
    item = payload["items"][0]
    assert item["name"] == apk.name
    assert item["download"] == "/api/export-apk/download?index=0"
    assert "path" not in item
    assert str(tmp_path) not in response.body.decode("utf-8")


def test_download_streams_real_apk_bytes(tmp_path):
    apk = make_apk(tmp_path, size=96 * 1024)
    config = make_config()
    pl.record_exported_apk(config, apk, "앱")
    router, _controller, headers = build_router(tmp_path, pl.exported_apk_records(config))

    response = router.handle("GET", pl.EXPORT_APK_DOWNLOAD_ROUTE, {}, headers, b"")

    assert response.status == 200
    assert response.content_type == "application/vnd.android.package-archive"
    assert response.headers["Content-Disposition"].startswith("attachment;")
    assert apk.name in unquote(response.headers["Content-Disposition"])
    assert response.file_path == apk
    assert response.body_length == apk.stat().st_size
    chunks = list(pl.iter_response_chunks(response, chunk_size=8192))
    assert len(chunks) > 1  # 통째로 올리지 않고 조각내어 보낸다
    assert b"".join(chunks) == apk.read_bytes()


def test_download_selects_by_index_and_name(tmp_path):
    older = make_apk(tmp_path, "오래된_앱.apk", size=1024)
    newer = make_apk(tmp_path, "새_앱.apk", size=2048)
    config = make_config()
    pl.record_exported_apk(config, older, "앱", when=1_800_000_000)
    pl.record_exported_apk(config, newer, "앱", when=1_800_000_100)
    router, _controller, headers = build_router(tmp_path, pl.exported_apk_records(config))

    latest = router.handle("GET", pl.EXPORT_APK_DOWNLOAD_ROUTE, {}, headers, b"")
    assert latest.file_path == newer
    by_index = router.handle("GET", pl.EXPORT_APK_DOWNLOAD_ROUTE, {"index": ["1"]}, headers, b"")
    assert by_index.file_path == older
    by_name = router.handle("GET", pl.EXPORT_APK_DOWNLOAD_ROUTE, {"name": ["새_앱.apk"]}, headers, b"")
    assert by_name.file_path == newer


def test_download_404_when_nothing_recorded(tmp_path):
    router, _controller, headers = build_router(tmp_path, [])

    response = router.handle("GET", pl.EXPORT_APK_DOWNLOAD_ROUTE, {}, headers, b"")

    assert response.status == 404
    payload = json.loads(response.body.decode("utf-8"))
    assert payload["ok"] is False
    assert "APK 파일" in payload["error"]


def test_download_404_when_file_deleted(tmp_path):
    apk = make_apk(tmp_path)
    config = make_config()
    pl.record_exported_apk(config, apk, "앱")
    records = pl.exported_apk_records(config)
    apk.unlink()
    router, _controller, headers = build_router(tmp_path, pl.exported_apk_records(config))
    assert records  # 기록은 남아 있지만

    response = router.handle("GET", pl.EXPORT_APK_DOWNLOAD_ROUTE, {}, headers, b"")

    assert response.status == 404
    assert response.file_path is None  # 지워진 파일은 내보내지 않는다


def test_download_rejects_traversal_name(tmp_path):
    apk = make_apk(tmp_path)
    config = make_config()
    pl.record_exported_apk(config, apk, "앱")
    secret = tmp_path.parent / "secret.apk"
    secret.write_bytes(b"not-yours")
    router, _controller, headers = build_router(tmp_path, pl.exported_apk_records(config))

    for bad in ("../secret.apk", str(secret), "..\\secret.apk", "%2e%2e%2fsecret.apk"):
        response = router.handle("GET", pl.EXPORT_APK_DOWNLOAD_ROUTE, {"name": [bad]}, headers, b"")
        assert response.status == 404
        assert response.file_path is None


def test_download_endpoint_rejects_post(tmp_path):
    router, _controller, headers = build_router(tmp_path, [])

    response = router.handle("POST", pl.EXPORT_APK_DOWNLOAD_ROUTE, {}, headers, b"{}")

    assert response.status == 404  # POST 경로에는 없는 주소 (파일을 바꾸는 요청 불가)


# ──────────────────────────────────────────────────────────────
# 3. 실제 HTTP 서버 (폰 브라우저와 같은 길)
# ──────────────────────────────────────────────────────────────


def test_real_server_serves_apk_with_cookie(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    apk = make_apk(tmp_path, "인사이트_나우_20261208_1030.apk", size=200 * 1024)
    payload = apk.read_bytes()
    config = make_config(work_dir=str(tmp_path), mobile_pin=PIN)
    pl.record_exported_apk(config, apk, "인사이트 나우")
    app = pl.LauncherApp(fake_tk.FakeRoot(), config, tmp_path / "config.json")

    server = pl.MobileRemoteServer(pl.LauncherRemoteBridge(app), app.pin_store, host="127.0.0.1", port=free_port())
    started, message = server.start()
    assert started, message
    try:
        base = f"http://127.0.0.1:{server.port}"
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))

        login = urllib.request.Request(
            base + "/api/login",
            data=json.dumps({"pin": PIN}).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with opener.open(login, timeout=10) as response:  # noqa: S310 - 테스트용 로컬 주소
            assert response.status == 200
            json.loads(response.read().decode("utf-8"))

        # 폰 브라우저의 <a href> 처럼 쿠키만으로 받는다 (Authorization 헤더 없음)
        with opener.open(base + "/api/export-apk/download", timeout=20) as response:  # noqa: S310
            body = response.read()
            assert response.status == 200
            assert response.headers.get("Content-Type") == "application/vnd.android.package-archive"
            disposition = response.headers.get("Content-Disposition") or ""
            assert disposition.startswith("attachment;")
            assert "filename*=UTF-8''" in disposition
            assert int(response.headers.get("Content-Length") or 0) == len(payload)
        assert body == payload

        # 로그인하지 않은 채로는 401 (다른 사람 폰에서 받을 수 없다)
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            urllib.request.urlopen(base + "/api/export-apk/download", timeout=10)  # noqa: S310
        assert excinfo.value.code == 401
    finally:
        server.stop()


# ──────────────────────────────────────────────────────────────
# 4. 화면 연결 (Tk 스텁)
# ──────────────────────────────────────────────────────────────


def test_gui_records_exported_apk_and_shows_it(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    apk = make_apk(tmp_path, size=4096)
    app = pl.LauncherApp(fake_tk.FakeRoot(), make_config(work_dir=str(tmp_path)), tmp_path / "config.json")

    app.queue.put(("apk_exported", (str(apk), str(tmp_path), "인사이트 나우")))
    app._drain_queue()

    saved = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert saved["last_export_apk"]["path"] == str(apk)
    assert saved["last_export_apk"]["size"] == apk.stat().st_size
    assert saved["last_export_apk"]["project"] == "인사이트 나우"

    snapshot = app.mobile_snapshot("100.64.0.9")
    latest = snapshot["export"]["latest"]
    assert latest["name"] == apk.name
    assert latest["exists"] is True
    assert latest["download"] == "/api/export-apk/download?index=0"
    assert "path" not in latest


def test_gui_snapshot_without_export_is_empty(tmp_path, monkeypatch):
    fake_tk.install(monkeypatch, pl)
    app = pl.LauncherApp(fake_tk.FakeRoot(), make_config(work_dir=str(tmp_path)), tmp_path / "config.json")

    snapshot = app.mobile_snapshot("100.64.0.9")

    assert snapshot["export"]["items"] == []
    assert snapshot["export"]["latest"] is None
    assert app.export_apks() == []


def test_mobile_html_has_direct_download_card():
    html = pl.mobile_html("1.6.11")

    for needle in (
        "apkBadge",
        "apkBox",
        "renderExport",
        "/api/export-apk/download",
        "내 폰으로 바로 다운받기",
        'setAttribute("download"',
        "blobMode",
        "1.6.11",
    ):
        assert needle in html


def test_mobile_html_says_one_latest_apk_per_app():
    html = pl.mobile_html()

    assert "앱마다 최신 1개만" in html
    assert "예전 APK 는 자동 정리" in html
    assert "ready.slice(0, 6)" in html
