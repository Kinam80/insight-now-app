import 'dart:math' as math;

import 'package:flutter/material.dart';

// ---------------------------------------------------------------------------
// 캐릭터 아레나 2D 그래픽
//
// 이미지 파일·네트워크 없이 `CustomPainter`로만 그립니다. 어떤 DPI에서도
// 선명하고, 에셋 로딩이 없어 배틀 연출 중에도 끊기지 않습니다.
//   · ArenaBackdrop — 콜로세움 · 네온 링 · 모래 바닥 · 횃불 · 부유 먼지
//   · ArenaFighter  — 무기·방어구·장신구·강화 단계가 그대로 반영되는 2D 검객
//   · ArenaItemIcon — 장비 9종 전용 아이콘
//   · ArenaBattleStage / ArenaShowcase — 배경 + 두 검객 + 체력 바 + 타격 연출
// ---------------------------------------------------------------------------

const Color _mint = Color(0xFF4FD1C5);
const Color _blue = Color(0xFF60A5FA);
const Color _violet = Color(0xFFC084FC);
const Color _gold = Color(0xFFF6C85F);
const Color _rose = Color(0xFFFB7185);

const Color _skin = Color(0xFFF3CFAE);
const Color _skinShade = Color(0xFFD9A981);
const Color _leather = Color(0xFF8B5E3C);
const Color _leatherDark = Color(0xFF5E3D26);
const Color _steel = Color(0xFFCBD5E1);
const Color _steelDark = Color(0xFF64748B);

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
  });

  final String? weaponId;
  final String? armorId;
  final String? accessoryId;

  /// slot('weapon'/'armor'/'accessory') → 강화 레벨(+0~+10)
  final Map<String, int> levels;

  /// AI 난이도 띠 등에 쓰는 강조색.
  final Color? tint;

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

  @override
  Widget build(BuildContext context) {
    return CustomPaint(
      painter: _FighterPainter(
        look: look,
        facingLeft: facingLeft,
        pose: pose,
        hit: hit,
        idlePhase: idlePhase,
        showAura: showAura,
      ),
      size: Size.infinite,
    );
  }
}

class _FighterPainter extends CustomPainter {
  _FighterPainter({
    required this.look,
    required this.facingLeft,
    required this.pose,
    required this.hit,
    required this.idlePhase,
    required this.showAura,
  });

  final ArenaLook look;
  final bool facingLeft;
  final double pose;
  final double hit;
  final double idlePhase;
  final bool showAura;

  @override
  void paint(Canvas canvas, Size size) {
    final scale = math.min(size.width / 100, size.height / 120);
    final dx = (size.width - 100 * scale) / 2;
    final dy = size.height - 120 * scale;

    canvas.save();
    canvas.translate(dx, dy);
    canvas.scale(scale);

    if (facingLeft) {
      canvas.translate(100, 0);
      canvas.scale(-1, 1);
    }

    final breath = math.sin(idlePhase * math.pi * 2);
    final lunge = pose * 9;
    final recoil = -hit * 7;

    canvas.save();
    canvas.translate(lunge + recoil, -pose * 3 + breath * 0.8);

    if (showAura) _paintAura(canvas);
    _paintShadow(canvas);
    _paintLegs(canvas, breath);
    _paintAccessoryBack(canvas);
    _paintTorso(canvas);
    _paintArmAndWeapon(canvas);
    _paintHead(canvas, breath);
    _paintAccessoryFront(canvas);

    if (hit > 0) {
      final flash = Paint()
        ..color = _rose.withValues(alpha: 0.45 * hit)
        ..blendMode = BlendMode.plus;
      canvas.drawRRect(
        RRect.fromRectAndRadius(
          const Rect.fromLTWH(24, 24, 52, 84),
          const Radius.circular(20),
        ),
        flash,
      );
    }
    canvas.restore();
    canvas.restore();
  }

  void _paintAura(Canvas canvas) {
    final strength = look.auraStrength;
    if (strength <= 0) return;
    final color = look.auraColor;
    final radius = 44.0 + look.maxLevel * 0.9;
    final rect = Rect.fromCircle(center: const Offset(52, 66), radius: radius);
    canvas.drawCircle(
      const Offset(52, 66),
      radius,
      Paint()
        ..shader = RadialGradient(
          colors: [
            color.withValues(alpha: strength * 0.85),
            color.withValues(alpha: strength * 0.28),
            Colors.transparent,
          ],
          stops: const [0.15, 0.55, 1],
        ).createShader(rect),
    );
    if (look.maxLevel >= 4) {
      final sparks = look.maxLevel;
      for (var i = 0; i < sparks; i++) {
        final angle = idlePhase * math.pi * 2 + i * (math.pi * 2 / sparks);
        final orbit = 30.0 + (i.isEven ? 10 : 0);
        final center = Offset(
          52 + math.cos(angle) * orbit,
          66 + math.sin(angle) * orbit * 0.85,
        );
        canvas.drawCircle(
          center,
          look.maxLevel >= 7 ? 2.4 : 1.7,
          Paint()..color = color.withValues(alpha: 0.75),
        );
      }
    }
  }

  void _paintShadow(Canvas canvas) {
    canvas.drawOval(
      Rect.fromCenter(
        center: const Offset(50, 112),
        width: 44 + pose * 8,
        height: 10,
      ),
      Paint()..color = Colors.black.withValues(alpha: 0.42),
    );
  }

  void _paintLegs(Canvas canvas, double breath) {
    final leg = Paint()..color = const Color(0xFF2B2F45);
    final stride = pose * 4;
    canvas.drawRRect(
      RRect.fromRectAndRadius(
        Rect.fromLTWH(39 - stride, 88, 11, 22),
        const Radius.circular(5),
      ),
      leg,
    );
    canvas.drawRRect(
      RRect.fromRectAndRadius(
        Rect.fromLTWH(52 + stride * 0.4, 88, 11, 22),
        const Radius.circular(5),
      ),
      leg,
    );
    final boot = Paint()..color = const Color(0xFF1B1E2E);
    canvas.drawRRect(
      RRect.fromRectAndRadius(
        Rect.fromLTWH(37 - stride, 104, 15, 7),
        const Radius.circular(3),
      ),
      boot,
    );
    canvas.drawRRect(
      RRect.fromRectAndRadius(
        Rect.fromLTWH(51 + stride * 0.4, 104, 15, 7),
        const Radius.circular(3),
      ),
      boot,
    );
  }

  void _paintTorso(Canvas canvas) {
    final armor = look.armorId;
    final TorsoColors colors = switch (armor) {
      'armor_leather' => const TorsoColors(_leather, _leatherDark),
      'armor_chain' => const TorsoColors(_steelDark, Color(0xFF3B4757)),
      'armor_dragon' => const TorsoColors(Color(0xFF6D2A52), Color(0xFF3B1530)),
      'loot_slime_bulwark' => const TorsoColors(Color(0xFF2F6B4F), Color(0xFF173A2A)),
      'loot_hawk_plate' => const TorsoColors(Color(0xFF4C3A6B), Color(0xFF241A38)),
      'loot_sidecar_exosuit' => const TorsoColors(Color(0xFF7A5A1E), Color(0xFF3B2A0C)),
      _ => const TorsoColors(Color(0xFF35405C), Color(0xFF232A3D)),
    };
    final body = RRect.fromRectAndRadius(
      const Rect.fromLTWH(34, 54, 33, 38),
      const Radius.circular(11),
    );
    canvas.drawRRect(
      body,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [colors.light, colors.dark],
        ).createShader(body.outerRect),
    );

    // 어깨 받침
    final shoulder = Paint()..color = colors.dark;
    canvas.drawCircle(const Offset(35, 58), 7, shoulder);
    canvas.drawCircle(const Offset(66, 58), 7, shoulder);

    if (armor == 'armor_leather') {
      final strap = Paint()
        ..color = const Color(0xFF3E2717)
        ..strokeWidth = 2.4
        ..strokeCap = StrokeCap.round;
      canvas.drawLine(const Offset(38, 60), const Offset(62, 78), strap);
      canvas.drawLine(const Offset(62, 60), const Offset(38, 78), strap);
      canvas.drawRRect(
        RRect.fromRectAndRadius(
          const Rect.fromLTWH(34, 74, 33, 4),
          const Radius.circular(2),
        ),
        Paint()..color = const Color(0xFFC9A227),
      );
    } else if (armor == 'armor_chain') {
      final link = Paint()..color = const Color(0xFFB6C2D2).withValues(alpha: 0.6);
      for (var row = 0; row < 4; row++) {
        for (var col = 0; col < 5; col++) {
          final x = 38.0 + col * 6 + (row.isEven ? 0 : 3);
          final y = 60.0 + row * 7;
          canvas.drawCircle(Offset(x, y), 1.5, link);
        }
      }
      // 어깨 갑철
      canvas.drawRRect(
        RRect.fromRectAndRadius(
          const Rect.fromLTWH(28, 52, 14, 9),
          const Radius.circular(5),
        ),
        Paint()..color = const Color(0xFF8FA0B5),
      );
      canvas.drawRRect(
        RRect.fromRectAndRadius(
          const Rect.fromLTWH(59, 52, 14, 9),
          const Radius.circular(5),
        ),
        Paint()..color = const Color(0xFF8FA0B5),
      );
    } else if (armor == 'armor_dragon') {
      // 비늘
      final scale = Paint()
        ..color = const Color(0xFFE7A0C6).withValues(alpha: 0.45)
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1;
      for (var row = 0; row < 4; row++) {
        for (var col = 0; col < 4; col++) {
          final x = 38.0 + col * 7 + (row.isEven ? 0 : 3.5);
          final y = 60.0 + row * 7;
          canvas.drawArc(
            Rect.fromCircle(center: Offset(x, y), radius: 4),
            math.pi,
            math.pi,
            false,
            scale,
          );
        }
      }
      // 가슴 보석
      canvas.drawCircle(
        const Offset(50.5, 66),
        3.4,
        Paint()..color = const Color(0xFFFF6FA5),
      );
      // 어깨 뿔
      final spike = Paint()..color = const Color(0xFFEFA9CC);
      final left = Path()
        ..moveTo(30, 54)
        ..lineTo(24, 44)
        ..lineTo(34, 50)
        ..close();
      final right = Path()
        ..moveTo(71, 54)
        ..lineTo(77, 44)
        ..lineTo(67, 50)
        ..close();
      canvas.drawPath(left, spike);
      canvas.drawPath(right, spike);
    } else {
      // 맨몸 튜닉 — 허리띠만
      canvas.drawRRect(
        RRect.fromRectAndRadius(
          const Rect.fromLTWH(34, 74, 33, 4),
          const Radius.circular(2),
        ),
        Paint()..color = const Color(0xFF6B7A99),
      );
    }
  }

  void _paintArmAndWeapon(Canvas canvas) {
    final weapon = look.weaponId;
    canvas.save();
    // 어깨를 축으로 검이 내려찍는 궤적
    canvas.translate(64, 60);
    canvas.rotate(-0.5 + pose * 1.35);
    canvas.translate(-64, -60);

    // 팔
    final arm = Paint()
      ..color = _skin
      ..strokeWidth = 6
      ..strokeCap = StrokeCap.round;
    canvas.drawLine(const Offset(63, 60), const Offset(72, 70), arm);
    canvas.drawCircle(const Offset(72, 70), 3.6, Paint()..color = _skinShade);

    const hand = Offset(73, 70);
    switch (weapon) {
      case 'weapon_branch':
        final stick = Paint()
          ..color = _leather
          ..strokeWidth = 3.6
          ..strokeCap = StrokeCap.round;
        canvas.drawLine(hand, const Offset(86, 40), stick);
        final leaf = Paint()..color = const Color(0xFF7BC67E);
        canvas.drawOval(
          Rect.fromCenter(center: const Offset(84, 42), width: 6, height: 3.4),
          leaf,
        );
        canvas.drawOval(
          Rect.fromCenter(center: const Offset(88, 47), width: 5.4, height: 3),
          leaf,
        );
      case 'weapon_steel':
        _drawBlade(
          canvas,
          hand: hand,
          tip: const Offset(88, 34),
          width: 4.2,
          color: _steel,
          glow: _blue,
        );
      case 'weapon_meteor':
        _drawBlade(
          canvas,
          hand: hand,
          tip: const Offset(92, 26),
          width: 7,
          color: const Color(0xFFE9D5FF),
          glow: _violet,
          glowWidth: 14,
        );
        // 유성 꼬리 별빛
        canvas.drawCircle(
          const Offset(84, 40),
          1.8,
          Paint()..color = Colors.white.withValues(alpha: 0.85),
        );
        canvas.drawCircle(
          const Offset(89, 31),
          1.3,
          Paint()..color = _violet.withValues(alpha: 0.9),
        );
      case 'loot_short_slash':
      case 'loot_inventory_cannon':
      case 'loot_margincall_scythe':
      case 'loot_blackswan_sword':
        _drawBlade(
          canvas,
          hand: hand,
          tip: const Offset(93, 25),
          width: 8,
          color: _steel,
          glow: _gold,
          glowWidth: 13,
          guard: 7,
        );
      default:
        canvas.drawCircle(hand, 4.2, Paint()..color = _skinShade);
    }
    canvas.restore();
  }

  /// 폭이 있는 검신 — 손잡이에서 넓게 시작해 끝으로 갈수록 좁아지는 칼날.
  void _drawBlade(
    Canvas canvas, {
    required Offset hand,
    required Offset tip,
    required double width,
    required Color color,
    required Color glow,
    double glowWidth = 9,
    double guard = 6,
  }) {
    final dir = tip - hand;
    final len = dir.distance;
    final unit = dir / len;
    final normal = Offset(-unit.dy, unit.dx);
    final base = hand + unit * 2;
    final shoulder = base + unit * (len * 0.62);
    final blade = Path()
      ..moveTo(base.dx + normal.dx * width * 0.5, base.dy + normal.dy * width * 0.5)
      ..lineTo(
        shoulder.dx + normal.dx * width * 0.42,
        shoulder.dy + normal.dy * width * 0.42,
      )
      ..lineTo(tip.dx, tip.dy)
      ..lineTo(
        shoulder.dx - normal.dx * width * 0.42,
        shoulder.dy - normal.dy * width * 0.42,
      )
      ..lineTo(base.dx - normal.dx * width * 0.5, base.dy - normal.dy * width * 0.5)
      ..close();

    canvas.drawPath(
      blade,
      Paint()
        ..color = glow.withValues(alpha: 0.30)
        ..maskFilter = MaskFilter.blur(BlurStyle.normal, glowWidth * 0.35),
    );
    canvas.drawPath(
      blade,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment(-normal.dx, -normal.dy),
          end: Alignment(normal.dx, normal.dy),
          colors: [color, Colors.white, color.withValues(alpha: 0.85)],
          stops: const [0, 0.45, 1],
        ).createShader(Rect.fromPoints(base, tip)),
    );
    // 날의 중앙 홈
    canvas.drawLine(
      base + unit * (len * 0.08),
      shoulder + unit * (len * 0.02),
      Paint()
        ..color = Colors.white.withValues(alpha: 0.55)
        ..strokeWidth = width * 0.16
        ..strokeCap = StrokeCap.round,
    );
    // 가드 + 손잡이
    canvas.drawLine(
      hand + normal * guard,
      hand - normal * guard,
      Paint()
        ..color = _gold
        ..strokeWidth = 2.6
        ..strokeCap = StrokeCap.round,
    );
    canvas.drawLine(
      hand,
      hand - unit * 6,
      Paint()
        ..color = _leatherDark
        ..strokeWidth = 3
        ..strokeCap = StrokeCap.round,
    );
  }

  void _paintHead(Canvas canvas, double breath) {
    final head = Offset(50, 40 + breath * 0.4);
    // 목
    canvas.drawRect(
      const Rect.fromLTWH(46, 46, 8, 8),
      Paint()..color = _skinShade,
    );
    canvas.drawCircle(head, 13.4, Paint()..color = _skin);
    // 헬멧 — 방어구 티어에 맞춰 씌웁니다.
    final armor = look.armorId;
    if (armor == 'armor_dragon') {
      final helm = Path()
        ..moveTo(36.6, 40)
        ..quadraticBezierTo(50, 20, 63.4, 40)
        ..lineTo(63.4, 42)
        ..quadraticBezierTo(50, 32, 36.6, 42)
        ..close();
      canvas.drawPath(helm, Paint()..color = const Color(0xFF8B2C63));
      final horn = Paint()..color = const Color(0xFFF1B3D2);
      final leftHorn = Path()
        ..moveTo(39, 31)
        ..quadraticBezierTo(31, 22, 36, 18)
        ..quadraticBezierTo(40, 25, 44, 28)
        ..close();
      final rightHorn = Path()
        ..moveTo(61, 31)
        ..quadraticBezierTo(69, 22, 64, 18)
        ..quadraticBezierTo(60, 25, 56, 28)
        ..close();
      canvas.drawPath(leftHorn, horn);
      canvas.drawPath(rightHorn, horn);
    } else if (armor == 'armor_chain') {
      canvas.drawArc(
        Rect.fromCircle(center: head, radius: 13.8),
        math.pi * 1.02,
        math.pi * 0.96,
        true,
        Paint()..color = const Color(0xFF9AA9BD),
      );
      canvas.drawRect(
        const Rect.fromLTWH(47, 33, 6, 10),
        Paint()..color = const Color(0xFFB8C6D8),
      );
    } else {
      // 머리카락
      canvas.drawArc(
        Rect.fromCircle(center: head.translate(0, -1), radius: 13.4),
        math.pi * 1.05,
        math.pi * 0.9,
        true,
        Paint()..color = const Color(0xFF3A2A28),
      );
    }
    // 눈 — 결투 중에는 상대를 똑바로 봅니다.
    final eyeGlow = look.maxLevel >= 7 ? _gold : Colors.white;
    canvas.drawCircle(
      head.translate(5, 1),
      2.1,
      Paint()..color = const Color(0xFF1B1220),
    );
    canvas.drawCircle(head.translate(5.6, 0.6), 0.9, Paint()..color = eyeGlow);
  }

  void _paintAccessoryBack(Canvas canvas) {
    if (look.accessoryId != 'accessory_abyss') return;
    final center = const Offset(28, 58);
    canvas.drawCircle(
      center,
      9,
      Paint()
        ..shader = RadialGradient(
          colors: [_violet.withValues(alpha: 0.55), Colors.transparent],
        ).createShader(Rect.fromCircle(center: center, radius: 9)),
    );
    canvas.drawCircle(center, 4, Paint()..color = const Color(0xFF2B1240));
    canvas.drawCircle(
      center,
      4,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1
        ..color = _violet,
    );
  }

  void _paintAccessoryFront(Canvas canvas) {
    switch (look.accessoryId) {
      case 'accessory_luck':
        const center = Offset(58, 72);
        canvas.drawCircle(
          center,
          3.2,
          Paint()
            ..style = PaintingStyle.stroke
            ..strokeWidth = 1.6
            ..color = _gold,
        );
        canvas.drawCircle(center.translate(2.6, -2.6), 1, Paint()..color = Colors.white);
      case 'loot_mob_signet':
        const signet = Offset(58, 72);
        canvas.drawCircle(signet, 3.6, Paint()..color = _blue.withValues(alpha: 0.85));
        canvas.drawCircle(
          signet,
          3.6,
          Paint()
            ..style = PaintingStyle.stroke
            ..strokeWidth = 1.3
            ..color = _gold,
        );
      case 'loot_hydra_eye':
      case 'loot_leviathan_heart':
        canvas.drawCircle(
          const Offset(50, 74),
          3.4,
          Paint()..color = _violet.withValues(alpha: 0.9),
        );
      case 'accessory_storm':
        final chain = Paint()
          ..color = const Color(0xFFB9C6D8)
          ..style = PaintingStyle.stroke
          ..strokeWidth = 1.2;
        canvas.drawArc(
          Rect.fromCenter(center: const Offset(50, 52), width: 16, height: 14),
          math.pi * 0.15,
          math.pi * 0.7,
          false,
          chain,
        );
        final bolt = Path()
          ..moveTo(50, 54)
          ..lineTo(46.5, 61)
          ..lineTo(50.5, 61)
          ..lineTo(48.5, 67)
          ..lineTo(54.5, 59)
          ..lineTo(50.6, 59)
          ..close();
        canvas.drawPath(bolt, Paint()..color = const Color(0xFFFFE066));
    }
  }

  @override
  bool shouldRepaint(covariant _FighterPainter old) =>
      old.look != look ||
      old.facingLeft != facingLeft ||
      old.pose != pose ||
      old.hit != hit ||
      old.idlePhase != idlePhase ||
      old.showAura != showAura;
}

class TorsoColors {
  const TorsoColors(this.light, this.dark);

  final Color light;
  final Color dark;
}

// ---------------------------------------------------------------------------
// 장비 아이콘 9종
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
    return SizedBox(
      width: size,
      height: size,
      child: CustomPaint(
        painter: _ItemIconPainter(
          itemId: itemId,
          tier: resolvedTier,
          glow: glow,
        ),
        size: Size.square(size),
      ),
    );
  }
}

class _ItemIconPainter extends CustomPainter {
  _ItemIconPainter({
    required this.itemId,
    required this.tier,
    required this.glow,
  });

  final String itemId;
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

    // 아이콘은 0~1 정규 좌표로 그린 뒤 타일 안쪽에 맞춰 확대합니다.
    canvas.save();
    canvas.translate(s * 0.18, s * 0.18);
    canvas.scale(s * 0.64);
    switch (itemId) {
      case 'weapon_branch':
        _branch(canvas);
      case 'weapon_steel':
        _sword(canvas, const Color(0xFFE2E8F0), const Color(0xFF94A3B8));
      case 'weapon_meteor':
        _meteorSword(canvas);
      case 'armor_leather':
        _vest(canvas, const Color(0xFF9A6840), const Color(0xFF6B4526));
      case 'armor_chain':
        _chainMail(canvas);
      case 'armor_dragon':
        _dragonPlate(canvas);
      case 'accessory_luck':
        _ring(canvas);
      case 'accessory_storm':
        _necklace(canvas);
      case 'accessory_abyss':
        _amulet(canvas);
      case 'loot_slime_bulwark':
        _dragonPlate(canvas);
      case 'loot_mob_signet':
        _ring(canvas);
      case 'loot_short_slash':
        _sword(canvas, const Color(0xFFBFDBFE), const Color(0xFF3B82F6));
      case 'loot_hawk_plate':
        _chainMail(canvas);
      case 'loot_hydra_eye':
        _amulet(canvas);
      case 'loot_inventory_cannon':
        _meteorSword(canvas);
      case 'loot_leviathan_heart':
        _amulet(canvas);
      case 'loot_margincall_scythe':
        _meteorSword(canvas);
      case 'loot_sidecar_exosuit':
        _dragonPlate(canvas);
      case 'loot_blackswan_sword':
        _meteorSword(canvas);
      default:
        _sword(canvas, const Color(0xFFE2E8F0), const Color(0xFF94A3B8));
    }
    canvas.restore();
  }

  void _branch(Canvas canvas) {
    final stick = Paint()
      ..color = _leather
      ..strokeWidth = 0.11
      ..strokeCap = StrokeCap.round;
    canvas.drawLine(const Offset(0.22, 0.82), const Offset(0.78, 0.20), stick);
    final leaf = Paint()..color = const Color(0xFF7BC67E);
    canvas.drawOval(
      Rect.fromCenter(center: const Offset(0.63, 0.28), width: 0.30, height: 0.16),
      leaf,
    );
    canvas.drawOval(
      Rect.fromCenter(center: const Offset(0.42, 0.44), width: 0.26, height: 0.14),
      leaf,
    );
    canvas.drawCircle(
      const Offset(0.24, 0.80),
      0.06,
      Paint()..color = _leatherDark,
    );
  }

  /// 아이콘용 칼날 — 검신·가드·손잡이·폼멜이 한눈에 읽히도록 그립니다.
  void _bladeShape(
    Canvas canvas, {
    required Offset hand,
    required Offset tip,
    required double width,
    required Color light,
    required Color shade,
    Color? glow,
  }) {
    final dir = tip - hand;
    final len = dir.distance;
    final unit = dir / len;
    final normal = Offset(-unit.dy, unit.dx);
    final base = hand + unit * 0.02;
    final shoulder = base + unit * (len * 0.66);
    final path = Path()
      ..moveTo(
        base.dx + normal.dx * width * 0.5,
        base.dy + normal.dy * width * 0.5,
      )
      ..lineTo(
        shoulder.dx + normal.dx * width * 0.40,
        shoulder.dy + normal.dy * width * 0.40,
      )
      ..lineTo(tip.dx, tip.dy)
      ..lineTo(
        shoulder.dx - normal.dx * width * 0.40,
        shoulder.dy - normal.dy * width * 0.40,
      )
      ..lineTo(
        base.dx - normal.dx * width * 0.5,
        base.dy - normal.dy * width * 0.5,
      )
      ..close();
    if (glow != null) {
      canvas.drawPath(
        path,
        Paint()
          ..color = glow.withValues(alpha: 0.55)
          ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 0.06),
      );
    }
    canvas.drawPath(
      path,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment(-normal.dx, -normal.dy),
          end: Alignment(normal.dx, normal.dy),
          colors: [shade, light, Colors.white],
          stops: const [0, 0.55, 1],
        ).createShader(Rect.fromPoints(hand, tip)),
    );
    canvas.drawLine(
      base + unit * (len * 0.10),
      shoulder,
      Paint()
        ..color = Colors.white.withValues(alpha: 0.6)
        ..strokeWidth = 0.018
        ..strokeCap = StrokeCap.round,
    );
    // 가드
    canvas.drawLine(
      hand + normal * 0.13,
      hand - normal * 0.13,
      Paint()
        ..color = _gold
        ..strokeWidth = 0.055
        ..strokeCap = StrokeCap.round,
    );
    // 손잡이 + 폼멜
    canvas.drawLine(
      hand,
      hand - unit * 0.15,
      Paint()
        ..color = _leatherDark
        ..strokeWidth = 0.065
        ..strokeCap = StrokeCap.round,
    );
    canvas.drawCircle(hand - unit * 0.17, 0.04, Paint()..color = _gold);
  }

  void _sword(Canvas canvas, Color blade, Color shade) {
    _bladeShape(
      canvas,
      hand: const Offset(0.26, 0.72),
      tip: const Offset(0.80, 0.08),
      width: 0.16,
      light: blade,
      shade: shade,
    );
  }

  void _meteorSword(Canvas canvas) {
    _bladeShape(
      canvas,
      hand: const Offset(0.22, 0.74),
      tip: const Offset(0.82, 0.06),
      width: 0.24,
      light: const Color(0xFFE9D5FF),
      shade: const Color(0xFF7C3AED),
      glow: _violet,
    );
    canvas.drawCircle(
      const Offset(0.34, 0.60),
      0.03,
      Paint()..color = Colors.white.withValues(alpha: 0.9),
    );
    canvas.drawCircle(
      const Offset(0.46, 0.42),
      0.022,
      Paint()..color = _violet.withValues(alpha: 0.9),
    );
    canvas.drawCircle(
      const Offset(0.62, 0.26),
      0.016,
      Paint()..color = Colors.white.withValues(alpha: 0.75),
    );
  }

  void _vest(Canvas canvas, Color light, Color dark) {
    final vest = Path()
      ..moveTo(0.28, 0.22)
      ..lineTo(0.72, 0.22)
      ..lineTo(0.80, 0.80)
      ..lineTo(0.50, 0.88)
      ..lineTo(0.20, 0.80)
      ..close();
    canvas.drawPath(
      vest,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [light, dark],
        ).createShader(const Rect.fromLTWH(0.2, 0.2, 0.6, 0.7)),
    );
    final strap = Paint()
      ..color = const Color(0xFF3E2717)
      ..strokeWidth = 0.045;
    canvas.drawLine(const Offset(0.30, 0.26), const Offset(0.62, 0.72), strap);
    canvas.drawLine(const Offset(0.70, 0.26), const Offset(0.38, 0.72), strap);
    canvas.drawRect(
      const Rect.fromLTWH(0.20, 0.66, 0.60, 0.05),
      Paint()..color = _gold,
    );
  }

  void _chainMail(Canvas canvas) {
    final plate = Path()
      ..moveTo(0.28, 0.20)
      ..lineTo(0.72, 0.20)
      ..lineTo(0.78, 0.74)
      ..lineTo(0.50, 0.86)
      ..lineTo(0.22, 0.74)
      ..close();
    canvas.drawPath(plate, Paint()..color = const Color(0xFF56637A));
    final link = Paint()..color = const Color(0xFFCBD5E1).withValues(alpha: 0.85);
    for (var row = 0; row < 4; row++) {
      for (var col = 0; col < 3; col++) {
        final x = 0.34 + col * 0.16 + (row.isEven ? 0 : 0.08);
        final y = 0.30 + row * 0.13;
        canvas.drawCircle(Offset(x, y), 0.035, link);
      }
    }
    // 어깨 받침
    canvas.drawArc(
      const Rect.fromLTWH(0.14, 0.16, 0.24, 0.22),
      math.pi,
      math.pi,
      true,
      Paint()..color = const Color(0xFF8FA0B5),
    );
    canvas.drawArc(
      const Rect.fromLTWH(0.62, 0.16, 0.24, 0.22),
      math.pi,
      math.pi,
      true,
      Paint()..color = const Color(0xFF8FA0B5),
    );
  }

  void _dragonPlate(Canvas canvas) {
    final plate = Path()
      ..moveTo(0.28, 0.20)
      ..lineTo(0.72, 0.20)
      ..lineTo(0.80, 0.72)
      ..lineTo(0.50, 0.88)
      ..lineTo(0.20, 0.72)
      ..close();
    canvas.drawPath(
      plate,
      Paint()
        ..shader = const LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [Color(0xFF8B2C63), Color(0xFF3B1530)],
        ).createShader(const Rect.fromLTWH(0.2, 0.2, 0.6, 0.7)),
    );
    final scale = Paint()
      ..color = const Color(0xFFF1B3D2).withValues(alpha: 0.7)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 0.028;
    for (var row = 0; row < 3; row++) {
      for (var col = 0; col < 3; col++) {
        final x = 0.36 + col * 0.14 + (row.isEven ? 0 : 0.07);
        final y = 0.32 + row * 0.13;
        canvas.drawArc(
          Rect.fromCircle(center: Offset(x, y), radius: 0.07),
          math.pi,
          math.pi,
          false,
          scale,
        );
      }
    }
    canvas.drawCircle(const Offset(0.50, 0.46), 0.055, Paint()..color = const Color(0xFFFF6FA5));
    // 뿔
    final horn = Paint()..color = const Color(0xFFF1B3D2);
    final left = Path()
      ..moveTo(0.28, 0.22)
      ..lineTo(0.14, 0.10)
      ..lineTo(0.24, 0.28)
      ..close();
    final right = Path()
      ..moveTo(0.72, 0.22)
      ..lineTo(0.86, 0.10)
      ..lineTo(0.76, 0.28)
      ..close();
    canvas.drawPath(left, horn);
    canvas.drawPath(right, horn);
  }

  void _ring(Canvas canvas) {
    final band = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 0.10
      ..color = _gold;
    canvas.drawCircle(const Offset(0.50, 0.58), 0.26, band);
    final gem = Path()
      ..moveTo(0.50, 0.16)
      ..lineTo(0.60, 0.28)
      ..lineTo(0.50, 0.40)
      ..lineTo(0.40, 0.28)
      ..close();
    canvas.drawPath(
      gem,
      Paint()
        ..shader = const LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [Color(0xFFCFEFFF), Color(0xFF39A0D6)],
        ).createShader(const Rect.fromLTWH(0.4, 0.16, 0.2, 0.24)),
    );
    canvas.drawCircle(const Offset(0.46, 0.24), 0.025, Paint()..color = Colors.white);
  }

  void _necklace(Canvas canvas) {
    final chain = Paint()
      ..color = const Color(0xFFB9C6D8)
      ..strokeWidth = 0.045
      ..style = PaintingStyle.stroke;
    canvas.drawArc(
      const Rect.fromLTWH(0.18, 0.14, 0.64, 0.56),
      0.15,
      math.pi - 0.3,
      false,
      chain,
    );
    final bolt = Path()
      ..moveTo(0.54, 0.40)
      ..lineTo(0.40, 0.64)
      ..lineTo(0.50, 0.64)
      ..lineTo(0.44, 0.84)
      ..lineTo(0.62, 0.58)
      ..lineTo(0.52, 0.58)
      ..close();
    canvas.drawPath(bolt, Paint()..color = const Color(0xFFFFE066));
    canvas.drawPath(
      bolt,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 0.02
        ..color = const Color(0xFFFFF6C2),
    );
  }

  void _amulet(Canvas canvas) {
    final frame = Path()
      ..moveTo(0.50, 0.10)
      ..lineTo(0.82, 0.34)
      ..lineTo(0.70, 0.82)
      ..lineTo(0.30, 0.82)
      ..lineTo(0.18, 0.34)
      ..close();
    canvas.drawPath(
      frame,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 0.055
        ..color = _violet,
    );
    final orb = Rect.fromCircle(center: const Offset(0.50, 0.50), radius: 0.19);
    canvas.drawCircle(
      const Offset(0.50, 0.50),
      0.19,
      Paint()
        ..shader = const RadialGradient(
          colors: [Color(0xFFE9D5FF), Color(0xFF7C3AED)],
        ).createShader(orb),
    );
    canvas.drawCircle(const Offset(0.44, 0.44), 0.04, Paint()..color = Colors.white.withValues(alpha: 0.85));
  }

  @override
  bool shouldRepaint(covariant _ItemIconPainter old) =>
      old.itemId != itemId || old.tier != tier || old.glow != glow;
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
