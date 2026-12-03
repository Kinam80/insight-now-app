// 스토어 필수 고지 화면 테스트.
// 서버 없이도(내장 고지 데이터로) 법적 고지·면책·재화 정책·확률 공시가 보여야 합니다.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:insight_now_app/models/legal_notice.dart';
import 'package:insight_now_app/screens/legal_info_screen.dart';

void main() {
  final notices = LegalNotices.fallback();
  final disclosure = ProbabilityDisclosure.fallback();

  Widget wrap(Widget child) => MaterialApp(home: child);

  testWidgets('법적 고지 화면은 네 개의 고지 탭을 보여 준다', (tester) async {
    await tester.pumpWidget(
      wrap(LegalInfoScreen(notices: notices, disclosure: disclosure)),
    );
    await tester.pumpAndSettle();

    expect(find.text('법적 고지 · 확률 공시'), findsOneWidget);
    expect(find.text('약관·개인정보'), findsOneWidget);
    expect(find.text('금융투자 면책'), findsOneWidget);
    expect(find.text('재화 정책'), findsOneWidget);
    expect(find.text('확률 공시'), findsOneWidget);

    // 첫 탭은 약관·개인정보 문서 목록입니다.
    expect(find.text('서비스 이용약관 (요지)'), findsOneWidget);
    expect(find.text('개인정보 처리방침 (요지)'), findsOneWidget);
  });

  testWidgets('금융투자 면책 탭은 투자 책임 고지를 보여 준다', (tester) async {
    await tester.pumpWidget(
      wrap(
        LegalInfoScreen(
          notices: notices,
          disclosure: disclosure,
          initialIndex: 1,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('금융투자 면책 고지'), findsWidgets);
    expect(
      find.textContaining('투자 권유가 아니며 투자 책임은 본인에게 있습니다'),
      findsWidgets,
    );
  });

  testWidgets('재화 정책 탭은 게임 칩 환전 불가를 알린다', (tester) async {
    await tester.pumpWidget(
      wrap(
        LegalInfoScreen(
          notices: notices,
          disclosure: disclosure,
          initialIndex: 2,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('리워드 포인트'), findsOneWidget);
    expect(find.text('게임 칩'), findsOneWidget);
    expect(find.text('환전 불가'), findsWidgets);
    expect(find.textContaining('두 재화는 서로 바꿀 수 없습니다'), findsOneWidget);
  });

  testWidgets('확률 공시 탭은 게임 7종과 환수율을 보여 준다', (tester) async {
    await tester.pumpWidget(
      wrap(
        LegalInfoScreen(
          notices: notices,
          disclosure: disclosure,
          initialIndex: 3,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('확률형 게임 배당·환수율 공시'), findsOneWidget);
    expect(find.text('9칸 일확천금 777'), findsOneWidget);
    expect(find.text('환수율 96.0%'), findsOneWidget);

    // 화면 아래 게임은 스크롤해서 확인합니다.
    for (final name in const [
      '드랍볼 곱하기 파이낸스',
      '동물 상자 러닝 배틀',
      '클래식 블랙잭 21',
      '하이로우 세븐',
      '홀짝 주사위',
      '주사위 대전',
    ]) {
      await tester.dragUntilVisible(
        find.text(name),
        find.byType(ListView),
        const Offset(0, -250),
      );
      await tester.pumpAndSettle();
      expect(find.text(name), findsOneWidget);
    }
  });

  testWidgets('문서 상세 화면은 시행일과 본문을 보여 준다', (tester) async {
    final privacy = notices.byId('privacy');
    expect(privacy, isNotNull);

    await tester.pumpWidget(wrap(LegalDocumentScreen(document: privacy)));
    await tester.pumpAndSettle();

    expect(find.text('개인정보 처리방침 (요지)'), findsOneWidget);
    expect(find.textContaining('시행일 2026-12-03'), findsOneWidget);
    expect(find.textContaining('수집하는 개인정보'), findsOneWidget);
  });

  test('내장 고지는 스토어 필수 항목을 모두 담고 있다', () {
    final ids = notices.documents.map((doc) => doc.id).toList();
    expect(ids, containsAll(<String>['terms', 'privacy', 'investment_disclaimer', 'arcade_policy']));
    expect(
      notices.investmentDisclaimer,
      '본 앱의 AI 리포트·뉴스·통계는 투자 권유가 아니며 투자 책임은 본인에게 있습니다.',
    );
    expect(notices.flagOf('game_chips', 'cash_value'), isFalse);
    expect(notices.flagOf('game_chips', 'convertible_to_gift_cards'), isFalse);
    expect(disclosure.games.length, 7);
    for (final game in disclosure.games) {
      expect(game.rtpPercent, isNotNull);
      expect(game.rtpPercent! < 100, isTrue);
    }
  });

  test('이용권한 응답을 화면 모델로 읽는다', () {
    final entitlements = UserEntitlements.fromJson({
      'is_premium': false,
      'honor_ad_free_active': true,
      'ad_free_until': '2026-12-03T10:00:00+00:00',
      'payment_mode': 'test',
      'ad_free': {'active': true, 'source': 'honor_boost'},
      'premium': {'active': false, 'source': null, 'plan': null},
      'payment': {'label': '테스트 결제'},
      'features': {'ads_required': false},
    });

    expect(entitlements.isPremium, isFalse);
    expect(entitlements.honorAdFreeActive, isTrue);
    expect(entitlements.adFreeActive, isTrue);
    expect(entitlements.adsRequired, isFalse);
    expect(entitlements.isTestPayment, isTrue);
    expect(entitlements.adFreeUntil, '2026-12-03T10:00:00+00:00');
  });
}
