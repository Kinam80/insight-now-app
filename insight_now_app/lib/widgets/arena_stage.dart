import 'package:flutter/material.dart';

import 'arena_daily.dart';
import 'arena_sprites.dart';

/// 스테이지 한 층의 표시용 데이터(서버 `stage_dashboard`의 `current`/`next_boss`).
class ArenaStageInfo {
  const ArenaStageInfo({
    required this.stage,
    required this.name,
    required this.emoji,
    required this.zoneIndex,
    required this.isBoss,
    required this.zoneName,
    required this.zoneEmoji,
    required this.description,
    required this.winChance,
    required this.winPayoutMultiplier,
    required this.expectedWinChips,
    required this.expectedDoubleChips,
    required this.cleared,
    required this.playable,
    required this.firstClear,
    required this.stats,
  });

  final int stage;
  final String name;
  final String emoji;
  final int zoneIndex;
  final bool isBoss;
  final String zoneName;
  final String zoneEmoji;
  final String description;
  final double winChance;
  final double winPayoutMultiplier;
  final int expectedWinChips;
  final int expectedDoubleChips;
  final bool cleared;
  final bool playable;
  final bool firstClear;
  final Map<String, dynamic> stats;

  static ArenaStageInfo? fromJson(dynamic raw) {
    if (raw is! Map) return null;
    final map = Map<String, dynamic>.from(raw);
    int intOf(dynamic value, [int fallback = 0]) {
      if (value is num) return value.toInt();
      if (value is String) return int.tryParse(value) ?? fallback;
      return fallback;
    }

    double doubleOf(dynamic value) {
      if (value is num) return value.toDouble();
      if (value is String) return double.tryParse(value) ?? 0;
      return 0;
    }

    final stats = map['stats'] is Map
        ? Map<String, dynamic>.from(map['stats'] as Map)
        : <String, dynamic>{};
    final stage = intOf(map['stage']);
    return ArenaStageInfo(
      stage: stage,
      name: (map['name'] ?? '').toString(),
      emoji: (map['emoji'] ?? '⚔️').toString(),
      zoneIndex: intOf(map['zone_index'], ((stage - 1) ~/ 10) % 10 + 1),
      isBoss: map['is_boss'] == true,
      zoneName: (map['zone_name'] ?? '').toString(),
      zoneEmoji: (map['zone_emoji'] ?? '🗺️').toString(),
      description: (map['description'] ?? '').toString(),
      winChance: doubleOf(map['win_chance']),
      winPayoutMultiplier: doubleOf(map['win_payout_multiplier']),
      expectedWinChips: intOf(map['expected_win_chips']),
      expectedDoubleChips: intOf(map['expected_double_chips']),
      cleared: map['cleared'] == true,
      playable: map['playable'] == true,
      firstClear: map['first_clear'] == true,
      stats: stats,
    );
  }

  String get statsLine {
    int value(String key) {
      final raw = stats[key];
      if (raw is num) return raw.toInt();
      return int.tryParse('$raw') ?? 0;
    }

    return '공격 ${value('attack')} · 방어 ${value('defense')} · '
        '체력 ${value('hp')} · 치명 ${value('crit')}%';
  }
}

/// 스테이지 구역 하나(10층 묶음).
class ArenaZone {
  const ArenaZone({
    required this.index,
    required this.name,
    required this.emoji,
    required this.fromStage,
    required this.toStage,
    required this.bossStage,
    required this.bossName,
    required this.bossEmoji,
    required this.description,
  });

  final int index;
  final String name;
  final String emoji;
  final int fromStage;
  final int toStage;
  final int bossStage;
  final String bossName;
  final String bossEmoji;
  final String description;

  static List<ArenaZone> listFrom(dynamic raw) {
    if (raw is! List) return const [];
    final zones = <ArenaZone>[];
    for (final entry in raw) {
      if (entry is! Map) continue;
      final map = Map<String, dynamic>.from(entry);
      int intOf(dynamic value, [int fallback = 0]) {
        if (value is num) return value.toInt();
        if (value is String) return int.tryParse(value) ?? fallback;
        return fallback;
      }

      final boss = map['boss'] is Map
          ? Map<String, dynamic>.from(map['boss'] as Map)
          : <String, dynamic>{};
      zones.add(
        ArenaZone(
          index: intOf(map['index']),
          name: (map['name'] ?? '').toString(),
          emoji: (map['emoji'] ?? '🗺️').toString(),
          fromStage: intOf(map['from_stage']),
          toStage: intOf(map['to_stage']),
          bossStage: intOf(boss['stage'], intOf(map['to_stage'])),
          bossName: (boss['name'] ?? '').toString(),
          bossEmoji: (boss['emoji'] ?? '👑').toString(),
          description: (map['description'] ?? '').toString(),
        ),
      );
    }
    return zones;
  }

  int clearedFloors(int highest) {
    final cleared = highest - fromStage + 1;
    if (cleared < 0) return 0;
    return cleared > (toStage - fromStage + 1) ? (toStage - fromStage + 1) : cleared;
  }

  bool contains(int stage) => stage >= fromStage && stage <= toStage;
}

/// 지금 도전할 층을 크게 보여 주는 카드(+ 도전 버튼).
class ArenaStageCard extends StatelessWidget {
  const ArenaStageCard({
    super.key,
    required this.info,
    required this.highestCleared,
    required this.wager,
    required this.busy,
    required this.onChallenge,
    this.onReplay,
  });

  final ArenaStageInfo info;
  final int highestCleared;
  final int wager;
  final bool busy;
  final VoidCallback? onChallenge;
  final VoidCallback? onReplay;

  @override
  Widget build(BuildContext context) {
    final accent = info.isBoss ? ArenaPalette.rose : ArenaPalette.gold;
    return Container(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 14),
      decoration: BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [
            accent.withValues(alpha: 0.18),
            const Color(0xFF071A26),
          ],
        ),
        borderRadius: BorderRadius.circular(22),
        border: Border.all(color: accent.withValues(alpha: 0.45)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              ArenaMonsterSprite(
                stage: info.stage,
                height: 40,
                width: 40,
                idlePhase: 0.3,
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
                            '${info.stage}층',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              color: accent,
                              fontSize: 20,
                              fontWeight: FontWeight.w900,
                            ),
                          ),
                        ),
                        if (info.isBoss || info.firstClear) ...[
                          const SizedBox(width: 6),
                          Flexible(
                            child: Wrap(
                              spacing: 6,
                              runSpacing: 2,
                              crossAxisAlignment: WrapCrossAlignment.center,
                              children: [
                                if (info.isBoss) _badge('BOSS', ArenaPalette.rose, 0.2),
                                if (info.firstClear) _badge('첫 도전', ArenaPalette.mint, 0.18),
                              ],
                            ),
                          ),
                        ],
                      ],
                    ),
                    Text(
                      '${info.zoneEmoji} ${info.zoneName}',
                      style: const TextStyle(color: Colors.white54, fontSize: 10.5),
                    ),
                  ],
                ),
              ),
              Text(
                '최고 $highestCleared층',
                style: const TextStyle(
                  color: Colors.white38,
                  fontSize: 10,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          Text(
            info.name,
            style: const TextStyle(
              color: Colors.white,
              fontSize: 15,
              fontWeight: FontWeight.w900,
            ),
          ),
          const SizedBox(height: 3),
          Text(
            info.statsLine,
            style: const TextStyle(color: Colors.white54, fontSize: 10.5),
          ),
          const SizedBox(height: 10),
          Row(
            children: [
              _metric('예상 승률', '${(info.winChance * 100).toStringAsFixed(0)}%'),
              _metric('승리 배율', '${info.winPayoutMultiplier.toStringAsFixed(2)}배'),
              _metric('예상 보상', '${info.expectedWinChips}칩'),
              _metric('2배 보상', '${info.expectedDoubleChips}칩', color: ArenaPalette.mint),
            ],
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              if (onReplay != null) ...[
                Expanded(
                  child: SizedBox(
                    height: 40,
                    child: OutlinedButton(
                      onPressed: busy ? null : onReplay,
                      style: OutlinedButton.styleFrom(
                        foregroundColor: Colors.white70,
                        side: BorderSide(color: Colors.white.withValues(alpha: 0.25)),
                        shape: RoundedRectangleBorder(
                          borderRadius: BorderRadius.circular(12),
                        ),
                      ),
                      child: const Text(
                        '이전 층',
                        style: TextStyle(fontSize: 12, fontWeight: FontWeight.w800),
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 8),
              ],
              Expanded(
                flex: 2,
                child: SizedBox(
                  height: 40,
                  child: ElevatedButton(
                    onPressed: busy || !info.playable ? null : onChallenge,
                    style: ElevatedButton.styleFrom(
                      backgroundColor: accent.withValues(alpha: 0.24),
                      foregroundColor: accent,
                      elevation: 0,
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(12),
                      ),
                    ),
                    child: Text(
                      '$wager칩으로 ${info.stage}층 도전',
                      style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w900),
                    ),
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Text(
            '승리는 게임 칩으로 정산되고, 광고를 보면 승리 보상을 한 번 더(2배) 받을 수 있습니다. '
            '도전 1회마다 하루 도전권 1장을 사용합니다(남은 횟수는 대전 탭의 배지와 같습니다).',
            style: const TextStyle(color: Colors.white38, fontSize: 9.5, height: 1.5),
          ),
        ],
      ),
    );
  }

  Widget _badge(String text, Color color, double backgroundAlpha) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
      decoration: BoxDecoration(
        color: color.withValues(alpha: backgroundAlpha),
        borderRadius: BorderRadius.circular(7),
      ),
      child: Text(
        text,
        style: TextStyle(
          color: color,
          fontSize: 9,
          fontWeight: FontWeight.w900,
          letterSpacing: text == 'BOSS' ? 0.5 : 0,
        ),
      ),
    );
  }

  Widget _metric(String label, String value, {Color color = Colors.white}) {
    return Expanded(
      child: Column(
        children: [
          Text(
            value,
            style: TextStyle(color: color, fontSize: 12.5, fontWeight: FontWeight.w900),
          ),
          const SizedBox(height: 1),
          Text(label, style: const TextStyle(color: Colors.white38, fontSize: 9)),
        ],
      ),
    );
  }
}

/// 구역(10층) 사다리 — 구역별 클리어 층 수와 보스를 보여 주고, 층을 눌러 재도전합니다.
class ArenaZoneLadder extends StatelessWidget {
  const ArenaZoneLadder({
    super.key,
    required this.zones,
    required this.highestCleared,
    required this.currentStage,
    required this.busy,
    required this.onPickStage,
  });

  final List<ArenaZone> zones;
  final int highestCleared;
  final int currentStage;
  final bool busy;
  final ValueChanged<int> onPickStage;

  @override
  Widget build(BuildContext context) {
    return Column(
      children: zones.map((zone) {
        final cleared = zone.clearedFloors(highestCleared);
        final active = zone.contains(currentStage);
        final done = cleared >= (zone.toStage - zone.fromStage + 1);
        final accent = done
            ? ArenaPalette.mint
            : active
            ? ArenaPalette.gold
            : Colors.white24;
        return Container(
          margin: const EdgeInsets.only(bottom: 8),
          padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
          decoration: BoxDecoration(
            color: active
                ? ArenaPalette.gold.withValues(alpha: 0.08)
                : Colors.white.withValues(alpha: 0.03),
            borderRadius: BorderRadius.circular(14),
            border: Border.all(color: accent.withValues(alpha: active ? 0.45 : 0.2)),
          ),
          child: Column(
            children: [
              Row(
                children: [
                  Text(zone.emoji, style: const TextStyle(fontSize: 16)),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          '${zone.index}구역 · ${zone.name}',
                          style: TextStyle(
                            color: Colors.white,
                            fontSize: 12,
                            fontWeight: active ? FontWeight.w900 : FontWeight.w700,
                          ),
                        ),
                        Text(
                          '${zone.fromStage}~${zone.toStage}층 · '
                          '${zone.bossEmoji} ${zone.bossName}',
                          style: const TextStyle(color: Colors.white38, fontSize: 9.5),
                        ),
                      ],
                    ),
                  ),
                  Text(
                    '$cleared/10',
                    style: TextStyle(
                      color: accent,
                      fontSize: 11,
                      fontWeight: FontWeight.w900,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 8),
              Row(
                children: List.generate(10, (index) {
                  final stage = zone.fromStage + index;
                  final isBoss = stage == zone.bossStage;
                  final isCleared = stage <= highestCleared;
                  final isCurrent = stage == currentStage;
                  final playable = stage <= highestCleared + 1;
                  return Expanded(
                    child: Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 1.5),
                      child: InkWell(
                        borderRadius: BorderRadius.circular(6),
                        onTap: busy || !playable ? null : () => onPickStage(stage),
                        child: Container(
                          height: isBoss ? 26 : 22,
                          alignment: Alignment.center,
                          decoration: BoxDecoration(
                            color: isCleared
                                ? ArenaPalette.mint.withValues(alpha: 0.22)
                                : isCurrent
                                ? ArenaPalette.gold.withValues(alpha: 0.28)
                                : Colors.white.withValues(alpha: 0.05),
                            borderRadius: BorderRadius.circular(6),
                            border: Border.all(
                              color: isCurrent
                                  ? ArenaPalette.gold.withValues(alpha: 0.8)
                                  : Colors.transparent,
                            ),
                          ),
                          child: isBoss
                              ? Padding(
                                  padding: const EdgeInsets.all(2),
                                  child: Opacity(
                                    opacity: playable ? 1 : 0.45,
                                    child: ArenaMonsterSprite(
                                      stage: stage,
                                      height: 20,
                                      width: 20,
                                      showAura: false,
                                    ),
                                  ),
                                )
                              : Text(
                                  '$stage',
                                  style: TextStyle(
                                    color: isCleared
                                        ? ArenaPalette.mint
                                        : playable
                                        ? Colors.white70
                                        : Colors.white24,
                                    fontSize: 8.5,
                                    fontWeight: FontWeight.w800,
                                  ),
                                ),
                        ),
                      ),
                    ),
                  );
                }),
              ),
            ],
          ),
        );
      }).toList(),
    );
  }
}
