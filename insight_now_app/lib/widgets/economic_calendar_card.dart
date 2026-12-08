import 'package:flutter/material.dart';

import '../models/economic_calendar.dart';
import '../theme/app_theme.dart';

/// 홈 화면의 금융 캘린더 카드.
///
/// 지표·금리 발표 일정을 한 주 단위로 보여 줍니다. 다른 카드와 겹치지 않도록
/// **스스로 높이를 정하는 카드**로 만들어 스크롤 목록 안에 한 칸으로 놓습니다.
/// (예전처럼 고정 높이 영역 위에 겹쳐 그리지 않습니다.)
class EconomicCalendarCard extends StatefulWidget {
  const EconomicCalendarCard({super.key, required this.calendar, this.today});

  final EconomicCalendar calendar;

  /// 테스트에서 날짜를 고정할 때 씁니다. 비우면 오늘.
  final DateTime? today;

  @override
  State<EconomicCalendarCard> createState() => _EconomicCalendarCardState();
}

class _EconomicCalendarCardState extends State<EconomicCalendarCard> {
  static const _weekdayLabels = ['월', '화', '수', '목', '금', '토', '일'];

  DateTime? _selectedDay;

  DateTime get _today {
    final now = widget.today ?? DateTime.now();
    return DateTime(now.year, now.month, now.day);
  }

  DateTime get _anchorDay {
    final today = _today;
    if (widget.calendar.onDay(today).isNotEmpty) return today;
    final monday = today.subtract(Duration(days: today.weekday - 1));
    for (var i = 0; i < 7; i++) {
      final day = monday.add(Duration(days: i));
      if (widget.calendar.onDay(day).isNotEmpty) return day;
    }
    return today;
  }

  DateTime get _activeDay => _selectedDay ?? _anchorDay;

  @override
  Widget build(BuildContext context) {
    final week = widget.calendar.weekOf(_activeDay);
    final monday = _activeDay.subtract(Duration(days: _activeDay.weekday - 1));
    final days = List<DateTime>.generate(
      7,
      (index) => monday.add(Duration(days: index)),
    );
    final activeEvents = widget.calendar.onDay(_activeDay);

    return AppCard(
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 14),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                width: 32,
                height: 32,
                decoration: BoxDecoration(
                  color: AppColors.skySoft,
                  borderRadius: BorderRadius.circular(10),
                ),
                child: const Icon(
                  Icons.calendar_month_rounded,
                  size: 18,
                  color: AppColors.sky,
                ),
              ),
              const SizedBox(width: 9),
              const Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(
                      '금융 캘린더',
                      style: TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.w800,
                        color: AppColors.ink,
                      ),
                    ),
                    SizedBox(height: 2),
                    Text(
                      '지표·금리·실적 발표 일정 (KST)',
                      style: TextStyle(fontSize: 11, color: AppColors.ink3),
                    ),
                  ],
                ),
              ),
              const AppPill(label: '이번 주', color: AppColors.sky),
            ],
          ),
          const SizedBox(height: 12),
          SizedBox(
            height: 62,
            child: Row(
              children: [
                for (var i = 0; i < days.length; i++)
                  Expanded(
                    child: Padding(
                      padding: EdgeInsets.only(
                        right: i == days.length - 1 ? 0 : 4,
                      ),
                      child: _dayChip(days[i], week),
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          const Divider(height: 1),
          const SizedBox(height: 10),
          _buildDayHeader(activeEvents.length),
          const SizedBox(height: 8),
          if (activeEvents.isEmpty)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 10),
              child: Text(
                '이 날은 확정된 주요 발표 일정이 없습니다.',
                style: TextStyle(
                  fontSize: 12,
                  color: AppColors.ink3,
                  height: 1.4,
                ),
              ),
            )
          else
            for (final event in activeEvents) _eventRow(event),
          if (widget.calendar.isEmpty)
            const Padding(
              padding: EdgeInsets.only(top: 6),
              child: Text(
                '일정을 불러오지 못했습니다.',
                style: TextStyle(fontSize: 12, color: AppColors.ink3),
              ),
            ),
          const SizedBox(height: 6),
          Row(
            children: [
              if (widget.calendar.updatedLabel.isNotEmpty)
                Expanded(
                  child: Text(
                    '${widget.calendar.updatedLabel} · ${widget.calendar.source}',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontSize: 9.5,
                      color: AppColors.inkDisabled,
                      height: 1.3,
                    ),
                  ),
                )
              else
                const Spacer(),
              TextButton(
                onPressed: _openFullList,
                style: TextButton.styleFrom(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 8,
                    vertical: 2,
                  ),
                  minimumSize: const Size(0, 30),
                  tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                ),
                child: const Text(
                  '전체 일정',
                  style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w800),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _buildDayHeader(int count) {
    final day = _activeDay;
    final isToday = day == _today;
    return Row(
      children: [
        Text(
          '${day.month}월 ${day.day}일 ${_weekdayLabels[day.weekday - 1]}요일',
          style: const TextStyle(
            fontSize: 12.5,
            fontWeight: FontWeight.w800,
            color: AppColors.ink,
          ),
        ),
        if (isToday) ...[
          const SizedBox(width: 6),
          const AppPill(label: '오늘', color: AppColors.primary),
        ],
        const Spacer(),
        Text(
          '$count건',
          style: const TextStyle(fontSize: 11, color: AppColors.ink3),
        ),
      ],
    );
  }

  Widget _dayChip(DateTime day, List<EconomicEvent> week) {
    final isActive = day == _activeDay;
    final isToday = day == _today;
    final hasEvent = week.any((event) => event.date == day);
    final hasMajor = week.any(
      (event) => event.date == day && event.importance >= 3,
    );

    return InkWell(
      borderRadius: BorderRadius.circular(12),
      onTap: () => setState(() => _selectedDay = day),
      child: Container(
        decoration: BoxDecoration(
          color: isActive ? AppColors.primary : AppColors.surfaceAlt,
          borderRadius: BorderRadius.circular(12),
          border: Border.all(
            color: isActive
                ? AppColors.primary
                : (isToday
                      ? AppColors.primary.withValues(alpha: 0.35)
                      : AppColors.border),
          ),
        ),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Text(
              _weekdayLabels[day.weekday - 1],
              style: TextStyle(
                fontSize: 10,
                fontWeight: FontWeight.w700,
                color: isActive ? Colors.white70 : AppColors.ink3,
              ),
            ),
            const SizedBox(height: 2),
            Text(
              '${day.day}',
              style: TextStyle(
                fontSize: 15,
                fontWeight: FontWeight.w900,
                color: isActive ? Colors.white : AppColors.ink,
              ),
            ),
            const SizedBox(height: 3),
            Container(
              width: 5,
              height: 5,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: hasEvent
                    ? (isActive
                          ? Colors.white
                          : (hasMajor ? AppColors.rose : AppColors.sky))
                    : Colors.transparent,
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _eventRow(EconomicEvent event) {
    final accent = switch (event.importance) {
      >= 3 => AppColors.rose,
      2 => AppColors.primary,
      _ => AppColors.ink3,
    };
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            width: 44,
            padding: const EdgeInsets.symmetric(vertical: 3),
            alignment: Alignment.center,
            decoration: BoxDecoration(
              color: accent.withValues(alpha: 0.08),
              borderRadius: BorderRadius.circular(7),
            ),
            child: Text(
              event.timeLabel,
              style: TextStyle(
                fontSize: 10,
                fontWeight: FontWeight.w800,
                color: accent,
              ),
            ),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              '${event.marketLabel} ${event.title}',
              style: const TextStyle(
                fontSize: 12.5,
                fontWeight: FontWeight.w700,
                color: AppColors.ink,
                height: 1.4,
              ),
            ),
          ),
          const SizedBox(width: 6),
          Text(
            event.importanceLabel,
            style: TextStyle(
              fontSize: 10,
              fontWeight: FontWeight.w800,
              color: accent,
            ),
          ),
        ],
      ),
    );
  }

  void _openFullList() {
    if (widget.calendar.isEmpty) return;
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: AppColors.surface,
      builder: (context) => DraggableScrollableSheet(
        initialChildSize: 0.72,
        minChildSize: 0.4,
        maxChildSize: 0.94,
        expand: false,
        builder: (context, controller) => _FullScheduleSheet(
          calendar: widget.calendar,
          controller: controller,
          today: _today,
        ),
      ),
    );
  }
}

/// 전체 일정 목록 시트.
class _FullScheduleSheet extends StatelessWidget {
  const _FullScheduleSheet({
    required this.calendar,
    required this.controller,
    required this.today,
  });

  final EconomicCalendar calendar;
  final ScrollController controller;
  final DateTime today;

  static const _weekdayLabels = ['월', '화', '수', '목', '금', '토', '일'];

  @override
  Widget build(BuildContext context) {
    final upcoming = calendar.events
        .where(
          (event) =>
              !event.date.isBefore(today.subtract(const Duration(days: 1))),
        )
        .toList();
    final grouped = <DateTime, List<EconomicEvent>>{};
    for (final event in upcoming) {
      grouped.putIfAbsent(event.date, () => <EconomicEvent>[]).add(event);
    }
    final days = grouped.keys.toList()..sort();

    return ListView(
      controller: controller,
      padding: const EdgeInsets.fromLTRB(20, 16, 20, 28),
      children: [
        Center(
          child: Container(
            width: 40,
            height: 4,
            decoration: BoxDecoration(
              color: AppColors.borderStrong,
              borderRadius: BorderRadius.circular(4),
            ),
          ),
        ),
        const SizedBox(height: 16),
        const Text(
          '금융 캘린더 전체 일정',
          style: TextStyle(
            fontSize: 19,
            fontWeight: FontWeight.w900,
            color: AppColors.ink,
          ),
        ),
        const SizedBox(height: 4),
        Text(
          '한국 시간(KST) 기준 · ${calendar.updatedLabel}',
          style: const TextStyle(fontSize: 11.5, color: AppColors.ink3),
        ),
        const SizedBox(height: 18),
        if (days.isEmpty)
          const Text(
            '표시할 일정이 없습니다.',
            style: TextStyle(fontSize: 13, color: AppColors.ink3),
          ),
        for (final day in days) ...[
          Row(
            children: [
              Text(
                '${day.month}월 ${day.day}일 ${_weekdayLabels[day.weekday - 1]}',
                style: const TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w900,
                  color: AppColors.ink,
                ),
              ),
              if (day == today) ...[
                const SizedBox(width: 6),
                const AppPill(label: '오늘', color: AppColors.primary),
              ],
              const SizedBox(width: 8),
              const Expanded(child: Divider(height: 1)),
            ],
          ),
          const SizedBox(height: 8),
          for (final event in grouped[day]!) _sheetRow(event),
          const SizedBox(height: 12),
        ],
        const SizedBox(height: 6),
        Text(
          '출처: ${calendar.source}. 발표 기관이 일정을 바꾸면 달라질 수 있습니다.',
          style: const TextStyle(
            fontSize: 10.5,
            color: AppColors.inkDisabled,
            height: 1.45,
          ),
        ),
      ],
    );
  }

  Widget _sheetRow(EconomicEvent event) {
    final accent = switch (event.importance) {
      >= 3 => AppColors.rose,
      2 => AppColors.primary,
      _ => AppColors.ink3,
    };
    return Padding(
      padding: const EdgeInsets.only(bottom: 9),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 44,
            child: Text(
              event.timeLabel,
              style: TextStyle(
                fontSize: 11,
                fontWeight: FontWeight.w800,
                color: accent,
              ),
            ),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '${event.marketLabel} ${event.title}',
                  style: const TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w700,
                    color: AppColors.ink,
                    height: 1.45,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  '${event.category} · ${event.importanceLabel}',
                  style: TextStyle(fontSize: 10.5, color: accent),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
