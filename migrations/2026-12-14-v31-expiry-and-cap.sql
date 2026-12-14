-- ============================================================================
-- 포코코드 v31 — 코드 사용기한(72h / 24h) · 발급 수량 제한 · 관리자 만료/환불 관리
--   2026-12-14 · 대상 DB: upkwqbooknasjqdjmjhb (public.ck_*)
--
--   1) ck_codes: expires_at / refund_done / refund_done_at
--   2) ck_admin_issue: 시리즈 행 잠금 + 발급 가능 수량 검사 + 만료시각 자동 부여
--      (p_count 로 여러 장을 한 트랜잭션에서 발급)
--   3) ck_redeem / ck_draw / ck_queue_join / ck_queue_state: 서버 시각 만료 검사
--      · 대기열 1순위 2분 타이머가 살아 있으면 그 타이머가 끝날 때까지 뽑기 허용
--   4) ck_admin_expiring / ck_admin_set_refund / ck_admin_stats(시리즈별 발급 가능 수량)
--   5) 모든 ck_ 함수 search_path = public, extensions 로 통일
--
--   롤백: 이 파일의 5) 만 되돌리면 되고, 컬럼은 남겨 두어도 무해하다.
--         (drop index if exists ck_codes_expires_idx;)
-- ============================================================================

-- ---------------------------------------------------------------- 1) 컬럼
alter table public.ck_codes
  add column if not exists expires_at     timestamptz,
  add column if not exists refund_done    boolean not null default false,
  add column if not exists refund_done_at timestamptz;

comment on column public.ck_codes.expires_at     is '코드 사용기한(서버 시각 기준). 발급 시각 +72시간, 발급 시점 잔여 10장 이하면 +24시간';
comment on column public.ck_codes.refund_done    is '만료 후 미사용분 환불을 운영자가 스마트스토어에서 처리 완료했는지';
comment on column public.ck_codes.refund_done_at is '환불 완료 체크 시각';

-- 기존 행 백필: 발급시각 + 72시간 (테스트 코드 포함)
update public.ck_codes
   set expires_at = created_at + interval '72 hours'
 where expires_at is null;

create index if not exists ck_codes_expires_idx
  on public.ck_codes (expires_at)
  where expires_at is not null;

-- ------------------------------------------------- 2) ck_admin_issue (재정의)
--    기존 6-인자 함수를 지우고 7-인자(p_count 기본 1)로 바꾼다.
--    PostgREST 는 이름 붙은 인자로 호출하므로 p_count 를 생략한 기존 호출도 그대로 동작한다.
drop function if exists public.ck_admin_issue(text, text, integer, text, text, text);

create or replace function public.ck_admin_issue(
  p_pin text,
  p_series text,
  p_tickets integer,
  p_buyer text default null,
  p_order text default null,
  p_memo text default null,
  p_count integer default 1
) returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  alphabet constant text := 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  v_count int := coalesce(p_count, 1);
  v_remaining int;
  v_reserved int;
  v_available int;
  v_expires timestamptz;
  v_hours int;
  v_codes text[] := '{}';
  v_code text;
  i int;
  attempt int;
  k int;
begin
  if not ck_check_pin(p_pin) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;
  if p_tickets is null or p_tickets not in (1,3,5,10) then raise exception 'bad_tickets'; end if;
  if v_count < 1 or v_count > 50 then raise exception 'bad_count'; end if;
  if not exists (select 1 from ck_series where id = p_series) then raise exception 'bad_series'; end if;

  -- 같은 판의 발급은 한 줄로 직렬화 (동시에 발급해도 수량을 넘지 않는다)
  perform 1 from ck_series where id = p_series for update;

  -- 남은 일반 티켓(박스 재고)
  select coalesce(sum(p.remaining), 0)::int into v_remaining
  from ck_prizes p
  where p.series_id = p_series and p.grade <> 'last';

  -- 아직 쓸 수 있는 코드에 남아 있는 횟수 합 = 재고에서 빼 둘 몫
  select coalesce(sum(greatest(c.tickets - c.used, 0)), 0)::int into v_reserved
  from ck_codes c
  where c.series_id = p_series
    and not c.revoked
    and c.tickets > c.used
    and (c.expires_at is null or c.expires_at > now());

  v_available := greatest(v_remaining - v_reserved, 0);

  if v_count * p_tickets > v_available then
    return jsonb_build_object(
      'ok', false,
      'reason', 'over_capacity',
      'available', v_available,
      'need', v_count * p_tickets,
      'remaining', v_remaining,
      'reserved', v_reserved
    );
  end if;

  -- 만료시간: 발급 시점 박스 잔여가 10장 이하면 24시간, 아니면 72시간
  v_hours := case when v_remaining <= 10 then 24 else 72 end;
  v_expires := now() + (v_hours || ' hours')::interval;

  for k in 1..v_count loop
    v_code := null;
    for attempt in 1..8 loop
      v_code := 'POKO-';
      for i in 1..4 loop
        v_code := v_code || substr(alphabet,
          1 + (get_byte(extensions.gen_random_bytes(1), 0) % length(alphabet)), 1);
      end loop;
      v_code := v_code || '-';
      for i in 1..4 loop
        v_code := v_code || substr(alphabet,
          1 + (get_byte(extensions.gen_random_bytes(1), 0) % length(alphabet)), 1);
      end loop;
      begin
        insert into ck_codes (code, series_id, tickets, buyer_name, shop_order_no, memo, expires_at)
        values (v_code, p_series, p_tickets, nullif(p_buyer,''), nullif(p_order,''), nullif(p_memo,''), v_expires);
        exit;
      exception when unique_violation then
        v_code := null;   -- 다시 생성
      end;
    end loop;
    if v_code is null then raise exception 'code_generation_failed'; end if;
    v_codes := v_codes || v_code;
  end loop;

  return jsonb_build_object(
    'ok', true,
    'code', v_codes[1],
    'codes', to_jsonb(v_codes),
    'count', v_count,
    'series_id', p_series,
    'tickets', p_tickets,
    'expires_at', v_expires,
    'expires_hours', v_hours,
    'remaining', v_remaining,
    'reserved', v_reserved,
    'available', greatest(v_available - v_count * p_tickets, 0)
  );
end;
$function$;

-- ------------------------------------------------------------- 3) 사용 경로
create or replace function public.ck_redeem(p_code text, p_session text default null)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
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

  -- 사용기한 만료 — 남은 횟수가 있으면 프론트가 결과 조회 안내를 띄울 수 있게 정보를 함께 준다
  if c.expires_at is not null and c.expires_at <= now() then
    return jsonb_build_object(
      'ok', false,
      'reason', 'expired',
      'code', c.code,
      'series_id', c.series_id,
      'series_vol', coalesce((select vol from ck_series where id = c.series_id), 0),
      'series_short', coalesce((select short from ck_series where id = c.series_id), ''),
      'tickets', c.tickets,
      'used', c.used,
      'left', greatest(c.tickets - c.used, 0),
      'expires_at', c.expires_at
    );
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
    'expires_at', c.expires_at,
    'series_remaining', v_stock,
    'queue', v_q,
    'queue_reason', v_qreason,
    'queue_active', coalesce((v_q ->> 'active')::boolean, false)
  );
end;
$function$;

create or replace function public.ck_draw(p_code text, p_ticket_no integer default null, p_session text default null)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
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

  -- 사용기한 만료 검사
  --   예외: 만료 전에 대기열에 들어가 1순위 2분 타이머가 아직 살아 있으면 그 타이머가 끝날 때까지 허용
  if c.expires_at is not null and c.expires_at <= now() then
    if v_sid is not null then
      select exists (
        select 1 from ck_queue q
        where q.series_id = c.series_id
          and q.session_id = v_sid
          and q.code = c.code
          and q.status = 'head'
          and q.head_at is not null
          and q.head_at + interval '2 minutes' > clock_timestamp()
          and q.joined_at < c.expires_at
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
    -- 이 뽑기로 11→10장이 됐다면 뽑은 사람도 대기열에 들어간다(줄이 없으면 곧 1순위)
    -- 단, 이미 만료된 코드는 대기열에 다시 넣지 않는다 (2분 타이머 보호로 뽑은 경우)
    if v_sid is not null and length(v_sid) <= 64
       and (c.expires_at is null or c.expires_at > now()) then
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

create or replace function public.ck_queue_join(p_series text, p_session text, p_code text default null)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  v_sid text := nullif(btrim(coalesce(p_session, '')), '');
  v_raw text := upper(regexp_replace(coalesce(p_code, ''), '[^A-Za-z0-9]', '', 'g'));
  v_code text;
  v_expired timestamptz;
  v_protected boolean := false;
begin
  if v_sid is null or length(v_sid) > 64 then
    return jsonb_build_object('ok', false, 'reason', 'no_session');
  end if;
  if not exists (select 1 from ck_series where id = p_series and is_open) then
    return jsonb_build_object('ok', false, 'reason', 'closed');
  end if;

  -- 같은 판의 대기열 참여는 한 줄씩 직렬화 (같은 코드 동시 참여 방지)
  perform 1 from ck_series where id = p_series for update;

  -- 코드 형식(CHII-XXXX-XXXX)으로 정규화
  if length(v_raw) = 12 and left(v_raw, 4) in ('CHII','POKO') then
    v_code := left(v_raw, 4) || '-' || substr(v_raw, 5, 4) || '-' || substr(v_raw, 9, 4);
  end if;

  -- 사용기한 만료 코드는 대기열에 넣지 않는다.
  -- (이미 1순위로 2분 타이머가 돌고 있는 세션은 그 타이머를 이어 갈 수 있게 통과)
  if v_code is not null then
    select c.expires_at into v_expired
    from ck_codes c
    where c.code = v_code and c.series_id = p_series and not c.revoked;

    if v_expired is not null and v_expired <= now() then
      select exists (
        select 1 from ck_queue q
        where q.series_id = p_series
          and q.session_id = v_sid
          and q.code = v_code
          and q.status = 'head'
          and q.head_at is not null
          and q.head_at + interval '2 minutes' > clock_timestamp()
          and q.joined_at < v_expired
      ) into v_protected;
      if not v_protected then
        return jsonb_build_object('ok', false, 'reason', 'expired', 'expires_at', v_expired);
      end if;
      -- 보호 중이면 아래 유효성 검사(만료 코드 제외)를 건너뛰고 기존 줄을 유지한다
      return jsonb_build_object('ok', true, 'queue', ck_queue_state(p_series, v_sid));
    end if;
  end if;

  -- 유효한 미사용 코드가 없으면 대기열에 넣지 않는다 (코드 없는 anon 호출로 자리 점유 방지)
  if v_code is null or not exists (
    select 1 from ck_codes c
     where c.code = v_code
       and c.series_id = p_series
       and not c.revoked
       and (c.tickets - c.used) > 0
       and (c.expires_at is null or c.expires_at > now())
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

create or replace function public.ck_queue_state(p_series text, p_session text)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  s        ck_series;
  h        ck_queue;
  mine     ck_queue;
  v_rem    int;
  v_ahead  int;
  v_wait   int;
  v_deadline timestamptz;
begin
  select * into s from ck_series where id = p_series;
  if not found then
    return jsonb_build_object('active', false, 'remaining', 0, 'joined', false, 'turn', false,
                              'ahead', 0, 'pos', 0, 'waiting', 0, 'expires_in', 0);
  end if;
  -- 대기열 갱신은 판 단위로 직렬화
  select * into s from ck_series where id = p_series for update;

  select coalesce(sum(p.remaining), 0)::int into v_rem
  from ck_prizes p where p.series_id = s.id and p.grade <> 'last';

  if v_rem <= 0 or v_rem > 10 then
    update ck_queue set status = 'done' where series_id = s.id and status in ('waiting','head');
    return jsonb_build_object('active', false, 'remaining', greatest(v_rem, 0), 'joined', false,
                              'turn', false, 'ahead', 0, 'pos', 0, 'waiting', 0, 'expires_in', 0);
  end if;

  -- 사용기한이 지난 코드의 대기 자리는 정리한다.
  --   1순위라도 2분 타이머가 살아 있고 만료 전에 줄을 섰다면 그 타이머가 끝날 때까지 남긴다.
  update ck_queue q
     set status = 'expired'
    from ck_codes c
   where q.series_id = s.id
     and c.code = q.code
     and q.status in ('waiting','head')
     and c.expires_at is not null
     and c.expires_at <= clock_timestamp()
     and not (q.status = 'head'
              and q.head_at is not null
              and q.head_at + interval '2 minutes' > clock_timestamp()
              and q.joined_at < c.expires_at);

  -- 탭을 닫아 5분 넘게 조용한 대기자는 자리를 비운다 (같은 코드 재참여·자리 잠김 방지)
  update ck_queue q set status = 'expired'
   where q.series_id = s.id and q.status = 'waiting'
     and q.seen_at < clock_timestamp() - interval '5 minutes';

  -- 1순위는 언제나 한 명: 맨 앞이 아닌 head 는 대기로 되돌린다 (중복 승격 방지)
  update ck_queue q set status = 'waiting', head_at = null
   where q.series_id = s.id and q.status = 'head'
     and q.id <> (select x.id from ck_queue x
                   where x.series_id = s.id and x.status = 'head'
                   order by x.joined_at, x.id limit 1);

  -- 1순위 정리: 2분이 지났으면 내보내고 다음 사람을 1순위로
  loop
    select * into h from ck_queue
     where series_id = s.id and status in ('waiting','head')
     order by joined_at, id
     limit 1 for update;
    exit when not found;

    if h.status = 'head' then
      if h.head_at is null then
        update ck_queue set head_at = clock_timestamp() where id = h.id returning * into h;
      elsif clock_timestamp() >= h.head_at + interval '2 minutes' then
        update ck_queue set status = 'expired' where id = h.id;
        continue;
      end if;
    else
      update ck_queue set status = 'head', head_at = clock_timestamp() where id = h.id returning * into h;
    end if;
    exit;
  end loop;

  select * into mine from ck_queue
   where series_id = s.id and session_id = p_session and status in ('waiting','head')
   limit 1;

  -- 이 탭이 살아 있다는 신호
  if mine.id is not null then
    update ck_queue set seen_at = clock_timestamp() where id = mine.id;
  end if;

  select count(*)::int into v_wait
  from ck_queue where series_id = s.id and status in ('waiting','head');

  if mine.id is null then
    return jsonb_build_object('active', true, 'remaining', v_rem, 'joined', false, 'turn', false,
                              'ahead', v_wait, 'pos', 0, 'waiting', v_wait, 'expires_in', 0);
  end if;

  select count(*)::int into v_ahead
  from ck_queue q
  where q.series_id = s.id and q.status in ('waiting','head')
    and (q.joined_at < mine.joined_at or (q.joined_at = mine.joined_at and q.id < mine.id));

  if mine.status = 'head' then
    v_deadline := coalesce(mine.head_at, clock_timestamp()) + interval '2 minutes';
    return jsonb_build_object('active', true, 'remaining', v_rem, 'joined', true, 'turn', true,
                              'ahead', 0, 'pos', 1, 'waiting', v_wait,
                              'expires_in', greatest(0, floor(extract(epoch from (v_deadline - clock_timestamp()))))::int,
                              'deadline', v_deadline, 'turns', mine.turns);
  end if;

  return jsonb_build_object('active', true, 'remaining', v_rem, 'joined', true, 'turn', false,
                            'ahead', v_ahead, 'pos', v_ahead + 1, 'waiting', v_wait, 'expires_in', 0);
end;
$function$;

-- ------------------------------------------------------------- 4) 관리자
create or replace function public.ck_admin_codes(p_pin text, p_q text default null)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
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
             c.tickets, c.used, c.buyer_name, c.shop_order_no, c.revoked, c.created_at,
             c.expires_at, c.refund_done, c.refund_done_at,
             (c.expires_at is not null and c.expires_at <= now()) as expired,
             greatest(c.tickets - c.used, 0) as left_count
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
$function$;

create or replace function public.ck_admin_stats(p_pin text)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
begin
  if not ck_check_pin(p_pin) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;
  return jsonb_build_object(
    'ok', true,
    'issued_week', (select count(*) from ck_codes where created_at > now() - interval '7 days'),
    'draws_today', (select count(*) from ck_draws where drawn_at::date = current_date),
    'ship_pending', (select count(*) from ck_draws where ship_status = 'pending'),
    'ship_done',    (select count(*) from ck_draws where ship_status = 'shipped'),
    'expiring_soon', (
      select count(*) from ck_codes c
       where not c.revoked and c.tickets > c.used
         and c.expires_at > now() and c.expires_at <= now() + interval '24 hours'
    ),
    'expired_pending', (
      select count(*) from ck_codes c
       where not c.revoked and c.tickets > c.used
         and c.expires_at <= now() and not c.refund_done
    ),
    'series', coalesce((
      select jsonb_agg(x order by x.vol)
      from (
        select s.id, s.vol, s.short,
               coalesce(st.remaining, 0) as remaining,
               coalesce(rs.reserved, 0) as reserved,
               greatest(coalesce(st.remaining, 0) - coalesce(rs.reserved, 0), 0) as available
        from ck_series s
        left join (
          select p.series_id, sum(p.remaining)::int as remaining
          from ck_prizes p where p.grade <> 'last' group by p.series_id
        ) st on st.series_id = s.id
        left join (
          select c.series_id, sum(greatest(c.tickets - c.used, 0))::int as reserved
          from ck_codes c
          where not c.revoked and c.tickets > c.used
            and (c.expires_at is null or c.expires_at > now())
          group by c.series_id
        ) rs on rs.series_id = s.id
        where s.is_open
      ) x
    ), '[]'::jsonb)
  );
end;
$function$;

create or replace function public.ck_admin_expiring(p_pin text)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  v_soon jsonb;
  v_pending jsonb;
  v_refunded jsonb;
begin
  if not ck_check_pin(p_pin) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;

  select coalesce(jsonb_agg(r order by r.expires_at), '[]'::jsonb) into v_soon
  from (
    select c.code, c.series_id, s.vol as series_vol, s.short as series_short,
           c.tickets, c.used, greatest(c.tickets - c.used, 0) as refundable_count,
           c.expires_at, c.buyer_name, c.shop_order_no, c.created_at,
           c.refund_done, c.refund_done_at
    from ck_codes c
    join ck_series s on s.id = c.series_id
    where not c.revoked
      and c.tickets > c.used
      and c.expires_at > now()
      and c.expires_at <= now() + interval '24 hours'
  ) r;

  select coalesce(jsonb_agg(r order by r.expires_at), '[]'::jsonb) into v_pending
  from (
    select c.code, c.series_id, s.vol as series_vol, s.short as series_short,
           c.tickets, c.used, greatest(c.tickets - c.used, 0) as refundable_count,
           c.expires_at, c.buyer_name, c.shop_order_no, c.created_at,
           c.refund_done, c.refund_done_at
    from ck_codes c
    join ck_series s on s.id = c.series_id
    where not c.revoked
      and c.tickets > c.used
      and c.expires_at <= now()
      and not c.refund_done
  ) r;

  select coalesce(jsonb_agg(r order by r.refund_done_at desc nulls last), '[]'::jsonb) into v_refunded
  from (
    select c.code, c.series_id, s.vol as series_vol, s.short as series_short,
           c.tickets, c.used, greatest(c.tickets - c.used, 0) as refundable_count,
           c.expires_at, c.buyer_name, c.shop_order_no, c.created_at,
           c.refund_done, c.refund_done_at
    from ck_codes c
    join ck_series s on s.id = c.series_id
    where c.refund_done
    order by c.refund_done_at desc nulls last
    limit 100
  ) r;

  return jsonb_build_object(
    'ok', true,
    'soon', v_soon,
    'expired_pending', v_pending,
    'refunded', v_refunded,
    'server_now', now()
  );
end;
$function$;

create or replace function public.ck_admin_set_refund(p_pin text, p_code text, p_done boolean)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  v_raw text := upper(regexp_replace(coalesce(p_code,''), '[^A-Za-z0-9]', '', 'g'));
  v_code text;
  r ck_codes;
begin
  if not ck_check_pin(p_pin) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;
  if length(v_raw) = 12 and left(v_raw, 4) in ('CHII','POKO') then
    v_code := left(v_raw, 4) || '-' || substr(v_raw, 5, 4) || '-' || substr(v_raw, 9, 4);
  else
    v_code := upper(btrim(coalesce(p_code, '')));
  end if;

  update ck_codes
     set refund_done = coalesce(p_done, false),
         refund_done_at = case when coalesce(p_done, false) then now() else null end
   where code = v_code
  returning * into r;

  if r.code is null then
    return jsonb_build_object('ok', false, 'reason', 'not_found');
  end if;

  return jsonb_build_object(
    'ok', true,
    'code', r.code,
    'tickets', r.tickets,
    'used', r.used,
    'refundable_count', greatest(r.tickets - r.used, 0),
    'refund_done', r.refund_done,
    'refund_done_at', r.refund_done_at,
    'expires_at', r.expires_at
  );
end;
$function$;

-- ------------------------------------------- 5) search_path 통일 + 실행 권한 정리
do $$
declare
  f record;
begin
  for f in
    select p.oid::regprocedure as sig
    from pg_proc p
    join pg_namespace n on n.oid = p.pronamespace
    where n.nspname = 'public' and p.proname like 'ck\_%'
  loop
    execute format('alter function %s set search_path = public, extensions', f.sig);
  end loop;
end $$;

-- anon/authenticated 는 RPC 로만 접근한다 (테이블 직접 권한 회수)
revoke all on table public.ck_codes, public.ck_draws, public.ck_prizes,
                     public.ck_series, public.ck_queue,
                     public.ck_admin_pin, public.ck_admin_fails
  from anon, authenticated;

-- 새로 만든 RPC 실행 권한 (ck_check_pin·ck_queue_state 는 내부 전용이라 열지 않는다)
grant execute on function public.ck_admin_expiring(text) to anon, authenticated;
grant execute on function public.ck_admin_set_refund(text, text, boolean) to anon, authenticated;
grant execute on function public.ck_admin_issue(text, text, integer, text, text, text, integer) to anon, authenticated;
revoke execute on function public.ck_check_pin(text) from anon, authenticated;
revoke execute on function public.ck_queue_state(text, text) from anon, authenticated;

analyze public.ck_codes;
