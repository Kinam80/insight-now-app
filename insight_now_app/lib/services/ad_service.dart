import 'dart:async';

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:google_mobile_ads/google_mobile_ads.dart';

class AdService {
  /// 테스트·미리보기 환경에서 광고 SDK 호출을 끄는 스위치.
  /// (위젯 테스트에서는 광고 플러그인이 없어 호출이 예외로 이어집니다.)
  ///
  /// 광고 SDK는 Android/iOS 전용이라 웹 미리보기에서는 처음부터 꺼 둡니다.
  /// 이렇게 하면 웹에서 [loadRewardedAd]·[loadInterstitialAd]가 플러그인을
  /// 건드리지 않고 바로 null을 돌려주며, 화면은 "지금은 광고를 불러올 수
  /// 없습니다" 안내만 보여 줍니다(포인트·보상 지급은 그대로 안전).
  static bool enabled = !kIsWeb;

  InterstitialAd? _interstitialAd;
  bool _isLoading = false;

  RewardedAd? _rewardedAd;
  Future<RewardedAd?>? _rewardedLoad;
  bool _disposed = false;

  void loadInterstitialAd(String adUnitId) {
    if (!enabled || adUnitId.isEmpty || _isLoading || _interstitialAd != null) {
      return;
    }

    _isLoading = true;
    InterstitialAd.load(
      adUnitId: adUnitId,
      request: const AdRequest(),
      adLoadCallback: InterstitialAdLoadCallback(
        onAdLoaded: (ad) {
          _isLoading = false;
          _interstitialAd = ad;
        },
        onAdFailedToLoad: (_) {
          _isLoading = false;
          _interstitialAd = null;
        },
      ),
    );
  }

  void showInterstitialAd(void Function() onAdDismissed) {
    if (!enabled) {
      onAdDismissed();
      return;
    }
    final ad = _interstitialAd;
    _interstitialAd = null;
    if (ad == null) {
      onAdDismissed();
      return;
    }

    ad.fullScreenContentCallback = FullScreenContentCallback(
      onAdDismissedFullScreenContent: (closedAd) {
        closedAd.dispose();
        onAdDismissed();
      },
      onAdFailedToShowFullScreenContent: (failedAd, _) {
        failedAd.dispose();
        onAdDismissed();
      },
    );
    ad.show();
  }

  /// 보상형 광고 1편을 불러옵니다(이미 받아 둔 광고가 있으면 그대로 돌려줍니다).
  /// 광고 단위가 없거나 채우지 못하면 null을 돌려주며, 예외를 밖으로 던지지 않습니다.
  Future<RewardedAd?> loadRewardedAd(String adUnitId) {
    if (!enabled || _disposed || adUnitId.isEmpty) {
      return Future<RewardedAd?>.value(null);
    }
    final cached = _rewardedAd;
    if (cached != null) {
      return Future<RewardedAd?>.value(cached);
    }
    final inFlight = _rewardedLoad;
    if (inFlight != null) {
      return inFlight;
    }

    final completer = Completer<RewardedAd?>();
    _rewardedLoad = completer.future;

    void finish(RewardedAd? ad) {
      _rewardedLoad = null;
      if (ad != null) {
        // 화면이 이미 닫혔으면 받아 둔 광고를 바로 정리합니다.
        if (_disposed) {
          ad.dispose();
        } else {
          _rewardedAd = ad;
        }
      }
      if (!completer.isCompleted) {
        completer.complete(_disposed ? null : ad);
      }
    }

    try {
      RewardedAd.load(
        adUnitId: adUnitId,
        request: const AdRequest(),
        rewardedAdLoadCallback: RewardedAdLoadCallback(
          onAdLoaded: (ad) => finish(ad),
          onAdFailedToLoad: (_) => finish(null),
        ),
      );
    } catch (_) {
      finish(null);
    }

    return completer.future;
  }

  /// 보상형 광고를 노출하고, 사용자가 끝까지 보고 보상을 받았으면 true를 돌려줍니다.
  /// 닫히거나 노출에 실패하면 false입니다.
  Future<bool> showRewardedAd(RewardedAd ad) {
    final completer = Completer<bool>();
    var earned = false;

    void finish(bool value) {
      if (identical(_rewardedAd, ad)) {
        _rewardedAd = null;
      }
      if (!completer.isCompleted) {
        completer.complete(value);
      }
    }

    ad.fullScreenContentCallback = FullScreenContentCallback(
      onAdDismissedFullScreenContent: (closedAd) {
        closedAd.dispose();
        finish(earned);
      },
      onAdFailedToShowFullScreenContent: (failedAd, _) {
        failedAd.dispose();
        finish(false);
      },
    );

    try {
      ad.show(
        onUserEarnedReward: (_, _) {
          earned = true;
        },
      );
    } catch (_) {
      finish(false);
    }

    return completer.future;
  }

  void dispose() {
    _disposed = true;
    _interstitialAd?.dispose();
    _interstitialAd = null;
    _rewardedAd?.dispose();
    _rewardedAd = null;
    _rewardedLoad = null;
  }
}
