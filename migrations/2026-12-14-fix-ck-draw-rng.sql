-- =====================================================================
-- 긴급 수정: ck_draw 확률 가중치 random() 매 행 재평가 버그 수정
--   기존: WHERE t.cum > random() * t.total -> PostgreSQL이 각 행마다 random()을
--         새로 호출하여 상위상(A~J) 당첨 확률이 10.1% 대신 ~43.8%로 4.3배 뻥튀기됨.
--   수정: 루프/쿼리 밖에서 v_pick := random() * v_stock 을 딱 1번만 계산하고
--         WHERE t.cum > v_pick 으로 비교하여 정확한 가중치 확률(10.1%) 보장.
-- =====================================================================
CREATE OR REPLACE FUNCTION public.ck_draw(p_code text, p_ticket_no integer DEFAULT NULL::integer, p_session text DEFAULT NULL::text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'extensions'
AS $function$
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
  v_q jsonb;
  v_sid text := nullif(btrim(coalesce(p_session, '')), '');
  v_protected boolean := false;
  v_live boolean := false;
  v_pick double precision;
begin
  if length(v_code) <> 12 or left(v_code,4) not in ('CHII','POKO') then
    return jsonb_build_object('ok', false, 'reason', 'format');
  end if;
  v_code := left(v_code,4) || '-' || substr(v_code,5,4) || '-' || substr(v_code,9,4);

  select * into c from ck_codes where code = v_code for update;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'not_found');
  end if;
  if c.revoked then
    return jsonb_build_object('ok', false, 'reason', 'revoked');
  end if;

  v_live := (c.expires_at is null or c.expires_at > now());

  if not v_live then
    if v_sid is not null then
      select exists (
        select 1 from ck_queue q
        where q.series_id = c.series_id
          and q.session_id = v_sid
          and q.code = c.code
          and q.status = 'head'
          and q.joined_at < c.expires_at
          and coalesce(q.grace_until, q.head_at + interval '2 minutes') > clock_timestamp()
      ) into v_protected;
    end if;
    if not v_protected then
      return jsonb_build_object(
        'ok', false,
        'reason', 'expired',
        'code', c.code,
        'tickets', c.tickets,
        'used', c.used,
        'left', greatest(c.tickets - c.used, 0),
        'expires_at', c.expires_at
      );
    end if;
  end if;

  if c.used >= c.tickets then
    return jsonb_build_object('ok', false, 'reason', 'exhausted');
  end if;

  select * into s from ck_series where id = c.series_id and is_open for update;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'closed');
  end if;

  select coalesce(sum(p.remaining), 0)::int into v_stock
  from ck_prizes p where p.series_id = s.id and p.grade <> 'last';

  if v_stock between 1 and 10 then
    v_q := ck_queue_state(s.id, case when length(v_sid) <= 64 then v_sid end);
    if not coalesce((v_q ->> 'turn')::boolean, false) then
      return jsonb_build_object('ok', false,
        'reason', case when coalesce((v_q ->> 'joined')::boolean, false) then 'queued' else 'queue' end,
        'queue', v_q);
    end if;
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

  -- 라스트상 제외, 남은 수량 가중치로 한 등급 선택 (v_pick 을 딱 1번만 계산!)
  if v_stock <= 0 then
    return jsonb_build_object('ok', false, 'reason', 'sold_out');
  end if;
  v_pick := random() * v_stock;

  select t.grade into v_grade
  from (
    select p.grade,
           sum(p.remaining) over (order by p.grade collate "C") as cum
    from ck_prizes p
    where p.series_id = s.id and p.grade <> 'last' and p.remaining > 0
  ) t
  where t.cum > v_pick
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

  if v_stock <= 0 then
    update ck_queue set status = 'done' where series_id = s.id and status in ('waiting','head');
    v_q := null;
  elsif v_stock <= 10 then
    if v_live and v_sid is not null and length(v_sid) <= 64 then
      insert into ck_queue (series_id, session_id, code)
      values (s.id, v_sid, c.code)
      on conflict (series_id, session_id) where status in ('waiting','head') do nothing;
    end if;
    if v_live then
      update ck_queue
         set head_at = clock_timestamp(),
             grace_until = clock_timestamp() + interval '2 minutes',
             turns = turns + 1
       where series_id = s.id and session_id = v_sid and status = 'head';
    end if;
    v_q := ck_queue_state(s.id, case when length(v_sid) <= 64 then v_sid end);
  else
    v_q := null;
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
    'prize_name', v_prize.name,
    'name', v_prize.name,
    'img', v_prize.img,
    'value_krw', v_prize.value_krw,
    'left', c.tickets - v_used,
    'series_remaining', v_stock,
    'expired_code', not v_live,
    'queue', v_q,
    'bonus', case when v_bonus.id is null then null else jsonb_build_object(
      'grade', v_bonus.grade, 'name', v_bonus.name, 'img', v_bonus.img, 'value_krw', v_bonus.value_krw
    ) end
  );
end;
$function$;
