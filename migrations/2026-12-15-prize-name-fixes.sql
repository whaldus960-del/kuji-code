-- =====================================================================
--  2026-12-15 · 1~4탄 경품 상품명 오류·표기 수정 8건 (이름만 변경)
--  근거: 동그리모 님 측 검수 결과 (실물 대조)
--  원칙: name 만 바꾼다. total / remaining / value_krw / img / id 는 건드리지 않는다.
--        ck_codes·ck_draws·ck_queue 도 건드리지 않는다.
--  짝: 스마트스토어 상세페이지 work/smartstore-detail-per-vol/build.py 동시 반영.
-- =====================================================================
begin;

-- 1~3. 3탄(에니마이) C·D·E상 — 실물은 '귤 먹는' 봉제인형 (기존 '곶감' 표기 오류)
--      F~M상 '곶감 마스코트'는 실물과 일치하므로 그대로 둔다.
update ck_prizes set name = '귤 먹는 봉제인형 치이카와' where series_id = 'enima' and grade = 'C';
update ck_prizes set name = '귤 먹는 봉제인형 하치와레' where series_id = 'enima' and grade = 'D';
update ck_prizes set name = '귤 먹는 봉제인형 우사기'   where series_id = 'enima' and grade = 'E';

-- 4. 1탄(교토) LAST — '게이샤' → '게이코' (마이코·게이코 표기 기준)
update ck_prizes set name = '게이코 마스코트 우사기' where series_id = 'kyoto' and grade = 'last';

-- 5. 2탄(클리닉) J상 — '풍뎅이' → '장수풍뎅이'
update ck_prizes set name = '간호사 장수풍뎅이 마스코트' where series_id = 'clinic' and grade = 'J';

-- 6. 2탄(클리닉) G상 — 접미 '마스코트' 누락 (A~J상 마스코트 표기 통일)
update ck_prizes set name = '간호사 카니(후루혼야) 마스코트' where series_id = 'clinic' and grade = 'G';

-- 7~8. 4탄(우사기) A·B상 — 캐릭터 표기 보강 / 콜론 제거
update ck_prizes set name = '키라메코 테디베어 크리스마스 (우사기)' where series_id = 'usagi' and grade = 'A';
update ck_prizes set name = '극장판 마스코트 우사기'               where series_id = 'usagi' and grade = 'B';

-- 검증: 8건이 정확히 반영되고, 재고·가격·이미지는 그대로인지 확인
do $$
declare
  n int;
  bad int;
begin
  select count(*) into n from ck_prizes
   where (series_id, grade) in (('enima','C'),('enima','D'),('enima','E'),('kyoto','last'),
                                ('clinic','J'),('clinic','G'),('usagi','A'),('usagi','B'));
  if n <> 8 then
    raise exception '대상 행이 8개가 아닙니다: %', n;
  end if;

  select count(*) into bad from ck_prizes
   where (series_id = 'enima' and grade = 'C' and name <> '귤 먹는 봉제인형 치이카와')
      or (series_id = 'enima' and grade = 'D' and name <> '귤 먹는 봉제인형 하치와레')
      or (series_id = 'enima' and grade = 'E' and name <> '귤 먹는 봉제인형 우사기')
      or (series_id = 'kyoto' and grade = 'last' and name <> '게이코 마스코트 우사기')
      or (series_id = 'clinic' and grade = 'J' and name <> '간호사 장수풍뎅이 마스코트')
      or (series_id = 'clinic' and grade = 'G' and name <> '간호사 카니(후루혼야) 마스코트')
      or (series_id = 'usagi' and grade = 'A' and name <> '키라메코 테디베어 크리스마스 (우사기)')
      or (series_id = 'usagi' and grade = 'B' and name <> '극장판 마스코트 우사기');
  if bad <> 0 then
    raise exception '상품명이 반영되지 않은 행이 %개 있습니다', bad;
  end if;
end $$;

commit;

-- 적용 후 확인용 (재고는 변경 전과 같아야 함: 99/99 · 99/99 · 120/120 · 199/199)
-- select series_id, grade, name, total, remaining from ck_prizes
--  where series_id in ('kyoto','clinic','enima','usagi') order by series_id, grade;
