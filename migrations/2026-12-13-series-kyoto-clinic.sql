-- 2026-12-13 · 시범판 정리 + 1번(교토)·2번(클리닉) 등록
-- Supabase 프로젝트 upkwqbooknasjqdjmjhb 에 그대로 적용한 SQL

-- 포코코드 정리 + 1·2번 시리즈 등록 (2026-12-13)
begin;

-- 1) 시범판·테스트 이력 정리 (chiikawa/pokemon/pokemon_card + 테스트 코드 9건 · 뽑기 6건)
delete from ck_draws;
delete from ck_codes;
delete from ck_prizes;
delete from ck_series;

-- 2) 시리즈
insert into ck_series (id, vol, name, short, cover, price_krw, sort, is_open, opened_at) values
  ('kyoto',  1, '일본한정! 모구모구 교토 컬렉션', '모구모구 교토', 'assets/ky-cover.webp', 11900, 1, true, now()),
  ('clinic', 2, '아프지마! 치이카와 클리닉',       '치이카와 클리닉', 'assets/cl-cover.webp', 10900, 2, true, now());

-- 3) 1번 — 일본한정! 모구모구 교토 컬렉션 (last 1 + A~M 99장)
insert into ck_prizes (series_id, grade, name, value_krw, img, total, remaining) values
  ('kyoto', 'last', '게이코 마스코트 우사기',            55000, 'assets/ky-01-last-geisha-usagi.webp',     1, 1),  -- 2026-12-15 표기 수정(게이샤→게이코)
  ('kyoto', 'A',    '마이코 마스코트 하치와레',          52000, 'assets/ky-02-a-maiko-hachiware.webp',     1, 1),
  ('kyoto', 'B',    '마이코 마스코트 치이카와',          50000, 'assets/ky-03-b-maiko-chiikawa.webp',      1, 1),
  ('kyoto', 'C',    '화복 마스코트 치이카와',            40000, 'assets/ky-04-c-wafuku-chiikawa.webp',     1, 1),
  ('kyoto', 'D',    '화복 마스코트 하치와레',            40000, 'assets/ky-05-d-wafuku-hachiware.webp',    1, 1),
  ('kyoto', 'E',    '화복 마스코트 우사기',              40000, 'assets/ky-06-e-wafuku-usagi.webp',        1, 1),
  ('kyoto', 'F',    '화복 마스코트 모몽가',              40000, 'assets/ky-07-f-wafuku-momonga.webp',      1, 1),
  ('kyoto', 'G',    '화복 마스코트 시사',                40000, 'assets/ky-08-g-wafuku-shisa.webp',        1, 1),
  ('kyoto', 'H',    '화복 마스코트 카니(후루혼야)',      40000, 'assets/ky-09-h-wafuku-furuhonya.webp',    1, 1),
  ('kyoto', 'I',    '화복 마스코트 쿠리만주',            38000, 'assets/ky-10-i-wafuku-kurimanju.webp',    1, 1),
  ('kyoto', 'J',    '화복 마스코트 랏코',                40000, 'assets/ky-11-j-wafuku-rakko.webp',        1, 1),
  ('kyoto', 'K',    '엔스카이 치이카와 아크릴 스탠드 12종',      1500, 'assets/ky-12-k-acrylic-stand.webp',      30, 30),
  ('kyoto', 'L',    '엔스카이 치이카와 아크릴미니 키체인 3',     1260, 'assets/ky-13-l-acrylic-keychain.webp',   30, 30),
  ('kyoto', 'M',    '엔스카이 치이카와 반짝이 스티커 컬렉션 3',  1400, 'assets/ky-14-m-sticker-collection.webp', 29, 29);

-- 4) 2번 — 아프지마! 치이카와 클리닉 (last 1 + A~M 99장)
insert into ck_prizes (series_id, grade, name, value_krw, img, total, remaining) values
  ('clinic', 'last', '간호사 우사기 마스코트',        41000, 'assets/cl-01-last-nurse-usagi.webp',      1, 1),
  ('clinic', 'A',    '닥터 우사기 마스코트',          39000, 'assets/cl-02-a-doctor-usagi.webp',        1, 1),
  ('clinic', 'B',    '간호사 치이카와 마스코트',      35000, 'assets/cl-03-b-nurse-chiikawa.webp',      1, 1),
  ('clinic', 'C',    '간호사 하치와레 마스코트',      34000, 'assets/cl-04-c-nurse-hachiware.webp',     1, 1),
  ('clinic', 'D',    '간호사 쿠리만쥬 마스코트',      34000, 'assets/cl-05-d-nurse-kurimanju.webp',     1, 1),
  ('clinic', 'E',    '간호사 모몽가 마스코트',        32000, 'assets/cl-06-e-nurse-momonga.webp',       1, 1),
  ('clinic', 'F',    '닥터 랏코 마스코트',            32000, 'assets/cl-07-f-doctor-rakko.webp',        1, 1),
  ('clinic', 'G',    '간호사 카니(후루혼야) 마스코트',  32000, 'assets/cl-08-g-nurse-furuhonya.webp',     1, 1),  -- 2026-12-15 접미 통일
  ('clinic', 'H',    '간호사 시사 마스코트',          30000, 'assets/cl-09-h-nurse-shisa.webp',         1, 1),
  ('clinic', 'I',    '간호사 아노코 마스코트',        27000, 'assets/cl-10-i-nurse-anoko.webp',         1, 1),
  ('clinic', 'J',    '간호사 장수풍뎅이 마스코트',      25000, 'assets/cl-11-j-nurse-kabutomushi.webp',   1, 1),  -- 2026-12-15 표기 수정(풍뎅이→장수풍뎅이)
  ('clinic', 'K',    '엔스카이 치이카와 아크릴 스탠드 12종',      1500, 'assets/ky-12-k-acrylic-stand.webp',      30, 30),
  ('clinic', 'L',    '엔스카이 치이카와 아크릴미니 키체인 3',     1260, 'assets/ky-13-l-acrylic-keychain.webp',   30, 30),
  ('clinic', 'M',    '엔스카이 치이카와 반짝이 스티커 컬렉션 3',  1400, 'assets/ky-14-m-sticker-collection.webp', 29, 29);

commit;
