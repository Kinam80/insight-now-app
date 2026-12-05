-- 일일 브리핑 리워드 포인트 유료 열람 (6단계)
--
-- 이 SQL은 선택 사항입니다. 코드는 `analysis_posts.point_cost` 컬럼이 없어도
-- 환경변수 `BRIEFING_POINT_COST`(기본 10)로 동작합니다. 컬럼을 만들면 브리핑마다
-- 가격을 데이터로 남길 수 있고, 관리자 콘솔에서 글별 가격을 조정할 수 있습니다.
--
-- Supabase SQL Editor에서 한 번 실행하세요. 여러 번 실행해도 안전합니다(idempotent).

-- 1) 글별 포인트 가격 컬럼
alter table public.analysis_posts
    add column if not exists point_cost integer;

comment on column public.analysis_posts.point_cost is
    '리워드 포인트 열람 가격(access_type = points). NULL이면 서버 기본값(BRIEFING_POINT_COST, 기본 10P)을 사용합니다.';

-- 2) 이미 무료로 발행된 일일 브리핑을 포인트 유료로 전환
--    (코드도 배포 즉시 같은 정책으로 잠그지만, 저장값을 정리해 두면 화면·통계가 일치합니다.)
update public.analysis_posts
   set access_type = 'points',
       point_cost = 10
 where category = '레포트'
   and (access_type is null or access_type = 'free');

-- 3) 포인트 차감 기록(열람권) 조회를 빠르게 하기 위한 인덱스
--    '열람권'은 point_ledger의 post_unlock 행입니다. dedupe_key 유니크 인덱스
--    (supabase_point_ledger.sql의 point_ledger_dedupe_key_idx)가 중복 차감을 막습니다.
create index if not exists point_ledger_post_unlock_idx
    on public.point_ledger (account_key, action, dedupe_key);

-- 4) 확인
-- select access_type, point_cost, count(*)
--   from public.analysis_posts
--  where category = '레포트'
--  group by 1, 2;
