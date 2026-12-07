import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:insight_now_app/constants/api_constants.dart';
import 'package:insight_now_app/services/api_http.dart';
import 'package:insight_now_app/services/server_failover.dart';

/// 1순위(사무실 PC)와 2순위(Render)를 흉내 내는 가짜 서버.
///
/// `mode`를 바꾸면 1순위 상태가 바뀌므로, "1순위가 죽었다 살아났다"는 상황을
/// 같은 테스트 안에서 재현할 수 있습니다.
class _FakeServers {
  _FakeServers({this.office = 'healthy'});

  /// healthy | wrong_app | down530 | missing404 | timeout
  String office;

  /// 2순위(Render)는 지금까지 늘 정상이라고 가정합니다.
  static const String render = 'healthy';

  final List<String> requests = <String>[];

  http.Client client() {
    return MockClient((http.Request request) async {
      requests.add('${request.method} ${request.url}');
      final isOffice = request.url.host == 'api.hancum.com';
      final state = isOffice ? office : render;
      switch (state) {
        case 'down530':
          return http.Response('upstream error', 530);
        case 'missing404':
          return http.Response('{"detail":"Not Found"}', 404);
        case 'timeout':
          await Future<void>.delayed(const Duration(milliseconds: 500));
          return http.Response('{"status":"ok"}', 200);
        case 'wrong_app':
          // 사무실 서버(office-server-v2)가 /health에 200을 주는 실제 상황.
          if (request.url.path == '/health') {
            return http.Response(
              jsonEncode(<String, dynamic>{
                'status': 'ok',
                'app': 'office-server-v2',
                'tunnel_status': 'up',
              }),
              200,
              headers: const {'content-type': 'application/json'},
            );
          }
          return http.Response('{"detail":"Not Found"}', 404);
        default:
          // 이 앱의 API를 제공하는 서버.
          if (request.url.path == '/health') {
            return http.Response(
              jsonEncode(<String, dynamic>{
                'status': 'ok',
                'service': 'insight-now-api',
                'timestamp': '2026-12-07T00:00:00+00:00',
              }),
              200,
              headers: const {'content-type': 'application/json'},
            );
          }
          if (request.url.path == '/api/chat/community/phase5/health') {
            return http.Response(
              jsonEncode(<String, dynamic>{'status': 'success', 'phase': 5}),
              200,
              headers: const {'content-type': 'application/json'},
            );
          }
          return http.Response('{"ok":true}', 200,
              headers: const {'content-type': 'application/json'});
      }
    });
  }
}

ServerFailover _failover(_FakeServers servers, {String override = ''}) {
  return ServerFailover(
    clientFactory: servers.client,
    probeTimeout: const Duration(milliseconds: 80),
    recheckInterval: const Duration(minutes: 5),
    overrideBaseUrl: override,
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('ServerFailover 시작 판단', () {
    test('1순위가 이 앱의 /health를 주면 사무실 서버를 쓴다', () async {
      final servers = _FakeServers();
      final failover = _failover(servers);
      addTearDown(failover.dispose);

      await failover.start();

      expect(failover.baseUrl, ServerFailover.officeServer.baseUrl);
      expect(failover.isUsingPrimary, isTrue);
      expect(failover.activeServer.id, 'office');
    });

    test('1순위가 다른 앱(office-server-v2)이면 /health 200이어도 Render로 간다', () async {
      final servers = _FakeServers(office: 'wrong_app');
      final failover = _failover(servers);
      addTearDown(failover.dispose);

      await failover.start();

      expect(failover.baseUrl, ServerFailover.renderServer.baseUrl);
      expect(failover.isUsingPrimary, isFalse);
      // /health 200에 속지 않고 5단계 헬스까지 확인했는지.
      expect(
        servers.requests,
        contains('GET https://api.hancum.com/api/chat/community/phase5/health'),
      );
    });

    test('1순위가 530이면 Render로 간다', () async {
      final servers = _FakeServers(office: 'down530');
      final failover = _failover(servers);
      addTearDown(failover.dispose);

      await failover.start();

      expect(failover.baseUrl, ServerFailover.renderServer.baseUrl);
    });

    test('1순위가 404면 Render로 간다', () async {
      final servers = _FakeServers(office: 'missing404');
      final failover = _failover(servers);
      addTearDown(failover.dispose);

      await failover.start();

      expect(failover.baseUrl, ServerFailover.renderServer.baseUrl);
    });

    test('1순위가 응답하지 않으면(타임아웃) Render로 간다', () async {
      final servers = _FakeServers(office: 'timeout');
      final failover = _failover(servers);
      addTearDown(failover.dispose);

      final stopwatch = Stopwatch()..start();
      await failover.start();
      stopwatch.stop();

      expect(failover.baseUrl, ServerFailover.renderServer.baseUrl);
      expect(failover.lastPrimaryProbe?.healthy, isFalse);
      // 1순위가 죽었을 때 앱 시작이 오래 멈추지 않아야 한다.
      expect(stopwatch.elapsed, lessThan(const Duration(seconds: 1)));
    });

    test('2순위를 쓰다가 1순위가 복구되면 다시 1순위로 돌아온다', () async {
      final servers = _FakeServers(office: 'wrong_app');
      final failover = _failover(servers);
      addTearDown(failover.dispose);

      await failover.start();
      expect(failover.baseUrl, ServerFailover.renderServer.baseUrl);

      // 사무실 서버에 insight-now-app이 올라간 상황.
      servers.office = 'healthy';
      final recovered = await failover.checkPrimaryNow();

      expect(recovered, isTrue);
      expect(failover.baseUrl, ServerFailover.officeServer.baseUrl);
      expect(failover.isUsingPrimary, isTrue);
    });

    test('--dart-define API_BASE_URL을 주면 자동 전환 없이 그 주소만 쓴다', () async {
      final servers = _FakeServers();
      final failover = _failover(servers, override: 'https://example.test/');
      addTearDown(failover.dispose);

      await failover.start();

      expect(failover.baseUrl, 'https://example.test');
      expect(failover.isManualOverride, isTrue);
      expect(servers.requests, isEmpty);
    });
  });

  group('요청 실패 시 자동 전환', () {
    test('1순위 요청이 실패하면 Render로 바뀌고 GET은 새 서버로 다시 보낸다', () async {
      final servers = _FakeServers();
      final failover = _failover(servers);
      addTearDown(failover.dispose);
      await failover.start();
      expect(failover.isUsingPrimary, isTrue);

      // 1순위가 죽은 상태에서 요청이 나간다.
      servers.office = 'down530';
      final api = ApiHttp(
        failover: failover,
        clientFactory: () => MockClient((request) async {
          servers.requests.add('${request.method} ${request.url}');
          if (request.url.host == 'api.hancum.com') {
            throw http.ClientException('office server offline', request.url);
          }
          return http.Response('{"reports":[]}', 200,
              headers: const {'content-type': 'application/json'});
        }),
      );

      final response = await api.send(
        'GET',
        Uri.parse('${ApiConstants.baseUrl}/api/posts/feed/latest'),
      );

      expect(response.statusCode, 200);
      expect(failover.baseUrl, ServerFailover.renderServer.baseUrl);
      // 첫 시도는 1순위, 재시도는 Render로 갔는지.
      expect(
        servers.requests.where((line) => line.contains('api.hancum.com')),
        isNotEmpty,
      );
      expect(
        servers.requests.where(
            (line) => line.contains('insight-now-app.onrender.com')),
        isNotEmpty,
      );
    });

    test('POST는 서버가 바뀌어도 자동 재시도하지 않는다(칩·포인트 이중 차감 방지)', () async {
      final servers = _FakeServers();
      final failover = _failover(servers);
      addTearDown(failover.dispose);
      await failover.start();

      servers.office = 'down530';
      var attempts = 0;
      final api = ApiHttp(
        failover: failover,
        clientFactory: () => MockClient((request) async {
          attempts += 1;
          throw http.ClientException('office server offline', request.url);
        }),
      );

      await expectLater(
        api.send(
          'POST',
          Uri.parse('${ApiConstants.baseUrl}/api/chat/community/game/slot777'),
          headers: const {'Content-Type': 'application/json'},
          body: '{"wager":10}',
        ),
        throwsA(isA<http.ClientException>()),
      );

      expect(attempts, 1);
      expect(failover.baseUrl, ServerFailover.renderServer.baseUrl);
    });

    test('5xx 응답은 서버 확인을 부르지만, 1순위가 살아 있으면 그대로 쓴다', () async {
      final servers = _FakeServers();
      final failover = _failover(servers);
      addTearDown(failover.dispose);
      await failover.start();

      final api = ApiHttp(
        failover: failover,
        clientFactory: () => MockClient((request) async {
          if (request.url.path == '/health') {
            return http.Response('{"status":"ok","service":"insight-now-api"}', 200);
          }
          return http.Response.bytes(utf8.encode('{"detail":"일시 오류"}'), 503);
        }),
      );

      final response = await api.send(
        'GET',
        Uri.parse('${ApiConstants.baseUrl}/api/news/latest'),
      );

      expect(response.statusCode, 503);
      // /health가 이 앱의 표식을 줬으므로 1순위를 유지한다.
      expect(failover.isUsingPrimary, isTrue);
    });
  });

  test('ApiConstants.baseUrl은 지금 서버를 따라간다', () async {
    final previous = ServerFailover.instance;
    final servers = _FakeServers(office: 'wrong_app');
    final failover = _failover(servers);
    ServerFailover.instance = failover;
    addTearDown(() {
      failover.dispose();
      ServerFailover.instance = previous;
    });

    await failover.start();

    expect(ApiConstants.baseUrl, ServerFailover.renderServer.baseUrl);
    expect(ApiConstants.wsUrl, 'wss://insight-now-app.onrender.com');
    expect(
      ApiConstants.postsEndpoint,
      'https://insight-now-app.onrender.com/api/posts/',
    );

    servers.office = 'healthy';
    await failover.checkPrimaryNow();

    expect(ApiConstants.baseUrl, ServerFailover.officeServer.baseUrl);
    expect(ApiConstants.wsUrl, 'wss://api.hancum.com');
  });
}
