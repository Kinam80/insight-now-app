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

  group('정부 보고서 본문(2026-12-11 회귀)', () {
    // 실제 운영 API(`GET /api/gov-stats?limit=5`)가 내려주는 KDI 보고서와 같은 모양.
    const kdi = '''# KDI 월간 경제동향

**발행일:** December 08, 2026

## 핵심 경제 브리핑

- 한 줄 핵심 진단: 한국 경제는 AI 인프라 투자 연계 산업을 중심으로 확장세를 이어가고 있으나 부문별 양극화가 지속되고 있습니다.
- 주요 실물경제·수출·소비·물가·금융 포인트:
  - 수출 및 설비투자 호조: 반도체 수출의 견고한 증가세가 이어지고 있습니다.
  - 소비 회복세 약화: 실질임금 상승세 둔화로 소매판매 감소폭이 확대되었습니다.
- 불확실성 또는 유의할 위험 요인: 내수 회복세 제약이 이어질 수 있습니다.

---

원문: [KDI Monthly Economic Trends](https://www.kdi.re.kr/eng/research/monTrends)''';

    test('제목마다 섹션이 생기고 본문 줄이 버려지지 않는다', () {
      final sections = splitBriefingSections(sanitizeReportMarkdown(kdi));

      expect(sections.length, 2);
      expect(sections[0].title, 'KDI 월간 경제동향');
      expect(sections[0].lines.join(' '), contains('발행일'));
      expect(sections[1].title, '핵심 경제 브리핑');
      expect(sections[1].lines.join(' '), contains('한 줄 핵심 진단'));
      expect(sections[1].lines.join(' '), contains('불확실성'));
    });

    testWidgets('카드 안에 본문 전체가 실제로 그려진다(제목만 보이던 버그)', (tester) async {
      tester.view.physicalSize = const Size(390 * 3, 1200 * 3);
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(
        MaterialApp(
          theme: buildAppTheme(),
          home: const Scaffold(
            body: SingleChildScrollView(
              padding: EdgeInsets.all(16),
              child: BriefingBody(markdown: kdi),
            ),
          ),
        ),
      );
      await tester.pump();

      expect(tester.takeException(), isNull);
      // 제목만 남고 본문이 사라지면 이 검사가 실패합니다.
      expect(find.textContaining('발행일'), findsOneWidget);
      expect(find.textContaining('한 줄 핵심 진단'), findsOneWidget);
      expect(find.textContaining('수출 및 설비투자 호조'), findsOneWidget);
      expect(find.textContaining('불확실성'), findsOneWidget);
      expect(find.textContaining('KDI Monthly Economic Trends'), findsOneWidget);
      expect(find.textContaining('---'), findsNothing);
    });

    testWidgets('본문 모든 줄의 글자가 화면 텍스트에 남는다', (tester) async {
      tester.view.physicalSize = const Size(390 * 3, 2400 * 3);
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(
        MaterialApp(
          theme: buildAppTheme(),
          home: const Scaffold(
            body: SingleChildScrollView(child: BriefingBody(markdown: kdi)),
          ),
        ),
      );
      await tester.pump();

      final shown = tester
          .widgetList<Text>(find.byType(Text))
          .map((text) => text.data ?? text.textSpan?.toPlainText() ?? '')
          .join('\n');

      for (final line in kdi.split('\n')) {
        final trimmed = line.trim();
        if (trimmed.isEmpty || trimmed == '---' || trimmed.startsWith('#')) {
          continue;
        }
        final probe = trimmed
            .replaceAll('**', '')
            .replaceAll(RegExp(r'^[-*•]\s*'), '')
            .trim();
        final head = probe.length <= 10 ? probe : probe.substring(0, 10);
        expect(
          shown.replaceAll('**', ''),
          contains(head),
          reason: '빠진 줄: $trimmed',
        );
      }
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
