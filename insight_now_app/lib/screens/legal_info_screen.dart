// 스토어 심사용 법적 고지 화면.
//
// - 이용약관 / 개인정보처리방침 / 금융투자 면책 / 아케이드·재화 정책 / 확률·환수율 공시
// - 서버(`/api/chat/community/legal/*`)에서 최신 문구를 받아 오고, 실패하면 내장 고지를 보여 줍니다.
// - 설정 탭과 커뮤니티 탭에서 같은 화면으로 들어옵니다.

import 'package:flutter/material.dart';
import 'package:flutter_markdown/flutter_markdown.dart';

import '../models/legal_notice.dart';
import '../services/legal_service.dart';
import '../theme/app_theme.dart';

const Color _bg = AppColors.bg;
const Color _surface = AppColors.surface;
const Color _mint = AppColors.teal;
const Color _gold = AppColors.amber;
const Color _sky = AppColors.sky;

class LegalInfoScreen extends StatefulWidget {
  const LegalInfoScreen({
    super.key,
    this.initialIndex = 0,
    this.notices,
    this.disclosure,
  });

  final int initialIndex;
  final LegalNotices? notices;
  final ProbabilityDisclosure? disclosure;

  @override
  State<LegalInfoScreen> createState() => _LegalInfoScreenState();
}

class _LegalInfoScreenState extends State<LegalInfoScreen>
    with SingleTickerProviderStateMixin {
  late final TabController _tabs;
  late LegalNotices _notices;
  late ProbabilityDisclosure _disclosure;
  bool _loading = false;

  static const List<String> _tabLabels = [
    '약관·개인정보',
    '금융투자 면책',
    '재화 정책',
    '확률 공시',
  ];

  @override
  void initState() {
    super.initState();
    _notices = widget.notices ?? LegalNotices.fallback();
    _disclosure = widget.disclosure ?? ProbabilityDisclosure.fallback();
    _tabs = TabController(
      length: _tabLabels.length,
      initialIndex: widget.initialIndex.clamp(0, _tabLabels.length - 1),
      vsync: this,
    );
    if (widget.notices == null || widget.disclosure == null) {
      _load();
    }
  }

  @override
  void dispose() {
    _tabs.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    final notices = widget.notices ?? await LegalService.loadNotices();
    final disclosure =
        widget.disclosure ?? await LegalService.loadProbability();
    if (!mounted) return;
    setState(() {
      _notices = notices;
      _disclosure = disclosure;
      _loading = false;
    });
  }

  bool get _online => _notices.fromServer || _disclosure.fromServer;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _bg,
      appBar: AppBar(
        backgroundColor: _bg,
        foregroundColor: AppColors.ink,
        elevation: 0,
        title: const Text(
          '법적 고지 · 확률 공시',
          style: TextStyle(fontWeight: FontWeight.w900),
        ),
        bottom: TabBar(
          controller: _tabs,
          isScrollable: true,
          indicatorColor: _mint,
          labelColor: _mint,
          unselectedLabelColor: AppColors.ink3,
          labelStyle: const TextStyle(
            fontSize: 12,
            fontWeight: FontWeight.w800,
          ),
          tabs: _tabLabels.map((label) => Tab(text: label)).toList(),
        ),
      ),
      body: Column(
        children: [
          if (_loading)
            const LinearProgressIndicator(color: _mint, minHeight: 2),
          Expanded(
            child: TabBarView(
              controller: _tabs,
              children: [
                _buildTermsTab(),
                _buildDisclaimerTab(),
                _buildCurrencyTab(),
                _buildProbabilityTab(),
              ],
            ),
          ),
        ],
      ),
    );
  }

  // ---------------------------------------------------------------------
  // 공통 카드
  // ---------------------------------------------------------------------

  Widget _card({required Widget child, Color border = AppColors.border}) {
    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: _surface,
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: border),
      ),
      child: child,
    );
  }

  Widget _sectionTitle(String title) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 8, left: 2),
      child: Text(
        title,
        style: const TextStyle(
          color: AppColors.ink2,
          fontSize: 12,
          fontWeight: FontWeight.w800,
        ),
      ),
    );
  }

  Widget _versionCard() {
    return _card(
      border: _mint.withValues(alpha: 0.28),
      child: Row(
        children: [
          Icon(
            _online ? Icons.verified_user_rounded : Icons.storage_rounded,
            color: _mint,
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  _notices.versionLabel.isEmpty
                      ? '약관 ${_notices.version} 시행'
                      : _notices.versionLabel,
                  style: const TextStyle(
                    color: AppColors.ink,
                    fontWeight: FontWeight.w800,
                    fontSize: 13,
                  ),
                ),
                const SizedBox(height: 3),
                Text(
                  _online
                      ? '서버에서 최신 고지를 불러왔습니다.'
                      : '오프라인 기본 고지입니다. 연결되면 최신 문구로 갱신됩니다.',
                  style: const TextStyle(color: AppColors.ink3, fontSize: 11),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _documentTile(LegalNotice doc) {
    return InkWell(
      onTap: () => Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => LegalDocumentScreen(document: doc),
        ),
      ),
      borderRadius: BorderRadius.circular(16),
      child: Ink(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: _surface,
          borderRadius: BorderRadius.circular(16),
          border: Border.all(color: AppColors.border),
        ),
        child: Row(
          children: [
            Container(
              width: 38,
              height: 38,
              decoration: BoxDecoration(
                color: _sky.withValues(alpha: 0.12),
                borderRadius: BorderRadius.circular(12),
              ),
              child: const Icon(
                Icons.description_rounded,
                color: _sky,
                size: 20,
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    doc.title,
                    style: const TextStyle(
                      color: AppColors.ink,
                      fontWeight: FontWeight.w800,
                      fontSize: 13,
                    ),
                  ),
                  const SizedBox(height: 3),
                  Text(
                    doc.summary,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      color: AppColors.ink3,
                      fontSize: 11,
                      height: 1.35,
                    ),
                  ),
                ],
              ),
            ),
            const Icon(Icons.chevron_right_rounded, color: AppColors.ink3),
          ],
        ),
      ),
    );
  }

  // ---------------------------------------------------------------------
  // 1. 약관 · 개인정보
  // ---------------------------------------------------------------------

  Widget _buildTermsTab() {
    final docs = _notices.documents
        .where((doc) => doc.id == 'terms' || doc.id == 'privacy')
        .toList();
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
      children: [
        _versionCard(),
        const SizedBox(height: 8),
        _sectionTitle('문서'),
        ...docs.map(
          (doc) => Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: _documentTile(doc),
          ),
        ),
        const SizedBox(height: 6),
        _card(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: const [
              Text(
                '알림',
                style: TextStyle(
                  color: _gold,
                  fontWeight: FontWeight.w900,
                  fontSize: 13,
                ),
              ),
              SizedBox(height: 6),
              Text(
                '만 14세 미만은 가입할 수 없습니다. 유료 콘텐츠 결제 전에는 결제 화면에서 '
                '환불 조건을 확인하실 수 있습니다.',
                style: TextStyle(
                  color: AppColors.ink2,
                  fontSize: 12,
                  height: 1.5,
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  // ---------------------------------------------------------------------
  // 2. 금융투자 면책
  // ---------------------------------------------------------------------

  Widget _buildDisclaimerTab() {
    final doc = _notices.byId('investment_disclaimer');
    final body = doc?.body ?? _notices.investmentDisclaimer;
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
      children: [
        _card(
          border: _gold.withValues(alpha: 0.35),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Row(
                children: [
                  Icon(Icons.gavel_rounded, color: _gold, size: 20),
                  SizedBox(width: 8),
                  Text(
                    '금융투자 면책 고지',
                    style: TextStyle(
                      color: AppColors.ink,
                      fontWeight: FontWeight.w900,
                      fontSize: 15,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              Text(
                _notices.investmentDisclaimer.isEmpty
                    ? '본 앱의 AI 리포트·뉴스·통계는 투자 권유가 아니며 투자 책임은 본인에게 있습니다.'
                    : _notices.investmentDisclaimer,
                style: const TextStyle(
                  color: _gold,
                  fontSize: 13,
                  height: 1.55,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ],
          ),
        ),
        _card(
          child: MarkdownBody(
            data: body,
            styleSheet: MarkdownStyleSheet(
              p: const TextStyle(
                color: AppColors.ink2,
                height: 1.65,
                fontSize: 12,
              ),
              h1: const TextStyle(
                color: _sky,
                fontSize: 16,
                fontWeight: FontWeight.w800,
              ),
              h2: const TextStyle(
                color: _mint,
                fontSize: 14,
                fontWeight: FontWeight.w700,
              ),
              listBullet: const TextStyle(color: _mint),
              strong: const TextStyle(
                color: AppColors.ink,
                fontWeight: FontWeight.w800,
              ),
            ),
          ),
        ),
      ],
    );
  }

  // ---------------------------------------------------------------------
  // 3. 재화 정책
  // ---------------------------------------------------------------------

  Widget _currencyCard(String key, Color color, IconData icon) {
    final label = _notices.textOf(key, 'label', fallback: key);
    final earn = _notices.listOf(key, 'earn');
    final use = _notices.listOf(key, 'use');
    final notice = _notices.textOf(key, 'notice');
    final cashValue = _notices.flagOf(key, 'cash_value');
    return _card(
      border: color.withValues(alpha: 0.28),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(icon, color: color, size: 20),
              const SizedBox(width: 8),
              Text(
                label,
                style: const TextStyle(
                  color: AppColors.ink,
                  fontWeight: FontWeight.w900,
                  fontSize: 14,
                ),
              ),
              const Spacer(),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                decoration: BoxDecoration(
                  color: (cashValue ? _gold : _mint).withValues(alpha: 0.14),
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Text(
                  cashValue ? '현금성 있음' : '환전 불가',
                  style: TextStyle(
                    color: cashValue ? _gold : _mint,
                    fontSize: 10,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
            ],
          ),
          if (earn.isNotEmpty) ...[
            const SizedBox(height: 10),
            _bulletLine('얻는 방법', earn),
          ],
          if (use.isNotEmpty) ...[
            const SizedBox(height: 6),
            _bulletLine('쓰는 곳', use),
          ],
          if (notice.isNotEmpty) ...[
            const SizedBox(height: 10),
            Text(
              notice,
              style: const TextStyle(
                color: AppColors.ink2,
                fontSize: 11,
                height: 1.5,
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _bulletLine(String title, List<String> items) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          title,
          style: const TextStyle(
            color: AppColors.ink2,
            fontSize: 10,
            fontWeight: FontWeight.w800,
          ),
        ),
        const SizedBox(height: 3),
        Text(
          items.join(' · '),
          style: const TextStyle(
            color: AppColors.ink2,
            fontSize: 11,
            height: 1.45,
          ),
        ),
      ],
    );
  }

  Widget _buildCurrencyTab() {
    final policyDoc = _notices.byId('arcade_policy');
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
      children: [
        _currencyCard('reward_points', _mint, Icons.savings_rounded),
        _currencyCard('game_chips', _gold, Icons.casino_rounded),
        _card(
          border: AppColors.border,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: const [
              Text(
                '두 재화는 서로 바꿀 수 없습니다',
                style: TextStyle(
                  color: AppColors.ink,
                  fontWeight: FontWeight.w900,
                  fontSize: 13,
                ),
              ),
              SizedBox(height: 6),
              Text(
                '게임 칩은 리워드 포인트·기프티콘·현금으로 바꿀 수 없고, 리워드 포인트로 게임 칩을 '
                '살 수 없습니다. 아케이드 재화는 유료로 판매하지 않습니다.',
                style: TextStyle(
                  color: AppColors.ink2,
                  fontSize: 11,
                  height: 1.5,
                ),
              ),
            ],
          ),
        ),
        if (policyDoc != null) _documentTile(policyDoc),
      ],
    );
  }

  // ---------------------------------------------------------------------
  // 4. 확률 · 환수율 공시
  // ---------------------------------------------------------------------

  Widget _buildProbabilityTab() {
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
      children: [
        _card(
          border: _sky.withValues(alpha: 0.28),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Row(
                children: [
                  Icon(Icons.casino_rounded, color: _sky, size: 20),
                  SizedBox(width: 8),
                  Text(
                    '확률형 게임 배당·환수율 공시',
                    style: TextStyle(
                      color: AppColors.ink,
                      fontWeight: FontWeight.w900,
                      fontSize: 14,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              Text(
                _disclosure.playNotice.isEmpty
                    ? '아케이드 게임은 오락 목적의 시뮬레이션이며 게임 칩에는 금전적 가치가 없습니다.'
                    : _disclosure.playNotice,
                style: const TextStyle(
                  color: AppColors.ink2,
                  fontSize: 11,
                  height: 1.5,
                ),
              ),
              if (_disclosure.rtpNote.isNotEmpty) ...[
                const SizedBox(height: 6),
                Text(
                  _disclosure.rtpNote,
                  style: const TextStyle(
                    color: AppColors.ink3,
                    fontSize: 10,
                    height: 1.45,
                  ),
                ),
              ],
            ],
          ),
        ),
        _sectionTitle('게임 7종'),
        ..._disclosure.games.map(_gameCard),
        const Center(
          child: Text(
            '배당표와 확률은 실제 정산 로직과 같은 값입니다.',
            style: TextStyle(color: AppColors.ink3, fontSize: 10),
          ),
        ),
      ],
    );
  }

  Widget _gameCard(ProbabilityGame game) {
    final probabilities = game.probabilities.entries
        .map((entry) => '${entry.key} ${entry.value}%')
        .toList();
    final paytable = game.rules['paytable'];
    final paytableText = paytable is Map && paytable.isNotEmpty
        ? '배당 ${paytable.entries.map((entry) => '${entry.key} ${entry.value}배').join(' · ')}'
        : '';
    return _card(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  game.name.isEmpty ? game.id : game.name,
                  style: const TextStyle(
                    color: AppColors.ink,
                    fontWeight: FontWeight.w900,
                    fontSize: 13,
                  ),
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 4),
                decoration: BoxDecoration(
                  color: _mint.withValues(alpha: 0.14),
                  borderRadius: BorderRadius.circular(9),
                ),
                child: Text(
                  game.rtpLabel.isEmpty
                      ? '환수율 ${(game.rtpPercent ?? 0).toStringAsFixed(1)}%'
                      : game.rtpLabel,
                  style: const TextStyle(
                    color: _mint,
                    fontSize: 10,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
            ],
          ),
          if (game.notice.isNotEmpty) ...[
            const SizedBox(height: 7),
            Text(
              game.notice,
              style: const TextStyle(
                color: AppColors.ink2,
                fontSize: 11,
                height: 1.45,
              ),
            ),
          ],
          if (probabilities.isNotEmpty) ...[
            const SizedBox(height: 7),
            Text(
              probabilities.join(' · '),
              style: const TextStyle(
                color: AppColors.ink3,
                fontSize: 10,
                height: 1.4,
              ),
            ),
          ],
          if (paytableText.isNotEmpty) ...[
            const SizedBox(height: 4),
            Text(
              paytableText,
              style: const TextStyle(
                color: AppColors.ink2,
                fontSize: 10,
                height: 1.4,
              ),
            ),
          ],
          if (game.maxWager != null) ...[
            const SizedBox(height: 4),
            Text(
              game.allIn || game.maxByBalance
                  ? '1회 베팅: 최소 ${game.minWager ?? 1}칩 ~ 보유 칩 전액(올인)'
                  : '1회 최대 베팅 ${game.maxWager} 칩'
                        '${game.minWager != null ? ' · 최소 ${game.minWager} 칩' : ''}',
              style: const TextStyle(color: AppColors.ink3, fontSize: 10),
            ),
          ],
        ],
      ),
    );
  }
}

class LegalDocumentScreen extends StatefulWidget {
  const LegalDocumentScreen({super.key, this.document, this.docId});

  final LegalNotice? document;
  final String? docId;

  @override
  State<LegalDocumentScreen> createState() => _LegalDocumentScreenState();
}

class _LegalDocumentScreenState extends State<LegalDocumentScreen> {
  LegalNotice? _document;
  bool _loading = false;

  @override
  void initState() {
    super.initState();
    _document = widget.document;
    if (_document == null) {
      _loading = true;
      _load();
    }
  }

  Future<void> _load() async {
    final id = widget.docId ?? 'terms';
    final doc = await LegalService.loadDocument(id);
    if (!mounted) return;
    setState(() {
      _document = doc;
      _loading = false;
    });
  }

  @override
  Widget build(BuildContext context) {
    final doc = _document;
    return Scaffold(
      backgroundColor: _bg,
      appBar: AppBar(
        backgroundColor: _bg,
        foregroundColor: AppColors.ink,
        elevation: 0,
        title: Text(
          doc?.title ?? '법적 고지',
          style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15),
        ),
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator(color: _mint))
          : ListView(
              padding: const EdgeInsets.fromLTRB(18, 12, 18, 32),
              children: [
                if (doc == null)
                  const Text(
                    '문서를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.',
                    style: TextStyle(color: AppColors.ink2),
                  )
                else ...[
                  Text(
                    '시행일 ${doc.effectiveDate} · ${doc.version}',
                    style: const TextStyle(color: AppColors.ink3, fontSize: 11),
                  ),
                  const SizedBox(height: 14),
                  MarkdownBody(
                    data: doc.body,
                    styleSheet: MarkdownStyleSheet(
                      p: const TextStyle(
                        color: AppColors.ink2,
                        height: 1.7,
                        fontSize: 12.5,
                      ),
                      h1: const TextStyle(
                        color: _sky,
                        fontSize: 17,
                        fontWeight: FontWeight.w800,
                      ),
                      h2: const TextStyle(
                        color: _mint,
                        fontSize: 14.5,
                        fontWeight: FontWeight.w700,
                      ),
                      listBullet: const TextStyle(color: _mint),
                      strong: const TextStyle(
                        color: AppColors.ink,
                        fontWeight: FontWeight.w800,
                      ),
                      tableBody: const TextStyle(
                        color: AppColors.ink2,
                        fontSize: 11,
                      ),
                    ),
                  ),
                ],
              ],
            ),
    );
  }
}
