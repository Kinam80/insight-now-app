import 'dart:async';
import 'dart:convert';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;

import '../constants/api_constants.dart';
import '../services/session.dart';
import '../widgets/arena_art.dart';
import '../widgets/bet_controls.dart';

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
  });

  final int initialChips;
  final ValueChanged<int>? onBalanceChanged;

  @override
  State<ArenaScreen> createState() => _ArenaScreenState();
}

class _ArenaScreenState extends State<ArenaScreen>
    with SingleTickerProviderStateMixin {
  static const _background = Color(0xFF05101C);
  static const _surface = Color(0xFF0D1F30);
  static const _card = Color(0xFF102B3A);
  static const _gold = Color(0xFFF6C85F);
  static const _mint = Color(0xFF4FD1C5);
  static const _rose = Color(0xFFFB7185);
  static const _violet = Color(0xFFC084FC);
  static const _blue = Color(0xFF60A5FA);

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

  late final TabController _tabController;
  final math.Random _random = math.Random();

  late int _chips;
  bool _loading = true;
  String? _notice;
  String? _error;

  Map<String, dynamic>? _character;
  List<dynamic> _equipment = const [];
  List<dynamic> _bots = const [];
  List<dynamic> _opponents = const [];
  List<dynamic> _standings = const [];
  List<dynamic> _battles = const [];

  int _wager = 10;
  bool _busy = false;
  bool _skipAnimation = false;

  @override
  void initState() {
    super.initState();
    _chips = widget.initialChips;
    _tabController = TabController(length: 4, vsync: this);
    _loadAll();
  }

  @override
  void dispose() {
    _tabController.dispose();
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
        ? await http
            .get(uri, headers: Session.headers())
            .timeout(const Duration(seconds: 20))
        : await http
            .post(
              uri,
              headers: Session.headers(json: true),
              body: jsonEncode(body ?? const {}),
            )
            .timeout(const Duration(seconds: 20));
    final decoded = jsonDecode(utf8.decode(response.bodyBytes));
    if (response.statusCode >= 300) {
      throw Exception(_errorText(decoded, '아레나 요청을 처리하지 못했습니다.'));
    }
    return decoded is Map ? Map<String, dynamic>.from(decoded) : <String, dynamic>{};
  }

  String _errorText(dynamic body, String fallback) {
    final detail = body is Map ? body['detail'] : null;
    if (detail is List) {
      return detail
          .map((item) => item is Map ? item['msg'] ?? item.toString() : item.toString())
          .join(' ');
    }
    if (detail is Map) return detail['msg']?.toString() ?? fallback;
    return detail?.toString() ?? fallback;
  }

  String _cleanError(Object error) {
    final text = error.toString().replaceFirst('Exception: ', '');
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
      _character = character is Map ? Map<String, dynamic>.from(character) : null;
      _equipment = body['equipment'] is List ? body['equipment'] as List : const [];
      _chips = _int(body['chips'], _chips);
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
    });
  }

  Future<void> _loadOpponents() async {
    final body = await _request('GET', '/api/chat/community/arena/opponents');
    if (!mounted) return;
    setState(() {
      _opponents = body['opponents'] is List ? body['opponents'] as List : const [];
    });
  }

  Future<void> _loadLeaderboard() async {
    final body = await _request('GET', '/api/chat/community/arena/leaderboard');
    if (!mounted) return;
    setState(() {
      _standings = body['standings'] is List ? body['standings'] as List : const [];
    });
  }

  Future<void> _loadBattles() async {
    final body = await _request('GET', '/api/chat/community/arena/battles?limit=10');
    if (!mounted) return;
    setState(() {
      _battles = body['battles'] is List ? body['battles'] as List : const [];
    });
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
      if (success != null && mounted) setState(() => _notice = success);
    } catch (error) {
      if (mounted) {
        setState(() => _notice = _cleanError(error));
        HapticFeedback.vibrate();
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _buy(Map<String, dynamic> item) async {
    final price = _int(item['price_chips']);
    if (_chips < price) {
      setState(() => _notice = '칩이 부족합니다. 현재 $_chips칩 · 필요 $price칩');
      HapticFeedback.vibrate();
      return;
    }
    final confirmed = await _confirm(
      title: '${item['name']} 구매',
      message: '$price칩을 사용합니다. 현재 $_chips칩 → ${_chips - price}칩',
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
      HapticFeedback.mediumImpact();
      await _refreshArena();
      if (mounted) {
        setState(() => _notice = '${item['name']}을(를) 구매했습니다.');
      }
    });
  }

  Future<void> _equip(Map<String, dynamic> item) async {
    final equipped = item['equipped'] == true;
    await _run(() async {
      await _request(
        'POST',
        '/api/chat/community/arena/equipment/equip',
        body: {'item_id': item['id'], 'equipped': !equipped},
      );
      HapticFeedback.selectionClick();
      await _refreshArena();
      if (mounted) {
        setState(() => _notice = '${item['name']}을(를) ${equipped ? '해제' : '장착'}했습니다.');
      }
    });
  }

  Future<void> _enhance(Map<String, dynamic> item) async {
    final cost = _int(item['enhance_cost']);
    final rate = _double(item['enhance_rate']);
    if (cost <= 0) return;
    if (_chips < cost) {
      setState(() => _notice = '강화 비용이 부족합니다. 필요 $cost칩 · 현재 $_chips칩');
      HapticFeedback.vibrate();
      return;
    }
    final confirmed = await _confirm(
      title: '${item['name']} +${_int(item['enhance_level']) + 1} 도전',
      message: '$cost칩을 사용합니다. 성공 확률 ${(rate * 100).toStringAsFixed(0)}% · '
          '실패해도 레벨은 유지됩니다.',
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
      final success = body['success'] == true;
      if (success) {
        HapticFeedback.mediumImpact();
      } else {
        HapticFeedback.heavyImpact();
      }
      await _refreshArena();
      if (mounted) {
        await _showEnhanceResult(
          itemName: (body['item_name'] ?? item['name']).toString(),
          success: success,
          fromLevel: _int(body['from_level']),
          toLevel: _int(body['to_level']),
          rate: _double(body['success_rate']),
          spent: _int(body['spent_chips']),
          duplicate: body['duplicate'] == true,
        );
      }
    });
  }

  Future<void> _refreshArena() async {
    await Future.wait([
      _loadCharacter(),
      _loadShop(),
      _loadBots(),
      _loadOpponents(),
      _loadLeaderboard(),
      _loadBattles(),
    ]);
  }

  Future<void> _battleAi(Map<String, dynamic> bot) async {
    final confirmed = await _confirm(
      title: '${bot['name']}와 대전',
      message: '$_wager칩을 겁니다. 예상 승률 '
          '${(_double(bot['win_chance']) * 100).toStringAsFixed(0)}% · '
          '승리 시 ${_double(bot['win_payout_multiplier']).toStringAsFixed(2)}배',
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
    final confirmed = await _confirm(
      title: '${opponent['name']}님과 대전',
      message: '$_wager칩을 겁니다. 예상 승률 '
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
      await _afterBattle(body);
    });
  }

  Future<void> _afterBattle(Map<String, dynamic> body) async {
    _chips = _int(body['chips'], _chips);
    widget.onBalanceChanged?.call(_chips);
    if (!mounted) return;
    final playerLook = _playerLook;
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (_) => BattleSheet(
        battle: body,
        skip: _skipAnimation,
        playerLook: playerLook,
      ),
    );
    await _refreshArena();
  }

  Future<bool?> _confirm({
    required String title,
    required String message,
    required String action,
  }) {
    return showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        backgroundColor: const Color(0xFF10233B),
        title: Text(title, style: const TextStyle(color: Colors.white, fontSize: 16)),
        content: Text(
          message,
          style: const TextStyle(color: Colors.white70, fontSize: 13, height: 1.5),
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
    required int fromLevel,
    required int toLevel,
    required double rate,
    required int spent,
    required bool duplicate,
  }) {
    final color = success ? _mint : _rose;
    return showDialog<void>(
      context: context,
      builder: (dialogContext) => Dialog(
        backgroundColor: Colors.transparent,
        child: TweenAnimationBuilder<double>(
          tween: Tween(begin: 0.85, end: 1),
          duration: const Duration(milliseconds: 260),
          curve: Curves.easeOutBack,
          builder: (context, scale, child) => Transform.scale(scale: scale, child: child),
          child: Container(
            padding: const EdgeInsets.fromLTRB(22, 24, 22, 18),
            decoration: BoxDecoration(
              color: const Color(0xFF10233B),
              borderRadius: BorderRadius.circular(22),
              border: Border.all(color: color.withValues(alpha: 0.5)),
            ),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(
                  success ? Icons.auto_awesome_rounded : Icons.broken_image_rounded,
                  color: color,
                  size: 54,
                ),
                const SizedBox(height: 12),
                Text(
                  duplicate
                      ? '이미 처리된 요청입니다'
                      : success
                      ? '강화 성공!'
                      : '강화 실패',
                  style: TextStyle(
                    color: color,
                    fontSize: 20,
                    fontWeight: FontWeight.w900,
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  '$itemName  +$fromLevel → +$toLevel',
                  style: const TextStyle(
                    color: Colors.white,
                    fontSize: 15,
                    fontWeight: FontWeight.w800,
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  '성공 확률 ${(rate * 100).toStringAsFixed(0)}% · $spent칩 사용',
                  style: const TextStyle(color: Colors.white54, fontSize: 11),
                ),
                const SizedBox(height: 4),
                const Text(
                  '실패해도 강화 레벨은 내려가지 않습니다.',
                  style: TextStyle(color: Colors.white38, fontSize: 10),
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
                      '확인',
                      style: TextStyle(color: color, fontWeight: FontWeight.w800),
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
        backgroundColor: const Color(0xFF10233B),
        title: const Text('캐릭터 이름', style: TextStyle(color: Colors.white, fontSize: 16)),
        content: TextField(
          controller: controller,
          maxLength: 12,
          autofocus: true,
          style: const TextStyle(color: Colors.white),
          decoration: const InputDecoration(
            hintText: '2~12자',
            hintStyle: TextStyle(color: Colors.white38),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext),
            child: const Text('취소'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, controller.text.trim()),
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
              unselectedLabelColor: Colors.white54,
              labelStyle: const TextStyle(fontWeight: FontWeight.w900, fontSize: 13),
              tabs: const [
                Tab(text: '캐릭터'),
                Tab(text: '장비 · 강화'),
                Tab(text: '대전'),
                Tab(text: '랭킹'),
              ],
            ),
            Expanded(
              child: _loading
                  ? const Center(child: CircularProgressIndicator(color: _gold))
                  : _error != null
                  ? _errorView()
                  : TabBarView(
                      controller: _tabController,
                      children: [
                        _characterTab(),
                        _equipmentTab(),
                        _battleTab(),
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
            icon: const Icon(Icons.arrow_back_rounded, color: Colors.white70),
          ),
          const Text('⚔️', style: TextStyle(fontSize: 18)),
          const SizedBox(width: 6),
          const Expanded(
            child: Text(
              '캐릭터 아레나',
              style: TextStyle(
                color: Colors.white,
                fontSize: 18,
                fontWeight: FontWeight.w900,
              ),
            ),
          ),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            decoration: BoxDecoration(
              color: Colors.black.withValues(alpha: 0.28),
              borderRadius: BorderRadius.circular(14),
              border: Border.all(color: _gold.withValues(alpha: 0.4)),
            ),
            child: Row(
              children: [
                const Icon(Icons.paid_rounded, color: _gold, size: 16),
                const SizedBox(width: 6),
                Text(
                  '$_chips 칩',
                  style: const TextStyle(color: _gold, fontWeight: FontWeight.w900),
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
            const Icon(Icons.cloud_off_rounded, color: Colors.white38, size: 42),
            const SizedBox(height: 12),
            Text(
              _error ?? '',
              textAlign: TextAlign.center,
              style: const TextStyle(color: Colors.white70, fontSize: 13, height: 1.5),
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
        style: const TextStyle(color: Colors.white70, fontSize: 11, height: 1.4),
      ),
    );
  }

  // --- 캐릭터 탭 ---

  Widget _characterTab() {
    final character = _character;
    if (character == null) {
      return const Center(
        child: Text('캐릭터 정보를 불러오지 못했습니다.', style: TextStyle(color: Colors.white54)),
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
        if (equipment.isEmpty)
          _emptyCard('아직 장비가 없습니다. [장비 · 강화] 탭에서 게임 칩으로 구매하세요.')
        else
          ...equipment.map((entry) => _equippedRow(Map<String, dynamic>.from(entry as Map))),
        const SizedBox(height: 14),
        _sectionTitle('최근 전적', '${_battles.length}건'),
        const SizedBox(height: 8),
        if (_battles.isEmpty)
          _emptyCard('아직 대전 기록이 없습니다. [대전] 탭에서 첫 승리를 노려 보세요.')
        else
          ..._battles.map((row) => _battleRow(Map<String, dynamic>.from(row as Map))),
        const SizedBox(height: 14),
        const Text(
          '모든 성장과 대전은 게임 칩으로만 이루어집니다. 칩은 현금·리워드 포인트·'
          '기프티콘으로 바꿀 수 없으며, 장비와 강화 레벨은 이 계정에만 남습니다.',
          textAlign: TextAlign.center,
          style: TextStyle(color: Colors.white38, fontSize: 10, height: 1.5),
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
          colors: [_card, Color(0xFF071A26)],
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
                child: Text(_tierEmoji(rating), style: const TextStyle(fontSize: 28)),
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
                              color: Colors.white,
                              fontSize: 18,
                              fontWeight: FontWeight.w900,
                            ),
                          ),
                        ),
                        IconButton(
                          onPressed: _busy ? null : _rename,
                          icon: const Icon(Icons.edit_rounded, size: 15, color: Colors.white38),
                          padding: EdgeInsets.zero,
                          constraints: const BoxConstraints(minWidth: 30, minHeight: 30),
                        ),
                      ],
                    ),
                    Text(
                      '${_tierName(rating)} · 레이팅 $rating',
                      style: const TextStyle(color: _gold, fontSize: 12, fontWeight: FontWeight.w700),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      '닉네임 ${_str(character['nickname'])}',
                      style: const TextStyle(color: Colors.white38, fontSize: 10),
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
              _recordChip('승률', '${_double(character['win_rate']).toStringAsFixed(1)}%'),
            ],
          ),
        ],
      ),
    );
  }

  Widget _recordChip(String label, String value, {Color color = Colors.white}) {
    return Expanded(
      child: Column(
        children: [
          Text(
            value,
            style: TextStyle(color: color, fontSize: 14, fontWeight: FontWeight.w900),
          ),
          const SizedBox(height: 2),
          Text(label, style: const TextStyle(color: Colors.white38, fontSize: 9)),
        ],
      ),
    );
  }

  Widget _statTile({required String key, required String value, required int bonus}) {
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
                  style: const TextStyle(color: Colors.white54, fontSize: 10),
                ),
                Row(
                  children: [
                    Text(
                      value,
                      style: const TextStyle(
                        color: Colors.white,
                        fontSize: 17,
                        fontWeight: FontWeight.w900,
                      ),
                    ),
                    if (bonus > 0) ...[
                      const SizedBox(width: 4),
                      Text(
                        '+$bonus',
                        style: TextStyle(color: color, fontSize: 10, fontWeight: FontWeight.w800),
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

  Widget _equippedRow(Map<String, dynamic> entry) {
    final level = _int(entry['enhance_level']);
    final slot = _str(entry['slot']);
    return Container(
      margin: const EdgeInsets.only(bottom: 6),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: 0.04),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        children: [
          ArenaItemIcon(
            itemId: _str(entry['item_id'] ?? entry['id']),
            size: 34,
            tier: _int(entry['tier'], arenaItemById(_str(entry['item_id'] ?? entry['id']))?.tier ?? 1),
            glow: level > 0,
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              '${_slotLabels[slot] ?? ''} · ${_str(entry['name'])} · '
              '${_bonusText(entry['bonus'] ?? entry['total_stats'])}',
              style: const TextStyle(color: Colors.white70, fontSize: 11),
            ),
          ),
          if (level > 0)
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
              decoration: BoxDecoration(
                color: _gold.withValues(alpha: 0.16),
                borderRadius: BorderRadius.circular(8),
              ),
              child: Text(
                '+$level',
                style: const TextStyle(
                  color: _gold,
                  fontSize: 10,
                  fontWeight: FontWeight.w900,
                ),
              ),
            ),
        ],
      ),
    );
  }

  String _bonusText(dynamic raw) {
    if (raw is! Map) return '';
    final parts = <String>[];
    raw.forEach((key, value) {
      final suffix = key == 'crit' ? '%' : '';
      parts.add('${_statLabels['$key'] ?? key} +$value$suffix');
    });
    return parts.join(' · ');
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
    return Container(
      margin: const EdgeInsets.only(bottom: 6),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: 0.035),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        children: [
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
            decoration: BoxDecoration(
              color: color.withValues(alpha: 0.16),
              borderRadius: BorderRadius.circular(7),
            ),
            child: Text(
              result == 'win' ? '승' : result == 'lose' ? '패' : '무',
              style: TextStyle(color: color, fontSize: 10, fontWeight: FontWeight.w900),
            ),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              '$label · ${_str(row['opponent_name'])}',
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(color: Colors.white70, fontSize: 11),
            ),
          ),
          Text(
            '${_int(row['payout']) - _int(row['wager']) >= 0 ? '+' : ''}'
            '${_int(row['payout']) - _int(row['wager'])}칩',
            style: TextStyle(color: color, fontSize: 10, fontWeight: FontWeight.w700),
          ),
          const SizedBox(width: 8),
          Text(
            '${_int(row['rating_after'])}',
            style: const TextStyle(color: Colors.white38, fontSize: 10),
          ),
        ],
      ),
    );
  }

  // --- 장비 탭 ---

  Widget _equipmentTab() {
    final slots = <String, List<dynamic>>{for (final slot in _slotLabels.keys) slot: []};
    for (final raw in _equipment) {
      if (raw is! Map) continue;
      final slot = _str(raw['slot']);
      slots.putIfAbsent(slot, () => []).add(raw);
    }
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 24),
      children: [
        _chipBanner(),
        const SizedBox(height: 12),
        for (final slot in slots.keys) ...[
          Row(
            children: [
              Text(
                _slotLabels[slot] ?? slot,
                style: const TextStyle(
                  color: Colors.white,
                  fontSize: 14,
                  fontWeight: FontWeight.w900,
                ),
              ),
              const SizedBox(width: 6),
              Text(
                '${_equipCount(slot, slots[slot] ?? const [])}/1 장착',
                style: const TextStyle(color: Colors.white38, fontSize: 10),
              ),
            ],
          ),
          const SizedBox(height: 8),
          ...(slots[slot] ?? const []).map((raw) => _itemCard(Map<String, dynamic>.from(raw as Map))),
          const SizedBox(height: 12),
        ],
        const SizedBox(height: 4),
        const Text(
          '장비 구매·장착·강화는 게임 칩만 사용합니다. 강화는 +10까지 가능하고, '
          '실패해도 레벨이 내려가지 않습니다. 장착한 장비는 바로 다음 대전부터 반영됩니다.',
          textAlign: TextAlign.center,
          style: TextStyle(color: Colors.white38, fontSize: 10, height: 1.5),
        ),
      ],
    );
  }

  int _equipCount(String slot, List<dynamic> items) {
    return items.where((item) => item is Map && item['equipped'] == true).length;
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
            style: TextStyle(color: Colors.white70, fontSize: 12, fontWeight: FontWeight.w700),
          ),
          const Spacer(),
          Text(
            '$_chips칩',
            style: const TextStyle(color: _gold, fontSize: 16, fontWeight: FontWeight.w900),
          ),
        ],
      ),
    );
  }

  Widget _itemCard(Map<String, dynamic> item) {
    final owned = item['owned'] == true;
    final equipped = item['equipped'] == true;
    final level = _int(item['enhance_level']);
    final price = _int(item['price_chips']);
    final cost = _int(item['enhance_cost']);
    final rate = _double(item['enhance_rate']);
    final tier = _int(item['tier']);
    final color = tier >= 3
        ? _violet
        : tier == 2
        ? _blue
        : _mint;
    return Container(
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.fromLTRB(12, 12, 12, 10),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.07),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(
          color: equipped ? color.withValues(alpha: 0.6) : color.withValues(alpha: 0.22),
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              ArenaItemIcon(
                itemId: _str(item['id']),
                size: 46,
                tier: tier,
                glow: equipped || level > 0,
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Flexible(
                          child: Text(
                            _str(item['name']),
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                              color: Colors.white,
                              fontSize: 13.5,
                              fontWeight: FontWeight.w900,
                            ),
                          ),
                        ),
                        if (level > 0) ...[
                          const SizedBox(width: 5),
                          Text(
                            '+$level',
                            style: TextStyle(
                              color: _gold,
                              fontSize: 12,
                              fontWeight: FontWeight.w900,
                            ),
                          ),
                        ],
                      ],
                    ),
                    const SizedBox(height: 2),
                    Text(
                      _bonusText(item['total_stats']),
                      style: const TextStyle(color: Colors.white54, fontSize: 10.5),
                    ),
                  ],
                ),
              ),
              Text(
                '★' * tier,
                style: TextStyle(color: color, fontSize: 11, letterSpacing: 1),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              if (!owned)
                Expanded(
                  child: _miniButton(
                    label: '$price칩 구매',
                    color: _chips >= price ? _gold : Colors.white24,
                    onTap: _busy ? null : () => _buy(item),
                  ),
                )
              else ...[
                Expanded(
                  child: _miniButton(
                    label: equipped ? '장착 해제' : '장착',
                    color: equipped ? Colors.white54 : _mint,
                    onTap: _busy ? null : () => _equip(item),
                  ),
                ),
                const SizedBox(width: 6),
                Expanded(
                  flex: 2,
                  child: _miniButton(
                    label: level >= 10
                        ? '+10 최대'
                        : '+${level + 1} 강화 · $cost칩 · '
                            '${(rate * 100).toStringAsFixed(0)}%',
                    color: level >= 10 ? Colors.white24 : _violet,
                    onTap: _busy || level >= 10 ? null : () => _enhance(item),
                  ),
                ),
              ],
            ],
          ),
        ],
      ),
    );
  }

  Widget _miniButton({
    required String label,
    required Color color,
    required VoidCallback? onTap,
  }) {
    return SizedBox(
      height: 34,
      child: OutlinedButton(
        onPressed: onTap,
        style: OutlinedButton.styleFrom(
          foregroundColor: color,
          side: BorderSide(color: color.withValues(alpha: 0.5)),
          padding: const EdgeInsets.symmetric(horizontal: 6),
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
        ),
        child: Text(
          label,
          style: const TextStyle(fontSize: 10.5, fontWeight: FontWeight.w800),
        ),
      ),
    );
  }

  // --- 대전 탭 ---

  Widget _battleTab() {
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 24),
      children: [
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
          ..._bots.map((raw) => _botCard(Map<String, dynamic>.from(raw as Map))),
        const SizedBox(height: 16),
        Row(
          children: [
            Expanded(child: _sectionTitle('유저 PvP', '비슷한 레이팅')),
            IconButton(
              onPressed: _busy ? null : () => _run(_loadOpponents),
              icon: const Icon(Icons.refresh_rounded, size: 18, color: Colors.white38),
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
          ..._opponents.map((raw) => _opponentCard(Map<String, dynamic>.from(raw as Map))),
        const SizedBox(height: 12),
        const Text(
          '대전은 상대의 저장된 장착 상태와 비동기로 진행되며, 상대가 접속하지 않아도 '
          '결과와 레이팅이 기록됩니다. 승리 보상은 상대가 강할수록 커지고 '
          '기대 환수율은 94%를 넘지 않습니다.',
          textAlign: TextAlign.center,
          style: TextStyle(color: Colors.white38, fontSize: 10, height: 1.5),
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
              ArenaFighterThumb(
                look: _lookFor(bot),
                size: 40,
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      _str(bot['name']),
                      style: const TextStyle(
                        color: Colors.white,
                        fontSize: 13.5,
                        fontWeight: FontWeight.w900,
                      ),
                    ),
                    Text(
                      '공격 ${_int(stats['attack'])} · 방어 ${_int(stats['defense'])} · '
                      '체력 ${_int(stats['hp'])} · 치명 ${_int(stats['crit'])}%',
                      style: const TextStyle(color: Colors.white54, fontSize: 10),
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
                  style: const TextStyle(color: Colors.white38, fontSize: 10),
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
                    style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w900),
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
        color: Colors.white.withValues(alpha: 0.04),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: Colors.white12),
      ),
      child: Row(
        children: [
          Container(
            width: 40,
            height: 40,
            alignment: Alignment.center,
            child: ArenaFighterThumb(
              look: _lookFor(opponent),
              size: 38,
            ),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '${_str(opponent['name'])}  ${_int(opponent['rating'])}',
                  style: const TextStyle(
                    color: Colors.white,
                    fontSize: 12.5,
                    fontWeight: FontWeight.w800,
                  ),
                ),
                Text(
                  '승률 ${(_double(opponent['win_rate'])).toStringAsFixed(0)}% · '
                  '내 예상 ${(chance * 100).toStringAsFixed(0)}% · '
                  '오늘 $used/$limit',
                  style: const TextStyle(color: Colors.white38, fontSize: 10),
                ),
              ],
            ),
          ),
          SizedBox(
            height: 32,
            child: ElevatedButton(
              onPressed: _busy || exhausted ? null : () => _battlePvp(opponent),
              style: ElevatedButton.styleFrom(
                backgroundColor: (exhausted ? Colors.white24 : _violet)
                    .withValues(alpha: 0.22),
                foregroundColor: exhausted ? Colors.white38 : _violet,
                elevation: 0,
                padding: const EdgeInsets.symmetric(horizontal: 14),
                shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
              ),
              child: Text(
                exhausted ? '한도' : '도전',
                style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w900),
              ),
            ),
          ),
        ],
      ),
    );
  }

  // --- 랭킹 탭 ---

  Widget _rankTab() {
    final myKey = _str(_character?['account_key']);
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 24),
      children: [
        Row(
          children: [
            Expanded(
              child: _sectionTitle(
                '아레나 랭킹',
                '${_standings.length}명 · 레이팅 순',
              ),
            ),
            IconButton(
              onPressed: _busy ? null : () => _run(_loadLeaderboard),
              icon: const Icon(Icons.refresh_rounded, size: 18, color: Colors.white38),
            ),
          ],
        ),
        const SizedBox(height: 8),
        if (_standings.isEmpty)
          _emptyCard('아직 랭킹이 없습니다. 첫 대전으로 순위를 만들어 보세요.')
        else
          ..._standings.map((raw) {
            final row = Map<String, dynamic>.from(raw as Map);
            final rank = _int(row['rank']);
            final mine = _str(row['key']) == myKey;
            return Container(
              margin: const EdgeInsets.only(bottom: 6),
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 11),
              decoration: BoxDecoration(
                color: mine
                    ? _gold.withValues(alpha: 0.12)
                    : Colors.white.withValues(alpha: 0.035),
                borderRadius: BorderRadius.circular(12),
                border: Border.all(
                  color: mine ? _gold.withValues(alpha: 0.45) : Colors.transparent,
                ),
              ),
              child: Row(
                children: [
                  SizedBox(
                    width: 34,
                    child: Text(
                      rank <= 3 ? ['🥇', '🥈', '🥉'][rank - 1] : '$rank',
                      style: const TextStyle(
                        color: Colors.white70,
                        fontSize: 13,
                        fontWeight: FontWeight.w900,
                      ),
                    ),
                  ),
                  Expanded(
                    child: Text(
                      '${_str(row['name'])}${mine ? ' (나)' : ''}',
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        color: Colors.white,
                        fontSize: 12.5,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                  Text(
                    '${_int(row['wins'])}승 ${_int(row['losses'])}패',
                    style: const TextStyle(color: Colors.white38, fontSize: 10),
                  ),
                  const SizedBox(width: 10),
                  Text(
                    '${_int(row['rating'])}',
                    style: const TextStyle(
                      color: _gold,
                      fontSize: 13,
                      fontWeight: FontWeight.w900,
                    ),
                  ),
                ],
              ),
            );
          }),
        const SizedBox(height: 12),
        const Text(
          '레이팅은 PvP 승·패에 따라 Elo 방식으로 변합니다. AI 대전은 레이팅을 '
          '조금씩만 움직입니다.',
          textAlign: TextAlign.center,
          style: TextStyle(color: Colors.white38, fontSize: 10, height: 1.5),
        ),
      ],
    );
  }

  // --- 공통 조각 ---

  Widget _sectionTitle(String title, String subtitle) {
    return Row(
      children: [
        Text(
          title,
          style: const TextStyle(
            color: Colors.white,
            fontSize: 13.5,
            fontWeight: FontWeight.w900,
          ),
        ),
        const SizedBox(width: 8),
        Text(subtitle, style: const TextStyle(color: Colors.white38, fontSize: 10)),
      ],
    );
  }

  Widget _emptyCard(String message) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: 0.03),
        borderRadius: BorderRadius.circular(14),
      ),
      child: Text(
        message,
        textAlign: TextAlign.center,
        style: const TextStyle(color: Colors.white38, fontSize: 11, height: 1.5),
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
                color: Colors.white,
                fontSize: 13.5,
                fontWeight: FontWeight.w900,
              ),
            ),
            const SizedBox(width: 8),
            Text(
              '$wager칩',
              style: const TextStyle(
                color: Color(0xFFF6C85F),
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
          accent: const Color(0xFFF6C85F),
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
  });

  final Map<String, dynamic> battle;
  final bool skip;
  final ArenaLook playerLook;

  @override
  State<BattleSheet> createState() => _BattleSheetState();
}

class _BattleSheetState extends State<BattleSheet> {
  static const _mint = Color(0xFF4FD1C5);
  static const _rose = Color(0xFFFB7185);
  static const _gold = Color(0xFFF6C85F);

  Timer? _timer;
  late int _visible;
  late bool _finished;
  late final List<dynamic> _log;
  late final int _playerMax;
  late final int _opponentMax;

  @override
  void initState() {
    super.initState();
    _log = widget.battle['log'] is List ? widget.battle['log'] as List : const [];
    _playerMax = math.max(1, _ArenaScreenState._int(widget.battle['player_max_hp'], 1));
    _opponentMax =
        math.max(1, _ArenaScreenState._int(widget.battle['opponent_max_hp'], 1));
    if (widget.skip) {
      _visible = _log.length;
      _finished = true;
      return;
    }
    _visible = 0;
    _finished = _log.isEmpty;
    _timer = Timer.periodic(const Duration(milliseconds: 430), (timer) {
      if (!mounted) return;
      if (_visible >= _log.length) {
        timer.cancel();
        setState(() => _finished = true);
        return;
      }
      setState(() => _visible += 1);
      HapticFeedback.selectionClick();
    });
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
    if (_log.isEmpty) return _ArenaScreenState._int(widget.battle['opponent_hp']);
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
    return ArenaLook.fromStats(stats, difficulty: map['difficulty']?.toString());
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
    final net = _ArenaScreenState._int(widget.battle['payout']) -
        _ArenaScreenState._int(widget.battle['wager']);
    return SafeArea(
      top: false,
      child: Container(
        padding: const EdgeInsets.fromLTRB(16, 14, 16, 16),
        decoration: const BoxDecoration(
          color: Color(0xFF0B1A28),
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
                  color: Colors.white24,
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
                  color: _finished ? color : Colors.white70,
                  fontSize: 20,
                  fontWeight: FontWeight.w900,
                ),
              ),
              const SizedBox(height: 2),
              Text(
                'vs $opponentName',
                style: const TextStyle(color: Colors.white38, fontSize: 11),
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
                  color: Colors.black.withValues(alpha: 0.25),
                  borderRadius: BorderRadius.circular(14),
                ),
                child: ListView.builder(
                  reverse: true,
                  padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                  itemCount: _visible.clamp(0, 6),
                  itemBuilder: (context, i) {
                    final index = _visible - 1 - i;
                    final entry = _log[index] is Map
                        ? Map<String, dynamic>.from(_log[index] as Map)
                        : <String, dynamic>{};
                    final mine = _ArenaScreenState._str(entry['actor']) == 'player';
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
                                color: entry['crit'] == true ? _gold : Colors.white70,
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
                    _resultStat('베팅', '${_ArenaScreenState._int(widget.battle['wager'])}칩'),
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
                      style: TextStyle(color: color, fontWeight: FontWeight.w900),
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

  Widget _resultStat(String label, String value, {Color color = Colors.white}) {
    return Column(
      children: [
        Text(
          value,
          style: TextStyle(color: color, fontSize: 13, fontWeight: FontWeight.w900),
        ),
        const SizedBox(height: 2),
        Text(label, style: const TextStyle(color: Colors.white38, fontSize: 9.5)),
      ],
    );
  }
}
