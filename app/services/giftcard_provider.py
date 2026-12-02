"""기프티콘 발송 어댑터 — 수동 발송에서 상용 기프티콘 API로 코드 수정 없이 전환.

지금은 관리자가 상품권 번호를 직접 입력하는 **수동 발송**이 기본입니다. 하지만 상용
기프티콘 API(예: 센드비·쿠프마케팅·기프티쇼 비즈)를 계약하면 `POST` 한 번으로 발송까지
자동화할 수 있습니다. 그래서 교환 파이프라인은 발송 주체를 아래 어댑터로 분리했습니다.

- `ManualProvider` (기본): 아무 것도 하지 않고 "수동 처리 대기"를 돌려줍니다.
- `WebhookGiftcardProvider`: `.env`의 `GIFTCARD_WEBHOOK_URL`이 설정되면 자동 활성화됩니다.
  교환 요청을 JSON으로 POST하고, 응답의 상품권 번호를 자동 등록합니다.

전환 방법(코드 수정 0건)
```
# .env
GIFTCARD_WEBHOOK_URL=https://api.example-giftcard.com/v1/issue
GIFTCARD_API_KEY=발급받은_API_키
# 필요하면 강제 지정
GIFTCARD_PROVIDER=manual   # 또는 webhook
```

보안 원칙
- API 키와 URL 전체는 어떤 응답에도 노출하지 않습니다(상태 조회에는 호스트 이름만).
- 발송 실패는 교환 요청을 망가뜨리지 않습니다. 요청은 `requested`로 남고 관리자가 이어서 처리합니다.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass, field
from typing import Any, Mapping
from urllib.parse import urlsplit

URL_ENV = "GIFTCARD_WEBHOOK_URL"
KEY_ENV = "GIFTCARD_API_KEY"
MODE_ENV = "GIFTCARD_PROVIDER"
DEFAULT_TIMEOUT_SECONDS = 8.0

MODE_MANUAL = "manual"
MODE_WEBHOOK = "webhook"

STATUS_FULFILLED = "fulfilled"
STATUS_MANUAL_PENDING = "manual_pending"
STATUS_FAILED = "failed"

_CODE_KEYS = ("voucher_code", "voucherCode", "code", "pin", "barcode", "coupon_code")
_MESSAGE_KEYS = ("message", "note", "detail", "msg")


@dataclass(frozen=True)
class FulfillmentResult:
    """어댑터가 돌려주는 발송 시도 결과."""

    status: str
    provider: str
    voucher_code: str | None = None
    message: str | None = None
    auto: bool = False
    detail: dict[str, Any] = field(default_factory=dict)

    @property
    def fulfilled(self) -> bool:
        return self.status == STATUS_FULFILLED and bool(self.voucher_code)

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "provider": self.provider,
            "auto": self.auto,
            "voucher_code": self.voucher_code,
            "message": self.message,
            "detail": self.detail,
        }


def _post_json(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float) -> tuple[int, str]:
    """웹훅 POST. 테스트에서 이 함수만 바꿔 끼우면 네트워크 없이 검증할 수 있습니다."""
    import httpx

    response = httpx.post(url, json=payload, headers=headers, timeout=timeout)
    return response.status_code, response.text


class ManualProvider:
    """관리자가 직접 상품권 번호를 입력하는 기본 발송 방식."""

    name = MODE_MANUAL
    mode = MODE_MANUAL
    automatic = False
    configured = True

    def request_fulfillment(self, request: Mapping[str, Any]) -> FulfillmentResult:
        return FulfillmentResult(
            status=STATUS_MANUAL_PENDING,
            provider=self.name,
            message="관리자 확인 후 상품권을 발송합니다.",
            auto=False,
            detail={"request_id": request.get("request_id"), "reward_id": request.get("reward_id")},
        )


class WebhookGiftcardProvider:
    """상용 기프티콘 API 웹훅으로 자동 발송하는 어댑터."""

    name = MODE_WEBHOOK
    mode = MODE_WEBHOOK
    automatic = True

    def __init__(self, url: str, api_key: str | None = None, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> None:
        self.url = str(url or "").strip()
        self.api_key = str(api_key or "").strip()
        self.timeout = float(timeout or DEFAULT_TIMEOUT_SECONDS)

    @property
    def configured(self) -> bool:
        return bool(self.url)

    @property
    def host(self) -> str | None:
        try:
            return urlsplit(self.url).hostname
        except ValueError:
            return None

    def build_payload(self, request: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "service": "insight-now",
            "request_id": request.get("request_id"),
            "reward": {
                "id": request.get("reward_id"),
                "name": request.get("reward_name"),
                "cost_points": request.get("cost_points"),
            },
            "recipient": {"nickname": request.get("nickname")},
            "note": request.get("note"),
            "requested_at": request.get("created_at"),
            "currency": "reward_points",
        }

    def request_fulfillment(self, request: Mapping[str, Any]) -> FulfillmentResult:
        if not self.configured:
            return FulfillmentResult(
                status=STATUS_FAILED,
                provider=self.name,
                message="기프티콘 웹훅 URL이 설정되지 않았습니다.",
                auto=True,
            )
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = self.build_payload(request)
        try:
            status_code, text = _post_json(self.url, payload, headers, self.timeout)
        except Exception as exc:  # noqa: BLE001 - 네트워크 실패는 수동 처리로 넘깁니다.
            return FulfillmentResult(
                status=STATUS_FAILED,
                provider=self.name,
                message=f"기프티콘 API 호출에 실패했습니다: {type(exc).__name__}",
                auto=True,
                detail={"request_id": request.get("request_id")},
            )

        body: dict[str, Any] = {}
        if text:
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    body = parsed
            except (TypeError, ValueError):
                body = {}

        if status_code >= 400:
            message = next((str(body[key]) for key in _MESSAGE_KEYS if body.get(key)), None)
            return FulfillmentResult(
                status=STATUS_FAILED,
                provider=self.name,
                message=(message or f"기프티콘 API가 {status_code}로 응답했습니다.")[:200],
                auto=True,
                detail={"status_code": status_code, "request_id": request.get("request_id")},
            )

        code = next(
            (str(body[key]).strip() for key in _CODE_KEYS if str(body.get(key) or "").strip()),
            "",
        )
        if not code:
            message = next((str(body[key]) for key in _MESSAGE_KEYS if body.get(key)), None)
            return FulfillmentResult(
                status=STATUS_MANUAL_PENDING,
                provider=self.name,
                message=(message or "발송 요청은 접수되었지만 상품권 번호가 아직 없습니다.")[:200],
                auto=True,
                detail={"status_code": status_code, "request_id": request.get("request_id")},
            )

        return FulfillmentResult(
            status=STATUS_FULFILLED,
            provider=self.name,
            voucher_code=code,
            message=next((str(body[key]) for key in _MESSAGE_KEYS if body.get(key)), None),
            auto=True,
            detail={"status_code": status_code, "request_id": request.get("request_id")},
        )


_cache_lock = threading.Lock()
_cache: dict[str, Any] = {"signature": None, "provider": None}


def provider_from_env(env: Mapping[str, str] | None = None) -> ManualProvider | WebhookGiftcardProvider:
    values = env if env is not None else os.environ
    url = str(values.get(URL_ENV) or "").strip()
    key = str(values.get(KEY_ENV) or "").strip()
    forced = str(values.get(MODE_ENV) or "").strip().lower()
    if forced == MODE_MANUAL:
        return ManualProvider()
    if url:
        timeout = values.get("GIFTCARD_TIMEOUT_SECONDS")
        try:
            seconds = float(timeout) if timeout else DEFAULT_TIMEOUT_SECONDS
        except (TypeError, ValueError):
            seconds = DEFAULT_TIMEOUT_SECONDS
        return WebhookGiftcardProvider(url, key, seconds)
    return ManualProvider()


def active_provider(env: Mapping[str, str] | None = None) -> ManualProvider | WebhookGiftcardProvider:
    """현재 설정에서 선택된 발송 주체(설정이 바뀌면 자동으로 다시 만듭니다)."""
    values = env if env is not None else os.environ
    signature = (
        str(values.get(URL_ENV) or "").strip(),
        str(values.get(KEY_ENV) or "").strip(),
        str(values.get(MODE_ENV) or "").strip().lower(),
        str(values.get("GIFTCARD_TIMEOUT_SECONDS") or ""),
    )
    with _cache_lock:
        provider = _cache["provider"]
        if provider is not None and _cache["signature"] == signature:
            return provider
    created = provider_from_env(values)
    with _cache_lock:
        _cache["signature"] = signature
        _cache["provider"] = created
    return created


def reset_cache() -> None:
    with _cache_lock:
        _cache["signature"] = None
        _cache["provider"] = None


def provider_status() -> dict[str, Any]:
    """앱·운영 화면에 보여 줄 어댑터 상태(비밀값 제외)."""
    provider = active_provider()
    host = getattr(provider, "host", None)
    return {
        "name": provider.name,
        "mode": provider.mode,
        "automatic": bool(provider.automatic),
        "configured": bool(provider.configured),
        "webhook_host": host,
        "timeout_seconds": getattr(provider, "timeout", None),
        "env": {"url": URL_ENV, "key": KEY_ENV, "mode": MODE_ENV},
        "note": (
            "관리자가 상품권 번호를 직접 입력해 발송합니다."
            if not provider.automatic
            else f"{host or '웹훅'}로 교환 요청을 보내 자동 발송합니다."
        ),
    }


def attempt(request: Mapping[str, Any], env: Mapping[str, str] | None = None) -> FulfillmentResult:
    """설정된 어댑터로 발송을 시도합니다. 어떤 경우에도 예외를 밖으로 던지지 않습니다."""
    provider = active_provider(env)
    try:
        result = provider.request_fulfillment(request)
    except Exception as exc:  # noqa: BLE001 - 발송 실패가 교환 요청을 막지 않습니다.
        return FulfillmentResult(
            status=STATUS_FAILED,
            provider=getattr(provider, "name", MODE_MANUAL),
            message=f"발송 시도 중 오류: {type(exc).__name__}",
            auto=bool(getattr(provider, "automatic", False)),
        )
    return result
