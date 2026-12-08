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

/// 홀짝 주사위 — 1d6 또는 1~100에서 홀/짝을 맞히면 1.88배.
///
/// 서버(`/api/chat/community/game/oddeven/play`)가 숫자를 뽑고 정산합니다.
/// 홀·짝 확률은 정확히 50%라 환수율은 94.0%(하우스 엣지 6.0%)입니다.
class OddEvenScreen extends StatefulWidget {
  const OddEvenScreen({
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
  State<OddEvenScreen> createState() => _OddEvenScreenState();
}

class _OddEvenScreenState extends State<OddEvenScreen> {
  // 게임 테이블(펠트)은 어둡게 유지하고 화면 바탕·머리말만 라이트 톤입니다.
  static const _background = AppColors.bg;
  static const _felt = Color(0xFF102B3A);
  static const _feltDark = Color(0xFF071A26);
  static const _gold = Color(0xFFF6C85F);
  static const _mint = Color(0xFF4FD1C5);
  static const _rose = Color(0xFFFB7185);

  // 라이트 바탕(카드·버튼·칩) 위에서는 진한 톤을 씁니다.
  static const _goldInk = AppColors.amber;
  static const _mintInk = AppColors.teal;

  static const _bets = <int>[1, 5, 10, 20];
  static const BetRules _betRules = BetRules(min: 1, max: kTechnicalMaxWager);

  late final GameAudio _audio = widget.audio ?? GameAudio.instance;

  late int _chips;
  int _wager = 5;
  String _mode = 'd6';
  bool _busy = false;
  bool _rolling = false;
  int _displayNumber = 1;
  _OddEvenGame? _game;
  String? _notice;
  Timer? _rollTimer;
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

  int get _sides => _mode == 'd6' ? 6 : 100;

  Future<Map<String, dynamic>> _post(
    String path,
    Map<String, dynamic> payload,
  ) async {
    final response = await ApiHttp.post(
      Uri.parse('${ApiConstants.baseUrl}$path'),
      headers: Session.headers(json: true),
      body: jsonEncode(payload),
    ).timeout(const Duration(seconds: 20));
    final body = jsonDecode(utf8.decode(response.bodyBytes));
    if (response.statusCode >= 300) {
      throw Exception(_errorText(body, '게임을 진행하지 못했습니다.'));
    }
    return Map<String, dynamic>.from(body as Map);
  }

  Future<bool> _play(String pick) async {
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
      _rollTimer = Timer.periodic(const Duration(milliseconds: 75), (_) {
        if (!mounted || !_rolling) return;
        setState(() => _displayNumber = _random.nextInt(_sides) + 1);
      });
    }
    final startedAt = DateTime.now();
    try {
      final body = await _post('/api/chat/community/game/oddeven/play', {
        'wager': _wager,
        'pick': pick,
        'mode': _mode,
      });
      final gameMap = body['game'];
      if (gameMap is! Map) {
        throw Exception('게임 응답 형식이 올바르지 않습니다.');
      }
      final game = _OddEvenGame.fromJson(Map<String, dynamic>.from(gameMap));
      final elapsed = DateTime.now().difference(startedAt);
      final target = _skipAnimation
          ? const Duration(milliseconds: 60)
          : const Duration(milliseconds: 720);
      final remaining = target - elapsed;
      if (remaining > Duration.zero) {
        await Future<void>.delayed(remaining);
      }
      if (!mounted) return false;
      setState(() {
        _rolling = false;
        _game = game;
        _displayNumber = game.number;
        _chips = game.chipBalance ?? _chips;
        _notice = game.result == 'win'
            ? '${game.pickedLabel} 적중! ${game.payout}칩을 받았습니다.'
            : '${game.landedLabel}(${game.number})가 나왔습니다. 다음에 다시!';
      });
      if (game.result == 'win') {
        HapticFeedback.mediumImpact();
      } else {
        HapticFeedback.heavyImpact();
      }
      // 주사위가 멈추는 소리 + 정산음(이기면 코인, 지면 짧은 실패음).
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

  /// 홀/짝 버튼 — 단판이면 한 번, 연속 자동이면 선택한 쪽으로 [반복]회를 돕니다.
  Future<void> _handlePick(String pick) async {
    if (_autoMode) {
      await _startAuto(pick);
      return;
    }
    await _play(pick);
  }

  Future<void> _startAuto(String pick) async {
    if (_autoPlaying) return;
    if (_wager > _chips) {
      setState(() => _notice = '칩이 부족합니다. 베팅을 낮추거나 무료 칩을 받아 보세요.');
      return;
    }
    final run = AutoPlayRun(rounds: _repeatCount, wager: _wager);
    _autoRun = run;
    setState(() {
      _autoPlaying = true;
      _notice = '${pick == 'odd' ? '홀' : '짝'} 연속 자동 $_repeatCount회를 시작했습니다.';
    });
    var wins = 0;
    var losses = 0;
    final pause = _skipAnimation ? 60 : 320;
    try {
      while (mounted && run.canPlay(_chips)) {
        final settled = await _play(pick);
        if (!mounted) return;
        if (!settled) break;
        run.tick();
        if ((_game?.net ?? 0) > 0) {
          wins += 1;
        } else {
          losses += 1;
        }
        await Future<void>.delayed(Duration(milliseconds: pause));
      }
    } finally {
      if (mounted) {
        setState(() {
          _autoPlaying = false;
          _autoRun = null;
          _notice =
              '${run.finishMessage(_chips)} · $wins승 $losses패 · 현재 $_chips칩';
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
                    _modeSelector(),
                    const SizedBox(height: 12),
                    _stage(game),
                    const SizedBox(height: 14),
                    if (_notice != null) _noticeBanner(game),
                    const SizedBox(height: 12),
                    _controls(),
                    const SizedBox(height: 10),
                    _playModeRow(),
                    const SizedBox(height: 14),
                    _wagerRow(),
                    const SizedBox(height: 14),
                    const Text(
                      '홀·짝은 각각 50%이고 적중 시 1.88배(환수율 94.0%)입니다. '
                      '숫자는 서버가 뽑으며 결과를 다시 굴릴 수 없습니다. '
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
              '홀짝 주사위',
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

  Widget _modeSelector() {
    return Row(
      children: [
        Expanded(child: _modeChip('d6', '주사위 1개', '1~6')),
        const SizedBox(width: 8),
        Expanded(child: _modeChip('hundred', '숫자 뽑기', '1~100')),
      ],
    );
  }

  Widget _modeChip(String value, String label, String range) {
    final selected = _mode == value;
    return InkWell(
      onTap: _busy
          ? null
          : () {
              setState(() {
                _mode = value;
                _game = null;
                _notice = null;
                _displayNumber = 1;
              });
              HapticFeedback.selectionClick();
            },
      borderRadius: BorderRadius.circular(14),
      child: Ink(
        padding: const EdgeInsets.symmetric(vertical: 10),
        decoration: BoxDecoration(
          color: selected
              ? _mint.withValues(alpha: 0.14)
              : AppColors.surfaceAlt,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(
            color: selected ? _mint.withValues(alpha: 0.55) : AppColors.border,
          ),
        ),
        child: Column(
          children: [
            Text(
              label,
              style: TextStyle(
                color: selected ? _mint : AppColors.ink2,
                fontSize: 12,
                fontWeight: FontWeight.w800,
              ),
            ),
            const SizedBox(height: 2),
            Text(
              range,
              style: const TextStyle(color: AppColors.ink3, fontSize: 10),
            ),
          ],
        ),
      ),
    );
  }

  Widget _stage(_OddEvenGame? game) {
    final showDie = _mode == 'd6';
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.fromLTRB(16, 20, 16, 20),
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
          Text(
            _rolling
                ? '주사위가 굴러가는 중…'
                : game == null
                ? '홀인지 짝인지 골라 주세요'
                : game.result == 'win'
                ? '적중!'
                : '빗나감',
            style: TextStyle(
              color: game?.result == 'win'
                  ? _mint
                  : game?.result == 'lose'
                  ? _rose
                  : Colors.white54,
              fontSize: 13,
              fontWeight: FontWeight.w800,
            ),
          ),
          const SizedBox(height: 18),
          AnimatedScale(
            scale: _rolling ? 1.0 + _random.nextDouble() * 0.06 : 1.0,
            duration: const Duration(milliseconds: 80),
            child: showDie
                ? DieFace(value: _displayNumber, size: 132, rolling: _rolling)
                : _NumberBall(number: _displayNumber, sides: _sides),
          ),
          const SizedBox(height: 18),
          _oddsStrip(game),
          if (game != null && !_rolling) ...[
            const SizedBox(height: 14),
            _resultLine(game),
          ],
        ],
      ),
    );
  }

  Widget _oddsStrip(_OddEvenGame? game) {
    final payout = game?.multiplier ?? 1.88;
    return Row(
      children: [
        Expanded(
          child: _payChip(
            '홀',
            game?.picked == 'odd' ? '내 선택' : '50%',
            _gold,
            highlighted: game?.picked == 'odd',
          ),
        ),
        const SizedBox(width: 8),
        Expanded(
          child: _payChip('적중 배당', '${payout.toStringAsFixed(2)}x', _mint),
        ),
        const SizedBox(width: 8),
        Expanded(
          child: _payChip(
            '짝',
            game?.picked == 'even' ? '내 선택' : '50%',
            _gold,
            highlighted: game?.picked == 'even',
          ),
        ),
      ],
    );
  }

  Widget _payChip(
    String label,
    String value,
    Color color, {
    bool highlighted = false,
  }) {
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 9, horizontal: 4),
      decoration: BoxDecoration(
        color: color.withValues(alpha: highlighted ? 0.22 : 0.09),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(
          color: color.withValues(alpha: highlighted ? 0.7 : 0.28),
        ),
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

  Widget _resultLine(_OddEvenGame game) {
    final win = game.result == 'win';
    return Row(
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        Icon(
          win ? Icons.emoji_events_rounded : Icons.close_rounded,
          color: win ? _mint : _rose,
          size: 18,
        ),
        const SizedBox(width: 6),
        Text(
          win
              ? '${game.pickedLabel} 적중 · +${game.net}칩'
              : game.result == 'lose'
              ? '${game.net}칩'
              : '0칩',
          style: TextStyle(
            color: win ? _mint : _rose,
            fontSize: 15,
            fontWeight: FontWeight.w900,
          ),
        ),
      ],
    );
  }

  Widget _noticeBanner(_OddEvenGame? game) {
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

  Widget _controls() {
    return Row(
      children: [
        Expanded(
          child: _pickButton(
            label: '홀',
            hint: 'ODD',
            color: _goldInk,
            onTap: _busy || _autoPlaying ? null : () => _handlePick('odd'),
          ),
        ),
        const SizedBox(width: 10),
        Expanded(
          child: _pickButton(
            label: '짝',
            hint: 'EVEN',
            color: _mintInk,
            onTap: _busy || _autoPlaying ? null : () => _handlePick('even'),
          ),
        ),
      ],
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
          accent: _goldInk,
          roundsFieldKey: const ValueKey('oddeven-repeat-field'),
          onAutoChanged: (value) => setState(() => _autoMode = value),
          onRoundsChanged: (value) => setState(() => _repeatCount = value),
        ),
        const SizedBox(height: 6),
        SkipToggle(
          value: _skipAnimation,
          enabled: !_busy,
          onChanged: (value) => setState(() => _skipAnimation = value),
          label: '연출 스킵 · 주사위 굴림 없이 결과 바로 보기',
        ),
        if (_autoPlaying) ...[
          const SizedBox(height: 6),
          SizedBox(
            height: 44,
            child: OutlinedButton.icon(
              onPressed: _stopAuto,
              icon: const Icon(Icons.stop_circle_outlined, size: 18),
              label: const Text('연속 자동 중지'),
            ),
          ),
        ],
      ],
    );
  }

  Widget _pickButton({
    required String label,
    required String hint,
    required Color color,
    required VoidCallback? onTap,
  }) {
    return SizedBox(
      height: 68,
      child: ElevatedButton(
        onPressed: onTap,
        style: ElevatedButton.styleFrom(
          backgroundColor: color.withValues(alpha: 0.18),
          foregroundColor: color,
          disabledBackgroundColor: AppColors.surfaceSunken,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(18),
            side: BorderSide(color: color.withValues(alpha: 0.45)),
          ),
          elevation: 0,
        ),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Text(
              label,
              style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w900),
            ),
            Text(
              hint,
              style: TextStyle(
                fontSize: 9,
                color: color.withValues(alpha: 0.7),
                letterSpacing: 1.5,
              ),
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
          accent: _goldInk,
          enabled: !_busy && !_autoPlaying,
          onChanged: (value) => setState(() => _wager = value),
        ),
      ],
    );
  }
}

class _OddEvenGame {
  const _OddEvenGame({
    required this.mode,
    required this.number,
    required this.parity,
    required this.picked,
    required this.pickedLabel,
    required this.landedLabel,
    required this.result,
    required this.multiplier,
    required this.payout,
    required this.net,
    required this.chipBalance,
  });

  final String mode;
  final int number;
  final String parity;
  final String picked;
  final String pickedLabel;
  final String landedLabel;
  final String result;
  final double multiplier;
  final int payout;
  final int net;
  final int? chipBalance;

  factory _OddEvenGame.fromJson(Map<String, dynamic> json) {
    final chipsMap = json['chips'];
    final chips = chipsMap is Map
        ? (chipsMap['balance'] as num?)?.toInt()
        : null;
    return _OddEvenGame(
      mode: (json['mode'] ?? 'd6').toString(),
      number: (json['number'] as num?)?.toInt() ?? 0,
      parity: (json['parity'] ?? '').toString(),
      picked: (json['picked'] ?? '').toString(),
      pickedLabel: (json['picked_label'] ?? '').toString(),
      landedLabel: (json['landed_label'] ?? '').toString(),
      result: (json['result'] ?? 'lose').toString(),
      multiplier: (json['multiplier'] as num?)?.toDouble() ?? 0,
      payout: (json['payout'] as num?)?.toInt() ?? 0,
      net: (json['net'] as num?)?.toInt() ?? 0,
      chipBalance: chips ?? (json['chip_balance'] as num?)?.toInt(),
    );
  }
}

/// 주사위 눈을 점으로 그립니다(1~6).
class DieFace extends StatelessWidget {
  const DieFace({
    super.key,
    required this.value,
    required this.size,
    this.rolling = false,
  });

  final int value;
  final double size;
  final bool rolling;

  static const _pipMap = <int, List<Alignment>>{
    1: [Alignment.center],
    2: [Alignment.topLeft, Alignment.bottomRight],
    3: [Alignment.topLeft, Alignment.center, Alignment.bottomRight],
    4: [
      Alignment.topLeft,
      Alignment.topRight,
      Alignment.bottomLeft,
      Alignment.bottomRight,
    ],
    5: [
      Alignment.topLeft,
      Alignment.topRight,
      Alignment.center,
      Alignment.bottomLeft,
      Alignment.bottomRight,
    ],
    6: [
      Alignment.topLeft,
      Alignment.topRight,
      Alignment.centerLeft,
      Alignment.centerRight,
      Alignment.bottomLeft,
      Alignment.bottomRight,
    ],
  };

  @override
  Widget build(BuildContext context) {
    final pips = _pipMap[value.clamp(1, 6)] ?? const [Alignment.center];
    final dot = size * 0.14;
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(size * 0.2),
        boxShadow: [
          BoxShadow(
            color: (rolling ? Colors.amberAccent : Colors.black).withValues(
              alpha: 0.35,
            ),
            blurRadius: rolling ? 26 : 16,
            spreadRadius: rolling ? 4 : 0,
            offset: const Offset(0, 8),
          ),
        ],
      ),
      child: Stack(
        children: pips
            .map(
              (alignment) => Align(
                alignment: alignment,
                child: Padding(
                  padding: EdgeInsets.all(size * 0.13),
                  child: Container(
                    width: dot,
                    height: dot,
                    decoration: BoxDecoration(
                      color: value == 1
                          ? const Color(0xFFE23D5A)
                          : const Color(0xFF0B1A28),
                      shape: BoxShape.circle,
                    ),
                  ),
                ),
              ),
            )
            .toList(),
      ),
    );
  }
}

/// 1~100 숫자 뽑기용 큰 숫자 표시.
class _NumberBall extends StatelessWidget {
  const _NumberBall({required this.number, required this.sides});

  final int number;
  final int sides;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: 150,
      height: 150,
      alignment: Alignment.center,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        gradient: const RadialGradient(
          colors: [Color(0xFF1B4152), Color(0xFF0A2130)],
        ),
        border: Border.all(
          color: const Color(0xFF4FD1C5).withValues(alpha: 0.45),
          width: 2,
        ),
        boxShadow: [
          BoxShadow(
            color: const Color(0xFF4FD1C5).withValues(alpha: 0.18),
            blurRadius: 26,
            spreadRadius: 2,
          ),
        ],
      ),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Text(
            '$number',
            style: const TextStyle(
              color: Colors.white,
              fontSize: 52,
              fontWeight: FontWeight.w900,
              height: 1,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            '1 ~ $sides',
            style: const TextStyle(color: Colors.white38, fontSize: 10),
          ),
        ],
      ),
    );
  }
}
