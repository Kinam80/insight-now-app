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

/// 클래식 블랙잭 21 — 게임 칩 전용 테이블.
///
/// 서버(`/api/chat/community/game/blackjack/*`)가 52장 덱과 손패를 들고 있고,
/// 이 화면은 결과를 그리기만 합니다. 칩 잔액은 [onBalanceChanged]로 알려 줍니다.
class BlackjackScreen extends StatefulWidget {
  const BlackjackScreen({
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
  State<BlackjackScreen> createState() => _BlackjackScreenState();
}

class _BlackjackScreenState extends State<BlackjackScreen>
    with TickerProviderStateMixin {
  // 게임 테이블(펠트)은 실제 카지노 테이블처럼 어둡게 유지하고,
  // 화면 바탕과 머리말만 앱의 라이트 톤을 따릅니다.
  static const _background = AppColors.bg;
  static const _felt = Color(0xFF0B3B2E);
  static const _feltDark = Color(0xFF072A21);
  static const _gold = Color(0xFFF6C85F);
  static const _mint = Color(0xFF4FD1C5);
  static const _rose = Color(0xFFFB7185);

  // 라이트 바탕(카드·버튼·안내) 위의 글자는 진한 톤을 씁니다.
  static const _goldInk = AppColors.amber;
  static const _mintInk = AppColors.teal;
  static const _roseInk = AppColors.rose;

  static const _bets = <int>[1, 5, 10, 20, 50];
  // 서버 상한(app/services/arcade_engine.py BLACKJACK_MAX_WAGER=50)
  static const BetRules _betRules = BetRules(min: 1, max: kTechnicalMaxWager);

  late int _chips;
  int _wager = 10;
  bool _busy = false;
  _BlackjackGame? _game;
  String? _notice;
  bool _skipAnimation = false;

  late final AnimationController _dealController;
  late final AnimationController _resultController;
  late final GameAudio _audio = widget.audio ?? GameAudio.instance;

  @override
  void initState() {
    super.initState();
    _chips = widget.initialChips;
    _wager = _chips >= 10 ? 10 : (_chips >= 1 ? 1 : 10);
    _dealController = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 520),
    );
    _resultController = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 620),
    );
    unawaited(_audio.init());
    unawaited(_audio.playBgm(GameBgm.arcade));
    _syncDealAnimation();
    _loadChips();
  }

  Future<void> _loadChips() async {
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

  @override
  void dispose() {
    _dealController.dispose();
    _resultController.dispose();
    super.dispose();
  }

  void _syncDealAnimation() {
    if (_game != null) {
      _dealController.duration = _skipAnimation
          ? const Duration(milliseconds: 1)
          : const Duration(milliseconds: 520);
      _dealController.forward(from: 0);
    }
  }

  Future<void> _post(String path, Map<String, dynamic> payload) async {
    final response = await ApiHttp.post(
      Uri.parse('${ApiConstants.baseUrl}/api/chat/community/$path'),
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
    final game = _BlackjackGame.fromJson(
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
    if (game.state == 'player') {
      _syncDealAnimation();
      HapticFeedback.lightImpact();
      unawaited(_audio.playSfx(GameSfx.cardDeal));
    } else {
      unawaited(_audio.playSfx(GameSfx.cardFlip));
      _dealController.duration = _skipAnimation
          ? const Duration(milliseconds: 1)
          : const Duration(milliseconds: 520);
      _dealController.forward(from: 0);
      _resultController.duration = _skipAnimation
          ? const Duration(milliseconds: 1)
          : const Duration(milliseconds: 620);
      if (settledNow || _resultController.isDismissed) {
        _resultController.forward(from: 0);
      }
      _playResultHaptic(game.result);
      unawaited(_audio.playSettle(game.net, jackpot: game.result == 'blackjack'));
    }
  }

  void _playResultHaptic(String? result) {
    switch (result) {
      case 'blackjack':
      case 'win':
        HapticFeedback.mediumImpact();
        break;
      case 'bust':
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

  Future<void> _start() {
    if (_wager > _chips) {
      setState(() => _notice = '칩이 부족합니다. 베팅을 낮추거나 무료 칩을 받아 보세요.');
      unawaited(_audio.playSfx(GameSfx.error));
      return Future<void>.value();
    }
    unawaited(_audio.playSfx(GameSfx.chipBet));
    unawaited(_audio.playSfx(GameSfx.cardShuffle));
    return _run(() => _post('game/blackjack/start', {'wager': _wager}));
  }

  Future<void> _hit() {
    final game = _game;
    if (game == null) return Future<void>.value();
    return _run(() => _post('game/blackjack/hit', {'session': game.session}));
  }

  Future<void> _stand() {
    final game = _game;
    if (game == null) return Future<void>.value();
    return _run(() => _post('game/blackjack/stand', {'session': game.session}));
  }

  Future<void> _double() {
    final game = _game;
    if (game == null) return Future<void>.value();
    if (game.bet > _chips) {
      setState(() => _notice = '더블 다운에 필요한 칩이 부족합니다.');
      return Future<void>.value();
    }
    return _run(
      () => _post('game/blackjack/double', {'session': game.session}),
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
      HapticFeedback.mediumImpact();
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
                    if (_notice != null) _noticeBanner(),
                    const SizedBox(height: 12),
                    SkipToggle(
                      value: _skipAnimation,
                      enabled: !_busy,
                      onChanged: (value) =>
                          setState(() => _skipAnimation = value),
                      label: '연출 스킵 · 카드 배분 연출 없이 바로 결과',
                    ),
                    const SizedBox(height: 12),
                    _controls(game),
                    const SizedBox(height: 14),
                    const Text(
                      '게임 칩은 현금·리워드 포인트·기프티콘으로 바꿀 수 없는 놀이용 재화입니다. '
                      '결과는 서버가 52장 덱으로 만들고, 정산된 판은 다시 굴릴 수 없습니다.',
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
            onPressed: () => Navigator.pop(context),
            icon: const Icon(Icons.arrow_back_rounded, color: AppColors.ink2),
          ),
          const Text('♠', style: TextStyle(color: AppColors.ink, fontSize: 20)),
          const SizedBox(width: 6),
          const Expanded(
            child: Text(
              '클래식 블랙잭 21',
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
                    color: AppColors.amber,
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

  Widget _table(_BlackjackGame? game) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.fromLTRB(10, 16, 10, 14),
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
          _handBlock(
            label: '딜러',
            hand: game?.dealer,
            badge: game?.dealer.blackjack == true ? 'BLACKJACK' : null,
          ),
          const SizedBox(height: 10),
          _tableCenter(game),
          const SizedBox(height: 10),
          _handBlock(
            label: '나',
            hand: game?.player,
            highlight: game?.player.blackjack == true,
          ),
          if (game != null && game.doubled)
            const Padding(
              padding: EdgeInsets.only(top: 6),
              child: Text(
                '더블 다운 · 2배 베팅',
                style: TextStyle(
                  color: _gold,
                  fontSize: 11,
                  fontWeight: FontWeight.w800,
                ),
              ),
            ),
        ],
      ),
    );
  }

  Widget _tableCenter(_BlackjackGame? game) {
    return SizedBox(
      height: 54,
      child: Center(
        child: game == null
            ? const Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    '칩을 걸고 시작하세요',
                    style: TextStyle(
                      color: Colors.white70,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                  SizedBox(height: 2),
                  Text(
                    '블랙잭 3:2 · 딜러 17에서 멈춤',
                    style: TextStyle(color: Colors.white38, fontSize: 10),
                  ),
                ],
              )
            : AnimatedBuilder(
                animation: _resultController,
                builder: (context, child) {
                  final value = _resultController.value;
                  final settled = game.state == 'settled';
                  return Transform.scale(
                    scale: settled ? 0.9 + value * 0.1 : 1,
                    child: Opacity(
                      opacity: settled ? value.clamp(0.0, 1.0) : 1,
                      child: child,
                    ),
                  );
                },
                child: Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 16,
                    vertical: 7,
                  ),
                  decoration: BoxDecoration(
                    color: _resultColor(game).withValues(alpha: 0.16),
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(
                      color: _resultColor(game).withValues(alpha: 0.55),
                    ),
                  ),
                  child: Text(
                    game.state == 'settled'
                        ? '${_resultEmoji(game.result)} ${_resultLabel(game.result)}  ${game.net >= 0 ? '+' : ''}${game.net} 칩'
                        : '베팅 ${game.bet} 칩 · 카드를 선택하세요',
                    style: TextStyle(
                      color: _resultColor(game),
                      fontWeight: FontWeight.w900,
                      fontSize: 14,
                    ),
                  ),
                ),
              ),
      ),
    );
  }

  Color _resultColor(_BlackjackGame game) {
    if (game.state != 'settled') return _mint;
    switch (game.result) {
      case 'blackjack':
      case 'win':
        return _gold;
      case 'push':
        return Colors.white70;
      default:
        return _rose;
    }
  }

  String _resultEmoji(String? result) {
    switch (result) {
      case 'blackjack':
        return '♠️';
      case 'win':
        return '🎉';
      case 'push':
        return '🤝';
      case 'bust':
        return '💥';
      default:
        return '😢';
    }
  }

  String _resultLabel(String? result) {
    switch (result) {
      case 'blackjack':
        return '블랙잭!';
      case 'win':
        return '승리';
      case 'push':
        return '무승부';
      case 'bust':
        return '버스트';
      default:
        return '패배';
    }
  }

  Widget _handBlock({
    required String label,
    required _HandData? hand,
    bool highlight = false,
    String? badge,
  }) {
    final cards = hand?.cards ?? const <_CardData>[];
    return Column(
      children: [
        Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              label,
              style: TextStyle(
                color: highlight ? _gold : Colors.white70,
                fontWeight: FontWeight.w800,
                fontSize: 12,
              ),
            ),
            const SizedBox(width: 7),
            if (hand != null) _totalPill(hand),
            if (badge != null) ...[
              const SizedBox(width: 6),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                decoration: BoxDecoration(
                  color: _gold.withValues(alpha: 0.18),
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Text(
                  badge,
                  style: const TextStyle(
                    color: _gold,
                    fontSize: 9,
                    fontWeight: FontWeight.w900,
                  ),
                ),
              ),
            ],
          ],
        ),
        const SizedBox(height: 7),
        SizedBox(
          height: 104,
          child: cards.isEmpty
              ? const Center(
                  child: Text(
                    '카드 없음',
                    style: TextStyle(color: Colors.white24, fontSize: 11),
                  ),
                )
              : ListView.builder(
                  scrollDirection: Axis.horizontal,
                  itemCount: cards.length,
                  padding: const EdgeInsets.symmetric(horizontal: 4),
                  itemBuilder: (context, index) {
                    return Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 3),
                      child: _cardWidget(cards[index], index),
                    );
                  },
                ),
        ),
      ],
    );
  }

  Widget _totalPill(_HandData hand) {
    final total = hand.total;
    final soft = hand.soft && total <= 21;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 3),
      decoration: BoxDecoration(
        color: Colors.black.withValues(alpha: 0.25),
        borderRadius: BorderRadius.circular(9),
      ),
      child: Text(
        soft ? '소프트 $total' : '$total',
        style: const TextStyle(
          color: Colors.white,
          fontSize: 11,
          fontWeight: FontWeight.w900,
        ),
      ),
    );
  }

  Widget _cardWidget(_CardData card, int index) {
    final delay = Duration(milliseconds: index * 90);
    return TweenAnimationBuilder<double>(
      key: ValueKey('card-${card.rank}-${card.suit}-$index-${card.hidden}'),
      tween: Tween<double>(begin: 0, end: 1),
      duration: const Duration(milliseconds: 340) + delay,
      curve: Curves.easeOutCubic,
      builder: (context, value, child) {
        final flip = (value * 1.15).clamp(0.0, 1.0);
        final angle = (1 - flip) * math.pi / 2;
        return Transform(
          alignment: Alignment.center,
          transform: Matrix4.identity()
            ..setEntry(3, 2, 0.0012)
            ..rotateY(angle),
          child: Opacity(
            opacity: flip.clamp(0.0, 1.0),
            child: Transform.translate(
              offset: Offset(0, (1 - flip) * -18),
              child: child,
            ),
          ),
        );
      },
      child: card.hidden ? _cardBack() : _cardFace(card),
    );
  }

  Widget _cardBack() {
    return Container(
      width: 66,
      height: 98,
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          colors: [Color(0xFF4C1D95), Color(0xFF1E1B4B)],
        ),
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: _gold.withValues(alpha: 0.35)),
      ),
      child: Center(
        child: Container(
          width: 46,
          height: 74,
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(6),
            border: Border.all(color: Colors.white24),
          ),
          child: const Center(
            child: Text(
              '♠',
              style: TextStyle(color: Colors.white30, fontSize: 22),
            ),
          ),
        ),
      ),
    );
  }

  Widget _cardFace(_CardData card) {
    final isRed = card.suit == '♥' || card.suit == '♦';
    final color = isRed ? const Color(0xFFDC2626) : const Color(0xFF111827);
    return Container(
      width: 66,
      height: 98,
      padding: const EdgeInsets.all(6),
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [Colors.white, Color(0xFFF3F4F6)],
        ),
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: Colors.black12),
        boxShadow: [
          BoxShadow(
            color: Colors.black.withValues(alpha: 0.35),
            blurRadius: 8,
            offset: const Offset(0, 4),
          ),
        ],
      ),
      child: Stack(
        children: [
          Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                card.rank,
                style: TextStyle(
                  color: color,
                  fontSize: 17,
                  fontWeight: FontWeight.w900,
                  height: 1,
                ),
              ),
              Text(
                card.suit,
                style: TextStyle(color: color, fontSize: 13, height: 1.2),
              ),
            ],
          ),
          Center(
            child: Text(
              card.suit,
              style: TextStyle(color: color, fontSize: 30, height: 1),
            ),
          ),
          Align(
            alignment: Alignment.bottomRight,
            child: Transform.rotate(
              angle: math.pi,
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    card.rank,
                    style: TextStyle(
                      color: color,
                      fontSize: 13,
                      fontWeight: FontWeight.w900,
                      height: 1,
                    ),
                  ),
                  Text(
                    card.suit,
                    style: TextStyle(color: color, fontSize: 10, height: 1.2),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _noticeBanner() {
    final positive =
        _notice != null && (_notice!.contains('받았') || _notice!.contains('승리'));
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 10),
      decoration: BoxDecoration(
        color: (positive ? _mintInk : _roseInk).withValues(alpha: 0.08),
        borderRadius: BorderRadius.circular(13),
        border: Border.all(
          color: (positive ? _mintInk : _roseInk).withValues(alpha: 0.35),
        ),
      ),
      child: Text(
        _notice ?? '',
        textAlign: TextAlign.center,
        style: TextStyle(
          color: positive ? _mintInk : _roseInk,
          fontSize: 12,
          fontWeight: FontWeight.w700,
        ),
      ),
    );
  }

  Widget _controls(_BlackjackGame? game) {
    final playing = game != null && game.state == 'player';
    if (!playing) {
      final settled = game != null && game.state == 'settled';
      return Column(
        children: [
          BetAmountPanel(
            rules: _betRules,
            balance: _chips,
            wager: _wager,
            presets: _bets,
            accent: _goldInk,
            enabled: !_busy,
            onChanged: (value) => setState(() => _wager = value),
          ),
          const SizedBox(height: 10),
          SizedBox(
            width: double.infinity,
            height: 54,
            child: FilledButton.icon(
              onPressed: _busy ? null : _start,
              style: FilledButton.styleFrom(
                backgroundColor: _gold,
                foregroundColor: _background,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(16),
                ),
              ),
              icon: Icon(
                settled ? Icons.replay_rounded : Icons.play_arrow_rounded,
              ),
              label: Text(
                settled ? '새 게임 · $_wager칩' : '게임 시작 · $_wager칩',
                style: const TextStyle(
                  fontSize: 16,
                  fontWeight: FontWeight.w900,
                ),
              ),
            ),
          ),
          if (_chips < _wager)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: TextButton.icon(
                onPressed: _busy ? null : _claimDailyChips,
                icon: const Icon(
                  Icons.card_giftcard_rounded,
                  color: _mintInk,
                ),
                label: const Text(
                  '무료 칩 200개 받기',
                  style: TextStyle(
                    color: _mintInk,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
            ),
        ],
      );
    }

    // 올인으로 시작해 잔액이 부족하면 더블 다운을 미리 막고 이유를 보여 줍니다.
    final doubleAffordable = game.canDouble && game.bet <= _chips;
    return Column(
      children: [
        Row(
          children: [
            Expanded(
              child: SizedBox(
                height: 54,
                child: FilledButton(
                  onPressed: _busy || !game.canHit ? null : _hit,
                  style: FilledButton.styleFrom(
                    backgroundColor: _mintInk,
                    foregroundColor: Colors.white,
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(15),
                    ),
                  ),
                  child: const Text(
                    '히트',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.w900),
                  ),
                ),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: SizedBox(
                height: 54,
                child: FilledButton(
                  onPressed: _busy || !game.canStand ? null : _stand,
                  style: FilledButton.styleFrom(
                    backgroundColor: AppColors.surfaceAlt,
                    foregroundColor: AppColors.ink,
                    side: const BorderSide(color: AppColors.borderStrong),
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(15),
                    ),
                  ),
                  child: const Text(
                    '스탠드',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.w900),
                  ),
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: 8),
        SizedBox(
          width: double.infinity,
          height: 48,
          child: OutlinedButton(
            onPressed: _busy || !doubleAffordable ? null : _double,
            style: OutlinedButton.styleFrom(
              foregroundColor: _goldInk,
              side: BorderSide(color: _goldInk.withValues(alpha: 0.55)),
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(15),
              ),
            ),
            child: Text(
              doubleAffordable
                  ? '더블 다운 · ${game.bet}칩 추가'
                  : game.canDouble
                  ? '더블 다운 · 칩 부족(올인 후에는 불가)'
                  : '더블 다운',
              style: const TextStyle(fontWeight: FontWeight.w900),
            ),
          ),
        ),
      ],
    );
  }
}

class _CardData {
  const _CardData({
    required this.rank,
    required this.suit,
    required this.value,
    required this.hidden,
  });

  final String rank;
  final String suit;
  final int value;
  final bool hidden;

  factory _CardData.fromJson(Map<String, dynamic> json) {
    return _CardData(
      rank: json['rank']?.toString() ?? '?',
      suit: json['suit']?.toString() ?? '?',
      value: (json['value'] as num?)?.toInt() ?? 0,
      hidden: json['hidden'] == true,
    );
  }
}

class _HandData {
  const _HandData({
    required this.cards,
    required this.total,
    required this.soft,
    required this.blackjack,
  });

  const _HandData.empty()
    : cards = const [],
      total = 0,
      soft = false,
      blackjack = false;

  final List<_CardData> cards;
  final int total;
  final bool soft;
  final bool blackjack;

  factory _HandData.fromJson(dynamic raw) {
    if (raw is! Map) return const _HandData.empty();
    final json = Map<String, dynamic>.from(raw);
    final cards = json['cards'] is List
        ? (json['cards'] as List)
              .whereType<Map>()
              .map(
                (item) => _CardData.fromJson(Map<String, dynamic>.from(item)),
              )
              .toList()
        : const <_CardData>[];
    return _HandData(
      cards: cards,
      total: (json['total'] as num?)?.toInt() ?? 0,
      soft: json['soft'] == true,
      blackjack: json['blackjack'] == true,
    );
  }
}

class _BlackjackGame {
  const _BlackjackGame({
    required this.session,
    required this.state,
    required this.wager,
    required this.bet,
    required this.player,
    required this.dealer,
    required this.result,
    required this.payout,
    required this.net,
    required this.doubled,
    required this.message,
    required this.canHit,
    required this.canStand,
    required this.canDouble,
    required this.chips,
  });

  final String session;
  final String state;
  final int wager;
  final int bet;
  final _HandData player;
  final _HandData dealer;
  final String? result;
  final int payout;
  final int net;
  final bool doubled;
  final String? message;
  final bool canHit;
  final bool canStand;
  final bool canDouble;
  final int? chips;

  factory _BlackjackGame.fromJson(Map<String, dynamic> json) {
    final chipMap = json['chips'];
    return _BlackjackGame(
      session: json['session']?.toString() ?? '',
      state: json['state']?.toString() ?? 'player',
      wager: (json['wager'] as num?)?.toInt() ?? 0,
      bet: (json['bet'] as num?)?.toInt() ?? 0,
      player: _HandData.fromJson(json['player']),
      dealer: _HandData.fromJson(json['dealer']),
      result: json['result']?.toString(),
      payout: (json['payout'] as num?)?.toInt() ?? 0,
      net: (json['net'] as num?)?.toInt() ?? 0,
      doubled: json['doubled'] == true,
      message: json['message']?.toString(),
      canHit: json['can_hit'] == true,
      canStand: json['can_stand'] == true,
      canDouble: json['can_double'] == true,
      chips: chipMap is Map ? (chipMap['balance'] as num?)?.toInt() : null,
    );
  }
}
