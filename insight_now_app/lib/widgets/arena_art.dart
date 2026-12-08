import 'dart:math' as math;

import 'package:flutter/material.dart';

import 'arena_sprites.dart';

// ---------------------------------------------------------------------------
// 캐릭터 아레나 2D 그래픽
//
// 배경·오라·체력 바는 `CustomPainter`로, 캐릭터·몬스터·장비는 CC0 도트
// 스프라이트(`arena_sprites.dart`)로 그립니다. 도트는 항상 FilterQuality.none
// 으로 확대해 픽셀 경계가 뭉개지지 않게 합니다.
//   · ArenaBackdrop — 콜로세움 · 네온 링 · 모래 바닥 · 횃불 · 부유 먼지
//   · ArenaFighter  — 방어구에 따라 몸이 바뀌는 도트 검객, 스테이지 상대는 그 층의 몬스터·보스
//   · ArenaItemIcon — 상점·보스 드롭 장비 19종 도트 아이콘(티어 테두리 위)
//   · ArenaBattleStage / ArenaShowcase — 배경 + 두 전투원 + 체력 바 + 타격 연출
// ---------------------------------------------------------------------------

const Color _mint = Color(0xFF4FD1C5);
const Color _blue = Color(0xFF60A5FA);
const Color _violet = Color(0xFFC084FC);
const Color _gold = Color(0xFFF6C85F);
const Color _rose = Color(0xFFFB7185);

/// 서버 `EQUIPMENT_CATALOG`(arena.py)와 같은 9종. id로 그림을 고릅니다.
class ArenaItem {
  const ArenaItem(this.id, this.name, this.slot, this.tier);

  final String id;
  final String name;
  final String slot;
  final int tier;
}

const List<ArenaItem> arenaItems = <ArenaItem>[
  ArenaItem('weapon_branch', '튼튼한 나뭇가지', 'weapon', 1),
  ArenaItem('weapon_steel', '강철 장검', 'weapon', 2),
  ArenaItem('weapon_meteor', '유성 대검', 'weapon', 3),
  ArenaItem('armor_leather', '가죽 조끼', 'armor', 1),
  ArenaItem('armor_chain', '사슬 갑옷', 'armor', 2),
  ArenaItem('armor_dragon', '용비늘 판금', 'armor', 3),
  ArenaItem('accessory_luck', '행운의 반지', 'accessory', 1),
  ArenaItem('accessory_storm', '번개의 목걸이', 'accessory', 2),
  ArenaItem('accessory_abyss', '심연의 부적', 'accessory', 3),
];

/// 서버 `BOSS_DROPS`(arena.py)와 같은 10종 — 보스만 떨어뜨리는 상점 미판매 장비.
/// [arenaItems]와 분리해 두어 상점 아이콘 테스트(9종)는 그대로 유지됩니다.
const List<ArenaItem> arenaLootItems = <ArenaItem>[
  ArenaItem('loot_slime_bulwark', '물타기 갑주', 'armor', 3),
  ArenaItem('loot_mob_signet', '작전세력의 인장', 'accessory', 3),
  ArenaItem('loot_short_slash', '공매도 참격검', 'weapon', 3),
  ArenaItem('loot_hawk_plate', '매파의 골렘 판금', 'armor', 4),
  ArenaItem('loot_hydra_eye', '히드라의 공포의 눈', 'accessory', 4),
  ArenaItem('loot_inventory_cannon', '재고폭탄 캐논', 'weapon', 4),
  ArenaItem('loot_leviathan_heart', '레비아탄의 심장', 'accessory', 5),
  ArenaItem('loot_margincall_scythe', '마진콜 사신의 낫', 'weapon', 5),
  ArenaItem('loot_sidecar_exosuit', '타이탄의 외골격', 'armor', 5),
  ArenaItem('loot_blackswan_sword', '블랙스완 드래곤 소드', 'weapon', 5),
];

ArenaItem? arenaItemById(String? id) {
  for (final item in arenaItems) {
    if (item.id == id) return item;
  }
  for (final item in arenaLootItems) {
    if (item.id == id) return item;
  }
  return null;
}

/// 등급 색 — 일반/레어/영웅/신화.
Color arenaRarityColor(String? rarity) {
  switch (rarity) {
    case 'mythic':
      return _gold;
    case 'heroic':
      return _violet;
    case 'rare':
      return _blue;
    default:
      return _mint;
  }
}

/// 라이트 카드 위에 쓰는 등급 색 — 파스텔 대신 진한 톤으로 대비를 살립니다.
Color arenaRarityInkColor(String? rarity) {
  switch (rarity) {
    case 'mythic':
      return const Color(0xFFB45309);
    case 'heroic':
      return const Color(0xFF6D28D9);
    case 'rare':
      return const Color(0xFF1D4ED8);
    default:
      return const Color(0xFF0F766E);
  }
}

/// 라이트 카드 위에 쓰는 티어 색.
Color arenaTierInkColor(int tier) {
  if (tier >= 3) return const Color(0xFF6D28D9);
  if (tier == 2) return const Color(0xFF1D4ED8);
  return const Color(0xFF0F766E);
}

Color arenaTierColor(int tier) {
  if (tier >= 3) return _violet;
  if (tier == 2) return _blue;
  return _mint;
}
/// 한 검객의 외형 — 장착한 무기·방어구·장신구와 강화 레벨.
class ArenaLook {
  const ArenaLook({
    this.weaponId,
    this.armorId,
    this.accessoryId,
    this.levels = const <String, int>{},
    this.tint,
    this.monsterStage,
  });

  final String? weaponId;
  final String? armorId;
  final String? accessoryId;

  /// slot('weapon'/'armor'/'accessory') → 강화 레벨(+0~+10)
  final Map<String, int> levels;

  /// AI 난이도 띠 등에 쓰는 강조색.
  final Color? tint;

  /// 값이 있으면 사람이 아니라 그 층의 몬스터·보스로 그립니다(스테이지 전투의 상대).
  final int? monsterStage;

  bool get isMonster => monsterStage != null;

  static const ArenaLook empty = ArenaLook();

  /// 서버가 내려준 장착 목록(`item_id`, `slot`, `enhance_level`)에서 만듭니다.
  factory ArenaLook.fromEquipment(List<dynamic> equipment) {
    String? weapon;
    String? armor;
    String? accessory;
    final levels = <String, int>{};
    for (final raw in equipment) {
      if (raw is! Map) continue;
      final id = raw['item_id']?.toString() ?? raw['id']?.toString();
      final slot = raw['slot']?.toString() ?? arenaItemById(id)?.slot;
      final level = (raw['enhance_level'] as num?)?.toInt() ?? 0;
      if (id == null || slot == null) continue;
      switch (slot) {
        case 'weapon':
          weapon = id;
        case 'armor':
          armor = id;
        case 'accessory':
          accessory = id;
      }
      levels[slot] = math.min(10, math.max(0, level));
    }
    return ArenaLook(
      weaponId: weapon,
      armorId: armor,
      accessoryId: accessory,
      levels: levels,
    );
  }

  /// 상대(PvP)는 장비 목록 없이 스탯만 오므로, 스탯 단계로 외형을 추정합니다.
  factory ArenaLook.fromStats(
    Map<String, dynamic> stats, {
    String? difficulty,
    int? monsterStage,
  }) {
    final attack = (stats['attack'] as num?)?.toInt() ?? 0;
    final defense = (stats['defense'] as num?)?.toInt() ?? 0;
    final crit = (stats['crit'] as num?)?.toInt() ?? 0;
    final weapon = attack >= 29
        ? 'weapon_meteor'
        : attack >= 20
        ? 'weapon_steel'
        : attack >= 16
        ? 'weapon_branch'
        : null;
    final armor = defense >= 17
        ? 'armor_dragon'
        : defense >= 11
        ? 'armor_chain'
        : defense >= 8
        ? 'armor_leather'
        : null;
    final accessory = crit >= 18
        ? 'accessory_abyss'
        : crit >= 15
        ? 'accessory_storm'
        : crit >= 12
        ? 'accessory_luck'
        : null;
    return ArenaLook(
      weaponId: weapon,
      armorId: armor,
      accessoryId: accessory,
      monsterStage: monsterStage,
      tint: switch (difficulty) {
        'easy' => _mint,
        'hard' => _rose,
        'normal' => _blue,
        _ => null,
      },
    );
  }

  int levelOf(String slot) => levels[slot] ?? 0;

  int get maxLevel => levels.values.isEmpty
      ? 0
      : levels.values.reduce((a, b) => a > b ? a : b);

  int get totalLevel => levels.values.fold(0, (sum, value) => sum + value);

  /// 가장 높은 장비 티어(오라 색).
  int get tier {
    var best = 0;
    for (final id in [weaponId, armorId, accessoryId]) {
      final item = arenaItemById(id);
      if (item != null && item.tier > best) best = item.tier;
    }
    return best == 0 ? 1 : best;
  }

  Color get auraColor {
    if (maxLevel >= 7) return _gold;
    return arenaTierColor(tier);
  }

  double get auraStrength {
    if (maxLevel == 0) return 0;
    return (0.16 + maxLevel * 0.055).clamp(0.0, 0.8);
  }
}

// ---------------------------------------------------------------------------
// 배경 — 콜로세움 · 네온 링 · 모래 바닥 · 횃불 · 부유 먼지
// ---------------------------------------------------------------------------

class ArenaBackdrop extends StatelessWidget {
  const ArenaBackdrop({
    super.key,
    this.phase = 0,
    this.accent = _violet,
    this.showFloorRing = true,
  });

  /// 0~1을 반복하는 먼지·횃불 흔들림 위상.
  final double phase;
  final Color accent;
  final bool showFloorRing;

  @override
  Widget build(BuildContext context) {
    return CustomPaint(
      painter: _BackdropPainter(
        phase: phase,
        accent: accent,
        showFloorRing: showFloorRing,
      ),
      size: Size.infinite,
    );
  }
}

class _BackdropPainter extends CustomPainter {
  _BackdropPainter({
    required this.phase,
    required this.accent,
    required this.showFloorRing,
  });

  final double phase;
  final Color accent;
  final bool showFloorRing;

  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width;
    final h = size.height;
    final horizon = h * 0.60;

    // 하늘 — 위는 보랏빛 밤, 아래로 갈수록 붉게 잠깁니다.
    final sky = Paint()
      ..shader = const LinearGradient(
        begin: Alignment.topCenter,
        end: Alignment.bottomCenter,
        colors: [Color(0xFF120A22), Color(0xFF22103B), Color(0xFF3A1A46)],
        stops: [0, 0.55, 1],
      ).createShader(Rect.fromLTWH(0, 0, w, horizon + 4));
    canvas.drawRect(Rect.fromLTWH(0, 0, w, horizon + 2), sky);

    _paintStars(canvas, w, horizon);
    _paintColosseum(canvas, w, horizon);
    _paintGround(canvas, w, h, horizon);
    if (showFloorRing) _paintRing(canvas, w, h);
    _paintTorches(canvas, w, horizon);
    _paintDust(canvas, w, h);
    _paintVignette(canvas, w, h);
  }

  void _paintStars(Canvas canvas, double w, double horizon) {
    final paint = Paint();
    for (var i = 0; i < 26; i++) {
      final fx = ((math.sin(i * 12.9898) * 43758.5453) % 1).abs();
      final fy = ((math.sin(i * 78.233) * 12345.678) % 1).abs();
      final twinkle =
          0.25 + 0.45 * (0.5 + 0.5 * math.sin(phase * math.pi * 2 + i));
      paint.color = Colors.white.withValues(alpha: twinkle * 0.55);
      canvas.drawCircle(
        Offset(fx * w, fy * horizon * 0.42),
        0.6 + (i % 3) * 0.28,
        paint,
      );
    }
  }

  void _paintColosseum(Canvas canvas, double w, double horizon) {
    final wallTop = horizon - horizon * 0.46;
    final wall = Path()
      ..moveTo(-4, horizon + 6)
      ..lineTo(-4, wallTop + 10)
      ..quadraticBezierTo(w * 0.5, wallTop - 18, w + 4, wallTop + 10)
      ..lineTo(w + 4, horizon + 6)
      ..close();
    canvas.drawPath(
      wall,
      Paint()
        ..shader = const LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [Color(0xFF2A1745), Color(0xFF170C29)],
        ).createShader(Rect.fromLTWH(0, wallTop - 20, w, horizon - wallTop + 20)),
    );

    // 위층 아치 — 관중석 통로. 안쪽을 따뜻한 불빛으로 채웁니다.
    final archPaint = Paint()..color = const Color(0xFF0B0616);
    final glowPaint = Paint();
    const cols = 9;
    for (var row = 0; row < 2; row++) {
      final rowY = wallTop + 16 + row * 25.0;
      final archW = w / cols * 0.56;
      final archH = 18.0 - row * 2;
      for (var i = 0; i < cols; i++) {
        final cx = (i + 0.5) * w / cols;
        final rect = Rect.fromCenter(
          center: Offset(cx, rowY + archH / 2),
          width: archW,
          height: archH,
        );
        final arch = Path()
          ..moveTo(rect.left, rect.bottom)
          ..lineTo(rect.left, rect.top + rect.height * 0.38)
          ..quadraticBezierTo(rect.center.dx, rect.top - 2, rect.right, rect.top + rect.height * 0.38)
          ..lineTo(rect.right, rect.bottom)
          ..close();
        canvas.drawPath(arch, archPaint);
        // 아치 안쪽의 불빛
        glowPaint.shader = RadialGradient(
          colors: [
            const Color(0xFFFFC98A).withValues(alpha: 0.20 + 0.08 * math.sin(phase * 6.28 + i)),
            Colors.transparent,
          ],
        ).createShader(rect);
        canvas.drawPath(arch, glowPaint);
      }
    }

    // 관중 — 작은 점과 실루엣으로만 표현해 시선이 검객으로 가게 합니다.
    final crowd = Paint();
    for (var i = 0; i < 46; i++) {
      final fx = ((math.sin(i * 91.7) * 4375.5) % 1).abs();
      final fy = ((math.sin(i * 37.3) * 1234.5) % 1).abs();
      final flicker = 0.5 + 0.5 * math.sin(phase * 4 + i * 1.7);
      crowd.color = Color.lerp(
        const Color(0xFF462A5E),
        const Color(0xFF8A5F7A),
        flicker,
      )!.withValues(alpha: 0.55);
      final x = fx * w;
      final y = wallTop + 8 + fy * (horizon - wallTop - 18);
      canvas.drawCircle(Offset(x, y), 1.6, crowd);
    }

    // 관중석 난간 — 아치 아래를 가로지르는 철제 레일과 기둥
    final railY = wallTop + 62;
    final rail = Paint()
      ..color = const Color(0xFF160C24)
      ..strokeWidth = 3;
    canvas.drawLine(Offset(0, railY), Offset(w, railY), rail);
    canvas.drawLine(
      Offset(0, railY + 5),
      Offset(w, railY + 5),
      Paint()
        ..color = const Color(0xFF2E1B44)
        ..strokeWidth = 1.4,
    );
    for (var x = 6.0; x < w; x += 22) {
      canvas.drawLine(Offset(x, railY), Offset(x, railY + 5), rail);
    }

    // 아레나 깃발 — 바람에 살짝 흔들립니다.
    for (var side = 0; side < 2; side++) {
      final baseX = side == 0 ? w * 0.17 : w * 0.83;
      final top = wallTop + 4;
      final cloth = 15.0 + 2.5 * math.sin(phase * 5 + side * 1.4);
      final banner = Path()
        ..moveTo(baseX - 7, top)
        ..lineTo(baseX + 7, top)
        ..lineTo(baseX + 7 + cloth * 0.12, top + 26)
        ..lineTo(baseX, top + 32)
        ..lineTo(baseX - 7 + cloth * 0.12, top + 26)
        ..close();
      canvas.drawPath(
        banner,
        Paint()
          ..shader = LinearGradient(
            begin: Alignment.topCenter,
            end: Alignment.bottomCenter,
            colors: [
              accent.withValues(alpha: 0.55),
              accent.withValues(alpha: 0.15),
            ],
          ).createShader(Rect.fromLTWH(baseX - 8, top, 16, 32)),
      );
      canvas.drawCircle(
        Offset(baseX, top + 13),
        2.4,
        Paint()..color = _gold.withValues(alpha: 0.75),
      );
      canvas.drawLine(
        Offset(baseX, top - 5),
        Offset(baseX, top),
        Paint()
          ..color = const Color(0xFF3A2450)
          ..strokeWidth = 1.6,
      );
    }

    // 윗단 네온 테두리 — 아레나의 정체성.
    final rim = Path()
      ..moveTo(-4, wallTop + 10)
      ..quadraticBezierTo(w * 0.5, wallTop - 18, w + 4, wallTop + 10);
    canvas.drawPath(
      rim,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.6
        ..color = accent.withValues(alpha: 0.55)
        ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 2.4),
    );
  }

  void _paintGround(Canvas canvas, double w, double h, double horizon) {
    final ground = Rect.fromLTWH(0, horizon, w, h - horizon);
    canvas.drawRect(
      ground,
      Paint()
        ..shader = const LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [Color(0xFF54304A), Color(0xFF2A1526), Color(0xFF160B16)],
        ).createShader(ground),
    );

    // 원형 경기장 바닥의 원근 타원들
    final ring = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1
      ..color = Colors.white.withValues(alpha: 0.07);
    for (var i = 1; i <= 4; i++) {
      final ry = (h - horizon) * (0.22 + i * 0.16);
      canvas.drawOval(
        Rect.fromCenter(
          center: Offset(w / 2, horizon + (h - horizon) * 0.30),
          width: w * (0.45 + i * 0.22),
          height: ry,
        ),
        ring,
      );
    }

    // 스포트라이트 — 위에서 내려오는 빛줄기
    final beam = Path()
      ..moveTo(w * 0.42, 0)
      ..lineTo(w * 0.58, 0)
      ..lineTo(w * 0.78, h)
      ..lineTo(w * 0.22, h)
      ..close();
    canvas.drawPath(
      beam,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [
            Colors.white.withValues(alpha: 0.05),
            accent.withValues(alpha: 0.03),
            Colors.transparent,
          ],
        ).createShader(Rect.fromLTWH(0, 0, w, h)),
    );
  }

  void _paintRing(Canvas canvas, double w, double h) {
    final center = Offset(w / 2, h * 0.88);
    final rect = Rect.fromCenter(
      center: center,
      width: w * 0.92,
      height: (h - h * 0.60) * 0.72,
    );
    canvas.drawOval(
      rect,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2.2
        ..color = accent.withValues(alpha: 0.30)
        ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 4),
    );
    canvas.drawOval(
      rect.deflate(6),
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 0.9
        ..color = Colors.white.withValues(alpha: 0.08),
    );
  }

  void _paintTorches(Canvas canvas, double w, double horizon) {
    for (var side = 0; side < 2; side++) {
      final cx = side == 0 ? w * 0.08 : w * 0.92;
      final baseY = horizon + 6;
      // 기둥
      canvas.drawRRect(
        RRect.fromRectAndRadius(
          Rect.fromLTWH(cx - 2, baseY - 26, 4, 28),
          const Radius.circular(2),
        ),
        Paint()..color = const Color(0xFF1B1026),
      );
      // 불꽃
      final flicker = 0.8 + 0.2 * math.sin(phase * 12 + side * 2.3);
      final flameRect = Rect.fromCircle(
        center: Offset(cx, baseY - 30),
        radius: 12 * flicker,
      );
      canvas.drawCircle(
        Offset(cx, baseY - 30),
        12 * flicker,
        Paint()
          ..shader = RadialGradient(
            colors: [
              const Color(0xFFFFDFA0).withValues(alpha: 0.9),
              const Color(0xFFFF9D4D).withValues(alpha: 0.45),
              Colors.transparent,
            ],
            stops: const [0, 0.45, 1],
          ).createShader(flameRect),
      );
      canvas.drawCircle(
        Offset(cx, baseY - 31),
        3.2 * flicker,
        Paint()..color = const Color(0xFFFFF3D0),
      );
    }
  }

  void _paintDust(Canvas canvas, double w, double h) {
    final paint = Paint();
    for (var i = 0; i < 22; i++) {
      final seed = math.sin(i * 12.3) * 437.1;
      final fx = (seed - seed.floorToDouble()).abs();
      final speed = 0.25 + (i % 5) * 0.12;
      final progress = (phase * speed + i * 0.071) % 1.0;
      final x = fx * w + math.sin(progress * math.pi * 2 + i) * 6;
      final y = h - progress * h * 0.85;
      final alpha = (0.30 * math.sin(progress * math.pi)).clamp(0.0, 0.35);
      paint.color = const Color(0xFFFFE7C2).withValues(alpha: alpha);
      canvas.drawCircle(Offset(x, y), 0.8 + (i % 3) * 0.5, paint);
    }
  }

  void _paintVignette(Canvas canvas, double w, double h) {
    canvas.drawRect(
      Rect.fromLTWH(0, 0, w, h),
      Paint()
        ..shader = RadialGradient(
          center: Alignment.center,
          radius: 0.95,
          colors: [Colors.transparent, Colors.black.withValues(alpha: 0.55)],
          stops: const [0.55, 1],
        ).createShader(Rect.fromLTWH(0, 0, w, h)),
    );
  }

  @override
  bool shouldRepaint(covariant _BackdropPainter old) =>
      old.phase != phase || old.accent != accent || old.showFloorRing != showFloorRing;
}

// ---------------------------------------------------------------------------
// 검객 — 장비와 강화 단계가 그림에 그대로 반영됩니다.
// ---------------------------------------------------------------------------

class ArenaFighter extends StatelessWidget {
  const ArenaFighter({
    super.key,
    required this.look,
    this.facingLeft = false,
    this.pose = 0,
    this.hit = 0,
    this.idlePhase = 0,
    this.showAura = true,
    this.showLoadout = false,
  });

  final ArenaLook look;
  final bool facingLeft;

  /// 공격 동작 0~1 (앞으로 내닫는 정도)
  final double pose;

  /// 피격 0~1 (뒤로 밀리며 붉게 번쩍임)
  final double hit;

  /// 0~1 대기 호흡
  final double idlePhase;

  final bool showAura;

  /// 캐릭터 카드처럼 장비 아이콘을 함께 보여 줄지(전투 무대에서는 끕니다).
  final bool showLoadout;

  @override
  Widget build(BuildContext context) {
    final stage = look.monsterStage;
    if (stage != null) {
      // 스테이지 전투의 상대는 그 층의 몬스터·보스 도트로 그립니다.
      return ArenaMonsterSprite(
        stage: stage,
        pose: pose,
        hit: hit,
        idlePhase: idlePhase,
        facingLeft: facingLeft,
        showAura: showAura,
      );
    }
    return _HeroSprite(
      look: look,
      facingLeft: facingLeft,
      pose: pose,
      hit: hit,
      idlePhase: idlePhase,
      showAura: showAura,
      showLoadout: showLoadout,
    );
  }
}

/// 내 캐릭터 — 방어구에 따라 몸이 바뀌고, 캐릭터 카드에서는 무기·장신구 칩이 함께 붙습니다.
class _HeroSprite extends StatelessWidget {
  const _HeroSprite({
    required this.look,
    required this.facingLeft,
    required this.pose,
    required this.hit,
    required this.idlePhase,
    required this.showAura,
    required this.showLoadout,
  });

  final ArenaLook look;
  final bool facingLeft;
  final double pose;
  final double hit;
  final double idlePhase;
  final bool showAura;
  final bool showLoadout;

  @override
  Widget build(BuildContext context) {
    final body = heroSpriteForArmor(look.armorId);
    final weapon = itemSpriteFor(look.weaponId);
    final accessory = itemSpriteFor(look.accessoryId);
    return LayoutBuilder(
      builder: (context, constraints) {
        final boxW = constraints.maxWidth.isFinite ? constraints.maxWidth : 120.0;
        final boxH = constraints.maxHeight.isFinite ? constraints.maxHeight : 150.0;
        final heroH = boxH * 0.92;
        final bob = (idlePhase * 2 - 1) * boxH * 0.012;
        final lunge = pose * boxW * 0.07;
        final recoil = hit * boxW * 0.05;
        final dir = facingLeft ? -1.0 : 1.0;
        final flash = hit > 0.02 ? Colors.white.withValues(alpha: hit * 0.5) : null;
        return Transform.translate(
          offset: Offset(dir * (lunge - recoil), bob),
          child: Stack(
            alignment: Alignment.bottomCenter,
            children: [
              if (showAura)
                Positioned(
                  bottom: -boxH * 0.02,
                  child: ArenaAuraGlow(
                    color: look.auraColor,
                    size: heroH * 0.9,
                    strength: 0.5 + look.auraStrength,
                    phase: idlePhase,
                  ),
                ),
              SizedBox(
                width: boxW,
                height: heroH,
                child: ArenaPixelSprite(
                  spec: body,
                  height: heroH,
                  width: boxW,
                  flip: facingLeft,
                  flash: flash,
                ),
              ),
              if (showLoadout)
                Positioned(
                  top: 0,
                  left: 0,
                  child: _LoadoutChip(
                    weapon: weapon,
                    accessory: accessory,
                    size: (boxH * 0.2).clamp(18.0, 40.0),
                    accent: look.auraColor,
                  ),
                ),
            ],
          ),
        );
      },
    );
  }
}

/// 캐릭터 카드에 붙는 장비 칩 — 무기·장신구를 작은 도트로 보여 줍니다.
class _LoadoutChip extends StatelessWidget {
  const _LoadoutChip({
    required this.weapon,
    required this.accessory,
    required this.size,
    required this.accent,
  });

  final ArenaSpriteSpec? weapon;
  final ArenaSpriteSpec? accessory;
  final double size;
  final Color accent;

  @override
  Widget build(BuildContext context) {
    final specs = <ArenaSpriteSpec>[?weapon, ?accessory];
    if (specs.isEmpty) return const SizedBox.shrink();
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        for (final spec in specs)
          Container(
            margin: const EdgeInsets.only(right: 4),
            padding: const EdgeInsets.all(2),
            decoration: BoxDecoration(
              color: Colors.black.withValues(alpha: 0.42),
              borderRadius: BorderRadius.circular(7),
              border: Border.all(color: accent.withValues(alpha: 0.45)),
            ),
            child: ArenaPixelSprite(spec: spec, height: size, width: size),
          ),
      ],
    );
  }
}

// ---------------------------------------------------------------------------
// 장비 아이콘 19종(상점 9종 + 보스 드롭 10종)
// ---------------------------------------------------------------------------

class ArenaItemIcon extends StatelessWidget {
  const ArenaItemIcon({
    super.key,
    required this.itemId,
    this.size = 44,
    this.tier = 0,
    this.glow = false,
  });

  final String itemId;
  final double size;
  final int tier;
  final bool glow;

  @override
  Widget build(BuildContext context) {
    final resolvedTier = tier > 0 ? tier : (arenaItemById(itemId)?.tier ?? 1);
    final sprite = itemSpriteFor(itemId);
    return SizedBox(
      width: size,
      height: size,
      child: Stack(
        fit: StackFit.expand,
        children: [
          CustomPaint(
            painter: _ItemIconPainter(tier: resolvedTier, glow: glow),
            size: Size.square(size),
          ),
          if (sprite != null)
            Padding(
              // 티어 테두리 안쪽에 도트 아이콘을 앉힙니다.
              padding: EdgeInsets.all(size * 0.135),
              child: ArenaPixelSprite(spec: sprite, fit: BoxFit.contain),
            ),
        ],
      ),
    );
  }
}

class _ItemIconPainter extends CustomPainter {
  _ItemIconPainter({required this.tier, required this.glow});

  final int tier;
  final bool glow;

  @override
  void paint(Canvas canvas, Size size) {
    final s = size.shortestSide;
    final rect = Rect.fromLTWH(0, 0, s, s);
    final color = arenaTierColor(tier);

    // 바탕 — 티어 색 유리 타일
    final tile = RRect.fromRectAndRadius(
      rect.deflate(s * 0.02),
      Radius.circular(s * 0.26),
    );
    canvas.drawRRect(
      tile,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [
            color.withValues(alpha: 0.30),
            const Color(0xFF0B1420).withValues(alpha: 0.85),
          ],
        ).createShader(rect),
    );
    canvas.drawRRect(
      tile,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = math.max(1, s * 0.025)
        ..color = color.withValues(alpha: 0.55),
    );
    if (glow) {
      canvas.drawRRect(
        tile,
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = s * 0.05
          ..color = color.withValues(alpha: 0.35)
          ..maskFilter = MaskFilter.blur(BlurStyle.normal, s * 0.08),
      );
    }

  }

  @override
  bool shouldRepaint(covariant _ItemIconPainter old) =>
      old.tier != tier || old.glow != glow;
}

// ---------------------------------------------------------------------------
// 캐릭터 탭 상단 — 내 검객을 크게 보여 주는 무대
// ---------------------------------------------------------------------------

class ArenaShowcase extends StatefulWidget {
  const ArenaShowcase({
    super.key,
    required this.look,
    required this.name,
    this.subtitle = '',
    this.height = 210,
  });

  final ArenaLook look;
  final String name;
  final String subtitle;
  final double height;

  @override
  State<ArenaShowcase> createState() => _ArenaShowcaseState();
}

class _ArenaShowcaseState extends State<ArenaShowcase>
    with SingleTickerProviderStateMixin {
  late final AnimationController _idle;

  @override
  void initState() {
    super.initState();
    _idle = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 3200),
    )..repeat();
  }

  @override
  void dispose() {
    _idle.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: widget.height,
      child: ClipRRect(
        borderRadius: BorderRadius.circular(20),
        child: AnimatedBuilder(
          animation: _idle,
          builder: (context, _) {
            return Stack(
              children: [
                Positioned.fill(
                  child: ArenaBackdrop(
                    phase: _idle.value,
                    accent: widget.look.auraColor,
                  ),
                ),
                Positioned(
                  left: 0,
                  right: 0,
                  bottom: 26,
                  height: widget.height * 0.82,
                  child: ArenaFighter(
                    look: widget.look,
                    idlePhase: _idle.value,
                    showLoadout: true,
                  ),
                ),
                Positioned(
                  left: 12,
                  right: 12,
                  bottom: 0,
                  child: Container(
                    padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                    decoration: BoxDecoration(
                      color: Colors.black.withValues(alpha: 0.42),
                      borderRadius: const BorderRadius.vertical(
                        top: Radius.circular(12),
                      ),
                    ),
                    child: Row(
                      children: [
                        Expanded(
                          child: Text(
                            widget.name,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                              color: Colors.white,
                              fontSize: 14,
                              fontWeight: FontWeight.w900,
                            ),
                          ),
                        ),
                        if (widget.subtitle.isNotEmpty)
                          Text(
                            widget.subtitle,
                            style: const TextStyle(
                              color: _gold,
                              fontSize: 11,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                      ],
                    ),
                  ),
                ),
                if (widget.look.maxLevel >= 4)
                  Positioned(
                    top: 10,
                    right: 12,
                    child: Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 9,
                        vertical: 4,
                      ),
                      decoration: BoxDecoration(
                        color: Colors.black.withValues(alpha: 0.5),
                        borderRadius: BorderRadius.circular(20),
                        border: Border.all(
                          color: widget.look.auraColor.withValues(alpha: 0.7),
                        ),
                      ),
                      child: Row(
                        children: [
                          Icon(
                            Icons.auto_awesome_rounded,
                            size: 12,
                            color: widget.look.auraColor,
                          ),
                          const SizedBox(width: 4),
                          Text(
                            '+${widget.look.maxLevel} 오라',
                            style: TextStyle(
                              color: widget.look.auraColor,
                              fontSize: 10,
                              fontWeight: FontWeight.w900,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
              ],
            );
          },
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// 대전 무대 — 두 검객 · 체력 바 · 턴별 공격/피격 연출
// ---------------------------------------------------------------------------

class ArenaBattleStage extends StatefulWidget {
  const ArenaBattleStage({
    super.key,
    required this.player,
    required this.opponent,
    required this.playerName,
    required this.opponentName,
    required this.log,
    required this.visible,
    required this.playerHp,
    required this.opponentHp,
    required this.playerMaxHp,
    required this.opponentMaxHp,
    this.skip = false,
    this.height = 240,
  });

  final ArenaLook player;
  final ArenaLook opponent;
  final String playerName;
  final String opponentName;
  final List<dynamic> log;
  final int visible;
  final int playerHp;
  final int opponentHp;
  final int playerMaxHp;
  final int opponentMaxHp;
  final bool skip;
  final double height;

  @override
  State<ArenaBattleStage> createState() => _ArenaBattleStageState();
}

class _ArenaBattleStageState extends State<ArenaBattleStage>
    with TickerProviderStateMixin {
  late final AnimationController _attack;
  late final AnimationController _idle;
  bool _playerAttacks = true;
  int _damage = 0;
  bool _crit = false;

  @override
  void initState() {
    super.initState();
    _attack = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 460),
    );
    _idle = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 3400),
    )..repeat();
    _readLast();
  }

  @override
  void didUpdateWidget(covariant ArenaBattleStage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.visible != widget.visible) {
      _readLast();
      if (widget.skip) {
        _attack.value = 1;
      } else {
        _attack.forward(from: 0);
      }
    }
  }

  void _readLast() {
    final index = widget.visible - 1;
    if (index < 0 || index >= widget.log.length) return;
    final entry = widget.log[index];
    if (entry is! Map) return;
    _playerAttacks = entry['actor']?.toString() == 'player';
    _damage = (entry['damage'] as num?)?.toInt() ?? 0;
    _crit = entry['crit'] == true;
  }

  @override
  void dispose() {
    _attack.dispose();
    _idle.dispose();
    super.dispose();
  }

  double get _playerPose {
    if (!_playerAttacks) return 0;
    final t = _attack.value;
    return math.sin(math.pi * ((t - 0.05) / 0.55).clamp(0.0, 1.0));
  }

  double get _opponentPose {
    if (_playerAttacks) return 0;
    final t = _attack.value;
    return math.sin(math.pi * ((t - 0.05) / 0.55).clamp(0.0, 1.0));
  }

  double get _playerHit {
    if (_playerAttacks) return 0;
    final t = _attack.value;
    return math.sin(math.pi * ((t - 0.38) / 0.5).clamp(0.0, 1.0));
  }

  double get _opponentHit {
    if (!_playerAttacks) return 0;
    final t = _attack.value;
    return math.sin(math.pi * ((t - 0.38) / 0.5).clamp(0.0, 1.0));
  }

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: widget.height,
      child: ClipRRect(
        borderRadius: BorderRadius.circular(18),
        child: AnimatedBuilder(
          animation: Listenable.merge([_attack, _idle]),
          builder: (context, _) {
            final popupT = _attack.value;
            return Stack(
              children: [
                Positioned.fill(
                  child: ArenaBackdrop(
                    phase: _idle.value,
                    accent: widget.player.auraColor,
                  ),
                ),
                Positioned(
                  left: 2,
                  bottom: 8,
                  width: 150,
                  height: widget.height * 0.74,
                  child: ArenaFighter(
                    look: widget.player,
                    pose: _playerPose,
                    hit: _playerHit,
                    idlePhase: _idle.value,
                  ),
                ),
                Positioned(
                  right: 2,
                  bottom: 8,
                  width: 150,
                  height: widget.height * 0.74,
                  child: ArenaFighter(
                    look: widget.opponent,
                    facingLeft: true,
                    pose: _opponentPose,
                    hit: _opponentHit,
                    idlePhase: (_idle.value + 0.45) % 1,
                  ),
                ),
                // 체력 바
                Positioned(
                  top: 10,
                  left: 10,
                  right: 10,
                  child: Row(
                    children: [
                      Expanded(
                        child: _StageHp(
                          name: widget.playerName,
                          hp: widget.playerHp,
                          max: widget.playerMaxHp,
                          color: _mint,
                          alignRight: false,
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: _StageHp(
                          name: widget.opponentName,
                          hp: widget.opponentHp,
                          max: widget.opponentMaxHp,
                          color: _rose,
                          alignRight: true,
                        ),
                      ),
                    ],
                  ),
                ),
                // 피해 숫자
                if (_damage > 0 && popupT < 0.99 && !widget.skip)
                  Positioned(
                    top: widget.height * 0.30 - popupT * 26,
                    left: 0,
                    right: _playerAttacks ? 40 : null,
                    child: Align(
                      alignment: _playerAttacks
                          ? Alignment.centerRight
                          : Alignment.centerLeft,
                      child: Opacity(
                        opacity: (1 - popupT * 0.85).clamp(0.0, 1.0),
                        child: Container(
                          margin: EdgeInsets.only(
                            left: _playerAttacks ? 0 : 46,
                            right: _playerAttacks ? 46 : 0,
                          ),
                          padding: const EdgeInsets.symmetric(
                            horizontal: 8,
                            vertical: 3,
                          ),
                          decoration: BoxDecoration(
                            color: Colors.black.withValues(alpha: 0.45),
                            borderRadius: BorderRadius.circular(9),
                          ),
                          child: Text(
                            '${_crit ? '치명! ' : ''}-$_damage',
                            style: TextStyle(
                              color: _crit ? _gold : Colors.white,
                              fontSize: _crit ? 15 : 13,
                              fontWeight: FontWeight.w900,
                            ),
                          ),
                        ),
                      ),
                    ),
                  ),
              ],
            );
          },
        ),
      ),
    );
  }
}

class _StageHp extends StatelessWidget {
  const _StageHp({
    required this.name,
    required this.hp,
    required this.max,
    required this.color,
    required this.alignRight,
  });

  final String name;
  final int hp;
  final int max;
  final Color color;
  final bool alignRight;

  @override
  Widget build(BuildContext context) {
    final ratio = max <= 0 ? 0.0 : (hp / max).clamp(0.0, 1.0);
    return Column(
      crossAxisAlignment: alignRight
          ? CrossAxisAlignment.end
          : CrossAxisAlignment.start,
      children: [
        Text(
          name,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(
            color: color,
            fontSize: 10,
            fontWeight: FontWeight.w900,
          ),
        ),
        const SizedBox(height: 3),
        ClipRRect(
          borderRadius: BorderRadius.circular(5),
          child: Container(
            height: 8,
            color: Colors.black.withValues(alpha: 0.45),
            child: Align(
              alignment: alignRight
                  ? Alignment.centerRight
                  : Alignment.centerLeft,
              child: FractionallySizedBox(
                widthFactor: ratio,
                child: Container(color: color),
              ),
            ),
          ),
        ),
        const SizedBox(height: 2),
        Text(
          '$hp / $max',
          style: const TextStyle(color: Colors.white54, fontSize: 9),
        ),
      ],
    );
  }
}

/// 상대 카드용 작은 검객 초상 — 스탯으로 외형을 추정합니다.
class ArenaFighterThumb extends StatelessWidget {
  const ArenaFighterThumb({
    super.key,
    required this.look,
    this.size = 38,
    this.facingLeft = true,
  });

  final ArenaLook look;
  final double size;
  final bool facingLeft;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        gradient: RadialGradient(
          colors: [
            look.auraColor.withValues(alpha: 0.28),
            const Color(0xFF0B1420),
          ],
        ),
        border: Border.all(color: look.auraColor.withValues(alpha: 0.45)),
      ),
      child: ClipOval(
        child: Padding(
          padding: EdgeInsets.all(size * 0.06),
          child: ArenaFighter(
            look: look,
            facingLeft: facingLeft,
            idlePhase: 0.3,
            showAura: false,
          ),
        ),
      ),
    );
  }
}
