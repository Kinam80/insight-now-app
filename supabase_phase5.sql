-- insight-now-app · 5단계 마이그레이션 (캐릭터 · 장비 · 강화 · 아레나 대전)
-- 대상: Supabase 프로젝트의 SQL Editor에서 그대로 실행합니다.
-- (2·3단계 `supabase_phase2.sql`, `supabase_phase3.sql`을 먼저 실행한 상태를 전제로 합니다.)
--
-- 왜 필요한가
--   1) 게임 칩으로 키우는 **캐릭터**를 계정별로 저장합니다(`arena_characters`).
--      공격·방어·체력·치명타는 저장값이 아니라 기본값 + 장착 장비 + 강화 레벨로
--      매번 계산하므로, 장비를 바꾸면 다음 대전부터 그대로 반영됩니다.
--   2) 산 장비와 강화 레벨을 **인벤토리**에 남깁니다(`arena_inventory`).
--      같은 계정은 같은 장비를 1개만 가지며(unique), 슬롯당 하나만 장착합니다.
--   3) AI/PvP 대전 기록과 턴별 전투 로그, 레이팅 변동을 남깁니다(`arena_battles`).
--      PvP는 상대 스냅샷과 싸우므로 상대가 접속하지 않아도 결과가 남습니다.
--   4) 레이팅 리더보드 조회가 빠르도록 인덱스와 뷰(`arena_leaderboard`)를 만듭니다.
--
-- 이 파일이 만드는 것
--   1) arena_characters    계정별 캐릭터(레이팅·전적·칩 손익)
--   2) arena_inventory      보유 장비(강화 레벨·장착 여부)
--   3) arena_battles        대전 기록(전투 로그 jsonb 포함)
--   4) arena_leaderboard    레이팅 순위 뷰
--
-- 안전장치
--   * 여러 번 실행해도 안전합니다(IF NOT EXISTS / DROP CONSTRAINT IF EXISTS 후 재생성).
--   * 파괴적인 문장(DROP TABLE·TRUNCATE·DELETE)은 없습니다.
--   * 이 SQL을 실행하지 않아도 앱은 프로세스 메모리 폴백으로 그대로 동작합니다.
--     (`/api/chat/community/phase5/health`의 `arena.mode`가 `memory`로 표시됩니다.)
--
-- 실행 후 확인:
--   select account_key, name, rating, wins, losses from public.arena_characters
--    order by rating desc limit 10;
--   select account_key, item_id, enhance_level, equipped from public.arena_inventory
--    order by updated_at desc limit 20;
--   select kind, result, wager, payout, rating_after, created_at from public.arena_battles
--    order by created_at desc limit 20;
--   GET /api/chat/community/phase5/health → {"arena": {"mode": "table"}, ...}

begin;

-- ---------------------------------------------------------------------------
-- 1. 캐릭터
-- ---------------------------------------------------------------------------
create table if not exists public.arena_characters (
  account_key  text        primary key,          -- 'user:<uuid>' (인증 계정 키)
  nickname     text,
  name         text,                             -- 캐릭터 표시 이름(2~12자)
  rating       integer     not null default 1000,
  wins         integer     not null default 0,
  losses       integer     not null default 0,
  draws        integer     not null default 0,
  chips_won    bigint      not null default 0,   -- 대전으로 얻은 순 칩
  chips_lost   bigint      not null default 0,   -- 대전으로 잃은 순 칩
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now()
);

comment on table public.arena_characters is
  '아레나 캐릭터. 스탯은 기본값+장착 장비+강화 레벨로 계산하며 여기에는 전적과 레이팅만 저장합니다.';
comment on column public.arena_characters.chips_won is
  '게임 칩 대전 손익(양수). 리워드 포인트와는 무관합니다.';

create index if not exists arena_characters_rating_idx
  on public.arena_characters (rating desc, wins desc);

-- ---------------------------------------------------------------------------
-- 2. 인벤토리(보유 장비)
-- ---------------------------------------------------------------------------
create table if not exists public.arena_inventory (
  id             bigserial   primary key,
  account_key    text        not null,
  item_id        text        not null,           -- 상점 카탈로그 id (weapon_steel 등)
  enhance_level  smallint    not null default 0,
  equipped       boolean     not null default false,
  acquired_at    timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  constraint arena_inventory_level_check check (enhance_level between 0 and 10),
  constraint arena_inventory_unique_item unique (account_key, item_id)
);

comment on table public.arena_inventory is
  '계정이 산 아레나 장비. 같은 장비는 1개만 보유하며, 강화 레벨(0~10)과 장착 여부를 저장합니다.';

create index if not exists arena_inventory_account_idx
  on public.arena_inventory (account_key, equipped);

-- ---------------------------------------------------------------------------
-- 3. 대전 기록
-- ---------------------------------------------------------------------------
create table if not exists public.arena_battles (
  id             bigserial   primary key,
  battle_id      text        not null,           -- 1회 대전 식별자(칩 dedupe와 동일)
  account_key    text        not null,
  opponent_key   text,                           -- 'bot:easy' 또는 상대 account_key
  opponent_name  text,
  kind           text        not null,           -- ai | pvp
  difficulty     text,                           -- easy | normal | hard (AI만)
  result         text        not null,           -- win | lose | draw
  wager          integer     not null default 0,
  payout         integer     not null default 0,
  rating_before  integer,
  rating_after   integer,
  turns          integer,
  defended       boolean     not null default false,  -- 상대가 나에게 도전한 방어전이면 true
  log            jsonb       not null default '[]'::jsonb,
  created_at     timestamptz not null default now(),
  constraint arena_battles_kind_check check (kind in ('ai', 'pvp')),
  constraint arena_battles_result_check check (result in ('win', 'lose', 'draw')),
  constraint arena_battles_unique_battle unique (battle_id, account_key)
);

comment on table public.arena_battles is
  '아레나 AI/PvP 대전 기록. PvP는 공격자·수비자 양쪽에 한 행씩 남으며 log에 턴별 전투가 들어갑니다.';

-- 5단계에서 추가된 칩 획득 액션(홀짝·주사위 대전·아레나)도 주간 집계에 포함합니다.
create or replace view public.chip_weekly_standings as
select
  date_trunc('week', l.created_at at time zone 'Asia/Seoul')::date as week_start,
  l.account_key,
  (array_agg(l.nickname order by l.created_at desc))[1]            as nickname,
  sum(l.delta)::bigint                                             as chips_won,
  count(*)::bigint                                                 as win_entries
from public.chip_ledger l
where l.delta > 0
  and l.action in (
    'slot_spin', 'dropball', 'runner', 'blackjack', 'highlow',
    'oddeven', 'diceduel'
  )
group by 1, 2;

comment on view public.chip_weekly_standings is
  'KST 월요일 기준 주차별 게임 칩 획득 합계. 5단계 홀짝·주사위 대전도 포함합니다.';

create index if not exists arena_battles_account_created_idx
  on public.arena_battles (account_key, created_at desc);

create index if not exists arena_battles_battle_idx
  on public.arena_battles (battle_id);

-- ---------------------------------------------------------------------------
-- 4. 레이팅 리더보드 뷰
-- ---------------------------------------------------------------------------
create or replace view public.arena_leaderboard as
select
  c.account_key,
  coalesce(c.name, c.nickname)                                            as name,
  c.nickname,
  c.rating,
  c.wins,
  c.losses,
  c.draws,
  (c.wins + c.losses + c.draws)                                           as battles,
  case
    when (c.wins + c.losses + c.draws) = 0 then 0::numeric
    else round(c.wins::numeric * 100 / (c.wins + c.losses + c.draws), 1)
  end                                                                     as win_rate,
  c.chips_won,
  c.chips_lost,
  rank() over (order by c.rating desc, c.wins desc)                       as rank
from public.arena_characters c;

comment on view public.arena_leaderboard is
  '아레나 레이팅 순위(승률·전적 포함). 게임 칩 전용 콘텐츠이며 리워드 포인트와 무관합니다.';

-- ---------------------------------------------------------------------------
-- 5. 권한 / RLS — 서버(service_role)만 접근합니다.
-- ---------------------------------------------------------------------------
alter table public.arena_characters enable row level security;
alter table public.arena_inventory  enable row level security;
alter table public.arena_battles    enable row level security;

revoke all on public.arena_characters from anon, authenticated;
revoke all on public.arena_inventory  from anon, authenticated;
revoke all on public.arena_battles    from anon, authenticated;
revoke all on public.arena_leaderboard from anon, authenticated;

grant select, insert, update, delete on public.arena_characters to service_role;
grant select, insert, update, delete on public.arena_inventory  to service_role;
grant select, insert, update, delete on public.arena_battles    to service_role;
grant select on public.arena_leaderboard to service_role;

grant usage, select on all sequences in schema public to service_role;

commit;

-- ---------------------------------------------------------------------------
-- 확인용 쿼리(필요할 때 따로 실행)
-- ---------------------------------------------------------------------------
-- select rank, name, rating, wins, losses, win_rate from public.arena_leaderboard limit 20;
-- select account_key, item_id, enhance_level, equipped from public.arena_inventory
--  where account_key = 'user:<uuid>';
-- select kind, difficulty, result, wager, payout, rating_before, rating_after, created_at
--   from public.arena_battles where account_key = 'user:<uuid>'
--   order by created_at desc limit 20;
