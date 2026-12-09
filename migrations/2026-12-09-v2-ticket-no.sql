-- =====================================================================
--  KUJI CODE v2 — 티켓 번호 선택 뽑기 + 실시간 당첨 피드
--  · ck_ 접두사 테이블만 다룹니다. 포코쿠지 테이블은 읽지도 쓰지도 않습니다.
--  · 적용: python3 tools/dbq.py -f migrations/2026-12-09-v2-ticket-no.sql
-- =====================================================================

-- 1) 뽑힌 티켓 번호 기록
alter table ck_draws add column if not exists ticket_no int;

-- 한 박스 안에서 같은 번호는 한 번만 (라스트상 추가 행은 ticket_no null 이라 제외)
create unique index if not exists ck_draws_ticket_uniq
  on ck_draws (series_id, ticket_no) where ticket_no is not null;

-- 2) 뽑기: 번호를 받아서 뽑기 (번호 없이 호출하면 남은 번호 중 자동 배정 — 구버전 호환)
drop function if exists ck_draw(text);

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
  if length(v_code) <> 12 or left(v_code,4) <> 'CHII' then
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

-- 3) 번호 현황 (공개) — 총 티켓, 이미 뜯긴 번호 목록, 오늘 뜯긴 수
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

-- 4) 최근 당첨 피드 (공개 · 코드·주문정보 없이 등급·번호·시각만)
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

-- 5) 관리자 당첨 목록에 번호 추가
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

-- 6) 권한
revoke all on function ck_draw(text,int) from public;
grant execute on function ck_draw(text,int) to anon, authenticated;
grant execute on function ck_ticket_map(text) to anon, authenticated;
grant execute on function ck_recent_draws(text,int) to anon, authenticated;
grant execute on function ck_admin_draws(text,text) to anon, authenticated;
