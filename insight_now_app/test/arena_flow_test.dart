// 아레나 화면 흐름 테스트 — 가짜 서버(http MockClient)로 구매 → 장착 → 강화까지
// 실제 상태 변경과 스낵바 피드백을 확인합니다.
// 제보: "장비·강화 탭에서 구매를 눌러도 아무 반응이 없다"

import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:insight_now_app/screens/arena_screen.dart';

Map<String, dynamic> _daily({int used = 0, int remaining = 10}) => {
      'daily_battles_used': used,
      'daily_battles_limit': 10,
      'daily_battles_remaining': remaining,
      'free_battles_per_day': 10,
      'ad_refill_amount': 5,
      'ad_refills_today': 0,
      'ad_refill_daily_max': 5,
      'ad_refill_cooldown_seconds': 0,
      'ad_refill_available': true,
    };

Map<String, dynamic> _character({int chips = 500}) => {
      'account_key': 'user:test',
      'nickname': '테스터',
      'name': '테스터',
      'rating': 1000,
      'wins': 0,
      'losses': 0,
      'draws': 0,
      'battles': 0,
      'win_rate': 0.0,
      'stats': {'attack': 18, 'defense': 6, 'hp': 120, 'crit': 10},
      'base_stats': {'attack': 14, 'defense': 6, 'hp': 120, 'crit': 10},
      'equipment_bonus': [],
      'chips': chips,
    };

Map<String, dynamic> _weapon({
  bool owned = false,
  bool equipped = false,
  int level = 0,
}) =>
    {
      'id': 'weapon_branch',
      'name': '튼튼한 나뭇가지',
      'emoji': '🪵',
      'slot': 'weapon',
      'slot_label': '무기',
      'tier': 1,
      'price_chips': 250,
      'description': '기본 무기',
      'stats': {'attack': 4},
      'enhance_per_level': {'attack': 2},
      'total_stats': {'attack': 4 + level * 2},
      'owned': owned,
      'equipped': equipped,
      'enhance_level': level,
      'enhance_cost': 40,
      'enhance_rate': 0.95,
    };

/// 아레나 서버 대역 — 상태를 들고 있으면서 구매/장착/강화를 실제로 반영합니다.
class _FakeArenaServer {
  _FakeArenaServer({this.chips = 500});

  int chips;
  Map<String, dynamic> weapon = _weapon();
  final List<String> calls = [];

  http.Client get client => MockClient((request) async {
        final path = request.url.path;
        calls.add('${request.method} $path');
        Map<String, dynamic> body = const {};

        if (path.endsWith('/arena/character')) {
          final equipped = weapon['equipped'] == true;
          return _json({
            'status': 'success',
            ..._character(chips: chips)..addAll({
              'stats': {'attack': 14 + (equipped ? 4 : 0), 'defense': 6, 'hp': 120, 'crit': 10},
              'equipment_bonus': equipped
                  ? [
                      {
                        'item_id': 'weapon_branch',
                        'name': '튼튼한 나뭇가지',
                        'slot': 'weapon',
                        'enhance_level': weapon['enhance_level'],
                        'bonus': weapon['total_stats'],
                      }
                    ]
                  : [],
            }),
            'equipped_ids': {'weapon': equipped ? 'weapon_branch' : null},
            'equipment': [weapon],
            'daily': _daily(),
            'chips': chips,
          });
        }
        if (path.endsWith('/arena/shop')) {
          return _json({'status': 'success', 'chips': chips, 'items': [weapon]});
        }
        if (path.endsWith('/arena/bots')) {
          return _json({'status': 'success', 'bots': [], 'daily': _daily()});
        }
        if (path.endsWith('/arena/opponents')) {
          return _json({'status': 'success', 'opponents': [], 'my_rating': 1000});
        }
        if (path.endsWith('/arena/leaderboard')) {
          return _json({'status': 'success', 'standings': []});
        }
        if (path.endsWith('/arena/battles')) {
          return _json({'status': 'success', 'battles': []});
        }
        if (path.endsWith('/arena/shop/buy')) {
          if (chips < 250) {
            return _json({'detail': '게임 칩이 부족합니다.'}, status: 422);
          }
          chips -= 250;
          weapon = _weapon(owned: true, equipped: true);
          return _json({
            'status': 'created',
            'item': weapon,
            'auto_equipped': true,
            'spent_chips': 250,
            'chips': chips,
            'character': _character(chips: chips),
            'daily': _daily(),
            'message': '튼튼한 나뭇가지 구매 완료! 바로 장착했어요. 다음 대전부터 스탯이 올라갑니다.',
          });
        }
        if (path.endsWith('/arena/equipment/equip')) {
          weapon = {...weapon, 'equipped': request.body.contains('"equipped":false') ? false : true};
          return _json({
            'status': 'updated',
            'item': weapon,
            'character': _character(chips: chips),
            'equipped_ids': {'weapon': weapon['equipped'] == true ? 'weapon_branch' : null},
            'daily': _daily(),
            'message': weapon['equipped'] == true
                ? '튼튼한 나뭇가지 장착 완료! 다음 대전부터 스탯이 반영됩니다.'
                : '튼튼한 나뭇가지를(를) 해제했습니다.',
          });
        }
        if (path.endsWith('/arena/enhance')) {
          chips -= 40;
          weapon = {...weapon, 'enhance_level': 1, 'total_stats': {'attack': 6}};
          return _json({
            'status': 'success',
            'success': true,
            'item_id': 'weapon_branch',
            'item_name': '튼튼한 나뭇가지',
            'from_level': 0,
            'to_level': 1,
            'success_rate': 0.95,
            'spent_chips': 40,
            'chips': chips,
            'item': weapon,
            'character': _character(chips: chips),
            'daily': _daily(),
            'message': '튼튼한 나뭇가지 강화 성공! +1',
          });
        }
        return _json(body);
      });

  http.Response _json(Map<String, dynamic> body, {int status = 200}) {
    return http.Response.bytes(
      utf8.encode(jsonEncode(body)),
      status,
      headers: {'content-type': 'application/json; charset=utf-8'},
    );
  }
}

Future<void> _pumpArena(WidgetTester tester, _FakeArenaServer server) async {
  await tester.pumpWidget(
    MaterialApp(
      home: ArenaScreen(initialChips: server.chips, httpClient: server.client),
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('구매를 누르면 확인 후 보유·장착 상태로 바뀌고 스낵바가 뜬다', (tester) async {
    final server = _FakeArenaServer();
    await _pumpArena(tester, server);

    // 장비 · 강화 탭으로 이동
    await tester.tap(find.text('장비 · 강화'));
    await tester.pumpAndSettle();
    expect(find.text('미보유 · 구매 가능'), findsOneWidget);
    expect(find.text('250칩 · 구매하기'), findsOneWidget);

    await tester.tap(find.text('250칩 · 구매하기'));
    await tester.pumpAndSettle();
    // 확인 다이얼로그가 먼저 뜹니다(예전엔 칩 부족이면 아무것도 안 떴습니다).
    expect(find.text('구매'), findsWidgets);
    await tester.tap(find.widgetWithText(TextButton, '구매'));
    await tester.pumpAndSettle();

    expect(find.text('장착 중'), findsOneWidget);
    expect(find.text('장착 해제'), findsOneWidget);
    expect(
      find.textContaining('구매 완료! 바로 장착했어요'),
      findsWidgets,
    );
    // 헤더 칩 잔액도 서버 응답대로 줄어듭니다.
    expect(find.text('250 칩'), findsOneWidget);
  });

  testWidgets('칩이 모자라면 확인 없이 "칩 부족" 다이얼로그로 이유를 알려 준다', (tester) async {
    final server = _FakeArenaServer(chips: 100);
    await _pumpArena(tester, server);

    await tester.tap(find.text('장비 · 강화'));
    await tester.pumpAndSettle();
    expect(find.text('250칩 · 칩 부족'), findsOneWidget);

    await tester.tap(find.text('250칩 · 칩 부족'));
    await tester.pumpAndSettle();

    expect(find.text('게임 칩이 부족합니다'), findsOneWidget);
    expect(find.textContaining('현재 100칩 · 150칩 부족'), findsOneWidget);
    expect(server.calls.any((call) => call.contains('/shop/buy')), isFalse);
  });

  testWidgets('보유 장비는 장착·강화 버튼이 보이고 강화 결과가 안내된다', (tester) async {
    final server = _FakeArenaServer();
    await _pumpArena(tester, server);

    await tester.tap(find.text('장비 · 강화'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('250칩 · 구매하기'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(TextButton, '구매'));
    await tester.pumpAndSettle();

    // 강화 도전 → 결과 다이얼로그
    await tester.tap(find.textContaining('+1 강화 · 40칩'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(TextButton, '도전'));
    await tester.pumpAndSettle();

    expect(find.text('강화 성공!'), findsOneWidget);
    await tester.tap(find.text('확인'));
    await tester.pumpAndSettle();
    expect(find.text('+1'), findsWidgets);
  });

  testWidgets('대전 탭 상단에 오늘 남은 도전 횟수 배지가 보인다', (tester) async {
    final server = _FakeArenaServer();
    await _pumpArena(tester, server);

    await tester.tap(find.text('대전'));
    await tester.pumpAndSettle();

    expect(find.text('⚡ 오늘 남은 도전 10 / 10회'), findsOneWidget);
    expect(find.text('📺 광고 보고 도전권 +5회 받기'), findsOneWidget);
  });
}
