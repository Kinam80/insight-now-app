import 'package:audioplayers/audioplayers.dart';
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// 배경음(잔잔한 클래식) 재생 상태.
///
/// 오디오 장치가 없는 환경(위젯 테스트·웹 미리보기)에서도 앱이 멈추지 않도록
/// 플레이어는 **실제로 재생할 때** 만들고, 실패하면 조용히 끕니다.
class BackgroundMusicController extends ChangeNotifier {
  static const _enabledKey = 'settings_background_music_enabled';
  static const _assetPath = 'audio/insight_now_classical_ambience.mp3';

  AudioPlayer? _player;
  bool _enabled = true;
  bool _ready = false;
  bool _isPlaying = false;

  bool get enabled => _enabled;
  bool get ready => _ready;
  bool get isPlaying => _isPlaying;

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
