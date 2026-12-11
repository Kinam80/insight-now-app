-- 정부 보고서: 중복 방지 키 + 투자자 관점 주석 + 포인트 열람 (9단계, 선택 사항)
--
-- 코드는 이 SQL 없이도 동작합니다.
--  * 중복 판정은 `report_key`(발행 연·월, 예: '2026-12')가 있으면 그 값을, 없으면
--    제목에서 계산한 값을 씁니다. → 컬럼이 없어도 중복 저장이 생기지 않습니다.
--  * 주석은 컬럼이 없으면 본문(content) 안에 `## 투자자 관점 주석` 절로 저장됩니다.
--  * 가격은 `point_cost`가 없으면 환경변수 `GOV_REPORT_POINT_COST`(기본 3P)를 씁니다.
--  * 과거 카드는 새 파이프라인 표식이 없어 계속 무료입니다(데이터 수정 없음).
--
-- 실행하면 서버 두 곳(사무실 PC·Render)이 동시에 수집해도 DB가 중복을 막고,
-- 가격·주석을 데이터로 남길 수 있습니다.
-- Supabase SQL Editor에서 한 번 실행하세요. 여러 번 실행해도 안전합니다(idempotent).

-- 1) 수집·발행 메타데이터 컬럼 (모두 추가형, 기존 행은 NULL)
alter table public.gov_stats
    add column if not exists report_key text,        -- 발행 연·월 키 'YYYY-MM'
    add column if not exists annotation text,        -- 투자자 관점 주석(Groq 70B)
    add column if not exists point_cost integer,     -- 이 보고서를 여는 포인트(0=무료)
    add column if not exists published_date text,    -- 원문 발행일(예: 'December 12, 2026')
    add column if not exists source_url text;        -- 원문 링크

comment on column public.gov_stats.report_key is
    '발행 연·월 정규화 키(YYYY-MM). 같은 호(號)의 중복 저장을 막습니다.';
comment on column public.gov_stats.annotation is
    '투자자 관점 주석(대응 전략·리스크 관리). 본문에도 같은 내용이 들어갑니다.';
comment on column public.gov_stats.point_cost is
    '리워드 포인트 열람 가격. NULL이면 새 파이프라인 보고서는 서버 기본값(GOV_REPORT_POINT_COST, 기본 3P), 과거 보고서는 무료입니다.';

-- 2) 같은 호는 한 번만 저장 (두 서버가 동시에 돌아도 안전)
--    report_key가 NULL인 과거 행은 인덱스 대상에서 빠지므로 영향이 없습니다.
create unique index if not exists gov_stats_report_key_idx
    on public.gov_stats (report_key)
    where report_key is not null;

-- 3) 목록 조회(최신순) 인덱스
create index if not exists gov_stats_created_at_idx
    on public.gov_stats (created_at desc);

-- 4) 포인트 열람권(원장) 조회 인덱스
--    열람권은 point_ledger의 gov_report_unlock 행입니다.
--    dedupe_key 유니크 인덱스(supabase_point_ledger.sql)가 중복 차감을 막습니다.
create index if not exists point_ledger_gov_unlock_idx
    on public.point_ledger (account_key, action, dedupe_key);

-- 5) 확인
-- select report_key, point_cost, left(title, 40) as title, created_at
--   from public.gov_stats
--  order by created_at desc
--  limit 5;
--
-- select count(*) filter (where report_key is not null) as keyed,
--        count(*) filter (where report_key is null)     as legacy
--   from public.gov_stats;
