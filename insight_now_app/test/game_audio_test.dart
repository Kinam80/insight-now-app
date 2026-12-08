// 게임 오디오 테스트 — 기기 오디오가 없는 환경(위젯 테스트/CI)에서도 예외 없이
// 동작하고, 음소거 저장 · 생명주기 정지 · 음원 파일(CC0)이 실제로 번들되는지를 봅니다.

import 'dart:io';

import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:insight_now_app/services/game_audio.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues({});
  });

  test('음소거는 SharedPreferences에 저장되고 새 컨트롤러가 그대로 읽는다', () async {
    final audio = GameAudio(enabled: false);
    await audio.init();
    expect(audio.muted, isFalse);

    await audio.toggleMuted();
    expect(audio.muted, isTrue);

    final preferences = await SharedPreferences.getInstance();
    expect(preferences.getBool(GameAudio.mutedKey), isTrue);

    final restored = GameAudio(enabled: false);
    await restored.init();
    expect(restored.muted, isTrue);

    await restored.setMuted(false);
    expect(preferences.getBool(GameAudio.mutedKey), isFalse);
  });

  test('예전 아레나 음소거 설정을 이어받는다', () async {
    SharedPreferences.setMockInitialValues({GameAudio.legacyMutedKey: true});
    final audio = GameAudio(enabled: false);
    await audio.init();
    expect(audio.muted, isTrue);
  });

  test('BGM·효과음 요청은 오디오 장치가 없어도 예외 없이 기록된다', () async {
    final audio = GameAudio(enabled: false);
    await audio.init();

    await audio.playBgm(GameBgm.arenaBoss);
    expect(audio.currentBgm, GameBgm.arenaBoss);
    expect(audio.bgmRequests, 1);

    await audio.playSfx(GameSfx.bossIntro);
    await audio.playHit(crit: true);
    await audio.playHit();
    expect(audio.sfxRequests, 3);
    expect(audio.lastSfx, GameSfx.hit);

    await audio.playResult('win');
    expect(audio.lastSfx, GameSfx.victory);
    await audio.playResult('lose');
    expect(audio.lastSfx, GameSfx.defeat);

    await audio.stopBgm();
    expect(audio.currentBgm, isNull);
  });

  test('무승부에는 승패 효과음을 내지 않는다', () async {
    final audio = GameAudio(enabled: false);
    await audio.init();
    await audio.playResult('draw');
    expect(audio.sfxRequests, 0);
  });

  test('정산음은 이김=코인, 짐=짧은 실패음, 잭팟=팡파레', () async {
    final audio = GameAudio(enabled: false);
    await audio.init();

    await audio.playSettle(120);
    expect(audio.lastSfx, GameSfx.coin);

    await audio.playSettle(-10);
    expect(audio.lastSfx, GameSfx.lose);

    await audio.playSettle(500, jackpot: true);
    expect(audio.lastSfx, GameSfx.jackpot);
  });

  test('음소거 중에는 BGM 요청도 재생하지 않고, 해제하면 화면 장면을 이어서 튼다', () async {
    final audio = GameAudio(enabled: false);
    await audio.init();
    await audio.setMuted(true);

    await audio.playBgm(GameBgm.arcade);
    // 장면은 기억하되(되돌아왔을 때 이어 틀기 위해) 실제 재생은 하지 않습니다.
    expect(audio.pendingBgm, GameBgm.arcade);
    expect(audio.currentBgm, isNull);

    await audio.setMuted(false);
    expect(audio.currentBgm, GameBgm.arcade);
  });

  test('앱이 백그라운드로 가면 BGM을 멈추고, 돌아오면 같은 장면을 다시 튼다', () async {
    final audio = GameAudio(enabled: false);
    await audio.init();
    await audio.playBgm(GameBgm.arcade);
    expect(audio.currentBgm, GameBgm.arcade);

    audio.didChangeAppLifecycleState(AppLifecycleState.paused);
    expect(audio.currentBgm, isNull);
    expect(audio.pendingBgm, GameBgm.arcade);

    audio.didChangeAppLifecycleState(AppLifecycleState.resumed);
    expect(audio.currentBgm, GameBgm.arcade);

    await audio.stopBgm();
    expect(audio.pendingBgm, isNull);
  });

  test('BGM·효과음 파일이 에셋으로 실제 존재하고, MP3로 가볍게 들어 있다', () {
    var total = 0;
    for (final bgm in GameBgm.values) {
      final file = File('assets/${bgm.asset}');
      expect(file.existsSync(), isTrue, reason: bgm.asset);
      expect(bgm.asset.endsWith('.mp3'), isTrue, reason: bgm.asset);
      final size = file.lengthSync();
      expect(size, greaterThan(64 * 1024), reason: bgm.asset);
      // 루프 한 곡은 1.5MB를 넘지 않게 유지합니다(앱 용량 보호).
      expect(size, lessThan(1536 * 1024), reason: bgm.asset);
      total += size;
    }
    for (final sfx in GameSfx.values) {
      final file = File('assets/${sfx.asset}');
      expect(file.existsSync(), isTrue, reason: sfx.asset);
      expect(sfx.asset.endsWith('.mp3'), isTrue, reason: sfx.asset);
      expect(file.lengthSync(), greaterThan(512), reason: sfx.asset);
      total += file.lengthSync();
    }
    // 전체 게임 오디오 합계 4MB 이하(공통 앰비언스는 따로 셉니다).
    expect(total, lessThan(4 * 1024 * 1024));
    // 출처·라이선스(CC0) 기록이 함께 들어 있어야 합니다.
    expect(File('assets/audio/CREDITS.md').existsSync(), isTrue);
  });
}
