// 앱 스모크 테스트입니다.
// (초기 커밋의 Flutter 기본 counter 테스트는 이 앱과 무관해 실패하고 있었습니다.)

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:insight_now_app/screens/register_screen.dart';
import 'package:insight_now_app/tabs/community_tab.dart';

void main() {
  testWidgets('회원가입 화면이 렌더링된다', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: RegisterScreen()));

    expect(find.text('인사이트나우 계정 만들기'), findsOneWidget);
    expect(find.text('이메일'), findsOneWidget);
    expect(find.text('닉네임'), findsOneWidget);
    expect(find.text('비밀번호'), findsOneWidget);
    expect(find.text('가입하고 시작하기'), findsOneWidget);
  });

  testWidgets('입력값이 비어 있으면 안내 대화상자를 띄운다', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: RegisterScreen()));

    await tester.tap(find.text('가입하고 시작하기'));
    await tester.pumpAndSettle();

    expect(find.text('입력 확인'), findsOneWidget);
    expect(find.text('이메일, 닉네임, 비밀번호를 모두 입력해주세요.'), findsOneWidget);
  });

  test('커뮤니티 탭(포인트 아케이드 포함)이 컴파일된다', () {
    expect(CommunityTab, isNotNull);
  });
}
