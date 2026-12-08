import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:insight_now_app/models/economic_calendar.dart';
import 'package:insight_now_app/theme/app_theme.dart';
import 'package:insight_now_app/widgets/economic_calendar_card.dart';

const _sampleJson = '''
{
  "updated": "2026-12-08",
  "source": "미 연준·BLS·한국은행",
  "events": [
    {"date": "2026-12-10", "time": "04:00", "market": "US", "title": "FOMC 기준금리 결정", "importance": 3, "category": "금리"},
    {"date": "2026-12-10", "time": "22:30", "market": "US", "title": "미국 CPI 11월", "importance": 3, "category": "지표"},
    {"date": "2026-12-10", "time": "", "market": "KR", "title": "선물·옵션 동시만기일", "importance": 2, "category": "수급"},
    {"date": "2026-12-08", "time": "22:30", "market": "US", "title": "미국 무역수지 10월", "importance": 1, "category": "지표"},
    {"date": "2026-12-18", "time": "22:30", "market": "US", "title": "미국 국제수지 3분기", "importance": 1, "category": "지표"}
  ]
}
''';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('앱에 함께 들어 있는 일정 파일을 읽는다', () async {
    final calendar = await EconomicCalendar.load();
    expect(calendar.isEmpty, isFalse, reason: 'assets/data/economic_calendar.json');
    expect(calendar.events.length, greaterThan(10));
    expect(calendar.source.isNotEmpty, isTrue);
    // 한국 시간 기준 시각·중요도가 채워져 있다.
    expect(calendar.events.any((event) => event.importance >= 3), isTrue);
  });

  group('EconomicCalendar 파싱', () {
    test('일정을 시각 순으로 정렬하고 표시 문구를 만든다', () {
      final calendar = EconomicCalendar.fromJsonString(_sampleJson);

      expect(calendar.events.length, 5);
      expect(calendar.updatedLabel, '12월 8일 기준');
      expect(calendar.events.first.title, '미국 무역수지 10월');

      final fomc = calendar.events.firstWhere(
        (event) => event.title.contains('FOMC'),
      );
      expect(fomc.startsAt, DateTime(2026, 12, 10, 4));
      expect(fomc.importanceLabel, '중요');
      expect(fomc.marketLabel, '🇺🇸');

      final expiry = calendar.events.firstWhere(
        (event) => event.title.contains('동시만기'),
      );
      expect(expiry.timeLabel, '종일');
      expect(expiry.marketLabel, '🇰🇷');
    });

    test('날짜·주간 조회와 다음 일정 찾기가 동작한다', () {
      final calendar = EconomicCalendar.fromJsonString(_sampleJson);

      expect(calendar.onDay(DateTime(2026, 12, 10)).length, 3);
      expect(calendar.onDay(DateTime(2026, 12, 11)), isEmpty);

      // 2026-12-08은 화요일 → 그 주(월~일)는 12/7~12/13
      final week = calendar.weekOf(DateTime(2026, 12, 8));
      expect(week.length, 4);
      expect(
        week.every((event) => !event.date.isAfter(DateTime(2026, 12, 13))),
        isTrue,
      );

      final next = calendar.nextAfter(DateTime(2026, 12, 10, 1));
      expect(next?.title, 'FOMC 기준금리 결정');
    });

    test('빈 달력은 조용히 빈 목록을 돌려준다', () {
      final empty = EconomicCalendar.fromJson(const {});
      expect(empty.isEmpty, isTrue);
      expect(empty.nextAfter(DateTime(2026, 12, 8)), isNull);
      expect(empty.updatedLabel, '');
    });
  });

  group('금융 캘린더 카드', () {
    Future<void> pumpCard(WidgetTester tester) async {
      tester.view.physicalSize = const Size(360 * 3, 780 * 3);
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(
        MaterialApp(
          theme: buildAppTheme(),
          home: Scaffold(
            body: SingleChildScrollView(
              padding: const EdgeInsets.all(16),
              child: EconomicCalendarCard(
                calendar: EconomicCalendar.fromJsonString(_sampleJson),
                today: DateTime(2026, 12, 8),
              ),
            ),
          ),
        ),
      );
      await tester.pump();
    }

    testWidgets('오늘 일정을 보여 주고 칸을 눌러 다른 날 일정으로 바꾼다', (tester) async {
      await pumpCard(tester);

      expect(find.text('금융 캘린더'), findsOneWidget);
      expect(find.text('이번 주'), findsOneWidget);
      // 12/8(오늘)에는 무역수지 한 건
      expect(find.textContaining('미국 무역수지'), findsOneWidget);

      // 12/10 칸을 누르면 세 건이 나온다.
      await tester.tap(find.text('10'));
      await tester.pump();
      expect(find.textContaining('FOMC 기준금리 결정'), findsOneWidget);
      expect(find.textContaining('미국 CPI 11월'), findsOneWidget);
      expect(find.textContaining('선물·옵션 동시만기일'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('전체 일정 시트를 연다', (tester) async {
      await pumpCard(tester);

      await tester.tap(find.text('전체 일정'));
      await tester.pumpAndSettle();

      expect(find.text('금융 캘린더 전체 일정'), findsOneWidget);
      expect(find.textContaining('미국 국제수지'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('좁은 화면에서도 넘치지 않는다', (tester) async {
      tester.view.physicalSize = const Size(320 * 3, 640 * 3);
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(
        MaterialApp(
          theme: buildAppTheme(),
          home: Scaffold(
            body: SingleChildScrollView(
              padding: const EdgeInsets.all(8),
              child: EconomicCalendarCard(
                calendar: EconomicCalendar.fromJsonString(_sampleJson),
                today: DateTime(2026, 12, 8),
              ),
            ),
          ),
        ),
      );
      await tester.pump();
      expect(tester.takeException(), isNull);
    });
  });
}
