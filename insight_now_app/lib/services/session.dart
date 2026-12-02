/// 로그인 세션(액세스 토큰)을 화면 어디서나 쓸 수 있게 보관합니다.
///
/// 커뮤니티·게임·포인트 API는 `Authorization: Bearer <token>` 헤더로
/// 사용자를 확인합니다. 2026-12 기초 공사에서 추가되었습니다.
class Session {
  static String? token;

  static bool get hasToken => (token ?? '').isNotEmpty;

  /// API 요청용 헤더. [json]이 true면 JSON 본문 헤더를 함께 넣습니다.
  static Map<String, String> headers({bool json = false}) {
    final result = <String, String>{'Accept': 'application/json'};
    if (json) {
      result['Content-Type'] = 'application/json';
    }
    if (hasToken) {
      result['Authorization'] = 'Bearer $token';
    }
    return result;
  }

  /// WebSocket 연결용 쿼리 문자열(토큰은 헤더를 쓸 수 없습니다).
  static String get queryToken =>
      hasToken ? 'token=${Uri.encodeQueryComponent(token!)}' : '';
}
