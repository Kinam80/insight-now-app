import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:supabase_flutter/supabase_flutter.dart' hide Session;

import 'constants/api_constants.dart';
import 'navigation.dart';
import 'services/api_http.dart';
import 'services/session.dart';

/// 앱의 로그인 상태를 한 곳에서 관리합니다.
///
/// - 로그인하지 않아도 앱은 '게스트'로 열립니다. 로그인 화면은 사용자가
///   로그인/회원가입을 누를 때만 엽니다. (예전에는 로그인 화면이 앱의 첫 화면이라,
///   죽은 세션이 남아 있으면 로그인하려고 '로그아웃'을 먼저 눌러야 했습니다.)
/// - 저장된 토큰은 만료 여부를 먼저 보고, 만료되지 않은 토큰도 서버 확인에서
///   401이 오면 지웁니다. 그래서 "로그인한 적 없는데 로그아웃 버튼이 보이는"
///   상태가 생기지 않습니다.
class AuthProvider with ChangeNotifier {
  static const String _tokenKey = 'auth_token';

  bool _isAuthenticated = false;
  bool _isInitializing = true;
  String? _token;

  bool get isAuthenticated => _isAuthenticated;
  bool get isInitializing => _isInitializing;
  String? get token => _token;

  /// 저장된 로그인을 복원합니다.
  ///
  /// 만료된 토큰은 즉시 버리고, 살아 있는 토큰도 백그라운드에서 서버에 한 번
  /// 확인합니다(네트워크 오류만으로는 로그인을 지우지 않습니다).
  Future<void> restoreSession() async {
    String? savedToken;
    try {
      final prefs = await SharedPreferences.getInstance();
      savedToken = prefs.getString(_tokenKey);
    } catch (_) {
      savedToken = null;
    }

    if (savedToken != null && savedToken.isNotEmpty) {
      if (isTokenExpired(savedToken)) {
        // 만료된 토큰을 그대로 두면 앱이 계속 로그인된 것처럼 보입니다.
        await _clearSession(notify: false);
      } else {
        _token = savedToken;
        Session.token = savedToken;
        _isAuthenticated = true;
      }
    }

    _isInitializing = false;
    notifyListeners();

    if (_isAuthenticated) {
      unawaited(_verifySavedSession());
    }
  }

  /// 만료되지 않은 저장 토큰이 아직 서버에서 유효한지 확인합니다.
  Future<void> _verifySavedSession() async {
    try {
      final response = await ApiHttp.get(
        Uri.parse('${ApiConstants.baseUrl}/api/chat/community/me'),
        headers: Session.headers(),
      ).timeout(const Duration(seconds: 12));
      if (response.statusCode == 401) {
        await _clearSession();
      }
    } catch (_) {
      // 오프라인이거나 서버가 잠들어 있는 동안에는 저장된 로그인을 유지합니다.
      // (다음 요청이 401을 주면 그때 [handleUnauthorized]로 정리됩니다.)
    }
  }

  Future<void> login(
    String email,
    String password, {
    bool rememberMe = false,
  }) async {
    String? accessToken;

    // 기존 FastAPI 로그인 응답을 우선 사용합니다.
    try {
      final response = await ApiHttp.post(
        Uri.parse(ApiConstants.loginEndpoint),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({'email': email, 'password': password}),
      );

      if (response.statusCode >= 200 && response.statusCode < 300) {
        final data =
            jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
        accessToken = data['access_token'] as String?;
      }
    } catch (_) {
      // 배포 API가 일시적으로 응답하지 않아도 Supabase 인증을 시도합니다.
    }

    // FastAPI의 저장 해시가 오래된 경우에도 Supabase Auth 로그인은 계속 지원합니다.
    if (accessToken == null || accessToken.isEmpty) {
      final authResponse = await Supabase.instance.client.auth
          .signInWithPassword(email: email, password: password);
      accessToken = authResponse.session?.accessToken;
    }

    if (accessToken == null || accessToken.isEmpty) {
      throw Exception('로그인 토큰이 없습니다.');
    }

    _token = accessToken;
    Session.token = accessToken;
    _isAuthenticated = true;

    final prefs = await SharedPreferences.getInstance();
    if (rememberMe) {
      await prefs.setString(_tokenKey, accessToken);
    } else {
      await prefs.remove(_tokenKey);
    }
    notifyListeners();
  }

  Future<void> logout() => _clearSession();

  /// 서버가 401(세션 만료·무효)을 돌려줬을 때 화면에서 부릅니다.
  ///
  /// 저장된 토큰이 죽어 있었을 뿐이므로, 사용자가 누른 것이 없어도
  /// 게스트 상태로 돌아가 '🔑 로그인' 안내를 보여 줍니다.
  Future<void> handleUnauthorized() async {
    if (!_isAuthenticated) return;
    await _clearSession();
  }

  Future<void> _clearSession({bool notify = true}) async {
    _token = null;
    Session.token = null;
    _isAuthenticated = false;
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.remove(_tokenKey);
    } catch (_) {
      // 저장소를 읽지 못해도 메모리 상태는 이미 비웠습니다.
    }
    if (notify) notifyListeners();
  }

  /// JWT(서버 발급·Supabase 발급 모두)의 `exp`만 읽어 만료 여부를 봅니다.
  /// 서명 검증은 서버가 하며, 여기서는 이미 지난 토큰을 걸러내는 용도입니다.
  static bool isTokenExpired(String token) {
    final parts = token.split('.');
    if (parts.length < 2) return false;
    try {
      final payload = jsonDecode(
        utf8.decode(base64Url.decode(base64Url.normalize(parts[1]))),
      );
      if (payload is! Map) return false;
      final exp = payload['exp'];
      if (exp is! num) return false;
      final expiresAt = DateTime.fromMillisecondsSinceEpoch(
        exp.toInt() * 1000,
        isUtc: true,
      );
      return !expiresAt.isAfter(DateTime.now().toUtc());
    } catch (_) {
      // 형식을 모르는 토큰은 만료 판단을 서버 확인에 맡깁니다.
      return false;
    }
  }
}

class AuthWrapper extends StatefulWidget {
  const AuthWrapper({super.key});

  @override
  State<AuthWrapper> createState() => _AuthWrapperState();
}

class _AuthWrapperState extends State<AuthWrapper> {
  @override
  void initState() {
    super.initState();
    final auth = context.read<AuthProvider>();
    Future.microtask(auth.restoreSession);
  }

  @override
  Widget build(BuildContext context) {
    return Consumer<AuthProvider>(
      builder: (context, auth, _) {
        if (auth.isInitializing) {
          return const Scaffold(
            body: Center(child: CircularProgressIndicator()),
          );
        }
        // 로그인하지 않아도 메인 화면을 둘러볼 수 있습니다.
        // 로그인이 필요한 곳(내 정보·머니톡 참여·포인트)에서만 로그인 화면을 엽니다.
        return const MainNavigationScreen();
      },
    );
  }
}
