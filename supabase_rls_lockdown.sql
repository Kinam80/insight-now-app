-- =============================================================================
-- insight-now-app · Supabase RLS 전면 잠금 (2026-12-12)
-- 대상: Supabase 프로젝트 `insight-now` (ckzaqaxhzbqydiwrbkas)
-- 실행: Supabase 콘솔 → SQL Editor 에 이 파일 전체를 붙여넣고 한 번 실행.
--       여러 번 실행해도 안전합니다(멱등).
-- =============================================================================
--
-- 왜 필요한가
--   Supabase 보안 경고 메일(2026-12-08, "rls_disabled_in_public")대로
--   Row-Level Security 가 꺼진 public 테이블이 있어, 공개(anon) 키만 있으면
--   누구나 그 데이터를 읽고 고치고 지울 수 있었습니다.
--
--   공개 키는 이미 공개 저장소의 옛 커밋(.env)과 Flutter 앱 코드에 들어 있어
--   "비밀"이 아닙니다. 그러므로 DB 쪽에서 이 키로는 아무것도 못 하게 막아야 합니다.
--
-- 이 스크립트의 전제 (앱이 깨지지 않는 이유)
--   1) 이 앱의 데이터 접근은 전부 FastAPI 서버(`api.hancum.com` → Render)가 합니다.
--      서버는 **서버 전용 키(service_role)** 로만 public 테이블을 읽고 씁니다.
--      (`app/database.py` 의 `supabase_admin`. 게시글·결제·ETF·정부통계도
--      2026-12-11 커밋에서 admin 으로 통일했습니다.)
--   2) service_role 은 RLS 를 우회(bypassrls)하므로, 아래처럼 anon 권한만 회수해도
--      서버 API 는 그대로 동작합니다.
--   3) Flutter 앱은 Supabase **Auth(로그인 대체 경로)** 만 씁니다
--      (`signInWithPassword`, `resetPasswordForEmail`). Auth 는 `auth` 스키마라
--      이 스크립트의 영향을 받지 않습니다. 앱은 public 테이블을 직접 읽지 않습니다.
--   4) 그래서 anon/authenticated 에게는 public 테이블 권한을 하나도 주지 않습니다.
--      (RLS 정책을 만들어 주는 대신 "정책 없음 = 전면 차단" 을 씁니다.)
--
-- 이 스크립트가 하는 일
--   1) public 의 모든 테이블에 RLS 를 켜고, anon·authenticated·PUBLIC 권한을 회수
--   2) public 의 모든 뷰/구체화 뷰에서 anon·authenticated 권한 회수
--      (뷰는 기본값이 "만든 사람 권한"이라 RLS 를 우회해 원본 테이블을 노출할 수 있음
--       → security_invoker 켜기)
--   3) 시퀀스·함수(RPC) 권한 회수 → anon 이 `point_ledger_append` 같은 RPC 를
--      직접 호출해 원장을 건드릴 수 없게 함
--   4) 앱이 쓰는 테이블에만 service_role 권한을 명시적으로 부여
--   5) 앞으로 만들어질 객체에도 같은 기본값 적용(재발 방지)
--   6) 끝에서 RLS 상태 점검 결과를 SELECT 로 보여 줌
--
-- 주의
--   * `FORCE ROW LEVEL SECURITY` 는 일부러 쓰지 않았습니다. 쓰면 SQL Editor 의
--     postgres(테이블 소유자)까지 RLS 에 걸려, 나중에 콘솔에서 직접 조회·수정할 때
--     빈 결과가 나와 불편해집니다. 소유자·service_role 만 RLS 를 우회합니다.
--   * 되돌리려면 해당 테이블에 `alter table public.<이름> disable row level security;`
--     와 `revoke ... / grant ...` 를 반대로 실행하면 됩니다. (RLS 를 다시 끄는 것은
--     보안 경고를 되살리는 일이니 권장하지 않습니다.)
-- =============================================================================

begin;

-- -----------------------------------------------------------------------------
-- 1) 테이블 · 뷰 · 구체화 뷰
-- -----------------------------------------------------------------------------
do $$
declare
  r record;
begin
  -- 1-1) 일반 테이블: RLS 켜기 + 공개 역할 권한 회수 + 서버 역할 조회 허용
  for r in
    select c.relname
    from pg_class c
    join pg_namespace n on n.oid = c.relnamespace
    where n.nspname = 'public'
      and c.relkind in ('r', 'p')
  loop
    execute format('alter table public.%I enable row level security', r.relname);
    execute format('revoke all on table public.%I from anon, authenticated, public', r.relname);
    execute format('grant select on table public.%I to service_role', r.relname);
  end loop;

  -- 1-2) 뷰: 공개 역할 권한 회수 + 원본 테이블의 RLS 를 따르게(security_invoker)
  for r in
    select c.relname
    from pg_class c
    join pg_namespace n on n.oid = c.relnamespace
    where n.nspname = 'public'
      and c.relkind = 'v'
  loop
    execute format('revoke all on table public.%I from anon, authenticated, public', r.relname);
    execute format('grant select on table public.%I to service_role', r.relname);
    begin
      execute format('alter view public.%I set (security_invoker = true)', r.relname);
    exception
      when others then
        -- 아주 오래된 PostgreSQL(15 미만)에서는 지원하지 않습니다. 권한 회수만으로 충분합니다.
        null;
    end;
  end loop;

  -- 1-3) 구체화 뷰: 결과를 담고 있어 RLS 가 없으므로 공개 역할 권한만 회수
  for r in
    select c.relname
    from pg_class c
    join pg_namespace n on n.oid = c.relnamespace
    where n.nspname = 'public'
      and c.relkind = 'm'
  loop
    execute format('revoke all on table public.%I from anon, authenticated, public', r.relname);
    execute format('grant select on table public.%I to service_role', r.relname);
  end loop;
end
$$;

-- -----------------------------------------------------------------------------
-- 2) 앱(FastAPI)이 실제로 읽고 쓰는 테이블: service_role 에 DML 명시 부여
--    (없는 테이블이 있어도 스크립트가 멈추지 않도록 존재 여부를 확인하고 부여)
-- -----------------------------------------------------------------------------
do $$
declare
  t text;
  app_tables text[] := array[
    -- 인증·커뮤니티·결제
    'users', 'analysis_posts', 'ai_news', 'chat_messages',
    'payments', 'post_purchases', 'subscriptions',
    -- 시장 데이터·정부 통계
    'gov_stats', 'etf_registry', 'etf_data',
    -- 리워드 포인트 원장
    'point_ledger', 'user_point_status',
    -- 게임 칩 원장·명예 상점·기프티콘 교환
    'chip_ledger', 'user_honor_items', 'reward_redemptions',
    -- 주간 랭킹·아레나
    'weekly_leaderboard_awards',
    'arena_characters', 'arena_inventory', 'arena_battles',
    'arena_stage_progress', 'arena_stage_doubles',
    'arena_boss_drops', 'arena_item_supply', 'arena_loot_events'
  ];
begin
  foreach t in array app_tables loop
    if to_regclass(format('public.%I', t)) is not null then
      execute format('grant select, insert, update, delete on table public.%I to service_role', t);
    end if;
  end loop;
end
$$;

-- -----------------------------------------------------------------------------
-- 3) 시퀀스 (identity/auto increment): anon 이 nextval 로 채번하지 못하게
-- -----------------------------------------------------------------------------
do $$
declare
  r record;
begin
  for r in
    select c.relname
    from pg_class c
    join pg_namespace n on n.oid = c.relnamespace
    where n.nspname = 'public'
      and c.relkind = 'S'
  loop
    execute format('revoke all on sequence public.%I from anon, authenticated, public', r.relname);
    execute format('grant usage, select on sequence public.%I to service_role', r.relname);
  end loop;
end
$$;

-- -----------------------------------------------------------------------------
-- 4) 함수(RPC): anon 이 원장 함수를 직접 호출하지 못하게
--    (함수는 기본적으로 PUBLIC 에 EXECUTE 가 열려 있어 anon 도 부를 수 있었습니다)
-- -----------------------------------------------------------------------------
do $$
declare
  r record;
begin
  for r in
    select p.proname, pg_get_function_identity_arguments(p.oid) as args
    from pg_proc p
    join pg_namespace n on n.oid = p.pronamespace
    where n.nspname = 'public'
  loop
    -- 함수·집계 함수·프로시저를 한꺼번에 다루기 위해 ROUTINE 을 씁니다.
    -- (회수와 부여는 한 묶음으로: 하나가 실패하면 둘 다 되돌려 서버 권한이 사라지지 않게)
    begin
      execute format(
        'revoke all on routine public.%I(%s) from anon, authenticated, public',
        r.proname, r.args
      );
      execute format(
        'grant execute on routine public.%I(%s) to service_role',
        r.proname, r.args
      );
    exception
      when others then
        -- 확장이 만든 특수 객체처럼 ROUTINE 문법으로 다룰 수 없는 경우는 건너뜁니다.
        null;
    end;
  end loop;
end
$$;

-- -----------------------------------------------------------------------------
-- 5) 앞으로 만들어지는 테이블·시퀀스·함수의 기본 권한 (재발 방지)
--    Supabase 대시보드에서 테이블을 새로 만들어도 anon 에게 자동으로 열리지 않습니다.
--    나중에 앱 클라이언트에서 Supabase JS/Flutter 로 직접 읽어야 할 테이블이 생기면,
--    그때 그 테이블만 `grant select on public.<이름> to authenticated;` 처럼 따로 열면 됩니다.
-- -----------------------------------------------------------------------------
alter default privileges in schema public revoke all on tables from anon, authenticated;
alter default privileges in schema public revoke all on sequences from anon, authenticated;
alter default privileges in schema public revoke execute on functions from anon, authenticated, public;
alter default privileges in schema public grant select, insert, update, delete on tables to service_role;

commit;

-- -----------------------------------------------------------------------------
-- 6) 확인: 모든 public 테이블이 RLS 켜짐으로 나오면 성공
-- -----------------------------------------------------------------------------
select
  c.relname                                        as 테이블,
  case when c.relrowsecurity then 'RLS 켜짐'
       else 'RLS 꺼짐 ⚠️' end                       as 상태
from pg_class c
join pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'public'
  and c.relkind in ('r', 'p')
order by c.relrowsecurity, c.relname;

-- (참고) 남은 공개 권한이 있는지 표로 확인하고 싶으면 아래도 실행해 보세요.
-- select table_name, grantee, string_agg(privilege_type, ', ') as 권한
--   from information_schema.role_table_grants
--  where table_schema = 'public' and grantee in ('anon', 'authenticated', 'PUBLIC')
--  group by table_name, grantee
--  order by table_name;
