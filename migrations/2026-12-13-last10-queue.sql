-- =====================================================================
--  POKOCODE — 마지막 10장(라스트상 경쟁 구간) 2분 대기열
--  · 남은 티켓이 1~10장일 때만 대기열이 켜집니다. 11장 이상은 지금과 100% 동일.
--  · 코드 확인(ck_redeem) 성공 시 세션 단위로 자동 등록, 1순위에게만 2분 선택권.
--  · 2분이 지나면 자동 이탈(코드는 그대로) → 다음 대기자 승격. 다시 줄 서면 맨 뒤.
--  · ck_ 접두사 테이블만 다룹니다. 포코쿠지 테이블은 읽지도 쓰지도 않습니다.
--  · 적용: python3 tools/dbq.py -f migrations/2026-12-13-last10-queue.sql
-- =====================================================================

-- 1) 대기열 테이블 (세션 1개 = 줄 1칸)
create table if not exists ck_queue (
  id          uuid primary key default gen_random_uuid(),
  series_id   text not null references ck_series(id) on delete cascade,
  session_id  text not null,
  code        text,
  status      text not null default 'waiting',   -- waiting | head | done | expired
  joined_at   timestamptz not null default clock_timestamp(),
  head_at     timestamptz,                       -- 1순위가 된 시각(2분 타이머 시작점)
  turns       int not null default 0,            -- 이 차례에 뽑은 횟수
  constraint ck_queue_status_chk check (status in ('waiting','head','done','expired'))
);
-- 줄 순서는 트랜잭션 시각(now)이 아니라 실제 시계(clock_timestamp)로 잡습니다.
-- now()는 한 트랜잭션 안에서 고정이라 같은 초에 들어온 두 사람의 순서가 뒤섞입니다.
alter table ck_queue alter column joined_at set default clock_timestamp();

-- 같은 세션이 같은 판에서 동시에 두 칸을 차지하지 못하게
create unique index if not exists ck_queue_one_active
  on ck_queue (series_id, session_id) where status in ('waiting','head');
create index if not exists ck_queue_order
  on ck_queue (series_id, joined_at) where status in ('waiting','head');

alter table ck_queue enable row level security;
revoke all on ck_queue from anon, authenticated;

-- 2) 대기열 상태 계산·정리 (내부 전용)
--    · 만료된 1순위를 expired 로 내리고 다음 대기자를 head 로 승격
--    · 남은 티켓이 0장이거나 11장 이상이면 대기열을 닫음
create or replace function ck_queue_state(p_series text, p_session text)
returns jsonb
language plpgsql security definer set search_path = public
as $$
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
$$;

-- 3) 대기열 참여 (코드 확인 시 자동 호출 · 만료 후 재참여에도 사용)
create or replace function ck_queue_join(p_series text, p_session text, p_code text default null)
returns jsonb
language plpgsql security definer set search_path = public
as $$
declare
  v_sid text := nullif(btrim(coalesce(p_session, '')), '');
begin
  if v_sid is null or length(v_sid) > 64 then
    return jsonb_build_object('ok', false, 'reason', 'no_session');
  end if;
  if not exists (select 1 from ck_series where id = p_series and is_open) then
    return jsonb_build_object('ok', false, 'reason', 'closed');
  end if;
  -- 같은 세션이 이미 줄을 서 있으면 그대로 (중복 등록 없음)
  insert into ck_queue (series_id, session_id, code)
  values (p_series, v_sid, p_code)
  on conflict (series_id, session_id) where status in ('waiting','head') do nothing;

  return jsonb_build_object('ok', true, 'queue', ck_queue_state(p_series, v_sid));
end;
$$;

-- 4) 대기열에서 나가기 (모든 티켓을 다 뜯었을 때 · 화면을 떠날 때)
create or replace function ck_queue_leave(p_series text, p_session text)
returns jsonb
language plpgsql security definer set search_path = public
as $$
declare
  v_sid text := nullif(btrim(coalesce(p_session, '')), '');
begin
  if v_sid is null then
    return jsonb_build_object('ok', false, 'reason', 'no_session');
  end if;
  update ck_queue set status = 'done'
   where series_id = p_series and session_id = v_sid and status in ('waiting','head');
  -- 다음 사람을 바로 1순위로 올린다
  return jsonb_build_object('ok', true, 'queue', ck_queue_state(p_series, v_sid));
end;
$$;

-- 5) 대기열 상태 조회 (고객 화면 · 3~4초 폴링)
create or replace function ck_queue_status(p_series text, p_session text)
returns jsonb
language plpgsql security definer set search_path = public
as $$
begin
  return ck_queue_state(p_series, nullif(btrim(coalesce(p_session, '')), ''));
end;
$$;

-- 6) 코드 확인 — 성공하고 남은 티켓이 1~10장이면 자동으로 대기열에 등록
drop function if exists ck_redeem(text);

create or replace function ck_redeem(p_code text, p_session text default null)
returns jsonb
language plpgsql security definer set search_path = public
as $$
declare
  v_code text := upper(regexp_replace(coalesce(p_code,''), '[^A-Za-z0-9]', '', 'g'));
  c ck_codes;
  s ck_series;
  v_left int;
  v_stock int;
  v_sid text := nullif(btrim(coalesce(p_session,'')), '');
  v_q jsonb;
begin
  if length(v_code) <> 12 or left(v_code,4) <> 'CHII' then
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
    v_q := ck_queue_join(s.id, v_sid, c.code);
    v_q := v_q -> 'queue';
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
    'queue_active', coalesce((v_q ->> 'active')::boolean, false)
  );
end;
$$;

-- 7) 뽑기 — 남은 티켓 10장 이하에서는 대기열 1순위(내 차례)만 허용
drop function if exists ck_draw(text, int);

create or replace function ck_draw(p_code text, p_ticket_no int default null, p_session text default null)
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
  v_q jsonb;
  v_sid text := nullif(btrim(coalesce(p_session, '')), '');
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
$$;

-- 8) 권한
revoke all on function ck_queue_state(text,text) from public, anon, authenticated;
revoke all on function ck_queue_join(text,text,text) from public;
revoke all on function ck_queue_leave(text,text) from public;
revoke all on function ck_queue_status(text,text) from public;
revoke all on function ck_redeem(text,text) from public;
revoke all on function ck_draw(text,int,text) from public;

grant execute on function ck_queue_join(text,text,text) to anon, authenticated;
grant execute on function ck_queue_leave(text,text) to anon, authenticated;
grant execute on function ck_queue_status(text,text) to anon, authenticated;
grant execute on function ck_redeem(text,text) to anon, authenticated;
grant execute on function ck_draw(text,int,text) to anon, authenticated;
