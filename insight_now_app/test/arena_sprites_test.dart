import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:insight_now_app/widgets/arena_art.dart';
import 'package:insight_now_app/widgets/arena_sprites.dart';
import 'package:insight_now_app/widgets/arena_stage.dart';

/// CC0 도트 스프라이트가 실제 파일로 있고, 배경이 투명한 RGBA PNG인지 확인합니다.
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('아레나 CC0 도트 스프라이트', () {
    // 이미지 디코딩은 실제 비동기라서 fake async 인 testWidgets 대신 test 로 돌립니다.
    test('모든 스프라이트 파일이 투명 배경 PNG로 들어 있다', () async {
      final assets = arenaAllSpriteAssets;
      expect(assets, isNotEmpty);
      // 중복 없이 정리되어 있어야 합니다.
      expect(assets.toSet().length, assets.length);

      for (final asset in assets) {
        final data = await rootBundle.load(asset);
        expect(data.lengthInBytes, greaterThan(80), reason: '$asset 이 비어 있습니다');

        final codec = await ui.instantiateImageCodec(data.buffer.asUint8List());
        final frame = await codec.getNextFrame();
        final image = frame.image;
        expect(image.width, greaterThanOrEqualTo(16), reason: asset);
        expect(image.height, greaterThanOrEqualTo(16), reason: asset);

        final pixels = await image.toByteData(format: ui.ImageByteFormat.rawRgba);
        expect(pixels, isNotNull, reason: '$asset 을 RGBA로 읽지 못했습니다');
        final bytes = pixels!.buffer.asUint8List();
        var transparent = 0;
        var opaque = 0;
        for (var i = 3; i < bytes.length; i += 4) {
          if (bytes[i] == 0) {
            transparent++;
          } else if (bytes[i] > 200) {
            opaque++;
          }
        }
        // 배경이 불투명한 네모가 아니어야 합니다: 투명 픽셀과 불투명 픽셀이 함께 있어야 합니다.
        expect(transparent, greaterThan(0), reason: '$asset 에 투명 배경이 없습니다');
        expect(opaque, greaterThan(0), reason: '$asset 에 그려진 픽셀이 없습니다');
        image.dispose();
      }
    });

    test('상점·보스 드롭 장비 19종에 각각 다른 도트 아이콘이 매핑되어 있다', () {
      final ids = <String>[
        ...arenaItems.map((item) => item.id),
        ...arenaLootItems.map((item) => item.id),
      ];
      expect(ids.length, 19);

      final assetsById = <String, String>{};
      for (final id in ids) {
        final spec = itemSpriteFor(id);
        expect(spec, isNotNull, reason: '$id 아이콘 매핑이 없습니다');
        expect(spec!.asset, startsWith('assets/sprites/'));
        expect(arenaAllSpriteAssets, contains(spec.asset));
        assetsById[id] = spec.asset;
      }
      // 19종이 모두 서로 다른 그림을 씁니다.
      expect(assetsById.values.toSet().length, ids.length);
      expect(itemSpriteFor('없는_아이템'), isNull);
    });

    test('10층 단위 보스 10종이 서로 다른 스프라이트·틴트·오라를 쓴다', () {
      final assets = <String>{};
      final tints = <int>{};
      final auras = <int>{};
      for (final stage in arenaBossStages) {
        final spec = monsterSpriteForStage(stage);
        expect(bossSpriteForStage(stage), isNotNull);
        expect(spec.asset, contains('boss_stage'));
        assets.add(spec.asset);
        tints.add(spec.tint?.toARGB32() ?? 0);
        auras.add(spec.aura.toARGB32());
      }
      expect(assets.length, 10);
      expect(tints.length, 10);
      expect(auras.length, 10);
      expect(bossSpriteForStage(13), isNull);
    });

    test('일반 층은 그 구역의 몬스터를, 101층 위는 구역을 돌려 쓴다', () {
      for (var zone = 1; zone <= 10; zone++) {
        final stage = zone * 10 - 5; // 각 구역의 5층
        final spec = monsterSpriteForStage(stage);
        expect(spec.asset, contains('mon_zone'));
        expect(spec.label, isNotEmpty);
      }
      expect(monsterSpriteForStage(110).asset, monsterSpriteForStage(10).asset);
      expect(monsterSpriteForStage(115).asset, monsterSpriteForStage(15).asset);
      expect(monsterSpriteForStage(101).label, isNotEmpty);
    });

    test('방어구에 따라 내 캐릭터 스프라이트가 바뀐다', () {
      final bare = heroSpriteForArmor(null);
      final leather = heroSpriteForArmor('armor_leather');
      final chain = heroSpriteForArmor('armor_chain');
      final dragon = heroSpriteForArmor('armor_dragon');
      final exosuit = heroSpriteForArmor('loot_sidecar_exosuit');
      final used = <String>{
        bare.asset,
        leather.asset,
        chain.asset,
        dragon.asset,
        exosuit.asset,
      };
      expect(used.length, 5);
      expect(heroSpriteForArmor('모르는_갑옷').asset, bare.asset);
    });
  });

  group('아레나 위젯이 도트 스프라이트를 그린다', () {
    testWidgets('장비 아이콘은 티어 타일 위에 픽셀 보간 없이 그려진다', (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: Center(
              child: Row(
                children: [
                  ArenaItemIcon(itemId: 'weapon_meteor', size: 56),
                  ArenaItemIcon(itemId: 'loot_margincall_scythe', size: 56),
                ],
              ),
            ),
          ),
        ),
      );
      await tester.pump();

      final images = tester.widgetList<Image>(find.byType(Image)).toList();
      expect(images.length, 2);
      for (final image in images) {
        expect(image.filterQuality, FilterQuality.none);
        expect(image.image, isA<AssetImage>());
      }
      expect(
        (images.first.image as AssetImage).assetName,
        itemSpriteFor('weapon_meteor')!.asset,
      );
    });

    testWidgets('스테이지 전투의 상대는 그 층의 보스 도트로 그려진다', (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: SizedBox(
              height: 240,
              child: ArenaBattleStage(
                player: ArenaLook(weaponId: 'weapon_steel', armorId: 'armor_chain'),
                opponent: ArenaLook(monsterStage: 100),
                playerName: '나',
                opponentName: '블랙스완 드래곤',
                log: <dynamic>[],
                visible: 0,
                playerHp: 100,
                opponentHp: 100,
                playerMaxHp: 100,
                opponentMaxHp: 100,
              ),
            ),
          ),
        ),
      );
      await tester.pump();

      expect(find.byType(ArenaFighter), findsNWidgets(2));
      expect(find.byType(ArenaMonsterSprite), findsOneWidget);

      final images = tester.widgetList<Image>(find.byType(Image)).toList();
      expect(images, isNotEmpty);
      for (final image in images) {
        expect(image.filterQuality, FilterQuality.none);
      }
      final bossAsset = monsterSpriteForStage(100).asset;
      expect(
        images.map((image) => (image.image as AssetImage).assetName),
        contains(bossAsset),
      );
    });

    testWidgets('스테이지 카드와 구역 사다리도 몬스터 도트를 쓴다', (tester) async {
      final info = ArenaStageInfo.fromJson(<String, dynamic>{
        'stage': 100,
        'name': '블랙스완 드래곤',
        'emoji': '🐉',
        'is_boss': true,
        'zone_index': 10,
        'zone_name': '월스트리트 정상',
        'zone_emoji': '🐉',
        'description': '모든 사이클이 만나는 정상.',
        'win_chance': 0.4,
        'win_payout_multiplier': 1.9,
        'expected_win_chips': 190,
        'expected_double_chips': 380,
        'cleared': false,
        'playable': true,
        'first_clear': true,
        'stats': <String, dynamic>{
          'attack': 30,
          'defense': 20,
          'hp': 400,
          'crit': 15,
        },
      })!;
      expect(info.zoneIndex, 10);

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: Column(
                children: [
                  ArenaStageCard(
                    info: info,
                    highestCleared: 99,
                    wager: 100,
                    busy: false,
                    onChallenge: () {},
                  ),
                  ArenaZoneLadder(
                    zones: ArenaZone.listFrom(<dynamic>[
                      <String, dynamic>{
                        'index': 10,
                        'name': '월스트리트 정상',
                        'emoji': '🐉',
                        'from_stage': 91,
                        'to_stage': 100,
                        'boss': <String, dynamic>{
                          'stage': 100,
                          'name': '블랙스완 드래곤',
                          'emoji': '👑',
                        },
                      },
                    ]),
                    highestCleared: 99,
                    currentStage: 100,
                    busy: false,
                    onPickStage: (_) {},
                  ),
                ],
              ),
            ),
          ),
        ),
      );
      await tester.pump();

      final bossAsset = monsterSpriteForStage(100).asset;
      final assetNames = tester
          .widgetList<Image>(find.byType(Image))
          .map((image) => (image.image as AssetImage).assetName)
          .toList();
      // 카드 큰 그림 + 사다리 보스 칸 두 곳에서 같은 보스 도트를 씁니다.
      expect(assetNames.where((name) => name == bossAsset).length, 2);
      for (final image in tester.widgetList<Image>(find.byType(Image))) {
        expect(image.filterQuality, FilterQuality.none);
      }
    });

    testWidgets('내 캐릭터는 장비(무기·장신구)를 함께 보여 준다', (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: SizedBox(
              height: 200,
              width: 160,
              child: ArenaFighter(
                showLoadout: true,
                look: ArenaLook(
                  weaponId: 'loot_blackswan_sword',
                  armorId: 'armor_dragon',
                  accessoryId: 'accessory_abyss',
                ),
              ),
            ),
          ),
        ),
      );
      await tester.pump();

      final names = tester
          .widgetList<Image>(find.byType(Image))
          .map((image) => (image.image as AssetImage).assetName)
          .toList();
      expect(names, contains(heroSpriteForArmor('armor_dragon').asset));
      expect(names, contains(itemSpriteFor('loot_blackswan_sword')!.asset));
      expect(names, contains(itemSpriteFor('accessory_abyss')!.asset));
      for (final image in tester.widgetList<Image>(find.byType(Image))) {
        expect(image.filterQuality, FilterQuality.none);
      }
    });
  });
}
