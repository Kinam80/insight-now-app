"""Supabase 연결과 일시적 네트워크 오류 복구.

이 앱은 Render 무료 인스턴스에서 여러 스레드(동기 엔드포인트)가 **하나의**
Supabase REST 클라이언트를 함께 사용합니다. 예전에는 postgrest-py가 만든
HTTP/2 클라이언트를 그대로 썼는데, HTTP/2 연결 하나를 여러 스레드가 동시에
쓰면 스트림 상태가 깨져 요청이 몰릴 때(예: 아레나 도전 연타) 아래 같은 원시
오류가 사용자 화면까지 올라왔습니다.

    BlockingIOError: [Errno 11] Resource temporarily unavailable

그래서 여기서는

1. HTTP/2를 끈 HTTP/1.1 연결 풀을 직접 만들어 넘기고(`http2=False`),
2. 일시적 오류는 짧은 백오프로 다시 시도하며,
3. 재시도 전에 연결 풀을 새로 만들어(오염된 keep-alive 연결 폐기) 복구하고,
4. 그래도 실패하면 화면에 영문 Errno 대신 한국어 안내가 나가도록
   `friendly_message()`를 제공합니다.

호출부는 그대로 `supabase.table(...)`, `supabase.rpc(...)`를 쓰면 됩니다.
"""

from __future__ import annotations

import base64
import errno
import json
import logging
import os
import random
import threading
import time
from typing import Any, Callable

import httpx
from dotenv import load_dotenv
from supabase import Client, ClientOptions, create_client

logger = logging.getLogger(__name__)

load_dotenv()

SUPABASE_URL = (os.getenv("SUPABASE_URL") or "").strip()

# 키 이름 후보 — 배포 환경마다 서버 전용 키를 다른 이름으로 넣습니다.
#   · Render·GitHub Actions : SUPABASE_SECRET_KEY
#   · 사무실 PC(office-server-v2) 키 보관함 : SUPABASE_SERVICE_ROLE_KEY
# 이름이 다르면 서버 전용 키를 찾지 못해 anon 키로 폴백되고, RLS 전면 잠금
# (supabase_rls_lockdown.sql) 뒤에는 `permission denied for table …`(42501) → 500 이 납니다.
# 2026-12-12 사무실 서버 1순위가 정확히 이 이유로 500 을 냈습니다.
PUBLIC_KEY_ENV_NAMES = (
    "SUPABASE_KEY",
    "SUPABASE_ANON_KEY",
    "SUPABASE_SECRET_KEY",
    "SUPABASE_SERVICE_ROLE_KEY",
)
ADMIN_KEY_ENV_NAMES = (
    "SUPABASE_SECRET_KEY",
    "SUPABASE_SERVICE_ROLE_KEY",
    "SUPABASE_KEY",
    "SUPABASE_ANON_KEY",
)


def _first_env_with_name(*names: str) -> tuple[str, str]:
    """여러 환경변수 이름 중 처음으로 값이 있는 것의 (이름, 값).

    앞뒤 공백은 잘라 냅니다(대시보드·키 보관함에 붙여넣을 때 섞이는 공백 방지).
    없는 경우 ("", "")입니다.
    """
    for name in names:
        value = (os.getenv(name) or "").strip()
        if value:
            return name, value
    return "", ""


# 기존 배포 설정과의 호환성을 위해 이름들을 모두 지원합니다.
SUPABASE_KEY_ENV, SUPABASE_KEY = _first_env_with_name(*PUBLIC_KEY_ENV_NAMES)
# 인증 fallback에서 사용할 공개 키를 명시적으로 노출합니다.
# 별도의 ANON 키가 있으면 반드시 그것을 우선 사용하고,
# 구형 배포 환경에서는 기존 SUPABASE_KEY로 호환합니다.
SUPABASE_ANON_KEY = (os.getenv("SUPABASE_ANON_KEY") or "").strip() or SUPABASE_KEY
# 뉴스 수집·관리 작업처럼 RLS 를 통과해야 하는 서버 작업용 키입니다.
# 서버 전용 키(Secret / Service role)가 없으면 anon 키로 폴백되며, 그 경우 RLS 잠금 뒤
# 읽기·쓰기가 42501 로 거부될 수 있습니다 — 아래 로그로 어느 이름을 썼는지 남깁니다.
SUPABASE_ADMIN_KEY_ENV, SUPABASE_ADMIN_KEY = _first_env_with_name(*ADMIN_KEY_ENV_NAMES)
if not SUPABASE_ADMIN_KEY:
    SUPABASE_ADMIN_KEY_ENV, SUPABASE_ADMIN_KEY = SUPABASE_KEY_ENV, SUPABASE_KEY


def key_role(key: str) -> str:
    """키가 어떤 역할의 키인지 **이름만** 알아냅니다(키 값은 돌려주지 않음).

    새 키 형식(`sb_secret_…` = 서버 전용, `sb_publishable_…` = 공개)과
    구 형식 JWT(`role` 클레임)를 모두 봅니다. 진단 로그·상태 확인용입니다.
    """
    text = (key or "").strip()
    if not text:
        return "none"
    if text.startswith("sb_secret_"):
        return "service_role"
    if text.startswith("sb_publishable_"):
        return "anon"
    parts = text.split(".")
    if len(parts) == 3:
        try:
            payload = parts[1] + "=" * (-len(parts[1]) % 4)
            data = json.loads(base64.urlsafe_b64decode(payload.encode("ascii")))
            return str(data.get("role") or "unknown")
        except Exception:  # noqa: BLE001 - 형식이 다르면 unknown
            return "unknown"
    return "unknown"


#: 지금 서버 전용 작업에 쓰이는 키의 역할(`service_role` 이어야 RLS 를 통과합니다).
SUPABASE_ADMIN_KEY_ROLE = key_role(SUPABASE_ADMIN_KEY)

if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError(
        "Supabase 환경변수가 없습니다. SUPABASE_URL과 "
        "SUPABASE_SECRET_KEY(또는 SUPABASE_SERVICE_ROLE_KEY·SUPABASE_ANON_KEY)를 설정하세요."
    )

if SUPABASE_ADMIN_KEY_ROLE in ("anon", "publishable"):
    logger.warning(
        "서버 전용 Supabase 키가 없어 %s 의 공개 키로 동작합니다 — RLS 잠금 뒤 "
        "읽기·쓰기가 42501(permission denied)로 실패할 수 있습니다. "
        "SUPABASE_SECRET_KEY 또는 SUPABASE_SERVICE_ROLE_KEY 를 넣어 주세요.",
        SUPABASE_ADMIN_KEY_ENV or "(미설정)",
    )

# ---------------------------------------------------------------------------
# HTTP 설정 — HTTP/2 비활성 · 연결 풀 크기 제한
# ---------------------------------------------------------------------------

#: 요청 하나가 기다릴 최대 시간(초).
HTTP_TIMEOUT_SECONDS = 20.0
#: 연결을 맺을 때 기다릴 최대 시간(초).
HTTP_CONNECT_TIMEOUT_SECONDS = 10.0
#: 동시에 열 수 있는 연결 수 상한(스레드풀이 소켓을 무한정 늘리지 않게).
HTTP_MAX_CONNECTIONS = 24
#: 재사용을 위해 남겨 둘 keep-alive 연결 수.
HTTP_MAX_KEEPALIVE = 8

_TRANSIENT_ERRNOS = {
    errno.EAGAIN,
    errno.EWOULDBLOCK,
    errno.EMFILE,
    errno.ENFILE,
    errno.ENOMEM,
    errno.ECONNRESET,
    errno.ECONNABORTED,
    errno.ECONNREFUSED,
    errno.ETIMEDOUT,
    errno.EPIPE,
}

#: OSError가 아닌 라이브러리 예외에서도 같은 상황을 알아보기 위한 문구들.
_TRANSIENT_MARKERS = (
    "resource temporarily unavailable",
    "temporarily unavailable",
    "connection reset",
    "connection aborted",
    "connection refused",
    "server disconnected",
    "remote protocol error",
    "broken pipe",
    "timed out",
    "try again",
)

FRIENDLY_TRANSIENT_MESSAGE = (
    "서버가 잠시 혼잡해 요청을 처리하지 못했습니다. 몇 초 뒤에 다시 시도해 주세요."
)


def is_transient_error(exc: BaseException | None) -> bool:
    """다시 시도하면 살아날 만한 오류인지 판단합니다.

    `BlockingIOError`(`[Errno 11] Resource temporarily unavailable`), 소켓
    타임아웃, httpx 전송 오류처럼 **같은 요청을 한 번 더 보내면 성공할 수 있는**
    경우만 True입니다. 검증 오류(422)·권한 오류(403) 같은 업무 오류는 False입니다.
    """
    seen: set[int] = set()
    queue: list[BaseException | None] = [exc]
    while queue:
        current = queue.pop(0)
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))

        if isinstance(current, BlockingIOError):
            return True
        if isinstance(
            current,
            (TimeoutError, ConnectionResetError, ConnectionAbortedError, BrokenPipeError),
        ):
            return True
        if isinstance(current, OSError) and current.errno in _TRANSIENT_ERRNOS:
            return True
        if isinstance(current, httpx.TransportError):
            return True

        text = str(current).lower()
        if any(marker in text for marker in _TRANSIENT_MARKERS):
            return True

        # httpcore 예외는 args[0]에 원래 OSError를, 원인은 __cause__에 담아 옵니다.
        queue.extend([current.__cause__, current.__context__])
        for arg in getattr(current, "args", ()) or ():
            if isinstance(arg, BaseException):
                queue.append(arg)
    return False


def friendly_message(
    exc: BaseException, fallback: str = FRIENDLY_TRANSIENT_MESSAGE
) -> str:
    """화면에 보여 줄 안내 문구. 원시 Errno 문구는 그대로 내보내지 않습니다."""
    return fallback


# ---------------------------------------------------------------------------
# 클라이언트 생성·복구
# ---------------------------------------------------------------------------

_client_lock = threading.RLock()
_clients: dict[str, Client] = {}

_stats_lock = threading.Lock()
_stats: dict[str, Any] = {
    "retries": 0,
    "session_resets": 0,
    "transient_failures": 0,
    "last_error": None,
    "last_error_at": None,
}


def _new_http_client() -> httpx.Client:
    """HTTP/2를 끈 HTTP/1.1 연결 풀을 만듭니다.

    HTTP/2 연결은 스레드 안전하지 않아, 동기 요청을 스레드풀로 처리하는 이 앱에는
    HTTP/1.1 연결 풀이 맞습니다.
    """
    return httpx.Client(
        timeout=httpx.Timeout(
            HTTP_TIMEOUT_SECONDS, connect=HTTP_CONNECT_TIMEOUT_SECONDS
        ),
        http2=False,
        limits=httpx.Limits(
            max_connections=HTTP_MAX_CONNECTIONS,
            max_keepalive_connections=HTTP_MAX_KEEPALIVE,
            keepalive_expiry=30.0,
        ),
        follow_redirects=True,
        headers={"X-Client-Info": "insight-now-app/1.0 (httpx; http1)"},
    )


def _build_client(api_key: str) -> Client:
    return create_client(
        str(SUPABASE_URL),
        str(api_key),
        options=ClientOptions(httpx_client=_new_http_client()),
    )


def _close_client(client: Client) -> None:
    try:
        session = getattr(getattr(client, "_postgrest", None), "session", None)
        if session is not None:
            session.close()
    except Exception:  # noqa: BLE001 - 이미 닫혔거나 세션이 없을 수 있음
        logger.debug("postgrest 세션을 닫지 못했습니다", exc_info=True)


def _client(name: str) -> Client:
    """이름별 Supabase 클라이언트를 가져오고, 없으면 만듭니다."""
    api_key = SUPABASE_KEY if name == "supabase" else SUPABASE_ADMIN_KEY
    with _client_lock:
        client = _clients.get(name)
        if client is None:
            client = _build_client(str(api_key))
            _clients[name] = client
        return client


def reset_clients(reason: str = "manual") -> None:
    """연결 풀을 새로 만듭니다(오염된 keep-alive 연결 폐기)."""
    with _client_lock:
        clients = list(_clients.items())
        _clients.clear()
    for _, client in clients:
        _close_client(client)
    with _stats_lock:
        _stats["session_resets"] += 1
    logger.warning("Supabase 연결을 새로 만들었습니다 (reason=%s)", reason)


# ---------------------------------------------------------------------------
# 재시도
# ---------------------------------------------------------------------------


def call_with_retry(
    action: Callable[[], Any],
    *,
    attempts: int = 3,
    base_delay: float = 0.12,
    max_delay: float = 1.2,
    label: str = "",
    on_retry: Callable[[int, BaseException], None] | None = None,
) -> Any:
    """일시적 오류면 짧은 백오프로 다시 시도합니다."""
    last: BaseException | None = None
    total = max(1, attempts)
    for attempt in range(1, total + 1):
        try:
            return action()
        except BaseException as exc:  # noqa: BLE001 - 원래 예외 형태를 보존해 다시 던집니다.
            if not is_transient_error(exc):
                raise
            last = exc
            with _stats_lock:
                _stats["transient_failures"] += 1
                _stats["last_error"] = f"{type(exc).__name__}: {exc}"[:200]
                _stats["last_error_at"] = time.time()
            if attempt >= total:
                raise
            logger.warning(
                "일시적 오류로 재시도합니다 (%s, %d/%d): %s: %s",
                label or "supabase",
                attempt,
                total,
                type(exc).__name__,
                exc,
            )
            if on_retry is not None:
                try:
                    on_retry(attempt, exc)
                except Exception:  # noqa: BLE001 - 복구 실패는 다음 재시도로 이어 갑니다.
                    logger.debug("재시도 준비 중 오류", exc_info=True)
            with _stats_lock:
                _stats["retries"] += 1
            delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
            time.sleep(delay + random.uniform(0, 0.05))
    raise last if last is not None else RuntimeError("재시도에 실패했습니다.")


def retry_stats() -> dict[str, Any]:
    """`/community/phase5/health` 등에서 확인할 수 있는 재시도·연결 상태."""
    with _stats_lock:
        snapshot = dict(_stats)
    snapshot.update(
        {
            "http2": False,
            "max_connections": HTTP_MAX_CONNECTIONS,
            "max_keepalive": HTTP_MAX_KEEPALIVE,
            "timeout_seconds": HTTP_TIMEOUT_SECONDS,
            "clients": sorted(_clients),
            # 어느 이름의 키로 서버 작업을 하는지(값 아님) — 배포 환경 진단용입니다.
            "admin_key_env": SUPABASE_ADMIN_KEY_ENV or "(미설정)",
            "admin_key_role": SUPABASE_ADMIN_KEY_ROLE,
        }
    )
    return snapshot


def reset_stats() -> None:
    """테스트용: 재시도 통계를 비웁니다."""
    with _stats_lock:
        for key in ("retries", "session_resets", "transient_failures"):
            _stats[key] = 0
        _stats["last_error"] = None
        _stats["last_error_at"] = None


# ---------------------------------------------------------------------------
# 체이닝 프록시 — 호출부를 바꾸지 않고 재시도를 붙입니다.
# ---------------------------------------------------------------------------

#: 쓰기(비멱등) 요청은 재시도 횟수를 줄입니다. 이미 반영됐을 수 있기 때문입니다.
_WRITE_METHODS = ("insert", "update", "upsert", "delete", "rpc")


class _RetryingQuery:
    """`supabase.table(...)...execute()` 체인에 재시도를 붙이는 얇은 프록시.

    체인 호출을 기록해 두었다가, 일시적 오류로 재시도할 때는 새 연결 위에
    같은 체인을 다시 세워 실행합니다.
    """

    def __init__(
        self, get_client: Callable[[], Client], root: str, args: tuple, kwargs: dict
    ) -> None:
        self._get_client = get_client
        self._root = root
        self._args = args
        self._kwargs = kwargs
        self._calls: list[tuple[str, tuple, dict]] = []
        self._builder = self._build()

    @property
    def _label(self) -> str:
        name = str(self._args[0]) if self._args else ""
        return f"{self._root}:{name}"

    def _build(self) -> Any:
        builder = getattr(self._get_client(), self._root)(*self._args, **self._kwargs)
        for name, args, kwargs in self._calls:
            builder = getattr(builder, name)(*args, **kwargs)
        return builder

    def _is_write(self) -> bool:
        return any(name in _WRITE_METHODS for name, _, _ in self._calls)

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        attribute = getattr(self._builder, name)
        if not callable(attribute):
            return attribute

        def recorder(*args: Any, **kwargs: Any) -> "_RetryingQuery":
            self._calls.append((name, args, kwargs))
            self._builder = getattr(self._builder, name)(*args, **kwargs)
            return self

        return recorder

    def execute(self) -> Any:
        attempts = 2 if self._is_write() else 3

        def on_retry(_attempt: int, _exc: BaseException) -> None:
            # 오염된 연결을 버리고 새 연결 위에서 체인을 다시 세웁니다.
            reset_clients("transient error")
            self._builder = self._build()

        return call_with_retry(
            lambda: self._builder.execute(),
            attempts=attempts,
            label=self._label,
            on_retry=on_retry,
        )


class _RetryingClient:
    """Supabase `Client`처럼 쓰는 프록시(`table`·`rpc`만 감쌉니다)."""

    def __init__(self, name: str) -> None:
        self._name = name

    def _client(self) -> Client:
        return _client(self._name)

    def table(self, table_name: str) -> _RetryingQuery:
        return _RetryingQuery(self._client, "table", (table_name,), {})

    def rpc(self, fn: str, params: dict | None = None) -> _RetryingQuery:
        return _RetryingQuery(self._client, "rpc", (fn, params), {})

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._client(), name)


# `supabase`(공개 키 클라이언트)는 Supabase Auth 로그인·비밀번호 재설정 같은
# `auth` 스키마 호출에만 씁니다. public 테이블은 RLS 로 anon 권한을 전면 차단했으므로
# (supabase_rls_lockdown.sql) 데이터 읽기·쓰기는 반드시 `supabase_admin`(서버 전용 키)을 쓰세요.
supabase = _RetryingClient("supabase")
supabase_admin = _RetryingClient("supabase_admin")


def reset_supabase_clients() -> None:
    """테스트·진단용 별칭."""
    reset_clients("explicit")
