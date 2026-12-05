"""스토어 심사·법적 고지 문구와 확률형 게임 공시를 한 곳에서 관리합니다.

4단계의 목적
- 구글 플레이/원스토어 심사에서 요구하는 **이용약관·개인정보처리방침·금융투자 면책 고지**를
  앱 안에서 언제든 읽을 수 있게 합니다.
- 아케이드 재화(게임 칩)가 현금·상품권으로 환전되지 않는 **오락용 재화**임을 명확히 고지합니다.
- 게임 7종의 실제 배당표·확률·환수율(RTP)을 `/api/chat/community/game/rules`와 같은
  계산 결과(`app/services/arcade_engine.py`)에서 그대로 공개합니다.

문구를 바꿀 때는 `LEGAL_VERSION`과 `EFFECTIVE_DATE`를 함께 올려 주세요.
앱은 이 값을 화면 하단에 표시하므로, 어떤 약관 버전을 사용자가 읽었는지 추적할 수 있습니다.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.services import arcade_engine

LEGAL_VERSION = "2026.12.05"
EFFECTIVE_DATE = "2026-12-05"
CONTACT_EMAIL = "hancum2@gmail.com"

NOTICES_ENDPOINT = "/api/chat/community/legal/notices"
PROBABILITY_ENDPOINT = "/api/chat/community/legal/probability"
RULES_ENDPOINT = "/api/chat/community/game/rules"

INVESTMENT_DISCLAIMER = (
    "본 앱의 AI 리포트·뉴스·통계는 투자 권유가 아니며 투자 책임은 본인에게 있습니다."
)

CURRENCY_POLICY: dict[str, Any] = {
    "reward_points": {
        "label": "리워드 포인트",
        "earn": ["출석 체크(+10P)", "보상형 광고 시청(+5P, 1일 5회)", "커뮤니티 글·수익 인증"],
        "use": ["기프티콘 교환"],
        "cash_value": False,
        "notice": "리워드 포인트는 출석·광고·커뮤니티 활동으로만 적립됩니다.",
    },
    "game_chips": {
        "label": "게임 칩",
        "earn": ["최초 시작 칩 500개", "매일 무료 칩 200개", "게임 승리 정산"],
        "use": [
            "아케이드 7종 게임",
            "캐릭터 아레나(장비 구매·강화·대전)",
            "명예 상점(칭호·프레임·광고 제거권)",
        ],
        "cash_value": False,
        "convertible_to_points": False,
        "convertible_to_gift_cards": False,
        "notice": (
            "게임 칩은 현금·상품권·리워드 포인트로 환전할 수 없는 앱 내 명예·오락용 재화입니다. "
            "유료로 구매할 수 없으며, 어떤 경로로도 현금화되지 않습니다."
        ),
    },
}

PLAY_NOTICE = (
    "아케이드 게임은 오락 목적의 시뮬레이션이며 실제 금융 거래·투자 수단이 아닙니다. "
    "게임 결과로 얻는 게임 칩에는 금전적 가치가 없습니다."
)

_DOCUMENTS: tuple[dict[str, Any], ...] = (
    {
        "id": "terms",
        "title": "서비스 이용약관 (요지)",
        "summary": "Insight Now의 서비스 범위, 계정, 유료 콘텐츠, 커뮤니티 이용 규칙을 정합니다.",
        "body": f"""## 제1조 (목적)
이 약관은 Insight Now(이하 "서비스")가 제공하는 금융 정보·커뮤니티·아케이드 기능의 이용 조건과
이용자·운영자의 권리와 의무를 정합니다.

## 제2조 (서비스의 내용)
1. 서비스는 국내외 시장 지표, 뉴스 요약, AI 일일 리포트, ETF·정부 통계 정보, 커뮤니티(머니톡),
   포인트 아케이드와 명예 상점을 제공합니다.
2. 정보는 자동 수집·생성되며 지연되거나 일부 누락될 수 있습니다. 서비스는 정보의 정확성·완전성을
   보증하지 않습니다.
3. 서비스는 사전 고지 후 기능을 추가·변경·중단할 수 있습니다.

## 제3조 (계정)
1. 이용자는 본인의 이메일로 계정을 만들고, 계정 정보를 스스로 관리합니다.
2. 계정을 타인에게 양도·대여할 수 없으며, 부정 사용이 확인되면 이용이 제한될 수 있습니다.
3. 만 14세 미만은 서비스를 이용할 수 없습니다.

## 제4조 (유료 콘텐츠와 결제)
1. 프리미엄 리포트·구독은 토스페이먼츠를 통해 결제됩니다.
2. 결제 취소·환불은 전자상거래법 및 결제수단의 정책을 따릅니다. 이미 열람한 디지털 콘텐츠는
   청약 철회가 제한될 수 있으며, 이 경우 결제 화면에서 사전에 고지합니다.
3. 현재 아케이드 재화(게임 칩)와 리워드 포인트는 유료로 판매하지 않습니다.

## 제5조 (커뮤니티 이용 규칙)
1. 허위·과장 수익 인증, 타인 비방, 혐오·불법 정보, 투자 권유·리딩방 유도, 개인정보 노출을 금지합니다.
2. 운영자는 위반 게시물을 사전 통지 없이 삭제하거나 이용을 제한할 수 있습니다.
3. 커뮤니티에 게시한 글의 책임은 작성자에게 있습니다.

## 제6조 (책임의 제한)
서비스는 천재지변, 통신 장애, 외부 데이터 제공처의 장애 등 운영자의 합리적 통제를 벗어난 사유로
발생한 손해에 대해 책임을 지지 않습니다. 다만 운영자의 고의·중과실이 있는 경우는 예외로 합니다.

## 제7조 (문의)
서비스 이용 문의: {CONTACT_EMAIL}
""",
    },
    {
        "id": "privacy",
        "title": "개인정보 처리방침 (요지)",
        "summary": "수집 항목, 이용 목적, 보유 기간, 처리 위탁과 이용자의 권리를 안내합니다.",
        "body": f"""## 1. 수집하는 개인정보
- 필수: 이메일, 닉네임, 비밀번호(암호화 저장), 가입일
- 자동 수집: 접속 기기 정보, 앱 버전, 서비스 이용 기록(포인트·게임·교환 내역), 광고 식별자
- 선택: 커뮤니티 게시글·댓글, 수익 인증 시 입력한 종목·수익률

## 2. 이용 목적
1. 회원 식별, 로그인 유지, 부정 이용 방지
2. 포인트·게임 칩 적립과 기프티콘 교환 처리
3. 뉴스·리포트 등 콘텐츠 제공과 개인화
4. 광고 게재(Google AdMob) 및 보상형 광고 적립 확인
5. 고객 문의 응대와 서비스 개선

## 3. 보유 및 파기
- 회원 탈퇴 시 개인정보를 지체 없이 파기합니다.
- 다만 전자상거래법 등 관계 법령에 따라 결제·거래 기록은 5년, 소비자 불만 기록은 3년간 보관합니다.
- 포인트·게임 칩 원장은 부정 이용 방지를 위해 계정 식별자와 함께 보관되며, 탈퇴 시 익명화됩니다.

## 4. 처리 위탁 및 국외 이전
| 수탁자 | 목적 | 이전 국가 |
| --- | --- | --- |
| Supabase | 데이터베이스·인증 | 미국 |
| Render | 서버 호스팅 | 미국 |
| Google AdMob | 광고 게재 | 미국 |
| 토스페이먼츠 | 결제 처리 | 대한민국 |
| Groq 등 LLM API | 뉴스·리포트 요약 생성 | 미국 |

위탁 계약 시 개인정보 보호 의무를 명시하며, 위탁 업무 외 목적으로 이용하지 않습니다.

## 5. 이용자의 권리
이용자는 언제든지 자신의 개인정보를 조회·정정·삭제하거나 처리 정지를 요청할 수 있습니다.
앱 설정의 "로그아웃"·계정 문의를 통해 요청할 수 있으며, 요청 즉시 처리합니다.

## 6. 광고 식별자
앱은 Google AdMob 광고 게재를 위해 광고 ID를 사용할 수 있습니다. 기기 설정에서 맞춤 광고를
끌 수 있으며, 이 경우에도 비맞춤 광고는 표시됩니다.

## 7. 문의처
개인정보 보호 문의: {CONTACT_EMAIL}
""",
    },
    {
        "id": "investment_disclaimer",
        "title": "금융투자 면책 고지",
        "summary": INVESTMENT_DISCLAIMER,
        "body": f"""## 금융투자 면책 고지

**{INVESTMENT_DISCLAIMER}**

1. 본 앱이 제공하는 AI 리포트, 뉴스 요약, 시장 지표, ETF·정부 통계, 커뮤니티 게시글은
   정보 제공과 학습을 목적으로 하며, 특정 종목·상품의 매수·매도를 권유하는 투자자문이 아닙니다.
2. 본 앱과 운영자는 자본시장법상 투자자문업·투자일임업·유사투자자문업자로 등록되어 있지 않습니다.
3. 모든 투자 판단과 그 결과(원금 손실 포함)의 책임은 이용자 본인에게 있습니다.
4. 시세·지표는 외부 데이터 제공처 사정으로 지연·오류가 있을 수 있으며, AI가 생성한 문장은
   사실과 다를 수 있습니다. 중요한 판단 전에는 반드시 공시·공식 자료를 확인하세요.
5. 커뮤니티의 수익 인증 글은 작성자가 자발적으로 올린 내용으로, 운영자는 그 진위를 보증하지 않습니다.
6. 리워드 포인트·게임 칩·명예 상점 아이템은 금전적 가치가 없으며 현금으로 환전되지 않습니다.
7. 아케이드 게임은 오락용 시뮬레이션이며 실제 도박·금융 거래가 아닙니다.
""",
    },
    {
        "id": "arcade_policy",
        "title": "아케이드·재화 운영 정책",
        "summary": "게임 칩은 환전 불가 재화이며, 리워드 포인트만 출석·광고로 적립됩니다.",
        "body": f"""## 1. 재화의 종류와 경계
- **리워드 포인트**: 출석 체크(+10P), 보상형 광고 시청(+5P, 1일 5회), 커뮤니티 활동으로 적립합니다.
  기프티콘 교환에만 사용할 수 있습니다.
- **게임 칩**: 최초 500개와 매일 200개를 무료로 받아 아케이드 7종, 캐릭터 아레나,
  명예 상점에서 사용합니다.
- 두 재화는 서로 바꿀 수 없습니다. 게임 칩으로 리워드 포인트나 기프티콘을 살 수 없고,
  리워드 포인트로 게임 칩을 살 수 없습니다.

## 2. 환전 금지
게임 칩과 리워드 포인트는 **현금·상품권·상품 등 어떤 형태로도 환전할 수 없습니다.**
운영자는 재화의 현금화를 시도하는 계정의 이용을 제한할 수 있습니다.

## 3. 캐릭터 아레나(5단계)
- 아레나 캐릭터·장비 구매·강화·대전은 **게임 칩으로만** 이용합니다.
  장비와 강화 레벨은 계정에 남으며, 칩을 리워드 포인트로 바꿀 수 없습니다.
- 아레나 대전 승리 보상은 상대가 강할수록 커지지만, 기대 환수율은 94%를 넘지 않습니다.
  (상대가 아주 약하면 승리 배율이 1.00배보다 작아질 수 있습니다.)
- 아레나 대전은 **하루 10회**까지 무료로 도전할 수 있습니다(KST 자정 초기화).
  횟수를 모두 쓰면 **보상형 광고 1편당 도전권 +5회**를 받을 수 있고,
  광고 충전은 하루 5회(최대 +25회)까지입니다.
- 다른 이용자의 캐릭터와는 저장된 장착 상태 스냅샷으로 비동기 대전하며,
  상대의 개인정보(이메일 등)는 전혀 공개하지 않습니다.

## 4. 유료 판매 금지(현재)
아케이드 재화는 유료로 판매하지 않습니다. 향후 유료 재화를 도입할 경우 사전에
게임산업법상 등급분류와 확률형 아이템 정보 공개를 이행하고, 이 화면에서 다시 고지합니다.

## 5. 확률과 배당의 공개
게임 7종(777 슬롯·드랍볼·러너·블랙잭·하이로우 세븐·홀짝 주사위·주사위 대전)의
배당표·확률·환수율은
"확률·환수율 공시" 화면과 `/api/chat/community/game/rules`에서 상시 확인할 수 있습니다.

## 6. 이용 한도와 무료 지급
- 1회 베팅은 보유 칩 전액까지 가능하며(올인), 보유 칩을 넘는 베팅은 거절합니다.
- 매일(KST 자정 기준) 무료 칩 200개를 1회 받을 수 있습니다.
- 아레나 대전은 하루 10회 무료이며, 보상형 광고로 하루 5회까지 도전권을 충전할 수 있습니다.
- 비정상적인 반복 요청·결과 조작 시도가 확인되면 게임 이용이 제한될 수 있습니다.

## 7. 기프티콘 교환
- 기프티콘은 리워드 포인트로만 신청할 수 있으며, 관리자 확인 후 발송됩니다.
- 신청 후 발송 전에는 취소와 포인트 환불이 가능합니다. 발송 완료 후에는 취소할 수 없습니다.
- 교환 상품의 유효기간·사용처는 발행처 정책을 따릅니다.

## 8. 청소년 보호
만 14세 미만은 가입할 수 없습니다. 아케이드와 기프티콘 교환은 만 14세 이상 이용자만 사용할 수 있습니다.

## 9. 문의
재화·게임 관련 문의: {CONTACT_EMAIL}
""",
    },
)

_DOCUMENTS_BY_ID = {doc["id"]: doc for doc in _DOCUMENTS}


def notice_count() -> int:
    return len(_DOCUMENTS)


def documents() -> list[dict[str, Any]]:
    """앱이 그대로 렌더링할 수 있는 고지 문서 목록(마크다운 본문 포함)."""
    return [
        {
            **doc,
            "version": LEGAL_VERSION,
            "effective_date": EFFECTIVE_DATE,
            "format": "markdown",
        }
        for doc in _DOCUMENTS
    ]


def document(doc_id: str) -> dict[str, Any] | None:
    doc = _DOCUMENTS_BY_ID.get(str(doc_id or "").strip())
    if doc is None:
        return None
    return {
        **doc,
        "version": LEGAL_VERSION,
        "effective_date": EFFECTIVE_DATE,
        "format": "markdown",
    }


def notices() -> dict[str, Any]:
    return {
        "status": "success",
        "version": LEGAL_VERSION,
        "effective_date": EFFECTIVE_DATE,
        "version_label": f"약관 {LEGAL_VERSION} 시행 · {EFFECTIVE_DATE}",
        "investment_disclaimer": INVESTMENT_DISCLAIMER,
        "contact": CONTACT_EMAIL,
        "documents": documents(),
        "currency_policy": CURRENCY_POLICY,
        "endpoints": {
            "notices": NOTICES_ENDPOINT,
            "probability": PROBABILITY_ENDPOINT,
            "game_rules": RULES_ENDPOINT,
        },
    }


def _percent(value: Any) -> float | None:
    try:
        return round(float(value) * 100, 1)
    except (TypeError, ValueError):
        return None


def probability_disclosure() -> dict[str, Any]:
    """게임 7종의 배당·확률·환수율 공시.

    수치는 `arcade_engine.GAME_RULES`(실제 정산에 쓰는 표)에서 그대로 가져옵니다.
    별도 표를 복사해 두었다가 실제 로직과 어긋나는 일이 없도록 하기 위함입니다.
    """
    games: list[dict[str, Any]] = []
    for game_id, rule in arcade_engine.GAME_RULES.items():
        rtp = rule.get("rtp")
        entry: dict[str, Any] = {
            "id": game_id,
            "name": rule.get("name"),
            "rtp": rtp,
            "rtp_percent": _percent(rtp),
            "rtp_label": (
                f"환수율 {round(float(rtp) * 100, 1)}%" if rtp is not None else "환수율 정보 없음"
            ),
            "wager": {
                "max": rule.get("max_wager"),
                "min": rule.get("min_wager"),
                "daily_cap": rule.get("daily_wager_cap"),
                "max_by_balance": rule.get("max_wager_by_balance"),
                "all_in": rule.get("all_in"),
            },
            "notice": rule.get("notice"),
            "probabilities": rule.get("probabilities", {}),
            "rules": {
                key: rule[key]
                for key in (
                    "paytable",
                    "buckets",
                    "rows",
                    "bust_rate",
                    "multipliers",
                    "dealer_stands_on",
                    "blackjack_payout",
                    "double_down",
                    "base_rtp",
                    "seven_payout",
                    "seven_rtp",
                    "tie_push",
                    "streak_bonus",
                    "session_seconds",
                    "paytable_by_base",
                    "payout",
                    "modes",
                    "win_payout",
                    "draw_payout",
                )
                if key in rule
            },
        }
        games.append(entry)

    return {
        "status": "success",
        "version": LEGAL_VERSION,
        "effective_date": EFFECTIVE_DATE,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "source": RULES_ENDPOINT,
        "currency": "game_chips",
        "cash_value": False,
        "play_notice": PLAY_NOTICE,
        "rtp_note": (
            "환수율(RTP)은 100게임당 평균적으로 돌려받는 게임 칩의 비율입니다. "
            "1회 결과는 확률에 따라 크게 달라질 수 있습니다."
        ),
        "games": games,
    }


def summary() -> dict[str, Any]:
    """상태 확인용 요약(본문 제외)."""
    return {
        "version": LEGAL_VERSION,
        "effective_date": EFFECTIVE_DATE,
        "documents": [doc["id"] for doc in _DOCUMENTS],
        "investment_disclaimer": INVESTMENT_DISCLAIMER,
        "game_disclosure_count": len(arcade_engine.GAME_RULES),
        "currency": "game_chips",
        "cash_value": False,
    }
