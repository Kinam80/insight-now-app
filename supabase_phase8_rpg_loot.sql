-- insight-now-app · 8단계 마이그레이션 (보스 드롭 · 등급 수량 상한 · 강화 파괴 · PvP 약탈)
-- 대상: Supabase 프로젝트의 SQL Editor에서 그대로 실행합니다.
-- (2·5·7단계 `supabase_phase2.sql`, `supabase_phase5.sql`, `supabase_phase7_stages.sql`을
--  먼저 실행한 상태를 권장합니다. 이 파일만 단독 실행해도 안전합니다.)
--
-- 왜 필요한가
--   1) PvP 대전 기록에 **약탈 결과**(`loot`)를 남깁니다. 지금은 `arena_battles`에
--      loot 컬럼이 없어 서버가 컬럼을 뺀 채 저장하므로, 당한 쪽은 자기 전적에서
--      "무엇을 빼앗겼는지"를 볼 수 없습니다.
--   2) 보스 드롭 장비·등급의 **서버 전체 보유 수량**을 운영 화면에서 바로 확인합니다.
--      앱은 이 수량을 `arena_inventory` 행(계정당 장비 1개)으로 세므로 새 테이블이
--      필요 없습니다. 이 뷰는 확인·점검용입니다.
--   3) 보스 드롭·강화 파괴·PvP 약탈 기록은 칩 원장(`chip_ledger`)에 delta 0 또는
--      파편 지급으로 남습니다. 그 기록을 보기 좋게 모은 뷰를 만듭니다.
--
-- 안전장치
--   * 여러 번 실행해도 안전합니다(if not exists / create or replace view).
--   * 파괴적인 문장(drop table·truncate·delete)은 없습니다. 기존 행은 그대로 남습니다.
--   * 이 SQL을 실행하지 않아도 앱은 그대로 동작합니다(메모리 폴백 + loot 컬럼 없이 저장).
--
-- 실행 후 확인:
--   select * from public.arena_item_supply order by owned_count desc limit 20;
--   select * from public.arena_loot_events order by created_at desc limit 20;
--   GET /api/chat/community/phase5/health → "loot": {"boss_drops": 10, ...}

begin;

-- ---------------------------------------------------------------------------
-- 1. 대전 기록: 약탈 결과 컬럼
-- ---------------------------------------------------------------------------
alter table public.arena_battles
  add column if not exists loot jsonb not null default '{}'::jsonb;

comment on column public.arena_battles.loot is
  'PvP 약탈 결과(발생 여부·방향·장비 id/등급/강화·메시지). 약탈이 없으면 빈 객체입니다.';

-- ---------------------------------------------------------------------------
-- 2. 장비 종류별 서버 보유 수량 (보스 드롭 등급 상한 확인)
--    arena_inventory 는 계정당 같은 장비 1개(unique)라 행 수 = 보유 총량입니다.
-- ---------------------------------------------------------------------------
create or replace view public.arena_item_supply as
select
  i.item_id,
  count(*)::bigint                       as owned_count,
  count(*) filter (where i.equipped)     as equipped_count,
  max(i.updated_at)                     as last_updated_at
from public.arena_inventory i
group by i.item_id;

comment on view public.arena_item_supply is
  '장비 id별 서버 전체 보유 수량(인벤토리+장착). 신화는 종류별 3개, 영웅 8개, 레어 25개 상한입니다.';

-- ---------------------------------------------------------------------------
-- 3. 보스 드롭 기록 (chip_ledger delta 0 표식)
-- ---------------------------------------------------------------------------
create or replace view public.arena_boss_drops as
select
  l.account_key,
  l.session_id                              as battle_id,
  l.metadata ->> 'item_id'                  as item_id,
  l.metadata ->> 'rarity'                   as rarity,
  (l.metadata ->> 'boss_stage')::integer    as boss_stage,
  l.created_at
from public.chip_ledger l
where l.action = 'arena_boss_drop';

comment on view public.arena_boss_drops is
  '보스 드롭 지급 기록. 게임 칩 잔액에는 영향이 없는 delta 0 표식입니다.';

-- ---------------------------------------------------------------------------
-- 4. 강화 파괴 · PvP 약탈 기록
-- ---------------------------------------------------------------------------
create or replace view public.arena_loot_events as
select
  l.account_key,
  l.action,
  l.metadata ->> 'item_id'                  as item_id,
  l.metadata ->> 'rarity'                   as rarity,
  (l.metadata ->> 'from_level')::integer    as from_level,
  (l.metadata ->> 'enhance_level')::integer as enhance_level,
  l.delta                                   as fragments,
  l.created_at
from public.chip_ledger l
where l.action in ('arena_enhance_break', 'arena_pvp_loot');

comment on view public.arena_loot_events is
  '강화 파괴(파편 지급)와 PvP 약탈(장비 이동) 기록. 약탈은 delta 0, 파괴는 소량 파편만 지급합니다.';

-- ---------------------------------------------------------------------------
-- 5. 권한 / RLS — 서버(service_role)만 접근합니다.
-- ---------------------------------------------------------------------------
revoke all on public.arena_item_supply from anon, authenticated;
revoke all on public.arena_boss_drops  from anon, authenticated;
revoke all on public.arena_loot_events from anon, authenticated;

grant select on public.arena_item_supply to service_role;
grant select on public.arena_boss_drops  to service_role;
grant select on public.arena_loot_events to service_role;

commit;

-- ---------------------------------------------------------------------------
-- 확인용 쿼리(필요할 때 따로 실행)
-- ---------------------------------------------------------------------------
-- 신화 3종의 남은 자리(3 - owned_count)
-- select item_id, owned_count, 3 - owned_count as remaining from public.arena_item_supply
--  where item_id in ('loot_leviathan_heart', 'loot_margincall_scythe', 'loot_sidecar_exosuit',
--                    'loot_blackswan_sword');
-- select kind, result, loot ->> 'direction' as loot_direction, created_at
--   from public.arena_battles where kind = 'pvp' order by created_at desc limit 20;
