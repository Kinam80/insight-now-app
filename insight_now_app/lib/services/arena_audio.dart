import 'dart:io' show Platform;

import 'package:audioplayers/audioplayers.dart';
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// 전투 종류별 배경음악 — 아레나에서 한 번에 하나만 재생됩니다.
enum ArenaBgm {
  /// 경쾌한 일반 스테이지 · 연습(AI) 전투 BGM
  normal('audio/bgm_stage_normal.wav'),

  /// 10층마다 보스전의 긴박한 BGM
  boss('audio/bgm_stage_boss.wav'),

  /// 유저 PvP 대전 BGM
  pvp('audio/bgm_pvp.wav');

  const ArenaBgm(this.asset);

  /// `pubspec.yaml`에 `assets/audio/`로 등록된 경로(audioplayers는 `assets/` 접두사를 붙입니다).
  final String asset;
}

/// 타격음 · 효과음.
enum ArenaSfx {
  hit('audio/sfx_hit.wav'),
  crit('audio/sfx_crit.wav'),
  bossIntro('audio/sfx_boss_intro.wav'),
  victory('audio/sfx_victory.wav'),
  defeat('audio/sfx_defeat.wav');

  const ArenaSfx(this.asset);

  final String asset;
}

/// 아레나 전투 오디오 — BGM 루프 + 타격음/효과음 + 음소거 저장.
///
/// 원칙
/// - 음소거 토글은 `SharedPreferences`에 저장돼 앱을 다시 켜도 유지됩니다.
/// - 오디오 장치가 없는 환경(위젯 테스트 · 오디오 플러그인 미지원)에서도 **예외를
///   밖으로 던지지 않습니다**. 화면은 항상 소리 없이도 정상 동작합니다.
/// - 재생 실패는 조용히 무시하고, 어떤 BGM/효과음이 요청됐는지는 [playCount]로
///   남겨 테스트에서 확인할 수 있게 했습니다.
class ArenaAudio {
  ArenaAudio({bool? enabled}) : _enabled = enabled ?? _deviceAudioAvailable();

  /// 음소거 여부를 저장하는 키(설정 화면의 배경음악과 별개입니다).
  static const String mutedKey = 'arena_audio_muted';
  static const double bgmVolume = 0.32;
  static const double sfxVolume = 0.7;

  final bool _enabled;

  AudioPlayer? _bgmPlayer;
  AudioPlayer? _sfxPlayer;
  Future<void>? _initFuture;

  bool _muted = false;
  ArenaBgm? _currentBgm;
  int _bgmRequests = 0;
  int _sfxRequests = 0;
  ArenaSfx? _lastSfx;

  bool get muted => _muted;
  bool get enabled => _enabled;
  ArenaBgm? get currentBgm => _currentBgm;
  ArenaSfx? get lastSfx => _lastSfx;

  /// 요청 횟수(테스트·진단용). 실제 재생 여부와 무관하게 증가합니다.
  int get playCount => _bgmRequests + _sfxRequests;
  int get bgmRequests => _bgmRequests;
  int get sfxRequests => _sfxRequests;

  static bool _deviceAudioAvailable() {
    if (kIsWeb) return false;
    try {
      // 위젯 테스트(flutter test)는 오디오 플러그인이 없으므로 조용히 꺼 둡니다.
      if (Platform.environment.containsKey('FLUTTER_TEST')) return false;
    } catch (_) {
      return false;
    }
    return true;
  }

  Future<void> init() {
    return _initFuture ??= _readPreferences();
  }

  Future<void> _readPreferences() async {
    try {
      final preferences = await SharedPreferences.getInstance();
      _muted = preferences.getBool(mutedKey) ?? false;
    } catch (_) {
      _muted = false;
    }
  }

  Future<void> toggleMuted() => setMuted(!_muted);

  Future<void> setMuted(bool value) async {
    _muted = value;
    try {
      final preferences = await SharedPreferences.getInstance();
      await preferences.setBool(mutedKey, value);
    } catch (_) {
      // 저장에 실패해도 이번 실행 동안은 음소거 상태를 유지합니다.
    }
    if (value) {
      await stopBgm();
    }
  }

  /// 지정한 종류의 BGM을 루프로 재생합니다(같은 곡이 이미 흐르면 다시 시작하지 않음).
  Future<void> playBgm(ArenaBgm kind) async {
    _bgmRequests += 1;
    if (_currentBgm == kind && _bgmPlayer != null && !_muted) return;
    _currentBgm = kind;
    if (!_enabled || _muted) return;
    final player = _bgmPlayer ??= AudioPlayer();
    try {
      await player.setReleaseMode(ReleaseMode.loop);
      await player.setVolume(bgmVolume);
      await player.play(AssetSource(kind.asset));
    } catch (_) {
      // 무음 환경(테스트·플러그인 미지원)에서는 조용히 넘어갑니다.
    }
  }

  Future<void> stopBgm() async {
    _currentBgm = null;
    final player = _bgmPlayer;
    if (player == null) return;
    try {
      await player.stop();
    } catch (_) {
      // 이미 멈춘 경우도 있습니다.
    }
  }

  /// 한 번만 울리는 효과음(타격·치명타·보스 등장·승패).
  Future<void> playSfx(ArenaSfx kind) async {
    _sfxRequests += 1;
    _lastSfx = kind;
    if (!_enabled || _muted) return;
    final player = _sfxPlayer ??= AudioPlayer();
    try {
      await player.setReleaseMode(ReleaseMode.release);
      await player.setVolume(sfxVolume);
      await player.play(AssetSource(kind.asset));
    } catch (_) {
      // 무음 환경에서는 효과 없이 진행합니다.
    }
  }

  /// 전투 로그 한 줄에 맞는 타격음을 고릅니다(치명타는 다른 소리).
  Future<void> playHit({bool crit = false}) =>
      playSfx(crit ? ArenaSfx.crit : ArenaSfx.hit);

  /// 승패에 맞는 마무리 효과음.
  Future<void> playResult(String result) {
    switch (result) {
      case 'win':
        return playSfx(ArenaSfx.victory);
      case 'lose':
        return playSfx(ArenaSfx.defeat);
      default:
        return Future<void>.value();
    }
  }

  Future<void> dispose() async {
    await stopBgm();
    try {
      await _bgmPlayer?.dispose();
    } catch (_) {}
    try {
      await _sfxPlayer?.dispose();
    } catch (_) {}
    _bgmPlayer = null;
    _sfxPlayer = null;
  }
}
