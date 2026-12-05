-- 일일 브리핑 리워드 포인트 유료 열람 (6단계, 선택 사항)
--
-- 코드는 이 SQL 없이도 동작합니다.
--  * `analysis_posts.point_cost` 컬럼이 없으면 가격은 환경변수
--    `BRIEFING_POINT_COST`(기본 10P)를 씁니다.
--  * 잠금 여부는 저장된 access_type이 아니라 레포트 카테고리/회차 접두사로 판정합니다.
--
-- 실행하면 글별 가격을 데이터로 남길 수 있고, 기존 브리핑의 저장값도 정리됩니다.
-- Supabase SQL Editor에서 한 번 실행하세요. 여러 번 실행해도 안전합니다(idempotent).

-- 1) 글별 포인트 가격 컬럼
alter table public.analysis_posts
    add column if not exists point_cost integer;

comment on column public.analysis_posts.point_cost is
    '리워드 포인트 열람 가격. NULL이면 서버 기본값(BRIEFING_POINT_COST, 기본 10P)을 사용합니다.';

-- 2) 이미 무료로 발행된 일일 브리핑을 포인트 유료 정책으로 전환
--    `analysis_posts.access_type`은 postgres enum `post_access`(free/premium_only/paid_single)라
--    'points' 값을 저장할 수 없습니다. 브리핑은 저장할 때 `paid_single`을 쓰고,
--    읽을 때 카테고리(레포트) 기준으로 API가 `access_type="points"`를 돌려줍니다.
update public.analysis_posts
   set access_type = 'paid_single',
       point_cost = coalesce(point_cost, 10)
 where category = '레포트'
   and (access_type is null or access_type = 'free');

-- 3) 포인트 차감 기록(열람권) 조회용 인덱스
--    '열람권'은 point_ledger의 post_unlock 행입니다. dedupe_key 유니크 인덱스
--    (supabase_point_ledger.sql의 point_ledger_dedupe_key_idx)가 중복 차감을 막습니다.
create index if not exists point_ledger_post_unlock_idx
    on public.point_ledger (account_key, action, dedupe_key);

-- 4) (선택) 나중에 enum에 'points'를 추가하고 싶다면 아래를 실행한 뒤
--    코드의 STORED_POINTS_ACCESS를 'points'로 바꾸면 됩니다.
-- alter type public.post_access add value if not exists 'points';

-- 5) 확인
-- select access_type, point_cost, count(*)
--   from public.analysis_posts
--  where category = '레포트'
--  group by 1, 2;
