// 게임 소리 켜기/끄기 버튼 테스트 — 허브·아레나 어디서든 같은 설정을 씁니다.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:insight_now_app/services/game_audio.dart';
import 'package:insight_now_app/theme/app_theme.dart';
import 'package:insight_now_app/widgets/game_sound_button.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues({});
  });

  testWidgets('버튼을 누르면 음소거가 저장되고 아이콘이 바뀐다', (tester) async {
    final audio = GameAudio(enabled: false);
    await audio.init();

    await tester.pumpWidget(
      MaterialApp(
        theme: buildAppTheme(),
        home: Scaffold(
          backgroundColor: AppColors.surface,
          body: GameSoundButton(audio: audio),
        ),
      ),
    );

    expect(find.byIcon(Icons.volume_up_rounded), findsOneWidget);

    await tester.tap(find.byKey(const Key('game-sound-toggle')));
    await tester.pump();

    expect(audio.muted, isTrue);
    expect(find.byIcon(Icons.volume_off_rounded), findsOneWidget);
    final preferences = await SharedPreferences.getInstance();
    expect(preferences.getBool(GameAudio.mutedKey), isTrue);

    await tester.tap(find.byKey(const Key('game-sound-toggle')));
    await tester.pump();

    expect(audio.muted, isFalse);
    expect(find.byIcon(Icons.volume_up_rounded), findsOneWidget);
    // 소리를 켤 때는 확인음이 한 번 납니다.
    expect(audio.lastSfx, GameSfx.uiSelect);
  });

  testWidgets('음소거 중에는 효과음 요청이 기록만 되고 재생되지 않는다', (tester) async {
    final audio = GameAudio(enabled: false);
    await audio.init();
    await audio.setMuted(true);

    await audio.playSfx(GameSfx.jackpot);
    expect(audio.lastSfx, GameSfx.jackpot);
    expect(audio.currentBgm, isNull);
  });
}
