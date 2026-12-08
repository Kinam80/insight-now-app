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
import 'oddeven_screen.dart' show DieFace;

/// 주사위 대전 — 내 2d6과 딜러 2d6을 비교하는 단판 게임.
///
/// 승리는 1.88배, 무승부는 원금(1.0배)을 돌려받습니다.
/// 2d6은 2~12 삼각분포라 무승부가 11.3%, 승·패가 각각 44.4%이며
/// 기대 환수율은 94.7%(하우스 엣지 5.3%)입니다.
class DiceDuelScreen extends StatefulWidget {
  const DiceDuelScreen({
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
  State<DiceDuelScreen> createState() => _DiceDuelScreenState();
}

class _DiceDuelScreenState extends State<DiceDuelScreen> {
  // 게임 테이블(펠트)은 어둡게 유지하고 화면 바탕·머리말만 라이트 톤입니다.
  static const _background = AppColors.bg;
  static const _felt = Color(0xFF231934);
  static const _feltDark = Color(0xFF120C1E);
  static const _gold = Color(0xFFF6C85F);
  static const _mint = Color(0xFF4FD1C5);
  static const _rose = Color(0xFFFB7185);
  static const _violet = Color(0xFFC084FC);

  // 라이트 바탕 위의 글자·버튼은 진한 톤을 씁니다.
  static const _mintInk = AppColors.teal;
  static const _violetInk = AppColors.violet;
  static const _roseInk = AppColors.rose;

  static const _bets = <int>[1, 5, 10, 20];
  static const BetRules _betRules = BetRules(min: 1, max: kTechnicalMaxWager);

  late int _chips;
  int _wager = 5;
  bool _busy = false;
  bool _rolling = false;
  List<int> _playerDice = const [1, 1];
  List<int> _dealerDice = const [1, 1];
  _DiceDuelGame? _game;
  String? _notice;
  Timer? _rollTimer;
  late final GameAudio _audio = widget.audio ?? GameAudio.instance;
  final math.Random _random = math.Random();

  // 자유 베팅 · 연출 스킵 · 연속 자동
  bool _skipAnimation = false;
  bool _autoMode = false;
  bool _autoPlaying = false;
  int _repeatCount = 10;
  AutoPlayRun? _autoRun;

  @override
  void initState() {
    super.initState();
    _chips = widget.initialChips;
    _wager = _chips >= 10 ? 10 : (_chips >= 5 ? 5 : 1);
    unawaited(_audio.init());
    unawaited(_audio.playBgm(GameBgm.arcade));
  }

  @override
  void dispose() {
    _rollTimer?.cancel();
    super.dispose();
  }

  Future<bool> _roll() async {
    if (_busy) return false;
    if (_wager > _chips) {
      setState(() => _notice = '칩이 부족합니다. 베팅을 낮추거나 무료 칩을 받아 보세요.');
      HapticFeedback.vibrate();
      return false;
    }
    setState(() {
      _busy = true;
      _rolling = !_skipAnimation;
      _notice = null;
      _game = null;
    });
    unawaited(_audio.playSfx(GameSfx.diceRoll));
    _rollTimer?.cancel();
    if (!_skipAnimation) {
      _rollTimer = Timer.periodic(const Duration(milliseconds: 80), (_) {
        if (!mounted || !_rolling) return;
        setState(() {
          _playerDice = [_random.nextInt(6) + 1, _random.nextInt(6) + 1];
          _dealerDice = [_random.nextInt(6) + 1, _random.nextInt(6) + 1];
        });
      });
    }
    final startedAt = DateTime.now();
    try {
      final response = await ApiHttp.post(
        Uri.parse(
          '${ApiConstants.baseUrl}/api/chat/community/game/diceduel/play',
        ),
        headers: Session.headers(json: true),
        body: jsonEncode({'wager': _wager}),
      ).timeout(const Duration(seconds: 20));
      final body = jsonDecode(utf8.decode(response.bodyBytes)) as Map;
      if (response.statusCode >= 300) {
        throw Exception(_errorText(body, '게임을 진행하지 못했습니다.'));
      }
      final gameMap = body['game'];
      if (gameMap is! Map) {
        throw Exception('게임 응답 형식이 올바르지 않습니다.');
      }
      final game = _DiceDuelGame.fromJson(Map<String, dynamic>.from(gameMap));
      final elapsed = DateTime.now().difference(startedAt);
      final target = _skipAnimation
          ? const Duration(milliseconds: 60)
          : const Duration(milliseconds: 850);
      final remaining = target - elapsed;
      if (remaining > Duration.zero) {
        await Future<void>.delayed(remaining);
      }
      if (!mounted) return false;
      setState(() {
        _rolling = false;
        _game = game;
        _playerDice = game.playerDice;
        _dealerDice = game.dealerDice;
        _chips = game.chipBalance ?? _chips;
        _notice = switch (game.result) {
          'win' => '승리! ${game.payout}칩을 받았습니다.',
          'draw' => '무승부 · 베팅한 ${game.wager}칩을 돌려받았습니다.',
          _ => '패배 · 딜러의 합계가 더 높았습니다.',
        };
      });
      if (game.result == 'win') {
        HapticFeedback.mediumImpact();
      } else if (game.result == 'lose') {
        HapticFeedback.heavyImpact();
      } else {
        HapticFeedback.selectionClick();
      }
      unawaited(_audio.playSfx(GameSfx.diceThrow));
      await _audio.playSettle(game.net);
      widget.onBalanceChanged?.call(_chips);
      return true;
    } catch (error) {
      if (mounted) {
        setState(() => _notice = _cleanError(error));
        HapticFeedback.vibrate();
      }
      return false;
    } finally {
      _rollTimer?.cancel();
      if (mounted) {
        setState(() {
          _busy = false;
          _rolling = false;
        });
      }
    }
  }

  Future<void> _startAuto() async {
    if (_autoPlaying) return;
    if (_wager > _chips) {
      setState(() => _notice = '칩이 부족합니다. 베팅을 낮추거나 무료 칩을 받아 보세요.');
      return;
    }
    final run = AutoPlayRun(rounds: _repeatCount, wager: _wager);
    _autoRun = run;
    setState(() {
      _autoPlaying = true;
      _notice = '연속 자동 $_repeatCount회를 시작했습니다.';
    });
    var wins = 0;
    final pause = _skipAnimation ? 60 : 300;
    try {
      while (mounted && run.canPlay(_chips)) {
        final settled = await _roll();
        if (!mounted) return;
        if (!settled) break;
        run.tick();
        if (_game?.result == 'win') wins += 1;
        await Future<void>.delayed(Duration(milliseconds: pause));
      }
    } finally {
      if (mounted) {
        setState(() {
          _autoPlaying = false;
          _autoRun = null;
          _notice = '${run.finishMessage(_chips)} · $wins승 · 현재 $_chips칩';
        });
      }
    }
  }

  void _stopAuto() {
    _autoRun?.stop();
    if (mounted) setState(() => _autoPlaying = false);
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

  int get _playerTotal => _playerDice.fold(0, (sum, value) => sum + value);
  int get _dealerTotal => _dealerDice.fold(0, (sum, value) => sum + value);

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
                    _playModeRow(),
                    const SizedBox(height: 10),
                    _rollButton(),
                    const SizedBox(height: 12),
                    _wagerRow(),
                    const SizedBox(height: 14),
                    const Text(
                      '내 2d6과 딜러 2d6을 비교합니다. 승리 1.88배, 무승부는 원금 환급, '
                      '패배는 0배입니다(환수율 94.7%). 결과는 서버가 굴립니다. '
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
            onPressed: () => Navigator.pop(context),
            icon: const Icon(Icons.arrow_back_rounded, color: AppColors.ink2),
          ),
          const Text('🎲', style: TextStyle(fontSize: 18)),
          const SizedBox(width: 6),
          const Expanded(
            child: Text(
              '주사위 대전',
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

  Widget _table(_DiceDuelGame? game) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.fromLTRB(16, 18, 16, 18),
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [_felt, _feltDark],
        ),
        borderRadius: BorderRadius.circular(26),
        border: Border.all(color: _violet.withValues(alpha: 0.22)),
        boxShadow: [
          BoxShadow(
            color: Colors.black.withValues(alpha: 0.45),
            blurRadius: 22,
            offset: const Offset(0, 10),
          ),
        ],
      ),
      child: Column(
        children: [
          _sideRow(
            label: '나',
            dice: _playerDice,
            total: _playerTotal,
            color: _mint,
            win: game?.result == 'win',
          ),
          const SizedBox(height: 10),
          Row(
            children: [
              const Expanded(child: Divider(color: Colors.white12, height: 1)),
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 12),
                child: Text(
                  _rolling
                      ? '굴리는 중…'
                      : game == null
                      ? 'VS'
                      : switch (game.result) {
                          'win' => '승리',
                          'draw' => '무승부',
                          _ => '패배',
                        },
                  style: TextStyle(
                    color: game == null
                        ? Colors.white38
                        : game.result == 'win'
                        ? _mint
                        : game.result == 'draw'
                        ? _gold
                        : _rose,
                    fontSize: 12,
                    fontWeight: FontWeight.w900,
                    letterSpacing: 1.2,
                  ),
                ),
              ),
              const Expanded(child: Divider(color: Colors.white12, height: 1)),
            ],
          ),
          const SizedBox(height: 10),
          _sideRow(
            label: '딜러',
            dice: _dealerDice,
            total: _dealerTotal,
            color: _rose,
            win: game?.result == 'lose',
          ),
          if (game != null && !_rolling) ...[
            const SizedBox(height: 16),
            _resultStrip(game),
          ],
        ],
      ),
    );
  }

  Widget _sideRow({
    required String label,
    required List<int> dice,
    required int total,
    required Color color,
    required bool win,
  }) {
    return Row(
      children: [
        SizedBox(
          width: 46,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                label,
                style: TextStyle(
                  color: color,
                  fontSize: 12,
                  fontWeight: FontWeight.w900,
                ),
              ),
              if (win)
                const Text(
                  'WIN',
                  style: TextStyle(
                    color: Color(0xFFF6C85F),
                    fontSize: 9,
                    fontWeight: FontWeight.w900,
                    letterSpacing: 1.4,
                  ),
                ),
            ],
          ),
        ),
        Expanded(
          child: Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              DieFace(value: dice[0], size: 62, rolling: _rolling),
              const SizedBox(width: 10),
              DieFace(value: dice[1], size: 62, rolling: _rolling),
            ],
          ),
        ),
        SizedBox(
          width: 58,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              Text(
                '$total',
                style: const TextStyle(
                  color: Colors.white,
                  fontSize: 24,
                  fontWeight: FontWeight.w900,
                ),
              ),
              const Text(
                '합계',
                style: TextStyle(color: Colors.white38, fontSize: 9),
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _resultStrip(_DiceDuelGame game) {
    final (label, color) = switch (game.result) {
      'win' => ('적중 · ${game.multiplier.toStringAsFixed(2)}배', _mint),
      'draw' => ('무승부 · 원금 환급', _gold),
      _ => ('패배 · 0배', _rose),
    };
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: color.withValues(alpha: 0.4)),
      ),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Icon(
            game.result == 'win'
                ? Icons.emoji_events_rounded
                : game.result == 'draw'
                ? Icons.handshake_rounded
                : Icons.close_rounded,
            color: color,
            size: 18,
          ),
          const SizedBox(width: 8),
          Text(
            label,
            style: TextStyle(
              color: color,
              fontSize: 13,
              fontWeight: FontWeight.w900,
            ),
          ),
          const SizedBox(width: 10),
          Text(
            '${game.net >= 0 ? '+' : ''}${game.net}칩',
            style: const TextStyle(
              color: Colors.white70,
              fontSize: 12,
              fontWeight: FontWeight.w800,
            ),
          ),
        ],
      ),
    );
  }

  Widget _noticeBanner() {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      decoration: BoxDecoration(
        color: AppColors.surfaceAlt,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Text(
        _notice ?? '',
        textAlign: TextAlign.center,
        style: const TextStyle(
          color: AppColors.ink2,
          fontSize: 12,
          height: 1.4,
        ),
      ),
    );
  }

  Widget _playModeRow() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        PlayModeSelector(
          auto: _autoMode,
          rounds: _repeatCount,
          enabled: !_busy && !_autoPlaying,
          accent: _violetInk,
          roundsFieldKey: const ValueKey('diceduel-repeat-field'),
          onAutoChanged: (value) => setState(() => _autoMode = value),
          onRoundsChanged: (value) => setState(() => _repeatCount = value),
        ),
        const SizedBox(height: 6),
        SkipToggle(
          value: _skipAnimation,
          enabled: !_busy,
          accent: _violetInk,
          onChanged: (value) => setState(() => _skipAnimation = value),
          label: '연출 스킵 · 주사위 굴림 없이 결과 바로 보기',
        ),
      ],
    );
  }

  Widget _rollButton() {
    final auto = _autoMode;
    return SizedBox(
      height: 64,
      width: double.infinity,
      child: ElevatedButton(
        onPressed: _autoPlaying
            ? _stopAuto
            : (_busy ? null : (auto ? _startAuto : _roll)),
        style: ElevatedButton.styleFrom(
          backgroundColor: _autoPlaying ? _roseInk : _violetInk,
          foregroundColor: Colors.white,
          disabledBackgroundColor: AppColors.surfaceSunken,
          disabledForegroundColor: AppColors.ink3,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(18),
          ),
          elevation: 0,
        ),
        child: Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(
              _autoPlaying
                  ? Icons.stop_circle_outlined
                  : _rolling
                  ? Icons.casino_rounded
                  : auto
                  ? Icons.autorenew_rounded
                  : Icons.play_arrow_rounded,
              color: Colors.white,
              size: 22,
            ),
            const SizedBox(width: 8),
            Text(
              _autoPlaying
                  ? '연속 자동 중지'
                  : _rolling
                  ? '주사위 굴리는 중…'
                  : auto
                  ? '연속 자동 $_repeatCount회 · $_wager칩'
                  : '$_wager칩 걸고 굴리기',
              style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w900),
            ),
          ],
        ),
      ),
    );
  }

  Widget _wagerRow() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            const Text(
              '베팅 설정',
              style: TextStyle(color: AppColors.ink3, fontSize: 11),
            ),
            const Spacer(),
            TextButton.icon(
              onPressed: _busy ? null : _claimDailyChips,
              icon: const Icon(
                Icons.card_giftcard_rounded,
                size: 15,
                color: _mintInk,
              ),
              label: const Text(
                '무료 칩 200',
                style: TextStyle(
                  color: _mintInk,
                  fontSize: 11,
                  fontWeight: FontWeight.w800,
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: 2),
        BetAmountPanel(
          rules: _betRules,
          balance: _chips,
          wager: _wager,
          presets: _bets,
          accent: _violetInk,
          enabled: !_busy && !_autoPlaying,
          onChanged: (value) => setState(() => _wager = value),
        ),
      ],
    );
  }
}

class _DiceDuelGame {
  const _DiceDuelGame({
    required this.playerDice,
    required this.dealerDice,
    required this.playerTotal,
    required this.dealerTotal,
    required this.result,
    required this.multiplier,
    required this.payout,
    required this.net,
    required this.wager,
    required this.chipBalance,
  });

  final List<int> playerDice;
  final List<int> dealerDice;
  final int playerTotal;
  final int dealerTotal;
  final String result;
  final double multiplier;
  final int payout;
  final int net;
  final int wager;
  final int? chipBalance;

  factory _DiceDuelGame.fromJson(Map<String, dynamic> json) {
    List<int> dice(dynamic raw) {
      if (raw is List) {
        return raw.map((item) => (item as num).toInt()).toList();
      }
      return const [1, 1];
    }

    final chipsMap = json['chips'];
    final chips = chipsMap is Map
        ? (chipsMap['balance'] as num?)?.toInt()
        : null;
    return _DiceDuelGame(
      playerDice: dice(json['player_dice']),
      dealerDice: dice(json['dealer_dice']),
      playerTotal: (json['player_total'] as num?)?.toInt() ?? 0,
      dealerTotal: (json['dealer_total'] as num?)?.toInt() ?? 0,
      result: (json['result'] ?? 'lose').toString(),
      multiplier: (json['multiplier'] as num?)?.toDouble() ?? 0,
      payout: (json['payout'] as num?)?.toInt() ?? 0,
      net: (json['net'] as num?)?.toInt() ?? 0,
      wager: (json['wager'] as num?)?.toInt() ?? 0,
      chipBalance: chips ?? (json['chip_balance'] as num?)?.toInt(),
    );
  }
}
