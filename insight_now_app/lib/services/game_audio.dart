import 'dart:io' show Platform;

import 'package:audioplayers/audioplayers.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// 게임 배경음악 — 한 번에 하나만 재생됩니다.
///
/// 음원은 모두 CC0(퍼블릭 도메인) 실사 녹음/작곡 에셋이고
/// (출처: `assets/audio/CREDITS.md`), 앱 용량을 위해 96kbps MP3로 넣었습니다.
enum GameBgm {
  /// 게임 허브 + 슬롯·드랍볼·러닝·블랙잭·하이로우·홀짝·주사위 공통(경쾌한 아케이드)
  arcade('audio/bgm/bgm_arcade.mp3'),

  /// 아레나 일반 스테이지 · AI 대전
  arenaStage('audio/bgm/bgm_arena_stage.mp3'),

  /// 10층마다 보스전
  arenaBoss('audio/bgm/bgm_arena_boss.mp3'),

  /// 유저 PvP 대전
  arenaPvp('audio/bgm/bgm_arena_pvp.mp3');

  const GameBgm(this.asset);

  /// `pubspec.yaml`에 `assets/audio/`로 등록된 경로(audioplayers가 `assets/` 접두사를 붙입니다).
  final String asset;
}

/// 게임 효과음 — 게임별 동작에 하나씩 붙습니다.
enum GameSfx {
  /// 화면 이동·카드 선택 등 기본 탭
  uiClick('audio/sfx/sfx_ui_click.mp3'),

  /// 목록에서 게임/항목 선택
  uiSelect('audio/sfx/sfx_ui_select.mp3'),

  /// 베팅·칩 걸기
  chipBet('audio/sfx/sfx_chip_bet.mp3'),

  /// 카드 한 장 배분
  cardDeal('audio/sfx/sfx_card_deal.mp3'),

  /// 카드 뒤집기(하이로우·블랙잭 히트)
  cardFlip('audio/sfx/sfx_card_flip.mp3'),

  /// 카드 섞기(블랙잭 새 판)
  cardShuffle('audio/sfx/sfx_card_shuffle.mp3'),

  /// 주사위 굴리기 시작
  diceRoll('audio/sfx/sfx_dice_roll.mp3'),

  /// 주사위 던지기(홀짝·주사위 대전)
  diceThrow('audio/sfx/sfx_dice_throw.mp3'),

  /// 슬롯 릴 회전
  reelSpin('audio/sfx/sfx_reel_spin.mp3'),

  /// 슬롯 릴 한 칸 멈춤
  reelStop('audio/sfx/sfx_reel_stop.mp3'),

  /// 드랍볼 낙하 시작
  ballDrop('audio/sfx/sfx_ball_drop.mp3'),

  /// 드랍볼 핀에 부딪히는 소리
  ballBounce('audio/sfx/sfx_ball_bounce.mp3'),

  /// 룰렛·숫자 눈금 틱
  rouletteTick('audio/sfx/sfx_roulette_tick.mp3'),

  /// 칩 회수·보상 코인
  coin('audio/sfx/sfx_coin.mp3'),

  /// 러닝 정산(상자 열고 환전)
  cashout('audio/sfx/sfx_cashout.mp3'),

  /// 러닝 출발
  runStart('audio/sfx/sfx_run_start.mp3'),

  /// 러닝 발걸음
  footstep('audio/sfx/sfx_footstep.mp3'),

  /// 칩 부족·잘못된 입력
  error('audio/sfx/sfx_error.mp3'),

  /// 한 판 졌을 때의 짧은 틀린 소리(긴 패배 징글과 다름)
  lose('audio/sfx/sfx_lose.mp3'),

  /// 아레나 일반 타격
  hit('audio/sfx/sfx_hit.mp3'),

  /// 아레나 치명타
  crit('audio/sfx/sfx_crit.mp3'),

  /// 보스 등장
  bossIntro('audio/sfx/sfx_boss_intro.mp3'),

  /// 승리 징글
  victory('audio/sfx/sfx_victory.mp3'),

  /// 패배 징글
  defeat('audio/sfx/sfx_defeat.mp3'),

  /// 잭팟·대박 당첨 팡파레
  jackpot('audio/sfx/sfx_jackpot.mp3');

  const GameSfx(this.asset);

  final String asset;

  /// 소리마다 크기가 달라서(징글은 길고 큼) 재생 볼륨을 따로 둡니다.
  double get volume => switch (this) {
    GameSfx.victory || GameSfx.jackpot => 0.62,
    GameSfx.defeat => 0.55,
    GameSfx.cardShuffle || GameSfx.diceRoll => 0.5,
    GameSfx.rouletteTick || GameSfx.reelStop || GameSfx.footstep => 0.45,
    _ => 0.7,
  };
}

/// 게임 화면 밖(앱 공통)에서 흐르는 배경음. 게임 소리가 켜지면 잠시 멈춥니다.
abstract interface class GameAmbient {
  /// 게임 BGM이 시작될 때 — 겹치지 않게 멈춰 둡니다.
  Future<void> duck();

  /// 게임 화면을 나갔을 때 — 원래대로 되돌립니다.
  Future<void> unduck();
}

/// 앱 전체 게임 오디오 — BGM 루프 + 효과음 + 음소거 저장 + 생명주기 처리.
///
/// 원칙
/// - 음소거 토글은 `SharedPreferences`에 저장돼 앱을 다시 켜도 유지됩니다.
/// - 앱을 켜자마자 BGM을 틀지 않습니다. [playBgm]으로 화면(장면)이 들어왔을 때만
///   재생되고, [stopBgm]·[setMuted]·앱 백그라운드 진입에서 곧바로 멈춥니다.
/// - 오디오 장치가 없는 환경(위젯 테스트 · 오디오 플러그인 미지원)에서도 **예외를
///   밖으로 던지지 않습니다**. 화면은 항상 소리 없이도 정상 동작합니다.
/// - 재생 실패는 조용히 무시하고, 어떤 BGM/효과음이 요청됐는지는 [currentBgm]·
///   [lastSfx]·[playCount]로 남겨 테스트에서 확인할 수 있게 했습니다.
class GameAudio extends ChangeNotifier with WidgetsBindingObserver {
  GameAudio({bool? enabled}) : _enabled = enabled ?? _deviceAudioAvailable() {
    if (_enabled) {
      try {
        WidgetsBinding.instance.addObserver(this);
        _observing = true;
      } catch (_) {
        // 바인딩이 없는 순수 단위 테스트에서는 관찰자 없이 동작합니다.
      }
    }
  }

  /// 앱에서 쓰는 단 하나의 인스턴스(허브·아레나·미니게임이 같은 음소거 상태를 공유).
  static final GameAudio instance = GameAudio();

  /// 음소거 여부를 저장하는 키(설정 화면의 배경음악과 별개입니다).
  static const String mutedKey = 'game_audio_muted';

  /// 예전 아레나 전용 키 — 저장된 값이 있으면 그대로 이어받습니다.
  static const String legacyMutedKey = 'arena_audio_muted';

  static const double bgmVolume = 0.38;
  static const double sfxVolume = 0.75;

  /// 동시에 겹쳐 울릴 수 있는 효과음 수(연타·콤보 대비).
  static const int _sfxVoices = 3;

  final bool _enabled;
  bool _observing = false;

  AudioPlayer? _bgmPlayer;
  final List<AudioPlayer> _sfxPlayers = <AudioPlayer>[];
  int _sfxVoice = 0;
  Future<void>? _initFuture;

  bool _muted = false;
  GameBgm? _currentBgm;

  /// 백그라운드 진입 전에 흐르던 장면. 복귀하면 이 장면을 다시 켭니다.
  GameBgm? _pendingBgm;

  GameAmbient? _ambient;
  bool _ambientDucked = false;

  int _bgmRequests = 0;
  int _sfxRequests = 0;
  GameSfx? _lastSfx;

  bool get muted => _muted;
  bool get enabled => _enabled;
  GameBgm? get currentBgm => _currentBgm;
  GameSfx? get lastSfx => _lastSfx;

  /// 화면이 살아 있는 동안(백그라운드 정지 전) 흐르던 장면.
  GameBgm? get pendingBgm => _pendingBgm;

  /// 요청 횟수(테스트·진단용). 실제 재생 여부와 무관하게 증가합니다.
  int get playCount => _bgmRequests + _sfxRequests;
  int get bgmRequests => _bgmRequests;
  int get sfxRequests => _sfxRequests;

  static bool _deviceAudioAvailable() {
    // 웹 미리보기에서도 게임 소리를 냅니다 — audioplayers의 웹 구현이 있고,
    // 브라우저 정책상 첫 터치(게임 탭 진입)·재생 버튼 뒤에 소리가 납니다.
    // 재생 실패는 아래 playBgm/playSfx의 try/catch가 조용히 삼킵니다.
    if (kIsWeb) return true;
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
      _muted =
          preferences.getBool(mutedKey) ??
          preferences.getBool(legacyMutedKey) ??
          false;
    } catch (_) {
      _muted = false;
    }
  }

  /// 앱 공통 배경음(클래식 앰비언스). 게임 소리와 겹치지 않게 연결합니다.
  void attachAmbient(GameAmbient? ambient) => _ambient = ambient;

  Future<void> toggleMuted() => setMuted(!_muted);

  Future<void> setMuted(bool value) async {
    if (_muted == value) return;
    _muted = value;
    try {
      final preferences = await SharedPreferences.getInstance();
      await preferences.setBool(mutedKey, value);
    } catch (_) {
      // 저장에 실패해도 이번 실행 동안은 음소거 상태를 유지합니다.
    }
    if (value) {
      await _stopPlayer();
      await _restoreAmbient();
    } else {
      // 음소거를 풀면, 화면에 들어와 있던 장면이라면 다시 흐르게 합니다.
      final scene = _pendingBgm;
      if (scene != null) await playBgm(scene);
    }
    notifyListeners();
  }

  /// 지정한 장면(종류)의 BGM을 루프로 재생합니다(같은 곡이 이미 흐르면 그대로).
  ///
  /// 음소거 상태에서는 재생하지 않고 장면만 기억합니다 — 음소거를 풀거나
  /// 앱으로 돌아왔을 때 그 장면부터 다시 흐르게 하기 위해서입니다.
  Future<void> playBgm(GameBgm kind) async {
    _bgmRequests += 1;
    _pendingBgm = kind;
    if (_muted) {
      _currentBgm = null;
      return;
    }
    if (_currentBgm == kind && _bgmPlayer != null) return;
    _currentBgm = kind;
    if (!_enabled) return;
    await _duckAmbient();
    final player = _bgmPlayer ??= AudioPlayer(playerId: 'game_bgm');
    try {
      await player.setReleaseMode(ReleaseMode.loop);
      await player.setVolume(bgmVolume);
      await player.play(AssetSource(kind.asset));
    } catch (_) {
      // 무음 환경(테스트·플러그인 미지원)에서는 조용히 넘어갑니다.
    }
  }

  /// BGM을 멈춥니다(다음에 [playBgm]을 부르면 다시 시작).
  Future<void> stopBgm() async {
    _pendingBgm = null;
    _currentBgm = null;
    await _stopPlayer();
    await _restoreAmbient();
  }

  Future<void> _stopPlayer() async {
    final player = _bgmPlayer;
    if (player == null) return;
    try {
      await player.stop();
    } catch (_) {
      // 이미 멈춘 경우도 있습니다.
    }
  }

  /// 한 번만 울리는 효과음. 연타를 대비해 목소리를 돌려 가며 씁니다.
  Future<void> playSfx(GameSfx kind) async {
    _sfxRequests += 1;
    _lastSfx = kind;
    if (!_enabled || _muted) return;
    try {
      final player = _nextSfxPlayer();
      await player.setReleaseMode(ReleaseMode.release);
      await player.setVolume(kind.volume * sfxVolume);
      await player.play(AssetSource(kind.asset));
    } catch (_) {
      // 무음 환경에서는 효과 없이 진행합니다.
    }
  }

  AudioPlayer _nextSfxPlayer() {
    if (_sfxPlayers.length < _sfxVoices) {
      final player = AudioPlayer(playerId: 'game_sfx_${_sfxPlayers.length}');
      _sfxPlayers.add(player);
      return player;
    }
    final player = _sfxPlayers[_sfxVoice];
    _sfxVoice = (_sfxVoice + 1) % _sfxPlayers.length;
    return player;
  }

  /// 전투 로그 한 줄에 맞는 타격음을 고릅니다(치명타는 다른 소리).
  Future<void> playHit({bool crit = false}) =>
      playSfx(crit ? GameSfx.crit : GameSfx.hit);

  /// 승패에 맞는 마무리 효과음.
  Future<void> playResult(String result) {
    switch (result) {
      case 'win':
        return playSfx(GameSfx.victory);
      case 'lose':
        return playSfx(GameSfx.defeat);
      default:
        return Future<void>.value();
    }
  }

  /// 베팅 결과 정산 소리(이겼으면 코인, 잃었으면 짧은 실패음).
  Future<void> playSettle(int net, {bool jackpot = false}) {
    if (jackpot) return playSfx(GameSfx.jackpot);
    if (net > 0) return playSfx(GameSfx.coin);
    if (net < 0) return playSfx(GameSfx.lose);
    return Future<void>.value();
  }

  Future<void> _duckAmbient() async {
    final ambient = _ambient;
    if (ambient == null || _ambientDucked) return;
    _ambientDucked = true;
    try {
      await ambient.duck();
    } catch (_) {}
  }

  Future<void> _restoreAmbient() async {
    final ambient = _ambient;
    if (ambient == null || !_ambientDucked) return;
    _ambientDucked = false;
    try {
      await ambient.unduck();
    } catch (_) {}
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    switch (state) {
      case AppLifecycleState.paused:
      case AppLifecycleState.hidden:
        // 홈으로 나가거나 화면이 꺼지면 게임 소리를 깔끔히 멈춥니다.
        // 되돌아왔을 때 다시 켜도록 장면은 기억해 둡니다.
        _suspend();
      case AppLifecycleState.resumed:
        _resume();
      case AppLifecycleState.inactive:
      case AppLifecycleState.detached:
        break;
    }
  }

  Future<void> _suspend() async {
    if (_currentBgm == null) return;
    _currentBgm = null;
    await _stopPlayer();
  }

  Future<void> _resume() async {
    final scene = _pendingBgm;
    if (scene == null || _muted) return;
    await playBgm(scene);
  }

  @override
  Future<void> dispose() async {
    if (_observing) {
      try {
        WidgetsBinding.instance.removeObserver(this);
      } catch (_) {}
      _observing = false;
    }
    await _stopPlayer();
    try {
      await _bgmPlayer?.dispose();
    } catch (_) {}
    for (final player in _sfxPlayers) {
      try {
        await player.dispose();
      } catch (_) {}
    }
    _bgmPlayer = null;
    _sfxPlayers.clear();
    super.dispose();
  }
}
