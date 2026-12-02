// 법적 고지·확률 공시·이용권한 API 클라이언트.
//
// 서버가 응답하지 않아도 화면은 항상 고지 내용을 보여 줘야 하므로(스토어 심사),
// 실패하면 모델의 `fallback()` 값을 돌려줍니다. 이용권한은 로그인 토큰이 필요합니다.

import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

import '../constants/api_constants.dart';
import '../models/legal_notice.dart';
import 'session.dart';

class LegalService {
  static const Duration _timeout = Duration(seconds: 10);

  static Future<Map<String, String>> _authHeaders() async {
    if (Session.hasToken) return Session.headers();
    final prefs = await SharedPreferences.getInstance();
    final token = prefs.getString('auth_token');
    return {
      'Accept': 'application/json',
      if (token != null && token.isNotEmpty) 'Authorization': 'Bearer $token',
    };
  }

  static Future<LegalNotices> loadNotices() async {
    try {
      final response = await http
          .get(
            Uri.parse(ApiConstants.legalNoticesEndpoint),
            headers: const {'Accept': 'application/json'},
          )
          .timeout(_timeout);
      if (response.statusCode == 200) {
        final decoded = jsonDecode(utf8.decode(response.bodyBytes));
        if (decoded is Map<String, dynamic>) {
          return LegalNotices.fromJson(decoded);
        }
      }
      debugPrint('법적 고지 응답 오류: ${response.statusCode}');
    } catch (error) {
      debugPrint('법적 고지 호출 실패: $error');
    }
    return LegalNotices.fallback();
  }

  static Future<LegalNotice?> loadDocument(String docId) async {
    try {
      final response = await http
          .get(
            Uri.parse('${ApiConstants.legalNoticesEndpoint}/$docId'),
            headers: const {'Accept': 'application/json'},
          )
          .timeout(_timeout);
      if (response.statusCode == 200) {
        final decoded = jsonDecode(utf8.decode(response.bodyBytes));
        if (decoded is Map<String, dynamic> && decoded['document'] is Map) {
          return LegalNotice.fromJson(
            Map<String, dynamic>.from(decoded['document'] as Map),
          );
        }
      }
    } catch (error) {
      debugPrint('고지 문서 호출 실패: $error');
    }
    return LegalNotices.fallback().byId(docId);
  }

  static Future<ProbabilityDisclosure> loadProbability() async {
    try {
      final response = await http
          .get(
            Uri.parse(ApiConstants.probabilityEndpoint),
            headers: const {'Accept': 'application/json'},
          )
          .timeout(_timeout);
      if (response.statusCode == 200) {
        final decoded = jsonDecode(utf8.decode(response.bodyBytes));
        if (decoded is Map<String, dynamic>) {
          return ProbabilityDisclosure.fromJson(decoded);
        }
      }
      debugPrint('확률 공시 응답 오류: ${response.statusCode}');
    } catch (error) {
      debugPrint('확률 공시 호출 실패: $error');
    }
    return ProbabilityDisclosure.fallback();
  }

  static Future<UserEntitlements?> loadEntitlements() async {
    try {
      final response = await http
          .get(
            Uri.parse(ApiConstants.entitlementsEndpoint),
            headers: await _authHeaders(),
          )
          .timeout(_timeout);
      if (response.statusCode == 200) {
        final decoded = jsonDecode(utf8.decode(response.bodyBytes));
        if (decoded is Map<String, dynamic>) {
          return UserEntitlements.fromJson(decoded);
        }
      }
      debugPrint('이용권한 응답 오류: ${response.statusCode}');
    } catch (error) {
      debugPrint('이용권한 호출 실패: $error');
    }
    return null;
  }
}
