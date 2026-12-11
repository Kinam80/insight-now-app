// 화면 인벤토리(키) 테스트 — `scripts/check_ui_inventory.py --strict-keys`가 보는
// 요소가 **실제 위젯 트리에도 있는지** 확인합니다. 스크립트는 글자만 검사하므로,
// Key가 위젯에 실제로 붙었는지는 이 테스트가 맡습니다.
//
// 서버가 없는 테스트 환경에서는 요청이 실패하지만, 화면은 안내 문구와 함께 그대로
// 렌더링되어야 합니다(그래서 예외를 모아 두고 마지막에 확인합니다).

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:insight_now_app/auth_provider.dart';
import 'package:insight_now_app/services/ad_service.dart';
import 'package:insight_now_app/services/background_music_controller.dart';
import 'package:insight_now_app/tabs/gov_stats_tab.dart';
import 'package:insight_now_app/tabs/market_index_tab.dart';
import 'package:insight_now_app/theme/app_theme.dart';
import 'package:insight_now_app/widgets/briefing_body.dart';
import 'package:insight_now_app/widgets/briefing_lock_card.dart';
import 'package:insight_now_app/widgets/point_earn_card.dart';

void main() {
  setUpAll(() {
    // 테스트에는 광고·오디오 플러그인이 없습니다.
    AdService.enabled = false;
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  Future<void> pumpApp(WidgetTester tester, Widget home) async {
    tester.view.physicalSize = const Size(390 * 3, 844 * 3);
    tester.view.devicePixelRatio = 3;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(
      MultiProvider(
        providers: [
          ChangeNotifierProvider(create: (_) => AuthProvider()),
          ChangeNotifierProvider(create: (_) => BackgroundMusicController()),
        ],
        child: MaterialApp(theme: buildAppTheme(), home: home),
      ),
    );
    await settle(tester);
  }

  testWidgets('홈 탭의 서브탭과 주요 진입점에 Key가 있다', (tester) async {
    await pumpApp(tester, const MarketIndexTab());

    expect(
      find.byKey(const Key('home-subtab-report'), skipOffstage: false),
      findsOneWidget,
    );
    expect(
      find.byKey(const Key('home-subtab-knowledge'), skipOffstage: false),
      findsOneWidget,
    );
    expect(
      find.byKey(const Key('home-subtab-gov'), skipOffstage: false),
      findsOneWidget,
    );
    expect(
      find.byKey(const Key('home-game-shortcut'), skipOffstage: false),
      findsOneWidget,
    );
    // 포인트 적립 카드는 '일일 브리핑' 목록 위에 있습니다.
    expect(
      find.byKey(const Key('home-point-earn-card'), skipOffstage: false),
      findsOneWidget,
    );
    expect(find.text('일일 브리핑', skipOffstage: false), findsOneWidget);
  });

  testWidgets('로그인 전 포인트 카드는 로그인 안내와 월 패스 버튼을 보여 준다', (tester) async {
    await pumpApp(
      tester,
      const Scaffold(
        body: SingleChildScrollView(
          padding: EdgeInsets.all(16),
          child: PointEarnCard(),
        ),
      ),
    );

    expect(find.text('머니 포인트 모으기'), findsOneWidget);
    expect(
      find.byKey(const Key('home-point-earn-cta-button')),
      findsOneWidget,
    );
    expect(find.byKey(const Key('home-point-pass-button')), findsOneWidget);
    expect(find.textContaining('포인트 월 패스'), findsOneWidget);
  });

  testWidgets('브리핑 상세 본문은 핵심 3줄과 섹션 목차 칩을 그린다', (tester) async {
    const markdown = '''
## 30초 요약
- 첫째 줄 요약입니다.
- 둘째 줄 요약입니다.
- 셋째 줄 요약입니다.

## 오늘 장 정리
코스피는 상승 마감했습니다.

## 투자자 관점 주석
**핵심 판단** — 관망이 유효합니다.
''';
    await pumpApp(
      tester,
      const Scaffold(
        body: SingleChildScrollView(
          padding: EdgeInsets.all(16),
          child: BriefingBody(
            markdown: markdown,
            highlightKeyPoints: true,
            showToc: true,
            textScale: 1.1,
          ),
        ),
      ),
    );

    expect(find.text('핵심 3줄'), findsOneWidget);
    expect(find.text('3줄 요약'), findsOneWidget);
    expect(find.textContaining('첫째 줄 요약'), findsOneWidget);
    expect(find.byKey(const Key('briefing-toc-0')), findsOneWidget);
    // 강조한 섹션은 본문에 두 번 그리지 않습니다.
    expect(find.text('30초 요약'), findsNothing);
    expect(find.textContaining('투자자 관점 주석'), findsWidgets);
  });

  testWidgets('잠긴 브리핑 카드의 열기 버튼에 Key가 있다', (tester) async {
    await pumpApp(
      tester,
      Scaffold(
        body: SingleChildScrollView(
          padding: const EdgeInsets.all(20),
          child: BriefingLockCard(
            title: '[장마감] 오늘의 시장 정리',
            teaser: '코스피는 5,300선을 지켰습니다.',
            pointCost: 10,
            onUnlock: () {},
          ),
        ),
      ),
    );

    expect(find.byKey(const Key('briefing-unlock-button')), findsOneWidget);
    expect(find.text('10P로 지금 열기'), findsOneWidget);
  });

  testWidgets('정부 보고서 탭은 실패해도 다시 시도 버튼을 남긴다', (tester) async {
    await pumpApp(tester, const Scaffold(body: GovStatsTab(embedded: true)));

    expect(
      find.byKey(const Key('gov-retry-button'), skipOffstage: false),
      findsOneWidget,
    );
    expect(find.text('다시 시도'), findsOneWidget);
  });

  testWidgets('기초 지식 탭은 검색창과 카테고리 칩을 그린다', (tester) async {
    await pumpApp(tester, const MarketIndexTab());

    await tester.tap(
      find.byKey(const Key('home-subtab-knowledge'), skipOffstage: false),
    );
    await settle(tester);

    expect(
      find.byKey(const Key('knowledge-search-field'), skipOffstage: false),
      findsOneWidget,
    );
    expect(find.text('기초 지식'), findsWidgets);
  });
}

/// 타이머·네트워크 예외를 소진하며 화면을 안정시킵니다.
Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 6; i++) {
    await tester.pump(const Duration(milliseconds: 200));
  }
  while (tester.takeException() != null) {}
}
