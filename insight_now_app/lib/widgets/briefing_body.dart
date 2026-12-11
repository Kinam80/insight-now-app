import 'package:flutter/material.dart';

import '../theme/app_theme.dart';

/// 일일 브리핑 본문 렌더러.
///
/// 생성된 브리핑은 `## 제목` + 불릿 + `**강조**` 위주이고, 예전 글에는 파이프(|)
/// 표가 섞여 있습니다. 기본 마크다운 위젯은 좁은 화면에서 표 칸이 넘치고
/// 줄이 어색하게 끊겨 "칸 오류"처럼 보였습니다. 여기서는
///  - 문단·불릿은 넉넉한 줄간격(1.6)과 문단 여백으로 읽기 쉽게,
///  - 표는 칸을 잘라내지 않고 **행마다 라벨–값 카드**로 바꿔
///  - 마크다운 잔재(`[cite: 1]`, 짝이 안 맞는 `**`, 표 구분선)는 지워서
/// 보여 줍니다.
///
/// 상세 화면을 위해 세 가지를 더 지원합니다(모두 기본값은 꺼짐 — 정부 보고서 탭처럼
/// 그대로 읽기만 하는 곳에서는 예전과 똑같이 그립니다).
///  - [highlightKeyPoints]: '30초 요약'·'오늘의 결론 3줄' 같은 3줄 요약을 맨 위
///    **핵심 3줄** 카드로 강조하고, 본문에서는 그 섹션을 건너뜁니다(중복 방지).
///  - [showToc]: 섹션 목차 칩. 누르면 해당 섹션으로 스크롤합니다.
///  - [textScale]: 글자 크기 배율(1.0 = 기본). 모든 글자를 한 번에 확대·축소합니다.
///
/// 2026-12-11 수정: 정부 보고서 카드를 펼쳐도 제목만 보이고 본문이 사라지던
/// 문제를 고쳤습니다. 원인은 본문을 "블록 객체 → 타입별 분기"로 그리던 경로였고
/// (분기에 걸리지 않은 블록은 소리 없이 빈 목록이 되어 사라졌습니다), 이제는
/// **원문 줄을 그대로 훑어** 제목·불릿·표·인용·문단을 그립니다. 어떤 줄도
/// 빠지지 않도록, 해석하지 못한 줄은 일반 문단으로 반드시 남깁니다.
class BriefingBody extends StatefulWidget {
  const BriefingBody({
    super.key,
    required this.markdown,
    this.highlightKeyPoints = false,
    this.showToc = false,
    this.textScale = 1.0,
  });

  final String markdown;
  final bool highlightKeyPoints;
  final bool showToc;
  final double textScale;

  @override
  State<BriefingBody> createState() => _BriefingBodyState();
}

class _BriefingBodyState extends State<BriefingBody> {
  /// 3줄 요약으로 강조할 섹션 이름(회차 프롬프트의 '30초 요약'·'오늘의 결론 3줄').
  static bool _isKeyPointHeading(String text) =>
      text.contains('30초 요약') ||
      text.contains('핵심 3줄') ||
      text.contains('결론 3줄');

  @override
  Widget build(BuildContext context) {
    final sections = splitBriefingSections(
      sanitizeReportMarkdown(widget.markdown),
    );
    if (sections.isEmpty) {
      return const Text(
        '내용이 준비되지 않았습니다.',
        style: TextStyle(color: AppColors.ink3, fontSize: 14),
      );
    }

    // 강조할 3줄 요약 섹션(있으면)은 맨 위 카드로 빼고 본문에서는 건너뜁니다.
    var highlight = -1;
    if (widget.highlightKeyPoints) {
      for (var i = 0; i < sections.length; i++) {
        final title = sections[i].title;
        if (title != null && _isKeyPointHeading(title)) {
          highlight = i;
          break;
        }
      }
    }

    final children = <Widget>[];
    final tocLabels = <String>[];
    final tocKeys = <GlobalKey>[];

    if (widget.showToc) {
      for (var i = 0; i < sections.length; i++) {
        final title = sections[i].title;
        if (i == highlight || title == null) continue;
        tocLabels.add(title);
        tocKeys.add(GlobalKey());
      }
    }

    if (widget.showToc && tocLabels.length > 1) {
      children.add(_buildToc(tocLabels, tocKeys));
    }
    if (highlight >= 0) {
      children.add(_buildKeyPoints(sections[highlight]));
    }

    var tocAt = 0;
    for (var i = 0; i < sections.length; i++) {
      if (i == highlight) continue;
      final section = sections[i];
      GlobalKey? key;
      if (widget.showToc && section.title != null) {
        key = tocKeys[tocAt++];
      }
      children.add(
        _SectionCard(
          key: key,
          title: section.title,
          level: section.level,
          children: renderBriefingLines(section.lines),
        ),
      );
    }

    final content = Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: children,
    );

    final media = MediaQuery.maybeOf(context);
    if (media == null || widget.textScale == 1.0) return content;
    return MediaQuery(
      data: media.copyWith(textScaler: TextScaler.linear(widget.textScale)),
      child: content,
    );
  }

  /// 섹션 목차 칩 — 누르면 해당 섹션 카드가 화면 맨 위로 옵니다.
  Widget _buildToc(List<String> labels, List<GlobalKey> keys) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Wrap(
        spacing: 6,
        runSpacing: 6,
        children: [
          for (var i = 0; i < labels.length; i++)
            ActionChip(
              key: Key('briefing-toc-$i'),
              visualDensity: VisualDensity.compact,
              label: Text(
                _shortLabel(labels[i]),
                style: const TextStyle(fontSize: 11.5),
              ),
              onPressed: () {
                final target = keys[i].currentContext;
                if (target == null) return;
                Scrollable.ensureVisible(
                  target,
                  duration: const Duration(milliseconds: 260),
                  curve: Curves.easeOut,
                  alignment: 0.02,
                );
              },
            ),
        ],
      ),
    );
  }

  String _shortLabel(String text) {
    final clean = text.replaceAll(RegExp(r'[*_`]'), '').trim();
    return clean.length <= 16 ? clean : '${clean.substring(0, 16)}…';
  }

  /// 3줄 요약 섹션의 문장만 뽑습니다(불릿 → 문단 순, 최대 3줄).
  List<String> _keyPointLines(ReportSection section) {
    final lines = <String>[];
    for (final line in section.lines) {
      if (lines.length >= 3) break;
      final trimmed = line.trim();
      if (trimmed.isEmpty) continue;
      if (trimmed.startsWith('#') ||
          trimmed.startsWith('|') ||
          RegExp(r'^(-{3,}|\*{3,}|_{3,})$').hasMatch(trimmed)) {
        continue;
      }
      final bullet = RegExp(r'^([-*•·▪◦]|\d{1,2}[.)])\s+(.*)$')
          .firstMatch(trimmed);
      final value = (bullet == null ? trimmed : bullet.group(2)!.trim()).trim();
      if (value.isNotEmpty) lines.add(value);
    }
    return lines;
  }

  /// 맨 위 **핵심 3줄** 강조 카드.
  Widget _buildKeyPoints(ReportSection section) {
    final lines = _keyPointLines(section);
    if (lines.isEmpty) return const SizedBox.shrink();

    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 15),
      decoration: BoxDecoration(
        color: AppColors.primarySoft,
        borderRadius: BorderRadius.circular(AppRadius.card),
        border: Border.all(color: AppColors.primary.withValues(alpha: 0.20)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(
                Icons.bolt_rounded,
                color: AppColors.primary,
                size: 19,
              ),
              const SizedBox(width: 6),
              const Text(
                '핵심 3줄',
                style: TextStyle(
                  color: AppColors.primary,
                  fontSize: 13,
                  fontWeight: FontWeight.w900,
                  letterSpacing: -0.2,
                ),
              ),
              const Spacer(),
              Text(
                '${lines.length}줄 요약',
                style: const TextStyle(
                  color: AppColors.ink3,
                  fontSize: 10,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ],
          ),
          const SizedBox(height: 11),
          for (var i = 0; i < lines.length; i++)
            Padding(
              padding: EdgeInsets.only(bottom: i == lines.length - 1 ? 0 : 9),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Container(
                    width: 17,
                    height: 17,
                    margin: const EdgeInsets.only(top: 2),
                    alignment: Alignment.center,
                    decoration: const BoxDecoration(
                      color: AppColors.primary,
                      shape: BoxShape.circle,
                    ),
                    child: Text(
                      '${i + 1}',
                      style: const TextStyle(
                        color: Colors.white,
                        fontSize: 9.5,
                        fontWeight: FontWeight.w900,
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text.rich(
                      inlineSpans(
                        lines[i],
                        base: const TextStyle(
                          color: AppColors.ink,
                          fontSize: 13.5,
                          height: 1.55,
                          fontWeight: FontWeight.w500,
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

/// 제목 + 본문을 담는 카드. 제목이 없으면 여백만 있는 안내 카드가 됩니다.
class _SectionCard extends StatelessWidget {
  const _SectionCard({
    super.key,
    required this.title,
    required this.level,
    required this.children,
  });

  final String? title;
  final int level;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final accent = switch (title) {
      null => AppColors.ink3,
      _ when level <= 1 => AppColors.primary,
      _ when level == 2 => AppColors.sky,
      _ => AppColors.teal,
    };

    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 12),
      decoration: BoxDecoration(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(AppRadius.card),
        border: Border.all(color: AppColors.border),
        boxShadow: const [
          BoxShadow(
            color: AppColors.shadow,
            blurRadius: 14,
            offset: Offset(0, 5),
          ),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (title != null) ...[
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Container(
                  width: 3,
                  height: 17,
                  margin: const EdgeInsets.only(top: 2, right: 8),
                  decoration: BoxDecoration(
                    color: accent,
                    borderRadius: BorderRadius.circular(2),
                  ),
                ),
                Expanded(
                  child: Text.rich(
                    inlineSpans(
                      title!,
                      base: TextStyle(
                        color: AppColors.ink,
                        fontSize: level <= 1 ? 17 : 15,
                        fontWeight: FontWeight.w900,
                        height: 1.4,
                        letterSpacing: -0.2,
                      ),
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
          ],
          ...children,
        ],
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// 마크다운 정리 + 섹션 나누기 + 줄 렌더링
// ---------------------------------------------------------------------------

/// 본문 한 섹션(제목 + 그 아래 원문 줄들).
///
/// 블록 객체로 한 번 바꿨다가 다시 그리면 해석이 어긋난 줄이 조용히 사라질 수
/// 있어서, 화면은 **원문 줄을 그대로** 들고 그립니다.
class ReportSection {
  ReportSection({required this.title, required this.level, List<String>? lines})
    : lines = lines ?? <String>[];

  final String? title;
  final int level;
  final List<String> lines;

  bool get isEmpty => title == null && !lines.any((line) => line.trim().isNotEmpty);
}

/// 정리된 본문을 제목 기준으로 나눕니다. 제목 앞에 있는 줄은 제목 없는 섹션이 됩니다.
List<ReportSection> splitBriefingSections(String text) {
  final sections = <ReportSection>[];
  var current = ReportSection(title: null, level: 2);
  for (final raw in text.split('\n')) {
    final heading = RegExp(r'^(#{1,6})\s*(.+)$').firstMatch(raw.trim());
    if (heading != null) {
      if (!current.isEmpty) sections.add(current);
      current = ReportSection(
        title: _stripTrailingColon(heading.group(2)!),
        level: heading.group(1)!.length,
      );
      continue;
    }
    current.lines.add(raw);
  }
  if (!current.isEmpty) sections.add(current);
  return sections;
}

/// 한 섹션의 원문 줄들을 화면 위젯으로 바꿉니다.
///
/// 제목·불릿·표·인용·문단을 줄 단위로 처리하고, 해석하지 못한 줄도 문단으로
/// 남겨 **어떤 줄도 사라지지 않게** 합니다.
List<Widget> renderBriefingLines(List<String> lines) {
  final widgets = <Widget>[];
  final bullet = RegExp(r'^([-*•·▪◦]|\d{1,2}[.)])\s+(.*)$');
  final divider = RegExp(r'^(-{3,}|\*{3,}|_{3,})$');
  var i = 0;

  while (i < lines.length) {
    final raw = lines[i];
    final trimmed = raw.trim();

    if (trimmed.isEmpty) {
      i++;
      continue;
    }

    // 표: | 로 시작하는 연속 줄
    if (trimmed.startsWith('|')) {
      final tableLines = <String>[];
      while (i < lines.length && lines[i].trim().startsWith('|')) {
        tableLines.add(lines[i].trim());
        i++;
      }
      final table = _parseTable(tableLines);
      if (table != null) {
        widgets.add(_buildTable(table));
      } else {
        widgets.add(_paragraph(tableLines.join(' ')));
      }
      continue;
    }

    // 구분선
    if (divider.hasMatch(trimmed)) {
      i++;
      continue;
    }

    // 인용
    if (trimmed.startsWith('>')) {
      final buffer = <String>[];
      while (i < lines.length && lines[i].trim().startsWith('>')) {
        buffer.add(lines[i].trim().replaceFirst(RegExp(r'^>\s?'), ''));
        i++;
      }
      final quote = buffer.join(' ').trim();
      if (quote.isNotEmpty) widgets.add(_quote(quote));
      continue;
    }

    // 불릿 / 번호 목록 (들여쓴 하위 항목 포함)
    if (bullet.hasMatch(trimmed)) {
      final items = <_BulletItem>[];
      var ordered = false;
      while (i < lines.length) {
        final current = lines[i];
        final currentTrimmed = current.trim();
        final match = bullet.firstMatch(currentTrimmed);
        if (match != null) {
          if (RegExp(r'^\d').hasMatch(match.group(1)!)) ordered = true;
          final indent = current.length - current.trimLeft().length;
          items.add(
            _BulletItem(match.group(2)!.trim(), sub: indent >= 2),
          );
          i++;
          continue;
        }
        // 목록 안에서 줄바꿈된 이어지는 문장
        if (currentTrimmed.isNotEmpty &&
            !currentTrimmed.startsWith('#') &&
            !currentTrimmed.startsWith('|') &&
            !currentTrimmed.startsWith('>') &&
            items.isNotEmpty) {
          final last = items.last;
          items[items.length - 1] = _BulletItem(
            '${last.text} $currentTrimmed',
            sub: last.sub,
          );
          i++;
          continue;
        }
        break;
      }
      if (items.isNotEmpty) widgets.add(_buildList(items, ordered));
      continue;
    }

    // 문단: 빈 줄이나 다른 요소가 시작되기 전까지 모읍니다.
    final buffer = <String>[];
    while (i < lines.length) {
      final current = lines[i].trim();
      if (current.isEmpty ||
          current.startsWith('#') ||
          current.startsWith('|') ||
          current.startsWith('>') ||
          divider.hasMatch(current) ||
          bullet.hasMatch(current)) {
        break;
      }
      buffer.add(current);
      i++;
    }
    if (buffer.isNotEmpty) {
      widgets.add(_paragraph(buffer.join(' ')));
    } else {
      // 어떤 분기에도 걸리지 않은 줄 — 글이 사라지지 않도록 그대로 남깁니다.
      widgets.add(_paragraph(trimmed));
      i++;
    }
  }

  return widgets;
}

class _BulletItem {
  const _BulletItem(this.text, {this.sub = false});

  final String text;
  final bool sub;
}

Widget _paragraph(String text) {
  return Padding(
    padding: const EdgeInsets.only(bottom: 10),
    child: Text.rich(
      inlineSpans(
        text,
        base: const TextStyle(
          color: AppColors.ink,
          fontSize: 14.5,
          height: 1.66,
        ),
      ),
    ),
  );
}

Widget _quote(String text) {
  return Container(
    margin: const EdgeInsets.only(bottom: 10),
    padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
    decoration: const BoxDecoration(
      color: AppColors.surfaceAlt,
      borderRadius: BorderRadius.only(
        topRight: Radius.circular(10),
        bottomRight: Radius.circular(10),
      ),
      border: Border(left: BorderSide(color: AppColors.borderStrong, width: 3)),
    ),
    child: Text.rich(
      inlineSpans(
        text,
        base: const TextStyle(color: AppColors.ink2, fontSize: 13.5, height: 1.6),
      ),
    ),
  );
}

Widget _buildList(List<_BulletItem> items, bool ordered) {
  final children = <Widget>[];
  for (var i = 0; i < items.length; i++) {
    final item = items[i];
    children.add(
      Padding(
        padding: EdgeInsets.only(
          left: item.sub ? 14 : 0,
          bottom: i == items.length - 1 ? 8 : 7,
        ),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: const EdgeInsets.only(top: 7, right: 8),
              child: Container(
                width: item.sub ? 4 : 5,
                height: item.sub ? 4 : 5,
                decoration: BoxDecoration(
                  color: ordered ? AppColors.primary : AppColors.inkDisabled,
                  shape: BoxShape.circle,
                ),
              ),
            ),
            Expanded(
              child: Text.rich(
                inlineSpans(
                  item.text,
                  base: TextStyle(
                    color: AppColors.ink,
                    fontSize: item.sub ? 13.5 : 14.5,
                    height: 1.62,
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
  return Column(crossAxisAlignment: CrossAxisAlignment.start, children: children);
}

/// 표 — 칸을 잘라내지 않도록 행마다 '라벨: 값' 카드로 보여 줍니다.
Widget _buildTable(List<List<String>> rows) {
  final headers = rows.first;
  final body = rows.length > 1 ? rows.sublist(1) : rows;
  return Container(
    margin: const EdgeInsets.only(bottom: 10),
    decoration: BoxDecoration(
      color: AppColors.surfaceAlt,
      borderRadius: BorderRadius.circular(14),
      border: Border.all(color: AppColors.border),
    ),
    child: Column(
      children: [
        for (var r = 0; r < body.length; r++)
          Container(
            padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
            decoration: BoxDecoration(
              border: r == 0
                  ? null
                  : const Border(top: BorderSide(color: AppColors.border)),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                for (var c = 0; c < body[r].length; c++)
                  if (body[r][c].trim().isNotEmpty)
                    Padding(
                      padding: EdgeInsets.only(
                        bottom: c == body[r].length - 1 ? 0 : 4,
                      ),
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          if (headers.length > 1)
                            SizedBox(
                              width: 74,
                              child: Text(
                                c < headers.length && headers[c].isNotEmpty
                                    ? headers[c]
                                    : '항목',
                                style: const TextStyle(
                                  color: AppColors.ink3,
                                  fontSize: 11.5,
                                  fontWeight: FontWeight.w700,
                                  height: 1.5,
                                ),
                              ),
                            ),
                          Expanded(
                            child: Text.rich(
                              inlineSpans(
                                body[r][c],
                                base: TextStyle(
                                  color: AppColors.ink,
                                  fontSize: 13,
                                  height: 1.55,
                                  fontWeight: c == 0
                                      ? FontWeight.w700
                                      : FontWeight.w500,
                                ),
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
              ],
            ),
          ),
      ],
    ),
  );
}

/// 브리핑 본문에 섞여 읽기를 방해하는 마크다운 잔재를 정리합니다.
String sanitizeReportMarkdown(String raw) {
  var text = raw.replaceAll('\r\n', '\n');

  // 제로폭 문자·BOM 제거
  text = text.replaceAll(RegExp('[\u200B\u200C\u200D\uFEFF]'), '');

  // [cite: 1] · [cite:1,2] · 【3†source】 같은 인용 표식 제거
  text = text.replaceAll(
    RegExp(r'\[cite:\s*[\d,\s]+\]', caseSensitive: false),
    '',
  );
  text = text.replaceAll(RegExp(r'【[^】]{0,24}】'), '');
  text = text.replaceAll(RegExp(r'\[\d+\]'), '');

  // 표 구분선(|:--|--:|)·구분선(---)만 있는 줄은 지웁니다.
  text = text.replaceAll(
    RegExp(r'^[ \t]*\|?[ \t:\-|]{3,}\|?[ \t]*$', multiLine: true),
    '',
  );

  // 짝이 맞지 않는 강조 표시는 줄 단위로 정리 (글자가 별표로 보이는 문제 방지)
  final lines = text.split('\n').map((line) {
    final marks = '**'.allMatches(line).length;
    if (marks.isOdd) {
      return line.replaceAll('**', '');
    }
    return line;
  }).toList();
  text = lines.join('\n');

  // 굵은 제목 앞뒤 공백 정리, 연속 빈 줄 축소
  text = text.replaceAll(RegExp(r'\n{3,}'), '\n\n');
  text = text.replaceAll(RegExp(r'[ \t]+\n'), '\n');
  return text.trim();
}

/// 마크다운 본문을 블록으로 나눕니다(테스트·다른 화면 호환용).
List<BriefingBlock> parseBriefingBlocks(String text) {
  final blocks = <BriefingBlock>[];
  for (final section in splitBriefingSections(text)) {
    final title = section.title;
    if (title != null) {
      blocks.add(BriefingHeading(level: section.level, text: title));
    }
    blocks.addAll(_parseLinesToBlocks(section.lines));
  }
  return blocks;
}

List<BriefingBlock> _parseLinesToBlocks(List<String> lines) {
  final blocks = <BriefingBlock>[];
  final bullet = RegExp(r'^([-*•·▪◦]|\d{1,2}[.)])\s+(.*)$');
  var i = 0;
  while (i < lines.length) {
    final trimmed = lines[i].trim();
    if (trimmed.isEmpty) {
      i++;
      continue;
    }
    if (trimmed.startsWith('|')) {
      final tableLines = <String>[];
      while (i < lines.length && lines[i].trim().startsWith('|')) {
        tableLines.add(lines[i].trim());
        i++;
      }
      final rows = _parseTable(tableLines);
      if (rows != null) {
        blocks.add(
          BriefingTable(headers: rows.first, rows: rows.sublist(1)),
        );
      }
      continue;
    }
    if (RegExp(r'^(-{3,}|\*{3,}|_{3,})$').hasMatch(trimmed)) {
      i++;
      continue;
    }
    if (trimmed.startsWith('>')) {
      final buffer = <String>[];
      while (i < lines.length && lines[i].trim().startsWith('>')) {
        buffer.add(lines[i].trim().replaceFirst(RegExp(r'^>\s?'), ''));
        i++;
      }
      final quote = buffer.join(' ').trim();
      if (quote.isNotEmpty) blocks.add(BriefingQuote(quote));
      continue;
    }
    if (bullet.hasMatch(trimmed)) {
      final items = <String>[];
      var ordered = false;
      while (i < lines.length) {
        final current = lines[i].trim();
        final match = bullet.firstMatch(current);
        if (match != null) {
          if (RegExp(r'^\d').hasMatch(match.group(1)!)) ordered = true;
          items.add(match.group(2)!.trim());
          i++;
          continue;
        }
        if (current.isNotEmpty &&
            !current.startsWith('#') &&
            !current.startsWith('|') &&
            !current.startsWith('>') &&
            items.isNotEmpty) {
          items[items.length - 1] = '${items.last} $current';
          i++;
          continue;
        }
        break;
      }
      blocks.add(BriefingList(items: items, ordered: ordered));
      continue;
    }
    final buffer = <String>[];
    while (i < lines.length) {
      final current = lines[i].trim();
      if (current.isEmpty ||
          current.startsWith('#') ||
          current.startsWith('|') ||
          current.startsWith('>') ||
          bullet.hasMatch(current)) {
        break;
      }
      buffer.add(current);
      i++;
    }
    if (buffer.isNotEmpty) {
      blocks.add(BriefingParagraph(buffer.join(' ')));
    } else {
      blocks.add(BriefingParagraph(trimmed));
      i++;
    }
  }
  return blocks;
}

/// 파이프 표를 행/칸으로 나눕니다. 구분선 행은 버립니다.
List<List<String>>? _parseTable(List<String> lines) {
  final rows = <List<String>>[];
  for (final line in lines) {
    final cells = line
        .replaceAll(RegExp(r'^\|'), '')
        .replaceAll(RegExp(r'\|$'), '')
        .split('|')
        .map((cell) => cell.trim())
        .toList();
    if (cells.every((cell) => RegExp(r'^:?-{2,}:?$').hasMatch(cell))) {
      continue;
    }
    if (cells.any((cell) => cell.isNotEmpty)) rows.add(cells);
  }
  if (rows.isEmpty) return null;
  final width = rows.map((row) => row.length).reduce((a, b) => a > b ? a : b);
  return rows
      .map((row) => [...row, ...List<String>.filled(width - row.length, '')])
      .toList();
}

String _stripTrailingColon(String value) {
  final trimmed = value.replaceAll(RegExp(r'[*_`]'), '').trim();
  return trimmed.endsWith(':')
      ? trimmed.substring(0, trimmed.length - 1)
      : trimmed;
}

/// `**굵게**` · `*기울임*` · `` `코드` `` · `[링크](주소)`를 TextSpan으로 바꿉니다.
TextSpan inlineSpans(String text, {required TextStyle base}) {
  final spans = <TextSpan>[];
  var index = 0;
  final pattern = RegExp(
    r'(\*\*[^*]+\*\*)|(\*[^*\n]+\*)|(`[^`]+`)|(\[[^\]]+\]\([^)]+\))',
  );

  for (final match in pattern.allMatches(text)) {
    if (match.start > index) {
      spans.add(TextSpan(text: text.substring(index, match.start)));
    }
    final value = match.group(0)!;
    if (value.startsWith('**')) {
      spans.add(
        TextSpan(
          text: value.substring(2, value.length - 2),
          style: const TextStyle(
            fontWeight: FontWeight.w800,
            color: AppColors.ink,
          ),
        ),
      );
    } else if (value.startsWith('`')) {
      spans.add(
        TextSpan(
          text: value.substring(1, value.length - 1),
          style: const TextStyle(
            fontFamily: 'monospace',
            backgroundColor: AppColors.surfaceAlt,
            color: AppColors.primaryDark,
          ),
        ),
      );
    } else if (value.startsWith('[')) {
      final linkText = value.substring(1, value.indexOf(']'));
      spans.add(
        TextSpan(
          text: linkText,
          style: const TextStyle(
            color: AppColors.sky,
            decoration: TextDecoration.underline,
            decorationColor: AppColors.sky,
          ),
        ),
      );
    } else if (value.startsWith('*')) {
      spans.add(
        TextSpan(
          text: value.substring(1, value.length - 1),
          style: const TextStyle(
            fontStyle: FontStyle.italic,
            color: AppColors.ink2,
          ),
        ),
      );
    }
    index = match.end;
  }

  if (index < text.length) {
    spans.add(TextSpan(text: text.substring(index)));
  }

  return TextSpan(style: base, children: spans);
}

sealed class BriefingBlock {
  const BriefingBlock();
}

class BriefingHeading extends BriefingBlock {
  const BriefingHeading({required this.level, required this.text});
  final int level;
  final String text;
}

class BriefingParagraph extends BriefingBlock {
  const BriefingParagraph(this.text);
  final String text;
}

class BriefingList extends BriefingBlock {
  const BriefingList({required this.items, required this.ordered});
  final List<String> items;
  final bool ordered;
}

class BriefingQuote extends BriefingBlock {
  const BriefingQuote(this.text);
  final String text;
}

class BriefingTable extends BriefingBlock {
  const BriefingTable({required this.headers, required this.rows});
  final List<String> headers;
  final List<List<String>> rows;
}
