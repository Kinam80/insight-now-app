"""`app/services/remittance_ocr.py` · `app/routers/remittance.py` 검증.

- 모델 응답(코드펜스 섞인 JSON) 파싱
- 010 휴대폰 번호가 계좌로 들어오면 계좌에서 빼고 번호로 옮기는지
- '국민은행 57150101088708' 처럼 붙어 온 계좌를 은행/계좌로 나누는지
- Gemini 1순위 → Groq 폴백 → 키 없음 503
- `POST /api/remittance/ocr` (base64 JSON · data URL · 원본 바이트 본문)
- `file://`(Origin: null) 에서도 CORS 가 막지 않는지
"""

from __future__ import annotations

import base64
import json
import os
import sys

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "sb_publishable_test")
os.environ.setdefault("SUPABASE_SECRET_KEY", "sb_secret_test")
os.environ.setdefault("JWT_SECRET", "insight-now-test-secret")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.services import gemini_api, remittance_ocr  # noqa: E402

PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06"
    b"\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00"
    b"\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)
PNG_B64 = base64.b64encode(PNG_BYTES).decode("ascii")

MODEL_JSON = json.dumps({
    "items": [{
        "open_date": "2026-12-05", "type": "무선", "customer_name": "김민수",
        "phone": "010-1234-5678", "bank": "국민은행", "account": "57150101088708",
        "holder": "김민수", "amount": 300000, "note": "번호이동", "store": "영일동삼점",
    }]
}, ensure_ascii=False)


# --------------------------------------------------------------- 파싱·정규화
def test_parse_items_text_handles_code_fence_and_preamble():
    text = "다음과 같이 읽었습니다.\n```json\n" + MODEL_JSON + "\n```"
    items = remittance_ocr.parse_items_text(text)
    assert len(items) == 1
    assert items[0]["customer_name"] == "김민수"
    assert items[0]["account"] == "57150101088708"


def test_parse_items_text_accepts_single_object_and_empty():
    single = remittance_ocr.parse_items_text('{"bank": "신한은행", "account": "110123456789", "amount": "40만"}')
    assert len(single) == 1
    assert single[0]["bank"] == "신한은행"
    assert single[0]["amount"] == 400000
    assert remittance_ocr.parse_items_text("") == []
    assert remittance_ocr.parse_items_text("사진이 흐려서 읽을 수 없습니다") == []
    assert remittance_ocr.parse_items_text('{"items": []}') == []


def test_normalize_item_moves_phone_out_of_account():
    item = remittance_ocr.normalize_item({
        "customer_name": "홍길동", "bank": "국민", "account": "010-1234-5678",
        "amount": "", "phone": "",
    })
    assert item is not None
    assert item["account"] == ""            # 010 은 계좌가 아니다
    assert item["phone"] == "010-1234-5678"  # 번호로 옮겨진다
    assert item["bank"] == "국민은행"


def test_normalize_item_splits_bank_from_account_and_units():
    item = remittance_ocr.normalize_item({
        "customer_name": "이지형", "bank": "", "account": "하나은행 15491-03587-4307",
        "amount": "15만원", "type": "광랜 인터넷", "open_date": "12/06",
    })
    assert item is not None
    assert item["bank"] == "하나은행"
    assert item["account"] == "15491-03587-4307"
    assert item["amount"] == 150000
    assert item["type"] == "유선"
    assert item["open_date"] == "12/06"


def test_normalize_item_drops_rows_without_signal():
    assert remittance_ocr.normalize_item({}) is None
    assert remittance_ocr.normalize_item({"note": "빈 칸"}) is None
    assert remittance_ocr.normalize_item("문자열") is None


def test_to_app_record_maps_to_html_fields():
    item = remittance_ocr.normalize_item({
        "open_date": "2026-12-05", "type": "무선", "customer_name": "김민수",
        "phone": "01012345678", "bank": "국민은행", "account": "57150101088708",
        "holder": "김민수", "amount": "30만원", "note": "번호이동", "store": "영일동삼점",
    })
    record = remittance_ocr.to_app_record(item)
    assert set(record) == {"date", "type", "name", "phone", "bank", "account", "holder", "amount", "memo", "store"}
    assert record["date"] == "2026-12-05"
    assert record["name"] == "김민수"
    assert record["memo"] == "번호이동"
    assert record["amount"] == 300000


# ----------------------------------------------------- 제공자 선택/폴백
def test_extract_items_uses_gemini_first(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaTestKey123456")
    calls: list[dict] = []

    def fake_generate(prompt, **kwargs):  # noqa: ANN001
        calls.append(kwargs)
        return MODEL_JSON

    monkeypatch.setattr(gemini_api, "generate_with_image", fake_generate)
    result = remittance_ocr.extract_items(PNG_BYTES, "image/png")

    assert result["provider"].startswith("gemini:")
    assert result["count"] == 1
    assert result["items"][0]["account"] == "57150101088708"
    assert calls and calls[0]["image_base64"] and calls[0]["mime_type"] == "image/png"
    # base64 본문이 응답/오류 문구에 섞이지 않는다
    assert "warnings" in result


def test_extract_items_falls_back_to_groq(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaTestKey123456")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")

    def failing_generate(*args, **kwargs):  # noqa: ANN002, ANN003
        raise gemini_api.GeminiError(429, "http_429:RESOURCE_EXHAUSTED", "quota")

    monkeypatch.setattr(gemini_api, "generate_with_image", failing_generate)
    captured: dict = {}

    def fake_post(url, payload, headers, timeout):  # noqa: ANN001
        captured.update(url=url, payload=payload, headers=headers)
        return {"choices": [{"message": {"content": MODEL_JSON}}]}

    monkeypatch.setattr(remittance_ocr, "_post_json", fake_post)
    result = remittance_ocr.extract_items(PNG_BYTES, "image/png")

    assert result["provider"].startswith("groq:")
    assert result["count"] == 1
    assert captured["url"] == remittance_ocr.GROQ_CHAT_URL
    # Groq 요청에는 data URL 이미지가 들어간다
    image_part = captured["payload"]["messages"][0]["content"][1]
    assert image_part["image_url"]["url"].startswith("data:image/png;base64,")


def test_extract_items_groq_retries_without_response_format(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")
    seen: list[dict] = []

    def fake_post(url, payload, headers, timeout):  # noqa: ANN001
        seen.append(dict(payload))
        if "response_format" in payload:
            raise remittance_ocr.urllib.error.HTTPError(url, 400, "bad request", {}, None)
        return {"choices": [{"message": {"content": MODEL_JSON}}]}

    monkeypatch.setattr(remittance_ocr, "_post_json", fake_post)
    result = remittance_ocr.extract_items(PNG_BYTES, "image/png")

    assert result["provider"].startswith("groq:")
    assert len(seen) == 2
    assert "response_format" in seen[0] and "response_format" not in seen[1]


def test_extract_items_without_keys_raises_503(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    with pytest.raises(remittance_ocr.OcrError) as excinfo:
        remittance_ocr.extract_items(PNG_BYTES, "image/png")
    assert excinfo.value.status == 503
    assert "AI 키" in excinfo.value.message


def test_extract_items_rejects_bad_inputs(monkeypatch):
    with pytest.raises(remittance_ocr.OcrError) as empty:
        remittance_ocr.extract_items(b"", "image/png")
    assert empty.value.status == 400

    with pytest.raises(remittance_ocr.OcrError) as tiny:
        remittance_ocr.extract_items(b"x", "image/png")
    assert tiny.value.status == 400

    with pytest.raises(remittance_ocr.OcrError) as huge:
        remittance_ocr.extract_items(b"x" * (remittance_ocr.MAX_IMAGE_BYTES + 1), "image/png")
    assert huge.value.status == 413

    with pytest.raises(remittance_ocr.OcrError) as mime:
        remittance_ocr.extract_items(PNG_BYTES, "application/pdf")
    assert mime.value.status == 415


# ------------------------------------------------------------- HTTP 엔드포인트
@pytest.fixture()
def client(monkeypatch):
    from app.main import app  # noqa: PLC0415  (환경변수 세팅 뒤에 불러옵니다)

    return TestClient(app)


def _fake_extract(result=None):
    def fake(image_bytes, mime_type="image/jpeg"):  # noqa: ANN001
        fake.calls.append({"size": len(image_bytes), "mime": mime_type})
        if isinstance(result, Exception):
            raise result
        return result or {
            "items": [{
                "date": "2026-12-05", "type": "무선", "name": "김민수", "phone": "010-1234-5678",
                "bank": "국민은행", "account": "57150101088708", "holder": "김민수",
                "amount": 300000, "memo": "번호이동", "store": "영일동삼점",
            }],
            "count": 1,
            "provider": "gemini:gemini-2.5-flash",
            "warnings": [],
        }
    fake.calls = []
    return fake


def test_ocr_endpoint_accepts_json_base64(client, monkeypatch):
    fake = _fake_extract()
    monkeypatch.setattr(remittance_ocr, "extract_items", fake)

    res = client.post("/api/remittance/ocr", json={"image_base64": PNG_B64, "mime_type": "image/png"})

    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["count"] == 1
    assert body["items"][0]["account"] == "57150101088708"
    assert body["provider"].startswith("gemini")
    assert fake.calls and fake.calls[0]["mime"] == "image/png"


def test_ocr_endpoint_accepts_data_url_alias(client, monkeypatch):
    fake = _fake_extract()
    monkeypatch.setattr(remittance_ocr, "extract_items", fake)

    res = client.post("/api/remittance/ocr", json={"image": "data:image/png;base64," + PNG_B64})
    assert res.status_code == 200
    assert fake.calls[0]["mime"] == "image/png"      # data URL 에서 형식을 읽는다


def test_ocr_endpoint_accepts_raw_image_body(client, monkeypatch):
    fake = _fake_extract()
    monkeypatch.setattr(remittance_ocr, "extract_items", fake)

    res = client.post("/api/remittance/ocr", content=PNG_BYTES, headers={"Content-Type": "image/png"})
    assert res.status_code == 200
    assert fake.calls[0]["mime"] == "image/png"
    assert fake.calls[0]["size"] == len(PNG_BYTES)


def test_ocr_endpoint_rejects_empty_and_broken_payload(client):
    assert client.post("/api/remittance/ocr", json={}).status_code == 400
    assert client.post("/api/remittance/ocr", content=b"not json",
                       headers={"Content-Type": "application/json"}).status_code == 400
    assert client.post("/api/remittance/ocr", json=[1, 2, 3]).status_code == 400


def test_ocr_endpoint_surfaces_provider_error(client, monkeypatch):
    monkeypatch.setattr(
        remittance_ocr, "extract_items",
        _fake_extract(remittance_ocr.OcrError(503, "지금은 사진 자동 읽기를 쓸 수 없어요.")),
    )
    res = client.post("/api/remittance/ocr", json={"image_base64": PNG_B64})
    assert res.status_code == 503
    assert "사진 자동 읽기" in res.json()["detail"]


def test_ocr_endpoint_rejects_oversized_body(client, monkeypatch):
    monkeypatch.setattr("app.routers.remittance.MAX_BODY_BYTES", 128)
    res = client.post("/api/remittance/ocr", content=b"x" * 512,
                      headers={"Content-Type": "image/png"})
    assert res.status_code == 413


def test_ocr_endpoint_rate_limits_bursts(client, monkeypatch):
    from app.routers import remittance  # noqa: PLC0415

    monkeypatch.setattr(remittance, "RATE_LIMIT", 2)
    monkeypatch.setattr(remittance, "_hits", remittance.defaultdict(remittance.deque))
    monkeypatch.setattr(remittance_ocr, "extract_items", _fake_extract())

    first = client.post("/api/remittance/ocr", json={"image_base64": PNG_B64})
    second = client.post("/api/remittance/ocr", json={"image_base64": PNG_B64})
    third = client.post("/api/remittance/ocr", json={"image_base64": PNG_B64})

    assert first.status_code == 200 and second.status_code == 200
    assert third.status_code == 429
    assert "너무 많" in third.json()["detail"]


def test_cors_preflight_allows_file_origin(client):
    """로컬 HTML(`file://`)은 Origin: null 로 프리플라이트를 보냅니다."""
    res = client.options(
        "/api/remittance/ocr",
        headers={
            "Origin": "null",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert res.status_code == 200
    assert res.headers.get("access-control-allow-origin") == "*"
    assert "POST" in res.headers.get("access-control-allow-methods", "")
    assert "content-type" in res.headers.get("access-control-allow-headers", "").lower()


@pytest.mark.parametrize("origin", [
    "https://hancum12.github.io",
    "https://kinam80.github.io",
])
def test_cors_allows_github_pages_origins(client, origin):
    """PWA 를 GitHub Pages 에서 열어도 OCR API 를 부를 수 있어야 합니다.

    main.py 의 CORS 는 `allow_origins=["*"]`(자격증명 미사용)이므로 두 오리진 모두 허용됩니다.
    설정을 바꾸지 않고도 통과해야 하며, 나중에 누가 범위를 좁히면 이 테스트가 먼저 깨집니다.
    """
    preflight = client.options(
        "/api/remittance/ocr",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "*"

    post = client.post(
        "/api/remittance/ocr",
        json={},
        headers={"Origin": origin},
    )
    assert post.headers.get("access-control-allow-origin") == "*"


def test_ocr_info_reports_capability_without_keys(client, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    res = client.get("/api/remittance/ocr")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["gemini"] is False and body["groq"] is False
    assert body["max_image_bytes"] == remittance_ocr.MAX_IMAGE_BYTES
    assert "AIza" not in res.text and "gsk_" not in res.text
