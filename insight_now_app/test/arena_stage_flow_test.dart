// 스테이지 사다리 · 보상 2배 광고 흐름 테스트 — 가짜 서버로 실제 화면 동작을 확인합니다.
//
// 확인하는 것
//   1) 스테이지 탭에 현재 층·구역·다음 보스가 보인다
//   2) 잠긴 층은 눌러도 도전 요청이 나가지 않는다
//   3) 도전 → 승리 → 결과 시트의 [🎬 광고 보고 보상 2배 받기] → 서버에 1회 요청
//   4) 보스전은 보스 BGM을 요청한다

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

Map<String, dynamic> _character({int chips = 500}) => {
      'account_key': 'user:stage',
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

const _bossNames = [
  '물타기 대왕 슬라임',
  '작전세력 두목',
  '무차입 공매도 기사',
  '매파 연준 골렘',
  '어닝쇼크 히드라',
  '재고폭탄 메카',
  '킹달러 레비아탄',
  '마진콜 사신',
  '사이드카 타이탄',
  '블랙스완 드래곤',
];

const _zoneNames = [
  '동학개미 입문',
  '테마주 광풍',
  '공매도 그림자',
  '금리 인상의 숲',
  '실적 시즌 전장',
  '반도체 사이클',
  '환율 폭풍 해협',
  '파생상품 미궁',
  '서킷브레이커 성채',
  '월스트리트 정상',
];

List<Map<String, dynamic>> _zones() => [
      for (var index = 0; index < 10; index++)
        {
          'index': index + 1,
          'name': _zoneNames[index],
          'emoji': '🗺️',
          'from_stage': index * 10 + 1,
          'to_stage': index * 10 + 10,
          'description': '구역 설명',
          'boss': {
            'stage': index * 10 + 10,
            'name': _bossNames[index],
            'emoji': '👑',
          },
        },
    ];

Map<String, dynamic> _stageDetail({
  required int stage,
  required int highest,
  required int wager,
  bool? isBoss,
}) {
  final boss = isBoss ?? stage % 10 == 0;
  final zoneIndex = ((stage - 1) ~/ 10).clamp(0, 9);
  return {
    'stage': stage,
    'name': boss ? _bossNames[zoneIndex] : '풋내기 개미 ${(stage - 1) % 10 + 1}층',
    'emoji': boss ? '👑' : '🐜',
    'description': '구역 설명',
    'is_boss': boss,
    'floor': (stage - 1) % 10 + 1,
    'zone_index': zoneIndex + 1,
    'zone_name': _zoneNames[zoneIndex],
    'zone_emoji': '🐜',
    'infinite': false,
    'stats': {'attack': 6 + stage, 'defense': stage ~/ 2, 'hp': 40 + stage * 4, 'crit': 3},
    'next_boss_stage': ((stage - 1) ~/ 10 + 1) * 10,
    'win_chance': 0.72,
    'draw_chance': 0.02,
    'lose_chance': 0.26,
    'win_payout_multiplier': 1.3,
    'win_profit_multiplier': 0.3,
    'expected_return': 0.94,
    'target_rtp': 0.94,
    'cleared': stage <= highest,
    'playable': stage <= highest + 1,
    'first_clear': stage == highest + 1,
    'expected_win_chips': (wager * 1.3).round(),
    'expected_double_chips': (wager * 1.3).round() * 2,
    'wager': wager,
  };
}

/// 아레나 + 스테이지 서버 대역.
class _FakeStageServer {
  _FakeStageServer({this.chips = 500, this.highest = 0, this.boss = false});

  int chips;
  int highest;
  bool boss;
  final List<String> calls = [];
  final List<Map<String, dynamic>> bodies = [];

  http.Client get client => MockClient((request) async {
        final path = request.url.path;
        calls.add('${request.method} $path');
        if (request.method == 'POST') {
          bodies.add({
            'path': path,
            ...(jsonDecode(request.body) as Map<String, dynamic>),
          });
        }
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
          return _json({'status': 'success', 'chips': chips, 'items': []});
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
        if (path.endsWith('/arena/me')) {
          return _json({
            'status': 'success',
            'character': _character(chips: chips),
            'daily': _daily(),
            'chips': chips,
          });
        }
        if (path.endsWith('/arena/stages') && request.method == 'GET') {
          final wager = int.tryParse(request.url.queryParameters['wager'] ?? '10') ?? 10;
          final wanted = int.tryParse(request.url.queryParameters['stage'] ?? '');
          final stage = wanted ?? (highest + 1);
          return _json({
            'status': 'success',
            'progress': {'highest_cleared_stage': highest, 'next_stage': highest + 1},
            'highest_cleared_stage': highest,
            'next_stage': highest + 1,
            'current': _stageDetail(
              stage: stage.clamp(1, highest + 1),
              highest: highest,
              wager: wager,
              isBoss: stage % 10 == 0,
            ),
            'next_boss': _stageDetail(
              stage: (((highest + 1) - 1) ~/ 10 + 1) * 10,
              highest: highest,
              wager: wager,
              isBoss: true,
            ),
            'zones': _zones(),
            'max_designed_stage': 100,
            'infinite_after': 100,
            'wager': {'min': 5, 'max': 1000000},
            'daily': _daily(),
            'chips': chips,
            'currency': 'game_chips',
          });
        }
        if (path.endsWith('/arena/stages/battle')) {
          final stage = (jsonDecode(request.body)['stage'] as num).toInt();
          final wager = (jsonDecode(request.body)['wager'] as num).toInt();
          final payout = (wager * 1.3).round();
          chips = chips - wager + payout;
          final firstClear = stage == highest + 1;
          if (firstClear) highest = stage;
          final isBoss = stage % 10 == 0;
          return _json({
            'status': 'created',
            'kind': 'stage',
            'battle_id': 'battle-$stage',
            'opponent': {
              'key': 'stage:$stage',
              'name': isBoss ? _bossNames[((stage - 1) ~/ 10)] : '풋내기 개미',
              'emoji': '🐜',
              'stats': {'attack': 7, 'defense': 1, 'hp': 44, 'crit': 3},
              'stage': stage,
              'is_boss': isBoss,
              'zone_name': _zoneNames[((stage - 1) ~/ 10).clamp(0, 9)],
              'difficulty': isBoss ? 'boss' : 'stage',
            },
            'result': 'win',
            'turns': 2,
            'player_hp': 90,
            'opponent_hp': 0,
            'player_max_hp': 120,
            'opponent_max_hp': 44,
            'log': [
              {
                'turn': 1,
                'actor': 'player',
                'damage': 30,
                'crit': false,
                'player_hp': 120,
                'opponent_hp': 14,
                'text': '테스터의 공격! 30 피해',
              },
              {
                'turn': 1,
                'actor': 'player',
                'damage': 44,
                'crit': true,
                'player_hp': 120,
                'opponent_hp': 0,
                'text': '테스터의 공격! 44 피해 (치명타!)',
              },
            ],
            'wager': wager,
            'payout': payout,
            'net': payout - wager,
            'rating_before': 1000,
            'rating_after': 1000,
            'rating_delta': 0,
            'chips': chips,
            'character': _character(chips: chips),
            'daily': _daily(used: 1, remaining: 9),
            'stage': stage,
            'stage_info': _stageDetail(
              stage: stage,
              highest: highest,
              wager: wager,
              isBoss: isBoss,
            ),
            'is_boss': isBoss,
            'zone_name': _zoneNames[((stage - 1) ~/ 10).clamp(0, 9)],
            'zone_emoji': '🐜',
            'first_clear': firstClear,
            'highest_cleared_stage': highest,
            'next_stage': highest + 1,
            'progress': {'highest_cleared_stage': highest, 'next_stage': highest + 1},
            'reward_token': 'battle-$stage',
            'double_available': true,
            'double_bonus_chips': payout,
          });
        }
        if (path.endsWith('/arena/stages/reward-ad')) {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          final battleId = body['battle_id'].toString();
          final stage = int.tryParse(battleId.split('-').last) ?? 1;
          final wager = 10;
          final bonus = (wager * 1.3).round();
          chips += bonus;
          return _json({
            'status': 'created',
            'battle_id': battleId,
            'stage': stage,
            'awarded': bonus,
            'reward_total': bonus * 2,
            'doubled': true,
            'chips': chips,
            'message': '🎬 광고 시청 완료! 승리 보상 +$bonus칩을 한 번 더 받아 '
                '이번 승리 총 보상 ${bonus * 2}칩',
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

/// 아레나 화면에는 계속 도는 대기 연출(ArenaShowcase)이 있어 pumpAndSettle 대신
/// 정해진 시간만큼 프레임을 돌립니다.
Future<void> _settle(WidgetTester tester, {int frames = 10}) async {
  for (var i = 0; i < frames; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

Future<ArenaAudio> _pumpArena(
  WidgetTester tester,
  _FakeStageServer server, {
  ArenaAudio? audio,
}) async {
  final tracker = audio ?? ArenaAudio(enabled: false);
  await tester.pumpWidget(
    MaterialApp(
      home: ArenaScreen(
        initialChips: server.chips,
        httpClient: server.client,
        audio: tracker,
        stageAdWatcher: () async => true,
      ),
    ),
  );
  await _settle(tester, frames: 12);
  return tracker;
}

/// 스테이지 탭의 리스트를 세로로 끌어 내립니다(구역 사다리는 화면 밖에 있습니다).
Future<void> _dragList(WidgetTester tester, double dy) async {
  await tester.drag(find.byType(ListView), Offset(0, dy));
  await _settle(tester, frames: 4);
}

/// 화면 밖에 있는 요소까지 스크롤해서 누릅니다(리스트가 길어 화면 밖일 수 있음).
Future<void> _tapVisible(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await _settle(tester, frames: 3);
  await tester.tap(finder);
  await _settle(tester);
}

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({});
    Session.token = 'stage-test-token';
  });

  testWidgets('스테이지 탭에 현재 층·구역·다음 보스가 보인다', (tester) async {
    final server = _FakeStageServer(chips: 500);
    await _pumpArena(tester, server);

    await tester.tap(find.text('스테이지'));
    await _settle(tester);

    expect(find.textContaining('스테이지 사다리'), findsOneWidget);
    expect(find.text('1층'), findsOneWidget);
    expect(find.textContaining('동학개미 입문'), findsWidgets);
    expect(find.text('10칩으로 1층 도전'), findsOneWidget);

    // 다음 보스 카드와 구역 사다리는 아래쪽에 있어 스크롤해야 보입니다.
    await _dragList(tester, -320);
    expect(find.textContaining('다음 보스 · 10층 물타기 대왕 슬라임'), findsOneWidget);

    await _dragList(tester, -420);
    expect(find.textContaining('1구역 · 동학개미 입문'), findsOneWidget);
    expect(find.textContaining('물타기 대왕 슬라임'), findsWidgets);
  });

  testWidgets('잠긴 층(2층 이상)은 눌러도 도전 요청이 나가지 않는다', (tester) async {
    final server = _FakeStageServer(chips: 500);
    await _pumpArena(tester, server);

    await tester.tap(find.text('스테이지'));
    await _settle(tester);

    // 3층 칸(아직 열리지 않음)까지 내려가 눌러 봅니다.
    await _dragList(tester, -320);
    await _dragList(tester, -420);
    await tester.ensureVisible(find.text('3'));
    await _settle(tester, frames: 3);
    await tester.tap(find.text('3'), warnIfMissed: false);
    await _settle(tester);

    expect(server.calls.any((call) => call.contains('/stages/battle')), isFalse);
    expect(find.widgetWithText(TextButton, '도전'), findsNothing);
  });

  testWidgets('도전 → 승리 → 광고로 보상 2배를 받는다', (tester) async {
    final server = _FakeStageServer(chips: 500);
    final audio = await _pumpArena(tester, server);

    await tester.tap(find.text('스테이지'));
    await _settle(tester);

    // 연출 스킵을 켜면 결과가 바로 보입니다(로그 2줄 애니메이션 생략).
    await tester.tap(find.byKey(const ValueKey('skip-toggle')).first);
    await _settle(tester);

    await _tapVisible(tester, find.text('10칩으로 1층 도전'));
    await _tapVisible(tester, find.widgetWithText(TextButton, '도전'));

    expect(server.calls.any((call) => call.contains('/stages/battle')), isTrue);
    expect(find.text('승리!'), findsOneWidget);
    expect(find.textContaining('첫 클리어!'), findsOneWidget);
    expect(find.text('🎬 광고 보고 보상 2배 받기'), findsOneWidget);
    // 일반 층은 전투 BGM을 요청하고, 결과 시트가 닫히면 멈춥니다.
    expect(audio.bgmRequests, greaterThan(0));

    await _tapVisible(tester, find.text('🎬 광고 보고 보상 2배 받기'));

    final doubleCalls = server.bodies
        .where((body) => '${body['path']}'.endsWith('/arena/stages/reward-ad'))
        .toList();
    expect(doubleCalls.length, 1);
    expect(doubleCalls.first['battle_id'], 'battle-1');
    expect(find.textContaining('광고 시청 완료'), findsWidgets);
    expect(find.textContaining('총 보상 26칩'), findsWidgets);

    // 닫으면 스테이지 정보가 다시 읽혀 최고 기록이 1층이 됩니다.
    await _tapVisible(tester, find.text('닫기'));
    expect(find.textContaining('최고 1층'), findsOneWidget);
    expect(find.text('2층'), findsOneWidget);
  });

  testWidgets('보스전은 보스 BGM을 요청한다', (tester) async {
    final server = _FakeStageServer(chips: 900, highest: 9, boss: true);
    final audio = ArenaAudio(enabled: false);
    await _pumpArena(tester, server, audio: audio);

    await tester.tap(find.text('스테이지'));
    await _settle(tester);
    await tester.tap(find.byKey(const ValueKey('skip-toggle')).first);
    await _settle(tester);

    expect(find.text('10칩으로 10층 도전'), findsOneWidget);
    await _tapVisible(tester, find.text('10칩으로 10층 도전'));
    await _tapVisible(tester, find.widgetWithText(TextButton, '도전'));

    expect(audio.currentBgm, ArenaBgm.boss);
    expect(audio.lastSfx, isNotNull);
    expect(find.text('승리!'), findsOneWidget);
  });
}
