import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:insight_now_app/widgets/briefing_lock_card.dart';

void main() {
  Future<void> pumpCard(
    WidgetTester tester, {
    String teaser = '직전 거래일 코스피는 5,241.55(-5.01%)로 마감했습니다.',
    int pointCost = 10,
    bool isUnlocking = false,
    String? errorMessage,
    VoidCallback? onUnlock,
  }) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          backgroundColor: const Color(0xFF0A192F),
          body: SingleChildScrollView(
            padding: const EdgeInsets.all(20),
            child: BriefingLockCard(
              title: '[휴장일] 코스피 5,241.55로 뚝…다음 거래일 점검',
              teaser: teaser,
              message: '리워드 $pointCost P로 열람할 수 있는 브리핑입니다.',
              pointCost: pointCost,
              isUnlocking: isUnlocking,
              errorMessage: errorMessage,
              onUnlock: onUnlock,
            ),
          ),
        ),
      ),
    );
  }

  testWidgets('잠긴 브리핑은 제목·맛보기·가격을 보여 주고 본문은 없다', (tester) async {
    await pumpCard(tester, onUnlock: () {});

    expect(find.textContaining('[휴장일]'), findsOneWidget);
    expect(find.text('미리보기 · 30초 요약'), findsOneWidget);
    expect(find.textContaining('5,241.55(-5.01%)'), findsOneWidget);
    expect(find.text('10P로 지금 열기'), findsOneWidget);
    expect(find.textContaining('다시 볼 때 포인트가 차감되지 않습니다'), findsOneWidget);
  });

  testWidgets('열기 버튼을 누르면 한 번만 콜백을 부른다', (tester) async {
    var taps = 0;
    await pumpCard(tester, onUnlock: () => taps++);

    await tester.tap(find.text('10P로 지금 열기'));
    await tester.pump();

    expect(taps, 1);
  });

  testWidgets('여는 중에는 버튼이 잠기고 안내 문구가 바뀐다', (tester) async {
    var taps = 0;
    await pumpCard(tester, isUnlocking: true, onUnlock: () => taps++);

    expect(find.text('포인트로 여는 중…'), findsOneWidget);
    await tester.tap(find.text('포인트로 여는 중…'));
    await tester.pump();
    expect(taps, 0);
  });

  testWidgets('포인트가 부족하면 사유를 보여 준다', (tester) async {
    await pumpCard(
      tester,
      onUnlock: () {},
      errorMessage: '포인트가 부족합니다. 10P가 필요하고 현재 4P입니다.',
    );

    expect(find.textContaining('포인트가 부족합니다'), findsOneWidget);
  });

  testWidgets('브리핑이 아닌 잠긴 글에는 열기 버튼을 그리지 않는다', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: BriefingLockCard(
            title: '구독 전용 콘텐츠',
            pointCost: 0,
            message: '구독자 전용 콘텐츠입니다.',
          ),
        ),
      ),
    );

    expect(find.text('구독 전용 콘텐츠'), findsWidgets);
    expect(find.byType(FilledButton), findsNothing);
    expect(find.text('잠긴 콘텐츠'), findsOneWidget);
  });
}
