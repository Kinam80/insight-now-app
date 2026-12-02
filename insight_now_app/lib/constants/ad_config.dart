import 'package:flutter/foundation.dart';

class AdConfig {
  const AdConfig._();

  // AdMob 앱 ID(AndroidManifest.xml의 APPLICATION_ID와 같은 값입니다).
  static const String admobAppId = 'ca-app-pub-6398827381664797~2680104735';

  // 출시 빌드에서는 --dart-define=ADMOB_INTERSTITIAL_AD_UNIT_ID=... 로 주입합니다.
  static const String _configuredInterstitialId = String.fromEnvironment(
    'ADMOB_INTERSTITIAL_AD_UNIT_ID',
  );

  // Google 제공 테스트 광고 ID는 디버그 빌드에만 사용합니다.
  static const String _debugInterstitialId =
      'ca-app-pub-3940256099942544/1033173712';

  static String get interstitialAdUnitId {
    if (_configuredInterstitialId.isNotEmpty) {
      return _configuredInterstitialId;
    }
    return kDebugMode ? _debugInterstitialId : '';
  }

  // 보상형 광고 단위: AdMob에 등록한 실제 단위를 기본값으로 두고,
  // 다른 단위로 시험할 때만 --dart-define=ADMOB_REWARDED_AD_UNIT_ID=... 로 덮어씁니다.
  static const String _configuredRewardedId = String.fromEnvironment(
    'ADMOB_REWARDED_AD_UNIT_ID',
  );

  static const String _releaseRewardedId =
      'ca-app-pub-6398827381664797/2064579952';

  // Google 제공 테스트 광고 ID(디버그 빌드에서는 실제 광고를 노출하지 않습니다).
  static const String _debugRewardedId =
      'ca-app-pub-3940256099942544/5224354917';

  static String get rewardedAdUnitId {
    if (_configuredRewardedId.isNotEmpty) {
      return _configuredRewardedId;
    }
    return kDebugMode ? _debugRewardedId : _releaseRewardedId;
  }
}
