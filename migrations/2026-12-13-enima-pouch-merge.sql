-- 2026-12-13 · 3탄(에니마이) 등급 정리 + 참고가 현실화
-- Supabase 프로젝트 upkwqbooknasjqdjmjhb 에 그대로 적용한 SQL
--
-- 1) 등급 정리
--    전: O~V상 8행(각 1장) 퀼팅 파우치 / W상 캐니스터 4장 / X·Y·Z상 엔스카이 3종(각 31장)
--    후: O상 '퀼팅 파우치 8종 중 랜덤 1' 8장 / P상 캐니스터 4장 / Q·R·S상 엔스카이 3종(각 31장)
--    총 수량은 그대로 120장 + LAST 1장 = 121장
-- 2) 참고가 현실화
--    곶감 봉제인형 3종 22,000 → 28,000 / 곶감 마스코트 8종 10,000 → 16,000
--    블랭킷 18,000 / 퀼팅 파우치 14,000 / 캐니스터 12,000

begin;

delete from ck_prizes
 where series_id = 'enima'
   and grade in ('O','P','Q','R','S','T','U','V');

insert into ck_prizes (series_id, grade, name, value_krw, img, total, remaining)
values ('enima', 'O', '퀼팅 파우치 8종 중 랜덤 1', 14000, 'assets/en-16-o-pouch-chiikawa.webp', 8, 8);

update ck_prizes set grade = 'P' where series_id = 'enima' and grade = 'W';
update ck_prizes set grade = 'Q' where series_id = 'enima' and grade = 'X';
update ck_prizes set grade = 'R' where series_id = 'enima' and grade = 'Y';
update ck_prizes set grade = 'S' where series_id = 'enima' and grade = 'Z';

-- 참고가
update ck_prizes set value_krw = 28000 where series_id = 'enima' and grade in ('C','D','E');
update ck_prizes set value_krw = 16000 where series_id = 'enima' and grade in ('F','G','H','I','J','K','L','M');
update ck_prizes set value_krw = 18000 where series_id = 'enima' and grade = 'N';
update ck_prizes set value_krw = 14000 where series_id = 'enima' and grade = 'O';
update ck_prizes set value_krw = 12000 where series_id = 'enima' and grade = 'P';

-- 검증: 120장 + LAST 1장 = 121장
do $$
declare v_total int;
begin
  select sum(total) into v_total from ck_prizes where series_id = 'enima' and grade <> 'last';
  if v_total <> 120 then
    raise exception '3탄 총량이 120장이 아님 (%장)', v_total;
  end if;
end $$;

commit;
