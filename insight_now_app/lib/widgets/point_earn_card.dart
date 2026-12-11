import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:provider/provider.dart';

import '../auth_provider.dart';
import '../constants/ad_config.dart';
import '../constants/api_constants.dart';
import '../models/ad_reward.dart';
import '../screens/login_screen.dart';
import '../services/ad_service.dart';
import '../services/api_http.dart';
import '../services/session.dart';
import '../theme/app_theme.dart';

/// 홈의 **머니 포인트 모으기** 카드.
///
/// 머니톡 탭에 있던 카드를 홈(일일 레포트 목록의 '일일 브리핑' 바로 위)으로 옮기며
/// 한 카드에서 세 가지를 함께 처리합니다.
///
/// 1. **출석 체크** — 하루 10칩(`POST /api/chat/community/checkin`). 2026-12-11부터
///    보상이 리워드 포인트가 아니라 **게임 칩**입니다. 광고 SDK가 없는
///    웹(`kIsWeb`)에서도 적립이 되어, 웹 미리보기에서 칩 흐름을 확인할 수 있습니다.
/// 2. **보상형 광고** — 회당 5P(`POST /api/chat/community/ads/reward`). 광고는
///    Android/iOS 전용이라 `AdService.enabled`가 false인 웹에서는 버튼을 그리지 않고
///    출석으로 적립하라는 안내만 남깁니다(MISTAKES 규칙 2).
/// 3. **포인트 월 패스** — 1,000P로 30일 동안 일일 레포트를 포인트 없이 읽는 이용권
///    (`GET`/`POST /api/payments/point-pass`). **현금 결제가 아니라 포인트 차감**이며,
///    잔액이 모자라면 402 응답의 안내 문구를 그대로 보여 줍니다(MISTAKES 규칙 5-4).
///
/// 로그인하지 않은 사용자는 같은 카드에서 로그인 화면으로 안내합니다.
class PointEarnCard extends StatefulWidget {
  const PointEarnCard({super.key});

  @override
  State<PointEarnCard> createState() => _PointEarnCardState();
}

class _PointEarnCardState extends State<PointEarnCard> {
  final AdService _adService = AdService();
  final ValueNotifier<int> _adCooldown = ValueNotifier<int>(0);

  AdRewardPolicy _adPolicy = const AdRewardPolicy.fallback();
  int _adUsedPoints = 0;
  int _balance = 0;
  bool _checkedInToday = false;
  bool _checkinHeld = false;
  bool _loading = true;
  bool _checkinBusy = false;
  bool _adBusy = false;
  bool _passBusy = false;
  Map<String, dynamic>? _pass;
  String? _notice;
  DateTime? _adEarnedAt;
  Timer? _adRefreshTimer;

  AuthProvider? _auth;

  @override
  void initState() {
    super.initState();
    _refresh();
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    // 다른 화면(내 정보·머니톡)에서 로그인·로그아웃해도 카드가 같은 상태를 보도록
    // AuthProvider 변화를 따라갑니다.
    final auth = context.read<AuthProvider>();
    if (!identical(_auth, auth)) {
      _auth?.removeListener(_onAuthChanged);
      _auth = auth..addListener(_onAuthChanged);
    }
  }

  void _onAuthChanged() {
    if (mounted) _refresh();
  }

  @override
  void dispose() {
    _auth?.removeListener(_onAuthChanged);
    _adRefreshTimer?.cancel();
    _adCooldown.dispose();
    _adService.dispose();
    super.dispose();
  }

  // -------------------------------------------------------------------------
  // 데이터
  // -------------------------------------------------------------------------

  Future<http.Response?> _safeGet(String url) async {
    try {
      return await ApiHttp.get(
        Uri.parse(url),
        headers: Session.headers(),
      ).timeout(const Duration(seconds: 15));
    } catch (_) {
      return null;
    }
  }

  /// 잔액·출석 여부·월 패스·광고 정책을 한 번에 새로 읽습니다.
  ///
  /// 각 요청이 따로 실패해도 카드 전체를 잃지 않습니다(부분 갱신).
  Future<void> _refresh() async {
    if (!Session.hasToken) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _balance = 0;
        _checkedInToday = false;
        _pass = null;
      });
      return;
    }

    final responses = await Future.wait<http.Response?>([
      _safeGet(ApiConstants.communityMeEndpoint),
      _safeGet(ApiConstants.communityCheckinEndpoint),
      _safeGet(ApiConstants.pointPassEndpoint),
      _safeGet('${ApiConstants.baseUrl}/api/chat/community/ads/policy'),
      _safeGet('${ApiConstants.baseUrl}/api/chat/community/ads/status'),
    ]);
    if (!mounted) return;

    int balance = _balance;
    bool checkedIn = _checkedInToday;
    Map<String, dynamic>? pass = _pass;
    AdRewardPolicy policy = _adPolicy;
    int adUsed = _adUsedPoints;

    final me = _bodyOf(responses[0]);
    if (me != null && me['profile'] is Map) {
      final profile = Map<String, dynamic>.from(me['profile'] as Map);
      balance = (profile['points'] as num?)?.toInt() ?? balance;
    }

    final checkinBody = _bodyOf(responses[1]);
    if (checkinBody != null && checkinBody['checkin'] is Map) {
      final checkin = Map<String, dynamic>.from(checkinBody['checkin'] as Map);
      checkedIn = checkin['checked_in'] == true;
    }

    final passBody = _bodyOf(responses[2]);
    if (passBody != null && passBody.containsKey('cost')) {
      pass = passBody;
      balance = (passBody['balance'] as num?)?.toInt() ?? balance;
    }

    final policyBody = _bodyOf(responses[3]);
    if (policyBody != null) {
      policy = AdRewardPolicy.fromJson(policyBody);
    }

    final statusBody = _bodyOf(responses[4]);
    if (statusBody != null) {
      adUsed = AdRewardStatus.fromJson(statusBody).dailyUsed;
    }

    setState(() {
      _loading = false;
      _balance = balance;
      _checkedInToday = checkedIn;
      _pass = pass;
      _adPolicy = policy;
      _adUsedPoints = adUsed;
    });
  }

  Map<String, dynamic>? _bodyOf(http.Response? response) {
    if (response == null || response.statusCode != 200) return null;
    final decoded = _decode(response.bodyBytes);
    return decoded is Map<String, dynamic> ? decoded : null;
  }

  Object? _decode(List<int> bytes) {
    try {
      return jsonDecode(utf8.decode(bytes));
    } catch (_) {
      return null;
    }
  }

  String? _detailMessage(Object? decoded) {
    if (decoded is! Map) return null;
    final detail = decoded['detail'];
    if (detail is Map) return detail['message']?.toString();
    if (detail != null) return detail.toString();
    return decoded['message']?.toString();
  }

  // -------------------------------------------------------------------------
  // 출석 체크
  // -------------------------------------------------------------------------

  Future<void> _checkin() async {
    if (_checkinBusy) return;
    if (!Session.hasToken) {
      await _openLogin();
      return;
    }
    if (_checkedInToday) {
      _say('오늘은 이미 출석했습니다. 내일 다시 만나요!');
      return;
    }

    setState(() {
      _checkinBusy = true;
      _notice = null;
    });
    try {
      final response = await ApiHttp.post(
        Uri.parse(ApiConstants.communityCheckinEndpoint),
        headers: Session.headers(),
      ).timeout(const Duration(seconds: 15));
      final decoded = _decode(response.bodyBytes);
      if (!mounted) return;

      if (response.statusCode == 200 || response.statusCode == 201) {
        final checkin = decoded is Map ? decoded['checkin'] : null;
        final checkinMap = checkin is Map
            ? Map<String, dynamic>.from(checkin)
            : <String, dynamic>{};
        final awarded = (checkinMap['awarded'] as num?)?.toInt() ?? 0;
        final chipsBalance = (checkinMap['chips'] as num?)?.toInt();
        final held = checkinMap['held'] == true;
        final profile = checkinMap['profile'];
        final profilePoints = profile is Map
            ? (profile['points'] as num?)?.toInt()
            : null;
        setState(() {
          _checkedInToday = true;
          _checkinHeld = held;
          // 포인트 잔액은 그대로(출석은 칩 지급), 칩 잔액은 안내 문구에 씁니다.
          if (profilePoints != null) _balance = profilePoints;
          _notice = held
              ? '출석은 기록됐지만 이번 적립은 검토 후 지급됩니다.'
              : awarded > 0
              ? (chipsBalance != null
                    ? '출석 체크 완료! 게임 칩 +${awarded}칩 (보유 $chipsBalance칩)'
                    : '출석 체크 완료! 게임 칩 +${awarded}칩')
              : '오늘 출석을 기록했습니다.';
        });
        return;
      }

      if (response.statusCode == 409) {
        setState(() {
          _checkedInToday = true;
          _notice = '오늘은 이미 출석했습니다. 내일 다시 만나요!';
        });
        return;
      }

      setState(() {
        _notice = _detailMessage(decoded) ?? '출석 체크를 처리하지 못했습니다.';
      });
    } catch (_) {
      if (mounted) {
        setState(() => _notice = '네트워크 상태를 확인한 뒤 다시 시도해 주세요.');
      }
    } finally {
      if (mounted) setState(() => _checkinBusy = false);
    }
  }

  // -------------------------------------------------------------------------
  // 보상형 광고(모바일 전용)
  // -------------------------------------------------------------------------

  int get _adCooldownRemaining {
    final last = _adEarnedAt;
    if (last == null) return 0;
    final passed = DateTime.now().difference(last).inSeconds;
    final left = _adPolicy.cooldownSeconds - passed;
    return left > 0 ? left : 0;
  }

  void _startAdCooldown() {
    _adEarnedAt = DateTime.now();
    _adRefreshTimer?.cancel();
    _adCooldown.value = _adPolicy.cooldownSeconds;
    _adRefreshTimer = Timer.periodic(const Duration(seconds: 1), (timer) {
      if (!mounted) {
        timer.cancel();
        return;
      }
      final left = _adCooldownRemaining;
      _adCooldown.value = left;
      if (left <= 0) timer.cancel();
    });
  }

  Future<void> _watchRewardAd() async {
    if (_adBusy) return;
    if (!Session.hasToken) {
      await _openLogin();
      return;
    }
    final cooldown = _adCooldownRemaining;
    if (cooldown > 0) {
      _say('광고 적립은 $cooldown초 후에 다시 가능합니다.');
      return;
    }
    if (_adUsedPoints >= _adPolicy.dailyCapPoints) {
      _say(
        '오늘 광고 포인트(${_adPolicy.dailyLimit}회·${_adPolicy.dailyCapPoints}P)는 모두 받았습니다.',
      );
      return;
    }

    setState(() => _adBusy = true);
    final adUnitId = AdConfig.rewardedAdUnitId;
    try {
      final ad = await _adService.loadRewardedAd(adUnitId);
      if (!mounted) return;
      if (ad == null) {
        setState(() {
          _notice = AdService.enabled
              ? '지금은 광고를 불러올 수 없습니다. 잠시 후 다시 시도해 주세요.'
              : '웹에서는 광고를 틀 수 없습니다. 출석 체크로 적립해 주세요.';
        });
        return;
      }
      final earned = await _adService.showRewardedAd(ad);
      if (!mounted) return;
      if (!earned) {
        setState(() {
          _notice = '광고를 끝까지 보지 않아 포인트가 적립되지 않았습니다.';
        });
        return;
      }
      await _submitAdReward(adUnitId);
    } catch (_) {
      if (mounted) {
        setState(() {
          _notice = '광고 적립을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.';
        });
      }
    } finally {
      if (mounted) setState(() => _adBusy = false);
      unawaited(_adService.loadRewardedAd(adUnitId));
    }
  }

  Future<void> _submitAdReward(String adUnitId) async {
    final response = await ApiHttp.post(
      Uri.parse('${ApiConstants.baseUrl}/api/chat/community/ads/reward'),
      headers: Session.headers(json: true),
      body: jsonEncode({'ad_session': newAdSessionId(), 'ad_unit': adUnitId}),
    ).timeout(const Duration(seconds: 15));
    final decoded = _decode(response.bodyBytes);
    if (!mounted) return;

    if (response.statusCode == 200 && decoded is Map) {
      final claim = AdRewardClaim.fromJson(Map<String, dynamic>.from(decoded));
      setState(() {
        _startAdCooldown();
        _adUsedPoints = claim.dailyUsed;
        final balance = claim.balance;
        if (balance != null) _balance = balance;
        _notice = claim.feedbackText(_adPolicy);
      });
      return;
    }

    if (response.statusCode == 429) {
      setState(_startAdCooldown);
    }
    setState(() {
      _notice =
          _detailMessage(decoded) ??
          '광고 적립을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.';
    });
  }

  // -------------------------------------------------------------------------
  // 포인트 월 패스 (포인트 차감 · 현금 결제 아님)
  // -------------------------------------------------------------------------

  Future<void> _buyPass() async {
    if (_passBusy) return;
    if (!Session.hasToken) {
      await _openLogin();
      return;
    }

    setState(() {
      _passBusy = true;
      _notice = null;
    });
    try {
      final response = await ApiHttp.post(
        Uri.parse(ApiConstants.pointPassEndpoint),
        headers: Session.headers(json: true),
      ).timeout(const Duration(seconds: 20));
      final decoded = _decode(response.bodyBytes);
      if (!mounted) return;

      if (response.statusCode == 200 && decoded is Map) {
        final body = Map<String, dynamic>.from(decoded);
        final pass = body['pass'];
        final charged = (body['charged'] as num?)?.toInt() ?? 0;
        final already = body['status']?.toString() == 'already_active';
        setState(() {
          if (pass is Map) _pass = Map<String, dynamic>.from(pass);
          final balance = _pass?['balance'];
          if (balance is num) _balance = balance.toInt();
          _notice = already
              ? '이미 이용 중인 패스입니다. 남은 기간이 그대로 유지됩니다.'
              : charged > 0
              ? '포인트 ${charged}P로 30일 패스를 열었습니다. 이제 일일 레포트를 포인트 없이 읽을 수 있습니다.'
              : '월 패스가 적용되었습니다.';
        });
        return;
      }

      if (response.statusCode == 402) {
        final detail = decoded is Map ? decoded['detail'] : null;
        final shortage = detail is Map
            ? (detail['shortage'] as num?)?.toInt()
            : null;
        final suffix = (shortage != null && shortage > 0)
            ? ' ${shortage}P 더 모아 주세요.'
            : '';
        setState(() {
          _notice = _detailMessage(decoded) ?? '포인트가 부족합니다.$suffix';
        });
        return;
      }

      if (response.statusCode == 404) {
        // 1순위 서버(사무실 PC)가 아직 새 백엔드를 받지 않았을 때 나옵니다
        // (docs/MISTAKES.md 규칙 3: 새 API는 두 서버 모두에 반영해야 합니다).
        setState(() {
          _notice = '포인트 월 패스가 서버에 아직 반영되지 않았습니다. 서버 업데이트 후 다시 시도해 주세요.';
        });
        return;
      }
      setState(() {
        _notice = _detailMessage(decoded) ?? '월 패스를 열지 못했습니다.';
      });
    } catch (_) {
      if (mounted) {
        setState(() => _notice = '네트워크 상태를 확인한 뒤 다시 시도해 주세요.');
      }
    } finally {
      if (mounted) setState(() => _passBusy = false);
    }
  }

  // -------------------------------------------------------------------------
  // 공통
  // -------------------------------------------------------------------------

  Future<void> _openLogin() async {
    await Navigator.of(
      context,
    ).push<bool>(MaterialPageRoute(builder: (_) => const LoginScreen()));
    if (!mounted) return;
    await _refresh();
  }

  void _say(String message) {
    if (!mounted) return;
    ScaffoldMessenger.of(
      context,
    ).showSnackBar(SnackBar(content: Text(message)));
  }

  String get _passLabel {
    final pass = _pass;
    if (pass == null) return '${_costLabel(_passCost)}P / 30일';
    final daysLeft = (pass['days_left'] as num?)?.toInt() ?? 0;
    if (pass['active'] == true) {
      return '이용 중 · $daysLeft일 남음';
    }
    final cost = (pass['cost'] as num?)?.toInt() ?? _passCost;
    final days = (pass['days'] as num?)?.toInt() ?? 30;
    return '${_costLabel(cost)}P / ${days}일';
  }

  /// 금액 표시 — 1000 → `1,000` (월 패스 1,000P처럼 네 자리 값을 읽기 쉽게).
  String _costLabel(int value) {
    final digits = value.abs().toString();
    final buffer = StringBuffer(value < 0 ? '-' : '');
    for (var i = 0; i < digits.length; i++) {
      if (i > 0 && (digits.length - i) % 3 == 0) buffer.write(',');
      buffer.write(digits[i]);
    }
    return buffer.toString();
  }

  int get _passCost => (_pass?['cost'] as num?)?.toInt() ?? 1000;

  int get _passDays => (_pass?['days'] as num?)?.toInt() ?? 30;

  @override
  Widget build(BuildContext context) {
    final loggedIn = context.watch<AuthProvider>().isAuthenticated;
    final pass = _pass;
    final passActive = pass?['active'] == true;

    return AppCard(
      key: const Key('home-point-earn-card'),
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 14),
      borderColor: AppColors.amber.withValues(alpha: 0.28),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                width: 40,
                height: 40,
                alignment: Alignment.center,
                decoration: BoxDecoration(
                  color: AppColors.amberSoft,
                  borderRadius: BorderRadius.circular(13),
                ),
                child: const Icon(
                  Icons.savings_rounded,
                  color: AppColors.amber,
                  size: 21,
                ),
              ),
              const SizedBox(width: 10),
              const Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '머니 포인트 모으기',
                      style: TextStyle(
                        color: AppColors.ink,
                        fontWeight: FontWeight.w900,
                        fontSize: 14,
                      ),
                    ),
                    SizedBox(height: 2),
                    Text(
                      '출석·광고로 모아 일일 레포트를 엽니다',
                      style: TextStyle(color: AppColors.ink3, fontSize: 11),
                    ),
                  ],
                ),
              ),
              if (!loggedIn)
                TextButton(
                  key: const Key('home-point-earn-login-button'),
                  onPressed: _openLogin,
                  child: const Text('로그인'),
                )
              else
                Text(
                  '$_balance P',
                  style: const TextStyle(
                    color: AppColors.amber,
                    fontWeight: FontWeight.w900,
                    fontSize: 16,
                  ),
                ),
            ],
          ),
          const SizedBox(height: 12),
          if (!loggedIn)
            SizedBox(
              width: double.infinity,
              child: FilledButton.icon(
                key: const Key('home-point-earn-cta-button'),
                onPressed: _openLogin,
                icon: const Icon(Icons.key_rounded, size: 18),
                label: const Text('로그인하고 포인트 받기'),
              ),
            )
          else ...[
            Row(
              children: [
                Expanded(
                  child: FilledButton.icon(
                    key: const Key('home-checkin-button'),
                    onPressed: _checkinBusy
                        ? null
                        : (_checkedInToday ? null : _checkin),
                    style: FilledButton.styleFrom(
                      backgroundColor: _checkedInToday
                          ? AppColors.tealSoft
                          : AppColors.primary,
                      foregroundColor: _checkedInToday
                          ? AppColors.teal
                          : Colors.white,
                      padding: const EdgeInsets.symmetric(vertical: 12),
                    ),
                    icon: _checkinBusy
                        ? const SizedBox(
                            width: 15,
                            height: 15,
                            child: CircularProgressIndicator(
                              strokeWidth: 2,
                              color: Colors.white,
                            ),
                          )
                        : Icon(
                            _checkedInToday
                                ? Icons.check_circle_rounded
                                : Icons.today_rounded,
                            size: 17,
                          ),
                    label: Text(
                      _checkinBusy
                          ? '출석 처리 중…'
                          : _checkedInToday
                          ? '오늘 출석 완료'
                          : '출석 체크 +10칩',
                      style: const TextStyle(
                        fontWeight: FontWeight.w900,
                        fontSize: 13,
                      ),
                    ),
                  ),
                ),
                if (AdService.enabled) ...[
                  const SizedBox(width: 8),
                  Expanded(
                    child: OutlinedButton.icon(
                      key: const Key('home-reward-ad-button'),
                      onPressed: _adBusy ? null : _watchRewardAd,
                      style: OutlinedButton.styleFrom(
                        padding: const EdgeInsets.symmetric(vertical: 12),
                      ),
                      icon: _adBusy
                          ? const SizedBox(
                              width: 15,
                              height: 15,
                              child: CircularProgressIndicator(
                                strokeWidth: 2,
                              ),
                            )
                          : const Icon(Icons.play_arrow_rounded, size: 17),
                      label: Text(
                        _adBusy ? '광고 준비 중…' : '광고 +${_adPolicy.rewardPoints}P',
                        style: const TextStyle(
                          fontWeight: FontWeight.w800,
                          fontSize: 13,
                        ),
                      ),
                    ),
                  ),
                ],
              ],
            ),
            const SizedBox(height: 6),
            ValueListenableBuilder<int>(
              valueListenable: _adCooldown,
              builder: (context, cooldownLeft, _) {
                final text = cooldownLeft > 0
                    ? '다음 광고 적립까지 $cooldownLeft초 · 오늘 광고 ${_adUsedPoints}P/${_adPolicy.dailyCapPoints}P'
                    : _checkinHeld
                    ? '이번 출석 적립은 검토 후 지급됩니다.'
                    : AdService.enabled
                    ? '출석은 하루 1회 10칩 · 광고는 회당 ${_adPolicy.rewardPoints}P(하루 ${_adPolicy.dailyCapPoints}P)입니다.'
                    : '웹에서는 광고를 틀 수 없습니다. 출석 체크로 적립해 주세요.';
                return Text(
                  text,
                  style: const TextStyle(color: AppColors.ink3, fontSize: 10),
                );
              },
            ),
          ],
          const SizedBox(height: 12),
          const Divider(height: 1, color: AppColors.border),
          const SizedBox(height: 10),
          Row(
            children: [
              const Icon(
                Icons.local_activity_rounded,
                color: AppColors.violet,
                size: 18,
              ),
              const SizedBox(width: 7),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text(
                      '포인트 월 패스',
                      style: TextStyle(
                        color: AppColors.ink,
                        fontWeight: FontWeight.w800,
                        fontSize: 12.5,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      loggedIn
                          ? '$_passLabel · 일일 레포트 30일 열람'
                          : '${_costLabel(_passCost)}P로 30일 열람 · 현금 결제 아님',
                      style: const TextStyle(
                        color: AppColors.ink3,
                        fontSize: 10.5,
                      ),
                    ),
                  ],
                ),
              ),
              AppPill(
                label: passActive ? '사용 중' : '${_costLabel(_passCost)}P',
                color: passActive ? AppColors.teal : AppColors.violet,
                icon: passActive
                    ? Icons.verified_rounded
                    : Icons.lock_open_rounded,
              ),
            ],
          ),
          const SizedBox(height: 8),
          SizedBox(
            width: double.infinity,
            child: OutlinedButton(
              key: const Key('home-point-pass-button'),
              onPressed: _passBusy ? null : (loggedIn ? _buyPass : _openLogin),
              style: OutlinedButton.styleFrom(
                foregroundColor: AppColors.violet,
                side: BorderSide(
                  color: AppColors.violet.withValues(alpha: 0.35),
                ),
                padding: const EdgeInsets.symmetric(vertical: 11),
              ),
              child: Text(
                _passBusy
                    ? '처리 중…'
                    : passActive
                    ? '$_passDays일 연장 (포인트 ${_costLabel(_passCost)}P)'
                    : '포인트 ${_costLabel(_passCost)}P로 $_passDays일 열기',
                style: const TextStyle(
                  fontWeight: FontWeight.w800,
                  fontSize: 12.5,
                ),
              ),
            ),
          ),
          const SizedBox(height: 4),
          const Text(
            '포인트는 출석·광고로만 적립되며 현금으로 사고팔 수 없습니다. 패스는 포인트를 차감해 기간을 얻는 이용권입니다.',
            style: TextStyle(
              color: AppColors.inkDisabled,
              fontSize: 9.5,
              height: 1.45,
            ),
          ),
          if (_notice != null) ...[
            const SizedBox(height: 8),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: AppColors.primarySoft,
                borderRadius: BorderRadius.circular(10),
              ),
              child: Text(
                _notice!,
                style: const TextStyle(
                  color: AppColors.primaryDark,
                  fontSize: 11,
                  height: 1.4,
                ),
              ),
            ),
          ],
          if (_loading) ...[
            const SizedBox(height: 8),
            const LinearProgressIndicator(minHeight: 2),
          ],
        ],
      ),
    );
  }
}
