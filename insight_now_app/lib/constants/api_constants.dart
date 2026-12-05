class ApiConstants {
  static const String baseUrl = 'https://insight-now-app.onrender.com';
  static const String wsUrl = 'wss://insight-now-app.onrender.com';

  // --- 🆕 신규 탭용 API ---
  static const String newsEndpoint = '$baseUrl/api/news/';
  static const String etfEndpoint = '$baseUrl/api/etf/list'; // etf/list로 수정
    static const String marketIndicesEndpoint =
      '$baseUrl/api/market/indices'; // 추가된 항목
  static const String marketCryptoEndpoint = '$baseUrl/api/market/crypto';

  static const String govStatsEndpoint = '$baseUrl/api/gov-stats';

  // --- 인증 API ---
  static const String loginEndpoint = '$baseUrl/api/auth/login';
  static const String registerEndpoint = '$baseUrl/api/auth/register';

  // --- 뉴스 관련 ---
  static const String newsLatestEndpoint = '$baseUrl/api/news/latest';
  static const String newsDetailEndpoint = '$baseUrl/api/news/';

  // --- 분석 글 API ---
  static const String postsEndpoint = '$baseUrl/api/posts/'; // 전체 게시글 API
  static const String reportsFeedEndpoint =
      '$baseUrl/api/posts/feed/latest'; // 홈 전용 레포트 피드

  static const String postsDetailEndpoint = '$baseUrl/api/posts/';
  static const String postsUnlockEndpoint = '$baseUrl/api/posts/'; // + {id}/unlock
  static const String createPostEndpoint = '$baseUrl/api/posts/admin/create';

  // --- 결제 API ---
  static const String confirmPaymentEndpoint = '$baseUrl/api/payments/confirm';
  static const String getPaymentHistoryEndpoint =
      '$baseUrl/api/payments/my'; // /api 추가
  static const String entitlementsEndpoint = '$baseUrl/api/payments/entitlements';
  static const String paymentConfigEndpoint = '$baseUrl/api/payments/config';

  // --- 법적 고지·확률 공시 (4단계) ---
  static const String legalNoticesEndpoint =
      '$baseUrl/api/chat/community/legal/notices';
  static const String probabilityEndpoint =
      '$baseUrl/api/chat/community/legal/probability';
  static const String gameRulesEndpoint =
      '$baseUrl/api/chat/community/game/rules';

  // --- 관리자 API ---
  static const String adminStatsEndpoint =
      '$baseUrl/api/admin/stats'; // /api 추가
  static const String adminPostsDetailEndpoint =
      '$baseUrl/api/admin/posts-detail';

  // --- WebSocket ---
  static const String chatSocket =
      '$wsUrl/api/ws/chat'; // /api 추가 (라우터 설정 확인 필요)
}
