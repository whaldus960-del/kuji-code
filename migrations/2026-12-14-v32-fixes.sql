-- ============================================================================
-- 포코코드 v32 — 만료 직전 대기열 보호 고정 · 예약분 계산 공통화 · 관리자 PIN 제한 분리
--   2026-12-14 · 대상 DB: upkwqbooknasjqdjmjhb (public.ck_*)
--
--   [이 파일이 고치는 것]
--   1) ck_queue.grace_until 신설 — "만료 전에 1순위가 된 시점"의 보호 종료 시각을 고정한다.
--      · 1순위가 되는 순간  grace_until = head_at + 2분
--      · 코드가 살아 있는 동안 뽑으면 2분을 새로 준다 (head_at·grace_until 갱신)
--      · 코드가 만료된 뒤의 뽑기는 head_at·grace_until 을 갱신하지 않는다 (보호 연장 금지)
--      · grace_until 이 지나면 잔여 횟수가 남아 있어도 그 대기 자리는 expired
--      · 보호는 그 코드·그 세션에만 적용 (다른 코드·다른 세션에는 적용되지 않는다)
--   2) ck_reserved_qty() 공통 함수 — "미사용 코드 예약분" 계산을 한 곳으로 모은다.
--      · 코드가 만료됐어도 보호 시간(grace)이 남아 있으면 그 잔여 횟수는 계속 예약분으로 차감
--      · 보호 시간이 끝나야 예약분이 풀린다
--      · ck_admin_issue(발급 가능 수량)와 ck_admin_stats(시리즈별 available)가 같은 함수를 쓴다
--   3) ck_check_pin — 전체 공통 잠금 → 세션/클라이언트별 실패 제한
--      · 관리자 RPC 에 p_client(선택) 인자를 추가. 없으면 x-forwarded-for(없으면 'shared')
--      · 실패 8회/10분 제한은 그 클라이언트 버킷에서만 센다 (정상 운영자 전체 잠금 방지)
--      · 성공 시에도 그 클라이언트의 실패 기록만 지운다
--
--   [적용 후 롤백]
--      위 1)~3)은 함수 재정의 + 컬럼 추가뿐이라 데이터 손실이 없다. 되돌리려면
--      v31 파일을 다시 적용하고(함수 복구) 아래 두 줄을 실행한다.
--        drop function if exists public.ck_reserved_qty(text);
--        alter table public.ck_queue drop column if exists grace_until;
-- ============================================================================

-- ------------------------------------------------------- 1) 대기열 보호 시각
alter table public.ck_queue
  add column if not exists grace_until timestamptz;

comment on column public.ck_queue.grace_until is
  '만료 전에 1순위가 된 세션의 보호 종료 시각(최초 head_at + 2분). 코드 만료 후의 뽑기로는 갱신하지 않는다.';

-- 기존 1순위 행 백필 — 지금까지의 규칙(head_at + 2분)과 같은 값으로 맞춘다
update public.ck_queue
   set grace_until = head_at + interval '2 minutes'
 where grace_until is null
   and head_at is not null;

create index if not exists ck_queue_grace_idx
  on public.ck_queue (grace_until)
  where status = 'head';

-- --------------------------------- 2) 미사용 코드 예약분 (발급·통계 공통 계산)
--    "지금 재고에서 빼 두어야 하는 몫" = 아직 쓸 수 있는 코드의 남은 횟수.
--    코드가 만료됐더라도 1순위 보호 시간이 살아 있으면 그 코드는 아직 쓸 수 있는 것으로 본다.
create or replace function public.ck_reserved_qty(p_series text)
returns integer
language sql
stable
security definer
set search_path = public, extensions
as $function$
  select coalesce(sum(greatest(c.tickets - c.used, 0)), 0)::int
  from ck_codes c
  where c.series_id = p_series
    and not c.revoked
    and c.tickets > c.used
    and (
      c.expires_at is null
      or c.expires_at > now()
      or exists (
        select 1
        from ck_queue q
        where q.series_id = c.series_id
          and q.code = c.code
          and q.status = 'head'
          and coalesce(q.grace_until, q.head_at + interval '2 minutes') > clock_timestamp()
      )
    );
$function$;

comment on function public.ck_reserved_qty(text) is
  '시리즈별 미사용 코드 예약분(만료됐어도 보호 시간이 남은 코드 포함). ck_admin_issue·ck_admin_stats 공통.';

-- --------------------------------------------- 3) 사용기한 만료 + 보호 (redeem)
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
  v_protected boolean := false;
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

  -- 사용기한 만료 — 남은 횟수가 있으면 프론트가 결과 조회 안내를 띄울 수 있게 정보를 함께 준다.
  --   만료 전에 1순위가 되어 보호 시간이 살아 있는 세션이면 protected=true (화면 문구 분기용)
  if c.expires_at is not null and c.expires_at <= now() then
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
      'expires_at', c.expires_at,
      'protected', v_protected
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

-- ------------------------------- 4) 뽑기 — 보호 시간 고정 (만료 후에는 연장 금지)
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
  v_live boolean := false;          -- 코드가 아직 살아 있는가 (만료 전)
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

  v_live := (c.expires_at is null or c.expires_at > now());

  -- 사용기한 만료 검사
  --   예외: 만료 전에 1순위가 되어 고정된 보호 시간(grace_until)이 아직 지나지 않은
  --         그 코드 · 그 세션일 때만 허용한다. 보호 시간은 여기서 연장하지 않는다.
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

  -- 대기열 갱신
  if v_stock <= 0 then
    update ck_queue set status = 'done' where series_id = s.id and status in ('waiting','head');
    v_q := null;
  elsif v_stock <= 10 then
    -- 이 뽑기로 11→10장이 됐다면 뽑은 사람도 대기열에 들어간다(줄이 없으면 곧 1순위)
    -- 단, 이미 만료된 코드는 대기열에 다시 넣지 않는다 (보호 시간으로 뽑은 경우)
    if v_live and v_sid is not null and length(v_sid) <= 64 then
      insert into ck_queue (series_id, session_id, code)
      values (s.id, v_sid, c.code)
      on conflict (series_id, session_id) where status in ('waiting','head') do nothing;
    end if;
    -- 코드가 살아 있을 때만 2분을 새로 준다.
    --   만료된 코드의 뽑기는 head_at·grace_until 을 건드리지 않는다 → 보호가 무한히 늘지 않는다.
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
    'expired_code', not v_live,       -- 보호 시간으로 뽑은(이미 만료된) 코드인지
    'queue', v_q,
    'bonus', case when v_bonus.id is null then null else jsonb_build_object(
      'grade', v_bonus.grade, 'name', v_bonus.name, 'img', v_bonus.img, 'value_krw', v_bonus.value_krw
    ) end
  );
end;
$function$;

-- ------------------------------------- 5) 대기열 참여 — 보호 시간 기준으로 정리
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

  -- 사용기한 만료 코드는 대기열에 새로 넣지 않는다.
  --   (만료 전에 1순위가 되어 고정된 보호 시간이 남은 그 코드·그 세션만 이어 갈 수 있다)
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
          and q.joined_at < v_expired
          and coalesce(q.grace_until, q.head_at + interval '2 minutes') > clock_timestamp()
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

-- ------------------------------- 6) 대기열 상태 — 보호 시각(grace_until)으로 1순위 관리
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
  --   만료 전에 1순위가 되어 고정된 보호 시간이 아직 남은 그 코드·그 세션이면 유지한다.
  update ck_queue q
     set status = 'expired'
    from ck_codes c
   where q.series_id = s.id
     and c.code = q.code
     and q.status in ('waiting','head')
     and c.expires_at is not null
     and c.expires_at <= clock_timestamp()
     and not (q.status = 'head'
              and q.joined_at < c.expires_at
              and coalesce(q.grace_until, q.head_at + interval '2 minutes') > clock_timestamp());

  -- 탭을 닫아 5분 넘게 조용한 대기자는 자리를 비운다 (같은 코드 재참여·자리 잠김 방지)
  update ck_queue q set status = 'expired'
   where q.series_id = s.id and q.status = 'waiting'
     and q.seen_at < clock_timestamp() - interval '5 minutes';

  -- 1순위는 언제나 한 명: 맨 앞이 아닌 head 는 대기로 되돌린다 (중복 승격 방지)
  update ck_queue q set status = 'waiting', head_at = null, grace_until = null
   where q.series_id = s.id and q.status = 'head'
     and q.id <> (select x.id from ck_queue x
                   where x.series_id = s.id and x.status = 'head'
                   order by x.joined_at, x.id limit 1);

  -- 1순위 정리: 보호 시각이 지났으면 내보내고 다음 사람을 1순위로
  loop
    select * into h from ck_queue
     where series_id = s.id and status in ('waiting','head')
     order by joined_at, id
     limit 1 for update;
    exit when not found;

    if h.status = 'head' then
      if h.head_at is null or h.grace_until is null then
        -- 승격 시각이 비어 있으면 지금으로 채운다 (보호 시각 = 그 시각 + 2분, 이후 고정)
        update ck_queue
           set head_at = coalesce(h.head_at, clock_timestamp()),
               grace_until = coalesce(h.grace_until, coalesce(h.head_at, clock_timestamp()) + interval '2 minutes')
         where id = h.id
        returning * into h;
      elsif clock_timestamp() >= h.grace_until then
        -- 보호 시각이 지나면 잔여 횟수가 남아 있어도 그 자리는 끝난다
        update ck_queue set status = 'expired' where id = h.id;
        continue;
      end if;
    else
      update ck_queue
         set status = 'head',
             head_at = clock_timestamp(),
             grace_until = clock_timestamp() + interval '2 minutes'
       where id = h.id
      returning * into h;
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
    v_deadline := coalesce(mine.grace_until, mine.head_at + interval '2 minutes');
    return jsonb_build_object('active', true, 'remaining', v_rem, 'joined', true, 'turn', true,
                              'ahead', 0, 'pos', 1, 'waiting', v_wait,
                              'expires_in', greatest(0, floor(extract(epoch from (v_deadline - clock_timestamp()))))::int,
                              'deadline', v_deadline, 'turns', mine.turns);
  end if;

  return jsonb_build_object('active', true, 'remaining', v_rem, 'joined', true, 'turn', false,
                            'ahead', v_ahead, 'pos', v_ahead + 1, 'waiting', v_wait, 'expires_in', 0);
end;
$function$;

-- ------------------------------------------- 7) 관리자 PIN — 클라이언트별 실패 제한
alter table public.ck_admin_fails
  add column if not exists client text;

comment on column public.ck_admin_fails.client is
  'PIN 실패 버킷 키 — 관리자 화면의 세션 id(브라우저 sessionStorage) 또는 x-forwarded-for. 전체 공통 잠금을 막기 위해 분리.';

create index if not exists ck_admin_fails_client_idx
  on public.ck_admin_fails (client, at);

-- 1인자 판은 2인자(기본값) 판과 함께 두면 호출이 모호해지므로 지운다.
drop function if exists public.ck_check_pin(text);

create or replace function public.ck_check_pin(p_pin text, p_client text default null)
returns boolean
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  h        text;
  fails    int;
  headers  json;
  v_ip     text;
  v_client text;
begin
  -- 실패 버킷 키: 화면이 보낸 세션 id → 없으면 접속 IP → 그것도 없으면 'shared'
  begin
    headers := nullif(current_setting('request.headers', true), '')::json;
  exception when others then
    headers := null;
  end;
  v_ip := btrim(split_part(coalesce(headers ->> 'x-forwarded-for', ''), ',', 1));
  v_client := coalesce(nullif(btrim(coalesce(p_client, '')), ''), nullif(v_ip, ''), 'shared');
  v_client := left(v_client, 120);

  delete from ck_admin_fails where at < now() - interval '1 day';

  -- 실패 횟수는 이 클라이언트 버킷에서만 센다 (다른 사람 오타로 전체가 잠기지 않는다)
  select count(*) into fails
    from ck_admin_fails
   where at > now() - interval '10 minutes'
     and coalesce(client, 'shared') = v_client;
  if fails >= 8 then
    raise exception 'too_many_attempts';
  end if;

  select pin_hash into h from ck_admin_pin where id = 1;
  if h is null then
    raise exception 'pin_not_set';
  end if;
  if coalesce(p_pin, '') <> '' and extensions.crypt(p_pin, h) = h then
    -- 성공하면 이 클라이언트의 실패 기록만 지운다
    delete from ck_admin_fails where coalesce(client, 'shared') = v_client;
    return true;
  end if;
  insert into ck_admin_fails (client) values (v_client);
  return false;
end;
$function$;

-- ------------------------------ 8) 관리자 RPC — p_client(선택) 추가 + 예약분 공통화
--    기존 1-인자(또는 2-인자) 판을 먼저 지우고 같은 이름으로 다시 만든다.
--    PostgREST 는 이름 붙은 인자로 호출하므로 p_client 를 보내지 않는 옛 화면도 그대로 동작한다.

drop function if exists public.ck_admin_login(text);
create or replace function public.ck_admin_login(p_pin text, p_client text default null)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
begin
  if ck_check_pin(p_pin, p_client) then
    return jsonb_build_object('ok', true);
  end if;
  return jsonb_build_object('ok', false, 'reason', 'bad_pin');
end;
$function$;

drop function if exists public.ck_admin_issue(text, text, integer, text, text, text, integer);
create or replace function public.ck_admin_issue(
  p_pin text,
  p_series text,
  p_tickets integer,
  p_buyer text default null,
  p_order text default null,
  p_memo text default null,
  p_count integer default 1,
  p_client text default null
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
  if not ck_check_pin(p_pin, p_client) then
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

  -- 아직 쓸 수 있는 코드에 남아 있는 횟수 합 (만료됐어도 보호 시간이 남은 코드 포함) — ck_admin_stats 와 같은 함수
  v_reserved := ck_reserved_qty(p_series);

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

  -- 만료시간: 이번 발급까지 끝난 뒤의 '판매 가능 수량'이 10장 이하면 24시간, 아니면 72시간
  --   판매 가능 수량 = 남은 상품 수량 - 미사용 코드 예약분 - 이번 발급 수량
  v_hours := case when (v_available - v_count * p_tickets) <= 10 then 24 else 72 end;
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
    'available', greatest(v_available - v_count * p_tickets, 0),
    'available_after', greatest(v_available - v_count * p_tickets, 0)
  );
end;
$function$;

drop function if exists public.ck_admin_stats(text);
create or replace function public.ck_admin_stats(p_pin text, p_client text default null)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
begin
  if not ck_check_pin(p_pin, p_client) then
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
               ck_reserved_qty(s.id) as reserved,          -- ck_admin_issue 와 같은 기준
               greatest(coalesce(st.remaining, 0) - ck_reserved_qty(s.id), 0) as available
        from ck_series s
        left join (
          select p.series_id, sum(p.remaining)::int as remaining
          from ck_prizes p where p.grade <> 'last' group by p.series_id
        ) st on st.series_id = s.id
        where s.is_open
      ) x
    ), '[]'::jsonb)
  );
end;
$function$;

drop function if exists public.ck_admin_draws(text, text);
create or replace function public.ck_admin_draws(p_pin text, p_filter text default 'all', p_client text default null)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
begin
  if not ck_check_pin(p_pin, p_client) then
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
$function$;

drop function if exists public.ck_admin_codes(text, text);
create or replace function public.ck_admin_codes(p_pin text, p_q text default null, p_client text default null)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  v_q text := nullif(trim(coalesce(p_q,'')), '');
begin
  if not ck_check_pin(p_pin, p_client) then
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

drop function if exists public.ck_admin_expiring(text);
create or replace function public.ck_admin_expiring(p_pin text, p_client text default null)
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
  if not ck_check_pin(p_pin, p_client) then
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

drop function if exists public.ck_admin_set_refund(text, text, boolean);
create or replace function public.ck_admin_set_refund(p_pin text, p_code text, p_done boolean, p_client text default null)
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
  if not ck_check_pin(p_pin, p_client) then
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

drop function if exists public.ck_admin_set_ship(text, uuid, boolean);
create or replace function public.ck_admin_set_ship(p_pin text, p_draw uuid, p_shipped boolean, p_client text default null)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
begin
  if not ck_check_pin(p_pin, p_client) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;
  update ck_draws
     set ship_status = case when p_shipped then 'shipped' else 'pending' end,
         shipped_at  = case when p_shipped then now() else null end
   where id = p_draw;
  return jsonb_build_object('ok', true, 'shipped', p_shipped);
end;
$function$;

drop function if exists public.ck_admin_set_stock(text, text, text, integer);
create or replace function public.ck_admin_set_stock(p_pin text, p_series text, p_grade text, p_remaining integer, p_client text default null)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
begin
  if not ck_check_pin(p_pin, p_client) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;
  update ck_prizes set remaining = greatest(p_remaining, 0)
   where series_id = p_series and grade = p_grade;
  return jsonb_build_object('ok', true);
end;
$function$;

-- ------------------------------------------- 9) search_path · 실행 권한 정리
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

revoke all on table public.ck_codes, public.ck_draws, public.ck_prizes,
                     public.ck_series, public.ck_queue,
                     public.ck_admin_pin, public.ck_admin_fails
  from anon, authenticated;

grant execute on function public.ck_admin_login(text, text) to anon, authenticated;
grant execute on function public.ck_admin_issue(text, text, integer, text, text, text, integer, text) to anon, authenticated;
grant execute on function public.ck_admin_stats(text, text) to anon, authenticated;
grant execute on function public.ck_admin_draws(text, text, text) to anon, authenticated;
grant execute on function public.ck_admin_codes(text, text, text) to anon, authenticated;
grant execute on function public.ck_admin_expiring(text, text) to anon, authenticated;
grant execute on function public.ck_admin_set_refund(text, text, boolean, text) to anon, authenticated;
grant execute on function public.ck_admin_set_ship(text, uuid, boolean, text) to anon, authenticated;
grant execute on function public.ck_admin_set_stock(text, text, text, integer, text) to anon, authenticated;

-- 내부 전용: 화면에서 직접 부르지 않는다
revoke execute on function public.ck_check_pin(text, text) from anon, authenticated;
revoke execute on function public.ck_queue_state(text, text) from anon, authenticated;
revoke execute on function public.ck_reserved_qty(text) from anon, authenticated;

analyze public.ck_codes;
analyze public.ck_queue;
