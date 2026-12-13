-- v19: 교환코드 접두사 POKO- 통일 (기존 CHII- 호환)
--  · ck_admin_issue: 앞으로 발급하는 코드는 POKO-XXXX-XXXX
--  · ck_redeem / ck_draw / ck_queue_join: CHII- 와 POKO- 둘 다 12자리 형식으로 허용
--  · 그 외 로직·시그니처는 v17 배포본 그대로

-- ck_redeem
CREATE OR REPLACE FUNCTION public.ck_redeem(p_code text, p_session text DEFAULT NULL::text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public'
AS $function$
declare
  v_code text := upper(regexp_replace(coalesce(p_code,''), '[^A-Za-z0-9]', '', 'g'));
  c ck_codes;
  s ck_series;
  v_left int;
  v_stock int;
  v_sid text := nullif(btrim(coalesce(p_session,'')), '');
  v_q jsonb;
  v_qres jsonb;
  v_qreason text;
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

  if v_stock between 1 and 10 and v_left > 0 and v_sid is not null then
    v_qres := ck_queue_join(s.id, v_sid, c.code);
    if coalesce((v_qres ->> 'ok')::boolean, false) then
      v_q := v_qres -> 'queue';
    else
      v_qreason := v_qres ->> 'reason';
    end if;
  end if;

  return jsonb_build_object(
    'ok', true,
    'code', c.code,
    'series_id', c.series_id,
    'series_vol', s.vol,
    'series_short', s.short,
    'tickets', c.tickets,
    'used', c.used,
    'left', v_left,
    'series_remaining', v_stock,
    'queue', v_q,
    'queue_reason', v_qreason,
    'queue_active', coalesce((v_q ->> 'active')::boolean, false)
  );
end;
$function$;

-- ck_draw
CREATE OR REPLACE FUNCTION public.ck_draw(p_code text, p_ticket_no integer DEFAULT NULL::integer, p_session text DEFAULT NULL::text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public'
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

  select coalesce(sum(p.remaining), 0)::int into v_stock
  from ck_prizes p where p.series_id = s.id and p.grade <> 'last';

  -- 라스트상 경쟁 구간(잔여 10장 이하): 내 차례인 세션만 뽑기 허용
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

  -- 대기열 갱신: 다 뜯었으면 자리를 비우고, 남았으면 2분을 새로 준다
  if v_stock <= 0 then
    update ck_queue set status = 'done' where series_id = s.id and status in ('waiting','head');
    v_q := null;
  elsif v_stock <= 10 then
    -- 이 뽑기로 11→10장이 됐다면 뽑은 사람도 대기열에 들어간다(줄이 없으면 곷 1순위)
    if v_sid is not null and length(v_sid) <= 64 then
      insert into ck_queue (series_id, session_id, code)
      values (s.id, v_sid, c.code)
      on conflict (series_id, session_id) where status in ('waiting','head') do nothing;
    end if;
    update ck_queue
       set head_at = clock_timestamp(), turns = turns + 1
     where series_id = s.id and session_id = v_sid and status = 'head';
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
    'name', v_prize.name,
    'img', v_prize.img,
    'value_krw', v_prize.value_krw,
    'left', c.tickets - v_used,
    'series_remaining', v_stock,
    'queue', v_q,
    'bonus', case when v_bonus.id is null then null else jsonb_build_object(
      'grade', v_bonus.grade, 'name', v_bonus.name, 'img', v_bonus.img, 'value_krw', v_bonus.value_krw
    ) end
  );
end;
$function$;

-- ck_queue_join
CREATE OR REPLACE FUNCTION public.ck_queue_join(p_series text, p_session text, p_code text DEFAULT NULL::text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public'
AS $function$
declare
  v_sid text := nullif(btrim(coalesce(p_session, '')), '');
  v_raw text := upper(regexp_replace(coalesce(p_code, ''), '[^A-Za-z0-9]', '', 'g'));
  v_code text;
begin
  if v_sid is null or length(v_sid) > 64 then
    return jsonb_build_object('ok', false, 'reason', 'no_session');
  end if;
  if not exists (select 1 from ck_series where id = p_series and is_open) then
    return jsonb_build_object('ok', false, 'reason', 'closed');
  end if;

  -- 같은 판의 대기열 참여는 한 줄씩 직렬화 (같은 코드 동시 참여 방지)
  perform 1 from ck_series where id = p_series for update;

  -- 코드 형식(CHII-/POKO-XXXX-XXXX)으로 정규화
  if length(v_raw) = 12 and left(v_raw, 4) in ('CHII','POKO') then
    v_code := left(v_raw, 4) || '-' || substr(v_raw, 5, 4) || '-' || substr(v_raw, 9, 4);
  end if;

  -- 유효한 미사용 코드가 없으면 대기열에 넣지 않는다 (코드 없는 anon 호출로 자리 점유 방지)
  if v_code is null or not exists (
    select 1 from ck_codes c
     where c.code = v_code
       and c.series_id = p_series
       and not c.revoked
       and (c.tickets - c.used) > 0
  ) then
    return jsonb_build_object('ok', false, 'reason', 'no_code');
  end if;

  -- 코드 1개 = 대기열 1자리: 다른 세션이 같은 코드로 이미 줄을 서 있으면 거절
  -- (같은 세션의 재요청은 아래 insert 의 on conflict 로 그대로 유지된다)
  if exists (
    select 1 from ck_queue q
     where q.series_id = p_series
       and q.code = v_code
       and q.session_id <> v_sid
       and q.status in ('waiting','head')
       and q.seen_at > clock_timestamp() - interval '5 minutes'
  ) then
    return jsonb_build_object('ok', false, 'reason', 'code_in_use');
  end if;

  -- 같은 세션이 이미 줄을 서 있으면 그대로 (중복 등록 없음)
  insert into ck_queue (series_id, session_id, code)
  values (p_series, v_sid, v_code)
  on conflict (series_id, session_id) where status in ('waiting','head') do nothing;

  return jsonb_build_object('ok', true, 'queue', ck_queue_state(p_series, v_sid));
end;
$function$;

-- ck_admin_issue
CREATE OR REPLACE FUNCTION public.ck_admin_issue(p_pin text, p_series text, p_tickets integer, p_buyer text DEFAULT NULL::text, p_order text DEFAULT NULL::text, p_memo text DEFAULT NULL::text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public'
AS $function$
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
$function$;
