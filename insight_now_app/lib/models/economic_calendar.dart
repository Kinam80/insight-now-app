import 'dart:convert';

import 'package:flutter/services.dart' show rootBundle;

/// 금리·물가·고용처럼 시장이 반응하는 발표 일정 한 건.
class EconomicEvent {
  const EconomicEvent({
    required this.date,
    required this.title,
    this.time,
    this.market = 'US',
    this.importance = 1,
    this.category = '지표',
  });

  /// 발표 날짜(연·월·일만 사용, 시각은 [time]).
  final DateTime date;

  /// KST 기준 시각(`22:30`). 시각이 확정되지 않은 일정은 null.
  final String? time;

  /// `US` 또는 `KR`.
  final String market;

  /// 1 = 참고, 2 = 보통, 3 = 중요.
  final int importance;

  /// `지표` · `금리` · `수급` · `휴장`.
  final String category;

  final String title;

  String get marketLabel => market == 'KR' ? '🇰🇷' : '🇺🇸';

  String get timeLabel {
    final value = time?.trim() ?? '';
    return value.isEmpty ? '종일' : value;
  }

  String get importanceLabel => switch (importance) {
    3 => '중요',
    2 => '보통',
    _ => '참고',
  };

  /// 날짜 + 시각. 시각이 없으면 그날 00:00.
  DateTime get startsAt {
    final raw = time?.trim() ?? '';
    if (!raw.contains(':')) {
      return DateTime(date.year, date.month, date.day);
    }
    final parts = raw.split(':');
    final hour = int.tryParse(parts.first) ?? 0;
    final minute = parts.length > 1 ? int.tryParse(parts[1]) ?? 0 : 0;
    return DateTime(date.year, date.month, date.day, hour, minute);
  }

  factory EconomicEvent.fromJson(Map<String, dynamic> json) {
    final rawDate = (json['date'] ?? '').toString();
    final parsed = DateTime.tryParse(rawDate) ?? DateTime(1970);
    return EconomicEvent(
      date: DateTime(parsed.year, parsed.month, parsed.day),
      time: (json['time'] ?? '').toString(),
      market: (json['market'] ?? 'US').toString(),
      title: (json['title'] ?? '일정').toString(),
      importance: (json['importance'] as num?)?.toInt() ?? 1,
      category: (json['category'] ?? '지표').toString(),
    );
  }
}

/// 발표 일정 묶음. 날짜 범위 조회·주간 조회를 제공합니다.
class EconomicCalendar {
  const EconomicCalendar({
    required this.events,
    required this.updated,
    required this.source,
  });

  final List<EconomicEvent> events;

  /// 일정 기준일(YYYY-MM-DD).
  final String updated;

  /// 출처 표기.
  final String source;

  static const _assetPath = 'assets/data/economic_calendar.json';

  static const empty = EconomicCalendar(
    events: <EconomicEvent>[],
    updated: '',
    source: '',
  );

  factory EconomicCalendar.fromJson(Map<String, dynamic> json) {
    final rawEvents = json['events'];
    final events = rawEvents is List
        ? rawEvents
              .whereType<Map>()
              .map(
                (item) =>
                    EconomicEvent.fromJson(Map<String, dynamic>.from(item)),
              )
              .toList()
        : <EconomicEvent>[];
    events.sort((a, b) => a.startsAt.compareTo(b.startsAt));
    return EconomicCalendar(
      events: events,
      updated: (json['updated'] ?? '').toString(),
      source: (json['source'] ?? '').toString(),
    );
  }

  factory EconomicCalendar.fromJsonString(String raw) =>
      EconomicCalendar.fromJson(
        Map<String, dynamic>.from(jsonDecode(raw) as Map),
      );

  /// 앱에 함께 들어 있는 일정 파일을 읽습니다. 실패하면 빈 달력을 돌려줍니다.
  static Future<EconomicCalendar> load() async {
    try {
      final raw = await rootBundle.loadString(_assetPath);
      return EconomicCalendar.fromJsonString(raw);
    } catch (_) {
      return empty;
    }
  }

  bool get isEmpty => events.isEmpty;

  /// [from] 이상 [to] 미만.
  List<EconomicEvent> between(DateTime from, DateTime to) {
    final start = DateTime(from.year, from.month, from.day);
    final end = DateTime(to.year, to.month, to.day);
    return events
        .where(
          (event) => !event.date.isBefore(start) && event.date.isBefore(end),
        )
        .toList();
  }

  /// [day]가 속한 주(월~일)의 일정.
  List<EconomicEvent> weekOf(DateTime day) {
    final monday = DateTime(
      day.year,
      day.month,
      day.day,
    ).subtract(Duration(days: day.weekday - 1));
    return between(monday, monday.add(const Duration(days: 7)));
  }

  List<EconomicEvent> onDay(DateTime day) {
    final target = DateTime(day.year, day.month, day.day);
    return events.where((event) => event.date == target).toList();
  }

  /// [now] 이후 가장 가까운 일정(오늘 포함).
  EconomicEvent? nextAfter(DateTime now) {
    for (final event in events) {
      if (!event.startsAt.isBefore(now)) return event;
    }
    return events.isEmpty ? null : events.last;
  }

  /// 화면에 "일정 기준일"로 보여 줄 문구.
  String get updatedLabel {
    if (updated.isEmpty) return '';
    final parsed = DateTime.tryParse(updated);
    if (parsed == null) return updated;
    return '${parsed.month}월 ${parsed.day}일 기준';
  }
}
