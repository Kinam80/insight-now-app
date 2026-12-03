// 5단계 신규 화면 스모크 테스트입니다.
// 서버가 없는 테스트 환경에서는 요청이 실패하지만, 화면은 안내 문구와 함께
// 그대로 렌더링되어야 합니다.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:insight_now_app/screens/arena_screen.dart';
import 'package:insight_now_app/screens/diceduel_screen.dart';
import 'package:insight_now_app/screens/oddeven_screen.dart';

void main() {
  testWidgets('홀짝 주사위 화면이 렌더링된다', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: OddEvenScreen(initialChips: 100)),
    );
    await tester.pump();

    expect(find.text('홀짝 주사위'), findsOneWidget);
    expect(find.text('주사위 1개'), findsOneWidget);
    expect(find.text('숫자 뽑기'), findsOneWidget);
    expect(find.text('홀'), findsWidgets);
    expect(find.text('짝'), findsWidgets);
    expect(find.text('100 칩'), findsOneWidget);
    expect(find.text('무료 칩 200'), findsOneWidget);
  });

  testWidgets('주사위 대전 화면이 렌더링된다', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: DiceDuelScreen(initialChips: 100)),
    );
    await tester.pump();

    expect(find.text('주사위 대전'), findsOneWidget);
    expect(find.text('나'), findsOneWidget);
    expect(find.text('딜러'), findsOneWidget);
    expect(find.text('100 칩'), findsOneWidget);
    expect(find.textContaining('걸고 굴리기'), findsOneWidget);
  });

  testWidgets('아레나 화면은 네 개의 탭과 칩 잔액을 보여 준다', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: ArenaScreen(initialChips: 320)),
    );
    await tester.pump();

    expect(find.text('캐릭터 아레나'), findsOneWidget);
    expect(find.text('캐릭터'), findsOneWidget);
    expect(find.text('장비 · 강화'), findsOneWidget);
    expect(find.text('대전'), findsOneWidget);
    expect(find.text('랭킹'), findsOneWidget);
    expect(find.text('320 칩'), findsOneWidget);
  });
}
