import 'dart:math';

/// 보상형 광고 정책 — `GET /api/chat/community/ads/policy`.
class AdRewardPolicy {
  const AdRewardPolicy({
    required this.rewardPoints,
    required this.cooldownSeconds,
    required this.dailyLimit,
    required this.dailyCapPoints,
  });

  /// 서버 정책을 아직 읽지 못했을 때 쓰는 기본값(서버 기본 정책과 같습니다).
  const AdRewardPolicy.fallback()
    : rewardPoints = 5,
      cooldownSeconds = 30,
      dailyLimit = 5,
      dailyCapPoints = 25;

  final int rewardPoints;
  final int cooldownSeconds;
  final int dailyLimit;
  final int dailyCapPoints;

  factory AdRewardPolicy.fromJson(Map<String, dynamic> json) {
    const fallback = AdRewardPolicy.fallback();
    final points =
        (json['reward_points'] as num?)?.toInt() ?? fallback.rewardPoints;
    final limit = (json['daily_limit'] as num?)?.toInt() ?? fallback.dailyLimit;
    final cap =
        (json['daily_cap_points'] as num?)?.toInt() ?? fallback.dailyCapPoints;
    return AdRewardPolicy(
      rewardPoints: points > 0 ? points : fallback.rewardPoints,
      cooldownSeconds:
          (json['cooldown_seconds'] as num?)?.toInt() ?? fallback.cooldownSeconds,
      dailyLimit: limit > 0 ? limit : fallback.dailyLimit,
      dailyCapPoints: cap > 0 ? cap : fallback.dailyCapPoints,
    );
  }
}

/// 보상형 광고 적립 응답 — `POST /api/chat/community/ads/reward`.
class AdRewardClaim {
  const AdRewardClaim({
    required this.awarded,
    required this.dailyUsed,
    required this.remaining,
    required this.held,
    this.holdMessage,
    this.profile,
  });

  final int awarded;
  final int dailyUsed;
  final int remaining;
  final bool held;
  final String? holdMessage;
  final Map<String, dynamic>? profile;

  factory AdRewardClaim.fromJson(Map<String, dynamic> json) {
    final rawProfile = json['profile'];
    return AdRewardClaim(
      awarded: (json['awarded'] as num?)?.toInt() ?? 0,
      dailyUsed: (json['daily_used'] as num?)?.toInt() ?? 0,
      remaining: (json['remaining'] as num?)?.toInt() ?? 0,
      held: json['held'] == true,
      holdMessage: json['hold_message']?.toString(),
      profile: rawProfile is Map
          ? Map<String, dynamic>.from(rawProfile)
          : null,
    );
  }

  /// 적립 응답에 함께 온 최신 리워드 포인트 잔액(없으면 null).
  int? get balance => (profile?['points'] as num?)?.toInt();

  /// 사용자에게 보여 줄 한 줄 안내.
  String feedbackText(AdRewardPolicy policy) {
    if (held) {
      return holdMessage ?? '이번 적립은 검토 후 지급됩니다.';
    }
    if (awarded <= 0) {
      return '이번 광고는 적립되지 않았습니다. (오늘 $dailyUsed/${policy.dailyCapPoints}P)';
    }
    final tail = remaining > 0
        ? '오늘 $dailyUsed/${policy.dailyCapPoints}P · 남은 ${remaining}P'
        : '오늘 한도(${policy.dailyCapPoints}P)를 모두 채웠습니다';
    return '머니 포인트 +${awarded}P 적립! · $tail';
  }
}

/// 오늘 보상형 광고 적립 현황 — `GET /api/chat/community/ads/status`.
class AdRewardStatus {
  const AdRewardStatus({required this.dailyUsed, required this.remaining});

  final int dailyUsed;
  final int remaining;

  factory AdRewardStatus.fromJson(Map<String, dynamic> json) {
    return AdRewardStatus(
      dailyUsed: (json['daily_used'] as num?)?.toInt() ?? 0,
      remaining: (json['remaining'] as num?)?.toInt() ?? 0,
    );
  }
}

/// 광고 1회 시청마다 새로 만드는 적립 요청 식별자.
/// 서버는 같은 값으로는 한 번만 적립하므로, 재전송 사고를 막습니다.
String newAdSessionId({Random? random}) {
  final rng = random ?? Random.secure();
  final noise = rng.nextInt(1 << 32).toRadixString(16).padLeft(8, '0');
  final stamp = DateTime.now().microsecondsSinceEpoch.toRadixString(36);
  return 'ad-$stamp-$noise';
}
