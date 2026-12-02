-- insight-now-app · 3단계 마이그레이션 (기프티콘 발송 파이프라인 · 주간 랭킹전)
-- 대상: Supabase 프로젝트의 SQL Editor에서 그대로 실행합니다.
-- (2단계 `supabase_phase2.sql`을 먼저 실행한 상태를 전제로 합니다.)
--
-- 왜 필요한가
--   1) 기프티콘 교환 요청에 **상품권 번호(핀/바코드)** 와 처리 시각을 남겨,
--      사용자가 앱 안에서 번호를 복사해 쓸 수 있게 합니다.
--      기존 `reward_redemptions` 테이블에 컬럼만 더합니다(데이터는 그대로).
--   2) 주간 랭킹전 우승자에게 지급한 `👑 주간 아케이드 왕` 칭호 기록을
--      주차별로 한 번만 남깁니다(`weekly_leaderboard_awards`).
--   3) 주간 집계 쿼리가 빠르도록 `chip_ledger.created_at` 인덱스와
--      운영 확인용 뷰(`chip_weekly_standings`)를 추가합니다.
--
-- 이 파일이 만드는 것
--   1) reward_redemptions.voucher_code / admin_note / fulfilled_at / cancelled_at / refunded_points
--   2) reward_redemptions 상태 제약에 'cancelled' 추가(2단계 'rejected'와 호환)
--   3) weekly_leaderboard_awards   주차별 우승 칭호 지급 기록
--   4) chip_weekly_standings       주차별 게임 칩 획득 순위 뷰(KST 월요일 기준)
--
-- 안전장치
--   * 여러 번 실행해도 안전합니다(ADD COLUMN IF NOT EXISTS / IF NOT EXISTS /
--     DROP CONSTRAINT IF EXISTS 후 재생성).
--   * 파괴적인 문장(DROP TABLE·TRUNCATE·DELETE)은 없습니다.
--   * 이 SQL을 실행하지 않아도 앱의 하이로우 세븐과 주간 랭킹 조회는 동작합니다.
--     (관리자 기프티콘 발송만 503으로 안내하고, 취소·환불은 상태만 바꿔 처리합니다.)
--
-- 실행 후 확인:
--   select request_id, reward_id, status, voucher_code, fulfilled_at
--     from public.reward_redemptions order by created_at desc limit 20;
--   select * from public.chip_weekly_standings
--    where week_start = date_trunc('week', now() at time zone 'Asia/Seoul')::date
--    order by chips_won desc limit 10;
--   select * from public.weekly_leaderboard_awards order by awarded_at desc;
--   GET /api/chat/community/phase3/health → {"gift_cards": {"voucher_fields": true}, ...}

begin;

-- ---------------------------------------------------------------------------
-- 1. 기프티콘 발송 필드
-- ---------------------------------------------------------------------------
alter table public.reward_redemptions
  add column if not exists voucher_code    text;          -- 상품권 핀/바코드 번호

alter table public.reward_redemptions
  add column if not exists admin_note      text;          -- 관리자 처리 메모(발송/취소 사유)

alter table public.reward_redemptions
  add column if not exists fulfilled_at    timestamptz;   -- 발송 완료 시각

alter table public.reward_redemptions
  add column if not exists cancelled_at    timestamptz;   -- 취소 시각

alter table public.reward_redemptions
  add column if not exists refunded_points integer not null default 0;

comment on column public.reward_redemptions.voucher_code is
  '발송 완료 시 관리자가 입력한 상품권 번호(핀/바코드). 사용자 본인의 요청에서만 조회됩니다.';

comment on column public.reward_redemptions.admin_note is
  '관리자 처리 메모. 발송 시 안내 문구, 취소 시 사유를 남깁니다.';

-- 상태 제약: 2단계의 requested/fulfilled/rejected + 3단계 cancelled.
alter table public.reward_redemptions
  drop constraint if exists reward_redemptions_status_check;

alter table public.reward_redemptions
  add constraint reward_redemptions_status_check
  check (status in ('requested', 'fulfilled', 'cancelled', 'rejected'));

create index if not exists reward_redemptions_created_idx
  on public.reward_redemptions (created_at desc);

create index if not exists reward_redemptions_account_created_idx
  on public.reward_redemptions (account_key, created_at desc);

-- ---------------------------------------------------------------------------
-- 2. 주간 랭킹전 우승 기록 (주차별 1회)
-- ---------------------------------------------------------------------------
create table if not exists public.weekly_leaderboard_awards (
  week_key     text        primary key,          -- '2026-W48' (KST 기준 ISO 주차)
  week_start   date        not null,             -- KST 월요일
  week_end     date        not null,             -- KST 일요일
  account_key  text        not null,
  nickname     text,
  chips_won    bigint      not null default 0,
  title_item   text,                             -- title_arcade_king
  awarded_at   timestamptz not null default now(),
  awarded_by   text                              -- weekly_auto / admin:<id>
);

create index if not exists weekly_leaderboard_awards_account_idx
  on public.weekly_leaderboard_awards (account_key, awarded_at desc);

comment on table public.weekly_leaderboard_awards is
  '주간 칩 랭킹전 1위에게 지급한 아케이드 왕 칭호 기록. 같은 week_key는 한 번만 시상합니다.';

-- ---------------------------------------------------------------------------
-- 3. 주간 집계 인덱스 + 운영 확인용 뷰
-- ---------------------------------------------------------------------------
create index if not exists chip_ledger_created_idx
  on public.chip_ledger (created_at desc);

create index if not exists chip_ledger_game_win_idx
  on public.chip_ledger (created_at desc, account_key)
  where delta > 0;

-- 게임에서 딴 칩(양의 순변동)만 집계합니다. 출석·무료 칩·상점 환불은 제외합니다.
create or replace view public.chip_weekly_standings as
select
  date_trunc('week', l.created_at at time zone 'Asia/Seoul')::date as week_start,
  l.account_key,
  (array_agg(l.nickname order by l.created_at desc))[1]            as nickname,
  sum(l.delta)::bigint                                             as chips_won,
  count(*)::bigint                                                 as win_entries
from public.chip_ledger l
where l.delta > 0
  and l.action in ('slot_spin', 'dropball', 'runner', 'blackjack', 'highlow')
group by 1, 2;

comment on view public.chip_weekly_standings is
  'KST 월요일 기준 주차별 게임 칩 획득 합계. 주간 랭킹전과 같은 기준(게임 양의 순변동)입니다.';

-- ---------------------------------------------------------------------------
-- 4. 권한 / RLS — 서버(service_role)만 접근합니다.
-- ---------------------------------------------------------------------------
alter table public.weekly_leaderboard_awards enable row level security;

revoke all on public.weekly_leaderboard_awards from anon, authenticated;
revoke all on public.chip_weekly_standings from anon, authenticated;

grant select, insert, update, delete on public.weekly_leaderboard_awards to service_role;
grant select on public.chip_weekly_standings to service_role;
grant select, insert, update, delete on public.reward_redemptions to service_role;

commit;

-- ---------------------------------------------------------------------------
-- 확인용 쿼리(필요할 때 따로 실행)
-- ---------------------------------------------------------------------------
-- select request_id, nickname, reward_name, cost_points, status, voucher_code, fulfilled_at
--   from public.reward_redemptions order by created_at desc limit 20;
-- select week_start, nickname, chips_won from public.chip_weekly_standings
--  order by week_start desc, chips_won desc limit 20;
-- select week_key, nickname, chips_won, awarded_at from public.weekly_leaderboard_awards
--  order by week_start desc;
