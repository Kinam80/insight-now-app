import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:insight_now_app/auth_provider.dart';
import 'package:insight_now_app/navigation.dart';
import 'package:insight_now_app/services/ad_service.dart';
import 'package:insight_now_app/services/background_music_controller.dart';
import 'package:insight_now_app/services/game_audio.dart';
import 'package:insight_now_app/tabs/games_tab.dart';
import 'package:insight_now_app/tabs/market_index_tab.dart';
import 'package:insight_now_app/theme/app_theme.dart';

void main() {
  setUpAll(() {
    // 테스트에는 광고·오디오 플러그인이 없습니다.
    AdService.enabled = false;
    SharedPreferences.setMockInitialValues(<String, Object>{
      'settings_background_music_enabled': false,
    });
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
    await _settle(tester);
  }

  testWidgets('하단 가운데 게임 버튼으로 한 번에 게임 화면에 들어간다', (tester) async {
    await pumpApp(tester, const MainNavigationScreen());

    // 탭 구성: 지수 · 뉴스 · (가운데 게임) · 머니톡 · ETF · 내 정보
    expect(find.text('지수'), findsOneWidget);
    expect(find.text('뉴스'), findsOneWidget);
    expect(find.text('머니톡'), findsOneWidget);
    expect(find.text('ETF'), findsOneWidget);
    expect(find.text('내 정보'), findsOneWidget);
    expect(find.byKey(const Key('nav-game-center')), findsOneWidget);

    // 처음에는 홈(지수) 탭이 보인다.
    expect(find.byType(MarketIndexTab), findsOneWidget);

    await tester.tap(find.byKey(const Key('nav-game-center')));
    await _settle(tester);

    // 한 번의 탭으로 게임 탭이 앞에 나온다.
    final gamesIndex = tester
        .widget<IndexedStack>(find.byType(IndexedStack))
        .index;
    expect(gamesIndex, 2);
    expect(find.byType(GamesTab), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('홈 화면에 게임 바로가기 카드가 있다', (tester) async {
    await pumpApp(tester, const MarketIndexTab());

    expect(
      find.byKey(const Key('home-game-shortcut'), skipOffstage: false),
      findsOneWidget,
    );
    expect(find.text('게임 아케이드'), findsOneWidget);
    expect(find.text('입장'), findsOneWidget);
  });

  testWidgets('홈의 게임 바로가기를 누르면 게임 허브로 이동한다', (tester) async {
    await pumpApp(tester, const MarketIndexTab());

    await tester.tap(find.byKey(const Key('home-game-shortcut')));
    await _settle(tester);

    expect(find.byType(GamesTab), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('게임 탭은 로그인 전에도 게임 목록을 보여 준다', (tester) async {
    await pumpApp(tester, const GamesTab());

    expect(find.text('게임 아케이드'), findsOneWidget);
    expect(find.textContaining('로그인하면 게임 칩'), findsOneWidget);
    expect(find.textContaining('캐릭터 아레나'), findsWidgets);
  });

  testWidgets('머니톡 탭에는 게임으로 들어가는 카드가 남아 있지 않다', (tester) async {
    await pumpApp(tester, const MainNavigationScreen());

    await tester.tap(find.byKey(const Key('nav-3')));
    await _settle(tester);

    final stack = tester.widget<IndexedStack>(find.byType(IndexedStack));
    expect(stack.index, 3);
    // 게임 진입은 하단 가운데 버튼과 홈 바로가기 두 곳뿐입니다.
    expect(find.text('머니 칩 · 아케이드 & 블랙잭'), findsNothing);
    expect(find.textContaining('캐릭터 아레나'), findsNothing);
    expect(find.textContaining('아케이드'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('게임 배경음은 앱 시작이 아니라 게임 탭에 들어올 때만 흐른다', (tester) async {
    final audio = GameAudio.instance;
    await audio.init();
    await audio.stopBgm();

    await pumpApp(tester, const MainNavigationScreen());
    // 앱을 켜자마자(지수 탭) 게임 음악이 저절로 흐르면 안 됩니다.
    expect(audio.currentBgm, isNull);

    await tester.tap(find.byKey(const Key('nav-game-center')));
    await _settle(tester);
    expect(audio.currentBgm, GameBgm.arcade);

    // 다른 탭으로 나가면 깔끔히 멈춥니다.
    await tester.tap(find.byKey(const Key('nav-1')));
    await _settle(tester);
    expect(audio.currentBgm, isNull);
    expect(audio.pendingBgm, isNull);
  });
}

Future<void> _settle(WidgetTester tester) async {
  for (var i = 0; i < 5; i++) {
    await tester.pump(const Duration(milliseconds: 200));
  }
  while (tester.takeException() != null) {}
}
