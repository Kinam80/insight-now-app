import 'dart:async';
import 'dart:convert';
import 'dart:math';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import '../auth_provider.dart';
import '../constants/ad_config.dart';
import '../constants/api_constants.dart';
import '../models/ad_reward.dart';
import '../screens/arena_screen.dart';
import '../screens/blackjack_screen.dart';
import '../screens/diceduel_screen.dart';
import '../screens/highlow_screen.dart';
import '../screens/legal_info_screen.dart';
import '../screens/login_screen.dart';
import '../screens/oddeven_screen.dart';
import '../services/ad_service.dart';
import '../services/api_http.dart';
import '../services/session.dart';
import '../widgets/bet_controls.dart';

class CommunityTab extends StatefulWidget {
  const CommunityTab({super.key});

  @override
  State<CommunityTab> createState() => _CommunityTabState();
}

class _CommunityTabState extends State<CommunityTab>
    with SingleTickerProviderStateMixin, WidgetsBindingObserver {
  static const _background = Color(0xFF071221);
  static const _surface = Color(0xFF10233B);
  static const _gold = Color(0xFFF6C85F);
  static const _mint = Color(0xFF4FD1C5);

  late Future<_CommunitySnapshot> _snapshot;
  final TextEditingController _liveInput = TextEditingController();
  Timer? _refreshTimer;
  Timer? _heartbeatTimer;
  WebSocketChannel? _liveChannel;
  StreamSubscription<dynamic>? _liveSubscription;
  String _filter = 'all';
  String _nickname = '투자러';
  bool _liveConnected = false;
  int _onlineCount = 0;
  List<_LiveMessage> _liveMessages = const [];
  _CommunityProfile _profile = const _CommunityProfile.empty();
  int _chipBalance = 0;
  String? _honorTitle;
  String? _honorFrame;
  late final AdService _adService;
  AdRewardPolicy _adPolicy = const AdRewardPolicy.fallback();
  int _adUsedPoints = 0;
  DateTime? _adEarnedAt;
  bool _adBusy = false;
  final ValueNotifier<int> _adCooldown = ValueNotifier<int>(0);
  Timer? _adCooldownTimer;
  AuthProvider? _auth;

  /// 지금 로그인한 계정이 있는지. 게스트면 포인트·칩 대신 로그인 안내를 보입니다.
  bool get _isLoggedIn => _auth?.isAuthenticated ?? false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _adService = AdService();
    _snapshot = _fetchFeed();
    _initializeLiveLounge();
    _loadAdPolicy();
    _refreshTimer = Timer.periodic(const Duration(seconds: 45), (_) {
      if (mounted) _reload(silent: true);
    });
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final auth = context.read<AuthProvider>();
    if (!identical(_auth, auth)) {
      _auth?.removeListener(_onAuthChanged);
      _auth = auth..addListener(_onAuthChanged);
    }
  }

  void _onAuthChanged() {
    if (!mounted) return;
    _loadIdentity();
    if (_isLoggedIn) {
      // 로그인하면 라운지 WebSocket을 토큰과 함께 새로 연결합니다.
      _connectLiveLounge();
    } else {
      _heartbeatTimer?.cancel();
      _liveSubscription?.cancel();
      _liveChannel?.sink.close();
      _liveChannel = null;
      _liveSubscription = null;
      if (_liveConnected) setState(() => _liveConnected = false);
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && mounted) {
      _loadIdentity();
    }
  }

  @override
  void dispose() {
    _auth?.removeListener(_onAuthChanged);
    WidgetsBinding.instance.removeObserver(this);
    _refreshTimer?.cancel();
    _heartbeatTimer?.cancel();
    _liveSubscription?.cancel();
    _liveChannel?.sink.close();
    _liveInput.dispose();
    _adService.dispose();
    _adCooldownTimer?.cancel();
    _adCooldown.dispose();
    super.dispose();
  }

  Future<_CommunitySnapshot> _fetchFeed() async {
    final response = await ApiHttp
        .get(
          Uri.parse('${ApiConstants.baseUrl}/api/chat/community/feed?limit=40'),
          headers: Session.headers(),
        )
        .timeout(const Duration(seconds: 18));
    if (response.statusCode != 200) {
      throw Exception('커뮤니티 피드를 불러오지 못했습니다.');
    }
    final body = jsonDecode(utf8.decode(response.bodyBytes));
    if (body is! Map<String, dynamic>) {
      throw Exception('커뮤니티 응답 형식이 올바르지 않습니다.');
    }
    return _CommunitySnapshot.fromJson(body);
  }

  Future<void> _initializeLiveLounge() async {
    final preferences = await SharedPreferences.getInstance();
    final savedNickname = preferences.getString('moneytalk_nickname');
    if (savedNickname != null && savedNickname.length >= 2) {
      _nickname = savedNickname;
    }
    // 서버가 확인한 내 계정 닉네임·포인트를 먼저 읽고, 실패하면 저장된 닉네임을 씁니다.
    await Future.wait([_loadIdentity(), _loadLiveHistory()]);
    _connectLiveLounge();
  }

  /// 로그인 토큰 기준의 내 프로필(닉네임·포인트)을 읽습니다.
  /// 로그인하지 않은 게스트는 서버에 묻지 않고 비로그인 상태로 표시합니다.
  Future<void> _loadIdentity() async {
    if (!mounted) return;
    if (!_isLoggedIn) {
      setState(() {
        _profile = const _CommunityProfile.empty();
        _chipBalance = 0;
        _honorTitle = null;
        _honorFrame = null;
      });
      return;
    }
    try {
      final response = await ApiHttp
          .get(
            Uri.parse('${ApiConstants.baseUrl}/api/chat/community/me'),
            headers: Session.headers(),
          )
          .timeout(const Duration(seconds: 15));
      if (response.statusCode == 401) {
        // 저장된 세션이 이미 끝났으면 게스트로 돌아갑니다(가짜 로그인 상태 방지).
        await _auth?.handleUnauthorized();
        return;
      }
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      if (response.statusCode == 200 && body is Map && body['profile'] is Map) {
        final serverNickname = (body['nickname'] ?? '').toString().trim();
        final chips = body['chips'];
        final honor = body['honor'];
        if (mounted) {
          setState(() {
            if (serverNickname.length >= 2) _nickname = serverNickname;
            _profile = _CommunityProfile.fromJson(
              Map<String, dynamic>.from(body['profile'] as Map),
            );
            if (chips is Map) {
              _chipBalance =
                  (chips['balance'] as num?)?.toInt() ?? _chipBalance;
            }
            if (honor is Map) {
              final title = honor['title'];
              final frame = honor['frame'];
              _honorTitle = title is Map ? title['name']?.toString() : null;
              _honorFrame = frame is Map ? frame['name']?.toString() : null;
            }
          });
        }
        if (serverNickname.length >= 2) {
          final preferences = await SharedPreferences.getInstance();
          await preferences.setString('moneytalk_nickname', serverNickname);
        }
      }
    } catch (_) {
      // 네트워크 오류 시 저장된 닉네임과 기존 프로필을 그대로 사용합니다.
    }
  }

  Future<void> _saveNickname(String nickname) async {
    final clean = nickname.trim();
    if (clean.length < 2) return;
    try {
      final response = await ApiHttp
          .patch(
            Uri.parse('${ApiConstants.baseUrl}/api/chat/community/me'),
            headers: Session.headers(json: true),
            body: jsonEncode({'nickname': clean}),
          )
          .timeout(const Duration(seconds: 15));
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      if (response.statusCode < 300 && body is Map && body['profile'] is Map) {
        if (!mounted) return;
        setState(() {
          _nickname = (body['nickname'] ?? clean).toString();
          _profile = _CommunityProfile.fromJson(
            Map<String, dynamic>.from(body['profile'] as Map),
          );
        });
      }
    } catch (_) {
      // 서버 저장에 실패해도 화면 표시는 유지합니다.
      if (mounted) setState(() => _nickname = clean);
    }
    final preferences = await SharedPreferences.getInstance();
    await preferences.setString('moneytalk_nickname', clean);
  }

  Future<void> _loadProfile() async {
    try {
      final response = await ApiHttp
          .get(
            Uri.parse(
              '${ApiConstants.baseUrl}/api/chat/community/profile/${Uri.encodeComponent(_nickname)}',
            ),
            headers: Session.headers(),
          )
          .timeout(const Duration(seconds: 15));
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      if (response.statusCode == 200 && body is Map && body['profile'] is Map) {
        if (mounted) {
          setState(
            () => _profile = _CommunityProfile.fromJson(
              Map<String, dynamic>.from(body['profile'] as Map),
            ),
          );
        }
      }
    } catch (_) {
      // 포인트 카드 오류가 실시간 라운지 이용을 막지 않도록 조용히 재시도합니다.
    }
  }

  /// 보상형 광고 정책(1회 5P·30초 간격·하루 25P)과 오늘 사용량을 서버에서 읽습니다.
  Future<void> _loadAdPolicy() async {
    await Future.wait([_fetchAdPolicy(), _fetchAdStatus()]);
  }

  Future<void> _fetchAdPolicy() async {
    try {
      final response = await ApiHttp
          .get(
            Uri.parse('${ApiConstants.baseUrl}/api/chat/community/ads/policy'),
            headers: Session.headers(),
          )
          .timeout(const Duration(seconds: 12));
      if (response.statusCode != 200) return;
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      if (body is! Map) return;
      if (mounted) {
        setState(
          () => _adPolicy = AdRewardPolicy.fromJson(
            Map<String, dynamic>.from(body),
          ),
        );
      }
    } catch (_) {
      // 정책을 못 읽어도 기본값으로 광고 버튼은 그대로 쓸 수 있게 둡니다.
    }
  }

  /// 오늘 광고로 받은 포인트를 읽어 남은 한도를 미리 맞춥니다.
  Future<void> _fetchAdStatus() async {
    if (!Session.hasToken) return;
    try {
      final response = await ApiHttp
          .get(
            Uri.parse('${ApiConstants.baseUrl}/api/chat/community/ads/status'),
            headers: Session.headers(),
          )
          .timeout(const Duration(seconds: 12));
      if (response.statusCode != 200) return;
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      if (body is! Map) return;
      final status = AdRewardStatus.fromJson(
        Map<String, dynamic>.from(body),
      );
      if (mounted) {
        setState(() => _adUsedPoints = status.dailyUsed);
      }
    } catch (_) {
      // 사용량을 못 읽으면 0에서 시작합니다(서버가 한도를 다시 검사합니다).
    }
  }

  int get _adCooldownRemaining {
    final last = _adEarnedAt;
    if (last == null) return 0;
    final passed = DateTime.now().difference(last).inSeconds;
    final left = _adPolicy.cooldownSeconds - passed;
    return left > 0 ? left : 0;
  }

  /// 적립 직후부터 남은 쿨다운을 1초마다 버튼 아래 안내에 다시 그립니다.
  void _startAdCooldown() {
    _adEarnedAt = DateTime.now();
    _adCooldownTimer?.cancel();
    _adCooldown.value = _adPolicy.cooldownSeconds;
    _adCooldownTimer = Timer.periodic(const Duration(seconds: 1), (timer) {
      if (!mounted) {
        timer.cancel();
        return;
      }
      final left = _adCooldownRemaining;
      _adCooldown.value = left;
      if (left <= 0) timer.cancel();
    });
  }

  /// 📺 보상형 광고 1편을 틀고, 끝까지 보면 서버에 적립을 요청합니다.
  Future<void> _watchRewardAd() async {
    if (_adBusy) return;
    if (!Session.hasToken) {
      await _openLogin();
      return;
    }
    final cooldown = _adCooldownRemaining;
    if (cooldown > 0) {
      _showMessage('광고 적립은 $cooldown초 후에 다시 가능합니다.');
      return;
    }
    if (_adUsedPoints >= _adPolicy.dailyCapPoints) {
      _showMessage(
        '오늘 광고 포인트(${_adPolicy.dailyLimit}회·${_adPolicy.dailyCapPoints}P)는 모두 받았습니다. 내일 다시 만나요!',
      );
      return;
    }

    setState(() => _adBusy = true);
    final adUnitId = AdConfig.rewardedAdUnitId;
    try {
      final ad = await _adService.loadRewardedAd(adUnitId);
      if (!mounted) return;
      if (ad == null) {
        _showMessage('지금은 광고를 불러올 수 없습니다. 잠시 후 다시 시도해 주세요.');
        return;
      }
      final earned = await _adService.showRewardedAd(ad);
      if (!mounted) return;
      if (!earned) {
        _showMessage('광고를 끝까지 보지 않아 포인트가 적립되지 않았습니다.');
        return;
      }
      await _submitAdReward(adUnitId);
    } catch (_) {
      if (mounted) {
        _showMessage('광고 적립을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.');
      }
    } finally {
      if (mounted) {
        setState(() => _adBusy = false);
      }
      // 다음 광고를 미리 받아 둡니다.
      unawaited(_adService.loadRewardedAd(adUnitId));
    }
  }

  /// 서버에 광고 시청 완료를 알리고 잔액·한도를 갱신합니다.
  Future<void> _submitAdReward(String adUnitId) async {
    final response = await ApiHttp
        .post(
          Uri.parse('${ApiConstants.baseUrl}/api/chat/community/ads/reward'),
          headers: Session.headers(json: true),
          body: jsonEncode({
            'ad_session': newAdSessionId(),
            'ad_unit': adUnitId,
          }),
        )
        .timeout(const Duration(seconds: 15));
    final body = jsonDecode(utf8.decode(response.bodyBytes));
    if (!mounted) return;

    if (response.statusCode == 200 && body is Map) {
      final claim = AdRewardClaim.fromJson(Map<String, dynamic>.from(body));
      setState(() {
        _startAdCooldown();
        _adUsedPoints = claim.dailyUsed;
        final profile = claim.profile;
        if (profile != null) {
          _profile = _CommunityProfile.fromJson(profile);
        }
      });
      _showMessage(claim.feedbackText(_adPolicy));
      return;
    }

    final detail = body is Map ? body['detail']?.toString() : null;
    if (response.statusCode == 429) {
      // 서버가 쿨다운을 걸었으면 지금부터 다시 세도록 맞춰 둡니다.
      setState(_startAdCooldown);
      _showMessage(
        detail ?? '광고 적립은 ${_adPolicy.cooldownSeconds}초 간격으로 가능합니다.',
      );
      return;
    }
    _showMessage(detail ?? '광고 적립을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.');
  }

  Future<void> _loadLiveHistory() async {
    try {
      final response = await ApiHttp
          .get(
            Uri.parse(
              '${ApiConstants.baseUrl}/api/chat/community/live/messages?limit=50',
            ),
            headers: Session.headers(),
          )
          .timeout(const Duration(seconds: 15));
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      if (response.statusCode == 200 && body is Map) {
        final rawMessages = body['messages'];
        if (mounted && rawMessages is List) {
          setState(() {
            _liveMessages = rawMessages
                .whereType<Map>()
                .map(
                  (item) =>
                      _LiveMessage.fromJson(Map<String, dynamic>.from(item)),
                )
                .toList();
            _onlineCount =
                (body['online_count'] as num?)?.toInt() ?? _onlineCount;
          });
        }
      }
    } catch (_) {
      // 연결되면 WebSocket 초기 메시지로 다시 복원됩니다.
    }
  }

  Uri get _liveSocketUri {
    final base = Uri.parse(ApiConstants.baseUrl);
    return base.replace(
      scheme: base.scheme == 'https' ? 'wss' : 'ws',
      path: '/api/chat/community/live',
      query: Session.queryToken.isEmpty ? null : Session.queryToken,
    );
  }

  void _connectLiveLounge() {
    _heartbeatTimer?.cancel();
    _liveSubscription?.cancel();
    _liveChannel?.sink.close();
    if (!_isLoggedIn) {
      // 게스트는 라운지 WebSocket을 열지 않습니다(서버가 토큰 없으면 4401로 닫음).
      _liveChannel = null;
      _liveSubscription = null;
      if (mounted && _liveConnected) setState(() => _liveConnected = false);
      return;
    }
    try {
      final channel = WebSocketChannel.connect(_liveSocketUri);
      _liveChannel = channel;
      _liveSubscription = channel.stream.listen(
        _handleLiveEvent,
        onError: (_) => _handleLiveDisconnect(),
        onDone: _handleLiveDisconnect,
      );
    } catch (_) {
      _scheduleReconnect();
    }
  }

  void _handleLiveEvent(dynamic rawEvent) {
    try {
      final event = jsonDecode(rawEvent.toString());
      if (event is! Map) return;
      final type = event['type']?.toString();
      if (type == 'connected') {
        final rawMessages = event['messages'];
        if (mounted) {
          setState(() {
            _liveConnected = true;
            _onlineCount = (event['online_count'] as num?)?.toInt() ?? 0;
            _liveMessages = rawMessages is List
                ? rawMessages
                      .whereType<Map>()
                      .map(
                        (item) => _LiveMessage.fromJson(
                          Map<String, dynamic>.from(item),
                        ),
                      )
                      .toList()
                : _liveMessages;
          });
        }
        _heartbeatTimer = Timer.periodic(const Duration(seconds: 25), (_) {
          _liveChannel?.sink.add(jsonEncode({'type': 'ping'}));
        });
      } else if (type == 'live_message' && event['message'] is Map) {
        final message = _LiveMessage.fromJson(
          Map<String, dynamic>.from(event['message'] as Map),
        );
        if (mounted) {
          setState(() {
            _liveMessages = [
              ..._liveMessages.where((item) => item.id != message.id),
              message,
            ];
            _onlineCount =
                (event['online_count'] as num?)?.toInt() ?? _onlineCount;
          });
        }
        if (message.nickname == _nickname) {
          _loadProfile();
          if (message.rewardPoints > 0 && mounted) {
            _showMessage(
              '머니 포인트 +${message.rewardPoints}P · ${message.profile.title}',
            );
          }
        }
      } else if (type == 'presence') {
        if (mounted) {
          setState(
            () => _onlineCount = (event['online_count'] as num?)?.toInt() ?? 0,
          );
        }
      } else if (type == 'error' && mounted) {
        _showMessage(event['message']?.toString() ?? '라운지 메시지를 전송하지 못했습니다.');
      }
    } catch (_) {
      // 형식이 맞지 않는 네트워크 이벤트는 무시합니다.
    }
  }

  void _handleLiveDisconnect() {
    _heartbeatTimer?.cancel();
    if (mounted) setState(() => _liveConnected = false);
    // 게스트는 재연결을 시도하지 않습니다(열어도 서버가 4401로 닫습니다).
    if (_isLoggedIn) _scheduleReconnect();
  }

  void _scheduleReconnect() {
    if (!mounted || !_isLoggedIn) return;
    Timer(const Duration(seconds: 4), () {
      if (mounted && !_liveConnected) _connectLiveLounge();
    });
  }

  Future<void> _sendLiveMessage() async {
    if (!await _ensureLoggedIn() || !mounted) return;
    final body = _liveInput.text.trim();
    if (body.isEmpty) return;
    _liveInput.clear();
    final payload = {'type': 'send', 'nickname': _nickname, 'body': body};
    if (_liveConnected && _liveChannel != null) {
      _liveChannel!.sink.add(jsonEncode(payload));
      return;
    }
    try {
      final response = await ApiHttp
          .post(
            Uri.parse(
              '${ApiConstants.baseUrl}/api/chat/community/live/messages',
            ),
            headers: Session.headers(json: true),
            body: jsonEncode({'nickname': _nickname, 'body': body}),
          )
          .timeout(const Duration(seconds: 15));
      if (response.statusCode >= 300) throw Exception();
      final decoded = jsonDecode(utf8.decode(response.bodyBytes));
      final reward = decoded is Map && decoded['message'] is Map
          ? (decoded['message'] as Map)['reward']
          : null;
      final awarded = reward is Map
          ? (reward['awarded'] as num?)?.toInt() ?? 0
          : 0;
      if (awarded > 0 && mounted) {
        _showMessage('머니 포인트 +${awarded}P · 실시간 라운지 참여');
      }
      await _loadLiveHistory();
      await _loadProfile();
    } catch (_) {
      if (mounted) _showMessage('실시간 라운지에 메시지를 보내지 못했습니다.');
    }
  }

  Future<void> _reload({bool silent = false}) async {
    if (!mounted) return;
    await _loadIdentity();
    if (!mounted) return;
    setState(() => _snapshot = _fetchFeed());
    try {
      await _snapshot;
    } catch (_) {
      if (!silent && mounted) {
        _showMessage('새로운 글을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.');
      }
    }
  }

  Future<void> _react(_CommunityPost post, String reaction) async {
    if (!await _ensureLoggedIn() || !mounted) return;
    final nickname = await _askNickname();
    if (nickname == null) return;
    try {
      final response = await ApiHttp
          .post(
            Uri.parse('${ApiConstants.baseUrl}/api/chat/community/reactions'),
            headers: Session.headers(json: true),
            body: jsonEncode({
              'nickname': nickname,
              'post_id': post.id,
              'reaction': reaction,
            }),
          )
          .timeout(const Duration(seconds: 18));
      if (response.statusCode >= 300) throw Exception();
      await _reload(silent: true);
    } catch (_) {
      if (mounted) _showMessage('반응을 남기지 못했습니다.');
    }
  }

  Future<void> _openDiscussion(_CommunityPost post) async {
    if (!await _ensureLoggedIn() || !mounted) return;
    final updated = await showModalBottomSheet<Map<String, dynamic>>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (_) => _DiscussionSheet(post: post, initialNickname: _nickname),
    );
    if (updated != null) {
      await _saveNickname(updated['nickname']?.toString() ?? _nickname);
      await _reload(silent: true);
      _showReward(updated['reward']);
    }
  }

  Future<void> _openComposer({String initialKind = 'proof'}) async {
    if (!await _ensureLoggedIn() || !mounted) return;
    final posted = await showModalBottomSheet<Map<String, dynamic>>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (_) =>
          _ComposerSheet(initialKind: initialKind, initialNickname: _nickname),
    );
    if (posted != null) {
      await _saveNickname(posted['nickname']?.toString() ?? _nickname);
      await _reload(silent: true);
      _showReward(posted['reward']);
      final bonus = (posted['chip_bonus'] as num?)?.toInt() ?? 0;
      if (bonus > 0) {
        _showMessage('수익 자랑 보너스 칩 $bonus개를 받았습니다.');
      }
      if (posted['chip_bonus'] != null) {
        await _loadIdentity();
      }
    }
  }

  void _showReward(dynamic reward) {
    if (reward is! Map) return;
    final awarded = (reward['awarded'] as num?)?.toInt() ?? 0;
    if (awarded <= 0) return;
    final title = reward['title']?.toString() ?? '새싹 개미';
    _showMessage('머니 포인트 +${awarded}P · $title');
  }

  Future<String?> _askNickname() async {
    final controller = TextEditingController(text: _nickname);
    final nickname = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        backgroundColor: _surface,
        title: const Text('표시 이름', style: TextStyle(color: Colors.white)),
        content: TextField(
          controller: controller,
          maxLength: 18,
          autofocus: true,
          style: const TextStyle(color: Colors.white),
          decoration: const InputDecoration(
            hintText: '예: 상승장_사령관',
            hintStyle: TextStyle(color: Colors.white38),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('취소'),
          ),
          FilledButton(
            onPressed: () async {
              final nickname = controller.text.trim();
              await _saveNickname(nickname);
              if (context.mounted) Navigator.pop(context, nickname);
            },
            child: const Text('확인'),
          ),
        ],
      ),
    );
    return nickname == null || nickname.length < 2 ? null : nickname;
  }

  void _showMessage(String text) {
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));
  }

  /// 로그인 화면을 열고, 돌아오면 내 프로필을 다시 읽습니다.
  Future<void> _openLogin() async {
    await Navigator.of(context).push<bool>(
      MaterialPageRoute(builder: (_) => const LoginScreen()),
    );
    if (mounted) await _loadIdentity();
  }

  /// 로그인이 필요한 동작 앞에 둘니다. 게스트면 로그인 화면을 열고 false를 돌려줍니다.
  Future<bool> _ensureLoggedIn() async {
    if (_isLoggedIn) return true;
    await _openLogin();
    return _isLoggedIn;
  }

  @override
  Widget build(BuildContext context) {
    final loggedIn = context.watch<AuthProvider>().isAuthenticated;
    return Scaffold(
      backgroundColor: _background,
      resizeToAvoidBottomInset: true,
      body: SafeArea(
        child: FutureBuilder<_CommunitySnapshot>(
          future: _snapshot,
          builder: (context, snapshot) {
            final feed = snapshot.data ?? const _CommunitySnapshot.empty();
            return RefreshIndicator(
              color: _mint,
              backgroundColor: _surface,
              onRefresh: _reload,
              child: ListView(
                physics: const AlwaysScrollableScrollPhysics(),
                padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
                children: [
                  _buildHero(feed),
                  const SizedBox(height: 16),
                  _buildWeeklyLeaderboardCard(),
                  const SizedBox(height: 14),
                  _buildLiveLounge(loggedIn),
                  const SizedBox(height: 14),
                  _buildRewardAdCard(loggedIn),
                  const SizedBox(height: 14),
                  _buildGiftCardWalletCard(loggedIn),
                  const SizedBox(height: 14),
                  _buildArcadeCard(loggedIn),
                  const SizedBox(height: 10),
                  _buildLegalEntryCard(),
                  const SizedBox(height: 16),
                  _buildQuickActions(),
                  const SizedBox(height: 20),
                  _buildFilter(),
                  const SizedBox(height: 12),
                  if (snapshot.connectionState == ConnectionState.waiting)
                    const Padding(
                      padding: EdgeInsets.only(top: 88),
                      child: Center(
                        child: CircularProgressIndicator(color: _gold),
                      ),
                    )
                  else if (snapshot.hasError)
                    _buildError()
                  else if (_visiblePosts(feed.posts).isEmpty)
                    _buildEmpty()
                  else
                    ..._visiblePosts(feed.posts).map(_buildPost),
                ],
              ),
            );
          },
        ),
      ),
    );
  }

  Widget _buildHero(_CommunitySnapshot feed) {
    final champion = feed.hallOfFame.isEmpty ? null : feed.hallOfFame.first;
    return Container(
      padding: const EdgeInsets.all(19),
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          colors: [Color(0xFF153A5B), Color(0xFF132238), Color(0xFF1C3450)],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ),
        borderRadius: BorderRadius.circular(24),
        border: Border.all(color: _gold.withValues(alpha: 0.28)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Row(
            children: [
              Icon(Icons.local_fire_department_rounded, color: _gold),
              SizedBox(width: 8),
              Text(
                '머니톡',
                style: TextStyle(
                  color: Colors.white,
                  fontSize: 24,
                  fontWeight: FontWeight.w900,
                ),
              ),
              Spacer(),
              _AutoBadge(),
            ],
          ),
          const SizedBox(height: 8),
          const Text(
            '수익은 인증하고, 인사이트는 남기고,\n함께 다음 기회를 기록하세요.',
            style: TextStyle(color: Colors.white70, height: 1.45, fontSize: 14),
          ),
          const SizedBox(height: 16),
          Container(
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: Colors.black.withValues(alpha: 0.20),
              borderRadius: BorderRadius.circular(15),
            ),
            child: Row(
              children: [
                const Icon(Icons.workspace_premium_rounded, color: _gold),
                const SizedBox(width: 9),
                Expanded(
                  child: Text(
                    champion == null
                        ? '이번 주 첫 명예의 전당 주인공이 되어 보세요.'
                        : '이번 주 리더 · ${champion.nickname} ${champion.performanceLabel}',
                    style: const TextStyle(
                      color: Colors.white,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  /// 로그인하지 않은 게스트용 안내줄. 가짜 닉네임·0P 대신 로그인 버튼을 보입니다.
  Widget _buildGuestIdentityRow() {
    return InkWell(
      onTap: _openLogin,
      borderRadius: BorderRadius.circular(13),
      child: Ink(
        padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 9),
        decoration: BoxDecoration(
          color: _gold.withValues(alpha: 0.08),
          borderRadius: BorderRadius.circular(13),
          border: Border.all(color: _gold.withValues(alpha: 0.28)),
        ),
        child: Row(
          children: [
            const Icon(Icons.key_rounded, color: _gold, size: 18),
            const SizedBox(width: 8),
            const Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '게스트로 둘러보는 중',
                    style: TextStyle(
                      color: Colors.white70,
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  SizedBox(height: 2),
                  Text(
                    '로그인하면 리워드 포인트·게임 칩이 쌓입니다',
                    style: TextStyle(color: Colors.white38, fontSize: 10),
                  ),
                ],
              ),
            ),
            const Text(
              '🔑 로그인',
              style: TextStyle(
                color: _gold,
                fontSize: 12,
                fontWeight: FontWeight.w900,
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildLiveLounge(bool loggedIn) {
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: _surface,
        borderRadius: BorderRadius.circular(22),
        border: Border.all(color: _mint.withValues(alpha: 0.28)),
      ),
      child: Column(
        children: [
          Row(
            children: [
              Container(
                width: 34,
                height: 34,
                decoration: BoxDecoration(
                  color: _mint.withValues(alpha: 0.15),
                  shape: BoxShape.circle,
                ),
                child: const Icon(Icons.forum_rounded, color: _mint, size: 19),
              ),
              const SizedBox(width: 9),
              const Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '불타는 개미 라운지',
                      style: TextStyle(
                        color: Colors.white,
                        fontWeight: FontWeight.w900,
                      ),
                    ),
                    Text(
                      '실시간 투자 대화 · 매수·매도 권유는 금지',
                      style: TextStyle(color: Colors.white54, fontSize: 11),
                    ),
                  ],
                ),
              ),
              _liveStateBadge(loggedIn),
            ],
          ),
          const SizedBox(height: 12),
          if (!loggedIn)
            _buildGuestIdentityRow()
          else
            InkWell(
              onTap: () async {
                await _askNickname();
                await _loadProfile();
              },
              borderRadius: BorderRadius.circular(13),
              child: Ink(
                padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 9),
                decoration: BoxDecoration(
                  color: Colors.white.withValues(alpha: 0.05),
                  borderRadius: BorderRadius.circular(13),
                ),
                child: Row(
                  children: [
                    Text(_profile.badge, style: const TextStyle(fontSize: 18)),
                    const SizedBox(width: 7),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            '$_nickname${_honorTitle == null ? '' : ' · $_honorTitle'} · ${_profile.title}',
                            style: const TextStyle(
                              color: Colors.white70,
                              fontSize: 12,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            '리워드 ${_profile.points}P · 게임 칩 $_chipBalance개${_honorFrame == null ? '' : ' · $_honorFrame'}',
                            style: const TextStyle(
                              color: Colors.white38,
                              fontSize: 10,
                            ),
                          ),
                        ],
                      ),
                    ),
                    const Icon(
                      Icons.edit_rounded,
                      color: Colors.white38,
                      size: 15,
                    ),
                  ],
                ),
              ),
            ),
          const SizedBox(height: 6),
          const Align(
            alignment: Alignment.centerLeft,
            child: Text(
              '머니 포인트는 현금화·양도·거래가 불가능한 명예·배지용 포인트입니다.',
              style: TextStyle(color: Colors.white38, fontSize: 10),
            ),
          ),
          const SizedBox(height: 10),
          SizedBox(
            height: 150,
            child: _liveMessages.isEmpty
                ? Center(
                    child: Text(
                      loggedIn
                          ? '지금 라운지의 첫 대화를 시작해 보세요.'
                          : '로그인하면 실시간 대화를 함께 볼 수 있습니다.',
                      style: const TextStyle(color: Colors.white54, fontSize: 12),
                    ),
                  )
                : ListView.separated(
                    reverse: true,
                    itemCount: _liveMessages.length,
                    separatorBuilder: (_, _) => const SizedBox(height: 7),
                    itemBuilder: (context, index) {
                      final message =
                          _liveMessages[_liveMessages.length - 1 - index];
                      return _buildLiveMessage(message);
                    },
                  ),
          ),
          const SizedBox(height: 10),
          Row(
            children: [
              Expanded(
                child: TextField(
                  controller: _liveInput,
                  textInputAction: TextInputAction.send,
                  onSubmitted: (_) => _sendLiveMessage(),
                  maxLength: 300,
                  style: const TextStyle(color: Colors.white, fontSize: 13),
                  decoration: InputDecoration(
                    counterText: '',
                    hintText: !loggedIn
                        ? '로그인하고 실시간 대화에 참여해 보세요'
                        : _liveConnected
                        ? '지금 시장은 어떤가요?'
                        : '연결을 복구하는 중입니다…',
                    hintStyle: const TextStyle(color: Colors.white38),
                    contentPadding: const EdgeInsets.symmetric(
                      horizontal: 13,
                      vertical: 11,
                    ),
                    filled: true,
                    fillColor: Colors.black.withValues(alpha: 0.14),
                    border: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(13),
                      borderSide: BorderSide.none,
                    ),
                  ),
                ),
              ),
              const SizedBox(width: 8),
              IconButton.filled(
                onPressed: _sendLiveMessage,
                style: IconButton.styleFrom(
                  backgroundColor: _mint,
                  foregroundColor: const Color(0xFF102033),
                ),
                icon: const Icon(Icons.send_rounded, size: 19),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _liveStateBadge(bool loggedIn) {
    if (!loggedIn) {
      return Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
        decoration: BoxDecoration(
          color: _gold.withValues(alpha: 0.14),
          borderRadius: BorderRadius.circular(9),
        ),
        child: const Text(
          '🔑 로그인 필요',
          style: TextStyle(
            color: _gold,
            fontSize: 10,
            fontWeight: FontWeight.w800,
          ),
        ),
      );
    }
    final label = _liveConnected ? 'LIVE $_onlineCount명' : '연결 중';
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
      decoration: BoxDecoration(
        color: (_liveConnected ? _mint : Colors.white54).withValues(
          alpha: 0.14,
        ),
        borderRadius: BorderRadius.circular(9),
      ),
      child: Text(
        label,
        style: TextStyle(
          color: _liveConnected ? _mint : Colors.white54,
          fontSize: 10,
          fontWeight: FontWeight.w800,
        ),
      ),
    );
  }

  Widget _buildLiveMessage(_LiveMessage message) {
    final mine = message.nickname == _nickname;
    return Align(
      alignment: mine ? Alignment.centerRight : Alignment.centerLeft,
      child: Container(
        constraints: const BoxConstraints(maxWidth: 275),
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
        decoration: BoxDecoration(
          color: mine
              ? _mint.withValues(alpha: 0.16)
              : Colors.white.withValues(alpha: 0.06),
          borderRadius: BorderRadius.circular(12),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              '${message.profile.badge} ${message.nickname} · ${message.profile.title}',
              style: TextStyle(
                color: mine ? _mint : _gold,
                fontSize: 10,
                fontWeight: FontWeight.w800,
              ),
            ),
            const SizedBox(height: 3),
            Text(
              message.body,
              style: const TextStyle(
                color: Colors.white70,
                fontSize: 12,
                height: 1.35,
              ),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _openArcade() async {
    if (!await _ensureLoggedIn() || !mounted) return;
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (_) => _PointArcadeSheet(
        initialNickname: _nickname,
        initialChips: _chipBalance,
      ),
    );
    await Future.wait([_loadProfile(), _loadIdentity()]);
  }

  Future<void> _openGiftCardWallet() async {
    if (!await _ensureLoggedIn() || !mounted) return;
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (_) => const _GiftCardWalletSheet(),
    );
    if (mounted) await _loadProfile();
  }

  Widget _buildRewardAdCard(bool loggedIn) {
    final remaining = (_adPolicy.dailyCapPoints - _adUsedPoints).clamp(
      0,
      _adPolicy.dailyCapPoints,
    );
    final quotaText = remaining > 0
        ? '오늘 ${_adUsedPoints}P/${_adPolicy.dailyCapPoints}P 적립 · 남은 ${remaining}P'
        : '오늘 한도(${_adPolicy.dailyCapPoints}P)를 모두 채웠습니다';

    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: _surface,
        borderRadius: BorderRadius.circular(22),
        border: Border.all(color: _gold.withValues(alpha: 0.32)),
      ),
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
                  color: _gold.withValues(alpha: 0.14),
                  borderRadius: BorderRadius.circular(13),
                ),
                child: const Text('📺', style: TextStyle(fontSize: 19)),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text(
                      '머니 포인트 모으기',
                      style: TextStyle(
                        color: Colors.white,
                        fontWeight: FontWeight.w900,
                        fontSize: 14,
                      ),
                    ),
                    Text(
                      '짧은 광고 1편 · 회당 ${_adPolicy.rewardPoints}P 적립',
                      style: const TextStyle(
                        color: Colors.white54,
                        fontSize: 11,
                      ),
                    ),
                  ],
                ),
              ),
              Text(
                loggedIn ? '${_profile.points}P' : '로그인 필요',
                style: TextStyle(
                  color: _gold,
                  fontWeight: FontWeight.w900,
                  fontSize: loggedIn ? 15 : 12,
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          SizedBox(
            width: double.infinity,
            child: FilledButton.icon(
              onPressed: _adBusy
                  ? null
                  : (loggedIn ? _watchRewardAd : _openLogin),
              style: FilledButton.styleFrom(
                backgroundColor: _gold,
                foregroundColor: const Color(0xFF10233B),
                disabledBackgroundColor: _gold.withValues(alpha: 0.35),
                disabledForegroundColor: const Color(0xFF10233B),
                padding: const EdgeInsets.symmetric(vertical: 13),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(14),
                ),
              ),
              icon: _adBusy
                  ? const SizedBox(
                      width: 15,
                      height: 15,
                      child: CircularProgressIndicator(
                        strokeWidth: 2,
                        color: Color(0xFF10233B),
                      ),
                    )
                  : Text(loggedIn ? '📺' : '🔑', style: const TextStyle(fontSize: 15)),
              label: Text(
                loggedIn
                    ? '광고 보고 ${_adPolicy.rewardPoints}P 받기'
                    : '로그인하고 포인트 받기',
                style: const TextStyle(
                  fontWeight: FontWeight.w900,
                  fontSize: 14,
                ),
              ),
            ),
          ),
          const SizedBox(height: 7),
          ValueListenableBuilder<int>(
            valueListenable: _adCooldown,
            builder: (context, cooldownLeft, _) {
              final text = _adBusy
                  ? '광고를 불러오는 중입니다…'
                  : cooldownLeft > 0
                  ? '다음 적립까지 $cooldownLeft초'
                  : quotaText;
              return Text(
                text,
                style: const TextStyle(color: Colors.white60, fontSize: 11),
              );
            },
          ),
          const SizedBox(height: 4),
          Text(
            '하루 ${_adPolicy.dailyLimit}회 · 최대 ${_adPolicy.dailyCapPoints}P · 내가 누를 때만 나오는 보상형 광고입니다.',
            style: const TextStyle(color: Colors.white38, fontSize: 10),
          ),
        ],
      ),
    );
  }

  Widget _buildGiftCardWalletCard(bool loggedIn) {
    return InkWell(
      onTap: _openGiftCardWallet,
      borderRadius: BorderRadius.circular(20),
      child: Ink(
        padding: const EdgeInsets.all(15),
        decoration: BoxDecoration(
          color: _surface,
          borderRadius: BorderRadius.circular(20),
          border: Border.all(
            color: const Color(0xFFFB7185).withValues(alpha: 0.30),
          ),
        ),
        child: Row(
          children: [
            Container(
              width: 44,
              height: 44,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                color: const Color(0xFFFB7185).withValues(alpha: 0.14),
                borderRadius: BorderRadius.circular(13),
              ),
              child: const Text('🎁', style: TextStyle(fontSize: 20)),
            ),
            const SizedBox(width: 11),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    '내 기프티콘 보관함',
                    style: TextStyle(
                      color: Colors.white,
                      fontWeight: FontWeight.w900,
                      fontSize: 14,
                    ),
                  ),
                  const SizedBox(height: 3),
                  Text(
                    loggedIn
                        ? '신청 중 · 발송 완료 · 취소/환불 내역과 상품권 번호'
                        : '로그인하면 내 기프티콘을 볼 수 있습니다',
                    style: const TextStyle(color: Colors.white54, fontSize: 10),
                  ),
                ],
              ),
            ),
            const Icon(Icons.chevron_right_rounded, color: Colors.white54),
          ],
        ),
      ),
    );
  }

  Widget _buildWeeklyLeaderboardCard() => const _WeeklyLeaderboardCard();

  Widget _buildArcadeCard(bool loggedIn) {
    return InkWell(
      onTap: _openArcade,
      borderRadius: BorderRadius.circular(22),
      child: Ink(
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          gradient: const LinearGradient(
            colors: [Color(0xFF3B275E), Color(0xFF172A46)],
            begin: Alignment.topLeft,
            end: Alignment.bottomRight,
          ),
          borderRadius: BorderRadius.circular(22),
          border: Border.all(
            color: const Color(0xFFC084FC).withValues(alpha: 0.35),
          ),
        ),
        child: Row(
          children: [
            Container(
              width: 48,
              height: 48,
              decoration: BoxDecoration(
                color: const Color(0xFFC084FC).withValues(alpha: 0.18),
                borderRadius: BorderRadius.circular(15),
              ),
              child: const Icon(
                Icons.casino_rounded,
                color: Color(0xFFE9D5FF),
                size: 27,
              ),
            ),
            const SizedBox(width: 12),
            const Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '머니 칩 · 아케이드 & 블랙잭',
                    style: TextStyle(
                      color: Colors.white,
                      fontWeight: FontWeight.w900,
                      fontSize: 15,
                    ),
                  ),
                  SizedBox(height: 4),
                  Text(
                    '슬롯 · 드랍볼 · 러닝 · 블랙잭 · 하이로우 · 홀짝 · 주사위 7종 + 아레나',
                    style: TextStyle(color: Colors.white70, fontSize: 11),
                  ),
                  SizedBox(height: 3),
                  Text(
                    '게임 칩 전용 · 매일 무료 칩 200개',
                    style: TextStyle(color: Colors.white38, fontSize: 10),
                  ),
                ],
              ),
            ),
            Column(
              children: [
                Text(
                  loggedIn ? '$_chipBalance 칩' : '로그인 필요',
                  style: TextStyle(
                    color: const Color(0xFFF6C85F),
                    fontWeight: FontWeight.w900,
                    fontSize: loggedIn ? 14 : 11,
                  ),
                ),
                const SizedBox(height: 6),
                const Icon(Icons.chevron_right_rounded, color: Colors.white60),
              ],
            ),
          ],
        ),
      ),
    );
  }

  /// 스토어 심사 필수 고지(약관·개인정보·면책·재화 정책·확률 공시)로 가는 입구입니다.
  Widget _buildLegalEntryCard() {
    return InkWell(
      onTap: () => Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => const LegalInfoScreen(initialIndex: 3),
        ),
      ),
      borderRadius: BorderRadius.circular(18),
      child: Ink(
        padding: const EdgeInsets.symmetric(horizontal: 15, vertical: 13),
        decoration: BoxDecoration(
          color: _surface,
          borderRadius: BorderRadius.circular(18),
          border: Border.all(color: Colors.white12),
        ),
        child: Row(
          children: [
            Container(
              width: 38,
              height: 38,
              decoration: BoxDecoration(
                color: const Color(0xFF7DD3FC).withValues(alpha: 0.12),
                borderRadius: BorderRadius.circular(12),
              ),
              child: const Icon(
                Icons.policy_rounded,
                color: Color(0xFF7DD3FC),
                size: 20,
              ),
            ),
            const SizedBox(width: 11),
            const Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '법적 고지 · 확률·환수율 공시',
                    style: TextStyle(
                      color: Colors.white,
                      fontWeight: FontWeight.w800,
                      fontSize: 12.5,
                    ),
                  ),
                  SizedBox(height: 3),
                  Text(
                    '게임 칩은 환전 불가 재화 · 게임 7종 배당표 공개',
                    style: TextStyle(color: Colors.white54, fontSize: 10),
                  ),
                ],
              ),
            ),
            const Icon(Icons.chevron_right_rounded, color: Colors.white38),
          ],
        ),
      ),
    );
  }

  Widget _buildQuickActions() {
    return Row(
      children: [
        _quickAction(Icons.verified_rounded, '인증 올리기', 'proof', _gold),
        const SizedBox(width: 8),
        _quickAction(Icons.trending_up_rounded, '수익 자랑', 'stock_brag', _mint),
        const SizedBox(width: 8),
        _quickAction(Icons.explore_rounded, '오늘의 예측', 'prediction', const Color(0xFF7DD3FC)),
        const SizedBox(width: 8),
        _quickAction(
          Icons.forum_rounded,
          '개미 라운지',
          'lounge',
          const Color(0xFF7DD3FC),
        ),
      ],
    );
  }

  Widget _quickAction(IconData icon, String label, String kind, Color color) {
    return Expanded(
      child: InkWell(
        onTap: () => _openComposer(initialKind: kind),
        borderRadius: BorderRadius.circular(16),
        child: Ink(
          padding: const EdgeInsets.symmetric(vertical: 13, horizontal: 4),
          decoration: BoxDecoration(
            color: _surface,
            borderRadius: BorderRadius.circular(16),
            border: Border.all(color: color.withValues(alpha: 0.26)),
          ),
          child: Column(
            children: [
              Icon(icon, color: color, size: 22),
              const SizedBox(height: 6),
              Text(
                label,
                textAlign: TextAlign.center,
                maxLines: 2,
                style: const TextStyle(
                  color: Colors.white70,
                  fontSize: 10,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildFilter() {
    final options = const [
      ('all', '전체'),
      ('stock_brag', '수익 자랑'),
      ('proof', '인증'),
      ('prediction', '예측'),
      ('lounge', '라운지'),
    ];
    return SizedBox(
      height: 36,
      child: ListView.separated(
        scrollDirection: Axis.horizontal,
        itemCount: options.length,
        separatorBuilder: (_, _) => const SizedBox(width: 8),
        itemBuilder: (context, index) {
          final option = options[index];
          final selected = _filter == option.$1;
          return ChoiceChip(
            label: Text(option.$2),
            selected: selected,
            onSelected: (_) => setState(() => _filter = option.$1),
            selectedColor: chipSelectedFill(_gold, amount: 0.24),
            backgroundColor: _surface,
            disabledColor: kChipSurfaceDisabled,
            side: BorderSide(color: selected ? _gold : kChipBorder),
            labelStyle: TextStyle(
              color: selected ? _gold : Colors.white70,
              fontWeight: FontWeight.w700,
            ),
          );
        },
      ),
    );
  }

  List<_CommunityPost> _visiblePosts(List<_CommunityPost> posts) {
    return _filter == 'all'
        ? posts
        : posts.where((post) => post.kind == _filter).toList();
  }

  Widget _buildPost(_CommunityPost post) {
    final config = _kindConfig(post.kind);
    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: _surface,
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: config.color.withValues(alpha: 0.20)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              CircleAvatar(
                radius: 18,
                backgroundColor: config.color.withValues(alpha: 0.18),
                child: Icon(config.icon, color: config.color, size: 19),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      post.nickname,
                      style: const TextStyle(
                        color: Colors.white,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    Text(
                      '${config.label} · ${post.timeAgo}',
                      style: const TextStyle(
                        color: Colors.white54,
                        fontSize: 11,
                      ),
                    ),
                  ],
                ),
              ),
              if (post.ticker != null)
                _pill(post.ticker!, const Color(0xFF7DD3FC)),
              if (post.performance != null) ...[
                const SizedBox(width: 6),
                _pill(
                  post.performanceLabel,
                  post.performance! >= 0 ? _mint : const Color(0xFFFB7185),
                ),
              ],
            ],
          ),
          const SizedBox(height: 13),
          Text(
            post.body,
            style: const TextStyle(
              color: Colors.white,
              height: 1.52,
              fontSize: 14,
            ),
          ),
          if (post.verificationNote != null) ...[
            const SizedBox(height: 8),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
              decoration: BoxDecoration(
                color: _mint.withValues(alpha: 0.08),
                borderRadius: BorderRadius.circular(10),
                border: Border.all(color: _mint.withValues(alpha: 0.22)),
              ),
              child: Row(
                children: [
                  const Icon(
                    Icons.verified_user_outlined,
                    color: _mint,
                    size: 14,
                  ),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      post.verificationNote!,
                      style: const TextStyle(
                        color: Colors.white70,
                        fontSize: 11,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
          const SizedBox(height: 13),
          Row(
            children: [
              _reactionButton(post, '🔥', '대박'),
              const SizedBox(width: 7),
              _reactionButton(post, '👏', '응원'),
              const SizedBox(width: 7),
              _reactionButton(post, '📌', '저장'),
              const Spacer(),
              InkWell(
                onTap: () => _openDiscussion(post),
                borderRadius: BorderRadius.circular(10),
                child: Padding(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 6,
                    vertical: 5,
                  ),
                  child: Row(
                    children: [
                      const Icon(
                        Icons.chat_bubble_outline_rounded,
                        color: Colors.white38,
                        size: 16,
                      ),
                      const SizedBox(width: 4),
                      Text(
                        '${post.commentCount} 대화',
                        style: const TextStyle(
                          color: Colors.white54,
                          fontSize: 12,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _reactionButton(_CommunityPost post, String emoji, String label) {
    final count = post.reactions[emoji] ?? 0;
    return InkWell(
      onTap: () => _react(post, emoji),
      borderRadius: BorderRadius.circular(10),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
        decoration: BoxDecoration(
          color: Colors.white.withValues(alpha: 0.05),
          borderRadius: BorderRadius.circular(10),
        ),
        child: Text(
          '$emoji $count',
          style: const TextStyle(color: Colors.white70, fontSize: 12),
        ),
      ),
    );
  }

  Widget _pill(String label, Color color) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.14),
        borderRadius: BorderRadius.circular(9),
      ),
      child: Text(
        label,
        style: TextStyle(
          color: color,
          fontSize: 11,
          fontWeight: FontWeight.w800,
        ),
      ),
    );
  }

  Widget _buildEmpty() {
    return Padding(
      padding: const EdgeInsets.only(top: 68),
      child: Column(
        children: [
          const Icon(Icons.groups_rounded, color: Colors.white24, size: 58),
          const SizedBox(height: 14),
          const Text(
            '첫 번째 투자 이야기를 남겨 보세요.',
            style: TextStyle(
              color: Colors.white70,
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: 8),
          const Text(
            '수익 인증, 종목 관찰, 시장 생각을 안전하게 공유할 수 있습니다.',
            textAlign: TextAlign.center,
            style: TextStyle(color: Colors.white38, fontSize: 12),
          ),
        ],
      ),
    );
  }

  Widget _buildError() {
    return Padding(
      padding: const EdgeInsets.only(top: 68),
      child: Column(
        children: [
          const Icon(Icons.cloud_off_rounded, color: Colors.white38, size: 52),
          const SizedBox(height: 14),
          const Text(
            '커뮤니티를 준비 중입니다.',
            style: TextStyle(
              color: Colors.white70,
              fontWeight: FontWeight.w700,
            ),
          ),
          TextButton.icon(
            onPressed: _reload,
            icon: const Icon(Icons.refresh),
            label: const Text('다시 시도'),
          ),
        ],
      ),
    );
  }

  _KindConfig _kindConfig(String kind) {
    switch (kind) {
      case 'stock_brag':
        return const _KindConfig(
          '수익 자랑',
          Icons.trending_up_rounded,
          Color(0xFF4FD1C5),
        );
      case 'proof':
        return const _KindConfig('수익 인증', Icons.verified_rounded, _gold);
      case 'prediction':
        return const _KindConfig('오늘의 예측', Icons.explore_rounded, _mint);
      default:
        return const _KindConfig(
          '개미 라운지',
          Icons.forum_rounded,
          Color(0xFF7DD3FC),
        );
    }
  }
}

class _AutoBadge extends StatelessWidget {
  const _AutoBadge();

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
      decoration: BoxDecoration(
        color: const Color(0xFF4FD1C5).withValues(alpha: 0.15),
        borderRadius: BorderRadius.circular(9),
      ),
      child: const Text(
        'LIVE · 45초 갱신',
        style: TextStyle(
          color: Color(0xFF4FD1C5),
          fontSize: 10,
          fontWeight: FontWeight.w800,
        ),
      ),
    );
  }
}

class _ComposerSheet extends StatefulWidget {
  const _ComposerSheet({
    required this.initialKind,
    required this.initialNickname,
  });

  final String initialKind;
  final String initialNickname;

  @override
  State<_ComposerSheet> createState() => _ComposerSheetState();
}

class _ComposerSheetState extends State<_ComposerSheet> {
  late final TextEditingController _nickname;
  final _body = TextEditingController();
  final _ticker = TextEditingController();
  final _performance = TextEditingController();
  final _verification = TextEditingController();
  late String _kind;
  bool _submitting = false;

  @override
  void initState() {
    super.initState();
    _kind = widget.initialKind;
    _nickname = TextEditingController(text: widget.initialNickname);
  }

  @override
  void dispose() {
    _nickname.dispose();
    _body.dispose();
    _ticker.dispose();
    _performance.dispose();
    _verification.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_nickname.text.trim().length < 2 || _body.text.trim().isEmpty) {
      return;
    }
    setState(() => _submitting = true);
    try {
      final performance = double.tryParse(
        _performance.text.replaceAll('%', '').trim(),
      );
      final response = await ApiHttp
          .post(
            Uri.parse('${ApiConstants.baseUrl}/api/chat/community/posts'),
            headers: Session.headers(json: true),
            body: jsonEncode({
              'nickname': _nickname.text.trim(),
              'kind': _kind,
              'body': _body.text.trim(),
              'ticker': _ticker.text.trim().isEmpty
                  ? null
                  : _ticker.text.trim(),
              'ticker_or_label': _kind == 'stock_brag'
                  ? (_ticker.text.trim().isEmpty ? null : _ticker.text.trim())
                  : null,
              'performance': _kind == 'proof' ? performance : null,
              'return_pct': _kind == 'stock_brag' ? performance : null,
              'verification_note': _kind == 'stock_brag'
                  ? (_verification.text.trim().isEmpty
                        ? null
                        : _verification.text.trim())
                  : null,
            }),
          )
          .timeout(const Duration(seconds: 20));
      if (response.statusCode >= 300) {
        throw Exception();
      }
      final decoded = jsonDecode(utf8.decode(response.bodyBytes));
      if (mounted) {
        Navigator.pop(context, {
          'nickname': _nickname.text.trim(),
          'reward': decoded is Map ? decoded['reward'] : null,
          'chip_bonus': decoded is Map ? decoded['chip_bonus'] : null,
        });
      }
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('게시글을 올리지 못했습니다. 잠시 후 다시 시도해 주세요.')),
        );
      }
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final bottom = MediaQuery.of(context).viewInsets.bottom;
    return Padding(
      padding: EdgeInsets.fromLTRB(12, 0, 12, bottom + 12),
      child: Material(
        color: const Color(0xFF10233B),
        borderRadius: BorderRadius.circular(26),
        child: Padding(
          padding: const EdgeInsets.all(20),
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  '머니톡에 기록하기',
                  style: TextStyle(
                    color: Colors.white,
                    fontSize: 20,
                    fontWeight: FontWeight.w900,
                  ),
                ),
                const SizedBox(height: 4),
                const Text(
                  '수익과 예측은 자랑하되, 타인의 판단을 존중해 주세요.',
                  style: TextStyle(color: Colors.white54, fontSize: 12),
                ),
                const SizedBox(height: 16),
                DropdownButtonFormField<String>(
                  initialValue: _kind,
                  dropdownColor: const Color(0xFF18304D),
                  style: const TextStyle(color: Colors.white),
                  decoration: _inputDecoration('글 종류'),
                  items: const [
                    DropdownMenuItem(
                      value: 'stock_brag',
                      child: Text('수익 자랑 (종목·수익률)'),
                    ),
                    DropdownMenuItem(value: 'proof', child: Text('수익 인증')),
                    DropdownMenuItem(
                      value: 'prediction',
                      child: Text('오늘의 예측'),
                    ),
                    DropdownMenuItem(value: 'lounge', child: Text('개미 라운지')),
                  ],
                  onChanged: (value) =>
                      setState(() => _kind = value ?? 'lounge'),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _nickname,
                  maxLength: 18,
                  style: const TextStyle(color: Colors.white),
                  decoration: _inputDecoration('표시 이름'),
                ),
                const SizedBox(height: 4),
                Row(
                  children: [
                    Expanded(
                      child: TextField(
                        controller: _ticker,
                        maxLength: 24,
                        style: const TextStyle(color: Colors.white),
                        decoration: _inputDecoration(
                          _kind == 'stock_brag' ? '종목/라벨 · 선택' : '종목 코드 · 선택',
                        ),
                      ),
                    ),
                    if (_kind == 'proof' || _kind == 'stock_brag') ...[
                      const SizedBox(width: 10),
                      SizedBox(
                        width: 112,
                        child: TextField(
                          controller: _performance,
                          keyboardType: const TextInputType.numberWithOptions(
                            decimal: true,
                            signed: true,
                          ),
                          style: const TextStyle(color: Colors.white),
                          decoration: _inputDecoration('수익률 %'),
                        ),
                      ),
                    ],
                  ],
                ),
                if (_kind == 'stock_brag') ...[
                  const SizedBox(height: 4),
                  TextField(
                    controller: _verification,
                    maxLength: 200,
                    style: const TextStyle(color: Colors.white),
                    decoration: _inputDecoration('인증 메모 · 선택 (예: 체결 화면 캡처 보관)'),
                  ),
                ],
                const SizedBox(height: 10),
                TextField(
                  controller: _body,
                  maxLines: 5,
                  maxLength: 700,
                  style: const TextStyle(color: Colors.white),
                  decoration: _inputDecoration(
                    '오늘의 투자 기록을 남겨 보세요.',
                  ).copyWith(alignLabelWithHint: true),
                ),
                const SizedBox(height: 8),
                SizedBox(
                  width: double.infinity,
                  child: FilledButton.icon(
                    style: FilledButton.styleFrom(
                      backgroundColor: const Color(0xFFF6C85F),
                      foregroundColor: const Color(0xFF172030),
                      padding: const EdgeInsets.symmetric(vertical: 14),
                    ),
                    onPressed: _submitting ? null : _submit,
                    icon: _submitting
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.publish_rounded),
                    label: Text(
                      _submitting ? '올리는 중...' : '머니톡에 올리기',
                      style: const TextStyle(fontWeight: FontWeight.w900),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  InputDecoration _inputDecoration(String label) {
    return InputDecoration(
      labelText: label,
      labelStyle: const TextStyle(color: Colors.white54),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(13),
        borderSide: const BorderSide(color: Colors.white24),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(13),
        borderSide: const BorderSide(color: Color(0xFFF6C85F)),
      ),
      counterStyle: const TextStyle(color: Colors.white38),
    );
  }
}

class _CommunitySnapshot {
  const _CommunitySnapshot({required this.posts, required this.hallOfFame});
  const _CommunitySnapshot.empty() : posts = const [], hallOfFame = const [];

  final List<_CommunityPost> posts;
  final List<_CommunityPost> hallOfFame;

  factory _CommunitySnapshot.fromJson(Map<String, dynamic> json) {
    List<_CommunityPost> parse(dynamic value) => value is List
        ? value
              .whereType<Map>()
              .map(
                (item) =>
                    _CommunityPost.fromJson(Map<String, dynamic>.from(item)),
              )
              .toList()
        : const [];
    return _CommunitySnapshot(
      posts: parse(json['posts']),
      hallOfFame: parse(json['hall_of_fame']),
    );
  }
}

class _DiscussionSheet extends StatefulWidget {
  const _DiscussionSheet({required this.post, required this.initialNickname});

  final _CommunityPost post;
  final String initialNickname;

  @override
  State<_DiscussionSheet> createState() => _DiscussionSheetState();
}

class _DiscussionSheetState extends State<_DiscussionSheet> {
  late final TextEditingController _nickname;
  final _comment = TextEditingController();
  bool _submitting = false;

  @override
  void initState() {
    super.initState();
    _nickname = TextEditingController(text: widget.initialNickname);
  }

  @override
  void dispose() {
    _nickname.dispose();
    _comment.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_nickname.text.trim().length < 2 || _comment.text.trim().isEmpty) {
      return;
    }
    setState(() => _submitting = true);
    try {
      final response = await ApiHttp
          .post(
            Uri.parse('${ApiConstants.baseUrl}/api/chat/community/comments'),
            headers: Session.headers(json: true),
            body: jsonEncode({
              'nickname': _nickname.text.trim(),
              'post_id': widget.post.id,
              'body': _comment.text.trim(),
            }),
          )
          .timeout(const Duration(seconds: 18));
      if (response.statusCode >= 300) {
        throw Exception();
      }
      final decoded = jsonDecode(utf8.decode(response.bodyBytes));
      if (mounted) {
        Navigator.pop(context, {
          'nickname': _nickname.text.trim(),
          'reward': decoded is Map ? decoded['reward'] : null,
        });
      }
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('대화를 남기지 못했습니다. 잠시 후 다시 시도해 주세요.')),
        );
      }
    } finally {
      if (mounted) {
        setState(() => _submitting = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final bottom = MediaQuery.of(context).viewInsets.bottom;
    return Padding(
      padding: EdgeInsets.fromLTRB(12, 36, 12, bottom + 12),
      child: Material(
        color: const Color(0xFF10233B),
        borderRadius: BorderRadius.circular(24),
        child: Padding(
          padding: const EdgeInsets.all(18),
          child: Column(
            children: [
              Row(
                children: [
                  const Icon(Icons.forum_rounded, color: Color(0xFF4FD1C5)),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      '${widget.post.nickname}의 투자 이야기',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        color: Colors.white,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  ),
                  IconButton(
                    onPressed: () => Navigator.pop(context),
                    icon: const Icon(
                      Icons.close_rounded,
                      color: Colors.white54,
                    ),
                  ),
                ],
              ),
              Align(
                alignment: Alignment.centerLeft,
                child: Text(
                  widget.post.body,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(color: Colors.white60, height: 1.4),
                ),
              ),
              const Divider(color: Colors.white12, height: 24),
              Expanded(
                child: widget.post.comments.isEmpty
                    ? const Center(
                        child: Text(
                          '첫 번째 대화를 남겨 보세요.',
                          style: TextStyle(color: Colors.white54),
                        ),
                      )
                    : ListView.separated(
                        itemCount: widget.post.comments.length,
                        separatorBuilder: (_, _) =>
                            const Divider(color: Colors.white10, height: 20),
                        itemBuilder: (context, index) {
                          final comment = widget.post.comments[index];
                          return Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                '${comment.nickname} · ${comment.timeAgo}',
                                style: const TextStyle(
                                  color: Color(0xFF4FD1C5),
                                  fontSize: 11,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                              const SizedBox(height: 4),
                              Text(
                                comment.body,
                                style: const TextStyle(
                                  color: Colors.white70,
                                  height: 1.42,
                                ),
                              ),
                            ],
                          );
                        },
                      ),
              ),
              const Divider(color: Colors.white12, height: 20),
              TextField(
                controller: _nickname,
                maxLength: 18,
                style: const TextStyle(color: Colors.white),
                decoration: _inputDecoration('표시 이름'),
              ),
              const SizedBox(height: 5),
              Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _comment,
                      maxLength: 400,
                      style: const TextStyle(color: Colors.white),
                      decoration: _inputDecoration('건설적인 대화를 남겨 주세요.'),
                    ),
                  ),
                  const SizedBox(width: 8),
                  IconButton.filled(
                    onPressed: _submitting ? null : _submit,
                    style: IconButton.styleFrom(
                      backgroundColor: const Color(0xFFF6C85F),
                      foregroundColor: const Color(0xFF172030),
                    ),
                    icon: _submitting
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.send_rounded),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }

  InputDecoration _inputDecoration(String label) {
    return InputDecoration(
      labelText: label,
      labelStyle: const TextStyle(color: Colors.white54),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: Colors.white24),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: Color(0xFF4FD1C5)),
      ),
      counterStyle: const TextStyle(color: Colors.white38),
      isDense: true,
    );
  }
}

class _PointArcadeSheet extends StatefulWidget {
  const _PointArcadeSheet({
    required this.initialNickname,
    required this.initialChips,
  });

  final String initialNickname;
  final int initialChips;

  @override
  State<_PointArcadeSheet> createState() => _PointArcadeSheetState();
}

class _PointArcadeSheetState extends State<_PointArcadeSheet>
    with SingleTickerProviderStateMixin {
  static const _surface = Color(0xFF10233B);
  static const _mint = Color(0xFF4FD1C5);
  static const _gold = Color(0xFFF6C85F);
  static const _purple = Color(0xFFC084FC);

  late final String _nickname;
  _CommunityProfile _profile = const _CommunityProfile.empty();
  int _chipBalance = 0;
  bool _claimingChips = false;
  String _game = 'hub';
  // 1회 베팅은 보유 칩 전액(올인)까지 가능하고, 기술 상한
  // (app/services/arcade_engine.py TECHNICAL_MAX_WAGER)만 둡니다.
  static const BetRules _betRules = BetRules(min: 1, max: kTechnicalMaxWager);
  static const List<int> _betPresets = <int>[1, 5, 10, 20];

  int _wager = 5;
  bool _autoMode = false;
  bool _autoPlaying = false;
  bool _spinning = false;
  bool _loading = true;
  bool _skipAnimation = false;
  int _repeatCount = 10;
  AutoPlayRun? _autoRun;
  String _animal = '고양이';
  String? _message;
  int? _lastNet;
  List<String> _slotBoard = List<String>.filled(9, '🍒');
  List<int> _winningLine = const [];
  int _slotPayout = 0;
  List<Map<String, dynamic>> _path = const [];
  int _dropBucket = 4;
  String _dropLabel = '';

  // 동물 상자 러닝 배틀 — 서버 세션으로 한 상자씩 도전/정산합니다.
  String? _runnerSession;
  int _runnerOpened = 0;
  int _runnerPayout = 0;
  double? _runnerNextMultiplier;
  bool _runnerBust = false;
  bool _runnerSettling = false;
  List<bool> _runnerBoxes = List<bool>.filled(5, false);

  Timer? _animationTimer;
  late final AnimationController _motionController;
  late final AnimationController _runnerController;

  @override
  void initState() {
    super.initState();
    _nickname = widget.initialNickname;
    _chipBalance = widget.initialChips;
    _motionController = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 1400),
    );
    _runnerController = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 420),
    );
    _loadProfile();
  }

  @override
  void dispose() {
    _autoPlaying = false;
    _animationTimer?.cancel();
    _motionController.dispose();
    _runnerController.dispose();
    super.dispose();
  }

  Future<void> _loadProfile() async {
    try {
      final response = await ApiHttp
          .get(
            Uri.parse(
              '${ApiConstants.baseUrl}/api/chat/community/game/profile/${Uri.encodeComponent(_nickname)}',
            ),
            headers: Session.headers(),
          )
          .timeout(const Duration(seconds: 15));
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      if (response.statusCode != 200) {
        throw Exception(_errorText(body, '포인트를 불러오지 못했습니다.'));
      }
      if (body is Map && body['profile'] is Map && mounted) {
        final chips = body['chips'];
        setState(() {
          _profile = _CommunityProfile.fromJson(
            Map<String, dynamic>.from(body['profile'] as Map),
          );
          if (chips is Map) {
            _chipBalance =
                (chips['balance'] as num?)?.toInt() ?? _chipBalance;
          }
          _loading = false;
        });
      }
    } catch (error) {
      if (mounted) {
        setState(() {
          _loading = false;
          _message = _cleanError(error);
        });
      }
    }
  }

  String _cleanError(Object error) =>
      error.toString().replaceFirst('Exception: ', '');

  String _errorText(dynamic body, String fallback) {
    final detail = body is Map ? body['detail'] : null;
    if (detail is List) {
      return detail
          .map(
            (item) =>
                item is Map ? item['msg'] ?? item.toString() : item.toString(),
          )
          .join(' ');
    }
    if (detail is Map) return detail['msg']?.toString() ?? fallback;
    return detail?.toString() ?? fallback;
  }

  Future<Map<String, dynamic>> _requestGame(
    String endpoint,
    Map<String, dynamic> payload,
  ) async {
    final response = await ApiHttp
        .post(
          Uri.parse(
            '${ApiConstants.baseUrl}/api/chat/community/game/$endpoint',
          ),
          headers: Session.headers(json: true),
          body: jsonEncode(payload),
        )
        .timeout(const Duration(seconds: 20));
    final body = jsonDecode(utf8.decode(response.bodyBytes));
    if (response.statusCode >= 300) {
      throw Exception(_errorText(body, '게임을 실행하지 못했습니다.'));
    }
    final game = body is Map && body['game'] is Map
        ? Map<String, dynamic>.from(body['game'] as Map)
        : <String, dynamic>{};
    if (game['chips'] is Map && mounted) {
      final chips = Map<String, dynamic>.from(game['chips'] as Map);
      final balance = (chips['balance'] as num?)?.toInt();
      if (balance != null) _chipBalance = balance;
    }
    if (game['profile'] is Map && mounted) {
      _profile = _CommunityProfile.fromJson(
        Map<String, dynamic>.from(game['profile'] as Map),
      );
    }

    return game;
  }

  /// 한 판을 진행합니다. 실제로 결과가 정산됐으면 true를 돌려줍니다.
  /// 연속 자동은 false를 받으면 다음 판을 요청하지 않습니다.
  Future<bool> _runOnce() async {
    if (_spinning || _chipBalance < _wager) return false;
    final skip = _skipAnimation;
    setState(() {
      _spinning = true;
      _message = null;
      _lastNet = null;
      _winningLine = const [];
      _slotPayout = 0;
    });
    _motionController.duration = Duration(
      milliseconds: _game == 'dropball' ? 1900 : 1650,
    );
    _motionController.stop();
    var settled = false;
    try {
      late final Map<String, dynamic> game;
      if (_game == 'slot777') {
        game = await _requestGame('slot777', {
          'nickname': _nickname,
          'wager': _wager,
        });
        if (!skip) {
          _animateSlot(
            game['board'] is List
                ? (game['board'] as List).map((item) => item.toString()).toList()
                : _slotBoard,
          );
        }
      } else {
        game = await _requestGame('dropball', {
          'nickname': _nickname,
          'wager': _wager,
        });
      }
      if (skip) {
        // 연출 스킵: 회전·낙하를 건너뛰고 서버 결과를 곧바로 보여 줍니다.
        _motionController.value = 1;
        await Future<void>.delayed(const Duration(milliseconds: 60));
      } else if (_game == 'slot777') {
        await Future<void>.delayed(const Duration(milliseconds: 1750));
      } else {
        _motionController.forward(from: 0);
      }
      if (!mounted) return false;
      final net = (game['net'] as num?)?.toInt() ?? 0;
      setState(() {
        _lastNet = net;
        if (_game == 'slot777') {
          _slotBoard = game['board'] is List
              ? (game['board'] as List).map((item) => item.toString()).toList()
              : _slotBoard;
          _winningLine = game['winning_line'] is List
              ? (game['winning_line'] as List)
                    .map((item) => (item as num).toInt())
                    .toList()
              : const [];
          _slotPayout = (game['payout'] as num?)?.toInt() ?? 0;
          final multiplier = (game['multiplier'] as num?)?.toInt() ?? 0;
          _message = _winningLine.isEmpty
              ? '아쉽게 한 줄이 비었습니다. 다시 돌려 보세요.'
              : '🎉 $multiplier배 당첨! ${_slotPayout}P 회수';
        } else {
          _path = game['path'] is List
              ? (game['path'] as List)
                    .whereType<Map>()
                    .map((item) => Map<String, dynamic>.from(item))
                    .toList()
              : const [];
          _dropBucket = (game['bucket_index'] as num?)?.toInt() ?? 0;
          _dropLabel = game['bucket_label']?.toString() ?? '';
          _message =
              '${_dropLabel.isEmpty ? '결과' : _dropLabel} · ${net >= 0 ? '+' : ''}${net}P';
        }
      });
      settled = true;
      if (_winningLine.isNotEmpty || net > 0) {
        HapticFeedback.mediumImpact();
      } else {
        HapticFeedback.selectionClick();
      }
    } catch (error) {
      if (mounted) setState(() => _message = _cleanError(error));
    } finally {
      _animationTimer?.cancel();
      _animationTimer = null;
      if (mounted) setState(() => _spinning = false);
    }
    return settled;
  }

  // ------------------------------------------------------------------
  // 동물 상자 러닝 배틀 — 한 상자씩 도전하고, 원할 때 정산합니다.
  // ------------------------------------------------------------------

  Future<void> _startRunnerRun() async {
    if (_spinning || _loading) return;
    if (_chipBalance < _wager) {
      setState(() => _message = '게임 칩이 부족합니다. 현재 $_chipBalance칩입니다.');
      return;
    }
    _runnerController.stop();
    _runnerController.value = 0;
    setState(() {
      _spinning = true;
      _message = '출발! 첫 상자를 향해 달립니다.';
      _lastNet = null;
      _runnerBust = false;
      _runnerOpened = 0;
      _runnerPayout = 0;
      _runnerSession = null;
      _runnerBoxes = List<bool>.filled(5, false);
    });
    try {
      final game = await _requestGame('runner/start', {
        'nickname': _nickname,
        'wager': _wager,
        'animal': _animal,
      });
      if (!mounted) return;
      setState(() {
        _runnerSession = game['session']?.toString();
        _runnerNextMultiplier = (game['next_multiplier'] as num?)?.toDouble();
        _runnerPayout = 0;
      });
      HapticFeedback.selectionClick();
    } catch (error) {
      if (mounted) setState(() => _message = _cleanError(error));
    } finally {
      if (mounted) setState(() => _spinning = false);
    }
  }

  Future<void> _openRunnerBox() async {
    final session = _runnerSession;
    if (_spinning || session == null || _runnerBust) return;
    // 기대감 연출: 동물이 상자 앞에서 머뭇거리는 짧은 대기
    setState(() {
      _spinning = true;
      _runnerSettling = true;
      _message = '상자를 여는 중…';
    });
    HapticFeedback.selectionClick();
    if (!_skipAnimation) {
      _runnerController.repeat(reverse: true);
      await Future<void>.delayed(const Duration(milliseconds: 620));
    }
    _runnerController.stop();
    _runnerController.forward(from: 0);
    try {
      final game = await _requestGame('runner/open', {
        'nickname': _nickname,
        'session': session,
      });
      if (!mounted) return;
      final bust = game['result'] == 'bust';
      final opened = (game['opened'] as num?)?.toInt() ?? _runnerOpened;
      final payout = (game['payout'] as num?)?.toInt() ?? 0;
      final lostWager = (game['wager'] as num?)?.toInt() ?? _wager;
      final boxes = List<bool>.filled(5, false);
      for (var index = 0; index < opened && index < boxes.length; index++) {
        boxes[index] = true;
      }
      setState(() {
        _runnerOpened = opened;
        _runnerBoxes = boxes;
        _runnerBust = bust;
        _lastNet = bust ? -lostWager : null;
        if (bust) {
          _message = '💥 $opened번째 상자가 폭탄이었습니다. 베팅한 $lostWager P를 잃었습니다.';
          _runnerSession = null;
        } else if (game['auto_cashout'] == true) {
          _runnerSession = null;
          _runnerPayout = payout;
          _lastNet = payout - _wager;
          _message = '🏁 5개 상자 완주! ${payout}P 자동 정산';
        } else {
          _runnerSession = game['session']?.toString();
          _runnerNextMultiplier = (game['next_multiplier'] as num?)?.toDouble();
          _runnerPayout = (game['payout_if_cashout'] as num?)?.toInt() ?? 0;
          _message = '$opened개 통과 · 지금 멈추면 ${_runnerPayout}P';
        }
      });
      if (bust) {
        HapticFeedback.heavyImpact();
      } else if (game['auto_cashout'] == true) {
        HapticFeedback.mediumImpact();
      } else {
        HapticFeedback.lightImpact();
      }
    } catch (error) {
      if (mounted) setState(() => _message = _cleanError(error));
    } finally {
      if (mounted) {
        setState(() {
          _spinning = false;
          _runnerSettling = false;
        });
      }
    }
  }

  Future<void> _cashoutRunner() async {
    final session = _runnerSession;
    if (_spinning || session == null) return;
    setState(() {
      _spinning = true;
      _message = '정산 중…';
    });
    try {
      final game = await _requestGame('runner/cashout', {
        'nickname': _nickname,
        'session': session,
      });
      if (!mounted) return;
      final payout = (game['payout'] as num?)?.toInt() ?? 0;
      setState(() {
        _runnerSession = null;
        _runnerPayout = payout;
        _lastNet = payout - _wager;
        _message = '💰 ${game['opened'] ?? _runnerOpened}개 통과 정산 · ${payout}P 회수';
      });
      HapticFeedback.mediumImpact();
    } catch (error) {
      if (mounted) setState(() => _message = _cleanError(error));
    } finally {
      if (mounted) setState(() => _spinning = false);
    }
  }

  Future<void> _runnerAutoPlay() async {
    // 연속 자동: 한 판마다 3번 상자까지 도전하고 정산하는 것을 반복합니다.
    if (_autoPlaying || _loading) return;
    final run = AutoPlayRun(rounds: _repeatCount, wager: _wager);
    _autoRun = run;
    setState(() {
      _autoPlaying = true;
      _autoMode = true;
      _message = '연속 자동 ${run.rounds}회를 시작했습니다.';
    });
    final pause = _skipAnimation ? 90 : 420;
    try {
      while (mounted && run.canPlay(_chipBalance)) {
        await _startRunnerRun();
        if (!mounted) return;
        if (_runnerSession == null) {
          // 시작 요청이 거절되면(잔액·서버 오류) 같은 요청을 반복하지 않고 멈춥니다.
          break;
        }
        for (var step = 0; step < 3; step++) {
          if (!mounted || _runnerSession == null || _runnerBust) break;
          await _openRunnerBox();
          if (!mounted) return;
          await Future<void>.delayed(
            Duration(milliseconds: _skipAnimation ? 40 : 260),
          );
        }
        if (mounted && _runnerSession != null) {
          await _cashoutRunner();
        }
        run.tick();
        if (mounted) {
          await Future<void>.delayed(Duration(milliseconds: pause));
        }
      }
    } finally {
      if (mounted) {
        setState(() {
          _autoPlaying = false;
          _autoRun = null;
          _message = run.finishMessage(_chipBalance);
        });
      }
    }
  }

  void _animateSlot(List<String> finalBoard) {
    _animationTimer?.cancel();
    _slotBoard = finalBoard;
    _motionController.duration = const Duration(milliseconds: 1650);
    _motionController.forward(from: 0);
  }

  Future<void> _startAuto() async {
    if (_autoPlaying || _chipBalance < _wager) return;
    if (_game == 'runner') {
      await _runnerAutoPlay();
      return;
    }
    final run = AutoPlayRun(rounds: _repeatCount, wager: _wager);
    _autoRun = run;
    setState(() {
      _autoPlaying = true;
      _autoMode = true;
      _message = '연속 자동 ${run.rounds}회를 시작했습니다.';
    });
    final pause = _skipAnimation ? 90 : 420;
    try {
      while (mounted && run.canPlay(_chipBalance)) {
        final settled = await _runOnce();
        if (!mounted) return;
        if (!settled) break;
        run.tick();
        await Future<void>.delayed(Duration(milliseconds: pause));
      }
    } finally {
      if (mounted) {
        setState(() {
          _autoPlaying = false;
          _autoRun = null;
          _message = run.finishMessage(_chipBalance);
        });
      }
    }
  }

  void _stopAuto() {
    _autoRun?.stop();
    if (mounted) setState(() => _autoPlaying = false);
  }

  void _selectGame(String game) {
    if (game == 'blackjack') {
      _openBlackjack();
      return;
    }
    if (game == 'highlow') {
      _openHighLow();
      return;
    }
    if (game == 'oddeven') {
      _openOddEven();
      return;
    }
    if (game == 'diceduel') {
      _openDiceDuel();
      return;
    }
    if (game == 'arena') {
      _openArena();
      return;
    }
    setState(() {
      _game = game;
      _message = null;
      _lastNet = null;
      _winningLine = const [];
      _slotPayout = 0;
      _runnerSession = null;
      _runnerOpened = 0;
      _runnerPayout = 0;
      _runnerBust = false;
      _runnerNextMultiplier = null;
      _runnerBoxes = List<bool>.filled(5, false);
    });
  }

  Future<void> _startSelectedGame() async {
    if (_spinning || _autoPlaying || _loading) return;
    if (_chipBalance < _wager) {
      setState(() => _message = '선택한 배팅 포인트가 현재 잔액보다 큽니다.');
      return;
    }
    if (_game == 'runner') {
      if (_autoMode) {
        await _runnerAutoPlay();
      } else {
        await _startRunnerRun();
      }
      return;
    }
    if (_autoMode) {
      await _startAuto();
    } else {
      await _runOnce();
    }
  }

  @override
  Widget build(BuildContext context) {
    final bottom = MediaQuery.of(context).viewInsets.bottom;
    return Padding(
      padding: EdgeInsets.fromLTRB(12, 22, 12, bottom + 12),
      child: Material(
        color: _surface,
        borderRadius: BorderRadius.circular(26),
        child: SafeArea(
          top: false,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(18, 12, 18, 18),
            child: _game == 'hub' ? _buildHub() : _buildGame(),
          ),
        ),
      ),
    );
  }

  Widget _header(String title, IconData icon, {bool back = false}) {
    return Row(
      children: [
        if (back)
          IconButton(
            onPressed: () => _selectGame('hub'),
            icon: const Icon(Icons.arrow_back_rounded, color: Colors.white70),
          ),
        Icon(icon, color: _purple),
        const SizedBox(width: 8),
        Expanded(
          child: Text(
            title,
            style: const TextStyle(
              color: Colors.white,
              fontSize: 20,
              fontWeight: FontWeight.w900,
            ),
          ),
        ),
        IconButton(
          onPressed: () => Navigator.pop(context),
          icon: const Icon(Icons.close_rounded, color: Colors.white54),
        ),
      ],
    );
  }

  Widget _balance() => Container(
    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
    decoration: BoxDecoration(
      color: Colors.black.withValues(alpha: 0.18),
      borderRadius: BorderRadius.circular(14),
    ),
    child: Row(
      children: [
        const Icon(
          Icons.account_balance_wallet_rounded,
          color: _gold,
          size: 18,
        ),
        const SizedBox(width: 7),
        const Text(
          '게임 칩',
          style: TextStyle(color: Colors.white70, fontWeight: FontWeight.w700),
        ),
        const Spacer(),
        Column(
          crossAxisAlignment: CrossAxisAlignment.end,
          children: [
            Text(
              _loading ? '확인 중…' : '$_chipBalance칩',
              style: const TextStyle(
                color: _gold,
                fontSize: 17,
                fontWeight: FontWeight.w900,
              ),
            ),
            Text(
              '리워드 ${_profile.points}P · 환전 불가',
              style: const TextStyle(color: Colors.white38, fontSize: 9),
            ),
          ],
        ),
      ],
    ),
  );

  Widget _buildHub() {
    return SingleChildScrollView(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          _header('머니 칩 놀이터', Icons.casino_rounded),
          const Text(
            '7가지 게임 · 캐릭터 아레나 · 게임 칩 전용',
            style: TextStyle(color: Colors.white54, fontSize: 12),
          ),
          const SizedBox(height: 14),
          _balance(),
          const SizedBox(height: 10),
          _chipActions(),
          const SizedBox(height: 10),
          _arenaCard(),
          _gameCard(
            'slot777',
            '9칸 일확천금 777',
            '3×3 전체가 회전하는 클래식 슬롯',
            Icons.grid_view_rounded,
            const Color(0xFFC084FC),
            '당첨 보드 15% · 당첨 시 2~12배',
          ),
          _gameCard(
            'dropball',
            '드랍볼 곱하기 파이낸스',
            '핀에 튕기며 8칸 중 한 곳에 도착',
            Icons.sports_baseball_rounded,
            const Color(0xFF60A5FA),
            '8칸 12·4·1·0배 · 환수율 95%',
          ),
          _gameCard(
            'runner',
            '동물 상자 러닝 배틀',
            '상자마다 도전 아니면 정산, 직접 선택',
            Icons.pets_rounded,
            const Color(0xFF4FD1C5),
            '상자마다 폭탄 30% · 최대 5.8배',
          ),
          _gameCard(
            'blackjack',
            '클래식 블랙잭 21',
            '52장 덱 · 히트/스탠드/더블 다운',
            Icons.style_rounded,
            const Color(0xFFF6C85F),
            '블랙잭 3:2 · 딜러 17에서 멈춤',
          ),
          _gameCard(
            'highlow',
            '하이로우 세븐',
            '기준 카드보다 높을지 낮을지, 7은 잭팟',
            Icons.swap_vert_rounded,
            const Color(0xFFFB7185),
            '기준 카드별 자동 배당 · 기준 7에서 1.9배 · 7 적중 10배',
          ),
          _gameCard(
            'oddeven',
            '홀짝 주사위',
            '주사위·숫자 하나로 홀/짝 맞히기',
            Icons.casino_rounded,
            const Color(0xFFF6C85F),
            '1d6 또는 1~100 · 적중 1.88배 · 환수율 94%',
          ),
          _gameCard(
            'diceduel',
            '주사위 대전',
            '내 2d6 vs 딜러 2d6, 합계 대결',
            Icons.scatter_plot_rounded,
            const Color(0xFFC084FC),
            '승리 1.88배 · 무승부 원금 환급 · 환수율 94.7%',
          ),
          const SizedBox(height: 8),
          const Text(
            '게임은 리워드 포인트와 분리된 게임 칩으로만 이용합니다. 칩은 현금·리워드 포인트·기프티콘으로 바꿀 수 없습니다. 결과는 서버가 생성하고 확률표는 공개됩니다.',
            textAlign: TextAlign.center,
            style: TextStyle(color: Colors.white38, fontSize: 10, height: 1.4),
          ),
        ],
      ),
    );
  }

  Widget _chipActions() {
    return Row(
      children: [
        Expanded(
          child: OutlinedButton.icon(
            onPressed: _claimingChips ? null : _claimDailyChips,
            style: OutlinedButton.styleFrom(
              foregroundColor: _mint,
              side: BorderSide(color: _mint.withValues(alpha: 0.45)),
              padding: const EdgeInsets.symmetric(vertical: 11),
            ),
            icon: const Icon(Icons.card_giftcard_rounded, size: 17),
            label: const Text(
              '무료 칩 200',
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 12),
            ),
          ),
        ),
        const SizedBox(width: 8),
        Expanded(
          child: OutlinedButton.icon(
            onPressed: _openHonorShop,
            style: OutlinedButton.styleFrom(
              foregroundColor: _gold,
              side: BorderSide(color: _gold.withValues(alpha: 0.45)),
              padding: const EdgeInsets.symmetric(vertical: 11),
            ),
            icon: const Icon(Icons.workspace_premium_rounded, size: 17),
            label: const Text(
              '명예 상점',
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 12),
            ),
          ),
        ),
      ],
    );
  }

  Future<void> _claimDailyChips() async {
    if (_claimingChips) return;
    setState(() => _claimingChips = true);
    try {
      final response = await ApiHttp
          .post(
            Uri.parse(
              '${ApiConstants.baseUrl}/api/chat/community/chips/daily',
            ),
            headers: Session.headers(json: true),
            body: '{}',
          )
          .timeout(const Duration(seconds: 20));
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      if (response.statusCode >= 300) {
        throw Exception(_errorText(body, '무료 칩을 받지 못했습니다.'));
      }
      final claim = body is Map ? body['claim'] : null;
      final balance = claim is Map
          ? (claim['balance'] as num?)?.toInt()
          : null;
      if (!mounted) return;
      setState(() {
        _chipBalance = balance ?? _chipBalance + 200;
        _message = '무료 칩 200개를 받았습니다.';
      });
      HapticFeedback.mediumImpact();
    } catch (error) {
      if (mounted) setState(() => _message = _cleanError(error));
    } finally {
      if (mounted) setState(() => _claimingChips = false);
    }
  }

  Future<void> _openHonorShop() async {
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (_) => _HonorShopSheet(initialChips: _chipBalance),
    );
    if (mounted) await _loadProfile();
  }

  Future<void> _openBlackjack() async {
    await Navigator.of(context).push<void>(
      MaterialPageRoute<void>(
        builder: (_) => BlackjackScreen(
          initialChips: _chipBalance,
          onBalanceChanged: (value) {
            if (mounted) setState(() => _chipBalance = value);
          },
        ),
      ),
    );
    if (mounted) await _loadProfile();
  }

  Future<void> _openHighLow() async {
    await Navigator.of(context).push<void>(
      MaterialPageRoute<void>(
        builder: (_) => HighLowScreen(
          initialChips: _chipBalance,
          onBalanceChanged: (value) {
            if (mounted) setState(() => _chipBalance = value);
          },
        ),
      ),
    );
    if (mounted) await _loadProfile();
  }

  Future<void> _openOddEven() async {
    await Navigator.of(context).push<void>(
      MaterialPageRoute<void>(
        builder: (_) => OddEvenScreen(
          initialChips: _chipBalance,
          onBalanceChanged: (value) {
            if (mounted) setState(() => _chipBalance = value);
          },
        ),
      ),
    );
    if (mounted) await _loadProfile();
  }

  Future<void> _openDiceDuel() async {
    await Navigator.of(context).push<void>(
      MaterialPageRoute<void>(
        builder: (_) => DiceDuelScreen(
          initialChips: _chipBalance,
          onBalanceChanged: (value) {
            if (mounted) setState(() => _chipBalance = value);
          },
        ),
      ),
    );
    if (mounted) await _loadProfile();
  }

  Future<void> _openArena() async {
    await Navigator.of(context).push<void>(
      MaterialPageRoute<void>(
        builder: (_) => ArenaScreen(
          initialChips: _chipBalance,
          onBalanceChanged: (value) {
            if (mounted) setState(() => _chipBalance = value);
          },
        ),
      ),
    );
    if (mounted) await _loadProfile();
  }

  /// 캐릭터 아레나 입구(5단계). 게임 카드보다 먼저 보이는 성장형 콘텐츠입니다.
  Widget _arenaCard() {
    return InkWell(
      onTap: _openArena,
      borderRadius: BorderRadius.circular(18),
      child: Ink(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          gradient: const LinearGradient(
            begin: Alignment.topLeft,
            end: Alignment.bottomRight,
            colors: [Color(0xFF2A1B44), Color(0xFF11212F)],
          ),
          borderRadius: BorderRadius.circular(18),
          border: Border.all(color: const Color(0xFFC084FC).withValues(alpha: 0.45)),
        ),
        child: Row(
          children: [
            Container(
              width: 46,
              height: 46,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: const Color(0xFFC084FC).withValues(alpha: 0.18),
              ),
              child: const Text('⚔️', style: TextStyle(fontSize: 22)),
            ),
            const SizedBox(width: 12),
            const Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '캐릭터 아레나',
                    style: TextStyle(
                      color: Colors.white,
                      fontSize: 15,
                      fontWeight: FontWeight.w900,
                    ),
                  ),
                  SizedBox(height: 3),
                  Text(
                    '장비 구매·장착·강화 +10 · AI & 유저 대전(하루 10회+광고 충전)',
                    style: TextStyle(color: Colors.white70, fontSize: 11),
                  ),
                ],
              ),
            ),
            const Icon(Icons.chevron_right_rounded, color: Colors.white38),
          ],
        ),
      ),
    );
  }

  Widget _gameCard(
    String game,
    String title,
    String subtitle,
    IconData icon,
    Color color,
    String rule,
  ) {
    return Padding(
      padding: const EdgeInsets.only(top: 10),
      child: InkWell(
        onTap: () => _selectGame(game),
        borderRadius: BorderRadius.circular(18),
        child: Ink(
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            color: color.withValues(alpha: 0.10),
            borderRadius: BorderRadius.circular(18),
            border: Border.all(color: color.withValues(alpha: 0.35)),
          ),
          child: Row(
            children: [
              Container(
                width: 45,
                height: 45,
                alignment: Alignment.center,
                decoration: BoxDecoration(
                  color: color.withValues(alpha: 0.18),
                  borderRadius: BorderRadius.circular(14),
                ),
                child: Icon(icon, color: color, size: 25),
              ),
              const SizedBox(width: 11),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      title,
                      style: const TextStyle(
                        color: Colors.white,
                        fontWeight: FontWeight.w900,
                        fontSize: 14,
                      ),
                    ),
                    const SizedBox(height: 3),
                    Text(
                      subtitle,
                      style: const TextStyle(
                        color: Colors.white70,
                        fontSize: 11,
                      ),
                    ),
                    const SizedBox(height: 3),
                    Text(
                      rule,
                      style: TextStyle(
                        color: color,
                        fontSize: 10,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ],
                ),
              ),
              const Icon(Icons.chevron_right_rounded, color: Colors.white54),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildGame() {
    final title = _game == 'slot777'
        ? '9칸 일확천금 777'
        : _game == 'dropball'
        ? '드랍볼 곱하기 파이낸스'
        : '동물 상자 러닝 배틀';
    final icon = _game == 'slot777'
        ? Icons.grid_view_rounded
        : _game == 'dropball'
        ? Icons.sports_baseball_rounded
        : Icons.pets_rounded;
    return SingleChildScrollView(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          _header(title, icon, back: true),
          _balance(),
          const SizedBox(height: 12),
          if (_game == 'slot777')
            _slotView()
          else if (_game == 'dropball')
            _dropballView()
          else
            _runnerView(),
          const SizedBox(height: 12),
          if (_message != null)
            Center(
              child: Text(
                _message!,
                textAlign: TextAlign.center,
                style: TextStyle(
                  color: (_lastNet ?? 0) >= 0 ? _mint : const Color(0xFFFB7185),
                  fontWeight: FontWeight.w800,
                ),
              ),
            ),
          const SizedBox(height: 10),
          _modeControls(),
          const SizedBox(height: 8),
          _wagerControls(),
          const SizedBox(height: 12),
          if (_autoPlaying)
            SizedBox(
              width: double.infinity,
              child: OutlinedButton.icon(
                onPressed: _stopAuto,
                icon: const Icon(Icons.stop_circle_outlined),
                label: const Text('자동 플레이 중지'),
              ),
            ),
          const SizedBox(height: 7),
          const Text(
            '결과는 서버에서 생성·정산됩니다. 게임 확률은 운영 화면의 공개 정책을 따릅니다.',
            textAlign: TextAlign.center,
            style: TextStyle(color: Colors.white38, fontSize: 10, height: 1.4),
          ),
        ],
      ),
    );
  }

  Widget _modeControls() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        PlayModeSelector(
          auto: _autoMode,
          rounds: _repeatCount,
          enabled: !_autoPlaying && !_loading,
          options: const [5, 10, 20],
          accent: _purple,
          onAutoChanged: (value) => setState(() => _autoMode = value),
          onRoundsChanged: (value) => setState(() => _repeatCount = value),
          roundsFieldKey: const ValueKey('arcade-repeat-field'),
        ),
        const SizedBox(height: 6),
        SkipToggle(
          value: _skipAnimation,
          onChanged: (value) => setState(() => _skipAnimation = value),
          label: '연출 스킵 · 회전·낙하 없이 결과 바로 보기',
        ),
      ],
    );
  }

  Widget _wagerControls() {
    if (_game == 'runner') return _runnerControls();
    final busy = _spinning || _autoPlaying || _loading;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        BetAmountPanel(
          rules: _betRules,
          balance: _chipBalance,
          wager: _wager,
          presets: _betPresets,
          accent: _purple,
          enabled: !busy,
          onChanged: (value) => setState(() => _wager = value),
        ),
        const SizedBox(height: 10),
        SizedBox(
          height: 52,
          child: FilledButton.icon(
            onPressed: busy ? null : _startSelectedGame,
            icon: Icon(
              _autoMode ? Icons.autorenew_rounded : Icons.play_arrow_rounded,
            ),
            label: Text(
              _autoMode
                  ? '연속 자동 $_repeatCount회 · $_wager칩'
                  : '$_wager칩으로 시작',
              style: const TextStyle(
                fontSize: 16,
                fontWeight: FontWeight.w900,
              ),
            ),
            style: FilledButton.styleFrom(
              backgroundColor: _purple,
              foregroundColor: Colors.white,
            ),
          ),
        ),
      ],
    );
  }

  Widget _runnerControls() {
    if (_runnerSession != null) {
      final nextMultiplier = _runnerNextMultiplier ?? 0;
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: SizedBox(
                  height: 54,
                  child: FilledButton.icon(
                    onPressed: _spinning ? null : _openRunnerBox,
                    icon: const Icon(Icons.directions_run_rounded),
                    label: Text(
                      '계속 달리기',
                      style: const TextStyle(fontWeight: FontWeight.w900, fontSize: 15),
                    ),
                  ),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: SizedBox(
                  height: 54,
                  child: OutlinedButton.icon(
                    onPressed: _spinning ? null : _cashoutRunner,
                    icon: const Icon(Icons.savings_rounded),
                    label: Text(
                      '지금 정산 ${_runnerPayout}P',
                      style: const TextStyle(fontWeight: FontWeight.w900, fontSize: 14),
                    ),
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            _spinning
                ? ' 다음 상자는 ${nextMultiplier.toStringAsFixed(1)}배입니다.'
                : '계속하면 ${nextMultiplier.toStringAsFixed(1)}배, 멈추면 ${_runnerPayout}P를 확정합니다.',
            textAlign: TextAlign.center,
            style: const TextStyle(color: Colors.white54, fontSize: 11),
          ),
        ],
      );
    }
    final busy = _spinning || _autoPlaying || _loading;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        BetAmountPanel(
          rules: _betRules,
          balance: _chipBalance,
          wager: _wager,
          presets: _betPresets,
          accent: _mint,
          enabled: !busy,
          onChanged: (value) => setState(() => _wager = value),
        ),
        const SizedBox(height: 10),
        SizedBox(
          height: 52,
          child: FilledButton.icon(
            onPressed: busy ? null : _startSelectedGame,
            icon: Icon(
              _autoMode ? Icons.autorenew_rounded : Icons.play_arrow_rounded,
            ),
            label: Text(
              _runnerBust
                  ? '다시 도전'
                  : _autoMode
                  ? '연속 자동 $_repeatCount회 · $_wager칩'
                  : '$_wager칩으로 출발',
              style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w900),
            ),
            style: FilledButton.styleFrom(
              backgroundColor: _mint,
              foregroundColor: const Color(0xFF0B1F24),
            ),
          ),
        ),
      ],
    );
  }

  Widget _slotView() {
    const reelSymbols = ['🍒', '🔔', '⭐', '💎', '7️⃣', '🍋', 'BAR'];
    return Column(
      children: [
        AnimatedBuilder(
          animation: _motionController,
          builder: (context, child) {
            final phase = _motionController.value;
            return Transform.scale(
              scale: 1 + sin(phase * pi) * 0.018,
              child: child,
            );
          },
          child: Container(
            height: 286,
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: const Color(0xFF24173C),
              borderRadius: BorderRadius.circular(20),
              border: Border.all(color: _purple.withValues(alpha: 0.35)),
              boxShadow: [
                BoxShadow(
                  color: _purple.withValues(alpha: 0.22),
                  blurRadius: 18,
                  spreadRadius: 1,
                ),
              ],
            ),
            child: AnimatedBuilder(
              animation: _motionController,
              builder: (context, _) {
                final phase = _motionController.value;
                return Row(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: List.generate(3, (column) {
                    return Expanded(
                      child: Padding(
                        padding: EdgeInsets.only(right: column == 2 ? 0 : 8),
                        child: _reelColumn(
                          column: column,
                          phase: phase,
                          reelSymbols: reelSymbols,
                        ),
                      ),
                    );
                  }),
                );
              },
            ),
          ),
        ),
        const SizedBox(height: 7),
        if (_winningLine.isNotEmpty && !_spinning)
          Container(
            margin: const EdgeInsets.only(bottom: 6),
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
            decoration: BoxDecoration(
              gradient: const LinearGradient(
                colors: [Color(0xFFF6C85F), Color(0xFFC084FC)],
              ),
              borderRadius: BorderRadius.circular(14),
              boxShadow: [
                BoxShadow(
                  color: _gold.withValues(alpha: 0.35),
                  blurRadius: 16,
                  spreadRadius: 1,
                ),
              ],
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Icon(Icons.auto_awesome_rounded, size: 16, color: Color(0xFF24173C)),
                const SizedBox(width: 6),
                TweenAnimationBuilder<double>(
                  tween: Tween<double>(begin: 0, end: _slotPayout.toDouble()),
                  duration: const Duration(milliseconds: 650),
                  builder: (context, value, _) => Text(
                    '당첨 ${value.round()}P',
                    style: const TextStyle(
                      color: Color(0xFF24173C),
                      fontWeight: FontWeight.w900,
                      fontSize: 15,
                    ),
                  ),
                ),
              ],
            ),
          ),
        Text(
          _winningLine.isEmpty
              ? '세로 릴이 가속·고속 회전·감속·탄성 정지합니다 · 당첨 보드 15%'
              : '당첨 줄을 금색으로 표시했습니다 · 배당표 그대로 정산됩니다',
          style: const TextStyle(color: Colors.white54, fontSize: 10),
        ),
      ],
    );
  }

  Widget _reelColumn({
    required int column,
    required double phase,
    required List<String> reelSymbols,
  }) {
    final rowDelay = column * 0.11;
    final stopPhase = ((phase - rowDelay) / 0.78).clamp(0.0, 1.0);
    final rolling = _spinning && stopPhase < 1.0;
    final easing = Curves.easeOutCubic.transform(stopPhase);
    final bounce = !rolling && _spinning
        ? sin(((stopPhase - 1.0).clamp(0.0, 1.0)) * pi * 2.4) * 8
        : 0.0;
    final blur = rolling ? 1.8 + sin(phase * pi * 16).abs() * 1.2 : 0.0;
    return Column(
      children: List.generate(3, (row) {
        final index = row * 3 + column;
        final finalSymbol = _slotBoard[index];
        final travel = rolling
            ? -((phase * 950 + column * 85) % (reelSymbols.length * 46))
            : 0.0;
        final strip = Column(
          mainAxisSize: MainAxisSize.min,
          children: List.generate(9, (i) {
            return SizedBox(
              height: 46,
              child: Center(
                child: Text(
                  reelSymbols[(i + column * 2) % reelSymbols.length],
                  style: const TextStyle(fontSize: 29),
                ),
              ),
            );
          }),
        );
        final symbol = Text(finalSymbol, style: const TextStyle(fontSize: 31));
        final isWin = !_spinning && _winningLine.contains(index);
        final winPulse = isWin ? (1 + sin(_motionController.value * pi * 2) * 0.04) : 1.0;
        return SizedBox(
          height: 78,
          child: Padding(
            padding: EdgeInsets.only(bottom: row == 2 ? 0 : 8),
            child: ClipRRect(
              borderRadius: BorderRadius.circular(12),
              child: DecoratedBox(
                decoration: BoxDecoration(
                  color: isWin
                      ? _gold.withValues(alpha: 0.22)
                      : rolling
                      ? const Color(0xFF35214E)
                      : Colors.white.withValues(alpha: 0.08),
                  border: Border.all(
                    color: isWin
                        ? _gold
                        : _gold.withValues(alpha: rolling ? 0.75 : 0.38),
                    width: isWin ? 2 : 1,
                  ),
                  borderRadius: BorderRadius.circular(12),
                  boxShadow: isWin
                      ? [
                          BoxShadow(
                            color: _gold.withValues(alpha: 0.45),
                            blurRadius: 14,
                            spreadRadius: 1,
                          ),
                        ]
                      : const [],
                ),
                child: Center(
                  child: rolling
                      ? ImageFiltered(
                          imageFilter: ui.ImageFilter.blur(
                            sigmaX: 0,
                            sigmaY: blur,
                          ),
                          child: Transform.translate(
                            offset: Offset(0, travel),
                            child: strip,
                          ),
                        )
                      : Transform.scale(
                          scale: winPulse,
                          child: Transform.translate(
                            offset: Offset(0, bounce + easing * 0),
                            child: symbol,
                          ),
                        ),
                ),
              ),
            ),
          ),
        );
      }),
    );
  }

  Widget _dropballView() {
    const bucketMultipliers = [12, 4, 1, 0, 0, 1, 4, 12];
    const bucketLabels = ['12배', '4배', '1배', '꽝', '꽝', '1배', '4배', '12배'];
    final landed = !_spinning && _path.isNotEmpty;
    return Column(
      children: [
        LayoutBuilder(
          builder: (context, constraints) {
            final width = constraints.maxWidth;
            const boardHeight = 248.0;
            const pegHeight = 178.0;
            return AnimatedBuilder(
              animation: _motionController,
              builder: (context, child) {
                final path = _path;
                final progress = _motionController.value;
                final rawIndex = path.isEmpty
                    ? 0.0
                    : progress * (path.length - 1);
                final index = path.isEmpty
                    ? 0
                    : rawIndex.floor().clamp(0, path.length - 1);
                final next = path.isEmpty
                    ? 0
                    : (index + 1).clamp(0, path.length - 1);
                final fraction = path.isEmpty ? 0.0 : rawIndex - index;
                final xPercent = path.isEmpty
                    ? 50.0
                    : (path[index]['x'] as num).toDouble() * (1 - fraction) +
                          (path[next]['x'] as num).toDouble() * fraction;
                final yPercent = path.isEmpty
                    ? 0.0
                    : (path[index]['y'] as num).toDouble() * (1 - fraction) +
                          (path[next]['y'] as num).toDouble() * fraction;
                final ballLeft = (xPercent / 100) * width - 10;
                final ballTop = (yPercent / 100) * pegHeight;
                return SizedBox(
                  height: boardHeight,
                  width: width,
                  child: Stack(
                    clipBehavior: Clip.none,
                    children: [
                      // 보드 판
                      Positioned.fill(
                        child: DecoratedBox(
                          decoration: BoxDecoration(
                            gradient: const LinearGradient(
                              begin: Alignment.topCenter,
                              end: Alignment.bottomCenter,
                              colors: [Color(0xFF0C1C32), Color(0xFF07131F)],
                            ),
                            borderRadius: BorderRadius.circular(20),
                            border: Border.all(
                              color: const Color(0xFF60A5FA).withValues(alpha: 0.35),
                            ),
                          ),
                        ),
                      ),
                      // 핀 7단 피라미드 — 구슬이 튕기는 위치와 정확히 일치합니다.
                      for (var row = 1; row <= 7; row++)
                        for (var peg = 0; peg <= row; peg++)
                          Positioned(
                            left:
                                (50 + (peg - row / 2) * 12.5) / 100 * width - 3,
                            top: (8 + (row - 1) * (78 / 7)) / 100 * pegHeight - 3,
                            child: Container(
                              width: 6,
                              height: 6,
                              decoration: BoxDecoration(
                                color: Colors.white.withValues(alpha: 0.55),
                                shape: BoxShape.circle,
                                boxShadow: [
                                  BoxShadow(
                                    color: const Color(
                                      0xFF60A5FA,
                                    ).withValues(alpha: 0.35),
                                    blurRadius: 4,
                                  ),
                                ],
                              ),
                            ),
                          ),
                      // 구슬
                      if (path.isNotEmpty)
                        Positioned(
                          left: ballLeft,
                          top: ballTop,
                          child: Container(
                            width: 20,
                            height: 20,
                            decoration: BoxDecoration(
                              gradient: const RadialGradient(
                                colors: [Color(0xFFBAE6FD), Color(0xFF60A5FA)],
                              ),
                              shape: BoxShape.circle,
                              boxShadow: [
                                BoxShadow(
                                  color: const Color(
                                    0xFF60A5FA,
                                  ).withValues(alpha: 0.8),
                                  blurRadius: 14,
                                ),
                              ],
                            ),
                          ),
                        ),
                      // 배율 칸 8개 — 서버가 돌려준 칸과 같은 순서입니다.
                      for (var bucket = 0; bucket < 8; bucket++)
                        Positioned(
                          left: bucket / 8 * width + 2,
                          width: width / 8 - 4,
                          top: boardHeight - 58,
                          height: 46,
                          child: AnimatedContainer(
                            duration: const Duration(milliseconds: 220),
                            alignment: Alignment.center,
                            decoration: BoxDecoration(
                              color: landed && _dropBucket == bucket
                                  ? bucketMultipliers[bucket] >= 4
                                        ? _gold.withValues(alpha: 0.85)
                                        : const Color(
                                            0xFF60A5FA,
                                          ).withValues(alpha: 0.55)
                                  : Colors.white.withValues(alpha: 0.06),
                              borderRadius: BorderRadius.circular(10),
                              border: Border.all(
                                color: landed && _dropBucket == bucket
                                    ? Colors.white
                                    : Colors.white24,
                                width: landed && _dropBucket == bucket ? 2 : 1,
                              ),
                            ),
                            child: Column(
                              mainAxisAlignment: MainAxisAlignment.center,
                              children: [
                                Text(
                                  bucketLabels[bucket],
                                  style: TextStyle(
                                    fontSize: 11,
                                    fontWeight: FontWeight.w900,
                                    color: landed && _dropBucket == bucket
                                        ? Colors.black87
                                        : Colors.white70,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                    ],
                  ),
                );
              },
            );
          },
        ),
        const SizedBox(height: 7),
        Text(
          _dropLabel.isEmpty
              ? '핀 7단 · 좌/우 50% · 8칸 배율 12·4·1·0·0·1·4·12배'
              : '도착: $_dropLabel · ${_dropBucket + 1}번 칸 · 환수율 95.3%',
          textAlign: TextAlign.center,
          style: const TextStyle(color: Colors.white54, fontSize: 10),
        ),
      ],
    );
  }

  Widget _runnerView() {
    final animalEmoji = _animal == '고양이'
        ? '🐈'
        : _animal == '강아지'
        ? '🐕'
        : _animal == '여우'
        ? '🦊'
        : '🐇';
    const multipliers = [1.3, 1.9, 2.8, 4.0, 5.8];
    final running = _runnerSession != null;
    return Column(
      children: [
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceEvenly,
          children: ['고양이', '강아지', '여우', '토끼'].map((animal) {
            return ChoiceChip(
              label: Text(animal),
              selected: _animal == animal,
              onSelected: _spinning || _autoPlaying || running
                  ? null
                  : (_) => setState(() => _animal = animal),
              selectedColor: chipSelectedFill(_mint, amount: 0.26),
              backgroundColor: kChipSurface,
              disabledColor: kChipSurfaceDisabled,
              side: BorderSide(color: _animal == animal ? _mint : kChipBorder),
              labelStyle: TextStyle(
                color: _animal == animal ? _mint : Colors.white70,
                fontWeight: FontWeight.w700,
              ),
            );
          }).toList(),
        ),
        const SizedBox(height: 8),
        LayoutBuilder(
          builder: (context, constraints) {
            final width = constraints.maxWidth;
            final step = (width - 84) / 5;
            final runnerLeft = 24 + _runnerOpened * step;
            return AnimatedBuilder(
              animation: _runnerController,
              builder: (context, child) {
                final hop = sin(_runnerController.value * pi) * 10;
                return Container(
                  height: 168,
                  width: width,
                  decoration: BoxDecoration(
                    gradient: const LinearGradient(
                      begin: Alignment.topCenter,
                      end: Alignment.bottomCenter,
                      colors: [Color(0xFF132A31), Color(0xFF0A1A1F)],
                    ),
                    borderRadius: BorderRadius.circular(20),
                    border: Border.all(
                      color: _runnerBust
                          ? Colors.redAccent.withValues(alpha: 0.8)
                          : _mint.withValues(alpha: 0.35),
                      width: _runnerBust ? 2 : 1,
                    ),
                  ),
                  child: Stack(
                    children: [
                      // 트랙
                      Positioned(
                        left: 14,
                        right: 14,
                        bottom: 34,
                        child: Container(
                          height: 4,
                          decoration: BoxDecoration(
                            color: Colors.white24,
                            borderRadius: BorderRadius.circular(2),
                          ),
                        ),
                      ),
                      // 5개 상자 — 열었으면 결과, 아니면 물음표
                      for (var box = 0; box < 5; box++)
                        Positioned(
                          left: 24 + box * step + step / 2 - 15,
                          bottom: 42,
                          child: Column(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Text(
                                _runnerBoxes[box]
                                    ? _runnerBust && box == _runnerOpened - 1
                                          ? '💥'
                                          : '🎁'
                                    : '📦',
                                style: const TextStyle(fontSize: 24),
                              ),
                              const SizedBox(height: 3),
                              Text(
                                '${multipliers[box]}배',
                                style: TextStyle(
                                  fontSize: 9,
                                  fontWeight: FontWeight.w800,
                                  color: _runnerBoxes[box]
                                      ? _mint
                                      : Colors.white38,
                                ),
                              ),
                            ],
                          ),
                        ),
                      // 동물
                      AnimatedPositioned(
                        duration: const Duration(milliseconds: 260),
                        curve: Curves.easeOutCubic,
                        left: runnerLeft,
                        bottom: 56 + hop,
                        child: Text(
                          _runnerBust ? '💥' : animalEmoji,
                          style: const TextStyle(fontSize: 38),
                        ),
                      ),
                      // 진행 상태
                      Positioned(
                        left: 12,
                        right: 12,
                        top: 10,
                        child: Center(
                          child: Text(
                            _runnerBust
                                ? 'GAME OVER · $_runnerOpened번째 상자가 폭탄'
                                : running
                                ? _runnerSettling
                                      ? '상자를 여는 중… 두근두근'
                                      : '$_runnerOpened개 통과 · 지금 멈추면 ${_runnerPayout}P'
                                : '상자 앞에서 계속 또는 정산을 선택하세요',
                            style: TextStyle(
                              color: _runnerBust ? Colors.redAccent : Colors.white70,
                              fontWeight: FontWeight.w800,
                              fontSize: 11,
                            ),
                          ),
                        ),
                      ),
                    ],
                  ),
                );
              },
            );
          },
        ),
        const SizedBox(height: 7),
        const Text(
          '상자마다 폭탄 30% · 배율 1.3 → 1.9 → 2.8 → 4.0 → 5.8배 · 도전은 직접 선택합니다.',
          textAlign: TextAlign.center,
          style: TextStyle(color: Colors.white54, fontSize: 10),
        ),
      ],
    );
  }
}

class _HonorShopSheet extends StatefulWidget {
  const _HonorShopSheet({required this.initialChips});

  final int initialChips;

  @override
  State<_HonorShopSheet> createState() => _HonorShopSheetState();
}

class _HonorShopSheetState extends State<_HonorShopSheet> {
  static const _surface = Color(0xFF10233B);
  static const _gold = Color(0xFFF6C85F);
  static const _mint = Color(0xFF4FD1C5);
  static const _purple = Color(0xFFC084FC);

  late int _chips;
  List<_HonorItem> _items = const [];
  bool _loading = true;
  String? _busyItem;
  String? _message;

  @override
  void initState() {
    super.initState();
    _chips = widget.initialChips;
    _load();
  }

  Future<void> _load() async {
    try {
      final response = await ApiHttp
          .get(
            Uri.parse('${ApiConstants.baseUrl}/api/chat/community/honor/items'),
            headers: Session.headers(),
          )
          .timeout(const Duration(seconds: 18));
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      if (response.statusCode >= 300) {
        throw Exception(_errorText(body, '상점을 불러오지 못했습니다.'));
      }
      if (!mounted) return;
      setState(() {
        _chips = (body is Map ? (body['chips'] as num?)?.toInt() : null) ?? _chips;
        final rawItems = body is Map ? body['items'] : null;
        _items = rawItems is List
            ? rawItems
                  .whereType<Map>()
                  .map(
                    (item) => _HonorItem.fromJson(
                      Map<String, dynamic>.from(item),
                    ),
                  )
                  .toList()
            : const [];
        _loading = false;
      });
    } catch (error) {
      if (mounted) {
        setState(() {
          _loading = false;
          _message = _cleanError(error);
        });
      }
    }
  }

  Future<void> _unlock(_HonorItem item) async {
    if (_busyItem != null) return;
    setState(() {
      _busyItem = item.id;
      _message = null;
    });
    try {
      final response = await ApiHttp
          .post(
            Uri.parse(
              '${ApiConstants.baseUrl}/api/chat/community/honor/items/unlock',
            ),
            headers: Session.headers(json: true),
            body: jsonEncode({
              'item_id': item.id,
              'request_id': DateTime.now().microsecondsSinceEpoch.toString(),
            }),
          )
          .timeout(const Duration(seconds: 20));
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      if (response.statusCode >= 300) {
        throw Exception(_errorText(body, '구매하지 못했습니다.'));
      }
      HapticFeedback.mediumImpact();
      await _load();
      if (mounted) setState(() => _message = '${item.name} 구매 완료!');
    } catch (error) {
      if (mounted) setState(() => _message = _cleanError(error));
    } finally {
      if (mounted) setState(() => _busyItem = null);
    }
  }

  Future<void> _toggleEquip(_HonorItem item) async {
    if (_busyItem != null) return;
    setState(() {
      _busyItem = item.id;
      _message = null;
    });
    try {
      final response = await ApiHttp
          .post(
            Uri.parse(
              '${ApiConstants.baseUrl}/api/chat/community/honor/items/equip',
            ),
            headers: Session.headers(json: true),
            body: jsonEncode({
              'item_id': item.id,
              'equipped': !item.equipped,
            }),
          )
          .timeout(const Duration(seconds: 18));
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      if (response.statusCode >= 300) {
        throw Exception(_errorText(body, '장착하지 못했습니다.'));
      }
      HapticFeedback.selectionClick();
      await _load();
    } catch (error) {
      if (mounted) setState(() => _message = _cleanError(error));
    } finally {
      if (mounted) setState(() => _busyItem = null);
    }
  }

  String _cleanError(Object error) =>
      error.toString().replaceFirst('Exception: ', '');

  String _errorText(dynamic body, String fallback) {
    final detail = body is Map ? body['detail'] : null;
    if (detail is List) {
      return detail
          .map(
            (item) =>
                item is Map ? item['msg'] ?? item.toString() : item.toString(),
          )
          .join(' ');
    }
    if (detail is Map) return detail['msg']?.toString() ?? fallback;
    return detail?.toString() ?? fallback;
  }

  @override
  Widget build(BuildContext context) {
    return FractionallySizedBox(
      heightFactor: 0.86,
      child: Material(
        color: _surface,
        borderRadius: const BorderRadius.vertical(top: Radius.circular(26)),
        child: SafeArea(
          top: false,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(18, 14, 18, 18),
            child: Column(
              children: [
                Row(
                  children: [
                    const Icon(Icons.workspace_premium_rounded, color: _gold),
                    const SizedBox(width: 8),
                    const Expanded(
                      child: Text(
                        '명예 상점',
                        style: TextStyle(
                          color: Colors.white,
                          fontSize: 20,
                          fontWeight: FontWeight.w900,
                        ),
                      ),
                    ),
                    Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 11,
                        vertical: 7,
                      ),
                      decoration: BoxDecoration(
                        color: Colors.black.withValues(alpha: 0.22),
                        borderRadius: BorderRadius.circular(12),
                      ),
                      child: Text(
                        '$_chips 칩',
                        style: const TextStyle(
                          color: _gold,
                          fontWeight: FontWeight.w900,
                        ),
                      ),
                    ),
                    IconButton(
                      onPressed: () => Navigator.pop(context),
                      icon: const Icon(
                        Icons.close_rounded,
                        color: Colors.white54,
                      ),
                    ),
                  ],
                ),
                const Text(
                  '게임 칩으로 칭호·프로필 테두리·광고 제거권을 삽니다. 산 아이템은 리워드 포인트나 현금 가치가 없습니다.',
                  style: TextStyle(color: Colors.white54, fontSize: 11),
                ),
                if (_message != null)
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Text(
                      _message!,
                      style: const TextStyle(color: _mint, fontSize: 12),
                    ),
                  ),
                const SizedBox(height: 10),
                Expanded(
                  child: _loading
                      ? const Center(
                          child: CircularProgressIndicator(color: _gold),
                        )
                      : ListView.separated(
                          itemCount: _items.length,
                          separatorBuilder: (_, _) => const SizedBox(height: 8),
                          itemBuilder: (context, index) {
                            return _tile(_items[index]);
                          },
                        ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _tile(_HonorItem item) {
    final busy = _busyItem == item.id;
    final equippable = item.type == 'title' || item.type == 'frame';
    return Container(
      padding: const EdgeInsets.all(13),
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: 0.04),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(
          color: item.equipped
              ? _gold.withValues(alpha: 0.55)
              : Colors.white.withValues(alpha: 0.08),
        ),
      ),
      child: Row(
        children: [
          Text(item.emoji, style: const TextStyle(fontSize: 26)),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  item.name,
                  style: const TextStyle(
                    color: Colors.white,
                    fontWeight: FontWeight.w900,
                    fontSize: 13,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  item.description,
                  style: const TextStyle(color: Colors.white54, fontSize: 10),
                ),
                const SizedBox(height: 3),
                Text(
                  item.durationDays == null
                      ? '${item.priceChips}칩 · 영구'
                      : '${item.priceChips}칩 · ${item.durationDays}일',
                  style: TextStyle(
                    color: item.affordable ? _gold : Colors.white38,
                    fontSize: 11,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(width: 8),
          if (item.owned && equippable)
            OutlinedButton(
              onPressed: busy ? null : () => _toggleEquip(item),
              style: OutlinedButton.styleFrom(
                foregroundColor: item.equipped ? _gold : Colors.white70,
                side: BorderSide(
                  color: item.equipped
                      ? _gold
                      : Colors.white.withValues(alpha: 0.25),
                ),
                padding: const EdgeInsets.symmetric(horizontal: 11),
              ),
              child: Text(
                busy
                    ? '...'
                    : item.equipped
                    ? '해제'
                    : '장착',
                style: const TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w800,
                ),
              ),
            )
          else if (item.owned)
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 6),
              decoration: BoxDecoration(
                color: _mint.withValues(alpha: 0.14),
                borderRadius: BorderRadius.circular(9),
              ),
              child: const Text(
                '사용 중',
                style: TextStyle(
                  color: _mint,
                  fontSize: 10,
                  fontWeight: FontWeight.w800,
                ),
              ),
            )
          else
            FilledButton(
              onPressed: busy || !item.affordable ? null : () => _unlock(item),
              style: FilledButton.styleFrom(
                backgroundColor: _purple,
                foregroundColor: Colors.white,
                padding: const EdgeInsets.symmetric(horizontal: 12),
              ),
              child: Text(
                busy ? '...' : '구매',
                style: const TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w900,
                ),
              ),
            ),
        ],
      ),
    );
  }
}

class _HonorItem {
  const _HonorItem({
    required this.id,
    required this.name,
    required this.emoji,
    required this.type,
    required this.priceChips,
    required this.durationDays,
    required this.description,
    required this.owned,
    required this.equipped,
    required this.affordable,
  });

  final String id;
  final String name;
  final String emoji;
  final String type;
  final int priceChips;
  final int? durationDays;
  final String description;
  final bool owned;
  final bool equipped;
  final bool affordable;

  factory _HonorItem.fromJson(Map<String, dynamic> json) {
    return _HonorItem(
      id: json['id']?.toString() ?? '',
      name: json['name']?.toString() ?? '',
      emoji: json['emoji']?.toString() ?? '🎖️',
      type: json['type']?.toString() ?? 'title',
      priceChips: (json['price_chips'] as num?)?.toInt() ?? 0,
      durationDays: (json['duration_days'] as num?)?.toInt(),
      description: json['description']?.toString() ?? '',
      owned: json['owned'] == true,
      equipped: json['equipped'] == true,
      affordable: json['affordable'] == true,
    );
  }
}

class _CommunityProfile {
  const _CommunityProfile({
    required this.points,
    required this.level,
    required this.title,
    required this.badge,
    required this.nextLevelPoints,
  });

  const _CommunityProfile.empty()
    : points = 0,
      level = 1,
      title = '새싹 개미',
      badge = '🌱',
      nextLevelPoints = 60;

  final int points;
  final int level;
  final String title;
  final String badge;
  final int? nextLevelPoints;

  factory _CommunityProfile.fromJson(Map<String, dynamic> json) {
    return _CommunityProfile(
      points: (json['points'] as num?)?.toInt() ?? 0,
      level: (json['level'] as num?)?.toInt() ?? 1,
      title: json['title']?.toString() ?? '새싹 개미',
      badge: json['badge']?.toString() ?? '🌱',
      nextLevelPoints: (json['next_level_points'] as num?)?.toInt(),
    );
  }
}

class _LiveMessage {
  const _LiveMessage({
    required this.id,
    required this.nickname,
    required this.body,
    required this.createdAt,
    required this.profile,
    required this.rewardPoints,
  });

  final String id;
  final String nickname;
  final String body;
  final DateTime? createdAt;
  final _CommunityProfile profile;
  final int rewardPoints;

  factory _LiveMessage.fromJson(Map<String, dynamic> json) {
    final rawProfile = json['profile'];
    return _LiveMessage(
      id: json['id']?.toString() ?? '',
      nickname: json['nickname']?.toString() ?? '익명 개미',
      body: json['body']?.toString() ?? '',
      createdAt: DateTime.tryParse(
        json['created_at']?.toString() ?? '',
      )?.toLocal(),
      profile: rawProfile is Map
          ? _CommunityProfile.fromJson(Map<String, dynamic>.from(rawProfile))
          : const _CommunityProfile.empty(),
      rewardPoints: json['reward'] is Map
          ? ((json['reward'] as Map)['awarded'] as num?)?.toInt() ?? 0
          : 0,
    );
  }
}

class _CommunityPost {
  const _CommunityPost({
    required this.id,
    required this.kind,
    required this.nickname,
    required this.body,
    required this.ticker,
    required this.performance,
    required this.createdAt,
    required this.reactions,
    required this.commentCount,
    required this.comments,
    this.category,
    this.returnPct,
    this.verificationNote,
  });

  final String id;
  final String kind;
  final String nickname;
  final String body;
  final String? ticker;
  final double? performance;
  final DateTime? createdAt;
  final Map<String, int> reactions;
  final int commentCount;
  final List<_CommunityComment> comments;
  final String? category;
  final double? returnPct;
  final String? verificationNote;

  factory _CommunityPost.fromJson(Map<String, dynamic> json) {
    final rawReactions = json['reactions'];
    final reactions = <String, int>{};
    if (rawReactions is Map) {
      for (final entry in rawReactions.entries) {
        reactions[entry.key.toString()] = (entry.value as num?)?.toInt() ?? 0;
      }
    }
    final rawComments = json['comments'];
    final comments = rawComments is List
        ? rawComments
              .whereType<Map>()
              .map(
                (item) =>
                    _CommunityComment.fromJson(Map<String, dynamic>.from(item)),
              )
              .toList()
        : const <_CommunityComment>[];
    return _CommunityPost(
      id: json['id']?.toString() ?? '',
      kind: json['kind']?.toString() ?? 'lounge',
      nickname: json['nickname']?.toString() ?? '익명 개미',
      body: json['body']?.toString() ?? '',
      ticker: json['ticker']?.toString(),
      performance: (json['performance'] as num?)?.toDouble(),
      createdAt: DateTime.tryParse(
        json['created_at']?.toString() ?? '',
      )?.toLocal(),
      reactions: reactions,
      commentCount: (json['comment_count'] as num?)?.toInt() ?? 0,
      comments: comments,
      category: json['category']?.toString(),
      returnPct: (json['return_pct'] as num?)?.toDouble(),
      verificationNote: json['verification_note']?.toString(),
    );
  }

  String get performanceLabel => performance == null
      ? ''
      : '${performance! >= 0 ? '+' : ''}${performance!.toStringAsFixed(1)}%';

  String get timeAgo {
    if (createdAt == null) return '방금 전';
    final difference = DateTime.now().difference(createdAt!);
    if (difference.inDays > 0) return '${difference.inDays}일 전';
    if (difference.inHours > 0) return '${difference.inHours}시간 전';
    if (difference.inMinutes > 0) return '${difference.inMinutes}분 전';
    return '방금 전';
  }
}

class _CommunityComment {
  const _CommunityComment({
    required this.id,
    required this.nickname,
    required this.body,
    required this.createdAt,
  });

  final String id;
  final String nickname;
  final String body;
  final DateTime? createdAt;

  factory _CommunityComment.fromJson(Map<String, dynamic> json) {
    return _CommunityComment(
      id: json['id']?.toString() ?? '',
      nickname: json['nickname']?.toString() ?? '익명 개미',
      body: json['body']?.toString() ?? '',
      createdAt: DateTime.tryParse(
        json['created_at']?.toString() ?? '',
      )?.toLocal(),
    );
  }

  String get timeAgo {
    if (createdAt == null) return '방금 전';
    final difference = DateTime.now().difference(createdAt!);
    if (difference.inDays > 0) return '${difference.inDays}일 전';
    if (difference.inHours > 0) return '${difference.inHours}시간 전';
    if (difference.inMinutes > 0) return '${difference.inMinutes}분 전';
    return '방금 전';
  }
}

class _KindConfig {
  const _KindConfig(this.label, this.icon, this.color);
  final String label;
  final IconData icon;
  final Color color;
}

// ---------------------------------------------------------------------------
// 주간 랭킹전 — 이번 주 게임 칩 획득 Top 3 + 내 순위
// ---------------------------------------------------------------------------

class _WeeklyLeaderboardCard extends StatefulWidget {
  const _WeeklyLeaderboardCard();

  @override
  State<_WeeklyLeaderboardCard> createState() => _WeeklyLeaderboardCardState();
}

class _WeeklyLeaderboardCardState extends State<_WeeklyLeaderboardCard> {
  static const _gold = Color(0xFFF6C85F);

  _WeeklyBoard? _board;
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final response = await ApiHttp
          .get(
            Uri.parse(
              '${ApiConstants.baseUrl}/api/chat/community/leaderboard/weekly?limit=3',
            ),
            headers: Session.headers(),
          )
          .timeout(const Duration(seconds: 15));
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      if (response.statusCode != 200 || body is! Map) {
        throw Exception('주간 랭킹을 불러오지 못했습니다.');
      }
      if (!mounted) return;
      setState(() {
        _board = _WeeklyBoard.fromJson(Map<String, dynamic>.from(body));
        _loading = false;
      });
    } catch (error) {
      if (mounted) {
        setState(() {
          _loading = false;
          _error = error.toString().replaceFirst('Exception: ', '');
        });
      }
    }
  }

  Future<void> _open() async {
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (_) => const _WeeklyLeaderboardSheet(),
    );
    if (mounted) await _load();
  }

  @override
  Widget build(BuildContext context) {
    final board = _board;
    final entries = board?.entries ?? const <_WeeklyEntry>[];
    return InkWell(
      onTap: _open,
      borderRadius: BorderRadius.circular(22),
      child: Ink(
        padding: const EdgeInsets.fromLTRB(16, 14, 16, 14),
        decoration: BoxDecoration(
          gradient: const LinearGradient(
            colors: [Color(0xFF2C2140), Color(0xFF14233A)],
            begin: Alignment.topLeft,
            end: Alignment.bottomRight,
          ),
          borderRadius: BorderRadius.circular(22),
          border: Border.all(color: _gold.withValues(alpha: 0.32)),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Text('🏆', style: TextStyle(fontSize: 18)),
                const SizedBox(width: 8),
                const Expanded(
                  child: Text(
                    '주간 랭킹전',
                    style: TextStyle(
                      color: Colors.white,
                      fontWeight: FontWeight.w900,
                      fontSize: 15,
                    ),
                  ),
                ),
                Text(
                  board == null ? '이번 주' : board.weekLabel,
                  style: const TextStyle(color: Colors.white38, fontSize: 10),
                ),
                const Icon(Icons.chevron_right_rounded, color: Colors.white54),
              ],
            ),
            const SizedBox(height: 10),
            if (_loading)
              const Padding(
                padding: EdgeInsets.symmetric(vertical: 14),
                child: Center(
                  child: SizedBox(
                    width: 20,
                    height: 20,
                    child: CircularProgressIndicator(
                      strokeWidth: 2,
                      color: _gold,
                    ),
                  ),
                ),
              )
            else if (_error != null)
              Text(
                _error!,
                style: const TextStyle(color: Colors.white54, fontSize: 11),
              )
            else if (entries.isEmpty)
              const Text(
                '이번 주 첫 칩 획득의 주인공이 되어 보세요. 게임에서 딴 칩만 집계됩니다.',
                style: TextStyle(color: Colors.white54, fontSize: 11, height: 1.4),
              )
            else
              Row(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  for (var index = 0; index < 3; index++)
                    Expanded(
                      child: _podium(
                        index < entries.length ? entries[index] : null,
                        index,
                      ),
                    ),
                ],
              ),
            const SizedBox(height: 10),
            Row(
              children: [
                const Icon(Icons.person_rounded, color: Colors.white38, size: 14),
                const SizedBox(width: 5),
                Expanded(
                  child: Text(
                    board?.myRank == null
                        ? '게임에서 칩을 따면 내 순위가 여기에 표시됩니다.'
                        : '내 순위 ${board!.myRank}위 · 이번 주 ${board.myChips}칩 획득',
                    style: const TextStyle(color: Colors.white54, fontSize: 10),
                  ),
                ),
                if (board?.lastKingNickname != null)
                  Text(
                    '👑 지난주 ${board!.lastKingNickname}',
                    style: const TextStyle(color: _gold, fontSize: 10),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _podium(_WeeklyEntry? entry, int index) {
    final heights = [58.0, 44.0, 38.0];
    final medals = ['🥇', '🥈', '🥉'];
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 3),
      child: Column(
        children: [
          Text(medals[index], style: const TextStyle(fontSize: 16)),
          const SizedBox(height: 3),
          Text(
            entry?.displayName ?? '—',
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(
              color: Colors.white,
              fontSize: 10,
              fontWeight: FontWeight.w800,
            ),
          ),
          const SizedBox(height: 2),
          Text(
            entry == null ? '' : '${entry.chipsWon}칩',
            style: const TextStyle(color: _gold, fontSize: 10),
          ),
          const SizedBox(height: 4),
          Container(
            height: heights[index],
            decoration: BoxDecoration(
              gradient: LinearGradient(
                begin: Alignment.topCenter,
                end: Alignment.bottomCenter,
                colors: [
                  _gold.withValues(alpha: 0.30 - index * 0.07),
                  _gold.withValues(alpha: 0.04),
                ],
              ),
              borderRadius: const BorderRadius.vertical(top: Radius.circular(8)),
              border: Border.all(color: _gold.withValues(alpha: 0.25)),
            ),
            alignment: Alignment.center,
            child: Text(
              entry?.titleEmoji ?? '${index + 1}',
              style: const TextStyle(fontSize: 15),
            ),
          ),
        ],
      ),
    );
  }
}

class _WeeklyLeaderboardSheet extends StatefulWidget {
  const _WeeklyLeaderboardSheet();

  @override
  State<_WeeklyLeaderboardSheet> createState() => _WeeklyLeaderboardSheetState();
}

class _WeeklyLeaderboardSheetState extends State<_WeeklyLeaderboardSheet> {
  static const _surface = Color(0xFF10233B);
  static const _gold = Color(0xFFF6C85F);

  _WeeklyBoard? _board;
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final response = await ApiHttp
          .get(
            Uri.parse(
              '${ApiConstants.baseUrl}/api/chat/community/leaderboard/weekly?limit=20',
            ),
            headers: Session.headers(),
          )
          .timeout(const Duration(seconds: 15));
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      if (response.statusCode != 200 || body is! Map) {
        throw Exception('주간 랭킹을 불러오지 못했습니다.');
      }
      if (!mounted) return;
      setState(() {
        _board = _WeeklyBoard.fromJson(Map<String, dynamic>.from(body));
        _loading = false;
      });
    } catch (error) {
      if (mounted) {
        setState(() {
          _loading = false;
          _error = error.toString().replaceFirst('Exception: ', '');
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final bottom = MediaQuery.of(context).viewInsets.bottom;
    final board = _board;
    return Padding(
      padding: EdgeInsets.fromLTRB(12, 22, 12, bottom + 12),
      child: Material(
        color: _surface,
        borderRadius: BorderRadius.circular(26),
        child: SafeArea(
          top: false,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(18, 12, 18, 18),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Row(
                  children: [
                    const Text('🏆', style: TextStyle(fontSize: 20)),
                    const SizedBox(width: 8),
                    const Expanded(
                      child: Text(
                        '주간 랭킹전',
                        style: TextStyle(
                          color: Colors.white,
                          fontSize: 19,
                          fontWeight: FontWeight.w900,
                        ),
                      ),
                    ),
                    IconButton(
                      onPressed: () => Navigator.pop(context),
                      icon: const Icon(Icons.close_rounded, color: Colors.white54),
                    ),
                  ],
                ),
                Text(
                  board == null
                      ? '이번 주 게임 칩 획득 순위'
                      : '${board.weekLabel} · 게임 칩 획득 기준',
                  style: const TextStyle(color: Colors.white54, fontSize: 11),
                ),
                const SizedBox(height: 12),
                if (_loading)
                  const Padding(
                    padding: EdgeInsets.symmetric(vertical: 40),
                    child: CircularProgressIndicator(color: _gold),
                  )
                else if (_error != null)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 24),
                    child: Text(
                      _error!,
                      textAlign: TextAlign.center,
                      style: const TextStyle(color: Colors.white54, fontSize: 12),
                    ),
                  )
                else ...[
                  Flexible(
                    child: (board?.entries.isEmpty ?? true)
                        ? const Padding(
                            padding: EdgeInsets.symmetric(vertical: 24),
                            child: Text(
                              '이번 주 기록이 아직 없습니다.\n게임에서 칩을 따면 순위가 올라갑니다.',
                              textAlign: TextAlign.center,
                              style: TextStyle(
                                color: Colors.white54,
                                fontSize: 12,
                                height: 1.5,
                              ),
                            ),
                          )
                        : ListView.separated(
                            shrinkWrap: true,
                            itemCount: board!.entries.length,
                            separatorBuilder: (_, _) =>
                                const Divider(color: Colors.white10, height: 14),
                            itemBuilder: (context, index) {
                              final entry = board.entries[index];
                              return Row(
                                children: [
                                  SizedBox(
                                    width: 30,
                                    child: Text(
                                      entry.rank <= 3
                                          ? ['🥇', '🥈', '🥉'][entry.rank - 1]
                                          : '${entry.rank}',
                                      style: const TextStyle(fontSize: 13),
                                    ),
                                  ),
                                  Expanded(
                                    child: Text(
                                      '${entry.titleEmoji}${entry.displayName}',
                                      maxLines: 1,
                                      overflow: TextOverflow.ellipsis,
                                      style: const TextStyle(
                                        color: Colors.white,
                                        fontSize: 13,
                                        fontWeight: FontWeight.w700,
                                      ),
                                    ),
                                  ),
                                  Text(
                                    '${entry.chipsWon}칩',
                                    style: const TextStyle(
                                      color: _gold,
                                      fontSize: 12,
                                      fontWeight: FontWeight.w900,
                                    ),
                                  ),
                                ],
                              );
                            },
                          ),
                  ),
                  const SizedBox(height: 10),
                  Container(
                    width: double.infinity,
                    padding: const EdgeInsets.all(11),
                    decoration: BoxDecoration(
                      color: Colors.black.withValues(alpha: 0.18),
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Text(
                      board?.myRank == null
                          ? '아직 이번 주 순위가 없습니다. 아케이드에서 칩을 따 보세요.'
                          : '내 순위 ${board!.myRank}위 · 이번 주 ${board.myChips}칩 획득',
                      style: const TextStyle(color: Colors.white70, fontSize: 11),
                    ),
                  ),
                  const SizedBox(height: 8),
                  const Text(
                    '지난주 1위에게는 👑 주간 아케이드 왕 칭호가 7일 동안 자동으로 지급됩니다. '
                    '출석·무료 칩은 순위에 포함되지 않습니다.',
                    textAlign: TextAlign.center,
                    style: TextStyle(color: Colors.white38, fontSize: 10, height: 1.45),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _WeeklyEntry {
  const _WeeklyEntry({
    required this.rank,
    required this.nickname,
    required this.chipsWon,
    this.titleEmoji = '',
  });

  final int rank;
  final String nickname;
  final int chipsWon;
  final String titleEmoji;

  String get displayName => nickname;

  factory _WeeklyEntry.fromJson(Map<String, dynamic> json) {
    final title = json['equipped_title'];
    return _WeeklyEntry(
      rank: (json['rank'] as num?)?.toInt() ?? 0,
      nickname: (json['nickname'] ?? '개미').toString(),
      chipsWon: (json['chips_won'] as num?)?.toInt() ?? 0,
      titleEmoji: title is Map ? '${title['emoji'] ?? ''}' : '',
    );
  }
}

class _WeeklyBoard {
  const _WeeklyBoard({
    required this.weekLabel,
    required this.entries,
    required this.myRank,
    required this.myChips,
    required this.lastKingNickname,
  });

  final String weekLabel;
  final List<_WeeklyEntry> entries;
  final int? myRank;
  final int myChips;
  final String? lastKingNickname;

  factory _WeeklyBoard.fromJson(Map<String, dynamic> json) {
    final week = json['week'];
    final me = json['me'];
    final king = json['last_week_king'];
    final entries = json['entries'];
    return _WeeklyBoard(
      weekLabel: week is Map ? (week['label'] ?? '').toString() : '',
      entries: entries is List
          ? entries
                .whereType<Map>()
                .map((item) => _WeeklyEntry.fromJson(Map<String, dynamic>.from(item)))
                .toList()
          : const [],
      myRank: me is Map ? (me['rank'] as num?)?.toInt() : null,
      myChips: me is Map ? (me['chips_won'] as num?)?.toInt() ?? 0 : 0,
      lastKingNickname: king is Map ? king['nickname']?.toString() : null,
    );
  }
}

// ---------------------------------------------------------------------------
// 내 기프티콘 보관함 — 신청 중 · 발송 완료 · 취소/환불
// ---------------------------------------------------------------------------

class _GiftCardWalletSheet extends StatefulWidget {
  const _GiftCardWalletSheet();

  @override
  State<_GiftCardWalletSheet> createState() => _GiftCardWalletSheetState();
}

class _GiftCardWalletSheetState extends State<_GiftCardWalletSheet> {
  static const _surface = Color(0xFF10233B);
  static const _gold = Color(0xFFF6C85F);
  static const _mint = Color(0xFF4FD1C5);
  static const _rose = Color(0xFFFB7185);

  List<_GiftCardItem> _items = const [];
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final response = await ApiHttp
          .get(
            Uri.parse(
              '${ApiConstants.baseUrl}/api/chat/community/rewards/my-redemptions?limit=30',
            ),
            headers: Session.headers(),
          )
          .timeout(const Duration(seconds: 15));
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      if (response.statusCode != 200 || body is! Map) {
        throw Exception('기프티콘 보관함을 불러오지 못했습니다.');
      }
      final items = body['items'];
      if (!mounted) return;
      setState(() {
        _items = items is List
            ? items
                  .whereType<Map>()
                  .map(
                    (item) =>
                        _GiftCardItem.fromJson(Map<String, dynamic>.from(item)),
                  )
                  .toList()
            : const [];
        _loading = false;
      });
    } catch (error) {
      if (mounted) {
        setState(() {
          _loading = false;
          _error = error.toString().replaceFirst('Exception: ', '');
        });
      }
    }
  }

  Future<void> _copy(String code) async {
    await Clipboard.setData(ClipboardData(text: code));
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(content: Text('상품권 번호를 복사했습니다.')),
    );
  }

  @override
  Widget build(BuildContext context) {
    final bottom = MediaQuery.of(context).viewInsets.bottom;
    final pending = _items.where((item) => item.status == 'requested').toList();
    final fulfilled = _items.where((item) => item.status == 'fulfilled').toList();
    final cancelled = _items.where((item) => item.status == 'cancelled').toList();
    return Padding(
      padding: EdgeInsets.fromLTRB(12, 22, 12, bottom + 12),
      child: Material(
        color: _surface,
        borderRadius: BorderRadius.circular(26),
        child: SafeArea(
          top: false,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(18, 12, 18, 18),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Row(
                  children: [
                    const Text('🎁', style: TextStyle(fontSize: 20)),
                    const SizedBox(width: 8),
                    const Expanded(
                      child: Text(
                        '내 기프티콘 보관함',
                        style: TextStyle(
                          color: Colors.white,
                          fontSize: 19,
                          fontWeight: FontWeight.w900,
                        ),
                      ),
                    ),
                    IconButton(
                      onPressed: () => Navigator.pop(context),
                      icon: const Icon(Icons.close_rounded, color: Colors.white54),
                    ),
                  ],
                ),
                const Text(
                  '리워드 포인트로 교환한 기프티콘 · 게임 칩으로는 교환할 수 없습니다',
                  style: TextStyle(color: Colors.white54, fontSize: 10),
                ),
                const SizedBox(height: 10),
                if (_loading)
                  const Padding(
                    padding: EdgeInsets.symmetric(vertical: 40),
                    child: CircularProgressIndicator(color: _gold),
                  )
                else if (_error != null)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 24),
                    child: Text(
                      _error!,
                      textAlign: TextAlign.center,
                      style: const TextStyle(color: Colors.white54, fontSize: 12),
                    ),
                  )
                else if (_items.isEmpty)
                  const Padding(
                    padding: EdgeInsets.symmetric(vertical: 28),
                    child: Text(
                      '아직 교환한 기프티콘이 없습니다.\n포인트를 모아 기프티콘으로 바꿔 보세요.',
                      textAlign: TextAlign.center,
                      style: TextStyle(
                        color: Colors.white54,
                        fontSize: 12,
                        height: 1.5,
                      ),
                    ),
                  )
                else
                  Flexible(
                    child: ListView(
                      shrinkWrap: true,
                      children: [
                        if (fulfilled.isNotEmpty) ...[
                          _sectionTitle('발송 완료', _mint, fulfilled.length),
                          ...fulfilled.map(_buildItem),
                          const SizedBox(height: 8),
                        ],
                        if (pending.isNotEmpty) ...[
                          _sectionTitle('신청 중', _gold, pending.length),
                          ...pending.map(_buildItem),
                          const SizedBox(height: 8),
                        ],
                        if (cancelled.isNotEmpty) ...[
                          _sectionTitle('취소/환불', _rose, cancelled.length),
                          ...cancelled.map(_buildItem),
                        ],
                      ],
                    ),
                  ),
                const SizedBox(height: 8),
                const Text(
                  '발송 완료된 상품권은 번호를 복사해 사용하세요. 문의는 커뮤니티 라운지로 남겨 주세요.',
                  textAlign: TextAlign.center,
                  style: TextStyle(color: Colors.white38, fontSize: 10, height: 1.45),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _sectionTitle(String label, Color color, int count) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 6, top: 4),
      child: Row(
        children: [
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
            decoration: BoxDecoration(
              color: color.withValues(alpha: 0.16),
              borderRadius: BorderRadius.circular(7),
            ),
            child: Text(
              '$label $count',
              style: TextStyle(
                color: color,
                fontSize: 10,
                fontWeight: FontWeight.w800,
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildItem(_GiftCardItem item) {
    final color = switch (item.status) {
      'fulfilled' => _mint,
      'cancelled' => _rose,
      _ => _gold,
    };
    return Container(
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: 0.04),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: color.withValues(alpha: 0.25)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  item.rewardName,
                  style: const TextStyle(
                    color: Colors.white,
                    fontSize: 13,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
                decoration: BoxDecoration(
                  color: color.withValues(alpha: 0.16),
                  borderRadius: BorderRadius.circular(7),
                ),
                child: Text(
                  item.statusLabel,
                  style: TextStyle(
                    color: color,
                    fontSize: 9,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 4),
          Text(
            '${item.costPoints}P · ${item.createdLabel}',
            style: const TextStyle(color: Colors.white38, fontSize: 10),
          ),
          if (item.voucherCode != null) ...[
            const SizedBox(height: 8),
            Row(
              children: [
                Expanded(
                  child: Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 10,
                      vertical: 9,
                    ),
                    decoration: BoxDecoration(
                      color: Colors.black.withValues(alpha: 0.28),
                      borderRadius: BorderRadius.circular(9),
                      border: Border.all(color: _mint.withValues(alpha: 0.35)),
                    ),
                    child: SelectableText(
                      item.voucherCode!,
                      style: const TextStyle(
                        color: _mint,
                        fontSize: 13,
                        fontWeight: FontWeight.w900,
                        letterSpacing: 0.6,
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 6),
                TextButton.icon(
                  onPressed: () => _copy(item.voucherCode!),
                  style: TextButton.styleFrom(
                    foregroundColor: const Color(0xFF102033),
                    backgroundColor: _mint,
                    padding: const EdgeInsets.symmetric(horizontal: 10),
                  ),
                  icon: const Icon(Icons.copy_rounded, size: 15),
                  label: const Text(
                    '복사',
                    style: TextStyle(fontSize: 12, fontWeight: FontWeight.w800),
                  ),
                ),
              ],
            ),
          ],
          if (item.adminNote != null) ...[
            const SizedBox(height: 6),
            Text(
              '관리자 메모 · ${item.adminNote}',
              style: const TextStyle(color: Colors.white38, fontSize: 10),
            ),
          ],
          if (item.refundedPoints > 0) ...[
            const SizedBox(height: 4),
            Text(
              '${item.refundedPoints}P 환불 완료',
              style: const TextStyle(color: _rose, fontSize: 10),
            ),
          ],
        ],
      ),
    );
  }
}

class _GiftCardItem {
  const _GiftCardItem({
    required this.requestId,
    required this.rewardName,
    required this.costPoints,
    required this.status,
    required this.statusLabel,
    required this.voucherCode,
    required this.adminNote,
    required this.refundedPoints,
    required this.createdLabel,
  });

  final String requestId;
  final String rewardName;
  final int costPoints;
  final String status;
  final String statusLabel;
  final String? voucherCode;
  final String? adminNote;
  final int refundedPoints;
  final String createdLabel;

  factory _GiftCardItem.fromJson(Map<String, dynamic> json) {
    final created = DateTime.tryParse(
      json['created_at']?.toString() ?? '',
    )?.toLocal();
    final dateLabel = created == null
        ? ''
        : '${created.year}.${created.month.toString().padLeft(2, '0')}.'
              '${created.day.toString().padLeft(2, '0')}';
    return _GiftCardItem(
      requestId: (json['request_id'] ?? '').toString(),
      rewardName: (json['reward_name'] ?? '기프티콘').toString(),
      costPoints: (json['cost_points'] as num?)?.toInt() ?? 0,
      status: (json['status'] ?? 'requested').toString(),
      statusLabel: (json['status_label'] ?? '신청 중').toString(),
      voucherCode: (json['voucher_code'] as String?)?.trim().isEmpty == false
          ? (json['voucher_code'] as String).trim()
          : null,
      adminNote: (json['admin_note'] as String?)?.trim().isEmpty == false
          ? (json['admin_note'] as String).trim()
          : null,
      refundedPoints: (json['refunded_points'] as num?)?.toInt() ?? 0,
      createdLabel: dateLabel,
    );
  }
}
