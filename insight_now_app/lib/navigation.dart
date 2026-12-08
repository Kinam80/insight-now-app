import 'dart:async';

import 'package:flutter/material.dart';

import 'screens/my_page_screen.dart';
import 'services/game_audio.dart';
import 'tabs/community_tab.dart';
import 'tabs/etf_tab.dart';
import 'tabs/games_tab.dart';
import 'tabs/market_index_tab.dart';
import 'tabs/news_tab.dart';
import 'theme/app_theme.dart';

/// 하단 탭 구성.
///
/// - 가운데 큰 버튼은 **게임(아케이드)** 입니다. 예전에는 머니톡 안의 카드까지
///   세 번 눌러야 게임에 닿았는데, 이제는 어느 화면에서든 한 번에 들어갑니다.
/// - 정부 경제보고서(지표)는 홈 탭의 세 번째 서브 탭으로 옮겨 하단 메뉴를 6칸으로
///   유지했습니다.
class MainNavigationScreen extends StatefulWidget {
  const MainNavigationScreen({super.key});

  @override
  State<MainNavigationScreen> createState() => _MainNavigationScreenState();
}

class _MainNavigationScreenState extends State<MainNavigationScreen> {
  static const _centerGap = 84.0;
  static const _gameTabIndex = 2;

  int _selectedIndex = 0;

  late final List<Widget> _screens = [
    MarketIndexTab(onOpenGames: () => _select(_gameTabIndex)),
    const NewsTab(),
    const GamesTab(),
    const CommunityTab(),
    const EtfTab(),
    const MyPageScreen(),
  ];

  void _select(int index) {
    setState(() => _selectedIndex = index);
    // 게임 소리는 '게임' 탭에 들어왔을 때만 흐릅니다(앱을 켜자마자 자동 재생 금지).
    // 다른 탭으로 나가면 깔끔하게 멈추고, 앱 공통 배경음은 다시 켜집니다.
    final audio = GameAudio.instance;
    unawaited(
      index == _gameTabIndex
          ? audio.playBgm(GameBgm.arcade)
          : audio.stopBgm(),
    );
    if (index == _gameTabIndex) {
      unawaited(audio.playSfx(GameSfx.uiClick));
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: IndexedStack(index: _selectedIndex, children: _screens),
      bottomNavigationBar: SafeArea(
        top: false,
        child: Container(
          decoration: const BoxDecoration(
            color: AppColors.surface,
            border: Border(top: BorderSide(color: AppColors.border)),
            boxShadow: [
              BoxShadow(
                color: AppColors.shadow,
                blurRadius: 18,
                offset: Offset(0, -4),
              ),
            ],
          ),
          child: SizedBox(
            height: 80,
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Expanded(
                  child: Row(
                    children: [
                      Expanded(
                        child: _navItem(0, Icons.analytics_rounded, '지수'),
                      ),
                      Expanded(
                        child: _navItem(1, Icons.newspaper_rounded, '뉴스'),
                      ),
                    ],
                  ),
                ),
                _gameButton(),
                Expanded(
                  child: Row(
                    children: [
                      Expanded(child: _navItem(3, Icons.forum_rounded, '머니톡')),
                      Expanded(
                        child: _navItem(4, Icons.pie_chart_rounded, 'ETF'),
                      ),
                      Expanded(
                        child: _navItem(5, Icons.person_rounded, '내 정보'),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  /// 가운데 게임 버튼 — 앱 어디서든 한 번에 아케이드로.
  ///
  /// 아래 메뉴 줄에서 위로 살짝 띄워 눈에 띄게 하되, 레이아웃을 밀지 않도록
  /// Transform으로만 올립니다(다른 메뉴가 잘리지 않습니다).
  Widget _gameButton() {
    final selected = _selectedIndex == _gameTabIndex;
    return SizedBox(
      width: _centerGap,
      child: Transform.translate(
        offset: const Offset(0, -16),
        child: GestureDetector(
          key: const Key('nav-game-center'),
          behavior: HitTestBehavior.opaque,
          onTap: () => _select(_gameTabIndex),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              AnimatedContainer(
                duration: const Duration(milliseconds: 180),
                width: 58,
                height: 58,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: selected ? AppColors.primary : AppColors.surface,
                  border: Border.all(
                    color: selected
                        ? AppColors.primary
                        : AppColors.borderStrong,
                    width: selected ? 3 : 2,
                  ),
                  boxShadow: [
                    BoxShadow(
                      color: AppColors.primary.withValues(
                        alpha: selected ? 0.35 : 0.18,
                      ),
                      blurRadius: 18,
                      spreadRadius: 1,
                      offset: const Offset(0, 6),
                    ),
                  ],
                ),
                child: Icon(
                  Icons.sports_esports_rounded,
                  color: selected ? Colors.white : AppColors.primary,
                  size: 28,
                ),
              ),
              const SizedBox(height: 2),
              Text(
                '게임',
                style: TextStyle(
                  color: selected ? AppColors.primary : AppColors.ink3,
                  fontSize: 10,
                  fontWeight: selected ? FontWeight.w900 : FontWeight.w700,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _navItem(int index, IconData icon, String label) {
    final selected = _selectedIndex == index;
    return InkWell(
      key: Key('nav-$index'),
      borderRadius: BorderRadius.circular(12),
      onTap: () => _select(index),
      child: Padding(
        padding: const EdgeInsets.only(top: 15, bottom: 7),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 3),
              decoration: BoxDecoration(
                color: selected ? AppColors.primarySoft : Colors.transparent,
                borderRadius: BorderRadius.circular(10),
              ),
              child: Icon(
                icon,
                color: selected ? AppColors.primary : AppColors.ink3,
                size: 22,
              ),
            ),
            const SizedBox(height: 3),
            Text(
              label,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                color: selected ? AppColors.primary : AppColors.ink3,
                fontSize: 10,
                fontWeight: selected ? FontWeight.w900 : FontWeight.w600,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
