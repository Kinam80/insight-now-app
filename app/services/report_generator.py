"""이전 분석의 연속성을 유지하는 한국어 일일 레포트 발행 서비스.

GitHub 예약 실행과 FastAPI 서버 스케줄러가 공통으로 호출합니다. 분석이 정상
생성·검증된 경우에만 공개 발행하며, 모든 생성 경로가 실패하면 공개 피드에는
임시 문구를 올리지 않고 운영 상태를 `deferred`로 남깁니다.

2026-12-05 프롬프트·입력 고도화 요약:
- 회차를 네 가지로 나누고(장전·장중·장마감·휴장일) 회차마다 임무·금지사항·
  본문 구조를 따로 둡니다. 예약 실행이 몇 시간 늦어도 '장시작 전' 브리핑이
  밤에 나가지 않도록 시각에 맞는 회차로 자동 교체합니다(`_resolve_report_edition`).
- 주말·공휴일에는 휴장일 브리핑을 발행합니다(기존에는 일요일에 '장중' 브리핑이
  나가는 등 사실과 다른 글이 발행됐습니다).
- 입력을 넓혔습니다: 지수·금리·환율·원자재·변동성을 기준일·최근 5거래일과 함께,
  뉴스는 카테고리 균형과 중복 제거를 거쳐 제공합니다.
- 초안에 입력에 없는 수치가 있으면 한 번 수정 요청을 보내고 결과를 진단정보에 남깁니다.

무료 티어에서도 리포트가 비지 않도록 다음 순서의 무료 폴백 체인을 씁니다.
  1) Gemini 일시 오류(ServerError·429·503 등)는 짧은 백오프로 재시도
  2) 같은 프롬프트로 Gemini 모델을 순차 폴백(기본 설정 모델 → gemini-2.5-flash
     → gemini-2.5-flash-lite → gemini-2.0-flash, 중복 제거)
  3) Gemini가 모두 실패하면 Groq(`GROQ_API_KEY`)로 폴백. 키가 없거나 만료(401)면
     건너뛰되 Gemini 오류를 덮지 않고 결과에 함께 남깁니다.
모든 경로는 동일한 JSON(title/preview/content) 구조를 돌려주므로 연속성 서식이
그대로 유지됩니다.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from supabase import Client, create_client

# GitHub Actions 워크플로는 이 파일을 `python app/services/report_generator.py`로
# 직접 실행합니다. 그 경우 저장소 루트가 sys.path에 없어 `app.*` 임포트가
# 실패하므로, 스크립트 실행일 때만 루트를 먼저 넣어 줍니다.
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from app.services import gemini_api  # noqa: E402
from app.services.news_dedup import is_same_story, normalize_title, title_key  # noqa: E402

KST = ZoneInfo("Asia/Seoul")
DEFAULT_AUTHOR_ID = "8d8aed4f-97da-4cbb-b552-dd07215dbc62"
REPORT_CATEGORY = "레포트"
#: 브리핑 본문 길이 목표(공백 포함). 포인트(10P)가 아깝지 않은 밀도를 만들되,
#: 모바일에서 3분 안에 읽히도록 상한을 둡니다.
REPORT_MIN_CHARS = 2_000
REPORT_MAX_CHARS = 3_000
#: 이보다 짧은 초안은 발행은 하되 자동화 상태에 경고를 남깁니다(재시도로 지연시키지 않음).
SOFT_MIN_CHARS = 1_200
PLACEHOLDER_TITLE_PREFIX = "[일일 시장 브리핑]"

# 정규장 시간(한국거래소). 프롬프트에 '지금이 장전/장중/마감 후 중 어디인지'를
# 알려 주어, 장전 브리핑이 장중 수급을 아는 것처럼 쓰는 일을 막습니다.
KRX_OPEN_HOUR, KRX_OPEN_MINUTE = 9, 0
KRX_CLOSE_HOUR, KRX_CLOSE_MINUTE = 15, 30

# 증시 휴장일(주말 제외). 공휴일·임시휴장으로 목록이 바뀌면 환경변수
# `KR_MARKET_HOLIDAYS=2026-12-31,2027-01-01` 형태로 코드 수정 없이 덮어쓸 수 있습니다.
KR_MARKET_HOLIDAYS_2026 = (
    "2026-01-01",  # 신정
    "2026-02-16", "2026-02-17", "2026-02-18",  # 설날 연휴
    "2026-03-02",  # 삼일절 대체공휴일
    "2026-05-05",  # 어린이날
    "2026-05-25",  # 부처님오신날 대체공휴일
    "2026-06-03",  # 전국동시지방선거
    "2026-06-06",  # 현충일
    "2026-08-17",  # 광복절 대체공휴일
    "2026-09-24", "2026-09-25",  # 추석 연휴
    "2026-10-05",  # 개천절 대체공휴일
    "2026-10-09",  # 한글날
    "2026-12-25",  # 성탄절
)

REPORT_EDITIONS: dict[str, dict[str, Any]] = {
    "pre_open": {
        "key": "pre_open",
        "label": "장 시작 전 브리핑",
        "title_prefix": "[장시작 전]",
        "mission": (
            "오늘 09:00 국내 정규장 개장을 앞두고, 간밤 미국·아시아 증시와 금리·환율·유가·금, "
            "그리고 앱이 수집한 한국어 뉴스를 근거로 '오늘 국내장에서 무엇을 볼지'를 정리한다. "
            "독자가 09:00 전에 3분 안에 읽고 오늘의 관전 포인트를 정할 수 있어야 한다."
        ),
        "forbidden": (
            "오늘 장중 수급·체결 강도·프로그램 매매를 아는 것처럼 쓰지 않는다(입력에 없다). "
            "오늘 종가나 등락률을 예측해 단정하지 않는다. 이미 끝난 장의 결과를 오늘 일처럼 쓰지 않는다."
        ),
        "sections": (
            ("30초 요약", "불릿 3개. ①간밤 핵심 ②오늘 국내장에 미칠 영향 ③가장 중요한 체크포인트. 각 한 줄."),
            ("숫자로 보는 오늘", "입력에 있는 핵심 수치 5~7개만 `- 항목: 값 (등락률) · 기준일` 한 줄씩. 다른 섹션과 같은 문장을 반복하지 않는다."),
            ("간밤 글로벌 시장", "입력에 있는 지수·금리·달러·유가·금만 수치와 기준일을 붙여 정리. 미국 3대 지수 중 2개 이상."),
            ("오늘 국내장 체크포인트 3", "항목마다 `**제목** — 근거 수치 → 관찰 조건(…이면 …)` 형식. 조건은 검증 가능한 가격·수치로 쓴다."),
            ("업종·테마 온도", "뉴스 근거가 있는 업종·테마만 3~4개. 각 항목은 `업종 — 온도(강/중립/약) · 근거 뉴스 한 줄 → 시장 전체 파급 경로`. 근거가 없으면 '근거 제한적'이라고 쓴다."),
            ("시나리오 A/B", "상승 쪽/하락 쪽 두 갈래로, 각각 '어떤 조건이 확인되면'과 '그때 무엇을 볼지'. 예측 단정 금지."),
            ("리스크 조기경보 3", "위험 3개를 `**위험** — 경보 임계값(수치) → 확인할 지표·시각` 형식. 임계값은 입력 수치나 뉴스에서 끌어온다."),
            ("오늘의 일정", "입력에 일정이 있으면 시각과 함께, 없으면 '확인된 주요 일정 없음'이라고만 쓴다."),
            ("오늘의 결론 3줄", "불릿 3개. ①관점(지속/반전) ②오늘의 대응 원칙(무엇을 하지 않고 무엇을 확인할지) ③이 판단이 틀렸음을 알려 줄 첫 신호. 30초 요약과 같은 문장을 쓰지 않는다."),
            ("다음 회차 체크리스트", "다음 브리핑 전에 확인할 항목 3~4개. 항목마다 확인 시각이나 수치 기준을 붙여 `- ` 불릿으로."),
            ("안내", "정보 제공 목적이며 특정 종목 매수·매도·수익 보장이 아니라는 1문장."),
        ),
    },
    "intraday": {
        "key": "intraday",
        "label": "장중 브리핑",
        "title_prefix": "[장중]",
        "mission": (
            "국내 정규장이 진행 중인 시점에서, 입력의 지수·금리·환율 수치와 오늘 나온 뉴스로 "
            "'지금 시장이 어떤 상태이고 오후에 무엇을 볼지'를 정리한다. 장전 브리핑의 관점이 "
            "유지되는지 반전됐는지 반드시 비교해 밝힌다."
        ),
        "forbidden": (
            "오늘 종가·마감 등락률을 단정하지 않는다(장이 끝나지 않았다). "
            "입력에 없는 장중 수급·체결·테마주 급등을 만들지 않는다."
        ),
        "sections": (
            ("30초 요약", "불릿 3개. ①지금 시장 상태 ②오전에 바뀐 것 ③오후 핵심 변수. 각 한 줄."),
            ("숫자로 보는 오늘", "지금까지 확인된 핵심 수치 5~7개만 `- 항목: 값 (등락) · 기준일·시각` 한 줄씩. 장전 브리핑과 같은 수치는 달라진 것만 다시 쓴다."),
            ("지금 시장 온도", "코스피·코스닥·환율·금리 등 입력 수치를 기준일과 함께. 장전 브리핑 수치와 다르면 그 차이를 짚는다."),
            ("오전 뉴스가 가격에 반영된 방식", "오늘 뉴스 중 지수·업종 움직임과 연결되는 것만. 연결이 불명확하면 '연결 근거 제한적'이라고 쓴다."),
            ("오후 관전 포인트 3", "항목마다 `**제목** — 근거 → 오후에 확인할 조건`. 조건은 수치·시각으로."),
            ("업종·테마 온도", "뉴스 근거가 있는 업종·테마만 3~4개. `업종 — 온도(강/중립/약) · 근거 → 파급 경로` 한 줄씩."),
            ("리스크 조기경보 3", "오후에 커질 수 있는 위험 3개를 `**위험** — 경보 임계값(수치) → 확인할 지표` 형식으로."),
            ("오늘의 결론 3줄", "불릿 3개. ①오전 대비 관점(지속/반전) ②오후 대응 원칙 ③판단이 틀렸음을 알려 줄 첫 신호."),
            ("다음 회차 체크리스트", "마감 전후 확인할 항목 3~4개. 항목마다 확인 시각이나 수치 기준을 붙여 `- ` 불릿으로."),
            ("안내", "정보 제공 목적이며 투자 권유가 아니라는 1문장."),
        ),
    },
    "closing_next_day": {
        "key": "closing_next_day",
        "label": "장마감·내일장 대비 브리핑",
        "title_prefix": "[장마감]",
        "mission": (
            "오늘 정규장 마감 후, 입력의 지수·금리·환율 수치와 뉴스로 '왜 오늘 시장이 그렇게 "
            "움직였는지'를 원인 중심으로 정리하고, 다음 거래일 개장 전에 점검할 것을 제시한다."
        ),
        "forbidden": (
            "다음 거래일 지수·종가를 예측해 단정하지 않는다. "
            "입력에 없는 종가·수급·공시를 사실처럼 쓰지 않는다. 오늘 장을 보지 않은 독자에게도 "
            "납득되도록 원인과 수치를 붙인다."
        ),
        "sections": (
            ("30초 요약", "불릿 3개. ①오늘 시장 결과(수치) ②가장 큰 원인 ③내일 아침 볼 것. 각 한 줄."),
            ("숫자로 보는 오늘", "오늘 확정된 핵심 수치 5~7개만 `- 항목: 값 (등락률) · 기준일` 한 줄씩. 아래 '오늘 장 정리'에서 같은 문장을 반복하지 않는다."),
            ("오늘 장 정리", "코스피·코스닥 등락률, 환율·금리 등 입력 수치를 기준일과 함께. 확인되지 않은 수급은 수치로 쓰지 않는다."),
            ("왜 움직였나 — 원인 3", "뉴스·수치 근거가 있는 원인만. 각 원인마다 '근거 → 시장에 미친 경로' 2문장."),
            ("업종·테마 온도", "오늘 움직임이 뉴스로 설명되는 업종·테마만 3~4개. `업종 — 오늘 온도(강/중립/약) · 근거 → 내일 볼 것` 한 줄씩."),
            ("다음 거래일 시나리오 A/B", "조건부 두 갈래. '어떤 수치/뉴스가 확인되면' → '무엇을 볼지'. 예측 단정 금지."),
            ("리스크 조기경보 3", "내일 커질 수 있는 위험 3개를 `**위험** — 경보 임계값(수치) → 확인할 지표` 형식으로."),
            ("내일 아침 체크리스트", "개장 전 확인할 3개(해외 지수·금리·환율·일정). 각 한 줄. 값과 기준일을 붙인다."),
            ("오늘의 결론 3줄", "불릿 3개. ①오늘 원인의 핵심 ②내일 대응 원칙(무엇을 하지 않고 무엇을 확인할지) ③판단이 틀렸음을 알려 줄 첫 신호."),
            ("안내", "정보 제공 목적이며 특정 종목 매매를 권하지 않는다는 1문장."),
        ),
    },
    "closed_day": {
        "key": "closed_day",
        "label": "휴장일·다음 거래일 준비 브리핑",
        # 휴장일은 연휴가 이어지면 같은 제목·같은 내용의 브리핑이 반복될 수 있어
        # 발행할 때 제목에 날짜를 붙입니다(`[휴장일·12/6] …`). 아래 값은 기본형입니다.
        "title_prefix": "[휴장일]",
        # 조회는 닫는 대괄호 없이 넓게 잡아 `[휴장일]`·`[휴장일·12/6]` 모두 찾습니다.
        "match_prefix": "[휴장일",
        "mission": (
            "오늘은 국내 증시 휴장일이다. 직전 거래일과 이번 주 흐름을 입력 수치로 복기하고, "
            "다음 거래일 개장 전에 점검할 3가지와 휴장 기간 해외 변수를 정리한다."
        ),
        "forbidden": (
            "'장중', '오늘 수급', '오늘 종가'처럼 휴장일에 존재하지 않는 내용을 쓰지 않는다. "
            "휴장일 장세를 상상해 쓰지 말고, 직전 거래일 기준임을 분명히 밝힌다."
        ),
        "sections": (
            ("30초 요약", "불릿 3개. ①직전 거래일 결과 ②이번 주 핵심 변화 ③다음 거래일 준비. 각 한 줄."),
            ("숫자로 보는 오늘", "직전 거래일과 이번 주 흐름을 보여 주는 핵심 수치 5~7개만 `- 항목: 값 (등락) · 기준일` 한 줄씩."),
            ("직전 거래일 복기", "코스피·코스닥 등락률과 환율·금리를 기준일과 함께. 시장이 왜 그렇게 움직였는지 1~2문장."),
            ("이번 주 흐름", "입력 수치의 최근 5거래일 흐름으로 이번 주 방향(상승/하락/횡보)을 판단하고 근거 수치를 붙인다."),
            ("다음 거래일 개장 전 체크포인트 3", "항목마다 `**제목** — 근거 → 개장 전 확인할 조건`."),
            ("휴장 기간 해외 변수", "미국 증시·금리·환율·유가·주요 일정 중 입력에 있는 것만. 없으면 '확인된 변수 제한적'."),
            ("업종·테마 온도", "휴장 기간 뉴스에 근거가 있는 업종·테마만 3~4개. `업종 — 온도 · 근거 → 개장 후 볼 것` 한 줄씩."),
            ("리스크 조기경보 3", "개장 후 커질 수 있는 위험 3개를 `**위험** — 경보 임계값(수치) → 확인할 지표` 형식으로."),
            ("오늘의 결론 3줄", "불릿 3개. ①이번 주 관점(지속/반전) ②개장 전 대응 원칙 ③판단이 틀렸음을 알려 줄 첫 신호."),
            ("다음 회차 체크리스트", "개장 전까지 확인할 항목 3~4개. 항목마다 확인 시각이나 수치 기준을 붙여 `- ` 불릿으로."),
            ("안내", "정보 제공 목적이며 투자 권유가 아니라는 1문장."),
        ),
    },
}
# 회차별 '이 시각에 나가야 자연스러운' 시간대. 예약 실행이 크게 늦어져 다른 회차의
# 시간대에 발행되면, 회차를 시각에 맞게 바꿔 엉뚱한 브리핑이 나가지 않게 합니다.
EDITION_WINDOWS = {
    "pre_open": ((5, 30), (9, 25)),
    "intraday": ((9, 25), (15, 29)),
    "closing_next_day": ((15, 30), (23, 59)),
}
# 10분 틱 워크플로(`.github/workflows/daily_report_tick.yml`)가 '이 회차를 발행해도
# 되는' 시각 창입니다. GitHub cron은 부하가 몰리면 수십 분~수 시간 늦게 실행될 수
# 있어(2026-12-06 실측: 장전 +4h34m, 장중 +8h26m, 장마감 +9h06m) 한 번의 실행에
# 기대지 않고 여러 번 시도하되, 창을 벗어난 시도는 발행하지 않고 바로 끝냅니다.
# 그래야 늦게 도착한 장전 틱이 장중 브리핑을 이른 시각에 올리는 일이 없습니다.
# 시작 시각은 Render 내부 스케줄(08:05·12:05·15:35)보다 몇 분 뒤로 두어, 서버
# 스케줄러가 먼저 발행한 경우 틱이 회차 가드에 걸려 스킵되게 합니다.
TICK_PUBLISH_WINDOWS = {
    "pre_open": ((8, 8), (8, 55)),
    "intraday": ((12, 8), (13, 58)),
    "closing_next_day": ((15, 42), (16, 50)),
}
# 같은 회차는 이 시간 안에 두 번 발행하지 않습니다. 예약 실행이 자정을 넘겨
# 도착하면(예: 15:40 실행이 00:55에 도착) '오늘 날짜'만 보던 예전 판정이 같은
# 제목의 휴장일 브리핑을 한 번 더 올렸습니다(2026-12-06 확인). 정규 회차는
# 24시간 간격이므로 이 창에 걸리지 않고, 날짜가 바뀐 휴장일 브리핑만 막습니다.
EDITION_DEDUPE_HOURS = 20
# 같은 제목(회차 접두사 제외)의 브리핑은 이 시간 안에 다시 발행하지 않습니다.
DUPLICATE_TITLE_WINDOW_HOURS = 48

load_dotenv(dotenv_path=os.path.join(BASE_DIR, ".env"))
# --- 레포트 생성 폴백 체인 설정 -------------------------------------------------
# Gemini 응답은 느리거나 무료 쿼터에서 자주 막히므로, 한 모델에 매달리지 않고
# 모델을 바꿔가며 재시도한 뒤 마지막으로 Groq를 시도합니다.
GEMINI_DEFAULT_FALLBACK_MODELS = (
    "gemini-2.5-flash",
    "gemini-flash-latest",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
)
GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"
# 2026-12-08 실측: `llama-3.3-70b-versatile`는 Groq에서 404(모델 없음)가 났고,
# 사무실 서버 `office-server-v2`가 같은 시각 `openai/gpt-oss-20b`로 정상 응답했습니다.
# Groq는 모델을 자주 내리므로 위에서부터 시도하고, 404면 다음 모델로 넘어갑니다.
GROQ_DEFAULT_MODEL = "openai/gpt-oss-20b"
GROQ_DEFAULT_FALLBACK_MODELS = (
    "openai/gpt-oss-20b",
    "openai/gpt-oss-120b",
    "llama-3.1-8b-instant",
    "qwen/qwen3.8-27b",
)
GROQ_AUTH_ERROR_CODES = {401, 403}
TRANSIENT_STATUS_CODES = {408, 425, 429, 500, 502, 503, 504}
TRANSIENT_ERROR_NAMES = {
    "ServerError",
    "ServiceUnavailable",
    "InternalServerError",
    "BadGateway",
    "GatewayTimeout",
    "DeadlineExceeded",
    "DeadlineExceededError",
    "ResourceExhausted",
    "TooManyRequests",
    "RateLimitError",
    "APIConnectionError",
    "APITimeoutError",
    "ConnectError",
    "ConnectionError",
    "ReadTimeout",
    "Timeout",
    "TimeoutError",
    "URLError",
}
TRANSIENT_MESSAGE_HINTS = (
    "429",
    "500",
    "502",
    "503",
    "504",
    "overloaded",
    "rate limit",
    "rate-limit",
    "quota",
    "temporarily",
    "timeout",
    "timed out",
    "deadline",
    "unavailable",
    "internal error",
    "connection reset",
)


def _supabase_client() -> Client:
    """서버 전용 키로 만드는 Supabase 클라이언트.

    키 이름 해석은 `app.database` 한 곳에서만 합니다. 여기에 anon 키 폴백을 따로 두면
    배포 환경마다 키 이름이 달라질 때(예: 사무실 서버의 SUPABASE_SERVICE_ROLE_KEY)
    조용히 공개 키로 붙어 RLS 잠금 뒤 42501 로 실패합니다.
    """
    from app import database as database_module

    url = database_module.SUPABASE_URL
    key = database_module.SUPABASE_ADMIN_KEY
    if not url or not key:
        raise RuntimeError("SUPABASE_URL 및 Supabase 서버 키가 필요합니다.")
    return create_client(url, key)


# Gemini 키를 담는 환경변수 이름 후보. Render·GitHub Actions 모두 이 두 이름을 씁니다.
GEMINI_KEY_ENV_NAMES = ("GEMINI_API_KEY", "GOOGLE_API_KEY")


def _gemini_api_key() -> tuple[str | None, str | None]:
    """Gemini 키와 그 키가 들어 있던 환경변수 이름을 돌려줍니다.

    키 값 자체는 로그·응답 어디에도 남기지 않고, 어느 이름으로 들어왔는지만 씁니다.
    값 앞뒤 공백은 잘라 냅니다(대시보드 붙여넣기 실수 방지).
    """
    return gemini_api.api_key()


def _gemini_generate_text(prompt: str, model: str, endpoint: str, api_key: str) -> str:
    """Gemini 한 번 호출(테스트에서 대체할 수 있게 분리).

    SDK 대신 v1beta REST를 씁니다. 자세한 이유는 `app/services/gemini_api.py` 참고
    (2026-12-08 08:05 Render 장전 브리핑이 SDK 호출에서 400·404로 비었습니다).
    """
    return gemini_api.generate_text(
        prompt,
        api_key=api_key,
        model=model,
        endpoint=endpoint,
        timeout=_env_float("GEMINI_REPORT_TIMEOUT_SECONDS", 120.0),
        temperature=0.25,
    )


def _gemini_readiness() -> dict[str, Any]:
    """Gemini 쪽 준비 상태를 비밀값 없이 요약합니다.

    이제 SDK 설치 여부는 문제가 되지 않으므로, (1) 키가 어느 이름으로 들어왔는지
    (2) 어떤 종류의 키인지 (3) 어떤 주소를 어떤 순서로 부르는지 (4) 최근 호출
    결과를 보여 줍니다. 그래서 `/api/automation/status`만 읽어도 "키가 없다"와
    "키는 있는데 이 주소·모델이 거부한다"를 구분할 수 있습니다.
    """
    env_name, api_key = _gemini_api_key()
    info: dict[str, Any] = {
        "key_env": env_name,
        "key_present": bool(api_key),
        "key_kind": gemini_api.key_kind(api_key),
        "transport": "rest_v1beta",
        "reason": "ok" if api_key else "missing_key",
        "endpoints": gemini_api.endpoint_plan(api_key) if api_key else [],
        "disabled_models": sorted(
            f"{endpoint}:{model}" for endpoint, model in gemini_api._DISABLED  # noqa: SLF001
        ),
        "last_attempts": gemini_api.failure_summary(),
    }
    return info


def _gemini_diagnosis_hint(info: dict[str, Any]) -> str:
    """진단 정보를 예약 실행 로그에서 바로 읽을 수 있는 한 줄로 바꿉니다."""
    if info.get("reason") == "missing_key":
        return (
            "서버에 GEMINI_API_KEY(또는 GOOGLE_API_KEY)가 없습니다"
            " — 호스팅 대시보드 환경변수에 키를 넣어야 합니다."
        )
    kind = info.get("key_kind") or "unknown"
    attempts = info.get("last_attempts") or []
    tail = attempts[-1]["outcome"] if attempts else "시도 기록 없음"
    return f"키 종류={kind}, 마지막 호출 결과={tail}."


READINESS_CACHE_SECONDS = 60.0
_readiness_cache: dict[str, Any] = {"at": 0.0, "value": None}


def provider_readiness(refresh: bool = False) -> dict[str, Any]:
    """브리핑·뉴스 생성 경로가 실제로 쓸 AI 제공자를 **비밀값 없이** 요약합니다.

    배포 직후 `/api/automation/status`에서 이 값을 읽으면 예약 실행을 기다리지 않고도
    "키가 없다"와 "키는 있는데 이 모델·주소가 거부한다"를 구분할 수 있습니다.
    60초 동안은 계산 결과를 재사용합니다.
    """
    now = time.time()
    cached = _readiness_cache.get("value")
    if (
        not refresh
        and cached is not None
        and now - float(_readiness_cache.get("at") or 0.0) < READINESS_CACHE_SECONDS
    ):
        return cached
    value = {
        "gemini": _gemini_readiness(),
        "groq": {
            "key_present": bool((os.getenv("GROQ_API_KEY") or "").strip()),
            "models": _groq_model_chain(),
        },
        "report_models": _gemini_model_chain(),
    }
    _readiness_cache["at"] = now
    _readiness_cache["value"] = value
    return value


def _log(message: str) -> None:
    """예약 실행 로그에서 어느 제공자·모델이 왜 실패했는지 바로 보이게 남깁니다."""
    print(f"[일일 레포트] {message}", flush=True)


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, "") or default))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return max(0.0, float(os.getenv(name, "") or default))
    except (TypeError, ValueError):
        return default


def _sleep(seconds: float) -> None:
    """백오프 대기. 테스트에서는 이 함수를 패치해 실제로 기다리지 않습니다."""
    if seconds > 0:
        time.sleep(seconds)


def _gemini_model_chain() -> list[str]:
    """설정된 주 모델을 맨 앞에 두고 기본 폴백 모델을 중복 없이 이어 붙입니다."""
    primary = (os.getenv("GEMINI_REPORT_MODEL") or "").strip()
    primary = primary or GEMINI_DEFAULT_FALLBACK_MODELS[0]
    configured = (os.getenv("GEMINI_REPORT_FALLBACK_MODELS") or "").strip()
    extras = (
        [name.strip() for name in configured.split(",") if name.strip()]
        if configured
        else list(GEMINI_DEFAULT_FALLBACK_MODELS)
    )
    chain: list[str] = []
    for name in [primary, *extras]:
        if name and name not in chain:
            chain.append(name)
    return chain


def _groq_model_chain() -> list[str]:
    """Groq 모델 후보. 주 모델을 앞에 두고, 404(모델 없음)면 다음으로 넘어갑니다.

    Groq는 예고 없이 모델을 내립니다(2026-12-08 `llama-3.3-70b-versatile` → 404).
    그래서 한 이름에 매달리지 않고, 사무실 서버에서 실측으로 통한 모델을 잇습니다.
    """
    primary = (os.getenv("GROQ_REPORT_MODEL") or "").strip()
    configured = (os.getenv("GROQ_REPORT_MODELS") or "").strip()
    extras = (
        [name.strip() for name in configured.split(",") if name.strip()]
        if configured
        else list(GROQ_DEFAULT_FALLBACK_MODELS)
    )
    chain: list[str] = []
    for name in [primary or GROQ_DEFAULT_MODEL, *extras]:
        if name and name not in chain:
            chain.append(name)
    return chain


def _exception_status(exc: BaseException) -> int | None:
    """SDK마다 다른 오류 상태 표현(code·status_code·status)을 int로 통일합니다."""
    for attr in ("code", "status_code", "status", "http_status"):
        value = getattr(exc, attr, None)
        if isinstance(value, bool):
            continue
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.isdigit():
            return int(value)
    return None


def _is_transient(exc: BaseException) -> bool:
    """ServerError·429·503처럼 잠시 뒤 재시도할 가치가 있는 오류인지 판단합니다.

    잘못된 API 키(400/401)·없는 모델(404)처럼 재시도해도 결과가 같은 오류는
    다음 모델·다음 제공자로 넘어가는 편이 빠릅니다.
    """
    status = _exception_status(exc)
    if status in TRANSIENT_STATUS_CODES:
        return True
    if status is not None:
        return False
    if type(exc).__name__ in TRANSIENT_ERROR_NAMES:
        return True
    text = str(exc).lower()
    return any(hint in text for hint in TRANSIENT_MESSAGE_HINTS)


def _gemini_endpoint_level_error(note: str) -> bool:
    """키·권한 문제인지 판단합니다. 그렇다면 남은 모델을 부르지 않고 주소를 바꿉니다."""
    markers = ("API_KEY_INVALID", "UNAUTHENTICATED", "PERMISSION_DENIED", "SERVICE_DISABLED")
    return any(marker in note for marker in markers)


# 키·프로젝트·지역처럼 코드로 풀 수 없는 막힘. 이 경우 다른 SDK로 다시 불러도 같습니다.
HARD_BLOCK_MARKERS = (
    "FAILED_PRECONDITION",
    "SERVICE_DISABLED",
    "API_KEY_INVALID",
    "UNAUTHENTICATED",
    "PERMISSION_DENIED",
    "no longer available",
)


def _gemini_hard_blocked(diagnostics: dict[str, Any]) -> bool:
    for attempt in diagnostics.get("attempts", []):
        note = str(attempt.get("reason") or "")
        if note and any(marker in note for marker in HARD_BLOCK_MARKERS):
            return True
    return False


def _gemini_sdk_fallback(prompt: str, diagnostics: dict[str, Any]) -> dict[str, str] | None:
    """REST 경로가 모두 실패했을 때, 예전 `google-genai` SDK 경로를 한 번 더 시도합니다.

    2026-12-08 08:12까지 GitHub Actions는 이 경로(`AIza…` 키 + SDK)로 브리핑을
    발행해 왔습니다. 전송 계층을 REST로 바꾸면서 그 경로가 사라지면, 새 경로에
    문제가 생겼을 때 되돌릴 곳이 없습니다. 그래서 라이브러리가 설치돼 있고 키·지역
    문제로 막힌 것이 아니면 최후 수단으로 남겨 둡니다(`GEMINI_SDK_FALLBACK=0`으로 끔).
    """
    if (os.getenv("GEMINI_SDK_FALLBACK") or "").strip() == "0":
        return None
    if _gemini_hard_blocked(diagnostics):
        return None
    try:
        from google import genai  # noqa: PLC0415 - 설치돼 있을 때만 씁니다.
    except Exception:
        return None
    _, api_key = _gemini_api_key()
    if not api_key:
        return None
    try:
        client = genai.Client(api_key=api_key)
    except Exception:
        return None

    for model in _gemini_model_chain():
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config={"response_mime_type": "application/json", "temperature": 0.25},
            )
            parsed = _clean_json(getattr(response, "text", "") or "")
        except Exception as exc:  # noqa: BLE001 - 최후 수단이므로 실패를 흡수합니다.
            diagnostics["attempts"].append(
                {
                    "provider": "gemini_sdk",
                    "model": model,
                    "ok": False,
                    "error": type(exc).__name__,
                    "status": _exception_status(exc),
                }
            )
            _log(f"Gemini SDK 폴백 실패: {model} ({type(exc).__name__})")
            continue
        if parsed is not None:
            parsed["provider"] = f"gemini:{model}"
            parsed["model"] = model
            diagnostics["attempts"].append(
                {"provider": "gemini_sdk", "model": model, "ok": True}
            )
            _log(f"Gemini SDK 폴백 성공: {model}")
            return parsed
        diagnostics["attempts"].append(
            {"provider": "gemini_sdk", "model": model, "ok": False, "error": "invalid_response"}
        )
    return None


def _generate_with_gemini(prompt: str, diagnostics: dict[str, Any]) -> dict[str, str] | None:
    """Gemini 모델 체인을 돌며 transient 오류는 백오프 재시도합니다.

    키 형식에 따라 주소 순서가 정해지고(`gemini_api.endpoint_plan`), 한 주소에서
    모든 모델이 실패하면 다음 주소도 시도합니다. 404(모델 없음)는 그 조합을
    프로세스에서 비활성화해 다음 실행부터는 부르지 않습니다.
    """
    env_name, api_key = _gemini_api_key()
    models = _gemini_model_chain()
    diagnostics["gemini_models"] = models
    if not api_key:
        diagnosis = _gemini_readiness()
        diagnostics["gemini_client"] = diagnosis
        diagnostics["errors"]["gemini"] = "client_unavailable:missing_key"
        _log(
            f"Gemini 클라이언트 없음(missing_key) — "
            f"{_gemini_diagnosis_hint(diagnosis)} Groq 폴백으로 넘어갑니다."
        )
        return None

    endpoints = gemini_api.endpoint_plan(api_key)
    diagnostics["gemini_endpoints"] = endpoints
    diagnostics["gemini_key_kind"] = gemini_api.key_kind(api_key)
    attempts_per_model = _env_int("GEMINI_REPORT_ATTEMPTS_PER_MODEL", 3)
    base_delay = _env_float("REPORT_RETRY_BASE_SECONDS", 2.0)
    deadline = time.monotonic() + _env_float("GEMINI_REPORT_BUDGET_SECONDS", 180.0)

    for endpoint in endpoints:
        key_problem = False
        for model in models:
            if gemini_api.model_disabled(endpoint, model):
                _log(f"Gemini {model}@{endpoint} 건너뜀: 이전에 404(모델 없음)였습니다.")
                continue
            for attempt in range(1, attempts_per_model + 1):
                if time.monotonic() >= deadline:
                    _log("Gemini 전체 시간 예산을 다 써서 중단합니다.")
                    return None
                error_name = "invalid_response"
                status: int | None = None
                retryable = True
                note = ""
                try:
                    text = _gemini_generate_text(prompt, model, endpoint, api_key)
                    parsed = _clean_json(text or "")
                    if parsed is not None:
                        parsed["provider"] = f"gemini:{model}"
                        parsed["model"] = model
                        diagnostics["attempts"].append(
                            {
                                "provider": "gemini",
                                "model": model,
                                "endpoint": endpoint,
                                "attempt": attempt,
                                "ok": True,
                            }
                        )
                        _log(f"Gemini 성공: {model}@{endpoint} (시도 {attempt}/{attempts_per_model})")
                        return parsed
                except Exception as exc:  # noqa: BLE001 - 제공자 오류를 모두 폴백으로 흡수합니다.
                    error_name = type(exc).__name__
                    status = _exception_status(exc)
                    retryable = _is_transient(exc)
                    note = str(getattr(exc, "note", "") or "")

                diagnostics["attempts"].append(
                    {
                        "provider": "gemini",
                        "model": model,
                        "endpoint": endpoint,
                        "attempt": attempt,
                        "ok": False,
                        "error": error_name,
                        "status": status,
                        "reason": note or None,
                        "retryable": retryable,
                    }
                )
                detail = f"{error_name}({status})" if status else error_name
                if note:
                    detail = f"{detail}:{note}"
                diagnostics["errors"]["gemini"] = f"{model}@{endpoint}:{detail}"
                if status == 404:
                    gemini_api.disable_model(endpoint, model)
                if note and _gemini_endpoint_level_error(note):
                    retryable = False
                    key_problem = True
                next_step = (
                    "재시도"
                    if retryable and attempt < attempts_per_model
                    else "다음 모델로 이동"
                )
                _log(
                    f"Gemini {model}@{endpoint} 실패(시도 {attempt}/{attempts_per_model}):"
                    f" {detail} — {next_step}"
                )
                if not retryable:
                    break
                if attempt < attempts_per_model:
                    _sleep(base_delay * attempt)
            if key_problem:
                # 이 주소가 키를 거부했습니다. 남은 모델은 같은 결과이므로 다음 주소로.
                _log(f"Gemini {gemini_api.endpoint_label(endpoint)} 주소가 키를 거부해 다음 주소로 넘어갑니다.")
                break
    # 모든 주소·모델이 실패했습니다. 예전에 동작하던 SDK 경로가 남아 있으면 한 번 더.
    return _gemini_sdk_fallback(prompt, diagnostics)


def _groq_post_json(payload: dict[str, Any], api_key: str, timeout: float = 90.0) -> dict[str, Any]:
    """Groq OpenAI 호환 엔드포인트를 표준 라이브러리만으로 호출합니다.

    GitHub Actions 워크플로는 `google-genai supabase python-dotenv yfinance`만
    설치하므로 `groq` 패키지 없이도 폴백이 동작해야 합니다.
    """
    request = urllib.request.Request(
        GROQ_CHAT_COMPLETIONS_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "insight-now-report-generator/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - 고정 주소
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Groq도 오류 본문에 이유를 담아 줍니다(모델 없음·구조화 출력 거부 등).
        # 본문 원문은 남기지 않고 오류 코드만 진단에 씁니다.
        note = f"http_{exc.code}"
        try:
            body = json.loads(exc.read().decode("utf-8", "replace")[:2000])
            error = body.get("error") if isinstance(body, dict) else None
            if isinstance(error, dict):
                code = error.get("code") or error.get("type")
                if isinstance(code, str) and code:
                    note += ":" + code[:40]
        except (ValueError, OSError):
            pass
        raise gemini_api.GeminiError(exc.code, note, f"HTTP {exc.code}") from exc


def _groq_content(body: dict[str, Any]) -> str:
    try:
        return str(body["choices"][0]["message"]["content"] or "")
    except (KeyError, IndexError, TypeError):
        return ""


def _groq_payload(model: str, messages: list[dict[str, str]], structured: bool) -> dict[str, Any]:
    """Groq 요청 본문. 추론 모델(gpt-oss·qwen)은 토큰 필드 이름이 다릅니다."""
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": 0.25,
    }
    if model.startswith(("openai/gpt-oss", "qwen/")):
        payload["max_completion_tokens"] = 6144
        payload["reasoning_effort"] = "low"
    else:
        payload["max_tokens"] = 6144
    if structured:
        payload["response_format"] = {"type": "json_object"}
    return payload


def _generate_with_groq(prompt: str, diagnostics: dict[str, Any]) -> dict[str, str] | None:
    """Gemini가 전부 실패했을 때 Groq로 같은 프롬프트를 한 번 더 시도합니다.

    Groq는 모델을 자주 내리므로(`llama-3.3-70b-versatile` → 2026-12-08 404) 후보를
    차례로 시도하고 404면 다음 모델로 넘어갑니다. 일부 모델(gpt-oss 등)은
    `response_format=json_object`를 받지 않으므로, 400이면 같은 모델을 구조화 출력
    없이 한 번 더 부릅니다(사무실 서버 `office-server-v2`와 같은 방식).
    키가 없거나 만료(401/403)면 조용히 건너뛰고 그 사실을 진단정보에 남깁니다.
    """
    api_key = (os.getenv("GROQ_API_KEY") or "").strip()
    if not api_key:
        diagnostics["groq_status"] = "missing_key"
        _log("Groq 폴백 건너뜀: GROQ_API_KEY 미설정 — Gemini 오류만 보고합니다.")
        return None

    models = _groq_model_chain()
    diagnostics["groq_models"] = models
    attempts = _env_int("GROQ_REPORT_ATTEMPTS", 2)
    base_delay = _env_float("REPORT_RETRY_BASE_SECONDS", 2.0)
    messages = [
        {
            "role": "system",
            "content": "너는 한국어 금융 편집자다. 설명·마크다운 코드블록 없이 요청된 JSON 객체 하나만 반환한다.",
        },
        {"role": "user", "content": prompt},
    ]

    for model in models:
        skip_model = False
        for structured in (True, False):
            if skip_model:
                break
            for attempt in range(1, attempts + 1):
                error_name = "invalid_response"
                status: int | None = None
                retryable = True
                note = ""
                try:
                    body = _groq_post_json(
                        _groq_payload(model, messages, structured),
                        api_key,
                    )
                    parsed = _clean_json(_groq_content(body))
                    if parsed is not None:
                        parsed["provider"] = f"groq:{model}"
                        parsed["model"] = model
                        diagnostics["groq_status"] = "success"
                        diagnostics["attempts"].append(
                            {
                                "provider": "groq",
                                "model": model,
                                "attempt": attempt,
                                "ok": True,
                            }
                        )
                        _log(f"Groq 폴백 성공: {model} (시도 {attempt}/{attempts})")
                        return parsed
                except Exception as exc:  # noqa: BLE001 - 만료 키·네트워크 오류를 모두 흡수합니다.
                    error_name = type(exc).__name__
                    status = _exception_status(exc)
                    retryable = _is_transient(exc)
                    note = str(getattr(exc, "note", "") or "")
                    if status in GROQ_AUTH_ERROR_CODES or error_name in {
                        "AuthenticationError",
                        "PermissionDeniedError",
                    }:
                        detail = f"{error_name}({status})" if status else error_name
                        diagnostics["groq_status"] = "auth_error"
                        diagnostics["errors"]["groq"] = detail
                        diagnostics["attempts"].append(
                            {
                                "provider": "groq",
                                "model": model,
                                "attempt": attempt,
                                "ok": False,
                                "error": error_name,
                                "status": status,
                                "retryable": False,
                            }
                        )
                        _log(
                            f"Groq 폴백 건너뜀: GROQ_API_KEY 미설정 또는 만료({status or error_name})"
                            " — Gemini 오류는 위 로그에 그대로 남아 있습니다."
                        )
                        return None

                detail = f"{error_name}({status})" if status else error_name
                if note:
                    detail = f"{detail}:{note}"
                diagnostics["groq_status"] = "failed"
                diagnostics["errors"]["groq"] = f"{model}:{detail}"
                diagnostics["attempts"].append(
                    {
                        "provider": "groq",
                        "model": model,
                        "attempt": attempt,
                        "ok": False,
                        "error": error_name,
                        "status": status,
                        "reason": note or None,
                        "retryable": retryable,
                    }
                )
                _log(f"Groq {model} 실패(시도 {attempt}/{attempts}, structured={structured}): {detail}")
                if status == 404:
                    skip_model = True  # 모델이 없습니다. 다음 모델로.
                    break
                if status in (400, 422) and structured:
                    break  # 구조화 출력만 문제일 수 있으니 일반 출력으로 다시.
                if not retryable:
                    skip_model = True
                    break
                if attempt < attempts:
                    _sleep(base_delay * attempt)
    return None


MARKET_INSTRUMENTS: tuple[tuple[str, str, str], ...] = (
    ("코스피", "^KS11", "국내 지수"),
    ("코스닥", "^KQ11", "국내 지수"),
    ("S&P 500", "^GSPC", "미국 지수"),
    ("나스닥", "^IXIC", "미국 지수"),
    ("다우존스", "^DJI", "미국 지수"),
    ("필라델피아 반도체", "^SOX", "미국 지수"),
    ("VIX", "^VIX", "변동성"),
    ("미 10년물 국채금리", "^TNX", "금리"),
    ("달러인덱스", "DX-Y.NYB", "환율"),
    ("원·달러 환율", "KRW=X", "환율"),
    ("엔·달러 환율", "JPY=X", "환율"),
    ("WTI 유가", "CL=F", "원자재"),
    ("금 선물", "GC=F", "원자재"),
    ("비트코인", "BTC-USD", "자산"),
)


def _market_snapshot() -> list[dict[str, Any]]:
    """Yahoo Finance와 네이버 금융에서 레포트가 인용할 수 있는 지수·금리·환율·원자재를 모읍니다.

    각 항목에 **기준일(as_of)** 과 최근 5거래일 종가를 함께 담아, 휴장일이나
    지연 데이터를 마치 실시간처럼 쓰는 오류를 막습니다.

    국내 지수(코스피·코스닥)는 네이버 금융 확정치를 우선합니다. Yahoo의 ^KS11은
    당일 행이 NaN으로 먼저 들어오거나 종가 갱신이 하루 늦어, 2026-12-05 발행분이
    12-03 종가를 12-04 수치처럼 쓰는 오류가 있었습니다.
    """
    try:
        import yfinance as yf
    except Exception:
        yf = None

    snapshot: list[dict[str, Any]] = []
    naver_quotes = _naver_domestic_index_quotes()

    for name, ticker, group in MARKET_INSTRUMENTS:
        pairs = _yfinance_closes(yf, ticker) if yf is not None else []
        quote = naver_quotes.get(name)
        if len(pairs) < 2 and quote is None:
            continue

        item: dict[str, Any] = {"name": name, "group": group}
        if len(pairs) >= 2:
            current, previous = pairs[-1][1], pairs[-2][1]
            item.update(
                {
                    "value": current,
                    "change_pct": round(((current - previous) / previous) * 100, 2),
                    "prev_value": previous,
                    "as_of": pairs[-1][0],
                    "prev_as_of": pairs[-2][0],
                    "recent_closes": [
                        {"date": date, "value": value} for date, value in pairs[-5:]
                    ],
                }
            )
            if group == "금리":
                # ^TNX는 금리를 % 단위로 표시합니다. 변동은 bp(1bp=0.01%p)로 알려 줍니다.
                item["change_bp"] = round((current - previous) * 100, 1)

        if quote is not None:
            item.update(
                {
                    "value": quote["value"],
                    "change_pct": quote["change_pct"],
                    "prev_value": quote["prev_value"],
                    "as_of": quote["as_of"],
                    "as_of_time": quote.get("as_of_time"),
                    "market_status": quote.get("market_status"),
                    "day": quote.get("day"),
                }
            )
            recent = [row for row in item.get("recent_closes", []) if row["date"] != quote["as_of"]]
            recent.append({"date": quote["as_of"], "value": quote["value"]})
            item["recent_closes"] = recent[-5:]
            if len(item["recent_closes"]) >= 2:
                item["prev_as_of"] = item["recent_closes"][-2]["date"]
        snapshot.append(item)
    return snapshot


NAVER_INDEX_ENDPOINT = "https://polling.finance.naver.com/api/realtime/domestic/index/{code}"
NAVER_DOMESTIC_INDICES = (("코스피", "KOSPI"), ("코스닥", "KOSDAQ"))


def _naver_domestic_index_quotes() -> dict[str, dict[str, Any]]:
    """네이버 금융에서 코스피·코스닥의 마감 확정치와 기준일을 가져옵니다."""
    quotes: dict[str, dict[str, Any]] = {}
    for name, code in NAVER_DOMESTIC_INDICES:
        request = urllib.request.Request(
            NAVER_INDEX_ENDPOINT.format(code=code),
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
                ),
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=12) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception:
            continue
        data = (payload.get("datas") or [{}])[0] if isinstance(payload, dict) else {}
        try:
            close = float(data["closePriceRaw"])
            diff = float(data["compareToPreviousClosePriceRaw"])
            ratio = float(data["fluctuationsRatioRaw"])
        except (KeyError, TypeError, ValueError):
            continue
        traded_at = str(data.get("localTradedAt") or "")
        quote: dict[str, Any] = {
            "value": round(close, 2),
            "change_pct": round(ratio, 2),
            "prev_value": round(close - diff, 2),
            "as_of": traded_at[:10] or None,
            "as_of_time": traded_at[11:16] or None,
            "market_status": data.get("marketStatus"),
        }
        day: dict[str, float] = {}
        for key, raw in (("open", "openPriceRaw"), ("high", "highPriceRaw"), ("low", "lowPriceRaw")):
            try:
                day[key] = round(float(data[raw]), 2)
            except (KeyError, TypeError, ValueError):
                continue
        if day:
            quote["day"] = day
        quotes[name] = quote
    return quotes


def _yfinance_closes(yf: Any, ticker: str) -> list[tuple[str, float]]:
    """종가와 날짜를 짝지어 돌려줍니다.

    Yahoo는 당일 행을 Close=NaN으로 먼저 넣는 경우가 있습니다. 값을 걸러낼 때
    날짜도 같이 빼지 않으면 어제 종가에 오늘 날짜가 붙어 버립니다.
    """
    try:
        history = yf.Ticker(ticker).history(period="10d", auto_adjust=False)
    except Exception:
        return []
    if history is None or history.empty:
        return []
    pairs: list[tuple[str, float]] = []
    try:
        closes = history["Close"].tolist()
    except (KeyError, TypeError):
        return []
    for index, raw in zip(history.index, closes):
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if value != value:  # NaN
            continue
        date = index.strftime("%Y-%m-%d") if hasattr(index, "strftime") else str(index)[:10]
        pairs.append((date, round(value, 2)))
    return pairs


def _report_candidates(client: Client) -> list[dict[str, Any]]:
    fields = "id,title,preview,content,created_at,published_at"
    try:
        response = (
            client.table("analysis_posts")
            .select(fields)
            .eq("is_published", True)
            .eq("category", REPORT_CATEGORY)
            .order("created_at", desc=True)
            .limit(8)
            .execute()
        )
    except Exception:
        response = (
            client.table("analysis_posts")
            .select("id,title,preview,content,published_at")
            .eq("is_published", True)
            .eq("category", REPORT_CATEGORY)
            .order("published_at", desc=True, nullsfirst=False)
            .limit(8)
            .execute()
        )
    return response.data or []


def _latest_quality_report(client: Client) -> dict[str, Any] | None:
    """공개 테스트성 자동 브리핑을 제외한 가장 최근의 분석 레포트를 가져옵니다."""
    for report in _report_candidates(client):
        if not str(report.get("title", "")).startswith(PLACEHOLDER_TITLE_PREFIX):
            return report
    return None


def _edition_report_exists(
    client: Client, edition_info: dict[str, str], now: datetime
) -> bool:
    """같은 날짜·같은 회차 레포트가 이미 공개됐는지 확인해 중복 발행을 막습니다.

    - 같은 한국 날짜에 같은 회차가 있으면 중복입니다.
    - 날짜가 달라도 `EDITION_DEDUPE_HOURS` 안에 같은 회차가 있으면 중복입니다.
      예약 실행이 자정을 넘겨 도착한 경우(예: 토요일 10:37 휴장일 브리핑 뒤
      일요일 00:55 실행)를 막기 위한 것으로, 정규 회차는 24시간 간격이라
      이 창에 걸리지 않습니다.
    """
    prefix = _edition_match_prefix(edition_info)
    try:
        response = (
            client.table("analysis_posts")
            .select("title,created_at,published_at")
            .eq("is_published", True)
            .eq("category", REPORT_CATEGORY)
            .ilike("title", f"{prefix}%")
            .order("published_at", desc=True, nullsfirst=False)
            .limit(12)
            .execute()
        )
    except Exception:
        return False
    local_now = now.astimezone(KST)
    window = timedelta(hours=EDITION_DEDUPE_HOURS)
    for item in response.data or []:
        published = _to_datetime(item.get("published_at") or item.get("created_at"))
        if not published:
            continue
        published = published.astimezone(KST)
        if published.date() == local_now.date():
            return True
        if timedelta(0) <= local_now - published < window:
            return True
    return False


def _to_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except (TypeError, ValueError):
        return None


NEWS_CATEGORY_LABELS = {
    "us_market": "미국 증시·매크로",
    "kr_market": "국내 증시",
    "fx_rate": "외환",
    "bond_rate": "채권·금리",
}
# 레포트가 '지금 시장을 설명하는 기사'만 인용하도록 최근 시간만 사용합니다.
NEWS_MAX_AGE_HOURS = 36


def _recent_korean_news(client: Client, limit: int = 12) -> list[dict[str, str]]:
    """이미 한국어화된 앱 뉴스를 카테고리 균형을 맞춰 레포트 입력으로 준비합니다.

    기존에는 최신 8건을 그대로 썼기 때문에 국내 증시 기사만 8건이 들어가고
    미국·환율·금리 기사가 빠지는 일이 잖았습니다. 카테고리별로 나누어 담고,
    같은 기사가 여러 번 들어간 경우는 지문으로 걸러냅니다.
    """
    try:
        response = (
            client.table("ai_news")
            .select("title,summary,created_at,source_url,category,source_name")
            .order("created_at", desc=True)
            .limit(80)
            .execute()
        )
    except Exception:
        return []

    now = datetime.now(timezone.utc)
    by_category: dict[str, list[dict[str, str]]] = {key: [] for key in NEWS_CATEGORY_LABELS}
    seen_keys: list[str] = []
    for raw in response.data or []:
        title = str(raw.get("title") or "").strip()
        summary = str(raw.get("summary") or "").strip()
        if not title:
            continue
        created = _to_datetime(raw.get("created_at"))
        if created is not None and now - created > timedelta(hours=NEWS_MAX_AGE_HOURS):
            continue
        key = title_key(title)
        if not key or any(is_same_story(key, seen) for seen in seen_keys):
            continue
        seen_keys.append(key)
        category = str(raw.get("category") or "")
        bucket = by_category.setdefault(category, [])
        if len(bucket) >= 4:
            continue
        bucket.append(
            {
                "title": normalize_title(title)[:200],
                "summary": summary[:420],
                "category": category,
                "category_label": NEWS_CATEGORY_LABELS.get(category, "기타"),
                "source_name": str(raw.get("source_name") or "").strip(),
                "published_at": (
                    created.astimezone(KST).strftime("%m-%d %H:%M") if created else ""
                ),
                "sort_key": created.isoformat() if created else "",
            }
        )

    # 카테고리를 번갈아 뽑아 한 분야가 입력을 독점하지 않게 합니다.
    # 가장 최근 기사가 있는 카테고리부터 시작해 신선도를 유지합니다.
    category_order = sorted(
        by_category,
        key=lambda key: (by_category[key][0].get("sort_key") if by_category[key] else ""),
        reverse=True,
    )
    ordered: list[dict[str, str]] = []
    indexes = {key: 0 for key in by_category}
    while len(ordered) < limit:
        progressed = False
        for category in category_order:
            bucket = by_category.get(category) or []
            position = indexes.get(category, 0)
            if position < len(bucket):
                ordered.append(bucket[position])
                indexes[category] = position + 1
                progressed = True
                if len(ordered) >= limit:
                    break
        if not progressed:
            break
    for item in ordered:
        item.pop("sort_key", None)
    return ordered


def _now_kst() -> datetime:
    """테스트에서 시각을 고정할 수 있도록 현재 시각을 한 곳에서 읽습니다."""
    return datetime.now(KST)


def _kr_market_holidays() -> set[str]:
    override = os.getenv("KR_MARKET_HOLIDAYS")
    if override is not None:
        return {part.strip() for part in override.split(",") if part.strip()}
    return set(KR_MARKET_HOLIDAYS_2026)


def _is_trading_day(now: datetime) -> bool:
    """주말·공휴일에는 국내 정규장이 열리지 않습니다."""
    local = now.astimezone(KST)
    return local.weekday() < 5 and local.date().isoformat() not in _kr_market_holidays()


def _session_note(now: datetime) -> str:
    """프롬프트에 넣을 '지금이 장전/장중/마감 후/휴장일 중 어디인지' 설명입니다."""
    local = now.astimezone(KST)
    open_text = f"{KRX_OPEN_HOUR:02d}:{KRX_OPEN_MINUTE:02d}"
    close_text = f"{KRX_CLOSE_HOUR:02d}:{KRX_CLOSE_MINUTE:02d}"
    if not _is_trading_day(local):
        return "오늘은 국내 증시 휴장일(주말·공휴일)입니다. 오늘 정규장은 열리지 않았습니다."
    minutes = local.hour * 60 + local.minute
    if minutes < KRX_OPEN_HOUR * 60 + KRX_OPEN_MINUTE:
        return f"지금은 정규장 개장 전입니다. 오늘 정규장은 {open_text}에 시작합니다."
    if minutes <= KRX_CLOSE_HOUR * 60 + KRX_CLOSE_MINUTE:
        return f"지금은 정규장 진행 중입니다. 정규장은 {close_text}에 끝납니다."
    return f"지금은 정규장({close_text})이 끝난 뒤입니다. 오늘 국내장 결과는 확정되었습니다."


def _edition_for_clock(now: datetime) -> str | None:
    local = now.astimezone(KST)
    minutes = local.hour * 60 + local.minute
    for key, ((start_hour, start_minute), (end_hour, end_minute)) in EDITION_WINDOWS.items():
        if start_hour * 60 + start_minute <= minutes <= end_hour * 60 + end_minute:
            return key
    return None


def _edition_match_prefix(edition_info: dict[str, Any]) -> str:
    """회차 브리핑을 찾을 때 쓰는 제목 접두사(닫는 대괄호 없이 넓게)."""
    return str(edition_info.get("match_prefix") or edition_info.get("title_prefix") or "")


def _dated_closed_day_edition(now: datetime) -> dict[str, Any]:
    """휴장일 브리핑에 발행 날짜를 붙인 회차 정보를 만듭니다.

    연휴가 이어지면 휴장일 브리핑의 제목과 내용이 사실상 같아져 피드에 같은
    제목이 두 번 보입니다. 그래서 `[휴장일·12/6] …`처럼 날짜를 넣어 구분하고,
    조회는 `[휴장일` 접두사로 두 형식을 모두 찾습니다.
    """
    local = now.astimezone(KST)
    return {
        **REPORT_EDITIONS["closed_day"],
        "title_prefix": f"[휴장일·{local.month}/{local.day}]",
        "match_prefix": "[휴장일",
    }


def _resolve_report_edition(edition: str | None, now: datetime) -> dict[str, Any]:
    """시각과 시장 상태에 맞는 브리핑 회차를 고릅니다.

    예약 실행(GitHub Actions·Render)은 수십 분에서 몇 시간까지 늦을 수 있습니다.
    '장시작 전' 브리핑을 밤 8시에 발행하던 문제를 막기 위해, 요청된 회차가
    현재 시각의 시간대와 다르면 시각에 맞는 회차로 바꿉니다.
    """
    local = now.astimezone(KST)
    if not _is_trading_day(local):
        return _dated_closed_day_edition(local)
    clock_edition = _edition_for_clock(local) or "closing_next_day"
    if edition in EDITION_WINDOWS and edition == clock_edition:
        return REPORT_EDITIONS[edition]
    return REPORT_EDITIONS[clock_edition]


def _in_clock_window(
    local: datetime, window: tuple[tuple[int, int], tuple[int, int]]
) -> bool:
    """`((시, 분), (시, 분))` 창 안인지 판정합니다(양 끝 포함)."""
    (start_hour, start_minute), (end_hour, end_minute) = window
    minutes = local.hour * 60 + local.minute
    return start_hour * 60 + start_minute <= minutes <= end_hour * 60 + end_minute


def resolve_tick_edition(
    requested: str | None, now: datetime
) -> tuple[str | None, str]:
    """10분 틱 실행이 지금 발행을 시도해도 되는지 판정합니다(발행은 하지 않음).

    반환값은 `(회차 키 또는 None, 사유)`입니다. 중복 발행은 여전히
    `generate_and_upload_report`의 회차 가드가 막으므로, 이 함수는 '이 시각에 이
    회차를 시도해도 되는가'만 봅니다.

    - 휴장일에는 아침 창에서 휴장일 브리핑만 시도합니다.
    - 거래일에는 시각으로 정해진 회차만, 그 회차의 틱 창 안에서만 시도합니다.
    """
    local = now.astimezone(KST)
    if not _is_trading_day(local):
        if requested not in (None, "pre_open", "closed_day"):
            return None, "edition_window_mismatch"
        if _in_clock_window(local, TICK_PUBLISH_WINDOWS["pre_open"]):
            return "closed_day", "holiday_in_window"
        return None, "holiday_outside_window"
    clock_edition = _edition_for_clock(local) or "closing_next_day"
    if requested and requested != clock_edition:
        # 예: 09:40에 도착한 장전 틱. 시각에 맞는 회차로 바꿔 발행하면 장중 브리핑이
        # 12:05보다 일찍 나가므로, 여기서 멈춥니다.
        return None, "edition_window_mismatch"
    if not _in_clock_window(local, TICK_PUBLISH_WINDOWS[clock_edition]):
        return None, "outside_tick_window"
    return clock_edition, "in_window"


def _clean_json(raw: str) -> dict[str, str] | None:
    raw = raw.strip().replace("```json", "").replace("```", "").strip()
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        return None
    try:
        value = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None

    required = ("title", "preview", "content")
    if not isinstance(value, dict) or not all(str(value.get(key, "")).strip() for key in required):
        return None
    title = str(value["title"]).strip()[:120]
    preview = str(value["preview"]).strip()[:600]
    content = str(value["content"]).strip()
    if len(content) < 300:
        return None
    # 회차별 필수 구조(## 소제목)가 거의 없는 초안은 같은 프롬프트로 다시 시도합니다.
    if len(re.findall(r"^##\s", content, re.MULTILINE)) < 3:
        return None
    if len(content) < SOFT_MIN_CHARS:
        # 짧아도 발행은 합니다(예약 창을 놓치면 그 회차가 비기 때문). 대신 남겨 둡니다.
        _log(
            f"본문이 짧습니다: {len(content)}자 (목표 {REPORT_MIN_CHARS}~{REPORT_MAX_CHARS}자)"
        )
    return {"title": title, "preview": preview, "content": content}


MARKET_GROUP_ORDER = ("국내 지수", "미국 지수", "금리", "환율", "원자재", "변동성", "자산", "기타")


def _format_market_snapshot(market: list[dict[str, Any]]) -> str:
    """시장 수치를 기준일·최근 흐름과 함께 프롬프트용 텍스트로 만듭니다."""
    if not market:
        return "- 주요 지수 수집 지연: 수치가 없는 항목은 단정하지 말 것"
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in market:
        grouped.setdefault(str(item.get("group") or "기타"), []).append(item)

    lines: list[str] = []
    for group in MARKET_GROUP_ORDER:
        items = grouped.get(group)
        if not items:
            continue
        lines.append(f"[{group}]")
        for item in items:
            if item.get("change_pct") is None:
                lines.append(f"- {item['name']}: {item['value']:,.2f}")
                continue
            text = f"- {item['name']}: {item['value']:,.2f} ({item['change_pct']:+.2f}%"
            if item.get("change_bp") is not None:
                text += f", {item['change_bp']:+.1f}bp"
            text += f") · 기준일 {item.get('as_of') or '확인 불가'}"
            if item.get("prev_as_of"):
                text += f" (직전 거래일 {item['prev_as_of']} 종가 대비)"
            recent = item.get("recent_closes") or []
            if recent:
                text += " · 최근 종가 " + " → ".join(f"{row['value']:,.2f}" for row in recent)
            lines.append(text)
    return "\n".join(lines)


def _format_news_input(news: list[dict[str, str]]) -> str:
    if not news:
        return "- 최신 뉴스 입력이 부족합니다. 확인되지 않은 사건·수치·발언을 만들지 말 것"
    lines: list[str] = []
    for item in news:
        source = item.get("source_name") or "출처 미상"
        published = item.get("published_at") or ""
        lines.append(
            f"- [{item.get('category_label') or '기타'}] {item['title']} ({source}, {published})"
        )
        if item.get("summary"):
            lines.append(f"  요약: {item['summary']}")
    return "\n".join(lines)


def _section_guide(edition_info: dict[str, Any]) -> str:
    """소제목과 작성 지침을 분리해 보여 줍니다.

    같은 줄에 붙여 주면 모델이 지침까지 `##` 제목으로 복사하는 일이 있어(2026-12-05 실제 발행분),
    지침은 다음 줄에 따로 적습니다.
    """
    lines: list[str] = []
    for index, (name, guide) in enumerate(edition_info["sections"], start=1):
        lines.append(f"{index}. ## {name}")
        lines.append(f"   지침: {guide}")
    return "\n".join(lines)


def _previous_same_edition(
    client: Client, edition_info: dict[str, Any], now: datetime
) -> dict[str, Any] | None:
    """같은 회차의 지난 브리핑(보통 전 거래일)을 찾아 비교 기준으로 씁니다."""
    prefix = _edition_match_prefix(edition_info)
    try:
        response = (
            client.table("analysis_posts")
            .select("title,preview,content,created_at,published_at")
            .eq("is_published", True)
            .eq("category", REPORT_CATEGORY)
            .ilike("title", f"{prefix}%")
            .order("created_at", desc=True)
            .limit(12)
            .execute()
        )
    except Exception:
        return None
    for item in response.data or []:
        published = _to_datetime(item.get("published_at") or item.get("created_at"))
        if published and published.astimezone(KST).date() < now.astimezone(KST).date():
            return item
    return None


def _build_report_prompt(
    previous: dict[str, Any] | None,
    previous_same: dict[str, Any] | None,
    now: datetime,
    market: list[dict[str, Any]],
    recent_news: list[dict[str, str]],
    edition_info: dict[str, Any],
) -> tuple[str, str]:
    """회차 역할이 드러나는 브리핑 프롬프트와, 수치 검증에 허용할 입력 텍스트를 만듭니다."""
    previous_title = str((previous or {}).get("title") or "이전 레포트 없음")
    previous_context = str((previous or {}).get("content") or "이전 분석 레포트가 없습니다.")[-6000:]
    same_title = str((previous_same or {}).get("title") or "같은 회차 이전 브리핑 없음")
    same_context = str((previous_same or {}).get("content") or "")[-4000:]
    market_text = _format_market_snapshot(market)
    news_text = _format_news_input(recent_news)
    local_now = now.astimezone(KST)
    weekday = ["월", "화", "수", "목", "금", "토", "일"][local_now.weekday()]
    session_note = _session_note(local_now)

    prompt = f"""
너는 Insight Now의 20년 경력 글로벌 시장 전략가이자 한국어 금융 편집자다.
독자는 한국 개인 투자자이고, 모바일에서 3분 안에 읽는다.
지금 시각은 {local_now.strftime('%Y년 %m월 %d일 %H:%M')} (KST, {weekday}요일)이다.
{session_note}
이번 회차는 **{edition_info['label']}**이다. 제목 앞에는 시스템이 `{edition_info['title_prefix']}` 접두사를 붙이므로 제목에는 넣지 않는다.

[이번 회차의 임무]
{edition_info['mission']}

[이번 회차에서 절대 하지 말 것]
{edition_info['forbidden']}

[검증된 시장 수치] (이 목록의 숫자만 인용할 수 있다)
{market_text}

[앱이 수집·한국어화한 최신 금융 뉴스]
{news_text}

[직전 브리핑 (가장 최근 발행분)]
제목: {previous_title}
본문:
{previous_context}

[같은 회차의 지난 브리핑 (비교 기준)]
제목: {same_title}
본문:
{same_context if same_context else '없음'}

[사실·수치 원칙]
1. 숫자는 반드시 [검증된 시장 수치]에 있는 값을 그대로 쓴다(예: 5,241.55, -5.01%). 목록에 없는 수치를 새로 만들거나 어림수로 바꾸지 않는다.
2. 수치에는 기준일을 붙인다. 기준일이 오늘이 아니면 '직전 거래일 종가 기준'처럼 분명히 밝힌다.
3. 외국인·기관 순매수, 프로그램 매매, 체결 강도, 공매도 잔고는 입력에 없다. 뉴스가 직접 인용한 경우에만 '○○ 보도에 따르면'으로 쓰고, 그 외에는 '수급 수치는 확인되지 않음'이라고 쓴다.
4. 입력에 없는 사건·발언·정책·실적·공시·일정을 만들지 않는다. 확실하지 않으면 '확인되지 않음', '관찰 필요'로 쓴다.
5. 특정 종목의 매수·매도·목표가·손절가를 지시하지 않고 수익을 보장하지 않는다. 대신 '어떤 조건이 확인되면 무엇을 볼지'를 조건문으로 쓴다.

[글쓰기 원칙]
1. 뻔한 시황 나열("혼조세가 지속되고 있다")을 쓰지 않는다. 모든 문장에 근거 수치나 구체적 조건을 붙인다.
2. 같은 회차의 지난 브리핑과 비교해 관점이 **지속**인지 **반전**인지 밝히고, 반전이면 어떤 수치·뉴스 때문에 바뀌었는지 쓴다.
3. 시장 전체에 파급되는 이슈를 먼저 쓰고, 개별 기업 이슈는 파급 근거가 있을 때만 짧게 다룬다.
4. 각 불릿은 2줄을 넘기지 않고, 한 문단은 3문장을 넘기지 않는다. 마크다운 표·코드블록·이모지는 쓰지 않는다.
5. 본문 전체는 공백 포함 2,000~3,000자로 쓴다. 분량을 채우려고 같은 말을 반복하지 않는다.
6. 같은 수치·문장을 두 섹션에 다시 쓰지 않는다. '숫자로 보는 오늘'은 목록, 본문 섹션은 해석이다.
7. '30초 요약'은 사실, '오늘의 결론 3줄'은 대응이다. 두 섹션이 같은 문장이면 실패로 본다.

[제목 규칙] (푸시 알림 첫 줄에서 눌러 보고 싶게)
- 45자 이내. `{edition_info['title_prefix']}`는 넣지 않는다.
- 가장 중요한 사실 하나만 담는다. "및", "그리고", "종합", "동향" 같은 나열·상투어로 끝내지 않는다.
- 숫자를 최소 하나 넣어 구체성을 만든다(지수·등락률·환율·금리 등 입력 값).
- 좋은 예: "코스피 5% 급락, 방아쇠는 오픈AI…내일 9시에 볼 3가지"
- 나쁜 예: "국내외 증시 동향 및 주요 이슈 점검", "글로벌 증시 혼조세 속 불확실성 지속"

[미리보기 규칙]
- 2~3문장. 첫 문장에 핵심 수치와 원인을 넣고, 마지막 문장은 지금 독자가 확인할 것을 제시한다.

[반환 형식]
반드시 아래 JSON 객체 하나만 반환한다. 설명·인사말·코드블록을 붙이지 않는다.
{{
  "title": "제목",
  "preview": "미리보기",
  "content": "마크다운 본문"
}}

[본문 필수 구조] (순서와 제목을 그대로 사용. `##` 뒤에는 소제목만 쓰고, 아래 '지침' 문장은 제목에 붙이지 않는다)
{_section_guide(edition_info)}
""".strip()

    allowed_text = "\n".join([market_text, news_text, previous_context, same_context])
    return prompt, allowed_text


def _numeric_values(text: str) -> set[float]:
    """텍스트의 숫자를 값 기준으로 모읍니다(1,322.7과 1,322.70을 같게 보기 위해)."""
    values: set[float] = set()
    for raw in re.findall(r"\d[\d,]*(?:\.\d+)?", str(text or "")):
        try:
            values.add(round(float(raw.replace(",", "").rstrip(".")), 2))
        except (TypeError, ValueError):
            continue
    return values


def _suspicious_numbers(content: str, allowed_text: str) -> list[str]:
    """본문에 입력에 없는 숫자가 있는지 찾습니다(할루시네이션 점검).

    연도·시각·작은 정수와 '5,200선' 같은 라운드 기준선은 오탐이 많아 제외하고,
    지수·환율처럼 자릿수가 큰 값이나 소수점 둘째 자리까지 쓴 값을 확인합니다.
    """
    allowed = _numeric_values(allowed_text)
    suspicious: list[str] = []
    for raw in re.findall(r"\d[\d,]*(?:\.\d+)?", str(content or "")):
        token = raw.replace(",", "").rstrip(".")
        integer, _, decimals = token.partition(".")
        try:
            value = round(float(token), 2)
        except (TypeError, ValueError):
            continue
        if value in allowed:
            continue
        if integer.startswith("20") and len(integer) == 4 and not decimals:
            continue  # 연도
        if not decimals:
            if len(integer) < 4:
                continue
            if int(integer) % 50 == 0:
                continue  # 5,200선·5,500선 같은 라운드 기준선
        if decimals and len(integer) < 3 and len(token) < 6:
            continue
        if token not in suspicious:
            suspicious.append(token)
    return suspicious


def _ai_report(
    previous: dict[str, Any] | None,
    now: datetime,
    market: list[dict[str, Any]],
    recent_news: list[dict[str, str]],
    edition: str | None = None,
    previous_same: dict[str, Any] | None = None,
) -> tuple[dict[str, str] | None, dict[str, Any]]:
    """회차별 프롬프트로 브리핑을 만들고, 입력에 없는 수치가 있으면 한 번 고칩니다.

    반환값은 (레포트, 진단정보)입니다. 모든 경로가 실패하면 레포트는 None이고,
    진단정보에는 모델별 시도 내역과 마지막 오류가 담겨 발행/보류 결과에 실립니다.
    """
    diagnostics: dict[str, Any] = {
        "provider": None,
        "attempts": [],
        "gemini_models": [],
        "gemini_client": None,
        "groq_status": "not_attempted",
        "errors": {},
        "unverified_numbers": [],
    }

    edition_info = _resolve_report_edition(edition, now)
    diagnostics["edition"] = edition_info["label"]
    prompt, allowed_text = _build_report_prompt(
        previous, previous_same, now, market, recent_news, edition_info
    )

    report = _generate_with_gemini(prompt, diagnostics)
    if report is None:
        report = _generate_with_groq(prompt, diagnostics)

    if report is not None and (market or recent_news):
        body = f"{report.get('content', '')} {report.get('preview', '')}"
        flagged = _suspicious_numbers(body, allowed_text)
        if flagged:
            diagnostics["unverified_numbers"] = flagged[:8]
            _log(f"입력에 없는 수치 발견: {', '.join(flagged[:8])} — 수정 요청을 보냅니다.")
            repair_prompt = (
                f"{prompt}\n\n[수정 요청]\n"
                f"방금 초안에 [검증된 시장 수치]·뉴스에 없는 숫자가 있었다: {', '.join(flagged[:8])}\n"
                "같은 구조와 회차 역할을 유지하되, 그 숫자는 지우거나 입력에 있는 값으로 바꿔 JSON 전체를 다시 반환하라. "
                "새 수치를 만들지 말고, 근거가 없으면 '확인되지 않음'으로 쓴다."
            )
            repaired = _generate_with_gemini(repair_prompt, diagnostics)
            if repaired is None:
                repaired = _generate_with_groq(repair_prompt, diagnostics)
            if repaired is not None:
                remaining = _suspicious_numbers(
                    f"{repaired.get('content', '')} {repaired.get('preview', '')}", allowed_text
                )
                if len(remaining) <= len(flagged):
                    report = repaired
                    diagnostics["unverified_numbers_after_repair"] = remaining[:8]

    if report is not None:
        diagnostics["provider"] = report.get("provider")
    else:
        _log(
            "모든 레포트 생성 경로가 실패했습니다"
            f" — gemini={diagnostics['errors'].get('gemini')}"
            f", groq={diagnostics['groq_status']}"
            f"{('(' + str(diagnostics['errors']['groq']) + ')') if diagnostics['errors'].get('groq') else ''}"
        )
    return report, diagnostics

PROBE_PROMPT = (
    '{"ok": true} 만 담은 JSON 하나를 반환하세요. 설명이나 다른 키는 넣지 마세요.'
)


def probe_providers() -> dict[str, Any]:
    """발행하지 않고 AI 호출 경로만 점검합니다(관리자 진단용).

    정시 브리핑이 비었을 때 "키가 없다 / 키가 거부된다 / 모델이 없다"를 사람이
    피드를 건드리지 않고 바로 확인할 수 있게, 실제 생성과 **같은 함수**를 아주 짧은
    프롬프트로 한 번 돌립니다. 결과를 DB에 쓰지 않으므로 발행·중복 가드에 영향이 없습니다.
    """
    started = time.monotonic()
    diagnostics: dict[str, Any] = {
        "attempts": [],
        "errors": {},
        "gemini_models": _gemini_model_chain(),
        "gemini_client": None,
        "gemini_endpoints": [],
        "groq_status": "not_attempted",
    }
    gemini = _generate_with_gemini(PROBE_PROMPT, diagnostics)
    groq = None
    if gemini is None:
        groq = _generate_with_groq(PROBE_PROMPT, diagnostics)
    return {
        "gemini_ok": gemini is not None,
        "groq_ok": groq is not None,
        "provider": (gemini or groq or {}).get("provider"),
        "groq_status": diagnostics.get("groq_status"),
        "gemini_models": diagnostics.get("gemini_models"),
        "gemini_endpoints": diagnostics.get("gemini_endpoints"),
        "errors": diagnostics.get("errors"),
        "attempts": diagnostics.get("attempts", [])[-16:],
        "readiness": provider_readiness(refresh=True),
        "took_seconds": round(time.monotonic() - started, 2),
    }


def _is_manual_run() -> bool:
    """사람이 직접 돌린 실행(workflow_dispatch)인지 판단합니다.

    정정 발행은 사람이 의도해서 다시 돌릴 때만 허용합니다. 예약 실행에서 허용하면
    백업 실행끼리 같은 회차를 계속 다시 발행하게 됩니다.
    """
    return os.getenv("GITHUB_EVENT_NAME", "").strip() == "workflow_dispatch"


def _same_day_edition_reports(
    client: Client,
    edition_info: dict[str, Any],
    now: datetime,
    exclude_id: Any = None,
) -> list[dict[str, Any]]:
    """같은 날 같은 회차로 이미 공개된 브리핑을 찾습니다(정정 발행 시 숨길 대상)."""
    prefix = _edition_match_prefix(edition_info)
    try:
        response = (
            client.table("analysis_posts")
            .select("id,title,published_at,created_at")
            .eq("is_published", True)
            .eq("category", REPORT_CATEGORY)
            .ilike("title", f"{prefix}%")
            .order("created_at", desc=True)
            .limit(10)
            .execute()
        )
    except Exception:
        return []
    stale: list[dict[str, Any]] = []
    for item in response.data or []:
        if exclude_id is not None and item.get("id") == exclude_id:
            continue
        published = _to_datetime(item.get("published_at") or item.get("created_at"))
        if published and published.astimezone(KST).date() == now.astimezone(KST).date():
            stale.append(item)
    return stale


def _report_title_fingerprint(title: Any) -> str:
    """회차 접두사·꼬리표를 뺀 제목 지문. 같은 내용의 브리핑을 같은 제목으로 봅니다."""
    return title_key(normalize_title(str(title or "")))


def _recent_duplicate_report(
    client: Client, title: str, now: datetime
) -> dict[str, Any] | None:
    """최근 `DUPLICATE_TITLE_WINDOW_HOURS` 안에 사실상 같은 제목으로 발행된 브리핑을 찾습니다.

    회차 키가 달라도(예: 늦게 도착한 장마감 실행이 휴장일 회차로 바뀐 경우) 내용이
    같은 브리핑이 두 번 올라가는 일을 막는 마지막 안전망입니다.
    """
    candidate = _report_title_fingerprint(title)
    if not candidate:
        return None
    try:
        response = (
            client.table("analysis_posts")
            .select("id,title,published_at,created_at")
            .eq("is_published", True)
            .eq("category", REPORT_CATEGORY)
            .order("published_at", desc=True, nullsfirst=False)
            .limit(24)
            .execute()
        )
    except Exception:
        return None
    local_now = now.astimezone(KST)
    window = timedelta(hours=DUPLICATE_TITLE_WINDOW_HOURS)
    for item in response.data or []:
        published = _to_datetime(item.get("published_at") or item.get("created_at"))
        if not published:
            continue
        if not (timedelta(0) <= local_now - published.astimezone(KST) <= window):
            continue
        seen = _report_title_fingerprint(item.get("title"))
        if not seen:
            continue
        if seen == candidate or is_same_story(seen, candidate, threshold=0.95):
            return item
    return None


def _hide_reports(client: Client, report_ids: list[Any]) -> int:
    """정정 발행된 브리핑을 피드에서 숨깁니다(삭제 대신 공개 여부만 바꿉니다)."""
    hidden = 0
    for report_id in report_ids:
        try:
            client.table("analysis_posts").update({"is_published": False}).eq(
                "id", report_id
            ).execute()
            hidden += 1
        except Exception as exc:
            _log(f"기존 브리핑 숨김 실패({report_id}): {type(exc).__name__}")
    return hidden


def _hide_legacy_placeholder_reports(client: Client) -> int:
    """정교한 레포트가 생성된 뒤에만 과거 테스트성 공개 항목을 피드에서 숨깁니다."""
    try:
        result = (
            client.table("analysis_posts")
            .select("id,title")
            .eq("is_published", True)
            .ilike("title", f"{PLACEHOLDER_TITLE_PREFIX}%")
            .limit(20)
            .execute()
        )
        hidden = 0
        for item in result.data or []:
            client.table("analysis_posts").update({"is_published": False}).eq(
                "id", item["id"]
            ).execute()
            hidden += 1
        return hidden
    except Exception:
        return 0


def generate_and_upload_report(
    force: bool = False,
    min_interval_hours: int = 3,
    edition: str | None = None,
    allow_republish: bool | None = None,
) -> dict[str, Any]:
    """재시도·모델 폴백·Groq 폴백으로 레포트를 생성·검증한 뒤 공개 발행합니다.

    `force=True`는 정해진 3회 발행이나 장애 복구에서 중복 시간 제한을 넘겨
    현재 회차를 생성할 때 사용합니다. 모델 실패는 공개 임시 콘텐츠가 아닌
    `deferred` 상태로 반환됩니다.

    `allow_republish=True`(사람이 직접 돌린 workflow_dispatch)이면 같은 날 같은
    회차의 기존 브리핑을 **정정 발행**으로 교체합니다. 새 글을 발행한 뒤 기존 글은
    삭제하지 않고 `is_published=False`로 내려 피드에서만 내립니다.
    """
    now = _now_kst()
    if allow_republish is None:
        allow_republish = _is_manual_run()
    try:
        client = _supabase_client()
        edition_info = _resolve_report_edition(edition, now)
        used_edition = edition_info.get("key") or next(
            (key for key, value in REPORT_EDITIONS.items() if value is edition_info),
            None,
        )
        edition_note: dict[str, Any] = {"edition": edition_info["label"]}
        if edition and used_edition and edition != used_edition:
            # 예약 실행이 시간대를 넘겨 늦게 도착한 경우. 엉뚱한 회차 대신 시각에 맞는
            # 회차로 발행하고, 무엇이 바뀌었는지 결과에 남깁니다.
            edition_note["requested_edition"] = edition
            edition_note["edition_adjusted_reason"] = "requested_edition_window_passed"
            _log(
                f"요청 회차 {edition} → 발행 회차 {used_edition}로 변경(예약 실행 지연)"
            )
        if _edition_report_exists(client, edition_info, now) and not allow_republish:
            return {
                "status": "skipped",
                "reason": "edition_already_published",
                **edition_note,
            }
        previous = _latest_quality_report(client)
        previous_time = _to_datetime(
            (previous or {}).get("created_at") or (previous or {}).get("published_at")
        )
        if (
            not force
            and previous_time
            and now - previous_time.astimezone(KST) < timedelta(hours=min_interval_hours)
        ):
            return {
                "status": "skipped",
                "reason": "recent_quality_report_exists",
                "latest_at": previous_time.isoformat(),
                **edition_note,
            }

        market = _market_snapshot()
        recent_news = _recent_korean_news(client)
        previous_same = _previous_same_edition(client, edition_info, now)
        report, provider_diagnostics = _ai_report(
            previous,
            now,
            market,
            recent_news,
            edition=edition,
            previous_same=previous_same,
        )
        if report is None:
            return {
                "status": "deferred",
                "reason": "all_report_providers_unavailable",
                "market_items": len(market),
                "news_items": len(recent_news),
                "gemini_models": provider_diagnostics.get("gemini_models", []),
                "gemini_error": provider_diagnostics.get("errors", {}).get("gemini"),
                "gemini_client": provider_diagnostics.get("gemini_client"),
                "groq_status": provider_diagnostics.get("groq_status"),
                "groq_error": provider_diagnostics.get("errors", {}).get("groq"),
                "attempts": provider_diagnostics.get("attempts", [])[-12:],
                **edition_note,
            }
        title_prefix = edition_info["title_prefix"]
        if not report["title"].startswith(title_prefix):
            report["title"] = f"{title_prefix} {report['title']}"[:120]

        # 회차 키를 피해 가는 중복(날짜 경계·회차 변경)은 제목으로 한 번 더 막습니다.
        if not allow_republish:
            duplicate = _recent_duplicate_report(client, report["title"], now)
            if duplicate is not None:
                _log(
                    "같은 제목의 브리핑이 최근에 있어 발행을 건너뜁니다: "
                    f"{duplicate.get('id')} {duplicate.get('title')}"
                )
                return {
                    "status": "skipped",
                    "reason": "duplicate_title_recent",
                    "duplicate_of": duplicate.get("id"),
                    "duplicate_title": duplicate.get("title"),
                    **edition_note,
                }

        # 일일 브리핑은 리워드 포인트로 여는 유료 글로 발행합니다.
        from app.services import post_access

        data = {
            "title": report["title"],
            "preview": report["preview"],
            "content": report["content"],
            "category": REPORT_CATEGORY,
            "is_published": True,
            "access_type": post_access.STORED_POINTS_ACCESS,
            "author_id": os.getenv("SYSTEM_AUTHOR_ID", DEFAULT_AUTHOR_ID),
            "published_at": datetime.now(timezone.utc).isoformat(),
        }
        # `point_cost` 컬럼이 아직 없는 DB(운영 초기 상태)에서는 가격을 환경변수 기본값으로 씁니다.
        if post_access.supports_point_cost(client):
            data["point_cost"] = post_access.point_cost()
        inserted = client.table("analysis_posts").insert(data).execute()
        created = (inserted.data or [data])[0]
        # 정정 발행: 같은 날 같은 회차의 기존 글은 삭제하지 않고 피드에서만 내립니다.
        retracted = 0
        if allow_republish:
            stale = _same_day_edition_reports(
                client, edition_info, now, exclude_id=created.get("id")
            )
            retracted = _hide_reports(client, [item.get("id") for item in stale])
            if retracted:
                _log(f"정정 발행으로 기존 브리핑 {retracted}건을 피드에서 내렸습니다.")
        hidden_placeholders = _hide_legacy_placeholder_reports(client)
        # 이미 무료로 발행된 지난 브리핑도 유료 정책으로 정리합니다(멱등).
        try:
            briefing_policy = post_access.apply_paid_policy(client)
        except Exception as exc:  # noqa: BLE001 - 정책 정리가 발행 결과를 막지 않습니다.
            briefing_policy = {"updated": 0, "error_type": type(exc).__name__}
        provider = str(report.get("provider") or "gemini")
        provider_family = provider.split(":", 1)[0]
        return {
            "status": "published",
            "id": created.get("id"),
            "title": data["title"],
            "quality": f"{provider_family}_continuity",
            "provider": provider,
            "model": report.get("model"),
            **edition_note,
            "market_items": len(market),
            "news_items": len(recent_news),
            "previous_same_edition": bool(previous_same),
            "republished": bool(allow_republish),
            "retracted_reports": retracted,
            "unverified_numbers": provider_diagnostics.get("unverified_numbers", []),
            "unverified_numbers_after_repair": provider_diagnostics.get(
                "unverified_numbers_after_repair", []
            ),
            "hidden_placeholder_reports": hidden_placeholders,
            "briefing_policy": briefing_policy,
        }
    except Exception as exc:
        # 예약 실행 로그에서 원인을 바로 볼 수 있게 오류 코드·메시지를 남깁니다.
        message = str(getattr(exc, "message", "") or exc)
        code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
        _log(f"발행 실패: {type(exc).__name__} code={code} message={message[:300]}")
        return {
            "status": "failed",
            "error_type": type(exc).__name__,
            "error_code": code,
            "error": message[:300],
        }


if __name__ == "__main__":
    force_from_env = os.getenv("FORCE_REPORT", "").strip().lower() in {"1", "true", "yes"}
    result = generate_and_upload_report(
        force=force_from_env,
        edition=os.getenv("REPORT_EDITION") or None,
        allow_republish=_is_manual_run(),
    )
    print(json.dumps(result, ensure_ascii=False))
    if result.get("status") in {"failed", "deferred"}:
        raise SystemExit(1)
