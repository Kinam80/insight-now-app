import 'package:flutter/material.dart';

import '../services/game_audio.dart';
import '../theme/app_theme.dart';

/// 게임 소리(배경음 + 효과음) 켜기/끄기 버튼.
///
/// 게임 허브 상단과 아레나 상단에 같은 버튼이 붙습니다. 한 번 끄면
/// `SharedPreferences`에 저장돼 앱을 다시 켜도 계속 꺼진 상태로 시작합니다.
class GameSoundButton extends StatefulWidget {
  const GameSoundButton({
    super.key,
    required this.audio,
    this.activeColor = AppColors.primary,
    this.size = 20,
  });

  final GameAudio audio;
  final Color activeColor;
  final double size;

  @override
  State<GameSoundButton> createState() => _GameSoundButtonState();
}

class _GameSoundButtonState extends State<GameSoundButton> {
  Future<void> _toggle() async {
    final turningOn = widget.audio.muted;
    await widget.audio.toggleMuted();
    if (!mounted) return;
    setState(() {});
    // 켤 때는 눌렀다는 것을 귀로도 알 수 있게 짧은 소리를 냅니다.
    if (turningOn) await widget.audio.playSfx(GameSfx.uiSelect);
  }

  @override
  Widget build(BuildContext context) {
    final muted = widget.audio.muted;
    return IconButton(
      key: const Key('game-sound-toggle'),
      onPressed: _toggle,
      tooltip: muted ? '게임 소리 켜기' : '게임 소리 끄기',
      visualDensity: VisualDensity.compact,
      icon: Icon(
        muted ? Icons.volume_off_rounded : Icons.volume_up_rounded,
        color: muted ? AppColors.ink3 : widget.activeColor,
        size: widget.size,
      ),
    );
  }
}
