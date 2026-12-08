import 'dart:async';
import 'dart:convert';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;

import '../constants/api_constants.dart';
import '../constants/ad_config.dart';
import '../models/ad_reward.dart';
import '../services/ad_service.dart';
import '../services/arena_audio.dart';
import '../services/session.dart';
import '../widgets/arena_art.dart';
import '../widgets/arena_daily.dart';
import '../widgets/arena_sprites.dart';
import '../widgets/arena_stage.dart';
import '../widgets/bet_controls.dart';
import '../theme/app_theme.dart';

/// 아레나 API 오류(HTTP 상태 + 서버가 준 한국어 안내).
class ArenaApiError implements Exception {
  ArenaApiError(this.statusCode, this.message);

  final int statusCode;
  final String message;

  bool get isBattleLimit => statusCode == 429;

  @override
  String toString() => message;
}

/// 아레나 — 게임 칩으로 캐릭터를 키워 AI·다른 유저와 대전하는 성장형 콘텐츠.
///
/// 서버(`/api/chat/community/arena/*`)가 캐릭터 스탯·장비·강화·전투 결과를 모두
/// 계산합니다. 이 화면은 상태를 보여 주고 선택을 보낼 뿐입니다.
/// 모든 비용과 보상은 게임 칩으로만 오가며 리워드 포인트는 쓰지 않습니다.
class ArenaScreen extends StatefulWidget {
  const ArenaScreen({
    super.key,
    required this.initialChips,
    this.onBalanceChanged,
    this.httpClient,
    this.audio,
    this.stageAdWatcher,
  });

  final int initialChips;
  final ValueChanged<int>? onBalanceChanged;

  /// 테스트에서 가짜 서버를 주입할 때만 씁니다(앱에서는 null → 기본 http.Client).
  final http.Client? httpClient;

  /// 테스트에서 오디오를 주입하거나 끌 때 씁니다(앱에서는 null → 기본 컨트롤러).
  final ArenaAudio? audio;

  /// 테스트에서 보상형 광고 시청을 흉내 낼 때 씁니다(앱에서는 null → AdMob).
  /// `true`를 돌려주면 "광고를 끝까지 봤다"로 보고 서버에 보상 2배를 요청합니다.
  final Future<bool> Function()? stageAdWatcher;

  @override
  State<ArenaScreen> createState() => _ArenaScreenState();
}

class _ArenaScreenState extends State<ArenaScreen>
    with SingleTickerProviderStateMixin {
  static const _background = AppColors.bg;
  static const _surface = AppColors.surface;
  static const _card = AppColors.surface;
  static const _gold = AppColors.amber;
  static const _mint = AppColors.teal;
  static const _rose = AppColors.rose;
  static const _violet = AppColors.violet;
  static const _blue = AppColors.sky;

  static const _statOrder = <String>['attack', 'defense', 'hp', 'crit'];
  static const _statLabels = <String, String>{
    'attack': '공격력',
    'defense': '방어력',
    'hp': '체력',
    'crit': '치명타',
  };
  static const _statIcons = <String, IconData>{
    'attack': Icons.gavel_rounded,
    'defense': Icons.shield_rounded,
    'hp': Icons.favorite_rounded,
    'crit': Icons.bolt_rounded,
  };
  static const _slotLabels = <String, String>{
    'weapon': '무기',
    'armor': '방어구',
    'accessory': '장신구',
  };
  static const _slotIcons = <String, IconData>{
    'weapon': Icons.gavel_rounded,
    'armor': Icons.shield_rounded,
    'accessory': Icons.diamond_rounded,
  };

  late final TabController _tabController;
  final math.Random _random = math.Random();
  final AdService _adService = AdService();
  late final ArenaAudio _audio = widget.audio ?? ArenaAudio();
  late final bool _ownsAudio = widget.audio == null;
  late final http.Client _client = widget.httpClient ?? http.Client();
  bool get _ownsClient => widget.httpClient == null;

  late int _chips;
  bool _loading = true;
  String? _notice;
  String? _error;
  bool _adBusy = false;
  ArenaDailyQuota _daily = ArenaDailyQuota.fallback;

  Map<String, dynamic>? _character;
  List<dynamic> _equipment = const [];
  List<dynamic> _bots = const [];
  List<dynamic> _opponents = const [];
  List<dynamic> _standings = const [];
  List<dynamic> _battles = const [];
  Map<String, dynamic>? _stage;

  int _wager = 10;
  bool _busy = false;
  bool _skipAnimation = false;

  /// 랭킹 탭 정렬 — `rating`(레이팅) 또는 `power`(전투력).
  String _leaderboardSort = 'rating';

  @override
  void initState() {
    super.initState();
    _chips = widget.initialChips;
    _tabController = TabController(length: 5, vsync: this);
    _startAudio();
    _loadAll();
  }

  Future<void> _startAudio() async {
    await _audio.init();
    if (!mounted) return;
    setState(() {});
  }

  Future<void> _toggleMute() async {
    await _audio.toggleMuted();
    if (!mounted) return;
    setState(() {});
    _toast(
      _audio.muted
          ? '전투 음악과 효과음을 껐습니다. 헤더의 🔊를 누르면 다시 켜집니다.'
          : '전투 음악과 효과음을 켰습니다.',
    );
  }

  @override
  void dispose() {
    _tabController.dispose();
    _adService.dispose();
    if (_ownsAudio) _audio.dispose();
    if (_ownsClient) _client.close();
    super.dispose();
  }

  // ---------------------------------------------------------------------------
  // 통신
  // ---------------------------------------------------------------------------

  Future<Map<String, dynamic>> _request(
    String method,
    String path, {
    Map<String, dynamic>? body,
  }) async {
    final uri = Uri.parse('${ApiConstants.baseUrl}$path');
    final response = method == 'GET'
        ? await _client
              .get(uri, headers: Session.headers())
              .timeout(const Duration(seconds: 20))
        : await _client
              .post(
                uri,
                headers: Session.headers(json: true),
                body: jsonEncode(body ?? const {}),
              )
              .timeout(const Duration(seconds: 20));
    final decoded = jsonDecode(utf8.decode(response.bodyBytes));
    if (response.statusCode >= 300) {
      throw ArenaApiError(
        response.statusCode,
        _errorText(decoded, '아레나 요청을 처리하지 못했습니다.'),
      );
    }
    return decoded is Map
        ? Map<String, dynamic>.from(decoded)
        : <String, dynamic>{};
  }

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

  String _cleanError(Object error) {
    final text = error is ArenaApiError
        ? error.message
        : error.toString().replaceFirst('Exception: ', '');
    // 소켓·타임아웃·서버 혼잡(Errno) 문구는 영문 그대로 보여 주지 않습니다.
    final lower = text.toLowerCase();
    const networkHints = [
      'errno',
      'socketexception',
      'clientexception',
      'failed host lookup',
      'connection refused',
      'connection reset',
      'timed out',
      'timeout',
      'resource temporarily unavailable',
      '서버가 잠시 혼잡',
    ];
    if (networkHints.any(lower.contains)) {
      return '서버가 잠시 혼잡합니다. 몇 초 뒤에 다시 도전해 주세요.';
    }
    return text;
  }

  Future<void> _loadAll() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      await Future.wait([
        _loadCharacter(),
        _loadShop(),
        _loadBots(),
        _loadOpponents(),
        _loadLeaderboard(),
        _loadBattles(),
        _loadStages(),
      ]);
      if (mounted) setState(() => _loading = false);
    } catch (error) {
      if (mounted) {
        setState(() {
          _loading = false;
          _error = _cleanError(error);
        });
      }
    }
  }

  Future<void> _loadCharacter() async {
    final body = await _request('GET', '/api/chat/community/arena/character');
    final character = body['character'];
    if (!mounted) return;
    setState(() {
      _character = character is Map
          ? Map<String, dynamic>.from(character)
          : null;
      _equipment = body['equipment'] is List
          ? body['equipment'] as List
          : const [];
      _chips = _int(body['chips'], _chips);
      _daily = ArenaDailyQuota.fromJson(_mapOrNull(body['daily']));
    });
    widget.onBalanceChanged?.call(_chips);
  }

  Future<void> _loadShop() async {
    final body = await _request('GET', '/api/chat/community/arena/shop');
    if (!mounted) return;
    setState(() {
      _equipment = body['items'] is List ? body['items'] as List : const [];
      _chips = _int(body['chips'], _chips);
    });
  }

  Future<void> _loadBots() async {
    final body = await _request('GET', '/api/chat/community/arena/bots');
    if (!mounted) return;
    setState(() {
      _bots = body['bots'] is List ? body['bots'] as List : (_bots);
      if (body['daily'] is Map) {
        _daily = ArenaDailyQuota.fromJson(_mapOrNull(body['daily']));
      }
    });
  }

  /// 일일 도전권만 다시 읽습니다(광고 충전·대전 직후 갱신용).
  Future<void> _loadDaily() async {
    try {
      final body = await _request('GET', '/api/chat/community/arena/me');
      if (!mounted) return;
      setState(() {
        _daily = ArenaDailyQuota.fromJson(_mapOrNull(body['daily']));
        _chips = _int(body['chips'], _chips);
      });
    } catch (_) {
      // 배지는 보조 정보이므로 실패해도 화면을 막지 않습니다.
    }
  }

  Future<void> _loadOpponents() async {
    final body = await _request('GET', '/api/chat/community/arena/opponents');
    if (!mounted) return;
    setState(() {
      _opponents = body['opponents'] is List
          ? body['opponents'] as List
          : const [];
    });
  }

  Future<void> _loadLeaderboard() async {
    final body = await _request(
      'GET',
      '/api/chat/community/arena/leaderboard?sort=$_leaderboardSort',
    );
    if (!mounted) return;
    setState(() {
      _standings = body['standings'] is List
          ? body['standings'] as List
          : const [];
    });
  }

  Future<void> _loadBattles() async {
    final body = await _request(
      'GET',
      '/api/chat/community/arena/battles?limit=10',
    );
    if (!mounted) return;
    setState(() {
      _battles = body['battles'] is List ? body['battles'] as List : const [];
    });
  }

  /// 스테이지 진행도·현재 층·예상 보상.
  /// 서버가 아직 이 기능을 모르는 구버전이거나 일시 오류면 화면을 막지 않습니다.
  Future<void> _loadStages({int? stage}) async {
    try {
      final query = StringBuffer(
        '/api/chat/community/arena/stages?wager=$_wager',
      );
      if (stage != null) query.write('&stage=$stage');
      final body = await _request('GET', query.toString());
      if (!mounted) return;
      setState(() {
        _stage = body;
        _chips = _int(body['chips'], _chips);
        if (body['daily'] is Map) {
          _daily = ArenaDailyQuota.fromJson(_mapOrNull(body['daily']));
        }
      });
    } catch (_) {
      // 스테이지 정보는 보조 정보입니다. 다른 탭은 그대로 쓸 수 있게 둡니다.
    }
  }

  // ---------------------------------------------------------------------------
  // 동작
  // ---------------------------------------------------------------------------

  String _requestId() =>
      '${DateTime.now().microsecondsSinceEpoch}-${_random.nextInt(1 << 32)}';

  Future<void> _run(Future<void> Function() action, {String? success}) async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _notice = null;
    });
    try {
      await action();
      if (success != null && mounted) _toast(success);
    } catch (error) {
      if (mounted) {
        final text = _cleanError(error);
        setState(() => _notice = text);
        _toast(text, error: true);
        HapticFeedback.vibrate();
        // 도전권이 없어 막힌 경우: 광고 충전 안내를 바로 띄웁니다.
        if (error is ArenaApiError && error.isBattleLimit) {
          unawaited(_loadDaily());
        }
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// 화면 아래 스낵바로 결과를 보여 줍니다(예전에는 11px 안내 줄뿐이라 놓치기 쉬웠습니다).
  void _toast(String message, {bool error = false}) {
    if (!mounted) return;
    final messenger = ScaffoldMessenger.maybeOf(context);
    if (messenger == null) return;
    messenger
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          content: Text(
            message,
            style: const TextStyle(
              color: AppColors.ink,
              fontSize: 12.5,
              height: 1.4,
            ),
          ),
          backgroundColor: error ? AppColors.roseSoft : AppColors.surface,
          behavior: SnackBarBehavior.floating,
          margin: const EdgeInsets.fromLTRB(12, 0, 12, 12),
          duration: Duration(seconds: error ? 4 : 3),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
        ),
      );
  }

  Map<String, dynamic>? _mapOrNull(dynamic value) {
    if (value is Map) return Map<String, dynamic>.from(value);
    return null;
  }

  /// 구매 — 칩 부족·이미 보유 같은 막히는 경우도 반드시 눈에 보이게 안내합니다.
  /// (예전에는 안내가 화면 맨 아래 11px 줄로만 떠서 "구매를 눌러도 무반응"으로 보였습니다.)
  Future<void> _buy(Map<String, dynamic> item) async {
    final name = _str(item['name']);
    final price = _int(item['price_chips']);
    if (_chips < price) {
      HapticFeedback.vibrate();
      await _showChipShortage(price: price, name: name);
      return;
    }
    if (item['owned'] == true) {
      _toast('이미 보유한 장비입니다. [장착] 또는 [강화]를 이용해 주세요.');
      return;
    }
    final confirmed = await _confirm(
      title: '$name 구매',
      message:
          '$price칩을 사용합니다. 현재 $_chips칩 → ${_chips - price}칩\n'
          '빈 슬롯이면 구매와 동시에 장착되고, 이미 다른 장비를 쓰고 있으면 [장착]으로 바꿀 수 있습니다.',
      action: '구매',
    );
    if (confirmed != true) return;
    await _run(() async {
      final body = await _request(
        'POST',
        '/api/chat/community/arena/shop/buy',
        body: {'item_id': item['id'], 'request_id': _requestId()},
      );
      _chips = _int(body['chips'], _chips);
      _applyEquipmentPatch(body['item']);
      _applyCharacter(body['character']);
      HapticFeedback.mediumImpact();
      final message = _str(body['message']).isNotEmpty
          ? _str(body['message'])
          : (body['auto_equipped'] == true
                ? '$name 구매 완료! 바로 장착했어요.'
                : '$name 구매 완료! [장착] 버튼을 눌러 착용해 보세요.');
      setState(() => _notice = message);
      _toast(message);
      widget.onBalanceChanged?.call(_chips);
    });
    // 서버 응답으로 화면은 이미 바뀌었고, 다른 탭(캐릭터 스탯·전적)만 조용히 갱신합니다.
    await _quietRefresh();
  }

  Future<void> _equip(Map<String, dynamic> item) async {
    final equipped = item['equipped'] == true;
    final name = _str(item['name']);
    await _run(() async {
      final body = await _request(
        'POST',
        '/api/chat/community/arena/equipment/equip',
        body: {'item_id': item['id'], 'equipped': !equipped},
      );
      _applyEquipmentPatch(body['item']);
      _applyCharacter(body['character']);
      HapticFeedback.selectionClick();
      final message = _str(body['message']).isNotEmpty
          ? _str(body['message'])
          : '$name을(를) ${equipped ? '해제' : '장착'}했습니다.';
      setState(() => _notice = message);
      _toast(message);
    });
    await _quietRefresh();
  }

  Future<void> _enhance(Map<String, dynamic> item) async {
    final cost = _int(item['enhance_cost']);
    final rate = _double(item['enhance_rate']);
    final name = _str(item['name']);
    if (cost <= 0) {
      _toast('이미 +10 최대 강화입니다. 다른 장비를 강화해 보세요.');
      return;
    }
    if (_chips < cost) {
      HapticFeedback.vibrate();
      await _showChipShortage(price: cost, name: name, title: '강화 비용 부족');
      return;
    }
    final level = _int(item['enhance_level']);
    final breakRate = _double(item['break_rate']);
    final safe = item['enhance_safe'] != false;
    final confirmed = await _confirm(
      title: '$name +${level + 1} 도전',
      message:
          '$cost칩을 사용합니다. 성공 확률 ${(rate * 100).toStringAsFixed(0)}%\n'
          '${safe ? '실패해도 레벨은 유지됩니다(+3까지 안전).' : '⚠️ +4부터 강화 실패 시 장비가 파괴될 수 있습니다.\n이번 도전 파괴 확률 ${(breakRate * 100).toStringAsFixed(1)}% · 파괴되면 파편(칩)만 남습니다.'}',
      action: '도전',
    );
    if (confirmed != true) return;
    await _run(() async {
      final body = await _request(
        'POST',
        '/api/chat/community/arena/enhance',
        body: {'item_id': item['id'], 'request_id': _requestId()},
      );
      _chips = _int(body['chips'], _chips);
      _applyEquipmentPatch(body['item']);
      _applyCharacter(body['character']);
      final success = body['success'] == true;
      if (success) {
        HapticFeedback.mediumImpact();
      } else {
        HapticFeedback.heavyImpact();
      }
      final message = _str(body['message']);
      if (message.isNotEmpty) {
        setState(() => _notice = message);
        _toast(message, error: !success);
      }
      widget.onBalanceChanged?.call(_chips);
      if (mounted) {
        await _showEnhanceResult(
          itemName: (body['item_name'] ?? item['name']).toString(),
          success: success,
          broke: body['broke'] == true,
          fromLevel: _int(body['from_level']),
          toLevel: _int(body['to_level']),
          rate: _double(body['success_rate']),
          spent: _int(body['spent_chips']),
          fragments: _int(body['fragments']),
          duplicate: body['duplicate'] == true,
        );
      }
    });
    await _quietRefresh();
  }

  /// 칩이 모자랄 때: 왜 구매가 안 되는지와 칩을 채우는 방법을 분명히 보여 줍니다.
  Future<void> _showChipShortage({
    required int price,
    required String name,
    String title = '게임 칩이 부족합니다',
  }) async {
    final gap = price - _chips;
    await showDialog<void>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        backgroundColor: AppColors.surface,
        title: Text(
          title,
          style: const TextStyle(color: AppColors.ink, fontSize: 16),
        ),
        content: Text(
          '$name에 $price칩이 필요합니다.\n'
          '현재 $_chips칩 · $gap칩 부족\n\n'
          '게임 칩은 매일 200칩 무료로 받거나, 아케이드 게임에서 늘릴 수 있습니다. '
          '(리워드 포인트와는 별개이며 서로 바꿀 수 없습니다.)',
          style: const TextStyle(
            color: AppColors.ink2,
            fontSize: 12.5,
            height: 1.6,
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext),
            child: const Text('확인'),
          ),
        ],
      ),
    );
  }

  /// 서버 응답의 장비 1건만 목록에 반영합니다(전체 새로고침 실패에도 화면이 바로 바뀝니다).
  void _applyEquipmentPatch(dynamic raw) {
    final item = _mapOrNull(raw);
    if (item == null || item['id'] == null) return;
    final next = <dynamic>[];
    var replaced = false;
    for (final entry in _equipment) {
      if (entry is Map && '${entry['id']}' == '${item['id']}') {
        next.add(item);
        replaced = true;
      } else {
        next.add(entry);
      }
    }
    if (!replaced) next.add(item);
    setState(() => _equipment = next);
  }

  void _applyCharacter(dynamic raw) {
    final character = _mapOrNull(raw);
    if (character == null) return;
    setState(() => _character = character);
  }

  /// 다른 탭 데이터만 조용히 다시 읽습니다(한 요청이 실패해도 안내를 덮어쓰지 않음).
  Future<void> _quietRefresh() async {
    final jobs = <Future<void>>[
      _loadCharacter(),
      _loadShop(),
      _loadBots(),
      _loadOpponents(),
      _loadLeaderboard(),
      _loadBattles(),
      _loadStages(),
    ];
    for (final job in jobs) {
      try {
        await job;
      } catch (_) {
        // 개별 실패는 무시합니다. 성공한 항목은 이미 반영됩니다.
      }
    }
  }

  /// 📺 보상형 광고를 끝까지 보면 서버가 도전권을 +5회 총전합니다.
  Future<void> _refillByAd() async {
    if (_adBusy || _busy) return;
    if (!Session.hasToken) {
      _toast('로그인하면 광고를 보고 도전권을 받을 수 있습니다.', error: true);
      return;
    }
    if (!_daily.refillAvailable) {
      _toast(
        _daily.refillMaxed
            ? '오늘 광고 충전은 ${_daily.refillDailyMax}회까지 가능합니다. 내일 다시 채워집니다.'
            : '광고 충전은 ${_daily.refillCooldown}초 후에 다시 가능합니다.',
        error: true,
      );
      return;
    }
    setState(() => _adBusy = true);
    final adUnitId = AdConfig.rewardedAdUnitId;
    try {
      if (!await _watchRewardedAd()) return;
      final body = await _request(
        'POST',
        '/api/chat/community/arena/refill-ad',
        body: {'ad_session': newAdSessionId(), 'ad_unit': adUnitId},
      );
      if (!mounted) return;
      setState(() {
        _daily = ArenaDailyQuota.fromJson(_mapOrNull(body['daily']));
        _chips = _int(body['chips'], _chips);
      });
      HapticFeedback.mediumImpact();
      final message = _str(body['message']).isNotEmpty
          ? _str(body['message'])
          : '도전권 +${_daily.refillAmount}회 충전 완료!';
      setState(() => _notice = message);
      _toast(message);
    } on ArenaApiError catch (error) {
      if (mounted) _toast(error.message, error: true);
      await _loadDaily();
    } catch (_) {
      if (mounted) _toast('광고 충전을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.', error: true);
    } finally {
      if (mounted) setState(() => _adBusy = false);
      unawaited(_adService.loadRewardedAd(adUnitId));
    }
  }

  /// 보상형 광고 1편을 끝까지 보게 합니다. 다 보면 true.
  ///
  /// 테스트에서는 [ArenaScreen.stageAdWatcher]로 대신합니다.
  Future<bool> _watchRewardedAd() async {
    final override = widget.stageAdWatcher;
    if (override != null) return override();
    final adUnitId = AdConfig.rewardedAdUnitId;
    final ad = await _adService.loadRewardedAd(adUnitId);
    if (!mounted) return false;
    if (ad == null) {
      _toast('지금은 광고를 불러올 수 없습니다. 잠시 후 다시 시도해 주세요.', error: true);
      return false;
    }
    final earned = await _adService.showRewardedAd(ad);
    if (!mounted) return false;
    if (!earned) {
      _toast('광고를 끝까지 보지 않아 보상이 지급되지 않았습니다.', error: true);
      return false;
    }
    return true;
  }

  /// 스테이지 승리 후 [🎬 광고 보고 보상 2배 받기].
  /// 성공하면 안내 문구, 실패하면 null을 돌려줍니다(안내는 스낵바로).
  Future<String?> _claimStageDouble(String battleId) async {
    if (!Session.hasToken) {
      _toast('로그인하면 광고를 보고 승리 보상을 2배로 받을 수 있습니다.', error: true);
      return null;
    }
    if (!await _watchRewardedAd()) return null;
    try {
      final body = await _request(
        'POST',
        '/api/chat/community/arena/stages/reward-ad',
        body: {
          'battle_id': battleId,
          'ad_session': newAdSessionId(),
          'ad_unit': AdConfig.rewardedAdUnitId,
        },
      );
      if (!mounted) return _str(body['message']);
      setState(() => _chips = _int(body['chips'], _chips));
      widget.onBalanceChanged?.call(_chips);
      HapticFeedback.mediumImpact();
      final message = _str(body['message']).isNotEmpty
          ? _str(body['message'])
          : '보상 2배 지급 완료!';
      _toast(message);
      return message;
    } on ArenaApiError catch (error) {
      if (mounted) _toast(error.message, error: true);
      return null;
    } catch (_) {
      if (mounted) {
        _toast('보상 2배를 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.', error: true);
      }
      return null;
    }
  }

  Future<void> _battleAi(Map<String, dynamic> bot) async {
    if (await _blockedByDailyLimit()) return;
    final confirmed = await _confirm(
      title: '${bot['name']}와 대전',
      message:
          '$_wager칩을 겁니다. 예상 승률 '
          '${(_double(bot['win_chance']) * 100).toStringAsFixed(0)}% · '
          '승리 시 ${_double(bot['win_payout_multiplier']).toStringAsFixed(2)}배\n'
          '오늘 남은 도전 ${_daily.remaining}/${_daily.limit}회',
      action: '도전',
    );
    if (confirmed != true) return;
    await _run(() async {
      final body = await _request(
        'POST',
        '/api/chat/community/arena/battle/ai',
        body: {'bot': bot['id'], 'wager': _wager, 'request_id': _requestId()},
      );
      await _afterBattle(body);
    });
  }

  Future<void> _battlePvp(Map<String, dynamic> opponent) async {
    if (await _blockedByDailyLimit()) return;
    final confirmed = await _confirm(
      title: '${opponent['name']}님과 대전',
      message:
          '$_wager칩을 겁니다. 예상 승률 '
          '${(_double(opponent['win_chance']) * 100).toStringAsFixed(0)}% · '
          '오늘 ${_int(opponent['battles_today'])}/${_int(opponent['daily_limit'])}회 대전',
      action: '도전',
    );
    if (confirmed != true) return;
    await _run(() async {
      final body = await _request(
        'POST',
        '/api/chat/community/arena/battle/pvp',
        body: {
          'opponent': opponent['key'],
          'wager': _wager,
          'request_id': _requestId(),
        },
      );
      await _afterBattle(body, bgm: ArenaBgm.pvp);
    });
  }

  // ---------------------------------------------------------------------------
  // 스테이지
  // ---------------------------------------------------------------------------

  /// 스테이지 한 층에 도전합니다(무인자면 지금 열린 층, 값이 있으면 그 층 재도전).
  Future<void> _challengeStage({int? stage}) async {
    final dashboard = _stage;
    if (dashboard == null) {
      _toast('스테이지 정보를 불러오지 못했습니다. 새로고침해 주세요.', error: true);
      return;
    }
    final highest = _int(dashboard['highest_cleared_stage']);
    var detail = _mapOrNull(dashboard['current']);
    final wanted = stage ?? _int(detail?['stage']);
    if (wanted <= 0) return;
    if (detail == null || _int(detail['stage']) != wanted) {
      await _loadStages(stage: wanted);
      detail = _mapOrNull(_stage?['current']);
    }
    final info = ArenaStageInfo.fromJson(detail);
    if (info == null) {
      _toast('이 층의 정보를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.', error: true);
      return;
    }
    if (info.stage > highest + 1 || !info.playable) {
      _toast(
        '${info.stage}층은 아직 열리지 않았습니다. ${highest + 1}층부터 도전할 수 있습니다.',
        error: true,
      );
      return;
    }
    if (await _blockedByDailyLimit()) return;
    if (_chips < _wager) {
      HapticFeedback.vibrate();
      await _showChipShortage(price: _wager, name: '${info.stage}층 참가비');
      return;
    }
    final confirmed = await _confirm(
      title: '${info.isBoss ? '👑 ' : ''}${info.stage}층 · ${info.name}',
      message:
          '$_wager칩을 겁니다. 예상 승률 '
          '${(info.winChance * 100).toStringAsFixed(0)}% · 승리 시 '
          '${info.winPayoutMultiplier.toStringAsFixed(2)}배(약 ${info.expectedWinChips}칩)\n'
          '🎬 광고를 보면 이 승리 보상을 한 번 더 받아 약 ${info.expectedDoubleChips}칩이 됩니다.\n'
          '오늘 남은 도전 ${_daily.remaining}/${_daily.limit}회 · '
          '패배하면 참가비만 잃고 층은 그대로입니다.',
      action: '도전',
    );
    if (confirmed != true) return;
    await _run(() async {
      final body = await _request(
        'POST',
        '/api/chat/community/arena/stages/battle',
        body: {
          'stage': info.stage,
          'wager': _wager,
          'request_id': _requestId(),
        },
      );
      await _afterBattle(
        body,
        bgm: info.isBoss ? ArenaBgm.boss : ArenaBgm.normal,
        stageMode: true,
      );
    });
  }

  /// 오늘 도전권을 다 썼으면 광고 충전 안내를 띄우고 대전을 막습니다.
  Future<bool> _blockedByDailyLimit() async {
    if (!_daily.exhausted) return false;
    HapticFeedback.vibrate();
    final refill = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        backgroundColor: AppColors.surface,
        title: const Text(
          '오늘 도전권을 모두 사용했어요',
          style: TextStyle(color: AppColors.ink, fontSize: 16),
        ),
        content: Text(
          _daily.refillMaxed
              ? '광고 충전도 오늘 ${_daily.refillDailyMax}회를 모두 썼습니다.\n'
                    '도전권은 내일(KST 자정)에 다시 채워집니다.'
              : '광고를 보고 도전권 +${_daily.refillAmount}회를 받아 보세요.\n'
                    '오늘 광고 충전 ${_daily.refillsToday}/${_daily.refillDailyMax}회 사용',
          style: const TextStyle(
            color: AppColors.ink2,
            fontSize: 12.5,
            height: 1.6,
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: const Text('닫기'),
          ),
          if (!_daily.refillMaxed)
            TextButton(
              onPressed: () => Navigator.pop(dialogContext, true),
              child: Text(
                '📺 광고 보고 +${_daily.refillAmount}회',
                style: const TextStyle(
                  color: ArenaPalette.gold,
                  fontWeight: FontWeight.w800,
                ),
              ),
            ),
        ],
      ),
    );
    if (refill == true) await _refillByAd();
    return true;
  }

  Future<void> _afterBattle(
    Map<String, dynamic> body, {
    ArenaBgm bgm = ArenaBgm.normal,
    bool stageMode = false,
  }) async {
    _chips = _int(body['chips'], _chips);
    if (body['daily'] is Map) {
      setState(
        () => _daily = ArenaDailyQuota.fromJson(_mapOrNull(body['daily'])),
      );
    }
    widget.onBalanceChanged?.call(_chips);
    if (!mounted) return;
    final isBoss = body['is_boss'] == true;
    // 전투 종류별 BGM: 보스전 > PvP > 일반·연습.
    await _audio.playBgm(isBoss ? ArenaBgm.boss : bgm);
    if (isBoss) await _audio.playSfx(ArenaSfx.bossIntro);
    final playerLook = _playerLook;
    final rewardToken = _str(body['reward_token']);
    if (!mounted) return;
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (_) => BattleSheet(
        battle: body,
        skip: _skipAnimation,
        playerLook: playerLook,
        audio: _audio,
        stageMode: stageMode,
        doubleAvailable: stageMode && body['double_available'] == true,
        onDoubleReward: stageMode && rewardToken.isNotEmpty
            ? () => _claimStageDouble(rewardToken)
            : null,
      ),
    );
    await _audio.stopBgm();
    // 전투는 이미 끝났으니, 새로고침 실패가 "대전 실패" 안내로 보이지 않게 조용히 갱신합니다.
    await _quietRefresh();
  }

  Future<bool?> _confirm({
    required String title,
    required String message,
    required String action,
  }) {
    return showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        backgroundColor: AppColors.surface,
        title: Text(
          title,
          style: const TextStyle(color: AppColors.ink, fontSize: 16),
        ),
        content: Text(
          message,
          style: const TextStyle(
            color: AppColors.ink2,
            fontSize: 13,
            height: 1.5,
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: const Text('취소'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, true),
            child: Text(
              action,
              style: const TextStyle(color: _gold, fontWeight: FontWeight.w800),
            ),
          ),
        ],
      ),
    );
  }

  Future<void> _showEnhanceResult({
    required String itemName,
    required bool success,
    required bool broke,
    required int fromLevel,
    required int toLevel,
    required double rate,
    required int spent,
    required int fragments,
    required bool duplicate,
  }) {
    final color = success ? _mint : _rose;
    final headline = duplicate
        ? '이미 처리된 요청입니다'
        : success
        ? '강화 성공!'
        : broke
        ? '💥 장비 파괴!'
        : '강화 실패';
    return showDialog<void>(
      context: context,
      builder: (dialogContext) => Dialog(
        backgroundColor: Colors.transparent,
        child: TweenAnimationBuilder<double>(
          tween: Tween(begin: 0.85, end: 1),
          duration: const Duration(milliseconds: 260),
          curve: Curves.easeOutBack,
          builder: (context, scale, child) =>
              Transform.scale(scale: scale, child: child),
          child: Container(
            padding: const EdgeInsets.fromLTRB(22, 24, 22, 18),
            decoration: BoxDecoration(
              color: AppColors.surface,
              borderRadius: BorderRadius.circular(22),
              border: Border.all(
                color: color.withValues(alpha: broke ? 0.85 : 0.5),
              ),
              boxShadow: broke
                  ? [
                      BoxShadow(
                        color: _rose.withValues(alpha: 0.35),
                        blurRadius: 26,
                        spreadRadius: 2,
                      ),
                    ]
                  : null,
            ),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(
                  success
                      ? Icons.auto_awesome_rounded
                      : broke
                      ? Icons.local_fire_department_rounded
                      : Icons.broken_image_rounded,
                  color: color,
                  size: broke ? 62 : 54,
                ),
                const SizedBox(height: 12),
                Text(
                  headline,
                  style: TextStyle(
                    color: color,
                    fontSize: broke ? 23 : 20,
                    fontWeight: FontWeight.w900,
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  broke
                      ? '$itemName +$fromLevel → 산산조각'
                      : '$itemName  +$fromLevel → +$toLevel',
                  style: const TextStyle(
                    color: AppColors.ink,
                    fontSize: 15,
                    fontWeight: FontWeight.w800,
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  '성공 확률 ${(rate * 100).toStringAsFixed(0)}% · $spent칩 사용',
                  style: const TextStyle(color: AppColors.ink3, fontSize: 11),
                ),
                const SizedBox(height: 4),
                Text(
                  broke
                      ? '장비가 영구 소멸했습니다. 파편 $fragments칩만 돌려받았습니다.\n'
                            '신화 장비였다면 서버 보유 수량이 1 줄어 다른 사람의 드롭 기회가 열렸습니다.'
                      : success
                      ? '다음 단계 강화도 도전해 보세요.'
                      : '+4부터는 실패 시 장비가 파괴될 수 있습니다.',
                  textAlign: TextAlign.center,
                  style: TextStyle(
                    color: broke
                        ? _rose.withValues(alpha: 0.9)
                        : AppColors.ink3,
                    fontSize: 10.5,
                    height: 1.5,
                  ),
                ),
                const SizedBox(height: 16),
                SizedBox(
                  width: double.infinity,
                  child: TextButton(
                    onPressed: () => Navigator.pop(dialogContext),
                    style: TextButton.styleFrom(
                      backgroundColor: color.withValues(alpha: 0.14),
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(12),
                      ),
                    ),
                    child: Text(
                      broke ? '파편 확인' : '확인',
                      style: TextStyle(
                        color: color,
                        fontWeight: FontWeight.w800,
                      ),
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

  Future<void> _rename() async {
    final controller = TextEditingController(text: _str(_character?['name']));
    final name = await showDialog<String>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        backgroundColor: AppColors.surface,
        title: const Text(
          '캐릭터 이름',
          style: TextStyle(color: AppColors.ink, fontSize: 16),
        ),
        content: TextField(
          controller: controller,
          maxLength: 12,
          autofocus: true,
          style: const TextStyle(color: AppColors.ink),
          decoration: const InputDecoration(
            hintText: '2~12자',
            hintStyle: TextStyle(color: AppColors.ink3),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext),
            child: const Text('취소'),
          ),
          TextButton(
            onPressed: () =>
                Navigator.pop(dialogContext, controller.text.trim()),
            child: const Text('저장', style: TextStyle(color: _gold)),
          ),
        ],
      ),
    );
    if (name == null || name.length < 2) return;
    await _run(() async {
      await _request(
        'PATCH',
        '/api/chat/community/arena/character',
        body: {'name': name},
      );
      await _loadCharacter();
      if (mounted) setState(() => _notice = '캐릭터 이름을 "$name"(으)로 바꿨습니다.');
    });
  }

  // ---------------------------------------------------------------------------
  // 화면
  // ---------------------------------------------------------------------------

  /// 내 검객의 2D 외형 — 장착 장비와 강화 레벨이 그대로 반영됩니다.
  ArenaLook get _playerLook {
    final character = _character;
    if (character == null) return ArenaLook.empty;
    final equipped = _equippedItems();
    if (equipped.isNotEmpty) return ArenaLook.fromEquipment(equipped);
    final bonus = character['equipment_bonus'];
    if (bonus is List) return ArenaLook.fromEquipment(bonus);
    return ArenaLook.empty;
  }

  /// 지금 장착 중인 장비(상점 뷰 항목) 목록.
  List<Map<String, dynamic>> _equippedItems() {
    return _equipment
        .whereType<Map>()
        .map((entry) => Map<String, dynamic>.from(entry))
        .where((entry) => entry['equipped'] == true)
        .toList();
  }

  ArenaLook _lookFor(Map<String, dynamic> raw, {String? difficulty}) {
    final stats = raw['stats'] is Map
        ? Map<String, dynamic>.from(raw['stats'] as Map)
        : <String, dynamic>{};
    return ArenaLook.fromStats(
      stats,
      difficulty: difficulty ?? raw['difficulty']?.toString(),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _background,
      body: SafeArea(
        child: Column(
          children: [
            _header(),
            TabBar(
              controller: _tabController,
              isScrollable: true,
              tabAlignment: TabAlignment.start,
              indicatorColor: _gold,
              labelColor: _gold,
              unselectedLabelColor: AppColors.ink3,
              labelStyle: const TextStyle(
                fontWeight: FontWeight.w900,
                fontSize: 13,
              ),
              tabs: const [
                Tab(text: '캐릭터'),
                Tab(text: '장비 · 강화'),
                Tab(text: '대전'),
                Tab(text: '스테이지'),
                Tab(text: '랭킹'),
              ],
            ),
            Expanded(
              child: _loading
                  ? const Center(
                      child: SizedBox(
                        width: 24,
                        height: 24,
                        child: CircularProgressIndicator(strokeWidth: 2.4),
                      ),
                    )
                  : _error != null
                  ? _errorView()
                  : TabBarView(
                      controller: _tabController,
                      children: [
                        _characterTab(),
                        _equipmentTab(),
                        _battleTab(),
                        _stageTab(),
                        _rankTab(),
                      ],
                    ),
            ),
            if (_notice != null) _noticeBar(),
          ],
        ),
      ),
    );
  }

  Widget _header() {
    return Padding(
      padding: const EdgeInsets.fromLTRB(8, 6, 12, 2),
      child: Row(
        children: [
          IconButton(
            onPressed: () => Navigator.pop(context),
            icon: const Icon(Icons.arrow_back_rounded, color: AppColors.ink2),
          ),
          const Text('⚔️', style: TextStyle(fontSize: 18)),
          const SizedBox(width: 6),
          const Expanded(
            child: Text(
              '캐릭터 아레나',
              style: TextStyle(
                color: AppColors.ink,
                fontSize: 18,
                fontWeight: FontWeight.w900,
              ),
            ),
          ),
          // 전투 음악·효과음 음소거 토글(설정은 기기에 저장됩니다).
          IconButton(
            onPressed: _toggleMute,
            tooltip: _audio.muted ? '소리 켜기' : '소리 끄기',
            visualDensity: VisualDensity.compact,
            icon: Icon(
              _audio.muted ? Icons.volume_off_rounded : Icons.volume_up_rounded,
              color: _audio.muted ? AppColors.ink3 : _gold,
              size: 20,
            ),
          ),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            decoration: BoxDecoration(
              color: AppColors.surface,
              borderRadius: BorderRadius.circular(14),
              border: Border.all(
                color: AppColors.amber.withValues(alpha: 0.28),
              ),
            ),
            child: Row(
              children: [
                const Icon(Icons.paid_rounded, color: _gold, size: 16),
                const SizedBox(width: 6),
                Text(
                  '$_chips 칩',
                  style: const TextStyle(
                    color: _gold,
                    fontWeight: FontWeight.w900,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _errorView() {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(
              Icons.cloud_off_rounded,
              color: AppColors.ink3,
              size: 42,
            ),
            const SizedBox(height: 12),
            Text(
              _error ?? '',
              textAlign: TextAlign.center,
              style: const TextStyle(
                color: AppColors.ink2,
                fontSize: 13,
                height: 1.5,
              ),
            ),
            const SizedBox(height: 16),
            OutlinedButton(
              onPressed: _loadAll,
              style: OutlinedButton.styleFrom(foregroundColor: _gold),
              child: const Text('다시 시도'),
            ),
          ],
        ),
      ),
    );
  }

  Widget _noticeBar() {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
      color: _surface,
      child: Text(
        _notice ?? '',
        style: const TextStyle(
          color: AppColors.ink2,
          fontSize: 11,
          height: 1.4,
        ),
      ),
    );
  }

  // --- 캐릭터 탭 ---

  Widget _characterTab() {
    final character = _character;
    if (character == null) {
      return const Center(
        child: Text(
          '캐릭터 정보를 불러오지 못했습니다.',
          style: TextStyle(color: AppColors.ink3),
        ),
      );
    }
    final stats = character['stats'] is Map
        ? Map<String, dynamic>.from(character['stats'] as Map)
        : <String, dynamic>{};
    final baseStats = character['base_stats'] is Map
        ? Map<String, dynamic>.from(character['base_stats'] as Map)
        : <String, dynamic>{};
    // 장착 목록은 상점 응답(_equipment)의 equipped 플래그에서 가져옵니다.
    // (캐릭터 행에는 장비 목록이 없어 예전에는 항상 0/3으로 보였습니다.)
    final equipment = _equippedItems();
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 24),
      children: [
        ArenaShowcase(
          look: _playerLook,
          name: _str(character['name']),
          subtitle:
              '${_tierName(_int(character['rating']))} · ${_int(character['rating'])}',
          height: 208,
        ),
        const SizedBox(height: 12),
        _characterCard(character),
        const SizedBox(height: 12),
        _sectionTitle('전투 스탯', '기본 + 장착 장비 + 강화'),
        const SizedBox(height: 8),
        GridView.count(
          crossAxisCount: 2,
          shrinkWrap: true,
          physics: const NeverScrollableScrollPhysics(),
          mainAxisSpacing: 8,
          crossAxisSpacing: 8,
          childAspectRatio: 2.15,
          children: _statOrder.map((key) {
            final total = _int(stats[key]);
            final base = _int(baseStats[key]);
            final suffix = key == 'crit' ? '%' : '';
            return _statTile(
              key: key,
              value: '$total$suffix',
              bonus: total - base,
            );
          }).toList(),
        ),
        const SizedBox(height: 14),
        _sectionTitle('장착 장비', '${equipment.length}/3'),
        const SizedBox(height: 8),
        ..._slotLabels.entries.map(
          (entry) => ArenaEquipSlotCard(
            slot: entry.key,
            label: entry.value,
            slotIcon: _slotIcons[entry.key] ?? Icons.shield_moon_rounded,
            item: _equippedInSlot(equipment, entry.key),
            onOpenShop: () => _openEquipmentTab(),
          ),
        ),
        if (equipment.isEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 2, bottom: 4),
            child: Text(
              '무기 · 방어구 · 장신구를 하나씩 장착하면 공격 · 방어 · 체력 · 치명타가 바로 올라갑니다.',
              style: TextStyle(
                color: AppColors.ink.withValues(alpha: 0.45),
                fontSize: 10,
                height: 1.5,
              ),
            ),
          ),
        const SizedBox(height: 14),
        _sectionTitle('최근 전적', '${_battles.length}건'),
        const SizedBox(height: 8),
        if (_battles.isEmpty)
          _emptyCard('아직 대전 기록이 없습니다. [대전] 탭에서 첫 승리를 노려 보세요.')
        else
          ..._battles.map(
            (row) => _battleRow(Map<String, dynamic>.from(row as Map)),
          ),
        const SizedBox(height: 14),
        const Text(
          '모든 성장과 대전은 게임 칩으로만 이루어집니다. 칩은 현금·리워드 포인트·'
          '기프티콘으로 바꿀 수 없으며, 장비와 강화 레벨은 이 계정에만 남습니다.',
          textAlign: TextAlign.center,
          style: TextStyle(color: AppColors.ink3, fontSize: 10, height: 1.5),
        ),
      ],
    );
  }

  Widget _characterCard(Map<String, dynamic> character) {
    final rating = _int(character['rating']);
    final battles = _int(character['battles']);
    final wins = _int(character['wins']);
    final losses = _int(character['losses']);
    final draws = _int(character['draws']);
    return Container(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 16),
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [_card, AppColors.bg],
        ),
        borderRadius: BorderRadius.circular(22),
        border: Border.all(color: _gold.withValues(alpha: 0.22)),
      ),
      child: Column(
        children: [
          Row(
            children: [
              Container(
                width: 58,
                height: 58,
                alignment: Alignment.center,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: _gold.withValues(alpha: 0.14),
                  border: Border.all(color: _gold.withValues(alpha: 0.5)),
                ),
                child: Text(
                  _tierEmoji(rating),
                  style: const TextStyle(fontSize: 28),
                ),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Flexible(
                          child: Text(
                            _str(character['name']),
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                              color: AppColors.ink,
                              fontSize: 18,
                              fontWeight: FontWeight.w900,
                            ),
                          ),
                        ),
                        IconButton(
                          onPressed: _busy ? null : _rename,
                          icon: const Icon(
                            Icons.edit_rounded,
                            size: 15,
                            color: AppColors.ink3,
                          ),
                          padding: EdgeInsets.zero,
                          constraints: const BoxConstraints(
                            minWidth: 30,
                            minHeight: 30,
                          ),
                        ),
                      ],
                    ),
                    Text(
                      '${_tierName(rating)} · 레이팅 $rating',
                      style: const TextStyle(
                        color: _gold,
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    const SizedBox(height: 3),
                    Row(
                      children: [
                        Text(
                          '⚡ 전투력 ${_int(character['combat_power'])}',
                          style: const TextStyle(
                            color: AppColors.ink,
                            fontSize: 11.5,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                        if (_mapOrNull(character['aura']) != null) ...[
                          const SizedBox(width: 8),
                          _auraBadge(_mapOrNull(character['aura'])),
                        ],
                      ],
                    ),
                    const SizedBox(height: 2),
                    Text(
                      '닉네임 ${_str(character['nickname'])}',
                      style: const TextStyle(
                        color: AppColors.ink3,
                        fontSize: 10,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 14),
          Row(
            children: [
              _recordChip('전적', '$battles전'),
              _recordChip('승리', '$wins', color: _mint),
              _recordChip('패배', '$losses', color: _rose),
              _recordChip('무승부', '$draws', color: _gold),
              _recordChip(
                '승률',
                '${_double(character['win_rate']).toStringAsFixed(1)}%',
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _recordChip(
    String label,
    String value, {
    Color color = AppColors.ink,
  }) {
    return Expanded(
      child: Column(
        children: [
          Text(
            value,
            style: TextStyle(
              color: color,
              fontSize: 14,
              fontWeight: FontWeight.w900,
            ),
          ),
          const SizedBox(height: 2),
          Text(
            label,
            style: const TextStyle(color: AppColors.ink3, fontSize: 9),
          ),
        ],
      ),
    );
  }

  Widget _statTile({
    required String key,
    required String value,
    required int bonus,
  }) {
    final color = switch (key) {
      'attack' => _rose,
      'defense' => _blue,
      'hp' => _mint,
      _ => _violet,
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.09),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: color.withValues(alpha: 0.28)),
      ),
      child: Row(
        children: [
          Icon(_statIcons[key], color: color, size: 18),
          const SizedBox(width: 8),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Text(
                  _statLabels[key] ?? key,
                  style: const TextStyle(color: AppColors.ink3, fontSize: 10),
                ),
                Row(
                  children: [
                    Text(
                      value,
                      style: const TextStyle(
                        color: AppColors.ink,
                        fontSize: 17,
                        fontWeight: FontWeight.w900,
                      ),
                    ),
                    if (bonus > 0) ...[
                      const SizedBox(width: 4),
                      Text(
                        '+$bonus',
                        style: TextStyle(
                          color: color,
                          fontSize: 10,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                    ],
                  ],
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Map<String, dynamic>? _equippedInSlot(
    List<Map<String, dynamic>> equipment,
    String slot,
  ) {
    for (final entry in equipment) {
      if (_str(entry['slot']) == slot) return entry;
    }
    return null;
  }

  /// 캐릭터 탭의 "착용하기" → 장비·강화 탭으로 이동합니다.
  void _openEquipmentTab() {
    _tabController.animateTo(1);
    _toast('아래 목록에서 장비를 골라 [구매] → [장착] 순서로 눌러 주세요.');
  }

  Widget _battleRow(Map<String, dynamic> row) {
    final result = _str(row['result']);
    final color = result == 'win'
        ? _mint
        : result == 'lose'
        ? _rose
        : _gold;
    final label = row['defended'] == true
        ? '방어'
        : row['kind'] == 'pvp'
        ? 'PvP'
        : 'AI';
    final loot = _mapOrNull(row['loot']);
    final lootMessage = loot != null && loot['occurred'] == true
        ? _str(loot['message'])
        : '';
    return Container(
      margin: const EdgeInsets.only(bottom: 6),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
      decoration: BoxDecoration(
        color: AppColors.ink.withValues(alpha: 0.035),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
                decoration: BoxDecoration(
                  color: color.withValues(alpha: 0.16),
                  borderRadius: BorderRadius.circular(7),
                ),
                child: Text(
                  result == 'win'
                      ? '승'
                      : result == 'lose'
                      ? '패'
                      : '무',
                  style: TextStyle(
                    color: color,
                    fontSize: 10,
                    fontWeight: FontWeight.w900,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  '$label · ${_str(row['opponent_name'])}',
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(color: AppColors.ink2, fontSize: 11),
                ),
              ),
              Text(
                '${_int(row['payout']) - _int(row['wager']) >= 0 ? '+' : ''}'
                '${_int(row['payout']) - _int(row['wager'])}칩',
                style: TextStyle(
                  color: color,
                  fontSize: 10,
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(width: 8),
              Text(
                '${_int(row['rating_after'])}',
                style: const TextStyle(color: AppColors.ink3, fontSize: 10),
              ),
            ],
          ),
          if (lootMessage.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(left: 2, top: 5),
              child: Text(
                lootMessage,
                style: TextStyle(
                  color: _str(loot?['direction']) == 'lost' ? _rose : _mint,
                  fontSize: 9.5,
                  fontWeight: FontWeight.w800,
                ),
              ),
            ),
        ],
      ),
    );
  }

  // --- 장비 탭 ---

  Widget _equipmentTab() {
    final slots = <String, List<dynamic>>{
      for (final slot in _slotLabels.keys) slot: [],
    };
    for (final raw in _equipment) {
      if (raw is! Map) continue;
      final slot = _str(raw['slot']);
      slots.putIfAbsent(slot, () => []).add(raw);
    }
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 24),
      children: [
        _chipBanner(),
        const SizedBox(height: 8),
        _ownedSummary(),
        const SizedBox(height: 12),
        for (final slot in slots.keys) ...[
          Row(
            children: [
              Text(
                _slotLabels[slot] ?? slot,
                style: const TextStyle(
                  color: AppColors.ink,
                  fontSize: 14,
                  fontWeight: FontWeight.w900,
                ),
              ),
              const SizedBox(width: 6),
              Text(
                '${_equipCount(slot, slots[slot] ?? const [])}/1 장착',
                style: const TextStyle(color: AppColors.ink3, fontSize: 10),
              ),
            ],
          ),
          const SizedBox(height: 8),
          ...(slots[slot] ?? const []).map((raw) {
            final item = Map<String, dynamic>.from(raw as Map);
            return ArenaShopItemCard(
              item: item,
              chips: _chips,
              busy: _busy,
              onBuy: () => _buy(item),
              onEquip: () => _equip(item),
              onEnhance: () => _enhance(item),
            );
          }),
          const SizedBox(height: 12),
        ],
        const SizedBox(height: 4),
        const Text(
          '장비 구매·장착·강화는 게임 칩만 사용합니다. 강화는 +10까지 가능하고, '
          '실패해도 레벨이 내려가지 않습니다. 장착한 장비는 바로 다음 대전부터 반영됩니다.',
          textAlign: TextAlign.center,
          style: TextStyle(color: AppColors.ink3, fontSize: 10, height: 1.5),
        ),
      ],
    );
  }

  int _equipCount(String slot, List<dynamic> items) {
    return items
        .where((item) => item is Map && item['equipped'] == true)
        .length;
  }

  /// "보유 3/9 · 장착 2/3" 요약 — 구매·장착 상태를 한 줄로 파악하게 합니다.
  Widget _ownedSummary() {
    final owned = _equipment
        .whereType<Map>()
        .where((e) => e['owned'] == true)
        .length;
    final equipped = _equipment
        .whereType<Map>()
        .where((e) => e['equipped'] == true)
        .length;
    final total = _equipment.whereType<Map>().length;
    return Row(
      children: [
        Expanded(
          child: Text(
            '내 장비 $owned/$total 보유 · $equipped/3 장착',
            style: const TextStyle(color: AppColors.ink3, fontSize: 10.5),
          ),
        ),
        TextButton(
          onPressed: _busy ? null : () => _run(_loadShop),
          style: TextButton.styleFrom(
            foregroundColor: AppColors.ink3,
            padding: const EdgeInsets.symmetric(horizontal: 8),
            minimumSize: const Size(0, 28),
            tapTargetSize: MaterialTapTargetSize.shrinkWrap,
          ),
          child: const Text('상점 새로고침', style: TextStyle(fontSize: 10)),
        ),
      ],
    );
  }

  Widget _chipBanner() {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      decoration: BoxDecoration(
        color: _gold.withValues(alpha: 0.08),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: _gold.withValues(alpha: 0.3)),
      ),
      child: Row(
        children: [
          const Icon(Icons.paid_rounded, color: _gold, size: 18),
          const SizedBox(width: 8),
          const Text(
            '게임 칩',
            style: TextStyle(
              color: AppColors.ink2,
              fontSize: 12,
              fontWeight: FontWeight.w700,
            ),
          ),
          const Spacer(),
          Text(
            '$_chips칩',
            style: const TextStyle(
              color: _gold,
              fontSize: 16,
              fontWeight: FontWeight.w900,
            ),
          ),
        ],
      ),
    );
  }

  // --- 대전 탭 ---

  Widget _battleTab() {
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 24),
      children: [
        ArenaDailyQuotaBar(
          quota: _daily,
          busy: _busy,
          adBusy: _adBusy,
          onRefill: _refillByAd,
        ),
        const SizedBox(height: 12),
        ArenaBetSelector(
          wager: _wager,
          chips: _chips,
          enabled: !_busy,
          skip: _skipAnimation,
          onWagerChanged: (value) => setState(() => _wager = value),
          onSkipChanged: (value) => setState(() => _skipAnimation = value),
        ),
        const SizedBox(height: 16),
        _sectionTitle('AI 대전', '항상 열려 있음'),
        const SizedBox(height: 8),
        if (_bots.isEmpty)
          _emptyCard('AI 상대를 불러오지 못했습니다. 새로고침해 주세요.')
        else
          ..._bots.map(
            (raw) => _botCard(Map<String, dynamic>.from(raw as Map)),
          ),
        const SizedBox(height: 16),
        Row(
          children: [
            Expanded(child: _sectionTitle('유저 PvP', '비슷한 레이팅')),
            IconButton(
              onPressed: _busy ? null : () => _run(_loadOpponents),
              icon: const Icon(
                Icons.refresh_rounded,
                size: 18,
                color: AppColors.ink3,
              ),
            ),
          ],
        ),
        const SizedBox(height: 4),
        if (_opponents.isEmpty)
          _emptyCard(
            '아직 대전할 유저 캐릭터가 없습니다. 다른 이용자가 아레나에 들어오면 '
            '레이팅이 비슷한 순서로 여기에 나타납니다.',
          )
        else
          ..._opponents.map(
            (raw) => _opponentCard(Map<String, dynamic>.from(raw as Map)),
          ),
        const SizedBox(height: 12),
        Text(
          '대전은 상대의 저장된 장착 상태와 비동기로 진행되며, 상대가 접속하지 않아도 '
          '결과와 레이팅이 기록됩니다. 승리 보상은 상대가 강할수록 커지고 '
          '기대 환수율은 94%(하우스 유리)로 고정입니다. '
          '대전은 하루 ${_daily.freePerDay}회 무료, 광고 1편당 +${_daily.refillAmount}회'
          '(하루 ${_daily.refillDailyMax}회까지)입니다.',
          textAlign: TextAlign.center,
          style: const TextStyle(
            color: AppColors.ink3,
            fontSize: 10,
            height: 1.5,
          ),
        ),
      ],
    );
  }

  Widget _botCard(Map<String, dynamic> bot) {
    final chance = _double(bot['win_chance']);
    final multiplier = _double(bot['win_payout_multiplier']);
    final stats = bot['stats'] is Map
        ? Map<String, dynamic>.from(bot['stats'] as Map)
        : <String, dynamic>{};
    final color = switch (_str(bot['id'])) {
      'easy' => _mint,
      'hard' => _rose,
      _ => _blue,
    };
    return Container(
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.08),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: color.withValues(alpha: 0.3)),
      ),
      child: Column(
        children: [
          Row(
            children: [
              ArenaFighterThumb(look: _lookFor(bot), size: 40),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      _str(bot['name']),
                      style: const TextStyle(
                        color: AppColors.ink,
                        fontSize: 13.5,
                        fontWeight: FontWeight.w900,
                      ),
                    ),
                    Text(
                      '공격 ${_int(stats['attack'])} · 방어 ${_int(stats['defense'])} · '
                      '체력 ${_int(stats['hp'])} · 치명 ${_int(stats['crit'])}%',
                      style: const TextStyle(
                        color: AppColors.ink3,
                        fontSize: 10,
                      ),
                    ),
                  ],
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
                decoration: BoxDecoration(
                  color: color.withValues(alpha: 0.16),
                  borderRadius: BorderRadius.circular(9),
                ),
                child: Text(
                  '승률 ${(chance * 100).toStringAsFixed(0)}%',
                  style: TextStyle(
                    color: color,
                    fontSize: 10.5,
                    fontWeight: FontWeight.w900,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              Expanded(
                child: Text(
                  '승리 시 ${multiplier.toStringAsFixed(2)}배 · '
                  '레이팅 +${_int(bot['rating_win'])} / ${_int(bot['rating_loss'])}',
                  style: const TextStyle(color: AppColors.ink3, fontSize: 10),
                ),
              ),
              SizedBox(
                height: 32,
                child: ElevatedButton(
                  onPressed: _busy ? null : () => _battleAi(bot),
                  style: ElevatedButton.styleFrom(
                    backgroundColor: color.withValues(alpha: 0.22),
                    foregroundColor: color,
                    elevation: 0,
                    padding: const EdgeInsets.symmetric(horizontal: 16),
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(10),
                    ),
                  ),
                  child: const Text(
                    '도전',
                    style: TextStyle(
                      fontSize: 11.5,
                      fontWeight: FontWeight.w900,
                    ),
                  ),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _opponentCard(Map<String, dynamic> opponent) {
    final chance = _double(opponent['win_chance']);
    final used = _int(opponent['battles_today']);
    final limit = _int(opponent['daily_limit']);
    final exhausted = limit > 0 && used >= limit;
    return Container(
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: AppColors.ink.withValues(alpha: 0.04),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: AppColors.border),
      ),
      child: Row(
        children: [
          Container(
            width: 40,
            height: 40,
            alignment: Alignment.center,
            child: ArenaFighterThumb(look: _lookFor(opponent), size: 38),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '${_str(opponent['name'])}  ${_int(opponent['rating'])}'
                  '${_mapOrNull(opponent['aura']) == null ? '' : "  ${_str(_mapOrNull(opponent['aura'])?['emoji'])}${_str(_mapOrNull(opponent['aura'])?['label'])}"}',
                  style: const TextStyle(
                    color: AppColors.ink,
                    fontSize: 12.5,
                    fontWeight: FontWeight.w800,
                  ),
                ),
                Text(
                  '⚡${_int(opponent['combat_power'])} · '
                  '승률 ${(_double(opponent['win_rate'])).toStringAsFixed(0)}% · '
                  '내 예상 ${(chance * 100).toStringAsFixed(0)}% · '
                  '오늘 $used/$limit',
                  style: const TextStyle(color: AppColors.ink3, fontSize: 10),
                ),
              ],
            ),
          ),
          TextButton(
            onPressed: () => _inspect(
              _str(opponent['nickname']).isNotEmpty
                  ? _str(opponent['nickname'])
                  : _str(opponent['name']),
            ),
            style: TextButton.styleFrom(
              foregroundColor: AppColors.ink3,
              padding: const EdgeInsets.symmetric(horizontal: 4),
              minimumSize: const Size(0, 32),
              tapTargetSize: MaterialTapTargetSize.shrinkWrap,
            ),
            child: const Text(
              '구경',
              style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700),
            ),
          ),
          SizedBox(
            height: 32,
            child: ElevatedButton(
              onPressed: _busy || exhausted ? null : () => _battlePvp(opponent),
              style: ElevatedButton.styleFrom(
                backgroundColor: (exhausted ? AppColors.border : _violet)
                    .withValues(alpha: 0.22),
                foregroundColor: exhausted ? AppColors.ink3 : _violet,
                elevation: 0,
                padding: const EdgeInsets.symmetric(horizontal: 14),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(10),
                ),
              ),
              child: Text(
                exhausted ? '한도' : '도전',
                style: const TextStyle(
                  fontSize: 11.5,
                  fontWeight: FontWeight.w900,
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  // --- 스테이지 탭 ---

  Widget _stageTab() {
    final dashboard = _stage;
    if (dashboard == null) {
      return ListView(
        padding: const EdgeInsets.fromLTRB(16, 14, 16, 24),
        children: [
          _emptyCard('스테이지 정보를 불러오지 못했습니다.\n네트워크를 확인하고 다시 시도해 주세요.'),
          const SizedBox(height: 10),
          Center(
            child: OutlinedButton(
              onPressed: _busy ? null : () => _run(_loadStages),
              style: OutlinedButton.styleFrom(foregroundColor: _gold),
              child: const Text('다시 시도'),
            ),
          ),
        ],
      );
    }
    final current = ArenaStageInfo.fromJson(dashboard['current']);
    final nextBoss = ArenaStageInfo.fromJson(dashboard['next_boss']);
    final nextBossDrop = _mapOrNull(
      _mapOrNull(dashboard['next_boss'])?['boss_drop'],
    );
    final zones = ArenaZone.listFrom(dashboard['zones']);
    final highest = _int(dashboard['highest_cleared_stage']);
    final maxDesigned = _int(dashboard['max_designed_stage'], 100);
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 24),
      children: [
        ArenaDailyQuotaBar(
          quota: _daily,
          busy: _busy,
          adBusy: _adBusy,
          onRefill: _refillByAd,
        ),
        const SizedBox(height: 12),
        ArenaBetSelector(
          wager: _wager,
          chips: _chips,
          enabled: !_busy,
          skip: _skipAnimation,
          onWagerChanged: (value) {
            setState(() => _wager = value);
            unawaited(_loadStages());
          },
          onSkipChanged: (value) => setState(() => _skipAnimation = value),
        ),
        const SizedBox(height: 14),
        Row(
          children: [
            Expanded(
              child: _sectionTitle(
                '스테이지 사다리',
                '$maxDesigned층 + 무한 도전 · 최고 $highest층',
              ),
            ),
            IconButton(
              onPressed: _busy ? null : () => _run(_loadStages),
              icon: const Icon(
                Icons.refresh_rounded,
                size: 18,
                color: AppColors.ink3,
              ),
            ),
          ],
        ),
        const SizedBox(height: 6),
        if (current != null)
          ArenaStageCard(
            info: current,
            highestCleared: highest,
            wager: _wager,
            busy: _busy,
            onChallenge: () => _challengeStage(),
            onReplay: highest >= 1
                ? () => _challengeStage(stage: highest)
                : null,
          ),
        const SizedBox(height: 10),
        if (nextBoss != null)
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
            decoration: BoxDecoration(
              color: _rose.withValues(alpha: 0.08),
              borderRadius: BorderRadius.circular(14),
              border: Border.all(color: _rose.withValues(alpha: 0.3)),
            ),
            child: Row(
              children: [
                ArenaMonsterSprite(
                  stage: nextBoss.stage,
                  height: 36,
                  width: 36,
                  showAura: false,
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        '다음 보스 · ${nextBoss.stage}층 ${nextBoss.name}',
                        style: const TextStyle(
                          color: AppColors.ink,
                          fontSize: 11.5,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                      Text(
                        '${nextBoss.zoneName} · ${nextBoss.statsLine}',
                        style: const TextStyle(
                          color: AppColors.ink3,
                          fontSize: 9.5,
                        ),
                      ),
                      if (nextBossDrop != null)
                        Text(
                          '👑 드롭 ${_str(nextBossDrop['emoji'])} ${_str(nextBossDrop['name'])} '
                          '${(_double(nextBossDrop['chance']) * 100).toStringAsFixed(0)}% · '
                          '남은 서버 수량 '
                          '${_int(_mapOrNull(nextBossDrop['supply'])?['remaining'])}/'
                          '${_int(_mapOrNull(nextBossDrop['supply'])?['cap'])}',
                          style: TextStyle(
                            color: arenaRarityColor(
                              _str(nextBossDrop['rarity']),
                            ),
                            fontSize: 9,
                          ),
                        ),
                    ],
                  ),
                ),
                Text(
                  '승률 ${(nextBoss.winChance * 100).toStringAsFixed(0)}%',
                  style: const TextStyle(
                    color: _rose,
                    fontSize: 10.5,
                    fontWeight: FontWeight.w900,
                  ),
                ),
              ],
            ),
          ),
        const SizedBox(height: 14),
        _sectionTitle('구역', '${zones.length}개 · 10층마다 보스'),
        const SizedBox(height: 8),
        if (zones.isEmpty)
          _emptyCard('구역 정보를 불러오지 못했습니다.')
        else
          ArenaZoneLadder(
            zones: zones,
            highestCleared: highest,
            currentStage: current?.stage ?? highest + 1,
            busy: _busy,
            onPickStage: (stage) => _challengeStage(stage: stage),
          ),
        const SizedBox(height: 12),
        const Text(
          '10구역 × 10층 = 100층까지 주식 테마 사다리가 이어지고, 101층부터는 적이 계속 '
          '강해지는 무한 도전입니다. 도전 1회마다 하루 도전권 1장을 쓰고, 승리하면 '
          '상대가 강할수록 큰 게임 칩 보상을 받습니다(기대 환수율 94% 고정). '
          '🎬 승리 직후 광고를 보면 그 승리 보상을 한 번 더(2배) 받을 수 있습니다.',
          textAlign: TextAlign.center,
          style: TextStyle(color: AppColors.ink3, fontSize: 10, height: 1.5),
        ),
      ],
    );
  }

  // --- 랭킹 탭 ---

  Widget _rankTab() {
    final myNickname = _str(_character?['nickname']);
    final byPower = _leaderboardSort == 'power';
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 24),
      children: [
        Row(
          children: [
            Expanded(
              child: _sectionTitle(
                byPower ? '전투력 랭킹' : '아레나 랭킹',
                byPower
                    ? '${_standings.length}명 · 전투력 순'
                    : '${_standings.length}명 · 레이팅 순',
              ),
            ),
            IconButton(
              onPressed: _busy ? null : () => _run(_loadLeaderboard),
              icon: const Icon(
                Icons.refresh_rounded,
                size: 18,
                color: AppColors.ink3,
              ),
            ),
          ],
        ),
        const SizedBox(height: 6),
        Row(
          children: [
            _rankSortChip('레이팅 순', 'rating'),
            const SizedBox(width: 6),
            _rankSortChip('⚡ 전투력 순', 'power'),
          ],
        ),
        const SizedBox(height: 10),
        if (_standings.isEmpty)
          _emptyCard('아직 랭킹이 없습니다. 첫 대전으로 순위를 만들어 보세요.')
        else
          ..._standings.map((raw) {
            final row = Map<String, dynamic>.from(raw as Map);
            final rank = _int(row['rank']);
            final mine =
                _str(row['nickname']) == myNickname && myNickname.isNotEmpty;
            final aura = _mapOrNull(row['aura']);
            return InkWell(
              onTap: () => _inspect(
                _str(row['nickname']).isNotEmpty
                    ? _str(row['nickname'])
                    : _str(row['name']),
              ),
              borderRadius: BorderRadius.circular(12),
              child: Container(
                margin: const EdgeInsets.only(bottom: 6),
                padding: const EdgeInsets.symmetric(
                  horizontal: 12,
                  vertical: 11,
                ),
                decoration: BoxDecoration(
                  color: mine
                      ? _gold.withValues(alpha: 0.12)
                      : AppColors.ink.withValues(alpha: 0.035),
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(
                    color: aura != null
                        ? arenaRarityColor(_str(aura['id'])).withValues(
                            alpha: aura['id'] == 'mythic' ? 0.6 : 0.32,
                          )
                        : (mine
                              ? _gold.withValues(alpha: 0.45)
                              : Colors.transparent),
                  ),
                ),
                child: Row(
                  children: [
                    SizedBox(
                      width: 34,
                      child: Text(
                        rank <= 3 ? ['🥇', '🥈', '🥉'][rank - 1] : '$rank',
                        style: const TextStyle(
                          color: AppColors.ink2,
                          fontSize: 13,
                          fontWeight: FontWeight.w900,
                        ),
                      ),
                    ),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            '${_str(row['name'])}${mine ? ' (나)' : ''}'
                            '${aura == null ? '' : '  ${_str(aura['emoji'])}${_str(aura['label'])}'}',
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                              color: AppColors.ink,
                              fontSize: 12.5,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          Text(
                            '${_int(row['wins'])}승 ${_int(row['losses'])}패 · '
                            '⚡${_int(row['combat_power'])}',
                            style: const TextStyle(
                              color: AppColors.ink3,
                              fontSize: 9.5,
                            ),
                          ),
                        ],
                      ),
                    ),
                    Text(
                      '${_int(row['rating'])}',
                      style: const TextStyle(
                        color: _gold,
                        fontSize: 13,
                        fontWeight: FontWeight.w900,
                      ),
                    ),
                    const SizedBox(width: 4),
                    const Icon(
                      Icons.visibility_rounded,
                      size: 14,
                      color: AppColors.border,
                    ),
                  ],
                ),
              ),
            );
          }),
        const SizedBox(height: 12),
        const Text(
          '레이팅은 PvP 승·패에 따라 Elo 방식으로 변합니다. 전투력은 기본 스탯 + '
          '장착 장비 + 강화를 합산한 값입니다. 랭커를 탭하면 착용 장비를 구경할 수 있습니다.',
          textAlign: TextAlign.center,
          style: TextStyle(color: AppColors.ink3, fontSize: 10, height: 1.5),
        ),
      ],
    );
  }

  Widget _rankSortChip(String label, String value) {
    final selected = _leaderboardSort == value;
    return Expanded(
      child: InkWell(
        borderRadius: BorderRadius.circular(10),
        onTap: _busy
            ? null
            : () {
                if (_leaderboardSort == value) return;
                setState(() => _leaderboardSort = value);
                unawaited(_run(_loadLeaderboard));
              },
        child: Container(
          height: 32,
          alignment: Alignment.center,
          decoration: BoxDecoration(
            color: selected
                ? _gold.withValues(alpha: 0.16)
                : AppColors.ink.withValues(alpha: 0.04),
            borderRadius: BorderRadius.circular(10),
            border: Border.all(
              color: selected
                  ? _gold.withValues(alpha: 0.55)
                  : AppColors.border,
            ),
          ),
          child: Text(
            label,
            style: TextStyle(
              color: selected ? _gold : AppColors.ink3,
              fontSize: 11,
              fontWeight: FontWeight.w800,
            ),
          ),
        ),
      ),
    );
  }

  /// 랭킹·상대 목록에서 한 사람의 착용 장비를 구경합니다(서버가 개인정보를 빼고 보냅니다).
  Future<void> _inspect(String nickname) async {
    final target = nickname.trim();
    if (target.isEmpty || _busy) return;
    if (target == _str(_character?['nickname'])) {
      _toast('내 캐릭터입니다. [캐릭터] 탭에서 확인할 수 있어요.');
      return;
    }
    await _run(() async {
      final body = await _request(
        'GET',
        '/api/chat/community/arena/inspect/${Uri.encodeComponent(target)}',
      );
      final profile = _mapOrNull(body['profile']);
      if (profile == null || !mounted) {
        _toast('장비 정보를 불러오지 못했습니다.', error: true);
        return;
      }
      await showDialog<void>(
        context: context,
        builder: (dialogContext) => ArenaInspectDialog(profile: profile),
      );
    });
  }

  Widget _auraBadge(Map<String, dynamic>? aura) {
    if (aura == null) return const SizedBox.shrink();
    final color = arenaRarityColor(_str(aura['id']));
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.16),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: color.withValues(alpha: 0.5)),
      ),
      child: Text(
        '${_str(aura['emoji'])} ${_str(aura['label'])} 오라',
        style: TextStyle(
          color: color,
          fontSize: 9.5,
          fontWeight: FontWeight.w900,
        ),
      ),
    );
  }

  // --- 공통 조각 ---

  Widget _sectionTitle(String title, String subtitle) {
    return Row(
      children: [
        Text(
          title,
          style: const TextStyle(
            color: AppColors.ink,
            fontSize: 13.5,
            fontWeight: FontWeight.w900,
          ),
        ),
        const SizedBox(width: 8),
        Text(
          subtitle,
          style: const TextStyle(color: AppColors.ink3, fontSize: 10),
        ),
      ],
    );
  }

  Widget _emptyCard(String message) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
      decoration: BoxDecoration(
        color: AppColors.ink.withValues(alpha: 0.03),
        borderRadius: BorderRadius.circular(14),
      ),
      child: Text(
        message,
        textAlign: TextAlign.center,
        style: const TextStyle(
          color: AppColors.ink3,
          fontSize: 11,
          height: 1.5,
        ),
      ),
    );
  }

  String _tierName(int rating) {
    if (rating >= 1400) return '다이아';
    if (rating >= 1250) return '플래티넘';
    if (rating >= 1150) return '골드';
    if (rating >= 1050) return '실버';
    return '브론즈';
  }

  String _tierEmoji(int rating) {
    if (rating >= 1400) return '💎';
    if (rating >= 1250) return '🔷';
    if (rating >= 1150) return '🥇';
    if (rating >= 1050) return '🥈';
    return '🥉';
  }

  static int _int(dynamic value, [int fallback = 0]) {
    if (value is num) return value.toInt();
    if (value is String) return int.tryParse(value) ?? fallback;
    return fallback;
  }

  static double _double(dynamic value, [double fallback = 0]) {
    if (value is num) return value.toDouble();
    if (value is String) return double.tryParse(value) ?? fallback;
    return fallback;
  }

  static String _str(dynamic value) => value?.toString() ?? '';
}

/// 대전 탭의 베팅 칩 선택 + 연출 스킵.
///
/// 최소 5칩부터 보유 칩 전액(올인)까지 걸 수 있고, [BetRules]로 검증합니다.
/// 아레나 화면이 로딩 중이어도 그대로 보여 줄 수 있게 독립 위젯으로 분리했습니다.
class ArenaBetSelector extends StatelessWidget {
  const ArenaBetSelector({
    super.key,
    required this.wager,
    required this.chips,
    required this.skip,
    required this.onWagerChanged,
    required this.onSkipChanged,
    this.enabled = true,
  });

  // 최소 5칩(app/services/arena.py ARENA_MIN_WAGER) ~ 보유 칩 전액(올인).
  static const BetRules rules = BetRules(min: 5, max: kTechnicalMaxWager);
  static const List<int> presets = <int>[10, 25, 50, 100];

  final int wager;
  final int chips;
  final bool skip;
  final ValueChanged<int> onWagerChanged;
  final ValueChanged<bool> onSkipChanged;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            const Text(
              '베팅 칩',
              style: TextStyle(
                color: AppColors.ink,
                fontSize: 13.5,
                fontWeight: FontWeight.w900,
              ),
            ),
            const SizedBox(width: 8),
            Text(
              '$wager칩',
              style: const TextStyle(
                color: AppColors.amber,
                fontSize: 10,
                fontWeight: FontWeight.w700,
              ),
            ),
          ],
        ),
        const SizedBox(height: 8),
        BetAmountPanel(
          rules: rules,
          balance: chips,
          wager: wager,
          presets: presets,
          accent: AppColors.amber,
          enabled: enabled,
          onChanged: onWagerChanged,
        ),
        const SizedBox(height: 8),
        SkipToggle(
          value: skip,
          enabled: enabled,
          onChanged: onSkipChanged,
          label: '연출 스킵 · 전투 로그를 한 번에 보기',
        ),
      ],
    );
  }
}

/// 대전 결과를 2D 무대에서 턴별로 재생하는 시트.
///
/// 서버가 돌려준 전투 로그를 0.43초 간격으로 하나씩 재생하며, 검객이 실제로
/// 내닫고 맞는 연출·체력 바·피해 숫자를 보여 줍니다. 연출 스킵이 켜져 있으면
/// 로그와 결과를 한 번에 보여 줍니다.
class BattleSheet extends StatefulWidget {
  const BattleSheet({
    super.key,
    required this.battle,
    this.skip = false,
    this.playerLook = ArenaLook.empty,
    this.audio,
    this.stageMode = false,
    this.doubleAvailable = false,
    this.onDoubleReward,
  });

  final Map<String, dynamic> battle;
  final bool skip;
  final ArenaLook playerLook;

  /// 전투 효과음(타격·승패)을 내는 컨트롤러. null이면 무음으로 연출합니다.
  final ArenaAudio? audio;

  /// 스테이지 전투면 층·진행도·보상 2배 버튼을 함께 보여 줍니다.
  final bool stageMode;

  /// 이 승리에서 아직 2배를 받지 않았으면 true.
  final bool doubleAvailable;

  /// [🎬 광고 보고 보상 2배 받기]를 눌렀을 때 실행합니다(성공 시 안내 문구, 실패 시 null).
  final Future<String?> Function()? onDoubleReward;

  @override
  State<BattleSheet> createState() => _BattleSheetState();
}

class _BattleSheetState extends State<BattleSheet> {
  static const _mint = AppColors.teal;
  static const _rose = AppColors.rose;
  static const _gold = AppColors.amber;

  Timer? _timer;
  late int _visible;
  late bool _finished;
  bool _doubled = false;
  bool _doubleBusy = false;
  String? _doubleMessage;
  late final List<dynamic> _log;
  late final int _playerMax;
  late final int _opponentMax;
  Map<String, dynamic>? _bossDrop;
  Map<String, dynamic>? _loot;

  static int _int(dynamic value, [int fallback = 0]) =>
      _ArenaScreenState._int(value, fallback);
  static double _double(dynamic value, [double fallback = 0]) =>
      _ArenaScreenState._double(value, fallback);
  static String _str(dynamic value) => _ArenaScreenState._str(value);
  static Map<String, dynamic>? _mapOrNull(dynamic value) =>
      value is Map ? Map<String, dynamic>.from(value) : null;

  @override
  void initState() {
    super.initState();
    _log = widget.battle['log'] is List
        ? widget.battle['log'] as List
        : const [];
    _bossDrop = widget.battle['drop'] is Map
        ? Map<String, dynamic>.from(widget.battle['drop'] as Map)
        : null;
    _loot = widget.battle['loot'] is Map
        ? Map<String, dynamic>.from(widget.battle['loot'] as Map)
        : null;
    _playerMax = math.max(
      1,
      _ArenaScreenState._int(widget.battle['player_max_hp'], 1),
    );
    _opponentMax = math.max(
      1,
      _ArenaScreenState._int(widget.battle['opponent_max_hp'], 1),
    );
    if (widget.skip) {
      _visible = _log.length;
      _finished = true;
      _announceResult();
      return;
    }
    _visible = 0;
    _finished = _log.isEmpty;
    if (_finished) {
      _announceResult();
      return;
    }
    _timer = Timer.periodic(const Duration(milliseconds: 430), (timer) {
      if (!mounted) return;
      if (_visible >= _log.length) {
        timer.cancel();
        setState(() => _finished = true);
        _announceResult();
        return;
      }
      setState(() => _visible += 1);
      HapticFeedback.selectionClick();
      _playLogSound(_visible - 1);
    });
  }

  /// 방금 보여 준 로그 한 줄에 맞는 타격음을 냅니다(빗나감은 무음).
  void _playLogSound(int index) {
    final audio = widget.audio;
    if (audio == null || index < 0 || index >= _log.length) return;
    final entry = _log[index];
    if (entry is! Map) return;
    final damage = _ArenaScreenState._int(entry['damage']);
    if (damage <= 0) return;
    unawaited(audio.playHit(crit: entry['crit'] == true));
  }

  /// 승리·패배 효과음은 연출이 끝난 뒤 한 번만 냅니다.
  void _announceResult() {
    final audio = widget.audio;
    if (audio == null) return;
    final result = _ArenaScreenState._str(widget.battle['result']);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      unawaited(audio.playResult(result));
    });
  }

  Future<void> _claimDouble() async {
    final handler = widget.onDoubleReward;
    if (handler == null || _doubleBusy || _doubled) return;
    setState(() {
      _doubleBusy = true;
    });
    try {
      final message = await handler();
      if (!mounted) return;
      if (message != null) {
        setState(() {
          _doubled = true;
          _doubleMessage = message;
        });
      }
    } finally {
      if (mounted) setState(() => _doubleBusy = false);
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  int get _playerHp {
    if (_log.isEmpty) return _ArenaScreenState._int(widget.battle['player_hp']);
    if (_visible == 0) return _playerMax;
    final entry = _log[(_visible - 1).clamp(0, _log.length - 1)];
    return _ArenaScreenState._int((entry as Map)['player_hp'], _playerMax);
  }

  int get _opponentHp {
    if (_log.isEmpty) {
      return _ArenaScreenState._int(widget.battle['opponent_hp']);
    }
    if (_visible == 0) return _opponentMax;
    final entry = _log[(_visible - 1).clamp(0, _log.length - 1)];
    return _ArenaScreenState._int((entry as Map)['opponent_hp'], _opponentMax);
  }

  ArenaLook get _opponentLook {
    final raw = widget.battle['opponent'];
    if (raw is! Map) return ArenaLook.empty;
    final map = Map<String, dynamic>.from(raw);
    final stats = map['stats'] is Map
        ? Map<String, dynamic>.from(map['stats'] as Map)
        : <String, dynamic>{};
    // 스테이지 전투의 상대는 그 층의 몬스터·보스 도트로 그립니다.
    final stage = map['stage'];
    return ArenaLook.fromStats(
      stats,
      difficulty: map['difficulty']?.toString(),
      monsterStage: stage is num ? stage.toInt() : int.tryParse('$stage'),
    );
  }

  @override
  Widget build(BuildContext context) {
    final result = _ArenaScreenState._str(widget.battle['result']);
    final color = result == 'win'
        ? _mint
        : result == 'lose'
        ? _rose
        : _gold;
    final opponent = widget.battle['opponent'] is Map
        ? Map<String, dynamic>.from(widget.battle['opponent'] as Map)
        : <String, dynamic>{};
    final opponentName = _ArenaScreenState._str(opponent['name']);
    final net =
        _ArenaScreenState._int(widget.battle['payout']) -
        _ArenaScreenState._int(widget.battle['wager']);
    return SafeArea(
      top: false,
      child: Container(
        padding: const EdgeInsets.fromLTRB(16, 14, 16, 16),
        decoration: const BoxDecoration(
          color: AppColors.bg,
          borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
        ),
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Container(
                width: 42,
                height: 4,
                decoration: BoxDecoration(
                  color: AppColors.border,
                  borderRadius: BorderRadius.circular(2),
                ),
              ),
              const SizedBox(height: 12),
              Text(
                _finished
                    ? result == 'win'
                          ? '승리!'
                          : result == 'lose'
                          ? '패배'
                          : '무승부'
                    : '전투 중…',
                style: TextStyle(
                  color: _finished ? color : AppColors.ink2,
                  fontSize: 20,
                  fontWeight: FontWeight.w900,
                ),
              ),
              const SizedBox(height: 2),
              Text(
                'vs $opponentName',
                style: const TextStyle(color: AppColors.ink3, fontSize: 11),
              ),
              const SizedBox(height: 10),
              ArenaBattleStage(
                player: widget.playerLook,
                opponent: _opponentLook,
                playerName: '나',
                opponentName: opponentName,
                log: _log,
                visible: _visible,
                playerHp: _playerHp,
                opponentHp: _opponentHp,
                playerMaxHp: _playerMax,
                opponentMaxHp: _opponentMax,
                skip: widget.skip,
                height: 226,
              ),
              const SizedBox(height: 10),
              Container(
                height: 120,
                width: double.infinity,
                decoration: BoxDecoration(
                  color: AppColors.surfaceAlt,
                  borderRadius: BorderRadius.circular(14),
                ),
                child: ListView.builder(
                  reverse: true,
                  padding: const EdgeInsets.symmetric(
                    horizontal: 12,
                    vertical: 8,
                  ),
                  itemCount: _visible.clamp(0, 6),
                  itemBuilder: (context, i) {
                    final index = _visible - 1 - i;
                    final entry = _log[index] is Map
                        ? Map<String, dynamic>.from(_log[index] as Map)
                        : <String, dynamic>{};
                    final mine =
                        _ArenaScreenState._str(entry['actor']) == 'player';
                    return Padding(
                      padding: const EdgeInsets.symmetric(vertical: 3),
                      child: Row(
                        children: [
                          Icon(
                            mine
                                ? Icons.arrow_forward_rounded
                                : Icons.arrow_back_rounded,
                            size: 13,
                            color: mine ? _mint : _rose,
                          ),
                          const SizedBox(width: 6),
                          Expanded(
                            child: Text(
                              _ArenaScreenState._str(entry['text']),
                              style: TextStyle(
                                color: entry['crit'] == true
                                    ? _gold
                                    : AppColors.ink2,
                                fontSize: 11.5,
                                fontWeight: entry['crit'] == true
                                    ? FontWeight.w900
                                    : FontWeight.w500,
                              ),
                            ),
                          ),
                        ],
                      ),
                    );
                  },
                ),
              ),
              if (_finished) ...[
                const SizedBox(height: 12),
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceEvenly,
                  children: [
                    _resultStat(
                      '베팅',
                      '${_ArenaScreenState._int(widget.battle['wager'])}칩',
                    ),
                    _resultStat(
                      '정산',
                      '${net >= 0 ? '+' : ''}$net칩',
                      color: net >= 0 ? _mint : _rose,
                    ),
                    _resultStat(
                      '레이팅',
                      '${_ArenaScreenState._int(widget.battle['rating_before'])} → '
                          '${_ArenaScreenState._int(widget.battle['rating_after'])}',
                      color: _gold,
                    ),
                  ],
                ),
                if (widget.stageMode) ...[
                  const SizedBox(height: 12),
                  _stageSummary(result),
                  if (widget.doubleAvailable) ...[
                    const SizedBox(height: 10),
                    _doubleBlock(),
                  ],
                ],
                if (_bossDrop != null) ...[
                  const SizedBox(height: 10),
                  _bossDropBlock(_bossDrop!),
                ],
                if (_loot != null && _loot!['occurred'] == true) ...[
                  const SizedBox(height: 10),
                  _lootBlock(_loot!),
                ],
                const SizedBox(height: 12),
                SizedBox(
                  width: double.infinity,
                  child: TextButton(
                    onPressed: () => Navigator.pop(context),
                    style: TextButton.styleFrom(
                      backgroundColor: color.withValues(alpha: 0.16),
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(12),
                      ),
                    ),
                    child: Text(
                      '닫기',
                      style: TextStyle(
                        color: color,
                        fontWeight: FontWeight.w900,
                      ),
                    ),
                  ),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }

  /// 보스 드롭 결과 — 등급 색카드로 이름·능력치·남은 서버 수량을 보여 줍니다.
  Widget _bossDropBlock(Map<String, dynamic> drop) {
    final dropped = drop['dropped'] == true;
    final rarity = _mapOrNull(drop['rarity']);
    final color = arenaRarityColor(_str(rarity?['id']));
    final item = _mapOrNull(drop['item']);
    final supply = _mapOrNull(drop['supply']) ?? <String, dynamic>{};
    final remaining = supply['remaining'];
    final stats = item != null && item['stats'] is Map
        ? Map<String, dynamic>.from(item['stats'] as Map)
        : <String, dynamic>{};
    final statsLine = stats.entries
        .map(
          (entry) =>
              '${_ArenaScreenState._statLabels[entry.key] ?? entry.key} +${_int(entry.value)}',
        )
        .join(' · ');
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: color.withValues(alpha: dropped ? 0.12 : 0.05),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(
          color: color.withValues(alpha: dropped ? 0.6 : 0.22),
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Text(dropped ? '🎁' : '👑', style: const TextStyle(fontSize: 15)),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  dropped ? '보스 드롭 · ${_str(item?['name'])}' : '보스 드롭 판정',
                  style: TextStyle(
                    color: dropped ? color : AppColors.ink2,
                    fontSize: 12,
                    fontWeight: FontWeight.w900,
                  ),
                ),
              ),
              if (rarity != null)
                Text(
                  '${_str(rarity['emoji'])} ${_str(rarity['label'])}',
                  style: TextStyle(
                    color: color,
                    fontSize: 10,
                    fontWeight: FontWeight.w900,
                  ),
                ),
            ],
          ),
          const SizedBox(height: 4),
          Text(
            _str(drop['message']),
            style: const TextStyle(
              color: AppColors.ink2,
              fontSize: 10.5,
              height: 1.45,
            ),
          ),
          if (dropped && statsLine.isNotEmpty) ...[
            const SizedBox(height: 4),
            Text(
              statsLine,
              style: const TextStyle(color: AppColors.ink3, fontSize: 10),
            ),
          ],
          if (remaining != null) ...[
            const SizedBox(height: 4),
            Text(
              '서버 남은 수량 ${_int(supply['remaining'])}/${_int(supply['cap'])} · '
              '드롭 확률 ${(_double(drop['chance']) * 100).toStringAsFixed(0)}%',
              style: TextStyle(
                color: color.withValues(alpha: 0.85),
                fontSize: 9.5,
              ),
            ),
          ],
        ],
      ),
    );
  }

  /// PvP 약탈 결과 — 누가 무엇을 가져갔는지 선명하게.
  Widget _lootBlock(Map<String, dynamic> loot) {
    final lost = _str(loot['direction']) == 'lost';
    final item = _mapOrNull(loot['item']) ?? <String, dynamic>{};
    final color = lost ? _rose : _mint;
    final level = _int(item['enhance_level']);
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: color.withValues(alpha: 0.55)),
      ),
      child: Row(
        children: [
          Text(lost ? '💥' : '⚔️', style: const TextStyle(fontSize: 18)),
          const SizedBox(width: 8),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  _str(loot['message']),
                  style: TextStyle(
                    color: color,
                    fontSize: 12,
                    fontWeight: FontWeight.w900,
                    height: 1.35,
                  ),
                ),
                Text(
                  '${_str(item['slot_label'])} · ${_str(item['rarity'] == 'mythic'
                      ? '신화'
                      : item['rarity'] == 'heroic'
                      ? '영웅'
                      : item['rarity'] == 'rare'
                      ? '레어'
                      : '일반')}'
                  '${level > 0 ? ' · +$level' : ''}',
                  style: const TextStyle(color: AppColors.ink3, fontSize: 9.5),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _resultStat(
    String label,
    String value, {
    Color color = AppColors.ink,
  }) {
    return Column(
      children: [
        Text(
          value,
          style: TextStyle(
            color: color,
            fontSize: 13,
            fontWeight: FontWeight.w900,
          ),
        ),
        const SizedBox(height: 2),
        Text(
          label,
          style: const TextStyle(color: AppColors.ink3, fontSize: 9.5),
        ),
      ],
    );
  }

  /// 스테이지 진행도 한 줄 — 몇 층을 넘었고 다음이 어느 층인지.
  Widget _stageSummary(String result) {
    final stage = _ArenaScreenState._int(widget.battle['stage']);
    final highest = _ArenaScreenState._int(
      widget.battle['highest_cleared_stage'],
    );
    final next = _ArenaScreenState._int(
      widget.battle['next_stage'],
      highest + 1,
    );
    final zone = _ArenaScreenState._str(widget.battle['zone_name']);
    final firstClear = widget.battle['first_clear'] == true;
    final isBoss = widget.battle['is_boss'] == true;
    final cleared = result == 'win';
    final headline = cleared
        ? (firstClear ? '첫 클리어!' : '다시 클리어!')
        : result == 'draw'
        ? '무승부 · 참가비 환급'
        : '패배 · 층은 그대로';
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: (cleared ? _mint : _rose).withValues(alpha: 0.08),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(
          color: (cleared ? _mint : _rose).withValues(alpha: 0.28),
        ),
      ),
      child: Column(
        children: [
          Row(
            children: [
              Text(isBoss ? '👑' : '🗺️', style: const TextStyle(fontSize: 15)),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  '$stage층 · $zone',
                  style: const TextStyle(
                    color: AppColors.ink,
                    fontSize: 11.5,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
              Text(
                headline,
                style: TextStyle(
                  color: cleared ? _mint : _rose,
                  fontSize: 10.5,
                  fontWeight: FontWeight.w900,
                ),
              ),
            ],
          ),
          const SizedBox(height: 4),
          Row(
            children: [
              Expanded(
                child: Text(
                  cleared
                      ? '최고 기록 $highest층 · 다음은 $next층'
                      : '최고 기록 $highest층 · 다음은 ${highest + 1}층',
                  style: const TextStyle(color: AppColors.ink3, fontSize: 10),
                ),
              ),
              Text(
                '보상 ${_ArenaScreenState._int(widget.battle['payout'])}칩',
                style: const TextStyle(
                  color: _gold,
                  fontSize: 10.5,
                  fontWeight: FontWeight.w800,
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  /// [🎬 광고 보고 보상 2배 받기] — 이미 받았으면 완료 표시.
  Widget _doubleBlock() {
    final bonus = _ArenaScreenState._int(widget.battle['double_bonus_chips']);
    if (_doubled) {
      return Container(
        width: double.infinity,
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
        decoration: BoxDecoration(
          color: _mint.withValues(alpha: 0.1),
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: _mint.withValues(alpha: 0.35)),
        ),
        child: Text(
          _doubleMessage ?? '✅ 보상 2배 지급 완료',
          style: const TextStyle(
            color: _mint,
            fontSize: 11.5,
            fontWeight: FontWeight.w800,
            height: 1.4,
          ),
        ),
      );
    }
    return Column(
      children: [
        SizedBox(
          width: double.infinity,
          height: 42,
          child: ElevatedButton.icon(
            onPressed: _doubleBusy ? null : _claimDouble,
            style: ElevatedButton.styleFrom(
              backgroundColor: _gold.withValues(alpha: 0.2),
              foregroundColor: _gold,
              elevation: 0,
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(12),
              ),
            ),
            icon: _doubleBusy
                ? const SizedBox(
                    width: 14,
                    height: 14,
                    child: CircularProgressIndicator(
                      strokeWidth: 2,
                      color: _gold,
                    ),
                  )
                : const Icon(Icons.movie_creation_rounded, size: 17),
            label: Text(
              _doubleBusy ? '광고 확인 중…' : '🎬 광고 보고 보상 2배 받기',
              style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w900),
            ),
          ),
        ),
        const SizedBox(height: 4),
        Text(
          '이 승리의 보상 $bonus칩을 한 번 더 받아 총 ${bonus * 2}칩이 됩니다. (전투당 1회)',
          textAlign: TextAlign.center,
          style: const TextStyle(
            color: AppColors.ink3,
            fontSize: 9.5,
            height: 1.4,
          ),
        ),
      ],
    );
  }
}

/// 랭킹·PvP 상대 목록에서 한 사람을 눌렀을 때 보여 주는 '착용 장비 구경' 팝업.
///
/// 서버(`GET /api/chat/community/arena/inspect/{nickname}`)가 닉네임·전투력·
/// 레이팅·착용 장비(이름·등급·강화 수치)만 보내므로 이 팝업에는 개인정보가 없습니다.
class ArenaInspectDialog extends StatelessWidget {
  const ArenaInspectDialog({super.key, required this.profile});

  final Map<String, dynamic> profile;

  static const _gold = AppColors.amber;

  static int _int(dynamic value, [int fallback = 0]) =>
      _ArenaScreenState._int(value, fallback);
  static String _str(dynamic value) => _ArenaScreenState._str(value);

  @override
  Widget build(BuildContext context) {
    final aura = profile['aura'] is Map
        ? Map<String, dynamic>.from(profile['aura'] as Map)
        : null;
    final auraColor = arenaRarityColor(aura?['id']?.toString());
    final equipped = profile['equipped'] is List
        ? (profile['equipped'] as List)
              .whereType<Map>()
              .map((entry) => Map<String, dynamic>.from(entry))
              .toList()
        : <Map<String, dynamic>>[];
    final slots = <String, String>{
      'weapon': '무기',
      'armor': '방어구',
      'accessory': '장신구',
    };
    if (profile['slots'] is Map) {
      for (final entry in (profile['slots'] as Map).entries) {
        slots['${entry.key}'] = '${entry.value}';
      }
    }
    final bySlot = <String, Map<String, dynamic>>{
      for (final entry in equipped) _str(entry['slot']): entry,
    };
    final isMe = profile['is_me'] == true;
    return Dialog(
      backgroundColor: Colors.transparent,
      child: Container(
        padding: const EdgeInsets.fromLTRB(18, 18, 18, 14),
        decoration: BoxDecoration(
          color: AppColors.surface,
          borderRadius: BorderRadius.circular(22),
          border: Border.all(
            color: (aura != null ? auraColor : AppColors.border).withValues(
              alpha: 0.6,
            ),
          ),
          boxShadow: aura != null
              ? [
                  BoxShadow(
                    color: auraColor.withValues(alpha: 0.28),
                    blurRadius: 26,
                    spreadRadius: 1,
                  ),
                ]
              : null,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        '${_str(profile['nickname'])}${isMe ? ' (나)' : ''}',
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          color: AppColors.ink,
                          fontSize: 17,
                          fontWeight: FontWeight.w900,
                        ),
                      ),
                      Text(
                        '${_int(profile['rating'])} 레이팅 · '
                        '${_int(profile['wins'])}승 ${_int(profile['losses'])}패',
                        style: const TextStyle(
                          color: AppColors.ink3,
                          fontSize: 10.5,
                        ),
                      ),
                    ],
                  ),
                ),
                Column(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    Text(
                      '⚡ ${_int(profile['combat_power'])}',
                      style: const TextStyle(
                        color: _gold,
                        fontSize: 18,
                        fontWeight: FontWeight.w900,
                      ),
                    ),
                    const Text(
                      '전투력',
                      style: TextStyle(color: AppColors.ink3, fontSize: 9),
                    ),
                  ],
                ),
              ],
            ),
            if (aura != null) ...[
              const SizedBox(height: 8),
              Row(
                children: [
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 8,
                      vertical: 4,
                    ),
                    decoration: BoxDecoration(
                      color: auraColor.withValues(alpha: 0.16),
                      borderRadius: BorderRadius.circular(9),
                      border: Border.all(
                        color: auraColor.withValues(alpha: 0.55),
                      ),
                    ),
                    child: Text(
                      '${_str(aura['emoji'])} ${_str(aura['label'])} 오라 · ${_str(aura['item_name'])}',
                      style: TextStyle(
                        color: auraColor,
                        fontSize: 10,
                        fontWeight: FontWeight.w900,
                      ),
                    ),
                  ),
                ],
              ),
            ],
            const SizedBox(height: 12),
            for (final entry in slots.entries) ...[
              _slotRow(entry.key, entry.value, bySlot[entry.key]),
              const SizedBox(height: 6),
            ],
            const SizedBox(height: 4),
            SizedBox(
              width: double.infinity,
              child: TextButton(
                onPressed: () => Navigator.pop(context),
                style: TextButton.styleFrom(
                  backgroundColor: AppColors.ink.withValues(alpha: 0.06),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(12),
                  ),
                ),
                child: const Text(
                  '닫기',
                  style: TextStyle(
                    color: AppColors.ink2,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _slotRow(String slot, String label, Map<String, dynamic>? item) {
    if (item == null) {
      return Container(
        width: double.infinity,
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 9),
        decoration: BoxDecoration(
          color: AppColors.ink.withValues(alpha: 0.03),
          borderRadius: BorderRadius.circular(10),
        ),
        child: Row(
          children: [
            Text(
              label,
              style: const TextStyle(color: AppColors.ink3, fontSize: 11),
            ),
            const Spacer(),
            const Text(
              '착용 없음',
              style: TextStyle(color: AppColors.border, fontSize: 10.5),
            ),
          ],
        ),
      );
    }
    final rarity = _str(item['rarity']);
    final color = arenaRarityColor(rarity);
    final level = _int(item['enhance_level']);
    final stats = item['stats'] is Map
        ? Map<String, dynamic>.from(item['stats'] as Map)
        : <String, dynamic>{};
    final statsLine = stats.entries
        .map(
          (entry) =>
              '${_ArenaScreenState._statLabels[entry.key] ?? entry.key} +${_int(entry.value)}',
        )
        .join(' · ');
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 9),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.10),
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: color.withValues(alpha: 0.4)),
      ),
      child: Row(
        children: [
          ArenaItemIcon(
            itemId: _str(item['item_id']),
            size: 32,
            tier: _int(item['tier'], 1),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Flexible(
                      child: Text(
                        '${_str(item['name'])}${level > 0 ? ' +$level' : ''}',
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          color: color,
                          fontSize: 11.5,
                          fontWeight: FontWeight.w900,
                        ),
                      ),
                    ),
                    const SizedBox(width: 5),
                    Text(
                      '${_str(item['emoji'])} ${_str(item['label'])}',
                      style: TextStyle(
                        color: color.withValues(alpha: 0.85),
                        fontSize: 8.5,
                      ),
                    ),
                  ],
                ),
                Text(
                  '$label · $statsLine',
                  style: const TextStyle(color: AppColors.ink3, fontSize: 9.5),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
