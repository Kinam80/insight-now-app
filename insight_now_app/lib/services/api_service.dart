import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../constants/api_constants.dart';
import '../models/market_index.dart';
import 'api_http.dart';
import 'session.dart';

/// 일일 브리핑 열람(포인트 차감) 결과.
class UnlockResult {
  final bool ok;
  final int statusCode;
  final Map<String, dynamic>? post;
  final int charged;
  final int balance;
  final int requiredPoints;
  final String? code;
  final String? message;

  const UnlockResult({
    required this.ok,
    required this.statusCode,
    this.post,
    this.charged = 0,
    this.balance = 0,
    this.requiredPoints = 0,
    this.code,
    this.message,
  });

  bool get needsLogin => statusCode == 401;
  bool get insufficientPoints => code == 'INSUFFICIENT_POINTS';
}

class ApiService {
  // [공통 헤더 로직] 토큰을 찾아서 헤더에 실어줍니다.
  static Future<Map<String, String>> _getHeaders() async {
    final prefs = await SharedPreferences.getInstance();
    final token = prefs.getString('auth_token');
    return {
      'Content-Type': 'application/json',
      'Accept': 'application/json',
      if (token != null) 'Authorization': 'Bearer $token',
    };
  }

  // 1. 시장 지표 데이터 호출
  static Future<List<MarketIndex>> fetchMarketIndices() async {
    try {
      final response = await ApiHttp.get(
        Uri.parse(ApiConstants.marketIndicesEndpoint),
        headers: await _getHeaders(),
      );

      if (response.statusCode == 200) {
        List<dynamic> body = json.decode(utf8.decode(response.bodyBytes));
        return body.map((dynamic item) => MarketIndex.fromJson(item)).toList();
      }
    } catch (e) {
      debugPrint("❌ 시장 데이터 호출 오류: $e");
    }
    return [];
  }

    // 대표 코인 가격은 서버가 Yahoo Finance에서 자동 갱신합니다.
  static Future<List<MarketIndex>> fetchMarketCrypto() async {
    try {
      final response = await ApiHttp.get(
        Uri.parse(ApiConstants.marketCryptoEndpoint),
        headers: await _getHeaders(),
      );
      if (response.statusCode == 200) {
        final List<dynamic> body = json.decode(utf8.decode(response.bodyBytes));
        return body.map((dynamic item) => MarketIndex.fromJson(item)).toList();
      }
    } catch (e) {
      debugPrint('대표 코인 데이터 호출 오류: $e');
    }
    return [];
  }

  // 2. 홈 화면의 공개 일일 레포트를 가져오는 함수
  //    로그인 토큰을 함께 보내면 이미 포인트로 연 글(is_unlocked)까지 표시됩니다.
  static Future<List<dynamic>> fetchDailyReports() async {
    try {
      final response = await ApiHttp.get(
        Uri.parse(ApiConstants.reportsFeedEndpoint),
        headers: Session.headers(),
      );

      if (response.statusCode == 200) {
        final dynamic body = json.decode(utf8.decode(response.bodyBytes));
        if (body is Map && body['reports'] is List) {
          return List<dynamic>.from(body['reports'] as List);
        }
      }
    } catch (e) {
      debugPrint("일일 레포트 호출 오류: $e");
    }
    return [];
  }

  // 2-1. 리워드 포인트로 브리핑 열기(포인트 차감은 서버 원장에서 처리)
  static Future<UnlockResult> unlockPost(String postId) async {
    try {
      final response = await ApiHttp.post(
        Uri.parse('${ApiConstants.postsUnlockEndpoint}$postId/unlock'),
        headers: Session.headers(),
      );
      final dynamic decoded =
          json.decode(utf8.decode(response.bodyBytes));
      final Map<String, dynamic> body =
          decoded is Map<String, dynamic> ? decoded : <String, dynamic>{};

      if (response.statusCode == 200) {
        final post = body['post'];
        return UnlockResult(
          ok: true,
          statusCode: response.statusCode,
          post: post is Map<String, dynamic>
              ? post
              : (post is Map
                  ? Map<String, dynamic>.from(post)
                  : <String, dynamic>{}),
          charged: (body['charged'] as num?)?.toInt() ?? 0,
          balance: (body['balance'] as num?)?.toInt() ?? 0,
          requiredPoints: (body['required_points'] as num?)?.toInt() ?? 0,
          message: body['message']?.toString(),
        );
      }

      // 401은 헤더가 없을 때 문자열, 402는 구조화된 상세를 돌려줍니다.
      final detail = body['detail'];
      if (detail is Map) {
        return UnlockResult(
          ok: false,
          statusCode: response.statusCode,
          code: detail['code']?.toString(),
          message: detail['message']?.toString(),
          balance: (detail['balance'] as num?)?.toInt() ?? 0,
          requiredPoints: (detail['required_points'] as num?)?.toInt() ?? 0,
        );
      }
      return UnlockResult(
        ok: false,
        statusCode: response.statusCode,
        message: detail?.toString() ?? '브리핑을 열지 못했습니다.',
      );
    } catch (e) {
      return UnlockResult(
        ok: false,
        statusCode: 0,
        message: '네트워크 상태를 확인한 뒤 다시 시도해주세요.',
      );
    }
  }

  // 3. 서버에서 게시글 전체 데이터를 가져오는 함수
  static Future<List<dynamic>> fetchPosts() async {
    try {
      final response = await ApiHttp.get(
        Uri.parse(ApiConstants.postsEndpoint),
        headers: await _getHeaders(),
      );

      if (response.statusCode == 200) {
        // utf8.decode로 한글 깨짐 방지
        final dynamic body = json.decode(utf8.decode(response.bodyBytes));

        // 서버 응답이 {"posts": [...]} 형태일 경우
        if (body is Map && body.containsKey('posts')) {
          return body['posts'];
        }
        // 서버 응답이 바로 리스트인 경우
        return body is List ? body : [];
      } else {
        debugPrint("❌ 서버 응답 오류: ${response.statusCode}");
      }
    } catch (e) {
      debugPrint("❌ 게시글 데이터 호출 오류: $e");
    }
    return [];
  }
}
