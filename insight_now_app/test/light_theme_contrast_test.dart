// 라이트 테마 가독성 회귀 테스트.
//
// 제보: "새 라이트 테마에서 아레나 장비·강화, 스테이지 목록, 전투 로그 글자가
// 흰 바탕에 흰 글씨라 거의 안 보인다." — 게임 카드 위 글자는 이제 진한 잉크
// 토큰을 쓰므로, 실제 렌더 결과의 대비(WCAG)를 숫자로 확인합니다.

import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:insight_now_app/screens/arena_screen.dart';
import 'package:insight_now_app/theme/app_theme.dart';
import 'package:insight_now_app/widgets/arena_daily.dart';
import 'package:insight_now_app/widgets/arena_stage.dart';

/// WCAG 대비 비율(1:1 ~ 21:1). 본문 글자는 4.5:1 이상이어야 읽힙니다.
double _contrast(Color foreground, Color background) {
  double channel(double value) {
    return value <= 0.03928
        ? value / 12.92
        : math.pow((value + 0.055) / 1.055, 2.4).toDouble();
  }

  double luminance(Color color) =>
      0.2126 * channel(color.r) +
      0.7152 * channel(color.g) +
      0.0722 * channel(color.b);

  final a = luminance(foreground) + 0.05;
  final b = luminance(background) + 0.05;
  return a > b ? a / b : b / a;
}

Widget _wrap(Widget child) => MaterialApp(
  theme: buildAppTheme(),
  home: Scaffold(
    backgroundColor: AppColors.bg,
    body: SingleChildScrollView(
      padding: const EdgeInsets.all(16),
      child: child,
    ),
  ),
);

/// 위젯이 실제로 그린 글자색(부모 제약·물려받은 스타일 포함)을 읽습니다.
Color? _paintedColor(WidgetTester tester, Finder finder) {
  final element = tester.element(finder);
  return element
      .dependOnInheritedWidgetOfExactType<DefaultTextStyle>()
      ?.style
      .color;
}

void _expectReadable(
  WidgetTester tester,
  String text, {
  Color background = AppColors.surface,
  double minimum = 4.5,
}) {
  final finder = find.text(text);
  expect(finder, findsWidgets, reason: '"$text" 텍스트가 있어야 합니다');
  final style = tester.widget<Text>(finder.first).style;
  final color = style?.color ?? _paintedColor(tester, finder.first);
  expect(color, isNotNull, reason: '"$text" 글자색이 지정되어야 합니다');
  final ratio = _contrast(color!, background);
  expect(
    ratio,
    greaterThanOrEqualTo(minimum),
    reason: '"$text" 대비 ${ratio.toStringAsFixed(2)}:1 (최소 $minimum:1)',
  );
}

void main() {
  testWidgets('장비·강화 카드: 아이템명·스탯·버튼 글자가 흰 카드에서 읽힌다', (tester) async {
    await tester.pumpWidget(
      _wrap(
        ArenaShopItemCard(
          item: {
            'id': 'weapon_branch',
            'name': '튼튼한 나뭇가지',
            'tier': 1,
            'price_chips': 120,
            'enhance_cost': 60,
            'enhance_rate': 0.9,
            'total_stats': {'attack': 4},
            'owned': true,
            'equipped': true,
            'enhance_level': 1,
          },
          chips: 500,
        ),
      ),
    );

    _expectReadable(tester, '튼튼한 나뭇가지');
    _expectReadable(tester, '공격 +4');
    _expectReadable(tester, '장착 해제');
    _expectReadable(tester, '장착 중');
  });

  testWidgets('스테이지 사다리: 구역명·층 안내·층 번호가 밝은 바탕에서 읽힌다', (tester) async {
    await tester.pumpWidget(
      _wrap(
        ArenaZoneLadder(
          zones: const [
            ArenaZone(
              index: 1,
              name: '동학개미 입문',
              emoji: '🗺️',
              fromStage: 1,
              toStage: 10,
              bossStage: 10,
              bossName: '상폐의 공포',
              bossEmoji: '👑',
              description: '첫 구역',
            ),
          ],
          highestCleared: 3,
          currentStage: 4,
          busy: false,
          onPickStage: (_) {},
        ),
      ),
    );

    // 사다리 카드는 오프화이트 바탕 위에 옅은 면으로 그려집니다.
    _expectReadable(tester, '1구역 · 동학개미 입문', background: AppColors.surfaceAlt);
    _expectReadable(tester, '1~10층 · 👑 상폐의 공포', background: AppColors.surfaceAlt);
    _expectReadable(tester, '4', background: AppColors.surfaceSunken);
    _expectReadable(tester, '9', background: AppColors.surfaceSunken);
  });

  testWidgets('도전권 배지·안내 문구도 읽힌다', (tester) async {
    await tester.pumpWidget(
      _wrap(
        ArenaDailyQuotaBar(
          quota: ArenaDailyQuota.fromJson({
            'daily_battles_used': 0,
            'daily_battles_limit': 10,
            'daily_battles_remaining': 10,
            'ad_refills_today': 0,
            'ad_refill_daily_max': 5,
            'ad_refill_available': true,
          }),
          onRefill: () {},
        ),
      ),
    );

    _expectReadable(tester, '⚡ 오늘 남은 도전 10 / 10회', minimum: 3.0);
    _expectReadable(tester, '광고 충전 0/5회', background: AppColors.surfaceAlt);
  });

  testWidgets('전투 결과 시트의 로그 줄이 밝은 카드에서 읽힌다', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        theme: buildAppTheme(),
        home: Scaffold(
          backgroundColor: AppColors.bg,
          body: BattleSheet(
            skip: true,
            battle: {
              'result': 'win',
              'wager': 10,
              'payout': 19,
              'player_hp': 30,
              'opponent_hp': 0,
              'player_max_hp': 30,
              'opponent_max_hp': 30,
              'opponent': {'name': '연습 봇'},
              'log': [
                {
                  'actor': 'player',
                  'text': '나의 공격! 12의 피해',
                  'damage': 12,
                  'player_hp': 30,
                  'opponent_hp': 18,
                },
                {
                  'actor': 'opponent',
                  'text': '상대의 반격! 6의 피해',
                  'damage': 6,
                  'player_hp': 24,
                  'opponent_hp': 18,
                },
              ],
            },
          ),
        ),
      ),
    );
    await tester.pump();

    _expectReadable(tester, '나의 공격! 12의 피해', background: AppColors.surfaceAlt);
    _expectReadable(tester, '상대의 반격! 6의 피해', background: AppColors.surfaceAlt);
  });
}
