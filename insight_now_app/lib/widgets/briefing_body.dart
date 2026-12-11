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
    final blocks = parseBriefingBlocks(
      sanitizeReportMarkdown(widget.markdown),
    );
    if (blocks.isEmpty) {
      return const Text(
        '내용이 준비되지 않았습니다.',
        style: TextStyle(color: AppColors.ink3, fontSize: 14),
      );
    }

    // 강조할 3줄 요약 섹션의 위치와 끝(다음 제목 앞까지)을 찾습니다.
    var highlightAt = -1;
    if (widget.highlightKeyPoints) {
      for (var i = 0; i < blocks.length; i++) {
        final block = blocks[i];
        if (block is BriefingHeading && _isKeyPointHeading(block.text)) {
          highlightAt = i;
          break;
        }
      }
    }
    var highlightEnd = blocks.length;
    if (highlightAt >= 0) {
      for (var i = highlightAt + 1; i < blocks.length; i++) {
        if (blocks[i] is BriefingHeading) {
          highlightEnd = i;
          break;
        }
      }
    }

    final sections = <Widget>[];
    final tocLabels = <String>[];
    final tocKeys = <GlobalKey>[];
    var index = 0;
    while (index < blocks.length) {
      if (index == highlightAt) {
        index = highlightEnd;
        continue;
      }
      final block = blocks[index];
      if (block is BriefingHeading) {
        final body = <Widget>[];
        var cursor = index + 1;
        while (cursor < blocks.length && blocks[cursor] is! BriefingHeading) {
          if (cursor < highlightAt || cursor >= highlightEnd) {
            body.addAll(_renderBlock(blocks[cursor]));
          }
          cursor++;
        }
        final sectionKey = GlobalKey();
        tocLabels.add(block.text);
        tocKeys.add(sectionKey);
        sections.add(
          _SectionCard(
            key: sectionKey,
            title: block.text,
            level: block.level,
            children: body,
          ),
        );
        index = cursor;
        continue;
      }

      // 제목 없이 시작하는 문단·리스트는 카드 하나로 묶습니다.
      final body = <Widget>[];
      var cursor = index;
      while (cursor < blocks.length && blocks[cursor] is! BriefingHeading) {
        if (cursor < highlightAt || cursor >= highlightEnd) {
          body.addAll(_renderBlock(blocks[cursor]));
        }
        cursor++;
      }
      sections.add(_SectionCard(title: null, level: 2, children: body));
      index = cursor;
    }

    final children = <Widget>[];
    if (widget.showToc && tocLabels.length > 1) {
      children.add(_buildToc(tocLabels, tocKeys));
    }
    if (highlightAt >= 0) {
      children.add(_buildKeyPoints(blocks, highlightAt, highlightEnd));
    }
    children.addAll(sections);

    final content = Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: children,
    );

    final media = MediaQuery.maybeOf(context);
    if (media == null || widget.textScale == 1.0) return content;
    return MediaQuery(
      data: media.copyWith(
        textScaler: TextScaler.linear(widget.textScale),
      ),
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
  List<String> _keyPointLines(
    List<BriefingBlock> blocks,
    int start,
    int end,
  ) {
    final lines = <String>[];
    for (var i = start + 1; i < end; i++) {
      if (lines.length >= 3) break;
      final block = blocks[i];
      if (block is BriefingList) {
        for (final item in block.items) {
          if (lines.length >= 3) break;
          if (item.trim().isNotEmpty) lines.add(item.trim());
        }
      } else if (block is BriefingParagraph) {
        if (block.text.trim().isNotEmpty) lines.add(block.text.trim());
      }
    }
    return lines;
  }

  /// 맨 위 **핵심 3줄** 강조 카드.
  Widget _buildKeyPoints(
    List<BriefingBlock> blocks,
    int start,
    int end,
  ) {
    final lines = _keyPointLines(blocks, start, end);
    if (lines.isEmpty) return const SizedBox.shrink();

    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 15),
      decoration: BoxDecoration(
        color: AppColors.primarySoft,
        borderRadius: BorderRadius.circular(AppRadius.card),
        border: Border.all(
          color: AppColors.primary.withValues(alpha: 0.20),
        ),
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
              padding: EdgeInsets.only(
                bottom: i == lines.length - 1 ? 0 : 9,
              ),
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

  List<Widget> _renderBlock(BriefingBlock block) {
    if (block is BriefingHeading) return const [];
    if (block is BriefingParagraph) {
      return [
        Padding(
          padding: const EdgeInsets.only(bottom: 10),
          child: Text.rich(
            inlineSpans(
              block.text,
              base: const TextStyle(
                color: AppColors.ink,
                fontSize: 14.5,
                height: 1.66,
              ),
            ),
          ),
        ),
      ];
    }
    if (block is BriefingList) {
      final items = <Widget>[];
      for (var i = 0; i < block.items.length; i++) {
        items.add(
          Padding(
            padding: EdgeInsets.only(
              bottom: i == block.items.length - 1 ? 8 : 7,
            ),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Padding(
                  padding: const EdgeInsets.only(top: 7, right: 8),
                  child: Container(
                    width: 5,
                    height: 5,
                    decoration: BoxDecoration(
                      color: block.ordered
                          ? AppColors.primary
                          : AppColors.inkDisabled,
                      shape: BoxShape.circle,
                    ),
                  ),
                ),
                Expanded(
                  child: Text.rich(
                    inlineSpans(
                      block.items[i],
                      base: const TextStyle(
                        color: AppColors.ink,
                        fontSize: 14.5,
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
      return items;
    }
    if (block is BriefingQuote) {
      return [
        Container(
          margin: const EdgeInsets.only(bottom: 10),
          padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
          decoration: const BoxDecoration(
            color: AppColors.surfaceAlt,
            borderRadius: BorderRadius.only(
              topRight: Radius.circular(10),
              bottomRight: Radius.circular(10),
            ),
            border: Border(
              left: BorderSide(color: AppColors.borderStrong, width: 3),
            ),
          ),
          child: Text.rich(
            inlineSpans(
              block.text,
              base: const TextStyle(
                color: AppColors.ink2,
                fontSize: 13.5,
                height: 1.6,
              ),
            ),
          ),
        ),
      ];
    }
    if (block is BriefingTable) {
      return [_buildTable(block)];
    }
    return const [];
  }

  /// 표 — 칸을 잘라내지 않도록 행마다 '라벨: 값' 카드로 보여 줍니다.
  Widget _buildTable(BriefingTable table) {
    final headers = table.headers;
    return Container(
      margin: const EdgeInsets.only(bottom: 10),
      decoration: BoxDecoration(
        color: AppColors.surfaceAlt,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        children: [
          for (var r = 0; r < table.rows.length; r++)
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
                  for (var c = 0; c < table.rows[r].length; c++)
                    if (table.rows[r][c].trim().isNotEmpty)
                      Padding(
                        padding: EdgeInsets.only(
                          bottom: c == table.rows[r].length - 1 ? 0 : 4,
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
                                  table.rows[r][c],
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
// 마크다운 정리 + 파싱
// ---------------------------------------------------------------------------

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

  // 표 구분선(|:--|--:|)은 파서가 처리하므로 그대로 두고, 남은 파이프만 있는 줄 제거
  text = text.replaceAll(
    RegExp(r'^\s*\|?[\s:\-|]{3,}\|?\s*$', multiLine: true),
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

/// 마크다운 본문을 화면 블록으로 나눕니다.
List<BriefingBlock> parseBriefingBlocks(String text) {
  final blocks = <BriefingBlock>[];
  final lines = text.split('\n');
  var i = 0;

  while (i < lines.length) {
    final line = lines[i];
    final trimmed = line.trim();

    if (trimmed.isEmpty) {
      i++;
      continue;
    }

    // 제목
    final heading = RegExp(r'^(#{1,6})\s*(.+)$').firstMatch(trimmed);
    if (heading != null) {
      blocks.add(
        BriefingHeading(
          level: heading.group(1)!.length,
          text: _stripTrailingColon(heading.group(2)!.trim()),
        ),
      );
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
      if (table != null) blocks.add(table);
      continue;
    }

    // 구분선
    if (RegExp(r'^(-{3,}|\*{3,}|_{3,})$').hasMatch(trimmed)) {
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
      if (quote.isNotEmpty) blocks.add(BriefingQuote(quote));
      continue;
    }

    // 불릿 / 번호 목록
    final bullet = RegExp(r'^([-*•·▪◦]|\d{1,2}[.)])\s+(.*)$');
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
        // 목록 안에서 줄바꿈된 이어지는 문장
        if (current.isNotEmpty &&
            !current.startsWith('#') &&
            !current.startsWith('|') &&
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

    // 문단: 빈 줄이나 다른 블록 시작 전까지 모읍니다.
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
    }
  }

  return blocks;
}

BriefingTable? _parseTable(List<String> lines) {
  final rows = <List<String>>[];
  for (final line in lines) {
    final cells = line
        .replaceAll(RegExp(r'^\|'), '')
        .replaceAll(RegExp(r'\|$'), '')
        .split('|')
        .map((cell) => cell.trim())
        .toList();
    // 구분선 행(| --- | :--: |)은 건너뜁니다.
    if (cells.every((cell) => RegExp(r'^:?-{2,}:?$').hasMatch(cell))) {
      continue;
    }
    if (cells.any((cell) => cell.isNotEmpty)) rows.add(cells);
  }
  if (rows.isEmpty) return null;
  final width = rows.map((row) => row.length).reduce((a, b) => a > b ? a : b);
  final normalized = rows
      .map((row) => [...row, ...List<String>.filled(width - row.length, '')])
      .toList();
  final headers = normalized.first;
  final body = normalized.length > 1 ? normalized.sublist(1) : normalized;
  return BriefingTable(headers: headers, rows: body);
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
