import 'package:flutter/material.dart';

// ---------------------------------------------------------------------------
// 아레나 도트 스프라이트 (CC0)
//
// 모든 그림은 상업적 이용이 자유로운 CC0 1.0 팩에서 잘라 왔습니다.
//   · 0x72 DungeonTileset II v1.7 — 캐릭터·몬스터·보스 (https://0x72.itch.io/dungeontileset-ii)
//   · ChikenwingJJA 16x16 item and weapon tiles — 장비 아이콘
//     (https://opengameart.org/content/16x16-item-and-weapon-tiles)
// 출처·라이선스 전문은 `assets/sprites/CREDITS_CC0.md`, 자르는 스크립트는
// `scripts/arena_sprites_build.py` 에 있습니다.
//
// 픽셀 아트는 확대할 때 보간하면 뭉개지므로 항상 FilterQuality.none 으로 그립니다.
// ---------------------------------------------------------------------------

const String _spriteDir = 'assets/sprites';

/// 스프라이트 한 장의 표시 방법 — 파일, 틴트, 상대 크기, 오라 색.
@immutable
class ArenaSpriteSpec {
  const ArenaSpriteSpec({
    required this.asset,
    required this.label,
    this.tint,
    this.heightFactor = 1,
    this.aura = const Color(0xFFC084FC),
  });

  /// `assets/sprites/...` 경로.
  final String asset;

  /// 이 그림이 무엇인지(테스트·디버그용).
  final String label;

  /// 원본 색 위에 곱하는 색. 같은 그림을 보스별로 다르게 보이게 할 때 씁니다.
  final Color? tint;

  /// 기준 높이에 대한 배율(큰 몬스터는 작게, 작은 몬스터는 크게).
  final double heightFactor;

  /// 뒤에 깔리는 오라 색.
  final Color aura;
}

// ---------------------------------------------------------------------------
// 내 캐릭터 — 방어구 슬롯에 따라 몸이 바뀝니다.
// ---------------------------------------------------------------------------

const ArenaSpriteSpec _heroRanger = ArenaSpriteSpec(
  asset: '$_spriteDir/hero_ranger.png',
  label: '내 캐릭터 · 가벼운 차림',
);
const ArenaSpriteSpec _heroWarrior = ArenaSpriteSpec(
  asset: '$_spriteDir/hero_warrior.png',
  label: '내 캐릭터 · 가죽 갑옷',
);
const ArenaSpriteSpec _heroKnight = ArenaSpriteSpec(
  asset: '$_spriteDir/hero_knight.png',
  label: '내 캐릭터 · 사슬 갑옷',
);
const ArenaSpriteSpec _heroKnightHeavy = ArenaSpriteSpec(
  asset: '$_spriteDir/hero_knight_heavy.png',
  label: '내 캐릭터 · 판금 갑옷',
);
const ArenaSpriteSpec _heroLizard = ArenaSpriteSpec(
  asset: '$_spriteDir/hero_lizard.png',
  label: '내 캐릭터 · 외골격',
);

/// 장착한 방어구 id → 내 캐릭터 스프라이트.
ArenaSpriteSpec heroSpriteForArmor(String? armorId) {
  switch (armorId) {
    case 'armor_leather':
      return _heroWarrior;
    case 'armor_chain':
      return _heroKnight;
    case 'armor_dragon':
      return _heroKnightHeavy;
    case 'loot_slime_bulwark':
      return const ArenaSpriteSpec(
        asset: '$_spriteDir/hero_warrior.png',
        label: '내 캐릭터 · 물타기 갑주',
        tint: Color(0xFFB8F5D2),
      );
    case 'loot_hawk_plate':
      return const ArenaSpriteSpec(
        asset: '$_spriteDir/hero_knight_heavy.png',
        label: '내 캐릭터 · 매파의 골렘 판금',
        tint: Color(0xFFFFE6A8),
      );
    case 'loot_sidecar_exosuit':
      return const ArenaSpriteSpec(
        asset: '$_spriteDir/hero_lizard.png',
        label: '내 캐릭터 · 타이탄의 외골격',
        tint: Color(0xFFA8ECFF),
      );
    default:
      return _heroRanger;
  }
}

// ---------------------------------------------------------------------------
// 10개 구역의 일반 몬스터
// ---------------------------------------------------------------------------

const List<ArenaSpriteSpec> _zoneMonsters = <ArenaSpriteSpec>[
  ArenaSpriteSpec(
    asset: '$_spriteDir/mon_zone01.png',
    label: '풋내기 개미',
    tint: Color(0xFFC8F7D4),
    heightFactor: 0.92,
    aura: Color(0xFF4FD1C5),
  ),
  ArenaSpriteSpec(
    asset: '$_spriteDir/mon_zone02.png',
    label: '테마주 떡상꾼',
    tint: Color(0xFFFFD9A3),
    heightFactor: 0.95,
    aura: Color(0xFFF6C85F),
  ),
  ArenaSpriteSpec(
    asset: '$_spriteDir/mon_zone03.png',
    label: '그림자 매도꾼',
    tint: Color(0xFFB7C6E8),
    heightFactor: 0.95,
    aura: Color(0xFF60A5FA),
  ),
  ArenaSpriteSpec(
    asset: '$_spriteDir/mon_zone04.png',
    label: '금리 인상 요정',
    tint: Color(0xFFCDEFFF),
    heightFactor: 0.95,
    aura: Color(0xFF7DD3FC),
  ),
  ArenaSpriteSpec(
    asset: '$_spriteDir/mon_zone05.png',
    label: '실적 발표 유령',
    tint: Color(0xFFF2ECD8),
    heightFactor: 0.95,
    aura: Color(0xFFE2E8F0),
  ),
  ArenaSpriteSpec(
    asset: '$_spriteDir/mon_zone06.png',
    label: '웨이퍼 좀비',
    tint: Color(0xFFB6E7F5),
    heightFactor: 0.95,
    aura: Color(0xFF4FD1C5),
  ),
  ArenaSpriteSpec(
    asset: '$_spriteDir/mon_zone07.png',
    label: '환율 파도',
    tint: Color(0xFF9EB8FF),
    heightFactor: 0.9,
    aura: Color(0xFF60A5FA),
  ),
  ArenaSpriteSpec(
    asset: '$_spriteDir/mon_zone08.png',
    label: '레버리지 도깨비',
    tint: Color(0xFFC9A7FF),
    heightFactor: 0.9,
    aura: Color(0xFFC084FC),
  ),
  ArenaSpriteSpec(
    asset: '$_spriteDir/mon_zone09.png',
    label: '매매정지 골렘',
    tint: Color(0xFFE4C79B),
    aura: Color(0xFFF6C85F),
  ),
  ArenaSpriteSpec(
    asset: '$_spriteDir/mon_zone10.png',
    label: '황소의 그림자',
    tint: Color(0xFFA89BD8),
    aura: Color(0xFFFB7185),
  ),
];

// ---------------------------------------------------------------------------
// 10층 단위 보스 10종 — 보스마다 다른 몬스터 + 틴트 + 오라
// ---------------------------------------------------------------------------

const Map<int, ArenaSpriteSpec> _bosses = <int, ArenaSpriteSpec>{
  10: ArenaSpriteSpec(
    asset: '$_spriteDir/boss_stage010.png',
    label: '물타기 대왕 슬라임',
    tint: Color(0xFFA8F5C8),
    heightFactor: 1.02,
    aura: Color(0xFF4ADE80),
  ),
  20: ArenaSpriteSpec(
    asset: '$_spriteDir/boss_stage020.png',
    label: '작전세력 두목',
    tint: Color(0xFFFFD08A),
    aura: Color(0xFFF6C85F),
  ),
  30: ArenaSpriteSpec(
    asset: '$_spriteDir/boss_stage030.png',
    label: '무차입 공매도 기사',
    tint: Color(0xFF9FB6DC),
    aura: Color(0xFF60A5FA),
  ),
  40: ArenaSpriteSpec(
    asset: '$_spriteDir/boss_stage040.png',
    label: '매파 연준 골렘',
    tint: Color(0xFFE0D6BC),
    heightFactor: 1.12,
    aura: Color(0xFFFBBF24),
  ),
  50: ArenaSpriteSpec(
    asset: '$_spriteDir/boss_stage050.png',
    label: '어닝쇼크 히드라',
    tint: Color(0xFFA6F0B6),
    aura: Color(0xFF34D399),
  ),
  60: ArenaSpriteSpec(
    asset: '$_spriteDir/boss_stage060.png',
    label: '재고폭탄 메카',
    tint: Color(0xFFA8DDF0),
    heightFactor: 0.94,
    aura: Color(0xFF38BDF8),
  ),
  70: ArenaSpriteSpec(
    asset: '$_spriteDir/boss_stage070.png',
    label: '킹달러 레비아탄',
    tint: Color(0xFF93B0FF),
    aura: Color(0xFF3B82F6),
  ),
  80: ArenaSpriteSpec(
    asset: '$_spriteDir/boss_stage080.png',
    label: '마진콜 사신',
    tint: Color(0xFFC4A3FF),
    heightFactor: 1.06,
    aura: Color(0xFFC084FC),
  ),
  90: ArenaSpriteSpec(
    asset: '$_spriteDir/boss_stage090.png',
    label: '사이드카 타이탄',
    tint: Color(0xFFE8C08A),
    heightFactor: 0.92,
    aura: Color(0xFFF59E0B),
  ),
  100: ArenaSpriteSpec(
    asset: '$_spriteDir/boss_stage100.png',
    label: '블랙스완 드래곤',
    tint: Color(0xFF9B8AD8),
    heightFactor: 1.02,
    aura: Color(0xFFFB7185),
  ),
};

/// 층 번호 → 그 층에 나오는 몬스터(10층 단위는 보스).
ArenaSpriteSpec monsterSpriteForStage(int stage) {
  final value = stage < 1 ? 1 : stage;
  final zoneSlot = (value - 1) ~/ 10 % 10; // 101층 위는 구역을 다시 돌립니다.
  if (value % 10 == 0) {
    final boss = _bosses[(zoneSlot + 1) * 10];
    if (boss != null) return boss;
  }
  return _zoneMonsters[zoneSlot];
}

/// 10층 단위 보스 한 마리(보스 층이 아니면 null).
/// 101층 위의 보스도 10개 구역을 돌려 가며 같은 보스를 씁니다.
ArenaSpriteSpec? bossSpriteForStage(int stage) {
  if (stage < 1 || stage % 10 != 0) return null;
  final zoneSlot = (stage - 1) ~/ 10 % 10;
  return _bosses[(zoneSlot + 1) * 10];
}

/// 보스 10종의 스테이지 번호.
const List<int> arenaBossStages = <int>[10, 20, 30, 40, 50, 60, 70, 80, 90, 100];

// ---------------------------------------------------------------------------
// 장비 아이콘 19종 — 상점 9종 + 보스 드롭 10종
// ---------------------------------------------------------------------------

const Map<String, ArenaSpriteSpec> _items = <String, ArenaSpriteSpec>{
  'weapon_branch': ArenaSpriteSpec(asset: '$_spriteDir/item_weapon_branch.png', label: '튼튼한 나뭇가지'),
  'weapon_steel': ArenaSpriteSpec(asset: '$_spriteDir/item_weapon_steel.png', label: '강철 장검'),
  'weapon_meteor': ArenaSpriteSpec(asset: '$_spriteDir/item_weapon_meteor.png', label: '유성 대검'),
  'armor_leather': ArenaSpriteSpec(asset: '$_spriteDir/item_armor_leather.png', label: '가죽 조끼'),
  'armor_chain': ArenaSpriteSpec(asset: '$_spriteDir/item_armor_chain.png', label: '사슬 갑옷'),
  'armor_dragon': ArenaSpriteSpec(asset: '$_spriteDir/item_armor_dragon.png', label: '용비늘 판금'),
  'accessory_luck': ArenaSpriteSpec(asset: '$_spriteDir/item_accessory_luck.png', label: '행운의 반지'),
  'accessory_storm': ArenaSpriteSpec(asset: '$_spriteDir/item_accessory_storm.png', label: '번개의 목걸이'),
  'accessory_abyss': ArenaSpriteSpec(asset: '$_spriteDir/item_accessory_abyss.png', label: '심연의 부적'),
  'loot_slime_bulwark': ArenaSpriteSpec(asset: '$_spriteDir/item_loot_slime_bulwark.png', label: '물타기 갑주'),
  'loot_mob_signet': ArenaSpriteSpec(asset: '$_spriteDir/item_loot_mob_signet.png', label: '작전세력의 인장'),
  'loot_short_slash': ArenaSpriteSpec(asset: '$_spriteDir/item_loot_short_slash.png', label: '공매도 참격검'),
  'loot_hawk_plate': ArenaSpriteSpec(asset: '$_spriteDir/item_loot_hawk_plate.png', label: '매파의 골렘 판금'),
  'loot_hydra_eye': ArenaSpriteSpec(asset: '$_spriteDir/item_loot_hydra_eye.png', label: '히드라의 공포의 눈'),
  'loot_inventory_cannon': ArenaSpriteSpec(asset: '$_spriteDir/item_loot_inventory_cannon.png', label: '재고폭탄 캐논'),
  'loot_leviathan_heart': ArenaSpriteSpec(asset: '$_spriteDir/item_loot_leviathan_heart.png', label: '레비아탄의 심장'),
  'loot_margincall_scythe': ArenaSpriteSpec(asset: '$_spriteDir/item_loot_margincall_scythe.png', label: '마진콜 사신의 낫'),
  'loot_sidecar_exosuit': ArenaSpriteSpec(asset: '$_spriteDir/item_loot_sidecar_exosuit.png', label: '타이탄의 외골격'),
  'loot_blackswan_sword': ArenaSpriteSpec(asset: '$_spriteDir/item_loot_blackswan_sword.png', label: '블랙스완 드래곤 소드'),
};

/// 장비 id → 도트 아이콘. 모르는 id면 null(호출한 쪽이 대체 그림을 고릅니다).
ArenaSpriteSpec? itemSpriteFor(String? itemId) => itemId == null ? null : _items[itemId];

/// 테스트에서 모든 파일이 실제로 있는지 확인할 때 쓰는 전체 경로 목록.
List<String> get arenaAllSpriteAssets {
  final assets = <String>{};
  for (final spec in <ArenaSpriteSpec>[
    _heroRanger,
    _heroWarrior,
    _heroKnight,
    _heroKnightHeavy,
    _heroLizard,
    heroSpriteForArmor('loot_slime_bulwark'),
    heroSpriteForArmor('loot_hawk_plate'),
    heroSpriteForArmor('loot_sidecar_exosuit'),
    ..._zoneMonsters,
    ..._bosses.values,
    ..._items.values,
  ]) {
    assets.add(spec.asset);
  }
  return assets.toList()..sort();
}

// ---------------------------------------------------------------------------
// 그리기 도우미
// ---------------------------------------------------------------------------

/// 도트 한 장을 보간 없이 그립니다. 틴트는 원본 색에 곱해 집니다.
class ArenaPixelSprite extends StatelessWidget {
  const ArenaPixelSprite({
    super.key,
    required this.spec,
    this.height,
    this.width,
    this.fit = BoxFit.contain,
    this.flip = false,
    this.opacity = 1,
    this.flash,
  });

  final ArenaSpriteSpec spec;
  final double? height;
  final double? width;
  final BoxFit fit;
  final bool flip;
  final double opacity;

  /// 피격 번쩍임 색(있으면 그림 위에 덧씌웁니다).
  final Color? flash;

  @override
  Widget build(BuildContext context) {
    Widget image = Image.asset(
      spec.asset,
      height: height,
      width: width,
      fit: fit,
      filterQuality: FilterQuality.none,
      isAntiAlias: false,
      color: spec.tint,
      colorBlendMode: spec.tint == null ? null : BlendMode.modulate,
    );
    if (flash != null) {
      image = ColorFiltered(
        colorFilter: ColorFilter.mode(flash!, BlendMode.srcATop),
        child: image,
      );
    }
    if (flip) image = Transform.flip(flipX: true, child: image);
    if (opacity < 1) image = Opacity(opacity: opacity.clamp(0.0, 1.0), child: image);
    return image;
  }
}

/// 발밑에 깔리는 오라 — 색 원판 + 도트 느낌의 픽셀 링.
class ArenaAuraGlow extends StatelessWidget {
  const ArenaAuraGlow({
    super.key,
    required this.color,
    required this.size,
    this.strength = 0.4,
    this.phase = 0,
  });

  final Color color;
  final double size;
  final double strength;
  final double phase;

  @override
  Widget build(BuildContext context) {
    return IgnorePointer(
      child: SizedBox(
        width: size,
        height: size,
        child: CustomPaint(
          painter: _AuraPainter(color: color, strength: strength, phase: phase),
        ),
      ),
    );
  }
}

class _AuraPainter extends CustomPainter {
  _AuraPainter({required this.color, required this.strength, required this.phase});

  final Color color;
  final double strength;
  final double phase;

  @override
  void paint(Canvas canvas, Size size) {
    final center = Offset(size.width / 2, size.height * 0.52);
    final radius = size.shortestSide * 0.46;
    final pulse = 0.92 + 0.08 * (0.5 + 0.5 * (phase * 2 - 1).abs());
    final rect = Rect.fromCircle(center: center, radius: radius * pulse);
    canvas.drawCircle(
      center,
      radius * pulse,
      Paint()
        ..shader = RadialGradient(
          colors: [
            color.withValues(alpha: (0.30 * strength + 0.08).clamp(0.0, 0.6)),
            color.withValues(alpha: 0.10 * strength),
            Colors.transparent,
          ],
          stops: const [0, 0.62, 1],
        ).createShader(rect),
    );

    // 발밑에 깔리는 도트 풍 링 — 캐릭터 몸을 가로지르지 않게 바닥에만 그립니다.
    final floor = Offset(size.width / 2, size.height * 0.82);
    final ring = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = (size.shortestSide * 0.02).clamp(1.0, 3.0)
      ..color = color.withValues(alpha: 0.30 + 0.25 * strength);
    canvas.drawOval(
      Rect.fromCenter(center: floor, width: radius * 1.7, height: radius * 0.46),
      ring,
    );
    canvas.drawOval(
      Rect.fromCenter(center: floor, width: radius * 1.25, height: radius * 0.32),
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = (size.shortestSide * 0.012).clamp(1.0, 2.0)
        ..color = color.withValues(alpha: 0.18 + 0.15 * strength),
    );
  }

  @override
  bool shouldRepaint(covariant _AuraPainter old) =>
      old.color != color || old.strength != strength || old.phase != phase;
}

/// 스테이지의 몬스터·보스를 그립니다(전투 무대·다음 보스 카드·구역 사다리 공용).
class ArenaMonsterSprite extends StatelessWidget {
  const ArenaMonsterSprite({
    super.key,
    required this.stage,
    this.height,
    this.width,
    this.pose = 0,
    this.hit = 0,
    this.idlePhase = 0,
    this.facingLeft = false,
    this.showAura = true,
    this.spec,
  });

  final int stage;
  final double? height;
  final double? width;
  final double pose;
  final double hit;
  final double idlePhase;
  final bool facingLeft;
  final bool showAura;

  /// 직접 지정하고 싶을 때(없으면 층 번호로 고릅니다).
  final ArenaSpriteSpec? spec;

  @override
  Widget build(BuildContext context) {
    final resolved = spec ?? monsterSpriteForStage(stage);
    return LayoutBuilder(
      builder: (context, constraints) {
        final boxW = width ?? (constraints.maxWidth.isFinite ? constraints.maxWidth : 120);
        final boxH = height ?? (constraints.maxHeight.isFinite ? constraints.maxHeight : 120);
        final bob = (idlePhase * 2 - 1) * boxH * 0.02;
        final lunge = pose * boxW * 0.08;
        final recoil = hit * boxW * 0.05;
        final dir = facingLeft ? -1.0 : 1.0;
        return Transform.translate(
          offset: Offset(dir * (lunge - recoil), bob),
          child: Stack(
            alignment: Alignment.bottomCenter,
            children: [
              if (showAura)
                Positioned(
                  bottom: 0,
                  child: ArenaAuraGlow(
                    color: resolved.aura,
                    size: boxH * 0.98,
                    strength: 0.55,
                    phase: idlePhase,
                  ),
                ),
              SizedBox(
                width: boxW,
                height: boxH,
                child: ArenaPixelSprite(
                  spec: resolved,
                  height: boxH,
                  width: boxW,
                  flip: facingLeft,
                  flash: hit > 0.02 ? Colors.white.withValues(alpha: hit * 0.55) : null,
                ),
              ),
            ],
          ),
        );
      },
    );
  }
}
