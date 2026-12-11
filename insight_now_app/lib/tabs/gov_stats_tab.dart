import 'dart:convert';

import 'package:flutter/material.dart';

import '../constants/api_constants.dart';
import '../services/api_http.dart';
import '../services/session.dart';
import '../theme/app_theme.dart';
import '../widgets/briefing_body.dart';

/// 정부·공공기관 경제 보고서 탭.
///
/// 새 파이프라인으로 발행된 보고서는 **3P 잠금**으로 나옵니다(잠긴 카드에는 본문이
/// 없고 `teaser`만 있습니다). 그래서 이 화면은
///  - `Authorization` 헤더를 함께 보내 `is_unlocked`·`is_locked`를 계정 기준으로 받고,
///  - 잠긴 보고서는 맛보기 + `3P로 열기` 카드로 그린 뒤 `POST /api/gov-stats/{id}/unlock`
///    으로 열람하며,
///  - 과거 무료 보고서(`is_locked == false`)는 예전처럼 바로 펼쳐 읽습니다.
///
/// 본문은 [BriefingBody]로 그려 `## 투자자 관점 주석` 같은 섹션이 카드로 나뉘어
/// 표·불릿이 좁은 화면에서도 잘리지 않습니다.
class GovStatsTab extends StatefulWidget {
  const GovStatsTab({super.key, this.embedded = false});

  /// true면 홈 탭의 서브 탭으로 들어가므로 자체 AppBar 없이 본문만 그립니다.
  final bool embedded;

  @override
  State<GovStatsTab> createState() => _GovStatsTabState();
}

class _GovStatsTabState extends State<GovStatsTab> {
  List<Map<String, dynamic>> _items = const <Map<String, dynamic>>[];
  int _pointCost = 0;
  bool _loading = true;
  bool _failed = false;
  String? _unlockingId;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final response = await ApiHttp.get(
        Uri.parse('${ApiConstants.govStatsEndpoint}?limit=20'),
        // 토큰을 보내야 이미 연 보고서(is_unlocked)와 잠금 상태를 계정 기준으로 받습니다.
        headers: Session.headers(),
      ).timeout(const Duration(seconds: 20));
      if (!mounted) return;
      if (response.statusCode != 200) {
        setState(() {
          _loading = false;
          _failed = true;
        });
        return;
      }

      final decoded = jsonDecode(utf8.decode(response.bodyBytes));
      final body = decoded is Map
          ? Map<String, dynamic>.from(decoded)
          : <String, dynamic>{};
      final rawReports = body['reports'];
      final reports = rawReports is List
          ? rawReports
                .whereType<Map>()
                .map((item) => Map<String, dynamic>.from(item))
                .toList()
          : <Map<String, dynamic>>[];
      setState(() {
        _items = reports;
        _pointCost = (body['point_cost'] as num?)?.toInt() ?? _pointCost;
        _loading = false;
        _failed = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _failed = true;
      });
    }
  }

  Future<void> _refresh() async {
    if (mounted) {
      setState(() {
        _loading = true;
        _failed = false;
      });
    }
    await _load();
  }

  void _say(String message) {
    if (!mounted) return;
    ScaffoldMessenger.of(
      context,
    ).showSnackBar(SnackBar(content: Text(message)));
  }

  String _cleanContent(dynamic value) {
    final content = value?.toString() ?? '';
    return content.replaceAll(RegExp(r'\[cite:\s*\d+\]'), '').trim();
  }

  bool _isLocked(Map<String, dynamic> report) {
    if (report['is_locked'] != true) return false;
    return _cleanContent(report['content']).isEmpty;
  }

  bool _hasAnnotation(Map<String, dynamic> report) {
    if (report['has_annotation'] == true) return true;
    return _cleanContent(report['content']).contains('투자자 관점 주석');
  }

  String _dateLabel(Map<String, dynamic> report) {
    final raw = report['created_at'] ?? report['published_at'];
    final parsed = DateTime.tryParse(raw?.toString() ?? '');
    if (parsed == null) {
      return (report['published_date'] ?? '').toString().trim();
    }
    final local = parsed.toLocal();
    String two(int value) => value.toString().padLeft(2, '0');
    return '${local.year}.${two(local.month)}.${two(local.day)} '
        '${two(local.hour)}:${two(local.minute)}';
  }

  /// 포인트(기본 3P)로 잠긴 보고서를 엽니다. 잔액 부족(402)은 서버 안내를 그대로 보여 줍니다.
  Future<void> _unlock(Map<String, dynamic> report) async {
    final id = report['id']?.toString() ?? '';
    if (id.isEmpty || _unlockingId != null) return;
    if (!Session.hasToken) {
      _say('로그인하면 포인트로 열람할 수 있습니다. 로그인 후 다시 눌러 주세요.');
      return;
    }

    setState(() => _unlockingId = id);
    try {
      final response = await ApiHttp.post(
        Uri.parse('${ApiConstants.govStatsEndpoint}/$id/unlock'),
        headers: Session.headers(json: true),
      ).timeout(const Duration(seconds: 20));
      final decoded = decodeJsonResponse(response);
      if (!mounted) return;

      if (response.statusCode == 200 &&
          decoded is Map &&
          decoded['report'] is Map) {
        final updated = Map<String, dynamic>.from(decoded['report'] as Map);
        final charged = (decoded['charged'] as num?)?.toInt() ?? 0;
        setState(() {
          _items = _items
              .map(
                (item) => item['id']?.toString() == id
                    ? <String, dynamic>{...item, ...updated}
                    : item,
              )
              .toList();
          _unlockingId = null;
        });
        _say(
          charged > 0
              ? '${charged}P를 사용해 보고서를 열었습니다. 남은 포인트는 내 정보에서 볼 수 있습니다.'
              : '보고서를 열었습니다.',
        );
        return;
      }

      if (response.statusCode == 404) {
        setState(() => _unlockingId = null);
        _say('보고서를 찾지 못했거나 열람 기능이 서버에 아직 반영되지 않았습니다.');
        return;
      }

      var message = '보고서를 열지 못했습니다.';
      if (decoded is Map) {
        final detail = decoded['detail'];
        if (detail is Map && detail['message'] != null) {
          message = detail['message'].toString();
        } else if (detail != null) {
          message = detail.toString();
        }
      }
      setState(() => _unlockingId = null);
      _say(message);
    } catch (_) {
      if (!mounted) return;
      setState(() => _unlockingId = null);
      _say('네트워크 상태를 확인한 뒤 다시 시도해 주세요.');
    }
  }

  @override
  Widget build(BuildContext context) {
    final body = _buildBody();
    if (widget.embedded) return body;
    return Scaffold(
      backgroundColor: AppColors.bg,
      appBar: AppBar(
        title: const Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('정부 경제 정밀분석'),
            SizedBox(height: 2),
            Text(
              '공식 보고서 기반 자동 브리핑',
              style: TextStyle(fontSize: 11, color: AppColors.ink3),
            ),
          ],
        ),
        actions: [
          IconButton(
            key: const Key('gov-refresh-button'),
            onPressed: _refresh,
            icon: const Icon(Icons.refresh_rounded),
            tooltip: '새로고침',
          ),
        ],
      ),
      body: body,
    );
  }

  Widget _buildBody() {
    if (_loading) {
      return const Center(
        child: SizedBox(
          width: 22,
          height: 22,
          child: CircularProgressIndicator(strokeWidth: 2.2),
        ),
      );
    }
    if (_failed) {
      return _buildStatus(
        icon: Icons.cloud_off_outlined,
        message: '정부 경제보고서를 불러오지 못했습니다.',
        buttonLabel: '다시 시도',
      );
    }
    if (_items.isEmpty) {
      return _buildStatus(
        icon: Icons.account_balance_outlined,
        message: '아직 등록된 경제 정밀분석 보고서가 없습니다.',
        buttonLabel: '새로고침',
      );
    }

    return RefreshIndicator(
      onRefresh: _refresh,
      child: ListView.builder(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 28),
        itemCount: _items.length + (widget.embedded ? 1 : 0),
        itemBuilder: (context, index) {
          if (widget.embedded && index == 0) return _buildInlineHeader();
          final report = _items[index - (widget.embedded ? 1 : 0)];
          return _buildReportCard(report);
        },
      ),
    );
  }

  /// 홈 서브 탭(embedded)에서는 AppBar가 없으므로 새로고침 입구를 목록 위에 둡니다.
  Widget _buildInlineHeader() {
    return Padding(
      padding: const EdgeInsets.only(bottom: 6),
      child: Row(
        children: [
          const Expanded(
            child: Text(
              '공식 경제동향 · 자동 업데이트',
              style: TextStyle(color: AppColors.ink3, fontSize: 11.5),
            ),
          ),
          IconButton(
            key: const Key('gov-refresh-inline-button'),
            tooltip: '새로고침',
            onPressed: _refresh,
            icon: const Icon(Icons.refresh_rounded, size: 18),
          ),
        ],
      ),
    );
  }

  Widget _buildStatus({
    required IconData icon,
    required String message,
    required String buttonLabel,
  }) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, color: AppColors.ink3, size: 52),
            const SizedBox(height: 16),
            Text(
              message,
              textAlign: TextAlign.center,
              style: const TextStyle(color: AppColors.ink2),
            ),
            const SizedBox(height: 16),
            OutlinedButton.icon(
              key: const Key('gov-retry-button'),
              onPressed: _refresh,
              icon: const Icon(Icons.refresh),
              label: Text(buttonLabel),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildReportCard(Map<String, dynamic> report) {
    if (_isLocked(report)) return _buildLockedCard(report);

    final reportId = report['id']?.toString() ?? '';
    final title = (report['title'] ?? '제목 없음').toString();
    final hasAnnotation = _hasAnnotation(report);
    final content = _cleanContent(report['content']);

    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      decoration: BoxDecoration(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: AppColors.teal.withValues(alpha: 0.18)),
      ),
      child: ExpansionTile(
        key: Key('gov-report-tile-$reportId'),
        shape: const Border(),
        collapsedShape: const Border(),
        iconColor: AppColors.teal,
        collapsedIconColor: AppColors.ink3,
        title: Text(
          title,
          style: const TextStyle(
            color: AppColors.ink,
            fontWeight: FontWeight.w700,
            height: 1.35,
          ),
        ),
        subtitle: Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Wrap(
            spacing: 6,
            runSpacing: 4,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(
                _dateLabel(report),
                style: const TextStyle(color: AppColors.ink3, fontSize: 11.5),
              ),
              if (hasAnnotation)
                const AppPill(
                  label: '투자자 관점 주석',
                  color: AppColors.teal,
                  icon: Icons.insights_rounded,
                ),
            ],
          ),
        ),
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(18, 4, 18, 20),
            child: content.isEmpty
                ? const Text(
                    '본문이 준비되지 않았습니다.',
                    style: TextStyle(color: AppColors.ink3, fontSize: 13),
                  )
                : BriefingBody(markdown: content),
          ),
        ],
      ),
    );
  }

  /// 잠긴 보고서 — 맛보기(teaser) + 가격 + `3P로 열기`.
  Widget _buildLockedCard(Map<String, dynamic> report) {
    final id = report['id']?.toString() ?? '';
    final title = (report['title'] ?? '제목 없음').toString();
    final cost = (report['point_cost'] as num?)?.toInt() ?? _pointCost;
    final teaser = (report['teaser'] ?? report['preview'] ?? '')
        .toString()
        .trim();
    final message = (report['message'] ?? '').toString().trim();
    final busy = _unlockingId == id;

    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 14),
      decoration: BoxDecoration(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: AppColors.amber.withValues(alpha: 0.34)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Container(
                width: 34,
                height: 34,
                alignment: Alignment.center,
                decoration: BoxDecoration(
                  color: AppColors.amberSoft,
                  borderRadius: BorderRadius.circular(11),
                ),
                child: const Icon(
                  Icons.lock_outline_rounded,
                  color: AppColors.amber,
                  size: 18,
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  title,
                  style: const TextStyle(
                    color: AppColors.ink,
                    fontWeight: FontWeight.w800,
                    height: 1.35,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 6,
            runSpacing: 4,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(
                _dateLabel(report),
                style: const TextStyle(color: AppColors.ink3, fontSize: 11.5),
              ),
              AppPill(
                label: cost > 0 ? '$cost P' : '포인트',
                color: AppColors.amber,
                icon: Icons.local_offer_rounded,
              ),
            ],
          ),
          if (teaser.isNotEmpty) ...[
            const SizedBox(height: 10),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: AppColors.surfaceAlt,
                borderRadius: BorderRadius.circular(12),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    '맛보기',
                    style: TextStyle(
                      color: AppColors.teal,
                      fontSize: 10.5,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                  const SizedBox(height: 6),
                  Text(
                    teaser,
                    style: const TextStyle(
                      color: AppColors.ink2,
                      fontSize: 13,
                      height: 1.55,
                    ),
                  ),
                ],
              ),
            ),
          ],
          if (message.isNotEmpty) ...[
            const SizedBox(height: 8),
            Text(
              message,
              style: const TextStyle(color: AppColors.ink3, fontSize: 10.5),
            ),
          ],
          const SizedBox(height: 12),
          SizedBox(
            width: double.infinity,
            child: FilledButton.icon(
              key: Key('gov-report-unlock-$id'),
              onPressed: busy ? null : () => _unlock(report),
              icon: busy
                  ? const SizedBox(
                      width: 16,
                      height: 16,
                      child: CircularProgressIndicator(
                        strokeWidth: 2,
                        color: Colors.white,
                      ),
                    )
                  : const Icon(Icons.lock_open_rounded, size: 18),
              label: Text(
                busy ? '여는 중…' : (cost > 0 ? '$cost P로 열기' : '포인트로 열기'),
                style: const TextStyle(
                  fontWeight: FontWeight.w900,
                  fontSize: 13.5,
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
