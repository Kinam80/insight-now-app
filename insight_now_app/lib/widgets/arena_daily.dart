import 'package:flutter/material.dart';

import '../theme/app_theme.dart';
import 'arena_art.dart';

/// 어두운 전투 무대(스프라이트 위 HUD·밤하늘 캔버스)에서 쓰는 색.
///
/// 라이트 테마 화면의 카드에서는 [ArenaInk]를 씁니다. 파스텔 값은 어두운
/// 배경 위에서만 대비가 맞습니다.
class ArenaPalette {
  const ArenaPalette._();
  static const surface = Color(0xFF0D1F30);
  static const card = Color(0xFF102B3A);
  static const gold = Color(0xFFF6C85F);
  static const mint = Color(0xFF4FD1C5);
  static const rose = Color(0xFFFB7185);
  static const violet = Color(0xFFC084FC);
  static const blue = Color(0xFF60A5FA);
}

/// 라이트 테마(흰 카드·오프화이트 바탕) 위에서 쓰는 색.
///
/// 예전에는 어두운 테마 기준의 파스텔·흰 글자를 그대로 써서 흰 카드 위에
/// 글자가 보이지 않았습니다. 앱 공통 토큰을 그대로 받아 대비를 보장합니다.
class ArenaInk {
  const ArenaInk._();
  static const ink = AppColors.ink;
  static const ink2 = AppColors.ink2;
  static const ink3 = AppColors.ink3;
  static const gold = AppColors.amber;
  static const mint = AppColors.teal;
  static const rose = AppColors.rose;
  static const violet = AppColors.violet;
  static const blue = AppColors.sky;
  static const line = AppColors.border;
  static const fill = AppColors.surfaceAlt;
  static const sunk = AppColors.surfaceSunken;
}

/// 서버가 내려 주는 "오늘 남은 아레나 도전 횟수" 상태.
///
/// `GET /api/chat/community/arena/me` · `/arena/character` · `/arena/bots`의
/// `daily` 블록을 그대로 읽습니다. 서버가 기준이므로 앱에서는 계산만 합니다.
class ArenaDailyQuota {
  const ArenaDailyQuota({
    required this.used,
    required this.limit,
    required this.remaining,
    required this.freePerDay,
    required this.refillAmount,
    required this.refillsToday,
    required this.refillDailyMax,
    required this.refillCooldown,
    required this.refillAvailable,
  });

  final int used;
  final int limit;
  final int remaining;
  final int freePerDay;
  final int refillAmount;
  final int refillsToday;
  final int refillDailyMax;
  final int refillCooldown;
  final bool refillAvailable;

  /// 서버 응답을 아직 못 받았을 때 보여 줄 기본값(무료 10회).
  static const fallback = ArenaDailyQuota(
    used: 0,
    limit: 10,
    remaining: 10,
    freePerDay: 10,
    refillAmount: 5,
    refillsToday: 0,
    refillDailyMax: 5,
    refillCooldown: 0,
    refillAvailable: true,
  );

  factory ArenaDailyQuota.fromJson(Map<String, dynamic>? json) {
    if (json == null) return fallback;
    int read(String key, int fallbackValue) {
      final value = json[key];
      if (value is int) return value;
      if (value is num) return value.toInt();
      if (value is String) return int.tryParse(value) ?? fallbackValue;
      return fallbackValue;
    }

    return ArenaDailyQuota(
      used: read('daily_battles_used', 0),
      limit: read('daily_battles_limit', 10),
      remaining: read('daily_battles_remaining', 10),
      freePerDay: read('free_battles_per_day', 10),
      refillAmount: read('ad_refill_amount', 5),
      refillsToday: read('ad_refills_today', 0),
      refillDailyMax: read('ad_refill_daily_max', 5),
      refillCooldown: read('ad_refill_cooldown_seconds', 0),
      refillAvailable: json['ad_refill_available'] == true,
    );
  }

  bool get exhausted => remaining <= 0;

  bool get refillMaxed => refillsToday >= refillDailyMax;

  String get badgeLabel => '⚡ 오늘 남은 도전 $remaining / $limit회';

  String get refillLabel => '📺 광고 보고 도전권 +$refillAmount회 받기';

  String get refillCountLabel => '광고 충전 $refillsToday/$refillDailyMax회';

  /// 대전 탭 상단 배지 아래에 붙는 짧은 안내.
  String get hint {
    if (exhausted) {
      return refillMaxed
          ? '오늘 도전권을 모두 사용했어요. 내일(KST 자정) 다시 채워집니다.'
          : '오늘 도전권을 모두 사용했어요. 광고를 보면 +$refillAmount회 더 도전할 수 있어요.';
    }
    if (refillCooldown > 0) {
      return '광고 충전은 $refillCooldown초 후에 다시 가능합니다.';
    }
    return '무료 $freePerDay회 · 광고 1편당 +$refillAmount회(하루 $refillDailyMax회까지)';
  }
}

/// 대전 탭 맨 위 "오늘 남은 도전 N / M회" 배지 + 광고 충전 버튼.
class ArenaDailyQuotaBar extends StatelessWidget {
  const ArenaDailyQuotaBar({
    super.key,
    required this.quota,
    this.busy = false,
    this.adBusy = false,
    this.onRefill,
  });

  final ArenaDailyQuota quota;
  final bool busy;
  final bool adBusy;
  final VoidCallback? onRefill;

  @override
  Widget build(BuildContext context) {
    final warn = quota.exhausted;
    final color = warn ? ArenaInk.rose : ArenaInk.gold;
    final progress = quota.limit <= 0
        ? 0.0
        : (quota.remaining / quota.limit).clamp(0.0, 1.0).toDouble();
    final canRefill = onRefill != null && quota.refillAvailable && !busy && !adBusy;

    return Container(
      padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.07),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: color.withValues(alpha: 0.32)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  quota.badgeLabel,
                  style: TextStyle(
                    color: color,
                    fontSize: 14,
                    fontWeight: FontWeight.w900,
                  ),
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                decoration: BoxDecoration(
                  color: ArenaInk.fill,
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Text(
                  quota.refillCountLabel,
                  style: const TextStyle(color: ArenaInk.ink2, fontSize: 10),
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          ClipRRect(
            borderRadius: BorderRadius.circular(6),
            child: LinearProgressIndicator(
              value: progress,
              minHeight: 6,
              backgroundColor: ArenaInk.sunk,
              valueColor: AlwaysStoppedAnimation<Color>(color),
            ),
          ),
          const SizedBox(height: 8),
          Text(
            quota.hint,
            style: const TextStyle(color: ArenaInk.ink2, fontSize: 10.5, height: 1.4),
          ),
          const SizedBox(height: 10),
          SizedBox(
            width: double.infinity,
            height: 38,
            child: OutlinedButton.icon(
              onPressed: canRefill ? onRefill : null,
              icon: adBusy
                  ? const SizedBox(
                      width: 14,
                      height: 14,
                      child: CircularProgressIndicator(
                        strokeWidth: 2,
                        color: ArenaInk.gold,
                      ),
                    )
                  : const Icon(Icons.play_circle_fill_rounded, size: 18),
              style: OutlinedButton.styleFrom(
                foregroundColor: ArenaInk.gold,
                side: BorderSide(
                  color: ArenaInk.gold.withValues(alpha: canRefill ? 0.55 : 0.2),
                ),
                shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
              ),
              label: Text(
                quota.refillMaxed
                    ? '오늘 광고 충전 완료 (${quota.refillsToday}/${quota.refillDailyMax})'
                    : adBusy
                        ? '광고 준비 중…'
                        : quota.refillCooldown > 0
                            ? '${quota.refillCooldown}초 후 충전 가능'
                            : quota.refillLabel,
                style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w800),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// 캐릭터 탭의 장착 슬롯 한 칸(무기·방어구·장신구).
///
/// 비어 있으면 "장비·강화에서 착용하기" 버튼을 눌러 장비 탭으로 바로 이동합니다.
class ArenaEquipSlotCard extends StatelessWidget {
  const ArenaEquipSlotCard({
    super.key,
    required this.slot,
    required this.label,
    required this.slotIcon,
    this.item,
    this.onOpenShop,
  });

  final String slot;
  final String label;
  final IconData slotIcon;
  final Map<String, dynamic>? item;
  final VoidCallback? onOpenShop;

  static const _statLabels = <String, String>{
    'attack': '공격',
    'defense': '방어',
    'hp': '체력',
    'crit': '치명',
  };

  String _bonusText(Map<String, dynamic> raw) {
    final parts = <String>[];
    raw.forEach((key, value) {
      final suffix = key == 'crit' ? '%' : '';
      parts.add('${_statLabels[key] ?? key} +$value$suffix');
    });
    return parts.join(' · ');
  }

  @override
  Widget build(BuildContext context) {
    final equipped = item;
    final level = equipped == null
        ? 0
        : (equipped['enhance_level'] is num
            ? (equipped['enhance_level'] as num).toInt()
            : int.tryParse('${equipped['enhance_level']}') ?? 0);
    final bonus = equipped?['total_stats'] ?? equipped?['bonus'];
    final color = equipped == null ? ArenaInk.ink3 : ArenaInk.mint;

    return Container(
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.06),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: color.withValues(alpha: equipped == null ? 0.22 : 0.4)),
      ),
      child: Row(
        children: [
          Icon(slotIcon, color: color, size: 20),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Text(
                      label,
                      style: const TextStyle(color: ArenaInk.ink3, fontSize: 10),
                    ),
                    if (equipped != null && level > 0) ...[
                      const SizedBox(width: 6),
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
                        decoration: BoxDecoration(
                          color: ArenaInk.gold.withValues(alpha: 0.12),
                          borderRadius: BorderRadius.circular(7),
                        ),
                        child: Text(
                          '+$level',
                          style: const TextStyle(
                            color: ArenaInk.gold,
                            fontSize: 9,
                            fontWeight: FontWeight.w900,
                          ),
                        ),
                      ),
                    ],
                  ],
                ),
                const SizedBox(height: 2),
                Text(
                  equipped == null ? '비어 있음' : '${equipped['name']}',
                  style: TextStyle(
                    color: equipped == null ? ArenaInk.ink3 : ArenaInk.ink,
                    fontSize: 12.5,
                    fontWeight: FontWeight.w800,
                  ),
                ),
                if (equipped != null && bonus is Map && bonus.isNotEmpty)
                  Text(
                    _bonusText(Map<String, dynamic>.from(bonus)),
                    style: const TextStyle(color: ArenaInk.ink2, fontSize: 10),
                  ),
              ],
            ),
          ),
          if (equipped == null)
            TextButton(
              onPressed: onOpenShop,
              style: TextButton.styleFrom(
                foregroundColor: ArenaInk.gold,
                padding: const EdgeInsets.symmetric(horizontal: 8),
                minimumSize: const Size(0, 32),
                tapTargetSize: MaterialTapTargetSize.shrinkWrap,
              ),
              child: const Text(
                '착용하기',
                style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w800),
              ),
            )
          else
            ArenaItemIcon(
              itemId: '${equipped['id'] ?? equipped['item_id']}',
              size: 30,
              tier: equipped['tier'] is num ? (equipped['tier'] as num).toInt() : 1,
              glow: level > 0,
            ),
        ],
      ),
    );
  }
}

/// 장비 · 강화 탭의 장비 한 장 — 미보유 / 보유(미장착) / 장착 중 상태를 분명히 나눕니다.
class ArenaShopItemCard extends StatelessWidget {
  const ArenaShopItemCard({
    super.key,
    required this.item,
    required this.chips,
    this.busy = false,
    this.onBuy,
    this.onEquip,
    this.onEnhance,
  });

  final Map<String, dynamic> item;
  final int chips;
  final bool busy;
  final VoidCallback? onBuy;
  final VoidCallback? onEquip;
  final VoidCallback? onEnhance;

  static const _statLabels = <String, String>{
    'attack': '공격',
    'defense': '방어',
    'hp': '체력',
    'crit': '치명',
  };

  int _int(dynamic value, [int fallback = 0]) {
    if (value is int) return value;
    if (value is num) return value.toInt();
    return int.tryParse('$value') ?? fallback;
  }

  double _double(dynamic value, [double fallback = 0]) {
    if (value is num) return value.toDouble();
    return double.tryParse('$value') ?? fallback;
  }

  String _statsText(dynamic raw) {
    if (raw is! Map) return '';
    final parts = <String>[];
    raw.forEach((key, value) {
      parts.add('${_statLabels['$key'] ?? key} +$value${'$key' == 'crit' ? '%' : ''}');
    });
    return parts.join(' · ');
  }

  @override
  Widget build(BuildContext context) {
    final owned = item['owned'] == true;
    final equipped = item['equipped'] == true;
    final level = _int(item['enhance_level']);
    final price = _int(item['price_chips']);
    final cost = _int(item['enhance_cost']);
    final rate = _double(item['enhance_rate']);
    final tier = _int(item['tier'], 1);
    final dropOnly = item['drop_only'] == true;
    final rarity = item['rarity']?.toString();
    final rarityLabel = item['rarity_label']?.toString() ?? '';
    final breakRate = _double(item['break_rate']);
    final safe = item['enhance_safe'] != false;
    final supply = item['supply'] is Map
        ? Map<String, dynamic>.from(item['supply'] as Map)
        : <String, dynamic>{};
    final supplyCap = _int(supply['cap']);
    final supplyRemaining = supply['remaining'] == null ? null : _int(supply['remaining']);
    final bossStage = _int(item['boss_stage']);
    final affordable = chips >= price;
    // 보스 드롭 장비는 등급 색(신화=금)을, 상점 장비는 티어 색을 씁니다.
    final color = dropOnly
        ? arenaRarityInkColor(rarity)
        : arenaTierInkColor(tier);

    return Container(
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.fromLTRB(12, 12, 12, 10),
      decoration: BoxDecoration(
        color: color.withValues(alpha: equipped ? 0.10 : 0.06),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(
          color: color.withValues(alpha: equipped ? 0.65 : 0.22),
          width: equipped ? 1.4 : 1,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              ArenaItemIcon(itemId: '${item['id']}', size: 44, tier: tier, glow: equipped || level > 0),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Flexible(
                          child: Text(
                            '${item['name']}',
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                              color: ArenaInk.ink,
                              fontSize: 13.5,
                              fontWeight: FontWeight.w900,
                            ),
                          ),
                        ),
                        if (level > 0) ...[
                          const SizedBox(width: 5),
                          Text(
                            '+$level',
                            style: const TextStyle(
                              color: ArenaInk.gold,
                              fontSize: 12,
                              fontWeight: FontWeight.w900,
                            ),
                          ),
                        ],
                        if (dropOnly) ...[
                          const SizedBox(width: 6),
                          Container(
                            padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                            decoration: BoxDecoration(
                              color: color.withValues(alpha: 0.18),
                              borderRadius: BorderRadius.circular(6),
                            ),
                            child: Text(
                              '${item['rarity_emoji'] ?? ''} $rarityLabel'.trim(),
                              style: TextStyle(
                                color: color,
                                fontSize: 8.5,
                                fontWeight: FontWeight.w900,
                              ),
                            ),
                          ),
                        ],
                      ],
                    ),
                    const SizedBox(height: 2),
                    Text(
                      _statsText(item['total_stats']),
                      style: const TextStyle(color: ArenaInk.ink2, fontSize: 10.5),
                    ),
                  ],
                ),
              ),
              _stateBadge(
                owned: owned,
                equipped: equipped,
                tier: tier,
                color: color,
                dropOnly: dropOnly,
              ),
            ],
          ),
          const SizedBox(height: 8),
          if (!owned && dropOnly)
            Container(
              width: double.infinity,
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
              decoration: BoxDecoration(
                color: ArenaInk.fill,
                borderRadius: BorderRadius.circular(10),
              ),
              child: Text(
                supplyCap > 0
                    ? (supplyRemaining == 0
                        ? '👑 $bossStage층 보스 드롭 전용 · 서버 한도 $supplyCap개 도달(강화 파괴로 자리가 나면 다시 열립니다)'
                        : '👑 $bossStage층 보스 드롭 전용 · 서버 남은 수량 ${supplyRemaining ?? supplyCap}/$supplyCap')
                    : '👑 $bossStage층 보스 드롭 전용 장비입니다(상점 판매 없음).',
                textAlign: TextAlign.center,
                style: TextStyle(color: color.withValues(alpha: 0.9), fontSize: 10, height: 1.4),
              ),
            )
          else if (!owned)
            SizedBox(
              width: double.infinity,
              height: 34,
              child: OutlinedButton(
                onPressed: busy ? null : onBuy,
                style: OutlinedButton.styleFrom(
                  foregroundColor: affordable ? ArenaInk.gold : ArenaInk.ink3,
                  side: BorderSide(
                    color: (affordable ? ArenaInk.gold : ArenaInk.line)
                        .withValues(alpha: 0.55),
                  ),
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
                ),
                child: Text(
                  affordable ? '$price칩 · 구매하기' : '$price칩 · 칩 부족',
                  style: const TextStyle(fontSize: 11, fontWeight: FontWeight.w800),
                ),
              ),
            )
          else
            Row(
              children: [
                Expanded(
                  flex: 2,
                  child: SizedBox(
                    height: 34,
                    child: OutlinedButton(
                      onPressed: busy ? null : onEquip,
                      style: OutlinedButton.styleFrom(
                        foregroundColor: equipped ? ArenaInk.ink3 : ArenaInk.mint,
                        side: BorderSide(
                          color: (equipped ? ArenaInk.line : ArenaInk.mint)
                              .withValues(alpha: 0.55),
                        ),
                        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
                      ),
                      child: Text(
                        equipped ? '장착 해제' : '이 장비 장착하기',
                        style: const TextStyle(fontSize: 10.5, fontWeight: FontWeight.w800),
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 6),
                Expanded(
                  flex: 3,
                  child: SizedBox(
                    height: 34,
                    child: OutlinedButton(
                      onPressed: busy || level >= 10 ? null : onEnhance,
                      style: OutlinedButton.styleFrom(
                        foregroundColor:
                            level >= 10 ? ArenaInk.ink3 : ArenaInk.violet,
                        side: BorderSide(
                          color: (level >= 10 ? ArenaInk.line : ArenaInk.violet)
                              .withValues(alpha: 0.55),
                        ),
                        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
                      ),
                      child: Text(
                        level >= 10
                            ? '+10 최대 강화'
                            : '+${level + 1} 강화 · $cost칩 · ${(rate * 100).toStringAsFixed(0)}%'
                                '${safe ? '' : ' · 💥${(breakRate * 100).toStringAsFixed(0)}%'}',
                        style: const TextStyle(fontSize: 10.5, fontWeight: FontWeight.w800),
                      ),
                    ),
                  ),
                ),
              ],
            ),
          if (owned && !safe && level < 10)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(
                '⚠️ +4부터 강화 실패 시 장비가 파괴될 수 있습니다. '
                '이번 도전 파괴 확률 ${(breakRate * 100).toStringAsFixed(1)}% · 파괴되면 파편(칩)만 남습니다.',
                style: const TextStyle(color: ArenaInk.rose, fontSize: 9.5, height: 1.4),
              ),
            ),
        ],
      ),
    );
  }

  Widget _stateBadge({
    required bool owned,
    required bool equipped,
    required int tier,
    required Color color,
    bool dropOnly = false,
  }) {
    final (label, badgeColor) = !owned
        ? (dropOnly ? ('보스 드롭 전용', ArenaInk.violet) : ('미보유 · 구매 가능', ArenaInk.ink3))
        : equipped
            ? ('장착 중', ArenaInk.mint)
            : ('보유 · 미장착', ArenaInk.gold);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.end,
      children: [
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
          decoration: BoxDecoration(
            color: badgeColor.withValues(alpha: 0.12),
            borderRadius: BorderRadius.circular(8),
          ),
          child: Text(
            label,
            style: TextStyle(
              color: badgeColor,
              fontSize: 9,
              fontWeight: FontWeight.w900,
            ),
          ),
        ),
        const SizedBox(height: 3),
        Text(
          '★' * tier,
          style: TextStyle(color: color, fontSize: 9, letterSpacing: 1),
        ),
      ],
    );
  }
}
