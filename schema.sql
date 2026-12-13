-- =====================================================================
--  KUJI CODE · 교환코드 전용 뽑기 — 실서비스 스키마 (ck_ 격리)
--  · 대상 프로젝트: 포코쿠지와 같은 Supabase 프로젝트(무료 한도) — 관리자 토큰이
--    프로젝트 스코프라 새 프로젝트 생성 권한이 없어, brief 의 대체안대로
--    기존 프로젝트에 ck_ 접두사 테이블만 만들어 논리·물리적으로 분리했습니다.
--  · 포코쿠지 테이블(users·orders·boxes·kuji_*·series·jodong_* 등)은
--    읽지도 쓰지도 않습니다. 이 파일 전체가 ck_ 테이블만 다룹니다.
--  · 고객 화면은 테이블 직접 접근 없이 SECURITY DEFINER RPC만 호출합니다.
--    테이블은 RLS + 정책 없음(=전면 차단) + anon/authenticated 권한 회수.
--  · 관리자 인증: Supabase Auth 계정을 새로 만들 수 없는 환경이라
--    서버(DB) 안에서 검증하는 관리자 패스프레이즈(pgcrypto bcrypt)로 처리합니다.
--    실패 8회/10분 초과 시 10분간 잠깁니다. (클라이언트 비교 아님)
-- =====================================================================

create extension if not exists pgcrypto with schema extensions;
-- Supabase 는 pgcrypto 를 extensions 스키마에 둡니다 → 함수 호출은 extensions.crypt()

-- ---------------------------------------------------------------------
-- 1. 테이블
-- ---------------------------------------------------------------------
create table if not exists ck_series (
  id           text primary key,              -- 'chiikawa' | 'pokemon' | 'pokemon_card'
  vol          int  not null,
  name         text not null,                 -- 정식 시리즈명
  short        text not null,                 -- 화면용 짧은 이름
  cover        text not null,                 -- 표지 이미지 경로
  price_krw    int  not null default 0,       -- 1장 판매가(스마트스토어 기준)
  sort         int  not null default 0,
  is_open      boolean not null default false,
  opened_at    timestamptz,
  created_at   timestamptz not null default now()
);

create table if not exists ck_prizes (
  id           uuid primary key default gen_random_uuid(),
  series_id    text not null references ck_series(id) on delete cascade,
  grade        text not null,                 -- 'last' | 'A' | 'B' ...
  name         text not null,
  value_krw    int  not null default 0,       -- 참고가(정가 아님)
  img          text not null,
  total        int  not null,                 -- 이번 박스 총 수량
  remaining    int  not null,                 -- 남은 수량
  unique (series_id, grade)
);

create table if not exists ck_codes (
  code          text primary key,             -- POKO-XXXX-XXXX (기존 CHII- 호환)
  series_id     text not null references ck_series(id),
  tickets       int  not null check (tickets between 1 and 30),
  used          int  not null default 0,
  buyer_name    text,                         -- 구매자 닉네임(메모)
  shop_order_no text,                         -- 네이버 주문번호
  memo          text,
  revoked       boolean not null default false,
  created_at    timestamptz not null default now(),
  last_draw_at  timestamptz
);

create table if not exists ck_draws (
  id            uuid primary key default gen_random_uuid(),
  code          text not null references ck_codes(code) on delete cascade,
  series_id     text not null references ck_series(id),
  grade         text not null,
  prize_name    text not null,
  prize_img     text,
  value_krw     int  not null default 0,
  buyer_name    text,
  shop_order_no text,
  ticket_no     int,                        -- 뽑은 티켓 번호 (1 ~ 박스 총장수)
  drawn_at      timestamptz not null default now(),
  ship_status   text not null default 'pending' check (ship_status in ('pending','shipped')),
  shipped_at    timestamptz,
  courier       text,
  tracking_no   text
);

-- 관리자 패스프레이즈 (1행 고정, bcrypt 해시만 저장)
create table if not exists ck_admin_pin (
  id          int primary key default 1 check (id = 1),
  pin_hash    text not null,
  updated_at  timestamptz not null default now()
);

-- 관리자 인증 실패 기록 (레이트리밋)
create table if not exists ck_admin_fails (
  id  bigserial primary key,
  at  timestamptz not null default now()
);

create index if not exists ck_draws_drawn_idx  on ck_draws (drawn_at desc);
create index if not exists ck_draws_ship_idx   on ck_draws (ship_status, drawn_at desc);
create unique index if not exists ck_draws_ticket_uniq on ck_draws (series_id, ticket_no) where ticket_no is not null;
create index if not exists ck_codes_order_idx  on ck_codes (shop_order_no);
create index if not exists ck_codes_created_idx on ck_codes (created_at desc);

-- ---------------------------------------------------------------------
-- 2. RLS — 테이블 직접 접근 전면 차단 (RPC만 허용)
-- ---------------------------------------------------------------------
alter table ck_series     enable row level security;
alter table ck_prizes     enable row level security;
alter table ck_codes      enable row level security;
alter table ck_draws      enable row level security;
alter table ck_admin_pin  enable row level security;
alter table ck_admin_fails enable row level security;

revoke all on ck_series, ck_prizes, ck_codes, ck_draws, ck_admin_pin, ck_admin_fails from anon, authenticated;
revoke all on sequence ck_admin_fails_id_seq from anon, authenticated;

-- ---------------------------------------------------------------------
-- 3. 관리자 인증 (서버측 검증 · 실패 레이트리밋)
-- ---------------------------------------------------------------------
create or replace function ck_check_pin(p_pin text)
returns boolean
language plpgsql security definer set search_path = public
as $$
declare
  h     text;
  fails int;
begin
  delete from ck_admin_fails where at < now() - interval '1 day';

  select count(*) into fails from ck_admin_fails where at > now() - interval '10 minutes';
  if fails >= 8 then
    raise exception 'too_many_attempts';
  end if;

  select pin_hash into h from ck_admin_pin where id = 1;
  if h is null then
    raise exception 'pin_not_set';
  end if;

  if coalesce(p_pin, '') <> '' and extensions.crypt(p_pin, h) = h then
    delete from ck_admin_fails where true;
    return true;
  end if;

  insert into ck_admin_fails default values;
  return false;
end;
$$;

create or replace function ck_admin_login(p_pin text)
returns jsonb
language plpgsql security definer set search_path = public
as $$
begin
  if ck_check_pin(p_pin) then
    return jsonb_build_object('ok', true);
  end if;
  return jsonb_build_object('ok', false, 'reason', 'bad_pin');
end;
$$;

-- ---------------------------------------------------------------------
-- 4. 고객용 RPC
-- ---------------------------------------------------------------------
-- 4-1. 열린 시리즈 목록 (+ 남은 티켓 수)
create or replace function ck_series_list()
returns jsonb
language sql stable security definer set search_path = public
as $$
  select coalesce(jsonb_agg(x order by x.sort, x.vol), '[]'::jsonb)
  from (
    select s.id, s.vol, s.name, s.short, s.cover, s.price_krw, s.sort,
           coalesce(sum(case when p.grade <> 'last' then p.remaining else 0 end), 0)::int as remaining,
           coalesce(sum(case when p.grade <> 'last' then p.total else 0 end), 0)::int as total
    from ck_series s
    join ck_prizes p on p.series_id = s.id
    where s.is_open
    group by s.id, s.vol, s.name, s.short, s.cover, s.price_krw, s.sort
  ) x;
$$;

-- 4-2. 경품 라인업 (남은 수량 포함)
create or replace function ck_public_lineup(p_series text)
returns jsonb
language sql stable security definer set search_path = public
as $$
  select coalesce(jsonb_agg(y order by y.o1, y.o2), '[]'::jsonb)
  from (
    select p.grade, p.name, p.value_krw, p.img, p.total, p.remaining,
           case when p.grade = 'last' then 0 else 1 end as o1,
           p.grade collate "C" as o2
    from ck_prizes p
    join ck_series s on s.id = p.series_id
    where p.series_id = p_series and s.is_open
  ) y;
$$;

-- 4-3. 코드 확인 (차감 없음)
create or replace function ck_redeem(p_code text)
returns jsonb
language plpgsql stable security definer set search_path = public
as $$
declare
  v_code text := upper(regexp_replace(coalesce(p_code,''), '[^A-Za-z0-9]', '', 'g'));
  c ck_codes;
  s ck_series;
  v_left int;
  v_stock int;
begin
  if length(v_code) <> 12 or left(v_code,4) not in ('CHII','POKO') then
    return jsonb_build_object('ok', false, 'reason', 'format');
  end if;
  v_code := left(v_code,4) || '-' || substr(v_code,5,4) || '-' || substr(v_code,9,4);

  select * into c from ck_codes where code = v_code;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'not_found');
  end if;
  if c.revoked then
    return jsonb_build_object('ok', false, 'reason', 'revoked');
  end if;

  select * into s from ck_series where id = c.series_id and is_open;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'closed');
  end if;

  v_left := greatest(c.tickets - c.used, 0);
  select coalesce(sum(p.remaining), 0)::int into v_stock
  from ck_prizes p where p.series_id = s.id and p.grade <> 'last';

  return jsonb_build_object(
    'ok', true,
    'code', c.code,
    'series_id', c.series_id,
    'series_vol', s.vol,
    'series_short', s.short,
    'tickets', c.tickets,
    'used', c.used,
    'left', v_left,
    'series_remaining', v_stock
  );
end;
$$;

-- 4-4. 뽑기 (번호 지정 · 잔여 수량 가중 랜덤 · 원자적 차감)
create or replace function ck_draw(p_code text, p_ticket_no int default null)
returns jsonb
language plpgsql security definer set search_path = public
as $$
declare
  v_code text := upper(regexp_replace(coalesce(p_code,''), '[^A-Za-z0-9]', '', 'g'));
  c ck_codes;
  s ck_series;
  v_grade text;
  v_prize ck_prizes;
  v_bonus ck_prizes;
  v_used int;
  v_stock int;
  v_draw_id uuid;
  v_total int;
  v_no int := p_ticket_no;
begin
  if length(v_code) <> 12 or left(v_code,4) not in ('CHII','POKO') then
    return jsonb_build_object('ok', false, 'reason', 'format');
  end if;
  v_code := left(v_code,4) || '-' || substr(v_code,5,4) || '-' || substr(v_code,9,4);

  -- 코드 잠금 (더블탭·새로고침 중복 방지)
  select * into c from ck_codes where code = v_code for update;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'not_found');
  end if;
  if c.revoked then
    return jsonb_build_object('ok', false, 'reason', 'revoked');
  end if;
  if c.used >= c.tickets then
    return jsonb_build_object('ok', false, 'reason', 'exhausted');
  end if;

  -- 시리즈 잠금 (박스 재고·번호 동시성 — 같은 박스 뽑기는 이 잠금으로 직렬화)
  select * into s from ck_series where id = c.series_id and is_open for update;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'closed');
  end if;

  select coalesce(sum(p.total), 0)::int into v_total
  from ck_prizes p where p.series_id = s.id and p.grade <> 'last';

  if v_no is not null then
    if v_no < 1 or v_no > v_total then
      return jsonb_build_object('ok', false, 'reason', 'bad_ticket');
    end if;
    if exists (select 1 from ck_draws d where d.series_id = s.id and d.ticket_no = v_no) then
      return jsonb_build_object('ok', false, 'reason', 'ticket_taken');
    end if;
  else
    select g.n into v_no
    from generate_series(1, v_total) g(n)
    where not exists (
      select 1 from ck_draws d where d.series_id = s.id and d.ticket_no = g.n
    )
    order by random()
    limit 1;
    if v_no is null then
      return jsonb_build_object('ok', false, 'reason', 'sold_out');
    end if;
  end if;

  -- 라스트상 제외, 남은 수량 가중치로 한 등급 선택
  select t.grade into v_grade
  from (
    select p.grade,
           p.remaining,
           sum(p.remaining) over (order by p.grade collate "C") as cum,
           sum(p.remaining) over () as total
    from ck_prizes p
    where p.series_id = s.id and p.grade <> 'last' and p.remaining > 0
  ) t
  where t.cum > random() * t.total
  order by t.cum
  limit 1;

  if v_grade is null then
    return jsonb_build_object('ok', false, 'reason', 'sold_out');
  end if;

  update ck_prizes p
     set remaining = p.remaining - 1
   where p.series_id = s.id and p.grade = v_grade and p.remaining > 0
  returning * into v_prize;

  if v_prize.id is null then
    return jsonb_build_object('ok', false, 'reason', 'sold_out');
  end if;

  -- 박스의 마지막 티켓이면 라스트상 추가 지급
  select coalesce(sum(p.remaining), 0)::int into v_stock
  from ck_prizes p where p.series_id = s.id and p.grade <> 'last';

  if v_stock = 0 then
    update ck_prizes p
       set remaining = p.remaining - 1
     where p.series_id = s.id and p.grade = 'last' and p.remaining > 0
    returning * into v_bonus;
  end if;

  update ck_codes
     set used = used + 1, last_draw_at = now()
   where code = c.code
  returning used into v_used;

  insert into ck_draws (code, series_id, grade, prize_name, prize_img, value_krw, buyer_name, shop_order_no, ticket_no)
  values (c.code, s.id, v_prize.grade, v_prize.name, v_prize.img, v_prize.value_krw, c.buyer_name, c.shop_order_no, v_no)
  returning id into v_draw_id;

  if v_bonus.id is not null then
    insert into ck_draws (code, series_id, grade, prize_name, prize_img, value_krw, buyer_name, shop_order_no)
    values (c.code, s.id, 'last', v_bonus.name, v_bonus.img, v_bonus.value_krw, c.buyer_name, c.shop_order_no);
  end if;

  return jsonb_build_object(
    'ok', true,
    'draw_id', v_draw_id,
    'code', c.code,
    'series_id', s.id,
    'series_vol', s.vol,
    'series_short', s.short,
    'ticket_no', v_no,
    'ticket_total', v_total,
    'grade', v_prize.grade,
    'name', v_prize.name,
    'img', v_prize.img,
    'value_krw', v_prize.value_krw,
    'left', c.tickets - v_used,
    'series_remaining', v_stock,
    'bonus', case when v_bonus.id is null then null else jsonb_build_object(
      'grade', v_bonus.grade, 'name', v_bonus.name, 'img', v_bonus.img, 'value_krw', v_bonus.value_krw
    ) end
  );
end;
$$;

-- 4-5. 번호 현황 (공개) — 총 티켓, 이미 뜯긴 번호 목록, 오늘 뜯긴 수
create or replace function ck_ticket_map(p_series text)
returns jsonb
language sql stable security definer set search_path = public
as $$
  with s as (
    select id from ck_series where id = p_series and is_open
  ),
  t as (
    select coalesce(sum(p.total), 0)::int as total
    from ck_prizes p join s on s.id = p.series_id
    where p.grade <> 'last'
  ),
  d as (
    select
      coalesce(jsonb_agg(x.ticket_no order by x.ticket_no), '[]'::jsonb) as taken,
      count(*) filter (where x.drawn_at::date = current_date)::int as today
    from ck_draws x join s on s.id = x.series_id
    where x.ticket_no is not null
  )
  select jsonb_build_object(
    'total', (select total from t),
    'taken', (select taken from d),
    'today', (select today from d)
  );
$$;

-- 4-6. 최근 당첨 피드 (공개 · 코드·주문정보 없이 등급·번호·시각만)
create or replace function ck_recent_draws(p_series text, p_limit int default 8)
returns jsonb
language sql stable security definer set search_path = public
as $$
  select coalesce(jsonb_agg(r order by r.drawn_at desc), '[]'::jsonb)
  from (
    select d.grade, d.prize_name, d.ticket_no, d.drawn_at
    from ck_draws d
    join ck_series s on s.id = d.series_id
    where d.series_id = p_series and s.is_open
    order by d.drawn_at desc
    limit greatest(1, least(coalesce(p_limit, 8), 20))
  ) r;
$$;

-- ---------------------------------------------------------------------
-- 5. 관리자용 RPC (ck_check_pin 통과 필요)
-- ---------------------------------------------------------------------
-- 5-1. 코드 발급 (POKO-XXXX-XXXX, 헷갈리는 O·0·I·1 제외)
create or replace function ck_admin_issue(
  p_pin text,
  p_series text,
  p_tickets int,
  p_buyer text default null,
  p_order text default null,
  p_memo text default null
)
returns jsonb
language plpgsql security definer set search_path = public
as $$
declare
  alphabet constant text := 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  v_code text;
  i int;
  attempt int;
begin
  if not ck_check_pin(p_pin) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;
  if p_tickets not in (1,3,5,10) then raise exception 'bad_tickets'; end if;
  if not exists (select 1 from ck_series where id = p_series) then raise exception 'bad_series'; end if;

  for attempt in 1..8 loop
    v_code := 'POKO-';
    for i in 1..4 loop v_code := v_code || substr(alphabet, 1 + floor(random()*length(alphabet))::int, 1); end loop;
    v_code := v_code || '-';
    for i in 1..4 loop v_code := v_code || substr(alphabet, 1 + floor(random()*length(alphabet))::int, 1); end loop;
    begin
      insert into ck_codes (code, series_id, tickets, buyer_name, shop_order_no, memo)
      values (v_code, p_series, p_tickets, nullif(p_buyer,''), nullif(p_order,''), nullif(p_memo,''));
      return jsonb_build_object('ok', true, 'code', v_code, 'series_id', p_series, 'tickets', p_tickets);
    exception when unique_violation then
      -- 다시 생성
    end;
  end loop;
  raise exception 'code_generation_failed';
end;
$$;

-- 5-2. 당첨·발송 목록
create or replace function ck_admin_draws(p_pin text, p_filter text default 'all')
returns jsonb
language plpgsql security definer set search_path = public
as $$
begin
  if not ck_check_pin(p_pin) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;
  return jsonb_build_object('ok', true, 'rows', coalesce((
    select jsonb_agg(r order by r.drawn_at desc)
    from (
      select d.id, d.code, s.vol as series_vol, s.short as series_short, d.grade,
             d.prize_name, d.prize_img, d.value_krw, d.buyer_name, d.shop_order_no,
             d.ticket_no, d.drawn_at, d.ship_status, d.shipped_at
      from ck_draws d
      join ck_series s on s.id = d.series_id
      where p_filter = 'all'
         or (p_filter = 'pending' and d.ship_status = 'pending')
         or (p_filter = 'shipped' and d.ship_status = 'shipped')
      order by d.drawn_at desc
      limit 300
    ) r
  ), '[]'::jsonb));
end;
$$;

-- 5-3. 발송 상태 토글
create or replace function ck_admin_set_ship(p_pin text, p_draw uuid, p_shipped boolean)
returns jsonb
language plpgsql security definer set search_path = public
as $$
begin
  if not ck_check_pin(p_pin) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;
  update ck_draws
     set ship_status = case when p_shipped then 'shipped' else 'pending' end,
         shipped_at  = case when p_shipped then now() else null end
   where id = p_draw;
  return jsonb_build_object('ok', true, 'shipped', p_shipped);
end;
$$;

-- 5-4. 요약 통계
create or replace function ck_admin_stats(p_pin text)
returns jsonb
language plpgsql security definer set search_path = public
as $$
begin
  if not ck_check_pin(p_pin) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;
  return jsonb_build_object(
    'ok', true,
    'issued_week', (select count(*) from ck_codes where created_at > now() - interval '7 days'),
    'draws_today', (select count(*) from ck_draws where drawn_at::date = current_date),
    'ship_pending', (select count(*) from ck_draws where ship_status = 'pending'),
    'ship_done',    (select count(*) from ck_draws where ship_status = 'shipped')
  );
end;
$$;

-- 5-5. 코드 조회 (주문번호·닉네임 검색, 코드 분실 대응)
create or replace function ck_admin_codes(p_pin text, p_q text default null)
returns jsonb
language plpgsql security definer set search_path = public
as $$
declare
  v_q text := nullif(trim(coalesce(p_q,'')), '');
begin
  if not ck_check_pin(p_pin) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;
  return jsonb_build_object('ok', true, 'rows', coalesce((
    select jsonb_agg(r order by r.created_at desc)
    from (
      select c.code, c.series_id, s.vol as series_vol, s.short as series_short,
             c.tickets, c.used, c.buyer_name, c.shop_order_no, c.revoked, c.created_at
      from ck_codes c
      join ck_series s on s.id = c.series_id
      where v_q is null
         or c.code ilike '%' || v_q || '%'
         or coalesce(c.shop_order_no,'') ilike '%' || v_q || '%'
         or coalesce(c.buyer_name,'') ilike '%' || v_q || '%'
      order by c.created_at desc
      limit 200
    ) r
  ), '[]'::jsonb));
end;
$$;

-- 5-6. 재고 조정 (실제 사입 수량 반영 · 관리자)
create or replace function ck_admin_set_stock(p_pin text, p_series text, p_grade text, p_remaining int)
returns jsonb
language plpgsql security definer set search_path = public
as $$
begin
  if not ck_check_pin(p_pin) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;
  update ck_prizes set remaining = greatest(p_remaining, 0)
   where series_id = p_series and grade = p_grade;
  return jsonb_build_object('ok', true);
end;
$$;

-- ---------------------------------------------------------------------
-- 6. 권한
-- ---------------------------------------------------------------------
revoke all on function ck_check_pin(text) from public, anon, authenticated;

revoke all on function ck_admin_issue(text,text,int,text,text,text) from public;
revoke all on function ck_admin_draws(text,text) from public;
revoke all on function ck_admin_set_ship(text,uuid,boolean) from public;
revoke all on function ck_admin_stats(text) from public;
revoke all on function ck_admin_codes(text,text) from public;
revoke all on function ck_admin_set_stock(text,text,text,int) from public;

grant execute on function ck_series_list() to anon, authenticated;
grant execute on function ck_public_lineup(text) to anon, authenticated;
grant execute on function ck_redeem(text) to anon, authenticated;
grant execute on function ck_draw(text,int) to anon, authenticated;
grant execute on function ck_ticket_map(text) to anon, authenticated;
grant execute on function ck_recent_draws(text,int) to anon, authenticated;

-- 관리자 RPC: 호출은 anon(비회원 관리자 화면)에서 하지만,
-- 함수 안에서 패스프레이즈를 서버측 검증하므로 anon 실행만 허용합니다.
grant execute on function ck_admin_login(text) to anon, authenticated;
grant execute on function ck_admin_issue(text,text,int,text,text,text) to anon, authenticated;
grant execute on function ck_admin_draws(text,text) to anon, authenticated;
grant execute on function ck_admin_set_ship(text,uuid,boolean) to anon, authenticated;
grant execute on function ck_admin_stats(text) to anon, authenticated;
grant execute on function ck_admin_codes(text,text) to anon, authenticated;
grant execute on function ck_admin_set_stock(text,text,text,int) to anon, authenticated;

-- ---------------------------------------------------------------------
-- 7. 초기 데이터
-- ---------------------------------------------------------------------
insert into ck_series (id, vol, name, short, cover, price_krw, sort, is_open, opened_at) values
  ('chiikawa', 1, '일본 한정! 치이카와 레어 마스코트 컬렉션', '치이카와 레어', 'assets/chiikawa-cover.webp', 9900, 1, true, now()),
  ('pokemon',  2, '30주년 한정! 피카츄 레어 컬렉션',           '피카츄 레어',   'assets/pokemon-cover.webp',  4900, 2, true, now()),
  ('pokemon_card', 3, '일본 한정! 포켓몬 카드 & 로켓단 덱 에디션', '포켓몬 카드', 'assets/pokemon-card-cover.webp', 5900, 3, true, now())
on conflict (id) do nothing;

insert into ck_prizes (series_id, grade, name, value_krw, img, total, remaining) values
  ('chiikawa','last','혼포 후시미 이나리 폭스 인형 랏코',65000,'assets/ci-01-honpo-rakko.webp',1,1),
  ('chiikawa','A','혼포 후시미 이나리 폭스 인형 랏코',65000,'assets/ci-01-honpo-rakko.webp',1,1),
  ('chiikawa','B','치이카와 온천 한정 인형 키링 우사기',28000,'assets/ci-02-onsen-usagi.webp',1,1),
  ('chiikawa','C','치이카와 살짝 취한 하치와레 마스코트',28000,'assets/ci-19-drunk-hachiware.webp',1,1),
  ('chiikawa','D','치이카와 매지컬 고블린 마스코트',27000,'assets/ci-09-goblin.webp',1,1),
  ('chiikawa','E','카와고에 한정 고구마 마스코트 치이카와',25000,'assets/ci-03-kawagoe-oimo-chiikawa.webp',1,1),
  ('chiikawa','F','치이카와 엉덩이 플러시 우사기',21000,'assets/ci-21-oshiri-usagi.webp',1,1),
  ('chiikawa','G','치이카와 봉제 얼굴 헤어 집게핀',16000,'assets/ci-17-plush-hair-clip.webp',1,1),
  ('chiikawa','H','모구모구 후시미 방울 키홀더 쿠리만주',15000,'assets/ci-15-honpo-kurimanju-keyring.webp',1,1),
  ('chiikawa','I','치이카와 다라케 피규어 거울',14000,'assets/ci-20-darake-chiikawa-mirror.webp',1,1),
  ('chiikawa','J','치이카와 클리어 카드 컬렉션 2 (1팩)',1400,'assets/ci-22-chiikawa-card-pack.webp',90,90),
  ('pokemon','last','시작의 피카츄 인형',45000,'assets/pk-pikachu-plush.webp',1,1),
  ('pokemon','A','시작의 피카츄 인형',45000,'assets/pk-pikachu-plush.webp',1,1),
  ('pokemon','B','시작의 피카츄 마스코트 키링',20000,'assets/pk-keyring.webp',1,1),
  ('pokemon','C','시작의 피카츄 마스코트 키링',20000,'assets/pk-keyring.webp',1,1),
  ('pokemon','D','닌자스피너 일본판 3팩',8500,'assets/pk-pack-3.webp',1,1),
  ('pokemon','E','닌자스피너 일본판 2팩',5500,'assets/pk-pack-2.webp',1,1),
  ('pokemon','F','닌자스피너 일본판 1팩',2800,'assets/pk-pack-1.webp',1,1),
  ('pokemon','G','포켓몬 카드 낱장 (랜덤)',1000,'assets/pk-card-back.webp',64,64),
  ('pokemon_card','last','포켓몬 카드 게임 플립 덱 케이스 로켓단',59000,'assets/pk-deck-case.webp',1,1),
  ('pokemon_card','A','포켓몬 카드 게임 플립 덱 케이스 로켓단',59000,'assets/pk-deck-case.webp',1,1),
  ('pokemon_card','B','닌자스피너 일본판 10팩',28000,'assets/pk-pack-10.webp',1,1),
  ('pokemon_card','C','닌자스피너 일본판 5팩',14000,'assets/pk-pack-5.webp',1,1),
  ('pokemon_card','D','닌자스피너 일본판 4팩',11200,'assets/pk-pack-4.webp',1,1),
  ('pokemon_card','E','닌자스피너 일본판 3팩',8500,'assets/pk-pack-3.webp',1,1),
  ('pokemon_card','F','닌자스피너 일본판 2팩',5500,'assets/pk-pack-2.webp',1,1),
  ('pokemon_card','G','포켓몬 카드 낱장 (랜덤)',1000,'assets/pk-card-back.webp',54,54)
on conflict (series_id, grade) do nothing;

-- =====================================================================
--  메모
--  1) 이 앱은 결제를 받지 않습니다. 결제·환불은 네이버 스마트스토어에서만 일어납니다.
--  2) 관리자 패스프레이즈는 별도 SQL(관리자 스크립트)로 bcrypt 해시만 넣습니다.
--     평문은 DB에 남지 않습니다.
--  3) 코드 추측 공격: 8자리(32^8 ≈ 1.1조). 관리자 RPC는 실패 8회/10분 잠금.
-- =====================================================================
