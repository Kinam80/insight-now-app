import 'package:audioplayers/audioplayers.dart';
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'game_audio.dart';

/// 배경음(잔잔한 클래식) 재생 상태.
///
/// 오디오 장치가 없는 환경(위젯 테스트·웹 미리보기)에서도 앱이 멈추지 않도록
/// 플레이어는 **실제로 재생할 때** 만들고, 실패하면 조용히 끕니다.
///
/// 게임 화면에 들어가면 [duck]으로 잠시 멈추고, 게임을 나오면 [unduck]으로
/// 되돌립니다(게임 BGM과 겹치지 않게).
class BackgroundMusicController extends ChangeNotifier implements GameAmbient {
  static const _enabledKey = 'settings_background_music_enabled';
  static const _assetPath = 'audio/insight_now_classical_ambience.mp3';

  AudioPlayer? _player;
  bool _enabled = true;
  bool _ready = false;
  bool _isPlaying = false;

  bool get enabled => _enabled;
  bool get ready => _ready;
  bool get isPlaying => _isPlaying;

  /// 게임에 들어가기 전에 흐르고 있었는지(나올 때 그대로 되돌리기 위해).
  bool _duckedByGame = false;

  /// 게임 BGM이 시작되면 앰비언스를 잠시 멈춥니다.
  @override
  Future<void> duck() async {
    if (!_isPlaying) return;
    _duckedByGame = true;
    try {
      await _player?.stop();
    } catch (_) {
      // 오디오 장치가 없으면 무시합니다.
    }
    _isPlaying = false;
    notifyListeners();
  }

  /// 게임 화면을 나오면(그리고 음악이 켜져 있으면) 앰비언스를 다시 켭니다.
  @override
  Future<void> unduck() async {
    if (!_duckedByGame) return;
    _duckedByGame = false;
    if (_enabled) await _start();
  }

  BackgroundMusicController() {
    _initialize();
  }

  Future<void> _initialize() async {
    try {
      final preferences = await SharedPreferences.getInstance();
      _enabled = preferences.getBool(_enabledKey) ?? true;
    } catch (_) {
      _enabled = true;
    }
    _ready = true;
    notifyListeners();
    if (_enabled) {
      await _start();
    }
  }

  Future<void> toggle() => setEnabled(!_enabled);

  Future<void> setEnabled(bool value) async {
    _enabled = value;
    _duckedByGame = false;
    try {
      final preferences = await SharedPreferences.getInstance();
      await preferences.setBool(_enabledKey, value);
    } catch (_) {
      // 저장에 실패해도 이번 실행 동안의 설정은 유지합니다.
    }
    if (value) {
      await _start();
    } else {
      try {
        await _player?.stop();
      } catch (_) {
        // 오디오 장치가 없으면 무시합니다.
      }
      _isPlaying = false;
      notifyListeners();
    }
  }

  Future<void> _start() async {
    // 게임 화면에 머무는 동안에는 게임 BGM과 겹치지 않게 켜지 않습니다.
    if (_duckedByGame) return;
    try {
      final player = _player ??= AudioPlayer();
      await player.setReleaseMode(ReleaseMode.loop);
      await player.setVolume(0.16);
      await player.play(AssetSource(_assetPath));
      _isPlaying = true;
    } catch (_) {
      _isPlaying = false;
    }
    notifyListeners();
  }

  @override
  void dispose() {
    _player?.dispose();
    _player = null;
    super.dispose();
  }
}
