-- 2026-12-13 (v=20261213-17) 배치: 대기열 코드 1개 = 1자리 + 내부 함수 권한 잠금
--   1) 쿠키/탭이 사라진 대기자를 seen_at 기준으로 정리하고, 같은 코드로는 다른 세션이 줄을 서지 못하게 한다.
--   2) ck_redeem 이 대기열 참여 거절 사유(queue_reason)를 함께 돌려준다.
--   3) PUBLIC 실행권한이 열려 있던 ck_* 공개 함수 5종은 PUBLIC 을 회수하고 anon·authenticated 만 남긴다.
--      (내부 helper 인 ck_check_pin·ck_queue_state 는 이미 postgres 전용)

-- ---------------------------------------------------------------- 1) 대기열
alter table ck_queue add column if not exists seen_at timestamptz not null default clock_timestamp();

comment on column ck_queue.seen_at is '이 세션이 마지막으로 대기열 상태를 확인한 시각 (탭 생존 신호)';

-- 상태 조회: 내 자리 생존 신호 갱신 + 5분 넘게 조용한 대기자는 자리 비움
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
$$;

revoke all on function ck_queue_state(text,text) from public;
revoke all on function ck_queue_state(text,text) from anon, authenticated;

-- 참여: 코드 1개 = 대기열 1자리
create or replace function ck_queue_join(p_series text, p_session text, p_code text default null)
returns jsonb
language plpgsql security definer set search_path = public
as $$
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

  -- 코드 형식(CHII-XXXX-XXXX)으로 정규화
  if length(v_raw) = 12 and left(v_raw, 4) = 'CHII' then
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
$$;

revoke all on function ck_queue_join(text,text,text) from public;
grant execute on function ck_queue_join(text,text,text) to anon, authenticated;

-- 코드 확인: 대기열 참여 거절 사유를 프론트로 전달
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
  v_qres jsonb;
  v_qreason text;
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
$$;

revoke all on function ck_redeem(text,text) from public;
grant execute on function ck_redeem(text,text) to anon, authenticated;

-- ------------------------------------------------- 2) 공개 함수 PUBLIC 실행권한 회수
-- PUBLIC(=모든 롤)에 열려 있던 ck_* 공개 RPC 5종은 PUBLIC 을 거두고 anon·authenticated 만 남긴다.
revoke all on function ck_series_list() from public;
revoke all on function ck_public_lineup(text) from public;
revoke all on function ck_ticket_map(text) from public;
revoke all on function ck_recent_draws(text,int) from public;
revoke all on function ck_admin_login(text) from public;

grant execute on function ck_series_list() to anon, authenticated;
grant execute on function ck_public_lineup(text) to anon, authenticated;
grant execute on function ck_ticket_map(text) to anon, authenticated;
grant execute on function ck_recent_draws(text,int) to anon, authenticated;
grant execute on function ck_admin_login(text) to anon, authenticated;

-- 검증: PUBLIC 실행권한이 남아 있는 ck_* 함수는 0건이어야 한다.
do $$
declare
  v_bad text;
begin
  select string_agg(p.proname, ', ') into v_bad
  from pg_proc p
  join pg_namespace n on n.oid = p.pronamespace
  where n.nspname = 'public' and p.proname like 'ck\_%' and p.prokind = 'f'
    and exists (select 1 from aclexplode(p.proacl) a where a.grantee = 0 and a.privilege_type = 'EXECUTE');
  if v_bad is not null then
    raise exception 'ck_* 함수에 PUBLIC 실행권한이 남아 있습니다: %', v_bad;
  end if;
end $$;
