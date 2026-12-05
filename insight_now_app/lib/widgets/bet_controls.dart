import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

/// 서버가 허용하는 1회 베팅의 기술적 상한입니다.
///
/// 실제 상한은 **보유 칩 전액(올인)** 이고, 이 값은 비정상 입력·정수 오버플로를
/// 막는 안전장치입니다(`app/services/arcade_engine.py` 의 `TECHNICAL_MAX_WAGER`).
/// 화면은 `BetRules.max`에 이 값을 넣고, 실제 허용 금액은 보유 칩으로 검증합니다.
const int kTechnicalMaxWager = 1000000;

/// 올인(전액 베팅) 버튼 색 — 불꽃 느낌의 주황빛입니다.
const Color _allInColor = Color(0xFFFF5A3C);

/// 칩(선택 버튼)의 기본 바탕색.
///
/// 예전에는 `Colors.white10` 같은 **반투명** 색을 썼는데, 칩 내부 Material의
/// 기본 바탕이 밝아 반투명 흰색이 거의 흰 바탕으로 보였습니다(흰 글자와 겹쳐
/// 숫자가 사라짐 — 실제 폰 제보). 그래서 다크 배경(#111827 계열) 위에서도
/// 항상 어둡게 보이는 **불투명** 남색을 씁니다.
const Color kChipSurface = Color(0xFF1F2A3B);

/// 고를 수 없는(잔액 부족 등) 칩의 바탕색.
const Color kChipSurfaceDisabled = Color(0xFF161F2C);

/// 칩 테두리 — 어두운 바탕에서도 경계가 보이도록 조금 밝게.
const Color kChipBorder = Color(0x33FFFFFF);

/// 선택된 칩의 바탕색 — 강조색을 어두운 바탕에 **불투명하게** 섞습니다.
///
/// 반투명 강조색을 그대로 쓰면 칩 내부 Material의 밝은 바탕이 비쳐 흰색처럼
/// 보이므로, `alphaBlend`로 미리 섞어 불투명 색을 만듭니다.
Color chipSelectedFill(Color accent, {double amount = 0.22}) =>
    Color.alphaBlend(accent.withValues(alpha: amount), kChipSurface);

/// 1,000 단위 쉼표를 넣은 칩 금액 문구(예: 2500 → '2,500').
String formatChips(int value) {
  final negative = value < 0;
  final digits = value.abs().toString();
  final buffer = StringBuffer();
  for (var i = 0; i < digits.length; i++) {
    if (i > 0 && (digits.length - i) % 3 == 0) buffer.write(',');
    buffer.write(digits[i]);
  }
  return negative ? '-$buffer' : buffer.toString();
}

/// 게임 한 판에 걸 수 있는 베팅 규칙.
///
/// 서버(`app/services/arcade_engine.py`, `app/services/arena.py`)가 정한
/// 최소·최대와 사용자의 보유 칩을 같은 규칙으로 검증합니다. 화면에서 아무리
/// 자유롭게 입력해도 이 범위를 벗어난 값은 서버가 422로 거절하므로,
/// 입력 단계에서 미리 막고 안내합니다.
///
/// 상한(`max`)은 기술적 안전 상한이고, 실제로 걸 수 있는 최대 금액은
/// 보유 칩 전액입니다(올인).
class BetRules {
  const BetRules({required this.min, required this.max});

  final int min;
  final int max;

  /// 보유 칩과 서버 상한 중 작은 값. 이보다 크게는 걸 수 없습니다.
  int capFor(int balance) => math.min(max, math.max(0, balance));

  /// 지금 걸 수 있는 가장 큰 금액(칩이 최소 베팅보다 적으면 0).
  int maxAffordable(int balance) {
    final cap = capFor(balance);
    return cap >= min ? cap : 0;
  }

  /// 검증을 통과하면 null, 아니면 사용자에게 보여 줄 안내 문구.
  String? validate(int value, int balance) {
    if (value < min) {
      return '최소 $min칩부터 베팅할 수 있습니다.';
    }
    if (value > max) {
      return '한 번에 최대 ${formatChips(max)}칩까지 베팅할 수 있습니다.';
    }
    if (value > balance) {
      return '보유 칩(${formatChips(balance)}칩)보다 많이 걸 수 없습니다.';
    }
    return null;
  }

  bool allows(int value, int balance) => validate(value, balance) == null;

  /// 값을 최소~상한 안으로 끌어옵니다.
  int clamp(int value, int balance) {
    final upper = math.max(min, capFor(balance));
    return value.clamp(min, upper);
  }

  /// 절반 베팅(최소 베팅 아래로는 내려가지 않습니다).
  int half(int value) => math.max(min, value ~/ 2);

  /// 전액 베팅(올인). 보유 칩 전액, 기술 상한을 넘을 때만 상한까지 겁니다.
  /// 보유 칩이 최소 베팅보다 적으면 0(걸 수 없음)을 돌려줍니다.
  int allIn(int balance) {
    final amount = capFor(balance);
    return amount >= min ? amount : 0;
  }
}

/// 연속 자동 플레이 한 세션의 진행 상태.
///
/// 화면마다 반복문을 따로 쓰면 "몇 회 남았는지 · 칩이 떨어졌는지 · 사용자가
/// 멈췄는지" 판단이 조금씩 달라집니다. 한 곳에서 계산해 어느 게임이든 같은
/// 규칙(선택한 횟수만큼, 칩이 모자라면 자동 중지)으로 멈추게 합니다.
class AutoPlayRun {
  AutoPlayRun({required this.rounds, required this.wager})
    : assert(rounds > 0, '반복 횟수는 1회 이상이어야 합니다.'),
      assert(wager > 0, '베팅은 1칩 이상이어야 합니다.');

  final int rounds;
  final int wager;

  int _completed = 0;
  bool _stopped = false;
  int? _stopBalance;

  int get completed => _completed;
  bool get stopped => _stopped;
  bool get done => _completed >= rounds;
  int get remaining => math.max(0, rounds - _completed);

  /// 아직 시작할 수 있는 상태인지(중지·완료 아님).
  bool get active => !_stopped && !done;

  /// 다음 판을 실제로 걸 수 있는지. 칩이 모자라면 세션을 종료합니다.
  bool canPlay(int balance) {
    if (!active) return false;
    if (balance < wager) {
      _stopped = true;
      _stopBalance = balance;
      return false;
    }
    return true;
  }

  void tick() {
    if (done) return;
    _completed += 1;
  }

  void stop() {
    _stopped = true;
  }

  /// 연속 플레이가 끝난 이유를 한 줄로 돌려줍니다.
  String finishMessage(int balance) {
    if (balance < wager || (_stopBalance != null && _stopBalance! < wager)) {
      return '칩이 부족해 연속 플레이를 멈췄습니다. ($_completed/$rounds회)';
    }
    if (_stopped) {
      return '연속 플레이를 멈췄습니다. ($_completed/$rounds회)';
    }
    return '연속 플레이 $rounds회를 마쳤습니다.';
  }
}

/// 베팅 금액 입력 패널 — 빠른 프리셋 + 직접 입력 + 절반/최대.
///
/// 프리셋만 있으면 7칩·15칩처럼 원하는 금액을 걸 수 없고, 직접 입력만 있으면
/// 매번 키보드를 띄워야 합니다. 둘을 한 줄에 놓아 한 손으로 바로 고르게 합니다.
class BetAmountPanel extends StatefulWidget {
  const BetAmountPanel({
    super.key,
    required this.rules,
    required this.balance,
    required this.wager,
    required this.onChanged,
    this.presets = const <int>[1, 5, 10, 20],
    this.accent = const Color(0xFFC084FC),
    this.enabled = true,
    this.title = '베팅 칩',
  });

  final BetRules rules;
  final int balance;
  final int wager;
  final ValueChanged<int> onChanged;
  final List<int> presets;
  final Color accent;
  final bool enabled;
  final String title;

  @override
  State<BetAmountPanel> createState() => _BetAmountPanelState();
}

class _BetAmountPanelState extends State<BetAmountPanel> {
  late final TextEditingController _controller;
  String? _error;

  @override
  void initState() {
    super.initState();
    _controller = TextEditingController(text: '${widget.wager}');
  }

  @override
  void didUpdateWidget(covariant BetAmountPanel oldWidget) {
    super.didUpdateWidget(oldWidget);
    final typed = int.tryParse(_controller.text.trim());
    if (typed != widget.wager) {
      _controller.text = '${widget.wager}';
      _controller.selection = TextSelection.collapsed(
        offset: _controller.text.length,
      );
    }
    if (oldWidget.balance != widget.balance) {
      _error = widget.rules.validate(widget.wager, widget.balance);
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _apply(int value) {
    final clamped = widget.rules.clamp(value, widget.balance);
    setState(() => _error = null);
    if (clamped != widget.wager) {
      widget.onChanged(clamped);
    } else if (_controller.text != '$clamped') {
      _controller.text = '$clamped';
    }
  }

  void _handleText(String raw) {
    final value = int.tryParse(raw.trim());
    if (value == null) {
      setState(() => _error = '숫자로 입력해 주세요.');
      return;
    }
    final error = widget.rules.validate(value, widget.balance);
    setState(() => _error = error);
    if (error == null && value != widget.wager) {
      widget.onChanged(value);
    }
  }

  int get _current => int.tryParse(_controller.text.trim()) ?? widget.wager;

  @override
  Widget build(BuildContext context) {
    final rules = widget.rules;
    final hint =
        '최소 ${rules.min}칩 · 보유 ${formatChips(widget.balance)}칩까지';
    final maxBet = rules.maxAffordable(widget.balance);
    final allInBet = rules.allIn(widget.balance);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Text(
              widget.title,
              style: const TextStyle(
                color: Colors.white70,
                fontWeight: FontWeight.w800,
                fontSize: 12,
              ),
            ),
            const Spacer(),
            Text(
              hint,
              style: const TextStyle(color: Colors.white38, fontSize: 10),
            ),
          ],
        ),
        const SizedBox(height: 6),
        Wrap(
          spacing: 6,
          runSpacing: 6,
          children: widget.presets.map((amount) {
            final selected = widget.wager == amount;
            final affordable = rules.allows(amount, widget.balance);
            return ChoiceChip(
              label: Text(
                // 베팅 단위는 게임 칩입니다(P가 아니라 칩).
                '${formatChips(amount)}칩',
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w900,
                  color: selected
                      ? const Color(0xFF101C2C)
                      : affordable
                      ? Colors.white
                      : Colors.white38,
                ),
              ),
              selected: selected,
              onSelected: widget.enabled && affordable
                  ? (_) {
                      HapticFeedback.selectionClick();
                      _apply(amount);
                    }
                  : null,
              selectedColor: widget.accent,
              backgroundColor: kChipSurface,
              disabledColor: kChipSurfaceDisabled,
              side: BorderSide(
                color: selected ? widget.accent : kChipBorder,
              ),
              showCheckmark: true,
              checkmarkColor: const Color(0xFF101C2C),
              visualDensity: VisualDensity.compact,
              materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
            );
          }).toList(),
        ),
        const SizedBox(height: 6),
        Row(
          children: [
            _StepButton(
              icon: Icons.remove_rounded,
              enabled: widget.enabled,
              onTap: () => _apply(_current - 1),
            ),
            const SizedBox(width: 6),
            Expanded(
              child: SizedBox(
                height: 44,
                child: TextField(
                  key: const ValueKey('bet-amount-field'),
                  controller: _controller,
                  enabled: widget.enabled,
                  keyboardType: TextInputType.number,
                  textAlign: TextAlign.center,
                  textInputAction: TextInputAction.done,
                  style: TextStyle(
                    color: widget.accent,
                    fontSize: 18,
                    fontWeight: FontWeight.w900,
                  ),
                  inputFormatters: [
                    FilteringTextInputFormatter.digitsOnly,
                    // 기술 상한 1,000,000(7자리)까지 입력할 수 있습니다.
                    LengthLimitingTextInputFormatter(7),
                  ],
                  onChanged: _handleText,
                  onSubmitted: (raw) {
                    final value = int.tryParse(raw.trim());
                    if (value != null) _apply(value);
                  },
                  decoration: InputDecoration(
                    isDense: true,
                    contentPadding: const EdgeInsets.symmetric(vertical: 10),
                    hintText: '금액',
                    hintStyle: const TextStyle(
                      color: Colors.white24,
                      fontSize: 13,
                      fontWeight: FontWeight.w700,
                    ),
                    suffixText: '칩',
                    suffixStyle: const TextStyle(
                      color: Colors.white38,
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                    ),
                    filled: true,
                    fillColor: Colors.black.withValues(alpha: 0.22),
                    enabledBorder: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(12),
                      borderSide: BorderSide(
                        color: _error == null
                            ? Colors.white12
                            : const Color(0xFFFB7185),
                      ),
                    ),
                    focusedBorder: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(12),
                      borderSide: BorderSide(color: widget.accent, width: 1.6),
                    ),
                    disabledBorder: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(12),
                      borderSide: const BorderSide(color: Colors.white10),
                    ),
                  ),
                ),
              ),
            ),
            const SizedBox(width: 6),
            _StepButton(
              icon: Icons.add_rounded,
              enabled: widget.enabled,
              onTap: () => _apply(_current + 1),
            ),
          ],
        ),
        const SizedBox(height: 6),
        Row(
          children: [
            Expanded(
              child: _QuickButton(
                label: '절반',
                enabled: widget.enabled && widget.wager > rules.min,
                onTap: () => _apply(rules.half(widget.wager)),
              ),
            ),
            const SizedBox(width: 6),
            Expanded(
              child: _QuickButton(
                label: '최대',
                enabled: widget.enabled && maxBet > 0 && widget.wager != maxBet,
                onTap: () => _apply(maxBet),
                accent: widget.accent,
              ),
            ),
            const SizedBox(width: 6),
            Expanded(
              child: _QuickButton(
                label: '🔥 올인',
                enabled:
                    widget.enabled && allInBet > 0 && widget.wager != allInBet,
                onTap: () {
                  HapticFeedback.heavyImpact();
                  _apply(allInBet);
                },
                accent: _allInColor,
                filled: true,
              ),
            ),
          ],
        ),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.only(top: 5, left: 2),
            child: Text(
              _error!,
              style: const TextStyle(
                color: Color(0xFFFB7185),
                fontSize: 10.5,
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
      ],
    );
  }
}

class _StepButton extends StatelessWidget {
  const _StepButton({
    required this.icon,
    required this.enabled,
    required this.onTap,
  });

  final IconData icon;
  final bool enabled;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: 38,
      height: 44,
      child: OutlinedButton(
        key: ValueKey('bet-step-$icon'),
        onPressed: enabled ? onTap : null,
        style: OutlinedButton.styleFrom(
          padding: EdgeInsets.zero,
          foregroundColor: Colors.white70,
          side: const BorderSide(color: Colors.white12),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
        ),
        child: Icon(icon, size: 18),
      ),
    );
  }
}

class _QuickButton extends StatelessWidget {
  const _QuickButton({
    required this.label,
    required this.enabled,
    required this.onTap,
    this.accent = Colors.white70,
    this.filled = false,
  });

  final String label;
  final bool enabled;
  final VoidCallback onTap;
  final Color accent;
  final bool filled;

  @override
  Widget build(BuildContext context) {
    final key = ValueKey('bet-quick-$label');
    if (filled) {
      return SizedBox(
        height: 44,
        child: FilledButton(
          key: key,
          onPressed: enabled ? onTap : null,
          style: FilledButton.styleFrom(
            padding: const EdgeInsets.symmetric(horizontal: 8),
            backgroundColor: accent,
            foregroundColor: const Color(0xFF1A0B06),
            disabledBackgroundColor: Colors.white.withValues(alpha: 0.06),
            disabledForegroundColor: Colors.white30,
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(12),
            ),
          ),
          child: Text(
            label,
            style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w900),
          ),
        ),
      );
    }
    return SizedBox(
      height: 44,
      child: OutlinedButton(
        key: key,
        onPressed: enabled ? onTap : null,
        style: OutlinedButton.styleFrom(
          padding: const EdgeInsets.symmetric(horizontal: 10),
          foregroundColor: accent,
          disabledForegroundColor: Colors.white24,
          side: BorderSide(
            color: enabled
                ? accent.withValues(alpha: 0.45)
                : Colors.white12,
          ),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
        ),
        child: Text(
          label,
          style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w800),
        ),
      ),
    );
  }
}

/// 단판 / 연속 자동 선택과 반복 횟수.
class PlayModeSelector extends StatelessWidget {
  const PlayModeSelector({
    super.key,
    required this.auto,
    required this.rounds,
    required this.onAutoChanged,
    required this.onRoundsChanged,
    this.enabled = true,
    this.options = const <int>[5, 10, 20],
    this.accent = const Color(0xFFC084FC),
    this.maxRounds = 100,
    this.roundsFieldKey,
  });

  final bool auto;
  final int rounds;
  final ValueChanged<bool> onAutoChanged;
  final ValueChanged<int> onRoundsChanged;
  final bool enabled;
  final List<int> options;
  final Color accent;
  final int maxRounds;
  final Key? roundsFieldKey;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            const Text(
              '플레이 모드',
              style: TextStyle(
                color: Colors.white70,
                fontWeight: FontWeight.w800,
                fontSize: 12,
              ),
            ),
            const SizedBox(width: 8),
            ChoiceChip(
              label: const Text('단판'),
              selected: !auto,
              onSelected: enabled
                  ? (_) {
                      HapticFeedback.selectionClick();
                      onAutoChanged(false);
                    }
                  : null,
              selectedColor: chipSelectedFill(const Color(0xFF4FD1C5)),
              backgroundColor: kChipSurface,
              disabledColor: kChipSurfaceDisabled,
              labelStyle: TextStyle(
                color: !auto ? const Color(0xFF4FD1C5) : Colors.white70,
                fontWeight: FontWeight.w800,
                fontSize: 12,
              ),
              side: const BorderSide(color: kChipBorder),
              visualDensity: VisualDensity.compact,
              materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
            ),
            const SizedBox(width: 7),
            ChoiceChip(
              label: const Text('연속 자동'),
              selected: auto,
              onSelected: enabled
                  ? (_) {
                      HapticFeedback.selectionClick();
                      onAutoChanged(true);
                    }
                  : null,
              selectedColor: chipSelectedFill(accent, amount: 0.3),
              backgroundColor: kChipSurface,
              disabledColor: kChipSurfaceDisabled,
              labelStyle: TextStyle(
                color: auto ? accent : Colors.white70,
                fontWeight: FontWeight.w800,
                fontSize: 12,
              ),
              side: const BorderSide(color: kChipBorder),
              visualDensity: VisualDensity.compact,
              materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
            ),
          ],
        ),
        if (auto) ...[
          const SizedBox(height: 6),
          Row(
            children: [
              const Text(
                '반복',
                style: TextStyle(color: Colors.white54, fontSize: 11),
              ),
              const SizedBox(width: 8),
              ...options.map((count) {
                final selected = rounds == count;
                return Padding(
                  padding: const EdgeInsets.only(right: 6),
                  child: ChoiceChip(
                    label: Text(
                      '$count회',
                      style: TextStyle(
                        fontSize: 11.5,
                        fontWeight: FontWeight.w800,
                        color: selected ? const Color(0xFF101C2C) : Colors.white70,
                      ),
                    ),
                    selected: selected,
                    onSelected: enabled
                        ? (_) {
                            HapticFeedback.selectionClick();
                            onRoundsChanged(count);
                          }
                        : null,
                    selectedColor: accent,
                    backgroundColor: kChipSurface,
                    disabledColor: kChipSurfaceDisabled,
                    side: const BorderSide(color: kChipBorder),
                    checkmarkColor: const Color(0xFF101C2C),
                    visualDensity: VisualDensity.compact,
                    materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
                  ),
                );
              }),
              const SizedBox(width: 2),
              Expanded(
                child: SizedBox(
                  height: 36,
                  child: _RoundsField(
                    fieldKey: roundsFieldKey,
                    rounds: rounds,
                    maxRounds: maxRounds,
                    enabled: enabled,
                    accent: accent,
                    onChanged: onRoundsChanged,
                  ),
                ),
              ),
            ],
          ),
        ],
      ],
    );
  }
}

/// 직접 반복 횟수 입력(선택한 프리셋과 다른 값일 때만 글자를 채웁니다).
class _RoundsField extends StatefulWidget {
  const _RoundsField({
    required this.rounds,
    required this.maxRounds,
    required this.enabled,
    required this.accent,
    required this.onChanged,
    this.fieldKey,
  });

  final int rounds;
  final int maxRounds;
  final bool enabled;
  final Color accent;
  final ValueChanged<int> onChanged;
  final Key? fieldKey;

  @override
  State<_RoundsField> createState() => _RoundsFieldState();
}

class _RoundsFieldState extends State<_RoundsField> {
  late final TextEditingController _controller;
  String? _error;

  @override
  void initState() {
    super.initState();
    _controller = TextEditingController(text: '${widget.rounds}');
  }

  @override
  void didUpdateWidget(covariant _RoundsField oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (int.tryParse(_controller.text.trim()) != widget.rounds) {
      _controller.text = '${widget.rounds}';
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _handle(String raw) {
    final value = int.tryParse(raw.trim());
    if (value == null || value < 1) {
      setState(() => _error = '1회 이상');
      return;
    }
    if (value > widget.maxRounds) {
      setState(() => _error = '최대 ${widget.maxRounds}회');
      return;
    }
    setState(() => _error = null);
    if (value != widget.rounds) widget.onChanged(value);
  }

  @override
  Widget build(BuildContext context) {
    return TextField(
      key: widget.fieldKey,
      controller: _controller,
      enabled: widget.enabled,
      keyboardType: TextInputType.number,
      textAlign: TextAlign.center,
      style: TextStyle(
        color: widget.accent,
        fontSize: 13,
        fontWeight: FontWeight.w900,
      ),
      inputFormatters: [
        FilteringTextInputFormatter.digitsOnly,
        LengthLimitingTextInputFormatter(3),
      ],
      onChanged: _handle,
      decoration: InputDecoration(
        isDense: true,
        contentPadding: const EdgeInsets.symmetric(vertical: 8),
        hintText: '직접',
        hintStyle: const TextStyle(color: Colors.white24, fontSize: 11),
        suffixText: _error ?? '회',
        suffixStyle: TextStyle(
          color: _error == null ? Colors.white38 : const Color(0xFFFB7185),
          fontSize: 10.5,
          fontWeight: FontWeight.w700,
        ),
        filled: true,
        fillColor: Colors.black.withValues(alpha: 0.22),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: const BorderSide(color: Colors.white12),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: const BorderSide(color: Colors.white12),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: BorderSide(color: widget.accent),
        ),
      ),
    );
  }
}

/// 연출 스킵 스위치 — 회전·낙하·카드 공개 연출을 건너뛰고 결과를 바로 보여 줍니다.
class SkipToggle extends StatelessWidget {
  const SkipToggle({
    super.key,
    required this.value,
    required this.onChanged,
    this.enabled = true,
    this.accent = const Color(0xFFF6C85F),
    this.label = '연출 스킵 · 결과 바로 보기',
  });

  final bool value;
  final ValueChanged<bool> onChanged;
  final bool enabled;
  final Color accent;
  final String label;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      key: const ValueKey('skip-toggle'),
      onTap: enabled ? () => onChanged(!value) : null,
      borderRadius: BorderRadius.circular(12),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
        decoration: BoxDecoration(
          color: value
              ? accent.withValues(alpha: 0.14)
              : Colors.white.withValues(alpha: 0.04),
          borderRadius: BorderRadius.circular(12),
          border: Border.all(
            color: value ? accent.withValues(alpha: 0.5) : Colors.white12,
          ),
        ),
        child: Row(
          children: [
            Icon(
              value ? Icons.bolt_rounded : Icons.bolt_outlined,
              size: 16,
              color: value ? accent : Colors.white38,
            ),
            const SizedBox(width: 6),
            Expanded(
              child: Text(
                label,
                style: TextStyle(
                  color: value ? accent : Colors.white54,
                  fontSize: 11,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
            Switch.adaptive(
              value: value,
              onChanged: enabled ? onChanged : null,
              activeThumbColor: accent,
              materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
            ),
          ],
        ),
      ),
    );
  }
}
