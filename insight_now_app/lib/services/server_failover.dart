import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

/// API 서버 후보 한 대(1순위 사무실 서버 / 2순위 Render).
@immutable
class ApiServerCandidate {
  const ApiServerCandidate({
    required this.id,
    required this.baseUrl,
    required this.label,
  });

  /// 코드에서 구분하는 짧은 이름(`office`, `render`).
  final String id;

  /// 끝에 `/`가 없는 기준 주소.
  final String baseUrl;

  /// 로그에 남기는 사람이 읽는 이름.
  final String label;

  @override
  String toString() => '$label($baseUrl)';
}

/// 헬스 프로브 한 번의 결과.
@immutable
class ServerProbeResult {
  const ServerProbeResult({
    required this.server,
    required this.healthy,
    required this.reason,
    this.statusCode,
    this.elapsed = Duration.zero,
  });

  final ApiServerCandidate server;

  /// 이 서버가 `insight-now-app`의 API를 실제로 제공하는가.
  final bool healthy;

  /// 판단 근거(로그용 짧은 한국어 설명).
  final String reason;

  final int? statusCode;
  final Duration elapsed;

  @override
  String toString() =>
      '${server.label}: ${healthy ? "정상" : "사용 불가"}($reason)';
}

/// 1순위(사무실 PC `https://api.hancum.com`) → 2순위(Render) 자동 전환 관리자.
///
/// ## 왜 `/health` 200만으로는 부족한가
/// 사무실 PC 서버(`office-server-v2`)는 `insight-now-app` 라우터를 아직 올리지
/// 않았는데도 `/health`에 200을 돌려줍니다. 그래서 "HTTP 200"만 보면 1순위가
/// 정상이라고 오판해, 앱이 모든 요청을 엉뚱한 서버로 보내게 됩니다.
/// 이 관리자는 다음 두 가지 중 하나를 만족해야 1순위를 "정상"으로 인정합니다.
///   1. `/health` 응답의 `service`가 `insight-now-api`이다(이 앱 전용 표식).
///   2. `/api/chat/community/phase5/health`가 200이고 `phase: 5`,
///      `status: "success"`를 담고 있다(이 앱 전용 라우터가 실제로 마운트됨).
///
/// ## 동작
/// * 앱 시작 시([start]) 1순위를 프로브해, 정상이면 1순위, 아니면 2순위를 씁니다.
/// * 요청 실패(타임아웃·연결 오류·5xx)를 [noteFailure]로 받으면 곧바로 다시
///   프로브해 필요하면 2순위로 넘어갑니다([failureProbeCooldown]로 연속 실패 시
///   프로브 폭주를 막습니다).
/// * 2순위를 쓰는 동안 [recheckInterval](기본 5분)마다 1순위 복구를 확인하고,
///   살아나면 앱 수정 없이 자동으로 1순위로 돌아갑니다.
/// * `--dart-define=API_BASE_URL=...`로 주소를 직접 지정하면 자동 전환을 끄고
///   그 주소만 씁니다(기존 수동 지정 방식과 충돌하지 않게).
///
/// 앱 코드는 [baseUrl]만 읽으면 되고, 실제 요청은 `ApiHttp`가 이 관리자를 거쳐
/// 보냅니다.
class ServerFailover {
  ServerFailover({
    List<ApiServerCandidate>? candidates,
    http.Client Function()? clientFactory,
    this.probeTimeout = defaultProbeTimeout,
    this.recheckInterval = defaultRecheckInterval,
    String overrideBaseUrl = const String.fromEnvironment(apiBaseUrlDefine),
    this.debugLogs = false,
  })  : candidates = List<ApiServerCandidate>.unmodifiable(
            candidates ?? defaultCandidates),
        _clientFactory = clientFactory ?? _defaultClientFactory,
        _overrideBaseUrl = _normalizeBaseUrl(overrideBaseUrl);

  /// 1순위: 사무실 PC 24시간 서버.
  static const ApiServerCandidate officeServer = ApiServerCandidate(
    id: 'office',
    baseUrl: 'https://api.hancum.com',
    label: '사무실 서버',
  );

  /// 2순위: Render 예비 서버(지금까지의 기본 주소).
  static const ApiServerCandidate renderServer = ApiServerCandidate(
    id: 'render',
    baseUrl: 'https://insight-now-app.onrender.com',
    label: 'Render 예비 서버',
  );

  static const List<ApiServerCandidate> defaultCandidates =
      <ApiServerCandidate>[officeServer, renderServer];

  /// 1순위가 죽어 있을 때 앱 실행이 오래 멈추지 않도록 짧게 봅니다.
  static const Duration defaultProbeTimeout = Duration(seconds: 3);

  /// 2순위를 쓰는 동안 1순위 복구를 확인하는 주기.
  static const Duration defaultRecheckInterval = Duration(minutes: 5);

  /// 요청 실패가 몰릴 때 프로브가 폭주하지 않도록 두는 최소 간격.
  static const Duration failureProbeCooldown = Duration(seconds: 10);

  /// 수동 지정용 빌드 변수 이름.
  static const String apiBaseUrlDefine = 'API_BASE_URL';

  /// 앱 전역에서 쓰는 인스턴스. 테스트에서는 새 인스턴스로 바꿔 끼웁니다.
  static ServerFailover instance = ServerFailover();

  /// 전환 순서대로 정렬된 후보(0 = 1순위).
  final List<ApiServerCandidate> candidates;

  final http.Client Function() _clientFactory;

  /// 헬스 프로브 한 번에 기다리는 시간.
  final Duration probeTimeout;

  /// 1순위 복구를 다시 확인하는 주기.
  final Duration recheckInterval;

  final String _overrideBaseUrl;

  /// 디버그 로그를 항상 남길지(릴리스에서도 로그를 보려면 true).
  final bool debugLogs;

  int _activeIndex = 0;
  bool _started = false;
  Timer? _recheckTimer;
  Future<void>? _probeLock;
  DateTime? _lastFailureProbeAt;
  ServerProbeResult? _lastPrimaryProbe;
  String _lastSwitchReason = '';

  /// 지금 요청을 보내야 하는 기준 주소.
  String get baseUrl {
    if (_overrideBaseUrl.isNotEmpty) return _overrideBaseUrl;
    return candidates[_activeIndex].baseUrl;
  }

  /// WebSocket(wss) 기준 주소.
  String get wsUrl {
    final base = baseUrl;
    if (base.startsWith('https://')) return 'wss://${base.substring(8)}';
    if (base.startsWith('http://')) return 'ws://${base.substring(7)}';
    return base;
  }

  ApiServerCandidate get activeServer =>
      _overrideBaseUrl.isNotEmpty ? _manualServer : candidates[_activeIndex];

  bool get isManualOverride => _overrideBaseUrl.isNotEmpty;

  bool get isUsingPrimary => isManualOverride || _activeIndex == 0;

  /// 마지막으로 확인한 1순위 프로브 결과.
  ServerProbeResult? get lastPrimaryProbe => _lastPrimaryProbe;

  String get lastSwitchReason => _lastSwitchReason;

  ApiServerCandidate get _manualServer => ApiServerCandidate(
        id: 'manual',
        baseUrl: _overrideBaseUrl,
        label: '직접 지정 주소',
      );

  /// 앱 시작 시 한 번 호출합니다. 1순위가 이 앱의 API를 실제로 제공하지 않으면
  /// 2순위로 시작하고, 이후 [recheckInterval]마다 1순위 복구를 확인합니다.
  ///
  /// [force]가 false면 이미 시작한 뒤에는 다시 프로브하지 않습니다.
  Future<void> start({bool force = false}) async {
    if (isManualOverride) {
      _log('수동 주소 지정(${activeServer.baseUrl}) — 자동 전환을 사용하지 않습니다.');
      return;
    }
    if (_started && !force) return;
    _started = true;

    if (_activeIndex == 0) {
      final result = await probeAndEvaluatePrimary();
      if (!result.healthy) {
        _switchTo(1, reason: result.reason);
      }
    }
    _startRecheckTimer();
  }

  /// 1순위를 프로브하고, 결과에 따라 지금 서버를 고릅니다.
  ///
  /// 2순위를 쓰던 중에 1순위가 살아나면 자동으로 1순위로 돌아갑니다.
  Future<ServerProbeResult> probeAndEvaluatePrimary() async {
    if (isManualOverride) {
      return ServerProbeResult(
        server: _manualServer,
        healthy: true,
        reason: '수동 주소 지정',
      );
    }
    final result = await _serialized(() => probe(candidates[0]));
    _lastPrimaryProbe = result;
    if (result.healthy) {
      if (_activeIndex != 0) {
        _switchTo(0, reason: '1순위 복구 확인');
      }
    } else if (_activeIndex == 0) {
      _switchTo(1, reason: result.reason);
    }
    return result;
  }

  /// 요청 하나가 실패했을 때 호출합니다.
  ///
  /// 실패의 종류(타임아웃·연결 오류·5xx)만으로는 서버를 바꾸지 않습니다.
  /// 서버 자신이 이 앱의 API를 제공하는지 프로브로 확인한 뒤에만 전환하므로,
  /// 게시글 404처럼 정상적인 응답 때문에 엉뚱하게 갈아타지 않습니다.
  ///
  /// 반환값은 "서버가 바뀌었는가"입니다. true면 같은 GET 요청을 새 주소로
  /// 한 번 더 보내도 안전합니다.
  Future<bool> noteFailure({String? reason, int? statusCode}) async {
    if (isManualOverride) return false;
    final now = DateTime.now();
    final last = _lastFailureProbeAt;
    if (last != null && now.difference(last) < failureProbeCooldown) {
      return false;
    }
    _lastFailureProbeAt = now;

    final before = baseUrl;
    _log('요청 실패 감지(${reason ?? "알 수 없음"}) — 서버 상태를 다시 확인합니다.');
    if (_activeIndex == 0) {
      final result = await probeAndEvaluatePrimary();
      _log('1순위 확인 결과: $result');
    } else {
      await probeAndEvaluatePrimary();
    }
    return baseUrl != before;
  }

  /// [noteFailure]와 별개로, 지금 바로 1순위 복구 여부를 확인합니다.
  Future<bool> checkPrimaryNow() async {
    if (isManualOverride) return false;
    final result = await probeAndEvaluatePrimary();
    return result.healthy;
  }

  /// 실제 헬스 프로브. 정상 판정 기준은 클래스 설명을 참고하세요.
  Future<ServerProbeResult> probe(ApiServerCandidate server) async {
    final client = _clientFactory();
    final stopwatch = Stopwatch()..start();
    try {
      http.Response health;
      try {
        health = await client
            .get(
              Uri.parse('${server.baseUrl}/health'),
              headers: const <String, String>{'Accept': 'application/json'},
            )
            .timeout(probeTimeout);
      } on TimeoutException {
        return ServerProbeResult(
          server: server,
          healthy: false,
          reason: '${_durationLabel(probeTimeout)} 응답 없음',
          elapsed: stopwatch.elapsed,
        );
      } catch (error) {
        return ServerProbeResult(
          server: server,
          healthy: false,
          reason: '연결 실패(${_errorLabel(error)})',
          elapsed: stopwatch.elapsed,
        );
      }

      final healthBody = _tryJson(health.bodyBytes);
      if (health.statusCode == 200 && _isInsightHealthBody(healthBody)) {
        return ServerProbeResult(
          server: server,
          healthy: true,
          reason: '이 앱 전용 /health 확인',
          statusCode: health.statusCode,
          elapsed: stopwatch.elapsed,
        );
      }

      // /health가 이 앱의 표식을 주지 않았다면, 이 앱 전용 라우터가 실제로
      // 마운트되어 있는지 5단계 헬스로 한 번 더 확인합니다.
      final phase = await _probePhase5(client, server, stopwatch);
      if (phase != null) return phase;

      return ServerProbeResult(
        server: server,
        healthy: false,
        reason: health.statusCode == 200
            ? '다른 앱이 응답함(${_otherAppLabel(healthBody)})'
            : '/health ${health.statusCode}',
        statusCode: health.statusCode,
        elapsed: stopwatch.elapsed,
      );
    } finally {
      try {
        client.close();
      } catch (_) {
        // 프로브용 임시 클라이언트는 닫기 실패를 무시합니다.
      }
      stopwatch.stop();
    }
  }

  Future<ServerProbeResult?> _probePhase5(
    http.Client client,
    ApiServerCandidate server,
    Stopwatch stopwatch,
  ) async {
    try {
      final response = await client.get(
        Uri.parse('${server.baseUrl}/api/chat/community/phase5/health'),
        headers: const <String, String>{'Accept': 'application/json'},
      ).timeout(probeTimeout);
      if (response.statusCode == 200 &&
          _isInsightPhase5Body(_tryJson(response.bodyBytes))) {
        return ServerProbeResult(
          server: server,
          healthy: true,
          reason: '5단계 헬스 확인',
          statusCode: response.statusCode,
          elapsed: stopwatch.elapsed,
        );
      }
      return null;
    } catch (_) {
      return null;
    }
  }

  /// 주기적 1순위 확인 타이머를 (다시) 겁니다.
  ///
  /// 1순위를 쓰는 중이든 2순위를 쓰는 중이든 하는 일은 같습니다. 1순위가 이 앱의
  /// API를 제공하는지 확인해, 살아 있으면 1순위로, 아니면 2순위로 맞춥니다.
  void _startRecheckTimer() {
    _recheckTimer?.cancel();
    if (isManualOverride) return;
    _recheckTimer = Timer.periodic(recheckInterval, (_) {
      if (isManualOverride) return;
      probeAndEvaluatePrimary();
    });
  }

  /// 앱 종료·테스트 정리용.
  void dispose() {
    _recheckTimer?.cancel();
    _recheckTimer = null;
  }

  void _switchTo(int index, {required String reason}) {
    if (index == _activeIndex) return;
    _activeIndex = index;
    _lastSwitchReason = reason;
    _log('서버 전환 → ${candidates[index].label}(${candidates[index].baseUrl}) · 사유: $reason');
  }

  /// 같은 순간에 여러 요청이 실패해도 프로브는 하나씩만 돌립니다.
  Future<T> _serialized<T>(Future<T> Function() task) async {
    final previous = _probeLock;
    final completer = Completer<void>();
    _probeLock = completer.future;
    if (previous != null) {
      try {
        await previous;
      } catch (_) {
        // 앞선 프로브의 실패는 이번 프로브에 영향을 주지 않습니다.
      }
    }
    try {
      return await task();
    } finally {
      if (!completer.isCompleted) completer.complete();
      if (identical(_probeLock, completer.future)) _probeLock = null;
    }
  }

  void _log(String message) {
    if (debugLogs || kDebugMode) {
      debugPrint('[ServerFailover] $message');
    }
  }

  static String _normalizeBaseUrl(String value) {
    var result = value.trim();
    while (result.endsWith('/')) {
      result = result.substring(0, result.length - 1);
    }
    return result;
  }

  static http.Client _defaultClientFactory() => http.Client();

  static Object? _tryJson(List<int> bytes) {
    try {
      return jsonDecode(utf8.decode(bytes));
    } catch (_) {
      return null;
    }
  }

  static bool _isInsightHealthBody(Object? body) {
    if (body is! Map) return false;
    final service = body['service']?.toString().toLowerCase().trim();
    return service == 'insight-now-api';
  }

  static bool _isInsightPhase5Body(Object? body) {
    if (body is! Map) return false;
    final phase = body['phase'];
    final status = body['status']?.toString().toLowerCase();
    return (phase is num && phase.toInt() == 5) && status == 'success';
  }

  static String _otherAppLabel(Object? body) {
    if (body is Map) {
      final app = body['app']?.toString();
      if (app != null && app.isNotEmpty) return app;
      final service = body['service']?.toString();
      if (service != null && service.isNotEmpty) return service;
    }
    return '알 수 없는 응답';
  }

  static String _durationLabel(Duration duration) {
    if (duration.inMilliseconds < 1000) return '${duration.inMilliseconds}ms';
    return '${duration.inSeconds}초';
  }

  static String _errorLabel(Object error) {
    final text = error.toString();
    if (text.length <= 60) return text;
    return '${text.substring(0, 60)}…';
  }
}
