// 하이로우 세븐 화면 스모크 테스트입니다.
// 서버가 없는 테스트 환경에서는 요청이 실패하지만, 화면은 안내 문구와 함께
// 그대로 렌더링되어야 합니다.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:insight_now_app/screens/highlow_screen.dart';

void main() {
  testWidgets('하이로우 세븐 화면이 렌더링된다', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: HighLowScreen(initialChips: 100)),
    );
    await tester.pump();

    expect(find.text('하이로우 세븐'), findsOneWidget);
    expect(find.text('기준 카드'), findsOneWidget);
    expect(find.text('다음 카드 도전'), findsOneWidget);
    expect(find.text('100 칩'), findsOneWidget);
  });
}
