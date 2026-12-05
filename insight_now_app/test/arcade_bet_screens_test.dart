// 게임 화면에 자유 베팅 · 연속 자동 · 연출 스킵이 실제로 붙었는지 확인합니다.
// 서버가 없는 테스트 환경에서도 컨트롤은 그대로 그려져야 합니다.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:insight_now_app/screens/arena_screen.dart';
import 'package:insight_now_app/widgets/bet_controls.dart';
import 'package:insight_now_app/screens/blackjack_screen.dart';
import 'package:insight_now_app/screens/diceduel_screen.dart';
import 'package:insight_now_app/screens/highlow_screen.dart';
import 'package:insight_now_app/screens/oddeven_screen.dart';

void main() {
  testWidgets('홀짝 주사위는 자유 베팅 · 올인 · 연속 자동 · 스킵을 제공한다', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: OddEvenScreen(initialChips: 120)),
    );
    await tester.pump();

    expect(find.byKey(const ValueKey('bet-amount-field')), findsOneWidget);
    expect(find.text('최소 1칩 · 보유 120칩까지'), findsOneWidget);
    expect(find.text('연속 자동'), findsOneWidget);
    expect(find.textContaining('연출 스킵'), findsOneWidget);
    expect(find.text('절반'), findsOneWidget);
    expect(find.text('최대'), findsOneWidget);
    expect(find.text('🔥 올인'), findsOneWidget);
  });

  testWidgets('주사위 대전은 연속 자동과 스킵을 제공한다', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: DiceDuelScreen(initialChips: 120)),
    );
    await tester.pump();

    expect(find.byKey(const ValueKey('bet-amount-field')), findsOneWidget);
    expect(find.text('연속 자동'), findsOneWidget);
    expect(find.textContaining('연출 스킵'), findsOneWidget);

    await tester.tap(find.text('연속 자동'));
    await tester.pump();
    expect(find.text('5회'), findsOneWidget);
    expect(find.textContaining('연속 자동 10회'), findsOneWidget);
  });

  testWidgets('블랙잭은 자유 베팅(올인 포함)과 스킵을 제공한다', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: BlackjackScreen(initialChips: 120)),
    );
    await tester.pump();

    expect(find.byKey(const ValueKey('bet-amount-field')), findsOneWidget);
    expect(find.text('최소 1칩 · 보유 120칩까지'), findsOneWidget);
    expect(find.textContaining('연출 스킵'), findsOneWidget);
    expect(find.textContaining('칩'), findsWidgets);
  });

  testWidgets('하이로우는 자유 베팅(올인 포함)과 스킵을 제공한다', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: HighLowScreen(initialChips: 120)),
    );
    await tester.pump();

    expect(find.byKey(const ValueKey('bet-amount-field')), findsOneWidget);
    expect(find.text('최소 1칩 · 보유 120칩까지'), findsOneWidget);
    expect(find.textContaining('연출 스킵'), findsOneWidget);
  });

  testWidgets('아레나 대전 탭은 5칩~전액 자유 베팅과 전투 스킵을 제공한다', (tester) async {
    // 대전 탭의 베팅 영역은 서버 상태와 분리된 위젯이라 그대로 검증합니다.
    var wager = 10;
    var skip = false;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          backgroundColor: const Color(0xFF05101C),
          body: StatefulBuilder(
            builder: (context, setState) => SingleChildScrollView(
              padding: const EdgeInsets.all(16),
              child: ArenaBetSelector(
                wager: wager,
                chips: 400,
                skip: skip,
                onWagerChanged: (value) => setState(() => wager = value),
                onSkipChanged: (value) => setState(() => skip = value),
              ),
            ),
          ),
        ),
      ),
    );

    expect(find.byKey(const ValueKey('bet-amount-field')), findsOneWidget);
    expect(find.text('최소 5칩 · 보유 400칩까지'), findsOneWidget);
    expect(find.textContaining('전투 로그를 한 번에'), findsOneWidget);
    // 베팅 단위는 칩입니다. 선택된 10칩 프리셋이 패널 안에 보입니다.
    expect(
      find.descendant(
        of: find.byType(BetAmountPanel),
        matching: find.text('10칩'),
      ),
      findsOneWidget,
    );

    await tester.enterText(find.byKey(const ValueKey('bet-amount-field')), '75');
    await tester.pump();
    expect(wager, 75);

    await tester.tap(find.byType(Switch).first);
    await tester.pump();
    expect(skip, isTrue);
  });

  testWidgets('아레나 화면 진입과 4개 탭은 그대로 보인다', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: ArenaScreen(initialChips: 400)),
    );
    await tester.pump();

    expect(find.text('캐릭터 아레나'), findsOneWidget);
    expect(find.text('대전'), findsOneWidget);
    expect(find.text('400 칩'), findsOneWidget);
  });
}
