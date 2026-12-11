import '../services/server_failover.dart';

/// 앱이 쓰는 API 주소들.
///
/// 주소는 더 이상 상수 문자열이 아니라 **지금 살아 있는 서버**를 가리킵니다.
/// 1순위(사무실 PC `https://api.hancum.com`)가 이 앱의 API를 실제로 제공하면
/// 그 주소를, 아니면 2순위(Render)를 씁니다. 판단과 전환은
/// `ServerFailover`가 맡으므로 화면 코드는 이 값을 그대로 쓰면 됩니다.
///
/// `--dart-define=API_BASE_URL=https://...`로 주소를 직접 지정하면 자동 전환
/// 없이 그 주소만 씁니다.
class ApiConstants {
  static String get baseUrl => ServerFailover.instance.baseUrl;
  static String get wsUrl => ServerFailover.instance.wsUrl;

  // --- 🆕 신규 탭용 API ---
  static String get newsEndpoint => '$baseUrl/api/news/';
  static String get etfEndpoint => '$baseUrl/api/etf/list';
  static String get marketIndicesEndpoint => '$baseUrl/api/market/indices';
  static String get marketCryptoEndpoint => '$baseUrl/api/market/crypto';

  static String get govStatsEndpoint => '$baseUrl/api/gov-stats';

  // --- 인증 API ---
  static String get loginEndpoint => '$baseUrl/api/auth/login';
  static String get registerEndpoint => '$baseUrl/api/auth/register';

  // --- 뉴스 관련 ---
  static String get newsLatestEndpoint => '$baseUrl/api/news/latest';
  static String get newsDetailEndpoint => '$baseUrl/api/news/';

  // --- 분석 글 API ---
  static String get postsEndpoint => '$baseUrl/api/posts/'; // 전체 게시글 API
  static String get reportsFeedEndpoint =>
      '$baseUrl/api/posts/feed/latest'; // 홈 전용 레포트 피드

  static String get postsDetailEndpoint => '$baseUrl/api/posts/';
  static String get postsUnlockEndpoint => '$baseUrl/api/posts/'; // + {id}/unlock
  static String get createPostEndpoint => '$baseUrl/api/posts/admin/create';

  // --- 커뮤니티 포인트(출석·광고·내 프로필) ---
  static String get communityMeEndpoint => '$baseUrl/api/chat/community/me';
  static String get communityCheckinEndpoint =>
      '$baseUrl/api/chat/community/checkin';

  // --- 결제 API ---
  static String get confirmPaymentEndpoint => '$baseUrl/api/payments/confirm';
  // 포인트 월 패스(포인트 차감 · 현금 결제 아님)
  static String get pointPassEndpoint => '$baseUrl/api/payments/point-pass';
  static String get getPaymentHistoryEndpoint =>
      '$baseUrl/api/payments/my'; // /api 추가
  static String get entitlementsEndpoint => '$baseUrl/api/payments/entitlements';
  static String get paymentConfigEndpoint => '$baseUrl/api/payments/config';

  // --- 법적 고지·확률 공시 (4단계) ---
  static String get legalNoticesEndpoint =>
      '$baseUrl/api/chat/community/legal/notices';
  static String get probabilityEndpoint =>
      '$baseUrl/api/chat/community/legal/probability';
  static String get gameRulesEndpoint => '$baseUrl/api/chat/community/game/rules';

  // --- 관리자 API ---
  static String get adminStatsEndpoint => '$baseUrl/api/admin/stats';
  static String get adminPostsDetailEndpoint => '$baseUrl/api/admin/posts-detail';

  // --- WebSocket ---
  static String get chatSocket => '$wsUrl/api/ws/chat';
}
