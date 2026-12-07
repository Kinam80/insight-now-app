// 아레나 전투 오디오 테스트 — 기기 오디오가 없는 환경(위젯 테스트/CI)에서도
// 예외 없이 동작하고, 음소거 설정이 기기에 저장되는지만 확인합니다.
//
// 실제 음원 파일의 존재·용량은 `arena_audio_assets_test.dart`에서 따로 봅니다.

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:insight_now_app/services/arena_audio.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues({});
  });

  test('음소거는 SharedPreferences에 저장되고 새 컨트롤러가 그대로 읽는다', () async {
    final audio = ArenaAudio(enabled: false);
    await audio.init();
    expect(audio.muted, isFalse);

    await audio.toggleMuted();
    expect(audio.muted, isTrue);

    final preferences = await SharedPreferences.getInstance();
    expect(preferences.getBool(ArenaAudio.mutedKey), isTrue);

    final restored = ArenaAudio(enabled: false);
    await restored.init();
    expect(restored.muted, isTrue);

    await restored.setMuted(false);
    expect(preferences.getBool(ArenaAudio.mutedKey), isFalse);
  });

  test('BGM·효과음 요청은 오디오 장치가 없어도 예외 없이 기록된다', () async {
    final audio = ArenaAudio(enabled: false);
    await audio.init();

    await audio.playBgm(ArenaBgm.boss);
    expect(audio.currentBgm, ArenaBgm.boss);
    expect(audio.bgmRequests, 1);

    await audio.playSfx(ArenaSfx.bossIntro);
    await audio.playHit(crit: true);
    await audio.playHit();
    expect(audio.sfxRequests, 3);
    expect(audio.lastSfx, ArenaSfx.hit);

    await audio.playResult('win');
    expect(audio.lastSfx, ArenaSfx.victory);
    await audio.playResult('lose');
    expect(audio.lastSfx, ArenaSfx.defeat);

    await audio.stopBgm();
    expect(audio.currentBgm, isNull);
  });

  test('무승부에는 승패 효과음을 내지 않는다', () async {
    final audio = ArenaAudio(enabled: false);
    await audio.init();
    await audio.playResult('draw');
    expect(audio.sfxRequests, 0);
  });

  test('BGM·효과음 파일이 에셋으로 실제 존재하고 용량이 가볍다', () {
    var total = 0;
    for (final bgm in ArenaBgm.values) {
      final file = File('assets/${bgm.asset}');
      expect(file.existsSync(), isTrue, reason: bgm.asset);
      final size = file.lengthSync();
      expect(size, greaterThan(1024), reason: bgm.asset);
      // 8초 루프가 400KB를 넘지 않게 유지합니다(앱 용량 보호).
      expect(size, lessThan(400 * 1024), reason: bgm.asset);
      total += size;
    }
    for (final sfx in ArenaSfx.values) {
      final file = File('assets/${sfx.asset}');
      expect(file.existsSync(), isTrue, reason: sfx.asset);
      expect(file.lengthSync(), greaterThan(512), reason: sfx.asset);
      total += file.lengthSync();
    }
    // 전체 오디오 합계 2MB 이하.
    expect(total, lessThan(2 * 1024 * 1024));
  });
}
