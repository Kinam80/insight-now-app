"""송금리스트 사진 OCR API — `POST /api/remittance/ocr`.

로컬 HTML 파일(`file://`)과 웹 페이지 어디서나 부를 수 있도록 인증 없이 열어 둡니다.
대신 이미지 크기·형식·처리 시간을 서버에서 제한하고, AI 키는 응답에 담지 않습니다.

요청
  - JSON: {"image_base64": "<base64 또는 data:image/...;base64,...>", "mime_type": "image/jpeg"}
  - 또는 본문에 이미지 바이트를 그대로 (Content-Type: image/png 등)

응답
  {"status": "ok", "items": [{date, type, name, phone, bank, account, holder, amount, memo, store}],
   "count": 1, "provider": "gemini:gemini-2.5-flash", "warnings": [...]}
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
import os
import re
import time
from collections import defaultdict, deque

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.services import remittance_ocr

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/remittance", tags=["송금리스트"])

# base64 는 원본의 약 4/3 로 커집니다. 그 여유만 두고 본문 전체를 먼저 막습니다.
MAX_BODY_BYTES = int(remittance_ocr.MAX_IMAGE_BYTES * 4 / 3) + 8192

# 인증 없이 열어 둔 대신, AI 쿼터를 지키기 위해 호출량을 제한합니다(프로세스 단위).
RATE_WINDOW_SEC = float(os.getenv("REMITTANCE_OCR_WINDOW_SEC", "600") or 600)
RATE_LIMIT = int(os.getenv("REMITTANCE_OCR_LIMIT", "40") or 40)
_hits: dict[str, deque] = defaultdict(deque)

RAW_IMAGE_TYPES = {
    "image/jpeg": "image/jpeg",
    "image/jpg": "image/jpeg",
    "image/png": "image/png",
    "image/webp": "image/webp",
    "image/heic": "image/heic",
    "image/heif": "image/heif",
    "image/gif": "image/gif",
    "image/bmp": "image/bmp",
}


class OcrRequest(BaseModel):
    image_base64: str | None = None
    image: str | None = None          # image_base64 의 별칭
    mime_type: str | None = None
    filename: str | None = None


def _decode_base64(raw: str) -> bytes:
    text = (raw or "").strip()
    if not text:
        return b""
    if text.startswith("data:") and "," in text:
        header, text = text.split(",", 1)
        if "base64" not in header.lower():
            raise HTTPException(status_code=400, detail="이미지 데이터가 base64 형식이 아니에요.")
    text = re.sub(r"\s+", "", text)
    text += "=" * (-len(text) % 4)
    try:
        return base64.b64decode(text, validate=False)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=400, detail="이미지 데이터(base64)를 읽을 수 없어요.") from exc


def _guess_mime(image_bytes: bytes) -> str:
    if image_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if image_bytes.startswith(b"\x89PNG"):
        return "image/png"
    if image_bytes[:4] == b"RIFF" and image_bytes[8:12] == b"WEBP":
        return "image/webp"
    if image_bytes.startswith(b"GIF8"):
        return "image/gif"
    if image_bytes.startswith(b"BM"):
        return "image/bmp"
    if image_bytes[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftypheif"):
        return "image/heic"
    return "image/jpeg"


def _client_key(request: Request) -> str:
    forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else "unknown"


def _rate_limited(key: str) -> bool:
    """같은 주소에서 짧은 시간에 너무 많이 부르면 True."""
    now = time.monotonic()
    hits = _hits[key]
    while hits and now - hits[0] > RATE_WINDOW_SEC:
        hits.popleft()
    if len(hits) >= RATE_LIMIT:
        return True
    hits.append(now)
    return False


@router.get("/ocr")
def ocr_info() -> dict:
    """HTML/앱이 '사진 자동 읽기' 가능 여부와 한도를 확인할 때 씁니다."""
    return {"status": "ok", "service": "remittance-ocr", **remittance_ocr.capability()}


@router.post("/ocr")
async def ocr_endpoint(request: Request) -> dict:
    """사진 1장 → 송금 기록 배열. 인증 없이 부를 수 있고, 크기·횟수·시간으로 제한합니다."""
    content_type = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise HTTPException(status_code=413, detail="사진이 너무 커요. 8MB 이하로 줄여서 다시 시도해 주세요.")

    body = await request.body()
    if len(body) > MAX_BODY_BYTES:
        raise HTTPException(status_code=413, detail="사진이 너무 커요. 8MB 이하로 줄여서 다시 시도해 주세요.")

    if _rate_limited(_client_key(request)):
        raise HTTPException(
            status_code=429,
            detail="사진 읽기 요청이 너무 많아요. 잠시(10분) 뒤에 다시 시도해 주세요.",
        )

    if content_type in RAW_IMAGE_TYPES:
        image_bytes = body
        mime = RAW_IMAGE_TYPES[content_type]
    else:
        try:
            data = json.loads(body or b"{}")
        except (ValueError, UnicodeDecodeError) as exc:
            raise HTTPException(
                status_code=400,
                detail="요청 형식이 올바르지 않아요. JSON(image_base64)으로 사진을 보내 주세요.",
            ) from exc
        if not isinstance(data, dict):
            raise HTTPException(status_code=400, detail="요청 형식이 올바르지 않아요. JSON 객체로 보내 주세요.")
        try:
            payload = OcrRequest(**data)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="요청 형식이 올바르지 않아요.") from exc
        image_bytes = _decode_base64(payload.image_base64 or payload.image or "")
        mime = (payload.mime_type or "").strip().lower() or _guess_mime(image_bytes)

    if not image_bytes:
        raise HTTPException(status_code=400, detail="사진 데이터가 없어요. 사진을 선택한 뒤 다시 시도해 주세요.")

    try:
        result = remittance_ocr.extract_items(image_bytes, mime)
    except remittance_ocr.OcrError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc

    logger.info(
        "송금리스트 OCR 완료 items=%s provider=%s bytes=%s",
        result.get("count"), result.get("provider"), len(image_bytes),
    )
    return {"status": "ok", **result}
