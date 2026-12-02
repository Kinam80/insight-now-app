import 'package:flutter_test/flutter_test.dart';
import 'package:insight_now_app/constants/ad_config.dart';
import 'package:insight_now_app/models/ad_reward.dart';

void main() {
  group('AdRewardPolicy', () {
    test('서버 정책 응답을 그대로 읽는다', () {
      final policy = AdRewardPolicy.fromJson({
        'status': 'success',
        'action': 'rewarded_ad',
        'reward_points': 5,
        'cooldown_seconds': 30,
        'daily_cap_points': 25,
        'daily_limit': 5,
        'currency': 'reward_points',
      });

      expect(policy.rewardPoints, 5);
      expect(policy.cooldownSeconds, 30);
      expect(policy.dailyLimit, 5);
      expect(policy.dailyCapPoints, 25);
    });

    test('값이 없으면 기본 정책으로 돌아간다', () {
      final policy = AdRewardPolicy.fromJson({});

      expect(policy.rewardPoints, 5);
      expect(policy.cooldownSeconds, 30);
      expect(policy.dailyLimit, 5);
      expect(policy.dailyCapPoints, 25);
    });
  });

  group('AdRewardClaim', () {
    const policy = AdRewardPolicy.fallback();

    test('적립 성공 응답은 잔액·남은 한도와 함께 안내한다', () {
      final claim = AdRewardClaim.fromJson({
        'status': 'created',
        'awarded': 5,
        'held': false,
        'daily_used': 10,
        'daily_cap': 25,
        'remaining': 15,
        'profile': {'points': 120, 'level': 3, 'title': '성실한 개미'},
      });

      expect(claim.awarded, 5);
      expect(claim.dailyUsed, 10);
      expect(claim.remaining, 15);
      expect(claim.held, isFalse);
      expect(claim.balance, 120);
      expect(claim.feedbackText(policy), '머니 포인트 +5P 적립! · 오늘 10/25P · 남은 15P');
    });

    test('하루 한도를 채우면 다음 안내를 보여 준다', () {
      final claim = AdRewardClaim.fromJson({
        'awarded': 5,
        'daily_used': 25,
        'remaining': 0,
        'held': false,
        'profile': {'points': 250},
      });

      expect(
        claim.feedbackText(policy),
        '머니 포인트 +5P 적립! · 오늘 한도(25P)를 모두 채웠습니다',
      );
    });

    test('보류된 적립은 서버가 준 사유를 보여 준다', () {
      final claim = AdRewardClaim.fromJson({
        'awarded': 0,
        'held': true,
        'hold_message': '일일 적립 상한을 넘어 보류했습니다.',
        'daily_used': 30,
        'remaining': 0,
      });

      expect(claim.awarded, 0);
      expect(claim.balance, isNull);
      expect(claim.feedbackText(policy), '일일 적립 상한을 넘어 보류했습니다.');
    });
    test('오늘 사용량을 읽으면 남은 한도를 바로 계산할 수 있다', () {
      final status = AdRewardStatus.fromJson({
        'status': 'success',
        'daily_used': 15,
        'remaining': 10,
        'daily_cap': 25,
      });

      expect(status.dailyUsed, 15);
      expect(status.remaining, 10);
    });
  });

  group('newAdSessionId', () {
    test('매번 다른 값을 만들고 서버 길이 제한(4~64자) 안에 들어간다', () {
      final ids = <String>{for (var i = 0; i < 200; i++) newAdSessionId()};

      expect(ids.length, 200);
      for (final id in ids) {
        expect(id.length, greaterThanOrEqualTo(4));
        expect(id.length, lessThanOrEqualTo(64));
        expect(id.startsWith('ad-'), isTrue);
      }
    });
  });

  group('AdConfig', () {
    test('테스트(디버그) 빌드에서는 Google 테스트 광고 단위를 쓴다', () {
      expect(
        AdConfig.rewardedAdUnitId,
        'ca-app-pub-3940256099942544/5224354917',
      );
    });

    test('AdMob 앱 ID는 사용자가 등록한 값과 같다', () {
      expect(AdConfig.admobAppId, 'ca-app-pub-6398827381664797~2680104735');
    });
  });
}
