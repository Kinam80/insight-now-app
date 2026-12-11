import 'dart:convert';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../auth_provider.dart';
import '../constants/api_constants.dart';
import '../screens/login_screen.dart';
import '../services/api_http.dart';
import '../services/background_music_controller.dart';
import '../services/session.dart';
import '../tabs/settings_tab.dart';
import '../theme/app_theme.dart';

class MyPageScreen extends StatefulWidget {
  const MyPageScreen({super.key});

  @override
  State<MyPageScreen> createState() => _MyPageScreenState();
}

class _MyPageScreenState extends State<MyPageScreen>
    with WidgetsBindingObserver {
  static const _background = AppColors.bg;
  static const _surface = AppColors.surface;
  static const _gold = AppColors.amber;
  static const _mint = AppColors.teal;

  _ProfileData _profile = const _ProfileData.empty();
  bool _loading = true;
  AuthProvider? _auth;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final auth = context.read<AuthProvider>();
    if (!identical(_auth, auth)) {
      _auth?.removeListener(_onAuthChanged);
      _auth = auth..addListener(_onAuthChanged);
      _syncWithAuth();
    }
  }

  @override
  void dispose() {
    _auth?.removeListener(_onAuthChanged);
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // 관리자 콘솔에서 포인트·칩을 조정한 뒤 앱으로 돌아오면 바로 최신 잔액을 보여 줍니다.
    if (state == AppLifecycleState.resumed && mounted) {
      _syncWithAuth();
    }
  }

  /// 로그인 상태가 바뀌면(로그인·로그아웃·세션 만료) 화면을 그 상태에 맞춥니다.
  void _syncWithAuth() {
    if (!mounted) return;
    if (_auth?.isAuthenticated ?? false) {
      _loadProfile();
    } else {
      setState(() {
        _profile = const _ProfileData.empty();
        _loading = false;
      });
    }
  }

  void _onAuthChanged() => _syncWithAuth();

  Future<void> _loadProfile() async {
    final auth = _auth;
    if (auth == null || !auth.isAuthenticated) {
      if (mounted) setState(() => _loading = false);
      return;
    }
    setState(() => _loading = true);
    try {
      final preferences = await SharedPreferences.getInstance();
      final savedNickname =
          preferences.getString('moneytalk_nickname') ?? '투자러';
      final response = await ApiHttp.get(
        Uri.parse('${ApiConstants.baseUrl}/api/chat/community/me'),
        headers: Session.headers(),
      ).timeout(const Duration(seconds: 15));
      if (response.statusCode == 401) {
        // 저장된 세션이 이미 끝났습니다. 게스트로 돌아가 로그인 안내를 보여 줍니다.
        await auth.handleUnauthorized();
        return;
      }
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      if (response.statusCode == 200 && body is Map && body['profile'] is Map) {
        final serverNickname = (body['nickname'] ?? '').toString().trim();
        _profile = _ProfileData.fromJson(
          Map<String, dynamic>.from(body['profile'] as Map),
          serverNickname.length >= 2 ? serverNickname : savedNickname,
        );
      }
    } catch (_) {
      // 네트워크 지연 시에도 마지막 기본 계급 정보를 유지합니다.
    }
    if (mounted) setState(() => _loading = false);
  }

  Future<void> _openLogin() async {
    await Navigator.of(
      context,
    ).push<bool>(MaterialPageRoute(builder: (_) => const LoginScreen()));
  }

  @override
  Widget build(BuildContext context) {
    final music = context.watch<BackgroundMusicController?>();
    final musicOn = music?.enabled ?? false;
    final musicReady = music?.ready ?? false;
    final loggedIn = context.watch<AuthProvider>().isAuthenticated;

    return Scaffold(
      backgroundColor: _background,
      appBar: AppBar(
        backgroundColor: _background,
        elevation: 0,
        title: Text(
          loggedIn ? '내 투자 프로필' : '내 정보',
          style: const TextStyle(
            fontWeight: FontWeight.w800,
            color: AppColors.ink,
          ),
        ),
        actions: [
          IconButton(
            tooltip: musicOn ? '배경음 끄기' : '배경음 켜기',
            icon: Icon(
              musicOn ? Icons.volume_up_rounded : Icons.volume_off_rounded,
              color: musicOn ? _gold : AppColors.ink3,
            ),
            onPressed: musicReady ? music!.toggle : null,
          ),
          IconButton(
            tooltip: '환경설정',
            icon: const Icon(Icons.settings_rounded, color: AppColors.ink2),
            onPressed: () => Navigator.push(
              context,
              MaterialPageRoute(builder: (_) => const SettingsTab()),
            ),
          ),
        ],
      ),
      body: RefreshIndicator(
        color: _gold,
        backgroundColor: _surface,
        onRefresh: () async => _syncWithAuth(),
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 28),
          children: [
            loggedIn ? _buildProfileCard() : _buildGuestCard(),
            const SizedBox(height: 14),
            _infoCard(
              icon: Icons.info_outline_rounded,
              title: '머니 포인트 안내',
              body: loggedIn
                  ? '글·댓글·라이브 참여로 쌓이는 명예·배지용 포인트입니다. 현금화, 양도, 거래는 할 수 없습니다.'
                  : '머니 포인트·게임 칩은 로그인한 계정에 쌓입니다. 지금은 로그인 없이도 뉴스·지수·커뮤니티를 둘러볼 수 있습니다.',
            ),
            const SizedBox(height: 12),
            _musicCard(music),
            const SizedBox(height: 12),
            _actionTile(
              icon: Icons.settings_rounded,
              title: '환경설정',
              subtitle: '자동화 상태와 앱 관리 기능을 확인합니다.',
              onTap: () => Navigator.push(
                context,
                MaterialPageRoute(builder: (_) => const SettingsTab()),
              ),
            ),
            const SizedBox(height: 12),
            if (loggedIn)
              _actionTile(
                actionKey: const Key('my-page-logout-button'),
                icon: Icons.logout_rounded,
                title: '로그아웃',
                subtitle: '이 기기에서 안전하게 로그아웃합니다.',
                color: Colors.redAccent,
                onTap: () =>
                    Provider.of<AuthProvider>(context, listen: false).logout(),
              )
            else
              _actionTile(
                icon: Icons.key_rounded,
                title: '🔑 로그인 / 회원가입',
                subtitle: '포인트 적립과 게임 칩을 쓰려면 로그인해 주세요.',
                color: _gold,
                onTap: _openLogin,
              ),
          ],
        ),
      ),
    );
  }

  Widget _buildProfileCard() {
    final nextPoints = _profile.nextLevelPoints;
    final progress = nextPoints == null || nextPoints <= 0
        ? 1.0
        : math.min(_profile.points / nextPoints, 1.0);

    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          colors: [AppColors.surface, AppColors.surface],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ),
        borderRadius: BorderRadius.circular(24),
        border: Border.all(color: _gold.withValues(alpha: 0.38)),
      ),
      child: _loading
          ? const SizedBox(
              height: 172,
              child: Center(child: CircularProgressIndicator(color: _gold)),
            )
          : Column(
              children: [
                Container(
                  width: 74,
                  height: 74,
                  alignment: Alignment.center,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: _gold.withValues(alpha: 0.16),
                    border: Border.all(color: _gold.withValues(alpha: 0.62)),
                  ),
                  child: Text(
                    _profile.badge,
                    style: const TextStyle(fontSize: 34),
                  ),
                ),
                const SizedBox(height: 12),
                Text(
                  _profile.nickname,
                  style: const TextStyle(
                    color: AppColors.ink,
                    fontSize: 21,
                    fontWeight: FontWeight.w900,
                  ),
                ),
                const SizedBox(height: 5),
                Text(
                  'Lv. ${_profile.level}  ·  ${_profile.title}',
                  style: const TextStyle(
                    color: AppColors.amber,
                    fontSize: 14,
                    fontWeight: FontWeight.w800,
                  ),
                ),
                const SizedBox(height: 18),
                Row(
                  children: [
                    const Icon(Icons.workspace_premium_rounded, color: _mint),
                    const SizedBox(width: 8),
                    const Text(
                      '머니 포인트',
                      style: TextStyle(
                        color: AppColors.ink2,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    const Spacer(),
                    Text(
                      '${_profile.points} P',
                      style: const TextStyle(
                        color: _mint,
                        fontSize: 20,
                        fontWeight: FontWeight.w900,
                      ),
                    ),
                  ],
                ),
                if (nextPoints != null && nextPoints > 0) ...[
                  const SizedBox(height: 10),
                  ClipRRect(
                    borderRadius: BorderRadius.circular(99),
                    child: LinearProgressIndicator(
                      value: progress,
                      minHeight: 8,
                      backgroundColor: AppColors.ink.withValues(alpha: 0.12),
                      color: _gold,
                    ),
                  ),
                  const SizedBox(height: 7),
                  Align(
                    alignment: Alignment.centerLeft,
                    child: Text(
                      '다음 계급까지 ${math.max(nextPoints - _profile.points, 0)} P',
                      style: const TextStyle(
                        color: AppColors.ink2,
                        fontSize: 12,
                      ),
                    ),
                  ),
                ],
              ],
            ),
    );
  }

  /// 로그인하지 않은 상태의 카드. 가짜 프로필·0P 대신 로그인 버튼을 보여 줍니다.
  Widget _buildGuestCard() {
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          colors: [AppColors.surface, AppColors.surface],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ),
        borderRadius: BorderRadius.circular(24),
        border: Border.all(color: _mint.withValues(alpha: 0.35)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Container(
                width: 56,
                height: 56,
                alignment: Alignment.center,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: _mint.withValues(alpha: 0.14),
                  border: Border.all(color: _mint.withValues(alpha: 0.45)),
                ),
                child: const Icon(Icons.key_rounded, color: _mint, size: 28),
              ),
              const SizedBox(width: 14),
              const Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '로그인이 필요합니다',
                      style: TextStyle(
                        color: AppColors.ink,
                        fontSize: 18,
                        fontWeight: FontWeight.w900,
                      ),
                    ),
                    SizedBox(height: 4),
                    Text(
                      '지금은 게스트로 둘러보는 중입니다.',
                      style: TextStyle(color: AppColors.ink2, fontSize: 12),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 14),
          const Text(
            '머니 포인트·게임 칩·내 계정 정보는 로그인한 뒤에 볼 수 있습니다.',
            style: TextStyle(color: AppColors.ink2, fontSize: 12, height: 1.45),
          ),
          const SizedBox(height: 16),
          SizedBox(
            height: 50,
            child: FilledButton.icon(
              onPressed: _openLogin,
              style: FilledButton.styleFrom(
                backgroundColor: AppColors.primary,
                foregroundColor: Colors.white,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(14),
                ),
              ),
              icon: const Icon(Icons.key_rounded, size: 19),
              label: const Text(
                '로그인 / 회원가입',
                style: TextStyle(fontSize: 15, fontWeight: FontWeight.w900),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _infoCard({
    required IconData icon,
    required String title,
    required String body,
  }) {
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: _surface,
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: AppColors.ink.withValues(alpha: 0.09)),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, color: _mint),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  title,
                  style: const TextStyle(
                    color: AppColors.ink,
                    fontWeight: FontWeight.w800,
                  ),
                ),
                const SizedBox(height: 5),
                Text(
                  body,
                  style: const TextStyle(
                    color: AppColors.ink2,
                    fontSize: 12,
                    height: 1.45,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _musicCard(BackgroundMusicController? music) {
    final enabled = music?.enabled ?? false;
    final ready = music?.ready ?? false;
    return _actionTile(
      icon: enabled ? Icons.volume_up_rounded : Icons.volume_off_rounded,
      title: '클래식 배경음',
      subtitle: enabled ? '잔잔한 클래식 앰비언트 재생 중' : '배경음이 꺼져 있습니다.',
      trailing: Switch.adaptive(
        value: enabled,
        activeTrackColor: _gold,
        onChanged: ready ? music!.setEnabled : null,
      ),
      onTap: ready ? music!.toggle : null,
    );
  }

  Widget _actionTile({
    required IconData icon,
    required String title,
    required String subtitle,
    Widget? trailing,
    Color color = AppColors.ink,
    VoidCallback? onTap,
    Key? actionKey,
  }) {
    return Material(
      color: Colors.transparent,
      child: InkWell(
        key: actionKey,
        borderRadius: BorderRadius.circular(18),
        onTap: onTap,
        child: Ink(
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(
            color: _surface,
            borderRadius: BorderRadius.circular(18),
            border: Border.all(color: AppColors.ink.withValues(alpha: 0.09)),
          ),
          child: Row(
            children: [
              Container(
                width: 42,
                height: 42,
                alignment: Alignment.center,
                decoration: BoxDecoration(
                  color: color.withValues(alpha: 0.10),
                  borderRadius: BorderRadius.circular(13),
                ),
                child: Icon(icon, color: color),
              ),
              const SizedBox(width: 13),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      title,
                      style: const TextStyle(
                        color: AppColors.ink,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      subtitle,
                      style: const TextStyle(
                        color: AppColors.ink2,
                        fontSize: 12,
                      ),
                    ),
                  ],
                ),
              ),
              trailing ??
                  const Icon(
                    Icons.chevron_right_rounded,
                    color: AppColors.ink3,
                  ),
            ],
          ),
        ),
      ),
    );
  }
}

class _ProfileData {
  const _ProfileData({
    required this.nickname,
    required this.points,
    required this.level,
    required this.title,
    required this.badge,
    required this.nextLevelPoints,
  });

  const _ProfileData.empty()
    : nickname = '투자러',
      points = 0,
      level = 1,
      title = '새싹 개미',
      badge = '🌱',
      nextLevelPoints = 60;

  final String nickname;
  final int points;
  final int level;
  final String title;
  final String badge;
  final int? nextLevelPoints;

  factory _ProfileData.fromJson(Map<String, dynamic> json, String nickname) {
    return _ProfileData(
      nickname: nickname,
      points: (json['points'] as num?)?.toInt() ?? 0,
      level: (json['level'] as num?)?.toInt() ?? 1,
      title: json['title']?.toString() ?? '새싹 개미',
      badge: json['badge']?.toString() ?? '🌱',
      nextLevelPoints: (json['next_level_points'] as num?)?.toInt(),
    );
  }
}
