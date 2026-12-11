import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../constants/ad_config.dart';
import '../data/knowledge_items.dart';
import '../models/economic_calendar.dart';
import '../models/market_index.dart';
import '../screens/detail_screen.dart';
import '../services/ad_service.dart';
import '../services/api_service.dart';
import '../services/background_music_controller.dart';
import '../tabs/games_tab.dart';
import '../tabs/gov_stats_tab.dart';
import '../theme/app_theme.dart';
import '../widgets/economic_calendar_card.dart';
import '../widgets/point_earn_card.dart';

/// 홈(지수) 화면.
///
/// 위에서부터 시장 지수·코인 → 게임 바로가기 → 금융 캘린더 → (일일 레포트 /
/// 기초 지식 / 정부 보고서) 순으로 **한 줄기 스크롤**에 놓습니다. 카드마다 높이를
/// 스스로 정하고 겹쳐 그리지 않아, 캘린더가 다른 카드를 가리거나 걸치는 일이 없습니다.
class MarketIndexTab extends StatefulWidget {
  const MarketIndexTab({super.key, this.onOpenGames});

  /// 하단 탭의 게임 화면으로 바로 보내는 콜백(없으면 새 화면으로 엽니다).
  final VoidCallback? onOpenGames;

  @override
  State<MarketIndexTab> createState() => _MarketIndexTabState();
}

class _MarketIndexTabState extends State<MarketIndexTab>
    with SingleTickerProviderStateMixin {
  // 기초 지식은 assets/data/knowledge_base.json에서 읽습니다(29개 항목).
  // 항목을 늘릴 때 화면 코드는 건드리지 않고 JSON만 고칩니다.
  List<KnowledgeItem> _knowledgeItems = const <KnowledgeItem>[];
  bool _knowledgeLoading = true;
  String _knowledgeCategory = '전체';
  String _knowledgeQuery = '';
  final TextEditingController _knowledgeSearch = TextEditingController();

  /// 일일 레포트 목록 상태 — 회차 필터와 '더보기(20개씩)' 페이지 수.
  static const List<String> _roundFilters = ['전체', '장전', '장중', '마감', '휴장'];
  String _roundFilter = '전체';
  int _visibleReports = 20;

  late Future<List<MarketIndex>> _marketData;
  late Future<List<MarketIndex>> _cryptoData;
  late Future<List<dynamic>> _postsData;
  late Future<EconomicCalendar> _calendarData;
  late TabController _tabController;
  late final AdService _adService;

  final ScrollController _scrollController = ScrollController();
  final ScrollController _cryptoScrollController = ScrollController();
  Timer? _timer;
  Timer? _marketRefreshTimer;
  String? _selectedTicker;
  bool _tickerPaused = false;

  @override
  void initState() {
    super.initState();
    _marketData = ApiService.fetchMarketIndices();
    _cryptoData = ApiService.fetchMarketCrypto();
    _postsData = ApiService.fetchDailyReports();
    _calendarData = EconomicCalendar.load();
    _loadKnowledgeBase();
    _tabController = TabController(length: 3, vsync: this);
    _adService = AdService();
    _adService.loadInterstitialAd(AdConfig.interstitialAdUnitId);

    _timer = Timer.periodic(const Duration(seconds: 3), (timer) {
      if (_tickerPaused) return;
      _advanceTicker(_scrollController);
      _advanceTicker(_cryptoScrollController);
    });
    _marketRefreshTimer = Timer.periodic(const Duration(minutes: 1), (_) {
      if (!mounted) return;
      setState(() {
        _marketData = ApiService.fetchMarketIndices();
        _cryptoData = ApiService.fetchMarketCrypto();
      });
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    _marketRefreshTimer?.cancel();
    _adService.dispose();
    _scrollController.dispose();
    _cryptoScrollController.dispose();
    _knowledgeSearch.dispose();
    _tabController.dispose();
    super.dispose();
  }

  Future<void> _reloadPosts() async {
    setState(() {
      _postsData = ApiService.fetchDailyReports();
    });
    await _postsData;
  }

  void _openReportDetail(String postId) {
    _adService.showInterstitialAd(() async {
      if (!mounted) return;
      await Navigator.push(
        context,
        MaterialPageRoute(builder: (context) => DetailScreen(postId: postId)),
      );
      if (!mounted) return;
      // 포인트로 연 브리핑은 돌아왔을 때 '열람 완료' 배지로 바로 바뀌어야 합니다.
      _reloadPosts();
    });
    _adService.loadInterstitialAd(AdConfig.interstitialAdUnitId);
  }

  void _openGames() {
    if (widget.onOpenGames != null) {
      widget.onOpenGames!.call();
      return;
    }
    Navigator.of(
      context,
    ).push(MaterialPageRoute(builder: (_) => const GamesTab()));
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppColors.bg,
      body: SafeArea(
        bottom: false,
        child: Column(
          children: [
            _buildTopBar(),
            TabBar(
              controller: _tabController,
              dividerColor: AppColors.border,
              tabs: const [
                Tab(key: Key('home-subtab-report'), text: '일일 레포트'),
                Tab(key: Key('home-subtab-knowledge'), text: '기초 지식'),
                Tab(key: Key('home-subtab-gov'), text: '정부 보고서'),
              ],
            ),
            Expanded(
              child: TabBarView(
                controller: _tabController,
                children: [
                  _buildDailyReportTimeline(),
                  _buildBasicKnowledge(),
                  const GovStatsTab(embedded: true),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  /// 홈 상단 공통 블록(지수·코인 → 게임 바로가기 → 금융 캘린더).
  ///
  /// 각 탭의 스크롤 목록 맨 앞에 들어가므로 카드끼리 겹치거나 잘릴 일이 없습니다.
  Widget _homeHeader() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _buildTickerStrip(
          title: '주요 지수',
          future: _marketData,
          controller: _scrollController,
          emptyText: '지수 데이터를 불러오는 중입니다.',
        ),
        _buildTickerStrip(
          title: '대표 코인',
          future: _cryptoData,
          controller: _cryptoScrollController,
          emptyText: '대표 코인 데이터를 불러오는 중입니다.',
          accent: AppColors.teal,
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
          child: _buildGameShortcut(),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
          child: _buildCalendar(),
        ),
      ],
    );
  }

  Widget _buildTopBar() {
    final now = DateTime.now();
    const weekdays = ['월', '화', '수', '목', '금', '토', '일'];
    return Padding(
      padding: const EdgeInsets.fromLTRB(18, 12, 10, 8),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    const Text(
                      '인사이트나우',
                      style: TextStyle(
                        fontSize: 21,
                        fontWeight: FontWeight.w900,
                        color: AppColors.ink,
                        letterSpacing: -0.5,
                      ),
                    ),
                    const SizedBox(width: 6),
                    Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 6,
                        vertical: 2,
                      ),
                      decoration: BoxDecoration(
                        color: AppColors.primarySoft,
                        borderRadius: BorderRadius.circular(6),
                      ),
                      child: const Text(
                        'PREMIUM',
                        style: TextStyle(
                          fontSize: 8.5,
                          fontWeight: FontWeight.w900,
                          color: AppColors.primary,
                          letterSpacing: 0.4,
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 3),
                Text(
                  '${now.month}월 ${now.day}일 ${weekdays[now.weekday - 1]}요일 · 오늘의 시장과 일정',
                  style: const TextStyle(fontSize: 11.5, color: AppColors.ink3),
                ),
              ],
            ),
          ),
          Consumer<BackgroundMusicController>(
            builder: (context, music, _) => IconButton(
              tooltip: music.enabled ? '배경음 끄기' : '배경음 켜기',
              onPressed: music.ready ? music.toggle : null,
              icon: Icon(
                music.enabled
                    ? Icons.volume_up_rounded
                    : Icons.volume_off_rounded,
                color: music.enabled ? AppColors.primary : AppColors.ink3,
              ),
            ),
          ),
        ],
      ),
    );
  }

  /// 게임으로 한 번에 들어가는 바로가기 카드.
  Widget _buildGameShortcut() {
    return Material(
      color: Colors.transparent,
      borderRadius: BorderRadius.circular(AppRadius.card),
      child: InkWell(
        key: const Key('home-game-shortcut'),
        borderRadius: BorderRadius.circular(AppRadius.card),
        onTap: _openGames,
        child: Ink(
          padding: const EdgeInsets.fromLTRB(16, 14, 14, 14),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(AppRadius.card),
            gradient: const LinearGradient(
              begin: Alignment.topLeft,
              end: Alignment.bottomRight,
              colors: [Color(0xFF3B5BFF), Color(0xFF7C3AED)],
            ),
            boxShadow: [
              BoxShadow(
                color: AppColors.primary.withValues(alpha: 0.24),
                blurRadius: 18,
                offset: const Offset(0, 8),
              ),
            ],
          ),
          child: Row(
            children: [
              Container(
                width: 42,
                height: 42,
                decoration: BoxDecoration(
                  color: Colors.white.withValues(alpha: 0.18),
                  borderRadius: BorderRadius.circular(13),
                ),
                child: const Icon(
                  Icons.sports_esports_rounded,
                  color: Colors.white,
                  size: 23,
                ),
              ),
              const SizedBox(width: 12),
              const Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(
                      '게임 아케이드',
                      style: TextStyle(
                        color: Colors.white,
                        fontSize: 15,
                        fontWeight: FontWeight.w900,
                      ),
                    ),
                    SizedBox(height: 2),
                    Text(
                      '캐릭터 아레나 · 미니게임 7종 바로 입장',
                      style: TextStyle(
                        color: Color(0xCCFFFFFF),
                        fontSize: 11.5,
                      ),
                    ),
                  ],
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(
                  horizontal: 10,
                  vertical: 7,
                ),
                decoration: BoxDecoration(
                  color: Colors.white,
                  borderRadius: BorderRadius.circular(10),
                ),
                child: const Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(
                      '입장',
                      style: TextStyle(
                        color: AppColors.primary,
                        fontSize: 12,
                        fontWeight: FontWeight.w900,
                      ),
                    ),
                    SizedBox(width: 2),
                    Icon(
                      Icons.arrow_forward_rounded,
                      size: 14,
                      color: AppColors.primary,
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildCalendar() {
    return FutureBuilder<EconomicCalendar>(
      future: _calendarData,
      builder: (context, snapshot) {
        if (snapshot.connectionState == ConnectionState.waiting) {
          return const SizedBox(
            height: 120,
            child: Center(
              child: SizedBox(
                width: 22,
                height: 22,
                child: CircularProgressIndicator(strokeWidth: 2.2),
              ),
            ),
          );
        }
        final calendar = snapshot.data ?? EconomicCalendar.empty;
        return EconomicCalendarCard(calendar: calendar);
      },
    );
  }

  void _advanceTicker(ScrollController controller) {
    if (!controller.hasClients) return;
    final maxScroll = controller.position.maxScrollExtent;
    final currentScroll = controller.offset;
    if (maxScroll <= 0) return;
    // 한 카드씩 부드럽게 이동해 카드 중간에서 캡처되거나 잘려 보이는 현상을 줄입니다.
    const step = 148.0; // 카드 140 + 간격 8
    final next = currentScroll + step;
    if (next >= maxScroll - 16) {
      controller.jumpTo(16);
      return;
    }
    controller.animateTo(
      next,
      duration: const Duration(milliseconds: 650),
      curve: Curves.easeInOut,
    );
  }

  void _pauseTicker(String name) {
    if (!mounted) return;
    setState(() {
      _tickerPaused = true;
      _selectedTicker = name;
    });
  }

  void _resumeTicker() {
    if (!mounted) return;
    setState(() {
      _tickerPaused = false;
      _selectedTicker = null;
    });
  }

  Widget _buildTickerStrip({
    required String title,
    required Future<List<MarketIndex>> future,
    required ScrollController controller,
    required String emptyText,
    Color accent = AppColors.primary,
  }) {
    return SizedBox(
      height: 96,
      child: FutureBuilder<List<MarketIndex>>(
        future: future,
        builder: (context, snapshot) {
          if (snapshot.connectionState == ConnectionState.waiting) {
            return const Center(
              child: SizedBox(
                width: 20,
                height: 20,
                child: CircularProgressIndicator(strokeWidth: 2),
              ),
            );
          }
          final items = snapshot.data ?? const <MarketIndex>[];
          if (items.isEmpty) {
            return Center(
              child: Text(
                emptyText,
                style: const TextStyle(color: AppColors.ink3, fontSize: 12),
              ),
            );
          }
          return Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(20, 6, 16, 6),
                child: Text(
                  title,
                  style: TextStyle(
                    color: accent,
                    fontSize: 11.5,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
              Expanded(
                child: Listener(
                  onPointerUp: (_) => _resumeTicker(),
                  onPointerCancel: (_) => _resumeTicker(),
                  child: ListView.builder(
                    controller: controller,
                    scrollDirection: Axis.horizontal,
                    physics: const BouncingScrollPhysics(),
                    padding: const EdgeInsets.symmetric(horizontal: 16),
                    itemCount: items.length * 4,
                    itemBuilder: (context, index) => _buildMarketCard(
                      items[index % items.length],
                      compact: true,
                      accent: accent,
                    ),
                  ),
                ),
              ),
            ],
          );
        },
      ),
    );
  }

  /// 일일 레포트 탭.
  ///
  /// 목록을 불러오지 못하거나 비어 있어도 **홈 상단(지수·게임·캘린더)은 그대로**
  /// 보이도록, 헤더를 목록의 첫 칸에 두고 상태 안내는 그 아래에 붙입니다.
  /// 일일 레포트 탭.
  ///
  /// 목록을 불러오지 못하거나 비어 있어도 **홈 상단(지수·게임·캘린더)** 과 포인트
  /// 적립 카드는 그대로 보이도록, 헤더를 목록의 첫 칸에 두고 상태 안내는 그 아래에
  /// 붙입니다. 목록은 날짜별로 묶고(오늘·어제 표시), 회차 필터와 '더보기(20개씩)'로
  /// 나눠 읽습니다.
  Widget _buildDailyReportTimeline() {
    return FutureBuilder<List<dynamic>>(
      future: _postsData,
      builder: (context, snapshot) {
        final loading = snapshot.connectionState == ConnectionState.waiting;
        final reports = List<dynamic>.from(snapshot.data ?? []);
        // 서버가 created_at 우선 최신순으로 정렬하며, 구버전 서버 응답에도 안전하도록
        // 날짜 필드가 있을 때만 클라이언트에서 한 번 더 정렬합니다.
        if (reports.any((item) => _hasPostDate(item))) {
          reports.sort((a, b) => _postDate(b).compareTo(_postDate(a)));
        }
        final filtered = _filterReportsByRound(reports);
        final visible = filtered.take(_visibleReports).toList();
        final hasError = snapshot.hasError;
        final showStatus = !loading && (hasError || filtered.isEmpty);

        final children = <Widget>[
          _homeHeader(),
          const Padding(
            padding: EdgeInsets.fromLTRB(16, 12, 16, 0),
            child: PointEarnCard(),
          ),
          const Padding(
            padding: EdgeInsets.fromLTRB(20, 12, 20, 6),
            child: Text(
              '일일 브리핑',
              style: TextStyle(
                fontSize: 13,
                fontWeight: FontWeight.w800,
                color: AppColors.ink2,
              ),
            ),
          ),
          if (!loading && !hasError) _buildRoundFilter(),
        ];

        if (showStatus) {
          children.add(
            _buildRetryState(
              hasError
                  ? '레포트를 불러오지 못했습니다. 다시 시도해 주세요.'
                  : reports.isEmpty
                  ? '발행된 일일 레포트가 없습니다.'
                  : '선택한 회차(${_roundFilter})의 레포트가 없습니다. 다른 회차를 눌러 보세요.',
              showRefresh: !loading,
            ),
          );
        } else {
          String? lastDay;
          for (final item in visible) {
            final date = _postDate(item);
            final dayKey = '${date.year}-${date.month}-${date.day}';
            if (dayKey != lastDay) {
              lastDay = dayKey;
              children.add(_buildDayHeader(date));
            }
            children.add(
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 10),
                child: _buildTimelineReport(item),
              ),
            );
          }
          if (filtered.length > visible.length) {
            children.add(
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 2, 16, 14),
                child: OutlinedButton.icon(
                  key: const Key('report-load-more-button'),
                  onPressed: () => setState(() => _visibleReports += 20),
                  icon: const Icon(Icons.expand_more_rounded, size: 18),
                  label: Text('더보기 · ${filtered.length - visible.length}개 남음'),
                ),
              ),
            );
          }
        }

        return RefreshIndicator(
          onRefresh: _reloadPosts,
          child: ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.only(bottom: 28),
            children: children,
          ),
        );
      },
    );
  }

  /// 날짜 그룹 헤더 — '2026년 12월 11일 (금)' + 오늘/어제 표시.
  Widget _buildDayHeader(DateTime date) {
    const weekdays = ['월', '화', '수', '목', '금', '토', '일'];
    final weekday = weekdays[(date.weekday - 1) % 7];
    final now = DateTime.now();
    final isToday = DateUtils.isSameDay(date, now);
    final isYesterday = DateUtils.isSameDay(
      date,
      now.subtract(const Duration(days: 1)),
    );
    return Padding(
      padding: const EdgeInsets.fromLTRB(18, 6, 18, 8),
      child: Row(
        children: [
          Text(
            '${date.year}년 ${date.month}월 ${date.day}일 ($weekday)',
            style: const TextStyle(
              color: AppColors.ink2,
              fontSize: 12,
              fontWeight: FontWeight.w900,
            ),
          ),
          const SizedBox(width: 7),
          if (isToday)
            const AppPill(label: '오늘', color: AppColors.primary)
          else if (isYesterday)
            const AppPill(label: '어제', color: AppColors.ink3),
        ],
      ),
    );
  }

  /// 회차 필터 — 전체 / 장전 / 장중 / 마감 / 휴장.
  Widget _buildRoundFilter() {
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
      child: Row(
        children: [
          for (final label in _roundFilters)
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: ChoiceChip(
                key: Key('report-filter-$label'),
                label: Text(label),
                selected: _roundFilter == label,
                onSelected: (_) => setState(() {
                  _roundFilter = label;
                  _visibleReports = 20;
                }),
              ),
            ),
        ],
      ),
    );
  }

  /// 제목 접두사로 회차를 읽습니다(서버는 category='레포트' 하나로만 저장합니다).
  static String _roundOf(String title) {
    if (title.contains('[장시작 전]')) return '장전';
    if (title.contains('[장중]')) return '장중';
    if (title.contains('[장마감]')) return '마감';
    if (title.contains('[휴장일')) return '휴장';
    return '기타';
  }

  Color _roundColor(String round) {
    switch (round) {
      case '장전':
        return AppColors.sky;
      case '장중':
        return AppColors.primary;
      case '마감':
        return AppColors.violet;
      case '휴장':
        return AppColors.amber;
      default:
        return AppColors.ink3;
    }
  }

  List<dynamic> _filterReportsByRound(List<dynamic> reports) {
    if (_roundFilter == '전체') return reports;
    return reports
        .where(
          (item) => _roundOf((item['title'] ?? '').toString()) == _roundFilter,
        )
        .toList();
  }

  /// 예상 읽기 시간. 본문이 오면 길이로 계산하고(한국어 분당 약 500자),
  /// 피드 응답처럼 본문이 없으면 회차 본문(2,000~3,000자) 기준 4~5분으로 안내합니다.
  int _estimateReadMinutes(dynamic item) {
    final content = (item['content'] ?? '').toString();
    if (content.isNotEmpty) {
      final minutes = (content.length / 500).round();
      return minutes < 1 ? 1 : minutes;
    }
    final preview = (item['preview'] ?? item['summary'] ?? '').toString();
    return preview.length > 180 ? 5 : 4;
  }

  String _clockLabel(dynamic item) {
    final date = _postDate(item);
    if (date.year < 2000) return '';
    final hour = date.hour.toString().padLeft(2, '0');
    final minute = date.minute.toString().padLeft(2, '0');
    return '$hour:$minute';
  }

  Widget _buildTimelineReport(dynamic item) {
    final date = _postDate(item);
    final postId = item['id']?.toString();
    final title = (item['title'] ?? '제목 없음').toString();
    final preview = (item['preview'] ?? item['summary'] ?? '').toString();
    final isLocked = item['is_locked'] == true;
    final isUnlocked = item['is_unlocked'] == true;
    final pointCost = (item['point_cost'] as num?)?.toInt() ?? 0;
    final round = _roundOf(title);
    final clock = _clockLabel(item);
    final readMinutes = _estimateReadMinutes(item);
    const metaStyle = TextStyle(color: AppColors.ink3, fontSize: 10);

    return AppCard(
      padding: const EdgeInsets.fromLTRB(14, 14, 14, 14),
      onTap: postId == null || postId.isEmpty
          ? null
          : () => _openReportDetail(postId),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            width: 46,
            padding: const EdgeInsets.symmetric(vertical: 8),
            decoration: BoxDecoration(
              color: AppColors.primarySoft,
              borderRadius: BorderRadius.circular(12),
            ),
            child: Column(
              children: [
                Text(
                  '${date.month.toString().padLeft(2, '0')}.${date.day.toString().padLeft(2, '0')}',
                  style: const TextStyle(
                    color: AppColors.primary,
                    fontSize: 12,
                    fontWeight: FontWeight.w900,
                  ),
                ),
                const SizedBox(height: 1),
                Text(
                  '${date.year}',
                  style: const TextStyle(color: AppColors.ink3, fontSize: 9.5),
                ),
              ],
            ),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                Row(
                  children: [
                    AppPill(label: round, color: _roundColor(round)),
                    const SizedBox(width: 6),
                    const Expanded(
                      child: Text(
                        '데일리 마켓 노트',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          color: AppColors.ink3,
                          fontSize: 10,
                          fontWeight: FontWeight.w800,
                          letterSpacing: 0.2,
                        ),
                      ),
                    ),
                    if (isLocked)
                      AppPill(
                        label: pointCost > 0 ? '${pointCost}P' : '포인트',
                        color: AppColors.amber,
                        icon: Icons.lock_rounded,
                      ),
                    if (isUnlocked)
                      const AppPill(label: '열람 완료', color: AppColors.teal),
                  ],
                ),
                const SizedBox(height: 6),
                Text(
                  title,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontWeight: FontWeight.w800,
                    fontSize: 15,
                    height: 1.4,
                    color: AppColors.ink,
                  ),
                ),
                if (preview.isNotEmpty) ...[
                  const SizedBox(height: 5),
                  Text(
                    preview,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontSize: 12,
                      height: 1.5,
                      color: AppColors.ink2,
                    ),
                  ),
                ],
                const SizedBox(height: 7),
                Row(
                  children: [
                    const Icon(
                      Icons.schedule_rounded,
                      size: 11,
                      color: AppColors.ink3,
                    ),
                    const SizedBox(width: 3),
                    Text(
                      clock.isEmpty ? '발행 시각 미상' : '$clock 발행',
                      style: metaStyle,
                    ),
                    const SizedBox(width: 8),
                    const Icon(
                      Icons.menu_book_rounded,
                      size: 11,
                      color: AppColors.ink3,
                    ),
                    const SizedBox(width: 3),
                    Text('약 $readMinutes분', style: metaStyle),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(width: 4),
          Padding(
            padding: const EdgeInsets.only(top: 22),
            child: Icon(
              isLocked
                  ? Icons.lock_outline_rounded
                  : Icons.arrow_forward_ios_rounded,
              color: isLocked ? AppColors.amber : AppColors.inkDisabled,
              size: isLocked ? 15 : 13,
            ),
          ),
        ],
      ),
    );
  }

  Future<void> _loadKnowledgeBase() async {
    final items = await loadKnowledgeItems();
    if (!mounted) return;
    setState(() {
      _knowledgeItems = items;
      _knowledgeLoading = false;
    });
  }

  Widget _buildBasicKnowledge() {
    final items = filterKnowledgeItems(
      _knowledgeItems,
      category: _knowledgeCategory,
      query: _knowledgeQuery,
    );
    final categories = ['전체', ...knowledgeCategories(_knowledgeItems)];

    final children = <Widget>[
      _homeHeader(),
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
        child: AppCard(
          color: AppColors.tealSoft,
          borderColor: AppColors.teal.withValues(alpha: 0.18),
          shadow: false,
          child: const Row(
            children: [
              Icon(Icons.school_rounded, color: AppColors.teal, size: 20),
              SizedBox(width: 10),
              Expanded(
                child: Text(
                  '투자를 시작하기 전, 용어의 뜻과 해석 방법을 짧고 명확하게 익혀보세요.',
                  style: TextStyle(
                    color: AppColors.ink2,
                    fontSize: 12,
                    height: 1.5,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
      const SizedBox(height: 12),
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16),
        child: TextField(
          key: const Key('knowledge-search-field'),
          controller: _knowledgeSearch,
          onChanged: (value) => setState(() => _knowledgeQuery = value),
          textInputAction: TextInputAction.search,
          decoration: InputDecoration(
            hintText: '용어·계산식으로 찾기 (예: PER, 분배금)',
            prefixIcon: const Icon(Icons.search_rounded, size: 20),
            suffixIcon: _knowledgeQuery.isEmpty
                ? null
                : IconButton(
                    key: const Key('knowledge-search-clear-button'),
                    onPressed: () {
                      _knowledgeSearch.clear();
                      setState(() => _knowledgeQuery = '');
                    },
                    icon: const Icon(Icons.close_rounded, size: 18),
                  ),
          ),
        ),
      ),
      const SizedBox(height: 10),
      SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.symmetric(horizontal: 16),
        child: Row(
          children: [
            for (final category in categories)
              Padding(
                padding: const EdgeInsets.only(right: 8),
                child: ChoiceChip(
                  key: Key('knowledge-category-$category'),
                  label: Text(category),
                  selected: _knowledgeCategory == category,
                  onSelected: (_) =>
                      setState(() => _knowledgeCategory = category),
                ),
              ),
          ],
        ),
      ),
      const SizedBox(height: 10),
    ];

    if (_knowledgeLoading) {
      children.add(
        const Padding(
          padding: EdgeInsets.symmetric(vertical: 32),
          child: Center(
            child: SizedBox(
              width: 22,
              height: 22,
              child: CircularProgressIndicator(strokeWidth: 2.2),
            ),
          ),
        ),
      );
    } else if (items.isEmpty) {
      children.add(
        const Padding(
          padding: EdgeInsets.fromLTRB(28, 26, 28, 26),
          child: Text(
            '검색 결과가 없습니다. 다른 용어로 찾아보세요.',
            textAlign: TextAlign.center,
            style: TextStyle(color: AppColors.ink2, height: 1.5),
          ),
        ),
      );
    } else {
      for (final item in items) {
        children.add(
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 10),
            child: _buildKnowledgeCard(item),
          ),
        );
      }
      children.add(
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 2, 20, 6),
          child: Text(
            '총 ${items.length}개 항목 · 카테고리 ${categories.length - 1}개',
            style: const TextStyle(color: AppColors.ink3, fontSize: 10.5),
          ),
        ),
      );
    }

    return ListView(
      padding: const EdgeInsets.only(bottom: 28),
      children: children,
    );
  }

  Widget _buildKnowledgeCard(KnowledgeItem item) {
    return AppCard(
      padding: const EdgeInsets.all(14),
      shadow: false,
      onTap: () => _showKnowledgeDetail(item),
      child: Row(
        children: [
          Container(
            width: 46,
            height: 46,
            alignment: Alignment.center,
            decoration: BoxDecoration(
              color: AppColors.tealSoft,
              borderRadius: BorderRadius.circular(12),
            ),
            child: Text(
              item.icon,
              style: const TextStyle(
                color: AppColors.teal,
                fontSize: 12,
                fontWeight: FontWeight.w900,
              ),
            ),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Flexible(
                      child: Text(
                        item.term,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          color: AppColors.ink,
                          fontSize: 15.5,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                    ),
                    const SizedBox(width: 6),
                    AppPill(label: item.category, color: AppColors.teal),
                  ],
                ),
                const SizedBox(height: 3),
                Text(
                  item.subtitle,
                  style: const TextStyle(color: AppColors.ink3, fontSize: 11.5),
                ),
              ],
            ),
          ),
          const Icon(Icons.chevron_right_rounded, color: AppColors.inkDisabled),
        ],
      ),
    );
  }

  void _showKnowledgeDetail(KnowledgeItem item) {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (context) => DraggableScrollableSheet(
        initialChildSize: 0.72,
        minChildSize: 0.45,
        maxChildSize: 0.92,
        expand: false,
        builder: (context, scrollController) => Container(
          decoration: const BoxDecoration(
            color: AppColors.surface,
            borderRadius: BorderRadius.vertical(top: Radius.circular(28)),
          ),
          child: ListView(
            controller: scrollController,
            padding: const EdgeInsets.fromLTRB(24, 14, 24, 32),
            children: [
              Center(
                child: Container(
                  width: 42,
                  height: 4,
                  decoration: BoxDecoration(
                    color: AppColors.borderStrong,
                    borderRadius: BorderRadius.circular(4),
                  ),
                ),
              ),
              const SizedBox(height: 24),
              Row(
                children: [
                  Text(
                    item.term,
                    style: const TextStyle(
                      color: AppColors.teal,
                      fontSize: 26,
                      fontWeight: FontWeight.w900,
                    ),
                  ),
                  const SizedBox(width: 8),
                  AppPill(label: item.category, color: AppColors.teal),
                ],
              ),
              const SizedBox(height: 5),
              Text(
                item.subtitle,
                style: const TextStyle(color: AppColors.ink2, fontSize: 13.5),
              ),
              const SizedBox(height: 22),
              _knowledgeSection('무엇인가요?', item.definition),
              const SizedBox(height: 14),
              _knowledgeSection('계산식·확인 항목', item.formula, highlight: true),
              const SizedBox(height: 14),
              _knowledgeSection('실전 해석 팁', item.tip),
            ],
          ),
        ),
      ),
    );
  }

  Widget _knowledgeSection(
    String title,
    String content, {
    bool highlight = false,
  }) {
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: highlight ? AppColors.tealSoft : AppColors.surfaceAlt,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(
          color: highlight
              ? AppColors.teal.withValues(alpha: 0.22)
              : AppColors.border,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            title,
            style: TextStyle(
              color: highlight ? AppColors.teal : AppColors.ink3,
              fontWeight: FontWeight.w800,
              fontSize: 12.5,
            ),
          ),
          const SizedBox(height: 8),
          Text(
            content,
            style: const TextStyle(
              color: AppColors.ink,
              height: 1.6,
              fontSize: 14.5,
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildRetryState(String message, {bool showRefresh = true}) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(28, 30, 28, 30),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Icon(
            Icons.article_outlined,
            color: AppColors.inkDisabled,
            size: 38,
          ),
          const SizedBox(height: 10),
          Text(
            message,
            textAlign: TextAlign.center,
            style: const TextStyle(color: AppColors.ink2, height: 1.5),
          ),
          if (showRefresh) ...[
            const SizedBox(height: 12),
            OutlinedButton.icon(
              onPressed: _reloadPosts,
              icon: const Icon(Icons.refresh_rounded, size: 18),
              label: const Text('새로고침'),
            ),
          ],
        ],
      ),
    );
  }

  bool _hasPostDate(dynamic item) {
    final raw =
        item['created_at'] ?? item['published_at'] ?? item['updated_at'];
    return DateTime.tryParse(raw?.toString() ?? '') != null;
  }

  DateTime _postDate(dynamic item) {
    final raw =
        item['created_at'] ?? item['published_at'] ?? item['updated_at'];
    return DateTime.tryParse(raw?.toString() ?? '')?.toLocal() ??
        DateTime(1970);
  }

  Widget _buildMarketCard(
    MarketIndex item, {
    bool compact = false,
    Color accent = AppColors.primary,
  }) {
    final selected = _selectedTicker == item.name;
    final changeColor = item.isUp ? AppColors.rose : AppColors.down;
    return GestureDetector(
      onTapDown: (_) => _pauseTicker(item.name),
      onTapUp: (_) => _resumeTicker(),
      onTapCancel: _resumeTicker,
      child: AnimatedScale(
        duration: const Duration(milliseconds: 140),
        scale: selected ? 1.04 : 1,
        child: Container(
          width: compact ? 140 : 150,
          margin: EdgeInsets.only(right: compact ? 8 : 15),
          padding: EdgeInsets.symmetric(
            horizontal: compact ? 11 : 12,
            vertical: compact ? 8 : 12,
          ),
          decoration: BoxDecoration(
            color: AppColors.surface,
            borderRadius: BorderRadius.circular(compact ? 13 : 20),
            border: Border.all(
              color: selected
                  ? accent.withValues(alpha: 0.7)
                  : AppColors.border,
              width: selected ? 1.4 : 1,
            ),
            boxShadow: const [
              BoxShadow(
                color: AppColors.shadow,
                blurRadius: 12,
                offset: Offset(0, 4),
              ),
            ],
          ),
          child: compact
              ? Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Text(item.nation, style: const TextStyle(fontSize: 10)),
                        const SizedBox(width: 4),
                        Expanded(
                          child: Text(
                            item.name,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                              fontWeight: FontWeight.w800,
                              color: AppColors.ink,
                              fontSize: 10.5,
                            ),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 4),
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            item.value,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              color: changeColor,
                              fontWeight: FontWeight.w900,
                              fontSize: 12.5,
                            ),
                          ),
                        ),
                        Text(
                          item.change,
                          style: TextStyle(
                            color: changeColor,
                            fontSize: 9.5,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ],
                    ),
                  ],
                )
              : Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    Text(
                      item.nation,
                      style: const TextStyle(
                        fontSize: 10,
                        color: AppColors.ink3,
                      ),
                    ),
                    Text(
                      item.name,
                      style: const TextStyle(
                        fontWeight: FontWeight.bold,
                        color: AppColors.ink,
                      ),
                    ),
                    const SizedBox(height: 5),
                    Text(
                      item.value,
                      style: TextStyle(
                        color: changeColor,
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                    Text(
                      item.change,
                      style: TextStyle(color: changeColor, fontSize: 11),
                    ),
                  ],
                ),
        ),
      ),
    );
  }
}
