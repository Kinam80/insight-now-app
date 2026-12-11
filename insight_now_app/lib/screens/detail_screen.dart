import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../constants/api_constants.dart';
import '../services/api_http.dart';
import '../services/api_service.dart';
import '../services/session.dart';
import '../theme/app_theme.dart';
import '../widgets/briefing_body.dart';
import '../widgets/briefing_lock_card.dart';

/// 브리핑·ETF 상세 화면.
///
/// 브리핑 본문은 [BriefingBody]가 섹션 카드로 나눠 그리고, 표는 칸이 잘리지 않게
/// 행 단위 카드로 바꿔 보여 줍니다.
class DetailScreen extends StatefulWidget {
  final Map<String, dynamic>? etfData;
  final String? ticker;
  final String? postId;

  const DetailScreen({super.key, this.etfData, this.ticker, this.postId})
    : assert(etfData != null || ticker != null || postId != null);

  @override
  State<DetailScreen> createState() => _DetailScreenState();
}

class _DetailScreenState extends State<DetailScreen> {
  /// 공유 링크(웹 미리보기). 앱 상세는 URL 라우팅이 없어 앱 첫 화면으로 엽니다.
  static const String shareUrl = 'https://kinam80.github.io/insight-now-app/';

  static const double _minTextScale = 0.9;
  static const double _maxTextScale = 1.5;

  Map<String, dynamic>? _data;
  bool _isLoading = true;
  bool _isUnlocking = false;
  String? _errorMessage;
  String? _unlockError;
  double _textScale = 1.0;

  @override
  void initState() {
    super.initState();
    if (widget.etfData != null) {
      _data = widget.etfData;
      _isLoading = false;
    } else {
      _fetchDetail();
    }
  }

  Future<void> _fetchDetail() async {
    final Uri url = widget.ticker != null
        ? Uri.parse('${ApiConstants.baseUrl}/api/etfs/${widget.ticker}')
        : Uri.parse('${ApiConstants.postsDetailEndpoint}${widget.postId}');

    try {
      // 로그인 토큰을 보내야 이미 포인트로 연 글의 본문을 받을 수 있습니다.
      final response = await ApiHttp.get(url, headers: Session.headers());
      if (!mounted) return;

      if (response.statusCode == 200) {
        final decoded = jsonDecode(utf8.decode(response.bodyBytes));
        if (decoded is Map<String, dynamic>) {
          setState(() {
            _data = decoded;
            _isLoading = false;
          });
          return;
        }
      }

      setState(() {
        _isLoading = false;
        _errorMessage = '상세 정보를 불러오지 못했습니다. 잠시 후 다시 시도해주세요.';
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _isLoading = false;
        _errorMessage = '네트워크 상태를 확인한 뒤 다시 시도해주세요.';
      });
    }
  }

  int get _pointCost => (_data?['point_cost'] as num?)?.toInt() ?? 0;

  Future<void> _unlockBriefing() async {
    final postId = widget.postId;
    if (postId == null || _isUnlocking) return;

    setState(() {
      _isUnlocking = true;
      _unlockError = null;
    });

    final result = await ApiService.unlockPost(postId);
    if (!mounted) return;

    if (result.ok) {
      final post = result.post;
      setState(() {
        _isUnlocking = false;
        if (post != null && post.isNotEmpty) {
          _data = post;
        }
      });
      final message = result.charged > 0
          ? '${result.charged}P를 사용해 브리핑을 열었습니다. 남은 포인트 ${result.balance}P'
          : '이미 연 브리핑입니다. 남은 포인트 ${result.balance}P';
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text(message)));
      return;
    }

    setState(() {
      _isUnlocking = false;
      _unlockError = result.needsLogin
          ? '로그인이 만료되었습니다. 다시 로그인한 뒤 열람해 주세요.'
          : (result.message ?? '브리핑을 열지 못했습니다.');
    });
  }

  void _stepTextScale(double delta) {
    final next = double.parse((_textScale + delta).toStringAsFixed(1));
    setState(() {
      _textScale = next < _minTextScale
          ? _minTextScale
          : (next > _maxTextScale ? _maxTextScale : next);
    });
  }

  /// 카톡·링크 공유 — `share_plus`를 새로 넣지 않고 클립보드로 복사합니다.
  /// 웹(`kIsWeb`)에서도 `Clipboard`는 동작하므로 같은 코드로 미리보기에서 확인할 수 있습니다.
  Future<void> _shareBriefing({required bool forKakao}) async {
    final data = _data;
    if (data == null) return;
    final title = (data['title'] ?? '인사이트나우 일일 브리핑').toString();
    final buffer = StringBuffer(title);
    final summary = (data['summary'] ?? data['preview'] ?? '').toString().trim();
    if (summary.isNotEmpty) buffer.write('\n$summary');
    if (!forKakao) buffer.write('\n$shareUrl');

    await Clipboard.setData(ClipboardData(text: buffer.toString()));
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(
          forKakao
              ? '브리핑 제목과 요약을 복사했습니다. 카카오톡 대화창에 붙여넣어 보내세요.'
              : '브리핑 제목·요약과 링크를 복사했습니다. 붙여넣어 공유하세요.',
        ),
      ),
    );
  }

  /// 글자 크기 조절 + 카톡/링크 공유 줄.
  Widget _buildBriefingToolbar() {
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Row(
        children: [
          IconButton(
            key: const Key('briefing-font-decrease-button'),
            tooltip: '글자 작게',
            visualDensity: VisualDensity.compact,
            onPressed: _textScale <= _minTextScale
                ? null
                : () => _stepTextScale(-0.1),
            icon: const Icon(Icons.text_decrease_rounded, size: 19),
          ),
          IconButton(
            key: const Key('briefing-font-increase-button'),
            tooltip: '글자 크게',
            visualDensity: VisualDensity.compact,
            onPressed: _textScale >= _maxTextScale
                ? null
                : () => _stepTextScale(0.1),
            icon: const Icon(Icons.text_increase_rounded, size: 19),
          ),
          Text(
            '${(_textScale * 100).round()}%',
            style: const TextStyle(color: AppColors.ink3, fontSize: 11),
          ),
          const Spacer(),
          TextButton.icon(
            key: const Key('briefing-share-kakao-button'),
            onPressed: () => _shareBriefing(forKakao: true),
            icon: const Icon(Icons.chat_bubble_outline_rounded, size: 15),
            label: const Text('카톡', style: TextStyle(fontSize: 12)),
          ),
          TextButton.icon(
            key: const Key('briefing-share-link-button'),
            onPressed: () => _shareBriefing(forKakao: false),
            icon: const Icon(Icons.link_rounded, size: 15),
            label: const Text('링크', style: TextStyle(fontSize: 12)),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final isEtf = widget.etfData != null || widget.ticker != null;

    if (_isLoading) {
      return Scaffold(
        appBar: AppBar(title: const Text('상세 정보')),
        body: const Center(
          child: SizedBox(
            width: 24,
            height: 24,
            child: CircularProgressIndicator(strokeWidth: 2.4),
          ),
        ),
      );
    }

    if (_data == null) {
      return Scaffold(
        appBar: AppBar(title: const Text('상세 정보')),
        body: Center(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Icon(
                  Icons.error_outline_rounded,
                  color: AppColors.ink3,
                  size: 44,
                ),
                const SizedBox(height: 12),
                Text(
                  _errorMessage ?? '상세 정보를 불러오지 못했습니다.',
                  textAlign: TextAlign.center,
                  style: const TextStyle(color: AppColors.ink2, height: 1.5),
                ),
                const SizedBox(height: 16),
                OutlinedButton(
                  onPressed: _fetchDetail,
                  child: const Text('다시 시도'),
                ),
              ],
            ),
          ),
        ),
      );
    }

    final data = _data!;
    final name = data['name'] ?? '종목명 없음';
    final ticker = (data['ticker'] ?? widget.ticker ?? '')
        .toString()
        .toUpperCase();
    final price = data['price'];
    final weight = data['weight'];
    final description =
        (data['description']?.toString().trim().isNotEmpty ?? false)
        ? data['description'].toString()
        : _fallbackEtfDescription(ticker, name.toString());
    final isLocked = !isEtf && data['is_locked'] == true;

    return Scaffold(
      appBar: AppBar(title: Text(isEtf ? '$name 상세' : '일일 브리핑')),
      body: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
        child: isLocked
            ? _buildLockedContent(data)
            : Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (isEtf)
                    _buildEtfHeader(
                      name: name.toString(),
                      ticker: ticker,
                      price: price,
                      weight: weight,
                      description: description,
                    )
                  else
                    _buildReportHeader(data),
                  if (!isEtf) _buildBriefingToolbar(),
                  const SizedBox(height: 4),
                  if (isEtf)
                    BriefingBody(markdown: description)
                  else
                    BriefingBody(
                      markdown:
                          (data['content'] ?? '').toString().trim().isEmpty
                          ? '내용이 준비되지 않았습니다.'
                          : data['content'].toString(),
                      // 맨 위 '핵심 3줄' 강조 + 섹션 목차 칩 + 글자 크기 반영.
                      highlightKeyPoints: true,
                      showToc: true,
                      textScale: _textScale,
                    ),
                  const SizedBox(height: 6),
                  const Padding(
                    padding: EdgeInsets.symmetric(vertical: 8),
                    child: Text(
                      '본 브리핑은 정보 제공 목적이며, 특정 종목의 매수·매도나 수익을 보장하지 않습니다.',
                      style: TextStyle(
                        fontSize: 10.5,
                        color: AppColors.inkDisabled,
                        height: 1.5,
                      ),
                    ),
                  ),
                ],
              ),
      ),
    );
  }

  /// 브리핑 머리말 — 제목·발행일·열람 상태를 한 카드에 담습니다.
  Widget _buildReportHeader(Map<String, dynamic> data) {
    final title = (data['title'] ?? '제목 없음').toString();
    final published = _publishedLabel(data);
    final isUnlocked = data['is_unlocked'] == true;
    final category = (data['category'] ?? '레포트').toString();

    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.fromLTRB(18, 16, 18, 16),
      decoration: BoxDecoration(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(AppRadius.card),
        border: Border.all(color: AppColors.border),
        boxShadow: const [
          BoxShadow(
            color: AppColors.shadow,
            blurRadius: 16,
            offset: Offset(0, 6),
          ),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const AppPill(
                label: 'DAILY MARKET NOTE',
                color: AppColors.primary,
                icon: Icons.auto_awesome_rounded,
              ),
              const Spacer(),
              if (isUnlocked)
                AppPill(
                  label: (data['unlocked_by'] == 'premium')
                      ? '프리미엄 열람'
                      : '포인트 열람 완료',
                  color: AppColors.teal,
                  icon: Icons.check_circle_rounded,
                ),
            ],
          ),
          const SizedBox(height: 10),
          Text(
            title,
            style: const TextStyle(
              fontSize: 21,
              fontWeight: FontWeight.w900,
              color: AppColors.ink,
              height: 1.36,
              letterSpacing: -0.4,
            ),
          ),
          const SizedBox(height: 10),
          Row(
            children: [
              const Icon(
                Icons.schedule_rounded,
                size: 13,
                color: AppColors.ink3,
              ),
              const SizedBox(width: 4),
              Text(
                published.isEmpty ? category : '$published · $category',
                style: const TextStyle(fontSize: 11.5, color: AppColors.ink3),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _buildEtfHeader({
    required String name,
    required String ticker,
    required dynamic price,
    required dynamic weight,
    required String description,
  }) {
    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.fromLTRB(18, 16, 18, 16),
      decoration: BoxDecoration(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(AppRadius.card),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          AppPill(label: ticker, color: AppColors.teal),
          const SizedBox(height: 10),
          Text(
            name,
            style: const TextStyle(
              fontSize: 20,
              fontWeight: FontWeight.w900,
              color: AppColors.ink,
              height: 1.35,
            ),
          ),
          const SizedBox(height: 8),
          Text(
            '현재가: ${_formatEtfPrice(price, ticker)}',
            style: const TextStyle(
              fontSize: 17,
              color: AppColors.ink,
              fontWeight: FontWeight.w800,
            ),
          ),
          const SizedBox(height: 3),
          Text(
            weight == null || weight == 0
                ? 'Yahoo Finance 자동 동기화 종목'
                : '포트폴리오 비중: $weight%',
            style: const TextStyle(fontSize: 12.5, color: AppColors.ink3),
          ),
        ],
      ),
    );
  }

  String _publishedLabel(Map<String, dynamic> data) {
    final raw = data['published_at'] ?? data['created_at'];
    final parsed = DateTime.tryParse(raw?.toString() ?? '');
    if (parsed == null) return '';
    final local = parsed.toLocal();
    final hour = local.hour.toString().padLeft(2, '0');
    final minute = local.minute.toString().padLeft(2, '0');
    return '${local.year}.${local.month.toString().padLeft(2, '0')}.${local.day.toString().padLeft(2, '0')} $hour:$minute 발행';
  }

  String _formatEtfPrice(dynamic rawPrice, String ticker) {
    final price = rawPrice is num
        ? rawPrice.toDouble()
        : double.tryParse('$rawPrice');
    if (price == null) return '가격 업데이트 대기';
    final isKoreanTicker = RegExp(r'^\d{6}(?:\.K[QS])?$').hasMatch(ticker);
    final currency = isKoreanTicker ? '₩ ' : r'$ ';
    return '$currency${price.toStringAsFixed(price >= 100 ? 2 : 4)}';
  }

  String _fallbackEtfDescription(String ticker, String name) {
    return '''## $ticker ETF 한눈에 보기

**$name**은(는) 자동 동기화된 ETF입니다.

### 투자 전 확인하세요
- 어떤 지수·산업·자산을 추종하는지
- 총보수와 거래량이 적절한지
- 편입 종목과 분배 정책이 내 투자 목적에 맞는지

> 상세 설명은 다음 자동 갱신에서 최신 ETF 정보와 함께 보강됩니다.''';
  }

  /// 잠긴 일일 브리핑: 맛보기 카드 + 포인트 가격 + 원터치 열람.
  Widget _buildLockedContent(Map<String, dynamic> data) {
    final isBriefing = data['access_type'] == 'points';
    final teaser = (data['teaser'] ?? data['preview'] ?? '').toString().trim();
    final message = (data['message'] ?? '이 콘텐츠는 권한 확인 후 볼 수 있습니다.').toString();

    return BriefingLockCard(
      title: (data['title'] ?? '구독 전용 콘텐츠').toString(),
      teaser: teaser,
      message: message,
      pointCost: _pointCost,
      isUnlocking: _isUnlocking,
      errorMessage: _unlockError,
      onUnlock: isBriefing ? _unlockBriefing : null,
    );
  }
}
