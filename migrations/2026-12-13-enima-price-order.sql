-- 2026-12-13 · 3탄(에니마이) 실거래가 반영 + O/P상 순서 변경
-- Supabase 프로젝트 upkwqbooknasjqdjmjhb 에 그대로 적용한 SQL
--
-- ※ `2026-12-13-enima-pouch-merge.sql` 이후의 최종본입니다. 등급 배치와 참고가는 이 파일이 기준입니다.
--    O상 = 레트로 캐니스터 4종(15,000원) / P상 = 퀼팅 파우치 8종(13,000원)  ← 파우치에서 캐니스터로 순서 교체
--    총 수량은 그대로 120장 + LAST 1장 = 121장

begin;

-- 1) O ↔ P 교체 (파우치 → P, 캐니스터 → O)
update ck_prizes set grade = 'TMP' where series_id = 'enima' and grade = 'O';
update ck_prizes set grade = 'O'   where series_id = 'enima' and grade = 'P';
update ck_prizes set grade = 'P'   where series_id = 'enima' and grade = 'TMP';

-- 2) 참고가 실거래가 반영
update ck_prizes set value_krw = 98000 where series_id = 'enima' and grade = 'last';
update ck_prizes set value_krw = 78000 where series_id = 'enima' and grade = 'A';
update ck_prizes set value_krw = 68000 where series_id = 'enima' and grade = 'B';
update ck_prizes set value_krw = 35000 where series_id = 'enima' and grade in ('C','D','E');
update ck_prizes set value_krw = 23000 where series_id = 'enima' and grade in ('F','G','H','I','J','K','L','M');
update ck_prizes set value_krw = 18000 where series_id = 'enima' and grade = 'N';
update ck_prizes set value_krw = 15000 where series_id = 'enima' and grade = 'O';
update ck_prizes set value_krw = 13000 where series_id = 'enima' and grade = 'P';

-- 3) 검증: 120장 + LAST 1장, O=캐니스터 4장 / P=파우치 8장
do $$
declare v_total int; v_o int; v_p int;
begin
  select sum(total) into v_total from ck_prizes where series_id = 'enima' and grade <> 'last';
  select total into v_o from ck_prizes where series_id = 'enima' and grade = 'O';
  select total into v_p from ck_prizes where series_id = 'enima' and grade = 'P';
  if v_total <> 120 then raise exception '3탄 총량이 120장이 아님 (%장)', v_total; end if;
  if v_o <> 4 then raise exception 'O상(캐니스터)이 4장이 아님 (%장)', v_o; end if;
  if v_p <> 8 then raise exception 'P상(파우치)이 8장이 아님 (%장)', v_p; end if;
end $$;

commit;
