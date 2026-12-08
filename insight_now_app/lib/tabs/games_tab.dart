import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../auth_provider.dart';
import '../constants/api_constants.dart';
import '../screens/login_screen.dart';
import '../services/api_http.dart';
import '../services/session.dart';
import 'community_tab.dart';
import '../theme/app_theme.dart';

/// 하단 '게임' 탭 — 아케이드 허브를 화면 전체로 바로 엽니다.
///
/// 예전에는 머니톡 → 아케이드 카드 → 게임 카드 순으로 세 번 눌러야 게임에
/// 들어갈 수 있었습니다. 이제는 하단 가운데 버튼(또는 홈의 바로가기 카드)에서
/// 한 번이면 됩니다.
class GamesTab extends StatefulWidget {
  const GamesTab({super.key});

  @override
  State<GamesTab> createState() => _GamesTabState();
}

class _GamesTabState extends State<GamesTab> {
  bool _loading = false;
  String _nickname = '';
  int _chips = 0;
  bool _needsLogin = false;
  String? _error;
  bool? _lastAuth;

  static const _previewGames =
      <({String name, String summary, IconData icon, Color color})>[
        (
          name: '캐릭터 아레나',
          summary: '100스테이지 RPG · PvP · 장비 강화',
          icon: Icons.shield_moon_rounded,
          color: AppColors.violet,
        ),
        (
          name: '9칸 일확천금 777',
          summary: '3×3 클래식 슬롯 · 당첨 시 2~12배',
          icon: Icons.grid_view_rounded,
          color: AppColors.amber,
        ),
        (
          name: '클래식 블랙잭 21',
          summary: '히트·스탠드·더블 다운 · 블랙잭 3:2',
          icon: Icons.style_rounded,
          color: AppColors.teal,
        ),
        (
          name: '하이로우 세븐',
          summary: '기준 카드보다 높을지 낮을지 · 7은 잭팟',
          icon: Icons.swap_vert_rounded,
          color: AppColors.sky,
        ),
        (
          name: '홀짝 주사위',
          summary: '주사위 한 번으로 홀/짝 맞히기',
          icon: Icons.casino_rounded,
          color: AppColors.rose,
        ),
      ];

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final loggedIn = context.watch<AuthProvider>().isAuthenticated;
    if (_lastAuth != loggedIn) {
      _lastAuth = loggedIn;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _load();
      });
    }
  }

  Future<void> _load() async {
    if (!context.read<AuthProvider>().isAuthenticated) {
      setState(() {
        _needsLogin = true;
        _loading = false;
        _error = null;
      });
      return;
    }
    setState(() {
      _loading = true;
      _error = null;
      _needsLogin = false;
    });
    try {
      final response = await ApiHttp.get(
        Uri.parse('${ApiConstants.baseUrl}/api/chat/community/me'),
        headers: Session.headers(),
      ).timeout(const Duration(seconds: 15));
      if (!mounted) return;
      if (response.statusCode == 401) {
        setState(() {
          _needsLogin = true;
          _loading = false;
        });
        return;
      }
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      if (response.statusCode == 200 && body is Map) {
        final nickname = (body['nickname'] ?? '').toString().trim();
        final chips = body['chips'];
        setState(() {
          _nickname = nickname.length >= 2 ? nickname : '';
          if (chips is Map) {
            _chips = (chips['balance'] as num?)?.toInt() ?? 0;
          }
          _loading = false;
        });
        return;
      }
      setState(() {
        _loading = false;
        _error = '게임 정보를 불러오지 못했습니다.';
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _error = '네트워크 상태를 확인한 뒤 다시 시도해 주세요.';
      });
    }
  }

  Future<void> _openLogin() async {
    await Navigator.of(
      context,
    ).push<bool>(MaterialPageRoute(builder: (_) => const LoginScreen()));
    if (mounted) await _load();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppColors.bg,
      body: SafeArea(
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(18, 14, 18, 6),
              child: Row(
                children: [
                  const Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          '게임 아케이드',
                          style: TextStyle(
                            fontSize: 22,
                            fontWeight: FontWeight.w900,
                            color: AppColors.ink,
                            letterSpacing: -0.4,
                          ),
                        ),
                        SizedBox(height: 3),
                        Text(
                          '미니게임 7종 + 캐릭터 아레나 · 게임 칩 전용',
                          style: TextStyle(fontSize: 12, color: AppColors.ink3),
                        ),
                      ],
                    ),
                  ),
                  if (!_needsLogin)
                    Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 8,
                      ),
                      decoration: BoxDecoration(
                        color: AppColors.amberSoft,
                        borderRadius: BorderRadius.circular(14),
                        border: Border.all(
                          color: AppColors.amber.withValues(alpha: 0.22),
                        ),
                      ),
                      child: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          const Icon(
                            Icons.paid_rounded,
                            size: 16,
                            color: AppColors.amber,
                          ),
                          const SizedBox(width: 5),
                          Text(
                            _loading ? '…' : '$_chips칩',
                            style: const TextStyle(
                              color: AppColors.amber,
                              fontSize: 13,
                              fontWeight: FontWeight.w900,
                            ),
                          ),
                        ],
                      ),
                    ),
                ],
              ),
            ),
            Expanded(child: _buildBody()),
          ],
        ),
      ),
    );
  }

  Widget _buildBody() {
    if (_needsLogin) return _buildLoginPrompt();
    if (_loading) {
      return const Center(child: CircularProgressIndicator(strokeWidth: 2.4));
    }
    if (_error != null) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(
                Icons.cloud_off_rounded,
                size: 40,
                color: AppColors.ink3,
              ),
              const SizedBox(height: 12),
              Text(
                _error!,
                textAlign: TextAlign.center,
                style: const TextStyle(color: AppColors.ink2, height: 1.5),
              ),
              const SizedBox(height: 14),
              OutlinedButton.icon(
                onPressed: _load,
                icon: const Icon(Icons.refresh_rounded, size: 18),
                label: const Text('다시 시도'),
              ),
            ],
          ),
        ),
      );
    }
    return ArcadeGameHub(
      initialNickname: _nickname,
      initialChips: _chips,
      embedded: true,
    );
  }

  /// 로그인 전에도 무엇이 있는지 보이도록 게임 목록을 먼저 보여 줍니다.
  Widget _buildLoginPrompt() {
    return ListView(
      padding: const EdgeInsets.fromLTRB(18, 10, 18, 28),
      children: [
        AppCard(
          padding: const EdgeInsets.fromLTRB(18, 18, 18, 18),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Container(
                    width: 40,
                    height: 40,
                    decoration: BoxDecoration(
                      color: AppColors.violetSoft,
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: const Icon(
                      Icons.lock_outline_rounded,
                      color: AppColors.violet,
                      size: 20,
                    ),
                  ),
                  const SizedBox(width: 12),
                  const Expanded(
                    child: Text(
                      '로그인하면 게임 칩 500개로 바로 시작',
                      style: TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.w800,
                        color: AppColors.ink,
                        height: 1.35,
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              const Text(
                '게임 칩은 리워드 포인트와 분리된 오락 전용 재화입니다. '
                '현금·리워드 포인트·기프티콘으로 바꿀 수 없고, 매일 무료 칩 200개를 받을 수 있어요.',
                style: TextStyle(
                  fontSize: 12.5,
                  color: AppColors.ink2,
                  height: 1.55,
                ),
              ),
              const SizedBox(height: 16),
              SizedBox(
                width: double.infinity,
                child: FilledButton.icon(
                  onPressed: _openLogin,
                  icon: const Icon(Icons.login_rounded, size: 18),
                  label: const Text('로그인하고 게임 시작'),
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 16),
        const Padding(
          padding: EdgeInsets.only(left: 4, bottom: 8),
          child: Text(
            '이런 게임을 즐길 수 있어요',
            style: TextStyle(
              fontSize: 13,
              fontWeight: FontWeight.w800,
              color: AppColors.ink2,
            ),
          ),
        ),
        ..._previewGames.map(
          (game) => Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: AppCard(
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
              shadow: false,
              child: Row(
                children: [
                  Container(
                    width: 38,
                    height: 38,
                    decoration: BoxDecoration(
                      color: game.color.withValues(alpha: 0.10),
                      borderRadius: BorderRadius.circular(11),
                    ),
                    child: Icon(game.icon, size: 19, color: game.color),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          game.name,
                          style: const TextStyle(
                            fontSize: 13.5,
                            fontWeight: FontWeight.w800,
                            color: AppColors.ink,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          game.summary,
                          style: const TextStyle(
                            fontSize: 11.5,
                            color: AppColors.ink3,
                            height: 1.35,
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ],
    );
  }
}
