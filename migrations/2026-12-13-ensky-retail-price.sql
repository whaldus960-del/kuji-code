-- 2026-12-13 · 엔스카이 하위상 3종 한국 소매 참고가 반영 (1~4탄 전체)
-- Supabase 프로젝트 upkwqbooknasjqdjmjhb 에 그대로 적용한 SQL
--
-- 기존 참고가는 일본 엔화 소매가를 그대로 원화로 옮긴 값이라 실제 한국 소매가보다 낮았음.
-- 한국 판매가 기준으로 상향:
--   엔스카이 치이카와 아크릴 스탠드 12종          1,500 → 3,000원
--   엔스카이 치이카와 아크릴미니 키체인 3         1,260 → 3,000원
--   엔스카이 치이카와 반짝이 스티커 컬렉션 3      1,400 → 2,500원
-- 대상: kyoto(1탄) · clinic(2탄) · enima(3탄) · usagi(4탄) — 12행

begin;

update ck_prizes set value_krw = 3000
  where name = '엔스카이 치이카와 아크릴 스탠드 12종';

update ck_prizes set value_krw = 3000
  where name = '엔스카이 치이카와 아크릴미니 키체인 3';

update ck_prizes set value_krw = 2500
  where name = '엔스카이 치이카와 반짝이 스티커 컬렉션 3';

-- 검증: 3종 × 4시리즈 = 12행, 각 값 일치
do $$
declare v_n int;
begin
  select count(*) into v_n from ck_prizes
   where name = '엔스카이 치이카와 아크릴 스탠드 12종' and value_krw = 3000;
  if v_n <> 4 then raise exception '아크릴 스탠드 3000원 반영 %건', v_n; end if;

  select count(*) into v_n from ck_prizes
   where name = '엔스카이 치이카와 아크릴미니 키체인 3' and value_krw = 3000;
  if v_n <> 4 then raise exception '아크릴미니 키체인 3000원 반영 %건', v_n; end if;

  select count(*) into v_n from ck_prizes
   where name = '엔스카이 치이카와 반짝이 스티커 컬렉션 3' and value_krw = 2500;
  if v_n <> 4 then raise exception '반짝이 스티커 2500원 반영 %건', v_n; end if;
end $$;

commit;
