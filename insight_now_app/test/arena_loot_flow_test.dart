// 8단계 loot 화면 흐름 테스트 — 가짜 서버로 실제 아레나 화면 동작을 확인합니다.
//
// 확인하는 것
//   1) 보스 승리 결과 시트에 드롭 카드(등급·남은 서버 수량)가 보인다
//   2) 랭킹 탭의 [⚡ 전투력 순]이 sort=power를 요청하고 신화 오라 배지를 보여 준다
//   3) 랭커를 누르면 착용 장비 구경 팝업이 뜬다
//   4) PvP 패배 결과에 "빼앗겼습니다" 약탈 알림이 보인다
//   5) +4 강화 확인창에 파괴 경고가 뜨고, 파괴 결과 다이얼로그가 보인다

import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:insight_now_app/screens/arena_screen.dart';
import 'package:insight_now_app/services/arena_audio.dart';
import 'package:insight_now_app/services/session.dart';
import 'package:shared_preferences/shared_preferences.dart';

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

Map<String, dynamic> _character({int chips = 900}) => {
      'account_key': 'user:loot-tester',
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
      'combat_power': 368,
      'aura': null,
      'chips': chips,
    };

Map<String, dynamic> _mythicAura() => {
      'id': 'mythic',
      'label': '신화',
      'emoji': '✨',
      'color': '#F6C85F',
      'order': 3,
      'item_id': 'loot_sidecar_exosuit',
      'item_name': '타이탄의 외골격',
      'aura': true,
    };

Map<String, dynamic> _stageDetail(int stage, int highest) => {
      'stage': stage,
      'name': stage % 10 == 0 ? '물타기 대왕 슬라임' : '풋내기 개미 $stage층',
      'emoji': stage % 10 == 0 ? '👑' : '🐜',
      'description': '구역 설명',
      'is_boss': stage % 10 == 0,
      'floor': (stage - 1) % 10 + 1,
      'zone_index': 1,
      'zone_name': '동학개미 입문',
      'zone_emoji': '🐜',
      'infinite': false,
      'stats': {'attack': 12, 'defense': 4, 'hp': 80, 'crit': 4},
      'next_boss_stage': 10,
      'win_chance': 0.7,
      'draw_chance': 0.02,
      'lose_chance': 0.28,
      'win_payout_multiplier': 1.34,
      'win_profit_multiplier': 0.34,
      'expected_return': 0.94,
      'target_rtp': 0.94,
      'cleared': stage <= highest,
      'playable': stage <= highest + 1,
      'first_clear': stage == highest + 1,
      'expected_win_chips': 13,
      'expected_double_chips': 26,
      'wager': 10,
      'boss_drop': stage % 10 == 0
          ? {
              'item_id': 'loot_slime_bulwark',
              'name': '물타기 갑주',
              'emoji': '🟢',
              'rarity': 'rare',
              'rarity_label': '레어',
              'rarity_emoji': '🔹',
              'chance': 0.3,
              'supply': {'cap': 25, 'owned': 0, 'remaining': 25, 'open': true, 'limited': true},
            }
          : null,
    };

Map<String, dynamic> _dropItem() => {
      'id': 'loot_slime_bulwark',
      'name': '물타기 갑주',
      'emoji': '🟢',
      'slot': 'armor',
      'slot_label': '방어구',
      'tier': 3,
      'rarity': 'rare',
      'rarity_label': '레어',
      'rarity_emoji': '🔹',
      'rarity_color': '#60A5FA',
      'owned': true,
      'equipped': true,
      'enhance_level': 0,
      'total_stats': {'defense': 12, 'hp': 45},
      'stats': {'defense': 12, 'hp': 45},
      'enhance_cost': 120,
      'enhance_rate': 0.78,
      'enhance_safe': true,
      'break_rate': 0.0,
      'break_rate_on_fail': 0.0,
      'fragment_reward': 120,
      'drop_only': true,
      'shop_available': false,
      'price_chips': 0,
      'boss_stage': 10,
      'supply': {'cap': 25, 'owned': 1, 'remaining': 24, 'open': true, 'limited': true},
    };

const _battleLog = [
  {
    'turn': 1,
    'actor': 'player',
    'damage': 40,
    'crit': false,
    'player_hp': 120,
    'opponent_hp': 5,
    'text': '테스터의 공격! 40 피해',
  },
  {
    'turn': 1,
    'actor': 'player',
    'damage': 5,
    'crit': true,
    'player_hp': 120,
    'opponent_hp': 0,
    'text': '테스터의 공격! 5 피해 (치명타!)',
  },
];

class _FakeLootServer {
  _FakeLootServer({this.highest = 9});

  int chips = 900;
  int highest;
  String? lastLeaderboardSort;
  final List<String> calls = [];

  http.Client get client => MockClient((request) async {
        final path = request.url.path;
        calls.add('${request.method} $path');

        if (path.endsWith('/arena/character')) {
          return _json({
            'status': 'success',
            'character': _character(chips: chips),
            'equipped_ids': {'weapon': null, 'armor': null, 'accessory': null},
            'equipment': [],
            'daily': _daily(),
            'chips': chips,
          });
        }
        if (path.endsWith('/arena/shop')) {
          return _json({
            'status': 'success',
            'chips': chips,
            'items': [
              _dropItem(),
              {
                'id': 'weapon_steel',
                'name': '강철 장검',
                'slot': 'weapon',
                'slot_label': '무기',
                'tier': 2,
                'price_chips': 900,
                'description': '중급 무기',
                'stats': {'attack': 9},
                'total_stats': {'attack': 27},
                'enhance_per_level': {'attack': 3},
                'owned': true,
                'equipped': true,
                'enhance_level': 3,
                'enhance_cost': 360,
                'enhance_rate': 0.78,
                'enhance_safe': false,
                'break_rate': 0.055,
                'break_rate_on_fail': 0.25,
                'fragment_reward': 171,
                'drop_only': false,
                'shop_available': true,
                'rarity': 'common',
                'rarity_label': '일반',
                'rarity_emoji': '',
                'supply': {'cap': null, 'owned': 1, 'remaining': null, 'open': true, 'limited': false},
                'affordable': true,
              },
            ],
          });
        }
        if (path.endsWith('/arena/bots')) {
          return _json({'status': 'success', 'bots': [], 'daily': _daily()});
        }
        if (path.endsWith('/arena/opponents')) {
          return _json({
            'status': 'success',
            'opponents': [
              {
                'key': 'a1234567890',
                'handle': 'a1234567890',
                'nickname': '신화장착자',
                'name': '신화장착자',
                'rating': 1040,
                'combat_power': 900,
                'aura': _mythicAura(),
                'wins': 3,
                'losses': 1,
                'draws': 0,
                'win_rate': 75.0,
                'battles_today': 0,
                'daily_limit': 5,
                'stats': {'attack': 50, 'defense': 30, 'hp': 220, 'crit': 16},
                'win_chance': 0.35,
                'win_payout_multiplier': 2.6,
              },
            ],
            'my_rating': 1000,
          });
        }
        if (path.endsWith('/arena/leaderboard')) {
          lastLeaderboardSort = request.url.queryParameters['sort'] ?? 'rating';
          final power = lastLeaderboardSort == 'power';
          final standings = [
            {
              'rank': 1,
              'key': 'a1234567890',
              'handle': 'a1234567890',
              'nickname': '신화장착자',
              'name': '신화장착자',
              'rating': 1040,
              'combat_power': 900,
              'aura': _mythicAura(),
              'wins': 3,
              'losses': 1,
              'draws': 0,
              'battles': 4,
              'win_rate': 75.0,
            },
            {
              'rank': 2,
              'key': 'a0987654321',
              'handle': 'a0987654321',
              'nickname': '테스터',
              'name': '테스터',
              'rating': 1000,
              'combat_power': 368,
              'aura': null,
              'wins': 0,
              'losses': 0,
              'draws': 0,
              'battles': 0,
              'win_rate': 0.0,
            },
          ];
          if (!power) standings.sort((a, b) => (b['rating'] as int).compareTo(a['rating'] as int));
          return _json({'status': 'success', 'sort': lastLeaderboardSort, 'standings': standings});
        }
        if (path.contains('/arena/inspect/')) {
          return _json({
            'status': 'success',
            'profile': {
              'nickname': '신화장착자',
              'name': '신화장착자',
              'rating': 1040,
              'combat_power': 900,
              'aura': _mythicAura(),
              'wins': 3,
              'losses': 1,
              'draws': 0,
              'battles': 4,
              'win_rate': 75.0,
              'is_me': false,
              'stats': {'attack': 50, 'defense': 30, 'hp': 220, 'crit': 16},
              'equipped': [
                {
                  'item_id': 'loot_sidecar_exosuit',
                  'name': '타이탄의 외골격',
                  'emoji': '🛡️',
                  'slot': 'armor',
                  'slot_label': '방어구',
                  'tier': 5,
                  'enhance_level': 4,
                  'stats': {'defense': 52, 'hp': 220},
                  'id': 'mythic',
                  'label': '신화',
                  'color': '#F6C85F',
                  'rarity': 'mythic',
                },
              ],
              'slots': {'weapon': '무기', 'armor': '방어구', 'accessory': '장신구'},
            },
          });
        }
        if (path.endsWith('/arena/battles')) {
          return _json({'status': 'success', 'battles': []});
        }
        if (path.endsWith('/arena/me')) {
          return _json({
            'status': 'success',
            'character': _character(chips: chips),
            'daily': _daily(),
            'chips': chips,
          });
        }
        if (path.endsWith('/arena/stages') && request.method == 'GET') {
          return _json({
            'status': 'success',
            'progress': {'highest_cleared_stage': highest, 'next_stage': highest + 1},
            'highest_cleared_stage': highest,
            'next_stage': highest + 1,
            'current': _stageDetail(highest + 1, highest),
            'next_boss': _stageDetail(10, highest),
            'zones': [],
            'max_designed_stage': 100,
            'infinite_after': 100,
            'wager': {'min': 5, 'max': 1000000},
            'daily': _daily(),
            'chips': chips,
            'currency': 'game_chips',
          });
        }
        if (path.endsWith('/arena/stages/battle')) {
          final wager = (jsonDecode(request.body)['wager'] as num).toInt();
          chips = chips - wager + 13;
          return _json({
            'status': 'created',
            'kind': 'stage',
            'battle_id': 'battle-10',
            'opponent': {
              'key': 'stage:10',
              'name': '물타기 대왕 슬라임',
              'emoji': '👑',
              'stats': {'attack': 12, 'defense': 4, 'hp': 80, 'crit': 4},
              'stage': 10,
              'is_boss': true,
              'zone_name': '동학개미 입문',
              'difficulty': 'boss',
            },
            'result': 'win',
            'turns': 2,
            'player_hp': 120,
            'opponent_hp': 0,
            'player_max_hp': 120,
            'opponent_max_hp': 80,
            'log': _battleLog,
            'wager': wager,
            'payout': 13,
            'net': 13 - wager,
            'rating_before': 1000,
            'rating_after': 1000,
            'rating_delta': 0,
            'chips': chips,
            'character': _character(chips: chips),
            'daily': _daily(used: 1, remaining: 9),
            'stage': 10,
            'stage_info': _stageDetail(10, 10),
            'is_boss': true,
            'zone_name': '동학개미 입문',
            'zone_emoji': '🐜',
            'first_clear': true,
            'highest_cleared_stage': 10,
            'next_stage': 11,
            'progress': {'highest_cleared_stage': 10, 'next_stage': 11},
            'reward_token': 'battle-10',
            'double_available': true,
            'double_bonus_chips': 13,
            'drop': {
              'available': true,
              'dropped': true,
              'reason': 'dropped',
              'chance': 0.3,
              'rarity': {'id': 'rare', 'label': '레어', 'emoji': '🔹', 'color': '#60A5FA', 'order': 1},
              'supply': {'cap': 25, 'owned': 1, 'remaining': 24, 'open': true, 'limited': true},
              'item': _dropItem(),
              'auto_equipped': true,
              'message': '🎁 보스 드롭! 🔹 레어 물타기 갑주을(를) 바로 장착했습니다.',
            },
          });
        }
        if (path.endsWith('/arena/battle/pvp')) {
          return _json({
            'status': 'created',
            'kind': 'pvp',
            'battle_id': 'battle-pvp',
            'opponent': {
              'key': 'a1234567890',
              'nickname': '신화장착자',
              'name': '신화장착자',
              'rating': 1040,
              'stats': {'attack': 50, 'defense': 30, 'hp': 220, 'crit': 16},
            },
            'result': 'lose',
            'turns': 2,
            'player_hp': 0,
            'opponent_hp': 90,
            'player_max_hp': 120,
            'opponent_max_hp': 220,
            'log': _battleLog,
            'wager': 10,
            'payout': 0,
            'net': -10,
            'rating_before': 1000,
            'rating_after': 990,
            'rating_delta': -10,
            'chips': chips,
            'character': _character(chips: chips),
            'daily': _daily(used: 1, remaining: 9),
            'loot': {
              'occurred': true,
              'direction': 'lost',
              'chance': 0.25,
              'item': {
                'id': 'weapon_steel',
                'name': '강철 장검',
                'slot': 'weapon',
                'slot_label': '무기',
                'tier': 2,
                'enhance_level': 3,
                'rarity': 'common',
                'label': '일반',
                'emoji': '',
              },
              'message': '💥 강철 장검 +3을(를) 빼앗겼습니다!',
            },
          });
        }
        if (path.endsWith('/arena/enhance')) {
          return _json({
            'status': 'success',
            'duplicate': false,
            'success': false,
            'broke': true,
            'item_id': 'weapon_steel',
            'item_name': '강철 장검',
            'rarity': 'common',
            'from_level': 3,
            'to_level': 0,
            'success_rate': 0.78,
            'break_rate': 0.055,
            'break_rate_on_fail': 0.25,
            'spent_chips': 360,
            'fragments': 171,
            'chips': chips,
            'item': {
              ..._dropItem(),
              'id': 'weapon_steel',
              'name': '강철 장검',
              'owned': false,
              'equipped': false,
              'enhance_level': 0,
            },
            'character': _character(chips: chips),
            'message': '💥 강철 장검 +3 강화 실패로 장비가 파괴되었습니다. 파편 171칩만 남았습니다.',
          });
        }
        return _json(const {});
      });

  http.Response _json(Map<String, dynamic> body, {int status = 200}) {
    return http.Response.bytes(
      utf8.encode(jsonEncode(body)),
      status,
      headers: {'content-type': 'application/json; charset=utf-8'},
    );
  }
}

Future<void> _settle(WidgetTester tester, {int frames = 12}) async {
  for (var i = 0; i < frames; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

Future<void> _pumpArena(WidgetTester tester, _FakeLootServer server) async {
  await tester.pumpWidget(
    MaterialApp(
      home: ArenaScreen(
        initialChips: server.chips,
        httpClient: server.client,
        audio: ArenaAudio(enabled: false),
        stageAdWatcher: () async => true,
      ),
    ),
  );
  await _settle(tester);
}

/// 리스트를 끌어 화면 아래에 있는 요소를 트리에 올립니다(지연 빌드 대응).
Future<void> _scrollTo(WidgetTester tester, Finder finder, {double dy = -220}) async {
  for (var i = 0; i < 6; i++) {
    if (tester.any(finder)) return;
    await tester.drag(find.byType(ListView).last, Offset(0, dy));
    await _settle(tester, frames: 4);
  }
}

Future<void> _tapVisible(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await _settle(tester, frames: 3);
  await tester.tap(finder);
  await _settle(tester);
}

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({});
    Session.token = 'loot-test-token';
  });

  testWidgets('보스 승리 결과에 드롭 카드와 남은 서버 수량이 보인다', (tester) async {
    final server = _FakeLootServer(highest: 9);
    await _pumpArena(tester, server);

    await tester.tap(find.text('스테이지'));
    await _settle(tester);
    await tester.tap(find.byKey(const ValueKey('skip-toggle')).first);
    await _settle(tester);

    await _tapVisible(tester, find.text('10칩으로 10층 도전'));
    await _tapVisible(tester, find.widgetWithText(TextButton, '도전'));

    expect(server.calls.any((call) => call.contains('/stages/battle')), isTrue);
    expect(find.text('승리!'), findsOneWidget);
    expect(find.textContaining('보스 드롭 · 물타기 갑주'), findsOneWidget);
    expect(find.textContaining('서버 남은 수량 24/25'), findsOneWidget);
    expect(find.textContaining('레어'), findsWidgets);
  });

  testWidgets('전투력 순 랭킹과 신화 오라 · 장비 구경 팝업', (tester) async {
    final server = _FakeLootServer();
    await _pumpArena(tester, server);

    await tester.tap(find.text('랭킹'));
    await _settle(tester);
    expect(find.textContaining('신화장착자'), findsOneWidget);

    await tester.tap(find.text('⚡ 전투력 순'));
    await _settle(tester);
    expect(server.lastLeaderboardSort, 'power');
    expect(find.textContaining('전투력 랭킹'), findsOneWidget);
    expect(find.textContaining('✨신화'), findsWidgets);
    expect(find.textContaining('⚡900'), findsOneWidget);

    await tester.tap(find.textContaining('신화장착자'));
    await _settle(tester);
    expect(find.byType(ArenaInspectDialog), findsOneWidget);
    expect(find.textContaining('타이탄의 외골격 +4'), findsOneWidget);
    expect(find.textContaining('⚡ 900'), findsOneWidget);
    expect(server.calls.any((call) => call.contains('/arena/inspect/')), isTrue);
  });

  testWidgets('PvP 패배 결과에 장비를 빼앗겼다는 알림이 보인다', (tester) async {
    final server = _FakeLootServer();
    await _pumpArena(tester, server);

    await tester.tap(find.text('대전'));
    await _settle(tester);
    await tester.tap(find.byKey(const ValueKey('skip-toggle')).first);
    await _settle(tester);

    await _scrollTo(tester, find.widgetWithText(ElevatedButton, '도전'));
    await _tapVisible(tester, find.widgetWithText(ElevatedButton, '도전'));
    // 확인 다이얼로그의 [도전]은 TextButton입니다.
    await _tapVisible(tester, find.widgetWithText(TextButton, '도전'));
    expect(server.calls.any((call) => call.contains('/battle/pvp')), isTrue);
    expect(find.text('패배'), findsOneWidget);
    expect(find.textContaining('강철 장검 +3을(를) 빼앗겼습니다'), findsOneWidget);
  });

  testWidgets('+4 강화는 파괴 경고를 보여 주고, 파괴 결과를 알린다', (tester) async {
    final server = _FakeLootServer();
    await _pumpArena(tester, server);

    await tester.tap(find.text('장비 · 강화'));
    await _settle(tester);

    await _tapVisible(tester, find.textContaining('+4 강화'));
    expect(find.textContaining('+4부터 강화 실패 시 장비가 파괴'), findsWidgets);
    expect(find.textContaining('파괴 확률'), findsWidgets);

    await _tapVisible(tester, find.widgetWithText(TextButton, '도전'));
    expect(find.text('💥 장비 파괴!'), findsOneWidget);
    expect(find.textContaining('파편 171칩'), findsWidgets);
    expect(find.text('파편 확인'), findsOneWidget);
  });
}
