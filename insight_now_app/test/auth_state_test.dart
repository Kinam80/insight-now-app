// 로그인 상태 표시 회귀 테스트.
//
// - 비로그인(게스트)이면 내 정보·환경설정에 '로그아웃' 대신 로그인 버튼이 보인다.
// - 로그인한 상태에서만 내 포인트와 '로그아웃'이 보인다.
// - 만료·무효 토큰은 '로그인한 것처럼' 남지 않고 게스트로 돌아간다.

import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:insight_now_app/auth_provider.dart';
import 'package:insight_now_app/screens/my_page_screen.dart';
import 'package:insight_now_app/services/api_http.dart';
import 'package:insight_now_app/services/session.dart';
import 'package:insight_now_app/tabs/settings_tab.dart';

/// 서명은 가짜지만 `exp`를 가진 JWT 모양의 토큰을 만듭니다.
String _token({required DateTime expiresAt, String sub = 'user-1'}) {
  String encode(Map<String, dynamic> value) =>
      base64Url.encode(utf8.encode(jsonEncode(value))).replaceAll('=', '');
  final header = encode({'alg': 'HS256', 'typ': 'JWT'});
  final payload = encode({
    'sub': sub,
    'exp': expiresAt.millisecondsSinceEpoch ~/ 1000,
  });
  return '$header.$payload.signature';
}

http.Response _json(Object body, int status) => http.Response.bytes(
      utf8.encode(jsonEncode(body)),
      status,
      headers: const {'content-type': 'application/json; charset=utf-8'},
    );

Map<String, dynamic> _meBody({int points = 0, String nickname = '기남개미'}) => {
      'nickname': nickname,
      'profile': {
        'points': points,
        'level': 2,
        'title': '성실한 개미',
        'badge': '🐜',
        'next_level_points': 100,
      },
      'chips': {'balance': 300},
    };

/// 모든 요청에 [handler]로 답하는 가짜 서버를 앱 전역 ApiHttp에 끼웁니다.
void _useFakeServer(
  Future<http.Response> Function(http.Request request) handler,
) {
  ApiHttp.instance = ApiHttp(clientFactory: () => MockClient(handler));
}

void main() {
  setUp(() {
    Session.token = null;
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  tearDown(() {
    Session.token = null;
    ApiHttp.instance = ApiHttp();
  });

  group('AuthProvider 세션 복원', () {
    test('저장된 토큰이 없으면 비로그인으로 시작한다', () async {
      _useFakeServer((_) async => _json({'detail': '로그인이 필요합니다.'}, 401));

      final auth = AuthProvider();
      await auth.restoreSession();

      expect(auth.isAuthenticated, isFalse);
      expect(auth.isInitializing, isFalse);
      expect(Session.hasToken, isFalse);
    });

    test('만료된 토큰은 복원하지 않고 저장소에서도 지운다', () async {
      final expired = _token(
        expiresAt: DateTime.now().toUtc().subtract(const Duration(hours: 1)),
      );
      SharedPreferences.setMockInitialValues({'auth_token': expired});
      var serverCalls = 0;
      _useFakeServer((_) async {
        serverCalls += 1;
        return _json(_meBody(points: 9999), 200);
      });

      final auth = AuthProvider();
      await auth.restoreSession();

      expect(auth.isAuthenticated, isFalse);
      expect(Session.hasToken, isFalse);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('auth_token'), isNull);
      // 만료된 토큰은 서버에 물어보지도 않습니다.
      expect(serverCalls, 0);
    });

    test('만료되지 않은 토큰이라도 서버가 401이면 게스트로 돌아간다', () async {
      final alive = _token(
        expiresAt: DateTime.now().toUtc().add(const Duration(hours: 3)),
      );
      SharedPreferences.setMockInitialValues({'auth_token': alive});
      _useFakeServer((_) async => _json({'detail': '로그인이 필요합니다.'}, 401));

      final auth = AuthProvider();
      await auth.restoreSession();
      // 저장된 토큰으로 먼저 복원한 뒤, 서버 확인 결과에 따라 정리됩니다.
      await Future<void>.delayed(const Duration(milliseconds: 50));

      expect(auth.isAuthenticated, isFalse);
      expect(Session.hasToken, isFalse);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('auth_token'), isNull);
    });

    test('살아 있는 토큰은 로그인 상태를 유지한다', () async {
      final alive = _token(
        expiresAt: DateTime.now().toUtc().add(const Duration(hours: 3)),
      );
      SharedPreferences.setMockInitialValues({'auth_token': alive});
      _useFakeServer((_) async => _json(_meBody(points: 42), 200));

      final auth = AuthProvider();
      await auth.restoreSession();
      await Future<void>.delayed(const Duration(milliseconds: 50));

      expect(auth.isAuthenticated, isTrue);
      expect(Session.token, alive);
    });

    test('네트워크 오류만으로는 저장된 로그인을 지우지 않는다', () async {
      final alive = _token(
        expiresAt: DateTime.now().toUtc().add(const Duration(hours: 3)),
      );
      SharedPreferences.setMockInitialValues({'auth_token': alive});
      _useFakeServer((_) async => throw http.ClientException('offline'));

      final auth = AuthProvider();
      await auth.restoreSession();
      await Future<void>.delayed(const Duration(milliseconds: 50));

      expect(auth.isAuthenticated, isTrue);
    });
  });

  group('내 정보 화면의 로그인 상태 표시', () {
    testWidgets('비로그인이면 로그인 버튼이 보이고 로그아웃·포인트는 없다', (tester) async {
      _useFakeServer((_) async => _json({'detail': '로그인이 필요합니다.'}, 401));
      final auth = AuthProvider();

      await tester.pumpWidget(
        ChangeNotifierProvider<AuthProvider>.value(
          value: auth,
          child: const MaterialApp(home: MyPageScreen()),
        ),
      );
      await tester.pump();

      expect(find.text('로그인이 필요합니다'), findsOneWidget);
      expect(find.text('로그인 / 회원가입'), findsOneWidget);
      expect(find.text('🔑 로그인 / 회원가입'), findsOneWidget);
      expect(find.text('로그아웃'), findsNothing);
      // 가짜 기본 프로필(투자러·0P)이 로그인한 것처럼 보이지 않습니다.
      expect(find.text('투자러'), findsNothing);
      expect(find.text('0 P'), findsNothing);
    });

    testWidgets('로그인 상태에서는 내 포인트와 로그아웃이 보인다', (tester) async {
      tester.view.physicalSize = const Size(1080, 3200);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);
      final alive = _token(
        expiresAt: DateTime.now().toUtc().add(const Duration(hours: 3)),
      );
      SharedPreferences.setMockInitialValues({'auth_token': alive});
      _useFakeServer((_) async => _json(_meBody(points: 123), 200));

      final auth = AuthProvider();
      await auth.restoreSession();
      await tester.pumpWidget(
        ChangeNotifierProvider<AuthProvider>.value(
          value: auth,
          child: const MaterialApp(home: MyPageScreen()),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('123 P'), findsOneWidget);
      expect(find.text('기남개미'), findsOneWidget);
      expect(find.text('로그아웃'), findsOneWidget);
      expect(find.text('로그인이 필요합니다'), findsNothing);
    });

    testWidgets('로그아웃하면 같은 화면이 게스트 안내로 바뀐다', (tester) async {
      tester.view.physicalSize = const Size(1080, 3200);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);
      final alive = _token(
        expiresAt: DateTime.now().toUtc().add(const Duration(hours: 3)),
      );
      SharedPreferences.setMockInitialValues({'auth_token': alive});
      _useFakeServer((_) async => _json(_meBody(points: 123), 200));

      final auth = AuthProvider();
      await auth.restoreSession();
      await tester.pumpWidget(
        ChangeNotifierProvider<AuthProvider>.value(
          value: auth,
          child: const MaterialApp(home: MyPageScreen()),
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.text('로그아웃'));
      await tester.pumpAndSettle();

      expect(find.text('로그인이 필요합니다'), findsOneWidget);
      expect(find.text('로그아웃'), findsNothing);
      expect(find.text('123 P'), findsNothing);
    });
  });

  group('환경설정의 로그인 상태 표시', () {
    testWidgets('비로그인이면 로그인 항목만 있고 로그아웃은 없다', (tester) async {
      tester.view.physicalSize = const Size(1080, 5200);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);
      _useFakeServer((_) async => _json({'detail': 'Not Found'}, 404));
      final auth = AuthProvider();

      await tester.pumpWidget(
        ChangeNotifierProvider<AuthProvider>.value(
          value: auth,
          child: const MaterialApp(home: SettingsTab()),
        ),
      );
      await tester.pump();

      expect(find.text('🔑 로그인 / 회원가입'), findsOneWidget);
      expect(find.text('로그아웃'), findsNothing);
    });
  });
}
