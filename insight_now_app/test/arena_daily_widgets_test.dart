// 아레나 도전권·장비 상태 위젯 테스트.
// 제보: "구매를 눌러도 무반응", "아레나 무한 반복으로 칩을 캘 수 있다"

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:insight_now_app/widgets/arena_daily.dart';

Widget _wrap(Widget child) {
  return MaterialApp(
    home: Scaffold(
      // 라이트 테마 화면(오프화이트 바탕)과 같은 조건에서 확인합니다.
      backgroundColor: const Color(0xFFF4F6FB),
      body: SingleChildScrollView(child: child),
    ),
  );
}

Map<String, dynamic> _daily({
  int used = 3,
  int limit = 10,
  int remaining = 7,
  int refills = 0,
  int cooldown = 0,
  bool available = true,
}) {
  return {
    'daily_battles_used': used,
    'daily_battles_limit': limit,
    'daily_battles_remaining': remaining,
    'free_battles_per_day': 10,
    'ad_refill_amount': 5,
    'ad_refills_today': refills,
    'ad_refill_daily_max': 5,
    'ad_refill_cooldown_seconds': cooldown,
    'ad_refill_available': available,
  };
}

Map<String, dynamic> _item({
  bool owned = false,
  bool equipped = false,
  int level = 0,
  int price = 250,
}) {
  return {
    'id': 'weapon_branch',
    'name': '튼튼한 나뭇가지',
    'slot': 'weapon',
    'slot_label': '무기',
    'tier': 1,
    'price_chips': price,
    'stats': {'attack': 4},
    'total_stats': {'attack': 4 + level * 2},
    'enhance_level': level,
    'enhance_cost': 40,
    'enhance_rate': 0.95,
    'owned': owned,
    'equipped': equipped,
  };
}

void main() {
  group('ArenaDailyQuota', () {
    test('서버 daily 블록을 그대로 읽는다', () {
      final quota = ArenaDailyQuota.fromJson(_daily());
      expect(quota.used, 3);
      expect(quota.limit, 10);
      expect(quota.remaining, 7);
      expect(quota.refillAmount, 5);
      expect(quota.refillDailyMax, 5);
      expect(quota.exhausted, isFalse);
      expect(quota.badgeLabel, '⚡ 오늘 남은 도전 7 / 10회');
      expect(quota.refillLabel, '📺 광고 보고 도전권 +5회 받기');
    });

    test('응답이 없으면 무료 10회 기본값을 쓴다', () {
      final quota = ArenaDailyQuota.fromJson(null);
      expect(quota.limit, 10);
      expect(quota.remaining, 10);
      expect(quota.exhausted, isFalse);
      expect(ArenaDailyQuota.fallback.freePerDay, 10);
    });

    test('횟수를 다 쓰면 광고 충전을 안내한다', () {
      final quota = ArenaDailyQuota.fromJson(_daily(used: 10, remaining: 0));
      expect(quota.exhausted, isTrue);
      expect(quota.hint, contains('광고를 보면'));
      expect(quota.hint, contains('+5회'));
    });

    test('광고 충전까지 끝나면 내일 다시 채워진다고 안내한다', () {
      final quota = ArenaDailyQuota.fromJson(
        _daily(used: 35, limit: 35, remaining: 0, refills: 5, available: false),
      );
      expect(quota.refillMaxed, isTrue);
      expect(quota.hint, contains('내일'));
    });
  });

  group('ArenaDailyQuotaBar', () {
    testWidgets('남은 횟수 배지와 광고 충전 버튼을 보여 주고 누르면 콜백이 온다', (tester) async {
      var tapped = 0;
      await tester.pumpWidget(
        _wrap(
          ArenaDailyQuotaBar(
            quota: ArenaDailyQuota.fromJson(_daily()),
            onRefill: () => tapped += 1,
          ),
        ),
      );

      expect(find.text('⚡ 오늘 남은 도전 7 / 10회'), findsOneWidget);
      expect(find.text('📺 광고 보고 도전권 +5회 받기'), findsOneWidget);
      expect(find.textContaining('광고 충전 0/5회'), findsOneWidget);

      await tester.tap(find.text('📺 광고 보고 도전권 +5회 받기'));
      await tester.pump();
      expect(tapped, 1);
    });

    testWidgets('횟수를 다 쓰면 배지가 경고색으로 바뀌고 안내가 나온다', (tester) async {
      await tester.pumpWidget(
        _wrap(
          ArenaDailyQuotaBar(
            quota: ArenaDailyQuota.fromJson(_daily(used: 10, remaining: 0)),
            onRefill: () {},
          ),
        ),
      );

      expect(find.text('⚡ 오늘 남은 도전 0 / 10회'), findsOneWidget);
      expect(find.textContaining('오늘 도전권을 모두 사용했어요'), findsOneWidget);
      final badge = tester.widget<Text>(find.text('⚡ 오늘 남은 도전 0 / 10회'));
      expect(badge.style?.color, ArenaInk.rose);
    });

    testWidgets('광고 충전을 모두 쓰면 버튼이 잠긴다', (tester) async {
      await tester.pumpWidget(
        _wrap(
          ArenaDailyQuotaBar(
            quota: ArenaDailyQuota.fromJson(
              _daily(used: 35, limit: 35, remaining: 0, refills: 5, available: false),
            ),
            onRefill: () {},
          ),
        ),
      );

      expect(find.text('오늘 광고 충전 완료 (5/5)'), findsOneWidget);
      final button = tester.widget<OutlinedButton>(find.byType(OutlinedButton));
      expect(button.onPressed, isNull);
    });

    testWidgets('쿨다운 중에는 남은 초를 보여 주고 누를 수 없다', (tester) async {
      await tester.pumpWidget(
        _wrap(
          ArenaDailyQuotaBar(
            quota: ArenaDailyQuota.fromJson(
              _daily(refills: 1, cooldown: 9, available: false),
            ),
            onRefill: () {},
          ),
        ),
      );

      expect(find.text('9초 후 충전 가능'), findsOneWidget);
      final button = tester.widget<OutlinedButton>(find.byType(OutlinedButton));
      expect(button.onPressed, isNull);
    });
  });

  group('ArenaShopItemCard', () {
    testWidgets('미보유 장비는 구매 버튼과 상태 배지를 보여 준다', (tester) async {
      var bought = 0;
      await tester.pumpWidget(
        _wrap(
          ArenaShopItemCard(
            item: _item(),
            chips: 500,
            onBuy: () => bought += 1,
          ),
        ),
      );

      expect(find.text('미보유 · 구매 가능'), findsOneWidget);
      expect(find.text('250칩 · 구매하기'), findsOneWidget);
      await tester.tap(find.text('250칩 · 구매하기'));
      await tester.pump();
      expect(bought, 1);
    });

    testWidgets('칩이 모자라면 구매 버튼이 칩 부족으로 바뀐다', (tester) async {
      await tester.pumpWidget(
        _wrap(ArenaShopItemCard(item: _item(), chips: 10, onBuy: () {})),
      );

      expect(find.textContaining('칩 부족'), findsOneWidget);
    });

    testWidgets('보유한 장비는 장착하기와 강화 버튼을 함께 보여 준다', (tester) async {
      var equipped = 0;
      var enhanced = 0;
      await tester.pumpWidget(
        _wrap(
          ArenaShopItemCard(
            item: _item(owned: true),
            chips: 500,
            onEquip: () => equipped += 1,
            onEnhance: () => enhanced += 1,
          ),
        ),
      );

      expect(find.text('보유 · 미장착'), findsOneWidget);
      expect(find.text('이 장비 장착하기'), findsOneWidget);
      expect(find.textContaining('+1 강화 · 40칩 · 95%'), findsOneWidget);

      await tester.tap(find.text('이 장비 장착하기'));
      await tester.pump();
      await tester.tap(find.textContaining('+1 강화'));
      await tester.pump();
      expect(equipped, 1);
      expect(enhanced, 1);
    });

    testWidgets('장착 중인 장비는 장착 중 배지와 해제 버튼을 보여 준다', (tester) async {
      await tester.pumpWidget(
        _wrap(
          ArenaShopItemCard(
            item: _item(owned: true, equipped: true, level: 3),
            chips: 500,
            onEquip: () {},
            onEnhance: () {},
          ),
        ),
      );

      expect(find.text('장착 중'), findsOneWidget);
      expect(find.text('장착 해제'), findsOneWidget);
      expect(find.text('+3'), findsOneWidget);
    });

    testWidgets('+10 장비는 강화 버튼이 최대 강화로 잠긴다', (tester) async {
      await tester.pumpWidget(
        _wrap(
          ArenaShopItemCard(
            item: _item(owned: true, equipped: true, level: 10),
            chips: 500,
            onEquip: () {},
            onEnhance: () {},
          ),
        ),
      );

      expect(find.text('+10 최대 강화'), findsOneWidget);
      final enhanceButton = tester.widget<OutlinedButton>(
        find.ancestor(
          of: find.text('+10 최대 강화'),
          matching: find.byType(OutlinedButton),
        ),
      );
      expect(enhanceButton.onPressed, isNull);
    });
  });

  group('ArenaEquipSlotCard', () {
    testWidgets('빈 슬롯은 착용하기 버튼으로 장비 탭을 안내한다', (tester) async {
      var opened = 0;
      await tester.pumpWidget(
        _wrap(
          ArenaEquipSlotCard(
            slot: 'weapon',
            label: '무기',
            slotIcon: Icons.gavel_rounded,
            onOpenShop: () => opened += 1,
          ),
        ),
      );

      expect(find.text('무기'), findsOneWidget);
      expect(find.text('비어 있음'), findsOneWidget);
      await tester.tap(find.text('착용하기'));
      await tester.pump();
      expect(opened, 1);
    });

    testWidgets('장착된 슬롯은 장비 이름·강화 단계·보너스 스탯을 보여 준다', (tester) async {
      await tester.pumpWidget(
        _wrap(
          ArenaEquipSlotCard(
            slot: 'weapon',
            label: '무기',
            slotIcon: Icons.gavel_rounded,
            item: _item(owned: true, equipped: true, level: 2),
          ),
        ),
      );

      expect(find.text('튼튼한 나뭇가지'), findsOneWidget);
      expect(find.text('+2'), findsOneWidget);
      expect(find.text('공격 +8'), findsOneWidget);
      expect(find.text('착용하기'), findsNothing);
    });
  });
}
