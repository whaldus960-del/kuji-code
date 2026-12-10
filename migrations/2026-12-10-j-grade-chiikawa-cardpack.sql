-- ============================================================
--  2026-12-10 · J등급(맨 아래상) 개편
--  포켓몬 카드 낱장(1,000원) → 치이카와 클리어 카드 컬렉션 2 1팩(1,400원)
--  · 대상: 1탄 chiikawa (99장 박스 중 90장)
--  · 수량(90장)·시리즈 구성은 그대로, 상품명·참고가·이미지만 바꿉니다.
--  실행: python3 tools/dbq.py -f migrations/2026-12-10-j-grade-chiikawa-cardpack.sql
--  주의: 이 시점 ck_draws 0건(테스트 데이터 정리 완료) 상태에서 실행했습니다.
--        이미 J를 뽑은 기록이 쌓인 뒤에 실행하면 과거 기록의 상품명과
--        현재 라인업 설명이 어긋나므로, 재고가 소진되기 전에만 실행하세요.
-- ============================================================

update ck_prizes
   set name      = '치이카와 클리어 카드 컬렉션 2 (1팩)',
       value_krw = 1400,
       img       = 'assets/ci-22-chiikawa-card-pack.webp'
 where series_id = 'chiikawa'
   and grade     = 'J';

-- 확인
select series_id, grade, name, value_krw, total, remaining, img
  from ck_prizes
 where series_id = 'chiikawa'
 order by case when grade = 'last' then 0 else 1 end, grade;
