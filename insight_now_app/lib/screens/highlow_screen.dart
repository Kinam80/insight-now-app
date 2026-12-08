import 'dart:async';
import 'dart:convert';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../constants/api_constants.dart';
import '../services/api_http.dart';
import '../services/game_audio.dart';
import '../services/session.dart';
import '../theme/app_theme.dart';
import '../widgets/bet_controls.dart';

/// 하이로우 세븐 — 기준 카드와 다음 카드를 비교하는 칩 전용 테이블.
///
/// 서버(`/api/chat/community/game/highlow/*`)가 52장 덱을 들고 있고, 이 화면은
/// 카드를 그리고 선택을 보낼 뿐입니다. 배당은 기준 카드에 따라 서버가 계산해
/// 내려 주며(기준 7에서 하이/로우 1.90배), 같은 숫자는 베팅의 50%가 환급됩니다.
class HighLowScreen extends StatefulWidget {
  const HighLowScreen({
    super.key,
    required this.initialChips,
    this.onBalanceChanged,
    this.audio,
  });

  final int initialChips;
  final ValueChanged<int>? onBalanceChanged;

  /// 테스트에서 소리를 끄거나 가짜로 바꿀 때만 넘깁니다(앱에서는 null → 공용 인스턴스).
  final GameAudio? audio;

  @override
  State<HighLowScreen> createState() => _HighLowScreenState();
}

class _HighLowScreenState extends State<HighLowScreen>
    with SingleTickerProviderStateMixin {
  // 게임 테이블(펠트)은 어둡게 유지하고 화면 바탕·머리말만 라이트 톤입니다.
  static const _background = AppColors.bg;
  static const _felt = Color(0xFF102B3A);
  static const _feltDark = Color(0xFF071A26);
  static const _gold = Color(0xFFF6C85F);
  static const _mint = Color(0xFF4FD1C5);
  static const _rose = Color(0xFFFB7185);
  static const _violet = Color(0xFFC084FC);

  // 라이트 바탕(카드·버튼) 위의 글자·아이콘은 진한 톤을 씁니다.
  static const _mintInk = AppColors.teal;
  static const _roseInk = AppColors.rose;
  static const _violetInk = AppColors.violet;

  static const _bets = <int>[1, 5, 10, 20];
  // 서버 상한(app/services/arcade_engine.py HIGHLOW_MAX_WAGER=20)
  static const BetRules _betRules = BetRules(min: 1, max: kTechnicalMaxWager);

  late int _chips;
  int _wager = 5;
  bool _busy = false;
  _HighLowGame? _game;
  String? _notice;
  bool _skipAnimation = false;

  late final AnimationController _resultController;
  late final GameAudio _audio = widget.audio ?? GameAudio.instance;

  @override
  void initState() {
    super.initState();
    _chips = widget.initialChips;
    _wager = _chips >= 10 ? 10 : (_chips >= 5 ? 5 : 1);
    _resultController = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 620),
    );
    unawaited(_audio.init());
    unawaited(_audio.playBgm(GameBgm.arcade));
    _syncChips();
  }

  @override
  void dispose() {
    _resultController.dispose();
    super.dispose();
  }

  Future<void> _syncChips() async {
    try {
      final response = await ApiHttp.get(
        Uri.parse('${ApiConstants.baseUrl}/api/chat/community/chips'),
        headers: Session.headers(),
      ).timeout(const Duration(seconds: 15));
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      final chipsMap = body is Map ? body['chips'] : null;
      final balance = chipsMap is Map
          ? (chipsMap['balance'] as num?)?.toInt()
          : null;
      if (balance != null && mounted && _game == null) {
        setState(() => _chips = balance);
        widget.onBalanceChanged?.call(_chips);
      }
    } catch (_) {
      // 오프라인이면 전달받은 잔액으로 계속 진행합니다.
    }
  }

  Future<void> _post(String path, Map<String, dynamic> payload) async {
    final response = await ApiHttp.post(
      Uri.parse(
        '${ApiConstants.baseUrl}/api/chat/community/game/highlow/$path',
      ),
      headers: Session.headers(json: true),
      body: jsonEncode(payload),
    ).timeout(const Duration(seconds: 20));
    final body = jsonDecode(utf8.decode(response.bodyBytes));
    if (response.statusCode >= 300) {
      throw Exception(_errorText(body, '게임을 진행하지 못했습니다.'));
    }
    if (body is! Map || body['game'] is! Map) {
      throw Exception('게임 응답 형식이 올바르지 않습니다.');
    }
    final game = _HighLowGame.fromJson(
      Map<String, dynamic>.from(body['game'] as Map),
    );
    if (!mounted) return;
    final settledNow = game.state == 'settled' && _game?.state != 'settled';
    setState(() {
      _game = game;
      _notice = game.message;
      _chips = game.chips ?? _chips;
    });
    widget.onBalanceChanged?.call(_chips);
    if (settledNow) {
      _resultController.duration = _skipAnimation
          ? const Duration(milliseconds: 1)
          : const Duration(milliseconds: 620);
      _resultController.forward(from: 0);
      _playResultHaptic(game.result);
      unawaited(_audio.playSfx(GameSfx.cardFlip));
      unawaited(_audio.playSettle(game.net));
    } else {
      HapticFeedback.selectionClick();
      unawaited(_audio.playSfx(GameSfx.cardDeal));
    }
  }

  void _playResultHaptic(String? result) {
    switch (result) {
      case 'win':
        HapticFeedback.mediumImpact();
        break;
      case 'tie':
        HapticFeedback.selectionClick();
        break;
      case 'lose':
        HapticFeedback.heavyImpact();
        break;
      default:
        HapticFeedback.selectionClick();
    }
  }

  Future<void> _run(Future<void> Function() action) async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _notice = null;
    });
    try {
      await action();
    } catch (error) {
      if (mounted) {
        setState(() => _notice = _cleanError(error));
        HapticFeedback.vibrate();
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _startRound() {
    if (_wager > _chips) {
      setState(() => _notice = '칩이 부족합니다. 베팅을 낮추거나 무료 칩을 받아 보세요.');
      unawaited(_audio.playSfx(GameSfx.error));
      return Future<void>.value();
    }
    unawaited(_audio.playSfx(GameSfx.chipBet));
    return _run(() => _post('start', {'wager': _wager}));
  }

  Future<void> _pick(String choice) {
    final game = _game;
    if (game == null || !game.canGuess) return Future<void>.value();
    return _run(
      () => _post('guess', {'session': game.session, 'pick': choice}),
    );
  }

  Future<void> _claimDailyChips() async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      final response = await ApiHttp.post(
        Uri.parse('${ApiConstants.baseUrl}/api/chat/community/chips/daily'),
        headers: Session.headers(json: true),
        body: '{}',
      ).timeout(const Duration(seconds: 20));
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      if (response.statusCode >= 300) {
        throw Exception(_errorText(body, '무료 칩을 받지 못했습니다.'));
      }
      final claim = body is Map ? body['claim'] : null;
      final balance = claim is Map ? (claim['balance'] as num?)?.toInt() : null;
      if (!mounted) return;
      setState(() {
        _chips = balance ?? _chips + 200;
        _notice = '무료 칩 200개를 받았습니다.';
      });
      widget.onBalanceChanged?.call(_chips);
      if (_game == null || !_game!.canGuess) {
        await _startRound();
      }
    } catch (error) {
      if (mounted) setState(() => _notice = _cleanError(error));
    } finally {
      if (mounted) setState(() => _busy = false);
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

  Future<void> _handleBack() async {
    final game = _game;
    if (game != null && game.canGuess) {
      final leave = await showDialog<bool>(
        context: context,
        builder: (dialogContext) => AlertDialog(
          backgroundColor: AppColors.surface,
          title: const Text(
            '라운드를 나갈까요?',
            style: TextStyle(color: AppColors.ink),
          ),
          content: Text(
            '베팅한 ${game.wager}칩은 돌려받을 수 없습니다.',
            style: const TextStyle(color: AppColors.ink2),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialogContext, false),
              child: const Text('계속하기'),
            ),
            TextButton(
              onPressed: () => Navigator.pop(dialogContext, true),
              child: const Text(
                '나가기',
                style: TextStyle(color: AppColors.rose),
              ),
            ),
          ],
        ),
      );
      if (leave != true) return;
    }
    if (mounted) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    final game = _game;
    return Scaffold(
      backgroundColor: _background,
      body: SafeArea(
        child: Column(
          children: [
            _header(),
            Expanded(
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
                child: Column(
                  children: [
                    _table(game),
                    const SizedBox(height: 14),
                    if (_notice != null) _noticeBanner(game),
                    const SizedBox(height: 10),
                    SkipToggle(
                      value: _skipAnimation,
                      enabled: !_busy,
                      onChanged: (value) =>
                          setState(() => _skipAnimation = value),
                      label: '연출 스킵 · 카드 공개 연출 없이 바로 결과',
                    ),
                    const SizedBox(height: 12),
                    _controls(game),
                    const SizedBox(height: 14),
                    const Text(
                      '기준 카드에 따라 하이/로우 배당이 자동으로 바뀝니다(기준 7에서 1.90배). '
                      '같은 숫자는 베팅의 50%를 돌려받고, 럭키 7은 10배입니다. '
                      '게임 칩은 현금·리워드 포인트·기프티콘으로 바꿀 수 없습니다.',
                      textAlign: TextAlign.center,
                      style: TextStyle(
                        color: AppColors.ink3,
                        fontSize: 10,
                        height: 1.5,
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _header() {
    return Padding(
      padding: const EdgeInsets.fromLTRB(8, 6, 12, 6),
      child: Row(
        children: [
          IconButton(
            onPressed: _handleBack,
            icon: const Icon(Icons.arrow_back_rounded, color: AppColors.ink2),
          ),
          const Text('🃏', style: TextStyle(fontSize: 18)),
          const SizedBox(width: 6),
          const Expanded(
            child: Text(
              '하이로우 세븐',
              style: TextStyle(
                color: AppColors.ink,
                fontSize: 18,
                fontWeight: FontWeight.w900,
              ),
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
                const Icon(
                  Icons.paid_rounded,
                  color: AppColors.amber,
                  size: 16,
                ),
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

  Widget _table(_HighLowGame? game) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.fromLTRB(12, 16, 12, 16),
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [_felt, _feltDark],
        ),
        borderRadius: BorderRadius.circular(26),
        border: Border.all(color: _gold.withValues(alpha: 0.18)),
        boxShadow: [
          BoxShadow(
            color: Colors.black.withValues(alpha: 0.4),
            blurRadius: 22,
            offset: const Offset(0, 10),
          ),
        ],
      ),
      child: Column(
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              const Text(
                '기준 카드',
                style: TextStyle(color: Colors.white54, fontSize: 11),
              ),
              if (game != null) _streakBadge(game),
            ],
          ),
          const SizedBox(height: 8),
          _cardSlot(game?.baseCard, width: 108, height: 150),
          const SizedBox(height: 14),
          _paytableStrip(game),
          const SizedBox(height: 14),
          Row(
            children: [
              const Expanded(child: Divider(color: Colors.white12, height: 1)),
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 10),
                child: Text(
                  game == null || game.canGuess ? '다음 카드는?' : '결과',
                  style: const TextStyle(color: AppColors.ink3, fontSize: 10),
                ),
              ),
              const Expanded(child: Divider(color: Colors.white12, height: 1)),
            ],
          ),
          const SizedBox(height: 14),
          AnimatedSize(
            duration: const Duration(milliseconds: 260),
            child: _cardSlot(
              game?.nextCard,
              width: 108,
              height: 150,
              placeholderIcon: Icons.help_outline_rounded,
            ),
          ),
          if (game != null && game.nextCard != null) ...[
            const SizedBox(height: 10),
            _resultLine(game),
          ],
        ],
      ),
    );
  }

  Widget _streakBadge(_HighLowGame game) {
    final active = game.streak > 0;
    final bonus = (game.paytable['streak_bonus'] as num?)?.toDouble() ?? 0;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 5),
      decoration: BoxDecoration(
        color: (active ? _gold : Colors.white24).withValues(alpha: 0.14),
        borderRadius: BorderRadius.circular(9),
      ),
      child: Text(
        active
            ? '🔥 ${game.streak}연승 · +${bonus.toStringAsFixed(2)}x'
            : '연승 보너스 대기',
        style: TextStyle(
          color: active ? _gold : Colors.white38,
          fontSize: 10,
          fontWeight: FontWeight.w800,
        ),
      ),
    );
  }

  Widget _paytableStrip(_HighLowGame? game) {
    final table = game?.paytable ?? const <String, dynamic>{};
    final high = (table['high_with_bonus'] as num?)?.toDouble();
    final low = (table['low_with_bonus'] as num?)?.toDouble();
    final seven = (table['seven'] as num?)?.toDouble() ?? 10;
    return Row(
      children: [
        Expanded(
          child: _payChip(
            '하이',
            high == null ? '불가' : '${high.toStringAsFixed(2)}x',
            _mint,
          ),
        ),
        const SizedBox(width: 6),
        Expanded(
          child: _payChip(
            '로우',
            low == null ? '불가' : '${low.toStringAsFixed(2)}x',
            _rose,
          ),
        ),
        const SizedBox(width: 6),
        Expanded(
          child: _payChip('럭키 7', '${seven.toStringAsFixed(0)}x', _violet),
        ),
      ],
    );
  }

  Widget _payChip(String label, String value, Color color) {
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 8, horizontal: 4),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.10),
        borderRadius: BorderRadius.circular(11),
        border: Border.all(color: color.withValues(alpha: 0.30)),
      ),
      child: Column(
        children: [
          Text(
            label,
            style: TextStyle(
              color: color,
              fontSize: 10,
              fontWeight: FontWeight.w800,
            ),
          ),
          const SizedBox(height: 2),
          Text(
            value,
            style: const TextStyle(
              color: Colors.white,
              fontSize: 13,
              fontWeight: FontWeight.w900,
            ),
          ),
        ],
      ),
    );
  }

  Widget _cardSlot(
    _HighLowCard? card, {
    required double width,
    required double height,
    IconData? placeholderIcon,
  }) {
    return SizedBox(
      width: width,
      height: height,
      child: AnimatedSwitcher(
        duration: const Duration(milliseconds: 420),
        switchInCurve: Curves.easeOutCubic,
        transitionBuilder: (child, animation) {
          final rotation = Tween<double>(begin: math.pi / 2, end: 0).animate(
            CurvedAnimation(parent: animation, curve: Curves.easeOutBack),
          );
          return AnimatedBuilder(
            animation: rotation,
            builder: (context, _) => Transform(
              alignment: Alignment.center,
              transform: Matrix4.identity()
                ..setEntry(3, 2, 0.0012)
                ..rotateY(rotation.value),
              child: child,
            ),
          );
        },
        child: card == null
            ? _cardPlaceholder(
                key: ValueKey('placeholder-${placeholderIcon?.codePoint}'),
                width: width,
                height: height,
                icon: placeholderIcon ?? Icons.style_rounded,
              )
            : _cardFace(
                card,
                key: ValueKey('card-${card.rank}-${card.suit}'),
                width: width,
                height: height,
              ),
      ),
    );
  }

  Widget _cardPlaceholder({
    required Key key,
    required double width,
    required double height,
    required IconData icon,
  }) {
    return Container(
      key: key,
      width: width,
      height: height,
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          colors: [Color(0xFF1B3A52), Color(0xFF0E2434)],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: Colors.white24),
      ),
      child: Icon(icon, color: Colors.white24, size: 38),
    );
  }

  Widget _cardFace(
    _HighLowCard card, {
    required Key key,
    required double width,
    required double height,
  }) {
    final red = card.color == 'red';
    return Container(
      key: key,
      width: width,
      height: height,
      padding: const EdgeInsets.all(9),
      decoration: BoxDecoration(
        color: const Color(0xFFF7F4EC),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: Colors.white, width: 1.4),
        boxShadow: [
          BoxShadow(
            color: Colors.black.withValues(alpha: 0.35),
            blurRadius: 12,
            offset: const Offset(0, 6),
          ),
        ],
      ),
      child: Stack(
        children: [
          Align(
            alignment: Alignment.topLeft,
            child: Text(
              card.rank,
              style: TextStyle(
                color: red ? const Color(0xFFC62828) : const Color(0xFF1B1B1B),
                fontSize: 20,
                fontWeight: FontWeight.w900,
                height: 1,
              ),
            ),
          ),
          Center(
            child: Text(
              card.suit,
              style: TextStyle(
                color: red ? const Color(0xFFC62828) : const Color(0xFF1B1B1B),
                fontSize: 46,
                height: 1,
              ),
            ),
          ),
          Align(
            alignment: Alignment.bottomRight,
            child: Text(
              card.rank,
              style: TextStyle(
                color: red ? const Color(0xFFC62828) : const Color(0xFF1B1B1B),
                fontSize: 20,
                fontWeight: FontWeight.w900,
                height: 1,
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _resultLine(_HighLowGame game) {
    final color = switch (game.result) {
      'win' => _gold,
      'tie' => _mint,
      _ => _rose,
    };
    final label = switch (game.result) {
      'win' => '적중',
      'tie' => '같은 숫자 · 50% 환급',
      _ => '빗나감',
    };
    return Row(
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
          decoration: BoxDecoration(
            color: color.withValues(alpha: 0.16),
            borderRadius: BorderRadius.circular(10),
          ),
          child: Text(
            label,
            style: TextStyle(
              color: color,
              fontSize: 11,
              fontWeight: FontWeight.w900,
            ),
          ),
        ),
        const SizedBox(width: 8),
        Text(
          '${game.net >= 0 ? '+' : ''}${game.net}칩',
          style: TextStyle(
            color: game.net >= 0 ? _gold : Colors.white54,
            fontSize: 13,
            fontWeight: FontWeight.w900,
          ),
        ),
      ],
    );
  }

  Widget _noticeBanner(_HighLowGame? game) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: AppColors.surfaceAlt,
        borderRadius: BorderRadius.circular(13),
        border: Border.all(color: AppColors.border),
      ),
      child: Text(
        _notice ?? '',
        style: const TextStyle(
          color: AppColors.ink2,
          fontSize: 12,
          height: 1.4,
        ),
      ),
    );
  }

  Widget _controls(_HighLowGame? game) {
    final guessing = game != null && game.canGuess;
    final table = game?.paytable ?? const <String, dynamic>{};
    final high = (table['high_with_bonus'] as num?)?.toDouble();
    final low = (table['low_with_bonus'] as num?)?.toDouble();

    if (!guessing) {
      return Column(
        children: [
          _betSelector(enabled: !_busy),
          const SizedBox(height: 10),
          SizedBox(
            width: double.infinity,
            child: FilledButton.icon(
              onPressed: _busy ? null : _startRound,
              style: FilledButton.styleFrom(
                backgroundColor: _gold,
                foregroundColor: const Color(0xFF10233B),
                padding: const EdgeInsets.symmetric(vertical: 14),
              ),
              icon: const Icon(Icons.style_rounded, size: 18),
              label: const Text(
                '다음 카드 도전',
                style: TextStyle(fontWeight: FontWeight.w900, fontSize: 15),
              ),
            ),
          ),
          if (_chips < _wager)
            TextButton(
              onPressed: _busy ? null : _claimDailyChips,
              child: const Text('무료 칩 200개 받기'),
            ),
        ],
      );
    }

    return Column(
      children: [
        Row(
          children: [
            Expanded(
              child: _guessButton(
                label: '하이',
                sublabel: high == null
                    ? '이 기준 카드에서는 불가'
                    : '${high.toStringAsFixed(2)}x',
                color: _mintInk,
                icon: Icons.arrow_upward_rounded,
                enabled: high != null && !_busy,
                onTap: () => _pick('high'),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: _guessButton(
                label: '로우',
                sublabel: low == null
                    ? '이 기준 카드에서는 불가'
                    : '${low.toStringAsFixed(2)}x',
                color: _roseInk,
                icon: Icons.arrow_downward_rounded,
                enabled: low != null && !_busy,
                onTap: () => _pick('low'),
              ),
            ),
          ],
        ),
        const SizedBox(height: 8),
        SizedBox(
          width: double.infinity,
          child: _guessButton(
            label: '럭키 7',
            sublabel: '다음 카드가 7이면 10배',
            color: _violetInk,
            icon: Icons.auto_awesome_rounded,
            enabled: !_busy,
            onTap: () => _pick('seven'),
          ),
        ),
        const SizedBox(height: 6),
        Text(
          '베팅 ${game.wager}칩 · 결과는 서버가 52장 덱으로 정산합니다.'
          ' 정산된 판은 다시 돌릴 수 없습니다.',
          textAlign: TextAlign.center,
          style: const TextStyle(color: AppColors.ink3, fontSize: 10),
        ),
      ],
    );
  }

  Widget _guessButton({
    required String label,
    required String sublabel,
    required Color color,
    required IconData icon,
    required bool enabled,
    required VoidCallback onTap,
  }) {
    return InkWell(
      onTap: enabled ? onTap : null,
      borderRadius: BorderRadius.circular(16),
      child: Ink(
        padding: const EdgeInsets.symmetric(vertical: 12, horizontal: 12),
        decoration: BoxDecoration(
          color: color.withValues(alpha: enabled ? 0.14 : 0.05),
          borderRadius: BorderRadius.circular(16),
          border: Border.all(
            color: color.withValues(alpha: enabled ? 0.45 : 0.12),
          ),
        ),
        child: Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(
              icon,
              color: enabled ? color : AppColors.inkDisabled,
              size: 20,
            ),
            const SizedBox(width: 8),
            Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  label,
                  style: TextStyle(
                    color: enabled ? AppColors.ink : AppColors.ink3,
                    fontSize: 15,
                    fontWeight: FontWeight.w900,
                  ),
                ),
                Text(
                  sublabel,
                  style: TextStyle(
                    color: enabled ? color : AppColors.inkDisabled,
                    fontSize: 10,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _betSelector({required bool enabled}) {
    return BetAmountPanel(
      rules: _betRules,
      balance: _chips,
      wager: _wager,
      presets: _bets,
      accent: _gold,
      enabled: enabled,
      onChanged: (value) => setState(() => _wager = value),
    );
  }
}

class _HighLowGame {
  const _HighLowGame({
    required this.session,
    required this.state,
    required this.wager,
    required this.baseCard,
    required this.paytable,
    required this.nextCard,
    required this.pick,
    required this.result,
    required this.multiplier,
    required this.payout,
    required this.net,
    required this.streak,
    required this.message,
    required this.canGuess,
    required this.chips,
  });

  final String session;
  final String state;
  final int wager;
  final _HighLowCard baseCard;
  final Map<String, dynamic> paytable;
  final _HighLowCard? nextCard;
  final String? pick;
  final String? result;
  final double? multiplier;
  final int payout;
  final int net;
  final int streak;
  final String? message;
  final bool canGuess;
  final int? chips;

  factory _HighLowGame.fromJson(Map<String, dynamic> json) {
    final base = json['base_card'];
    return _HighLowGame(
      session: (json['session'] ?? '').toString(),
      state: (json['state'] ?? 'guessing').toString(),
      wager: (json['wager'] as num?)?.toInt() ?? 0,
      baseCard: _HighLowCard.fromJson(
        base is Map
            ? Map<String, dynamic>.from(base)
            : const {'rank': '?', 'suit': '?'},
      ),
      paytable: json['paytable'] is Map
          ? Map<String, dynamic>.from(json['paytable'] as Map)
          : const <String, dynamic>{},
      nextCard: json['next_card'] is Map
          ? _HighLowCard.fromJson(
              Map<String, dynamic>.from(json['next_card'] as Map),
            )
          : null,
      pick: json['pick']?.toString(),
      result: json['result']?.toString(),
      multiplier: (json['multiplier'] as num?)?.toDouble(),
      payout: (json['payout'] as num?)?.toInt() ?? 0,
      net: (json['net'] as num?)?.toInt() ?? 0,
      streak: (json['streak'] as num?)?.toInt() ?? 0,
      message: json['message']?.toString(),
      canGuess: json['can_guess'] == true,
      chips: (json['chip_balance'] as num?)?.toInt(),
    );
  }
}

class _HighLowCard {
  const _HighLowCard({
    required this.rank,
    required this.suit,
    required this.value,
    required this.color,
  });

  final String rank;
  final String suit;
  final int value;
  final String color;

  factory _HighLowCard.fromJson(Map<String, dynamic> json) {
    return _HighLowCard(
      rank: (json['rank'] ?? '?').toString(),
      suit: (json['suit'] ?? '?').toString(),
      value: (json['value'] as num?)?.toInt() ?? 0,
      color: (json['color'] ?? 'black').toString(),
    );
  }
}
