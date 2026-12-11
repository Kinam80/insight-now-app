// 스토어 필수 고지·확률 공시·이용권한 모델.
//
// 서버(`/api/chat/community/legal/*`, `/api/payments/entitlements`)가 내려 주는 JSON과
// 1:1로 맞춰 두었습니다. 네트워크가 없을 때 화면이 비지 않도록 `fallback()`도 함께 제공합니다.

class LegalNotice {
  const LegalNotice({
    required this.id,
    required this.title,
    required this.summary,
    required this.body,
    required this.version,
    required this.effectiveDate,
  });

  final String id;
  final String title;
  final String summary;
  final String body;
  final String version;
  final String effectiveDate;

  factory LegalNotice.fromJson(Map<String, dynamic> json) {
    return LegalNotice(
      id: (json['id'] ?? '').toString(),
      title: (json['title'] ?? '').toString(),
      summary: (json['summary'] ?? '').toString(),
      body: (json['body'] ?? '').toString(),
      version: (json['version'] ?? '').toString(),
      effectiveDate: (json['effective_date'] ?? '').toString(),
    );
  }
}

class LegalNotices {
  const LegalNotices({
    required this.version,
    required this.effectiveDate,
    required this.versionLabel,
    required this.investmentDisclaimer,
    required this.documents,
    required this.currencyPolicy,
    this.fromServer = false,
  });

  final String version;
  final String effectiveDate;
  final String versionLabel;
  final String investmentDisclaimer;
  final List<LegalNotice> documents;
  final Map<String, dynamic> currencyPolicy;
  final bool fromServer;

  LegalNotice? byId(String id) {
    for (final doc in documents) {
      if (doc.id == id) return doc;
    }
    return null;
  }

  Map<String, dynamic> policyOf(String key) {
    final value = currencyPolicy[key];
    return value is Map<String, dynamic> ? value : const <String, dynamic>{};
  }

  List<String> listOf(String key, String field) {
    final raw = policyOf(key)[field];
    if (raw is List) return raw.map((item) => item.toString()).toList();
    return const [];
  }

  String textOf(String key, String field, {String fallback = ''}) {
    final raw = policyOf(key)[field];
    return raw == null ? fallback : raw.toString();
  }

  bool flagOf(String key, String field, {bool fallback = false}) {
    final raw = policyOf(key)[field];
    return raw is bool ? raw : fallback;
  }

  factory LegalNotices.fromJson(Map<String, dynamic> json) {
    final rawDocs = json['documents'];
    final docs = <LegalNotice>[];
    if (rawDocs is List) {
      for (final item in rawDocs) {
        if (item is Map<String, dynamic>) docs.add(LegalNotice.fromJson(item));
      }
    }
    final policy = json['currency_policy'];
    return LegalNotices(
      version: (json['version'] ?? '').toString(),
      effectiveDate: (json['effective_date'] ?? '').toString(),
      versionLabel: (json['version_label'] ?? '').toString(),
      investmentDisclaimer: (json['investment_disclaimer'] ?? '').toString(),
      documents: docs.isEmpty ? LegalNotices.fallback().documents : docs,
      currencyPolicy: policy is Map<String, dynamic>
          ? policy
          : LegalNotices.fallback().currencyPolicy,
      fromServer: true,
    );
  }

  /// 서버에 연결하지 못했을 때 보여 줄 최소 고지. 심사·오프라인에서도 화면이 비지 않게 합니다.
  factory LegalNotices.fallback() => _fallbackNotices;
}

const String _disclaimer =
    '본 앱의 AI 리포트·뉴스·통계는 투자 권유가 아니며 투자 책임은 본인에게 있습니다.';

const LegalNotices _fallbackNotices = LegalNotices(
  version: '2026.12.05',
  effectiveDate: '2026-12-03',
  versionLabel: '약관 2026.12.03 시행 · 2026-12-03',
  investmentDisclaimer: _disclaimer,
  fromServer: false,
  currencyPolicy: {
    'reward_points': {
      'label': '리워드 포인트',
      'earn': ['보상형 광고 시청(+5P, 1일 5회)', '커뮤니티 글·수익 인증'],
      'use': ['기프티콘 교환'],
      'cash_value': false,
      'notice': '리워드 포인트는 보상형 광고·커뮤니티 활동으로만 적립됩니다(출석 보상은 게임 칩).',
    },
    'game_chips': {
      'label': '게임 칩',
      'earn': ['최초 시작 칩 500개', '매일 무료 칩 200개', '매일 출석 체크(+10칩)', '게임 승리 정산'],
      'use': ['아케이드 7종 게임', '캐릭터 아레나(장비 구매·강화·대전)', '명예 상점(칭호·프레임·광고 제거권)'],
      'cash_value': false,
      'convertible_to_points': false,
      'convertible_to_gift_cards': false,
      'notice':
          '게임 칩은 현금·상품권·리워드 포인트로 환전할 수 없는 앱 내 명예·오락용 재화입니다. '
              '유료로 구매할 수 없으며, 어떤 경로로도 현금화되지 않습니다.',
    },
  },
  documents: [
    LegalNotice(
      id: 'terms',
      title: '서비스 이용약관 (요지)',
      summary: '서비스 범위, 계정, 유료 콘텐츠, 커뮤니티 이용 규칙을 정합니다.',
      version: '2026.12.05',
      effectiveDate: '2026-12-03',
      body: '''## 제1조 (목적)
이 약관은 Insight Now가 제공하는 금융 정보·커뮤니티·아케이드 기능의 이용 조건을 정합니다.

## 제2조 (서비스의 내용)
1. 시장 지표, 뉴스 요약, AI 일일 리포트, ETF·정부 통계, 커뮤니티, 포인트 아케이드와 명예 상점을 제공합니다.
2. 정보는 자동 수집·생성되며 지연되거나 누락될 수 있습니다. 정확성·완전성을 보증하지 않습니다.

## 제3조 (계정)
1. 계정은 본인 이메일로 만들고 스스로 관리합니다.
2. 타인에게 양도·대여할 수 없으며, 부정 사용 시 이용이 제한될 수 있습니다.
3. 만 14세 미만은 이용할 수 없습니다.

## 제4조 (유료 콘텐츠와 결제)
1. 프리미엄 리포트·구독은 토스페이먼츠로 결제됩니다.
2. 환불은 전자상거래법과 결제수단 정책을 따르며, 이미 열람한 디지털 콘텐츠는 청약 철회가 제한될 수 있습니다.
3. 아케이드 재화(게임 칩)와 리워드 포인트는 유료로 판매하지 않습니다.

## 제5조 (커뮤니티 이용 규칙)
허위·과장 수익 인증, 비방, 혐오·불법 정보, 투자 권유·리딩방 유도, 개인정보 노출을 금지합니다.

## 제6조 (책임의 제한)
운영자의 합리적 통제를 벗어난 사유로 발생한 손해에 대해 책임을 지지 않습니다.''',
    ),
    LegalNotice(
      id: 'privacy',
      title: '개인정보 처리방침 (요지)',
      summary: '수집 항목, 이용 목적, 보유 기간, 처리 위탁과 이용자의 권리를 안내합니다.',
      version: '2026.12.05',
      effectiveDate: '2026-12-03',
      body: '''## 1. 수집하는 개인정보
- 필수: 이메일, 닉네임, 비밀번호(암호화 저장)
- 자동 수집: 기기 정보, 앱 버전, 이용 기록(포인트·게임·교환 내역), 광고 식별자
- 선택: 커뮤니티 게시글·댓글, 수익 인증 정보

## 2. 이용 목적
회원 식별·로그인, 포인트·게임 칩 적립과 기프티콘 교환, 콘텐츠 제공, 광고 게재, 고객 문의 응대.

## 3. 보유 및 파기
탈퇴 시 지체 없이 파기합니다. 다만 결제·거래 기록은 전자상거래법에 따라 5년간 보관합니다.

## 4. 처리 위탁
Supabase(데이터베이스·인증), Render(호스팅), Google AdMob(광고), 토스페이먼츠(결제),
Groq 등 LLM API(뉴스·리포트 요약)에 처리를 위탁합니다.

## 5. 이용자의 권리
본인 정보의 조회·정정·삭제·처리 정지를 언제든 요청할 수 있습니다.''',
    ),
    LegalNotice(
      id: 'investment_disclaimer',
      title: '금융투자 면책 고지',
      summary: _disclaimer,
      version: '2026.12.05',
      effectiveDate: '2026-12-03',
      body: '''## 금융투자 면책 고지

**$_disclaimer**

1. AI 리포트·뉴스·시장 지표·커뮤니티 글은 정보 제공과 학습 목적이며 투자자문이 아닙니다.
2. 운영자는 자본시장법상 투자자문업·유사투자자문업자로 등록되어 있지 않습니다.
3. 모든 투자 판단과 결과의 책임은 이용자 본인에게 있습니다.
4. 시세·지표는 지연될 수 있고 AI 생성 문장은 사실과 다를 수 있습니다.
5. 커뮤니티 수익 인증의 진위는 보증하지 않습니다.
6. 리워드 포인트·게임 칩에는 금전적 가치가 없습니다.''',
    ),
    LegalNotice(
      id: 'arcade_policy',
      title: '아케이드·재화 운영 정책',
      summary: '게임 칩은 환전 불가 재화이며, 리워드 포인트는 광고·커뮤니티 활동으로 적립됩니다.',
      version: '2026.12.05',
      effectiveDate: '2026-12-03',
      body: '''## 1. 재화의 종류
- **리워드 포인트**: 보상형 광고와 커뮤니티 활동으로 적립하며 기프티콘 교환에만 사용합니다.
- **게임 칩**: 최초 500개와 매일 200개, 출석 체크 10칩을 무료로 받아 아케이드와 명예 상점에서 사용합니다.
- 두 재화는 서로 바꿀 수 없습니다.

## 2. 환전 금지
게임 칩과 리워드 포인트는 **현금·상품권 등 어떤 형태로도 환전할 수 없습니다.**

## 3. 유료 판매 금지(현재)
아케이드 재화는 유료로 판매하지 않습니다. 유료 재화를 도입하면 사전에 등급분류와 확률 공개를 이행합니다.

## 4. 확률과 배당의 공개
게임 7종과 캐릭터 아레나의 배당표·확률·환수율은 "확률·환수율 공시" 화면에서 상시 확인할 수 있습니다.
아레나 장비·강화·대전도 게임 칩으로만 이용하며, 칩은 환전되지 않습니다.

## 5. 기프티콘 교환
리워드 포인트로만 신청할 수 있고, 발송 전에는 취소·환불이 가능합니다.

## 6. 청소년 보호
만 14세 미만은 가입할 수 없습니다.''',
    ),
  ],
);

class ProbabilityGame {
  const ProbabilityGame({
    required this.id,
    required this.name,
    required this.rtpPercent,
    required this.rtpLabel,
    required this.notice,
    required this.probabilities,
    required this.rules,
    this.maxWager,
    this.minWager,
    this.allIn = false,
    this.maxByBalance = false,
  });

  final String id;
  final String name;
  final double? rtpPercent;
  final String rtpLabel;
  final String notice;
  final Map<String, dynamic> probabilities;
  final Map<String, dynamic> rules;
  final num? maxWager;
  final num? minWager;

  /// 보유 칩 전액(올인)까지 걸 수 있는 게임인지.
  final bool allIn;

  /// 1회 상한이 '보유 칩 전액'인지(기술 상한은 maxWager).
  final bool maxByBalance;

  factory ProbabilityGame.fromJson(Map<String, dynamic> json) {
    final wager = json['wager'];
    final rules = json['rules'];
    final probs = json['probabilities'];
    double? rtpPercent;
    final rawPercent = json['rtp_percent'];
    if (rawPercent is num) {
      rtpPercent = rawPercent.toDouble();
    } else if (json['rtp'] is num) {
      rtpPercent = (json['rtp'] as num).toDouble() * 100;
    }
    return ProbabilityGame(
      id: (json['id'] ?? '').toString(),
      name: (json['name'] ?? '').toString(),
      rtpPercent: rtpPercent,
      rtpLabel: (json['rtp_label'] ?? '').toString(),
      notice: (json['notice'] ?? '').toString(),
      probabilities: probs is Map<String, dynamic> ? probs : const {},
      rules: rules is Map<String, dynamic> ? rules : const {},
      maxWager: wager is Map ? wager['max'] as num? : null,
      minWager: wager is Map ? wager['min'] as num? : null,
      allIn: wager is Map && wager['all_in'] == true,
      maxByBalance: wager is Map && wager['max_by_balance'] == true,
    );
  }
}

class ProbabilityDisclosure {
  const ProbabilityDisclosure({
    required this.version,
    required this.playNotice,
    required this.rtpNote,
    required this.games,
    this.fromServer = false,
  });

  final String version;
  final String playNotice;
  final String rtpNote;
  final List<ProbabilityGame> games;
  final bool fromServer;

  factory ProbabilityDisclosure.fromJson(Map<String, dynamic> json) {
    final rawGames = json['games'];
    final games = <ProbabilityGame>[];
    if (rawGames is List) {
      for (final item in rawGames) {
        if (item is Map<String, dynamic>) games.add(ProbabilityGame.fromJson(item));
      }
    }
    return ProbabilityDisclosure(
      version: (json['version'] ?? '').toString(),
      playNotice: (json['play_notice'] ?? '').toString(),
      rtpNote: (json['rtp_note'] ?? '').toString(),
      games: games.isEmpty ? ProbabilityDisclosure.fallback().games : games,
      fromServer: games.isNotEmpty,
    );
  }

  factory ProbabilityDisclosure.fallback() => _fallbackDisclosure;
}

const String _playNotice =
    '아케이드 게임은 오락 목적의 시뮬레이션이며 실제 금융 거래·투자 수단이 아닙니다. '
    '게임 결과로 얻는 게임 칩에는 금전적 가치가 없습니다.';

const String _rtpNote =
    '환수율(RTP)은 100게임당 평균적으로 돌려받는 게임 칩의 비율입니다. 1회 결과는 확률에 따라 크게 달라질 수 있습니다.';

final ProbabilityDisclosure _fallbackDisclosure = ProbabilityDisclosure(
  version: '2026.12.05',
  playNotice: _playNotice,
  rtpNote: _rtpNote,
  games: const [
    ProbabilityGame(
      id: 'slot777',
      name: '9칸 일확천금 777',
      rtpPercent: 96.0,
      rtpLabel: '환수율 96.0%',
      notice: '당첨 보드 15% · 배당 2·4·6·8·12배(심볼별)',
      probabilities: {'당첨 보드': 15, '꽝 보드': 85},
      rules: {},
      maxWager: 1000000,
      allIn: true,
      maxByBalance: true,
    ),
    ProbabilityGame(
      id: 'dropball',
      name: '드랍볼 곱하기 파이낸스',
      rtpPercent: 95.3,
      rtpLabel: '환수율 95.3%',
      notice: '핀 7단 좌/우 50% · 8칸 배율 12·4·1·0·0·1·4·12배',
      probabilities: {},
      rules: {},
      maxWager: 1000000,
      allIn: true,
      maxByBalance: true,
    ),
    ProbabilityGame(
      id: 'runner',
      name: '동물 상자 러닝 배틀',
      rtpPercent: 97.5,
      rtpLabel: '환수율 97.5%',
      notice: '상자마다 폭탄 30% · 도전/멈춤 선택 · 5개 통과 시 자동 정산',
      probabilities: {'폭탄': 30, '안전': 70},
      rules: {},
      maxWager: 1000000,
      allIn: true,
      maxByBalance: true,
    ),
    ProbabilityGame(
      id: 'blackjack',
      name: '클래식 블랙잭 21',
      rtpPercent: 99.4,
      rtpLabel: '환수율 99.4%',
      notice: '52장 덱 · 딜러 17에서 멈춤 · 블랙잭 3:2 · 더블 다운',
      probabilities: {'내추럴 블랙잭': 4.83},
      rules: {},
      maxWager: 1000000,
      allIn: true,
      maxByBalance: true,
    ),
    ProbabilityGame(
      id: 'highlow',
      name: '하이로우 세븐',
      rtpPercent: 92.3,
      rtpLabel: '환수율 92.3%',
      notice: '기준 카드에 따라 배당 자동 변경 · 같은 숫자는 50% 환급 · 7 적중 10배',
      probabilities: {'같은 숫자': 5.88},
      rules: {},
      maxWager: 1000000,
      allIn: true,
      maxByBalance: true,
    ),
    ProbabilityGame(
      id: 'oddeven',
      name: '홀짝 주사위',
      rtpPercent: 94.0,
      rtpLabel: '환수율 94.0%',
      notice: '1d6 또는 1~100 · 홀/짝 50% · 적중 1.88배',
      probabilities: {'홀': 50, '짝': 50},
      rules: {},
      maxWager: 1000000,
      allIn: true,
      maxByBalance: true,
    ),
    ProbabilityGame(
      id: 'diceduel',
      name: '주사위 대전',
      rtpPercent: 94.7,
      rtpLabel: '환수율 94.7%',
      notice: '내 2d6 vs 딜러 2d6 · 승리 1.88배 · 무승부 원금 환급',
      probabilities: {'승리': 44.37, '무승부': 11.27, '패배': 44.37},
      rules: {},
      maxWager: 1000000,
      allIn: true,
      maxByBalance: true,
    ),
  ],
);

class UserEntitlements {
  const UserEntitlements({
    required this.isPremium,
    required this.adFreeActive,
    required this.honorAdFreeActive,
    required this.adsRequired,
    required this.paymentMode,
    this.adFreeUntil,
    this.premiumPlan,
    this.premiumSource,
    this.premiumExpiresAt,
    this.paymentLabel = '',
    this.legalVersion = '',
    this.investmentDisclaimer = '',
  });

  final bool isPremium;
  final bool adFreeActive;
  final bool honorAdFreeActive;
  final bool adsRequired;
  final String paymentMode;
  final String? adFreeUntil;
  final String? premiumPlan;
  final String? premiumSource;
  final String? premiumExpiresAt;
  final String paymentLabel;
  final String legalVersion;
  final String investmentDisclaimer;

  bool get isTestPayment => paymentMode != 'live';

  factory UserEntitlements.fromJson(Map<String, dynamic> json) {
    final premium = json['premium'];
    final adFree = json['ad_free'];
    final payment = json['payment'];
    final legal = json['legal'];
    final features = json['features'];
    return UserEntitlements(
      isPremium: json['is_premium'] == true,
      adFreeActive: adFree is Map ? adFree['active'] == true : false,
      honorAdFreeActive: json['honor_ad_free_active'] == true,
      adsRequired: features is Map ? features['ads_required'] == true : true,
      paymentMode: (json['payment_mode'] ?? 'test').toString(),
      adFreeUntil: json['ad_free_until']?.toString(),
      premiumPlan: premium is Map ? premium['plan']?.toString() : null,
      premiumSource: premium is Map ? premium['source']?.toString() : null,
      premiumExpiresAt: premium is Map ? premium['expires_at']?.toString() : null,
      paymentLabel: payment is Map ? (payment['label'] ?? '').toString() : '',
      legalVersion: legal is Map ? (legal['version'] ?? '').toString() : '',
      investmentDisclaimer: legal is Map
          ? (legal['investment_disclaimer'] ?? '').toString()
          : '',
    );
  }

  String get premiumSourceLabel {
    switch (premiumSource) {
      case 'subscription':
        return '구독 이용 중';
      case 'role':
        return '프리미엄 계정';
      default:
        return '무료 이용자';
    }
  }
}
