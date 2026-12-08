// 자유 베팅 · 연속 자동 · 연출 스킵 공통 위젯과 아레나 2D 그래픽 테스트.
//
// 서버 없이 도는 순수 로직(BetRules/AutoPlayRun)과, 화면에 실제로 그려지는
// 입력·선택 위젯, CustomPainter 기반 아레나 아트를 함께 검증합니다.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:insight_now_app/widgets/arena_art.dart';
import 'package:insight_now_app/theme/app_theme.dart';
import 'package:insight_now_app/widgets/bet_controls.dart';

Widget _host(Widget child) {
  return MaterialApp(
    home: Scaffold(
      backgroundColor: const Color(0xFF05101C),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(12),
        child: child,
      ),
    ),
  );
}

void main() {
  group('BetRules', () {
    const rules = BetRules(min: 1, max: 20);

    test('서버 범위와 잔액을 함께 검증한다', () {
      expect(rules.validate(7, 100), isNull);
      expect(rules.validate(0, 100), contains('최소'));
      expect(rules.validate(21, 100), contains('최대'));
      expect(rules.validate(30, 100), contains('최대'));
      expect(rules.validate(20, 12), contains('보유'));
      expect(rules.allows(12, 12), isTrue);
      expect(rules.allows(13, 12), isFalse);
    });

    test('보유 칩에 맞춰 절반·최대·상한을 계산한다', () {
      expect(rules.half(10), 5);
      expect(rules.half(1), 1); // 최소 아래로 내려가지 않음
      expect(rules.maxAffordable(100), 20); // 서버 상한
      expect(rules.maxAffordable(12), 12); // 잔액
      expect(rules.maxAffordable(0), 0);
      expect(rules.allIn(7), 7);
      expect(rules.allIn(70), 20);
      expect(rules.clamp(0, 100), 1);
      expect(rules.clamp(99, 100), 20);
      expect(rules.clamp(15, 9), 9); // 잔액이 상한
    });

    test('아레나는 최소 5칩부터 보유 칩 전액까지 걸 수 있다', () {
      const arena = BetRules(min: 5, max: kTechnicalMaxWager);
      expect(arena.validate(5, 500), isNull);
      expect(arena.validate(4, 500), contains('최소'));
      expect(arena.validate(500, 500), isNull);
      expect(arena.validate(501, 500), contains('보유'));
      expect(arena.allIn(500), 500);
      expect(arena.half(10), 5);
      expect(arena.half(7), 5);
    });

    test('기술 상한은 1,000,000칩이고 그 위는 거절한다', () {
      const rules = BetRules(min: 1, max: kTechnicalMaxWager);
      expect(kTechnicalMaxWager, 1000000);
      expect(rules.validate(500, 10000), isNull);
      expect(rules.validate(2500, 10000), isNull);
      expect(rules.validate(kTechnicalMaxWager, kTechnicalMaxWager), isNull);
      expect(rules.validate(kTechnicalMaxWager + 1, kTechnicalMaxWager * 2), contains('1,000,000'));
    });

    test('금액 표기는 1,000 단위 쉼표를 쓴다', () {
      expect(formatChips(0), '0');
      expect(formatChips(999), '999');
      expect(formatChips(2500), '2,500');
      expect(formatChips(1000000), '1,000,000');
    });
  });

  group('베팅 칩 가독성(라이트 배경)', () {
    Widget betPanel({int balance = 500, int wager = 10}) {
      return BetAmountPanel(
        rules: const BetRules(min: 5, max: kTechnicalMaxWager),
        balance: balance,
        wager: wager,
        presets: const [10, 25, 50, 100],
        accent: const Color(0xFFF6C85F),
        onChanged: (_) {},
      );
    }

    Finder presetChips() => find.descendant(
      of: find.byType(BetAmountPanel),
      matching: find.byType(ChoiceChip),
    );

    testWidgets('미선택 칩은 불투명한 옅은 바탕에 진한 글자로 보인다', (tester) async {
      await tester.pumpWidget(_host(betPanel()));

      final chips = tester.widgetList<ChoiceChip>(presetChips()).toList();
      expect(chips.length, 4);

      for (final chip in chips.where((c) => !c.selected)) {
        expect(
          chip.backgroundColor,
          kChipSurface,
          reason: '미선택 칩은 앱의 옅은 면 색을 써야 합니다.',
        );
        // 반투명 색은 칩 내부 Material의 밝은 기본 바탕이 비쳐 흰색처럼 보입니다.
        expect(
          chip.backgroundColor!.a,
          1.0,
          reason: '칩 바탕은 불투명해야 흰 바탕으로 보이지 않습니다.',
        );
        final label = chip.label as Text;
        // 라이트 톤에서는 옅은 칩 바탕 위에 진한 글자를 씁니다.
        expect(label.style!.color, AppColors.ink);
        expect(label.data, endsWith('칩'));
      }
    });

    testWidgets('선택된 칩은 강조색 바탕 + 밝은 글자다', (tester) async {
      await tester.pumpWidget(_host(betPanel()));

      final selected = tester
          .widgetList<ChoiceChip>(presetChips())
          .firstWhere((chip) => chip.selected);
      expect(selected.selectedColor, const Color(0xFFF6C85F));
      expect(selected.selectedColor!.a, 1.0);
      expect((selected.label as Text).style!.color, Colors.white);
      expect(selected.checkmarkColor, Colors.white);
      expect(find.text('10칩'), findsOneWidget);
    });

    testWidgets('잔액이 모자란 칩은 비활성 면 색으로 그린다', (tester) async {
      await tester.pumpWidget(_host(betPanel(balance: 30)));

      final blocked = tester
          .widgetList<ChoiceChip>(presetChips())
          .where((chip) => chip.onSelected == null)
          .toList();
      expect(blocked.map((chip) => (chip.label as Text).data), ['50칩', '100칩']);
      for (final chip in blocked) {
        expect(chip.disabledColor, kChipSurfaceDisabled);
        expect(chip.disabledColor!.a, 1.0);
        expect(chip.backgroundColor!.a, 1.0);
      }
    });

    testWidgets('플레이 모드·반복 칩도 불투명한 바탕을 쓴다', (tester) async {
      await tester.pumpWidget(
        _host(
          PlayModeSelector(
            auto: true,
            rounds: 10,
            onAutoChanged: (_) {},
            onRoundsChanged: (_) {},
          ),
        ),
      );

      final chips = tester.widgetList<ChoiceChip>(find.byType(ChoiceChip));
      expect(chips, isNotEmpty);
      for (final chip in chips) {
        expect(chip.backgroundColor!.a, 1.0);
        expect(chip.disabledColor!.a, 1.0);
        expect(chip.selectedColor!.a, 1.0, reason: '선택 색도 비치면 안 됩니다.');
      }
    });
  });

  group('AutoPlayRun', () {
    test('선택한 횟수만큼만 진행한다', () {
      final run = AutoPlayRun(rounds: 3, wager: 10);
      var played = 0;
      while (run.canPlay(100)) {
        played += 1;
        run.tick();
      }
      expect(played, 3);
      expect(run.done, isTrue);
      expect(run.finishMessage(100), '연속 플레이 3회를 마쳤습니다.');
    });

    test('칩이 모자라면 스스로 멈춘다', () {
      final run = AutoPlayRun(rounds: 10, wager: 10);
      run.tick();
      expect(run.canPlay(5), isFalse);
      expect(run.stopped, isTrue);
      expect(run.finishMessage(5), contains('칩이 부족'));
      expect(run.completed, 1);
    });

    test('사용자가 멈추면 남은 횟수를 버린다', () {
      final run = AutoPlayRun(rounds: 20, wager: 5);
      run.tick();
      run.tick();
      run.stop();
      expect(run.canPlay(1000), isFalse);
      expect(run.finishMessage(1000), contains('멈췄습니다'));
      expect(run.remaining, 18);
    });
  });

  group('BetAmountPanel', () {
    testWidgets('프리셋과 직접 입력으로 금액을 바꾼다', (tester) async {
      var wager = 5;
      await tester.pumpWidget(
        StatefulBuilder(
          builder: (context, setState) => _host(
            BetAmountPanel(
              rules: const BetRules(min: 1, max: 20),
              balance: 50,
              wager: wager,
              onChanged: (value) => setState(() => wager = value),
            ),
          ),
        ),
      );

      expect(find.text('최소 1칩 · 보유 50칩까지'), findsOneWidget);
      expect(find.text('1칩'), findsOneWidget);
      expect(find.text('20칩'), findsOneWidget);
      // 단위는 포인트(P)가 아니라 게임 칩입니다.
      expect(find.text('10P'), findsNothing);

      await tester.tap(find.text('10칩'));
      await tester.pump();
      expect(wager, 10);

      // 직접 입력(13칩): 서버 상한 안이면 그대로 적용됩니다.
      await tester.enterText(find.byKey(const ValueKey('bet-amount-field')), '13');
      await tester.pump();
      expect(wager, 13);

      // 절반 → 6칩
      await tester.tap(find.byKey(const ValueKey('bet-quick-절반')));
      await tester.pump();
      expect(wager, 6);

      // 최대 → 보유 50칩이지만 서버 상한 20칩
      await tester.tap(find.byKey(const ValueKey('bet-quick-최대')));
      await tester.pump();
      expect(wager, 20);
    });

    testWidgets('상한을 넘는 입력은 막고 안내 문구를 보여 준다', (tester) async {
      var wager = 5;
      await tester.pumpWidget(
        StatefulBuilder(
          builder: (context, setState) => _host(
            BetAmountPanel(
              rules: const BetRules(min: 1, max: 20),
              balance: 500,
              wager: wager,
              onChanged: (value) => setState(() => wager = value),
            ),
          ),
        ),
      );

      await tester.enterText(find.byKey(const ValueKey('bet-amount-field')), '60');
      await tester.pump();
      expect(wager, 5);
      expect(find.textContaining('최대 20칩'), findsOneWidget);
    });

    testWidgets('잔액보다 큰 금액은 잡아 준다', (tester) async {
      var applied = 0;
      await tester.pumpWidget(
        _host(
          BetAmountPanel(
            rules: const BetRules(min: 1, max: 20),
            balance: 8,
            wager: 5,
            onChanged: (value) => applied = value,
          ),
        ),
      );

      await tester.enterText(find.byKey(const ValueKey('bet-amount-field')), '9');
      await tester.pump();
      expect(find.textContaining('보유 칩(8칩)'), findsOneWidget);
      expect(applied, 0, reason: '잔액보다 큰 금액은 적용되지 않아야 합니다.');
    });
  });

  group('BetAmountPanel 올인', () {
    testWidgets('🔥 올인을 누르면 보유 칩 전액이 베팅 금액이 된다', (tester) async {
      var wager = 5;
      await tester.pumpWidget(
        StatefulBuilder(
          builder: (context, setState) => _host(
            BetAmountPanel(
              rules: const BetRules(min: 1, max: kTechnicalMaxWager),
              balance: 2500,
              wager: wager,
              onChanged: (value) => setState(() => wager = value),
            ),
          ),
        ),
      );

      expect(find.text('🔥 올인'), findsOneWidget);
      expect(find.text('최소 1칩 · 보유 2,500칩까지'), findsOneWidget);

      await tester.tap(find.byKey(const ValueKey('bet-quick-🔥 올인')));
      await tester.pump();
      expect(wager, 2500, reason: '올인은 보유 칩 전액이어야 합니다.');
      expect(find.text('2500'), findsOneWidget);

      // 이미 전액이면 올인 버튼은 비활성입니다.
      final button = tester.widget<FilledButton>(
        find.byKey(const ValueKey('bet-quick-🔥 올인')),
      );
      expect(button.onPressed, isNull);
    });

    testWidgets('최대→올인 순서로 눌러도 전액이 된다', (tester) async {
      var wager = 7;
      await tester.pumpWidget(
        StatefulBuilder(
          builder: (context, setState) => _host(
            BetAmountPanel(
              rules: const BetRules(min: 1, max: kTechnicalMaxWager),
              balance: 1234,
              wager: wager,
              onChanged: (value) => setState(() => wager = value),
            ),
          ),
        ),
      );

      await tester.tap(find.byKey(const ValueKey('bet-quick-최대')));
      await tester.pump();
      expect(wager, 1234);
    });

    testWidgets('칩이 최소 베팅보다 적으면 올인은 눌리지 않는다', (tester) async {
      var wager = 1;
      await tester.pumpWidget(
        StatefulBuilder(
          builder: (context, setState) => _host(
            BetAmountPanel(
              rules: const BetRules(min: 5, max: kTechnicalMaxWager),
              balance: 4,
              wager: wager,
              onChanged: (value) => setState(() => wager = value),
            ),
          ),
        ),
      );

      final button = tester.widget<FilledButton>(
        find.byKey(const ValueKey('bet-quick-🔥 올인')),
      );
      expect(button.onPressed, isNull);
    });
  });

  group('PlayModeSelector · SkipToggle', () {
    testWidgets('연속 자동을 고르면 반복 횟수 선택이 열린다', (tester) async {
      var auto = false;
      var rounds = 10;
      await tester.pumpWidget(
        StatefulBuilder(
          builder: (context, setState) => _host(
            PlayModeSelector(
              auto: auto,
              rounds: rounds,
              onAutoChanged: (value) => setState(() => auto = value),
              onRoundsChanged: (value) => setState(() => rounds = value),
            ),
          ),
        ),
      );

      expect(find.text('단판'), findsOneWidget);
      expect(find.text('연속 자동'), findsOneWidget);
      expect(find.text('5회'), findsNothing);

      await tester.tap(find.text('연속 자동'));
      await tester.pump();
      expect(auto, isTrue);
      expect(find.text('5회'), findsOneWidget);
      expect(find.text('20회'), findsOneWidget);

      await tester.tap(find.text('20회'));
      await tester.pump();
      expect(rounds, 20);
    });

    testWidgets('연출 스킵 스위치가 상태를 바꾼다', (tester) async {
      var skip = false;
      await tester.pumpWidget(
        StatefulBuilder(
          builder: (context, setState) => _host(
            SkipToggle(
              value: skip,
              onChanged: (value) => setState(() => skip = value),
            ),
          ),
        ),
      );

      expect(find.textContaining('연출 스킵'), findsOneWidget);
      await tester.tap(find.byType(Switch).first);
      await tester.pump();
      expect(skip, isTrue);
    });
  });

  group('아레나 2D 외형', () {
    test('장착 장비와 강화 레벨을 그림 설정으로 옮긴다', () {
      final look = ArenaLook.fromEquipment(const [
        {'item_id': 'weapon_meteor', 'slot': 'weapon', 'enhance_level': 9},
        {'item_id': 'armor_dragon', 'slot': 'armor', 'enhance_level': 4},
        {'item_id': 'accessory_luck', 'slot': 'accessory', 'enhance_level': 0},
      ]);

      expect(look.weaponId, 'weapon_meteor');
      expect(look.armorId, 'armor_dragon');
      expect(look.accessoryId, 'accessory_luck');
      expect(look.levelOf('weapon'), 9);
      expect(look.maxLevel, 9);
      expect(look.totalLevel, 13);
      expect(look.tier, 3);
      expect(look.auraStrength, greaterThan(0));
    });

    test('스탯만 있는 상대도 외형을 추정한다', () {
      final rookie = ArenaLook.fromStats(const {
        'attack': 14,
        'defense': 6,
        'hp': 120,
        'crit': 10,
      });
      expect(rookie.weaponId, isNull);
      expect(rookie.armorId, isNull);
      expect(rookie.accessoryId, isNull);

      final veteran = ArenaLook.fromStats(const {
        'attack': 31,
        'defense': 19,
        'hp': 200,
        'crit': 19,
      });
      expect(veteran.weaponId, 'weapon_meteor');
      expect(veteran.armorId, 'armor_dragon');
      expect(veteran.accessoryId, 'accessory_abyss');
      expect(veteran.tier, 3);
    });

    test('장비 9종은 모두 서로 다른 id와 아이콘을 가진다', () {
      expect(arenaItems.length, 9);
      expect(arenaItems.map((item) => item.id).toSet().length, 9);
      for (final item in arenaItems) {
        expect(arenaItemById(item.id)?.name, item.name);
        expect(arenaTierColor(item.tier), isNot(Colors.transparent));
      }
    });

    testWidgets('장비 아이콘 9종이 모두 렌더링된다', (tester) async {
      await tester.pumpWidget(
        _host(
          Wrap(
            children: [
              for (final item in arenaItems)
                ArenaItemIcon(itemId: item.id, size: 44, tier: item.tier),
            ],
          ),
        ),
      );
      await tester.pump();
      expect(find.byType(ArenaItemIcon), findsNWidgets(9));
      expect(tester.takeException(), isNull);
    });

    testWidgets('전투 무대는 두 검객과 체력 바를 그린다', (tester) async {
      await tester.pumpWidget(
        _host(
          SizedBox(
            width: 360,
            height: 230,
            child: ArenaBattleStage(
              player: const ArenaLook(
                weaponId: 'weapon_steel',
                armorId: 'armor_chain',
                accessoryId: 'accessory_storm',
                levels: {'weapon': 5, 'armor': 2},
              ),
              opponent: ArenaLook.fromStats(const {
                'attack': 22,
                'defense': 12,
                'hp': 150,
                'crit': 14,
              }),
              playerName: '나',
              opponentName: '아마추어 검객',
              log: const [
                {
                  'actor': 'player',
                  'damage': 21,
                  'crit': false,
                  'player_hp': 120,
                  'opponent_hp': 129,
                },
                {
                  'actor': 'opponent',
                  'damage': 14,
                  'crit': true,
                  'player_hp': 106,
                  'opponent_hp': 129,
                },
              ],
              visible: 2,
              playerHp: 106,
              opponentHp: 129,
              playerMaxHp: 150,
              opponentMaxHp: 150,
              skip: true,
            ),
          ),
        ),
      );
      await tester.pump(const Duration(milliseconds: 50));

      expect(find.text('나'), findsOneWidget);
      expect(find.text('아마추어 검객'), findsOneWidget);
      expect(find.text('106 / 150'), findsOneWidget);
      expect(find.text('129 / 150'), findsOneWidget);
      expect(find.byType(ArenaFighter), findsNWidgets(2));
      expect(tester.takeException(), isNull);
    });

    testWidgets('캐릭터 무대는 오라 단계를 보여 준다', (tester) async {
      await tester.pumpWidget(
        _host(
          const ArenaShowcase(
            look: ArenaLook(
              weaponId: 'weapon_meteor',
              armorId: 'armor_dragon',
              accessoryId: 'accessory_abyss',
              levels: {'weapon': 8},
            ),
            name: '권기남의 검객',
            subtitle: '골드',
            height: 200,
          ),
        ),
      );
      await tester.pump(const Duration(milliseconds: 30));

      expect(find.text('권기남의 검객'), findsOneWidget);
      expect(find.text('+8 오라'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });
}
