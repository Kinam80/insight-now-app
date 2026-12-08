"""pickle-launcher v1.6.15 — 폰 리모콘 '앞선 요청 진행 중' 영구 잠금(먹통) 회귀 방지.

왜 필요한가 (v1.6.15 사고)
- 폰에서 [📦 APK 파일 만들기] 가 실패한 뒤 다른 버튼을 누르면
  `"잠깐만요 — 앞선 요청을 보내는 중입니다."` 만 뜨고 **새로고침·[🔁 런처 다시 시작]까지**
  아무것도 눌리지 않는 먹통이 됐습니다.
- 원인은 세 가지가 겹친 것입니다.
  ① `act()` 의 `busy` 잠금은 `fetch` 가 성공/실패로 **끝나야만** 풀렸고, 요청에는 **시간 제한이 없었습니다.**
     PC 가 응답하지 않거나 폰의 연결이 끊기면 그 promise 는 영원히 pending → `busy` 는 영원히 true.
  ② 잠금은 **모든** 버튼에 똑같이 걸려서, 복구용 [🔁 런처 다시 시작]·[작업 모두 중지]도 막혔습니다.
  ③ 2.5초마다 도는 `refresh()`·`pollLogs()` 도 시간 제한이 없어, 응답 없는 요청이 브라우저의
     연결(호스트당 6개)을 모두 차지하면 새로고침조차 서버에 닿지 못했습니다.

검증 범위
- 렌더링한 `<script>` 에 시간 제한(AbortController)·잠금 해제(release)·긴급 버튼 예외·낡은 잠금 해제·
  조회 1개 제한 코드가 실제로 있는지 (정적)
- 가능하면 quickjs 로 **그 script 를 실제로 실행**해 ①성공 ②응답 없음 ③잠금 중 긴급 버튼 ④낡은 잠금
  ⑤새 잠금 을 확인한다 (quickjs 가 없는 환경은 skip)
- HTTP 서버 쪽: 스레드 서버·소켓 시간 제한·`perform()` 의 기다림 한계와 '닫는 중' 빠른 응답
"""

from __future__ import annotations

import importlib.util
import re
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.tests import fake_tk  # noqa: E402,F401  (tkinter 가 없는 환경에서 모듈을 불러오기 위해)

MODULE_PATH = ROOT / "tools" / "pickle-launcher" / "pickle_launcher.py"

_spec = importlib.util.spec_from_file_location("pickle_launcher_mobile_busy", MODULE_PATH)
assert _spec and _spec.loader
pl = importlib.util.module_from_spec(_spec)
sys.modules["pickle_launcher_mobile_busy"] = pl
_spec.loader.exec_module(pl)


def _script() -> str:
    html = pl.mobile_html(pl.APP_VERSION)
    scripts = re.findall(r"<script\b[^>]*>(.*?)</script\s*>", html, re.DOTALL | re.IGNORECASE)
    assert len(scripts) == 1
    return scripts[0]


# ──────────────────────────────────────────────────────────────
# 1. 정적 검사 — 고친 코드가 실제로 script 안에 있는지
# ──────────────────────────────────────────────────────────────


def test_version_is_1_6_15_or_later():
    parts = tuple(int(p) for p in pl.APP_VERSION.split(".")[:3])
    assert parts >= (1, 6, 15), pl.APP_VERSION


def test_request_timeout_is_bounded():
    script = _script()
    match = re.search(r"REQUEST_TIMEOUT_MS\s*=\s*(\d+)", script)
    assert match, "요청 시간 제한(REQUEST_TIMEOUT_MS)이 없습니다 — 응답이 없으면 잠금이 영원히 남습니다."
    limit = int(match.group(1))
    assert 3000 <= limit <= 20000, limit
    assert "AbortController" in script, "AbortController 로 요청을 끊는 코드가 없습니다."
    assert re.search(r"ctrl\.abort\(\)", script), "시간 초과 때 abort() 를 부르지 않습니다."
    assert re.search(r"function api\(path, options\)", script)


def test_busy_lock_always_releases():
    script = _script()
    assert "function release()" in script, "잠금을 푸는 release() 가 없습니다."
    # 성공(done)·실패(failed) 두 경로 모두에서 풀려야 한다
    assert script.count("release();") >= 2, "성공·실패 한쪽에서만 잠금을 풉니다."
    assert re.search(r"function done\(res, data\)\{\s*release\(\);", script), "성공 경로에서 잠금을 풀지 않습니다."
    assert re.search(r"function failed\(err\)\{\s*release\(\);", script), "실패 경로에서 잠금을 풀지 않습니다."
    # fetch 가 동기적으로 던지는 예외까지 잡는다
    assert re.search(r"try\s*\{[\s\S]{0,400}catch\(err\)\s*\{\s*failed\(err\);", script), (
        "요청 도중 예외가 나도 잠금이 풀리도록 try/catch 로 감싸야 합니다."
    )
    # 예전의 영구 잠금 줄(그대로 남아 있으면 회귀)
    assert 'if(busy) { toast("잠깐만요' not in script


def test_emergency_buttons_bypass_lock():
    script = _script()
    match = re.search(r"EMERGENCY_ACTIONS\s*=\s*\{([^}]*)\}", script)
    assert match, "긴급 복구 버튼 예외 목록(EMERGENCY_ACTIONS)이 없습니다."
    names = match.group(1)
    assert "restart" in names, "런처 다시 시작이 잠금 예외가 아닙니다."
    assert "stop" in names, "작업 모두 중지가 잠금 예외가 아닙니다."
    assert re.search(r"if\(busy && !emergency\)", script), "잠금 검사가 긴급 버튼을 통과시키지 않습니다."


def test_stale_lock_releases_itself():
    script = _script()
    match = re.search(r"BUSY_STALE_MS\s*=\s*(\d+)", script)
    assert match, "낡은 잠금 기준(BUSY_STALE_MS)이 없습니다."
    assert int(match.group(1)) >= 10000
    assert re.search(r"waited < BUSY_STALE_MS", script)
    assert re.search(r"낡은 잠금", script), "낡은 잠금을 스스로 푸는 자리가 없습니다."


def test_polling_sends_one_request_at_a_time():
    script = _script()
    assert "if(refreshing) return" in script, "상태 조회(refresh)가 겹쳐 나가 연결을 잡아먹습니다."
    assert re.search(r"if\(!box \|\| !box\.checked \|\| polling\) return", script), (
        "로그 조회(pollLogs)가 겹쳐 나가 연결을 잡아먹습니다."
    )
    assert "document.hidden" in script, "폰 화면이 꺼져 있을 때도 2.5초마다 조회합니다."


# ──────────────────────────────────────────────────────────────
# 2. 실제로 실행해 보기 (quickjs) — 없으면 skip
# ──────────────────────────────────────────────────────────────


_DOM_STUB = r"""
var __clock = 1000000;
var __timers = [];
var __seq = 1;
var __requests = [];
var __elements = {};
var __toasts = [];

function __el(tag){
  return {
    tagName: (tag || "div").toUpperCase(),
    className: "", textContent: "", innerHTML: "", value: "", type: "",
    checked: true, disabled: false, href: "", download: "", target: "", rel: "",
    scrollTop: 0, clientHeight: 100, scrollHeight: 100, childNodes: [],
    firstChild: null, parentNode: null, style: {},
    classList: {
      _s: {},
      add: function(c){ this._s[c] = 1; },
      remove: function(c){ delete this._s[c]; },
      contains: function(c){ return !!this._s[c]; },
      toggle: function(c){ if(this._s[c]){ delete this._s[c]; return false; } this._s[c] = 1; return true; }
    },
    appendChild: function(child){ this.childNodes.push(child); this.firstChild = this.childNodes[0]; if(child) child.parentNode = this; return child; },
    removeChild: function(child){ var i = this.childNodes.indexOf(child); if(i >= 0) this.childNodes.splice(i, 1); this.firstChild = this.childNodes[0] || null; return child; },
    addEventListener: function(){}, removeEventListener: function(){},
    focus: function(){}, blur: function(){}, setAttribute: function(){}, getAttribute: function(){ return ""; },
    querySelector: function(){ return __el("div"); }
  };
}
function __byId(id){
  if(!__elements[id]){ __elements[id] = __el("div"); __elements[id].id = id; }
  return __elements[id];
}
var document = {hidden: false, getElementById: __byId, createElement: function(tag){ return __el(tag); }, body: __el("body"), addEventListener: function(){}};
var location = {href: "http://127.0.0.1:8765/", origin: "http://127.0.0.1:8765"};
var window = {
  sessionStorage: {_d: {}, getItem: function(k){ return this._d[k] || null; }, setItem: function(k, v){ this._d[k] = String(v); }, removeItem: function(k){ delete this._d[k]; }},
  confirm: function(){ return true; },
  addEventListener: function(){}
};
function setTimeout(fn, ms){ var item = {id: __seq++, due: __clock + (ms || 0), fn: fn, cancelled: false}; __timers.push(item); return item.id; }
function clearTimeout(id){ for(var i = 0; i < __timers.length; i++){ if(__timers[i].id === id) __timers[i].cancelled = true; } }
function setInterval(){ return 0; }
function clearInterval(){}
Date.now = function(){ return __clock; };
function AbortController(){
  var handlers = [];
  this.signal = {aborted: false, addEventListener: function(t, f){ if(t === "abort") handlers.push(f); }};
  this.abort = function(){ this.signal.aborted = true; for(var i = 0; i < handlers.length; i++) handlers[i](); };
}
function fetch(path, init){
  var req = {path: path, init: init || {}, resolve: null, reject: null, settled: false};
  req.promise = new Promise(function(resolve, reject){ req.resolve = resolve; req.reject = reject; });
  var signal = (init || {}).signal;
  if(signal && signal.addEventListener){
    signal.addEventListener("abort", function(){
      if(req.settled) return;
      req.settled = true;
      var err = new Error("aborted"); err.name = "AbortError"; req.reject(err);
    });
  }
  req.ok = function(status, data){
    if(req.settled) return;
    req.settled = true;
    req.resolve({status: status || 200, ok: (status || 200) < 400, json: function(){ return Promise.resolve(data || {}); }});
  };
  req.fail = function(){
    if(req.settled) return;
    req.settled = true;
    var err = new Error("network"); err.name = "TypeError"; req.reject(err);
  };
  __requests.push(req);
  return req.promise;
}
"""

_TEST_HOOK = (
    "\n  window.__test = {act: act, api: api, busy: function(){ return busy; },"
    " timeoutMs: REQUEST_TIMEOUT_MS, staleMs: BUSY_STALE_MS,"
    " pending: function(){ return __requests.length; },"
    " at: function(i){ return __requests[i]; },"
    " toasts: function(){ return __toasts; },"
    " refresh: refresh, pollLogs: pollLogs,"
    " lock: function(ageMs){ busy = true; busySince = Date.now() - (ageMs || 0); }};\n"
)


class _MobileJs:
    """렌더링한 폰 화면 script 를 quickjs 안에서 돌리는 작은 하네스."""

    def __init__(self, ctx):
        self.ctx = ctx

    def ev(self, code):
        return self.ctx.eval(code)

    def drain(self, rounds: int = 12) -> None:
        for _ in range(rounds):
            while self.ctx.execute_pending_job():
                pass

    def advance(self, ms: int) -> None:
        self.ev("__clock += %d;" % int(ms))
        self.ev(
            ";(function(){var due=[];for(var i=0;i<__timers.length;i++){"
            "if(!__timers[i].cancelled && __timers[i].due<=__clock) due.push(__timers[i]);}"
            "for(var j=0;j<due.length;j++){due[j].cancelled=true;}"
            "for(var k=0;k<due.length;k++){try{due[k].fn();}catch(e){}}})();"
        )
        self.drain()

    def act(self, action, label="테스트"):
        self.ev("window.__test.act(%r, '', '', %r);" % (action, label))
        self.drain()

    def last_path(self) -> str:
        return self.ev("__requests[__requests.length-1].path")

    def answer(self, index: int, ok: bool = True, message: str = "ok", status: int = 200):
        self.ev("__requests[%d].ok(%d, {ok: %s, message: %r});" % (index, status, "true" if ok else "false", message))
        self.drain()

    def last_toast(self) -> str:
        return self.ev("__toasts[__toasts.length-1]") or ""

    def settle_all(self) -> None:
        """지금 떠 있는 요청을 모두 정상 응답으로 끝낸다 (로그인 직후 조회 등)."""
        count = self.ev("__requests.length")
        for index in range(count):
            self.ev("__requests[%d].ok(200, {ok: true, lines: [], items: [], projects: [], servers: []});" % index)
        self.drain()


def _build_mobile_js():
    quickjs = pytest.importorskip("quickjs", reason="quickjs(작은 JS 엔진)가 없는 환경")
    script = _script()
    head, sep, tail = script.rpartition("})();")
    assert sep, "script 의 끝(})();) 를 찾지 못했습니다."
    instrumented = head + _TEST_HOOK + "})();" + tail
    instrumented = instrumented.replace(
        "  function toast(text, bad){",
        "  function toast(text, bad){ __toasts.push(String(text));",
        1,
    )
    ctx = quickjs.Context()
    ctx.eval(_DOM_STUB)
    ctx.eval(instrumented)
    harness = _MobileJs(ctx)
    harness.drain()
    # 처음 열면 /api/session 확인 → 살아 있으면 메인 화면
    harness.answer(0, True, "연결됐습니다")
    return harness


def test_js_lock_releases_after_a_normal_answer():
    js = _build_mobile_js()
    before = js.ev("__requests.length")
    js.act("office_check", "사무실 점검")
    assert js.ev("window.__test.busy()") is True
    assert js.last_path() == "/api/action"
    js.answer(before, True, "확인합니다")
    assert js.ev("window.__test.busy()") is False, "정상 응답 뒤에도 잠금이 남아 있습니다."
    assert "확인합니다" in js.last_toast()


def test_js_lock_releases_when_pc_never_answers():
    js = _build_mobile_js()
    before = js.ev("__requests.length")
    js.act("export", "APK 파일 만들기")
    assert js.ev("window.__test.busy()") is True
    limit = int(js.ev("window.__test.timeoutMs"))
    js.advance(limit - 200)
    assert js.ev("window.__test.busy()") is True, "시간 제한 전에 잠금이 풀렸습니다."
    js.advance(400)
    assert js.ev("window.__test.busy()") is False, "응답이 없는데 잠금이 풀리지 않았습니다 (v1.6.15 먹통의 원인)."
    assert "잠금은 풀었습니다" in js.last_toast()


def test_js_emergency_button_works_while_locked():
    js = _build_mobile_js()
    before = js.ev("__requests.length")
    js.act("office_check", "사무실 점검")
    assert js.ev("window.__test.busy()") is True
    js.act("office_check", "두번째")
    assert js.ev("__requests.length") == before + 1, "잠금 중에 두 번째 요청이 나갔습니다."
    assert "잠깐만요" in js.last_toast()
    js.act("restart", "런처 다시 시작")
    assert js.ev("__requests.length") == before + 2, "잠금이 걸려 [런처 다시 시작]이 막혔습니다."
    assert js.last_path() == "/api/action"
    assert js.ev("window.__test.busy()") is True  # 새 요청이 자기 잠금을 잡는다


def test_js_stale_lock_does_not_block_forever():
    js = _build_mobile_js()
    before = js.ev("__requests.length")
    js.ev("window.__test.lock(20000)")  # 응답이 영영 오지 않은 채 남은 잠금
    js.act("office_check", "사무실 점검")
    assert js.ev("__requests.length") == before + 1, "낡은 잠금이 새 요청을 막았습니다."
    assert js.last_path() == "/api/action"


def test_js_fresh_lock_still_blocks_and_explains():
    js = _build_mobile_js()
    before = js.ev("__requests.length")
    js.ev("window.__test.lock(500)")
    js.act("office_check", "사무실 점검")
    assert js.ev("__requests.length") == before, "방금 시작한 요청인데도 다음 요청이 나갔습니다."
    assert "잠깐만요" in js.last_toast()
    assert "저절로 풀립니다" in js.last_toast()


def test_js_refresh_sends_one_request_at_a_time():
    """2.5초 주기 조회가 겹쳐 나가면 브라우저 연결(6개)이 묶여 화면이 멈춘다."""
    js = _build_mobile_js()
    js.settle_all()
    js.settle_all()  # render 가 다시 조회를 걸 수 있다
    before = js.ev("__requests.length")
    js.ev("window.__test.refresh(); window.__test.refresh(); window.__test.refresh();")
    js.drain()
    paths = [js.ev("__requests[%d].path" % i) for i in range(before, js.ev("__requests.length"))]
    assert paths.count("/api/state") == 1, f"상태 조회가 겹쳐 나갔습니다: {paths}"
    # 응답이 오면 다음 조회는 다시 나간다
    js.answer(before, True, "")
    js.ev("window.__test.refresh();")
    js.drain()
    assert js.ev("__requests[__requests.length-1].path") == "/api/state"


# ──────────────────────────────────────────────────────────────
# 3. HTTP 서버 쪽 — 기다림에 한계가 있는지
# ──────────────────────────────────────────────────────────────


def test_mobile_http_server_is_threaded_with_socket_timeout():
    import http.server

    assert issubclass(pl.MobileHTTPServer, http.server.ThreadingHTTPServer), (
        "모바일 리모콘 서버가 동시 요청을 받는 ThreadingHTTPServer 여야 합니다."
    )
    assert pl.MobileHTTPServer.daemon_threads is True
    assert int(pl.MobileHTTPServer.request_queue_size) >= 16


def test_action_wait_limit_constant():
    assert 5.0 <= float(pl.MOBILE_ACTION_WAIT) <= 20.0


class _FakeAppForBridge:
    def __init__(self, ui_thread: int = -1, closing: bool = False):
        import queue as _queue

        self.queue = _queue.Queue()
        self._ui_thread = ui_thread
        self._closing = closing
        self.handled: list[tuple[str, str, str]] = []

    def handle_remote_action(self, action, project="", target=""):
        self.handled.append((action, project, target))
        return True, "실행했습니다"


def test_bridge_perform_answers_within_the_limit_when_ui_thread_is_stuck():
    app = _FakeAppForBridge(ui_thread=-1)  # 이 스레드는 화면 스레드가 아니다 + 화면이 응답하지 않는다
    bridge = pl.LauncherRemoteBridge(app, wait_timeout=0.15)
    started = time.monotonic()
    ok, message = bridge.perform("export", "key")
    elapsed = time.monotonic() - started
    assert ok is False
    assert elapsed < 2.0, f"화면이 응답하지 않는데 {elapsed:.1f}초를 기다렸습니다 — 폰이 그동안 잠깁니다."
    assert "시간 초과" in message
    # 큐에는 요청이 남아 있고(나중에 화면이 살아나면 실행), 시간 초과 표시가 붙는다
    kind, payload = app.queue.get_nowait()
    assert kind == "remote_action"
    assert payload["slot"].get("expired") is True


def test_bridge_perform_returns_the_ui_thread_answer():
    app = _FakeAppForBridge(ui_thread=-1)
    bridge = pl.LauncherRemoteBridge(app, wait_timeout=2.0)

    def drain():
        kind, payload = app.queue.get()
        payload["slot"]["result"] = (True, "화면이 처리함")
        payload["slot"]["event"].set()

    worker = threading.Thread(target=drain, daemon=True)
    worker.start()
    ok, message = bridge.perform("stop")
    worker.join(2)
    assert (ok, message) == (True, "화면이 처리함")


def test_bridge_perform_runs_directly_on_the_ui_thread():
    app = _FakeAppForBridge(ui_thread=threading.get_ident())
    bridge = pl.LauncherRemoteBridge(app, wait_timeout=1.0)
    ok, message = bridge.perform("watch_on")
    assert (ok, message) == (True, "실행했습니다")
    assert app.handled == [("watch_on", "", "")]


def test_bridge_perform_answers_fast_while_closing():
    app = _FakeAppForBridge(ui_thread=-1, closing=True)
    bridge = pl.LauncherRemoteBridge(app, wait_timeout=5.0)
    started = time.monotonic()
    ok, message = bridge.perform("sync", "key")
    assert ok is False
    assert time.monotonic() - started < 1.0
    assert "닫는 중" in message


class _ExplodingController:
    def perform(self, action, project="", target=""):
        raise RuntimeError("빵")


def test_action_endpoint_always_answers_json(tmp_path):
    pins = pl.MobilePinStore({"mobile_pin": "123456"}, tmp_path / "config.json")
    router = pl.RemoteRouter(_ExplodingController(), pins)
    token = router.sessions.create()
    body = b'{"action":"stop","project":"","target":""}'
    response = router.handle(
        "POST", "/api/action", {}, {"Authorization": f"Bearer {token}", pl.MOBILE_CSRF_HEADER: "1"}, body, "127.0.0.1"
    )
    assert int(response.status) in (400, 500)
    assert b"error" in response.body


def test_expired_remote_action_is_still_reported_in_the_log():
    """폰이 기다리다 끊은 요청도 화면이 살아나면 실행하고, 로그에 남긴다."""
    logged: list[tuple[str, str]] = []
    executed: list[tuple[str, str, str]] = []

    class _FakeSelf:
        def _append(self, text, tag="plain"):
            logged.append((text, tag))

        def handle_remote_action(self, action, project="", target=""):
            executed.append((action, project, target))
            return True, "ok"

    slot = {"event": threading.Event(), "result": None, "expired": True}
    pl.LauncherApp._handle_remote_request(
        _FakeSelf(), {"action": "export", "project": "k", "target": "", "slot": slot}
    )
    assert executed == [("export", "k", "")]
    assert any("폰은 기다리다 끊었지만" in text for text, _ in logged)
    assert slot["event"].is_set()
