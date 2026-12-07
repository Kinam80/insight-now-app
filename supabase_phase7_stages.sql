-- insight-now-app · 7단계 마이그레이션 (아레나 100단계 스테이지 · 101층 무한 도전 · 보상 2배)
-- 대상: Supabase 프로젝트의 SQL Editor에서 그대로 실행합니다.
-- (2·5단계 `supabase_phase2.sql`, `supabase_phase5.sql`을 먼저 실행한 상태를 전제로 합니다.)
--
-- 왜 필요한가
--   1) 스테이지 전투 기록을 기존 `arena_battles`에 kind='stage'로 남기려면 기존
--      `arena_battles_kind_check`(ai | pvp)를 넓혀야 합니다. 지금 상태로는 저장이
--      거부되어(제약조건 위반) 서버가 메모리에만 기록합니다.
--   2) 어느 층에서 싸웠는지(stage), 보스전이었는지(is_boss), 구역(zone)을 함께
--      남기면 운영 화면에서 층별 진행을 바로 볼 수 있습니다.
--   3) 층별 최고 기록을 한눈에 보는 뷰(`arena_stage_progress`)를 만듭니다.
--      스테이지 진행도 자체는 앱이 `chip_ledger`의 delta 0 표식
--      (action='arena_stage_clear', metadata.stage)으로 저장하므로,
--      이 SQL을 실행하지 않아도 진행도·보상 2배는 그대로 동작합니다(메모리 폴백).
--
-- 안전장치
--   * 여러 번 실행해도 안전합니다(IF NOT EXISTS / DROP CONSTRAINT IF EXISTS 후 재생성).
--   * 파괴적인 문장(DROP TABLE·TRUNCATE·DELETE)은 없습니다. 기존 행은 그대로 남습니다.
--
-- 실행 후 확인:
--   select kind, count(*) from public.arena_battles group by 1 order by 2 desc;
--   select account_key, highest_cleared_stage, clears from public.arena_stage_progress
--     order by highest_cleared_stage desc limit 10;
--   GET /api/chat/community/phase5/health → "stages": {"max_designed_stage": 100, ...}

begin;

-- ---------------------------------------------------------------------------
-- 1. 대전 기록: 스테이지(kind='stage') 허용 + 층 정보 컬럼
-- ---------------------------------------------------------------------------
alter table public.arena_battles
  drop constraint if exists arena_battles_kind_check;

alter table public.arena_battles
  add constraint arena_battles_kind_check check (kind in ('ai', 'pvp', 'stage'));

alter table public.arena_battles
  add column if not exists stage integer;

alter table public.arena_battles
  add column if not exists is_boss boolean not null default false;

alter table public.arena_battles
  add column if not exists zone text;

comment on column public.arena_battles.stage is
  '스테이지 층(1~100 설계, 101 이상 무한 도전). AI/PvP 기록에서는 null입니다.';
comment on column public.arena_battles.is_boss is
  '10층마다 나오는 보스전 여부.';
comment on column public.arena_battles.zone is
  '스테이지 구역 이름(동학개미 입문 등).';

create index if not exists arena_battles_stage_idx
  on public.arena_battles (stage, created_at desc);

-- ---------------------------------------------------------------------------
-- 2. 스테이지 진행도 뷰 (칩 원장의 delta 0 클리어 표식에서 계산)
-- ---------------------------------------------------------------------------
create or replace view public.arena_stage_progress as
select
  l.account_key,
  max((l.metadata ->> 'stage')::integer)                        as highest_cleared_stage,
  count(*)::bigint                                              as clears,
  min(l.created_at)                                             as first_cleared_at,
  max(l.created_at)                                             as last_cleared_at
from public.chip_ledger l
where l.action = 'arena_stage_clear'
group by l.account_key;

comment on view public.arena_stage_progress is
  '계정별 아레나 스테이지 최고 클리어 층. chip_ledger의 delta 0 클리어 표식으로 계산하며 게임 칩 잔액에는 영향이 없습니다.';

-- 승리 보상 2배 지급 내역도 함께 보이게 한 뷰(중복 지급 점검용).
create or replace view public.arena_stage_doubles as
select
  l.account_key,
  l.session_id                       as battle_id,
  (l.metadata ->> 'stage')::integer  as stage,
  l.delta                            as bonus_chips,
  l.created_at
from public.chip_ledger l
where l.action = 'arena_stage_double';

comment on view public.arena_stage_doubles is
  '스테이지 승리 보상 2배 지급 기록(전투 1건당 최대 1회).';

-- ---------------------------------------------------------------------------
-- 3. 권한 / RLS — 서버(service_role)만 접근합니다.
-- ---------------------------------------------------------------------------
revoke all on public.arena_stage_progress from anon, authenticated;
revoke all on public.arena_stage_doubles  from anon, authenticated;

grant select on public.arena_stage_progress to service_role;
grant select on public.arena_stage_doubles  to service_role;

commit;

-- ---------------------------------------------------------------------------
-- 확인용 쿼리(필요할 때 따로 실행)
-- ---------------------------------------------------------------------------
-- select stage, is_boss, kind, result, wager, payout, created_at
--   from public.arena_battles
--  where account_key = 'user:<uuid>' and kind = 'stage'
--  order by created_at desc limit 20;
-- select action, delta, metadata, created_at from public.chip_ledger
--  where account_key = 'user:<uuid>'
--    and action in ('arena_stage_clear', 'arena_stage_double')
--  order by created_at desc limit 20;
