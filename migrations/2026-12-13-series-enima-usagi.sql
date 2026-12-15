-- 2026-12-13 · 3번(에니마이)·4번(우사기) 등록 + 2번 이름에 '컬렉션' 통일
-- Supabase 프로젝트 upkwqbooknasjqdjmjhb 에 그대로 적용한 SQL

begin;

-- 0) 시리즈 시그니처 '컬렉션' 통일 (2번)
update ck_series set name = '아프지마! 치이카와 클리닉 컬렉션' where id = 'clinic';

-- 1) 시리즈 (3번 12,900원 · 120장 / 4번 8,500원 · 199장)
insert into ck_series (id, vol, name, short, cover, price_krw, sort, is_open, opened_at) values
  ('enima', 3, '따끈따끈! 세븐일레븐 에니마이 컬렉션', '에니마이',   'assets/en-cover.webp', 12900, 3, true, now()),
  ('usagi', 4, '우사기천국! 레어 마스코트 컬렉션',     '우사기천국', 'assets/us-cover.webp',  8500, 4, true, now());

-- 2) 3번 — 따끈따끈! 세븐일레븐 에니마이 컬렉션
--    last 1 + 상위 27점(A~W) + 엔스카이 하위 3종 93장(X·Y·Z) = 추첨 풀 120장
insert into ck_prizes (series_id, grade, name, value_krw, img, total, remaining) values
  ('enima', 'last', '아노코 진자시계',                 62000, 'assets/en-01-last-anoko-clock.webp',     1, 1),
  ('enima', 'A',    '코타츠 디오라마 피규어',           39000, 'assets/en-02-a-kotatsu-diorama.webp',    1, 1),
  ('enima', 'B',    '코끼리 가습기',                   42000, 'assets/en-03-b-elephant-humidifier.webp', 1, 1),
  -- 2026-12-15 표기 수정: C~E상은 실물이 '귤 먹는' 봉제인형 (F~M상 곶감 마스코트는 실물과 일치)
  ('enima', 'C',    '귤 먹는 봉제인형 치이카와',         22000, 'assets/en-04-c-plush-chiikawa.webp',     1, 1),
  ('enima', 'D',    '귤 먹는 봉제인형 하치와레',         22000, 'assets/en-05-d-plush-hachiware.webp',    1, 1),
  ('enima', 'E',    '귤 먹는 봉제인형 우사기',           22000, 'assets/en-06-e-plush-usagi.webp',        1, 1),
  ('enima', 'F',    '곶감 마스코트 치이카와',           10000, 'assets/en-07-f-mascot-chiikawa.webp',    1, 1),
  ('enima', 'G',    '곶감 마스코트 하치와레',           10000, 'assets/en-08-g-mascot-hachiware.webp',   1, 1),
  ('enima', 'H',    '곶감 마스코트 우사기',             10000, 'assets/en-09-h-mascot-usagi.webp',       1, 1),
  ('enima', 'I',    '곶감 마스코트 모몽가',             10000, 'assets/en-10-i-mascot-momonga.webp',     1, 1),
  ('enima', 'J',    '곶감 마스코트 쿠리만쥬',           10000, 'assets/en-11-j-mascot-kurimanju.webp',   1, 1),
  ('enima', 'K',    '곶감 마스코트 랏코',               10000, 'assets/en-12-k-mascot-rakko.webp',       1, 1),
  ('enima', 'L',    '곶감 마스코트 시사',               10000, 'assets/en-13-l-mascot-shisa.webp',       1, 1),
  ('enima', 'M',    '곶감 마스코트 카니(후루혼야)',     10000, 'assets/en-14-m-mascot-kani.webp',        1, 1),
  ('enima', 'N',    '블랭킷 2종(A·B) 중 1',             13000, 'assets/en-15-n-blanket.webp',            2, 2),
  ('enima', 'O',    '퀼팅 파우치 치이카와',             11000, 'assets/en-16-o-pouch-chiikawa.webp',     1, 1),
  ('enima', 'P',    '퀼팅 파우치 하치와레',             11000, 'assets/en-17-p-pouch-hachiware.webp',    1, 1),
  ('enima', 'Q',    '퀼팅 파우치 우사기',               11000, 'assets/en-18-q-pouch-usagi.webp',        1, 1),
  ('enima', 'R',    '퀼팅 파우치 모몽가',               11000, 'assets/en-19-r-pouch-momonga.webp',      1, 1),
  ('enima', 'S',    '퀼팅 파우치 쿠리만쥬',             11000, 'assets/en-20-s-pouch-kurimanju.webp',    1, 1),
  ('enima', 'T',    '퀼팅 파우치 랏코',                 11000, 'assets/en-21-t-pouch-rakko.webp',        1, 1),
  ('enima', 'U',    '퀼팅 파우치 시사',                 11000, 'assets/en-22-u-pouch-shisa.webp',        1, 1),
  ('enima', 'V',    '퀼팅 파우치 카니(후루혼야)',       11000, 'assets/en-23-v-pouch-kani.webp',         1, 1),
  ('enima', 'W',    '레트로 캐니스터 4종 중 1',          9000, 'assets/en-24-w-canister.webp',           4, 4),
  ('enima', 'X',    '엔스카이 치이카와 아크릴 스탠드 12종',   1500, 'assets/ky-12-k-acrylic-stand.webp',      31, 31),
  ('enima', 'Y',    '엔스카이 치이카와 아크릴미니 키체인 3',  1260, 'assets/ky-13-l-acrylic-keychain.webp',   31, 31),
  ('enima', 'Z',    '엔스카이 치이카와 반짝이 스티커 컬렉션 3', 1400, 'assets/ky-14-m-sticker-collection.webp', 31, 31);

-- 3) 4번 — 우사기천국! 레어 마스코트 컬렉션
--    last 1 + SP1~SP7 7점 + A~H 8점 + 하위 3종 184장(I·J·K) = 추첨 풀 199장
insert into ck_prizes (series_id, grade, name, value_krw, img, total, remaining) values
  ('usagi', 'last', '9090 (갸루) 우사기',             169000, 'assets/us-01-last-9090-gyaru-usagi.webp',   1, 1),
  ('usagi', 'SP1',  '크리스마스 트리 마스코트',           54000, 'assets/us-02-sp1-xmas-tree.webp',           1, 1),
  ('usagi', 'SP2',  '포동포동 손바닥 인형',               54000, 'assets/us-03-sp2-palm-plush.webp',          1, 1),
  ('usagi', 'SP3',  '베이비 포대기 인형',                 46000, 'assets/us-04-sp3-baby-wrap-plush.webp',     1, 1),
  ('usagi', 'SP4',  '산리오 폼폼푸린 우사기',             43000, 'assets/us-05-sp4-pompompurin-usagi.webp',   1, 1),
  ('usagi', 'SP5',  '포켓 도시락 마스코트',               43000, 'assets/us-06-sp5-pocket-bento.webp',        1, 1),
  ('usagi', 'SP6',  'PUN. 마스코트 키링',                 39000, 'assets/us-07-sp6-pun-keyring.webp',         1, 1),
  ('usagi', 'SP7',  '별에 소원을... 마스코트',            39000, 'assets/us-08-sp7-wish-star.webp',           1, 1),
  ('usagi', 'A',    '키라메코 테디베어 크리스마스 (우사기)', 36000, 'assets/us-09-a-kiramekko-teddy.webp',       1, 1),  -- 2026-12-15 캐릭터 표기 보강
  ('usagi', 'B',    '극장판 마스코트 우사기',              35000, 'assets/us-10-b-movie-usagi.webp',           1, 1),  -- 2026-12-15 콜론 제거
  ('usagi', 'C',    '우라야하보우즈 마스코트',            35000, 'assets/us-11-c-urayahabouzu.webp',          1, 1),
  ('usagi', 'D',    '베이비 별 포대기 마스코트',          33000, 'assets/us-12-d-baby-star-wrap.webp',        1, 1),
  ('usagi', 'E',    '또렷한 눈 우사기',                   33000, 'assets/us-13-e-sukkiri-eye.webp',           1, 1),
  ('usagi', 'F',    '크리스마스 요정 마스코트',           32000, 'assets/us-14-f-xmas-fairy.webp',            1, 1),
  ('usagi', 'G',    '드루피이어드(늘어진 귀)',            28000, 'assets/us-15-g-droopy-ear.webp',            1, 1),
  ('usagi', 'H',    '파크 미니 마스코트 키링',            27000, 'assets/us-16-h-park-mini-keyring.webp',     1, 1),
  ('usagi', 'I',    '엔스카이 치이카와 아크릴 스탠드 12종',   1500, 'assets/ky-12-k-acrylic-stand.webp',         62, 62),
  ('usagi', 'J',    '엔스카이 치이카와 아크릴미니 키체인 3',  1260, 'assets/ky-13-l-acrylic-keychain.webp',      61, 61),
  ('usagi', 'K',    '엔스카이 치이카와 반짝이 스티커 컬렉션 3', 1400, 'assets/ky-14-m-sticker-collection.webp',    61, 61);

commit;

-- 4) 라인업 정렬: LAST → SP1~SP7 → A~Z (기존엔 SP가 A~K 뒤로 밀렸음)
create or replace function ck_public_lineup(p_series text)
returns jsonb
language sql stable security definer set search_path = public
as $$
  select coalesce(jsonb_agg(y order by y.o2 collate "C"), '[]'::jsonb)
  from (
    select p.grade, p.name, p.value_krw, p.img, p.total, p.remaining,
           case when p.grade = 'last'                then '0'
                when p.grade ~ '^SP[0-9]+$'         then '1' || lpad(substring(p.grade from 3), 2, '0')
                else '2' || p.grade end as o2
    from ck_prizes p
    join ck_series s on s.id = p.series_id
    where p.series_id = p_series and s.is_open
  ) y;
$$;
