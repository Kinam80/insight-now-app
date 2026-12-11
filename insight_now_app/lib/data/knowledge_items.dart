import 'dart:convert';

import 'package:flutter/services.dart' show AssetBundle, rootBundle;

/// 기초 지식 항목 하나(용어 · 계산식 · 실전 팁).
///
/// 예전에는 `tabs/market_index_tab.dart`에 6개를 하드코딩했지만, 항목이 늘어나자
/// 화면 코드가 데이터로 뒤덮였습니다. 지금은 `assets/data/knowledge_base.json`을
/// 읽어 화면은 그리기만 합니다(항목 추가 = JSON 한 줄 추가).
class KnowledgeItem {
  const KnowledgeItem({
    required this.term,
    required this.category,
    required this.icon,
    required this.subtitle,
    required this.definition,
    required this.formula,
    required this.tip,
  });

  /// 기초 지식 JSON 자산 경로(`pubspec.yaml`의 `assets/data/`에 포함).
  static const String assetPath = 'assets/data/knowledge_base.json';

  final String term;
  final String category;
  final String icon;
  final String subtitle;
  final String definition;
  final String formula;
  final String tip;

  factory KnowledgeItem.fromJson(Map<String, dynamic> json) {
    String read(String key) => (json[key] ?? '').toString().trim();
    final category = read('category');
    return KnowledgeItem(
      term: read('term'),
      category: category.isEmpty ? '지표' : category,
      icon: read('icon').isEmpty ? '지식' : read('icon'),
      subtitle: read('subtitle'),
      definition: read('definition'),
      formula: read('formula'),
      tip: read('tip'),
    );
  }

  Map<String, String> toMap() => {
    'term': term,
    'category': category,
    'icon': icon,
    'subtitle': subtitle,
    'definition': definition,
    'formula': formula,
    'tip': tip,
  };

  /// 검색어가 용어·설명·계산식·팁 중 어디에도 없으면 false.
  bool matches(String query) {
    final needle = query.trim().toLowerCase();
    if (needle.isEmpty) return true;
    final haystack = '$term $subtitle $definition $formula $tip $category'
        .toLowerCase();
    return haystack.contains(needle);
  }
}

/// 자산을 읽지 못했을 때 화면이 비지 않도록 두는 최소 항목.
const List<KnowledgeItem> fallbackKnowledgeItems = [
  KnowledgeItem(
    term: 'PER',
    category: '지표',
    icon: 'PER',
    subtitle: '주가수익비율 · 이익 대비 주가',
    definition: '주가를 주당순이익(EPS)으로 나눈 값입니다. 이익 기준으로 기업 가치에 몇 배를 지불하는지 보여 줍니다.',
    formula: 'PER = 주가 ÷ 주당순이익(EPS)',
    tip: '같은 업종과 이익 성장률을 함께 비교하세요.',
  ),
  KnowledgeItem(
    term: 'PBR',
    category: '지표',
    icon: 'PBR',
    subtitle: '주가순자산비율 · 기업 자산 대비 주가',
    definition: '주가를 주당순자산가치(BPS)로 나눈 값입니다. 순자산 대비 시장의 평가를 가늠합니다.',
    formula: 'PBR = 주가 ÷ 주당순자산가치(BPS)',
    tip: '낮은 PBR만으로 저평가라고 단정할 수는 없습니다.',
  ),
  KnowledgeItem(
    term: 'ETF',
    category: 'ETF',
    icon: 'ETF',
    subtitle: '상장지수펀드 · 여러 자산에 분산 투자',
    definition: '특정 지수·산업·채권·원자재를 추종하며 거래소에서 주식처럼 매매하는 펀드입니다.',
    formula: '확인 항목 = 추종지수 · 총보수 · 거래량 · 분배정책',
    tip: '같은 테마 ETF라도 편입 종목과 보수가 다릅니다.',
  ),
  KnowledgeItem(
    term: '최대낙폭',
    category: '리스크',
    icon: 'MDD',
    subtitle: '고점에서 저점까지의 최대 하락',
    definition: '일정 기간 중 직전 최고점 대비 가장 크게 떨어진 폭입니다. 실제로 견뎌야 하는 하락의 크기입니다.',
    formula: 'MDD = (최저점 ÷ 직전 최고점 − 1) × 100',
    tip: '기대수익보다 MDD를 먼저 확인하세요.',
  ),
];

/// 기초 지식 목록을 자산에서 읽습니다. 실패하면 [fallbackKnowledgeItems].
Future<List<KnowledgeItem>> loadKnowledgeItems({AssetBundle? bundle}) async {
  try {
    final raw = await (bundle ?? rootBundle).loadString(
      KnowledgeItem.assetPath,
    );
    final decoded = jsonDecode(raw);
    if (decoded is Map && decoded['items'] is List) {
      final items = <KnowledgeItem>[];
      for (final entry in decoded['items'] as List) {
        if (entry is Map) {
          final item = KnowledgeItem.fromJson(
            Map<String, dynamic>.from(entry),
          );
          if (item.term.isNotEmpty) items.add(item);
        }
      }
      if (items.isNotEmpty) return items;
    }
  } catch (_) {
    // 자산이 아직 배포되지 않았거나 형식이 깨졌으면 기본 항목으로 계속합니다.
  }
  return fallbackKnowledgeItems;
}

/// 항목에 등장하는 카테고리를 등장 순서대로 돌려줍니다('전체' 제외).
List<String> knowledgeCategories(List<KnowledgeItem> items) {
  final seen = <String>[];
  for (final item in items) {
    if (item.category.isNotEmpty && !seen.contains(item.category)) {
      seen.add(item.category);
    }
  }
  return seen;
}

/// 카테고리(‘전체’면 통과)와 검색어로 항목을 거릅니다.
List<KnowledgeItem> filterKnowledgeItems(
  List<KnowledgeItem> items, {
  String category = '전체',
  String query = '',
}) {
  return items
      .where((item) => category == '전체' || item.category == category)
      .where((item) => item.matches(query))
      .toList();
}
