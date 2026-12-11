"""송금리스트 사진 OCR — 카톡 캡처·개통내역·통장사본에서 송금 1건씩 뽑아냅니다.

호출 순서
  1) Gemini 멀티모달(비전) — 서버에 이미 있는 `GEMINI_API_KEY` 를 그대로 씁니다
     (`app/services/gemini_api.py` 의 주소·키 형식 선택 규칙 공유).
  2) Gemini 가 모두 실패하면 Groq 비전 모델(`GROQ_API_KEY`)로 폴백.
  3) 둘 다 없거나 실패하면 503 + 한국어 안내. (오프라인 파서는 HTML 안에 있어
     서버가 죽어도 계속 동작합니다.)

키는 로그·응답에 남기지 않습니다. 진단에는 모델 이름과 상태코드만 남깁니다.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any

from app.services import gemini_api

log = logging.getLogger("insight-now.remittance_ocr")

# 한 장에 8MB 까지. 휴대폰 사진 원본(수 MB)은 들어오고, 실수로 올린 대용량 파일은 막습니다.
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MIN_IMAGE_BYTES = 64
ALLOWED_MIME = (
    "image/jpeg", "image/jpg", "image/png", "image/webp",
    "image/heic", "image/heif", "image/gif", "image/bmp",
)

GEMINI_DEFAULT_MODELS = ("gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash")
GROQ_DEFAULT_MODELS = (
    "meta-llama/llama-4-scout-17b-16e-instruct",
    "meta-llama/llama-4-maverick-17b-17e-instruct",
)
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"

FIELDS = (
    "open_date", "type", "customer_name", "phone", "bank",
    "account", "holder", "amount", "note", "store",
)

PROMPT = """너는 한국 휴대폰 판매점의 송금리스트를 만드는 OCR 도우미다.
사진은 카카오톡/문자 캡처, 개통내역 표, 통장사본, 손글씨 메모 중 하나다.
사진에 있는 송금(입금) 1건 단위로 정보를 뽑아 JSON 으로만 답한다.

규칙:
- 각 항목은 다음 키를 가진다: open_date, type, customer_name, phone, bank, account, holder, amount, note, store
- open_date: 개통일. "12월 05일", "12/05", "2026-12-05" 처럼 사진에 적힌 그대로.
- type: "유선" 또는 "무선". 광랜·인터넷·TV·IPTV·결합은 유선, 번호이동·기변·신규·5G·LTE·유심은 무선.
- phone: 휴대폰 번호(010으로 시작). 하이픈은 있어도 없어도 된다.
- bank: 은행 이름(예: 국민은행, 신한은행, 카카오뱅크, 우체국, 농협은행).
- account: 계좌번호. 하이픈이 있으면 그대로 둔다. **010으로 시작하는 휴대폰 번호를 account 에 넣지 않는다.**
- holder: 예금주 이름.
- amount: 송금 금액을 원 단위 정수로. "30만원"→300000, "150,000원"→150000, "40만"→400000.
- note: 비고(요금제·상품·처리 내용).
- store: 매장 이름(예: 영일동삼점, 본점).
- 사진에 없는 값은 "" 로 둔다. 추측해서 사람 이름이나 계좌를 새로 만들지 않는다.
- 한 장에 여러 건이 있으면 items 배열에 여러 개를 넣는다. 한 건도 없으면 {"items": []}.

출력 형식(다른 말 없이 이것만):
{"items": [{"open_date": "", "type": "", "customer_name": "", "phone": "", "bank": "", "account": "", "holder": "", "amount": 0, "note": "", "store": ""}]}"""


class OcrError(RuntimeError):
    """OCR 실패. `status` 는 API 로 돌려줄 HTTP 상태코드입니다."""

    def __init__(self, status: int, message: str, errors: list[str] | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.errors = errors or []


def _env_list(name: str, default: tuple[str, ...]) -> list[str]:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return list(default)
    items = [part.strip() for part in raw.split(",") if part.strip()]
    return items or list(default)


def _env_float(name: str, default: float) -> float:
    try:
        value = float((os.getenv(name) or "").strip())
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def gemini_models() -> list[str]:
    return _env_list("GEMINI_OCR_MODELS", GEMINI_DEFAULT_MODELS)


def groq_models() -> list[str]:
    return _env_list("GROQ_OCR_MODELS", GROQ_DEFAULT_MODELS)


def capability() -> dict[str, Any]:
    """키 유무만 알려 줍니다(값은 절대 내보내지 않음)."""
    gemini_name, gemini_key = gemini_api.api_key()
    groq_key = (os.getenv("GROQ_API_KEY") or "").strip()
    return {
        "gemini": bool(gemini_key),
        "gemini_key_env": gemini_name or "",
        "groq": bool(groq_key),
        "gemini_models": gemini_models(),
        "groq_models": groq_models(),
        "max_image_bytes": MAX_IMAGE_BYTES,
    }


# ---------------------------------------------------------------- 정규화
def _digits(value: Any) -> str:
    return re.sub(r"[^0-9]", "", str(value or ""))


def _is_phone_digits(digits: str) -> bool:
    return bool(re.match(r"^01[016789]", digits)) and len(digits) in (10, 11)


def _clean_text(value: Any, limit: int = 60) -> str:
    text = re.sub(r"\s+", " ", str(value if value is not None else "")).strip()
    text = text.strip("[](){}<>\"'`")
    return text[:limit]


BANK_ALIASES = (
    ("카카오", "카카오뱅크"), ("토스", "토스뱅크"), ("케이", "케이뱅크"), ("K뱅크", "케이뱅크"),
    ("국민", "국민은행"), ("KB", "국민은행"), ("신한", "신한은행"), ("우리", "우리은행"),
    ("하나", "하나은행"), ("기업", "기업은행"), ("IBK", "기업은행"), ("농협", "농협은행"),
    ("NH", "농협은행"), ("우체국", "우체국"), ("수협", "수협은행"), ("새마을", "새마을금고"),
    ("SC", "SC제일은행"), ("제일", "SC제일은행"), ("씨티", "한국씨티은행"), ("부산", "부산은행"),
    ("대구", "대구은행"), ("경남", "경남은행"), ("광주", "광주은행"), ("전북", "전북은행"),
    ("제주", "제주은행"), ("산업", "산업은행"), ("한국은행", "한국은행"),
)


def normalize_bank(value: Any) -> str:
    text = _clean_text(value, 12)
    if not text:
        return ""
    squashed = text.replace(" ", "")
    for alias, name in BANK_ALIASES:
        if squashed.startswith(alias):
            return name
    return text


def _split_bank_account(value: Any) -> tuple[str, str]:
    """'국민은행 57150101088708' 처럼 붙어 온 값을 (은행, 계좌)로 나눕니다."""
    text = _clean_text(value, 40)
    if not text:
        return "", ""
    m = re.match(
        r"^(?P<bank>[가-힣A-Za-z]{2,8}(?:은행|뱅크)|우체국|새마을금고|수협|농협)[\s:：,·/|]*(?P<num>\d[\d\-]{5,24}\d)$",
        text,
    )
    if m:
        return normalize_bank(m.group("bank")), m.group("num")
    return "", text


def normalize_amount(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = int(round(float(value)))
        return number if number > 0 else None
    text = str(value or "").replace(",", "").strip()
    if not text:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)\s*(억|만원|만|천원|천|원)?", text)
    if not m:
        return None
    try:
        number = float(m.group(1))
    except ValueError:
        return None
    unit = m.group(2)
    if unit == "억":
        number *= 100_000_000
    elif unit in ("만원", "만"):
        number *= 10_000
    elif unit in ("천원", "천"):
        number *= 1_000
    rounded = int(round(number))
    return rounded if rounded > 0 else None


def normalize_type(value: Any) -> str:
    text = _clean_text(value, 20)
    if "무선" in text:
        return "무선"
    if "유선" in text:
        return "유선"
    if re.search(r"번호이동|기변|신규|5G|LTE|유심|알뜰|선불", text):
        return "무선"
    if re.search(r"광랜|인터넷|IPTV|티비|TV|결합|집전화", text):
        return "유선"
    return ""


def normalize_item(raw: dict[str, Any]) -> dict[str, Any] | None:
    """모델이 준 한 건을 앱이 쓰는 10개 필드로 다듬습니다. 쓸 신호가 없으면 None."""
    if not isinstance(raw, dict):
        return None

    def pick(*names: str) -> Any:
        for name in names:
            if name in raw and raw[name] not in (None, ""):
                return raw[name]
        return ""

    bank = normalize_bank(pick("bank", "bank_name", "은행"))
    account_raw = pick("account", "account_number", "계좌", "계좌번호")
    bank_from_account, account = _split_bank_account(account_raw)
    if not bank:
        bank = bank_from_account
    account_digits = _digits(account)
    phone = _clean_text(pick("phone", "phone_number", "번호"), 20)
    if account_digits and _is_phone_digits(account_digits):
        # 모델이 010 번호를 계좌로 넣은 경우 계좌에서 빼고 번호로 옮깁니다.
        if not phone:
            d = account_digits
            phone = d[:3] + "-" + d[3:-4] + "-" + d[-4:]
        account, account_digits = "", ""

    if account and not re.fullmatch(r"[0-9\-]+", account):
        account = ""
        account_digits = ""
    if account_digits and not (6 <= len(account_digits) <= 20):
        account, account_digits = "", ""

    item = {
        "open_date": _clean_text(pick("open_date", "date", "개통일"), 20),
        "type": normalize_type(pick("type", "유형")),
        "customer_name": _clean_text(pick("customer_name", "name", "고객명"), 20),
        "phone": phone,
        "bank": bank,
        "account": account.strip("-"),
        "holder": _clean_text(pick("holder", "account_holder", "예금주"), 20),
        "amount": normalize_amount(pick("amount", "금액")),
        "note": _clean_text(pick("note", "memo", "비고"), 120),
        "store": _clean_text(pick("store", "매장"), 30),
    }
    if not any([item["account"], item["amount"], item["phone"], item["customer_name"], item["holder"]]):
        return None
    return item


# ------------------------------------------------- 앱 형식(date/name/memo) 정리
def to_app_record(item: dict[str, Any]) -> dict[str, Any]:
    """서버 표준 필드 → HTML 앱이 바로 쓰는 필드."""
    return {
        "date": item.get("open_date", ""),
        "type": item.get("type", ""),
        "name": item.get("customer_name", ""),
        "phone": item.get("phone", ""),
        "bank": item.get("bank", ""),
        "account": item.get("account", ""),
        "holder": item.get("holder", ""),
        "amount": item.get("amount"),
        "memo": item.get("note", ""),
        "store": item.get("store", ""),
    }


def parse_items_text(text: str) -> list[dict[str, Any]]:
    """모델 응답 문자열(코드펜스·설명이 섞여도)에서 items 배열을 꺼냅니다."""
    raw = (text or "").strip()
    if not raw:
        return []
    raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw).strip()
    data: Any = None
    try:
        data = json.loads(raw)
    except ValueError:
        start = min([i for i in (raw.find("{"), raw.find("[")) if i >= 0] or [-1])
        if start >= 0:
            try:
                data, _ = json.JSONDecoder().raw_decode(raw[start:])
            except ValueError:
                data = None
    if data is None:
        return []
    if isinstance(data, dict):
        for key in ("items", "result", "data", "records"):
            inner = data.get(key)
            if isinstance(inner, list):
                data = inner
                break
            if isinstance(inner, dict) and isinstance(inner.get("items"), list):
                data = inner["items"]
                break
        else:
            data = [data]
    if not isinstance(data, list):
        return []
    items: list[dict[str, Any]] = []
    for row in data:
        normalized = normalize_item(row if isinstance(row, dict) else {})
        if normalized:
            items.append(normalized)
    return items


# ---------------------------------------------------------------- 제공자 호출
def _post_json(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float) -> dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=body, method="POST", headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - 고정 주소
        raw = response.read().decode("utf-8", "replace")
    data = json.loads(raw)
    return data if isinstance(data, dict) else {}


def _try_gemini(image_b64: str, mime: str, errors: list[str], deadline: float) -> dict[str, Any] | None:
    _, key = gemini_api.api_key()
    if not key:
        errors.append("gemini:key_missing")
        return None
    timeout = _env_float("REMITTANCE_OCR_TIMEOUT_SEC", 45.0)
    for model in gemini_models():
        for endpoint in gemini_api.endpoint_plan(key):
            if time.monotonic() > deadline:
                errors.append("gemini:time_budget")
                return None
            if gemini_api.model_disabled(endpoint, model):
                continue
            try:
                text = gemini_api.generate_with_image(
                    PROMPT,
                    image_base64=image_b64,
                    mime_type=mime,
                    api_key=key,
                    model=model,
                    endpoint=endpoint,
                    timeout=timeout,
                    max_output_tokens=4096,
                )
            except gemini_api.GeminiError as exc:
                errors.append(f"gemini:{model}:{exc.note or exc.code}")
                log.info("remittance OCR gemini 실패 model=%s note=%s", model, exc.note)
                continue
            except (urllib.error.URLError, OSError, ValueError) as exc:  # noqa: BLE001
                errors.append(f"gemini:{model}:{type(exc).__name__}")
                continue
            items = parse_items_text(text)
            if items:
                return {"items": items, "provider": f"gemini:{model}"}
            errors.append(f"gemini:{model}:empty")
    return None


def _groq_payload(model: str, image_b64: str, mime: str) -> dict[str, Any]:
    return {
        "model": model,
        "temperature": 0,
        "max_tokens": 4096,
        "response_format": {"type": "json_object"},
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": PROMPT},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{image_b64}"}},
            ],
        }],
    }


def _try_groq(image_b64: str, mime: str, errors: list[str], deadline: float) -> dict[str, Any] | None:
    key = (os.getenv("GROQ_API_KEY") or "").strip()
    if not key:
        errors.append("groq:key_missing")
        return None
    timeout = _env_float("REMITTANCE_OCR_TIMEOUT_SEC", 45.0)
    for model in groq_models():
        if time.monotonic() > deadline:
            errors.append("groq:time_budget")
            return None
        payload = _groq_payload(model, image_b64, mime)
        for structured in (True, False):
            if not structured:
                payload.pop("response_format", None)
            try:
                data = _post_json(
                    GROQ_CHAT_URL,
                    payload,
                    {"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
                    timeout,
                )
            except urllib.error.HTTPError as exc:
                note = f"http_{exc.code}"
                errors.append(f"groq:{model}:{note}")
                log.info("remittance OCR groq 실패 model=%s note=%s", model, note)
                if exc.code in (400, 422) and "response_format" in payload:
                    continue  # 구조화 출력 거부 → 일반 출력으로 한 번 더
                break
            except (urllib.error.URLError, OSError, ValueError) as exc:  # noqa: BLE001
                errors.append(f"groq:{model}:{type(exc).__name__}")
                break
            choices = data.get("choices")
            content = ""
            if isinstance(choices, list) and choices and isinstance(choices[0], dict):
                message = choices[0].get("message") or {}
                content = str(message.get("content") or "")
            items = parse_items_text(content)
            if items:
                return {"items": items, "provider": f"groq:{model}"}
            errors.append(f"groq:{model}:empty")
            break
    return None


# ---------------------------------------------------------------- 공개 API
def extract_items(image_bytes: bytes, mime_type: str = "image/jpeg") -> dict[str, Any]:
    """이미지 바이트 → {"items": [...앱 형식...], "provider": "...", "warnings": [...]}"""
    if not image_bytes:
        raise OcrError(400, "사진이 비어 있어요. 다시 선택해 주세요.")
    if len(image_bytes) < MIN_IMAGE_BYTES:
        raise OcrError(400, "사진이 너무 작아 읽을 수 없어요. 원본 사진으로 다시 시도해 주세요.")
    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise OcrError(413, "사진이 너무 커요. 8MB 이하로 줄여서 다시 시도해 주세요.")

    mime = (mime_type or "").split(";")[0].strip().lower() or "image/jpeg"
    if mime == "image/jpg":
        mime = "image/jpeg"
    if mime not in ALLOWED_MIME:
        raise OcrError(415, "사진(jpg·png·webp)만 읽을 수 있어요.")

    image_b64 = base64.b64encode(image_bytes).decode("ascii")
    deadline = time.monotonic() + _env_float("REMITTANCE_OCR_BUDGET_SEC", 75.0)
    errors: list[str] = []

    result = _try_gemini(image_b64, mime, errors, deadline)
    if result is None:
        result = _try_groq(image_b64, mime, errors, deadline)
    if result is None:
        missing = all(e.endswith("key_missing") for e in errors)
        if missing:
            raise OcrError(
                503,
                "사진 자동 읽기 AI 키가 서버에 설정되어 있지 않아요. 사진을 보면서 직접 입력해 주세요.",
                errors,
            )
        raise OcrError(
            503,
            "지금은 사진 자동 읽기를 쓸 수 없어요. 잠시 후 다시 시도하거나 사진을 보면서 직접 입력해 주세요.",
            errors,
        )

    records = [to_app_record(item) for item in result["items"]]
    return {
        "items": records,
        "count": len(records),
        "provider": result["provider"],
        "warnings": errors[-4:],
    }
