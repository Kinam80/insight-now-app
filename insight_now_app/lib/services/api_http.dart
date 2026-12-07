import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'server_failover.dart';

/// 앱의 모든 API 요청이 거쳐 가는 얇은 HTTP 래퍼.
///
/// `package:http`의 `http.get/post/...`와 쓰임이 같습니다. 다른 점은 두 가지입니다.
/// 1. 요청 주소의 호스트가 서버 후보(사무실/Render)라면 [ServerFailover]가 고른
///    지금 서버의 주소로 바꿔 보냅니다.
/// 2. 연결 오류·타임아웃·5xx가 나면 [ServerFailover]에 알려 서버를 다시 판단하고,
///    서버가 실제로 바뀌었을 때는 GET 요청만 새 주소로 한 번 더 보냅니다.
///
/// POST(게임 베팅·결제·열람)는 절대 자동 재시도하지 않습니다. 같은 요청이 두 번
/// 도착하면 칩이나 포인트가 두 번 빠질 수 있기 때문입니다.
class ApiHttp {
  ApiHttp({
    ServerFailover? failover,
    http.Client Function()? clientFactory,
  })  : failover = failover ?? ServerFailover.instance,
        _clientFactory = clientFactory ?? http.Client.new;

  /// 앱 전역 인스턴스. 테스트에서는 새 인스턴스로 바꿔 끼웁니다.
  static ApiHttp instance = ApiHttp();

  /// 이 래퍼가 따르는 서버 전환 관리자(기본값은 앱 전역 인스턴스).
  final ServerFailover failover;
  final http.Client Function() _clientFactory;

  static Future<http.Response> get(
    Object url, {
    Map<String, String>? headers,
  }) =>
      instance.send('GET', url, headers: headers);

  static Future<http.Response> post(
    Object url, {
    Map<String, String>? headers,
    Object? body,
    Encoding? encoding,
  }) =>
      instance.send('POST', url, headers: headers, body: body, encoding: encoding);

  static Future<http.Response> put(
    Object url, {
    Map<String, String>? headers,
    Object? body,
    Encoding? encoding,
  }) =>
      instance.send('PUT', url, headers: headers, body: body, encoding: encoding);

  static Future<http.Response> patch(
    Object url, {
    Map<String, String>? headers,
    Object? body,
    Encoding? encoding,
  }) =>
      instance.send('PATCH', url, headers: headers, body: body, encoding: encoding);

  static Future<http.Response> delete(
    Object url, {
    Map<String, String>? headers,
    Object? body,
    Encoding? encoding,
  }) =>
      instance.send('DELETE',
          url, headers: headers, body: body, encoding: encoding);

  /// [url]은 `String` 또는 `Uri`입니다. `package:http` 호출부를 그대로 옮겨 쓸 수
  /// 있도록 두 형태를 모두 받습니다.
  Future<http.Response> send(
    String method,
    Object url, {
    Map<String, String>? headers,
    Object? body,
    Encoding? encoding,
  }) async {
    final original = url is Uri ? url : Uri.parse(url.toString());
    final target = _withActiveBase(original);

    try {
      final response = await _perform(
        method,
        target,
        headers: headers,
        body: body,
        encoding: encoding,
      );
      await _noteStatus(response.statusCode);
      return response;
    } catch (error) {
      final switched = await failover.noteFailure(
        reason: _errorLabel(error, method),
      );
      if (!switched || !_isRetryable(method)) rethrow;

      // 서버가 실제로 바뀌었을 때만, 본문이 없는 GET/HEAD를 한 번 더 보냅니다.
      final retryTarget = _withActiveBase(original);
      if (retryTarget == target) rethrow;
      return _perform(
        method,
        retryTarget,
        headers: headers,
        body: body,
        encoding: encoding,
      );
    }
  }

  Future<http.Response> _perform(
    String method,
    Uri uri, {
    Map<String, String>? headers,
    Object? body,
    Encoding? encoding,
  }) async {
    final client = _clientFactory();
    try {
      switch (method) {
        case 'GET':
          return await client.get(uri, headers: headers);
        case 'HEAD':
          return await client.head(uri, headers: headers);
        case 'POST':
          return await client.post(uri,
              headers: headers, body: body, encoding: encoding);
        case 'PUT':
          return await client.put(uri,
              headers: headers, body: body, encoding: encoding);
        case 'PATCH':
          return await client.patch(uri,
              headers: headers, body: body, encoding: encoding);
        case 'DELETE':
          return await client.delete(uri,
              headers: headers, body: body, encoding: encoding);
        default:
          throw ArgumentError.value(method, 'method', '지원하지 않는 메서드');
      }
    } finally {
      client.close();
    }
  }

  /// 서버가 "이 앱의 API를 제공하지 않는다"고 확인된 경우에만 실패로 알립니다.
  ///
  /// 5xx·530은 서버 장애 신호이므로 바로 확인하지만, 404는 게시글·ETF가 없는
  /// 정상 응답일 수 있어 서버를 바꾸는 근거로 쓰지 않습니다. (1순위가 이 앱의
  /// 라우터를 갖고 있지 않은지는 `ServerFailover`의 프로브가 판단합니다.)
  Future<void> _noteStatus(int statusCode) async {
    if (statusCode >= 500) {
      await failover.noteFailure(
        reason: 'HTTP $statusCode',
        statusCode: statusCode,
      );
    }
  }

  /// 후보 서버 주소로 시작하는 URI만 지금 서버 주소로 바꿉니다. 그 밖의 주소
  /// (외부 API 등)는 손대지 않습니다.
  Uri _withActiveBase(Uri uri) {
    final base = failover.baseUrl;
    final baseUri = Uri.parse(base);
    final candidateHosts = <String>{
      for (final candidate in failover.candidates)
        Uri.parse(candidate.baseUrl).host,
      baseUri.host,
    };
    if (!candidateHosts.contains(uri.host)) return uri;
    if (uri.host == baseUri.host && uri.scheme == baseUri.scheme) return uri;
    return uri.replace(scheme: baseUri.scheme, host: baseUri.host, port: baseUri.hasPort ? baseUri.port : null);
  }

  static bool _isRetryable(String method) => method == 'GET' || method == 'HEAD';

  static String _errorLabel(Object error, String method) {
    final text = error.runtimeType.toString();
    if (error is TimeoutException) return '$method 타임아웃';
    if (error is http.ClientException) return '$method 연결 오류';
    return '$method $text';
  }
}

/// JSON 응답을 UTF-8로 안전하게 해석합니다(기존 화면들의 `utf8.decode(bodyBytes)`
/// 대신 쓸 수 있는 편의 함수).
Object? decodeJsonResponse(http.Response response) {
  try {
    return jsonDecode(utf8.decode(response.bodyBytes));
  } catch (_) {
    return null;
  }
}
