import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:insight_now_app/theme/app_theme.dart';
import 'package:insight_now_app/widgets/briefing_body.dart';

const _report = '''
# 30초 요약
- 코스피가 5,328.41(+2.00%)로 마감했습니다. [cite: 1]
- 원·달러 환율은 1,316.55원입니다.
- **내일은 FOMC**가 대기합니다.

## 오늘 장 정리
코스피는 전일 대비 **2.00% 상승**한 5,328.41에 마감했습니다.

| 지수 | 종가 | 등락률 |
| --- | --- | --- |
| 코스피 | 5,328.41 | +2.00% |
| 코스닥 | 892.14 | +1.21% |

## 왜 움직였나 — 원인 3
**반도체 수출 회복** — 11월 수출이 28% 늘었습니다.

> 본 브리핑은 정보 제공 목적이며 투자 권유가 아닙니다.
''';

void main() {
  group('sanitizeReportMarkdown', () {
    test('인용 표식·잘못된 강조·표 구분선을 정리한다', () {
      final cleaned = sanitizeReportMarkdown(
        '코스피 상승 [cite: 3]\n\n**짝이 안 맞는 강조\n\n| a | b |\n| --- | --- |\n| 1 | 2 |',
      );

      expect(cleaned.contains('[cite:'), isFalse);
      expect(cleaned.contains('**짝이'), isFalse);
      expect(cleaned.contains('짝이 안 맞는 강조'), isTrue);
      expect(cleaned.contains('--- |'), isFalse);
      expect(cleaned.contains('| 1 | 2 |'), isTrue);
    });

    test('제로폭 문자와 과도한 빈 줄을 지운다', () {
      final cleaned = sanitizeReportMarkdown('가\u200B나\n\n\n\n다');
      expect(cleaned.contains('\u200B'), isFalse);
      expect(cleaned.contains('\n\n\n'), isFalse);
    });
  });

  group('parseBriefingBlocks', () {
    test('제목·불릿·표·인용을 구분해 읽는다', () {
      final blocks = parseBriefingBlocks(sanitizeReportMarkdown(_report));
      final headings = blocks.whereType<BriefingHeading>().toList();

      expect(headings.map((h) => h.text), contains('30초 요약'));
      expect(headings.map((h) => h.text), contains('오늘 장 정리'));
      expect(headings.any((h) => h.text.contains('왜 움직였나')), isTrue);
      expect(blocks.whereType<BriefingTable>(), isNotEmpty);
      expect(blocks.whereType<BriefingQuote>(), isNotEmpty);
      expect(blocks.whereType<BriefingList>().first.items.length, 3);
    });
  });

  group('BriefingBody 렌더링', () {
    testWidgets('좁은 화면에서 표·긴 문장이 넘치지 않고 그대로 보인다', (tester) async {
      tester.view.physicalSize = const Size(360 * 3, 800 * 3);
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(
        MaterialApp(
          theme: buildAppTheme(),
          home: Scaffold(
            body: SingleChildScrollView(
              padding: const EdgeInsets.all(16),
              child: BriefingBody(markdown: _report),
            ),
          ),
        ),
      );
      await tester.pump();

      expect(tester.takeException(), isNull);
      expect(find.textContaining('30초 요약'), findsOneWidget);
      expect(find.textContaining('FOMC'), findsWidgets);
      // 표 값이 잘리지 않고 그대로 보인다.
      expect(find.textContaining('5,328.41'), findsWidgets);
      expect(find.textContaining('+1.21%'), findsOneWidget);
      // 마크다운 잔재가 화면에 남지 않는다.
      expect(find.textContaining('**'), findsNothing);
      expect(find.textContaining('[cite'), findsNothing);
      expect(find.textContaining('| ---'), findsNothing);
    });

    testWidgets('아주 긴 단어도 가로로 넘치지 않는다', (tester) async {
      tester.view.physicalSize = const Size(360 * 3, 800 * 3);
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final longToken = '가' * 200;
      await tester.pumpWidget(
        MaterialApp(
          theme: buildAppTheme(),
          home: Scaffold(
            body: SingleChildScrollView(
              child: BriefingBody(markdown: '## 제목\n\n$longToken'),
            ),
          ),
        ),
      );
      await tester.pump();
      expect(tester.takeException(), isNull);
    });

    testWidgets('내용이 비면 안내 문구를 보여 준다', (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(body: BriefingBody(markdown: '   ')),
        ),
      );
      expect(find.text('내용이 준비되지 않았습니다.'), findsOneWidget);
    });
  });
}
